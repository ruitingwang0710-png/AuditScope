"""V6.1: what each computer remembers of the access log, and adds again when it is gone."""
import base64
import datetime as dt
import io
import os
import random
import shutil
import sqlite3
import time

import openpyxl
import pytest

import access
import db
import logcopy
import protect
import registry
import sealing
import security
import workspace
from registry import RESTORED, Registry

PW = {"boss": "tulip-harbour-59", "second": "copper-lantern-41", "pre": "maple-violin-73"}


def new(tmp_path, name="ws", team=False):
    reg = Registry(str(tmp_path / name), team=team, local=str(tmp_path / "pc"))
    reg.create_user("boss", "Boss", "Admin", PW["boss"])
    reg.create_user("second", "Second", "Admin", PW["second"], by="boss")
    reg.create_user("pre", "Pre", "Preparer", PW["pre"], by="boss")
    return again(reg)


def again(reg, local="same"):
    """The program looks again: on this computer, on another one (its folder), or on one that keeps
    nothing (None)."""
    return Registry(reg.home, team=reg.team, local=reg.local if local == "same" else local)


def edit(reg, *sql):
    with sqlite3.connect(reg.path) as c:
        for q in sql:
            c.execute(q)
    c.close()


def added(reg):
    return [r["detail"] for r in reversed(reg.access_log(None)) if r["event"] == RESTORED]


def signed_rows(reg):
    with reg._con() as c:
        return [row for row, sure in registry._rows(c, "1") if sure and row["event"] != RESTORED]


def role(reg, who):
    return (reg.authenticate(who, PW[who]) or {}).get("role")


# ----------------------------------------------------------------- what is gone comes back
@pytest.mark.parametrize("team, counter", [(False, False), (True, False), (False, True)])
def test_rows_cut_off_at_the_end(tmp_path, team, counter):
    """counter: somebody who knows how SQLite counts has set that right, too."""
    reg = new(tmp_path, team=team)
    reg.log("pre", "export", "secret.xlsx", eng_key=1, obj="E-1", rows=500)
    reg.log("pre", "sign-out")
    reg = again(reg)
    before = reg.verify_log()
    edit(reg, "DELETE FROM access_log WHERE log_id>=(SELECT log_id FROM access_log WHERE "
              "event='export')", *["UPDATE sqlite_sequence SET seq=seq-2 WHERE name='access_log'"]
         * counter)
    n = before["rows"] - 1                                         # who has not seen them:
    assert again(reg, None).verify_log()["problems"] == ([] if counter else [
        {"log_id": n, "problem": "末尾少了 2 条记录"}])
    reg = again(reg)
    got = added(reg)
    assert len(got) == 2 and ", pre: export: secret.xlsx [E-1]" in got[0]
    assert ", pre: sign-out []" in got[1] and got[0].startswith(f"no. {before['rows'] - 1}, 20")
    row = next(r for r in reg.access_log(None) if r["event"] == RESTORED and "export" in r[
        "detail"])
    assert (row["username"], row["eng_key"]) == ("system", 1)
    v = reg.verify_log()
    assert [x["event"] for x in v["restored"]] == ["export", "sign-out"]
    assert v["problems"] == ([] if counter else [
        {"log_id": n + 2, "problem": "前面少了 2 条记录（当时的末尾被删除）"}])
    for _ in range(3):                                             # once is enough
        reg = again(reg)
    assert len(added(reg)) == 2


def test_the_report_says_it_too(tmp_path):
    reg = new(tmp_path)
    day, st = dt.date(2026, 12, 1), reg.security_settings()

    def state() -> str:
        book = openpyxl.load_workbook(io.BytesIO(security.ops_report(
            reg, security.run_rules([], "live", st), [], "live", st, day, day)))
        return dict(r[:2] for r in book.worksheets[0].iter_rows(values_only=True))["操作日志校验"]
    reg.log("pre", "export", "secret.xlsx")
    reg = again(reg)
    assert state() == "完整"
    edit(reg, "DELETE FROM access_log WHERE event='export'",
         "UPDATE sqlite_sequence SET seq=seq-1 WHERE name='access_log'")
    reg = again(reg)
    assert state() == "完整；1 条是原记录消失后补记的"


@pytest.mark.parametrize("days, open_", [(6, 1), (8, 0)])
def test_it_is_an_open_item_for_a_week(tmp_path, monkeypatch, days, open_):
    """Its row stays in the log for good; a reviewer is asked to look at it once."""
    past = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)
    monkeypatch.setattr(registry, "_utc_now", lambda: f"{past:%Y-%m-%d %H:%M:%S}")
    reg = new(tmp_path)
    reg.log("pre", "export", "secret.xlsx")
    reg = again(reg)
    edit(reg, "DELETE FROM access_log WHERE event='export'")
    reg = again(reg)
    assert len(added(reg)) == 1 == len(reg.verify_log()["restored"])
    con = db.connect(str(tmp_path / "project.db"))
    said = [x["item"] for x in security.open_items(con, reg) if "自动补记" in x["item"]]
    con.close()
    assert len(said) == open_


def test_a_refused_sign_in_counts_as_a_failed_one(tmp_path):
    """The rule on wrong passwords in a row sees it, too."""
    reg = new(tmp_path)
    edit(reg, "UPDATE users SET role='Admin' WHERE username='pre'", "UPDATE users SET "
         "(password_hash, salt)=(SELECT password_hash, salt FROM users WHERE username='boss') "
         "WHERE username='second'")
    with pytest.raises(registry.Changed):
        again(reg).authenticate("second", PW["boss"])
    got = [(e["user"], e["kind"]) for e in security.workspace_events(reg, reg.security_settings())]
    assert got[-1] == ("second", "login_failed")


def test_an_older_file_put_back(tmp_path):
    reg = new(tmp_path)
    shutil.copyfile(reg.path, tmp_path / "older.db")
    for i in range(5):
        reg.log("pre", "reveal", f"reason {i}")
    reg = again(reg)
    shutil.copyfile(tmp_path / "older.db", reg.path)
    assert [f"reason {i}" in d for i, d in enumerate(added(again(reg)))] == [True] * 5


def test_a_row_from_the_middle(tmp_path):
    reg = new(tmp_path)
    for i in range(4):
        reg.log("pre", "export", f"file {i}")
    reg = again(reg)
    edit(reg, "DELETE FROM access_log WHERE detail='file 1'")
    reg = again(reg)
    assert len(added(reg)) == 1 and "file 1" in added(reg)[0]
    assert len(reg.verify_log()["problems"]) == 1                  # the gap itself stays


@pytest.mark.parametrize("sql, said", [
    ((), []),
    (("DELETE FROM access_log WHERE log_id=2",), [(3, "前面少了 1 条记录")]),
    (("DELETE FROM access_log WHERE log_id=3",), [(4, "前面少了 1 条记录（当时的末尾被删除）")]),
    (("DELETE FROM access_log WHERE log_id=4",), [(5, "链的第一条记录之前有记录被删除")]),
    (("DELETE FROM access_log WHERE log_id=6",),
     [(7, "与上一条记录接不上（前面的记录被删除或改动）")]),
    (("DELETE FROM access_log WHERE log_id=8",), [(8, "末尾少了 1 条记录")]),
    (("COPY 5",), [(9, "与第 5 条相同（被复制到这里）")]),
    (("INSERT INTO access_log (username, event) VALUES ('pre', 'export')",),
     [(9, "插入了未签名的记录")]),
    (("UPDATE access_log SET detail='y' WHERE log_id=7",), [(7, "记录内容被改动")]),
    (("UPDATE access_log SET key_id=NULL", "UPDATE access_log SET detail='y' WHERE log_id=7"),
     [(7, registry.UNNAMED)])])
def test_what_the_check_calls_it(tmp_path, sql, said):
    """Rows 1 to 3 are from before V4.5 and not signed, 4 to 8 are."""
    reg = new(tmp_path)
    reg.log("pre", "export", "x")
    reg.log("pre", "sign-out")
    cols = "at, username, event, detail, eng_key, object, rows, cap, prev_hash, hash, key_id"
    edit(reg, "UPDATE access_log SET log_id=log_id+103", "UPDATE access_log SET log_id=log_id-100",
         *[f"INSERT INTO access_log (log_id, username, event) VALUES ({i}, 'boss', 'sign-in')"
           for i in (1, 2, 3)], "UPDATE sqlite_sequence SET seq=8 WHERE name='access_log'")
    edit(reg, *[f"INSERT INTO access_log ({cols}) SELECT {cols} FROM access_log WHERE log_id="
                f"{q[5:]}" if q.startswith("COPY") else q for q in sql])
    got = again(reg, None).verify_log()["problems"]
    assert [(p["log_id"], p["problem"]) for p in got] == said


def test_any_rows_at_any_time(tmp_path):
    """Whatever is deleted, in whatever order the computers look: each row that a computer has seen
    is in the log, or one that says what stood in it. None is added twice."""
    rng = random.Random(61)
    for n in range(12):
        reg = new(tmp_path / str(n), team=bool(n % 2))
        pcs = [str(tmp_path / str(n) / f"pc{i}") for i in range(3)]
        seen: dict[str, str] = {}
        for step in range(25):
            what = rng.random()
            if what < .5:
                reg.log(rng.choice(["boss", "pre", None]),
                        rng.choice(["export", "sign-out", "view"]), rng.choice([
                            "", "a: b [c]", "多行\n说明", f"x{step}"]),
                        obj=rng.choice([None, "E-7", "#ab12cd34"]))
            elif what < .75:
                with sqlite3.connect(reg.path) as c:
                    ids = [i for i, in c.execute("SELECT log_id FROM access_log")]
                    gone = ids[rng.randrange(len(ids)):] if ids and what < .65 else ids[1:3]
                    c.executemany("DELETE FROM access_log WHERE log_id=?", [(i,) for i in gone])
                    if rng.random() < .5:                          # and the counter is set back
                        c.execute("UPDATE sqlite_sequence SET seq=(SELECT MAX(log_id) FROM "
                                  "access_log) WHERE name='access_log'")
                c.close()
            else:
                again(reg, rng.choice(pcs))
                seen |= {r["hash"]: registry.as_it_was({**r, "log_id": "?"})
                         for r in signed_rows(reg)}
        for pc in pcs * 2:
            again(reg, pc)
        there = {r["hash"] for r in signed_rows(reg)}
        with reg._con() as c:
            said = [registry.link(r)[0] for r, sure in registry._rows(c, "event=?", (RESTORED,))
                    if sure]
        assert all(h in there or h[:16] in said for h in seen), n
        assert len(said) == len(set(said)), n
        total = len(reg.access_log(None))
        for pc in pcs:
            assert len(again(reg, pc).access_log(None)) == total


def test_another_row_in_its_place(tmp_path):
    """As many rows as before, and the last one is the same."""
    reg = new(tmp_path)
    for x in ("file 1", "file 2", "file 3"):
        reg.log("pre", "export", x)
    reg = again(reg)
    edit(reg, "DELETE FROM access_log WHERE detail='file 1'",
         "INSERT INTO access_log (log_id, username, event, detail, prev_hash, hash) VALUES "
         "(0, 'pre', 'view', 'x', '', 'made up')")
    reg = again(reg)
    assert len(added(reg)) == 1 and "file 1" in added(reg)[0]
    before = len(reg.access_log(None))
    assert len(again(reg).access_log(None)) == before


def test_a_copied_or_moved_row_is_no_other_row(tmp_path):
    """The row counts where this computer has first seen it, and only once."""
    reg = new(tmp_path)
    reg.log("pre", "export", "secret.xlsx")
    reg = again(reg)
    cols = "at, username, event, detail, prev_hash, hash, key_id"
    edit(reg, f"INSERT INTO access_log ({cols}) SELECT {cols} FROM access_log WHERE event='export'",
         "UPDATE access_log SET log_id=0 WHERE event='export' AND log_id=4")
    reg = again(reg)
    assert [d.partition(",")[0] for d in added(reg)] == ["no. 4"]
    edit(reg, "DELETE FROM access_log WHERE log_id=0 OR log_id>3")
    reg = again(reg)
    assert [d.partition(",")[0] for d in added(reg)] == ["no. 4"]


# ----------------------------------------------------------------- more than one computer
def test_what_another_computer_has_added_is_remembered_too(tmp_path):
    """This one has never seen the row itself, only the one that tells of it. The older file is
    put back again, and this computer is the first to look."""
    reg, other = new(tmp_path), str(tmp_path / "pc2")
    shutil.copyfile(reg.path, tmp_path / "older.db")
    reg.set_active("second", False, "boss")
    reg = again(reg)
    shutil.copyfile(tmp_path / "older.db", reg.path)
    again(reg)
    for _ in range(3):
        assert role(again(reg, other), "second") is None
        shutil.copyfile(tmp_path / "older.db", reg.path)
        assert role(again(reg, None), "second") == "Admin"
        told = [d for d in added(again(reg, other)) if "user deactivated" in d]
        assert len(told) == 1 and told[0].count("no. ") == 1       # not one inside the other
    assert len([d for d in added(again(reg)) if "user deactivated" in d]) == 1


def test_nobody_makes_a_computer_forget_what_it_was_told(tmp_path):
    """A row that only looks like the one that is gone: its hash is in the log for all to read."""
    reg, other = new(tmp_path), str(tmp_path / "pc2")
    shutil.copyfile(reg.path, tmp_path / "older.db")
    reg.set_active("second", False, "boss")
    reg = again(reg)
    shutil.copyfile(tmp_path / "older.db", reg.path)
    again(again(reg), other)
    with reg._con() as c:
        own = registry.link(registry._rows(c, "event=?", (RESTORED,))[0][0])[0]
    edit(reg, "INSERT INTO access_log (username, event, hash, prev_hash) VALUES "
              f"('pre', 'view', '{own}{'0' * 48}', '')")
    again(reg, other)
    shutil.copyfile(tmp_path / "older.db", reg.path)
    assert role(again(reg, other), "second") is None


# ----------------------------------------------------------------- clocks
def test_a_clock_that_is_ahead(tmp_path, monkeypatch):
    """The first computer was two days ahead when it made the account. Another one deactivates it,
    and that row is lost and comes back: it is still the later of the two."""
    hour = [48]
    monkeypatch.setattr(registry, "_utc_now", lambda: f"2026-12-{1 + hour[0] // 24:02d} "
                                                      f"{hour[0] % 24:02d}:00:00")
    reg, other = new(tmp_path), str(tmp_path / "pc2")
    hour[0] = 1
    again(reg, other)
    shutil.copyfile(reg.path, tmp_path / "older.db")
    reg.set_active("second", False, "boss")
    again(reg, other)
    shutil.copyfile(tmp_path / "older.db", reg.path)
    hour[0] = 2
    again(reg, other)
    for hour[0] in (3, 90):                                        # before and after that time
        r = again(reg, None)
        assert role(r, "second") is None and r.odd_accounts()[0]["username"] == "second"
    reg.set_active("second", True, "boss")
    hour[0] = 4                                                    # what comes now is later still
    reg.set_role("second", "Preparer", "boss")
    for hour[0] in (5, 90):
        assert role(again(reg, None), "second") == "Preparer"


def test_a_row_behind_one_that_tells_of_another(tmp_path, monkeypatch):
    """The first computer is two days ahead when it brings the account back. Another one ends it
    again, right behind a row that tells of an export that was gone. Both rows get lost, and what
    the export stood behind is all that shows the order."""
    hour = [0]
    monkeypatch.setattr(registry, "_utc_now", lambda: f"2026-12-{1 + hour[0] // 24:02d} "
                                                      f"{hour[0] % 24:02d}:00:00")
    reg = new(tmp_path)
    reg.set_active("second", False, "boss")
    hour[0] = 48
    reg.set_active("second", True, "boss")
    reg = again(reg)
    shutil.copyfile(reg.path, tmp_path / "older.db")
    hour[0] = 1
    reg.log("pre", "export", "x")
    reg = again(reg)
    shutil.copyfile(tmp_path / "older.db", reg.path)
    reg = again(reg)
    hour[0] = 2
    reg.set_active("second", False, "boss")
    reg = again(reg)
    shutil.copyfile(tmp_path / "older.db", reg.path)
    reg = again(reg)
    assert [d.split(": ")[1] for d in added(reg)] == ["export", "user deactivated"]
    for hour[0] in (3, 90):                                        # before and after that time
        assert role(again(reg, None), "second") is None


@pytest.mark.parametrize("clocks", [(0, 0, 0), (0, 3600, -7200), (0, 90000, -200000)])
def test_the_order_is_that_of_the_chain(tmp_path, monkeypatch, clocks):
    """Three computers with these seconds on their clocks; files are put back, rows taken out.
    Whoever wrote a row had those before it in the file, and those that rows there tell of. That
    order is kept, and each row that a computer has seen is there once."""
    rng, now = random.Random(sum(clocks)), [0]
    monkeypatch.setattr(registry, "stretched", lambda *a: repr(a).encode())
    monkeypatch.setattr(registry, "_utc_now", lambda: time.strftime(
        "%Y-%m-%d %H:%M:%S", time.gmtime(1_800_000_000 + now[0] + now[1])))
    for n in range(12):
        home, files, rows, seen = tmp_path / str(n), [], {}, set()

        def at(i):
            now[1:] = [clocks[i]]
            r = Registry(str(home), local=str(home / f"pc{i}"))
            with r._con() as c:
                for x, _ in registry._rows(c, "1"):
                    rows.setdefault(x["hash"][:16], x)
                    seen.add(registry.link(x)[0])
            return r

        at(0).create_user("boss", "Boss", "Admin", PW["boss"])
        at(0).create_user("pre", "Pre", "Preparer", PW["pre"], by="boss")
        for _ in range(rng.randrange(5, 35)):
            what, r, now[0] = rng.random(), at(rng.randrange(3)), now[0] + rng.choice((0, 1, 5000))
            if what < .45:
                r.set_role("pre", rng.choice(registry.ROLES), "boss")
            elif what < .6:
                r.set_active("pre", rng.random() < .5, "boss")
            elif what < .7:
                r.log("pre", "view", "x")
            elif what < .8 or not files:
                files.append(home / f"file{len(files)}")
                shutil.copyfile(r.path, files[-1])
            elif what < .9:
                shutil.copyfile(rng.choice(files), r.path)
            else:
                at(0), at(1), at(2)
                edit(r, f"DELETE FROM access_log WHERE log_id={rng.randrange(3, 9)}")
        at(0), at(1)
        with at(2)._con() as c:
            there = [x for x, sure in registry._rows(c, "1") if sure]
            got = [x["own"] for x in registry.in_order(c, there, registry.ACCOUNT)]
        assert sorted(got) == sorted(x for x in seen if x in rows and rows[x][
            "event"] in registry.ACCOUNT), n
        before = {x["hash"][:16]: {registry.link(x)[0], x["prev_hash"][:16]} for x in there}
        before |= {a: {b} for a, b in (registry.link(x) for x in there if x["event"] == RESTORED)}
        for i, a in enumerate(got):
            todo, met = {a}, set()
            while todo:
                met |= todo
                todo = {y for x in todo for y in before.get(x, ())} - met
            assert not met & {*got[i + 1:]}, (n, i)
        if not any(clocks):
            assert [rows[x]["at"] for x in got] == sorted(rows[x]["at"] for x in got)


def test_the_second_computer_does_not_add_it_too(tmp_path):
    reg, other = new(tmp_path, team=True), str(tmp_path / "pc2")
    reg.log("pre", "export", "secret.xlsx")
    again(reg), again(reg, other)
    edit(reg, "DELETE FROM access_log WHERE event='export'")
    assert len(added(again(reg, other))) == 1 and len(added(again(reg))) == 1


def test_two_computers_save_at_the_same_time(tmp_path):
    """The sync client keeps one of the two files. What the other one had written is not lost, and
    as nobody's rights were in it, nothing has to be confirmed."""
    reg, other = new(tmp_path, team=True), str(tmp_path / "pc2")
    again(reg, other)
    shutil.copyfile(reg.path, tmp_path / "both.db")
    reg.log("pre", "sign-in"), reg.log("pre", "view", "11")
    again(reg)
    shutil.copyfile(tmp_path / "both.db", reg.path)                # the other computer's file ...
    again(reg, other).log("second", "sign-in")                     # ... with what it had written
    reg = again(reg)
    assert [d.split(": ", 1)[1] for d in added(reg)] == ["sign-in []", "view: 11 []"]
    log = reg.verify_log()
    assert log["ok"] and access.doubtful(log) == (set(), registry.NOWHERE)
    assert access.to_confirm(reg) == {}


def test_a_made_up_row_does_not_stand_for_the_lost_one(tmp_path):
    reg = new(tmp_path)
    reg.log("pre", "export", "secret.xlsx")
    reg = again(reg)
    with sqlite3.connect(reg.path) as c:
        mark = c.execute("SELECT substr(hash, 1, 16) FROM access_log WHERE event='export'"
                         ).fetchone()[0]
        c.execute("DELETE FROM access_log WHERE event='export'")
        c.execute("INSERT INTO access_log (username, event, detail, object, hash, prev_hash) "
                  "VALUES ('system', ?, 'nothing', ?, 'x', '')", (RESTORED, mark))
    c.close()
    assert any("secret.xlsx" in d for d in added(again(reg)))


def test_a_row_put_into_the_copy_is_not_taken_for_true(tmp_path):
    reg = new(tmp_path)
    with sqlite3.connect(os.path.join(reg.local, logcopy.FILE)) as mine:
        mine.execute("INSERT INTO seen (log_id, at, username, event, detail, prev_hash, hash) "
                     "VALUES (2, '2026-12-30 01:00:00', 'boss', 'user deactivated', 'second', '', "
                     "'made up')")
    mine.close()
    reg = again(reg)
    assert added(reg) == ["1 more, signed with an earlier key: from no. 2 to no. 2"]
    assert role(reg, "second") == "Admin" and len(added(again(reg))) == 1


def test_an_altered_row_of_an_earlier_key_is_told_once(tmp_path, monkeypatch):
    """Nobody can say whether the log or the copy is right. It is not looked into each time."""
    reg = new(tmp_path)
    monkeypatch.setenv("AUDITSCOPE_MASTER_KEY", base64.b64encode(b"another key" + b"!" * 21
                                                                 ).decode())
    reg = again(reg)
    edit(reg, "UPDATE access_log SET detail='nobody' WHERE log_id=2")
    reg = again(reg)
    assert added(reg) == []
    reg.log("pre", "export", "x")
    reg = again(reg)
    edit(reg, "DELETE FROM access_log WHERE event='export'")
    with reg._con() as c:
        assert [row["event"] for row in logcopy.look(reg.local, c)] == ["export"]


def test_a_password_in_the_wrong_field_is_not_repeated(tmp_path):
    """The versions before V6.1 wrote down as a name whatever was typed at a failed sign-in."""
    reg, typed = new(tmp_path), "Kupfer Laterne 41!"
    reg.log(typed, "failed sign-in")
    reg = again(reg)
    edit(reg, "DELETE FROM access_log WHERE event='failed sign-in'")
    reg = again(reg)
    assert len(added(reg)) == 1 and f", {registry.nobodys(typed)}: failed sign-in" in added(reg)[0]
    assert "Laterne" not in str(reg.access_log(None))


# ----------------------------------------------------------------- it takes away, it does not give
def test_a_deactivated_account_does_not_come_back(tmp_path):
    reg = new(tmp_path)
    reg.set_active("second", False, "boss")
    reg = again(reg)
    edit(reg, "DELETE FROM access_log WHERE event='user deactivated'",
         "UPDATE users SET active=1 WHERE username='second'")
    assert role(again(reg, None), "second") == "Admin"             # nobody has noticed so far
    reg = again(reg)
    for r in (reg, again(reg, None)):                              # from now on it holds everywhere
        assert role(r, "second") is None and r.user("second") is None
    said = " ".join(zh for zh, _en in access.past_the_program(reg))
    assert "账号 second：账号表写的是“管理员，启用”，日志记的是“管理员，停用”" in said
    reg.set_active("second", True, "boss")                         # an administrator still can
    assert role(reg, "second") == "Admin"


def test_a_lowered_role_stays_low_and_a_raised_one_is_not_given(tmp_path):
    reg = new(tmp_path)
    shutil.copyfile(reg.path, tmp_path / "older.db")
    reg.set_role("second", "Preparer", "boss")
    reg.set_role("pre", "Reviewer", "boss")
    reg = again(reg)
    shutil.copyfile(tmp_path / "older.db", reg.path)
    reg = again(reg)
    assert len(added(reg)) == 2
    assert (role(reg, "second"), role(reg, "pre")) == ("Preparer", "Preparer")


def test_a_removed_member_does_not_come_back(tmp_path):
    reg = new(tmp_path)
    k = reg.create_engagement("甲项目", "boss")
    access.add(reg, k, "pre", "Preparer", "执行审计程序", "boss")
    reg = again(reg)
    with reg._con() as c:
        n = c.execute("SELECT MAX(member_id) FROM engagement_members").fetchone()[0]
    access.remove(reg, k, "pre", "已离开项目组", "boss")
    reg = again(reg)
    edit(reg, "DELETE FROM access_log WHERE event='member removed'",
         f"UPDATE engagement_members SET ended_at=NULL, ended_by=NULL WHERE member_id={n}")
    assert access.verify(again(reg, None)) == []                   # nobody else could tell
    reg = again(reg)
    assert access.verify(reg) == [{"eng_key": k, "username": "pre", "table": ("Preparer", None),
                                   "log": None}]
    says = sealing.log_says(reg)                                   # so nobody hands them the key
    assert (k, "pre") not in says["access"] and says["gap"] > registry.NOWHERE
    assert k not in access.mine(reg, "pre")


def test_who_had_which_rights_is_confirmed_once_more(tmp_path):
    reg = new(tmp_path)
    reg.set_role("pre", "Preparer", "boss")
    reg = again(reg)
    edit(reg, "DELETE FROM access_log WHERE event='role changed'")
    reg = again(reg)
    assert set(access.to_confirm(reg)) == {"boss", "second", "pre"}
    zh, en = access.past_the_program(reg)[0]
    assert "附近被删改过" in zh and "boss（管理员，启用）" in zh and "pre (Preparer, active)" in en
    with pytest.raises(ValueError, match="另一位管理员"):
        reg.confirm_accounts(["boss", "pre"], "boss")
    with pytest.raises(ValueError, match="至少选择"):
        reg.confirm_accounts([], "boss")
    with pytest.raises(ValueError, match="只有管理员"):
        reg.confirm_accounts(["pre"], "pre")
    assert set(access.to_confirm(reg)) == {"boss", "second", "pre"}
    reg.confirm_accounts(["second", "pre"], "boss")
    assert set(access.to_confirm(reg)) == {"boss"}
    reg.confirm_accounts(["boss"], "second")
    assert access.to_confirm(reg) == {} == access.to_confirm(again(reg))
    assert access.past_the_program(reg) == [] == reg.odd_accounts()
    assert {role(reg, u) for u in PW} == {"Admin", "Preparer"}


def test_after_an_older_file_everybody_is_confirmed_too(tmp_path):
    """There is no gap to be seen. But where a row on rights was missing, there may have been more
    that this computer has never seen. An export that was missing says nothing about rights."""
    reg = new(tmp_path)
    shutil.copyfile(reg.path, tmp_path / "older.db")
    for change, confirm in ((lambda: reg.log("pre", "export", "x"), set()),
                            (lambda: reg.set_active("second", False, "boss"), {*PW})):
        change()
        reg = again(reg)
        shutil.copyfile(tmp_path / "older.db", reg.path)
        reg = again(reg)
        assert len(added(reg)) and reg.verify_log()["problems"] == []
        assert set(access.to_confirm(reg)) == confirm


def test_ended_and_given_again_and_both_rows_gone(tmp_path):
    """Both count again, in the order in which they were written."""
    reg = new(tmp_path)
    reg.set_active("second", False, "boss"), reg.set_active("second", True, "boss")
    reg = again(reg)
    edit(reg, "DELETE FROM access_log WHERE event IN ('user deactivated', 'user activated')")
    reg = again(reg)
    assert len(added(reg)) == 2 and role(reg, "second") == "Admin"


def test_the_only_administrator_confirms_their_own(tmp_path):
    reg = Registry(str(tmp_path / "ws"), local=str(tmp_path / "pc"))
    reg.create_user("boss", "Boss", "Admin", PW["boss"])
    reg.create_user("pre", "Pre", "Preparer", PW["pre"], by="boss")
    # an administrator who is one in the table only is none
    edit(reg, "UPDATE users SET role='Admin' WHERE username='pre'")
    reg.confirm_accounts(["boss"], "boss")
    assert [r["detail"] for r in reg.access_log(1)] == ["boss (Admin)"]
    reg.set_role("pre", "Preparer", "boss")
    reg.set_active("pre", False, "boss")
    reg.confirm_accounts(["pre"], "boss")
    assert [r["detail"] for r in reg.access_log(1)] == ["pre (Preparer), inactive"]
    assert reg.odd_accounts() == [] and role(reg, "pre") is None


def test_the_program_signs_no_account_after_a_cut(tmp_path):
    """The log cut back to where it was before V6.1 noted the accounts, with a role of one's own
    choice in the table: on a computer that has seen more, it is not noted again."""
    reg = Registry(str(tmp_path / "old"), local=str(tmp_path / "pc"))
    reg.create_user("boss", "Boss", "Admin", PW["boss"])
    reg.create_user("pre", "Pre", "Preparer", PW["pre"], by="boss")
    with sqlite3.connect(reg.path) as c:
        c.execute("UPDATE access_log SET hash=NULL, prev_hash=NULL, key_id=NULL")
    c.close()
    logcopy.begin(reg.local)
    reg = again(again(reg))
    assert sum(r["event"] == "account carried over" for r in reg.access_log(None)) == 2
    edit(reg, "DELETE FROM access_log WHERE hash IS NOT NULL",
         "UPDATE sqlite_sequence SET seq=2 WHERE name='access_log'",
         "UPDATE users SET role='Admin' WHERE username='pre'")
    reg = again(reg)
    assert not any(r["event"] == "account carried over" for r in reg.access_log(None))
    assert (role(reg, "pre"), role(reg, "boss")) == ("Preparer", "Admin")


# ----------------------------------------------------------------- the copy itself
def test_a_new_workspace_in_the_same_folder(tmp_path):
    reg = new(tmp_path)
    reg.log("pre", "export", "of the old one")
    again(reg)
    os.remove(reg.path)
    reg = again(reg)
    assert reg.access_log(None) == []                              # it waits for the first account
    reg.create_user("lead", "Lead", "Admin", PW["boss"])
    reg = again(reg)
    assert added(reg) == [] and [r["username"] for r in reg.access_log(None)] == ["lead"]
    assert len([f for f in os.listdir(reg.local) if f.startswith("log.copy")]) == 2     # kept aside


def test_publishing_begins_a_new_copy(tmp_path, monkeypatch):
    monkeypatch.setenv("AUDITSCOPE_CONFIG", str(tmp_path / "cfg"))
    reg = new(tmp_path)
    dst = str(tmp_path / "team")
    cache = workspace.Workspace(dst).cache
    os.makedirs(cache)
    shutil.copyfile(os.path.join(reg.local, logcopy.FILE), os.path.join(cache, logcopy.FILE))
    with sqlite3.connect(os.path.join(cache, logcopy.FILE)) as mine:
        mine.execute("UPDATE seen SET log_id=log_id+100")
    mine.close()
    workspace.publish(reg.home, dst, "boss")
    assert added(Registry(dst, team=True, local=cache)) == []


def test_a_damaged_copy_is_put_aside(tmp_path):
    reg = new(tmp_path)
    path = os.path.join(reg.local, logcopy.FILE)
    with open(path, "wb") as f:
        f.write(b"not a database at all" * 500)
    again(reg).log("pre", "export", "x")
    reg = again(reg)
    edit(reg, "DELETE FROM access_log WHERE event='export'")
    assert len(added(again(reg))) == 1


def test_a_folder_that_cannot_be_written_now(tmp_path, monkeypatch):
    reg = new(tmp_path)
    reg.log("pre", "export", "x")
    reg = again(reg)
    edit(reg, "DELETE FROM access_log WHERE event='export'")
    with monkeypatch.context() as m:
        m.setattr(Registry, "write", lambda self: (_ for _ in ()).throw(TimeoutError("busy")))
        assert added(again(reg)) == []
    assert len(added(again(reg))) == 1


def test_the_copy_is_for_this_account_on_the_computer_only(tmp_path):
    reg = new(tmp_path)
    path = os.path.join(reg.local, logcopy.FILE)
    if os.name == "posix":
        assert os.stat(path).st_mode & 0o077 == 0
    assert not any(f.startswith("log.copy") for f in os.listdir(reg.home))


def test_without_a_folder_nothing_is_kept(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(logcopy, "keep", lambda reg: pytest.fail("no folder"))
    reg = Registry(str(tmp_path / "ws"))
    reg.create_user("boss", "Boss", "Admin", PW["boss"])
    Registry(reg.home)
    assert os.listdir(tmp_path) == ["ws"]


def test_what_an_altered_row_said_before(tmp_path):
    reg = new(tmp_path)
    reg.log("pre", "export", "secret.xlsx")
    reg = again(reg)
    edit(reg, "UPDATE access_log SET detail='nothing' WHERE event='export'")
    ids = again(reg).verify_log()["altered"]
    assert len(ids) == 1 and "pre: export: secret.xlsx" in logcopy.original(reg.local, ids)[ids[0]]
    assert logcopy.original(None, ids) == {} == logcopy.original(str(tmp_path / "none"), ids)
    with sqlite3.connect(os.path.join(reg.local, logcopy.FILE)) as mine:   # somebody changed both
        mine.execute("UPDATE seen SET detail='something else' WHERE event='export'")
    mine.close()
    assert logcopy.original(reg.local, ids) == {}


@pytest.mark.parametrize("row, was", [
    ({"event": "user deactivated", "detail": "gone", "object": None},
     ("user deactivated", "gone", "")),
    ({"event": "sign-out", "detail": "", "object": None}, ("sign-out", "", "")),
    ({"event": "role changed", "detail": "a -> Admin", "object": "x"},
     ("role changed", "a -> Admin", "x")),
    ({"event": "member removed", "detail": "left: for: good [1]", "object": "pre"},
     ("member removed", "left: for: good [1]", "pre")),
    ({"event": "export", "detail": "两行\n说明", "object": "E-1"}, ("export", "两行\n说明", "E-1"))])
def test_what_stood_in_it_can_be_read_again(row, was):
    text = registry.as_it_was({"log_id": 7, "at": "2026-12-30 01:02:03", "username": None, **row})
    assert text.startswith("no. 7, 2026-12-30 01:02:03, -: ")
    assert registry._was(text) == {"log_id": 7, "at": "2026-12-30 01:02:03", "username": "-",
                                   **dict(zip(("event", "detail", "object"), was))}


def test_a_long_log_does_not_slow_the_pages_down(tmp_path):
    reg = new(tmp_path)
    key, prev = protect.log_key(), reg.verify_log()["head"]
    with sqlite3.connect(reg.path) as c:
        rows = []
        for i in range(30_000):
            row = {"at": f"2026-12-{1 + i // 1100:02} 01:00:00", "username": "pre", "event": "view",
                   "detail": str(i), "eng_key": 1, "object": None, "rows": None, "cap": None}
            h = registry._chain_hash(prev, row, key)
            rows.append((*row.values(), prev, h, protect.keys().fingerprint))
            prev = h
        c.executemany("INSERT INTO access_log (at, username, event, detail, eng_key, object, rows, "
                      "cap, prev_hash, hash, key_id) VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
    c.close()
    again(reg)                                                     # copies them
    t = time.process_time()
    for _ in range(10):
        again(reg)
    each = (time.process_time() - t) / 10
    assert each < .1, each
    edit(reg, "DELETE FROM access_log WHERE log_id>29000")
    t = time.process_time()
    reg = again(reg)
    assert len(added(reg)) == 1003 and time.process_time() - t < 5
    assert len(reg.verify_log()["problems"]) == 1
