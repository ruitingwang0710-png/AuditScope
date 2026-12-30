"""
V6.2: another system's log as real ones come. Up to V6.1 a row without a user became a person
called "nan", a time with a zone was read as local time (night was judged eight hours off), a time
without seconds among others with them was dropped, 13/02 was no date, and a log of a company's
size took minutes at every click.
"""
import datetime as dt
import time

import pandas as pd
import pytest

import pages_security
import security
from registry import Registry
from test_v561_choices import _open
from test_v562_once import field, upload


def _read(times, tz="Asia/Shanghai", head="time", order=None):
    df = pd.DataFrame({head: times, "user": "li", "event": "export"}, dtype=object)
    events, info = security.file_events(df, security.suggest_columns(df), tz, order=order)
    return [f"{e['at']:%Y-%m-%d %H:%M:%S}" for e in events], info


@pytest.mark.parametrize("times, want", [
    (["2026-11-02T14:30:00Z", "2026-11-02 14:35:00.250Z"],
     ["2026-11-02 22:30:00", "2026-11-02 22:35:00"]),
    (["2026-11-02 14:30:00 UTC", "2026-11-02 14:30 gmt"], ["2026-11-02 22:30:00"] * 2),
    (["2026-11-02T10:00:00+08:00", "2026-11-02T10:05:00+0900", "2026-11-02 10:05:00 -05:00"],
     ["2026-11-02 10:00:00", "2026-11-02 09:05:00", "2026-11-02 23:05:00"]),
    (["2026-11-02T10:00:00Z", "2026-11-02 10:05:00"],
     ["2026-11-02 18:00:00", "2026-11-02 10:05:00"]),
    (["1262389740", "1262389740123", "1262389740.5"], ["2010-01-02 07:49:00"] * 3),
    (["02/Nov/2026:10:00:05 +0800"], ["2026-11-02 10:00:05"]),
    (["2026-11-02 10:00", "2026-11-02 10:05:30"], ["2026-11-02 10:00:00", "2026-11-02 10:05:30"]),
    (["2026/11/2 9:05", "2026-11-02 10:00:05,123", "20261102 100005"],
     ["2026-11-02 09:05:00", "2026-11-02 10:00:05", "2026-11-02 10:00:05"]),
    (["2026年3月4日 21:05", "2026年11月12日 08:05:09"],
     ["2026-03-04 21:05:00", "2026-11-12 08:05:09"]),
    (["Nov 2, 2026 10:00:05 PM", "Nov 3, 2026 01:00:05 AM"],
     ["2026-11-02 22:00:05", "2026-11-03 01:00:05"]),
])
def test_a_time_is_read_as_what_it_says(times, want):
    got, info = _read(times)
    assert (got, info["skipped"]) == (want, 0)


@pytest.mark.parametrize("times, order, sure, first", [
    (["01/02/2026 10:00:00", "13/02/2026 10:00:00"], "dmy", True, "2026-02-01"),
    (["01/02/2010 06:49:00", "01/13/2010 06:49:00"], "mdy", True, "2010-01-02"),
    # no number above 12: the log is written in order
    (["11/01/2026 10:00", "12/01/2026 10:00", "01/02/2026 9:00"], "dmy", True, "2026-01-11"),
    (["01/11/2026 10:00", "01/12/2026 10:00", "02/01/2026 9:00"], "mdy", True, "2026-01-11"),
    (["14.03.2026 21:05"], "dmy", True, "2026-03-14"),
    (["3/14/2026 9:05 PM", "3/14/2026 12:05:10 AM"], "mdy", True, "2026-03-14"),
    (["03/04/2026 10:00"], "mdy", False, "2026-03-04"),            # nothing tells
])
def test_whether_the_day_or_the_month_comes_first(times, order, sure, first):
    got, info = _read(times)
    assert (info["order"], info["sure"], info["skipped"]) == (order, sure, 0)
    assert got[0].startswith(first)


def test_the_user_may_say_which_comes_first():
    got, info = _read(["03/04/2026 10:00"], order="dmy")
    assert got == ["2026-04-03 10:00:00"] and info["sure"]
    got, _ = _read(["2026-03-04 10:00"], order="dmy")              # nothing to choose here
    assert got == ["2026-03-04 10:00:00"]


def test_night_is_judged_by_the_clock_of_the_workspace():
    """14:30 in Greenwich is 22:30 in Shanghai and half past one in Sydney."""
    df = pd.DataFrame({"time": ["2026-11-02T14:30:00Z"], "user": ["li"], "event": ["export"]})
    for tz, hour, rules in (("Asia/Shanghai", 22, ["DS-02"]), ("Australia/Sydney", 1, ["DS-02"]),
                            ("Europe/London", 14, [])):
        events, _ = security.file_events(df, security.suggest_columns(df), tz)
        assert events[0]["at"].hour == hour
        assert [f["rule"] for f in security.run_rules(events, "file")["flags"]] == rules


def test_who_did_it():
    """No user is nobody; somebody whose name reads like a missing value is somebody."""
    text = ("time,user,event,object\n2026-11-02 10:00:00,,export,a\n"
            "2026-11-02 10:01:00,nan,export,b\n"
            "2026-11-02 10:02:00,NULL,export,c\n2026-11-02 10:03:00,NA,export,\n"
            "2026-11-02 10:04:00,-,export,e\n2026-11-02 10:05:00, li ,export,nan\n")
    df = security.read_log_file(text.encode(), "log.csv")
    events, info = security.file_events(df, security.suggest_columns(df))
    assert [(e["user"], e["object"]) for e in events] == [("nan", "b"), ("NA", None), ("li", "nan")]
    assert info["skipped"] == 3 and [e["ref"] for e in events] == [3, 5, 7]       # the file's rows


def test_a_sign_in_that_failed_says_so_in_another_column():
    df = pd.DataFrame({"time": "2026-11-02 09:00:00", "user": "li", "event": ["Logon"] * 3,
                       "detail": ["ok", "Failed: wrong password", None]}, dtype=object)
    events, _ = security.file_events(df, {**security.suggest_columns(df), "detail": "detail"})
    assert [e["kind"] for e in events] == ["login", "login_failed", "login"]


def test_a_year_that_cannot_be_is_no_time():
    got, info = _read(["2026-11-02 10:00:00", "1899-12-30 10:00:00", "9999-12-31 10:00:00"])
    assert got == ["2026-11-02 10:00:00"] and info["skipped"] == 2


def test_names_of_columns_that_logs_have():
    m = security.suggest_columns(pd.DataFrame(columns=["id", "date", "user", "pc", "filename"]))
    assert (m["at"], m["user"], m["object"], m["kind"]) == ("date", "user", "filename", None)
    m = security.suggest_columns(pd.DataFrame(columns=["日期", "时间", "用户", "文件名", "文件"]))
    assert (m["at"], m["object"]) == ("时间", "文件")                # "date" only without a better one


def test_a_file_that_holds_one_kind_of_event():
    df = pd.DataFrame({"date": ["01/13/2010 23:10:00"], "user": ["ABC0001"], "filename": ["x.doc"]})
    m = security.suggest_columns(df)
    with pytest.raises(ValueError, match="操作"):
        security.file_events(df, m)
    events, info = security.file_events(df, m, every="export")
    assert (events[0]["kind"], events[0]["object"], info["kinds"]) == ("export", "x.doc",
                                                                      {"export": 1})


def test_names_of_events_that_say_nothing_to_this_program():
    """Up to V6.1 they were "other", without a word: a log of drives had no export in it."""
    df = pd.DataFrame({"time": ["2026-11-02 09:00:00"] * 6, "user": ["li"] * 5 + [None],
                       "event": ["打印", "Connect", "Disconnect", "Connect", "export", "Connect"]},
                      dtype=object)
    cols = security.suggest_columns(df)
    events, info = security.file_events(df, cols)
    assert info["kinds"] == {"other": 4, "export": 1}
    assert list(info["unknown"].items()) == [("Connect", 2), ("打印", 1), ("Disconnect", 1)]
    events, info = security.file_events(df, cols, names={"Connect": "export", "export": "view"})
    assert [e["kind"] for e in events] == ["other", "export", "other", "export", "export"]
    assert info["unknown"]["Connect"] == 2                       # so that it can be asked again
    assert security.file_events(df.iloc[4:5], cols)[1]["unknown"] == {}


def test_a_log_of_a_companys_size():
    """200,000 rows: 37 seconds of work with V6.1, under one now."""
    n = 200_000
    at = pd.Series(pd.date_range("2026-01-05 08:00:00", periods=n, freq="37s"))
    df = pd.DataFrame({"time": at.dt.strftime("%m/%d/%Y %H:%M:%S"),
                       "user": [f"u{i % 500}" for i in range(n)],
                       "event": ["Logon" if i % 3 else "export" for i in range(n)],
                       "object": [f"f{i}.doc" for i in range(n)]})
    t = time.process_time()
    events, info = security.file_events(df, security.suggest_columns(df))
    assert len(events) == n and info["order"] == "mdy"
    assert events[-1]["at"] == at.iloc[-1].to_pydatetime()
    assert time.process_time() - t < 12


# ----------------------------------------------------------------- the page
LOG = ("date,user,filename\n03/04/2026 10:00:00,li,a.doc\n03/04/2026 23:30:00,li,b.doc\n")


@pytest.fixture
def desk(tmp_path, monkeypatch):
    h = str(tmp_path / "home")
    Registry(h).create_user("lead", "Lead", "Admin", "only-for-this-test")
    monkeypatch.setenv("AUDITSCOPE_HOME", h)
    monkeypatch.setenv("AUDITSCOPE_CONFIG", str(tmp_path / "cfg"))
    return h


def _loaded(text: str):
    b = _open("15")
    b.choose("ds_source", b.option("ds_source", "导入"))
    upload(b, "日志文件（CSV / Excel）", ("copies.csv", text.encode()))
    return b


def _said(b) -> str:
    return " | ".join(str(x.value) for x in [*b.at.caption, *b.at.warning, *b.at.error])


def test_the_page_asks_what_the_file_does_not_say(desk):
    b = _loaded(LOG)
    assert "请指定以下列：操作" in _said(b)
    b.choose("ds_every", "导出、拷贝或外发")
    assert "读取 2 条" in _said(b) and "2026-03-04" in _said(b)
    order = next(w.key for w in b.at.radio if (w.key or "").startswith("ds_order_"))
    assert "请确认" in b._get(order).help
    b.choose(order, "日/月/年")
    assert "2026-04-03" in _said(b) and b.text(order) == "日/月/年"
    b.choose(order, "月/日/年")
    assert "2026-03-04" in _said(b) and b.text(order) == "月/日/年"


def test_the_page_reads_a_log_once(desk, monkeypatch):
    """Every click drew the page from the whole log anew: read, its prompts worked out, and those
    for each value of a parameter."""
    n = {"file_events": 0, "read_log_file": 0, "run_rules": 0}
    for name in n:
        def count(first, *a, _real=getattr(security, name), _name=name, **kw):
            n[_name] += _name != "run_rules" or len(first) == 2   # the workspace has its own log
            return _real(first, *a, **kw)
        monkeypatch.setattr(security, name, count)
    b = _loaded("time,user,event\n2026-11-02 23:00:00,li,export\n2026-11-02T10:00:00Z,li,view\n")
    assert "已换算为 Asia/Shanghai" in _said(b)
    was = dict(n)
    assert was["file_events"] == was["read_log_file"] == 1 and was["run_rules"] > 1
    b.choose("ds_show", "全部")
    b.click()
    assert n == was and field(b, "时间 *").value == "time"
    b.choose("ds_sweep", "DS-02 夜间开始（时）")                       # this asks for something new
    assert n["run_rules"] > was["run_rules"] and n["file_events"] == 1
    assert b.at.session_state["ds_log"]["kept"]["res"][1]["events"] == 2


def test_another_file_is_read_anew(desk):
    b = _loaded(LOG)
    b.choose("ds_every", "导出、拷贝或外发")
    order = next(w.key for w in b.at.radio if (w.key or "").startswith("ds_order_"))
    b.choose(order, "日/月/年")
    upload(b, "日志文件（CSV / Excel）", ("next.csv", LOG.replace("li", "wang").encode()))
    log = b.at.session_state["ds_log"]
    assert {e["user"] for e in log["events"]} == {"wang"}
    assert log["events"][0]["at"] == dt.datetime(2026, 3, 4, 10)             # its own question


def test_the_page_asks_what_unknown_names_are(desk):
    rows = [f"2026-11-{d:02} 23:00:00,li,{what}\n" for d in (2, 3)
            for what in ("Connect", "Disconnect", "*Print* [x](http://a.example)")]
    b = _loaded("time,user,event\n" + "".join(rows))
    ask = {w.label: w.key for w in b.at.selectbox if (w.key or "").startswith("ds_name_")}
    assert list(ask) == ["Connect（2 条）", "Disconnect（2 条）",
                         r"\*Print\* \[x\]\(hxxp://a\.example\)（2 条）"]     # no link, no address
    box = next(e for e in b.at.expander if e.label.startswith("没有认出的操作名称"))
    assert box.label == "没有认出的操作名称：3 种，6 条" and box.proto.expanded
    assert "没有做出任何判断" in _said(b)                         # not: no prompts, all is well
    assert not any("没有行为风险提示" in x.value for x in b.at.success)
    b.choose(ask["Connect（2 条）"], "导出、拷贝或外发")
    assert "没有做出任何判断" not in _said(b)
    assert not any(d.value.empty for d in b.at.dataframe)         # a prompt that is no case yet
    log = b.at.session_state["ds_log"]
    assert log["names"] == {"Connect": "export"} and log["info"]["kinds"] == {"export": 2,
                                                                             "other": 4}
    assert [f["rule"] for f in log["kept"]["res"][1]["flags"]] == ["DS-02", "DS-02"]
    upload(b, "日志文件（CSV / Excel）", ("next.csv", b"time,user,event\n2026-11-02,li,Connect\n"))
    assert b.at.session_state["ds_log"]["info"]["kinds"] == {"other": 1}     # asked for each file


def test_so_many_unknown_names_are_not_all_asked(desk):
    rows = "".join(f"2026-11-02 23:00:{i:02},li,name{i}\n" for i in range(20))
    b = _loaded("time,user,event\n" + rows)
    assert sum((w.key or "").startswith("ds_name_") for w in b.at.selectbox) == 12
    assert "另有 8 种" in _said(b)


def test_kinds_offered_are_kinds_the_rules_know():
    kinds = {k for k, _ in security.EVENT_PATTERNS}
    assert set(pages_security.KINDS) <= kinds
