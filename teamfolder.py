"""
teamfolder.py - Engagements in a shared OneDrive folder (V3)
============================================================
A synced cloud folder is not a database server. If two people open the same
SQLite file through OneDrive, one person's work is overwritten or OneDrive
keeps both as "conflict copies"; and a sync client that uploads a database
half-way through a write can hand the team a damaged file. So in a team
folder an engagement is **checked out** before it is edited, the way desktop
audit software handles working-paper files on a shared drive:

  check out   a lock file (locks/eng_0001.json: who, which machine, when,
              and the hash of the file they started from) is written to the
              team folder and the engagement is copied to a local cache.
              Everyone else opens a read-only snapshot.
  save        the local copy goes back in one step (temp file + atomic
              rename), so OneDrive never sees a half-written database.
              Refused - and kept as a conflict copy instead - if the team
              file changed since check-out or the lock is no longer yours.
  check in    save, then release the lock.

How the file gets from the team folder to this computer and back is the job of a "box": Plain
copies it as it is, sealing.Box decrypts and encrypts it (V5.8). What lies on this computer is a
database either way, and the cache folder is readable by its owner only.

A lock idle for STALE_HOURS can be taken over; an administrator can release
any lock. Locks travel through OneDrive like any file, so two people who
check out within the same few seconds are caught at save time (hash check),
not before. Plain file operations - no Streamlit, no database.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import threading
import time
import uuid
from contextlib import contextmanager, suppress
from datetime import datetime, timedelta

LOCK_DIR = "locks"
STALE_HOURS = 12
HEARTBEAT_MINUTES = 5
TS = "%Y-%m-%d %H:%M:%S"
_BUSY = threading.RLock()        # two windows of one person hold the same lock file


class ConflictError(Exception):
    """Saving would overwrite someone else's work; `copy` is where yours went."""

    def __init__(self, message: str, copy: str | None = None):
        super().__init__(message)
        self.copy = copy


def machine_name() -> str:
    return os.environ.get("AUDITSCOPE_MACHINE") or platform.node() or "this computer"


def _now(now: datetime | None) -> datetime:
    return now or datetime.now()


def file_hash(path: str) -> str | None:
    if not os.path.exists(path):
        return None
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_copy(src: str, dst: str) -> None:
    """Replace dst with a copy of src in one step (temp file beside dst + rename)."""
    os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)
    tmp = f"{dst}.{uuid.uuid4().hex[:8]}.tmp"
    try:
        shutil.copyfile(src, tmp)
        os.replace(tmp, dst)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


class Plain:
    """The file as it is; sealing.Box has the same methods for encrypted ones."""

    def check(self, shared_db: str) -> None:
        """Raises if the file cannot be read here."""

    def was_sealed(self) -> bool:
        """Must there be a file, and an encrypted one? take() says what is wrong."""
        return False

    def take(self, shared_db: str, local: str) -> None:
        atomic_copy(shared_db, local)

    def put(self, local: str, shared_db: str, team: str | None = None) -> None:
        """team: the engagement's own file, if this copy goes beside it."""
        atomic_copy(local, shared_db)

    def due(self, shared_db: str) -> bool:
        """Is the file to be written anew though its content has not changed?"""
        return False

    def renew(self, shared_db: str) -> None:
        """The same content, written anew."""


def _write_json(path: str, data) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{uuid.uuid4().hex[:8]}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, path)


@contextmanager
def file_lock(path: str, timeout: float = 10.0, stale: float = 30.0):
    """Short exclusive lock (e.g. around a registry write) via an O_EXCL file."""
    deadline = time.monotonic() + timeout
    while True:
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(path) > stale:
                    os.remove(path)                 # left behind by a crashed writer
                    continue
            except FileNotFoundError:
                continue
            if time.monotonic() > deadline:
                raise TimeoutError("The team folder is busy - try again in a moment")
            time.sleep(0.05)
    try:
        os.write(fd, f"{machine_name()} {os.getpid()}".encode())
        os.close(fd)
        yield
    finally:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass


# ----------------------------------------------------------------- locks
def _stem(eng_key: int) -> str:
    return f"eng_{int(eng_key):04d}"


def lock_path(home: str, eng_key: int) -> str:
    return os.path.join(home, LOCK_DIR, f"{_stem(eng_key)}.json")


def cache_paths(cache: str, eng_key: int) -> tuple[str, str]:
    """(checked-out working copy, read-only snapshot) in the local cache."""
    return (os.path.join(cache, f"{_stem(eng_key)}.db"),
            os.path.join(cache, f"{_stem(eng_key)}.readonly.db"))


def read_lock(home: str, eng_key: int) -> dict | None:
    try:
        with open(lock_path(home, eng_key), encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def list_locks(home: str) -> list[dict]:
    d = os.path.join(home, LOCK_DIR)
    out = []
    for name in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        m = re.fullmatch(r"eng_(\d{4})\.json", name)
        if m and (lock := read_lock(home, int(m.group(1)))):
            out.append(lock)
    return out


def is_stale(lock: dict, now: datetime | None = None) -> bool:
    seen = datetime.strptime(lock.get("seen_at") or lock["checked_out_at"], TS)
    return _now(now) - seen > timedelta(hours=STALE_HOURS)


def is_mine(lock: dict | None, user: str, machine: str | None = None) -> bool:
    return bool(lock) and lock.get("user") == user and \
        lock.get("machine") == (machine or machine_name())


# ----------------------------------------------------------------- workflow
def _own_cache(cache: str) -> None:
    """The copies in it are readable: for the owner of this account on the computer only."""
    os.makedirs(cache, exist_ok=True)
    with suppress(OSError):
        os.chmod(cache, 0o700)


def snapshot(cache: str, eng_key: int, shared_db: str, box=Plain()) -> str:
    """A local read-only copy of the team file, refreshed when either of them changed."""
    _, snap = cache_paths(cache, eng_key)
    box.check(shared_db)                    # also when the copy of somebody else is there
    if os.path.exists(shared_db) or box.was_sealed():
        _own_cache(cache)
        now = [file_hash(shared_db), file_hash(snap)]
        try:
            with open(snap + ".json", encoding="utf-8") as f:
                same = json.load(f) == now
        except (FileNotFoundError, json.JSONDecodeError):
            same = False
        if not same:
            box.take(shared_db, snap)
            _write_json(snap + ".json", [now[0], file_hash(snap)])
    return snap


def forget(cache: str, keep) -> None:
    """Read-only copies of engagements this person cannot open (any more) go. A checked-out copy
    stays: it may hold work that is not saved yet, and it belongs to whoever holds the lock."""
    for name in os.listdir(cache) if os.path.isdir(cache) else []:
        m = re.fullmatch(r"eng_(\d{4,})\.readonly\.db(\.json)?", name)
        if m and int(m[1]) not in keep:
            with suppress(OSError):                 # another window has it open (Windows)
                os.remove(os.path.join(cache, name))


def open_engagement(home: str, cache: str, eng_key: int, shared_db: str, user: str,
                    display_name: str | None = None, machine: str | None = None,
                    take_over: bool = False, now: datetime | None = None,
                    box=Plain()) -> dict:
    """
    Check the engagement out to `user` unless someone else holds it (a stale
    lock can be taken over with take_over=True). Returns
    {"mode": "edit" | "readonly", "path": local database, "lock": lock,
     "resumed": True when continuing an earlier check-out on this machine}.
    In the lock, base_hash is the team file and work_hash the copy worked on:
    they differ when the team file is encrypted.
    """
    machine = machine or machine_name()
    _own_cache(cache)
    work, _ = cache_paths(cache, eng_key)
    with _BUSY:
        box.check(shared_db)                # before a lock is written
        lock = read_lock(home, eng_key)
        if lock and not is_mine(lock, user, machine):
            if not (take_over and is_stale(lock, now)):
                return {"mode": "readonly", "path": snapshot(cache, eng_key, shared_db, box),
                        "lock": lock, "resumed": False}
        if is_mine(lock, user, machine) and os.path.exists(work):
            return {"mode": "edit", "path": work, "resumed": True,
                    "lock": heartbeat(home, eng_key, user, machine, now)}
        new = _new_lock(eng_key, shared_db, user, display_name, machine, now)
        if lock and not is_mine(lock, user, machine):
            new["taken_over_from"] = f"{lock.get('display_name')} ({lock.get('machine')})"
        _write_json(lock_path(home, eng_key), new)
        if os.path.exists(shared_db) or box.was_sealed():
            try:
                box.take(shared_db, work)
            except Exception:               # nobody is kept waiting by a file that cannot be read
                if lock:
                    _write_json(lock_path(home, eng_key), lock)
                else:
                    os.remove(lock_path(home, eng_key))
                raise
            if (now_hash := file_hash(work)) != new["base_hash"]:
                new["work_hash"] = now_hash
                _write_json(lock_path(home, eng_key), new)
    return {"mode": "edit", "path": work, "lock": new, "resumed": False}


def _new_lock(eng_key: int, shared_db: str, user: str, display_name: str | None,
              machine: str, now: datetime | None) -> dict:
    t = _now(now).strftime(TS)
    return {"eng_key": int(eng_key), "user": user, "display_name": display_name or user,
            "machine": machine, "checked_out_at": t, "seen_at": t, "saved_at": None,
            "base_hash": file_hash(shared_db)}


def heartbeat(home: str, eng_key: int, user: str, machine: str | None = None,
              now: datetime | None = None) -> dict | None:
    """Mark the lock as still in use (at most every HEARTBEAT_MINUTES)."""
    lock = read_lock(home, eng_key)
    if is_mine(lock, user, machine):
        seen = datetime.strptime(lock.get("seen_at") or lock["checked_out_at"], TS)
        if _now(now) - seen >= timedelta(minutes=HEARTBEAT_MINUTES):
            lock["seen_at"] = _now(now).strftime(TS)
            _write_json(lock_path(home, eng_key), lock)
    return lock


def _base(lock: dict) -> str | None:
    """The copy worked on as it was when it was taken or saved last."""
    return lock.get("work_hash") or lock.get("base_hash")


def has_unsaved_changes(cache: str, eng_key: int, lock: dict | None) -> bool:
    work, _ = cache_paths(cache, eng_key)
    return bool(lock) and os.path.exists(work) and file_hash(work) != _base(lock)


def has_work(home: str, cache: str, eng_key: int, user: str, machine: str | None = None) -> bool:
    """Is there a working copy of this person's on this computer? Not when another account has the
    engagement checked out here: then it is theirs."""
    lock = read_lock(home, eng_key)
    here = bool(lock) and lock.get("machine") == (machine or machine_name())
    return os.path.exists(cache_paths(cache, eng_key)[0]) and not (here and lock["user"] != user)


def _conflict_copy(shared_db: str, work: str, user: str, now: datetime | None, box) -> str:
    """Beside the team file, readable for the same people; or on this computer, if their work
    may not or cannot go there any more."""
    stem = os.path.splitext(os.path.basename(shared_db))[0]
    who = re.sub(r"[^A-Za-z0-9._-]", "", user) or "user"
    name = f"{stem} (conflict {who} {_now(now).strftime('%Y-%m-%d %H%M%S')}).db"
    dst = os.path.join(os.path.dirname(shared_db), name)
    try:
        box.put(work, dst, team=shared_db)
    except ValueError:                      # encrypted, and not for this person any more
        dst = os.path.join(os.path.dirname(work), name)
        atomic_copy(work, dst)
    return dst


def _kept(copy: str, shared_db: str) -> str:
    """Where to find it: beside the team file, or on this computer."""
    here = os.path.dirname(copy) == os.path.dirname(shared_db)
    return os.path.basename(copy) if here else f"{copy} on this computer"


def save(home: str, cache: str, eng_key: int, shared_db: str, user: str,
         machine: str | None = None, release: bool = False,
         now: datetime | None = None, box=Plain()) -> dict:
    """
    Write the checked-out copy back to the team folder (and, with release=True,
    check it in). Returns {"saved": bool, "released": bool, "lock": lock|None}.
    Raises ConflictError, after keeping your copy as a conflict file, if the
    lock is no longer yours or the team file changed since check-out.
    """
    with _BUSY:
        return _save(home, cache, eng_key, shared_db, user, machine or machine_name(), release,
                     now, box)


def _save(home, cache, eng_key, shared_db, user, machine, release, now, box) -> dict:
    work, _ = cache_paths(cache, eng_key)
    lock = read_lock(home, eng_key)
    if not os.path.exists(work):
        raise ValueError("This engagement is not checked out on this computer")
    if not is_mine(lock, user, machine):
        copy = _conflict_copy(shared_db, work, user, now, box)
        holder = (f"{lock.get('display_name')} on {lock.get('machine')}" if lock
                  else "nobody")
        raise ConflictError(f"The engagement is no longer checked out to you (now: "
                            f"{holder}). Your copy was kept as {_kept(copy, shared_db)}.", copy)
    if file_hash(shared_db) != lock.get("base_hash"):
        copy = _conflict_copy(shared_db, work, user, now, box)
        raise ConflictError("The team copy changed since you checked it out. Your copy "
                            f"was kept as {_kept(copy, shared_db)}.", copy)
    work_hash = file_hash(work)
    changed = work_hash != _base(lock)
    if changed or box.due(shared_db):
        box.put(work, shared_db)
    t = _now(now).strftime(TS)
    if release:
        os.remove(lock_path(home, eng_key))
        os.remove(work)
        return {"saved": changed, "released": True, "lock": None}
    lock.update(base_hash=file_hash(shared_db), work_hash=work_hash, seen_at=t,
                saved_at=t if changed else lock.get("saved_at"))
    _write_json(lock_path(home, eng_key), lock)
    return {"saved": changed, "released": False, "lock": lock}


def reseal(home: str, eng_key: int, shared_db: str, user: str, box,
           machine: str | None = None, now: datetime | None = None) -> bool:
    """The team file written anew with the same content, for whoever may open it now (box.renew).
    Not while somebody else has it checked out: their next save does it. False: not done."""
    machine = machine or machine_name()
    with _BUSY:
        lock = read_lock(home, eng_key)
        if lock and (not is_mine(lock, user, machine)
                     or file_hash(shared_db) != lock.get("base_hash")):
            return False                    # the second is a conflict, and save() says so
        if not lock:
            _write_json(lock_path(home, eng_key),
                        _new_lock(eng_key, shared_db, user, None, machine, now))
        try:
            box.renew(shared_db)
            if lock:
                lock["work_hash"] = _base(lock)
                lock["base_hash"] = file_hash(shared_db)
                _write_json(lock_path(home, eng_key), lock)
        finally:
            if not lock:
                os.remove(lock_path(home, eng_key))
    return True


def release(home: str, cache: str | None, eng_key: int, user: str,
            machine: str | None = None, force: bool = False) -> bool:
    """
    Drop a lock without saving: your own (discarding local changes) or, with
    force=True, anyone's (administrator). Returns whether a lock was removed.
    """
    lock = read_lock(home, eng_key)
    if not lock or not (force or is_mine(lock, user, machine)):
        return False
    os.remove(lock_path(home, eng_key))
    if cache and is_mine(lock, user, machine):
        work, _ = cache_paths(cache, eng_key)
        if os.path.exists(work):
            os.remove(work)
    return True


def conflict_copies(home: str, registry_file: str = "auditscope_registry.db") -> list[str]:
    """Database files that are not the team's own: ours or OneDrive's conflict copies."""
    out = []
    eng_dir = os.path.join(home, "engagements")
    for name in sorted(os.listdir(eng_dir)) if os.path.isdir(eng_dir) else []:
        if name.endswith(".db") and not re.fullmatch(r"eng_\d{4}\.db", name):
            out.append(os.path.join("engagements", name))
    stem = os.path.splitext(registry_file)[0]
    for name in sorted(os.listdir(home)) if os.path.isdir(home) else []:
        if name.startswith(stem) and name.endswith(".db") and name != registry_file:
            out.append(name)
    return out
