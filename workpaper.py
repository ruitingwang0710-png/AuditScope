"""
workpaper.py - Excel working-paper export (V3)
==============================================
Builds one .xlsx working paper for an engagement from the SQLite database:

  Cover          engagement, active materiality, key figures, sign-off block
  Status         workflow stages and the open-items list (as on the dashboard)
  Materiality    every version (active one marked) with who created it
  Component scope / Account scope
  Scoping runs   each scoping run and the materiality version it used
  Samples        each sample with a WP reference, the underlying document,
                 selection reason, testing and reuse status
  Evidence       the evidence_tests log
  Red flags      alerts with their review status and rationale
  Transaction links  fuzzy-match decisions
  ML anomalies   Isolation Forest ranking with reasons (when the model ran)
  MUS evaluation  per-account MUS plan and UML vs TE (when MUS was used)
  Audit adjustments  recorded adjustments and the materiality version applying them
  Sampling runs  history of sampling runs and their parameters
  Review log     every review decision (who / when / from / to / why)

V4 adds Chinese sheets after the intake sheets, each marked 底稿状态：草稿 until
reviewed: 跨资料勾稽, 合并抵销分析 and 合并六层数据 (V4.2, when the client's
consolidation data is imported), 初步分析, 风险评估, 了解被审计单位, 集团审计范围,
组成部分重要性, 组成部分注册会计师, 客户资料清单, 序时账, 抽样总体, 分录测试,
首位数字检验 and 收入与发票核对 (V4.3), AJE审计调整分录, RJE重分类分录, 错报汇总SUM, 调整后余额表, 未结事项.

    python pipeline.py --export auditscope_wp.xlsx
"""
from __future__ import annotations

import io
from datetime import datetime

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

import db
import pipeline
from engines import evaluate_mus, merge_reviews, review_summary
from engines.safe_export import text_only

HEADER_FILL = PatternFill("solid", fgColor="1F4E79")
HEADER_FONT = Font(bold=True, color="FFFFFF")
TITLE_FONT = Font(bold=True, size=14, color="1F4E79")
LABEL_FONT = Font(bold=True)
THIN = Side(style="thin", color="BFBFBF")
BOX = Border(top=THIN, bottom=THIN, left=THIN, right=THIN)
AMOUNT_COLS = {"revenue", "pbt", "assets", "liabilities", "prior_year_adjustment",
               "balance", "movement", "amount", "benchmark_amount", "pm", "te", "sad",
               "book_value", "interval", "projected_misstatement",
               "upper_misstatement_limit", "audited_amount", "expected", "actual",
               "difference", "total_debit", "total_credit", "excluded_amount", "tb_amount",
               "debit", "credit", "client", "corrected_adj", "adjusted", "uncorrected",
               "pl_before_tax", "disclosure_amount", "component_materiality",
               "component_te", "reporting_threshold", "raw", "audit_adj", "pre_elim",
               "consol_adj", "elim", "consolidated", "invoice_ex_tax",
               "invoice_tax", "invoice_inc_tax"}
PCT_COLS = {"percentage", "te_percentage", "sad_percentage", "progress"}
WRAP_COLS = {"scope_reason", "testing_reason", "selection_reason", "reuse_reason",
             "description", "recommended_action", "review_note", "note", "cause",
             "message", "content", "rationale", "follow_up", "completeness_note", "reason",
             "说明"}
DISCLAIMER = ("Educational prototype using simulated data and general audit concepts. "
              "Not an audit opinion or firm methodology.")


# ----------------------------------------------------------------- summary
def engagement_summary(con, eid: int) -> dict:
    """Key figures shared by the summary page and the cover sheet."""
    comp = db.read_table(con, "components")
    acc = db.read_table(con, "accounts")
    samples = db.read_table(con, "samples")
    alerts = db.read_alerts(con, eid)
    reviews = db.read_alert_reviews(con, eid)
    rs = review_summary(alerts, reviews)
    st = samples["sample_type"] if len(samples) else pd.Series(dtype=str)
    reuse = samples["reuse_status"] if "reuse_status" in samples else pd.Series(dtype=str)
    return {
        "components": len(comp),
        "full_scope_components": int((comp.get("scope_decision") == "Full Scope").sum())
        if len(comp) else 0,
        "accounts": len(acc),
        "accounts_requiring_testing": int((acc.get("testing_required") == 1).sum())
        if len(acc) else 0,
        "target_samples": int((st == "Target").sum()),
        "nss_samples": int((st == "NSS").sum()),
        "reusable": int((reuse == "Reusable").sum()),
        "partially_reusable": int((reuse == "Partially reusable").sum()),
        "alerts": len(alerts),
        "high_alerts": sum(a["severity"] == "High" for a in alerts),
        "alerts_outstanding": rs["Outstanding"],
        "alerts_cleared": rs["Cleared"],
        "alerts_escalated": rs["Escalated"],
    }


# ----------------------------------------------------------------- sheets
def _write_table(ws, df: pd.DataFrame, start_row: int = 1) -> None:
    cols = list(df.columns)
    for j, c in enumerate(cols, 1):
        cell = ws.cell(row=start_row, column=j, value=c.replace("_", " "))
        cell.fill, cell.font, cell.border = HEADER_FILL, HEADER_FONT, BOX
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    for i, row in enumerate(df.itertuples(index=False), start_row + 1):
        for j, v in enumerate(row, 1):
            if v is not None and isinstance(v, float) and v != v:
                v = None
            cell = ws.cell(row=i, column=j, value=v)
            cell.border = BOX
            name = cols[j - 1]
            if name in AMOUNT_COLS:
                cell.number_format = "#,##0.00"
            elif name in PCT_COLS:
                cell.number_format = "0.0%"
            elif name == "contribution_pct":
                cell.number_format = '0.0"%"'
            if name in WRAP_COLS:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
            else:
                cell.alignment = Alignment(vertical="top")
    for j, c in enumerate(cols, 1):
        longest = max([len(str(c))] + [len(str(v)) for v in df[c].head(200)
                                       if v is not None])
        width = 60 if c in WRAP_COLS else min(max(10, longest + 2), 40)
        ws.column_dimensions[get_column_letter(j)].width = width
    ws.freeze_panes = ws.cell(row=start_row + 1, column=1)
    if len(df):
        ws.auto_filter.ref = (f"A{start_row}:{get_column_letter(len(cols))}"
                              f"{start_row + len(df)}")


def _sheet(wb, title: str, df: pd.DataFrame, note: str | None = None) -> None:
    ws = wb.create_sheet(title)
    row = 1
    if note:
        ws.cell(row=1, column=1, value=note).font = Font(italic=True, color="595959")
        row = 3
    _write_table(ws, df, start_row=row)


def _status(wb, dash: dict) -> None:
    """Workflow stages, then the open-items list, on one sheet."""
    ws = wb.create_sheet("Status")
    ws.cell(row=1, column=1, value=(
        f"Overall progress {dash['progress']:.0%}. Stages and open items as on the "
        f"AuditScope dashboard; 'app page' is where each item is resolved.")
    ).font = Font(italic=True, color="595959")
    stages = pd.DataFrame(dash["stages"])[["stage", "status", "detail", "progress",
                                           "page"]].rename(columns={"page": "app_page"})
    _write_table(ws, stages, start_row=3)
    row = 3 + len(stages) + 3
    ws.cell(row=row - 1, column=1, value="Open items").font = Font(
        bold=True, color="1F4E79", size=12)
    items = (pd.DataFrame(dash["open_items"]) if dash["open_items"] else
             pd.DataFrame([{"area": "-", "priority": "-", "item": "No open items",
                            "page": None}]))
    _write_table(ws, items[["area", "priority", "item", "page"]]
                 .rename(columns={"page": "app_page"}), start_row=row)
    ws.freeze_panes = None
    ws.auto_filter.ref = None
    for col, width in zip("ABCDE", (18, 16, 90, 10, 10)):
        ws.column_dimensions[col].width = width


def _cover(wb, con, eid: int, s: dict, generated_by: str | None = None,
           dash: dict | None = None) -> None:
    ws = wb.active
    ws.title = "Cover"
    eng = db.read_table(con, "engagements")
    e = eng[eng["engagement_id"] == eid].iloc[0].to_dict() if len(eng) else {}
    act = db.active_materiality(con, eid) or {}
    ws["A1"] = "AuditScope - Audit Working Paper"
    ws["A1"].font = TITLE_FONT
    ws["A2"] = DISCLAIMER
    ws["A2"].font = Font(italic=True, color="595959")
    rows = [
        ("Engagement", None),
        ("Group", e.get("group_name")), ("Financial year", e.get("financial_year")),
        ("Currency", e.get("currency")), ("Industry", e.get("industry")),
        ("Engagement risk", e.get("risk_level")),
        ("Generated", datetime.now().strftime("%Y-%m-%d %H:%M")),
        ("Generated by", generated_by or "-"),
        ("Status", "草稿 Draft - 未经复核 not reviewed"),
        (None, None),
        ("Active materiality", None),
        ("Benchmark", f"{act.get('benchmark_type', '')} "
                      f"{act.get('benchmark_amount', 0):,.0f}" if act else None),
        ("PM", act.get("pm")), ("TE (performance)", act.get("te")),
        ("SAD (clearly trivial)", act.get("sad")),
        ("Revision", act.get("reason_for_revision")),
        (None, None),
        ("Key figures", None),
        ("Full-scope components", f"{s['full_scope_components']} of {s['components']}"),
        ("Accounts requiring testing", f"{s['accounts_requiring_testing']} of {s['accounts']}"),
        ("Target / NSS samples", f"{s['target_samples']} / {s['nss_samples']}"),
        ("Evidence reusable / partially", f"{s['reusable']} / {s['partially_reusable']}"),
        ("Red-flag alerts (High)", f"{s['alerts']} ({s['high_alerts']})"),
        ("Alerts outstanding / cleared / escalated",
         f"{s['alerts_outstanding']} / {s['alerts_cleared']} / {s['alerts_escalated']}"),
        ("Overall progress", f"{dash['progress']:.0%}" if dash else "-"),
        ("Open items (High)",
         f"{len(dash['open_items'])} "
         f"({sum(i['priority'] == 'High' for i in dash['open_items'])})"
         if dash else "-"),
        (None, None),
        ("Sign-off", None),
        ("Prepared by", e.get("prepared_by")), ("Date", ""),
        ("Reviewed by", e.get("reviewed_by")), ("Date", ""),
    ]
    for i, (label, value) in enumerate(rows, 4):
        if label is None:
            continue
        a = ws.cell(row=i, column=1, value=label)
        if value is None:
            a.font = Font(bold=True, color="1F4E79", size=12)
            continue
        a.font = LABEL_FONT
        b = ws.cell(row=i, column=2, value=value)
        b.border = BOX
        if label in ("PM", "TE (performance)", "SAD (clearly trivial)"):
            b.number_format = "#,##0"
    ws.column_dimensions["A"].width = 40
    ws.column_dimensions["B"].width = 45


def _intake_sheets(wb, con, eid: int) -> None:
    """Trial-balance versions, checks, mappings and the pre-elimination sum (pages 1-3)."""
    import intake
    ds = intake.datasets(con, eid)
    if not len(ds):
        return
    _sheet(wb, "数据版本", ds.drop(columns=["entity_id"]),
           "每次导入形成一个数据版本；is_current = 1 为当前使用的版本，旧版本保留。")
    vt = intake.validation_table(con, eid, current_only=False)
    _sheet(wb, "科目余额表校验", vt.drop(columns=["result_id", "item_key"]),
           "Passed 仅表示数据勾稽一致，不代表数据真实、完整或不存在错报。")
    maps = []
    for e in intake.entities(con, eid):
        m = intake.mapping_table(con, eid, e["entity_id"])
        if len(m):
            maps.append(m.assign(entity=e["entity_name"]))
    if maps:
        mdf = pd.concat(maps, ignore_index=True)
        _sheet(wb, "科目映射", mdf[["entity"] + [c for c in mdf.columns if c != "entity"]],
               "status：Suggested = 系统建议（未确认）；Confirmed = 审计人员已确认。")
    agg = intake.group_aggregate(con, eid)
    if agg["rows"]:
        _sheet(wb, "集团汇总（抵销前）", pd.DataFrame(agg["rows"]),
               agg["basis"] + "；" + "；".join(f"{f['entity']}：{f['message']}"
                                              for f in agg["flags"]))


DRAFT = "底稿状态：草稿（未经复核）。"


def _p1_sheets(wb, con, eid: int) -> None:
    """Planning and fieldwork sheets (spec section 13); each is a draft until reviewed."""
    import json

    import fieldwork
    import planning

    if not intake_entities(con, eid):      # legacy CSV engagement: nothing to show
        return

    def sheet(title, df, note, cols=None, names=None):
        if df is None or not len(df):
            return
        d = df[[c for c in cols if c in df.columns]] if cols else df
        _sheet(wb, title, d.rename(columns=names or {}), DRAFT + note)

    def joined(v):
        return "、".join(json.loads(v or "[]")) if isinstance(v, str) else v

    x = planning.cross_results(con, eid)
    j = planning.cross_results(con, eid, "journal")
    xr = pd.concat([d for d in (x, j) if len(d)], ignore_index=True) if len(x) or len(j) \
        else None
    sheet("跨资料勾稽", xr, "差异是向客户询问的事项，不是结论；Passed 不代表不存在错报。",
          ["check_id", "check_name", "entity_name", "status", "account_code", "field",
           "method", "expected", "actual", "difference", "source_ref", "cause",
           "mgmt_explanation", "auditor_response", "follow_up_status", "run_by", "run_at"])

    import consol                       # V4.2: the client's consolidation, checked
    if consol.current(con, eid, "entries") is not None:
        sheet("合并抵销分析", pd.DataFrame(consol.elimination_analysis(con, eid)["rows"]),
              "X-10：按客户资料计算的参考金额与客户分录比较。参考金额为简化计算（如少数股东权益未考虑"
              "购买日公允价值调整），是向客户询问的依据，不是审计结论。",
              ["item", "who", "line", "basis", "expected", "client", "difference", "status",
               "cause"])
    if any(v["imported"] for v in consol.status(con, eid).values()):
        lay = consol.layers(con, eid)
        sheet("合并六层数据", pd.DataFrame(lay["rows"]),
              "raw ① 单体原始数；audit_adj ② 已更正的审计调整；pre_elim ③ 抵销前汇总数；consol_adj "
              "④ 合并调整；elim ⑤ 合并抵销；consolidated ⑥ 按客户分录重算的合并数（不是系统编制的合并"
              "财务报表）；client 客户底稿合并数；difference = client − consolidated。"
              + ("集团数据不完整：" + "；".join(lay["missing"]) if lay["missing"] else ""),
              ["statement", "line", "raw", "audit_adj", "pre_elim", "consol_adj", "elim",
               "consolidated", "client", "difference"])

    last = planning.get_setting(con, eid, "analytics_findings")
    if last and last.get("items"):
        fu = planning.analytics_followups(con, eid)
        fu = fu.set_index("item_key") if len(fu) else None
        rows = []
        for f in last["items"]:
            r = fu.loc[f["item_key"]] if fu is not None and f["item_key"] in fu.index \
                else None
            rows.append({"范围": f["scope"], "类型": f["kind"], "项目": f["item"],
                         "说明": f["detail"],
                         "跟进状态": r["status"] if r is not None else "待跟进",
                         "管理层解释": r["mgmt_explanation"] if r is not None else None,
                         "审计人员分析": r["auditor_analysis"] if r is not None else None,
                         "后续审计程序": r["further_procedure"] if r is not None else None})
        sheet("初步分析", pd.DataFrame(rows),
              f"风险评估程序，不构成实质性分析程序。运行：{last['run_at']}（{last['by']}），"
              f"比较基础：{last['basis']}。")

    rk = planning.risks(con, eid)
    if len(rk):
        rk = rk.assign(assertions=rk["assertions"].map(joined))
    sheet("风险评估", rk, "系统提示不是风险评估结论；评估及特别风险认定由审计人员作出。",
          ["risk_no", "level", "kind", "title", "description", "entity_name",
           "component_name", "fs_line", "account_code", "assertions", "inherent_risk",
           "control_risk", "is_significant", "significance_reason", "is_fraud", "rebutted",
           "rebuttal_reason", "response", "procedures", "test_results", "findings",
           "status", "source", "updated_by", "updated_at"])
    un = planning.understanding(con, eid)
    if len(un):
        names = {planning.GROUP_ID: "集团整体"} | {
            e["entity_id"]: e["entity_name"] for e in intake_entities(con, eid)}
        un = un.assign(entity=un["entity_id"].map(names))
    sheet("了解被审计单位", un, "了解被审计单位及其环境（第1211号）。",
          ["entity", "topic", "content", "source", "updated_by", "updated_at"])

    h = planning.decision_history(con, eid)
    sheet("集团审计范围", h, "现行第1401号：财务重大性与特别风险分别判断；占比为分析指标，"
                       "百分比为示例参数。is_current = 1 为当前判断，历史版本保留。")
    if len(h):
        cur = h[h["is_current"] == 1]
        sheet("组成部分重要性", cur, "组成部分重要性应低于集团财务报表整体的重要性。",
              ["component_name", "work_type", "component_materiality", "component_te",
               "reporting_threshold", "decided_by", "decided_at"])
    ca = planning.component_auditors(con, eid)
    sheet("组成部分注册会计师", ca.drop(columns=["engagement_id"]) if len(ca) else ca,
          "集团项目组对组成部分注册会计师的了解、沟通及参与。")

    pb = planning.pbc_requests(con, eid)
    sheet("客户资料清单", pb, "每条资料需求注明原因；状态及跟进记录按时间追加。",
          ["request_id", "cycle", "item", "entity_name", "component_name", "fs_line",
           "risk_no", "procedure", "purpose", "reason", "requested_on", "due_on", "owner",
           "status", "overdue", "file_names", "follow_up"])

    sheet("序时账", fieldwork.journal_datasets(con, eid), "每次导入形成一个版本，旧版本保留。")
    pops = fieldwork.populations(con, eid)
    if len(pops):
        pops = pops.assign(assertions=pops["assertions"].map(joined))
    sheet("抽样总体", pops, "抽样前核对总体完整性；选取特定项目不属于审计抽样。",
          ["population_id", "entity_name", "component_name", "fs_line", "account_codes",
           "side", "sampling_unit", "objective", "test_type", "assertions", "period_start",
           "period_end", "n_items", "amount", "n_excluded", "excluded_amount", "exclusions",
           "tb_amount", "completeness_status", "completeness_note", "created_by",
           "created_at"])
    sheet("分录测试", fieldwork.je_flags(con, eid), "提示不等于已确认舞弊或错报。",
          ["entity_name", "rule", "rule_name", "severity", "voucher_key", "voucher_date",
           "account_code", "account_name", "counterparty", "description", "amount",
           "source_row", "message", "review_status", "review_note", "reviewed_by",
           "reviewed_at"])

    # V4.3: the first-two-digits test behind JE-14, and revenue vs output e-invoices
    from engines import benford
    p = fieldwork.je_params(con, eid)
    bf = []
    for e in intake_entities(con, eid):
        for g in fieldwork.benford_groups(con, eid, e["entity_id"]):
            if g["account_code"] == fieldwork.ALL_LINES or g["n"] < int(p["benford_min_n"]):
                continue
            res = fieldwork.benford_analysis(g, 2, p)
            spk = {x["digit"] for x in res["spikes"]}
            bf += [{"公司": e["entity_name"], "科目": g["account_code"],
                    "科目名称": g["account_name"], "方向": g["side"], "金额个数": res["n"],
                    "MAD": round(res["mad"], 5), "随机误差预期MAD": round(res["mad_noise"], 5),
                    "符合程度": benford.CONFORMITY[res["conformity"]], "前两位数字": r["digit"],
                    "实际行数": r["count"], "实际占比": round(r["actual"], 5),
                    "预期占比": round(r["expected"], 5),
                    "预期行数": round(r["expected_count"], 1), "z": round(r["z"], 2),
                    "显著偏高": "是" if r["digit"] in spk else ""} for r in res["rows"]]
    sheet("首位数字检验", pd.DataFrame(bf),
          "JE-14 的依据：每个科目同方向分录行的前两位数字检验（本福特定律，Nigrini 方法）。显著偏高是查看"
          "相关分录的提示，不代表存在舞弊或错报；金额较少时 MAD 区间偏严，以 z 检验为主。")
    import einvoice
    ev = []
    for ent in einvoice.entities_with_invoices(con, eid):
        r = einvoice.reconcile(con, eid, ent)
        if r:
            name = next((e["entity_name"] for e in intake_entities(con, eid)
                         if e["entity_id"] == ent), "")
            ev += [{"entity_name": name, **x} for x in r["rows"]]
    sheet("收入与发票核对", pd.DataFrame(ev),
          "X-11：序时账每一笔收入凭证与销项数电票核对（全部收入，不是抽样）；收入与发票不含税金额比较，"
          "匹配依据逐行列示。差异是向客户询问的事项，不是结论。",
          ["entity_name", "status", "kind_name", "voucher_key", "voucher_date", "journal",
           "customer", "revenue", "invoice_numbers", "invoice_date", "buyer", "invoice_ex_tax",
           "invoice_tax", "invoice_inc_tax", "difference", "basis", "cause", "source_row"])

    import bank                         # V4.4: bank statements (X-12, B-01..B-04, BF)
    from engines import bank_checks
    bk, rc, st_rows = [], [], []
    for ent in bank.entities_with_statements(con, eid):
        r = bank.reconcile(con, eid, ent)
        name = next((e["entity_name"] for e in intake_entities(con, eid)
                     if e["entity_id"] == ent), "")
        st_rows += [{"entity_name": name, **x} for x in r["statement"]]
        for g in r["groups"]:
            bk += [{"entity_name": name, "label": g["label"], **x,
                    "account_number": bank.mask_account(x.get("account_number"))}
                   for x in g["rows"]]
            rcn = g["recon"]
            rc.append({"entity_name": name, "label": g["label"], "项目": "银行对账单余额",
                       "金额": rcn["bank_closing"]})
            for k in ("add_bank", "less_bank"):
                rc += [{"entity_name": name, "label": g["label"],
                        "项目": f"{bank_checks.RECON_LABELS[k]}：{x['book_date']} "
                              f"{x['voucher_key']} {x['book_counterparty'] or ''}",
                        "金额": bank_checks.recon_amount(x)}
                       for x in rcn["items"][k]]
            rc.append({"entity_name": name, "label": g["label"], "项目": "调节后的银行余额",
                       "金额": rcn["adjusted_bank"]})
            rc.append({"entity_name": name, "label": g["label"], "项目": "企业账面余额",
                       "金额": rcn["book_closing"]})
            for k in ("add_book", "less_book", "misposted"):
                rc += [{"entity_name": name, "label": g["label"],
                        "项目": f"{bank_checks.RECON_LABELS[k]}：{x['bank_date']} "
                              f"{x['bank_counterparty'] or ''} {x['voucher_key'] or ''}",
                        "金额": bank_checks.recon_amount(x)}
                       for x in rcn["items"][k]]
            rc.append({"entity_name": name, "label": g["label"], "项目": "调节后的账面余额",
                       "金额": rcn["adjusted_book"]})
            rc.append({"entity_name": name, "label": g["label"], "项目": "调节后差额",
                       "金额": rcn["difference"]})
            rc += [{"entity_name": name, "label": g["label"],
                    "项目": f"备注（流水缺失、银行余额已包含）：{x['book_date']} {x['voucher_key']}",
                    "金额": abs(x["amount"])} for x in rcn["items"]["memo"]]
    sheet("银行流水核对", pd.DataFrame(st_rows + bk),
          "B-01～B-04 检查流水本身（余额连续性、期间、流水号、对方信息）；X-12 把每一笔流水与序时账银行存款分录"
          "核对（全部流水，不是抽样）。差异是需要查明的事项，不是结论。账号只显示尾号。",
          ["entity_name", "check_id", "status", "kind_name", "label", "account_code", "amount",
           "bank_date", "serial", "bank_counterparty", "summary", "voucher_key", "book_date",
           "journal", "book_counterparty", "book_description", "cause", "bank_row", "book_row"])
    sheet("银行存款余额调节表", pd.DataFrame(rc),
          "由 X-12 逐笔核对结果生成的草稿：账面漏记、记错账户是差错，不是未达账项，需提出调整建议；"
          "未达账项应检查期后流水。",
          ["entity_name", "label", "项目", "金额"])
    bf = bank.flags(con, eid)
    if len(bf):
        bf = bf.assign(account_number=bf["account_number"].map(bank.mask_account))
    sheet("资金流水提示", bf,
          "BF-01 与个人的资金往来、BF-02 快进快出、BF-03 对方不是账面往来单位：需要询问及取得证据的事项，"
          "不是结论；阈值为示例参数。",
          ["entity_name", "severity", "rule", "rule_name", "txn_date", "account_number",
           "counterparty", "summary", "amount", "booked", "message", "review_status",
           "review_note", "reviewed_by", "reviewed_at"])

    items = fieldwork.misstatement_items(con, eid)
    for kind, title in (("审计调整分录", "AJE审计调整分录"), ("审计重分类分录", "RJE重分类分录")):
        ls = [dict(ln, mis_no=m["mis_no"], entity=m["entity_name"], status=m["status"],
                   description=m["description"]) for m in items if m["kind"] == kind
              for ln in m["lines"]]
        sheet(title, pd.DataFrame(ls), "客户原始科目余额表不被修改。",
              ["mis_no", "entity", "description", "status", "account_code", "account_name",
               "fs_line", "debit", "credit"])
    if items:
        rows = [{"mis_no": m["mis_no"], "entity": m["entity_name"],
                 "component": m["component_name"], "type": m["type"], "kind": m["kind"],
                 "description": m["description"], "status": m["status"],
                 "pl_before_tax": m["effects"]["pl_before_tax"],
                 "assets": m["effects"]["assets"],
                 "liabilities": m["effects"]["liabilities"],
                 "disclosure_amount": m.get("amount"), "qualitative": m.get("qualitative"),
                 "qualitative_reason": m.get("qualitative_reason"),
                 "mgmt_response": m.get("mgmt_response"),
                 "auditor_evaluation": m.get("auditor_evaluation"),
                 "review_status": m.get("review_status"), "reviewed_by": m.get("reviewed_by")}
                for m in items]
        summ = fieldwork.misstatement_summary(con, eid)
        sheet("错报汇总SUM", pd.DataFrame(rows),
              f"未更正错报对利润总额净影响 {summ['net_pl']:,.2f}，绝对值合计 "
              f"{summ['gross_pl']:,.2f}；列报及披露错报单独评价。"
              + "；".join(summ["warnings"]))
        atb = []
        for e in intake_entities(con, eid):
            rows_e = fieldwork.adjusted_tb(con, eid, e["entity_id"])
            atb += [dict(r, entity=e["entity_name"]) for r in rows_e
                    if abs(r["corrected_adj"]) > 0.005 or abs(r["uncorrected"]) > 0.005]
        sheet("调整后余额表", pd.DataFrame(atb),
              "仅列示有调整的科目：调整后余额 = 客户余额 + 已更正调整；未更正错报单列，未计入。",
              ["entity", "account_code", "account_name", "level", "client", "corrected_adj",
               "adjusted", "uncorrected"])

    op = fieldwork.p1_status(con, eid)["open_items"]
    sheet("未结事项", pd.DataFrame(op), "与项目概览一致；app_page 为处理该事项的模块。",
          ["priority", "area", "item", "page"], {"page": "app_page"})


def intake_entities(con, eid: int) -> list[dict]:
    import intake
    return intake.entities(con, eid)


def build_workpaper(con, eid: int, generated_by: str | None = None) -> bytes:
    """Return the working paper as .xlsx bytes."""
    s = engagement_summary(con, eid)
    dash = pipeline.dashboard(con, eid)
    wb = Workbook()
    _cover(wb, con, eid, s, generated_by, dash)
    _status(wb, dash)
    _intake_sheets(wb, con, eid)
    _p1_sheets(wb, con, eid)

    mat = db.read_materiality_versions(con, eid)
    vno = dict(zip(mat["version_id"], mat["version_no"]))
    _sheet(wb, "Materiality", mat[[c for c in (
        "version_no", "version_id", "is_active", "benchmark_type", "benchmark_amount",
        "benchmark_source", "percentage", "adjustment_factor", "te_percentage",
        "sad_percentage", "pm", "te", "sad", "reason_for_revision", "created_by",
        "created_at") if c in mat.columns]],
           "is_active = 1 marks the version used for scoping and sampling. "
           "Changes of active version are on the Review log.")

    comp = db.read_table(con, "components")
    _sheet(wb, "Component scope", comp[["entity_id", "entity_name", "revenue", "pbt",
                                        "assets", "risk_rating", "contribution_pct",
                                        "scope_decision", "scope_reason"]])
    acc = db.read_table(con, "accounts")
    _sheet(wb, "Account scope", acc[["entity_id", "account_code", "account_name",
                                     "account_type", "balance", "movement",
                                     "risk_rating", "testing_required", "testing_type",
                                     "testing_reason"]])
    scr = db.read_scoping_runs(con, eid)
    scr["materiality_version"] = [f"v{vno[v]}" if v in vno else "-"
                                  for v in scr["materiality_version_id"]]
    _sheet(wb, "Scoping runs",
           scr[["run_id", "run_at", "run_by", "materiality_version", "te", "sad",
                "full_scope_components", "accounts_to_test", "note"]],
           "Newest first. Scope decisions on the sheets above come from the latest run; "
           "'-' = TE / SAD entered by hand, not a saved version.")

    samples = db.read_table(con, "samples")
    txns = db.read_table(con, "transactions")
    if len(samples):
        first = (txns.dropna(subset=["transaction_hash"])
                 .sort_values("transaction_id")
                 .drop_duplicates(["transaction_hash", "account_code"]))
        smp = samples.merge(
            first[["transaction_hash", "account_code", "document_number",
                   "transaction_date", "counterparty_id", "amount"]],
            on=["transaction_hash", "account_code"], how="left")
        smp.insert(0, "wp_ref", [f"S-{i:03d}" for i in range(1, len(smp) + 1)])
        cols = ["wp_ref", "entity_id", "account_code", "document_number",
                "transaction_date", "counterparty_id", "amount", "transaction_hash",
                "sample_type", "selection_reason", "audited_amount",
                "testing_status", "reuse_status",
                "assertions_reused", "assertions_to_perform", "reuse_reason"]
        _sheet(wb, "Samples", smp[[c for c in cols if c in smp.columns]],
               "One row per sample. Record work against the WP reference.")
    else:
        _sheet(wb, "Samples", pd.DataFrame({"note": ["No samples generated yet"]}))

    ev = db.read_table(con, "evidence_tests")
    _sheet(wb, "Evidence", ev.drop(columns=["test_id"]))

    alerts = merge_reviews(db.read_alerts(con, eid), db.read_alert_reviews(con, eid))
    adf = pd.DataFrame(alerts) if alerts else pd.DataFrame(
        columns=["alert_key", "review_status"])
    acols = ["alert_key", "review_status", "severity", "alert_score", "alert_type",
             "entity_id", "transaction_hash", "description", "recommended_action",
             "review_note", "reviewed_by", "reviewed_at"]
    _sheet(wb, "Red flags", adf[[c for c in acols if c in adf.columns]],
           "Cleared alerts carry the reviewer's rationale; Escalated alerts need follow-up.")

    ml = db.read_anomaly_scores(con, eid)
    if len(ml):
        _sheet(wb, "ML anomalies",
               ml[["rank", "anomaly_score", "flagged", "document_number", "entity_id",
                   "account_code", "counterparty_id", "transaction_date", "amount",
                   "factors", "transaction_hash"]],
               f"{ml.iloc[0]['model']}. Unsupervised ranking of how unusual each "
               f"transaction is (100 = most unusual); flagged rows are ML_ANOMALY "
               f"alerts on the Red flags sheet.")

    links = db.read_transaction_links(con, eid)
    _sheet(wb, "Transaction links",
           links.drop(columns=["engagement_id"]) if len(links) else
           pd.DataFrame(columns=["hash_a", "hash_b", "score", "kind", "reason",
                                 "status", "note", "decided_by", "decided_at"]),
           "Fuzzy-match decisions. Confirmed pairs are treated as one transaction "
           "for evidence reuse.")

    plans = db.read_mus_plans(con, eid)
    rows = []
    for p in plans.itertuples():
        if not p.sample_size:
            continue
        ms = samples[(samples["sample_type"] == "MUS") & (samples["entity_id"] == p.entity_id)
                     & (samples["account_code"] == p.account_code)]
        res = evaluate_mus([{"book_amount": r.book_amount,
                             "audited_amount": r.audited_amount
                             if r.audited_amount == r.audited_amount else None}
                            for r in ms.itertuples()], p.interval, p.te, p.confidence)
        rows.append({"entity_id": p.entity_id, "account_code": p.account_code,
                     "book_value": p.book_value, "confidence": p.confidence,
                     "sample_size": p.sample_size, "interval": p.interval,
                     "items_selected": p.items_selected,
                     "items_audited": int(ms["audited_amount"].notna().sum()),
                     "errors": res["errors"],
                     "projected_misstatement": res["projected_misstatement"],
                     "upper_misstatement_limit": res["upper_misstatement_limit"],
                     "te": p.te, "conclusion": res["conclusion"]})
    if rows:
        _sheet(wb, "MUS evaluation", pd.DataFrame(rows),
               "Items without an audited amount are evaluated as having no misstatement.")

    adj = db.read_adjustments(con, eid)
    _sheet(wb, "Audit adjustments",
           adj.drop(columns=["engagement_id"]) if len(adj) else
           pd.DataFrame(columns=["adjustment_id", "entity_id", "account_code", "amount",
                                 "description"]),
           "applied_in_version = the materiality version that reflects the line.")

    runs = db.read_sampling_runs(con, eid)
    _sheet(wb, "Sampling runs",
           runs.drop(columns=["engagement_id"]) if len(runs) else
           pd.DataFrame(columns=["run_id", "run_at", "method", "n_samples"]),
           "Every sampling run with its parameters; the Samples sheet shows the latest.")

    _sheet(wb, "Review log", db.read_review_log(con, eid))

    text_only(wb)                    # client text starting with "=" is not a formula
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_workpaper(con, eid: int, path: str) -> str:
    with open(path, "wb") as f:
        f.write(build_workpaper(con, eid))
    return path
