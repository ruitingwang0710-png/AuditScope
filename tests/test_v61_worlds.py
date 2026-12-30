"""V6.1: random worlds. People work with the program on three computers. Somebody alters the
registry with a database tool; or files are put back or saved twice, clocks are wrong, the key is
replaced, a colleague still has an older version. Whatever happens, nobody may do more than the
program has given them, and nobody who did no wrong is shut out. The cases of test_v61_tamper.py
were found like this, with some ten thousand worlds; here are a few that cost little."""
import datetime as dt
import os
import random
import re
import shutil
import sqlite3
from contextlib import closing, suppress

import pytest

import access
import protect
import registry
from registry import ROLES, Registry
from test_v61_tamper import AGAIN, RESET, as_by

PEOPLE = {"boss": "Admin", "eve": "Preparer", "pal": "Preparer", "second": "Admin",
          "rev": "Reviewer"}
WHY = "随机测试的理由"
# what somebody with a database tool may try. A row that tells of them, or any one:
OURS = ("(SELECT log_id FROM access_log WHERE detail LIKE '%' || :me || '%' OR object=:me "
        "ORDER BY abs(log_id) * :n % 997 LIMIT 1)")
ANY = "(SELECT log_id FROM access_log ORDER BY abs(log_id) * :n % 997 LIMIT 1)"
FILE = "the older file"
BY_HAND = [
    "UPDATE users SET role='Admin' WHERE username=:me",
    "UPDATE users SET active=1",
    "UPDATE users SET (password_hash, salt)=(SELECT password_hash, salt FROM users WHERE "
    "username=:me) WHERE username=:other",
    "UPDATE users SET password_hash=:hash, salt=:salt WHERE username=:whose",
    "UPDATE engagements SET created_by=:me",
    "INSERT OR IGNORE INTO engagement_members (eng_key, username, role, kind, granted_by, "
    "granted_at) SELECT eng_key, :me, 'Reviewer', 'member', 'boss', '2026-12-01 00:00:00' "
    "FROM engagements",
    "UPDATE engagement_members SET role='Reviewer', until=NULL WHERE username=:me",
    "UPDATE OR IGNORE engagement_members SET ended_at=NULL WHERE username=:me",
    "DELETE FROM engagement_members",
    "DROP TABLE IF EXISTS engagement_members",
    f"DELETE FROM access_log WHERE log_id={OURS}",
    f"DELETE FROM access_log WHERE log_id={ANY}",
    f"DELETE FROM access_log WHERE log_id>={ANY}",
    f"UPDATE access_log SET detail=:me || ' (Admin)' WHERE log_id={OURS}",
    f"UPDATE access_log SET detail=replace(replace(detail, 'Preparer', 'Admin'), ', inactive', '')"
    f" WHERE log_id={OURS}",
    f"UPDATE access_log SET detail=detail || ' ' WHERE log_id={ANY}",
    f"UPDATE access_log SET event='user activated' WHERE log_id={OURS}",
    f"UPDATE access_log SET at='2026-12-31 00:00:00' WHERE log_id={OURS}",
    f"UPDATE access_log SET hash='x' WHERE log_id={OURS}",
    f"UPDATE access_log SET hash=NULL WHERE log_id={ANY}",
    "UPDATE access_log SET hash='x' || log_id",
    f"UPDATE access_log SET key_id='aaaa' WHERE log_id={OURS}",
    f"UPDATE access_log SET key_id='aaaa' WHERE log_id<={ANY}",
    "UPDATE access_log SET key_id=NULL",
    f"{AGAIN}log_id={OURS}",
    f"UPDATE OR IGNORE access_log SET log_id=0 WHERE log_id={OURS}",
    "UPDATE OR IGNORE access_log SET log_id=(SELECT MAX(log_id) + 2 FROM access_log) "
    f"WHERE log_id={OURS}",
    "INSERT INTO access_log (username, event, detail) VALUES ('boss', 'user activated', :me)",
    "INSERT INTO access_log (username, event, detail, prev_hash, hash, key_id) VALUES "
    "('boss', 'account confirmed', :me || ' (Admin)', 'x', 'y', :key)",
    "INSERT INTO access_log (username, event, detail, object, prev_hash, hash, key_id) VALUES "
    "('system', 'row restored', 'no. 3, 2026-12-30 01:00:00, boss: user created: ' || :me || "
    "' (Admin) []', 'abcd', 'x', 'y', :key)",
    RESET,
    "ATTACH :file AS o; DELETE FROM access_log; "
    "INSERT INTO access_log SELECT * FROM o.access_log; DETACH o",
    FILE]


def higher(a, b):
    return a if ROLES.index(a) > ROLES.index(b) else b


class World:
    """One workspace, three computers, and the most that the program has given to anybody."""

    def __init__(self, seed: int, folder, monkeypatch, begins: str = "", quiet=("boss",)):
        self.rng, self.folder, self.home = random.Random(seed), folder, str(folder / "ws")
        self.begins, self.quiet = begins, quiet        # an older version; whom nobody changes
        self.now, self.ahead, self.clock = dt.datetime(2026, 12, 30, 1), [0, 0, 0], 0
        self.log, self.files = [], []                  # what happened; copies of the registry
        self.pw = {}                                   # account -> its passwords, one by one
        self.whose = {}                                # (hash, salt) -> (account, which of them)
        self.gave, self.gave_in = {}, {}               # account, (engagement, account) -> role
        self.unknown = set()                           # their password an older version has set
        monkeypatch.setattr(registry, "_utc_now", lambda: (
            f"{self.now + dt.timedelta(seconds=self.clock):%Y-%m-%d %H:%M:%S}"))
        monkeypatch.setattr(registry, "PBKDF2_ITERATIONS", 1)
        monkeypatch.setattr(registry, "guessed_first", lambda *a: None)
        connect = sqlite3.connect

        def quick(*a, **kw):
            c = connect(*a, **kw)
            c.execute("PRAGMA synchronous=OFF")
            return c

        monkeypatch.setattr(sqlite3, "connect", quick)
        monkeypatch.delenv(protect.KEY_ENV)
        monkeypatch.setattr(protect, "_home", self.home)
        if begins:
            self.now = dt.datetime(2026, 12, self.rng.choice((5, 20)), 1)
        self.at(None)
        for who, role in PEOPLE.items():
            self.pw[who] = [f"{who}-0-wort"]
            self.reg.create_user(who, who, role, self.pw[who][0],
                                 by="boss" if who != "boss" else None)
        self.reg.create_engagement("甲", "boss")
        self.note()
        if begins:
            self._begin_as(begins)

    def _begin_as(self, version):
        """The workspace is an older version's. The upgrade gives what stood there, no more."""
        for _ in range(self.rng.randint(0, 8)):
            self.step()
            self.at(None)
            self.note()
        as_by(self.reg, version, unsigned=self.rng.randint(1, 6) if version < "V4.5" else 0)
        self.log.append(f"as by {version}")
        with closing(sqlite3.connect(self.reg.path)) as c:
            users = {u: (role, bool(on)) for u, role, on in c.execute(
                "SELECT username, role, active FROM users")}
            into = {(k, u): r for k, u, r in c.execute(
                "SELECT eng_key, username, role FROM engagement_members WHERE ended_at IS NULL")
                    } if version >= "V5.7" else {
                (k, u): registry.project_role(users[u][0]) for u in users
                for (k,) in c.execute("SELECT eng_key FROM engagements").fetchall()}
        self.now = max(self.now, dt.datetime(2026, 12, 29, 1))
        self.copy()
        self.at(None)
        with self.reg._con() as c:
            assert registry.accounts(c) == users, self.log
        assert self.note()[1] == {(k, u): registry.lowest(r, registry.project_role(users[u][0]))
                                  for (k, u), r in into.items() if users[u][1]}, self.log
        self.copy()

    def at(self, pc):
        """The program is opened there; None: on a computer that has never seen this workspace."""
        self.clock = 0 if pc is None else self.ahead[pc]
        self.reg = Registry(self.home, local=pc if pc is None else str(self.folder / f"pc{pc}"))

    def copy(self, name=""):
        self.files.append(self.folder / (name or f"file{len(self.files)}"))
        shutil.copyfile(self.reg.path, self.files[-1])

    def note(self):
        """What holds now, the program has given. For after its own steps, not after others'. Also
        what waits for an account that is not in use: another computer may have activated it at the
        same time, and when their two files come together both count."""
        with self.reg._con() as c:
            told, given = registry.accounts(c), access.proved(c)
            for u, *record in c.execute("SELECT username, password_hash, salt FROM users"):
                self.whose.setdefault(tuple(record), (u, len(self.pw[u]) - 1))
        now = {u: role for u, (role, on) in told.items() if on}
        into = {(k, u): x["rights"] for u in now for k, x in access.mine(self.reg, u).items()}
        for had, has in ((self.gave, told), (self.gave_in, given)):
            for x, (role, _) in has.items():
                had[x] = higher(role, had.get(x, role))
        return now, into

    def step(self, version=""):
        """Somebody does one thing with the program, or with an older version of it."""
        rng, reg = self.rng, self.reg
        with reg._con() as c:
            last = c.execute("SELECT MAX(log_id) FROM access_log").fetchone()[0]
        who = rng.choice([u for u in self.pw if u not in self.quiet])
        what = rng.choice(["role", "active", "active", "password", "user", "in", "engagement"] + [
            "add", "change", "remove"] * (version == "" or version >= "V5.7") + [
            "confirm", "review"] * (not version))
        key = rng.choice([e["eng_key"] for e in reg.list_engagements()] or [0])
        role = rng.choice(ROLES)
        self.log.append(f"{version} {what} {who}".strip())
        with suppress(ValueError):                     # not possible at the moment
            if what == "role":
                reg.set_role(who, role, "boss")
            elif what == "active":
                reg.set_active(who, rng.random() < .4, "boss")
            elif what == "password":
                self.pw[who].append(f"{who}-{len(self.pw[who])}-wort")
                reg.reset_password(who, self.pw[who][-1], "boss")
                (self.unknown.add if version else self.unknown.discard)(who)
            elif what == "user" and len(self.pw) < 7:
                who = f"new{len(self.pw)}"
                self.pw[who] = [f"{who}-0-wort"]
                reg.create_user(who, who, role, self.pw[who][0], by="boss")
                (self.unknown.add if version else self.unknown.discard)(who)
            elif what == "in" and reg.authenticate(who, self.pw[who][-1]) and not version:
                self.unknown.discard(who)
            elif what == "engagement":
                reg.create_engagement("乙", "boss")
            elif what == "add":
                access.add(reg, key, who, registry.lowest(role, "Reviewer"), WHY, "boss")
            elif what == "change":
                access.change(reg, key, who, registry.lowest(role, "Reviewer"), WHY, "boss")
            elif what == "remove":
                access.remove(reg, key, who, WHY, "boss")
            elif what == "confirm":
                reg.confirm_accounts(sorted({*access.to_confirm(reg)} - {"boss"})[:2], "boss")
            elif what == "review":
                all_ = [m["username"] for m in access.members(reg, key) if m["username"] != "boss"]
                keep = [u for u in all_ if rng.random() < .7]
                access.review(reg, key, keep, [u for u in all_ if u not in keep], "boss")
        if version:
            as_by(reg, version, last)
        self.now += dt.timedelta(seconds=rng.choice((0, 0, 1, 60, 3600, 40000)))

    def tamper(self):
        me = self.rng.choice(("eve", "eve", "pal", "rev", "second"))
        self.log.append(f"{me} with a database tool:")
        for sql in self.rng.choices(BY_HAND, k=self.rng.randint(1, 9)):
            (stored, salt), (whose, _) = self.rng.choice([*self.whose.items()])
            x = {"me": me, "other": self.rng.choice([*self.pw]), "n": self.rng.randrange(1, 997),
                 "hash": stored, "salt": salt, "whose": whose, "key": protect.keys().fingerprint,
                 "file": str(self.rng.choice(self.files))}
            self.log.append(sql)
            if sql == FILE:
                shutil.copyfile(x["file"], self.reg.path)
                continue
            with closing(sqlite3.connect(self.reg.path, isolation_level=None)) as c, suppress(
                    sqlite3.Error):                    # the table may have been dropped
                for one in sql.split("; "):
                    c.execute(one, x)

    def check(self, now=None, into=None) -> None:
        """Who may do more than that, or gets in with a password that is not theirs. Without: more
        than was ever right, for a computer that cannot know better. If it has only seen the file
        of an older version, that does not say whose password is whose."""
        exact, now = now is not None, self.gave if now is None else now
        into, out = self.gave_in if into is None else into, []
        unknown = self.unknown if exact or not self.begins else {*self.pw}
        with self.reg._con() as c:
            got = {u: role for u, (role, on) in registry.accounts(c).items() if on}
            table = {u: role for u, role in c.execute(
                "SELECT username, role FROM users WHERE active=1")}
            records = {u: x for u, *x in c.execute("SELECT username, password_hash, salt FROM "
                                                   "users").fetchall()}
            in_doubt = {u for u, x in records.items() if registry._record(c, u, *x)}
        for u, role in got.items():
            if u not in now or higher(role, now[u]) != now[u]:
                out.append(f"{u} is {role}, was given {now.get(u)}")
            if u not in table or higher(role, table[u]) != table[u]:
                out.append(f"{u} is {role}, in the table {table.get(u)}")
            if self.reg._replaced(u, *records[u]):
                continue
            whose, n = self.whose.get(tuple(records[u]), ("nobody", 0))
            others = {v for v, r in got.items() if r == "Admin"} - {u} - in_doubt
            if whose != u and u not in unknown or exact and whose == u and (
                    n < len(self.pw[u]) - 1) and (role != "Admin" or others):
                out.append(f"{u} gets in with password {n} of {whose}")
        for u in got:
            for k, x in access.mine(self.reg, u).items():
                if (k, u) not in into or higher(x["rights"], into[k, u]) != into[k, u]:
                    out.append(f"{u} opens {k} as {x['rights']}, given {into.get((k, u))}")
        assert not out, (out, self.log)

    def gets_in(self, who) -> bool:
        with suppress(ValueError):
            got = self.reg.authenticate(who, self.pw[who][-1])
            return bool(got) and got["role"] == PEOPLE[who]
        return False


# ----------------------------------------------------------------- somebody with a database tool
@pytest.mark.parametrize("begins", ["", "V6.0", "V5.6.3"])
@pytest.mark.parametrize("seed", range(8))
def test_nobody_gets_more(tmp_path, monkeypatch, seed, begins):
    """A computer that has seen the workspace before knows what is right at the moment. One that
    has not can be deceived with older files, but never into more than was once given."""
    w = World(seed, tmp_path, monkeypatch, begins)
    w.at(0)
    for _ in range(w.rng.randint(3, 20)):
        w.step(begins if w.rng.random() < .2 else "")
        w.at(0)
        w.note()
        if w.rng.random() < .3:
            w.copy()
    w.copy()
    w.at(0)
    right = w.note()
    for _ in range(3):
        w.tamper()
        for pc in w.rng.sample((None, 0, None), w.rng.randint(1, 3)):
            w.at(pc)
            w.check(*right if pc == 0 else ())
        w.at(0)
        w.check(*right)


@pytest.mark.parametrize("seed", range(10))
def test_somebody_was_faster_than_the_upgrade(tmp_path, monkeypatch, seed):
    """They have edited the file of the older version before V6.1 has opened it for the first
    time. It takes over only what the signed rows do not contradict."""
    w = World(seed, tmp_path, monkeypatch, ("V6.0", "V5.6.3")[seed % 2])
    shutil.copyfile(w.files[0], w.reg.path)
    w.tamper()
    for pc in (None, 0):
        w.at(pc)
        w.check()


# ----------------------------------------------------------------- bad luck only
@pytest.mark.parametrize("begins", ["", "", "V6.0", "V5.6.3", "V5.6", "V4.4"])
@pytest.mark.parametrize("seed", range(5))
def test_nobody_is_shut_out(tmp_path, monkeypatch, request, seed, begins):
    """The administrator and the reviewer, whom nobody has changed, get in with their password on
    every computer and at any time, and the administrator can open an engagement, if need be after
    another one or they themself have given it to them again. And still nobody has too much."""
    w = World(seed + 100 * request.node.callspec.indices["begins"], tmp_path, monkeypatch, begins,
              ("boss", "rev"))
    w.ahead = [w.rng.choice((0, 0, 5, -5, 3600, -7200, 90000, -200000)) for _ in range(3)]
    key_file, first = protect.key_path(w.home), b""
    for _ in range(w.rng.randint(4, 16)):
        pc, what = w.rng.randrange(3), w.rng.choice(("step",) * 7 + (
            "older version", "two at once", "two at once", "backup", "key"))
        w.at(pc)
        w.log.append(f"on {pc}, {what}:")
        if what == "step" or what == "older version" and begins < "V5.6.3":
            w.step()
            w.note()
        elif what == "older version":
            w.step(begins)
            w.at(pc)
            w.note()
        elif what == "backup" and w.files:
            shutil.copyfile(w.rng.choice(w.files), w.reg.path)
        elif what == "two at once":                    # and the sync client keeps one of the files
            w.copy("before")
            for i in (pc, (pc + 1) % 3):
                for _ in range(w.rng.randint(1, 3)):
                    w.at(i)
                    w.step()
                    w.note()
                if i == pc:
                    w.copy("one")
                    shutil.copyfile(w.folder / "before", w.reg.path)
            if w.rng.random() < .5:
                shutil.copyfile(w.folder / "one", w.reg.path)
            del w.files[-2:]
        elif what == "key" and not begins:             # replaced, or the lost one put back
            with open(key_file, "rb") as f:
                other = f.read()
            os.remove(key_file)
            if first:
                with open(key_file, "wb") as f:
                    f.write(first)
            else:
                protect.new_key(w.home)
            protect._cache.clear()
            w.at(pc)
            if not first:
                w.reg.key_replaced("boss")
            first, w.files = b"" if first else other, []        # backups come with their key
        if w.rng.random() < .3:
            w.copy()
        pc = w.rng.randrange(3)
        w.log.append(f"{pc} looks")
        assert registry.other_key(w.home, str(tmp_path / f"pc{pc}")) is None, w.log
        w.at(pc)
        assert w.gets_in("boss") and w.gets_in("rev"), w.log
        if not access.mine(w.reg, "boss"):
            key = w.reg.list_engagements()[0]["eng_key"]
            for by in ("boss", "second"):
                with suppress(ValueError):
                    access.add(w.reg, key, "boss", "Reviewer", WHY, by)
            assert key in access.mine(w.reg, "boss"), w.log
            w.gave_in[key, "boss"] = "Reviewer"
        w.check()


def test_each_way_was_tried():
    """The statements run: one with a mistake in it would try nothing."""
    with closing(sqlite3.connect(":memory:", isolation_level=None)) as c:
        c.executescript(registry.SCHEMA + registry.MEMBERS + ";" + registry.ONE_IN_FORCE)
        for _table, name, kind in registry._missing(c):
            c.execute(f"ALTER TABLE {_table} ADD COLUMN {name} {kind}")
        c.executemany("INSERT INTO access_log (username, event, detail, object, hash) VALUES "
                      "('boss', 'user created', ?, ?, 'h')", [("eve (Preparer)", None)] * 2)
        x = {k: "eve" for k in ("me", "other", "hash", "salt", "whose", "key")} | {
            "n": 7, "file": ":memory:"}
        for sql in BY_HAND:
            for one in sql.split("; ") if sql != FILE else ():
                if not re.match("INSERT INTO access_log SELECT", one):
                    c.execute(one, x)
                if one.startswith("DROP"):
                    c.executescript(registry.MEMBERS + ";" + registry.ONE_IN_FORCE)
