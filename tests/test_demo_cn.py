"""
华辰科技集团 demo: every planted issue in demo_cn.EXPECTED gives the expected
result when the files go through the same intake code as an upload.
"""
import pytest

import db
import demo_cn
import intake
from ingest import reader

D = demo_cn


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("demo_cn")
    files = D.build_files(str(tmp / "files"))
    path = str(tmp / "demo.db")
    db.init_db(path)
    c = db.connect(path)
    res = D.import_demo(c, "tester", files, with_p2=False)
    eid = res["engagement_id"]
    ids = {e["entity_name"]: e["entity_id"] for e in intake.entities(c, eid)}
    vt = intake.validation_table(c, eid)
    yield {"c": c, "eid": eid, "ids": ids, "vt": vt, "files": files, "res": res}
    c.close()


def _checks(d, entity, check, kind="本期"):
    vt = d["vt"]
    return vt[(vt.entity_name == entity) & (vt.check_id == check) & (vt.tb_kind == kind)]


def _parse(d, key, sheet=None):
    wb = reader.read_workbook(open(d["files"][key], "rb").read(), D.FILES[key])
    sh = wb.sheet(sheet) if sheet else wb.sheets[0]
    return sh, intake.parse_sheet(sh, D.FILES[key])


def test_expected_list_names_real_files():
    assert {k for _, k, _ in D.EXPECTED} <= set(D.FILES)
    assert len(D.EXPECTED) >= 20


def test_every_trial_balance_is_recognised_without_manual_mapping(demo):
    for key in ("parent", "mfg", "sales", "rnd", "svc", "hk", "parent_v2"):
        _, p = _parse(demo, key)
        assert p["missing"] == [], key
        assert p["meta"]["period_end"] == "2026-12-31", key


def test_multi_row_header_with_ytd_columns(demo):
    sh, p = _parse(demo, "mfg")
    amount = {f for f in p["fields"] if f.startswith(("opening_", "period_", "ytd_",
                                                       "closing_"))}
    assert amount == {"opening_debit", "opening_credit", "period_debit", "period_credit",
                      "ytd_debit", "ytd_credit", "closing_debit", "closing_credit"}
    assert sh.hidden_cols == {10} and sh.formulas_without_value == 8
    assert set(_checks(demo, D.MFG, "TB-09")["status"]) == {"Warning"}
    st = intake.statements(demo["c"], demo["eid"], demo["ids"][D.MFG])
    assert st["pl_basis"] == "ytd" and st["totals"]["营业收入"] == 128_000_000


def test_header_without_merged_cells(demo):
    _, p = _parse(demo, "svc")
    assert {"opening_direction", "opening_balance", "closing_direction",
            "closing_balance"} <= set(p["fields"])


def test_old_names_and_english_names_get_suggestions(demo):
    c, eid, ids = demo["c"], demo["eid"], demo["ids"]
    mfg = intake.mapping_table(c, eid, ids[D.MFG]).set_index("client_code")
    assert mfg.loc["6001", "std_id"] == "6001"            # 产品销售收入
    assert mfg.loc["6601", "std_id"] == "6601"            # 营业费用
    assert mfg.loc["1405", "std_id"] == "1405"            # 产成品
    hk = intake.mapping_table(c, eid, ids[D.HK]).set_index("client_code")
    assert hk.loc["121000", "std_id"] == "1122" and hk.loc["400000", "std_id"] == "6001"
    assert set(hk["status"]) == {"Suggested"}             # below the demo's bulk threshold


def test_parent_rows_are_not_double_counted_and_totals_excluded(demo):
    c, eid, ids = demo["c"], demo["eid"], demo["ids"]
    ds = intake.current_dataset_id(c, eid, ids[D.PARENT])
    codes = [x["account_code"] for x in intake.lines(c, ds)]
    assert "合计" not in " ".join(codes) and not any("制表" in x for x in codes)
    st = intake.statements(c, eid, ids[D.PARENT])
    assert st["totals"]["资产负债差额"] == 0
    assert set(_checks(demo, D.PARENT, "TB-02")["status"]) == {"Passed"}


def test_wan_yuan_unit_and_balance_direction_column(demo):
    c, eid, ids = demo["c"], demo["eid"], demo["ids"]
    ds = intake.current_dataset_id(c, eid, ids[D.SALES])
    by = {x["account_code"]: x for x in intake.lines(c, ds)}
    ref = {r["code"]: r for r in D.sales_ledger().rows()}
    assert by["1002"]["closing_net"] == pytest.approx(ref["1002"]["close"], abs=1)
    assert by["2202"]["closing_net"] == pytest.approx(ref["2202"]["close"], abs=1)
    assert by["2202"]["closing_net"] < 0
    assert intake.dataset(c, ds)["amount_unit"] == "万元"


def test_signed_single_column_foreign_currency(demo):
    c, eid, ids = demo["c"], demo["eid"], demo["ids"]
    ds = intake.current_dataset_id(c, eid, ids[D.HK])
    by = {x["account_code"]: x for x in intake.lines(c, ds)}
    assert by["400000"]["closing_net"] < 0 < by["113100"]["closing_net"]
    assert intake.dataset(c, ds)["currency"] == "HKD"
    agg = intake.group_aggregate(c, eid)              # demo rates entered: translated
    assert any(D.HK in t and "HKD → 人民币" in t for t in agg["translated"])
    assert agg["basis"].startswith("抵销前汇总") and "已按审计人员录入的汇率折算" in agg["basis"]
    assert not any(f["entity"] == D.HK for f in agg["flags"])


def test_foreign_entity_without_rates_is_flagged_not_summed(tmp_path):
    files = D.build_files(str(tmp_path / "files"))
    path = str(tmp_path / "demo.db")
    db.init_db(path)
    c = db.connect(path)
    eid = D.import_demo(c, "tester", files, with_p1=False, with_p2=False)["engagement_id"]
    hk = next(e["entity_id"] for e in intake.entities(c, eid) if e["entity_name"] == D.HK)
    c.execute("DELETE FROM fx_rates WHERE engagement_id=? AND entity_id=?", (eid, hk))
    agg = intake.group_aggregate(c, eid)
    assert any(f["entity"] == D.HK and "尚未折算" in f["message"] for f in agg["flags"])
    assert agg["translated"] == []


def test_new_company_has_no_comparative_and_unbalanced_tb_fails(demo):
    assert set(_checks(demo, D.RND, "TB-05")["status"]) == {"Insufficient Data"}
    tb02 = _checks(demo, D.RND, "TB-02")
    assert list(tb02["status"]) == ["Failed"] and list(tb02["difference"]) == [5000]
    tb04 = _checks(demo, D.RND, "TB-04")
    assert list(tb04["account_code"]) == ["1601"]
    ds = intake.current_dataset_id(demo["c"], demo["eid"], demo["ids"][D.RND])
    assert intake.dataset(demo["c"], ds)["parse_issues"] == []   # GBK, brackets, 1,000


def test_prior_year_difference_and_missing_sub_account(demo):
    tb05 = _checks(demo, D.SVC, "TB-05")
    diffs = dict(zip(tb05["account_code"], tb05["difference"]))
    assert diffs["2241"] == 18_000 and diffs["4104.01"] == -18_000
    tb06 = _checks(demo, D.SVC, "TB-06")
    assert set(tb06["account_code"]) == {"6602"} and set(tb06["difference"]) == {186_300}
    assert set(_checks(demo, D.SVC, "TB-05", kind="上期")["status"]) == {"Not Applicable"}


def test_opposite_balances_are_reclassified(demo):
    st = intake.statements(demo["c"], demo["eid"], demo["ids"][D.PARENT])
    rc = {(r["from_line"], r["to_line"]): r for r in st["reclass"]}
    assert rc[("应收账款", "合同负债")]["amount"] == 2_300_000        # v2: 800k + 1.5m
    assert "深圳拓维" in rc[("应收账款", "合同负债")]["details"][0]
    assert rc[("应付账款", "预付款项")]["amount"] == 550_000
    assert rc[("应交税费", "其他流动资产")]["amount"] == 440_000


def test_rd_expense_sub_account_is_presented_separately(demo):
    st = intake.statements(demo["c"], demo["eid"], demo["ids"][D.RND])
    lines = {x["line"]: x for x in st["lines"]}
    assert lines["研发费用"]["amount"] == 4_646_000
    assert not any("研发" in f for f in lines["管理费用"]["flags"])


def test_group_structure_without_fifty_percent_rule(demo):
    c, eid = demo["c"], demo["eid"]
    ents = {e["entity_name"]: e for e in intake.entities(c, eid)}
    assert ents[D.SVC]["direct_pct"] == 49 and ents[D.SVC]["client_in_scope"] == "是"
    assert ents[D.SVC]["control_basis"]
    comps = {n for comp in intake.components(c, eid) for n in comp["entities"]}
    assert D.ASSOC not in comps and D.SVC in comps


def test_updated_trial_balance_is_version_two_with_impact(demo):
    c, eid, ids = demo["c"], demo["eid"], demo["ids"]
    ds = intake.datasets(c, eid)
    p = ds[(ds.entity_name == D.PARENT) & (ds.tb_kind == "本期")]
    assert sorted(p["version_no"]) == [1, 2]
    assert list(p[p.is_current == 1]["version_no"]) == [2]
    areas = {i["area"] for i in intake.version_impact(c, eid, ids[D.PARENT])}
    assert {"数据", "重要性水平", "集团审计范围"} <= areas
    m = intake.mapping_table(c, eid, ids[D.PARENT]).set_index("client_code")
    assert m.loc["6301", "status"] == "Suggested"               # new account, not confirmed


def test_scoping_and_materiality_use_trial_balance_data(demo):
    c, eid = demo["c"], demo["eid"]
    prep = demo["res"]["scoping"]
    assert prep["components"] == 6 and prep["skipped"] == []
    assert any(D.HK in u and "已折算" in u for u in prep["used"])
    mat = db.active_materiality(c, eid)
    assert mat["benchmark_type"] == "PBT" and "抵销前汇总" in mat["benchmark_source"]
    rows = c.execute("SELECT COUNT(*) FROM components WHERE source='tb' AND "
                     "scope_decision IS NOT NULL").fetchone()[0]
    assert rows == 6                                    # HK included after translation
