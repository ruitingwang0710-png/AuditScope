"""
V6.2: how prompts are marked against known answers (engines/detection.py).
"""
import datetime as dt

import pytest

from engines import detection as D


def _at(day: int, hour: int = 10) -> dt.datetime:
    return dt.datetime(2026, 3, day, hour)


def _flag(rule: str, user: str, day: int, *refs, until: int | None = None) -> dict:
    return {"rule": rule, "user": user, "at": _at(day), "until": _at(until or day), "refs": [*refs]}


CASES = [{"user": "ann", "scenario": "1", "refs": {"a1", "a2"}, "first": _at(3)},
         {"user": "ben", "scenario": "2", "refs": {"b1", "b2", "b3"}, "first": _at(4)},
         {"user": "cid", "scenario": "2", "refs": {"c1"}, "first": _at(5)}]


def test_people_are_dealt_out_by_a_hash_of_their_names():
    groups = {**{f"x{i}": "1" for i in range(30)}, **{f"y{i}": "3" for i in range(5)},
              **{f"z{i}": "" for i in range(930)}}
    got = D.halves(groups)
    for g, n in (("1", 15), ("3", 2), ("", 465)):
        assert sum(got[u] == D.HELD for u in groups if groups[u] == g) == n
    assert got == D.halves(dict(reversed(groups.items())))                 # whatever the order
    assert got != {u: (D.OPEN, D.HELD)[i % 2] for i, u in enumerate(groups)}
    more = D.halves({**groups, "x_new": "3"})                 # one group leaves the others alone
    assert all(more[u] == got[u] for u in groups if groups[u] != "3")


@pytest.mark.parametrize("k, n, low, high", [
    (8, 10, 0.490, 0.943), (0, 35, 0.0, 0.099), (33, 35, 0.814, 0.984), (35, 35, 0.901, 1.0)])
def test_the_interval_of_a_share(k, n, low, high):
    got = D.interval(k, n)
    assert got == pytest.approx((low, high), abs=0.001)
    assert D.interval(0, 0) is None


def test_a_prompt_is_right_when_it_rests_on_what_was_done():
    flags = [_flag("DS-02", "ann", 3, "a1", "x"),          # right, on the day itself
             _flag("DS-02", "ann", 9, "a2"),               # right again: the first one counts
             _flag("DS-03", "ann", 1, "x"),                # the right person for something else
             _flag("DS-03", "ben", 6, "b2", until=7),      # stands there on the 7th
             _flag("DS-02", "dora", 4, "b1")]              # somebody else's event
    r = D.score(flags, CASES, people=100, days=14)
    assert (r["prompts"], r["right"], r["around"], r["cases"], r["found"]) == (5, 3, 1, 3, 2)
    assert r["precision"] == 0.6 and r["per_week"] == 5 / 2 * 10
    assert r["scenarios"] == {"1": {"cases": 1, "found": 1}, "2": {"cases": 2, "found": 1}}
    assert r["rules"] == {"DS-02": {"prompts": 3, "right": 2, "found": 1},
                          "DS-03": {"prompts": 2, "right": 1, "found": 1}}
    assert r["who"] == ["ann", "ben"] and r["delay"] == 1.5          # 0 and 3 days
    late = D.score(flags + [_flag("DS-10", "cid", 20, "c1")], CASES, people=100, days=14)
    assert late["delay"] == 3                                        # the median: 0, 3 and 15


def test_wrong_prompts_around_a_case_are_counted_by_themselves():
    def about(user, *day):
        return {**_flag("DS-02", user, 1, "x"), "until": dt.datetime(2026, *day)}
    first = {**CASES[0], "first": dt.datetime(2026, 3, 31, 9)}
    for day, n in (((2, 28), 0), ((3, 1), 1), ((3, 30), 1), ((5, 5), 1)):
        assert D.score([about("ann", *day)], [first], 10, 7)["around"] == n
    assert D.score([about("dora", 3, 30)], [first], 10, 7)["around"] == 0


def test_the_missed_about_whom_there_was_a_prompt_near_by():
    first = {**CASES[0], "first": dt.datetime(2026, 3, 31, 9)}
    right = {**_flag("DS-02", "ann", 1, "a1"), "until": dt.datetime(2026, 3, 31, 9)}
    for day, n in (((2, 28), 0), ((3, 1), 1), ((3, 31), 1), ((4, 30), 1), ((5, 1), 0)):
        near = {**_flag("DS-02", "ann", 1, "x"), "until": dt.datetime(2026, *day)}
        assert D.score([near], [first], 10, 7)["near"] == n
        assert D.score([near, right], [first], 10, 7)["near"] == 0           # found is found


def test_nothing_prompted_and_nothing_to_find():
    r = D.score([], CASES, 100, 14)
    assert (r["precision"], r["per_week"], r["found"], r["delay"]) == (None, 0, 0, None)
    r = D.score([_flag("DS-02", "ann", 3, "a1")], [], 100, 14)
    assert (r["precision"], r["cases"], r["scenarios"]) == (0, 0, {})


def test_a_reviewer_who_looks_at_so_many_a_week():
    def day(user, d, *refs):
        return {"user": user, "day": dt.date(2026, 3, d), "refs": [*refs]}
    ranked = [day("zoe", 3), day("ann", 3, "a1"), day("ben", 10, "b1"), day("ben", 11, "b2"),
              day("cid", 5, "c1")]                         # the highest score first
    got = D.budget(ranked, CASES, [1, 2, 9])
    assert got == {                                       # zoe hides ann in the first week
        1: {"looked": 2, "right": 1, "found": 1, "who": ["ben"]},
        2: {"looked": 4, "right": 3, "found": 2, "who": ["ann", "ben"]},
        9: {"looked": 5, "right": 4, "found": 3, "who": ["ann", "ben", "cid"]}}
    later = {**day("ben", 9, "b1"), "day": dt.date(2027, 3, 9)}      # the tenth week of both years
    assert D.budget([day("ann", 3, "a1"), later], CASES, [1])[1]["who"] == ["ann", "ben"]


def test_the_mark_of_the_rules_changes_with_either_file(tmp_path, monkeypatch):
    names = ("behaviour.py", "user_days.py")
    for name in names:
        (tmp_path / name).write_text(f"# {name}\n", encoding="utf-8")
    monkeypatch.setattr(D, "__file__", str(tmp_path / "detection.py"))
    seen = {D.code()}
    for name in names:
        (tmp_path / name).write_bytes(f"# {name}\r\n".encode())      # as git writes it on Windows
        assert {D.code()} == seen
    for i, name in enumerate(names):
        (tmp_path / name).write_text("# another one\n", encoding="utf-8")
        seen.add(D.code())
        assert len(seen) == i + 2
