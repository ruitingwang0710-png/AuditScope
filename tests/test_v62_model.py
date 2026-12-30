"""
V6.2: a user-day is scored by how rare it is among the person's own earlier days
(engines/user_days.py). Until V6.1 an Isolation Forest did it.
"""
import datetime as dt
import math
import random

import pytest

from engines import user_days as U

DAY = dt.datetime(2026, 3, 2, 10)                               # a Monday


def _log(counts: list[int], user: str = "li", kind: str = "export", start: int = 0) -> list[dict]:
    """One view a day, and so many events of the kind."""
    out = []
    for k, n in enumerate(counts):
        at = DAY + dt.timedelta(days=start + k)
        out += [{"at": at, "user": user, "kind": "view", "ref": len(out)}]
        out += [{"at": at + dt.timedelta(minutes=i + 1), "user": user, "kind": kind,
                 "ref": f"{user}{k}.{i}"} for i in range(n)]
    return out


def _of(r: dict, user: str, k: int) -> dict:
    day = (DAY + dt.timedelta(days=k)).date()
    return next(x for x in r["days"] if (x["user"], x["day"]) == (user, day))


def _score(events, **config) -> dict:
    return U.score(events, None, None, {"min_rows": 1, **config})


def test_what_a_day_scores():
    r = _score(_log([0, 2, 0, 1, 0, 0, 0, 2, 1, 0, 6]))             # the last: a Thursday
    assert r["early"] == 5 and len(r["days"]) == 6 and r["unjudged"] == []
    view = math.log(1)                                              # one a day, like every day
    assert _of(r, "li", 7)["raw"] == pytest.approx(view + math.log(8 / 2))          # 1 of 7
    assert _of(r, "li", 8)["raw"] == pytest.approx(view + math.log(9 / 4))          # 3 of 8
    assert _of(r, "li", 9)["raw"] == 0 and _of(r, "li", 9)["reasons"] == ""
    last = _of(r, "li", 10)
    assert last["raw"] == pytest.approx(math.log(11) + math.log(6 / 2)) and last["rank"] == 1
    assert last["reasons"] == "导出次数 6（以往 10 个活动日中最高 2）"
    assert last["reasons_en"] == "exports 6 (at most 2 on 10 earlier active days)"
    assert _of(r, "li", 7)["reasons"] == "导出次数 2（以往 7 个活动日中有 1 天达到）"
    assert _of(r, "li", 7)["reasons_en"] == "exports 2 (as many on 1 of 7 earlier active days)"


def test_the_first_time_and_far_above_the_highest():
    r = _score(_log([0] * 9 + [3]) + _log([1] * 9 + [2], "wu") + _log([1] * 9 + [20], "xu"))
    a, b, c = (_of(r, u, 9) for u in ("li", "wu", "xu"))
    assert a["raw"] == pytest.approx(math.log(10))                  # no highest one to compare with
    assert a["reasons"] == "导出次数 3（以往 9 个活动日都没有）"
    assert a["reasons_en"] == "exports 3 (none on 9 earlier active days)"
    assert c["raw"] - b["raw"] == pytest.approx(math.log(10))
    assert [x["user"] for x in r["days"][:3]] == ["xu", "wu", "li"]


def test_what_comes_later_changes_no_score():
    rng = random.Random(5)
    ev = _log([rng.randint(0, 3) for _ in range(40)]) + _log([rng.randint(0, 9)
                                                              for _ in range(30)], "wu")
    cut = DAY + dt.timedelta(days=20)
    whole, part = _score(ev), _score([e for e in ev if e["at"] < cut])
    was = {(x["user"], x["day"]): x["raw"] for x in part["days"]}
    now = {(x["user"], x["day"]): x["raw"] for x in whole["days"] if x["at"] < cut}
    assert was == now and len(was) == 30


def _workdays(counts: list[int], user: str) -> list[dict]:
    """As _log, from Monday to Friday only: the weekend is a count of its own."""
    return [{**e, "at": e["at"] + dt.timedelta(days=2 * ((e["at"] - DAY).days // 5))}
            for e in _log(counts, user)]


def test_the_days_suggested_are_few_in_a_week_and_few_in_all():
    ev = [e for i in range(30) for e in _workdays([0] * 8 + [i % 7 + 1], f"u{i}")]
    ev += _workdays([0] * 17 + [1], "li")                           # a week and a half later
    r = _score(ev, top_share=1.0, per_week=4)
    top = [x for x in r["days"] if x["top"]]
    assert sum(x["day"] == dt.date(2026, 3, 12) for x in top) == 4 and len(top) == 5
    assert {x["user"] for x in top if x["day"] != dt.date(2026, 3, 12)} == {"li"}
    assert all(x["reasons"] for x in top)                           # an ordinary day never is
    n = len(r["days"])
    assert sum(x["top"] for x in _score(ev, top_share=2 / n, per_week=99)["days"]) == 2
    assert sum(x["top"] for x in _score(_workdays([1] * 40, "li"), top_share=1.0)["days"]) == 0
    assert [x["rank"] for x in r["days"]] == list(range(1, n + 1))


def test_the_same_week_of_another_year_is_another_week():
    ev = _log([0] * 6 + [1]) + _log([0] * 6 + [1], "wu", start=371)      # week 10 of 2026 and 2027
    r = _score(ev, top_share=1.0, per_week=1)
    assert [(x["user"], x["day"].isocalendar()[1]) for x in r["days"] if x["top"]] == [
        ("li", 10), ("wu", 10)]


def test_too_little_history():
    r = _score(_log([0] * 8) + _log([5] * 5, "new"))
    assert r["unjudged"] == ["new"] and r["early"] == 10 and len(r["days"]) == 3
    assert U.score(_log([0] * 8))["enough"] is False


def test_a_million_events_are_scored_in_seconds():
    import time
    ev = [e for u in range(300) for e in _log([u % 4] * 200, f"u{u}")]
    t = time.process_time()
    r = U.score(ev)
    assert len(r["days"]) == 300 * 195 and time.process_time() - t < 20
