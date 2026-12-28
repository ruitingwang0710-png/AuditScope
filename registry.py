"""
registry.py - Users, roles and engagements (V3)
===============================================
A small registry database (auditscope_registry.db) that sits beside the
engagement databases:

  users        username, display name, role, salted password hash (PBKDF2-SHA256, or
               scrypt for an account with a key pair)
  engagements  one row per audit engagement -> its own SQLite file in
               engagements/, so every engagement's data is fully separate
  access_log   sign-ins, failed sign-ins and administrative changes; from V4.5
               also module views, exports and full-number reveals, each row
               chained to the one before by an HMAC (verify_log finds edits)
  security_reviews  the cases behind the behaviour prompts (V4.5; from V4.6 with
               owner, deadline, outcome and remediation - security_cases.py)
  engagement_members  who may open which engagement, in which role and until
               when (V5.7 - access.py)
  user_keys, engagement_keys, recovery_keys  the keys that open the encrypted
               engagement files of a team folder (V5.8 - sealing.py)
  exports      every file handed out: its number, by whom, when and what for
               (V5.9 - exports.py); from V6.0 also how many people it concerns
  incident_steps  what was done about a file that got out, step by step (V6.0 -
               incidents.py)

Roles (cumulative). They say what a person may do at most; in an engagement
the lower of this role and the one given there counts:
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
from contextlib import closing, contextmanager, suppress

from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

import db
import protect
import teamfolder

HERE = os.path.dirname(os.path.abspath(__file__))
ROLES = ["Preparer", "Reviewer", "Admin"]
PERMISSIONS = {
    "Preparer": {"prepare"},
    "Reviewer": {"prepare", "review"},
    "Admin": {"prepare", "review", "admin"},
}
PBKDF2_ITERATIONS = 200_000
SCRYPT = "17$8$1"        # V5.8: log2 n, r, p. About 0.3 s and 128 MB for each password tried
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
CREATE TABLE IF NOT EXISTS security_settings (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS security_reviews (
    flag_key TEXT PRIMARY KEY, subject TEXT, rule TEXT, status TEXT, rationale TEXT,
    reviewed_by TEXT, reviewed_at TEXT
);
CREATE TABLE IF NOT EXISTS user_keys (
    key_id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT, public TEXT, private TEXT,
    salt TEXT, kdf TEXT, created_at TEXT, replaced_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS user_keys_in_use ON user_keys (username)
    WHERE replaced_at IS NULL;
CREATE TABLE IF NOT EXISTS engagement_keys (
    eng_key INTEGER, file_id TEXT, username TEXT, public TEXT, envelope TEXT, link TEXT,
    given_by TEXT, given_at TEXT, PRIMARY KEY (eng_key, file_id, username)
);
CREATE TABLE IF NOT EXISTS recovery_keys (
    key_id INTEGER PRIMARY KEY AUTOINCREMENT, public TEXT, parts INTEGER, created_by TEXT,
    created_at TEXT, replaced_by TEXT, replaced_at TEXT
);
CREATE TABLE IF NOT EXISTS exports (
    number TEXT PRIMARY KEY, at TEXT, username TEXT, eng_key INTEGER, content TEXT, file TEXT,
    rows INTEGER, level TEXT, purpose TEXT, note TEXT, cells INTEGER, file_hash TEXT,
    print_hash TEXT, trace_id TEXT, key_id TEXT
);
CREATE TABLE IF NOT EXISTS incident_steps (
    step_id INTEGER PRIMARY KEY AUTOINCREMENT, number TEXT, at TEXT, username TEXT, step TEXT,
    data TEXT
);
"""
# V5.7. Not in SCHEMA: the table comes together with its first rows (_give_members), or the
# engagements of an earlier version would be closed to everybody for a moment.
MEMBERS = """
CREATE TABLE IF NOT EXISTS engagement_members (
    member_id INTEGER PRIMARY KEY AUTOINCREMENT, eng_key INTEGER, username TEXT, role TEXT,
    kind TEXT, reason TEXT, granted_by TEXT, granted_at TEXT, until TEXT,
    confirmed_by TEXT, confirmed_at TEXT, ended_by TEXT, ended_at TEXT, end_reason TEXT)"""
ONE_IN_FORCE = """
CREATE UNIQUE INDEX IF NOT EXISTS engagement_members_in_force
    ON engagement_members (eng_key, username) WHERE ended_at IS NULL"""
# V4.5: what each row is about, and the chain (at is UTC, as SQLite's datetime('now'))
# V5.6.3: key_id, the fingerprint of the key that signed the row
LOG_COLUMNS = [("eng_key", "INTEGER"), ("object", "TEXT"), ("rows", "INTEGER"),
               ("cap", "INTEGER"), ("prev_hash", "TEXT"), ("hash", "TEXT"), ("key_id", "TEXT")]
USERNAME = re.compile(r"[a-z0-9._-]{3,32}")
LOG_FIELDS = ["at", "username", "event", "detail", "eng_key", "object", "rows", "cap"]
# V4.6: a review becomes a case (the snapshot of the prompt, owner, deadline, outcome, remediation)
CASE_COLUMNS = [
    ("severity", "TEXT"), ("message", "TEXT"), ("message_en", "TEXT"), ("at", "TEXT"),
    ("until", "TEXT"), ("events", "INTEGER"), ("opened_at", "TEXT"), ("owner", "TEXT"),
    ("assigned_by", "TEXT"), ("due", "TEXT"), ("outcome", "TEXT"), ("decided_events", "INTEGER"),
    ("action", "TEXT"), ("action_owner", "TEXT"), ("action_due", "TEXT"),
    ("action_note", "TEXT"), ("action_done_by", "TEXT"), ("action_done_at", "TEXT"),
    ("verified_by", "TEXT"), ("verified_at", "TEXT"), ("verify_note", "TEXT")]
# V5.8: the salt of the password that the person chose themself. When somebody else sets another
# one it is emptied, or by an older version left as it was: then it does not fit the salt.
USER_COLUMNS = [("chosen", "TEXT")]
EXPORT_COLUMNS = [("scope", "TEXT")]                                                     # V6.0
SECURITY_DEFAULTS = {"export_cap": 10_000, "timezone": "Asia/Shanghai", "rule_params": {},
                     "case_sla_days": {"High": 1, "Medium": 3, "Low": 5},
                     "access_review_days": 90, "unused_access_days": 60,
                     "incident_hours": 24}


def _missing(c) -> list[tuple[str, str, str]]:
    """(table, column, type) still to be added to a registry from an earlier version."""
    out = []
    for table, cols in (("access_log", LOG_COLUMNS), ("security_reviews", CASE_COLUMNS),
                        ("users", USER_COLUMNS), ("exports", EXPORT_COLUMNS)):
        have = {r[1] for r in c.execute(f"PRAGMA table_info({table})")}
        out += [(table, n, t) for n, t in cols if n not in have]
    return out


def _set_up(c) -> None:
    """The tables and columns of this version, and somebody who may open each engagement."""
    c.executescript(SCHEMA)
    for table, name, ctype in _missing(c):
        c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ctype}")
        if (table, name) == ("users", "chosen"):
            _who_chose(c)
    if _without_members(c):
        if not c.in_transaction:
            c.execute("BEGIN IMMEDIATE")
        _give_members(c)


def _who_chose(c) -> None:
    """Accounts from before V5.8: the log says who has set each password last."""
    for u, salt in c.execute("SELECT username, salt FROM users").fetchall():
        by = c.execute("SELECT username FROM access_log WHERE event='password reset' AND detail=? "
                       "OR event='user created' AND substr(detail, 1, ?)=? ORDER BY log_id DESC "
                       "LIMIT 1", (u, len(u) + 2, u + " (")).fetchone()
        if by and by[0] == u:
            c.execute("UPDATE users SET chosen=? WHERE username=?", (salt, u))


def _has_members(c) -> bool:
    return bool(c.execute("SELECT 1 FROM sqlite_master WHERE name='engagement_members'").fetchone())


NOBODYS = ("engagements e WHERE NOT EXISTS (SELECT 1 FROM engagement_members m "
           "WHERE m.eng_key=e.eng_key)")


def _without_members(c) -> bool:
    """Is there work for _give_members? Before the first account there is nobody to give it to."""
    return not _has_members(c) or bool(c.execute(
        f"SELECT 1 FROM {NOBODYS} AND EXISTS (SELECT 1 FROM users WHERE active=1 AND "
        "role='Admin')").fetchone())


def _give_members(c) -> None:
    """A workspace from before V5.7: everybody with an account keeps what they could open, until
    it is reviewed (access.py). Later on, an engagement that an older version has made in a shared
    folder: whoever made it, or else the administrators."""
    first = not _has_members(c)
    c.execute(MEMBERS)
    c.execute(ONE_IN_FORCE)
    users = dict(c.execute("SELECT username, role FROM users WHERE active=1 ORDER BY username"))
    for key, by in c.execute(f"SELECT e.eng_key, e.created_by FROM {NOBODYS}").fetchall():
        for u, role in users.items():
            if first or (u == by if by in users else role == "Admin"):
                add_member(c, key, u, project_role(role), "system", kind="carried")
                append_log(c, "system", "access carried over", project_role(role) + ": "
                           + ("from before V5.7" if first else "made by an older version"),
                           eng_key=key, obj=u)


def project_role(role: str) -> str:
    """The highest role in an engagement for somebody with this account. An Admin has no more
    rights there than a Reviewer."""
    return "Preparer" if role == "Preparer" else "Reviewer"


def add_member(c, eng_key: int, username: str, role: str, by: str, *, kind: str = "member",
               reason: str = "", until: str | None = None) -> None:
    """The row alone: who may do this is checked and logged by the caller."""
    c.execute("INSERT INTO engagement_members (eng_key, username, role, kind, reason, granted_by, "
              "granted_at, until) VALUES (?,?,?,?,?,?,?,?)",
              (eng_key, username, role, kind, reason, by, _utc_now(), until))


def _chain_hash(prev: str, row: dict, key: bytes) -> str:
    """HMAC-SHA256 with a key derived from the master key: without it a row cannot be forged."""
    msg = "\x1f".join([prev or ""] + ["" if row.get(f) is None else str(row[f])
                                      for f in LOG_FIELDS])
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).hexdigest()


def append_log(c, username: str | None, event: str, detail: str = "", *,
               eng_key: int | None = None, obj: str | None = None, rows: int | None = None,
               cap: int | None = None) -> None:
    """Add one chained row; c must be a write connection (the caller commits)."""
    prev = c.execute("SELECT hash FROM access_log WHERE hash IS NOT NULL "
                     "ORDER BY log_id DESC LIMIT 1").fetchone()
    row = {"at": _utc_now(), "username": username, "event": event, "detail": detail or "",
           "eng_key": eng_key, "object": obj, "rows": rows, "cap": cap}
    h = _chain_hash(prev[0] if prev else "", row, protect.log_key())
    c.execute("INSERT INTO access_log (at, username, event, detail, eng_key, object, rows, cap, "
              "prev_hash, hash, key_id) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
              (*[row[f] for f in LOG_FIELDS], prev[0] if prev else "", h,
               protect.keys().fingerprint))


def stretched(password: str, salt: str, how: str) -> bytes:
    """A key from a password, with scrypt: every guess takes time and memory. how: as SCRYPT."""
    n, r, p = map(int, how.split("$"))
    return Scrypt(salt=bytes.fromhex(salt), length=32, n=2 ** n, r=r, p=p).derive(
        (password or "").encode("utf-8"))


def hashed(password: str, how: str = "") -> tuple[str, str]:
    """(hash, salt) to store. how: scrypt, for an account with a key pair of its own (V5.8): the
    hash lies beside that key and must be no easier to try passwords on. Else PBKDF2, which the
    versions before can check, too."""
    salt = secrets.token_bytes(16).hex()
    if how:
        return f"scrypt${how}${stretched(password, salt, how).hex()}", salt
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt),
                               PBKDF2_ITERATIONS).hex(), salt


def _password_ok(password: str, stored: str, salt: str) -> bool:
    if stored.startswith("scrypt$"):
        how, _, want = stored.removeprefix("scrypt$").rpartition("$")
        return hmac.compare_digest(want, stretched(password, salt, how).hex())
    return hmac.compare_digest(stored, hashlib.pbkdf2_hmac(
        "sha256", (password or "").encode("utf-8"), bytes.fromhex(salt),
        PBKDF2_ITERATIONS).hex())


def store_password(c, username: str, made: tuple[str, str], own: bool) -> None:
    """made: from hashed(). own: chosen by the person themself, so that nobody else knows it."""
    c.execute("UPDATE users SET password_hash=?, salt=?, chosen=? WHERE username=?",
              (*made, made[1] if own else None, username))


def is_admin(home: str, username: str, password: str) -> bool:
    """For the page that replaces a lost key: without a key nothing can be signed, so there is no
    Registry to ask yet."""
    with closing(sqlite3.connect(os.path.join(home, protect.REGISTRY))) as c:
        row = c.execute("SELECT password_hash, salt FROM users WHERE username=? AND active=1 AND "
                        "role='Admin'", ((username or "").strip().lower(),)).fetchone()
    return bool(row) and _password_ok(password, *row)


def _utc_now() -> str:
    import datetime as dt
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def can(role: str | None, action: str) -> bool:
    return action in PERMISSIONS.get(role or "", set())


# ----------------------------------------------------------------- registry
class Registry:
    def __init__(self, home: str | None = None, team: bool = False, local: str | None = None):
        """local: a folder on this computer that is not shared, for a team folder."""
        self.home = home or os.environ.get("AUDITSCOPE_HOME") or HERE
        self.team = team
        self.local = local
        self.path = os.path.join(self.home, protect.REGISTRY)
        self.eng_dir = os.path.join(self.home, "engagements")
        os.makedirs(self.eng_dir, exist_ok=True)
        if not self.team or not self._has_schema():    # don't rewrite a shared file needlessly
            with self._con(write=True) as c:
                _set_up(c)

    def _has_schema(self) -> bool:
        if not os.path.exists(self.path):
            return False
        with self._con() as c:
            have = {r[0] for r in c.execute("SELECT name FROM sqlite_master "
                                            "WHERE type='table'")}
            return {"users", "engagements", "access_log", "security_reviews",
                    "security_settings", "user_keys", "engagement_keys", "recovery_keys",
                    "exports", "incident_steps"} <= have and not _missing(c) \
                and not _without_members(c)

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

    @contextmanager
    def write(self):
        """One write transaction: read, change and log as a single step."""
        with self._con(write=True) as c:
            if not self.team:
                c.execute("BEGIN IMMEDIATE")
            yield c

    def log(self, username: str | None, event: str, detail: str = "", **kw) -> None:
        """kw: eng_key, obj, rows, cap (V4.5)."""
        with self.write() as c:
            append_log(c, username, event, detail, **kw)

    def access_log(self, limit: int | None = 200, obj: str | None = None) -> list[dict]:
        cols = ["log_id", "at", "username", "event", "detail", "eng_key", "object", "rows", "cap"]
        q = f"SELECT {', '.join(cols)} FROM access_log"
        args: list = []
        if obj is not None:
            q += " WHERE object=?"
            args.append(obj)
        q += " ORDER BY log_id DESC"
        if limit:
            q += " LIMIT ?"
            args.append(limit)
        with self._con() as c:
            rows = c.execute(q, args).fetchall()
        return [dict(zip(cols, r)) for r in rows]

    def verify_log(self) -> dict:
        """
        Walk the chain. Rows written before V4.5 have no hash and are counted
        as unchained; after the first chained row every row must link to the
        one before and match its HMAC. Deleting the newest rows cannot be seen
        from the chain alone (keep a copy of the latest hash elsewhere).
        A row signed with another key cannot be checked and counts as neither
        intact nor altered ("unchecked", its number). A row names its key since
        V5.6.3; if none of the older ones fits, that is another key, not an edit
        of them all.
        """
        with self._con() as c:
            rows = c.execute(f"SELECT log_id, {', '.join(LOG_FIELDS)}, prev_hash, hash, key_id "
                             "FROM access_log ORDER BY log_id").fetchall()
        legacy, checked, unchecked, prev, problems = 0, 0, [], None, []
        ours, misfits, old_fits, first = protect.keys().fingerprint, [], False, None
        altered = []
        key = protect.log_key()              # once: looking for its file took most of the time
        for r in rows:
            row = dict(zip(["log_id", *LOG_FIELDS, "prev_hash", "hash", "key_id"], r))
            if row["hash"] is None:
                if prev is None:
                    legacy += 1
                else:
                    problems.append({"log_id": row["log_id"], "problem": "插入了未签名的记录"})
                continue
            if prev is not None and row["prev_hash"] != prev:
                problems.append({"log_id": row["log_id"],
                                 "problem": "与上一条记录接不上（前面的记录被删除或改动）"})
            elif prev is None and row["prev_hash"] not in ("", None):
                problems.append({"log_id": row["log_id"], "problem": "链的第一条记录之前有记录被删除"})
            if not hmac.compare_digest(row["hash"], _chain_hash(row["prev_hash"], row, key)):
                misfits.append(row)
            else:
                first = row["log_id"] if first is None else first
                old_fits = old_fits or not row["key_id"]
            prev = row["hash"]
            checked += 1
        for row in misfits:
            foreign = row["key_id"] != ours if row["key_id"] else not old_fits
            if foreign:
                unchecked.append(row["log_id"])
            else:
                altered.append(row["log_id"])
                problems.append({"log_id": row["log_id"], "problem": "记录内容被改动" if row["key_id"]
                                 else "记录内容被改动，或由另一把密钥签名"})
        return {"rows": len(rows), "legacy": legacy, "checked": checked - len(unchecked),
                "unchecked": unchecked, "ok": not problems and not unchecked, "head": prev,
                "first": first,              # the first row signed with the present key
                "altered": altered,          # without those that only do not follow on
                "problems": sorted(problems, key=lambda p: p["log_id"])}

    # ------------------------------------------------------------- security settings
    def security_settings(self) -> dict:
        import json
        out = dict(SECURITY_DEFAULTS)
        with self._con() as c:
            for k, v in c.execute("SELECT k, v FROM security_settings").fetchall():
                out[k] = json.loads(v)
        return out

    def set_security_setting(self, key: str, value, by: str) -> None:
        import json
        if key not in SECURITY_DEFAULTS:
            raise ValueError(f"Unknown setting {key}")
        if key == "export_cap" and (not isinstance(value, int) or value < 100):
            raise ValueError("单次导出上限至少 100 行")
        if key == "case_sla_days" and not (isinstance(value, dict) and set(value) == {
                "High", "Medium", "Low"} and all(isinstance(v, int) and 1 <= v <= 60
                                                 for v in value.values())):
            raise ValueError("处理期限须为 1 – 60 个工作日")
        if key in ("access_review_days", "unused_access_days") and not (
                isinstance(value, int) and 7 <= value <= 366):
            raise ValueError("天数须为 7 – 366 天")
        if key == "incident_hours" and not (isinstance(value, int) and 1 <= value <= 168):
            raise ValueError("内部目标须为 1 – 168 小时")
        old = self.security_settings().get(key)
        with self._con(write=True) as c:
            if not self.team:
                c.execute("BEGIN IMMEDIATE")
            c.execute("INSERT OR REPLACE INTO security_settings (k, v) VALUES (?,?)",
                      (key, json.dumps(value, ensure_ascii=False)))
            append_log(c, by, "security setting changed", f"{key}: {old} -> {value}")

    # ------------------------------------------------------------- users
    @staticmethod
    def check_password(password: str) -> None:
        if len(password or "") < MIN_PASSWORD_LENGTH:
            raise ValueError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters")

    @classmethod
    def _check_new(cls, username: str, password: str, role: str) -> None:
        if not USERNAME.fullmatch(username or ""):
            raise ValueError("Username: 3-32 characters, lowercase letters, digits, . _ -")
        cls.check_password(password)
        if role not in ROLES:
            raise ValueError(f"Role must be one of {ROLES}")

    def has_users(self) -> bool:
        with self._con() as c:
            return c.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0

    def create_user(self, username: str, display_name: str, role: str,
                    password: str, by: str | None = None) -> None:
        username = (username or "").strip().lower()
        self._check_new(username, password, role)
        made = hashed(password)
        try:
            with self._con(write=True) as c:
                c.execute("INSERT INTO users (username, display_name, role) VALUES (?,?,?)",
                          (username, (display_name or username).strip(), role))
                store_password(c, username, made, own=(by or username) == username)
        except sqlite3.IntegrityError:
            raise ValueError(f"User '{username}' already exists") from None
        self.log(by or username, "user created", f"{username} ({role})")

    def authenticate(self, username: str, password: str) -> dict | None:
        username = (username or "").strip().lower()
        with self._con() as c:
            row = c.execute("SELECT username, display_name, role, password_hash, salt, "
                            "active FROM users WHERE username=?", (username,)).fetchone()
        ok = bool(row) and bool(row[5]) and _password_ok(password, row[3], row[4])
        self.log(username, "sign-in" if ok else "failed sign-in")
        if not ok:
            return None
        return {"username": row[0], "display_name": row[1], "role": row[2]}

    def confirm(self, username: str, password: str, note: bool = True) -> bool:
        """Is it still this person? Asked again before their password or the encryption changes.
        A wrong answer counts like a failed sign-in: somebody may be trying at an open window."""
        with self._con() as c:
            row = c.execute("SELECT password_hash, salt FROM users WHERE username=? AND active=1",
                            (username,)).fetchone()
        ok = bool(row) and _password_ok(password, *row)
        if not ok and note:
            self.log(username, "failed sign-in", "while signed in")
        return ok

    def user(self, username: str) -> dict | None:
        """The account as it is now, None if it is deactivated: whoever is signed in keeps no
        right that has been taken away meanwhile."""
        return next(({k: u[k] for k in ("username", "display_name", "role")}
                     for u in self.list_users() if u["username"] == username and u["active"]), None)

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
        """V5.8: only the old password opens the person's private key, so that key is lost. At
        the next sign-in they choose a password of their own and get a new key pair, which opens
        an engagement once a member has handed out its key (sealing.py)."""
        self.check_password(password)
        made = hashed(password)
        with self.write() as c:
            lost = c.execute("SELECT key_id FROM user_keys WHERE username=? AND replaced_at IS "
                             "NULL", (username,)).fetchone()
            if lost and by == username:
                raise ValueError("请用“修改我的密码”修改自己的密码：在这里重置会使你的钥匙作废")
            store_password(c, username, made, own=by == username)
            if lost:
                c.execute("UPDATE user_keys SET replaced_at=? WHERE key_id=?",
                          (_utc_now(), lost[0]))
            append_log(c, by, "password reset", username)

    # ------------------------------------------------------------- engagements
    def list_engagements(self, include_archived: bool = False) -> list[dict]:
        q = "SELECT eng_key, name, db_file, status, created_by, created_at FROM engagements"
        if not include_archived:
            q += " WHERE status='Active'"
        with self._con() as c:
            rows = c.execute(q + " ORDER BY eng_key").fetchall()
        return [dict(zip(["eng_key", "name", "db_file", "status", "created_by",
                          "created_at"], r)) for r in rows]

    def seen_path(self, eng_key: int) -> str | None:
        """V5.8: where this computer notes for whom the engagement's file was encrypted when it saw
        it last (sealing.Box)."""
        return self.local and os.path.join(self.local, f"eng_{int(eng_key):04d}.seen.json")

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
        with self.write() as c:
            cur = c.execute("INSERT INTO engagements (name, db_file, created_by) "
                            "VALUES (?, '', ?)", (name, by))
            key = cur.lastrowid
            rel = os.path.join("engagements", f"eng_{key:04d}.db")
            c.execute("UPDATE engagements SET db_file=? WHERE eng_key=?", (rel, key))
            append_log(c, by, "engagement created", f"{key}: {name}", eng_key=key)
            own = c.execute("SELECT role FROM users WHERE username=? AND active=1",
                            (by,)).fetchone()
            if own:                                      # V5.7: nobody else can open it yet
                role = project_role(own[0])
                add_member(c, key, by, role, by, kind="creator")
                append_log(c, by, "member added", f"{role}: creator", eng_key=key, obj=by)
        if self.local:                                  # V5.8: of another one with this number
            with suppress(OSError):
                os.remove(self.seen_path(key))
        path = os.path.join(self.home, rel)
        tmp = f"{path}.{uuid.uuid4().hex[:8]}.tmp"      # appears complete or not at all
        db.init_db(tmp)
        with closing(db.connect(tmp)) as c:
            protect.trace_key(c, create=True)           # V5.9
        os.replace(tmp, path)
        return key

    def register_existing(self, path: str, name: str, by: str = "system") -> int:
        """Register an existing database file (e.g. a pre-V3.7 auditscope.db)."""
        rel = os.path.relpath(path, self.home)
        with self.write() as c:
            key = c.execute("INSERT INTO engagements (name, db_file, created_by) "
                            "VALUES (?,?,?)", (name, rel, by)).lastrowid
            append_log(c, by, "engagement registered", f"{key}: {name} ({rel})", eng_key=key)
            if _without_members(c):
                _give_members(c)
        return key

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
        self.log(by, "engagement renamed", f"{eng_key}: {name}", eng_key=eng_key)

    def set_engagement_status(self, eng_key: int, status: str, by: str) -> None:
        if status not in ("Active", "Archived"):
            raise ValueError("Status must be Active or Archived")
        with self._con(write=True) as c:
            c.execute("UPDATE engagements SET status=? WHERE eng_key=?", (status, eng_key))
        self.log(by, f"engagement {status.lower()}", str(eng_key), eng_key=eng_key)
