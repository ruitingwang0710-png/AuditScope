"""Statement lines from mapped trial balances (财会〔2019〕6号 general formats)."""
import intake
from engines import account_tree, coa_mapping, fs_mapping


def _ln(code, closing, name=None, aux=None, opening=0.0, ytd_dr=None, ytd_cr=None):
    return {"account_code": code, "account_name": name or code, "auxiliary": aux,
            "closing_net": closing, "opening_net": opening, "ytd_debit": ytd_dr,
            "ytd_credit": ytd_cr}


def _st(raw, mapped, confirm=True):
    ref, idx, fs = intake.reference()
    lines, _ = account_tree.build_tree(raw)
    mapped = {k: {"std_id": v, "status": "Confirmed" if confirm else "Suggested"}
              for k, v in mapped.items()}
    eff = coa_mapping.effective_mappings(lines, mapped)
    return fs_mapping.build_statements(lines, eff, idx["by_id"], fs)


def _line(st, name):
    return next((x for x in st["lines"] if x["line"] == name), None)


BASE = {"1002": "1002", "1122": "1122", "1231": "1231", "4001": "4001", "6001": "6001",
        "6401": "6401", "6602": "6602", "2221": "2221", "2202": "2202"}


def test_balance_sheet_balances_with_unclosed_profit_in_retained_earnings():
    st = _st([_ln("1002", 1000), _ln("4001", -800), _ln("6001", -500), _ln("6401", 300)],
             BASE)
    t = st["totals"]
    assert t["资产总计"] == 1000 and t["资产负债差额"] == 0
    assert t["营业收入"] == 500 and t["利润总额"] == 200
    assert _line(st, "未分配利润")["amount"] == 200
    assert st["pl_basis"] == "closing"


def test_closed_books_use_year_to_date_movements():
    st = _st([_ln("1002", 1000), _ln("4001", -1000),
              _ln("6001", 0, ytd_dr=500, ytd_cr=500), _ln("6401", 0, ytd_dr=300, ytd_cr=300)],
             BASE)
    assert st["pl_basis"] == "ytd"
    assert st["totals"]["营业收入"] == 500 and st["totals"]["利润总额"] == 200


def test_opposite_balances_are_reclassified_from_detail():
    st = _st([_ln("1002", 1070), _ln("1122", 70), _ln("1122", 100, aux="客户A"),
              _ln("1122", -30, aux="客户B"), _ln("4001", -1140)], BASE)
    assert _line(st, "应收账款")["amount"] == 100
    assert _line(st, "合同负债")["amount"] == 30
    assert _line(st, "应收账款")["status"] == fs_mapping.PENDING      # needs confirmation
    assert st["reclass"][0]["details"] == ["1122 1122 [客户B]"]
    assert st["totals"]["资产负债差额"] == 0


def test_opposite_balance_without_detail_is_only_flagged():
    st = _st([_ln("1002", 100), _ln("2202", 50), _ln("4001", -150)], BASE)
    ap = _line(st, "应付账款")
    assert ap["status"] == fs_mapping.PENDING
    assert any("缺少明细" in f for f in ap["flags"])
    assert _line(st, "预付款项") is None                       # nothing moved


def test_contra_account_reduces_its_line_and_is_not_reclassified():
    st = _st([_ln("1122", 1000), _ln("1231", -100), _ln("4001", -900)], BASE)
    ar = _line(st, "应收账款")
    assert ar["amount"] == 900
    assert ar["status"] == fs_mapping.OK and not ar["flags"]


def test_sub_account_mapped_elsewhere_moves_out_of_parent_line():
    st = _st([_ln("1002", 100), _ln("6602", 30), _ln("660201", 20, "研发费用"),
              _ln("660202", 10, "办公费"), _ln("4001", -130)],
             dict(BASE, **{"660201": "N-研发费用"}))
    assert _line(st, "管理费用")["amount"] == 10
    assert _line(st, "研发费用")["amount"] == 20
    assert not any("研发" in f for f in _line(st, "管理费用")["flags"])


def test_rd_detail_left_in_admin_expenses_is_flagged():
    st = _st([_ln("1002", 100), _ln("6602", 30), _ln("660201", 20, "研发费用"),
              _ln("660202", 10, "办公费"), _ln("4001", -130)], BASE)
    assert any("研发费用" in f for f in _line(st, "管理费用")["flags"])


def test_unmapped_and_unconfirmed_accounts_are_visible():
    st = _st([_ln("1002", 100), _ln("9999", 50), _ln("4001", -150)], BASE, confirm=False)
    assert _line(st, fs_mapping.UNMAPPED_LINE)["amount"] == 50
    assert st["totals"]["未映射净额"] == 50
    assert _line(st, "货币资金")["status"] == fs_mapping.UNCONFIRMED


def test_benchmark_candidates_carry_their_source():
    st = _st([_ln("1002", 1000), _ln("4001", -800), _ln("6001", -500), _ln("6401", 300)],
             BASE)
    c = {x["benchmark_type"]: x for x in
         fs_mapping.benchmark_candidates(st["totals"], "母公司 v1")}
    assert c["PBT"]["amount"] == 200 and c["Revenue"]["amount"] == 500
    assert c["Assets"]["source"] == "母公司 v1"
