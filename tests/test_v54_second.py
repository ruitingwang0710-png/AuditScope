"""
V5.4: a second simulated group as a test paper for the agents. The model is scripted; how well
a real one does on it is measured by evals.py and kept in data/evals/baseline.json.
"""
import glob
import hashlib
import json
import os
import shutil

import pytest

import agents
import demo_cn
import demo_second as X
import evals
from engines import agent_score as S
from engines import cross_checks, journal_checks
from test_v50_agents import Scripted

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope="module")
def second(tmp_path_factory):
    path, eid = evals.master(str(tmp_path_factory.mktemp("v54")), "second")
    return path, eid, [r for r, _ in evals.records(path, eid)]


def _texts(rows):
    return [json.dumps(r, ensure_ascii=False) for r in rows]


# ----------------------------------------------------------------- the paper and its key
@pytest.mark.parametrize("case", S.SECOND, ids=lambda c: c.key)
def test_every_planted_mistake_can_be_found(second, case):
    rows = second[2]
    for alt in case.cite:
        hit = [r for r, t in zip(rows, _texts(rows)) if all(s in t for s in alt)]
        assert hit, f"no record holds {alt}"
        f = {"title": case.text, "detail": "", "evidence": hit[:1], "problems": []}
        assert S.finds(case, f)
    # said about another record, it does not count
    assert not S.finds(case, {"title": case.text, "detail": "", "problems": [],
                              "evidence": [{"ref": "INT:1", "内容": "资料接收"}]})


def test_the_checks_raise_what_was_planted_and_little_else(second):
    rows = second[2]
    covered = {r["ref"] for c in S.SECOND for r, t in zip(rows, _texts(rows))
               if any(all(s in t for s in alt) for alt in c.cite)}
    rest = [r for r in rows if r["ref"] not in covered]
    # the receipt that never came (a voucher by itself) and the account it leaves short
    assert [r["凭证"] for r in rest if r.get("严重程度") in ("高", "中")] == ["2026-12 记-23"]
    failed = [r for r in rest if r.get("结果") == "未通过"]
    assert len(failed) == 1 and "其中 2 笔为账面差错" in failed[0]["说明"]
    assert failed[0]["差额"] == -(X.NEVER_CAME + X.UNBOOKED[2])
    # ordinary: a file without a unit, and a payment that cleared in January
    assert len([r for r in rest if r.get("结果") == "警告"]) == 2


def test_the_key():
    keys = [c.key for c in S.SECOND]
    assert len(keys) == len(set(keys)) == 34 and not set(keys) & {c.key for c in S.MAIN}
    assert {c.area for c in S.SECOND} == set(agents.ROLES)
    assert sum(c.new for c in S.SECOND) == 6 and not any(c.new for c in S.MAIN)
    assert set(S.SERIOUS) <= {c.key for k in evals.GROUPS for c in S.KEYS[k]}
    assert S.mark("second", [])["total"] == 34 and len(S.mark("second", [])["serious"]) == 10


def test_the_agents_know_nothing_of_it():
    """Held out: no name of this group in what the agents are told, or in the checks."""
    files = [f for f in glob.glob(os.path.join(HERE, "*.py")) + glob.glob(
        os.path.join(HERE, "engines", "*.py"))
        if os.path.basename(f) not in ("demo_second.py", "agent_score.py")]
    names = [X.PARENT, X.FROZEN, X.TRADE, X.LOGI, *X.SHORT.values(), *X.CUSTOMERS, *X.SUPPLIERS,
             BY := X.BY_PERSON[1], X.OTHER_PAYEE[1], X.UNBOOKED[1], X.OUT_AND_BACK[2], "澜禾"]
    assert BY and len(files) > 40
    for f in files:
        text = open(f, encoding="utf-8").read()
        assert not [n for n in names if n in text], f
    first = open(os.path.join(HERE, "demo_cn.py"), encoding="utf-8").read()
    assert not [n for n in names if n[:4] in first]


def test_the_files_are_the_same_each_time(tmp_path):
    def sums(d):
        return {k: hashlib.sha256(open(p, "rb").read()).hexdigest()
                for k, p in X.build_files(str(tmp_path / d)).items()}
    assert sums("a") == sums("b")


def test_the_books_balance_but_for_what_was_planted():
    for L in (X.parent_ledger(), X.trade_ledger(), X.logi_ledger(), X.frozen_ledger()):
        rows = [r for r in L.rows() if len(r["code"]) == 4 and not r["aux"]]
        for k in ("open", "close"):
            assert abs(sum(r[k] for r in rows)) < 0.01
        assert abs(sum(r["dr"] - r["cr"] for r in rows)) < 0.01
    # the planted slip is in the file, not in the ledger
    a, b = X._trade_rows(), X.trade_ledger().rows()
    assert [(x["code"], y["cr"] - x["cr"]) for x, y in zip(a, b) if x != y] == [
        ("2221", X.MOVEMENT_DIFF)]
    year, _ = X.journal()
    wrong = [x["tag"] for x in X.exported(year)
             if sum(ln[1] for ln in x["lines"]) != sum(ln[2] for ln in x["lines"])]
    assert wrong == ["transposed"] and len(X.exported(year)) == len(year) - 1


# ----------------------------------------------------------------- two mistakes it showed in the rules
def _tb(code, name, net, **aux):
    return [{"account_code": code, "account_name": name, "auxiliary": None, "closing_net": net},
            *({"account_code": code, "account_name": name, "auxiliary": k, "closing_net": v}
              for k, v in aux.items())]


def test_a_schedule_of_payables_is_compared_on_the_credit_side():
    tb = _tb("2202", "应付账款", -300.0, 甲公司=-200.0, 乙公司=-150.0, 丙公司=50.0)
    rows = [{"name": "甲公司", "amount": 200.0}, {"name": "乙公司", "amount": 150.0},
            {"name": "丙公司", "amount": -50.0}]
    assert [r["status"] for r in cross_checks.schedule_vs_tb(rows, tb, "2202")] == ["Passed"]
    rows[1]["amount"] = 170.0
    total, one = cross_checks.schedule_vs_tb(rows, tb, "2202")
    assert (total["difference"], one["difference"]) == (20.0, 20.0)
    assert (total["expected"], one["expected"]) == (300.0, 150.0)
    # receivables stay as they were, and a receivable in credit is still a difference
    tb = _tb("1122", "应收账款", -100.0)
    assert cross_checks.schedule_vs_tb([{"name": "甲", "amount": 100.0}], tb, "1122")[0][
        "difference"] == 200.0
    assert cross_checks.credit_side("1602", "累计折旧") and not cross_checks.credit_side(
        "1601", "固定资产")


@pytest.mark.parametrize("text, hit", [("预付设备款 无锡寒锐制冷设备有限公司", False), ("无", True),
                                       ("调整暂估", True), ("", True)])
def test_a_place_name_is_not_an_odd_description(text, hit):
    line = {"voucher_key": "2026-06 记-1", "voucher_date": "2026-06-10", "account_code": "1123",
            "account_name": "预付账款", "description": text, "preparer": "a", "reviewer": "b",
            "source_row": 1, "credit": 0.0, "debit": 0.0}
    lines = [line | {"debit": 212_345.0}, line | {"account_code": "1002", "credit": 212_345.0},
             line | {"voucher_key": "x", "description": "付款"}]
    got = journal_checks.je_flags(lines, "2026-12-31")["flags"]
    assert ("JE-05" in {f["rule"] for f in got}) == hit


# ----------------------------------------------------------------- running it
def test_an_evaluation_on_both_groups(agents_master, second, monkeypatch, tmp_path):
    built = []

    def give(folder, group="main"):
        built.append(group)
        p = os.path.join(folder, f"{group}.db")
        src = second if group == "second" else agents_master
        shutil.copyfile(src[0], p)
        return p, src[1]
    monkeypatch.setattr(evals, "master", give)
    monkeypatch.setattr(evals, "ACTIVE", None)
    says = {"title": "期末收入期后冲回", "kind": "可能的错报", "severity": "高", "next_step": "查合同",
            "detail": "冷冻公司 2026-12 记-29 收入 1,960,000.00 在期后冲回，关注截止。",
            "entity": X.FROZEN, "refs": ["JE:1"]}

    def make(name, seed=0, temperature=0.0):
        return Scripted(findings={"journal": [says]})
    store = str(tmp_path / "e.db")
    e = evals.start("scripted", ["second", "main"], 2, store=store, wait=True, make_model=make)
    assert (e.status, e.error) == (evals.DONE, None)
    assert built == ["main", "second"]                              # each group made once
    ms = evals.marks(evals.load(store)[0])
    assert [m["found"] for m in ms["second"]] == [["2J1"], ["2J1"]]
    assert ms["second"][0]["kept"] == ["2J1"] and not any(m["found"] for m in ms["main"])
    rec = evals.load(store)[0]
    got = {r["case"].key: r["b"] for r in evals.compare(rec, rec, "second")}
    assert len(got) == 34 and got["2J1"] == 1 and got["2J2"] == 0
    assert evals.compare(rec, {**rec, "results": {}}, "second") == []


def test_the_demo_group_is_not_touched():
    """The writers now serve both groups; without arguments they write the first."""
    assert demo_cn._wp_sheets.__defaults__[0] == demo_cn.PARENT
    assert demo_cn._einvoice_xml.__defaults__[0] == (demo_cn.SALES_USCC, demo_cn.SALES)


def test_the_page_describes_every_paper():
    import pages_evals as P
    assert list(P.ABOUT) == list(P.MINUTES) == list(evals.PAPERS) == list(evals.MAKE) + [
        "review", "read"]
    assert set(P.PLANTED) == {p for p in S.KEYS if len(S.KEYS[p]) > 30}
