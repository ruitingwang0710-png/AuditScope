"""
logcopy.py - What this computer has seen of the access log (V6.1)
================================================================
The rows of the log are signed and linked, so one that was changed or deleted is found
(registry.walk). But rows cut off at the end leave no gap, and an older version of the whole file
in its place has none either. So each computer that opens a workspace keeps a copy of the signed
rows it has seen, in its own folder, where somebody who can write to a shared workspace does not
get.

What the copy has and the log has not is added to the log again, by itself: one row for each, with
what stood in it. That can have harmless reasons as well: a backup was put back, or two computers
saved at the same time and the sync client kept one of the two files. Such a row counts like the
one that is gone, at the time that one was written (registry.in_order): an account that was
deactivated stays so. Who had which rights before has to be confirmed all the same, as other rows
may be missing that this computer has never seen (access.doubtful).

Not for somebody who uses this computer as well: they can change the copy, too. And a computer that
opens a workspace for the first time cannot know what was there before.

  keep        compare, add what is gone, copy what is new: each time the registry is opened
  begin       a new workspace in a folder that had one: the copy is put aside
  original    how this computer remembers rows that were altered since
"""
from __future__ import annotations

import datetime as dt
import os
import sqlite3
from contextlib import closing, suppress

import access
import registry
from registry import LOG_FIELDS, RESTORED, append_log

FILE = "log.copy.db"
ROW = ["log_id", *LOG_FIELDS, "prev_hash", "hash", "key_id"]
_COLS = ", ".join(ROW)
_PUT = f"INSERT OR IGNORE INTO seen ({_COLS}) VALUES ({', '.join('?' * len(ROW))})"
# covered: 0  the log has the row
#          1  the log has lost it, but has one that says what stood in it; or it was such a one
#          2  the log has it with something else in it; there is one that says what stood in it, or
#             the row is of an earlier key and nobody can say which of the two is right
_TABLE = (f"CREATE TABLE IF NOT EXISTS seen ({_COLS}, covered INTEGER DEFAULT 0, "
          "PRIMARY KEY (log_id, hash))")
_ALL = ("SELECT group_concat(log_id || hash) FROM (SELECT log_id, hash FROM {} ORDER BY log_id, "
        "hash)")
_ABOUT = (*sorted(access.RIGHTS), RESTORED)
_ON_RIGHTS = f"SELECT {_COLS} FROM {{}} WHERE event IN ({', '.join('?' * len(_ABOUT))})"


def _open(folder: str) -> sqlite3.Connection:
    os.makedirs(folder, mode=0o700, exist_ok=True)
    path = os.path.join(folder, FILE)
    for last in (False, True):
        mine = sqlite3.connect(path)
        try:
            mine.execute("PRAGMA synchronous=OFF")       # after a power cut it is copied again
            mine.execute(_TABLE)
            mine.execute(f"SELECT {_COLS}, covered FROM seen LIMIT 1").fetchone()
            registry._own_only(path)
            return mine
        except sqlite3.OperationalError:                 # another window has it
            mine.close()
            raise
        except sqlite3.DatabaseError:                    # not a database any more
            mine.close()
            if last:
                raise
            begin(folder)
    raise AssertionError


def begin(folder: str) -> None:
    path = os.path.join(folder, FILE)
    with suppress(FileNotFoundError):
        os.replace(path, os.path.join(
            folder, f"log.copy-{dt.datetime.now(dt.timezone.utc):%Y%m%d%H%M%S%f}.db"))


def look(folder: str, c) -> list[dict]:
    """The rows this computer has seen that the log (c) has lost or has with something else in them,
    and that nobody has added to it again. What is new in the log is copied. The usual case is
    quick: the numbers and hashes are the same as before, and so are the rows on rights."""
    with closing(_open(folder)) as mine, mine:
        last = mine.execute("SELECT MAX(log_id) FROM seen WHERE covered<>1").fetchone()[0]
        same = last is None or mine.execute(_ALL.format(
            "seen WHERE covered<>1")).fetchone() == c.execute(_ALL.format(
                "access_log WHERE hash IS NOT NULL AND log_id<=?"), (last,)).fetchone() and {
                r[:-1] for r in mine.execute(_ON_RIGHTS.format("seen") + " AND covered=0", _ABOUT)
            } <= {r[:-1] for r in c.execute(_ON_RIGHTS.format("access_log"), _ABOUT)}
        lost = [] if same else _compare(mine, c)
        mine.executemany(_PUT, c.execute(
            f"SELECT {_COLS} FROM access_log WHERE hash IS NOT NULL AND log_id>?",
            (last if same and last is not None else float("-inf"),)))
    return lost


def _compare(mine, c) -> list[dict]:
    """before: the beginning of the hash of the last row before it that did not tell of another."""
    there = {(r[0], r[-2]): r[:-1] for r in c.execute(      # which key a row names is not signed
        f"SELECT {_COLS} FROM access_log WHERE hash IS NOT NULL")}
    seen = [dict(zip([*ROW, "covered"], r)) for r in mine.execute(
        f"SELECT {_COLS}, covered FROM seen ORDER BY rowid").fetchall()]
    first = {}                               # where this computer has seen a row for the first time
    for row in seen:
        first.setdefault(row["hash"], row["log_id"])
    told = {row["hash"]: row for row in seen
            if row["event"] == RESTORED and registry.signed(row)}
    about = {registry.link(row)[0] for row in told.values()}
    again = {registry.link(row)[0] for row, sure in registry._rows(c, "event=?", (RESTORED,))
             if sure}
    known = again | {row["hash"][:16] for row in (
        *(dict(zip(ROW, r)) for r in there.values()), *seen)
        if row["hash"][:16] in about and registry.signed(row)}
    lost = []
    for row in sorted(seen, key=lambda r: r["log_id"]):
        now, own = there.get((row["log_id"], row["hash"])), registry.link(row)[0]
        state = 0 if now == tuple(row[x] for x in ROW[:-1]) else 2 if now else 1
        if row["event"] == RESTORED:             # is what it tells of known without it?
            settled = own in known or row["hash"] not in told
        else:                                    # a copy at another number is no loss
            settled = own in again or first[row["hash"]] != row["log_id"] or (
                state == row["covered"] == 2 and not registry.signed(row))
        if state and not settled:
            before = row["prev_hash"] or ""
            while before in told:
                before = told[before]["prev_hash"] or ""
            lost.append({**row, "altered": state == 2, "before": before[:16]})
            known.add(own)
            state = 0                            # so that the quick look finds it, too, until then
        if state != row["covered"]:
            mine.execute("UPDATE seen SET covered=? WHERE log_id=? AND hash=?",
                         (state, row["log_id"], row["hash"]))
    return lost


def keep(reg) -> None:
    """For a registry with a folder of its own on this computer (reg.local)."""
    with reg._con() as c:
        if not c.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            return                                       # a new workspace: begin() comes next
        lost = look(reg.local, c)
    if lost:
        with suppress(OSError, TimeoutError):            # it cannot be written now: next time
            _restore(reg)


def _restore(reg) -> None:
    old = []
    with reg.write() as c:
        for row in look(reg.local, c):                   # another computer may have been faster
            if registry.signed(row):
                what = registry.as_it_was(row), f"{row['hash'][:16]} after {row['before']}"
                if row["event"] == RESTORED:             # of one this computer has never seen
                    what = row["detail"], row["object"]
                append_log(c, "system", RESTORED, what[0], eng_key=row["eng_key"], obj=what[1])
            else:
                old.append(row)
        if gone := [r["log_id"] for r in old if not r["altered"]]:
            append_log(c, "system", RESTORED, f"{len(gone)} more, signed with an earlier key: from "
                       f"no. {min(gone)} to no. {max(gone)}")
    if old:
        with closing(_open(reg.local)) as mine, mine:
            for r in old:
                mine.execute("UPDATE seen SET covered=2 WHERE log_id=? AND hash=?" if r["altered"]
                             else "DELETE FROM seen WHERE log_id=? AND hash=?",
                             (r["log_id"], r["hash"]))


def knows_key(folder: str | None) -> bool:
    """Has this computer seen rows here that are signed with the key in use?"""
    if not folder or not os.path.exists(os.path.join(folder, FILE)):
        return False
    with closing(_open(folder)) as mine:
        return any(registry.signed(dict(zip(ROW, r))) for r in mine.execute(
            f"SELECT {_COLS} FROM seen ORDER BY log_id DESC LIMIT 20"))


def original(folder: str | None, ids: list[int]) -> dict[int, str]:
    """{number: what stood in the row when this computer saw it}, of those it has seen."""
    if not folder or not os.path.exists(os.path.join(folder, FILE)):
        return {}
    with closing(_open(folder)) as mine:
        rows = (dict(zip(ROW, r)) for i in ids for r in mine.execute(
            f"SELECT {_COLS} FROM seen WHERE log_id=? AND covered<>1", (i,)))
        return {row["log_id"]: registry.as_it_was(row) for row in rows if registry.signed(row)}
