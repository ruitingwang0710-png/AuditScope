"""
V4.4 on the 华辰科技集团 demo: the sales company's two bank statements (an
online-banking Excel export and CICPA bank data in XML), the statement
checks, X-12 against its journal and trial balance, the reconciliation, the
fund-flow prompts, a sample's bank line, the dashboard and the working
paper. Every figure is planted in demo_cn (see demo_cn.EXPECTED, V4.4).
"""
import io
import os
import sqlite3

import pytest
from openpyxl import load_workbook

import bank
import db
import demo_cn as D
import fieldwork
import intake
import pipeline
import planning
import protect
from engines import tb_checks
from workpaper import build_workpaper

BOC_NO, CCB_NO = D.SALES_BANKS["100201"]["account"], D.SALES_BANKS["100202"]["account"]
BOC, CCB = protect.token(BOC_NO, "account"), protect.token(CCB_NO, "account")   # V4.5
WUHAN_TOTAL = 8_132_100                 # 武汉中瑞's five 2026 receipts


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("v44")
    files = D.build_files(str(tmp / "files"))
    path = str(tmp / "demo.db")
    db.init_db(path)
    c = db.connect(path)
    res = D.import_demo(c, "tester", files, with_p2=False)
    eid = res["engagement_id"]
    ids = {e["entity_name"]: e["entity_id"] for e in intake.entities(c, eid)}
    yield {"c": c, "eid": eid, "ids": ids, "res": res, "files": files, "path": path}
    c.close()


@pytest.fixture(scope="module")
def rec(demo):
    return bank.reconcile(demo["c"], demo["eid"], demo["ids"][D.SALES])


def _group(rec, code):
    return next(g for g in rec["groups"] if g["code"] == code)


# ------------------------------------------------------------------ the files
def test_the_statements_explain_the_credit_balance():
    tx = D.sales_bank_txns()
    j26, _, _ = D.sales_journal()
    wuhan = [x for x in j26 if x["desc"] == f"收到货款 {D.BANK_TO_CCB}"]
    assert len(wuhan) == 5 and sum(x["lines"][0][1] for x in wuhan) == WUHAN_TOTAL
    close = {k: [t["balance"] for t in v if t["date"] <= "2026-12-31"][-1]
             for k, v in tx.items()}
    L = D.sales_ledger()
    assert L.bal("100202") == -4_510_900
    assert close["100202"] == L.bal("100202") + WUHAN_TOTAL - D.BANK_HIDDEN[2]
    assert close["100201"] == L.bal("100201") - WUHAN_TOTAL + D.BANK_UNBOOKED[2] + 200_000
    assert all(t["balance"] >= 0 for v in tx.values() for t in v)   # never overdrawn


def test_demo_bank_files_are_rebuilt_byte_for_byte(tmp_path, demo):
    again = D.build_files(str(tmp_path / "again"))
    for k in ("bank_boc", "bank_ccb"):
        with open(demo["files"][k], "rb") as a, open(again[k], "rb") as b:
            assert a.read() == b.read(), k


def test_both_formats_are_imported_and_mapped(demo):
    c, eid, s = demo["c"], demo["eid"], demo["ids"][D.SALES]
    accts = {a["account_number"]: a for a in bank.accounts(c, eid, s)}
    assert set(accts) == {BOC, CCB}
    assert accts[BOC]["ledger_code"] == "100201" and accts[CCB]["ledger_code"] == "100202"
    assert all("开户行与明细科目名称一致" in a["basis"] for a in accts.values())
    st = bank.statements(c, eid)
    assert dict(zip(st["account_number"], st["file_format"])) == {BOC: "excel", CCB: "xml"}
    assert dict(zip(st["account_number"], st["period_start"]))[BOC] == "2026-01-01"
    assert bank.status(c, eid) == {"files": 2, "accounts": 2, "txns": 95, "entities": 1}
    assert demo["res"]["p1"]["bank_accounts"] == 2


# ------------------------------------------------------------------ B-01..B-04
def test_statement_checks(rec):
    res = {(r["account_number"], r["check_id"]): r for r in rec["statement"]}
    b01 = res[(CCB, "B-01")]
    assert b01["status"] == tb_checks.FAILED and b01["difference"] == -380_000
    assert "2026-07-28" in b01["cause"] and "2026-08-21" in b01["cause"]
    assert res[(BOC, "B-01")]["status"] == tb_checks.PASSED
    # the XML has no printed period: its first transaction is on 28 Jan, opening agrees
    assert res[(CCB, "B-02")]["status"] == tb_checks.PASSED
    assert "与账面期初余额一致" in res[(CCB, "B-02")]["cause"]
    assert all(res[(a, k)]["status"] == tb_checks.PASSED
               for a in (BOC, CCB) for k in ("B-03", "B-04"))


# ------------------------------------------------------------------ X-12
def test_receipts_booked_to_the_wrong_account(rec):
    boc, ccb = _group(rec, "100201"), _group(rec, "100202")
    mb = [r for r in boc["rows"] if r["kind"] == "misposted_book"]
    mk = [r for r in ccb["rows"] if r["kind"] == "misposted_bank"]
    assert len(mb) == len(mk) == 5
    assert sum(r["amount"] for r in mb) == sum(r["amount"] for r in mk) == WUHAN_TOTAL
    assert {r["voucher_key"] for r in mb} == {r["voucher_key"] for r in mk}
    assert all(r["book_counterparty"] == D.BANK_TO_CCB for r in mb)


def test_third_party_receipt_payee_and_unbooked_items(rec):
    boc, ccb = _group(rec, "100201"), _group(rec, "100202")
    tp = [r for r in boc["rows"] if r["kind"] == "third_party"]
    assert len(tp) == 1 and tp[0]["bank_date"] == D.BANK_THIRD_PARTY[0]
    assert (tp[0]["book_counterparty"], tp[0]["bank_counterparty"]) == D.BANK_THIRD_PARTY[1:]
    py = [r for r in ccb["rows"] if r["kind"] == "payee"]
    assert len(py) == 1 and py[0]["bank_counterparty"] == D.BANK_PERSON[1]
    assert py[0]["book_counterparty"] == "常州远达配件有限公司"
    only = sorted(r["amount"] for r in boc["rows"] if r["kind"] == "bank_only")
    assert only == [-1_500_000, D.BANK_UNBOOKED[2], 1_500_000]
    out = [r for r in boc["rows"] if r["kind"] == "outstanding_out"]
    assert len(out) == 1 and out[0]["amount"] == -200_000
    assert (out[0]["book_date"], out[0]["bank_date"]) == ("2026-12-31", D.BANK_YEAR_END)
    assert not [r for g in rec["groups"] for r in g["rows"] if r["kind"] == "book_only"]


def test_balances_and_reconciliation(rec):
    boc, ccb = _group(rec, "100201"), _group(rec, "100202")
    assert (boc["bank_closing"], boc["book_closing"]) == (7_744_400, 15_290_500)
    assert (ccb["bank_closing"], ccb["book_closing"]) == (3_241_200, -4_510_900)
    r1, r2 = boc["recon"], ccb["recon"]
    assert r1["difference"] == 0 and r1["totals"]["less_bank"] == 200_000
    assert r1["totals"]["less_book"] == 1_500_000 and r1["totals"]["misposted"] == -WUHAN_TOTAL
    # the deleted row is the only thing left unexplained
    assert r2["difference"] == -380_000 and r2["totals"]["misposted"] == WUHAN_TOTAL
    b1, b2 = boc["results"][0], ccb["results"][0]
    assert b1["status"] == tb_checks.FAILED and "已逐项调节" in b1["cause"]
    assert b2["status"] == tb_checks.FAILED and "调节后仍差 -380,000.00" in b2["cause"]
    assert "B-01" in b2["cause"]


def test_fund_flow_prompts(rec, demo):
    fl = {f["rule"]: f for f in rec["flags"]}
    assert sorted(f["rule"] for f in rec["flags"]) == ["BF-01", "BF-02", "BF-03"]
    assert fl["BF-01"]["counterparty"] == D.BANK_PERSON[1] and fl["BF-01"]["booked"] == 1
    assert fl["BF-02"]["severity"] == "High" and "相隔 2 天" in fl["BF-02"]["message"]
    assert fl["BF-03"]["counterparty"] == D.BANK_UNBOOKED[1] and fl["BF-03"]["booked"] == 0
    stored = bank.flags(demo["c"], demo["eid"])
    assert len(stored) == 3 and stored["review_status"].isna().all()


def test_cross_document_overview_and_rerun(demo):
    c, eid = demo["c"], demo["eid"]
    x = next(r for r in intake.cross_document_checks(c, eid) if r["check_id"] == "X-12")
    assert x["status"] == tb_checks.FAILED
    df = planning.cross_results(c, eid)
    n = len(df[df["check_id"].isin(bank.CHECK_IDS)])
    planning.run_cross_checks(c, eid, "tester")              # re-run keeps X-12
    df2 = planning.cross_results(c, eid)
    assert len(df2[df2["check_id"].isin(bank.CHECK_IDS)]) == n
    assert set(df2[df2["check_id"].isin(bank.CHECK_IDS)]["check_id"]) == set(bank.CHECK_IDS)


def test_dashboard_items_and_metrics(demo):
    st = fieldwork.p1_status(demo["c"], demo["eid"])
    m = st["metrics"]
    assert (m["bank_accounts"], m["bank_txns"], m["bank_flags"], m["bank_flags_open"]) == \
        (2, 95, 3, 3)
    assert m["bank_issues"] >= 15
    bk = [i for i in st["open_items"] if i["area"] == "银行流水"]
    assert any(i["item"].startswith("X-12") and i["page"] == 9 for i in bk)
    assert any("资金流水提示" in i["item"] and i["priority"] == "High" for i in bk)
    assert all(i["area_en"] == "Bank statements" for i in bk)


# ------------------------------------------------------------------ links
def test_a_sample_shows_its_bank_line(demo):
    c, eid, s = demo["c"], demo["eid"], demo["ids"][D.SALES]
    pid = fieldwork.save_population(c, eid, s, "货币资金", "借方发生额", "分录行",
                                    ["closing", "negative", "out_of_period"], "tester",
                                    objective="测试银行收款的发生", test_type="细节测试",
                                    assertions=["发生"], mark_for_testing=True)
    act = db.active_materiality(c, eid)
    pipeline.run_sampling(c, eid, te=act["te"], run_by="tester")
    samples = db.read_table(c, "samples")
    samples = samples[samples["population_id"] == pid]
    got = bank.sample_rows(c, eid, samples)
    assert got and set(got) <= set(samples["transaction_hash"])
    kinds = {x["kind"] for rows in got.values() for x in rows}
    assert "match" in kinds and "misposted_bank" in kinds        # 武汉中瑞's receipts > TE
    assert "misposted_book" not in kinds
    third = next(x for rows in got.values() for x in rows if x["kind"] == "third_party")
    text = bank.evidence_text([third])
    assert D.BANK_THIRD_PARTY[2] in text and third["serial"] in text
    # booked to 中国银行, received by 建设银行: the sample shows the real bank line only
    mis = next(rows for rows in got.values() if rows[0]["kind"] == "misposted_bank")
    assert len(mis) == 1 and "建设银行" in mis[0]["label"]
    assert "凭证记入 100201" in bank.evidence_text(mis)


def test_workpaper_sheets_mask_account_numbers(demo):
    wb = load_workbook(io.BytesIO(build_workpaper(demo["c"], demo["eid"], "tester")))
    for name in ("银行流水核对", "银行存款余额调节表", "资金流水提示"):
        assert name in wb.sheetnames, name
    text = " ".join(str(v) for name in ("银行流水核对", "银行存款余额调节表", "资金流水提示")
                    for row in wb[name].iter_rows(values_only=True) for v in row if v)
    assert BOC_NO not in text and CCB_NO not in text and D.BANK_PERSON[2] not in text
    assert "调节后差额" in text and "-380000" in text.replace(",", "").replace(".0", "")


# ------------------------------------------------------------------ changes
def test_flag_review_survives_a_rerun(demo):
    c, eid = demo["c"], demo["eid"]
    k = bank.flags(c, eid).query("rule == 'BF-02'").iloc[0]["flag_key"]
    with pytest.raises(ValueError, match="处理说明"):
        bank.save_review(c, eid, k, "需追加审计程序", "", "tester")
    bank.save_review(c, eid, k, "需追加审计程序", "询问资金往来性质，取得合同", "tester")
    bank.run_check(c, eid, "tester")
    fl = bank.flags(c, eid)
    assert fl[fl["flag_key"] == k].iloc[0]["review_status"] == "需追加审计程序"
    st = fieldwork.p1_status(c, eid)["metrics"]
    assert st["bank_flags_open"] == 2


def test_remapping_an_account_reruns_x12(tmp_path, demo):
    path = str(tmp_path / "copy.db")
    src = sqlite3.connect(demo["path"])
    dst = sqlite3.connect(path)
    src.backup(dst)
    src.close()
    dst.close()
    c = db.connect(path)
    eid, s = demo["eid"], demo["ids"][D.SALES]
    bank.set_ledger(c, eid, s, CCB_NO, "100201", "tester")   # the number or its token    # both accounts on one ledger code
    r = bank.reconcile(c, eid, s)
    assert [g["code"] for g in r["groups"]] == ["100201"]
    g = r["groups"][0]
    assert g["bank_closing"] == 7_744_400 + 3_241_200
    assert not [x for x in g["rows"] if x["kind"].startswith("misposted")]
    assert [x["code"] for x in r["missing"]] == ["100202"]        # a balance, no statement
    log = c.execute("SELECT COUNT(*) FROM review_logs WHERE object_type='bank_accounts'"
                    ).fetchone()[0]
    assert log == 1
    # re-importing the same statement replaces it
    fid = c.execute("SELECT file_id FROM bank_statements WHERE account_number=? AND "
                    "is_current=1", (CCB,)).fetchone()[0]
    out = bank.import_statement(c, eid, s, fid, bank.read_xml(intake.file_content(c, fid)),
                                "xml", "tester")
    assert out["statements"][0]["replaced"] == 1
    assert bank.status(c, eid)["txns"] == 95
    c.close()


def test_a_foreign_currency_account_is_not_matched_to_rmb_books(tmp_path, demo):
    path = str(tmp_path / "copy_fx.db")
    src = sqlite3.connect(demo["path"])
    dst = sqlite3.connect(path)
    src.backup(dst)
    src.close()
    dst.close()
    c = db.connect(path)
    eid, s = demo["eid"], demo["ids"][D.SALES]
    c.execute("UPDATE bank_statements SET currency='USD' WHERE account_number=?", (CCB,))
    c.commit()
    assert bank.foreign({"currency": "USD"}) == "USD" and bank.foreign({"currency": "CNY"}) is None
    r = bank.reconcile(c, eid, s)
    assert [g["code"] for g in r["groups"]] == ["100201"] and not r["missing"]
    assert [a["account_number"] for a in r["foreign"]] == [CCB]
    assert any(x["check_id"] == "B-01" and x["status"] == "Failed" for x in r["statement"])
    res = bank.run_check(c, eid, "tester")
    fx = [x for x in res if x["field"] == "币种"]
    assert len(fx) == 1 and fx[0]["status"] == "Insufficient Data" and "USD" in fx[0]["cause"]
    c.close()


def test_journal_change_marks_x12_stale(tmp_path, demo):
    path = str(tmp_path / "copy2.db")
    src = sqlite3.connect(demo["path"])
    dst = sqlite3.connect(path)
    src.backup(dst)
    src.close()
    dst.close()
    c = db.connect(path)
    eid = demo["eid"]
    assert bank.stale(c, eid) == []
    c.execute("UPDATE journal_datasets SET confirmed_at='2999-01-01 00:00:00' WHERE "
              "is_current=1 AND doc_kind='本期序时账'")
    c.commit()
    assert bank.stale(c, eid) and "本期序时账" in bank.stale(c, eid)[0]
    c.close()


# ------------------------------------------------------------------ migration
def test_v4_3_database_gets_the_bank_tables(tmp_path):
    path = str(tmp_path / "v43.db")
    here = os.path.dirname(__file__)
    with open(os.path.join(here, "fixtures", "auditscope_v4_3.sql"), encoding="utf-8") as f:
        sql = f.read()
    assert "einvoices" in sql and "bank_txns" not in sql
    raw = sqlite3.connect(path)
    raw.executescript(sql)
    raw.close()
    db.init_db(path)
    db.init_db(path)                                         # idempotent
    c = db.connect(path)
    tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"bank_statements", "bank_txns", "bank_accounts", "bank_flags"} <= tables
    eid = intake.engagement_id(c)
    assert c.execute("SELECT COUNT(*) FROM einvoices").fetchone()[0] == 1       # kept
    assert c.execute("SELECT COUNT(*) FROM cross_check_results").fetchone()[0] == 2
    assert bank.status(c, eid) == {"files": 0, "accounts": 0, "txns": 0, "entities": 0}
    assert bank.run_check(c, eid, "tester") == []
    m = fieldwork.p1_status(c, eid)["metrics"]
    assert m["bank_accounts"] == 0 and m["bank_flags"] == 0
    x = next(r for r in intake.cross_document_checks(c, eid) if r["check_id"] == "X-12")
    assert x["status"] == tb_checks.INSUFFICIENT and "银行流水" in x["cause"]
    assert pipeline is not None
    c.close()
