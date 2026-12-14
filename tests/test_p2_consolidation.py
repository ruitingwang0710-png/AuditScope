"""
V4.2 (P2) readers and checks on small hand-made grids: the client's
consolidation workpaper, entries and intercompany detail, and X-07 to X-10.
"""
import pytest

import consol
from engines import consolidation as cons
from ingest import consolidation as rd
from ingest.reader import Sheet

M = consol.meta()
PARENT, SUB = "示例集团有限公司", "子公司甲有限公司"
NAMES = {"示例集团有限公司": PARENT, "示例集团": PARENT, "子公司甲有限公司": SUB, "子公司甲": SUB}

WP = [
    ["合并资产负债表工作底稿"],
    ["编制单位：示例集团有限公司", None, None, None, None, None, None, None, "单位：万元"],
    ["项目", "母公司", "子公司甲（折算后）", "汇总数", "合并调整", None, "合并抵销", None, "合并数"],
    [None, None, None, None, "借方", "贷方", "借方", "贷方", None],
    ["流动资产："],
    ["货币资金", 100, 50, 150, 2, None, None, None, 152],
    ["应收账款", 30, None, 30, None, 2, None, 10, 18],
    ["资产总计", 130, 50, 180, None, None, None, None, 170],
    [],
    ["编制人：示例", None, None, "复核人：示例"],
]


def _wp(rows=WP):
    p = rd.read_workpaper(Sheet("底稿", rows), NAMES, PARENT)
    return p, cons.resolve_rows(rd.workpaper_rows(p, p["columns"]), M)


def _row(label, ents, agg=None, consd=None, adj=(0.0, 0.0), elim=(0.0, 0.0)):
    return {"label": label, "entities": ents, "aggregate": agg, "consolidated": consd,
            "adj_dr": adj[0], "adj_cr": adj[1], "elim_dr": elim[0], "elim_cr": elim[1],
            "source_row": 1}


# ------------------------------------------------------------------ readers
def test_workpaper_two_row_header_companies_and_unit():
    p, rows = _wp()
    assert p["found"] and p["header_row"] == 3 and p["unit"] == "万元"
    roles = {x["label"]: (x["role"], x["entity"]) for x in p["columns"]}
    assert roles["母公司"] == ("entity", PARENT)                   # 母公司 -> the parent
    assert roles["子公司甲(折算后)"] == ("entity", SUB)             # suffix ignored (NFKC)
    assert roles["汇总数"][0] == "aggregate" and roles["合并数"][0] == "consolidated"
    assert roles["合并调整|借方"][0] == "adj_dr" and roles["合并调整|贷方"][0] == "adj_cr"
    assert roles["合并抵销|借方"][0] == "elim_dr" and roles["合并抵销|贷方"][0] == "elim_cr"
    cash = next(r for r in rows if r["label"] == "货币资金")
    assert cash["entities"] == {PARENT: 1_000_000.0, SUB: 500_000.0}     # 万元 -> 元
    assert cash["consolidated"] == 1_520_000.0 and cash["adj_dr"] == 20_000.0
    total = next(r for r in rows if r["label"] == "资产总计")
    assert total["is_total"] and total["line"] is None
    assert not any(r["label"].startswith("编制人") for r in rows)


def test_entries_carry_number_type_and_companies_down():
    rows = [["合并调整及抵销分录"],
            ["分录编号", "分录类型", "摘要", "报表项目", "借方金额", "贷方金额", "涉及公司"],
            ["DX-1", "合并抵销", "内部往来抵销", "应付账款", 100, None, "示例集团、子公司甲"],
            [None, None, None, "应收账款", None, 100, None],
            ["TZ-1", "合并调整", "在途款", "货币资金", 20, None, "示例集团、子公司甲"],
            [None, None, None, "应收账款", None, 20, None],
            ["合计", None, None, None, 120, 120]]
    p = rd.read_entries(Sheet("分录", rows))
    got = rd.entry_rows(p, p["fields"])
    assert [(r["entry_no"], r["entry_type"], r["label"]) for r in got] == [
        ("DX-1", "合并抵销", "应付账款"), ("DX-1", "合并抵销", "应收账款"),
        ("TZ-1", "合并调整", "货币资金"), ("TZ-1", "合并调整", "应收账款")]
    assert got[1]["entities"] == "示例集团、子公司甲" and got[1]["source_row"] == 4
    assert got[1]["credit"] == 100.0 and got[1]["debit"] == 0.0


@pytest.mark.parametrize("etype, desc, kind, cat", [
    ("合并调整", "在途款", cons.ADJ, "其他"),
    ("合并抵销", "内部往来抵销", cons.ELIM, "往来抵销"),
    ("合并抵销", "长期股权投资与子公司所有者权益抵销", cons.ELIM, "权益抵销"),
    ("合并抵销", "确认少数股东权益", cons.ELIM, "少数股东"),
    ("合并抵销", "内部交易抵销：内部销售", cons.ELIM, "交易抵销"),
    ("", "合并调整：统一会计政策", cons.ADJ, "其他")])
def test_entry_kind_follows_the_clients_type(etype, desc, kind, cat):
    assert cons.classify_entry(etype, desc, []) == (kind, cat)


def test_intercompany_detail_kind_is_recognised():
    tx = rd.read_ic(Sheet("交易", [
        ["销售方", "购买方", "交易内容", "交易金额（不含税）", "销售方成本", "期末购买方结存（未对外销售）"],
        ["示例集团", "子公司甲", "设备", "1,000", "750", "400"]]))
    assert tx["kind"] == "transaction"
    r = rd.ic_rows(tx, tx["fields"], "transaction")[0]
    assert (r["company"], r["counterparty"], r["amount"], r["cost"], r["unsold"]) == (
        "示例集团", "子公司甲", 1000.0, 750.0, 400.0)
    bal = rd.read_ic(Sheet("往来", [["本公司", "往来单位", "报表项目", "期末余额"],
                                   ["示例集团", "子公司甲", "应收账款", 50]]))
    assert bal["kind"] == "balance"
    assert rd.ic_rows(bal, bal["fields"], "balance")[0]["line"] == "应收账款"


# ------------------------------------------------------------------ X-07 to X-09
def test_income_statement_entries_move_retained_earnings():
    eff = cons.entry_effects([
        {"line": "营业收入", "debit": 100, "credit": 0, "kind": cons.ELIM},
        {"line": "营业成本", "debit": 0, "credit": 80, "kind": cons.ELIM},
        {"line": "存货", "debit": 0, "credit": 5, "kind": cons.ADJ}], M, cons.ELIM)
    assert eff == {"营业收入": 100.0, "营业成本": -80.0, "未分配利润": 20.0}


def test_x07_names_an_older_trial_balance_that_agrees():
    rows = cons.resolve_rows([_row("货币资金", {PARENT: 100.0, SUB: 10.0})], M)
    system = {PARENT: {"nets": {"货币资金": 120.0}, "label": "本期科目余额表 v2"}}
    res = cons.check_entity_columns(rows, M, system,
                                    {PARENT: [("本期科目余额表 v1", {"货币资金": 100.0})]})
    bad = [r for r in res if r["status"] == "Failed"]
    assert len(bad) == 1 and bad[0]["difference"] == -20.0
    assert "“本期科目余额表 v1”一致" in bad[0]["cause"]
    assert any(r["status"] == "Insufficient Data" and r["account_code"] == SUB for r in res)
    ok = cons.check_entity_columns(rows, M, {**system, PARENT: {
        "nets": {"货币资金": 100.0}, "label": "v2"}, SUB: {"nets": {"货币资金": 10.0},
                                                         "label": "v1"}})
    assert {r["status"] for r in ok} == {"Passed"}


def test_x08_arithmetic_and_the_unbalanced_company():
    rows = cons.resolve_rows([
        _row("货币资金", {PARENT: 100.0, SUB: 50.0}, 150.0, 150.0),
        _row("应收账款", {PARENT: 10.0}, 12.0, 12.0),                 # sum of companies != 汇总数
        _row("存货", {SUB: 30.0}, 30.0, 30.0, elim=(0.0, 10.0)),      # 30 - 10 != 30
        _row("实收资本（或股本）", {PARENT: 110.0, SUB: 75.0}, 185.0, 185.0)], M)
    res = cons.check_workpaper(rows, M)
    methods = {(r["method"], r["account_code"]) for r in res if r["status"] == "Failed"}
    assert ("各公司列之和 = 汇总数", "应收账款") in methods
    assert ("汇总数 ± 调整 ± 抵销 = 合并数", "存货") in methods
    bs = next(r for r in res if r["account_code"] == "资产负债表")
    assert bs["status"] == "Failed" and SUB in bs["cause"] and PARENT not in bs["cause"]


def test_x09_entries_balance_and_agree_to_the_workpaper():
    en = [{"entry_no": "DX-1", "line": "应付账款", "label": "应付账款", "debit": 100.0,
           "credit": 0.0, "kind": cons.ELIM},
          {"entry_no": "DX-1", "line": "应收账款", "label": "应收账款", "debit": 0.0,
           "credit": 90.0, "kind": cons.ELIM}]
    rows = cons.resolve_rows([_row("应付账款", {PARENT: 100.0}, elim=(100.0, 0.0)),
                              _row("应收账款", {SUB: 100.0}, elim=(0.0, 100.0))], M)
    res = cons.check_entries(en, rows, M)
    assert any(r["account_code"] == "DX-1" and r["difference"] == 10.0 for r in res)
    assert any(r["field"] == "应收账款" and r["status"] == "Failed" for r in res)
    assert cons.check_entries([], rows, M)[0]["status"] == "Insufficient Data"


# ------------------------------------------------------------------ X-10
def _x10(entries, sales=None):
    return cons.expected_eliminations(
        parent=PARENT, subsidiaries=[{"entity_name": SUB, "ownership": 60.0}],
        investments={SUB: 600.0},
        sub_nets={SUB: {"实收资本（或股本）": -1000.0, "未分配利润": -200.0, "营业收入": -300.0,
                        "营业成本": 100.0}},
        ic_pairs=[{"company_a": PARENT, "a_records": 50.0, "company_b": SUB,
                   "b_records": -30.0, "a_lines": ["应收账款"], "b_lines": ["应付账款"]}],
        ic_sales=sales if sales is not None else [
            {"seller": PARENT, "buyer": SUB, "amount": 100.0, "cost": 75.0, "unsold": 40.0}],
        entries=entries, aliases={PARENT: {"示例集团"}, SUB: {"子公司甲"}}, meta=M)


def _e(line, dr=0.0, cr=0.0, who="示例集团、子公司甲"):
    return {"entry_no": "x", "line": line, "debit": dr, "credit": cr, "entities": who,
            "description": ""}


def test_x10_reference_amounts_against_the_clients_entries():
    en = [_e("实收资本（或股本）", dr=1000), _e("长期股权投资", cr=600), _e("少数股东权益", cr=400),
          _e("货币资金", dr=20), _e("应收账款", cr=20),             # in transit, adjusted first
          _e("应付账款", dr=30), _e("应收账款", cr=30),
          _e("营业收入", dr=100), _e("营业成本", cr=100)]
    out = _x10(en)
    rows = {r["item"]: r for r in out["rows"]}
    assert rows[f"{SUB} 长期股权投资抵销"]["status"] == "Passed"
    nci = rows[f"{SUB} 少数股东权益"]                    # 40% x equity 1,200
    assert (nci["expected"], nci["client"], nci["status"]) == (480.0, 400.0, "Failed")
    nci_pl = rows[f"{SUB} 少数股东损益"]                 # 40% x profit 200, none booked
    assert (nci_pl["expected"], nci_pl["client"]) == (80.0, 0.0)
    assert "未确认少数股东损益" in nci_pl["cause"]
    assert rows[f"{PARENT} 对 {SUB} 的内部往来"]["status"] == "Passed"       # 20 + 30
    assert rows[f"{SUB} 对 {PARENT} 的内部往来"]["status"] == "Passed"
    assert rows[f"{PARENT} 向 {SUB} 的内部销售"]["status"] == "Passed"
    up = rows[f"{PARENT} 售予 {SUB} 期末未实现利润"]        # 40 x 25% margin
    assert (up["expected"], up["client"], up["status"]) == (10.0, 0.0, "Failed")
    assert {r["status"] for r in out["results"]} == {"Failed"}


def test_x10_says_what_it_cannot_check():
    out = _x10([_e("长期股权投资", cr=600)],
               sales=[{"seller": SUB, "buyer": PARENT, "amount": 50.0, "cost": None,
                       "unsold": 10.0}])
    up = next(r for r in out["rows"] if "未实现利润" in r["item"])
    assert up["status"] == "Insufficient Data" and "缺少销售方成本" in up["cause"]
    none = _x10([])
    assert none["results"][0]["status"] == "Insufficient Data"
    no_sales = _x10([_e("长期股权投资", cr=600)], sales=[])
    assert any("未导入集团内部交易明细" in r["cause"] for r in no_sales["results"])


# ------------------------------------------------------------------ six layers
def test_layers_without_entries_are_the_pre_elimination_sum():
    raw = {PARENT: {"货币资金": 100.0, "实收资本（或股本）": -100.0}}
    adj = {PARENT: {"货币资金": 90.0, "应付账款": 10.0, "实收资本（或股本）": -100.0}}
    lay = cons.layers(raw, adj, [], M, {"货币资金": 95.0})
    rows = {r["line"]: r for r in lay["rows"]}
    assert rows["货币资金"]["audit_adj"] == -10.0
    assert rows["货币资金"]["consolidated"] == rows["货币资金"]["pre_elim"] == 90.0
    assert rows["货币资金"]["difference"] == 5.0
    # a line the client's workpaper leaves out counts as zero there
    assert rows["实收资本（或股本）"]["client"] == 0.0
    assert rows["实收资本（或股本）"]["difference"] == -100.0
    assert lay["totals"]["consolidated"]["资产负债差额"] == 0.0
    assert cons.to_amount("实收资本（或股本）", 0.0, M) == 0.0
    assert str(cons.to_amount("实收资本（或股本）", 0.0, M)) == "0.0"          # not -0.0
