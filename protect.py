"""
protect.py - Sensitive data at rest (V4.5)
==========================================
What an engagement database holds about bank accounts and ID numbers, and
the original files the client sent, are protected so that a copy of the
database on its own (an e-mailed .db, a stray backup) does not disclose them.

Keys
  One 32-byte master key per workspace, from the environment variable
  AUDITSCOPE_MASTER_KEY (base64) or else the file auditscope.key in the
  workspace folder, created on first use with owner-only permissions. Once
  the workspace has used a key, a missing file is not replaced by a new one
  without being asked (V5.7): it may be on its way through OneDrive. Its
  keys are derived from it with HKDF-SHA256: one for tokens (HMAC-SHA256),
  one for encryption (AES-256-GCM), one that chains the access log, and two
  that tell exported files apart (V5.9, exports.py). The key never goes into
  a database; its fingerprint does, so a database is never mixed with tokens
  from another key.
  Losing the key loses the full numbers and the original files: back it up.
  With another key in use an engagement still opens; what needs its own key is
  refused with a reason (check_key), and the pages say so at the top (V5.6.3).

Tokens (engines/tokens.py)
  Account and certificate numbers in the bank tables are replaced by a token
  such as AC-3fa9c1d2e07b-1234 when they are stored. The full number is kept
  encrypted in the vault table and shown only through reveal(), which needs a
  reason and records who asked before it returns anything.

Original files
  source_blobs.content is stored as MAGIC + nonce + AES-GCM ciphertext.

Migration
  protect_db() converts a database written before V4.5: it tokenises the
  numbers, rewrites the keys saved reviews are filed under, encrypts the
  original files and then VACUUMs, so the old plaintext does not linger in
  free pages. It runs once per database (protect_meta.migrated).

A prototype's protection: in a OneDrive team folder the key file sits beside
the databases unless AUDITSCOPE_MASTER_KEY is set on each computer.
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import threading
from contextlib import closing

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from engines import tokens as T

HERE = os.path.dirname(os.path.abspath(__file__))
KEY_FILE = "auditscope.key"
KEY_ENV = "AUDITSCOPE_MASTER_KEY"
KEY_HEADER = "AUDITSCOPE-KEY-1"
REGISTRY = "auditscope_registry.db"      # beside the key; its log tells whether there was one
MAGIC = b"ASENC1"
BLOB_AAD = b"auditscope/source_blobs"
MIN_REASON = 4

# table -> column -> kind ("account" or "cert")
PROTECTED: dict[str, dict[str, str]] = {
    "bank_statements": {"account_number": "account"},
    "bank_txns": {"account_number": "account", "certificate": "cert",
                  "counterparty_account": "account", "counterparty_cert": "cert"},
    "bank_accounts": {"account_number": "account"},
    "bank_flags": {"account_number": "account"},
}
# keys of saved reviews that carry an account number: "{entity}|{rule}|{account}|..."
KEY_COLUMNS = [("bank_flags", "flag_key"), ("je_flag_reviews", "flag_key")]
TXN_FIELDS = {"account_number": "account", "certificate": "cert",
              "counterparty_account": "account", "counterparty_cert": "cert"}

_PERSON_ID = re.compile(r"^\d{17}[\dX]$")
_lock = threading.Lock()
_home: str | None = None
_cache: dict[tuple, "Keys"] = {}


class KeyMismatchError(ValueError):
    """The database was protected with a different master key. A ValueError, like every refusal
    that the pages show to the user."""


class KeyMissingError(ValueError):
    """The key file is gone from a workspace that has used one."""


class Keys:
    def __init__(self, master: bytes, source: str, path: str | None):
        if len(master) != 32:
            raise ValueError("The master key must be 32 bytes")
        self.source, self.path = source, path
        self.token_key = _derive(master, b"auditscope/token")
        self.aead = AESGCM(_derive(master, b"auditscope/encrypt"))
        self.log_key = _derive(master, b"auditscope/access-log")
        self.mark_key = _derive(master, b"auditscope/export-mark")            # V5.9
        self.trace_key = _derive(master, b"auditscope/export-content")
        self.fingerprint = hmac.new(self.token_key, b"fingerprint",
                                    hashlib.sha256).hexdigest()[:16]


def _derive(master: bytes, info: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=info).derive(master)


# ----------------------------------------------------------------- keys
def use_home(home: str | None) -> None:
    """The workspace whose key file to use (the app calls this once it knows)."""
    global _home
    _home = home


def key_path(home: str | None = None) -> str:
    return os.path.join(home or _home or os.environ.get("AUDITSCOPE_HOME") or HERE, KEY_FILE)


def _read_key_file(path: str) -> bytes:
    with open(path, encoding="ascii") as f:
        lines = [x.strip() for x in f.read().splitlines() if x.strip()]
    if len(lines) != 2 or lines[0] != KEY_HEADER:
        raise ValueError(f"{path} is not an AuditScope key file")
    return base64.urlsafe_b64decode(lines[1])


def _create_key_file(path: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return                                   # another process made it first
    with os.fdopen(fd, "w", encoding="ascii") as f:
        f.write(f"{KEY_HEADER}\n{base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()}\n")


def _used_before(folder: str) -> str | None:
    """The fingerprint of the key that signed the access log last ("" where the row does not name
    it, before V5.6.3), or None if this workspace has not used a key yet."""
    path = os.path.join(folder, REGISTRY)
    if not os.path.exists(path):
        return None
    with closing(sqlite3.connect(path)) as c:
        cols = {r[1] for r in c.execute("PRAGMA table_info(access_log)")}
        row = "hash" in cols and c.execute(
            f"SELECT {'key_id' if 'key_id' in cols else 'NULL'} FROM access_log "
            "WHERE hash IS NOT NULL ORDER BY log_id DESC LIMIT 1").fetchone()
    return (row[0] or "") if row else None


def lost_key(home: str | None = None) -> str | None:
    """The key file is missing although the workspace has used a key: the fingerprint of that key,
    "" if it is not known. None if nothing is missing."""
    path = key_path(home)
    if os.environ.get(KEY_ENV) or os.path.exists(path):
        return None
    return _used_before(os.path.dirname(path))


def new_key(home: str | None = None) -> None:
    """In place of a lost one; only when an administrator has asked for it."""
    _create_key_file(key_path(home))


def keys(home: str | None = None, create: bool = True) -> Keys:
    env = os.environ.get(KEY_ENV)
    if env:
        ck = ("env", env)
        if ck not in _cache:
            raw = base64.urlsafe_b64decode(env + "=" * (-len(env) % 4))
            _cache[ck] = Keys(raw, "env", None)
        return _cache[ck]
    path = key_path(home)
    with _lock:
        if not os.path.exists(path):
            if not create:
                raise FileNotFoundError(path)
            if _used_before(os.path.dirname(path)) is not None:
                raise KeyMissingError(f"找不到密钥文件 {path}。这个工作区已经用过密钥，不会自动新建，"
                                      "请放回原来的文件")
            _create_key_file(path)
        ck = ("file", os.path.realpath(path), os.path.getmtime(path))
        if ck not in _cache:
            _cache[ck] = Keys(_read_key_file(path), "file", path)
        return _cache[ck]


def log_key() -> bytes:
    """The HMAC key that chains the access log (registry.py)."""
    return keys().log_key


def key_info(home: str | None = None) -> dict:
    """Where the key comes from, without creating one."""
    if os.environ.get(KEY_ENV):
        k = keys()
        return {"source": "env", "path": None, "fingerprint": k.fingerprint, "exists": True}
    path = key_path(home)
    if not os.path.exists(path):
        return {"source": "file", "path": path, "fingerprint": None, "exists": False}
    k = keys(home, create=False)
    mode = os.stat(path).st_mode & 0o777
    return {"source": "file", "path": path, "fingerprint": k.fingerprint, "exists": True,
            "owner_only": mode & 0o077 == 0}


# ----------------------------------------------------------------- tokens
def _norm(value) -> str:
    return re.sub(r"[\s\-]", "", str(value)).upper()


def token(value, kind: str, k: Keys | None = None):
    """The token for a number (None and '' pass through, tokens are returned as they are)."""
    if value is None or str(value).strip() == "":
        return value
    s = _norm(value)
    if T.is_token(s) or T.is_token(str(value)):
        return str(value)
    k = k or keys()
    if kind == "account":
        prefix, domain = "AC", "account"
    elif kind == "cert":
        prefix, domain = ("ID" if _PERSON_ID.match(s) else "CD"), "cert"
    else:
        raise ValueError(f"Unknown kind {kind}")
    h = hmac.new(k.token_key, f"{domain}|{s}".encode(), hashlib.sha256).hexdigest()[:12]
    return f"{prefix}-{h}-{re.sub(r'[^0-9A-Z]', '', s)[-4:] or '0'}"


def as_token(value, kind: str = "account"):
    """For look-ups: callers may pass the number or its token."""
    return token(value, kind) if value not in (None, "") else value


def _own_key(c) -> str | None:
    row = c.execute("SELECT v FROM protect_meta WHERE k='fingerprint'").fetchone()
    return row[0] if row else None


def other_key(c) -> str | None:
    """The fingerprint of the key this database belongs to, unless it is the one in use."""
    own = _own_key(c)
    return own if own and own != keys().fingerprint else None


def check_key(c, k: Keys | None = None, bind: bool = False) -> None:
    """Refuses a database of another key. bind: what is protected or signed first ties the
    database to the key in use."""
    k, own = k or keys(), _own_key(c)
    if own and own != k.fingerprint:
        raise KeyMismatchError(
            f"该项目由另一把密钥保护（密钥指纹：项目 {own[:8]}，当前 {k.fingerprint[:8]}），"
            "请先放回原来的 auditscope.key 或 AUDITSCOPE_MASTER_KEY")
    if bind and not own:
        c.execute("INSERT INTO protect_meta (k, v) VALUES ('fingerprint', ?)", (k.fingerprint,))


def trace_key(c, create: bool = False) -> bytes | None:
    """V5.9: for the fingerprints of what is exported from this engagement. They lie in the
    workspace folder, where a colleague who is no member could try out guesses about a client's
    figures if this key did not lie in here. create: not in a read-only copy, or each copy would
    have a key that nobody finds again. New engagements have one from the start."""
    row = c.execute("SELECT v FROM protect_meta WHERE k='trace_key'").fetchone()
    if not row and create:
        c.execute("INSERT OR IGNORE INTO protect_meta (k, v) VALUES ('trace_key', ?)",
                  (secrets.token_hex(32),))
        c.commit()
        return trace_key(c)
    return bytes.fromhex(row[0]) if row else None


def key_file_for(fingerprint: str, home: str | None = None) -> str | None:
    """The file in the workspace folder that holds this key, whatever its name: after a conflict
    OneDrive keeps both files and renames one."""
    folder = os.path.dirname(key_path(home))
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name)
        try:                                     # a Keynote file ends in .key as well
            if ".key" in name and os.path.getsize(path) < 1000 and Keys(
                    _read_key_file(path), "file", path).fingerprint == fingerprint:
                return path
        except (ValueError, OSError):
            continue
    return None


def _decrypt(k: Keys, blob: bytes, aad: bytes, what: str) -> bytes:
    """After check_key: the key fits, so a failure means this is not what was written."""
    try:
        return k.aead.decrypt(blob[:12], blob[12:], aad)
    except InvalidTag:
        raise ValueError(f"{what}已损坏或被改动，无法解密") from None


def _vault_put(c, tok: str, value: str, k: Keys) -> None:
    if c.execute("SELECT 1 FROM vault WHERE token=?", (tok,)).fetchone():
        return
    nonce = secrets.token_bytes(12)
    ct = k.aead.encrypt(nonce, str(value).encode("utf-8"), tok.encode())
    c.execute("INSERT INTO vault (token, kind, ciphertext, created_at) VALUES (?,?,?,?)",
              (tok, T.kind(tok), nonce + ct, _now()))


def protect_value(c, value, kind: str, k: Keys | None = None):
    """Tokenise one number and keep the number in the vault."""
    if value is None or str(value).strip() == "" or T.is_token(str(value)):
        return value
    k = k or keys()
    check_key(c, k, bind=True)
    tok = token(value, kind, k)
    _vault_put(c, tok, _norm(value), k)
    return tok


def protect_txn(c, t: dict, k: Keys | None = None) -> dict:
    """A parsed bank transaction with its numbers tokenised."""
    k = k or keys()
    out = dict(t)
    for f, kind in TXN_FIELDS.items():
        if out.get(f):
            out[f] = protect_value(c, out[f], kind, k)
    return out


def reveal(c, tok: str, *, by: str, reason: str, audit) -> str:
    """
    The full number behind a token. audit(by, token, reason) is called first
    and must succeed: nothing is shown that was not recorded.
    """
    reason = (reason or "").strip()
    if len(reason) < MIN_REASON:
        raise ValueError(f"请说明查看完整号码的理由（至少 {MIN_REASON} 个字）")
    row = c.execute("SELECT ciphertext FROM vault WHERE token=?", (tok,)).fetchone()
    if not row:
        raise ValueError("保管库中没有这个号码")
    k = keys()
    check_key(c, k)
    audit(by, tok, reason)
    return _decrypt(k, row[0], tok.encode(), "保管库中的号码").decode("utf-8")


# ----------------------------------------------------------------- files
def seal_blob(c, content: bytes, k: Keys | None = None) -> bytes:
    k = k or keys()
    check_key(c, k, bind=True)
    nonce = secrets.token_bytes(12)
    return MAGIC + nonce + k.aead.encrypt(nonce, content, BLOB_AAD)


def open_blob(content: bytes, k: Keys | None = None) -> bytes:
    if not is_sealed(content):
        return content                               # stored before V4.5
    return _decrypt(k or keys(), content[len(MAGIC):], BLOB_AAD, "原始文件")


def is_sealed(content) -> bool:
    return isinstance(content, (bytes, bytearray, memoryview)) and bytes(content[:len(MAGIC)]) == MAGIC


# ----------------------------------------------------------------- migration
def _rewrite_key(key: str, plain_to_token: dict[str, str]) -> str:
    parts = key.split("|")
    return "|".join(plain_to_token.get(p, p) for p in parts)


def _has_table(c, name: str) -> bool:
    return bool(c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                          (name,)).fetchone())


def plaintext_counts(c) -> dict:
    """How many values and files in this database are not yet protected."""
    out = {}
    for table, cols in PROTECTED.items():
        if not _has_table(c, table):
            continue
        for col in cols:
            vals = [r[0] for r in c.execute(
                f"SELECT DISTINCT {col} FROM {table} WHERE {col} IS NOT NULL AND {col}<>''")]
            n = sum(1 for v in vals if not T.is_token(str(v)))
            if n:
                out[f"{table}.{col}"] = n
    if _has_table(c, "source_blobs"):
        n = c.execute("SELECT COUNT(*) FROM source_blobs WHERE substr(content, 1, ?) <> ?",
                      (len(MAGIC), MAGIC)).fetchone()[0]
        if n:
            out["source_blobs.content"] = n
    return out


def protect_db(c, by: str = "system", force: bool = False) -> dict | None:
    """
    Protect what a database written before V4.5 holds in plaintext. Returns
    {"values": n, "files": m} when it changed something, None otherwise.
    The connection must not be inside a transaction the caller still needs:
    the database is committed and VACUUMed.
    """
    if not _has_table(c, "protect_meta"):
        return None
    if not force and c.execute("SELECT 1 FROM protect_meta WHERE k='migrated'").fetchone():
        return None
    todo = plaintext_counts(c)
    if not todo:
        c.execute("INSERT OR REPLACE INTO protect_meta (k, v) VALUES ('migrated', ?)", (_now(),))
        c.commit()
        return None
    k = keys()
    check_key(c, k, bind=True)
    mapping: dict[str, str] = {}
    n_values = 0
    for table, cols in PROTECTED.items():
        if not _has_table(c, table):
            continue
        for col, kind in cols.items():
            vals = [r[0] for r in c.execute(
                f"SELECT DISTINCT {col} FROM {table} WHERE {col} IS NOT NULL AND {col}<>''")]
            for v in vals:
                if T.is_token(str(v)):
                    continue
                tok = protect_value(c, v, kind, k)
                c.execute(f"UPDATE {table} SET {col}=? WHERE {col}=?", (tok, v))
                if kind == "account":
                    mapping[str(v)] = tok
                n_values += 1
    for table, col in KEY_COLUMNS:
        if not _has_table(c, table) or not mapping:
            continue
        for (old,) in c.execute(f"SELECT {col} FROM {table}").fetchall():
            new = _rewrite_key(old or "", mapping)
            if old and new != old:
                c.execute(f"UPDATE {table} SET {col}=? WHERE {col}=?", (new, old))
    n_files = 0
    for fid, content in c.execute("SELECT file_id, content FROM source_blobs").fetchall():
        if content is not None and not is_sealed(content):
            c.execute("UPDATE source_blobs SET content=? WHERE file_id=?",
                      (seal_blob(c, bytes(content), k), fid))
            n_files += 1
    note = f"数据保护迁移：{n_values} 个账号或证件号改为令牌（原值加密保存），{n_files} 个原始文件加密"
    if _has_table(c, "review_logs"):
        for (eid,) in c.execute("SELECT engagement_id FROM engagements").fetchall() or [(None,)]:
            c.execute("INSERT INTO review_logs (engagement_id, object_type, object_key, "
                      "from_status, to_status, note, changed_by) VALUES (?,?,?,?,?,?,?)",
                      (eid, "data_protection", "V4.5", "plaintext", "protected", note, by))
    c.execute("INSERT OR REPLACE INTO protect_meta (k, v) VALUES ('migrated', ?)", (_now(),))
    c.commit()
    c.execute("VACUUM")                          # old plaintext must not stay in free pages
    return {"values": n_values, "files": n_files}


def _now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")
