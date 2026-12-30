"""V5.7: who may open which engagement - the rules in access.py, what the log says about them and
the prompts. The pages are in test_v57_access_pages.py.

Until V5.6 every account opened every engagement of its workspace."""
import datetime as dt
import io
import sqlite3

import openpyxl
import pytest

import access
import db
import registry
import security
import workspace
from registry import Registry, append_log

PEOPLE = {"boss": "Admin", "rev": "Reviewer", "prep": "Preparer", "other": "Preparer"}


@pytest.fixture
def reg(tmp_path, monkeypatch):
    """Four accounts and one engagement, made by the reviewer."""
    monkeypatch.setattr(registry, "PBKDF2_ITERATIONS", 1000)
    r = Registry(str(tmp_path / "home"))
    for u, role in PEOPLE.items():
        r.create_user(u, u.title(), role, "only-for-this-test")
    assert r.create_engagement("甲项目", "rev") == 1
    return r


@pytest.fixture
def clock(monkeypatch):
    """Moves the clock that the log and the access rows are written with."""
    def later(**kw):
        at = dt.datetime.now(dt.timezone.utc) + dt.timedelta(**kw)
        monkeypatch.setattr(registry, "_utc_now", lambda: at.strftime("%Y-%m-%d %H:%M:%S"))
    return later


def opens(r) -> dict:
    """Who may open engagement 1, and as what."""
    return {u: access.mine(r, u)[1]["rights"] for u in PEOPLE if 1 in access.mine(r, u)}


def sql(r, text: str, *args) -> list:
    with sqlite3.connect(r.path) as c:
        return c.execute(text, args).fetchall()


def consistent(r) -> bool:
    return access.verify(r) == [] and r.verify_log()["ok"]


def prompts(r, rule: str) -> list[dict]:
    st_ = r.security_settings()
    res = security.run_rules(security.workspace_events(r, st_), "live", st_, set(PEOPLE))
    return [f for f in res["flags"] if f["rule"] == rule]


# ----------------------------------------------------------------- coming from an older version
def older(home: str) -> None:
    """A workspace as V5.6 has left it."""
    with sqlite3.connect(home + "/auditscope_registry.db") as c:
        c.executescript(registry.SCHEMA)
        for table, name, ctype in registry._missing(c):
            c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ctype}")
        c.executemany("INSERT INTO users (username, display_name, role, password_hash, salt, "
                      "active, created_at) VALUES (?,?,?,'','',?,'2026-01-01 00:00:00')",
                      [*[(u, u, role, 1) for u, role in PEOPLE.items()], ("gone", "", "Admin", 0)])
        c.executemany("INSERT INTO engagements (name, db_file, status, created_by, created_at) "
                      "VALUES (?,'',?,'boss','2026-02-01 00:00:00')",
                      [("甲项目", "Active"), ("乙项目", "Archived")])
        for u, role in (*PEOPLE.items(), ("gone", "Admin")):
            append_log(c, "boss", "user created", f"{u} ({role})")
        append_log(c, "boss", "user deactivated", "gone")
        append_log(c, "boss", "engagement created", "1: 甲项目")
        append_log(c, "system", "engagement registered", "2: 乙项目 (auditscope.db)")
        append_log(c, "boss", "sign-in")


@pytest.mark.parametrize("team", [False, True])
def test_an_upgrade_takes_nothing_away(tmp_path, team):
    older(str(tmp_path))
    r = Registry(str(tmp_path), team=team)
    want = {"boss": "Reviewer", "rev": "Reviewer", "prep": "Preparer", "other": "Preparer"}
    assert opens(r) == want and all(2 in access.mine(r, u) for u in PEOPLE)
    assert not access.mine(r, "gone") and consistent(r)
    log = {(x["eng_key"], x["object"], x["detail"]) for x in r.access_log(None)
           if (x["username"], x["event"]) == ("system", "access carried over")}
    assert log == {(k, u, f"{role}: from before V5.7") for k in (1, 2) for u, role in want.items()}
    rows = access.listing(r, r.security_settings(), "boss")          # but somebody looks at it once
    assert {(x["username"], x["state"], x["engagement"]) for x in rows} == {
        (u, "due", "甲项目") for u in PEOPLE}
    assert all("unused" in x["hints"] for x in rows)                 # as old as the account
    n = sql(r, "SELECT COUNT(*) FROM engagement_members")
    Registry(str(tmp_path), team=team)
    assert sql(r, "SELECT COUNT(*) FROM engagement_members") == n
    assert len(r.access_log(None)) == 9 + 5 + 8          # V5.6, then accounts and members, once


def test_an_engagement_made_by_an_older_version(reg):
    """In a shared folder somebody still uses V5.6: its engagements have no member."""
    with sqlite3.connect(reg.path) as c:
        for k, name, by in ((2, "乙", "prep"), (3, "丙", "somebody-gone")):
            c.execute("INSERT INTO engagements (name, db_file, created_by) VALUES (?,'',?)",
                      (name, by))
            append_log(c, by, "engagement created", f"{k}: {name}")
        # V6.1: one that no version has made, every one has noted them. Whose name stands in the
        # table does not count, and nobody else gets it either.
        c.execute("INSERT INTO engagements (name, db_file, created_by) VALUES ('丁','','prep')")
    r = Registry(reg.home, team=True)
    assert {u: sorted(access.mine(r, u)) for u in PEOPLE} == {
        "boss": [3], "rev": [1], "prep": [2], "other": []}
    assert consistent(r)


def test_a_database_from_before_v37_is_open_at_once(reg):
    k = reg.register_existing(reg.engagement_path(1), "旧库")
    assert list(access.mine(reg, "boss")) == [k] and consistent(reg)


def test_a_published_workspace_keeps_its_members(reg, tmp_path):
    access.add(reg, 1, "prep", "Preparer", "负责收入循环", "rev")
    workspace.publish(reg.home, str(tmp_path / "team"), "boss")
    r = Registry(str(tmp_path / "team"), team=True)
    assert opens(r) == {"rev": "Reviewer", "prep": "Preparer"} and consistent(r)


# ----------------------------------------------------------------- giving and ending access
def test_a_new_engagement_is_its_creators_alone(reg):
    assert opens(reg) == {"rev": "Reviewer"}
    k = reg.create_engagement("乙", "prep")
    assert access.mine(reg, "prep")[k]["rights"] == "Preparer" and consistent(reg)
    assert not prompts(reg, "DS-08")                                 # not access given to oneself


def test_who_decides(reg):
    add = lambda who, role, by: access.add(reg, 1, who, role, "负责收入循环", by)  # noqa: E731
    for who, role, by, why in (
            ("prep", "Preparer", "prep", "只有管理员和本项目的复核人"),
            ("other", "Preparer", "prep", "只有管理员和本项目的复核人"),
            ("boss", "Reviewer", "boss", "职责分离"),                 # rev could do it
            ("prep", "Reviewer", "rev", "也只能是编制人"),
            ("nobody", "Preparer", "rev", "用户不存在"),
            ("prep", "Admin", "rev", "must be one of")):
        with pytest.raises(ValueError, match=why):
            add(who, role, by)
    with pytest.raises(ValueError, match="授权理由"):
        access.add(reg, 1, "prep", "Preparer", "  好 ", "rev")
    assert opens(reg) == {"rev": "Reviewer"}
    add("prep", "Preparer", "rev")
    add("other", "Preparer", "boss")                                 # an administrator: anywhere
    assert opens(reg) == {"rev": "Reviewer", "prep": "Preparer", "other": "Preparer"}
    with pytest.raises(ValueError, match="已经是项目成员"):
        add("prep", "Preparer", "rev")
    assert access.manages(reg, "boss") == {1} == access.manages(reg, "rev")
    assert access.manages(reg, "prep") == set() and consistent(reg)


def test_nobody_changes_their_own_access(reg):
    access.add(reg, 1, "boss", "Preparer", "协助编制底稿", "rev")
    for who in ("boss", "rev"):
        with pytest.raises(ValueError, match="职责分离"):
            access.change(reg, 1, who, "Reviewer", "想要更多权限", who, "2030-01-01 00:00:00")
        with pytest.raises(ValueError, match="职责分离"):
            access.review(reg, 1, [who], [], who)
    access.change(reg, 1, "boss", "Reviewer", "改为负责复核", "rev")
    with pytest.raises(ValueError, match="都没有变化"):
        access.change(reg, 1, "boss", "Reviewer", "改为负责复核", "rev")
    access.remove(reg, 1, "rev", "转到其他项目", "rev")                 # giving it back: any time
    assert opens(reg) == {"boss": "Reviewer"} and consistent(reg)
    assert [(x["username"], x["end_reason"]) for x in access.former(reg, 1)] == [
        ("rev", "转到其他项目"), ("boss", "changed")]


def test_the_only_administrator_can_let_themself_in(reg):
    """Nobody else could: there is no reviewer in the engagement and no second administrator."""
    access.remove(reg, 1, "rev", "转到其他项目", "rev")
    assert access.alone(reg, 1, "boss") and opens(reg) == {}
    access.add(reg, 1, "boss", "Reviewer", "接手这个项目", "boss")
    assert opens(reg) == {"boss": "Reviewer"} and consistent(reg)
    flag, = prompts(reg, "DS-08")                                    # and somebody looks at it
    assert (flag["user"], flag["severity"]) == ("boss", "High") and "接手这个项目" in flag["message"]
    reg.create_user("boss2", "Boss 2", "Admin", "only-for-this-test")
    assert not access.alone(reg, 1, "boss")


def test_the_lower_role_counts(reg):
    k = reg.create_engagement("乙", "rev")
    access.add(reg, 1, "boss", "Preparer", "协助编制底稿", "rev")
    assert opens(reg)["boss"] == "Preparer"
    with pytest.raises(ValueError, match="只有管理员和本项目的复核人"):
        access.add(reg, 1, "prep", "Preparer", "负责收入循环", "other")
    reg.set_role("rev", "Preparer", "boss")                          # everywhere, at once
    assert {access.mine(reg, "rev")[x]["rights"] for x in (1, k)} == {"Preparer"}
    assert access.manages(reg, "rev") == set()
    row, = [x for x in access.listing(reg, reg.security_settings())
            if x["username"] == "rev" and x["eng_key"] == 1]
    assert "lower" in row["hints"]


def test_a_deactivated_account_opens_nothing(reg):
    access.add(reg, 1, "prep", "Preparer", "负责收入循环", "rev")
    reg.set_active("prep", False, "boss")
    assert reg.user("prep") is None and opens(reg) == {"rev": "Reviewer"}
    row, = [x for x in access.listing(reg, reg.security_settings()) if x["username"] == "prep"]
    assert row["hints"] == ["inactive"]                              # the review takes it away
    with pytest.raises(ValueError, match="已停用"):
        access.change(reg, 1, "prep", "Preparer", "延长一个月", "rev", "2030-01-01 00:00:00")


def test_access_runs_out(reg, clock):
    day = dt.date.today() + dt.timedelta(days=20)
    until = access.last_moment(day, "Asia/Shanghai")
    assert until.endswith("15:59:59")                                # midnight in Shanghai
    access.add(reg, 1, "prep", "Preparer", "支援两周", "rev", until)
    assert opens(reg)["prep"] == "Preparer" and access.local(until, "Asia/Shanghai").date() == day
    clock(days=22)
    assert "prep" not in opens(reg)
    old, = access.former(reg, 1)
    assert (old["username"], old["end_reason"], old["ended_at"]) == ("prep", "expired", until)
    with pytest.raises(ValueError, match="已不是项目成员"):
        access.change(reg, 1, "prep", "Preparer", "再延长一周", "rev")
    with pytest.raises(ValueError, match="已经过去"):
        access.add(reg, 1, "prep", "Preparer", "继续支援", "rev", until)
    access.add(reg, 1, "prep", "Preparer", "继续支援", "rev")
    assert opens(reg)["prep"] == "Preparer" and consistent(reg)
    ended, = sql(reg, "SELECT ended_by, ended_at FROM engagement_members WHERE ended_at NOT NULL")
    assert ended == ("system", until)                                # not when somebody noticed


# ----------------------------------------------------------------- emergency access
def test_emergency_access(reg, clock):
    for hours, by, why, text in ((4, "rev", "查明数据问题", "只有管理员"), (0, "boss", "查明数据问题", "1 – 24"),
                                 (25, "boss", "查明数据问题", "1 – 24"), (4, "boss", "急", "理由")):
        with pytest.raises(ValueError, match=text):
            access.enter(reg, 1, why, hours, by)
    access.enter(reg, 1, "项目组报告数据打不开", 4, "boss")
    row = access.mine(reg, "boss")[1]
    assert (row["kind"], row["rights"]) == ("emergency", "Preparer") and consistent(reg)
    with pytest.raises(ValueError, match="已经可以打开"):
        access.enter(reg, 1, "项目组报告数据打不开", 4, "boss")
    assert not [x for x in access.listing(reg, reg.security_settings()) if x["username"] == "boss"]
    clock(hours=5)
    assert "boss" not in opens(reg)                                  # ends by itself
    access.enter(reg, 1, "问题还没有解决", 2, "boss")
    access.leave(reg, 1, "boss")
    assert "boss" not in opens(reg) and consistent(reg)
    assert [x["end_reason"] for x in access.former(reg, 1)] == ["left", "expired"]
    reg.set_engagement_status(1, "Archived", "boss")
    with pytest.raises(ValueError, match="已归档"):
        access.enter(reg, 1, "看看旧项目", 1, "boss")


def test_somebody_else_looks_at_an_emergency_access(reg):
    access.enter(reg, 1, "项目组报告数据打不开", 4, "boss")
    reg.log("boss", "view", "项目概览", eng_key=1, obj="0")
    flag, = prompts(reg, "DS-08")
    assert (flag["user"], flag["severity"]) == ("boss", "Medium")
    assert "项目组报告数据打不开" in flag["message"] and "打开模块 1 次" in flag["message"]
    reg.log("boss", "export", "序时账", eng_key=1, obj="x.xlsx", rows=120)
    flag, = prompts(reg, "DS-08")
    assert flag["severity"] == "High" and "导出 1 次共 120 行" in flag["message"]
    assert not prompts(reg, "DS-05")                                 # it was allowed
    access.add(reg, 1, "boss", "Reviewer", "加入项目组", "rev")
    assert access.mine(reg, "boss")[1]["kind"] == "member" and consistent(reg)


# ----------------------------------------------------------------- the periodic review
def test_a_review(reg, clock):
    access.add(reg, 1, "prep", "Preparer", "负责收入循环", "rev")
    access.add(reg, 1, "other", "Preparer", "负责采购循环", "rev",
               access.last_moment(dt.date.today() + dt.timedelta(days=5), "Asia/Shanghai"))
    st_ = reg.security_settings()

    def state(me=None):
        return {x["username"]: x["state"] for x in access.listing(reg, st_, me)}
    assert state() == {"rev": "ok", "prep": "ok", "other": "ok"} and state("prep") == {}
    assert [x["hints"] for x in access.listing(reg, st_)
            if x["username"] == "other"] == [["expires"]]
    with sqlite3.connect(reg.path) as c:                             # half a year later
        c.execute("UPDATE engagement_members SET granted_at='2026-01-05 00:00:00', until=NULL")
        c.execute("UPDATE access_log SET at='2026-01-06 00:00:00' WHERE event='view'")
    assert state() == {"rev": "due", "prep": "due", "other": "due"}
    for keep, drop, by, why in ((["prep"], [], "prep", "职责分离"), (["other"], [], "prep", "只有管理员"),
                                ([], [], "rev", "至少对一名")):
        with pytest.raises(ValueError, match=why):
            access.review(reg, 1, keep, drop, by)
    access.review(reg, 1, ["prep"], ["other"], "rev")
    assert state() == {"rev": "due", "prep": "ok"}
    last = reg.access_log(1)[0]
    assert (last["event"], last["detail"]) == ("access reviewed", "kept prep; removed other")
    with pytest.raises(ValueError, match="other 已不是项目成员"):
        access.review(reg, 1, [], ["other"], "rev")
    access.review(reg, 1, ["rev"], [], "boss")
    assert state() == {"rev": "ok", "prep": "ok"}


def test_access_from_before_the_log_was_altered_is_due_again(reg):
    """V5.8: the row that is missing may have been the end of it."""
    access.add(reg, 1, "prep", "Preparer", "负责收入循环", "rev")
    reg.log("rev", "export")
    reg.log("rev", "view")
    st_ = reg.security_settings()

    def now():
        return {x["username"]: (x["state"], x["hints"]) for x in access.listing(reg, st_, "boss")}
    assert now() == {"rev": ("ok", []), "prep": ("ok", [])}
    with sqlite3.connect(reg.path) as c:
        c.execute("DELETE FROM access_log WHERE event='export'")
    access.add(reg, 1, "other", "Preparer", "负责采购循环", "rev")
    assert now() == {"rev": ("due", ["altered"]), "prep": ("due", ["altered"]), "other": ("ok", [])}
    c = db.connect(reg.engagement_path(1))
    assert "2 项项目权限待复核（1 个项目）" in [
        x["item"] for x in security.open_items(c, reg, me="boss")]
    c.close()
    access.review(reg, 1, ["prep"], [], "rev")
    access.review(reg, 1, ["rev"], [], "boss")
    assert now() == {u: ("ok", []) for u in ("rev", "prep", "other")} and not access.verify(reg)
    assert "此后操作日志被改动过" in access.HINTS["altered"][0]


def test_nobody_else_can_review_it(tmp_path, monkeypatch):
    """One person with an administrator's account: said, but not asked for every time."""
    monkeypatch.setattr(registry, "PBKDF2_ITERATIONS", 1000)
    r = Registry(str(tmp_path))
    r.create_user("boss", "Boss", "Admin", "only-for-this-test")
    r.create_engagement("甲", "boss")
    assert [x["state"] for x in access.listing(r, r.security_settings(), "boss")] == ["nobody"]


def test_a_review_shows_what_was_not_used(reg, clock):
    access.add(reg, 1, "prep", "Preparer", "负责收入循环", "rev")
    access.add(reg, 1, "other", "Preparer", "负责采购循环", "rev")
    with sqlite3.connect(reg.path) as c:
        c.execute("UPDATE engagement_members SET granted_at='2026-01-05 00:00:00'")
    reg.log("prep", "view", "项目概览", eng_key=1, obj="0")
    hints = {x["username"]: x["hints"] for x in access.listing(reg, reg.security_settings())}
    assert hints == {"rev": ["unused"], "prep": [], "other": ["unused"]}
    reg.set_security_setting("unused_access_days", 366, "boss")
    assert not any(x["hints"] for x in access.listing(reg, reg.security_settings()))
    for bad in (6, 367, "90", 30.0):
        with pytest.raises(ValueError):
            reg.set_security_setting("access_review_days", bad, "boss")


def test_the_list_to_keep(reg):
    access.add(reg, 1, "prep", "Preparer", "=HYPERLINK(\"x\")", "rev")
    ws = openpyxl.load_workbook(io.BytesIO(access.report(
        access.listing(reg, reg.security_settings()), "Asia/Shanghai"))).active
    head, *rows = ws.iter_rows(values_only=True)
    row = dict(zip(head, next(r for r in rows if "prep" in r)))
    assert (row["审计项目"], row["项目角色"], row["授权人"], row["到期"], row["状态"]) == (
        "甲项目", "编制人", "rev", "长期", "已复核")
    cell = next(c for r in ws.iter_rows() for c in r if "HYPERLINK" in str(c.value))
    assert cell.data_type == "s"                                     # a text, not a formula


# ----------------------------------------------------------------- past the program
@pytest.mark.parametrize("change, who", [
    ("INSERT INTO engagement_members (eng_key, username, role, kind, granted_by, granted_at) "
     "VALUES (1, 'other', 'Preparer', 'member', 'rev', '2026-12-01 00:00:00')", "other"),
    ("UPDATE engagement_members SET role='Reviewer' WHERE username='prep'", "prep"),
    ("UPDATE engagement_members SET until=NULL WHERE username='prep'", "prep"),
    ("DELETE FROM engagement_members WHERE username='prep'", "prep")])
def test_access_written_into_the_database(reg, change, who):
    access.add(reg, 1, "prep", "Preparer", "支援两周", "rev", "2030-01-01 15:59:59")
    assert consistent(reg)
    with sqlite3.connect(reg.path) as c:
        c.execute(change)
    odd, = access.verify(reg)
    assert (odd["eng_key"], odd["username"]) == (1, who) and reg.verify_log()["ok"]
    c = db.connect(reg.engagement_path(1))
    assert "与操作日志不一致" in security.open_items(c, reg, me="boss")[0]["item"]
    c.close()


def test_a_made_up_log_row_does_not_hide_it(reg):
    """V5.8: with the member comes a row that looks like the others but has no good signature."""
    with sqlite3.connect(reg.path) as c:
        c.execute("INSERT INTO engagement_members (eng_key, username, role, kind, granted_by, "
                  "granted_at) VALUES (1, 'other', 'Reviewer', 'member', 'rev', "
                  "'2026-12-01 00:00:00')")
        c.execute("INSERT INTO access_log (at, username, event, detail, eng_key, object, "
                  "prev_hash, hash, key_id) SELECT at, username, 'member added', "
                  "'Reviewer: 项目组成员', 1, 'other', hash, hash, key_id FROM access_log ORDER BY "
                  "log_id DESC LIMIT 1")
    odd, = access.verify(reg)
    assert odd["username"] == "other" and odd["log"] is None and odd["table"]
    assert len(reg.verify_log()["problems"]) == 1


# V6.1: the table alone gives nothing, and an altered or made-up row of the log does not either
def test_a_higher_role_and_a_longer_time_in_the_table(reg, clock):
    """Their account may review, but not in this engagement, and only for ten days."""
    access.add(reg, 1, "other", "Preparer", "支援两周", "rev", access._in(days=10))
    reg.set_role("other", "Reviewer", "boss")
    sql(reg, "UPDATE engagement_members SET role='Reviewer', until=NULL WHERE username='other'")
    assert opens(reg)["other"] == "Preparer" and access.manages(reg, "other") == set()
    with pytest.raises(ValueError, match="只有管理员和本项目的复核人"):
        access.add(reg, 1, "prep", "Preparer", "负责收入循环", "other")
    clock(days=11)
    assert "other" not in opens(reg)


@pytest.mark.parametrize("key_id", ["key_id", "NULL", "'aaaaaaaa'"])
@pytest.mark.parametrize("its_hash", ["hash", "'made up'"])
def test_a_made_up_row_lets_nobody_in(reg, its_hash, key_id):
    """It names the key in use, none, or one that nobody has: then nobody can call it altered."""
    sql(reg, "INSERT INTO engagement_members (eng_key, username, role, kind, granted_by, "
             "granted_at) VALUES (1, 'other', 'Preparer', 'member', 'rev', '2026-12-01 00:00:00')")
    sql(reg, "INSERT INTO access_log (at, username, event, detail, eng_key, object, prev_hash, "
             "hash, key_id) SELECT at, username, 'member added', 'Preparer: 项目组成员', 1, 'other', "
             f"hash, {its_hash}, {key_id} FROM access_log ORDER BY log_id DESC LIMIT 1")
    assert "other" not in opens(reg) and len(opens(reg)) == 1


def test_an_altered_row_on_their_end_brings_nobody_back(reg):
    access.add(reg, 1, "prep", "Preparer", "负责收入循环", "rev")
    access.remove(reg, 1, "prep", "已离开项目组", "rev")
    sql(reg, "UPDATE access_log SET detail='x' WHERE event='member removed'")
    sql(reg, "UPDATE engagement_members SET ended_at=NULL WHERE username='prep'")
    assert "prep" not in opens(reg)
    access.add(reg, 1, "prep", "Preparer", "重新加入项目组", "rev")          # with a name on it
    assert opens(reg)["prep"] == "Preparer"


def test_a_row_altered_into_a_review(reg, clock):
    """A row is missing, so all access has to be looked at again. Somebody makes one behind the gap
    say that this has been done, with a time that is later than that of all others."""
    access.add(reg, 1, "prep", "Preparer", "负责收入循环", "rev")
    for page in ("项目概览", "客户资料接收", "数据校验及科目映射"):
        reg.log("rev", "view", page, eng_key=1, obj="0")
    st, soon = reg.security_settings(), access._in(minutes=5)
    clock(minutes=10)
    assert {r["state"] for r in access.listing(reg, st)} == {"ok"}
    sql(reg, "DELETE FROM access_log WHERE detail='项目概览'")
    for change in ("", "UPDATE access_log SET event='access reviewed', detail='kept rev, prep; "
                       f"removed -', at='{soon}' WHERE detail='客户资料接收'"):
        sql(reg, change)
        rows = access.listing(reg, st)
        assert len(rows) == 2 and all("altered" in r["hints"] and r["state"] == "due" for r in rows)
    access.review(reg, 1, ["prep", "rev"], [], "boss")
    assert {r["state"] for r in access.listing(reg, st)} == {"ok"}


def test_a_review_keeps_nobody_whom_the_log_does_not_know(reg):
    sql(reg, "INSERT INTO engagement_members (eng_key, username, role, kind, granted_by, "
             "granted_at) VALUES (1, 'other', 'Preparer', 'member', 'rev', '2026-12-01 00:00:00')")
    row = next(r for r in access.listing(reg, reg.security_settings()) if r["username"] == "other")
    assert row["state"] == "due" and "unknown" in row["hints"]
    with pytest.raises(ValueError, match="不能保留"):
        access.review(reg, 1, ["other"], [], "boss")
    assert not sql(reg, "SELECT 1 FROM access_log WHERE event='access reviewed'")
    access.review(reg, 1, [], ["other"], "boss")
    assert consistent(reg) and "other" not in opens(reg)


def test_work_by_somebody_who_is_no_member(reg, clock):
    """Version 5.6 on the same folder does not ask; the log still tells."""
    reg.log("other", "view", "项目概览", eng_key=1, obj="0")
    reg.log("rev", "view", "项目概览", eng_key=1, obj="0")
    reg.log("boss", "check-out released", "1: 电脑遗失", eng_key=1)      # not work in it
    flag, = prompts(reg, "DS-05")
    assert (flag["user"], flag["severity"]) == ("other", "High") and "不是项目 1 的成员" in flag["message"]
    access.add(reg, 1, "prep", "Preparer", "负责收入循环", "rev")
    access.remove(reg, 1, "prep", "转到其他项目", "rev")
    reg.log("prep", "view", "明细数据接收", eng_key=1, obj="9")          # begun a moment before
    assert len(prompts(reg, "DS-05")) == 1
    clock(minutes=5)
    reg.log("prep", "export", "序时账", eng_key=1, obj="x.xlsx", rows=10)
    assert {f["user"] for f in prompts(reg, "DS-05")} == {"other", "prep"}


def test_what_came_first_within_one_second(reg, clock):
    """The log is read newest first: the look at the page came after the end of the account."""
    access.add(reg, 1, "prep", "Preparer", "负责收入循环", "rev")
    clock(minutes=0)
    reg.log("prep", "view", "项目概览", eng_key=1, obj="0")
    reg.set_active("prep", False, "boss")
    assert not prompts(reg, "DS-05")
    reg.log("prep", "view", "明细数据接收", eng_key=1, obj="9")
    assert len(prompts(reg, "DS-05")) == 1


def test_what_is_older_than_the_members_is_not_judged(tmp_path, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(registry, "_utc_now", lambda: "2026-03-01 00:00:00")
        older(str(tmp_path))
        m.setattr(registry, "_utc_now", lambda: "2026-02-01 00:00:00")   # before they had to go
        with sqlite3.connect(str(tmp_path) + "/auditscope_registry.db") as c:
            append_log(c, "gone", "view", "项目概览", eng_key=1, obj="0")
    r = Registry(str(tmp_path))
    member = {(x["username"], x["event"]): x["member"] for x in access.mark(r, r.access_log(None))}
    assert member["gone", "view"] is None and not prompts(r, "DS-05")


def test_who_reads_which_rows_of_the_log(reg):
    k = reg.create_engagement("乙", "prep")
    reg.log("prep", "view", "项目概览", eng_key=k, obj="0")
    reg.log("rev", "view", "项目概览", eng_key=1, obj="0")
    log = reg.access_log(None)
    log.append({**log[0], "log_id": 0, "username": "prep", "event": "engagement renamed",
                "detail": f"{k}: 丙", "eng_key": None})               # as V5.6 wrote it

    def seen(u):
        return {access._about(x) for x in access.visible(log, u, PEOPLE[u], access.mine(reg, u))}
    assert seen("boss") == {None, 1, k} and seen("rev") == {None, 1}
    assert {x["username"] for x in access.visible(log, "prep", "Preparer", {k})} == {"prep"}
    assert {x["username"] for x in access.visible(log, "other", "Preparer", {})} == {"other"}
