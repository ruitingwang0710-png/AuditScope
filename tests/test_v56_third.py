"""
V5.6: a third simulated group, the unseen test paper. Nothing in the agents may be changed
because of what they miss on it, so these tests look only at the paper itself.
"""
import glob
import hashlib
import json
import os

import pytest

import agents
import demo_second
import demo_third as X
import evals
from engines import agent_score as S

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope="module")
def third(tmp_path_factory):
    path, eid = evals.master(str(tmp_path_factory.mktemp("v56")), "third")
    return [r for r, _ in evals.records(path, eid)]


def _text(r):
    return json.dumps(r, ensure_ascii=False)


@pytest.mark.parametrize("case", S.THIRD, ids=lambda c: c.key)
def test_every_planted_mistake_can_be_found(third, case):
    for alt in case.cite:
        hit = [r for r in third if all(s in _text(r) for s in alt)]
        assert hit, f"no record holds {alt}"
        f = {"title": case.text, "detail": "", "evidence": hit[:1], "problems": []}
        assert S.finds(case, f)
    assert not S.finds(case, {"title": case.text, "detail": "", "problems": [],
                              "evidence": [{"ref": "INT:1", "内容": "资料接收"}]})


def test_the_checks_raise_what_was_planted_and_little_else(third):
    covered = {r["ref"] for c in S.THIRD for r in third
               if any(all(s in _text(r) for s in alt) for alt in c.cite)}
    rest = [r for r in third if r["ref"] not in covered]
    assert not [r for r in rest if r.get("严重程度") in ("高", "中")]
    failed = [r for r in rest if r.get("结果") == "未通过"]
    # the two accounts that the planted bank lines and the missing December leave off
    assert len(failed) == 2 and all("X-12" in r["检查"] for r in failed)
    assert failed[1]["差额"] == -(X.UNBOOKED[2] + X.SWAPPED[0] - X.SWAPPED[1]) + X.IN_TRANSIT
    # ordinary: no unit, a payment that cleared in January; and the two of the missing December
    warn = [r["说明"] for r in rest if r.get("结果") == "警告"]
    assert len(warn) == 4 and sum("流水只到 2026-11-30" in w for w in warn) == 2, warn


def test_the_key():
    keys = [c.key for c in S.THIRD]
    others = {c.key for c in S.MAIN + S.SECOND}
    assert len(keys) == len(set(keys)) == 35 and not set(keys) & others
    assert {c.area for c in S.THIRD} == set(agents.ROLES)
    assert sum(c.new for c in S.THIRD) == 11
    assert len(S.mark("third", [])["serious"]) == 10


def test_the_agents_know_nothing_of_it():
    """No name of this group in what the agents are told, in the checks or in the other groups."""
    files = [f for f in glob.glob(os.path.join(HERE, "*.py")) + glob.glob(
        os.path.join(HERE, "engines", "*.py"))
        if os.path.basename(f) not in ("demo_third.py", "agent_score.py")]
    names = [X.PARENT, X.SOFT, X.DEVICE, X.OPS, X.NEWCO, *X.CUSTOMERS, *X.SUPPLIERS, X.STAFFING,
             X.OUTSOURCED, X.TO_PERSON[1], X.IN_AND_OUT[1], X.IN_AND_OUT[3], "屿川"]
    assert len(files) > 40
    for f in files:
        text = open(f, encoding="utf-8").read()
        assert not [n for n in names if n in text or n[:4] in text and n[:2] not in
                    ("合肥", "杭州", "上海", "南京", "武汉", "郑州", "芜湖", "安庆")], f


def test_the_files_are_the_same_each_time(tmp_path):
    def sums(d):
        return {k: hashlib.sha256(open(p, "rb").read()).hexdigest()
                for k, p in X.build_files(str(tmp_path / d)).items()}
    assert sums("a") == sums("b")


def test_the_books_balance_but_for_what_was_planted():
    for L in (X.parent_ledger(), X.soft_ledger(), X.device_ledger(), X.ops_ledger(),
              X.device_prior()):
        rows = [r for r in L.rows() if len(r["code"]) == 4 and not r["aux"]]
        for k in ("open", "close"):
            assert abs(sum(r[k] for r in rows)) < 0.01
        assert abs(sum(r["dr"] - r["cr"] for r in rows)) < 0.01
    a, b = X._ops_rows(), X.ops_ledger().rows()
    assert [(x["code"], x["open"] - y["open"]) for x, y in zip(a, b) if x != y] == [
        ("2202", X.OPENING_SLIP)]
    year, after = X.journal()
    for x in year + after:
        assert sum(ln[1] for ln in x["lines"]) == sum(ln[2] for ln in x["lines"])
    assert [x["date"] for x in year if not x["date"].startswith("2026")] == ["2027-01-04"]


def test_a_voucher_is_numbered_in_its_period_not_its_date():
    vs = demo_second._number([{"date": "2027-01-04", "period": "2026-12"}, {"date": "2027-01-04"},
                              {"date": "2026-12-30"}, {"date": "2026-11-02"}])
    assert [(x["date"], x["no"]) for x in vs] == [
        ("2026-11-02", 1), ("2026-12-30", 1), ("2027-01-04", 2), ("2027-01-04", 1)]


def test_the_page_names_the_groups_a_new_kind_is_compared_with():
    from streamlit.testing.v1 import AppTest

    def page():
        import evals
        import pages_evals as P
        rec = evals.load("/nonexistent.db")[0]
        P._numbers(rec, evals.marks(rec))
    at = AppTest.from_function(page).run()
    assert not at.exception
    text = " ".join(str(x.value) for x in [*at.markdown, *at.caption])
    assert text.count("第一家没有的错法找到") == text.count("前两家都没有的错法找到") == 1
