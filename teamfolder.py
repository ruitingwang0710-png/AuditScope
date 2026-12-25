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
import time
import uuid
from contextlib import contextmanager, suppress
from datetime import datetime, timedelta

LOCK_DIR = "locks"
STALE_HOURS = 12
HEARTBEAT_MINUTES = 5
TS = "%Y-%m-%d %H:%M:%S"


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


def _write_json(path: str, data: dict) -> None:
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
def snapshot(cache: str, eng_key: int, shared_db: str) -> str:
    """A local read-only copy of the team file, refreshed when it changed."""
    _, snap = cache_paths(cache, eng_key)
    if os.path.exists(shared_db) and file_hash(snap) != file_hash(shared_db):
        atomic_copy(shared_db, snap)
    return snap


def forget(cache: str, keep) -> None:
    """Read-only copies of engagements this person cannot open (any more) go. A checked-out copy
    stays: it may hold work that is not saved yet, and it belongs to whoever holds the lock."""
    for name in os.listdir(cache) if os.path.isdir(cache) else []:
        m = re.fullmatch(r"eng_(\d{4,})\.readonly\.db", name)
        if m and int(m[1]) not in keep:
            with suppress(OSError):                 # another window has it open (Windows)
                os.remove(os.path.join(cache, name))


def open_engagement(home: str, cache: str, eng_key: int, shared_db: str, user: str,
                    display_name: str | None = None, machine: str | None = None,
                    take_over: bool = False, now: datetime | None = None) -> dict:
    """
    Check the engagement out to `user` unless someone else holds it (a stale
    lock can be taken over with take_over=True). Returns
    {"mode": "edit" | "readonly", "path": local database, "lock": lock,
     "resumed": True when continuing an earlier check-out on this machine}.
    """
    machine = machine or machine_name()
    os.makedirs(cache, exist_ok=True)
    work, _ = cache_paths(cache, eng_key)
    lock = read_lock(home, eng_key)
    if lock and not is_mine(lock, user, machine):
        if not (take_over and is_stale(lock, now)):
            return {"mode": "readonly", "path": snapshot(cache, eng_key, shared_db),
                    "lock": lock, "resumed": False}
    if is_mine(lock, user, machine) and os.path.exists(work):
        return {"mode": "edit", "path": work, "resumed": True,
                "lock": heartbeat(home, eng_key, user, machine, now)}
    t = _now(now).strftime(TS)
    new = {"eng_key": int(eng_key), "user": user, "display_name": display_name or user,
           "machine": machine, "checked_out_at": t, "seen_at": t, "saved_at": None,
           "base_hash": file_hash(shared_db)}
    if lock and not is_mine(lock, user, machine):
        new["taken_over_from"] = f"{lock.get('display_name')} ({lock.get('machine')})"
    _write_json(lock_path(home, eng_key), new)
    if os.path.exists(shared_db):
        atomic_copy(shared_db, work)
    return {"mode": "edit", "path": work, "lock": new, "resumed": False}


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


def has_unsaved_changes(cache: str, eng_key: int, lock: dict | None) -> bool:
    work, _ = cache_paths(cache, eng_key)
    return bool(lock) and os.path.exists(work) and file_hash(work) != lock.get("base_hash")


def _conflict_copy(shared_db: str, work: str, user: str, now: datetime | None) -> str:
    stem = os.path.splitext(os.path.basename(shared_db))[0]
    who = re.sub(r"[^A-Za-z0-9._-]", "", user) or "user"
    name = f"{stem} (conflict {who} {_now(now).strftime('%Y-%m-%d %H%M%S')}).db"
    dst = os.path.join(os.path.dirname(shared_db), name)
    atomic_copy(work, dst)
    return dst


def save(home: str, cache: str, eng_key: int, shared_db: str, user: str,
         machine: str | None = None, release: bool = False,
         now: datetime | None = None) -> dict:
    """
    Write the checked-out copy back to the team folder (and, with release=True,
    check it in). Returns {"saved": bool, "released": bool, "lock": lock|None}.
    Raises ConflictError, after keeping your copy as a conflict file, if the
    lock is no longer yours or the team file changed since check-out.
    """
    machine = machine or machine_name()
    work, _ = cache_paths(cache, eng_key)
    lock = read_lock(home, eng_key)
    if not os.path.exists(work):
        raise ValueError("This engagement is not checked out on this computer")
    if not is_mine(lock, user, machine):
        copy = _conflict_copy(shared_db, work, user, now)
        holder = (f"{lock.get('display_name')} on {lock.get('machine')}" if lock
                  else "nobody")
        raise ConflictError(f"The engagement is no longer checked out to you (now: "
                            f"{holder}). Your copy was kept as "
                            f"{os.path.basename(copy)}.", copy)
    if file_hash(shared_db) != lock.get("base_hash"):
        copy = _conflict_copy(shared_db, work, user, now)
        raise ConflictError("The team copy changed since you checked it out. Your copy "
                            f"was kept as {os.path.basename(copy)}.", copy)
    changed = file_hash(work) != lock.get("base_hash")
    if changed:
        atomic_copy(work, shared_db)
    t = _now(now).strftime(TS)
    if release:
        os.remove(lock_path(home, eng_key))
        os.remove(work)
        return {"saved": changed, "released": True, "lock": None}
    lock.update(base_hash=file_hash(shared_db), seen_at=t,
                saved_at=t if changed else lock.get("saved_at"))
    _write_json(lock_path(home, eng_key), lock)
    return {"saved": changed, "released": False, "lock": lock}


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
