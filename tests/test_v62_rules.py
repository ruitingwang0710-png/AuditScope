"""
V6.2: the behaviour rules after the check on public data. A night like the person's other nights
is not prompted, exports without a row count are judged by their number, the first export of
somebody long active without any is prompted, what was confirmed as a problem is nobody's habit,
and an engagement that is restored after a look at it no longer breaks the page.
"""
import datetime as dt

import pytest

import db
import registry
import security
import security_cases as SC
from engines import behaviour as B

DAY = dt.datetime(2026, 3, 2)                                   # a Monday
PW = "a-test-password"


def _ev(day: float, hour: float, kind: str = "export", user: str = "li", **kw) -> dict:
    return {"at": DAY + dt.timedelta(days=day, hours=hour), "user": user, "kind": kind,
            "ref": f"{user}{day}/{hour}{kind}", **kw}


def _run(events, rule, params=None, **kw) -> list[dict]:
    return sorted((f for f in B.run(events, params, **kw)["flags"] if f["rule"] == rule),
                  key=lambda f: f["at"])


def _basis(events, rule, params=None) -> tuple[bool, str]:
    return next((c["ran"], c["basis"]) for c in B.run(events, params)["coverage"]
                if c["rule"] == rule)


# ------------------------------------------------------------------ nights
def _nights(n: int, rows=100, step: int = 1, first: int = 0) -> list[dict]:
    return [_ev(first + step * k, 23, rows=rows) for k in range(n)]


def test_a_night_like_the_others_is_not_prompted():
    ev = _nights(9)
    assert [f["at"].day for f in _run(ev, "DS-02")] == [2, 3, 4, 5, 6]          # the first five are
    assert _basis(ev, "DS-02") == (True, "导出 9 次，查看完整号码 0 次；1 人经常在夜间导出，"
                                         "其中 4 个夜晚与平时相当，未提示")
    assert len(_run(ev, "DS-02", B.UNTIL_V61)) == 9
    assert len(_run(ev, "DS-02", {"night_habit": 2})) == 2
    assert "经常" not in _basis(ev, "DS-02", B.UNTIL_V61)[1]
    assert len(_run(ev + [_ev(8, 23, user="wu", rows=1)], "DS-02")) == 6     # nobody else's habit


def test_one_night_counts_once_and_only_sixty_days_back():
    late = [_ev(k, h, rows=10) for k in range(4) for h in (22.5, 23.5, 30.5)]   # 30.5: next morning
    assert len(_run(late, "DS-02")) == 4
    assert len(_run(late + _nights(1, first=6), "DS-02")) == 5                  # four nights before
    assert [f["at"].day for f in _run(_nights(5) + _nights(1, first=60), "DS-02")][-1] == 6
    assert len(_run(_nights(5) + _nights(1, first=61), "DS-02")) == 6


@pytest.mark.parametrize("rows, prompted", [(999, False), (1000, False), (1499, False),
                                            (1500, True), (80_000, True)])
def test_a_night_with_far_more_than_usual_is_prompted(rows, prompted):
    ev = _nights(8, rows=500) + _nights(1, rows=rows, first=9)
    assert len(_run(ev, "DS-02")) == 5 + prompted
    if prompted:
        assert _run(ev, "DS-02")[-1]["severity"] == "High"
    once_more = _nights(1, rows=2000) + _nights(7, rows=500, first=1)           # not the highest
    assert len(_run(once_more + _nights(1, rows=rows, first=9), "DS-02")) == 5 + prompted


def test_a_night_with_far_more_exports_than_usual_is_prompted_where_rows_are_unknown():
    ev = [_ev(k, 22 + i / 10) for k in range(8) for i in range(2)]
    for n, prompted in ((4, 0), (5, 0), (6, 1), (30, 1)):
        more = [_ev(9, 22 + i / 50) for i in range(n)]
        assert len(_run(ev + more, "DS-02")) == 5 + prompted
        assert len(_run(ev + more, "DS-02", {"export_min_count": 0})) == 5       # not by number
    f = _run(ev, "DS-02")[0]                              # up to V6.1: "导出 2 次共 0 行"
    assert "导出 2 次（日志没有行数）" in f["message"] and "0 行" not in f["message"]
    assert "2 export(s) without a row count in the log, 0 reveal(s)" in f["message_en"]
    assert "导出 1 次共 0 行" in _run([_ev(1, 23, rows=0)], "DS-02")[0]["message"]       # known


def test_the_other_rules_do_not_call_unknown_rows_none():
    up = {**_ev(0, 9, "role_change", "boss"), "target": "li", "role": "Reviewer"}
    f, = _run([up, _ev(0, 10), _ev(0, 11)], "DS-06")
    assert "小时内导出 2 次（日志没有行数）、查看完整号码 0 次" in f["message"]
    f, = _run([up, _ev(0, 10, rows=7), _ev(0, 11)], "DS-06")
    assert "小时内导出 2 次共 7 行、" in f["message"] and "7 rows exported" in f["message_en"]
    way_in = _ev(0, 9, "emergency", engagement=1, detail="x")
    f, = _run([way_in, _ev(0, 10, engagement=1)], "DS-08")
    assert "打开模块 0 次，导出 1 次（日志没有行数）" in f["message"]
    assert "exported: 1 export(s) without a row count" in f["message_en"]


def test_a_habit_is_one_of_a_kind():
    shown = _ev(9, 23, "reveal", object="AC-1")
    assert len(_run(_nights(8) + [shown], "DS-02")) == 6                 # nights of exports only
    assert len(_run(_nights(8) + _nights(1, first=9) + [shown], "DS-02")) == 6       # one is new
    assert _run([shown], "DS-02")[0]["message"] == (
        "03-11 23:00 起（22:00 至次日 7:00 之间）查看完整号码 1 次")          # nothing about exports
    both = [_ev(k, 23.1, "reveal", object="AC-1") for k in range(8)]
    assert len(_run(_nights(8) + both + [shown], "DS-02")) == 5
    assert len(_run(both + [shown], "DS-02")) == 5                       # and of reveals only
    assert len(_run(both + [shown], "DS-02", {"night_rows_high": 0})) == 5


# ------------------------------------------------------------------ exports without a row count
def _days(counts: list[int], user: str = "li", **kw) -> list[dict]:
    return [_ev(k, 9 + i / 10, user=user, **kw) for k, n in enumerate(counts) for i in range(n)]


def test_exports_without_rows_are_judged_by_their_number():
    ev = _days([2, 2, 2, 1, 3, 6, 5, 2])
    f, = _run(ev, "DS-03")
    assert (f["severity"], f["events"], f["at"].day) == ("Medium", 6, 7)
    assert "导出 6 次（日志没有行数，按次数比较），是本人平时单日次数（中位数 2 次）的 3.0 倍" in f["message"]
    assert "6 exports" in f["message_en"]
    assert "3.0 times the user's usual day (median 2)" in f["message_en"]
    assert _basis(ev, "DS-03") == (True, "23 次导出没有行数，按次数判断")
    assert _run(ev, "DS-03", B.UNTIL_V61) == []
    assert _basis(ev, "DS-03", B.UNTIL_V61) == (False, "导出记录没有行数")
    assert _run(_days([1, 1, 1, 1, 1, 4]), "DS-03") == []                # four times, but few
    assert len(_run(_days([1, 1, 1, 1, 1, 5]), "DS-03")) == 1            # as many as it takes
    for rows, n in ((4999, 0), (5000, 1)):
        last = _ev(5, 9, rows=rows)
        assert len(_run(_days([1] * 5, rows=1000) + [last], "DS-03")) == n
    assert _basis(_days([2, 2, 9]), "DS-03") == (
        True, "13 次导出没有行数，按次数判断；1 个用户日历史不足未判断")


def test_where_rows_are_known_they_decide():
    assert _run(_days([1, 1, 1, 1, 1, 9], rows=100), "DS-03") == []      # nine small ones
    assert _run(_days([1, 1, 1, 1, 1, 9], rows=0), "DS-03") == []        # known to be nothing
    ev = _days([1, 1, 1, 1, 1, 1], rows=9000) + [_ev(6, 9, rows=90_000)]
    mixed = ev + [_ev(k, 11 + i / 10) for k, n in enumerate([1] * 6 + [8]) for i in range(n)]
    for log in (ev, mixed):
        f, = _run(log, "DS-03")                                          # one prompt for the day
        assert f["severity"] == "High" and "90,000 行" in f["message"]
    assert _basis(mixed, "DS-03")[1] == ("7 次导出有行数，14 次导出没有行数，按次数判断；"
                                         "5 个用户日历史不足未判断")
    f, = _run([e for e in mixed if e.get("rows") != 90_000], "DS-03")
    assert "导出 8 次（日志没有行数" in f["message"]


# ------------------------------------------------------------------ the first export
def _work(days: int, user: str = "li") -> list[dict]:
    """So many days without an export, in a log that has one of somebody else from the start."""
    return [_ev(0, 8, user="wu")] + [_ev(k, h, "view", user) for k in range(days) for h in (9, 10)]


def test_the_first_export_of_somebody_long_active_without_any():
    ev = _work(20) + [_ev(20, 9, "login"), _ev(20, 14), _ev(20, 15), _ev(21, 9), _ev(40, 9)]
    f, = _run(ev, "DS-10")
    assert (f["events"], f["at"].day, f["severity"], f["user"]) == (2, 22, "Medium", "li")
    assert f["message"] == "2026-03-22 首次导出 2 次：此前在 20 个日子里有操作（2026-03-02 起），从没有导出过"
    assert "after 20 days of other work since 2026-03-02" in f["message_en"]
    assert _run(_work(19) + ev[-4:], "DS-10") == []              # the day itself does not count
    assert _run(ev, "DS-10", {"first_export_days": 21}) == _run(ev, "DS-10", B.UNTIL_V61) == []
    assert _basis(ev, "DS-10") == (True, "2 人有导出")
    assert _basis(ev, "DS-10", B.UNTIL_V61) == (False, "没有启用")


def test_days_before_the_first_export_in_the_log_show_nothing():
    """A log that records exports only from some day on would else prompt everybody."""
    late = [e for u in ("li", "wu", "xu") for e in _work(30, u)[1:]]
    ev = late + [_ev(30, 9, user="li"), _ev(31, 9, user="wu")]
    assert _run(ev, "DS-10") == []
    ev += [_ev(k, 9, "view", "xu") for k in range(32, 52)]
    assert [f["user"] for f in _run(ev + [_ev(53, 9, user="xu")], "DS-10")] == ["xu"]
    assert "此前在 20 个日子里有操作（2026-04-03 起）" in _run(
        ev + [_ev(53, 9, user="xu")], "DS-10")[0]["message"]


def test_a_first_export_with_many_rows_is_high_and_failed_sign_ins_are_no_work():
    f, = _run(_work(25) + [_ev(26, 9, rows=3000), _ev(26, 10, rows=2000)], "DS-10")
    assert f["severity"] == "High" and "共 5,000 行：" in f["message"]
    assert "5,000 rows" in f["message_en"]
    failed = [_ev(k, 9, "login_failed") for k in range(30)]
    assert _run([_ev(0, 8, user="wu")] + failed + [_ev(31, 9)], "DS-10") == []
    assert _run([_ev(0, 9)] + _work(30) + [_ev(40, 9)], "DS-10") == []   # it was not the first
    only = [_ev(k, 9) for k in range(30)]
    assert _run(only, "DS-10") == []
    assert _basis(only, "DS-10") == (False, "日志中只有导出，看不出谁一直没有导出")
    assert _basis(_work(3)[1:], "DS-10") == (False, "日志中没有导出记录")


# ------------------------------------------------------------------ problems are no habit
def test_what_was_confirmed_as_a_problem_is_nobodys_habit():
    ev = _nights(9)
    second = [("li", ev[1]["at"], ev[1]["at"])]
    assert [f["at"].day for f in _run(ev, "DS-02", problems=second)] == [2, 3, 4, 5, 6, 7]
    everything = [("li", ev[0]["at"], ev[-1]["at"])]
    assert len(_run(ev, "DS-02", problems=everything)) == 9
    assert len(_run(ev, "DS-02", problems=[("wu", ev[0]["at"], ev[-1]["at"])])) == 5    # another's
    busy = _days([2] * 5 + [6] * 6 + [7])
    assert [f["at"].day for f in _run(busy, "DS-03")][-1] < 13
    bad = [("li", DAY + dt.timedelta(days=5), DAY + dt.timedelta(days=10, hours=23))]
    assert _run(busy, "DS-03", problems=bad)[-1]["at"].day == 13


def test_a_trial_of_parameters_knows_what_was_confirmed():
    """Else the parameters in force would be tried without what they do in earnest."""
    ev = _nights(9)
    bad = [("li", ev[1]["at"], ev[1]["at"])]
    for told, now, then, by in (((), 5, 3, {0: 9, 3: 3, 5: 5, 8: 8, 15: 9}),
                                (bad, 6, 4, {0: 9, 3: 4, 5: 6, 8: 9, 15: 9})):
        r = security.backtest(ev, "file", {}, {"night_habit": 3}, [], None, told)
        assert (r["now"], r["then"], len(r["lost"])) == (now, then, now - then)
        got = security.sweep(ev, "file", {}, "night_habit", [], None, told)
        assert {x["value"]: x["prompts"] for x in got} == by


@pytest.fixture
def reg(tmp_path, monkeypatch):
    monkeypatch.setattr(registry, "PBKDF2_ITERATIONS", 1000)
    r = registry.Registry(str(tmp_path))
    for u, role in (("boss", "Admin"), ("rev", "Reviewer"), ("night", "Preparer")):
        r.create_user(u, u, role, PW)
    return r


def _live(n: int) -> list[dict]:
    """Exports on n nights as the workspace's own log would give them."""
    return [{**e, "user": "night", "engagement": 1, "member": True} for e in _nights(n)]


def test_a_confirmed_case_brings_the_later_nights_back(reg, monkeypatch, tmp_path):
    st, ev = reg.security_settings(), _live(9)
    monkeypatch.setattr(security, "workspace_events", lambda _reg, _st: ev)
    first = security.workspace_prompts(reg, st)["flags"]
    assert len(first) == 5 and security.problems(reg, "live") == []
    SC.sync(reg, first, "live", st)
    SC.decide(reg, first[0], "explained", "加班做询证函，经理知道", "rev", st)
    SC.decide(reg, first[2], "confirmed", "导出后发到了私人邮箱", "rev", st, "收回导出权限", "boss",
              dt.date(2030, 1, 10))
    (user, a, b), = security.problems(reg, "live")
    assert user == "night" and a <= first[2]["at"] <= b and security.problems(reg, "demo") == []
    again = security.workspace_prompts(reg, st)["flags"]
    assert [f["at"].day for f in sorted(again, key=lambda f: f["at"])] == [2, 3, 4, 5, 6, 7]
    db.init_db(str(tmp_path / "e.db"))
    todo, = [i["item"] for i in security.open_items(db.connect(str(tmp_path / "e.db")), reg, st)
             if "行为风险提示" in i["item"]]
    assert todo.startswith("4 条")                       # the sixth night, and the three open ones
    SC.reopen(reg, first[2], "查错了人，重新核实", "rev", st)                # the decision taken back
    assert len(security.workspace_prompts(reg, st)["flags"]) == 5


# ------------------------------------------------------------------ an engagement restored
def test_an_engagement_restored_after_a_look_at_it(reg):
    key = reg.create_engagement("Alpha", "boss")
    reg.create_engagement("Beta", "boss")

    def prompts():
        return [f["message"] for f in sorted(security.workspace_prompts(
            reg, reg.security_settings())["flags"], key=lambda f: f["at"])]
    reg.set_engagement_status(key, "Archived", "boss")
    reg.log("boss", "view", "项目概览", eng_key=key)
    before = prompts()
    assert len(before) == 1 and "归档，之后仍被访问 1 次" in before[0]
    reg.set_engagement_status(key, "Active", "boss")
    assert prompts() == before                              # up to V6.1: KeyError, and no page
    reg.log("boss", "view", "项目概览", eng_key=key)        # allowed again
    assert prompts() == before


def test_each_time_in_the_archive_is_a_prompt_of_its_own():
    def step(day, kind, **kw):
        return _ev(day, 9, kind, "boss", **kw)
    ev = [step(0, "archive", target="7"), step(1, "view", engagement=7),
          step(2, "archive", target="7"), step(3, "view", engagement=7),       # archived it is
          step(4, "unarchive", target="7"), step(5, "view", engagement=7),
          step(6, "archive", target="7"), step(7, "view", engagement=7)]
    a, b = _run(ev, "DS-05")
    assert (a["message"], a["events"]) == ("项目 7 已于 03-02 归档，之后仍被访问 2 次", 2)
    assert (b["message"], b["events"]) == ("项目 7 已于 03-08 归档，之后仍被访问 1 次", 1)
