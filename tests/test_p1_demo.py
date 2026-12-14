"""
V4 P1 on the 华辰科技集团 demo: journal import and X-02, journal-entry flags,
cross-document checks, FX, analytics, risks, CSA 1401 scope decisions,
populations and sampling, PBC requests, misstatements and the working paper.
Every assertion is a figure planted in demo_cn (see demo_cn.EXPECTED).
"""
import io

import pytest
from openpyxl import load_workbook

import db
import demo_cn as D
import fieldwork
import intake
import pipeline
import planning
from engines import tb_checks
from workpaper import build_workpaper


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("p1")
    files = D.build_files(str(tmp / "files"))
    path = str(tmp / "demo.db")
    db.init_db(path)
    c = db.connect(path)
    res = D.import_demo(c, "tester", files, with_p2=False)
    eid = res["engagement_id"]
    ids = {e["entity_name"]: e["entity_id"] for e in intake.entities(c, eid)}
    yield {"c": c, "eid": eid, "ids": ids, "res": res, "path": path}
    c.close()


def _rows(df, check_id, status=None):
    d = df[df["check_id"] == check_id]
    return d[d["status"] == status] if status else d


# ------------------------------------------------------------------ module 9 / X-02
def test_journal_versions_and_line_provenance(demo):
    c, eid, sales = demo["c"], demo["eid"], demo["ids"][D.SALES]
    ds = fieldwork.journal_datasets(c, eid)
    cur = ds[(ds["doc_kind"] == "本期序时账") & (ds["is_current"] == 1)].iloc[0]
    assert cur["entity_id"] == sales and cur["n_vouchers"] == 203
    assert cur["total_debit"] == pytest.approx(cur["total_credit"])
    sub = ds[ds["doc_kind"] == "期后序时账"].iloc[0]
    assert sub["n_vouchers"] == 3
    lines = fieldwork.journal_lines(c, int(cur["jds_id"]))
    # date and voucher number are printed on the first line of a voucher only
    v = [x for x in lines if x["voucher_key"] == "2026-12 记-6"]
    assert len(v) >= 2 and {x["voucher_date"] for x in v} == {"2026-12-27"}
    assert all(x["source_row"] for x in lines)                   # file row kept
    assert len({x["source_row"] for x in lines}) == len(lines)
    assert all(x["fs_line"] for x in lines if x["account_code"].startswith("6001"))


def test_missing_voucher_gap_and_x02_difference(demo):
    j = planning.cross_results(demo["c"], demo["eid"], "journal")
    j02 = _rows(j, "J-02", tb_checks.WARNING)
    assert len(j02) and any("2026-10" in (x or "") for x in j02["cause"])
    j06 = _rows(j, "J-06", tb_checks.FAILED).set_index("account_code")
    assert j06.loc["1122", "difference"] == pytest.approx(-D.JOURNAL_MISSING)
    assert j06.loc["6001", "difference"] == pytest.approx(-D.JOURNAL_MISSING)
    x02 = next(x for x in intake.cross_document_checks(demo["c"], demo["eid"])
               if x["check_id"] == "X-02")
    assert x02["status"] == tb_checks.FAILED


def test_reconciliation_rows_by_first_level_account(demo):
    c, eid = demo["c"], demo["eid"]
    jds = fieldwork.current_journal(c, eid, demo["ids"][D.SALES])
    rec = fieldwork.reconciliation(c, eid, jds)
    bad = {r["account_code"] for r in rec["rows"] if not r["ok"]}
    assert bad == {"1122", "6001"}
    assert rec["tolerance"] == 100           # TB in 万元: rounding tolerance 100 元


# ------------------------------------------------------------------ 10.2 JE flags
def test_planted_journal_entries_are_flagged(demo):
    fl = fieldwork.je_flags(demo["c"], demo["eid"])
    got = {(r.rule, r.voucher_key) for r in fl.itertuples()}
    assert {("JE-01", "2026-12 记-6"), ("JE-02", "2026-12 记-6"),
            ("JE-03", "2026-12 记-6"), ("JE-04", "2026-12 记-6"),
            ("JE-07", "2026-12 记-13"), ("JE-08", "2026-12 记-13"),
            ("JE-06", "2026-07 记-1"), ("JE-13", "2026-08 记-6"),
            ("JE-10", "2026-11 记-8")} <= got
    je11 = fl[fl["rule"] == "JE-11"]
    assert len(je11) == 1 and "23 笔" in je11.iloc[0]["message"]
    # one flag per voucher and rule, on the voucher's largest line (JE-14 flags
    # lines: each claim in a monthly expense voucher is its own amount)
    assert not fl[fl["rule"] != "JE-14"].duplicated(["rule", "voucher_key"]).any()


def test_je_review_needs_a_note_and_survives_a_rerun(demo):
    c, eid, sales = demo["c"], demo["eid"], demo["ids"][D.SALES]
    fl = fieldwork.je_flags(c, eid)
    key = fl[fl["rule"] == "JE-13"].iloc[0]["flag_key"]
    with pytest.raises(ValueError):
        fieldwork.save_je_review(c, eid, key, "已解释，无需追加程序", "", "tester")
    fieldwork.save_je_review(c, eid, key, "已记录为错报", "重复入账，已提请调整", "tester")
    fieldwork.run_je_flags(c, eid, sales, "tester")
    again = fieldwork.je_flags(c, eid)
    assert again.set_index("flag_key").loc[key, "review_status"] == "已记录为错报"


# ------------------------------------------------------------------ module 2 cross checks
def test_cross_document_checks_find_the_planted_differences(demo):
    x = planning.cross_results(demo["c"], demo["eid"])
    x01 = set(_rows(x, "X-01", tb_checks.FAILED)["account_code"])
    assert x01 == {"货币资金", "应收账款", "应付账款"}
    x03 = _rows(x, "X-03", tb_checks.FAILED)
    diffs = dict(zip(x03["account_code"], x03["difference"]))
    assert diffs["1122 [北京星衡信息技术有限公司]"] == pytest.approx(200_000)
    assert diffs["1122 [深圳拓维电子有限公司]"] == pytest.approx(1_500_000)
    x04f = _rows(x, "X-04", tb_checks.FAILED)
    assert list(x04f["difference"]) == [pytest.approx(200_000)]
    x04w = _rows(x, "X-04", tb_checks.WARNING)
    assert len(x04w) == 1 and "需人工核对" in x04w.iloc[0]["cause"]
    x05 = _rows(x, "X-05")
    assert set(x05["status"]) == {tb_checks.WARNING}
    assert "期初未分配利润" in " ".join(x05["cause"])


def test_cross_check_followup_is_kept(demo):
    c, eid = demo["c"], demo["eid"]
    row = _rows(planning.cross_results(c, eid), "X-04", tb_checks.FAILED).iloc[0]
    intake.save_followup(c, eid, row["item_key"], "12月31日在途款", "已检查期后到账",
                         "已解决", "tester")
    planning.run_cross_checks(c, eid, "tester")
    row2 = _rows(planning.cross_results(c, eid), "X-04", tb_checks.FAILED).iloc[0]
    assert row2["follow_up_status"] == "已解决"


# ------------------------------------------------------------------ module 3 FX
def test_translation_follows_cas19(demo):
    c, eid, hk = demo["c"], demo["eid"], demo["ids"][D.HK]
    st, basis = intake.statements_cny(c, eid, next(
        e for e in intake.entities(c, eid) if e["entity_id"] == hk))
    assert basis == "translated"
    fx = st["fx"]
    assert fx["net_profit_cny"] == pytest.approx(fx["net_profit_fc"] * D.HK_RATES["average"],
                                                 abs=0.01)
    t = st["totals"]
    assert t["资产总计"] == pytest.approx(t["负债和所有者权益总计"], abs=0.01)


def test_fx_rates_need_a_source(demo):
    with pytest.raises(ValueError):
        planning.save_fx(demo["c"], demo["eid"], demo["ids"][D.HK], closing=0.9,
                         average=0.9, historical=0.9, opening_rate=None,
                         opening_re_cny=None, source=" ", by="tester")


# ------------------------------------------------------------------ module 4 analytics
def test_analytics_compare_with_prior_and_say_what_is_missing(demo):
    c, eid = demo["c"], demo["eid"]
    out = planning.run_analytics(c, eid, "tester")
    assert out["findings"] and all(i["item_key"] and i["detail"] for i in out["findings"])
    assert len(planning.get_setting(c, eid, "analytics_findings")["items"]) == \
        len(out["findings"])
    a = planning.entity_analysis(c, eid, demo["ids"][D.PARENT])
    assert a["comparisons"] and "上期" in a["basis"]
    g = planning.group_analysis(c, eid)
    # the 2025 TBs are post-closing (no P&L): the income statement is not compared and
    # balance-sheet lines fall back to the opening balances, saying so
    assert all(r["comparative"] is None for r in g["comparisons"] if r["statement"] == "IS")
    assert {r["basis"] for r in g["comparisons"] if r["statement"] == "BS"} == \
        {"期初余额（上期期末）"}
    assert any(i["item"] == "集团层面同比" for i in g["insufficient"])


# ------------------------------------------------------------------ module 6 risks
def test_csa1141_presumptions_are_recorded_and_override_cannot_be_closed(demo):
    c, eid = demo["c"], demo["eid"]
    assert planning.presumption_status(c, eid) == []
    rk = planning.risks(c, eid)
    pres = rk[rk["source"] == "第1141号"]
    assert len(pres) == 2 and set(pres["is_significant"]) == {1} and set(pres["is_fraud"]) == {1}
    ov = planning._records(pres[pres["kind"].str.contains("凌驾")])[0]
    with pytest.raises(ValueError):
        planning.save_risk(c, eid, {**ov, "status": "已关闭"}, "tester",
                           risk_id=int(ov["risk_id"]))


def test_rebutting_revenue_presumption_needs_reasons(demo):
    c, eid = demo["c"], demo["eid"]
    rk = planning.risks(c, eid)
    rev = planning._records(rk[rk["kind"].str.contains("收入确认")])[0]
    with pytest.raises(ValueError):
        planning.save_risk(c, eid, {**rev, "rebutted": True, "rebuttal_reason": ""},
                           "tester", risk_id=int(rev["risk_id"]))


def test_prompt_to_risk_and_dismissal(demo):
    c, eid = demo["c"], demo["eid"]
    ps = [p for p in planning.risk_prompts(c, eid) if p["state"] == "待判断"]
    assert len(ps) >= 2
    with pytest.raises(ValueError):
        planning.dismiss_prompt(c, eid, ps[0]["key"], "", "tester")
    planning.dismiss_prompt(c, eid, ps[0]["key"], "已在期后收回", "tester")
    p = ps[1]
    planning.save_risk(c, eid, {"level": "认定层次", "kind": "一般风险", "title": p["title"],
                                "entity_id": p["entity_id"], "fs_line": p["fs_line"],
                                "assertions": p["assertions"], "source": p["source"],
                                "prompt_key": p["key"], "status": "待评估"}, "tester")
    st = {x["key"]: x["state"] for x in planning.risk_prompts(c, eid)}
    assert st[ps[0]["key"]] == "已忽略" and st[p["key"]] == "已转为风险"


# ------------------------------------------------------------------ module 7 CSA 1401
def test_scope_decision_rules_and_versions(demo):
    c, eid = demo["c"], demo["eid"]
    ov = planning.scoping_overview(c, eid)
    parent = next(r for r in ov["rows"] if r["pointer"])
    cid = parent["component_id"]
    pm = db.active_materiality(c, eid)["pm"]
    base = {"financial_significance": True, "risk_significance": False,
            "work_type": "对组成部分财务信息执行审计（使用组成部分重要性）",
            "component_materiality": pm * 0.6, "rationale": "收入占比较高"}
    with pytest.raises(ValueError):
        planning.save_decision(c, eid, cid, {**base, "rationale": ""}, "tester")
    with pytest.raises(ValueError):
        planning.save_decision(c, eid, cid, {**base, "component_materiality": pm * 2},
                               "tester")
    planning.save_decision(c, eid, cid, base, "tester")
    with pytest.raises(ValueError):                         # change needs a reason
        planning.save_decision(c, eid, cid, {**base, "rationale": "改"}, "tester")
    planning.save_decision(c, eid, cid, {**base, "change_reason": "更新版余额表"}, "tester")
    h = planning.decision_history(c, eid)
    mine = h[h["component_name"] == parent["component"]]
    assert sorted(mine["version_no"]) == [1, 2] and mine["is_current"].sum() == 1
    cov = planning.scope_coverage(c, eid)
    assert parent["component"] not in cov["undecided"]


# ------------------------------------------------------------------ 10.1 populations
def test_population_is_reconciled_before_sampling(demo):
    c, eid, sales = demo["c"], demo["eid"], demo["ids"][D.SALES]
    pv = fieldwork.population_preview(c, eid, sales, "营业收入", "贷方发生额", "分录行",
                                      ["closing", "negative", "out_of_period"])
    assert pv["completeness_status"] == "存在差异"
    assert pv["tb_amount"] - pv["amount"] == pytest.approx(D.JOURNAL_MISSING)
    pid = fieldwork.save_population(c, eid, sales, "营业收入", "贷方发生额", "分录行",
                                    ["closing", "negative", "out_of_period"], "tester",
                                    objective="测试收入的发生", test_type="细节测试",
                                    assertions=["发生"], mark_for_testing=True)
    tx = c.execute("SELECT COUNT(*), SUM(amount) FROM transactions WHERE population_id=?",
                   (pid,)).fetchone()
    assert tx[0] == pv["n"] and tx[1] == pytest.approx(pv["amount"])
    act = db.active_materiality(c, eid)
    pipeline.run_sampling(c, eid, te=act["te"], run_by="tester")
    s = c.execute("SELECT sample_type, selection_kind FROM samples WHERE population_id=?",
                  (pid,)).fetchall()
    assert s and {k for _, k in s} <= {"选取特定项目（非审计抽样）", "非统计抽样",
                                        "统计抽样（货币单元抽样）"}
    assert any(t == "Target" and k.startswith("选取特定项目") for t, k in s)


def test_population_needs_scoping_data_to_mark_for_testing(demo):
    c, eid = demo["c"], demo["eid"]
    with pytest.raises(ValueError):
        fieldwork.save_population(c, eid, demo["ids"][D.SALES], "不存在的项目", "贷方发生额",
                                  "分录行", [], "tester", objective="x",
                                  test_type="细节测试", assertions=[], mark_for_testing=True)


# ------------------------------------------------------------------ module 8 PBC
def test_pbc_suggestions_have_reasons_and_requests_keep_a_log(demo):
    c, eid = demo["c"], demo["eid"]
    sug = planning.pbc_suggestions(c, eid)
    assert sug and all(s["reason"] for s in sug)
    assert any("X-04" in s["reason"] or "内部往来" in s["reason"] for s in sug)
    ids = planning.add_pbc(c, eid, sug[:2], "tester", "2027-01-20", "财务经理")
    assert ids == ["PBC-001", "PBC-002"]
    assert not {(s["entity"], s["item"]) for s in planning.pbc_suggestions(c, eid)} & \
        {(s["entity"], s["item"]) for s in sug[:2]}                # not suggested twice
    planning.update_pbc(c, eid, "PBC-001", "tester", status="已发送", note="邮件发送")
    planning.update_pbc(c, eid, "PBC-001", "tester", status="已收到", note="已收到扫描件")
    row = planning.pbc_requests(c, eid).set_index("request_id").loc["PBC-001"]
    assert row["status"] == "已收到" and row["follow_up"].count("\n") == 1
    wb = load_workbook(io.BytesIO(planning.pbc_excel(c, eid, bilingual=True)))
    head = [x.value for x in wb.active[1]]
    assert any("Request" in (h or "") or "/" in (h or "") for h in head)


# ------------------------------------------------------------------ module 12
def test_misstatement_summary_and_adjusted_tb(demo):
    c, eid, sales = demo["c"], demo["eid"], demo["ids"][D.SALES]
    items = {m["mis_no"]: m for m in fieldwork.misstatement_items(c, eid)}
    assert items["AJE-001"]["status"] == "未更正"
    assert items["AJE-001"]["effects"]["pl_before_tax"] == pytest.approx(
        -(D.CUTOFF_SALE - D.CUTOFF_COST))
    s = fieldwork.misstatement_summary(c, eid)
    assert s["net_pl"] == pytest.approx(-(D.CUTOFF_SALE - D.CUTOFF_COST))
    assert "DIS-001" in s["disclosure"] and any("DIS-001" in w for w in s["warnings"])
    before = {x["account_code"]: x["closing_net"]
              for x in intake.lines(c, intake.current_dataset_id(c, eid, sales))}
    atb = {r["account_code"]: r for r in fieldwork.adjusted_tb(c, eid, sales)}
    after = {x["account_code"]: x["closing_net"]
             for x in intake.lines(c, intake.current_dataset_id(c, eid, sales))}
    assert before == after                                 # client TB never changed
    moved = [r for r in atb.values() if abs(r["corrected_adj"]) > 0.005]
    assert moved and all(r["adjusted"] == pytest.approx(r["client"] + r["corrected_adj"])
                         for r in moved)
    assert any(abs(r["uncorrected"]) > 0.005 for r in atb.values())


def test_reviewer_cannot_review_own_misstatement(demo):
    c, eid = demo["c"], demo["eid"]
    m = fieldwork.misstatement_items(c, eid)[0]
    with pytest.raises(ValueError):
        fieldwork.review_misstatement(c, eid, m["mis_id"], "已复核", m["created_by"])
    fieldwork.review_misstatement(c, eid, m["mis_id"], "已复核", "reviewer")


def test_unbalanced_adjusting_entry_is_rejected(demo):
    c, eid, sales = demo["c"], demo["eid"], demo["ids"][D.SALES]
    with pytest.raises(ValueError):
        fieldwork.save_misstatement(c, eid, {"entity_id": sales, "type": "事实错报",
                                             "kind": "审计调整分录", "description": "x",
                                             "status": "未更正"},
                                    [{"account_code": "1122", "debit": 100, "credit": 0},
                                     {"account_code": "6001", "debit": 0, "credit": 90}],
                                    "tester")


# ------------------------------------------------------------------ dashboard / WP
def test_dashboard_status_and_workpaper_sheets(demo):
    c, eid = demo["c"], demo["eid"]
    st = fieldwork.p1_status(c, eid)
    m = st["metrics"]
    assert m["entities_with_journal"] == 1 and m["je_flags"] >= 10
    assert m["uncorrected"] == 2
    assert {i["page"] for i in st["open_items"]} >= {2, 9, 12}
    for i in st["open_items"]:                                # English screen text
        assert i["item_en"] and i["area_en"] and i["area_en"].isascii(), i
    wb = load_workbook(io.BytesIO(build_workpaper(c, eid)))
    for name in ("跨资料勾稽", "初步分析", "风险评估", "集团审计范围", "客户资料清单", "序时账",
                 "抽样总体", "分录测试", "AJE审计调整分录", "错报汇总SUM", "调整后余额表",
                 "未结事项"):
        assert name in wb.sheetnames
        assert str(wb[name]["A1"].value).startswith("底稿状态：草稿")


# ------------------------------------------------------------------ migration
def test_v4_0_database_gets_p1_tables_and_columns(tmp_path):
    import os
    import sqlite3
    path = str(tmp_path / "v40.db")
    here = os.path.dirname(__file__)
    with open(os.path.join(here, "fixtures", "auditscope_v4_0.sql"), encoding="utf-8") as f:
        sql = f.read()
    raw = sqlite3.connect(path)
    raw.executescript(sql)
    raw.close()
    db.init_db(path)
    db.init_db(path)                                         # idempotent
    c = db.connect(path)
    tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"engagement_settings", "fx_rates", "cross_check_results", "journal_datasets",
            "journal_lines", "je_flags", "je_flag_reviews", "populations",
            "analytics_followups", "entity_understanding", "risks", "scoping_decisions",
            "component_auditors", "pbc_requests", "misstatements",
            "misstatement_lines"} <= tables
    assert {"population_id", "selection_kind"} <= {
        r[1] for r in c.execute("PRAGMA table_info(samples)")}
    assert {"source", "journal_line_id", "population_id", "description"} <= {
        r[1] for r in c.execute("PRAGMA table_info(transactions)")}
    assert c.execute("SELECT COUNT(*) FROM samples").fetchone()[0] == 1   # data kept
    eid = intake.engagement_id(c)
    assert fieldwork.p1_status(c, eid)["metrics"]["risks"] == 0           # services run
    assert planning.presumption_status(c, eid)
    c.close()
