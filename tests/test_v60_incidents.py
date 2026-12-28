"""V6.0: what is done about a file that got out, step by step. Whom a file concerns, the duties and
the letters are in test_v60_scope.py, the pages in test_v60_incidents_pages.py."""
import datetime as dt
import hashlib
import io
import json
import re
import shutil
import sqlite3
import zipfile
from pathlib import Path

import openpyxl
import pandas as pd
import pytest

import access
import db
import exports as X
import incidents as I
import registry
import security
from engines import docx
from engines import duties as D
from engines import exposure as E
from engines import notices as N
from registry import Registry

COLS = ["日期", "凭证号", "摘要", "借方", "制单人"]
ROWS = [["2026-03-02", "记-1", "报销差旅费 赵磊", 1204.5, "王芳"],
        ["2026-03-05", "记-2", "工伤赔偿 李强", 20000, "陈静"],
        ["2026-03-06", "记-3", "付南京恒岳设备有限公司货款", 98000.55, "王芳"]]
NAMES = ["王芳", "陈静", "赵磊", "李强"]
CLEAR = {"reach": "public", "role": "processor", "important": "no", "loss": "no", "crime": "no"}
WHY = "已经电话说明情况"


class Office:
    """A workspace whose clock stands still until it is moved: 10:00 in Shanghai to begin with."""

    def __init__(self, home: str, patch):
        self.time = dt.datetime(2026, 12, 27, 2, 0)
        patch.setattr(registry, "_utc_now", lambda: f"{self.time:%Y-%m-%d %H:%M:%S}")
        self.reg, self.n = Registry(home), None              # n: the incident looked at

    def later(self, **kw) -> None:
        self.time += dt.timedelta(**kw)

    @property
    def now(self) -> dt.datetime:
        return self.time + dt.timedelta(hours=8)

    def export(self, by="prep", eng=1, rows=ROWS, purpose="review", **kw) -> dict:
        data = security.detail_export(pd.DataFrame(rows, columns=COLS), 100)
        return X.hand_out(self.reg, by=by, name=by.title(), content="序时账明细", file="j.xlsx",
                          data=data, rows=len(rows), purpose=purpose, eng_key=eng, **kw)

    def leak(self, number=None, by="rev", **kw) -> str:
        """Of a new export by prep, found a moment later."""
        number = number or self.export()["number"]
        self.later(minutes=5)
        self.n = I.report(self.reg, number, kw.pop("at", self.now), "客户在网盘上看到", by, **kw)
        return self.n

    @property
    def x(self) -> dict:
        return next(x for x in I.listing(self.reg) if x["number"] == self.n)

    @property
    def st(self) -> dict:
        return self.reg.security_settings()

    def entry(self) -> dict | None:
        return next((r for r in X.register(self.reg) if r["number"] == self.x["export"]), None)

    def ds(self) -> dict:
        return {d["key"]: d for d in I.duties(self.x, self.entry(), self.st)}

    def status(self) -> str:
        return " ".join(d["status"] for d in self.ds().values())

    def left(self) -> list[str]:
        return [zh for zh, _en in I.to_do(self.x, self.entry(), self.st)]

    def settle(self, n: str, *keys, by="rev") -> None:
        for k in keys or [k for k, d in self.ds().items() if d["status"] == "open"]:
            I.done(self.reg, n, k, self.now, WHY, by)

    def refused(self, why: str, fn, *args, **kw) -> None:
        """Nothing is written, neither a step nor a line in the log."""
        before = I.listing(self.reg), len(self.reg.access_log(None))
        with pytest.raises(ValueError, match=re.escape(why)):
            fn(self.reg, *args, **kw)
        assert (I.listing(self.reg), len(self.reg.access_log(None))) == before


@pytest.fixture(scope="module")
def template(tmp_path_factory):
    home = str(tmp_path_factory.mktemp("v60") / "home")
    with pytest.MonkeyPatch.context() as patch:
        reg = Office(home, patch).reg
        for u, role in (("lead", "Admin"), ("boss", "Admin"), ("rev", "Reviewer"),
                        ("two", "Reviewer"), ("prep", "Preparer"), ("out", "Reviewer")):
            reg.create_user(u, u.title(), role, "only-for-this-test",
                            by=None if u == "lead" else "lead")
        for name in ("华辰", "乙项目"):
            reg.create_engagement(name, "lead")
        for u, role in (("rev", "Reviewer"), ("two", "Reviewer"), ("prep", "Preparer")):
            access.add(reg, 1, u, role, "项目组成员", "lead")
    return home


@pytest.fixture
def office(template, tmp_path, monkeypatch):
    home = str(tmp_path / "home")
    shutil.copytree(template, home)
    monkeypatch.setenv("AUDITSCOPE_HOME", home)
    monkeypatch.setenv("AUDITSCOPE_CONFIG", str(tmp_path / "cfg"))
    return Office(home, monkeypatch)


def log(reg, event: str) -> list[dict]:
    return [x for x in reg.access_log(None) if x["event"] == event]


def prompts(office) -> list[dict]:
    st = office.st
    flags = security.run_rules(security.workspace_events(office.reg, st), "live", st)["flags"]
    return [f for f in flags if f["rule"] == "DS-09"]


# ----------------------------------------------------------------- from start to end
def test_an_incident_from_start_to_end(office):
    n = office.leak()
    reg, x = office.reg, office.x
    assert re.fullmatch("IN-[0-9A-Z]{4}", n) and x["number"] == n and not x["closed"]
    assert office.status() == "open open ask ask ask ask ask ask ask"
    assert office.left() == ["指定负责人", "回答影响义务的问题", "办理：采取补救措施",
                             "办理：报告本所数据安全负责人"]
    I.assign(reg, n, "rev", "rev")
    I.answer(reg, n, CLEAR, "rev", more=1)
    assert office.status() == "open open open open open no no no no"
    I.note(reg, n, "网盘平台说链接当天删除", "rev")
    I.hold(reg, n, "查清之前先停", "rev", "prep")
    office.settle(n, "contain", "officer", "client", "authority")
    I.skip(reg, n, "persons", "链接已删除，没有人下载", "rev")
    assert office.left() == ["由另一人同意不办理：告知个人", "解除暂停导出"]
    I.agree(reg, n, "persons", True, "two")
    I.release(reg, n, next(iter(office.x["holds"])), "已经查清", "two")
    assert office.left() == [] and office.status() == "done done done done skipped no no no no"
    assert I.progress([*office.ds().values()]) == {"all": 5, "left": 0, "late": 0, "waits": 0,
                                                   "next": None}
    I.close(reg, n, "共享文件夹的权限设错了", "以后只发加密附件", "two")
    x = office.x
    assert x["closed"]["by"] == "two" and x["closed"]["cause"] == "共享文件夹的权限设错了"
    steps = [s["step"] for s in x["steps"]]
    assert set(steps) == I.STEPS.keys() - {"refuse", "reopen"} and len(steps) == 13
    # each step is a signed line of the log, too
    assert len(log(reg, I.EVENT)) == 13 and {r["object"] for r in log(reg, I.EVENT)} == {n}
    assert {r["eng_key"] for r in log(reg, I.EVENT)} == {1}
    assert I.check(reg) == [] == X.check(reg) and reg.verify_log()["ok"]


def test_each_step_can_be_told(office):
    n = office.leak(part=E.counts(E.concerns([[COLS, *ROWS]])), file="f.xlsx")
    reg = office.reg
    I.assign(reg, n, "rev", "rev")
    I.answer(reg, n, CLEAR, "rev", more=0, part={"people": 3}, whole={"people": 3, "team": 1})
    I.skip(reg, n, "persons", "nobody saw it", "rev")
    I.agree(reg, n, "persons", False, "two", "someone did")
    I.hold(reg, n, "for now", "rev")
    I.release(reg, n, next(iter(office.x["holds"])), "it is clear", "two")
    office.settle(n)
    I.close(reg, n, "wrong address", "use the portal", "two")
    I.reopen(reg, n, "found once more", "two")
    I.note(reg, n, "looked into it", "two")
    told = [I.describe(s) for s in office.x["steps"]]
    assert told[0][0].endswith("客户在网盘上看到（f.xlsx）") and told[1] == ("rev", "rev")
    assert "谁可能看到过：任何人（公开的网络）" in told[2][0] and told[2][0].endswith("另外涉及人数：0")
    assert "整份文件涉及人数（已核对姓名）：4" in told[2][0]
    assert told[4] == ("告知个人：someone did", "Notify the individuals: someone did")
    assert told[5] == ("这个项目：for now", "the engagement: for now")
    for zh, en in told:
        assert zh and en and not re.search("[一-鿿，；：（）]", re.sub(f"{WHY}|客户在网盘上看到", "", en))
    for zh, en in I.STEPS.values():
        assert re.search("[一-鿿]", zh) and en.isascii()


# ----------------------------------------------------------------- reporting it
def test_a_leak_prompts_and_opens_an_incident(office):
    number = office.export()["number"]
    assert prompts(office) == []
    n = office.leak(number)
    flag, = prompts(office)
    assert flag["user"] == "prep" and number in flag["message"]
    entry, = log(office.reg, "leak reported")
    assert (entry["username"], entry["object"], entry["detail"]) == (
        "rev", number, "prep: 客户在网盘上看到")
    assert office.x["number"] == n and office.x["exporter"] == "prep"


@pytest.mark.parametrize("kw, why", [
    ({"where": "网盘"}, "至少 4 个字"), ({"at": None}, "请填写发现时间"),
    ({"minutes": 1}, "发现时间不能晚于现在（Asia/Shanghai 时间 2026-12-27 10:05）"),
    ({"minutes": -6}, "发现时间早于这次导出，请检查"), ({"number": "EX-0000-0000"}, "没有这个导出编号")])
def test_what_a_report_needs(office, kw, why):
    number = office.export()["number"]
    office.later(minutes=5)
    at = office.now + dt.timedelta(minutes=kw.get("minutes", 0))
    office.refused(why, I.report, kw.get("number", number), kw.get("at", at),
                   kw.get("where", "客户在网盘上看到"), "rev")


def test_found_in_the_minute_of_the_export(office):
    """The field has no seconds: 10:00 is not before 10:00:30."""
    office.later(seconds=30)
    number = office.export()["number"]
    assert I.report(office.reg, number, office.now.replace(second=0), "客户在网盘上看到", "rev")


def test_found_again(office):
    """It belongs to the same incident, and the time runs from the first time it was found."""
    number = office.export()["number"]
    n = office.leak(number, part={"people": 3, "rows": 10})
    I.assign(office.reg, n, "rev", "rev")
    office.later(days=1)
    assert office.leak(number, part={"people": 2, "rows": 40}) == n
    x = office.x
    assert len(I.listing(office.reg)) == 1 and len(x["finds"]) == 2 and x["handler"] == "rev"
    assert x["part"] == {"people": 3, "rows": 40} and x["found_at"] == "2026-12-27 02:05:00"
    office.leak(number, at=dt.datetime(2026, 12, 27, 10, 1))       # somebody had seen it earlier
    assert office.x["found_at"] == "2026-12-27 02:01:00"
    assert office.x["opened_at"] == x["opened_at"] and len(prompts(office)) == 1
    assert office.leak() != n                               # another export
    office.settle(office.x["number"], "contain")
    assert len(I.listing(office.reg)) == 2


def test_after_closing_it_is_a_new_incident(office):
    number = office.export()["number"]
    n = office.leak(number)
    I.assign(office.reg, n, "rev", "rev")
    I.answer(office.reg, n, CLEAR, "rev")
    office.settle(n)
    I.close(office.reg, n, "发错了邮件", "以后先核对收件人", "two")
    assert office.leak(number) != n and len(I.listing(office.reg)) == 2


def test_a_number_that_is_taken_is_not_given_again(office, monkeypatch):
    first, second = office.export()["number"], office.export()["number"]
    letters = iter("AAAA" + "AAAA" + "BBBB")
    monkeypatch.setattr(I.secrets, "choice", lambda _all: next(letters))
    assert [office.leak(first), office.leak(second)] == ["IN-AAAA", "IN-BBBB"]


def test_the_times_are_those_of_the_workspace(office):
    n = office.leak()
    assert office.x["found_at"] == "2026-12-27 02:05:00"
    assert f"{office.ds()['contain']['due']:%Y-%m-%d %H:%M}" == "2026-12-28 10:05"
    office.reg.set_security_setting("timezone", "UTC", "lead")
    assert f"{office.ds()['contain']['due']:%Y-%m-%d %H:%M}" == "2026-12-28 02:05"
    office.refused("不能晚于现在（UTC 时间 2026-12-27 02:05）", I.done, n, "contain", office.now, WHY,
                   "rev")


# ----------------------------------------------------------------- who may do what
def test_whoever_exported_it_takes_no_part(office):
    number = office.export(by="rev")["number"]
    n = office.leak(number, by="rev")                       # but may say that it is outside
    calls = [(I.assign, "two"), (I.answer, CLEAR), (I.note, WHY), (I.skip, "contain", WHY),
             (I.done, "contain", office.now, WHY), (I.hold, WHY), (I.close, WHY, WHY)]
    for fn, *args in calls:
        office.refused("导出人不能处置自己导出的文件", fn, n, *args, "rev")
        for who in ("out", "prep"):
            office.refused("只有能看到这次导出的复核人和管理员可以处置", fn, n, *args, who)
    assert I.able(office.reg, office.x) == ["boss", "lead", "two"]
    office.refused("且不是导出人", I.assign, n, "rev", "two")
    I.assign(office.reg, n, "two", "boss")                  # an administrator who is no member
    office.refused("负责人已经是 two", I.assign, n, "two", "boss")
    office.refused("没有这个事件", I.note, "IN-0000", WHY, "two")


def test_who_has_left_takes_no_part(office):
    """Access may end on a day, and an account can be closed: both without a step here."""
    n, today = office.leak(), office.now.date()
    access.change(office.reg, 1, "two", "Reviewer", "只到今天为止", "lead",
                  access.last_moment(today, "Asia/Shanghai"))
    assert "two" in I.able(office.reg, office.x) and I.listing(office.reg, "two")
    office.later(days=1)
    assert I.able(office.reg, office.x) == ["boss", "lead", "rev"]
    assert I.listing(office.reg, "two") == []
    office.reg.set_active("rev", False, "lead")
    assert I.able(office.reg, office.x) == ["boss", "lead"]
    office.reg.set_active("boss", False, "lead")
    assert I.able(office.reg, office.x) == ["lead"]
    office.refused("只有能看到这次导出的复核人和管理员可以处置", I.note, n, WHY, "rev")


def test_who_sees_it(office):
    office.leak()
    whole, other = (office.leak(office.export(eng=e, by="lead")["number"]) for e in (None, 2))
    seen = {u: {x["number"] for x in I.listing(office.reg, u)}
            for u in ("lead", "boss", "rev", "two", "prep", "out")}
    all_ = {x["number"] for x in I.listing(office.reg)}
    assert len(all_) == 3 and seen["lead"] == all_ == seen["boss"]
    assert seen["rev"] == all_ - {other} == seen["two"]     # what belongs to no engagement as well
    assert (seen["prep"], seen["out"]) == (set(), {whole})
    access.remove(office.reg, 1, "two", "转到其他项目", "lead")
    assert {x["number"] for x in I.listing(office.reg, "two")} == {whole}


# ----------------------------------------------------------------- facts
def test_how_many_people_it_concerns(office):
    n = office.leak()
    assert X.scope(office.entry()) == {"people": 4, "unsure": 2, "health": 1, "money": 2}

    def fig():
        f = I.figures(office.x, office.entry())
        return f["least"], f["most"], f["team"], f["personal"], f["sensitive"]
    assert fig() == (None, 4, 0, True, True)                # nobody has seen what was found
    I.answer(office.reg, n, {}, "rev", part={"people": 2, "unsure": 1, "team": 1})
    assert fig() == (3, 4, 1, True, True)
    I.answer(office.reg, n, {}, "rev", more=10)
    assert fig() == (13, 14, 1, True, True)
    I.answer(office.reg, n, {}, "rev", whole={"people": 3})      # somebody has read the names
    assert fig() == (13, 13, 1, True, False)
    office.refused("没有改动", I.answer, n, {}, "rev", more=10, whole={"people": 3})
    office.refused("人数不能为负数", I.answer, n, {}, "rev", more=-1)
    office.refused("Unknown answer", I.answer, n, {"reach": "nobody"}, "rev")


def test_that_nobody_is_concerned_is_for_a_person_to_say(office):
    """The recogniser misses one name in ten: its 0 alone must not settle it."""
    firms = [["2026-03-06", "记-3", "付南京恒岳设备有限公司货款", 98000.55, ""]]
    n = office.leak(office.export(rows=firms)["number"], part=dict.fromkeys(E.counts(
        E.concerns([])), 0))
    assert X.scope(office.entry()) == {}
    I.answer(office.reg, n, CLEAR, "rev")
    f = I.figures(office.x, office.entry())
    assert (f["least"], f["most"], f["personal"]) == (0, 0, None)
    assert office.status() == "open open open ask ask no no no no"
    I.answer(office.reg, n, {}, "rev", more=0)
    assert I.figures(office.x, office.entry())["personal"] is False
    assert office.status() == "open open open no no no no no no"
    I.answer(office.reg, n, {}, "rev", more=2)
    assert office.status() == "open open open open open no no no no"


def test_a_company_account_is_no_person(office):
    """Whose account it is the program cannot tell."""
    number = office.export(rows=[["2026-03-06", "记-3", "付货款", 5, ""]])["number"]
    n = office.leak(number, part={"bank_account": 2})
    assert I.figures(office.x, office.entry())["personal"] is None
    I.answer(office.reg, n, {}, "rev", part={"mobile": 1})
    assert I.figures(office.x, office.entry())["personal"] is True


def test_an_export_from_before_nobody_has_counted(office):
    """V5.9 kept no figures: nothing is taken for 0, and the question stays open."""
    number = office.export()["number"]
    with office.reg._con(write=True) as c:
        c.execute("UPDATE exports SET scope=NULL")
    n = office.leak(number)
    f = I.figures(office.x, office.entry())
    assert (f["least"], f["most"], f["personal"]) == (None, None, None)
    I.answer(office.reg, n, CLEAR, "rev")
    assert office.status() == "open open open ask ask ask no no ask"
    I.answer(office.reg, n, {}, "rev", more=0)
    assert office.status() == "open open open no no no no no no"


# ----------------------------------------------------------------- done and by when
def test_four_hours_for_a_large_leak(office):
    n = office.leak()
    I.answer(office.reg, n, CLEAR, "rev", more=D.MANY)
    d = office.ds()["network"]
    assert (d["status"], d["legal"], f"{d['due']:%m-%d %H:%M}") == ("open", True, "12-27 14:05")
    assert I.progress([*office.ds().values()])["next"] == d["due"]
    office.time = dt.datetime(2026, 12, 27, 6, 5)
    assert not office.ds()["network"]["late"]
    office.later(minutes=1)
    assert office.ds()["network"]["late"] and I.progress([*office.ds().values()])["late"] == 1
    office.later(hours=1)
    I.done(office.reg, n, "network", dt.datetime(2026, 12, 27, 14, 0), WHY, "rev")
    assert not office.ds()["network"]["late"]               # done in time, entered later
    I.done(office.reg, n, "client", office.now, WHY, "rev")
    office.later(days=3)
    assert not office.ds()["client"]["late"] and office.ds()["officer"]["late"]
    I.done(office.reg, n, "officer", office.now, WHY, "rev")
    assert office.ds()["officer"]["late"]                   # and what was late stays so


def test_the_firms_own_target(office):
    office.leak()
    due = office.ds()["contain"]
    office.reg.set_security_setting("incident_hours", 2, "lead")
    new = office.ds()["contain"]
    assert due["due"] - new["due"] == dt.timedelta(hours=22) and not new["legal"]
    for wrong in (0, 169, 2.5, "24", None):
        with pytest.raises(ValueError):
            office.reg.set_security_setting("incident_hours", wrong, "lead")


def test_a_summary_within_thirty_days(office):
    n = office.leak()
    I.answer(office.reg, n, {**CLEAR, "loss": "yes"}, "rev")
    assert (office.ds()["summary"]["status"], office.ds()["summary"]["due"]) == ("open", None)
    office.settle(n, "contain", "officer", "client", "authority", "network")
    I.skip(office.reg, n, "persons", "没有人下载过这份文件", "rev")
    assert office.ds()["summary"]["due"] is None
    office.later(hours=5)
    I.agree(office.reg, n, "persons", True, "two")
    d = office.ds()["summary"]                              # it was over when the last was agreed
    assert (f"{d['due']:%Y-%m-%d %H:%M}", d["legal"]) == ("2027-01-26 15:05", True)
    office.later(days=31)
    assert office.ds()["summary"]["late"]


def test_no_summary_of_what_was_not_reported(office):
    n = office.leak()
    I.answer(office.reg, n, {**CLEAR, "important": "yes"}, "rev")
    assert (office.ds()["network"]["state"], office.ds()["summary"]["status"]) == ("judge", "open")
    I.skip(office.reg, n, "network", "不构成较严重威胁", "rev")
    assert office.ds()["summary"]["status"] == "open"       # not before the second person agrees
    I.agree(office.reg, n, "network", True, "two")
    assert office.ds()["summary"]["status"] == "no"


def test_what_a_done_duty_needs(office):
    n = office.leak()
    reg = office.reg
    for args, why in ((("contain", office.now, "好"), "至少 4 个字"),
                      (("contain", None, WHY), "请填写办理时间"),
                      (("contain", office.now + dt.timedelta(minutes=2), WHY), "办理时间不能晚于现在"),
                      (("contain", office.now - dt.timedelta(hours=1), WHY), "办理时间早于发现时间"),
                      (("nothing", office.now, WHY), "Unknown duty")):
        office.refused(why, I.done, n, *args, "rev")
    office.settle(n, "contain")
    office.refused("这一项已经登记完成", I.done, n, "contain", office.now, WHY, "two")
    s = office.ds()["contain"]["settled"]
    assert (s["by"], s["text"], s["when"]) == ("rev", WHY, "2026-12-27 02:05:00")
    I.answer(reg, n, CLEAR, "rev")                          # new facts do not undo what was done
    assert office.ds()["contain"]["status"] == "done"


# ----------------------------------------------------------------- left out
def test_two_people_leave_something_out(office):
    n = office.leak()
    office.refused("请先回答有关的问题", I.skip, n, "persons", "没有人下载过", "rev")
    I.answer(office.reg, n, CLEAR, "rev")
    office.refused("不需要决定", I.skip, n, "police", "没有犯罪线索", "rev")
    office.refused("至少 4 个字", I.skip, n, "persons", "没有", "rev")
    office.refused("没有等待同意的决定", I.agree, n, "persons", True, "two")
    I.skip(office.reg, n, "persons", "没有人下载过", "rev")
    assert office.ds()["persons"]["status"] == "waits"
    office.refused("不需要决定", I.skip, n, "persons", "没有人下载过", "two")
    for yes in (True, False):
        office.refused("须由另一人同意", I.agree, n, "persons", yes, "rev", "不同意这样做")
    office.refused("至少 4 个字", I.agree, n, "persons", False, "two", "")
    I.agree(office.reg, n, "persons", False, "two", "平台没有下载记录可查")
    d = office.ds()["persons"]
    assert (d["status"], d["again"], d["settled"]) == ("open", "refused", None)
    I.skip(office.reg, n, "persons", "平台补来了下载记录", "rev")
    I.agree(office.reg, n, "persons", True, "two")
    d = office.ds()["persons"]
    assert (d["status"], d["again"], d["settled"]["agreed"]) == ("skipped", None, "two")
    office.refused("没有等待同意的决定", I.agree, n, "persons", False, "boss", "还是要通知本人")


@pytest.mark.parametrize("agreed", [False, True])
@pytest.mark.parametrize("news", ["answer", "find"])
def test_new_facts_undo_it(office, agreed, news):
    number = office.export()["number"]
    n = office.leak(number)
    I.answer(office.reg, n, {**CLEAR, "reach": "one"}, "rev")
    I.skip(office.reg, n, "persons", "收件人已经删除", "rev")
    if agreed:
        I.agree(office.reg, n, "persons", True, "two")
    office.settle(n, "contain")
    if news == "answer":
        I.answer(office.reg, n, {"reach": "public"}, "rev")
    else:
        office.leak(number)
    d = office.ds()
    assert (d["persons"]["status"], d["persons"]["again"]) == ("open", "facts")
    assert d["contain"]["status"] == "done"
    office.settle(n, "persons")
    assert office.ds()["persons"]["again"] is None


# ----------------------------------------------------------------- stopped exports
def test_exports_are_stopped(office):
    n = office.leak()
    I.hold(office.reg, n, "查清之前先停", "rev", "prep")
    before = len(X.register(office.reg)), len(office.reg.access_log(None))
    for eng in (1, 2, None):
        with pytest.raises(ValueError, match=f"导出已暂停：正在处置外流事件 {n}，你的导出"):
            office.export(eng=eng)
    assert (len(X.register(office.reg)), len(office.reg.access_log(None))) == before
    office.export(by="two")
    office.refused("已经暂停", I.hold, n, "再停一次看看", "rev", "prep")
    I.hold(office.reg, n, "项目也先停", "rev")
    with pytest.raises(ValueError, match="这个项目的导出要等解除后才能继续。设置人：rev"):
        office.export(by="two")
    office.export(by="two", eng=2)
    office.export(by="two", eng=None)
    person, project = office.x["holds"]
    I.release(office.reg, n, person, "已经查清了", "two")
    office.refused("已经解除", I.release, n, person, "已经查清了", "two")
    with pytest.raises(ValueError, match="这个项目"):
        office.export()
    I.release(office.reg, n, project, "已经查清了", "two")
    assert office.export()["number"] and I.hold_on(office.reg, "prep", 1) is None


def test_nobody_lifts_their_own_stop(office):
    n = office.leak()
    office.refused("不能暂停自己的导出", I.hold, n, "查清之前先停", "two", "two")
    I.hold(office.reg, n, "查清之前先停", "rev", "two")
    hold, = office.x["holds"]
    office.refused("不能解除对自己的暂停", I.release, n, hold, "已经查清了", "two")
    whole = office.leak(office.export(by="lead", eng=None)["number"])
    office.refused("只能按人暂停", I.hold, whole, "查清之前先停", "rev")


def test_a_letter_leaves_while_exports_are_stopped(office):
    """Whoever has to tell the client cannot wait for the release."""
    n = office.leak()
    I.hold(office.reg, n, "项目先停", "rev")
    f = I.facts(office.x, office.entry(), office.st, "华辰")
    r = X.hand_out(office.reg, by="rev", name="Rev", content="致客户告知函", file="告知函.docx",
                   data=docx.build(N.client(f)), rows=0, purpose="client", note=f"外流事件 {n}",
                   eng_key=1, engagement="华辰", concerns={"people": 4})
    assert X.scope(r) == {"people": 4} and r["file"].endswith(".docx") and X.check(office.reg) == []
    book = X.trace(office.reg, r["data"], "x.docx", "rev", [])
    assert [(h["number"], h["how"]) for h in book["hits"]] == [(r["number"], "file")]
    buf = io.BytesIO()                                      # as somebody has edited and sent it
    with zipfile.ZipFile(io.BytesIO(r["data"])) as old, zipfile.ZipFile(buf, "w") as new:
        for i in old.infolist():
            new.writestr(i, old.read(i).replace("【".encode(), b"") if i.filename == docx.BODY
                         else old.read(i))
    book = X.trace(office.reg, buf.getvalue(), "y.docx", "rev", [])
    assert [(h["number"], h["how"]) for h in book["hits"]] == [(r["number"], "number")]


# ----------------------------------------------------------------- closing
def test_who_closes_it(office):
    n = office.leak()
    I.assign(office.reg, n, "lead", "lead")
    I.answer(office.reg, n, CLEAR, "rev")
    office.refused("还不能结案，请先办理：采取补救措施；", I.close, n, WHY, WHY, "two")
    office.settle(n, by="rev")
    I.hold(office.reg, n, "查清之前先停", "rev", "prep")
    office.refused("还不能结案，请先解除暂停导出", I.close, n, WHY, WHY, "two")
    I.release(office.reg, n, next(iter(office.x["holds"])), "已经查清了", "rev")
    for who in ("lead", "rev"):                             # the handler, and who has done it
        office.refused("须由没有参与处置的复核人或管理员结案", I.close, n, WHY, WHY, who)
    for cause, lessons in (("错", WHY), (WHY, "无")):
        office.refused("至少 4 个字", I.close, n, cause, lessons, "two")
    office.refused("事件还没有结案", I.reopen, n, "又有新的情况", "two")
    I.close(office.reg, n, WHY, WHY, "two")
    for fn, *args in ((I.assign, "two"), (I.answer, {"reach": "one"}), (I.note, WHY),
                      (I.done, "contain", office.now, WHY), (I.hold, WHY), (I.close, WHY, WHY)):
        office.refused("事件已结案，请先重新打开", fn, n, *args, "two")
    assert I.pending(office.reg, office.st, "two") == []
    I.reopen(office.reg, n, "又有新的情况", "rev")
    assert office.x["closed"] is None and len(I.pending(office.reg, office.st, "two")) == 1
    assert office.status() == "done done done done done no no no no"


# ----------------------------------------------------------------- a drill
def test_a_drill_stops_and_prompts_nothing(office):
    number = office.export()["number"]
    n = office.leak(number, by="lead", drill=True)
    assert office.x["drill"] and prompts(office) == [] == log(office.reg, "leak reported")
    I.hold(office.reg, n, "演练暂停导出", "rev", "prep")
    assert office.export()["number"] and I.hold_on(office.reg, "prep", 1) is None
    assert I.pending(office.reg, office.st, "rev") == []
    real = office.leak(number)                              # the real thing is not a part of it
    assert real != n and {x["number"]: x["drill"] for x in I.listing(office.reg)} == {
        n: True, real: False}
    mine = office.leak(office.export(by="rev")["number"], drill=True)
    I.assign(office.reg, mine, "rev", "rev")                # they may practise on their own file
    f = I.facts(office.x, office.entry(), office.st, "华辰")
    assert all(N.DRAFT[k](f)[0][1].startswith("【演练】") for k in N.DRAFT)


# ----------------------------------------------------------------- nothing is altered unseen
def raw(office, sql: str, *args) -> None:
    c = sqlite3.connect(office.reg.path)
    with c:
        assert c.execute(sql, args).rowcount > 0
    c.close()


@pytest.mark.parametrize("sql, problem", [
    ("UPDATE incident_steps SET data=replace(data, 'no', 'yes') WHERE step='answer'", "changed"),
    ("UPDATE incident_steps SET username='two' WHERE step='done'", "changed"),
    ("UPDATE incident_steps SET at='2026-12-27 02:04:00' WHERE step='done'", "changed"),
    ("DELETE FROM incident_steps WHERE step='done'", "missing"),
    ("DELETE FROM incident_steps", "missing"),
    ("INSERT INTO incident_steps (number, at, username, step, data) SELECT number, at, 'two', "
     "'note', '{\"text\": \"all is well\"}' FROM incident_steps LIMIT 1", "changed")])
def test_an_altered_step_is_found(office, sql, problem):
    n = office.leak()
    I.answer(office.reg, n, CLEAR, "rev")
    office.settle(n, "contain")
    assert I.check(office.reg) == []
    raw(office, sql)
    assert I.check(office.reg) == [(n, problem)]
    c = db.connect(office.reg.engagement_path(1))
    assert any("1 起外流事件的记录与操作日志不一致" in x["item"]
               for x in security.open_items(c, office.reg))
    c.close()


@pytest.mark.parametrize("step, data", [
    ("hold", "not json"), ("hold", "{}"), ("hold", "[1]"), ("release", '{"hold": 99}'),
    ("agree", '{"duty": "client"}'), ("answer", '{"answers": {"reach": "nobody"}}'),
    ("answer", '{"answers": {"later": "yes"}}'), ("done", "null"), ("new step", "{}"),
    ("report", '{"export": "EX-1"}')])
def test_a_damaged_step_stops_nothing(office, step, data):
    """Every export looks into this table. What a later version may write there is left out, too."""
    n = office.leak()
    before = {k: v for k, v in office.x.items() if k != "steps"}
    for number in (n, "IN-ZZZZ"):
        raw(office, "INSERT INTO incident_steps (number, at, username, step, data) "
                    "VALUES (?, '2026-12-27 02:05:00', 'rev', ?, ?)", number, step, data)
    office.export()
    x, = I.listing(office.reg)
    assert {k: v for k, v in x.items() if k != "steps"} == before
    assert len(x["steps"]) == 1 + (step == "new step")
    office.ds()
    assert [p for _n, p in I.check(office.reg)] == ["changed"] * 2


def test_a_new_kind_of_step_can_be_told(office):
    """Written by a later version on the same folder: shown by its own name."""
    office.leak()
    raw(office, "INSERT INTO incident_steps (number, at, username, step, data) SELECT number, at, "
                "'rev', 'appeal', '{}' FROM incident_steps")
    s = office.x["steps"][-1]
    assert I.describe(s) == ("", "") and I.label(s["step"]) == ("appeal", "appeal")
    assert I.facts(office.x, office.entry(), office.st, "华辰")["steps"][-1][2] == "appeal"


# ----------------------------------------------------------------- what is kept
def test_what_is_found_counts_as_what_was_exported(office):
    """Without the sheet that names the exporter, and nobody is added on the way."""
    r = office.export()
    res = X.trace(office.reg, r["data"], "f.xlsx", "rev", [])
    n = E.counts(res["concerns"])
    assert n["rows"] == 3 and n["team"] == 0
    assert {k: v for k, v in n.items() if v and k != "rows"} == X.scope(r)
    res = X.trace(office.reg, "没有这样的内容 5", "text", "rev", [])
    assert res["hits"] == [] and res["concerns"] is None    # nothing of ours: nobody is listed


def test_a_file_is_read_as_it_is_written(office):
    """Capitals do not count where a file comes from. They do for whom it concerns: the token of an
    account begins with them, and a name goes into a letter."""
    rows = [*ROWS, ["2026-03-07", "记-4", "付AC-0123456789ab-1234 BX202603", 5, "John Smith"],
            ["2026-03-07", "记-5", "AC-0123456789ab-1234", 6, "John Smith"]]
    r = office.export(rows=rows, key=b"k" * 32)
    found = X.concerns(r["data"], "f.xlsx")
    assert set(found["people"]) == {*NAMES, "John Smith"} and found["masked"] == {"1234"}
    assert X.scope(r)["masked"] == 1
    wb = openpyxl.load_workbook(io.BytesIO(r["data"]))
    del wb[X.INFO]
    for cell in (cell for row in wb.active.iter_rows() for cell in row if cell.data_type == "s"):
        cell.value = cell.value.upper()                     # its colour stays
    wb.save(buf := io.BytesIO())
    text = "\n".join("\t".join(map(str, row)).lower() for row in rows)
    for data, name, how in ((buf.getvalue(), "f.xlsx", "marks"), (text, "text", "rows")):
        hit, = X.trace(office.reg, data, name, "rev", [b"k" * 32])["hits"]
        assert (hit["number"], hit["how"], hit["fits"]) == (r["number"], how, hit["of"])


def test_a_database_is_looked_into_as_well(office, tmp_path):
    """An engagement as a whole goes out with everybody in it, and with the tokens of accounts."""
    rows = [*ROWS, ["2026-03-07", "记-4", "AC-0123456789ab-1234", 5, "John Smith"]]
    c = sqlite3.connect(tmp_path / "e.db")
    c.execute("CREATE TABLE journal (preparer, summary, debit)")
    c.executemany("INSERT INTO journal VALUES (?,?,?)", [(r[4], r[2], r[3]) for r in rows])
    c.commit()
    c.close()
    def out(data):
        return X.scope(X.hand_out(office.reg, by="lead", name="Lead", content="项目数据库", data=data,
                                  file="e.db", rows=None, purpose="review", eng_key=1))
    scope = out((tmp_path / "e.db").read_bytes())
    assert scope == X.scope(office.export(rows=rows)) and scope["masked"] == 1
    assert out(b"AuditScope sealed") is None                # cannot be read: not said to be nobody


def test_no_name_of_a_person_concerned_is_kept(office):
    data = office.export()["data"]
    number = X.register(office.reg)[0]["number"]
    found = X.concerns(data, "f.xlsx")
    assert set(found["people"]) == set(NAMES)
    n = office.leak(number, part=E.counts(found), file="f.xlsx", file_hash="ab" * 32)
    I.answer(office.reg, n, CLEAR, "rev", part=E.counts(found, ["李强"]), whole=E.counts(found))
    everything = b"".join(p.read_bytes() for p in Path(office.reg.home).rglob("*")
                          if p.is_file() and p.suffix == ".db" and "eng" not in p.name)
    c = sqlite3.connect(office.reg.path)
    text = "\n".join(c.iterdump())
    c.close()
    assert "客户在网盘上看到" in text                         # it is read in the right place
    for name in NAMES:
        assert name not in text and name.encode() not in everything


def test_the_scope_is_in_the_signed_log(office):
    """A figure that was altered is found, although an older version does not know of it."""
    r = office.export()
    entry = log(office.reg, "export")[0]["detail"]
    assert '; {"people": 4, "unsure": 2, "health": 1, "money": 2}; EX-' in entry
    raw(office, "UPDATE exports SET scope=replace(scope, '4', '1')")
    assert X.check(office.reg) == [(r["number"], "changed")]
    raw(office, "UPDATE exports SET scope=NULL")
    assert X.check(office.reg) == [(r["number"], "changed")]


def test_a_colleagues_v59_on_the_same_folder_raises_no_alarm(office):
    """As that version reads the log and works out the digest (exports.py at 0e1f726)."""
    r = office.export()
    logged = re.compile(rf"; ({X.NUMBER.pattern}); \w+; ([0-9a-f]{{32}})$")
    number, digest = logged.search(log(office.reg, "export")[0]["detail"]).groups()
    cols = ["number", "at", "username", "eng_key", "content", "file", "rows", "level", "purpose",
            "note", "cells", "file_hash", "print_hash", "trace_id", "key_id"]
    text = json.dumps([r[k] for k in cols], ensure_ascii=False)
    assert (number, digest) == (r["number"], hashlib.sha256(text.encode()).hexdigest()[:32])


@pytest.mark.parametrize("sql", ["DROP TABLE incident_steps; ALTER TABLE exports DROP COLUMN scope",
                                 "DROP TABLE incident_steps"])
@pytest.mark.parametrize("team", [False, True])
def test_a_registry_from_v59_is_completed(office, sql, team):
    """In a team folder the file is only written if something is missing."""
    r = office.export()
    c = sqlite3.connect(office.reg.path)
    c.executescript(sql)
    c.close()
    reg = Registry(office.reg.home, team=team)
    old, = X.register(reg)
    assert (old["scope"] is None) == ("scope" in sql) and old["number"] == r["number"]
    assert I.listing(reg) == []
    office.reg = reg
    assert office.leak(r["number"]) and I.check(reg) == []


# ----------------------------------------------------------------- the overview and the report
def test_what_is_open_is_on_the_overview(office):
    n = office.leak()
    c = db.connect(office.reg.engagement_path(1))

    def items(me):
        return [x["item"] for x in security.open_items(c, office.reg, me=me)
                if n in x["item"] or n in x.get("item_en", "")]
    assert items("rev") == [f"外流事件 {n} 处置中：未指定负责人，下一个时限 12-27 14:05"]
    assert items("out") == [] == items(None)
    I.assign(office.reg, n, "rev", "rev")
    I.answer(office.reg, n, CLEAR, "rev")
    office.later(days=2)
    I.skip(office.reg, n, "persons", "没有人下载过", "rev")
    assert items("rev") == [f"外流事件 {n} 处置中：超期 5 项，1 项等第二人同意"]
    c.close()


def ops(office, start: dt.date, end: dt.date, source="live"):
    st = office.st
    res = security.run_rules(security.workspace_events(office.reg, st), source, st)
    cases, _ = security.case_views(office.reg, res["flags"], source, st)
    data = security.ops_report(office.reg, res, cases, source, st, start, end)
    return openpyxl.load_workbook(io.BytesIO(data))


def test_the_operations_report_has_them(office):
    day = dt.date(2026, 12, 27)
    assert "外流事件" not in ops(office, day, day).sheetnames
    n = office.leak()
    drill, office.n = office.leak(drill=True), n
    I.assign(office.reg, n, "rev", "rev")
    I.answer(office.reg, n, CLEAR, "rev")
    office.settle(n)
    office.later(days=2)
    I.close(office.reg, n, "发错了邮件", "以后先核对收件人", "two")

    def head(a, b):
        wb = ops(office, a, b)
        return wb, {r[0].value: r[1].value for r in wb["概览"].iter_rows()}
    wb, h = head(day, day)
    assert h["外流事件"] == "本期 1 件，期末未结案 1 件"       # it was closed two days later
    assert h["外流事件演练"] == "本期 1 次"
    rows = [dict(zip([c.value for c in wb["外流事件"][1]], [c.value for c in r]))
            for r in wb["外流事件"].iter_rows(min_row=2)]
    assert [(r["事件"], r["演练"]) for r in rows] == [(drill, "是"), (n, None)]
    assert rows[1]["整份文件涉及人数"] == 4 and rows[1]["已办理的义务"] == "5/5"
    assert (rows[1]["发现时间"], rows[1]["结案时间"]) == ("2026-12-27 10:05", "2026-12-29 10:10")
    assert (rows[1]["原因"], rows[1]["超期"]) == ("发错了邮件", 0)
    assert not {"本期", "期末未结"} & rows[1].keys()
    _wb, h = head(day + dt.timedelta(1), day + dt.timedelta(9))
    assert h["外流事件"] == "本期 0 件，期末未结案 0 件"
    assert "外流事件" not in ops(office, day - dt.timedelta(9), day - dt.timedelta(1)).sheetnames
    assert "外流事件" not in ops(office, day, day, "demo").sheetnames


# ----------------------------------------------------------------- the facts in the letters
def test_the_facts_for_the_letters(office):
    r = office.export(purpose="client", note="给客户财务部", by="prep")
    found = X.concerns(r["data"], "f.xlsx")
    n = office.leak(r["number"], part=E.counts(found), file="f.xlsx", file_hash="cd" * 32)
    office.later(hours=1)
    office.leak(r["number"], at=dt.datetime(2026, 12, 27, 10, 2))
    I.answer(office.reg, n, CLEAR, "rev")
    office.settle(n, "contain")
    I.skip(office.reg, n, "persons", "没有人下载过", "rev")
    I.agree(office.reg, n, "persons", True, "two")
    f = I.facts(office.x, office.entry(), office.st, "华辰", found, struck=["李强"])
    assert (f["found"], f["where"], f["hash"], f["made"]) == (
        "2026-12-27 10:02", "客户在网盘上看到", "cd" * 32, "2026-12-27 10:00")
    assert f["names"] == {"王芳": ["people"], "赵磊": ["people", "money"], "陈静": ["people"]}
    assert f["kinds"] == ["people", "money", "health"] and f["reach"] == "任何人（公开的网络）"
    assert f["measures"] == [f"【请核对：{WHY}】"] and f["purpose"] == "发给客户：给客户财务部"
    said = {d["key"]: d["said"] for d in f["duties"]}
    assert said["persons"] == "2026-12-27 11:10 rev：没有人下载过（two 同意）" and not said["client"]
    assert len(f["steps"]) == len(office.x["steps"]) and len(f["finds"]) == 2
    I.hold(office.reg, n, "先停一停", "rev", "prep")
    assert I.facts(office.x, office.entry(), office.st, "华辰")["measures"][1] == \
        "暂停有关人员从审计系统导出资料"
