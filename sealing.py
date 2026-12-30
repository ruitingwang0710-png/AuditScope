"""
sealing.py - Engagement files in a team folder, encrypted for their members (V5.8)
==================================================================================
Since V5.7 the program opens an engagement for its members only. The file in the team folder was
still an ordinary database: whoever has the folder could read it with another tool. Once an
administrator has switched encryption on (module 14), only a member's key opens it.

  person     Every account has a key: 32 random bytes that give two key pairs, one that opens what
             is encrypted for it (X25519) and one that signs (Ed25519). It is stored encrypted
             with the person's password (scrypt, AES-256-GCM) and is open only in the memory of
             their session. So the password must be known to nobody else: one that an
             administrator has set is good for one sign-in, then the person chooses their own.
  file       Every save encrypts the whole database with a new random key (AES-256-GCM). The key
             goes into the file once for each member, encrypted with their public key (an
             "envelope"). Whoever is no member any more gets none: from the next save on their
             key opens nothing. The file has a number, and the signature of whoever saved it.
  recovery   One more envelope, for a key that is in no folder but in a file, if they like in two
             parts with two people. For the day when everybody has forgotten their password, and
             for emergency access.

Who is on the list is decided by administrators and reviewers (access.py). A key that is not in
the file yet - of a new member, of somebody whose password was reset, a new recovery key - gets in
only when somebody who can open the file hands the file's key out (Box.give), and signs whom they
let in. These signatures stay in the file: a line from whoever encrypted it first down to each
person in it. So neither a reset password nor an added account opens an engagement, whatever is
written into the registry.

Nor does a file that somebody has made. Public keys are public: whoever has the folder can make one
that opens for all members, and for themself. But every computer remembers, outside the folder,
the file it saw last and for whom that was encrypted (Box._seen). The next one has to be saved by
one of them, or by somebody to whom a line of signatures leads from there, and is encrypted for
such people only. An older file is pointed out (Box.older) and brings back its content, not its
list. What was encrypted once is not opened if it lies there readable, and never written readable
again.

A computer that sees an engagement for the first time has nothing to compare it with and goes by
the access log: the keys must be in rows that are signed and intact (in_doubt). The same is asked
before a key is handed out and before a file is encrypted for the first time. The log is signed
with the workspace's master key, though, which everybody who works in the workspace has.

What it does not do. The registry itself is not encrypted: names of engagements and people and the
access log can be read. While an engagement is open its copy on this computer is not encrypted
(that is what FileVault or BitLocker are for). A member can keep what they have seen. Whoever can
write to the folder can still delete files or put older ones back.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
import struct
import uuid
from contextlib import suppress
from dataclasses import dataclass, field
from functools import cached_property

from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

import access
import registry
import teamfolder
from registry import append_log

MAGIC = b"AUDITSCOPE SEALED 1\n"
SQLITE = b"SQLite format 3\x00"
RECOVERY = "*recovery"                       # no username can be this
RECOVERY_MAGIC = "AUDITSCOPE RECOVERY KEY 1"
MIN_OWN_PASSWORD = 10
MAX_HEADER = 1 << 24
CUT_OFF = ("团队文件夹中的项目文件不完整，可能还在同步，或者已经损坏",
           "the file in the team folder is not complete: it may still be syncing, or be damaged")
STRANGE = ("团队文件夹中的文件不是由这个项目的成员保存的：可能被人换成了别的文件，或者还没有同步完整",
           "the file in the team folder was not saved by a member of this engagement: somebody may "
           "have put another one in its place, or it is not synced completely yet")
READABLE = ("这个项目以前已加密，现在团队文件夹中的文件却没有加密：可能被人换成了别的文件",
            "this engagement was encrypted before, but the file in the team folder now is not: "
            "somebody may have put another one in its place")
OTHER = ("团队文件夹中的文件属于另一个项目",
         "the file in the team folder belongs to another engagement")


class NoKey(ValueError):
    """The file is encrypted, and not for the key at hand."""


class Damaged(ValueError):
    """The file is not what was written, or not by a member. en: the same reason in English."""

    def __init__(self, zh: str, en: str):
        super().__init__(zh)
        self.en = en


@dataclass(frozen=True, eq=False)
class Key:
    """An open key: a person's, or the recovery key. public is the public half of both pairs."""
    name: str                                # the username, or RECOVERY
    secret: bytes = field(repr=False)

    @cached_property
    def opens(self) -> X25519PrivateKey:
        return X25519PrivateKey.from_private_bytes(_derived(self.secret, b"", "key that opens"))

    @cached_property
    def signs(self) -> Ed25519PrivateKey:
        return Ed25519PrivateKey.from_private_bytes(_derived(self.secret, b"", "key that signs"))

    @cached_property
    def public(self) -> str:
        return _b64(b"".join(k.public_key().public_bytes_raw() for k in (self.opens, self.signs)))


def _b64(x: bytes) -> str:
    return base64.b64encode(x).decode("ascii")


def _raw(x: str) -> bytes:
    return base64.b64decode(x)


def fingerprint(public: str) -> str:
    """What two people read to each other on the phone: "ab12 cd34 ef56 7890"."""
    h = hashlib.sha256(_raw(public)).hexdigest()[:16]
    return " ".join(h[i:i + 4] for i in range(0, 16, 4))


# ----------------------------------------------------------------- envelopes and files
def _derived(secret: bytes, salt: bytes, about: str) -> bytes:
    return HKDF(SHA256(), 32, salt, f"AuditScope {about}".encode()).derive(secret)


def _wrap(file_key: bytes, public: str, about: str) -> dict:
    """The file's key, for the holder of this public key alone. The key it is encrypted with comes
    from a key pair made for this one envelope, so a fixed nonce is never used twice."""
    once, to = X25519PrivateKey.generate(), _raw(public)[:32]
    mine = once.public_key().public_bytes_raw()
    kek = _derived(once.exchange(X25519PublicKey.from_public_bytes(to)), mine + to, about)
    return {"once": _b64(mine), "box": _b64(AESGCM(kek).encrypt(bytes(12), file_key, None))}


def _unwrap(key: Key, envelope: dict, about: str) -> bytes:
    mine, to = _raw(envelope["once"]), _raw(key.public)[:32]
    kek = _derived(key.opens.exchange(X25519PublicKey.from_public_bytes(mine)), mine + to, about)
    return AESGCM(kek).decrypt(bytes(12), _raw(envelope["box"]), None)


def _about(eng_key: int, file_id: str, name: str) -> str:
    return f"envelope {eng_key} {file_id} {name}"


def _signed(public: str, signature: str, text: bytes) -> bool:
    try:
        Ed25519PublicKey.from_public_bytes(_raw(public)[32:]).verify(_raw(signature), text)
    except (InvalidSignature, ValueError):
        return False
    return True


def _let_in(eng_key: int, link: dict) -> bytes:
    """What is signed when somebody is let into an engagement's file: this key, as this name, when
    the file had this number."""
    return ("AuditScope let in " + json.dumps([eng_key, link["number"], link["name"],
                                               link["public"]])).encode()


def _saved(blob: bytes) -> bytes:
    """What is signed when a file is saved."""
    return b"AuditScope file " + hashlib.sha256(blob).digest()


def seal(data: bytes, eng_key: int, to: dict[str, dict], key: Key, number: int = 1,
         line=()) -> bytes:
    """to: {name: {"public": ..., "line": [...]}}; key, line: of whoever saves it. The part before
    the data can be read by anybody and is covered by the seal: nobody can add themself to a file,
    or pass one engagement's file off as another's."""
    if not to:
        raise ValueError("没有人能打开这个文件，所以没有保存")
    file_key, file_id = AESGCM.generate_key(256), secrets.token_hex(16)
    head = json.dumps({
        "eng_key": eng_key, "id": file_id, "number": number, "at": registry._utc_now(),
        "signer": {"name": key.name, "public": key.public, "line": [*line]},
        "to": {n: {"public": e["public"], "line": e["line"], **_wrap(
            file_key, e["public"], _about(eng_key, file_id, n))} for n, e in sorted(to.items())}
    }).encode()
    front, nonce = MAGIC + struct.pack(">I", len(head)) + head, os.urandom(12)
    blob = front + nonce + AESGCM(file_key).encrypt(nonce, data, front)
    return blob + key.signs.sign(_saved(blob))


def _has(d: dict, kind: type, *names: str) -> bool:
    return all(isinstance(d[n], kind) for n in names)


def _is_link(x: dict) -> bool:
    return _has(x, str, "name", "public", "by", "sig") and _has(x, int, "number")


def _is_head(x: dict) -> bool:
    """A file's header, or what this computer remembers of one. The pages show the names."""
    return (_has(x, int, "eng_key", "number") and _has(x, str, "id") and RECOVERY in x["to"]
            and all(n == RECOVERY or registry.USERNAME.fullmatch(n)
                    for n in (x["signer"]["name"], *x["to"]))
            and all(len(_raw(e["public"])) == 64 and all(map(_is_link, e["line"]))
                    for e in (x["signer"], *x["to"].values())))


def _front(blob: bytes) -> tuple[bytes, dict]:
    try:
        n = struct.unpack_from(">I", blob, len(MAGIC))[0]
        front = blob[:len(MAGIC) + 4 + n]
        head = json.loads(front[len(MAGIC) + 4:])
        if not (_is_head(head) and _has(head, str, "at")
                and all(_has(e, str, "once", "box") for e in head["to"].values())):
            raise ValueError
    except (struct.error, ValueError, KeyError, TypeError, AttributeError):
        raise Damaged(*CUT_OFF) from None
    return front, head


def read_header(path: str) -> dict | None:
    """Who can open the file, and who saved it when; None if it is not encrypted. Nothing here is
    checked yet: that takes the file's key (Box.open)."""
    with open(path, "rb") as f:
        blob = f.read(len(MAGIC) + 4)
        if not blob.startswith(MAGIC):
            return None
        n = int.from_bytes(blob[len(MAGIC):], "big")
        return _front(blob + f.read(min(n, MAX_HEADER)))[1]


def _keys_in(head: dict) -> dict[str, str]:
    """{name: public key}: for whom the file is encrypted."""
    return {n: e["public"] for n, e in head["to"].items()}


def _is_older(head: dict, seen: dict) -> bool:
    """Neither the file that this computer saw last nor one that came after it."""
    return head["number"] <= seen["number"] and (head["id"], head["signer"]["public"]) != (
        seen["id"], seen["signer"]["public"])


def _ever(seen: dict) -> set[str]:
    """The keys of everybody who was in that file or an earlier one, as far as it is known here."""
    people = [seen["signer"], *seen["to"].values()]
    return {*seen["past"], *(e["public"] for e in people),
            *(p for e in people for x in e["line"] for p in (x["by"], x["public"]))} - {""}


def _write(path: str, blob: bytes) -> None:
    """In one step, and only what can be read back."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = f"{path}.{uuid.uuid4().hex[:8]}.tmp"
    try:
        with open(tmp, "wb") as f:
            f.write(blob)
        with open(tmp, "rb") as f:
            if f.read() != blob:
                raise OSError("The file could not be written completely")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


# ----------------------------------------------------------------- a person's key
def check_own(username: str, password: str) -> None:
    """The encrypted private key lies in the shared folder: whoever has the folder can try
    passwords on it for as long as they like."""
    p = password or ""
    if len(p) < MIN_OWN_PASSWORD or len(set(p)) < 5:
        raise registry.Weak(f"密码至少 {MIN_OWN_PASSWORD} 个字符，并且至少有 5 个不同的字符",
                            f"At least {MIN_OWN_PASSWORD} characters, 5 of them different")
    if username in p.lower():
        raise registry.Weak("密码中不能包含用户名", "The password must not contain the username")
    registry.Registry.check_password(p, username)


def user_keys(reg) -> dict[str, dict]:
    """The key pair each account has now (never the private key itself)."""
    with reg._con() as c:
        return {u: {"public": p, "created_at": at} for u, p, at in c.execute(
            "SELECT username, public, created_at FROM user_keys WHERE replaced_at IS NULL")}


def _open_pair(reg, username: str, password: str) -> Key | None:
    """None: there is none. InvalidTag: another password locks it."""
    with reg._con() as c:
        row = c.execute("SELECT public, private, salt, kdf FROM user_keys WHERE username=? AND "
                        "replaced_at IS NULL", (username,)).fetchone()
    if not row:
        return None
    public, box, salt, how = row
    raw = AESGCM(registry.stretched(password, salt, how)).decrypt(
        _raw(box)[:12], _raw(box)[12:], _about_pair(username, public))
    return Key(username, raw)


def _about_pair(username: str, public: str) -> bytes:
    return f"AuditScope private key {username} {public}".encode()


def _keep(reg, key: Key, password: str, event: str | None) -> Key:
    """The password and the key it locks, stored in one step."""
    how, nonce, salt = registry.SCRYPT, os.urandom(12), secrets.token_hex(16)
    box = nonce + AESGCM(registry.stretched(password, salt, how)).encrypt(
        nonce, key.secret, _about_pair(key.name, key.public))
    made, at = registry.hashed(password, how), registry._utc_now()
    with reg.write() as c:
        registry.store_password(c, key.name, made, own=True)
        if event:
            append_log(c, key.name, event, registry._mark(*made), obj=key.name)
        if not c.execute("UPDATE user_keys SET private=?, salt=?, kdf=? WHERE username=? AND "
                         "public=? AND replaced_at IS NULL",
                         (_b64(box), salt, how, key.name, key.public)).rowcount:
            c.execute("UPDATE user_keys SET replaced_at=? WHERE username=? AND replaced_at IS "
                      "NULL", (at, key.name))
            c.execute("INSERT INTO user_keys (username, public, private, salt, kdf, created_at) "
                      "VALUES (?,?,?,?,?,?)", (key.name, key.public, _b64(box), salt, how, at))
            append_log(c, key.name, "personal key created", f"{fingerprint(key.public)} "
                       f"{registry._mark(*made)}", obj=key.name)          # V6.1: the password, too
    return key


def _new_pair(name: str) -> Key:
    return Key(name, os.urandom(32))


def _is_own(reg, username: str) -> bool:
    with reg._con() as c:
        return bool(c.execute("SELECT 1 FROM users WHERE username=? AND chosen=salt",
                              (username,)).fetchone())


def sign_in(reg, username: str, password: str) -> tuple[Key | None, str | None]:
    """Right after the password was found right: the person's key, or why they must choose a
    password of their own first: "given" (somebody else knows this one) or "weak"."""
    if not is_on(reg):
        return None, None
    if not _is_own(reg, username):
        return None, "given"
    try:
        key = _open_pair(reg, username, password)
    except InvalidTag:                       # reset by a version that knows nothing of keys
        return None, "given"
    if key:
        return key, None
    try:
        check_own(username, password)
    except ValueError:
        return None, "weak"
    return _keep(reg, _new_pair(username), password, None), None


def choose_password(reg, username: str, new: str, key: Key | None = None) -> Key | None:
    """A password that the person sets for themself. Their key pair stays the same and is locked
    with the new one; without one they get their first, or a new one after a reset."""
    check_own(username, new)
    if not _is_own(reg, username) and reg.confirm(username, new, note=False):
        raise ValueError("请换一个新密码：现在这个密码是别人设置的")
    if key or is_on(reg):
        return _keep(reg, key or _new_pair(username), new, "password changed")
    made = registry.hashed(new)
    with reg.write() as c:
        registry.store_password(c, username, made, own=True)
        append_log(c, username, "password changed", registry._mark(*made), obj=username)
    return None


def is_void(reg, key: Key | None) -> bool:
    """Is a key that is open in a session the person's no longer? Their password was reset."""
    return bool(key) and user_keys(reg).get(key.name, {}).get("public") != key.public


def change_password(reg, username: str, old: str, new: str) -> Key | None:
    if not reg.confirm(username, old):
        raise ValueError("现在的密码不正确")
    try:
        return choose_password(reg, username, new, _open_pair(reg, username, old))
    except InvalidTag:
        return choose_password(reg, username, new)


# ----------------------------------------------------------------- the recovery key
def recovery(reg) -> dict | None:
    with reg._con() as c:
        row = c.execute("SELECT public, parts, created_by, created_at FROM recovery_keys WHERE "
                        "replaced_at IS NULL ORDER BY key_id DESC LIMIT 1").fetchone()
    return dict(zip(["public", "parts", "created_by", "created_at"], row)) if row else None


def is_on(reg) -> bool:
    """Encryption is on in this workspace: only a team folder has a recovery key."""
    return recovery(reg) is not None


def new_recovery(parts: int, by: str) -> tuple[Key, list[tuple[str, bytes]]]:
    """A new recovery key and the files to keep, (name, content). Of two parts, each alone is
    random and says nothing about the key."""
    if parts not in (1, 2):
        raise ValueError("恢复密钥只能是一份或两份")
    key = _new_pair(RECOVERY)
    raw, pad = key.secret, os.urandom(32)
    cut = [raw] if parts == 1 else [pad, bytes(a ^ b for a, b in zip(raw, pad))]
    fp = fingerprint(key.public)
    return key, [(f"AuditScope-recovery-{fp.replace(' ', '')[:8]}-{i}of{parts}.txt", f"""\
{RECOVERY_MAGIC}
part: {i}/{parts}
fingerprint: {fp}
created: {registry._utc_now()[:16]} UTC by {by}
key: {_b64(x)}

本文件{"是两份恢复密钥中的一份，两份合在一起" if parts == 2 else ""}可以解开团队文件夹中的全部加密项目。
请保存在团队文件夹以外的安全位置{"，两份由两个人分别保管" if parts == 2 else ""}，不要发送给别人。
{"One of two parts; together they open" if parts == 2 else "This file opens"} every encrypted \
engagement of the team folder. Keep it outside that folder{", each part with another person"
                                                           if parts == 2 else ""}.
""".encode()) for i, x in enumerate(cut, 1)]


def read_recovery(files: list[bytes], public: str | None = None) -> Key:
    """The key from its file or files. public: the one it has to be."""
    got: dict[int, bytes] = {}
    seen, of = set(), 0
    for blob in files:
        text = blob.decode("utf-8-sig", "replace")
        f = dict(re.findall(r"^(part|fingerprint|key): *(.+?) *$", text.replace("\r", ""), re.M))
        m = re.fullmatch(r"([12])/([12])", f.get("part", ""))
        try:
            raw = base64.b64decode(f.get("key", ""), validate=True)
        except ValueError:
            raw = b""
        if RECOVERY_MAGIC not in text or not m or len(raw) != 32 or "fingerprint" not in f:
            raise ValueError("所选文件不是恢复密钥文件，或者内容不完整")
        got[int(m[1])], of = raw, int(m[2])
        seen.add((f["fingerprint"], m[2]))
    if not got:
        raise ValueError("请选择恢复密钥文件")
    if len(seen) > 1:
        raise ValueError("所选文件属于不同的恢复密钥")
    if len(got) < of:
        raise ValueError(f"这个恢复密钥分成两份，还缺第 {({1, 2} - set(got)).pop()} 份：请同时选择两个文件")
    raw = got[1] if of == 1 else bytes(a ^ b for a, b in zip(got[1], got[2]))
    key = Key(RECOVERY, raw)
    if fingerprint(key.public) != seen.pop()[0]:
        raise ValueError("恢复密钥文件的内容被改动过，不能使用")
    if public and key.public != public:
        raise ValueError(f"这不是需要的恢复密钥（需要的指纹：{fingerprint(public)}）")
    return key


def misplaced(home: str) -> list[str]:
    """Recovery files in the folder they are to protect: they would open it to everybody."""
    out = []
    for base in (home, os.path.join(home, "engagements"), os.path.join(home, teamfolder.LOCK_DIR)):
        for name in sorted(os.listdir(base)) if os.path.isdir(base) else []:
            path = os.path.join(base, name)
            with suppress(OSError):
                if os.path.isfile(path) and os.path.getsize(path) < 5000:
                    with open(path, "rb") as f:
                        if RECOVERY_MAGIC.encode() in f.read():
                            out.append(os.path.relpath(path, home))
    return out


def _put_recovery(reg, key: Key, parts: int, by: str, event: str) -> None:
    with reg.write() as c:
        old = c.execute("SELECT 1 FROM recovery_keys WHERE replaced_at IS NULL").fetchone()
        if by not in registry.admins(c):
            raise ValueError("只有管理员可以设置加密")
        if bool(old) != (event == "recovery key replaced"):
            raise ValueError("加密设置已被其他人修改，请刷新页面")
        c.execute("UPDATE recovery_keys SET replaced_at=?, replaced_by=? WHERE replaced_at IS NULL",
                  (registry._utc_now(), by))
        c.execute("INSERT INTO recovery_keys (public, parts, created_by, created_at) VALUES "
                  "(?,?,?,?)", (key.public, parts, by, registry._utc_now()))
        append_log(c, by, event, f"recovery key {fingerprint(key.public)}, {parts} part(s)")


def switch_on(reg, key: Key, parts: int, by: str, password: str) -> Key:
    """From now on accounts get key pairs at sign-in, and engagements are encrypted as soon as all
    their members have one. Returns the administrator's own key."""
    if not reg.team:
        raise ValueError("只有团队文件夹需要加密")
    if not reg.confirm(by, password):
        raise ValueError("你的密码不正确")
    if not _is_own(reg, by):
        raise ValueError("你现在的密码是别人设置的，请先在“用户”中修改自己的密码")
    check_own(by, password)
    _put_recovery(reg, key, parts, by, "encryption on")
    return sign_in(reg, by, password)[0]


def replace_recovery(reg, key: Key, parts: int, by: str) -> None:
    """A member of each engagement confirms the new one (Box.give) before it opens anything: else
    an administrator could open every engagement by making a recovery key for themself."""
    _put_recovery(reg, key, parts, by, "recovery key replaced")


# ----------------------------------------------------------------- one engagement's file
def log_says(reg) -> dict:
    """What the access log says now, going by the rows that are signed and intact:
      keys    {person, or RECOVERY: (fingerprint of the key they have, place of the row)}
      made    the fingerprints of all keys there ever were
      access  {(engagement, person): ((role, until), place of the row)}
      gap     place of the last row that was altered or does not follow on from the one before
    and the table of members, to compare. A row after a gap is still what was signed. Places are
    those of registry.in_order: an old row that somebody copies to the end stays old."""
    (bad, gap), keys, made = access.doubtful(reg.verify_log()), {}, set()
    events = ("personal key created", "password reset", "encryption on", "recovery key replaced")
    with reg._con() as c:
        for r in registry.in_order(c, [r for r in access._signed(c, events) if r["log_id"] not in
                                       bad], events):
            if r["event"] == "password reset":
                keys.pop(r["detail"], None)
                continue
            fp = r["detail"].removeprefix("recovery key ")[:19]
            who = r["username"] if r["event"] == "personal key created" else RECOVERY
            keys[who] = fp, r["place"]
            made.add(fp)
        return {"keys": keys, "made": made, "access": access.from_log(c, bad),
                "table": access.in_table(c), "gap": gap}


def in_doubt(says: dict, eng_key: int | None, keys: dict[str, str]) -> dict[str, str]:
    """Whom the log does not confirm, and why. Somebody may have put a key of their own in
    another's place or themself among the members, or cut the end of an access out of the log:
      key     it is not the key that the log knows
      access  the table gives them access that the log does not know, or knows differently
      log     the log was altered since their access was given or kept in a review, or since the
              recovery key came into use
    Whether a person's key is still theirs nobody can tell but they: hence the fingerprint, and a
    word on the page if the log was altered since the key was made (is_older)."""
    out = {}
    for n, p in keys.items():
        known, made = says["keys"].get(n, (None, registry.NOWHERE))
        given, row = says["access"].get((eng_key, n), (None, registry.NOWHERE))
        if known != fingerprint(p):
            out[n] = "key"
        elif n != RECOVERY and given != says["table"].get((eng_key, n)):
            out[n] = "access"
        elif (made if n == RECOVERY else row) < says["gap"]:
            out[n] = "log"
    return out


def _refusal(n: str, what: str) -> str:
    """Why the key is not handed to somebody in doubt, and what to do."""
    if n == RECOVERY:
        return ("操作日志中没有这个恢复密钥的有效签名记录，可能有人直接修改了数据库" if what == "key" else
                "操作日志在这个恢复密钥启用之后被改动过，它可能已经作废") + \
            "，不能发放。请先查明原因，再更换一次恢复密钥"
    return {
        "key": f"操作日志中没有 {n} 现在的钥匙的有效签名记录，可能有人直接修改了数据库，不能发放。请先查明原因，再由管理员"
               "重置其密码：对方设置新密码后会有新的钥匙",
        "access": f"操作日志中没有 {n} 在本项目的权限的有效签名记录，可能有人直接修改了数据库，不能发放。请先查明原因，"
                  "确认对方应当参与后，移除并重新添加",
        "log": f"操作日志在 {n} 得到权限之后被改动过，其权限可能已经结束过，不能发放。请先由其他人在“权限复核”中保留，"
               "或移除后重新添加"}[what]


def is_older(says: dict, name: str) -> bool:
    """Was the log altered since this key was made? The end of it may have been cut out."""
    return says["keys"].get(name, (None, registry.NOWHERE))[1] < says["gap"]


class Box:
    """How an engagement's file gets from the team folder to this computer and back; teamfolder.py
    says when. key: the person's, or the recovery key, or None in a session without one.

    A file once encrypted stays so, whatever the registry says and whatever lies in its place now.
    One that is not yet gets encrypted when encryption is on and all members have a key pair
    (anyway=True: for those who have one) - not by a session from before, which has no key and
    would shut itself out."""

    def __init__(self, reg, eng_key: int, key: Key | None, by: str, anyway: bool = False):
        self.reg, self.eng_key, self.key, self.by, self.anyway = reg, eng_key, key, by, anyway

    # the list
    def now(self) -> dict[str, str]:
        """Whose key belongs into the file, going by the registry: members in force who have a key
        pair, and the recovery key."""
        have, rec = user_keys(self.reg), recovery(self.reg)
        out = {u: have[u]["public"] for u in access.entitled(self.reg, self.eng_key) if u in have}
        return {**out, RECOVERY: rec["public"]} if rec else out

    def without_pair(self) -> list[str]:
        """Members who have not signed in since encryption is on."""
        have = user_keys(self.reg)
        return [u for u in access.entitled(self.reg, self.eng_key) if u not in have]

    def _first(self) -> dict[str, str]:
        """Whom a file that is not encrypted is encrypted for: {} as long as it is too early.
        What happens by itself shuts nobody out and lets nobody in: with anybody in doubt it waits
        for an administrator, who has looked at the list when they go ahead (anyway).
        If it was encrypted before, what this computer saw last counts like the file; and it takes
        one of its members, as the computers of the others accept it from nobody else."""
        now, seen = self.now(), self._seen()
        if not self.key:
            return {}
        if seen["to"]:
            to = self._sure(seen)
        elif RECOVERY not in now or self.without_pair() and not self.anyway:
            return {}
        else:
            odd = in_doubt(log_says(self.reg), self.eng_key, now)
            if odd.get(RECOVERY) == "log":   # to wait would leave the file readable for everybody
                del odd[RECOVERY]
            if odd and not self.anyway:
                return {}
            to = {n: p for n, p in now.items() if odd.get(n, "log") == "log"}
        ours = to.get(self.key.name) == self.key.public or not self.was_sealed()
        return to if RECOVERY in to and len(to) > 1 and ours else {}

    def _people(self, head: dict) -> dict[tuple[str, str], dict]:
        """{(name, public key): its envelope and line of signatures}: for whom the file is
        encrypted, and to whom one of them has handed its key since."""
        out, given = {(n, e["public"]): e for n, e in head["to"].items()}, []
        with self.reg._con() as c:
            rows = c.execute("SELECT username, public, envelope, link FROM engagement_keys WHERE "
                             "eng_key=? AND file_id=?", (self.eng_key, head["id"])).fetchall()
        for n, p, envelope, link in rows:
            with suppress(ValueError, KeyError, TypeError):
                e, x = json.loads(envelope), json.loads(link)
                if (_has(e, str, "once", "box") and _is_link(x) and x["number"] >= head["number"]
                        and (x["name"], x["public"]) == (n, p)
                        and _signed(x["by"], x["sig"], _let_in(self.eng_key, x))):
                    given.append(((n, p), e, x))
        while True:                          # whoever was given it may have handed it on
            line = {p: e["line"] for (_, p), e in out.items()}
            more = {who: {**e, "public": who[1], "line": [*line[x["by"]], x]}
                    for who, e, x in given if who not in out and x["by"] in line}
            if not more:
                return out
            out |= more

    def _lines(self, head: dict, seen: dict) -> dict[tuple[str, str], list[dict]]:
        """{(name, public key): line of signatures}: who may be in the file that comes after this
        one. An older one that somebody has put back brings back its content, not its list."""
        out = {who: e["line"] for who, e in self._people(head).items()}
        return out if head["number"] > seen["number"] else {
            **out, **{(n, e["public"]): e["line"] for n, e in seen["to"].items()}}

    def _to(self, head: dict) -> dict[str, str]:
        """Who can open the file after the next save. The registry only takes away: a key that is
        not in the file already needs a hand-out, and has to be known here (_known)."""
        now, seen = self.now(), self._seen()
        self._ours(head, seen)
        lines = self._lines(head, seen)
        to = {n: p for n, p in now.items()
              if (n, p) in lines and self._known(n, p, lines[n, p], seen)}
        if RECOVERY not in to:               # a new one not confirmed yet: the old one stays
            old = head["to"][RECOVERY]
            to[RECOVERY] = _keys_in(head if self._known(
                RECOVERY, old["public"], old["line"], seen) else seen)[RECOVERY]
        return to

    def _sure(self, head: dict, says: dict | None = None) -> dict[str, str]:
        """_to, without those whom the log does not confirm. That it was altered since takes no key
        away: or else one row cut out would shut everybody out. A computer that has not seen the
        file before asks it also about the recovery key and whoever saved the file."""
        to, says = self._to(head), says or log_says(self.reg)
        if not self._seen()["to"] and not {
                fingerprint(p) for p in (head["signer"]["public"], to[RECOVERY])} <= says["made"]:
            raise Damaged(*STRANGE)
        odd = in_doubt(says, self.eng_key, {n: p for n, p in to.items() if n != RECOVERY})
        return {n: p for n, p in to.items() if odd.get(n, "log") == "log"}

    # what this computer remembers
    def _seen(self) -> dict:
        """The latest file that this computer read or wrote: its header without the envelopes, and
        past, the keys of earlier ones; "to" is {} if there was none. It lies outside the team
        folder, where nobody else can change it."""
        with suppress(OSError, ValueError, KeyError, TypeError, AttributeError):
            with open(self.reg.seen_path(self.eng_key) or "", encoding="utf-8") as f:
                note = json.load(f)
            if _is_head(note) and _has(note, list, "past"):
                return note
        return {"eng_key": self.eng_key, "id": "", "number": 0, "to": {}, "past": [],
                "signer": {"name": "", "public": "", "line": []}}

    def _remember(self, head: dict, to: dict[str, dict]) -> None:
        seen = self._seen()
        if self.reg.local and head["number"] > seen["number"]:
            with suppress(OSError):
                teamfolder._own_cache(self.reg.local)
                teamfolder._write_json(self.reg.seen_path(self.eng_key), {
                    **{k: head[k] for k in ("eng_key", "id", "number", "signer")},
                    "to": {n: {"public": e["public"], "line": e["line"]} for n, e in to.items()},
                    "past": sorted(_ever(seen))})

    def _leads_to(self, line: list[dict], known, since: int) -> tuple[str, str] | None:
        """Whom a line of signatures lets in, if it goes back to one of the known keys: each link
        signed by one of them or by somebody let in before, on a file with that number or later."""
        known, who = {*known}, None
        for x in line:
            good = x["by"] in known and x["number"] >= since and _signed(
                x["by"], x["sig"], _let_in(self.eng_key, x))
            who = (x["name"], x["public"]) if good else None
            known |= {x["public"]} if good else set()
        return who

    def _known(self, name: str, public: str, line: list[dict], seen: dict) -> bool:
        """Was this key in the file that this computer saw last, or was it let in since? Somebody
        who was let in earlier and is not in that file has left."""
        last = _keys_in(seen)
        return not last or last.get(name) == public or self._leads_to(
            line, last.values(), seen["number"]) == (name, public)

    def _ours(self, head: dict, seen: dict) -> None:
        """Damaged, if the file was not saved by a member: of now, or an older one, that somebody
        may have put back on purpose, by a member of then."""
        if head["eng_key"] != self.eng_key:
            raise Damaged(*OTHER)
        name, public, line = (head["signer"][x] for x in ("name", "public", "line"))
        if not (self._known(name, public, line, seen) if head["number"] > seen["number"] else
                public in (ever := _ever(seen))
                or self._leads_to(line, ever, 0) == (name, public)):
            raise Damaged(*STRANGE)

    def older(self, shared: str) -> dict | None:
        """The header of the team file, if it is older than the one this computer saw last."""
        head, seen = read_header(shared) if os.path.exists(shared) else None, self._seen()
        if not head or not _is_older(head, seen):
            return None
        self._ours(head, seen)
        return head

    def was_sealed(self) -> bool:
        """Was the team file encrypted before, as this computer or the log remembers it? Then one
        that is readable, or none at all, is not what was saved last."""
        if self._seen()["to"]:
            return True
        with self.reg._con() as c:
            rows = {i for i, in c.execute(
                "SELECT log_id FROM access_log WHERE event IN ('file encrypted', 'readable file "
                "accepted') AND eng_key=? AND hash IS NOT NULL", (self.eng_key,))}
        return bool(rows and rows - access.doubtful(self.reg.verify_log())[0])

    # reading
    def file_key(self, head: dict) -> bytes:
        if head["eng_key"] != self.eng_key:
            raise Damaged(*OTHER)
        mine = self.key and self._people(head).get((self.key.name, self.key.public))
        if mine:
            with suppress(InvalidTag, ValueError):
                return _unwrap(self.key, mine, _about(self.eng_key, head["id"], self.key.name))
        raise NoKey("这个项目已加密，你的钥匙打不开它")

    def open(self, blob: bytes) -> tuple[bytes, dict | None, bytes | None]:
        """(database, header, file key); a file that is not encrypted has neither of the last."""
        if not blob.startswith(MAGIC):
            return blob, None, None
        front, head = _front(blob)
        file_key = self.file_key(head)
        blob, signature = blob[:-64], _b64(blob[-64:])
        try:
            if not _signed(head["signer"]["public"], signature, _saved(blob)):
                raise ValueError
            nonce, rest = blob[len(front):][:12], blob[len(front) + 12:]
            return AESGCM(file_key).decrypt(nonce, rest, front), head, file_key
        except (InvalidTag, ValueError):
            raise Damaged(*CUT_OFF) from None

    def _team_file(self, shared: str) -> tuple[bytes, dict | None, bytes | None]:
        with open(shared, "rb") as f:
            return self.open(f.read())

    def check(self, shared: str) -> None:
        """NoKey if the team file cannot be opened here."""
        if os.path.exists(shared) and (head := read_header(shared)):
            self.file_key(head)

    def take(self, shared: str, local: str) -> None:
        """team folder -> this computer"""
        if not os.path.exists(shared):
            raise Damaged("团队文件夹中没有这个项目的文件：可能还没有同步，或者被删除了",
                          "there is no file of this engagement in the team folder: it may not be "
                          "synced yet, or it was deleted")
        data, head, _ = self._team_file(shared)
        if not head and self.was_sealed():
            raise Damaged(*READABLE)
        if not data.startswith(SQLITE):
            raise Damaged("团队文件夹中的项目文件不是数据库，可能还在同步，或者已经损坏",
                          "the file in the team folder is not a database: it may still be syncing, "
                          "or be damaged")
        if head:
            self._sure(head)                 # not from somebody else
            seen = self._seen()
            to = {n: e for n, e in head["to"].items()
                  if self._known(n, e["public"], e["line"], seen)}
            self._remember(head, {RECOVERY: seen["to"].get(RECOVERY), **to})
        _write(local, data)

    # writing
    def put(self, local: str, shared: str, team: str | None = None) -> None:
        """this computer -> team folder. team: the team file, when this copy goes beside it."""
        with open(local, "rb") as f:
            data = f.read()
        path = team or shared
        self._write(data, shared, self._team_file(path)[1] if os.path.exists(path) else None,
                    copy=team is not None)

    def renew(self, shared: str) -> None:
        """The same content with a new key, for whoever may open it now."""
        data, head, _ = self._team_file(shared)
        self._write(data, shared, head)

    def _link(self, number: int, name: str, public: str) -> dict:
        """This key's signature on somebody else's, see _let_in."""
        x = {"name": name, "public": public, "number": number, "by": self.key.public}
        return {**x, "sig": _b64(self.key.signs.sign(_let_in(self.eng_key, x)))}

    def _sealed(self, data: bytes, to: dict[str, str], lines: dict, number: int) -> bytes:
        """The file that comes after the one with this number. lines: see _lines."""
        me = self.key.name, self.key.public
        mine = lines.get(me, [])

        def line(who: tuple[str, str]) -> list[dict]:
            if who in lines:
                return lines[who]
            return mine if who == me else [*mine, self._link(number, *who)]     # the first time
        return seal(data, self.eng_key, {n: {"public": p, "line": line((n, p))}
                                         for n, p in to.items()}, self.key, number + 1, mine)

    def _write(self, data: bytes, path: str, head: dict | None, copy: bool = False) -> None:
        seen, to = self._seen(), self._sure(head) if head else self._first()
        again = not head and self.was_sealed()
        if again and not (to and (copy or self.anyway)):
            raise Damaged("这个项目以前已加密，不能以明文写入团队文件夹",
                          "this engagement was encrypted before, so it is not written readable "
                          "into the team folder")
        if not to:
            _write(path, data)
            return
        if len(to) == 1 and access.entitled(self.reg, self.eng_key):
            raise Damaged("保存后没有任何一名成员能打开这个项目：登记库可能被换成了旧文件，或者操作日志中没有成员的有效签名记录",
                          "no member could open the engagement after this save: the registry may "
                          "have been replaced by an older one, or the log has no valid signed row "
                          "for any of them")
        last = head or seen
        blob = self._sealed(data, to, self._lines(last, seen), max(last["number"], seen["number"]))
        _write(path, blob)
        if copy:
            return
        new = _front(blob)[1]
        self._remember(new, new["to"])
        if head and _is_older(head, seen):
            self.reg.log(self.by, "older file continued", f"number {head['number']} of {head['at']}"
                         f", after {seen['number']}", eng_key=self.eng_key)
        names = sorted(n for n in to if n != RECOVERY)
        if head is None:
            self.reg.log(self.by, "readable file accepted" if again else "file encrypted",
                         f"for {', '.join(names)}", eng_key=self.eng_key)
        elif to != (had := _keys_in(head)):
            gone = sorted(n for n, p in had.items() if to.get(n) != p)
            # the last save of somebody who has just been removed is the program's doing
            self.reg.log(self.by if self.by in to else "system", "file key replaced",
                         f"for {', '.join(names) or '-'}" + (
                             f"; no longer {', '.join(gone)}" if gone else ""),
                         eng_key=self.eng_key)

    def due(self, shared: str) -> bool:
        """Must the team file be written anew though nothing in it has changed? Because it is not
        encrypted yet, or not for exactly those who may open it now. One that was encrypted before
        and lies there readable waits until an administrator has looked at it (anyway), and an older
        one until somebody works on it: they are told (older), and it would be the latest then."""
        head = read_header(shared) if os.path.exists(shared) else {}
        if head is None:
            return bool(self._first()) and (self.anyway or not self.was_sealed())
        try:
            return bool(head and self.file_key(head)) and self._to(head) != _keys_in(head) \
                and not _is_older(head, self._seen())
        except (NoKey, Damaged):             # somebody else's turn, or not our file
            return False

    # handing out
    def state(self, shared: str, says: dict | None = None) -> dict:
        """For the pages. says: log_says(), to take the log into account:
          sealed   the header, None if the file is not encrypted
          swapped  it is not, or is not there at all, but was encrypted before
          foreign  it is, but was not saved by a member
          older    it is, but this computer has seen a later one
          can      whether the key at hand opens it
          open     members whose key opens it, or would if it were encrypted now
          waits    members with a key that does not open it, or not after the next save; RECOVERY:
                   a new recovery key that nobody has confirmed here
          no_pair  members without a key: they get one when they sign in
          gone     whose key still opens it, until the next save
        """
        head, now = read_header(shared) if os.path.exists(shared) else None, self.now()
        had, older = _keys_in(head) if head else {}, bool(head) and _is_older(head, self._seen())
        can, foreign, ok, opens = True, False, now, now.items()
        if head:
            opens = {*self._people(head), *[(RECOVERY, now.get(RECOVERY))]}
            try:
                ok = self._sure(head, says) if says else self._to(head)
            except Damaged:
                ok, foreign = had, True
            try:
                self.file_key(head)
            except (NoKey, Damaged):
                can = False
        fine = [n for n, p in now.items() if ok.get(n) == p and (n, p) in opens]
        return {"sealed": head, "swapped": not head and self.was_sealed(), "foreign": foreign,
                "older": older and not foreign, "can": can, "no_pair": self.without_pair(),
                "open": [n for n in fine if n != RECOVERY],
                "waits": [n for n in now if n not in fine],
                "gone": [n for n, p in had.items() if now.get(n) != p and n != RECOVERY]}

    def give(self, shared: str, names: list[str], why: str = "") -> None:
        """Hand out the file's key, and sign whom it goes to. It goes into the registry, as
        somebody may have the file checked out; the next save puts it into the file."""
        _, head, file_key = self._team_file(shared)
        if head is None:
            raise ValueError("这个项目的文件还没有加密，不需要发放钥匙")
        says = log_says(self.reg)
        self._sure(head, says)               # not of a file that somebody else has put there
        now, file_id, at = self.now(), head["id"], registry._utc_now()
        number = max(head["number"], self._seen()["number"])
        late = [n for n in names if n not in now]
        if late or not names:
            raise ValueError(f"{late[0]} 不是项目成员，或者还没有钥匙" if late else "请选择要发放的成员")
        if self.key.name != RECOVERY and self.by not in now:
            raise ValueError("你已不是这个项目的成员，不能发放钥匙")
        for n, what in in_doubt(says, self.eng_key, {n: now[n] for n in names}).items():
            raise ValueError(_refusal(n, what))
        with self.reg.write() as c:
            if self.key.name == RECOVERY:
                if self.by not in registry.admins(c):
                    raise ValueError("只有管理员可以使用恢复密钥")
                append_log(c, self.by, "recovery key used", access._reason(why, "使用恢复密钥的理由"),
                           eng_key=self.eng_key)
            for n in names:
                c.execute("INSERT OR REPLACE INTO engagement_keys (eng_key, file_id, username, "
                          "public, envelope, link, given_by, given_at) VALUES (?,?,?,?,?,?,?,?)",
                          (self.eng_key, file_id, n, now[n], json.dumps(_wrap(
                              file_key, now[n], _about(self.eng_key, file_id, n))),
                           json.dumps(self._link(number, n, now[n])), self.by, at))
                append_log(c, self.by, "key given", fingerprint(now[n]), eng_key=self.eng_key,
                           obj="recovery key" if n == RECOVERY else n)


def seal_all(reg, home: str, key: Key | None, by: str, only: int | None = None) -> dict:
    """Encrypt what can be: {"done": [...], "missing": {eng_key: names}, "busy": {eng_key: lock}}.
    only: this engagement now, for the members who have a key pair and are what the log says; the
    list was looked at."""
    out: dict = {"done": [], "missing": {}, "busy": {}}
    for e in reg.list_engagements(include_archived=True):
        k = e["eng_key"]
        shared = reg.engagement_path(k)
        if only not in (None, k) or not os.path.exists(shared) or read_header(shared):
            continue
        box = Box(reg, k, key, by, anyway=only is not None)
        if not box.due(shared):
            out["missing"][k] = box.without_pair()
        elif teamfolder.reseal(home, k, shared, by, box):
            out["done"].append(k)
        else:
            out["busy"][k] = teamfolder.read_lock(home, k)
    return out
