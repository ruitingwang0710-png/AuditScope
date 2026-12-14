"""
V4.2 (P2) on the 华辰科技集团 demo: the client's consolidation workpaper,
adjustment and elimination entries and intercompany detail go through the
same import as an upload, and X-04 and X-07 to X-10 report every planted
issue in demo_cn.EXPECTED (P2). Tests that change the data come last.
"""
import io
import os
import sqlite3

import pytest
from openpyxl import load_workbook

import consol
import db
import demo_cn as D
import fieldwork
import intake
import planning
from workpaper import build_workpaper


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("p2")
    files = D.build_files(str(tmp / "files"))
    path = str(tmp / "demo.db")
    db.init_db(path)
    c = db.connect(path)
    res = D.import_demo(c, "tester", files)
    eid = res["engagement_id"]
    yield {"c": c, "eid": eid, "res": res, "files": files}
    c.close()


def _x(d, check, status=None):
    df = planning.cross_results(d["c"], d["eid"])
    df = df[df["check_id"] == check]
    return df[df["status"] == status] if status else df


def _rows(d):
    return {r["item"]: r for r in consol.elimination_analysis(d["c"], d["eid"])["rows"]}


# ------------------------------------------------------------------ files and import
def test_p2_files_are_received_and_imported(demo):
    assert {"consol_wp", "consol_entries", "ic_txn", "ic_bal"} <= set(D.FILES)
    st = consol.status(demo["c"], demo["eid"])
    assert all(v["received"] and v["imported"] and v["version"] == 1 for v in st.values())
    files = intake.list_files(demo["c"], demo["eid"])
    p2 = files[files["doc_type"].isin(consol.KINDS.values())]
    assert len(p2) == 4 and set(p2["status"]) == {"已导入"}


def test_demo_files_are_rebuilt_byte_for_byte(tmp_path, demo):
    again = D.build_files(str(tmp_path / "again"))
    for k in ("parent", "consol_wp", "consol_entries", "ic_txn", "ic_bal"):
        with open(demo["files"][k], "rb") as a, open(again[k], "rb") as b:
            assert a.read() == b.read(), k


def test_workpaper_columns_and_two_sheets_are_recognised(demo):
    c, eid = demo["c"], demo["eid"]
    fid = consol.files_for(c, eid, "workpaper")[0]["file_id"]
    parsed = consol.parse_file(c, eid, int(fid), "workpaper")
    assert [p["sheet"] for p in parsed] == ["合并资产负债表", "合并利润表"]
    cols = parsed[0]["parsed"]["columns"]
    ents = {x["label"]: x["entity"] for x in cols if x["role"] == "entity"}
    assert ents["母公司"] == D.PARENT and ents["香港公司(折算后)"] == D.HK
    assert len(ents) == 6
    rows = consol.wp_rows(c, consol.current(c, eid, "workpaper"))
    assert not [r for r in rows if not r["line"] and not r["is_total"]]   # every line matched
    nci = next(r for r in rows if r["line"] == "少数股东权益")
    assert nci["consolidated"] == 5_100_000 and not nci["entities"]


def test_entries_carry_down_and_agree_to_the_workpaper(demo):
    en = consol.entries(demo["c"], consol.current(demo["c"], demo["eid"], "entries"))
    assert len({e["entry_no"] for e in en}) == 9 and len(en) == 20
    dx4 = [e for e in en if e["entry_no"] == "DX-04"]
    assert len(dx4) == 3 and all(e["entities"] == "华辰集团、数字服务" for e in dx4)
    assert {e["kind"] for e in en if e["entry_no"] == "TZ-01"} == {"合并调整"}
    assert {e["line"] for e in en if e["label"] == "实收资本"} == {"实收资本（或股本）"}
    x9 = _x(demo, "X-09")
    assert list(x9["status"]) == ["Passed"] and "9 笔分录、20 行" in x9["cause"].iloc[0]


# ------------------------------------------------------------------ X-07 / X-08
def test_x07_parent_column_built_on_the_first_trial_balance(demo):
    bad = _x(demo, "X-07", "Failed")
    assert set(bad["field"]) == {"货币资金", "合同负债", "未分配利润", "营业收入", "营业外收入"}
    assert all(a.startswith(D.PARENT) for a in bad["account_code"])
    assert all("与“本期科目余额表 v1”一致" in x for x in bad["cause"])
    rev = bad[bad["field"] == "营业收入"].iloc[0]
    assert (rev["expected"], rev["actual"]) == (85_700_000, 87_200_000)
    ok = _x(demo, "X-07", "Passed")
    assert set(ok["account_code"]) == {D.MFG, D.SALES, D.RND, D.SVC, D.HK}


def test_x08_unbalanced_company_carried_into_the_consolidation(demo):
    bad = _x(demo, "X-08", "Failed")
    assert len(bad) == 1
    r = bad.iloc[0]
    assert r["account_code"] == "资产负债表" and r["difference"] == 5_000
    assert f"{D.RND} 5,000.00" in r["cause"]


# ------------------------------------------------------------------ X-10 / X-04
def test_x10_eliminations_missing_or_wrong(demo):
    rows = _rows(demo)
    nci = rows[f"{D.SVC} 少数股东权益"]
    assert (nci["expected"], nci["client"], nci["status"]) == (4_667_418, 5_100_000, "Failed")
    assert "9,151,800.00" in nci["basis"]
    nci_pl = rows[f"{D.SVC} 少数股东损益"]
    assert (nci_pl["expected"], nci_pl["client"]) == (1_636_233, 0)
    assert "3,208,300.00" in nci_pl["basis"]
    for a, b in ((D.PARENT, D.RND), (D.RND, D.PARENT)):
        r = rows[f"{a} 对 {b} 的内部往来"]
        assert (r["expected"], r["client"], r["status"]) == (2_000_000, 0, "Failed")
    up = rows[f"{D.PARENT} 售予 {D.SALES} 期末未实现利润"]
    assert (up["expected"], up["client"], up["status"]) == (1_000_000, 0, "Failed")
    assert len(_x(demo, "X-10", "Failed")) == 5


def test_x10_what_the_client_got_right(demo):
    rows = _rows(demo)
    for sub, inv in ((D.MFG, 60_000_000), (D.SALES, 20_000_000), (D.RND, 10_000_000),
                     (D.SVC, 4_900_000), (D.HK, 15_600_000)):
        r = rows[f"{sub} 长期股权投资抵销"]
        assert (r["expected"], r["status"]) == (inv, "Passed")
    assert f"{D.ASSOC} 长期股权投资抵销" not in rows                   # associate: not eliminated
    # in transit: TZ-01 adjusts 200,000, DX-06 eliminates 4,300,000
    assert rows[f"{D.PARENT} 对 {D.SALES} 的内部往来"]["client"] == 4_500_000
    assert rows[f"{D.SALES} 对 {D.PARENT} 的内部往来"]["client"] == 4_300_000
    assert rows[f"{D.PARENT} 向 {D.SALES} 的内部销售"]["status"] == "Passed"
    assert rows[f"{D.SVC} 向 {D.PARENT} 的内部销售"]["status"] == "Passed"


def test_x04_detail_supplies_the_side_without_a_counterparty(demo):
    x4 = _x(demo, "X-04")
    assert list(x4["status"]) == ["Failed"]                    # parent <-> sales: 200,000
    assert x4.iloc[0]["difference"] == 200_000
    pair = next(p for p in planning.ic_rows(demo["c"], demo["eid"])
                if {p["company_a"], p["company_b"]} == {D.PARENT, D.RND})
    assert pair["difference"] == 0 and "往来明细" in (pair["a_accounts"] + pair["b_accounts"])


def test_cross_document_summary(demo):
    s = {x["check_id"]: x["status"] for x in intake.cross_document_checks(demo["c"],
                                                                          demo["eid"])}
    assert (s["X-07"], s["X-08"], s["X-09"], s["X-10"]) == ("Failed", "Failed", "Passed",
                                                            "Failed")


# ------------------------------------------------------------------ six layers
def test_six_layers_separate_the_client_figures_from_the_recomputation(demo):
    lay = consol.layers(demo["c"], demo["eid"])
    assert lay["has_entries"] and lay["has_workpaper"] and not lay["missing"]
    rows = {r["line"]: r for r in lay["rows"]}
    rev = rows["营业收入"]
    assert rev["audit_adj"] == -300_000                        # AJE-002, corrected
    assert rev["elim"] == -26_200_000                          # DX-07 + DX-08
    assert rev["difference"] == 1_800_000                      # v1 1,500,000 + AJE-002
    assert rows["未分配利润"]["difference"] == 1_550_000
    assert rows["营业外收入"]["client"] == 0 and rows["营业外收入"]["difference"] == -250_000
    assert rows["长期股权投资"]["consolidated"] == 9_000_000     # the associate stays
    assert rows["商誉"]["consolidated"] == 5_220_000
    assert rows["实收资本（或股本）"]["consolidated"] == 100_000_000
    t = lay["totals"]
    assert t["pre_elim"]["资产负债差额"] == t["consolidated"]["资产负债差额"] == 5_000
    assert t["consolidated"]["其中：少数股东权益"] == 5_100_000


# ------------------------------------------------------------------ dashboard and export
def test_dashboard_points_consolidation_items_to_module_3(demo):
    p1 = fieldwork.p1_status(demo["c"], demo["eid"])
    items = [i for i in p1["open_items"] if i["area"] == "合并勾稽"]
    assert {i["item"][:4] for i in items} == {"X-07", "X-08", "X-10"}
    assert all(i["page"] == 3 and i["priority"] == "High" for i in items)
    m = p1["metrics"]
    assert m["consol_imported"] == 4 and m["consol_issues"] == 3 and not m["consol_stale"]


def test_working_paper_has_the_consolidation_sheets(demo):
    wb = load_workbook(io.BytesIO(build_workpaper(demo["c"], demo["eid"], "tester")))
    for name in ("合并抵销分析", "合并六层数据"):
        assert name in wb.sheetnames
        assert str(wb[name]["A1"].value).startswith("底稿状态：草稿")
    ws = wb["合并抵销分析"]
    head = [c.value for c in ws[3]]
    assert head[:3] == ["item", "who", "line"]


# ------------------------------------------------------------------ changes (run last)
def test_new_rates_or_adjustments_make_the_results_stale(demo):
    c, eid = demo["c"], demo["eid"]
    assert consol.stale(c, eid) == []
    hk = next(e["entity_id"] for e in intake.entities(c, eid) if e["entity_name"] == D.HK)
    r = D.HK_RATES
    c.execute("UPDATE cross_check_results SET run_at='2026-01-01 00:00:00' WHERE "
              "engagement_id=? AND check_id IN ('X-07','X-08','X-09','X-10')", (eid,))
    planning.save_fx(c, eid, hk, closing=r["closing"], average=r["average"],
                     historical=r["historical"], opening_rate=r["opening_rate"],
                     opening_re_cny=None, source=r["source"], by="tester")
    reasons = consol.stale(c, eid)
    assert any(D.HK in x and "折算汇率" in x for x in reasons)
    assert any("审计错报" in x for x in reasons)
    items = fieldwork.p1_status(c, eid)["open_items"]
    assert any(i["area"] == "合并勾稽" and "需重新运行" in i["item"] for i in items)
    consol.run_checks(c, eid, "tester")
    assert consol.stale(c, eid) == []


def test_reimport_makes_a_new_version_and_keeps_the_old_one(demo):
    c, eid = demo["c"], demo["eid"]
    fid = int(consol.files_for(c, eid, "entries")[0]["file_id"])
    parsed = [x for x in consol.parse_file(c, eid, fid, "entries") if x["parsed"]["found"]]
    sheets = [{"sheet": x["sheet"], "parsed": x["parsed"], "fields": x["parsed"]["fields"]}
              for x in parsed]
    consol.confirm(c, eid, "entries", fid, sheets, "tester", note="再次导入")
    ds = consol.datasets(c, eid)
    en = ds[ds["kind"] == "entries"]
    assert sorted(en["version_no"]) == [1, 2]
    assert int(en[en["is_current"] == 1]["version_no"].iloc[0]) == 2
    assert consol.status(c, eid)["entries"]["version"] == 2
    assert "合并调整及抵销分录 v2" in set(_x(demo, "X-09")["source_ref"])


def test_entries_without_a_workpaper_are_still_checked(tmp_path):
    files = D.build_files(str(tmp_path / "files"))
    path = str(tmp_path / "demo.db")
    db.init_db(path)
    c = db.connect(path)
    eid = D.import_demo(c, "tester", files, with_p1=False, with_p2=False)["engagement_id"]
    fid, _ = intake.store_file(c, eid, open(files["consol_entries"], "rb").read(),
                               D.FILES["consol_entries"], "合并调整及抵销分录", "tester")
    s = {x["check_id"]: x for x in intake.cross_document_checks(c, eid)}
    assert s["X-09"]["status"] == "Insufficient Data" and "尚未" in s["X-09"]["cause"]
    parsed = [x for x in consol.parse_file(c, eid, fid, "entries") if x["parsed"]["found"]]
    consol.confirm(c, eid, "entries", fid, [{"sheet": x["sheet"], "parsed": x["parsed"],
                                             "fields": x["parsed"]["fields"]} for x in parsed],
                   "tester")
    res = planning.cross_results(c, eid)
    x9 = res[res["check_id"] == "X-09"]
    assert list(x9["status"]) == ["Passed"] and "尚未导入合并底稿" in x9["cause"].iloc[0]
    assert not len(res[res["check_id"] == "X-07"])               # no workpaper: nothing run
    lay = consol.layers(c, eid)
    assert lay["has_entries"] and not lay["has_workpaper"]
    c.close()


# ------------------------------------------------------------------ migration
def test_v4_1_database_gets_the_p2_tables(tmp_path):
    path = str(tmp_path / "v41.db")
    here = os.path.dirname(__file__)
    with open(os.path.join(here, "fixtures", "auditscope_v4_1.sql"), encoding="utf-8") as f:
        sql = f.read()
    assert "consol_datasets" not in sql
    raw = sqlite3.connect(path)
    raw.executescript(sql)
    raw.close()
    db.init_db(path)
    db.init_db(path)                                         # idempotent
    c = db.connect(path)
    tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"consol_datasets", "consol_wp_lines", "consol_entries", "ic_details"} <= tables
    eid = intake.engagement_id(c)
    assert c.execute("SELECT COUNT(*) FROM cross_check_results").fetchone()[0] == 1   # kept
    assert consol.status(c, eid)["workpaper"] == {"received": False, "imported": False,
                                                  "version": None}
    assert consol.run_checks(c, eid, "tester") == []                  # nothing to check yet
    assert fieldwork.p1_status(c, eid)["metrics"]["consol_imported"] == 0
    c.close()
