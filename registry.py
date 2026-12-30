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

import datetime as dt
import hashlib
import hmac
import os
import re
import secrets
import shutil
import sqlite3
import threading
import time
import uuid
from contextlib import closing, contextmanager, suppress
from itertools import takewhile

from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

import db
import protect
import teamfolder
from engines.passwords import guessed_first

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
# V6.1: wrong passwords in a row. A few cost nothing, then each one costs twice as long as the one
# before. There is no number that shuts an account for good: it may be the only administrator's.
FREE_TRIES, FIRST_WAIT, LONGEST_WAIT = 5, 30, 3600
IDLE_RANGE = 5, 60                      # minutes without a click until the page is locked
_TRYING = threading.Lock()              # one after the other: a hundred at once would count as one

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
# V5.7. Not in SCHEMA: the table comes together with its first rows (_carry_over), or the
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
                     "incident_hours": 24, "idle_minutes": 15}


def _missing(c) -> list[tuple[str, str, str]]:
    """(table, column, type) still to be added to a registry from an earlier version."""
    out = []
    for table, cols in (("access_log", LOG_COLUMNS), ("security_reviews", CASE_COLUMNS),
                        ("users", USER_COLUMNS), ("exports", EXPORT_COLUMNS)):
        have = {r[1] for r in c.execute(f"PRAGMA table_info({table})")}
        out += [(table, n, t) for n, t in cols if n not in have]
    return out


def _set_up(c) -> None:
    """The tables and columns of this version."""
    c.executescript(SCHEMA)
    for table, name, ctype in _missing(c):
        c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ctype}")
        if (table, name) == ("users", "chosen"):
            _who_chose(c)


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
    msg = "\x1f".join([str(prev or "")] + ["" if row.get(f) is None else str(row[f])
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


class Said(ValueError):
    """V6.1: a refusal with its reason in both languages."""

    def __init__(self, zh: str, en: str):
        super().__init__(zh)
        self.en = en


class Weak(Said):
    """A password that is not taken."""


class Changed(Said):
    """The account is not as the signed log has it: it does not open. alone: there is no other
    administrator who could look into it."""

    def __init__(self, alone: bool = False):
        zh, en = ("没有其他管理员可以核对它：请从备份放回工作区中的 auditscope_registry.db（现在的文件改名保留）；如果是在"
                  "换用另一把密钥期间改过，请先放回那把密钥",
                  "There is no other administrator to look into it: put auditscope_registry.db of "
                  "the workspace back from your backup (rename the present file, do not delete "
                  "it). If it was changed while another key was in use, put that key back first"
                  ) if alone else (
            "请管理员在“15 数据安全”的“权限复核”中核对",
            "An administrator finds more under 'Access review' on '15 Data security'")
        super().__init__(
            "这个账号与操作日志对不上，可能有人绕过系统改动过，所以不能登录。" + zh,
            "This account is not as the log has it: somebody may have changed it outside the "
            "program, so it cannot sign in. " + en)


class Locked(ValueError):
    """V6.1: too many wrong passwords in a row. The next one is looked at after so many seconds."""

    def __init__(self, seconds: int):
        self.seconds = seconds
        n = seconds if seconds < 60 else -(-seconds // 60)
        super().__init__(f"连续输错密码的次数太多，请等 {n} {'秒' if seconds < 60 else '分钟'}后再试")
        self.en = (f"Too many wrong passwords in a row: try again in {n} "
                   f"{'s' if seconds < 60 else 'min'}")


def _wait_after(wrong: int, gone: float) -> None:
    """Locked if the last of so many wrong passwords in a row was too few seconds ago. A time in the
    future does not count: the clock was wrong then."""
    if wrong >= FREE_TRIES:
        wait = min(FIRST_WAIT * 2 ** (wrong - FREE_TRIES), LONGEST_WAIT)
        if 0 <= gone < wait:
            raise Locked(int(wait - gone) or 1)


def nobodys(name: str) -> str:
    """What the log says for a name that no account has. Not the name: it may be a password that
    was typed into the wrong field. The same one gives the same mark, so attempts can be counted."""
    return "?" + hmac.new(protect.log_key(), b"nobody's name " + name.encode("utf-8", "replace"),
                          hashlib.sha256).hexdigest()[:8]


def store_password(c, username: str, made: tuple[str, str], own: bool) -> None:
    """made: from hashed(). own: chosen by the person themself, so that nobody else knows it."""
    c.execute("UPDATE users SET password_hash=?, salt=?, chosen=? WHERE username=?",
              (*made, made[1] if own else None, username))


# ----------------------------------------------------------------- V6.1: what the log proves
# Whoever has the folder can open the registry with a database tool and make themself an
# administrator, or put their own password into another account. Each change made in the program
# has a signed row in the log. So an account may do what both the table and the log say. (Not for
# somebody who signs rows with the workspace's key; that takes more than a database tool.)
CREATED = ("user created", "account carried over", "account confirmed")
STATE = {"user activated": True, "user deactivated": False}
ACCOUNT = (*CREATED, *STATE, "role changed")
PASSWORD = ("user created", "account carried over", "password changed", "password reset",
            "personal key created", "sign-in")
MEMBER = ("access carried over", "member added", "member changed", "member removed",
          "emergency access", "emergency access ended", "access reviewed")
RESTORED = "row restored"                # a row that was gone, and what stood in it: logcopy.py
CARRIED = ("account carried over", "access carried over")        # what an earlier version left out
_WAS = re.compile(r"no\. (\d+), (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d), (\S+): ([^:\[]+?)(?:: (.*))? "
                  r"\[([^\[\]]*)\]", re.S)
_ROW = ["log_id", *LOG_FIELDS, "prev_hash", "hash", "key_id"]
NOWHERE = ("", 0)                        # a place before all rows: see in_order
UNNAMED = "记录内容被改动，或由另一把密钥签名"  # up to V5.6.2 a row did not say which key it is of


def signed(row: dict) -> bool:
    """With the present key, and unchanged since."""
    return row["hash"] == _chain_hash(row["prev_hash"], row, protect.log_key())


def as_it_was(row: dict) -> str:
    """For a RESTORED row: what stood in the one that is gone. The versions before V6.1 wrote down
    as a name whatever was typed at a failed sign-in: a mark stands for that."""
    who = row["username"] or "-"
    if not re.fullmatch(rf"-|\?[0-9a-f]{{8}}|{USERNAME.pattern}", who):
        who = nobodys(who)
    return (f"no. {row['log_id']}, {row['at']}, {who}: {row['event']}"
            + f": {row['detail']}" * bool(row["detail"]) + f" [{row['object'] or ''}]")


def _was(detail: str) -> dict:
    """The row that is gone, from as_it_was(); {} if it cannot be read."""
    m = _WAS.fullmatch(detail or "")
    return {} if not m else {"log_id": int(m[1]), "at": m[2], "username": m[3], "event": m[4],
                             "detail": m[5] or "", "object": m[6]}


def _rows(c, where: str, args=(), checked: bool = True) -> list[tuple[dict, bool]]:
    """(row, whether it is signed with the present key) of the log, by their numbers.
    checked=False: there is no key to ask."""
    key, out = protect.log_key() if checked else b"", []
    for r in c.execute(f"SELECT {', '.join(_ROW)} FROM access_log WHERE {where} ORDER BY log_id",
                       args):
        row = dict(zip(_ROW, r))
        out.append((row, row["hash"] == _chain_hash(row["prev_hash"], row, key)))
    return out


def link(row: dict) -> tuple[str, str]:
    """The beginnings of two hashes: its own and that of the row before it. Of a row that was gone,
    those that it had."""
    if row["event"] == RESTORED:
        own, _, before = (row["object"] or "").partition(" after ")
        return own, before
    return (row["hash"] or "")[:16], (row.get("prev_hash") or "")[:16]


def in_order(c, rows: list[dict], events) -> list[dict]:
    """Rows of the log that can be relied on, those of these events, by the time that was signed
    with them; place: (time, number). The number itself is not signed. Somebody could copy or move
    an old row to the end, say the one that once made an account, and what has ended since would be
    in force again. Each signed row counts once, and one that was gone where it stood (again: True;
    stands: the number of the row that says so). A time that is still to come does not count. The
    clocks of two computers may differ: what the chain shows goes before the times, and place is
    then that of the row it comes after, with its own number behind it (c: to look at the chain;
    None: there is no key to check it with)."""
    now, out, seen = _utc_now(), [], set()
    stood = {link(r)[0]: _was(r["detail"]).get("log_id") for r in rows if r["event"] == RESTORED}
    for row in sorted(rows, key=lambda r: r["log_id"]):
        own, again, n = link(row)[0], row["event"] == RESTORED, row["log_id"]
        if own and (own in seen or not again and stood.get(own, n) != n):
            continue                             # a copy, or not where a computer has seen it
        seen.add(own)
        row = {**row, **(_was(row["detail"]) if again else {}), "again": again, "stands": n,
               "own": own}
        if row["event"] in events:
            out.append(row)
    out.sort(key=lambda r: r["log_id"])
    after = now
    for row in reversed(out):
        after = row["at"] if row["at"] <= now else after
        row["place"] = after, row["log_id"]
    early = []                                   # [(one that stands before it, one with less time)]
    for number in ("log_id", "stands"):
        top = {"place": NOWHERE}
        for row in sorted(out, key=lambda r: r[number]):
            if row["place"] > top["place"]:
                top = row
            elif not row["again"] or number == "log_id":
                early.append((top, row))
    if c and early:                              # hardly ever
        first, last = min(b["place"] for _, b in early), max(a["place"] for a, _ in early)
        pairs = _following(c, [r for r in out if first <= r["place"] <= last], rows)
        while early := [(a["place"], b) for a, b in pairs if b["place"] < a["place"]]:
            for place, b in early:
                same = len(place) > 2 and place[-1] < b["log_id"]
                b["place"] = (*place[:-1 if same else None], b["log_id"])
    return sorted(out, key=lambda r: r["place"])


def _following(c, some: list[dict], rows: list[dict]) -> list[tuple[dict, dict]]:
    """[(a, b)] of some rows from in_order: b was written when a was there, by the chain, and none
    of the others in between. A row that tells of one that was gone (rows: with all of these) comes
    after that one as well as after the one before it. The chain ends at an altered row."""
    numbers = [n for r in some for n in (r["log_id"], r["stands"])]
    after = {link(r)[0]: [link(r)[1]] for r in rows if r["event"] == RESTORED}
    for r, sure in _rows(c, "log_id BETWEEN ? AND ?", (min(numbers), max(numbers))):
        if sure:
            after[r["hash"][:16]] = [(r["prev_hash"] or "")[:16]] + [link(r)[0]] * (
                r["event"] == RESTORED)
    those, out = {r["own"]: r for r in some if r["own"]}, []
    for b in some:
        todo, met = [*after.get(b["own"], ())], set()
        while todo:
            x = todo.pop()
            if x in those:
                out.append((those[x], b))
            elif x not in met:
                todo += after.get(x, ())
            met.add(x)
    return out


def once(rows: list[dict]) -> list[dict]:
    """rows: from in_order, all signed with the key in use. What an earlier version had not kept is
    carried over one time. If it was done again, an older file had been put back, and a computer
    that did not know better has opened it: what came in between counts."""
    seen, out = set(), []
    for r in rows:
        if r["event"] in CARRIED:
            about = r["event"], r["eng_key"], (
                _told(r)[0] if r["event"] == CARRIED[0] else r["object"])
            if about in seen:
                continue
            seen.add(about)
        out.append(r)
    return out


def spoilt(rows: list[tuple[dict, bool]], about, anew) -> set:
    """Whom (about) altered rows tell of. What stood there may have ended or lowered something, so
    nothing holds until one of the events anew says it again, or a computer that has seen the row
    adds it as it was (logcopy.py). A row of another key counts as not there."""
    ours, again, last, seen = protect.keys().fingerprint, set(), {}, set()
    for row, sure in rows:
        if sure and row["event"] == RESTORED:
            again.add(_was(row["detail"]).get("log_id"))
        elif sure and row["event"] in anew and row["hash"] not in seen:
            last[about(row)] = row["log_id"]
        seen.add(row["hash"])
    return {about(row) for row, sure in rows if not sure and row["key_id"] == ours
            and row["event"] != RESTORED and row["log_id"] not in again
            and row["log_id"] > last.get(about(row), 0)}


def _told(row: dict) -> tuple[str, str | None, bool | None]:
    """(account, role, active) as a row tells it; None: it does not say."""
    event, detail = row["event"], str(row["detail"] or "")
    if event in CREATED:
        m = re.fullmatch(r"(\S+) \((\w+)\)(, inactive)?", detail)
        return (m[1], m[2], not m[3]) if m else (detail, None, None)
    if event == "role changed":
        name, _, role = detail.partition(" -> ")
        return name, role, None
    return detail, None, STATE[event]


def accounts_said(c, only: str = "", checked: bool = True
                  ) -> dict[str, tuple[str | None, bool | None]]:
    """{account: (role, active)} by the signed rows. None: none of them says so. Those that tell of
    the account were altered then, or are from before V4.5 or of a key that was lost
    (_accounts_due). An account that is not in here was not made with the program: it has always
    noted new ones. checked=False: by all rows, when the key is lost and nobody can check any."""
    rows = _rows(c, f"event IN ({', '.join('?' * len(ACCOUNT))}) AND substr(detail, 1, ?)=? OR "
                    "event=?", (*ACCOUNT, len(only), only, RESTORED), checked)
    out: dict = {_told(row)[0]: (None, None) for row, _sure in rows if row["event"] != RESTORED}
    told = in_order(checked and c, [r for r, sure in rows if sure or not checked], ACCOUNT)
    for row in once(told) if checked else told:
        name, role, active = _told(row)
        was = out.get(name, (None, None))
        out[name] = role or was[0], was[1] if active is None else active
    return out | dict.fromkeys(spoilt(rows, lambda r: _told(r)[0], CREATED) if checked else (),
                               (None, None))


def lowest(*roles: str) -> str:
    """One that somebody made up counts as the lowest there is."""
    return min((r if r in ROLES else ROLES[0] for r in roles), key=ROLES.index)


def accounts(c) -> dict[str, tuple[str, bool]]:
    """{account: (role, active)}: what each may do now, the lower of what the table and the signed
    log say. One that no signed row proves is not in use."""
    said, out = accounts_said(c), {}
    for u, role, active in c.execute("SELECT username, role, active FROM users ORDER BY username"
                                     ).fetchall():
        by_log = said.get(u, (None, None))
        out[u] = lowest(role, by_log[0] or role), bool(active and all(by_log))
    return out


def admins(c) -> set[str]:
    return {u for u, x in accounts(c).items() if x == ("Admin", True)}


def _mark(stored: str, salt: str) -> str:
    """For the log: which password record an account has. It says nothing about the password."""
    return "#" + hmac.new(protect.log_key(), f"password record {salt} {stored}".encode(),
                          hashlib.sha256).hexdigest()[:8]


def _noted(row: dict) -> tuple[str, str]:
    """(account, mark of its password record) as a row of PASSWORD tells it; "": without a mark, as
    the versions before V6.1 wrote it."""
    event, detail, obj = row["event"], str(row["detail"] or ""), str(row["object"] or "")
    who, mark = {"sign-in": (row["username"], obj), "password changed": (row["username"], detail),
                 "password reset": (detail, obj),
                 "personal key created": (row["username"], detail.rpartition(" ")[2])}.get(
        event) or (_told(row)[0], obj)
    return who or "", mark if mark.startswith("#") else ""


def _record(c, username: str, stored: str, salt: str) -> str:
    """Is this the password record that the log has noted last? Each sign-in and each new password
    notes it. "": yes, or a version before V6.1 has set the password, then nobody can say; only
    that it is none of those noted earlier. "other": no. "earlier": no, but it was the right one
    before, and of what came after it only rows tell that were gone, altered or are out of their
    order: an older file may have been put back. A computer that does not know better takes such a
    password, so a sign-in with an earlier one says nothing, unless the program knew it all."""
    rows = [(row, sure) for row, sure in _rows(
        c, f"event IN ({', '.join('?' * len(PASSWORD))}) AND (username=? OR detail=? OR "
           "substr(detail, 1, ?)=?) OR event=?",
        (*PASSWORD, username, username, len(username) + 2, f"{username} (", RESTORED))]
    good = [r for r, sure in rows if sure and (r["event"] == RESTORED or _noted(r)[0] == username)]
    told, marks = [], [""]
    for row in once(in_order(c, good, PASSWORD)):
        who, mark = _noted(row)
        if who == username and (row["event"] != "sign-in" or mark and (
                mark == marks[-1] or not marks[-1] and mark not in marks
                or _following(c, [told[-1], row], good))):
            told.append(row)
            marks.append(mark)
    if not told:                                 # none is left that can be checked?
        return "other" if any(not sure and row["hash"] and row["event"] != RESTORED
                              and _noted(row)[0] == username for row, sure in rows) else ""
    now, last = _mark(stored, salt), told[-1]
    if marks[-1] == now or not marks[-1] and now not in marks:
        return "earlier" if username in spoilt(rows, lambda r: _noted(r)[0], PASSWORD) else ""
    in_place = not last["again"] and last["log_id"] == max(
        row["log_id"] for row in told if not row["again"])
    return "earlier" if now in marks and not in_place else "other"


# ----------------------------------------------------------------- V6.1: what is carried over
# What an earlier version has not kept is noted once, by the program itself: the role and the
# password record of each account, and who may open an engagement (V5.7). It then signs what stands
# in the tables. So only if the log is complete and shows that an earlier version was at work, or
# else whoever spoils a row, or deletes a table, would have their own version of it signed. The time
# of a row is signed with it: what is from before the day on which V6.1 came out (UTC), an earlier
# one has written.
V61 = "2026-12-29"


def _of_a_lost_key(log: dict) -> set[int] | None:
    """log: from walk(). The rows of a key that was lost: all in front of the first one of the key
    in use. None if anything else is wrong with the log. Where they do not name their key, nobody
    can tell them from altered ones: it is not a reason to shut everybody out, and the accounts
    are to be checked again anyway (access.past_the_program)."""
    unnamed = {p["log_id"] for p in log["problems"] if p["problem"] == UNNAMED}
    lost, first = unnamed | {*log["unchecked"]}, log["first"] or 0
    other = log["restored"] or [p for p in log["problems"] if p["problem"] != UNNAMED]
    return None if other or any(i > first for i in lost) else lost


def _accounts_due(c) -> list[tuple[str, str, bool, str]]:
    """[(account, role, active, mark)]: of which no signed row tells, because the log was not
    signed when they were made (before V4.5) or its key was replaced since; or of whose password
    none tells (before V6.1)."""
    rows = c.execute("SELECT log_id, event, hash, coalesce(object, '') FROM access_log WHERE event "
                     "IN ('key created', 'user created', 'account carried over')").fetchall()
    key = max((i for i, event, *_ in rows if event == "key created"), default=0)
    if any(event == "account carried over" and i > key for i, event, *_ in rows) or not (
            key or any(not h or not mark.startswith("#") for _i, _event, h, mark in rows)):
        return []
    log, said = walk(c), accounts_said(c)
    if (lost := _of_a_lost_key(log)) is None:
        return []
    event, at = c.execute("SELECT event, at FROM access_log WHERE log_id=?", (log["first"],)
                          ).fetchone() or ("", "")
    old = at < V61 or (event == "key created" if lost else event != "user created")
    return [(u, *said[u], mark) if None not in said.get(u, (None,)) else (u, role, active, mark)
            for u, role, active, mark in _both_say(c) if old or None not in said.get(u, (None,))]


def _both_say(c) -> list[tuple[str, str, bool, str]]:
    """[(account, role, active, mark)]: the lower of what the table and the rows say, when nobody
    can check these. One that no row tells of is left out."""
    told = accounts_said(c, checked=False)
    return [(u, lowest(role, told[u][0] or role), bool(active and told[u][1]), _mark(stored, salt))
            for u, role, active, stored, salt in c.execute(
                "SELECT username, role, active, password_hash, salt FROM users ORDER BY username")
            if u in told]


def _members_due(c) -> list[tuple[int, str, str, str]]:
    """[(engagement, person, role, why)]. A workspace from before V5.7: everybody with an account
    keeps what they could open, until it is reviewed (access.py). Later on, an engagement that an
    older version has made in a shared folder: whoever made it, or else the administrators. Every
    version has noted new engagements: one that no row tells of was cut out of the log, and is
    given to nobody by itself."""
    first = not _has_members(c)
    keys = [k for (k,) in c.execute("SELECT eng_key FROM engagements e" + (
        "" if first else " WHERE NOT EXISTS (SELECT 1 FROM engagement_members m WHERE "
                         "m.eng_key=e.eng_key)"))]
    told = {k for (k,) in c.execute(f"SELECT DISTINCT eng_key FROM access_log WHERE event IN "
                                    f"({', '.join('?' * len(MEMBER))})", MEMBER)} if keys else ()
    keys = [] if first and told else [k for k in keys if k not in told]
    able = {u: role for u, (role, active) in accounts(c).items() if active} if keys else {}
    if not able:                         # before the first account there is nobody to give it to
        return []
    log = walk(c)
    lost = _of_a_lost_key(log)
    if lost is None or lost and c.execute(
            "SELECT at FROM access_log WHERE log_id=?", (log["first"],)).fetchone()[0] >= V61:
        return []
    made = {}                            # before V5.7 the number stood in the text only
    for by, event, text, k in c.execute(
            "SELECT username, event, detail, eng_key FROM access_log WHERE event IN ('engagement "
            "created', 'engagement registered')"):
        made[k or int((re.match(r"\d+", text or "") or [0])[0])] = (
            by if event == "engagement created" else None), not k
    return [(k, u, project_role(role), "from before V5.7" if first else "made by an older version")
            for k, (by, old) in made.items() if k in keys for u, role in able.items()
            if u == by or first and old or by not in able and role == "Admin" and (old or not by)]


def _carry_over(c, accounts_too: list | None = None) -> None:
    import access
    noted = _accounts_due(c) if accounts_too is None else accounts_too
    for u, role, active, mark in noted:
        append_log(c, "system", "account carried over",
                   f"{u} ({role})" + ", inactive" * (not active), obj=mark)
    due = _members_due(c)                # as long as there is no table it is before V5.7
    c.execute(MEMBERS)
    c.execute(ONE_IN_FORCE)
    if noted:                            # what rows of a lost key say of members
        access.note_again(c)
    for key, u, role, why in due:
        add_member(c, key, u, role, "system", kind="carried")
        append_log(c, "system", "access carried over", f"{role}: {why}", eng_key=key, obj=u)


def other_key(home: str, local: str | None = None) -> str | None:
    """V6.1: the log is signed, but no row of it with the key in use: then nobody's role can be
    checked. The fingerprint of the key that has signed it, "" if it is not known. None: the key
    fits, or there is nothing to compare. local: as for Registry; if this computer has seen rows
    here that the key has signed, it is the right one, and they will be added again."""
    import logcopy
    used = protect._used_before(home)
    if used is None:
        return None
    with closing(sqlite3.connect(os.path.join(home, protect.REGISTRY))) as c:
        def fits(which=""):
            return any(sure for _row, sure in _rows(c, which + "hash IS NOT NULL"))
        newest = "log_id>(SELECT MAX(log_id) FROM access_log)-20 AND "      # nearly always enough
        return None if fits(newest) or logcopy.knows_key(local) or fits() else used


_wrong_admin: dict[str, tuple[int, float]] = {}      # workspace -> wrong ones in a row, the last


def is_admin(home: str, username: str, password: str) -> bool:
    """For the page that replaces a lost key: without a key nothing can be signed, so there is no
    Registry to ask yet. Table and log must both call them an administrator, and the program itself
    remembers the wrong ones, for as long as it runs. Locked: see FREE_TRIES."""
    username = (username or "").strip().lower()
    with closing(sqlite3.connect(os.path.join(home, protect.REGISTRY))) as c:
        row = c.execute("SELECT password_hash, salt FROM users WHERE username=? AND active=1 AND "
                        "role='Admin'", (username,)).fetchone()
        if accounts_said(c, username, checked=False).get(username) != ("Admin", True):
            row = None                               # nobody can check the log, but it was written
    with _TRYING:
        n, last = _wrong_admin.get(home, (0, 0.0))
        _wait_after(n, time.monotonic() - last)
        ok = bool(row) and _password_ok(password, *row)
        _wrong_admin[home] = (0, 0.0) if ok else (n + 1, time.monotonic())
    return ok


def _utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def can(role: str | None, action: str) -> bool:
    return action in PERMISSIONS.get(role or "", set())


def _own_only(path: str) -> None:
    """V6.1: others who use this computer have accounts of their own on it, and with the usual
    rights they could read the files of a workspace. (On Windows the user's folder is closed.)"""
    with suppress(OSError):
        if os.name == "posix" and os.stat(path).st_mode & 0o077:
            os.chmod(path, 0o700 if os.path.isdir(path) else 0o600)


def walk(c) -> dict:
    """
    Walk the chain. Rows written before V4.5 have no hash and are counted
    as unchained; after the first chained row every row must link to the
    one before and match its HMAC. Rows cut off at the end leave no gap in
    the chain, but one in the numbers: SQLite gives each number once and
    remembers the last (V6.1). Somebody may set that right as well, or put
    the whole file back: for that each computer has a copy (logcopy.py).
    A row signed with another key cannot be checked and counts as neither
    intact nor altered ("unchecked", its number). A row names its key since
    V5.6.3; if none of the older ones fits, that is another key, not an edit
    of them all. places: where the rows stand that something is wrong with,
    as in_order has it; one whose time proves nothing stands at the next
    one that is sound.
    """
    rows = c.execute(f"SELECT log_id, {', '.join(LOG_FIELDS)}, prev_hash, hash, key_id "
                     "FROM access_log ORDER BY log_id").fetchall()
    legacy, checked, unchecked, prev, problems = 0, 0, [], None, []
    ours, misfits, old_fits, first = protect.keys().fingerprint, [], False, None
    altered, restored, numbers, sound = [], [], {}, {}
    key, last = protect.log_key(), 0     # once: looking for its file took most of the time
    for r in rows:
        row = dict(zip(["log_id", *LOG_FIELDS, "prev_hash", "hash", "key_id"], r))
        gone, last = row["log_id"] - last - 1, row["log_id"]
        if row["hash"] is None:
            if prev is None:
                legacy += 1
            if prev is not None or gone > 0:
                problems.append({"log_id": row["log_id"], "problem": "插入了未签名的记录"
                                 if prev is not None else f"前面少了 {gone} 条记录"})
            continue
        fits = row["hash"] == _chain_hash(row["prev_hash"], row, key)
        if fits and row["hash"] in numbers:
            problems.append({"log_id": row["log_id"],
                             "problem": f"与第 {numbers[row['hash']]} 条相同（被复制到这里）"})
        elif prev is not None and row["prev_hash"] != prev:
            problems.append({"log_id": row["log_id"],
                             "problem": "与上一条记录接不上（前面的记录被删除或改动）"})
        elif prev is None and row["prev_hash"] not in ("", None):
            problems.append({"log_id": row["log_id"], "problem": "链的第一条记录之前有记录被删除"})
        elif gone > 0:
            problems.append({"log_id": row["log_id"],
                             "problem": f"前面少了 {gone} 条记录（当时的末尾被删除）"})
        numbers.setdefault(row["hash"], row["log_id"])
        if not fits:
            misfits.append(row)
        else:
            sound[row["log_id"]] = row["at"]
            first = row["log_id"] if first is None else first
            old_fits = old_fits or not row["key_id"]
            if row["event"] == RESTORED:
                restored.append({"log_id": row["log_id"], "at": row["at"],
                                 "event": _was(row["detail"]).get("event", "")})
        prev = row["hash"]
        checked += 1
    for row in misfits:
        foreign = row["key_id"] != ours if row["key_id"] else not old_fits
        if foreign:
            unchecked.append(row["log_id"])
        else:
            altered.append(row["log_id"])
            problems.append({"log_id": row["log_id"],
                             "problem": "记录内容被改动" if row["key_id"] else UNNAMED})
    given = c.execute("SELECT seq FROM sqlite_sequence WHERE name='access_log'").fetchone()
    if given and given[0] > last:
        problems.append({"log_id": last + 1, "problem": f"末尾少了 {given[0] - last} 条记录"})
    odd, now, after = {p["log_id"] for p in problems} | {*unchecked}, _utc_now(), "9"
    odd |= {x["log_id"] for x in restored}
    places = {last + 1: (after, last + 1)}
    for i in reversed([r[0] for r in rows]) if odd else ():
        after = min(sound[i], now) if i in sound else after
        if i in odd:
            places[i] = after, i
    return {"rows": len(rows), "legacy": legacy, "checked": checked - len(unchecked),
            "unchecked": unchecked, "ok": not problems and not unchecked, "head": prev,
            "first": first,              # the first row signed with the present key
            "altered": altered,          # without those that only do not follow on
            "restored": restored,        # V6.1: were gone, and what stood in them: logcopy.py
            "places": places,
            "problems": sorted(problems, key=lambda p: p["log_id"])}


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
        if not self.team:
            _own_only(self.eng_dir)
            _own_only(self.path)
        if self.local:                                                                   # V6.1
            import logcopy
            logcopy.keep(self)
        with self._con() as c:
            due = not _has_members(c) or _accounts_due(c) or _members_due(c)
        if due:
            with self.write() as c:
                _carry_over(c)

    def _has_schema(self) -> bool:
        if not os.path.exists(self.path):
            return False
        with self._con() as c:
            have = {r[0] for r in c.execute("SELECT name FROM sqlite_master "
                                            "WHERE type='table'")}
            return {"users", "engagements", "access_log", "security_reviews",
                    "security_settings", "user_keys", "engagement_keys", "recovery_keys",
                    "exports", "incident_steps"} <= have and not _missing(c)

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
        """The whole log: see walk()."""
        with self._con() as c:
            return walk(c)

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
        low, high = IDLE_RANGE
        if key == "idle_minutes" and not (isinstance(value, int) and low <= value <= high):
            raise ValueError(f"锁定时间须为 {low} – {high} 分钟")
        old = self.security_settings().get(key)
        with self.write() as c:
            c.execute("INSERT OR REPLACE INTO security_settings (k, v) VALUES (?,?)",
                      (key, json.dumps(value, ensure_ascii=False)))
            append_log(c, by, "security setting changed", f"{key}: {old} -> {value}")

    # ------------------------------------------------------------- users
    @staticmethod
    def check_password(password: str, *names: str) -> None:
        """names: what somebody would try first here, such as the username."""
        if len(password or "") < MIN_PASSWORD_LENGTH:
            raise Weak(f"密码至少 {MIN_PASSWORD_LENGTH} 个字符",
                       f"Password must be at least {MIN_PASSWORD_LENGTH} characters")
        if why := guessed_first(password, names):
            raise Weak(*why)

    @classmethod
    def _check_new(cls, username: str, password: str, role: str) -> None:
        if not USERNAME.fullmatch(username or ""):
            raise ValueError("Username: 3-32 characters, lowercase letters, digits, . _ -")
        cls.check_password(password, username)
        if role not in ROLES:
            raise ValueError(f"Role must be one of {ROLES}")

    def has_users(self) -> bool:
        with self._con() as c:
            return c.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0

    def create_user(self, username: str, display_name: str, role: str,
                    password: str, by: str | None = None) -> None:
        username = (username or "").strip().lower()
        self._admin_only(by)
        self._check_new(username, password, role)
        made = hashed(password)
        if self.local and not self.has_users():          # V6.1: a new workspace, a new log
            import logcopy
            logcopy.begin(self.local)
        try:
            with self.write() as c:
                c.execute("INSERT INTO users (username, display_name, role) VALUES (?,?,?)",
                          (username, (display_name or username).strip(), role))
                store_password(c, username, made, own=(by or username) == username)
                append_log(c, by or username, "user created", f"{username} ({role})",
                           obj=_mark(*made))
        except sqlite3.IntegrityError:
            raise ValueError(f"User '{username}' already exists") from None

    def _tries(self, name: str) -> list[tuple[str, str]]:
        """(event, time) of what this name last did to get in, the newest first."""
        with self._con() as c:
            return c.execute(
                "SELECT event, at FROM access_log WHERE username=? AND event IN ('sign-in', "
                "'failed sign-in', 'password confirmed') OR event='password reset' AND detail=? "
                "ORDER BY log_id DESC LIMIT 50", (name, name)).fetchall()

    def _wait(self, name: str) -> int:
        """How many wrong passwords in a row there are, or Locked if the last was too recent."""
        wrong = [at for _e, at in takewhile(lambda r: r[0] == "failed sign-in", self._tries(name))]
        if wrong:
            now, last = (dt.datetime.fromisoformat(x) for x in (_utc_now(), wrong[0]))
            _wait_after(len(wrong), (now - last).total_seconds())
        return len(wrong)

    def _fits(self, password: str, row: tuple | None) -> bool:
        """Is this the password of the account (row: its hash and salt, None: no such account)?
        Every way of hashing that is in use here is gone through once, so that the time does not
        tell whether a name exists."""
        with self._con() as c:
            ways = {s.rpartition("$")[0] for (s,) in c.execute("SELECT password_hash FROM users")}
        own, ok = row and row[0].rpartition("$")[0], False
        for way in sorted(ways):
            if way == own:
                ok = _password_ok(password, *row)
            else:
                _password_ok(password, f"{way}$" * bool(way) + "0" * 64, "0" * 32)
        return ok

    def authenticate(self, username: str, password: str) -> dict | None:
        """The account, None if the name or the password is wrong. Locked: see FREE_TRIES.
        Changed: somebody has written into the account past the program."""
        username = (username or "").strip().lower()
        with self._con() as c:
            row = c.execute("SELECT username, display_name, role, password_hash, salt, "
                            "active FROM users WHERE username=?", (username,)).fetchone()
            said = accounts_said(c, username).get(username)      # for an unknown name just as long
        name = username if row else nobodys(username)
        closed = not row or not row[5] or said is not None and said[1] is False
        with _TRYING:
            self._wait(name)
            ok = self._fits(password, None if closed else row[3:5])
            if ok and (None in (said or (None,)) or self._replaced(username, *row[3:5])):
                raise self._refused(username)
            self.log(name, "sign-in" if ok else "failed sign-in",
                     obj=_mark(*row[3:5]) if ok else None)
        if not ok:
            return None
        return {"username": row[0], "display_name": row[1], "role": lowest(row[2], said[0])}

    def _refused(self, username: str) -> Changed:
        self.log(username, "sign-in refused", "the account differs from the signed log")
        with self._con() as c:
            return Changed(alone=not admins(c) - {username})

    def _replaced(self, username: str, stored: str, salt: str) -> bool:
        """Has somebody put another password record in? One that was right before does not open the
        account either, unless there is nobody who could set a new password: the only administrator
        of a workspace whose older file was put back, perhaps from a backup, is not shut out."""
        with self._con() as c:
            what, able = _record(c, username, stored, salt), admins(c)
            return what == "other" or what == "earlier" and (username not in able or any(
                not _record(c, u, *c.execute("SELECT password_hash, salt FROM users WHERE "
                                             "username=?", (u,)).fetchone())
                for u in able - {username}))

    def failed_before(self, username: str) -> tuple[int, str | None]:
        """Right after a sign-in: how many wrong passwords came before it, and when the last one
        did (UTC). The person knows whether these were their own."""
        wrong = list(takewhile(lambda r: r[0] == "failed sign-in", self._tries(username)[1:]))
        return len(wrong), wrong[0][1] if wrong else None

    def confirm(self, username: str, password: str, note: bool = True) -> bool:
        """Is it still this person? Asked again before their password or the encryption changes, and
        at the lock screen. A wrong answer counts like a failed sign-in, also for the wait: somebody
        may be trying at an open window."""
        with self._con() as c:
            row = c.execute("SELECT password_hash, salt FROM users WHERE username=? AND active=1",
                            (username,)).fetchone()
        with _TRYING:
            wrong = self._wait(username)
            ok = bool(row) and _password_ok(password, *row)
            if ok and self._replaced(username, *row):
                raise self._refused(username)
            if note and (wrong or not ok):
                self.log(username, "password confirmed" if ok else "failed sign-in",
                         "while signed in")
        return ok

    def user(self, username: str) -> dict | None:
        """The account as it is now, None if it is deactivated: whoever is signed in keeps no
        right that has been taken away meanwhile, and gets none that the log does not know."""
        with self._con() as c:
            row = c.execute("SELECT username, display_name, role, active FROM users WHERE "
                            "username=?", (username,)).fetchone()
            role, active = accounts_said(c, username).get(username, (None, None))
        if not row or not row[3] or not role or not active:
            return None
        return {"username": row[0], "display_name": row[1], "role": lowest(row[2], role)}

    def proved(self) -> dict[str, tuple[str, bool]]:
        """V6.1: {account: (role, active)}, what each may do: see accounts()."""
        with self._con() as c:
            return accounts(c)

    def in_use(self, username: str) -> bool:
        """V6.1: as the table has it. If user() says None all the same, the log says otherwise."""
        with self._con() as c:
            return bool(c.execute("SELECT 1 FROM users WHERE username=? AND active=1",
                                  (username,)).fetchone())

    def _admin_only(self, by: str | None) -> None:
        """The pages offer these things to administrators only. V6.1: asked again where they are
        done, so that a page that forgets to ask gives nothing away. by without an account is the
        program itself."""
        with self._con() as c:
            known = c.execute("SELECT 1 FROM users WHERE username=?", (by,)).fetchone()
        if known and (self.user(by) or {}).get("role") != "Admin":
            raise Said("只有管理员可以这样做", "Only an administrator can do this")

    def list_users(self) -> list[dict]:
        with self._con() as c:
            rows = c.execute("SELECT username, display_name, role, active, created_at "
                             "FROM users ORDER BY username").fetchall()
        return [dict(zip(["username", "display_name", "role", "active", "created_at"], r))
                for r in rows]

    def odd_accounts(self) -> list[dict]:
        """V6.1: accounts that the table has otherwise than the signed log. table, log: (role,
        active), None if there is no such account, or no row that proves it; password: from
        _record()."""
        out = []
        with self._con() as c:
            said = accounts_said(c)
            for u, role, active, stored, salt in c.execute(
                    "SELECT username, role, active, password_hash, salt FROM users "
                    "ORDER BY username").fetchall():
                there, by_log = (role, bool(active)), said.pop(u, None)
                known = None if None in (by_log or (None,)) else by_log
                other = _record(c, u, stored, salt) if stored else ""
                if other or known != there and (known or active):
                    out.append({"username": u, "table": there, "log": known, "password": other})
        return out + [{"username": u, "table": None, "log": x, "password": ""}
                      for u, x in said.items() if None not in x]

    def not_named_since(self, place: tuple[str, int]) -> dict[str, tuple[str, bool]]:
        """V6.1: {account: (role, active)} of those in use that no signed row has told of from this
        place on (in_order). If rows are missing there, one of them may have ended or lowered the
        account."""
        with self._con() as c:
            named = {_told(row)[0] for row in in_order(c, [row for row, sure in _rows(
                c, f"event IN ({', '.join('?' * (len(ACCOUNT) + 1))})", (*ACCOUNT, RESTORED))
                if sure], ACCOUNT) if row["place"] >= place}
            return {u: (role, True) for u, role in c.execute(
                "SELECT username, role FROM users WHERE active=1 ORDER BY username")
                if u not in named}

    def confirm_accounts(self, names: list[str], by: str) -> None:
        """V6.1: an administrator says that these accounts are right as the table has them. Their
        own somebody else confirms, unless there is no other administrator."""
        self._admin_only(by)
        with self.write() as c:
            rows = {u: (role, bool(active)) for u, role, active in c.execute(
                "SELECT username, role, active FROM users ORDER BY username")}
            said = accounts_said(c)
            names = [u for u in rows if u in names]
            if not names:
                raise Said("请至少选择一个账号", "Choose at least one account")
            if by in names and any(rows[u] == said.get(u) == ("Admin", True)
                                   for u in rows if u != by):
                raise Said("自己的账号须由另一位管理员确认",
                           "Another administrator has to confirm your own account")
            for u in names:
                append_log(c, by, "account confirmed",
                           f"{u} ({rows[u][0]})" + ", inactive" * (not rows[u][1]))

    def odd_settings(self) -> list[str]:
        """V6.1: settings that have another value than the signed log has noted last."""
        now, event = self.security_settings(), "security setting changed"
        with self._con() as c:
            rows = _rows(c, "event IN (?, ?)", (event, RESTORED))
            told = [r["detail"] for r in in_order(c, [r for r, sure in rows if sure], (event,))]
        unsure = [r["detail"] or "" for r, sure in rows if not sure and r["event"] == event]
        out = []
        for k, default in SECURITY_DEFAULTS.items():
            last = next((x for x in reversed(told) if x.startswith(f"{k}: ")), None)
            if last:
                fits = last.endswith(f" -> {now[k]}")
            else:                                    # rows of a lost key: nobody can say
                fits = now[k] == default or any(x.startswith(f"{k}: ") for x in unsure)
            if not fits:
                out.append(k)
        return out

    def key_replaced(self, by: str) -> None:
        """A new master key after the old one was lost: the rows so far cannot be checked any
        more, so accounts and members are noted anew (V6.1). Not simply as the tables have them:
        whoever has written into a table may have waited for this. An account gets the lower of
        what the table and the rows say, one that no row tells of nothing."""
        with self.write() as c:
            append_log(c, by, "key created", "the key file was missing")
            _carry_over(c, _both_say(c))

    def set_role(self, username: str, role: str, by: str) -> None:
        if role not in ROLES:
            raise ValueError(f"Role must be one of {ROLES}")
        self._admin_only(by)
        with self.write() as c:
            if role != "Admin" and not admins(c) - {username}:
                raise ValueError("At least one active Admin must remain")
            c.execute("UPDATE users SET role=? WHERE username=?", (role, username))
            append_log(c, by, "role changed", f"{username} -> {role}")

    def set_active(self, username: str, active: bool, by: str) -> None:
        self._admin_only(by)
        with self.write() as c:
            if not active and not admins(c) - {username}:
                raise ValueError("At least one active Admin must remain")
            c.execute("UPDATE users SET active=? WHERE username=?", (int(active), username))
            append_log(c, by, "user activated" if active else "user deactivated", username)

    def reset_password(self, username: str, password: str, by: str) -> None:
        """V5.8: only the old password opens the person's private key, so that key is lost. At
        the next sign-in they choose a password of their own and get a new key pair, which opens
        an engagement once a member has handed out its key (sealing.py)."""
        if by != username:
            self._admin_only(by)
        self.check_password(password, username)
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
            append_log(c, by, "password reset", username, obj=_mark(*made))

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
            own, active = accounts(c).get(by, ("", False))
            if active:                                   # V5.7: nobody else can open it yet
                role = project_role(own)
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
            _carry_over(c)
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
        with self.write() as c:
            c.execute("UPDATE engagements SET name=? WHERE eng_key=?", (name.strip(), eng_key))
            append_log(c, by, "engagement renamed", f"{eng_key}: {name}", eng_key=eng_key)

    def set_engagement_status(self, eng_key: int, status: str, by: str) -> None:
        if status not in ("Active", "Archived"):
            raise ValueError("Status must be Active or Archived")
        self._admin_only(by)
        with self.write() as c:
            c.execute("UPDATE engagements SET status=? WHERE eng_key=?", (status, eng_key))
            append_log(c, by, f"engagement {status.lower()}", str(eng_key), eng_key=eng_key)
