"""
workspace.py - Where AuditScope keeps its data (V3)
===================================================
A workspace is a folder holding the registry (users, roles, engagements) and
one database per engagement:

  This computer   a local folder - by default the project folder, as before
  Team folder     the same layout inside a OneDrive folder that the
                  engagement team shares; engagements are checked out before
                  they are edited (see teamfolder.py)

The choice is remembered per computer in ~/.auditscope/config.json (or
AUDITSCOPE_CONFIG). AUDITSCOPE_HOME overrides it, with AUDITSCOPE_TEAM=1 for
a team folder - used by tests and scripts. No Streamlit here.
"""
from __future__ import annotations

import glob
import hashlib
import json
import os
import shutil
import sqlite3
import uuid
from dataclasses import dataclass

REGISTRY_FILE = "auditscope_registry.db"
DEFAULT_TEAM_FOLDER = "AuditScope"


def config_dir() -> str:
    return os.environ.get("AUDITSCOPE_CONFIG") or os.path.join(
        os.path.expanduser("~"), ".auditscope")


def config_path() -> str:
    return os.path.join(config_dir(), "config.json")


@dataclass
class Workspace:
    home: str
    team: bool = False
    source: str = "default"          # env | config | default

    @property
    def cache(self) -> str:
        """Local cache for checked-out copies (one per team folder)."""
        key = hashlib.sha1(os.path.realpath(self.home).encode()).hexdigest()[:12]
        return os.path.join(config_dir(), "cache", key)

    @property
    def kind(self) -> str:
        return "OneDrive team folder" if self.team else "This computer"

    @property
    def label(self) -> str:
        return describe(self.home)


def _truthy(v: str | None) -> bool:
    return (v or "").strip().lower() in ("1", "true", "yes", "team")


def load(default_home: str) -> Workspace:
    if os.environ.get("AUDITSCOPE_HOME"):
        return Workspace(os.environ["AUDITSCOPE_HOME"], _truthy(os.environ.get(
            "AUDITSCOPE_TEAM")), "env")
    try:
        with open(config_path(), encoding="utf-8") as f:
            cfg = json.load(f)
        if cfg.get("home"):
            return Workspace(cfg["home"], bool(cfg.get("team")), "config")
    except (FileNotFoundError, json.JSONDecodeError):
        pass
    return Workspace(default_home, False, "default")


def save(home: str, team: bool) -> Workspace:
    """Remember the workspace for this computer."""
    os.makedirs(config_dir(), exist_ok=True)
    tmp = f"{config_path()}.{uuid.uuid4().hex[:8]}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"home": home, "team": bool(team)}, f, indent=1)
    os.replace(tmp, config_path())
    return Workspace(home, bool(team), "config")


def onedrive_roots(home_dir: str | None = None,
                   environ: dict | None = None) -> list[dict]:
    """
    OneDrive folders on this computer: macOS File Provider folders
    (~/Library/CloudStorage/OneDrive-*), the ~/OneDrive... links, and the
    OneDrive / OneDriveCommercial / OneDriveConsumer variables on Windows.
    Returns [{"label", "path"}], one per real folder.
    """
    home_dir = home_dir or os.path.expanduser("~")
    environ = os.environ if environ is None else environ
    found: dict[str, dict] = {}

    def add(path: str, label: str, rank: int) -> None:
        # one entry per real folder; the friendliest name wins (rank 0 best)
        if not os.path.isdir(path):
            return
        real = os.path.realpath(path)
        if real not in found or rank < found[real]["rank"]:
            found[real] = {"label": label, "path": real, "rank": rank}

    for var in ("OneDriveCommercial", "OneDriveConsumer", "OneDrive"):
        if environ.get(var):
            add(environ[var], os.path.basename(environ[var].rstrip("\\/")) or "OneDrive",
                0)
    for d in sorted(glob.glob(os.path.join(home_dir, "OneDrive*"))):
        add(d, os.path.basename(d), 1)                    # "OneDrive - Contoso"
    for d in sorted(glob.glob(os.path.join(home_dir, "Library", "CloudStorage",
                                           "OneDrive*"))):
        add(d, os.path.basename(d).replace("OneDrive-", "OneDrive - ", 1), 2)
    return [{"label": r["label"], "path": r["path"]}
            for r in sorted(found.values(), key=lambda r: r["label"])]


def describe(path: str, roots: list[dict] | None = None) -> str:
    """'OneDrive - X / AuditScope' for a folder inside OneDrive, else ~/..."""
    real = os.path.realpath(path)
    for r in roots if roots is not None else onedrive_roots():
        if real == r["path"] or real.startswith(r["path"] + os.sep):
            rest = os.path.relpath(real, r["path"])
            return r["label"] + ("" if rest == "." else " / " + rest.replace(os.sep, " / "))
    home = os.path.realpath(os.path.expanduser("~"))
    if real.startswith(home + os.sep):
        return "~" + real[len(home):]
    parts = real.strip(os.sep).split(os.sep)
    return real if len(parts) <= 2 else "…/" + "/".join(parts[-2:])


def has_users(home: str) -> bool:
    """Is there already an AuditScope workspace with accounts in this folder?"""
    path = os.path.join(home, REGISTRY_FILE)
    if not os.path.exists(path):
        return False
    try:
        with sqlite3.connect(path) as c:
            return c.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0
    except sqlite3.Error:
        return False


def publish(src_home: str, dst_home: str, by: str = "system") -> int:
    """
    Copy a workspace - the registry and every engagement database - into a
    (team) folder. Engagements become engagements/eng_NNNN.db there. Refuses
    a folder that already holds a workspace. Returns the engagements copied.
    """
    if os.path.exists(os.path.join(dst_home, REGISTRY_FILE)):
        raise ValueError("That folder already has an AuditScope workspace - "
                         "join it from the sign-in page instead")
    src_reg = os.path.join(src_home, REGISTRY_FILE)
    if not os.path.exists(src_reg):
        raise ValueError("Nothing to publish: no registry in the current workspace")
    os.makedirs(os.path.join(dst_home, "engagements"), exist_ok=True)
    # V4.5: the databases hold tokens and ciphertext made with this workspace's key
    import protect
    import registry
    src_key, dst_key = protect.key_path(src_home), protect.key_path(dst_home)
    if os.path.exists(src_key) and not os.environ.get(protect.KEY_ENV):
        if os.path.exists(dst_key):
            with open(src_key, "rb") as a, open(dst_key, "rb") as b:
                if a.read() != b.read():
                    raise ValueError("That folder already has a different auditscope.key")
        else:
            fd = os.open(dst_key, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with open(src_key, "rb") as a, os.fdopen(fd, "wb") as b:
                b.write(a.read())
    tmp = os.path.join(dst_home, f"{REGISTRY_FILE}.{uuid.uuid4().hex[:8]}.tmp")
    shutil.copyfile(src_reg, tmp)
    try:
        prints = os.path.join(src_home, "fingerprints")          # V5.9: exports.py
        if os.path.isdir(prints):
            shutil.copytree(prints, os.path.join(dst_home, "fingerprints"), dirs_exist_ok=True)
        with sqlite3.connect(tmp) as c:
            rows = c.execute("SELECT eng_key, db_file FROM engagements").fetchall()
            for key, f in rows:
                src = f if os.path.isabs(f) else os.path.join(src_home, f)
                rel = os.path.join("engagements", f"eng_{int(key):04d}.db")
                if os.path.exists(src):
                    dst = os.path.join(dst_home, rel)
                    part = f"{dst}.{uuid.uuid4().hex[:8]}.tmp"
                    shutil.copyfile(src, part)
                    os.replace(part, dst)
                c.execute("UPDATE engagements SET db_file=? WHERE eng_key=?", (rel, key))
            registry._set_up(c)
            registry._carry_over(c)
            registry.append_log(c, by, "workspace published",
                                f"{len(rows)} engagement(s) to {describe(dst_home)}")
        c.close()
        os.replace(tmp, os.path.join(dst_home, REGISTRY_FILE))
        # V5.8: what this computer has seen of an earlier workspace in a folder of that name
        for note in glob.glob(os.path.join(glob.escape(Workspace(dst_home).cache), "*.seen.json")):
            os.remove(note)
        import logcopy
        logcopy.begin(Workspace(dst_home).cache)                 # V6.1
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return len(rows)
