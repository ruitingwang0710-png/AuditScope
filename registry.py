"""
registry.py - Users, roles and engagements (V3)
===============================================
A small registry database (auditscope_registry.db) that sits beside the
engagement databases:

  users        username, display name, role, salted PBKDF2-SHA256 password hash
  engagements  one row per audit engagement -> its own SQLite file in
               engagements/, so every engagement's data is fully separate
  access_log   sign-ins, failed sign-ins and administrative changes

Roles (cumulative):
  Preparer  import data, run materiality / scoping / red flags / sampling,
            record tests and adjustments, move alerts to "Under review"
  Reviewer  + clear / escalate alerts, confirm / reject fuzzy matches,
            re-scope after adjustments, edit assertion requirements
  Admin     + manage users and archive engagements

Location: the workspace folder (workspace.py) - this folder by default.
In a OneDrive team folder (team=True) the registry is shared, so every write
is made on a copy that replaces the file in one step under a short lock;
OneDrive then never syncs a half-written database. This is a prototype's
sign-in, not production authentication.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import shutil
import sqlite3
import uuid
from contextlib import contextmanager

import db
import teamfolder

HERE = os.path.dirname(os.path.abspath(__file__))
ROLES = ["Preparer", "Reviewer", "Admin"]
PERMISSIONS = {
    "Preparer": {"prepare"},
    "Reviewer": {"prepare", "review"},
    "Admin": {"prepare", "review", "admin"},
}
PBKDF2_ITERATIONS = 200_000
MIN_PASSWORD_LENGTH = 8

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    username TEXT PRIMARY KEY, display_name TEXT, role TEXT,
    password_hash TEXT, salt TEXT, active INTEGER DEFAULT 1,
    created_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS engagements (
    eng_key INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, db_file TEXT,
    status TEXT DEFAULT 'Active', created_by TEXT,
    created_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS access_log (
    log_id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT, event TEXT,
    detail TEXT, at TEXT DEFAULT (datetime('now'))
);
"""


def can(role: str | None, action: str) -> bool:
    return action in PERMISSIONS.get(role or "", set())


# ----------------------------------------------------------------- registry
class Registry:
    def __init__(self, home: str | None = None, team: bool = False):
        self.home = home or os.environ.get("AUDITSCOPE_HOME") or HERE
        self.team = team
        self.path = os.path.join(self.home, "auditscope_registry.db")
        self.eng_dir = os.path.join(self.home, "engagements")
        os.makedirs(self.eng_dir, exist_ok=True)
        if not self.team:
            with self._con() as c:
                c.executescript(SCHEMA)
        elif not self._has_schema():           # don't rewrite a shared file needlessly
            with self._con(write=True) as c:
                c.executescript(SCHEMA)

    def _has_schema(self) -> bool:
        if not os.path.exists(self.path):
            return False
        with self._con() as c:
            have = {r[0] for r in c.execute("SELECT name FROM sqlite_master "
                                            "WHERE type='table'")}
        return {"users", "engagements", "access_log"} <= have

    @contextmanager
    def _con(self, write: bool = False):
        """
        Local folder: the file itself. Team folder: reads use the file; a write
        works on a copy that then replaces the file atomically, under a lock.
        """
        if not (self.team and write):
            c = sqlite3.connect(self.path)
            try:
                yield c
                c.commit()
            finally:
                c.close()
            return
        with teamfolder.file_lock(self.path + ".lock"):
            tmp = f"{self.path}.{uuid.uuid4().hex[:8]}.tmp"
            if os.path.exists(self.path):
                shutil.copyfile(self.path, tmp)
            c = sqlite3.connect(tmp)
            try:
                yield c
                c.commit()
                c.close()
                os.replace(tmp, self.path)
            finally:
                c.close()
                if os.path.exists(tmp):
                    os.remove(tmp)

    def log(self, username: str | None, event: str, detail: str = "") -> None:
        with self._con(write=True) as c:
            c.execute("INSERT INTO access_log (username, event, detail) VALUES (?,?,?)",
                      (username, event, detail))

    def access_log(self, limit: int = 200) -> list[dict]:
        with self._con() as c:
            rows = c.execute("SELECT at, username, event, detail FROM access_log "
                             "ORDER BY log_id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(zip(["at", "username", "event", "detail"], r)) for r in rows]

    # ------------------------------------------------------------- users
    @staticmethod
    def _hash(password: str, salt: bytes) -> str:
        return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt,
                                   PBKDF2_ITERATIONS).hex()

    @staticmethod
    def _check_new(username: str, password: str, role: str) -> None:
        if not re.fullmatch(r"[a-z0-9._-]{3,32}", username or ""):
            raise ValueError("Username: 3-32 characters, lowercase letters, digits, . _ -")
        if len(password or "") < MIN_PASSWORD_LENGTH:
            raise ValueError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters")
        if role not in ROLES:
            raise ValueError(f"Role must be one of {ROLES}")

    def has_users(self) -> bool:
        with self._con() as c:
            return c.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0

    def create_user(self, username: str, display_name: str, role: str,
                    password: str, by: str | None = None) -> None:
        username = (username or "").strip().lower()
        self._check_new(username, password, role)
        salt = secrets.token_bytes(16)
        try:
            with self._con(write=True) as c:
                c.execute("INSERT INTO users (username, display_name, role, "
                          "password_hash, salt) VALUES (?,?,?,?,?)",
                          (username, (display_name or username).strip(), role,
                           self._hash(password, salt), salt.hex()))
        except sqlite3.IntegrityError:
            raise ValueError(f"User '{username}' already exists") from None
        self.log(by or username, "user created", f"{username} ({role})")

    def authenticate(self, username: str, password: str) -> dict | None:
        username = (username or "").strip().lower()
        with self._con() as c:
            row = c.execute("SELECT username, display_name, role, password_hash, salt, "
                            "active FROM users WHERE username=?", (username,)).fetchone()
        ok = bool(row) and bool(row[5]) and hmac.compare_digest(
            row[3], self._hash(password or "", bytes.fromhex(row[4])))
        self.log(username, "sign-in" if ok else "failed sign-in")
        if not ok:
            return None
        return {"username": row[0], "display_name": row[1], "role": row[2]}

    def list_users(self) -> list[dict]:
        with self._con() as c:
            rows = c.execute("SELECT username, display_name, role, active, created_at "
                             "FROM users ORDER BY username").fetchall()
        return [dict(zip(["username", "display_name", "role", "active", "created_at"], r))
                for r in rows]

    def _admins_left(self, c, excluding: str) -> int:
        return c.execute("SELECT COUNT(*) FROM users WHERE role='Admin' AND active=1 "
                         "AND username<>?", (excluding,)).fetchone()[0]

    def set_role(self, username: str, role: str, by: str) -> None:
        if role not in ROLES:
            raise ValueError(f"Role must be one of {ROLES}")
        with self._con(write=True) as c:
            if role != "Admin" and not self._admins_left(c, username):
                raise ValueError("At least one active Admin must remain")
            c.execute("UPDATE users SET role=? WHERE username=?", (role, username))
        self.log(by, "role changed", f"{username} -> {role}")

    def set_active(self, username: str, active: bool, by: str) -> None:
        with self._con(write=True) as c:
            if not active and not self._admins_left(c, username):
                raise ValueError("At least one active Admin must remain")
            c.execute("UPDATE users SET active=? WHERE username=?", (int(active), username))
        self.log(by, "user activated" if active else "user deactivated", username)

    def reset_password(self, username: str, password: str, by: str) -> None:
        if len(password or "") < MIN_PASSWORD_LENGTH:
            raise ValueError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters")
        salt = secrets.token_bytes(16)
        with self._con(write=True) as c:
            c.execute("UPDATE users SET password_hash=?, salt=? WHERE username=?",
                      (self._hash(password, salt), salt.hex(), username))
        self.log(by, "password reset", username)

    # ------------------------------------------------------------- engagements
    def list_engagements(self, include_archived: bool = False) -> list[dict]:
        q = "SELECT eng_key, name, db_file, status, created_by, created_at FROM engagements"
        if not include_archived:
            q += " WHERE status='Active'"
        with self._con() as c:
            rows = c.execute(q + " ORDER BY eng_key").fetchall()
        return [dict(zip(["eng_key", "name", "db_file", "status", "created_by",
                          "created_at"], r)) for r in rows]

    def engagement_path(self, eng_key: int) -> str:
        with self._con() as c:
            row = c.execute("SELECT db_file FROM engagements WHERE eng_key=?",
                            (eng_key,)).fetchone()
        if not row:
            raise ValueError(f"Unknown engagement {eng_key}")
        f = row[0]
        return f if os.path.isabs(f) else os.path.join(self.home, f)

    def create_engagement(self, name: str, by: str) -> int:
        name = (name or "").strip()
        if not name:
            raise ValueError("Engagement name is required")
        with self._con(write=True) as c:
            cur = c.execute("INSERT INTO engagements (name, db_file, created_by) "
                            "VALUES (?, '', ?)", (name, by))
            key = cur.lastrowid
            rel = os.path.join("engagements", f"eng_{key:04d}.db")
            c.execute("UPDATE engagements SET db_file=? WHERE eng_key=?", (rel, key))
        path = os.path.join(self.home, rel)
        tmp = f"{path}.{uuid.uuid4().hex[:8]}.tmp"      # appears complete or not at all
        db.init_db(tmp)
        os.replace(tmp, path)
        self.log(by, "engagement created", f"{key}: {name}")
        return key

    def register_existing(self, path: str, name: str, by: str = "system") -> int:
        """Register an existing database file (e.g. a pre-V3.7 auditscope.db)."""
        rel = os.path.relpath(path, self.home)
        with self._con(write=True) as c:
            cur = c.execute("INSERT INTO engagements (name, db_file, created_by) "
                            "VALUES (?,?,?)", (name, rel, by))
        self.log(by, "engagement registered", f"{cur.lastrowid}: {name} ({rel})")
        return cur.lastrowid

    def migrate_legacy(self, legacy_path: str) -> int | None:
        """If no engagements exist yet, adopt a legacy single-file database."""
        with self._con() as c:
            if c.execute("SELECT COUNT(*) FROM engagements").fetchone()[0]:
                return None
        if not os.path.exists(legacy_path):
            return None
        name = "Existing engagement"
        try:
            with sqlite3.connect(legacy_path) as lc:
                row = lc.execute("SELECT group_name, financial_year FROM engagements "
                                 "ORDER BY engagement_id LIMIT 1").fetchone()
            if row:
                name = f"{row[0]} FY{row[1]}"
        except sqlite3.Error:
            pass
        return self.register_existing(legacy_path, name)

    def rename_engagement(self, eng_key: int, name: str, by: str) -> None:
        if not (name or "").strip():
            raise ValueError("Engagement name is required")
        with self._con(write=True) as c:
            c.execute("UPDATE engagements SET name=? WHERE eng_key=?", (name.strip(), eng_key))
        self.log(by, "engagement renamed", f"{eng_key}: {name}")

    def set_engagement_status(self, eng_key: int, status: str, by: str) -> None:
        if status not in ("Active", "Archived"):
            raise ValueError("Status must be Active or Archived")
        with self._con(write=True) as c:
            c.execute("UPDATE engagements SET status=? WHERE eng_key=?", (status, eng_key))
        self.log(by, f"engagement {status.lower()}", str(eng_key))
