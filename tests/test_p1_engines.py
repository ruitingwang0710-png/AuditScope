"""
V4 P1 engines on small hand-made inputs: CAS 19 translation, voucher checks
and journal-entry rules, CSA 1401 scope decisions, misstatement evaluation
(CSA 1251) and the adjusted trial balance, CSA 1141 presumptions, analytics
and sampling labels (CSA 1314).
"""
import pytest

from engines import analytics, fx, group_scoping as gs, journal_checks as jc
from engines import misstatements as ms
from engines import risk, sampling
from engines.fs_mapping import totals


# ------------------------------------------------------------------ CAS 19
def _st():
    rows = [("BS", "流动资产", "货币资金", "Asset", 1000.0),
            ("BS", "流动负债", "应付账款", "Liability", -300.0),
            ("BS", "所有者权益", "实收资本", "Equity", -500.0),
            ("BS", "所有者权益", "未分配利润", "Equity", -200.0),
            ("IS", "营业收入", "营业收入", "Revenue", -400.0),
            ("IS", "营业成本及费用", "营业成本", "Expense", 320.0)]
    lines = [{"statement": s, "section": sec, "line": ln, "category": cat, "net": net,
              "amount": abs(net), "opening_amount": 0.0, "order": i}
             for i, (s, sec, ln, cat, net) in enumerate(rows)]
    return {"lines": lines, "totals": totals(lines), "reclass": [], "notes": []}


def test_translation_rates_and_oci_difference():
    out = fx.translate(_st(), closing=2.0, average=1.5, historical=1.0,
                       opening_rate=1.8, opening_re_cny=130.0)
    by = {ln["line"]: ln for ln in out["lines"]}
    assert by["货币资金"]["amount"] == 2000 and by["应付账款"]["amount"] == 600
    assert by["实收资本"]["amount"] == 500                       # historical rate
    assert by["营业收入"]["amount"] == 600                       # average rate
    # 未分配利润 = opening RMB 130 + net profit 80 x 1.5
    assert by["未分配利润"]["amount"] == pytest.approx(250)
    assert out["fx"]["translation_difference"] == pytest.approx(2000 - 600 - 500 - 250)
    t = out["totals"]
    assert t["资产总计"] == pytest.approx(t["负债和所有者权益总计"])


def test_translation_without_opening_re_is_flagged():
    out = fx.translate(_st(), closing=2.0, average=1.5, historical=1.0)
    assert any("期初未分配利润" in f for f in out["flags"])
    assert any("上年末汇率" in f for f in out["flags"])
    with pytest.raises(ValueError):
        fx.translate(_st(), closing=0, average=1.5, historical=1.0)


# ------------------------------------------------------------------ journal checks
def _ln(vk, date, code, d=0.0, c=0.0, row=1, **kw):
    return {"voucher_key": vk, "voucher_date": date, "account_code": code, "debit": d,
            "credit": c, "source_row": row, "line_no": 1, **kw}


def test_voucher_balance_and_duplicates_are_voucher_level():
    lines = [_ln("2026-03 记-1", "2026-03-02", "1122", 500, row=1),
             _ln("2026-03 记-1", "2026-03-02", "6001", c=400, row=2),     # unbalanced
             _ln("2026-03 记-2", "2026-03-02", "1122", 100, row=3),
             _ln("2026-03 记-2", "2026-03-02", "6001", c=100, row=4)]
    res = jc.voucher_checks(lines)
    j01 = [r for r in res if r["check_id"] == "J-01" and r["status"] == "Failed"]
    assert [r["account_code"] for r in j01] == ["2026-03 记-1"]


def test_je_rules_one_flag_per_voucher_and_missing_fields_not_run():
    base = dict(description="销售", counterparty="甲公司", preparer="张三", reviewer="张三",
                fs_line="营业收入")
    lines = [_ln("2026-12 记-9", "2026-12-27", "1122", 200_000, row=10,
                 **{**base, "fs_line": "应收账款"}),
             _ln("2026-12 记-9", "2026-12-27", "6001", c=200_000, row=11, **base)]
    out = jc.je_flags(lines, "2026-12-31", {"threshold": 100_000})
    rules = sorted(f["rule"] for f in out["flags"])
    assert rules.count("JE-01") == 1 and "JE-03" in rules and "JE-07" in rules
    assert "JE-12" in out["not_run"] and "attachments" in out["not_run"]["JE-12"]
    assert all(f["voucher_key"] == "2026-12 记-9" for f in out["flags"])


def test_reversal_after_period_end_and_unusual_revenue_counterpart():
    lines = [_ln("2026-12 记-5", "2026-12-30", "2202", 300_000, row=1, fs_line="应付账款"),
             _ln("2026-12 记-5", "2026-12-30", "6001", c=300_000, row=2, fs_line="营业收入")]
    later = [_ln("2027-01 记-2", "2027-01-05", "2202", c=300_000, row=1, fs_line="应付账款"),
             _ln("2027-01 记-2", "2027-01-05", "6001", 300_000, row=2, fs_line="营业收入")]
    out = jc.je_flags(lines, "2026-12-31", {"threshold": 100_000}, subsequent=later)
    rules = {f["rule"] for f in out["flags"]}
    assert {"JE-02", "JE-08"} <= rules


def test_intercompany_entries_are_one_prompt_per_company_and_account():
    lines = []
    for i in range(1, 6):
        vk = f"2026-0{i} 记-1"
        lines += [_ln(vk, f"2026-0{i}-05", "1405", 500_000, row=2 * i, counterparty="母公司"),
                  _ln(vk, f"2026-0{i}-05", "2202", c=500_000, row=2 * i + 1,
                      counterparty="母公司")]
    out = jc.je_flags(lines, "2026-12-31", {"threshold": 100_000}, group_names={"母公司"})
    je11 = [f for f in out["flags"] if f["rule"] == "JE-11"]
    assert len(je11) == 2 and all("5 笔" in f["message"] for f in je11)


def test_reconcile_to_tb_by_first_level_account():
    tb = [{"account_code": "1122", "account_name": "应收账款", "parent_code": None,
           "period_debit": 1000.0, "period_credit": 0.0, "ytd_debit": 1000.0,
           "ytd_credit": 0.0},
          {"account_code": "6001", "account_name": "主营业务收入", "parent_code": None,
           "period_debit": 0.0, "period_credit": 1000.0, "ytd_debit": 0.0,
           "ytd_credit": 1000.0}]
    jl = [_ln("v1", "2026-05-01", "112201", 900), _ln("v1", "2026-05-01", "6001", c=900)]
    rec = jc.reconcile_to_tb(jl, tb)
    bad = {r["account_code"]: r for r in rec["rows"] if not r["ok"]}
    assert set(bad) == {"1122", "6001"}
    assert bad["1122"]["debit_diff"] == pytest.approx(-100)


# ------------------------------------------------------------------ CSA 1401
def test_significance_is_two_separate_judgements():
    assert gs.classify(True, False) != gs.classify(False, True)
    assert gs.classify(False, False) == gs.SIGNIFICANCE[3]
    assert gs.suggest_work(True, False) == [gs.FULL]
    assert gs.FULL in gs.suggest_work(False, True) and gs.SPECIFIC in gs.suggest_work(
        False, True)
    assert gs.ANALYTICAL in gs.suggest_work(False, False)


def test_decision_validation():
    ok = {"financial_significance": True, "risk_significance": False, "work_type": gs.FULL,
          "component_materiality": 500_000, "rationale": "收入占比高"}
    assert gs.validate(ok, 1_000_000) == []
    assert gs.validate({**ok, "component_materiality": 1_000_000}, 1_000_000)
    assert gs.validate({**ok, "component_materiality": None}, 1_000_000)
    spec = {**ok, "work_type": gs.SPECIFIC, "component_materiality": None}
    assert any("针对的交易" in e for e in gs.validate(spec, 1_000_000))
    assert gs.validate({**ok, "risk_significance": None}, 1_000_000)


def test_pointer_is_an_example_parameter():
    hit, txt = gs.financial_pointer({"营业收入": 20.0, "资产总计": 5.0, "利润总额": 1.0})
    assert hit and "示例参数" in txt
    hit, _ = gs.financial_pointer({"营业收入": 20.0}, {"fin_sig_pct": 25.0})
    assert not hit


# ------------------------------------------------------------------ CSA 1251
CAT = {"营业收入": "Revenue", "应收账款": "Asset", "营业成本": "Expense", "存货": "Asset",
       "合同负债": "Liability"}


def _mis(no, status, lines, kind="审计调整分录", **kw):
    m = {"mis_no": no, "status": status, "kind": kind, "type": "事实错报", **kw}
    m["effects"] = ms.effects(m, lines, CAT)
    m["lines"] = lines
    return m


def test_effects_and_net_vs_gross():
    a = _mis("AJE-1", "未更正", [{"fs_line": "营业收入", "debit": 800, "credit": 0},
                               {"fs_line": "应收账款", "debit": 0, "credit": 800}])
    b = _mis("AJE-2", "未更正", [{"fs_line": "存货", "debit": 700, "credit": 0},
                               {"fs_line": "营业成本", "debit": 0, "credit": 700}])
    assert a["effects"]["pl_before_tax"] == -800 and b["effects"]["pl_before_tax"] == 700
    s = ms.summary([a, b], pm=1000, te=600, sad=50)
    assert s["net_pl"] == -100 and s["gross_pl"] == 1500
    assert any("绝对值合计" in w for w in s["warnings"])          # offsetting is not enough


def test_disclosure_items_are_evaluated_separately():
    d = _mis("DIS-1", "未更正", [], kind="列报及披露错报", amount=5_000_000,
             qualitative=True)
    a = _mis("AJE-1", "已更正", [{"fs_line": "营业收入", "debit": 100, "credit": 0},
                               {"fs_line": "应收账款", "debit": 0, "credit": 100}])
    s = ms.summary([d, a], pm=1000, te=600, sad=50)
    assert s["net_pl"] == 0 and s["disclosure"] == ["DIS-1"]
    assert s["uncorrected"] == 1 and s["corrected"] == 1
    assert any("性质上可能重大" in w for w in s["warnings"])


def test_entry_validation():
    assert ms.validate({"description": "x", "kind": "审计调整分录"},
                       [{"fs_line": "营业收入", "debit": 10, "credit": 0},
                        {"fs_line": "应收账款", "debit": 0, "credit": 9}])
    assert ms.validate({"description": "", "kind": "列报及披露错报"}, [])
    assert ms.validate({"description": "x", "kind": "列报及披露错报"}, [])   # no amount
    assert ms.validate({"description": "x", "kind": "列报及披露错报", "amount": 10}, []) == []


def test_adjusted_tb_rolls_up_and_keeps_client_balance():
    tb = [{"account_code": "1122", "account_name": "应收账款", "closing_net": 1000.0},
          {"account_code": "112201", "account_name": "甲", "parent_code": "1122",
           "closing_net": 1000.0},
          {"account_code": "6001", "account_name": "收入", "closing_net": 0.0}]
    corr = {"status": "已更正", "lines": [{"account_code": "112201", "debit": 0, "credit": 200},
                                         {"account_code": "6001", "debit": 200, "credit": 0}]}
    unc = {"status": "未更正", "lines": [{"account_code": "112201", "debit": 50, "credit": 0},
                                        {"account_code": "6001", "debit": 0, "credit": 50}]}
    out = {r["account_code"]: r for r in ms.adjusted_tb(tb, [corr, unc])}
    assert out["1122"]["client"] == 1000 and out["1122"]["adjusted"] == 800
    assert out["112201"]["adjusted"] == 800 and out["1122"]["uncorrected"] == 50
    assert out["6001"]["corrected_adj"] == 200


# ------------------------------------------------------------------ CSA 1141 / 1211
def test_presumptions():
    assert len(risk.presumption_issues([])) == 2
    rec = [{"kind": risk.OVERRIDE}, {"kind": risk.REVENUE_FRAUD, "rebutted": True,
                                      "rebuttal_reason": ""}]
    assert any("判断依据" in i for i in risk.presumption_issues(rec))
    rec[1]["rebuttal_reason"] = "收入为固定租金，不存在操纵空间"
    assert risk.presumption_issues(rec) == []


def test_pct_change_without_a_base():
    assert analytics.pct_change(100.0, 0.0)[0] is None
    assert analytics.pct_change(100.0, None)[0] is None
    assert analytics.pct_change(120.0, 100.0)[0] == pytest.approx(20.0)


# ------------------------------------------------------------------ CSA 1314
def test_specific_items_are_not_sampling():
    assert "非审计抽样" in sampling.SELECTION_KIND["Target"]
    assert sampling.SELECTION_KIND["MUS"].startswith("统计抽样")
    assert sampling.SELECTION_KIND["NSS"] == "非统计抽样"
