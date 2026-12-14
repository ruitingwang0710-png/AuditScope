"""
V4.3 on the 华辰科技集团 demo: the sales company's expense claims and JE-14,
its simulated output e-invoices (数电票 XML) and X-11 against its journal,
a sample's invoice, the dashboard and the working paper. Every assertion
is a figure planted in demo_cn (see demo_cn.EXPECTED, V4.3).
"""
import io
import os
import sqlite3

import pytest
from openpyxl import load_workbook

import db
import demo_cn as D
import einvoice
import fieldwork
import intake
import pipeline
import planning
from engines import tb_checks
from workpaper import build_workpaper


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("v43")
    files = D.build_files(str(tmp / "files"))
    path = str(tmp / "demo.db")
    db.init_db(path)
    c = db.connect(path)
    res = D.import_demo(c, "tester", files, with_p2=False)
    eid = res["engagement_id"]
    ids = {e["entity_name"]: e["entity_id"] for e in intake.entities(c, eid)}
    yield {"c": c, "eid": eid, "ids": ids, "res": res, "files": files}
    c.close()


# ------------------------------------------------------------------ expense claims
def test_claims_change_no_closing_balance():
    assert len(D.CLAIMS) == 1059
    assert D.SALES_SALARY + D.CLAIMS_TOTAL == pytest.approx(3_456_700)
    assert D.SALES_PAYROLL + D.CLAIMS_TOTAL == pytest.approx(4_690_100)
    near = [r for r in D.CLAIMS if 49_000 <= r["amount"] < D.CLAIM_LIMIT]
    assert len(near) == 19 and {r["staff"] for r in near} == set(D.NEAR_LIMIT)
    j26, _, _ = D.sales_journal()
    claims = [x for x in j26 if x["desc"].startswith("支付") and "报销" in x["desc"]]
    assert len(claims) == 12 and all(x["no"] == max(y["no"] for y in j26
                                                    if y["date"][:7] == x["date"][:7])
                                     for x in claims)       # last voucher of each month


def test_je14_flags_the_claims_just_under_the_approval_limit(demo):
    c, eid = demo["c"], demo["eid"]
    fl = fieldwork.je_flags(c, eid)
    j = fl[fl["rule"] == "JE-14"]
    assert len(j) == 19
    assert j["amount"].between(49_000, 49_999.99).all()
    assert {d.split()[1] for d in j["description"]} == {"赵磊", "孙婷"}
    msg = j.iloc[0]["message"]
    assert msg.startswith("6601 销售费用借方 1,083 行中")
    assert "前两位为 49 的 27 行" in msg and "z = 5.5" in msg and "19 行在 49,000" in msg
    assert "JE-14" not in fieldwork.je_not_run(c, eid, demo["ids"][D.SALES])


def test_leading_digit_populations_and_both_tests(demo):
    c, eid, sales = demo["c"], demo["eid"], demo["ids"][D.SALES]
    groups = fieldwork.benford_groups(c, eid, sales)
    top = groups[0]
    assert (top["account_code"], top["side"], top["n"]) == ("6601", "借方", 1083)
    assert {g["key"] for g in groups} >= {"全部|借方", "全部|贷方"}
    p = fieldwork.je_params(c, eid)
    two = fieldwork.benford_analysis(top, 2, p)
    assert [s["digit"] for s in two["spikes"]] == [49]
    assert two["spikes"][0]["bands"][0]["count"] == 19 and len(two["spikes"][0]["lines"]) == 27
    assert two["mad_noise"] == pytest.approx(0.0024, abs=0.0002)
    one = fieldwork.benford_analysis(top, 1, p)
    assert one["conformity"] == "acceptable" and not one["spikes"]
    small = next(g for g in groups if g["n"] < 100)
    assert fieldwork.benford_analysis(small, 2, p)["conformity"] == "insufficient"


# ------------------------------------------------------------------ e-invoices
def test_einvoices_are_received_and_imported(demo):
    c, eid = demo["c"], demo["eid"]
    assert demo["res"]["p1"]["einvoices"] == 38
    assert einvoice.status(c, eid) == {"files": 1, "invoices": 38, "output": 38, "entities": 1}
    f = intake.list_files(c, eid)
    f = f[f["doc_type"] == einvoice.DOC_TYPE].iloc[0]
    assert f["status"] == "已导入" and f["entity_name"] == D.SALES
    inv = einvoice.invoices(c, eid)
    assert inv["is_red"].sum() == 1 and set(inv["direction"]) == {"销项"}
    assert inv["remark"].str.contains("演示数据，非真实发票").all()


def _rows(demo):
    r = einvoice.reconcile(demo["c"], demo["eid"], demo["ids"][D.SALES])
    return r, {(x["kind"], x["voucher_key"], x["invoice_date"]): x for x in r["rows"]}


def test_x11_finds_every_planted_difference(demo):
    r, rows = _rows(demo)
    bad = {(k, v) for (k, v, _), x in rows.items() if x["status"] != tb_checks.PASSED}
    assert bad == {("no_invoice", "2026-12 记-6"), ("no_invoice", "2026-12 记-13"),
                   ("no_revenue", None), ("cutoff", "2027-01 记-2"), ("amount", "2026-06 记-5"),
                   ("buyer", "2026-04 记-9"), ("red", "2026-09 记-2")}
    by = {k: x for (k, _, _), x in rows.items() if x["status"] != tb_checks.PASSED}
    assert by["no_invoice"]["revenue"] in (D.CUTOFF_SALE, 300_000)
    assert by["no_revenue"]["invoice_ex_tax"] == D.JOURNAL_MISSING
    assert by["cutoff"]["invoice_date"] == "2026-12-30" and by["cutoff"]["journal"] == "期后"
    assert by["amount"]["difference"] == D.EINV_DISCOUNT
    assert by["buyer"]["buyer"] == D.EINV_OTHER_BUYER
    assert "全额冲销" in by["red"]["cause"]
    split = [x for x in r["rows"] if x["kind"] == "split"]
    assert len(split) == 1 and split[0]["voucher_date"][:7] == "2026-08"
    assert r["summary"]["match"] + r["summary"]["split"] == 31


def test_x11_results_are_stored_with_the_cross_document_checks(demo):
    c, eid = demo["c"], demo["eid"]
    x = planning.cross_results(c, eid)
    x = x[x["check_id"] == "X-11"]
    assert sorted(x["status"]) == ["Failed"] * 3 + ["Passed"] + ["Warning"] * 4
    s = next(r for r in intake.cross_document_checks(c, eid) if r["check_id"] == "X-11")
    assert s["status"] == tb_checks.FAILED and "共 3 项" in s["cause"]
    # a re-run of every cross-document check keeps X-11
    planning.run_cross_checks(c, eid, "tester")
    x2 = planning.cross_results(c, eid)
    assert len(x2[x2["check_id"] == "X-11"]) == 8


def test_reimport_skips_duplicates_and_other_companies_invoices(demo):
    c, eid, sales = demo["c"], demo["eid"], demo["ids"][D.SALES]
    with open(demo["files"]["einvoices"], "rb") as f:
        b = einvoice.read(f.read(), D.FILES["einvoices"])
    stranger = dict(b["invoices"][0], invoice_number="99999999999999999999", member="x.xml",
                    seller_name="无关公司", seller_tax_id="9100000000000000XX")
    out = einvoice.import_invoices(c, eid, sales, 1, {"invoices": b["invoices"] + [stranger],
                                                      "skipped": []}, "tester")
    assert out["added"] == 0 and len(out["duplicates"]) == 38
    assert out["skipped"][0]["member"] == "x.xml" and "均不是" in out["skipped"][0]["reason"]
    assert einvoice.status(c, eid)["invoices"] == 38


def test_direction_by_tax_id_then_name(demo):
    c, eid, sales = demo["c"], demo["eid"], demo["ids"][D.SALES]
    ent = intake.entity(c, sales)
    assert ent["uscc"] == D.SALES_USCC
    assert einvoice.direction(ent, {"seller_tax_id": D.SALES_USCC.lower()}) == "销项"
    assert einvoice.direction(ent, {"buyer_name": "华辰销售有限公司"}) == "进项"
    assert einvoice.direction(ent, {"seller_name": "别家公司"}) is None
    with open(demo["files"]["einvoices"], "rb") as f:
        invs = einvoice.read(f.read(), D.FILES["einvoices"])["invoices"]
    assert einvoice.guess_entity(c, eid, invs) == sales


def test_sample_from_a_revenue_population_shows_its_invoice(demo):
    c, eid, sales = demo["c"], demo["eid"], demo["ids"][D.SALES]
    pid = fieldwork.save_population(c, eid, sales, "营业收入", "贷方发生额", "分录行",
                                    ["closing", "negative", "out_of_period"], "tester",
                                    objective="测试收入的发生", test_type="细节测试",
                                    assertions=["发生"], mark_for_testing=True)
    act = db.active_materiality(c, eid)
    pipeline.run_sampling(c, eid, te=act["te"], run_by="tester")
    samples = db.read_table(c, "samples")
    samples = samples[samples["population_id"] == pid]
    got = einvoice.sample_invoices(c, eid, samples)
    assert got and set(got) <= set(samples["transaction_hash"])
    kinds = {r["voucher_key"]: r["kind"] for r in got.values()}
    assert kinds.get("2026-12 记-6") == "no_invoice"            # a specific item (> TE)
    assert all(r["voucher_key"] for r in got.values())


def test_dashboard_and_working_paper(demo):
    c, eid = demo["c"], demo["eid"]
    st = fieldwork.p1_status(c, eid)
    assert st["metrics"]["einvoices"] == 38 and st["metrics"]["einvoice_issues"] == 7
    ev = [i for i in st["open_items"] if i["area"] == "收入与发票核对"]
    assert ev and ev[0]["page"] == 9 and ev[0]["item"].startswith("X-11")
    wb = load_workbook(io.BytesIO(build_workpaper(c, eid, "tester")))
    bf = wb["首位数字检验"]
    head = [x.value for x in bf[3]]
    rows = [dict(zip(head, [x.value for x in r])) for r in bf.iter_rows(min_row=4)]
    assert len(rows) == 90 and {r["科目"] for r in rows} == {"6601"}
    assert [r["前两位数字"] for r in rows if r["显著偏高"] == "是"] == [49]
    inv = wb["收入与发票核对"]
    assert inv.max_row - 3 == len(_rows(demo)[0]["rows"])


def test_a_newer_journal_reruns_x11(demo):
    c, eid = demo["c"], demo["eid"]
    before = einvoice.last_run(c, eid)
    c.execute("UPDATE journal_datasets SET confirmed_at='2999-01-01 00:00:00' WHERE "
              "engagement_id=? AND is_current=1", (eid,))
    assert einvoice.stale(c, eid)
    items = [i["item"] for i in fieldwork.p1_status(c, eid)["open_items"]]
    assert any(i.startswith("发票核对之后序时账有变化") for i in items)
    einvoice.run_check(c, eid, "tester")
    c.execute("UPDATE journal_datasets SET confirmed_at=? WHERE engagement_id=?", (before, eid))
    c.commit()
    assert not einvoice.stale(c, eid)


def test_demo_invoice_file_is_rebuilt_byte_for_byte(tmp_path, demo):
    again = D.build_files(str(tmp_path / "again"))
    for k in ("einvoices", "journal", "sales"):
        with open(demo["files"][k], "rb") as a, open(again[k], "rb") as b:
            assert a.read() == b.read(), k


def test_received_zip_and_xml_files_are_accepted(demo):
    c, eid = demo["c"], demo["eid"]
    fid, _ = intake.store_file(c, eid, b"<EInvoice/>", "one.xml", einvoice.DOC_TYPE, "tester")
    assert fid
    with pytest.raises(ValueError, match="不支持"):
        intake.store_file(c, eid, b"x", "a.ofd", einvoice.DOC_TYPE, "tester")


# ------------------------------------------------------------------ migration
def test_v4_2_database_gets_the_einvoice_table(tmp_path):
    path = str(tmp_path / "v42.db")
    here = os.path.dirname(__file__)
    with open(os.path.join(here, "fixtures", "auditscope_v4_2.sql"), encoding="utf-8") as f:
        sql = f.read()
    assert "consol_datasets" in sql and "einvoices" not in sql
    raw = sqlite3.connect(path)
    raw.executescript(sql)
    raw.close()
    db.init_db(path)
    db.init_db(path)                                         # idempotent
    c = db.connect(path)
    tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "einvoices" in tables
    eid = intake.engagement_id(c)
    assert c.execute("SELECT COUNT(*) FROM cross_check_results").fetchone()[0] == 1   # kept
    assert c.execute("SELECT COUNT(*) FROM samples").fetchone()[0] == 1
    assert einvoice.status(c, eid) == {"files": 0, "invoices": 0, "output": 0, "entities": 0}
    assert einvoice.run_check(c, eid, "tester") == []
    m = fieldwork.p1_status(c, eid)["metrics"]
    assert m["einvoices"] == 0 and m["einvoice_issues"] == 0
    c.close()
