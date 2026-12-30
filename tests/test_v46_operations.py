"""
V4.6 risk operations: prompts as cases (owner, deadline, outcome,
remediation, separation of duties), activity after a decision, rule results,
trying parameters, the user-day model, the report, and exports in which text
stays text.
"""
import datetime as dt
import io
import os
import sqlite3

import pandas as pd
import pytest
from openpyxl import Workbook, load_workbook

import demo_security as DS
import registry
import security
import security_cases as SC
from engines import behaviour as B
from engines import risk_ops as R
from engines import safe_export
from engines import user_days as U

DUE = dt.date(2030, 1, 10)
PW = "a-test-password"


@pytest.fixture
def reg(tmp_path, monkeypatch):
    monkeypatch.setattr(registry, "PBKDF2_ITERATIONS", 1000)
    r = registry.Registry(str(tmp_path))
    for u, role in (("rev", "Reviewer"), ("rev2", "Reviewer"), ("boss", "Admin"), ("prep", "Preparer")):
        r.create_user(u, u, role, PW)
    return r


@pytest.fixture(scope="module")
def demo():
    ev, _ = security.demo_events()
    st = dict(registry.SECURITY_DEFAULTS)
    return ev, st, security.run_rules(ev, "demo", st, DS.KNOWN_USERS)


def _flag(user="prep", events=3, at=dt.datetime(2026, 11, 12, 23, 0), rule="DS-02", sev="High",
          source="live", hours=0):
    return {"flag_key": f"{source}|{rule}|{user}|{at:%Y-%m-%d %H:%M}", "rule": rule,
            "rule_name": "x", "rule_name_en": "x", "severity": sev, "user": user, "at": at,
            "until": at + dt.timedelta(hours=hours), "refs": [], "events": events,
            "message": "夜间导出", "message_en": "night export"}


def _case(reg, flag):
    rec = SC.localise(SC.records(reg), "Asia/Shanghai")
    return next(x for x in SC.views([flag], rec, SC.today("Asia/Shanghai"))
                if x["flag_key"] == flag["flag_key"])


# ------------------------------------------------------------------ the workflow
def test_a_case_from_prompt_to_closed(reg):
    st, f = reg.security_settings(), _flag()
    assert SC.sync(reg, [f], "live", st) == 1 and SC.sync(reg, [f], "live", st) == 0
    x = _case(reg, f)
    assert x["status"] == "Open" and x["due"] == R.add_working_days(SC.today(st["timezone"]), 1)
    SC.assign(reg, f, "rev", DUE, "boss", st)
    assert (_case(reg, f)["status"], _case(reg, f)["owner"]) == ("Under review", "rev")
    with pytest.raises(ValueError, match="整改措施"):
        SC.decide(reg, f, "confirmed", "未经批准导出", "rev", st)
    with pytest.raises(ValueError, match="负责人和期限"):
        SC.decide(reg, f, "confirmed", "未经批准导出", "rev", st, "删除本地副本")
    SC.decide(reg, f, "confirmed", "未经批准导出", "rev", st, "删除本地副本", "boss", DUE)
    with pytest.raises(ValueError, match="尚未完成"):
        SC.verify_action(reg, f, True, "已检查完毕", "rev", st)
    SC.complete_action(reg, f, "已删除并确认", "boss", st)
    with pytest.raises(ValueError, match="不能自己验证"):
        SC.verify_action(reg, f, True, "已检查完毕", "boss", st)
    SC.verify_action(reg, f, False, "还有一份副本", "rev", st)
    x = _case(reg, f)
    assert x["status"] == "Escalated" and not x["action_done_at"]
    SC.complete_action(reg, f, "第二份也已删除", "boss", st)
    SC.verify_action(reg, f, True, "已检查，无副本", "rev", st)
    x = _case(reg, f)
    assert x["status"] == "Closed" and x["outcome"] == "confirmed" and not x["needs_work"]
    steps = [h["event"] for h in SC.history(reg, f["flag_key"])]
    assert steps == ["case opened", "case assigned", "case decided", "case action done",
                     "case action rejected", "case action done", "case closed"]
    assert reg.verify_log()["ok"]


def test_separation_of_duties_and_states(reg):
    st, f = reg.security_settings(), _flag(user="rev")
    for step in (lambda: SC.assign(reg, f, "rev2", DUE, "rev", st),
                 lambda: SC.decide(reg, f, "false_alarm", "是我本人加班", "rev", st),
                 lambda: SC.assign(reg, f, "rev", DUE, "boss", st),
                 lambda: SC.decide(reg, f, "confirmed", "未经批准", "boss", st, "删除副本", "rev", DUE)):
        with pytest.raises(ValueError, match="职责分离"):
            step()
    assert SC.records(reg) == []                      # a refused step leaves nothing behind
    with pytest.raises(ValueError, match="复核人或管理员"):
        SC.assign(reg, f, "prep", DUE, "boss", st)
    with pytest.raises(ValueError, match="理由"):
        SC.decide(reg, f, "explained", "ok", "boss", st)
    SC.decide(reg, f, "explained", "项目经理已确认加班", "boss", st)
    with pytest.raises(ValueError, match="当前状态"):
        SC.decide(reg, f, "false_alarm", "改主意了吗", "boss", st)
    SC.reopen(reg, f, "结论选错了", "boss", st)
    x = _case(reg, f)
    assert x["status"] == "Open" and x["outcome"] is None and x["owner"] is None


def test_nobody_gets_a_case_by_the_table_alone(reg):
    """V6.1: somebody has made themself a reviewer with a database tool, to close a case on a friend
    of theirs. What the signed log says of the account is lower, and that counts."""
    st, f = reg.security_settings(), _flag(user="rev2")
    with sqlite3.connect(reg.path) as c:
        c.execute("UPDATE users SET role='Reviewer' WHERE username='prep'")
    for step in (lambda: SC.assign(reg, f, "prep", DUE, "boss", st),
                 lambda: SC.decide(reg, f, "confirmed", "未经批准导出", "boss", st, "删除副本", "prep", DUE)):
        with pytest.raises(ValueError, match="在用的复核人或管理员"):
            step()
    SC.assign(reg, f, "rev", DUE, "boss", st)


def test_activity_after_a_decision_comes_back(reg):
    st, f = reg.security_settings(), _flag(rule="DS-05", events=4)
    SC.sync(reg, [f], "live", st)
    SC.decide(reg, f, "explained", "交接期间经批准使用", "rev", st)
    assert not _case(reg, f)["needs_work"]
    more = {**f, "events": 9}
    SC.sync(reg, [more], "live", st)                  # the snapshot follows, the decision's count not
    x = _case(reg, more)
    assert x["grown"] and x["needs_work"] and x["status"] == "Cleared"


def test_a_case_survives_a_parameter_change(reg):
    st = reg.security_settings()
    f = _flag(rule="DS-01", hours=1)
    SC.sync(reg, [f], "live", st)
    moved = {**_flag(rule="DS-01", at=f["at"] + dt.timedelta(minutes=10), hours=1)}
    assert SC.sync(reg, [moved], "live", st) == 0     # the same burst, starting later
    rec = SC.localise(SC.records(reg), "Asia/Shanghai")
    gone = SC.views([], rec, SC.today("Asia/Shanghai"))
    assert len(gone) == 1 and not gone[0]["current"] and gone[0]["message"] == "夜间导出"


def test_two_prompts_on_the_same_days_stay_two():
    a = _flag(rule="DS-05", hours=48)
    b = _flag(rule="DS-05", at=a["at"] + dt.timedelta(hours=1), hours=48)
    assert R.pair([a, b], [a]) == [(0, 0)] and sorted(R.pair([a, b], [b, a])) == [(0, 1), (1, 0)]
    assert R.pair([_flag(user="x")], [_flag(user="y")]) == []


def test_working_days_and_overdue():
    fri = dt.date(2026, 11, 20)
    assert R.add_working_days(fri, 1) == dt.date(2026, 11, 23)
    f = _flag()
    rec = {"status": "Under review", "due": fri}
    assert not R.view(f, rec, fri)["overdue"] and R.view(f, rec, fri + dt.timedelta(1))["overdue"]


def test_a_v45_registry_is_extended_and_its_reviews_kept(tmp_path):
    path = os.path.join(tmp_path, "auditscope_registry.db")
    with sqlite3.connect(path) as c:
        c.executescript(registry.SCHEMA)
        c.execute("INSERT INTO security_reviews VALUES ('live|DS-02|prep|2026-11-12 23:00','prep',"
                  "'DS-02','Cleared','已核实为加班导出','rev','2026-11-13 02:00:00')")
    c.close()
    reg, st = registry.Registry(str(tmp_path)), dict(registry.SECURITY_DEFAULTS)
    f = _flag()
    assert SC.sync(reg, [f], "live", st) == 0          # the snapshot is filled in, no new case
    x = _case(reg, f)
    assert x["status"] == "Cleared" and x["message"] == "夜间导出" and not x["grown"]
    m = R.metrics([x], ["DS-02"])["total"]
    assert m["unclassified"] == 1 and m["decided"] == 0
    assert x["opened_at"] is None                      # decided before there were cases
    day = SC.today(st["timezone"])
    assert security.period_figures([x], day, day)["opened"] == 0


# ------------------------------------------------------------------ results and trials
def test_rates_need_enough_cases(demo, reg):
    _, st, res = demo
    cases, day = security.case_views(reg, res["flags"], "demo", st, simulated=True)
    assert day == DS.AS_OF and len(cases) == 9 and SC.records(reg) == []   # nothing is stored
    m = R.metrics(cases, list(B.RULES))
    t = m["total"]
    assert (t["decided"], t["false_alarm"], t["explained"], t["confirmed"]) == (8, 2, 3, 3)
    assert t["false_rate"] == 0.25 and t["overdue"] == 1
    assert (t["on_time"], t["timed"]) == (7, 8)
    assert all(v["false_rate"] is None for v in m["rules"].values())       # one or two each


def test_simulated_handling_respects_the_same_rules():
    for (_rule, user), (opened, _due, owner, decided, action) in DS.HANDLING.items():
        role = {u: v[0] for u, v in DS.USERS.items()}
        assert owner != user and role[owner] in ("Reviewer", "Admin")
        if decided:
            assert decided[1] != user and decided[0] >= opened
        if action:
            assert action[1] != user
            if action[4]:
                assert action[4][1] != action[3][1] and action[4][1] != user


def test_a_trial_shows_what_would_be_lost(demo, reg):
    ev, st, res = demo
    cases, _ = security.case_views(reg, res["flags"], "demo", st, simulated=True)

    def trial(**kw):
        return security.backtest(ev, "demo", st, {**B.DEFAULTS, **kw}, cases, DS.KNOWN_USERS)
    same = trial()
    assert (same["now"], same["then"], same["kept"]) == (9, 9, 9)
    r = trial(reveal_per_day=15)
    assert (r["lost_false"], r["lost_confirmed"], len(r["gained"])) == (1, 0, 0)
    r = trial(near_cap_count=5)
    assert (r["lost_false"], r["lost_confirmed"]) == (0, 1) and r["rules"]["DS-04"]["then"] == 0
    r = trial(reveal_per_day=2)
    assert not r["lost"] and {f["rule"] for f in r["gained"]} == {"DS-07"}
    rows = security.sweep(ev, "demo", st, "reveal_per_day", cases, DS.KNOWN_USERS)
    n = [x["prompts"] for x in rows]
    assert n == sorted(n, reverse=True) and 10 in [x["value"] for x in rows]


# ------------------------------------------------------------------ the model
def test_the_model_finds_the_day_under_every_threshold(demo):
    ev, _, res = demo
    r = U.score(ev, None, DS.KNOWN_USERS)
    first = r["days"][0]
    assert (first["user"], first["day"]) == ("liqiang", dt.date(2026, 11, 21))
    assert U.ruled(first, res["flags"]) == [] and "夜间或周末" in first["reasons"]
    top = [x for x in r["days"] if x["top"]]                      # V6.2: and then planted ones
    assert len(top) == 6 and all(U.ruled(x, res["flags"]) for x in top[1:4])
    assert first["score"] > 1.5 * top[1]["score"]
    again = U.score(list(reversed(ev)), None, DS.KNOWN_USERS)
    assert [(x["user"], x["day"], x["score"]) for x in again["days"]] == [
        (x["user"], x["day"], x["score"]) for x in r["days"]]
    assert "admin" not in {x["user"] for x in r["days"]}       # not a user


def test_the_model_does_not_run_on_too_little():
    ev = [{"at": dt.datetime(2026, 11, 2 + i, 9), "user": "u", "kind": "view"} for i in range(6)]
    ev += [{"at": dt.datetime(2026, 11, 2, 9), "user": "new", "kind": "view"},
           {"at": dt.datetime(2026, 11, 2, 9), "user": "system", "kind": "other"}]
    r = U.score(ev)
    assert not r["enough"] and r["days"] == [] and r["unjudged"] == ["new"] and r["early"] == 6


def test_a_user_day_is_filed_by_hand(demo, reg):
    ev, st, res = demo
    f = U.as_flag(U.score(ev, None, DS.KNOWN_USERS)["days"][0], "demo")
    SC.file(reg, f, "rev", st)
    with pytest.raises(ValueError, match="已经建案"):
        SC.file(reg, f, "rev", st)
    cases, _ = security.case_views(reg, res["flags"], "demo", st)
    x = next(x for x in cases if x["rule"] == U.RULE)
    assert x["current"] and x["rule_name"] == U.RULE_NAME[0] and x["status"] == "Open"
    SC.decide(reg, x, "confirmed", "周末带走资料", "rev", st, "收回导出权限", "boss", DUE)


# ------------------------------------------------------------------ report and dashboard
def test_the_report_rebuilds_the_position_at_the_end(demo, reg):
    _, st, res = demo
    cases, _ = security.case_views(reg, res["flags"], "demo", st, simulated=True)
    a, b = dt.date(2026, 11, 16), dt.date(2026, 11, 20)
    fig = security.period_figures(cases, a, b)
    assert (fig["opened"], fig["decided"], fig["confirmed"], fig["false_alarm"]) == (3, 2, 1, 1)
    assert (fig["open"], fig["overdue"]) == (1, 0)      # DS-04, decided only on 11-24
    assert (fig["actions_open"], fig["actions_closed"]) == (0, 0)
    data = security.ops_report(reg, res, cases, "demo", st, dt.date(2026, 11, 1), DS.AS_OF, True)
    wb = load_workbook(io.BytesIO(data))
    assert wb.sheetnames == ["概览", "案件清单", "规则效果", "整改跟踪", "规则覆盖", "参数", "参数变更"]
    head = {r[0].value: r[1].value for r in wb["概览"].iter_rows()}
    assert "模拟" in head["处理记录"] and head["其中：确认问题"] == 3
    assert wb["案件清单"].max_row == 10 and wb["整改跟踪"].max_row == 4
    with pytest.raises(ValueError):
        security.ops_report(reg, res, cases, "demo", st, b, a)


def test_dashboard_counts_owner_overdue_and_actions(reg, monkeypatch):
    monkeypatch.setattr(security.protect, "plaintext_counts", lambda c: {})
    for _ in range(5):
        reg.log("ghost", "failed sign-in")
    st = reg.security_settings()
    f = security.run_rules(security.live_events(reg.access_log(None)), "live", st,
                           {"rev", "boss"})["flags"][0]
    assert "行为风险提示待处理" in security.open_items(None, reg)[0]["item"]     # not yet filed
    SC.assign(reg, f, "rev", dt.date(2020, 1, 1), "boss", st)
    it = security.open_items(None, reg, me="rev")[0]
    assert it["priority"] == "High" and "超期 1 条" in it["item"] and "分派给你 1 条" in it["item"]
    SC.decide(reg, f, "confirmed", "外部尝试登录", "rev", st, "限制登录来源", "boss", DUE)
    items = security.open_items(None, reg)
    assert len(items) == 1 and "整改未关闭" in items[0]["item"]


def test_deadline_settings_are_checked(reg):
    reg.set_security_setting("case_sla_days", {"High": 2, "Medium": 4, "Low": 6}, "boss")
    assert reg.security_settings()["case_sla_days"]["High"] == 2
    with pytest.raises(ValueError):
        reg.set_security_setting("case_sla_days", {"High": 0, "Medium": 4, "Low": 6}, "boss")


# ------------------------------------------------------------------ exports
def test_text_stays_text_in_exports(reg):
    bad = '=HYPERLINK("http://x.test","a")'
    wb = Workbook()
    wb.active["A1"] = bad
    safe_export.text_only(wb)
    buf = io.BytesIO()
    wb.save(buf)
    cell = load_workbook(io.BytesIO(buf.getvalue())).active["A1"]
    assert cell.value == bad and cell.data_type != "f"
    df = pd.DataFrame({"username": [bad, "+1", "u", None], "rows": [-5, 1, 2, 3]})
    text = safe_export.csv_bytes(df).decode("utf-8-sig")
    assert "'=HYPERLINK" in text and "'+1" in text and "-5" in text and "'-5" not in text
    data = security.detail_export(pd.DataFrame({"摘要": [bad]}), 10)
    assert load_workbook(io.BytesIO(data)).active["A2"].data_type != "f"
