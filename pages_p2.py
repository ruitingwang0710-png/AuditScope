"""
pages_p2.py - V4.2 (P2) screens: the client's consolidation, checked
====================================================================
Module 3 (集团财务数据) gains a section for what the client's consolidation
team prepared: the consolidation workpaper, the consolidation adjustment and
elimination entries and the intercompany transaction and balance detail.

  import        recognised columns shown and correctable before a new version
  X-07..X-10    results with follow-ups (stored with the other cross checks)
  eliminations  what the received data says should be eliminated vs the
                client's entries (reference amounts, not conclusions)
  six layers    company data as received / after corrected audit adjustments /
                pre-elimination sum / consolidation adjustments / eliminations /
                consolidated recomputed from the client's entries (spec Step 3)

The system checks the client's consolidation; it does not prepare one.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

import consol
import intake
import pages_p1
import planning
from engines import consolidation as cons
from engines import tb_checks
from ingest import consolidation as rd
from ingest.amounts import UNIT_FACTORS
from pages_cn import STATEMENT, L, _num, status_label

NONE = "—"
LAYERS = [("raw", "① 单体原始数", "① Companies as received"),
          ("audit_adj", "② 已更正的审计调整", "② Corrected audit adjustments"),
          ("pre_elim", "③ 抵销前汇总数", "③ Pre-elimination sum"),
          ("consol_adj", "④ 合并调整", "④ Consolidation adjustments"),
          ("elim", "⑤ 合并抵销", "⑤ Eliminations"),
          ("consolidated", "⑥ 合并数（按客户分录重算）", "⑥ Consolidated (recomputed)"),
          ("client", "客户底稿合并数", "Client's consolidated"),
          ("difference", "差异（客户 − 重算）", "Difference (client − recomputed)")]
TOTALS_EN = {"资产总计": "Total assets", "负债合计": "Total liabilities",
             "所有者权益合计": "Total equity", "其中：少数股东权益": "of which NCI",
             "归属于母公司所有者权益合计": "Equity attributable to the parent",
             "资产负债差额": "Assets − liabilities − equity", "利润总额": "Profit before tax",
             "净利润": "Net profit", "其中：少数股东损益": "of which NCI share",
             "归属于母公司所有者的净利润": "Net profit attributable to the parent"}
KIND_EN = {cons.ADJ: "Consolidation adjustment", cons.ELIM: "Elimination"}
CATEGORY_EN = {"少数股东": "Non-controlling interests", "未实现损益": "Unrealised profit",
               "权益抵销": "Investment vs equity", "往来抵销": "Intercompany balances",
               "交易抵销": "Intercompany transactions", "其他": "Other"}
IC_KEYS = {"ic_transaction": ["seller", "buyer", "item", "amount", "cost", "unsold", "note"],
           "ic_balance": ["company", "counterparty", "line", "amount", "note"]}
REQUIRED = {"entries": ["label"], "ic_transaction": ["seller", "buyer", "amount"],
            "ic_balance": ["company", "counterparty", "amount"]}


def _kind_label(k: str) -> str:
    return L(consol.KINDS[k], consol.KINDS_EN[k])


# ============================================================ section
def consolidation_section(c, eid: int, ctx: dict) -> None:
    st.markdown(L("**客户合并资料及合并勾稽**", "**The client's consolidation, checked**"))
    st.caption(L(
        "导入客户合并组编制的合并报表底稿、合并调整及抵销分录、集团内部交易及往来明细，与已收到的科目余额表"
        "勾稽（X-07 至 X-10，《企业会计准则第33号》、第1401号审计准则）。系统检查客户的合并，不代为编制"
        "合并报表；重算金额是向客户询问的参考数，不是审计结论。",
        "Import the workpaper, adjustment and elimination entries and intercompany detail "
        "the client's consolidation team prepared, and check them against the trial "
        "balances received (X-07 to X-10; CAS 33, CSA 1401). The system checks the client's "
        "consolidation and does not prepare one; recomputed amounts are questions for the "
        "client, not conclusions."))
    flash = st.session_state.pop("cs_flash", None)
    if flash:
        st.success(flash)
    stt = consol.status(c, eid)
    ds = consol.datasets(c, eid)
    rows = []
    for k, v in stt.items():
        cur = ds[(ds["kind"] == k) & (ds["is_current"] == 1)] if len(ds) else ds
        r = cur.iloc[0] if len(cur) else None
        rows.append({
            L("资料", "Data"): _kind_label(k),
            L("已收到", "Received"): "✓" if v["received"] else NONE,
            L("现行版本", "Current version"): f"v{v['version']}" if v["imported"]
            else (L("已收到，未导入", "Received, not imported") if v["received"]
                  else L("未收到", "Not received")),
            L("行数", "Rows"): int(r["row_count"]) if r is not None else None,
            L("文件", "File"): r["original_name"] if r is not None else None,
            L("导入人", "By"): r["imported_by"] if r is not None else None,
            L("导入时间", "At"): r["imported_at"] if r is not None else None})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")

    imported = any(v["imported"] for v in stt.values())
    stale, last = consol.stale(c, eid), consol.last_run(c, eid)
    a = st.columns([3, 1], vertical_alignment="center")
    if stale:
        a[0].warning(L("上次合并勾稽之后以下数据有变化，结果可能已过时，请重新运行：",
                       "Changed since the consolidation checks last ran - re-run them: ")
                     + "；".join(stale))
    elif last:
        a[0].caption(L(f"合并勾稽上次运行：{last}", f"Consolidation checks last run: {last}"))
    if a[1].button(L("重新运行合并勾稽", "Re-run the checks"), disabled=not imported,
                   key="cs_rerun", width="stretch"):
        consol.run_checks(c, eid, ctx["me"])
        st.session_state["cs_flash"] = L("已重新运行 X-07 至 X-10。", "X-07 to X-10 re-run.")
        st.rerun()

    t = st.tabs([L("导入", "Import"), L("勾稽结果", "Check results"),
                 L("抵销分析", "Eliminations"), L("六层数据", "Six layers"),
                 L("客户分录及底稿", "Client entries and workpaper")])
    with t[0]:
        _import(c, eid, ctx)
    with t[1]:
        _results(c, eid, ctx)
    with t[2]:
        _eliminations(c, eid)
    with t[3]:
        _layers(c, eid)
    with t[4]:
        _client_data(c, eid)


# ============================================================ import
def _import(c, eid: int, ctx: dict) -> None:
    kind = st.radio(L("资料", "Data"), list(consol.KINDS), horizontal=True,
                    format_func=_kind_label, key="cs_kind")
    files = consol.files_for(c, eid, kind)
    with st.expander(L("接收新文件", "Receive a new file"), expanded=not files):
        with st.form(f"cs_up_{kind}", clear_on_submit=True):
            up = st.file_uploader(L(f"上传{consol.KINDS[kind]}（Excel / CSV）",
                                    f"Upload {consol.KINDS_EN[kind].lower()} (Excel / CSV)"),
                                  type=["xlsx", "xlsm", "xls", "csv"], key=f"cs_file_up_{kind}")
            go = st.form_submit_button(L("接收", "Receive"))
        if go and up is not None:
            try:
                fid, dup = intake.store_file(c, eid, up.getvalue(), up.name, consol.KINDS[kind],
                                             ctx["me"])
                st.session_state[f"cs_file_{kind}"] = fid
                st.session_state["cs_flash"] = (
                    L(f"已接收 {up.name}", f"Received {up.name}")
                    + (L(f"（与已接收的“{dup}”内容相同）", f" (same content as {dup})")
                       if dup else ""))
                st.rerun()
            except ValueError as err:
                st.error(str(err))
    if not files:
        st.info(L(f"尚未收到{consol.KINDS[kind]}。可在上方上传，或在“1 客户资料接收”按资料类型接收。",
                  f"No {consol.KINDS_EN[kind].lower()} received yet. Upload it above or "
                  f"receive it on page 1 with this document type."))
        return
    opts = {int(f["file_id"]): f"{f['original_name']}（{f['uploaded_at']}）" for f in files}
    if st.session_state.get(f"cs_file_{kind}") not in opts:
        st.session_state[f"cs_file_{kind}"] = next(iter(opts))
    fid = st.selectbox(L("已收到的文件", "Received file"), list(opts), format_func=opts.get,
                       key=f"cs_file_{kind}")
    try:
        parsed = consol.parse_file(c, eid, fid, kind)
    except Exception as err:                       # unreadable file: say so, keep the page
        st.error(L(f"无法读取该文件：{err}", f"Cannot read this file: {err}"))
        return
    found = [p["sheet"] for p in parsed if p["parsed"]["found"]]
    pick = st.multiselect(L("导入的工作表", "Sheets to import"), [p["sheet"] for p in parsed],
                          default=found, key=f"cs_sheets_{fid}")
    if not found:
        st.warning(L("没有在任何工作表中识别到表头，请检查文件或资料类型。",
                     "No header recognised on any sheet - check the file or the document "
                     "type."))
    sheets, ok = [], True
    for p in parsed:
        if p["sheet"] not in pick:
            continue
        st.markdown(f"**{p['sheet']}**")
        if not p["parsed"]["found"]:
            st.warning(L("该工作表未识别到表头，将不导入。", "No header on this sheet; skipped."))
            continue
        cfg, good = _sheet_config(c, eid, kind, fid, p)
        ok = ok and good
        sheets.append(cfg)
    if sheets and st.button(L("确认导入（形成新的数据版本）", "Confirm import (new data version)"),
                            type="primary", disabled=not ok, key=f"cs_confirm_{fid}"):
        try:
            consol.confirm(c, eid, kind, fid, sheets, ctx["me"])
            v = consol._ver(c, consol.current(c, eid, kind))
            st.session_state["cs_flash"] = L(
                f"已导入{consol.KINDS[kind]} v{v}，并重新运行合并勾稽。",
                f"{consol.KINDS_EN[kind]} imported as v{v}; consolidation checks re-run.")
            st.rerun()
        except ValueError as err:
            st.error(str(err))
    hist = consol.datasets(c, eid)
    hist = hist[hist["kind"] == kind] if len(hist) else hist
    if len(hist):
        with st.expander(L("历史版本", "Versions")):
            st.dataframe(hist.drop(columns=["cds_id", "kind"]).rename(columns={
                "version_no": L("版本", "Version"), "is_current": L("现行", "Current"),
                "row_count": L("行数", "Rows"), "unit": L("单位", "Unit"),
                "sheets": L("工作表", "Sheets"), "imported_by": L("导入人", "By"),
                "imported_at": L("导入时间", "At"), "original_name": L("文件", "File")}),
                hide_index=True, width="stretch")


def _sheet_config(c, eid: int, kind: str, fid: int, x: dict) -> tuple[dict, bool]:
    """Recognised columns of one sheet, correctable; returns (config for confirm, ok)."""
    p = dict(x["parsed"])
    key = f"{fid}_{x['sheet']}"
    units = list(UNIT_FACTORS)
    p["unit"] = st.selectbox(L("金额单位", "Amount unit"), units,
                             index=units.index(p["unit"]) if p.get("unit") in units else 0,
                             key=f"cs_unit_{key}",
                             help=L("系统从表头上方读取的单位；如不正确请修改。",
                                    "Read from the rows above the header; correct it if "
                                    "wrong."))
    if kind == "workpaper":
        return _workpaper_config(c, eid, p, x["sheet"], key)
    labels = p.get("labels") or []
    keys = list(rd.ENTRY_FIELDS) if kind == "entries" else IC_KEYS[kind]
    names = rd.ENTRY_FIELDS if kind == "entries" else rd.IC_FIELDS
    names_en = rd.ENTRY_FIELDS_EN if kind == "entries" else rd.IC_FIELDS_EN
    opts = [None] + [j for j, lab in enumerate(labels) if lab]

    def col_name(j):
        return NONE if j is None else f"{j + 1}：{labels[j]}"
    cols = st.columns(4)
    fields = {}
    for i, f in enumerate(keys):
        cur = p["fields"].get(f)
        j = cols[i % 4].selectbox(L(names[f], names_en[f]), opts, format_func=col_name,
                                  index=opts.index(cur) if cur in opts else 0,
                                  key=f"cs_f_{key}_{f}")
        if j is not None:
            fields[f] = j
    missing = [f for f in REQUIRED[kind] if f not in fields]
    if kind == "entries" and not ({"debit", "credit"} & set(fields)):
        missing.append("debit")
    if missing:
        st.error(L("必须指定：", "Required: ") + "、".join(L(names[f], names_en[f])
                                                       for f in missing))
        return {"sheet": x["sheet"], "parsed": p, "fields": fields}, False
    if kind == "entries":
        got = rd.entry_rows(p, fields)
        m = consol.meta()
        for r in got:
            r["line"] = cons.match_line(r["label"], m) or L("（无法对应）", "(no match)")
        view = pd.DataFrame(got)
        if len(view):
            view = view[["source_row", "entry_no", "entry_type", "description", "label", "line",
                         "debit", "credit", "entities"]]
            st.caption(L(f"{view['entry_no'].nunique()} 笔分录、{len(view)} 行；分录编号、类型、摘要"
                         f"及涉及公司只写在第一行时，按分录向下延续。",
                         f"{view['entry_no'].nunique()} entries, {len(view)} lines; number, "
                         f"type, description and companies carry down within an entry."))
    else:
        got = rd.ic_rows(p, fields, "transaction" if kind == "ic_transaction" else "balance")
        view = pd.DataFrame(got)
        if len(view):
            view = view[["source_row", "company", "counterparty", "item", "line", "amount",
                         "cost", "unsold", "note"]]
            unknown = sorted({n for n in list(view["company"]) + list(view["counterparty"])
                              if consol.resolve_entity(c, eid, n) is None})
            if unknown:
                st.warning(L("以下名称未能对应到集团架构中的公司，相关行不参与勾稽：",
                             "Not matched to a group company (not used in the checks): ")
                           + "、".join(unknown))
    if not len(view):
        st.warning(L("按当前字段没有读取到数据行。", "No data rows with these columns."))
        return {"sheet": x["sheet"], "parsed": p, "fields": fields}, False
    st.dataframe(view.head(50).rename(columns=_preview_names()), hide_index=True,
                 width="stretch")
    return {"sheet": x["sheet"], "parsed": p, "fields": fields}, True


def _workpaper_config(c, eid: int, p: dict, sheet: str, key: str) -> tuple[dict, bool]:
    role_lbl = {k: L(v, rd.WP_ROLES_EN[k]) for k, v in rd.WP_ROLES.items()}
    inv = {v: k for k, v in role_lbl.items()}
    ents = [e["entity_name"] for e in intake.entities(c, eid)]
    df = pd.DataFrame([{"index": x["index"] + 1, "label": x["label"],
                        "role": role_lbl[x["role"]], "entity": x["entity"] or NONE}
                       for x in p["columns"]])
    st.caption(L("系统识别的列用途。公司列请选择对应的公司（外币公司应为折算后的人民币金额）。",
                 "Column roles as recognised. Pick the company for each company column "
                 "(foreign companies in translated RMB)."))
    ed = st.data_editor(df, hide_index=True, width="stretch", disabled=["index", "label"],
                        key=f"cs_cols_{key}_{st.session_state.get('lang')}", column_config={
                            "index": st.column_config.NumberColumn(L("列", "Col"), width="small"),
                            "label": L("表头", "Header"),
                            "role": st.column_config.SelectboxColumn(
                                L("用途", "Role"), options=list(role_lbl.values()),
                                required=True),
                            "entity": st.column_config.SelectboxColumn(
                                L("公司", "Company"), options=[NONE] + ents)})
    cols = []
    for r in ed.to_dict("records"):
        role = inv.get(r["role"], "ignore")
        ent = None if r["entity"] in (None, NONE) else r["entity"]
        cols.append({"index": int(r["index"]) - 1, "label": r["label"], "role": role,
                     "entity": ent if role == "entity" else None})
    bad = [x["label"] for x in cols if x["role"] == "entity" and not x["entity"]]
    if bad:
        st.error(L("以下公司列未选择公司：", "Company columns without a company: ")
                 + "、".join(bad))
    if not any(x["role"] == "label" for x in cols):
        st.error(L("请指定“报表项目”列。", "Set the statement-line column."))
        return {"sheet": sheet, "parsed": p, "columns": cols}, False
    rows = cons.resolve_rows(rd.workpaper_rows(p, cols), consol.meta())
    if not rows:
        st.warning(L("按当前设置没有读取到数据行。", "No rows with these settings."))
        return {"sheet": sheet, "parsed": p, "columns": cols}, False
    un = [r["label"] for r in rows if not r["line"] and not r["is_total"]]
    st.caption(L(f"{len(rows)} 行：{sum(1 for r in rows if r['line'])} 行对应到报表项目，"
                 f"{sum(1 for r in rows if r['is_total'])} 行为合计行（不参与勾稽）",
                 f"{len(rows)} rows: {sum(1 for r in rows if r['line'])} matched to "
                 f"statement lines, {sum(1 for r in rows if r['is_total'])} total rows "
                 f"(not used)"))
    if un:
        st.warning(L("以下项目无法对应到报表项目，将不参与勾稽：", "Not matched to a statement line: ")
                   + "、".join(un))
    view = pd.DataFrame([{"source_row": r["source_row"], "label": r["label"],
                          "line": r["line"] or (L("合计行", "total") if r["is_total"] else NONE),
                          "companies": len(r["entities"]), "aggregate": r["aggregate"],
                          "consolidated": r["consolidated"]} for r in rows])
    st.dataframe(view.rename(columns=_preview_names()), hide_index=True, width="stretch",
                 height=260)
    return {"sheet": sheet, "parsed": p, "columns": cols}, not bad


def _preview_names() -> dict:
    return {"source_row": L("原始行", "Row"), "entry_no": L("分录编号", "Entry"),
            "entry_type": L("分录类型", "Type"), "description": L("摘要", "Description"),
            "label": L("原表项目", "As written"), "line": L("报表项目", "Statement line"),
            "debit": L("借方", "Debit"), "credit": L("贷方", "Credit"),
            "entities": L("涉及公司", "Companies"), "company": L("公司 / 销售方", "Company / seller"),
            "counterparty": L("往来单位 / 购买方", "Counterparty / buyer"),
            "item": L("内容", "Item"), "amount": L("金额", "Amount"),
            "cost": L("销售方成本", "Seller's cost"), "unsold": L("期末结存", "Unsold"),
            "note": L("备注", "Note"), "companies": L("公司列数", "Company columns"),
            "aggregate": L("汇总数", "Sum"), "consolidated": L("合并数", "Consolidated")}


# ============================================================ results
def _results(c, eid: int, ctx: dict) -> None:
    det = planning.cross_results(c, eid)
    det = det[det["check_id"].isin(consol.CHECK_IDS)] if len(det) else det
    if not len(det):
        st.info(L("尚无结果。导入合并报表底稿或合并调整及抵销分录后自动运行。",
                  "No results yet. They run when the workpaper or the entries are imported."))
        return
    summ = []
    for cid in consol.CHECK_IDS:
        d = det[det["check_id"] == cid]
        summ.append({L("检查", "Check"): cid,
                     L("名称", "Name"): L(cons.CHECKS[cid], cons.CHECKS_EN[cid]),
                     **{status_label(s): int((d["status"] == s).sum())
                        for s in (tb_checks.FAILED, tb_checks.WARNING, tb_checks.INSUFFICIENT,
                                  tb_checks.PASSED)}})
    st.dataframe(pd.DataFrame(summ), hide_index=True, width="stretch")
    show = st.toggle(L("只显示未通过、警告及数据不足", "Only failed / warning / insufficient"),
                     value=True, key="cs_only_bad")
    d = det[det["status"] != tb_checks.PASSED] if show else det
    pages_p1._results_table(d)
    pages_p1._followup_form(c, eid, d, "cs_follow", ctx)
    st.caption(L("差异是向客户询问的事项，不是结论；“通过”不代表合并不存在错报。结果也列在“2 数据校验及科目映射”"
                 "的跨资料勾稽中。",
                 "A difference is a question for the client, not a conclusion; Passed does "
                 "not mean the consolidation is free of misstatement. Results also appear "
                 "with the cross-document checks on page 2."))


# ============================================================ eliminations
def _eliminations(c, eid: int) -> None:
    if consol.current(c, eid, "entries") is None:
        st.info(L("尚未导入合并调整及抵销分录，无法比较。", "Import the entries to compare."))
        return
    ea = consol.elimination_analysis(c, eid)
    if not ea["rows"]:
        st.info(L("按已收到的资料没有识别到需要抵销的投资、往来或交易。",
                  "Nothing to eliminate identified from the data received."))
        return
    st.caption(L(
        "参考金额按客户提供的资料计算：长期股权投资取母公司余额表按被投资单位核算的明细；少数股东权益 = "
        "（1 − 持股比例）× 子公司期末所有者权益，少数股东损益 = （1 − 持股比例）× 子公司本年净利润，"
        "均未考虑购买日公允价值调整等事项；内部往来按双方各自记录的余额全额抵销（在途款项可先调整）；"
        "未实现利润 = 期末购买方结存 × 销售方毛利率。这些是简化的参考计算，用于向客户询问，不代替审计判断。",
        "Reference amounts from the client's own data: the parent's investment per "
        "subsidiary from its TB sub-accounts; NCI = (1 − ownership) × the subsidiary's "
        "closing equity and NCI share of profit = (1 − ownership) × its net profit, without "
        "fair-value adjustments at acquisition; intercompany balances removed in full on "
        "each side (in-transit items may be adjusted first); unrealised profit = stock "
        "held by the buyer × the seller's margin. Simplified references for questions to "
        "the client, not a substitute for judgement."))
    df = pd.DataFrame(ea["rows"])
    df["status"] = df["status"].map(status_label)
    names = {"item": L("项目", "Item"), "status": L("结果", "Result"),
             "expected": L("参考金额", "Reference"), "client": L("客户分录", "Client entries"),
             "difference": L("差额", "Difference"), "line": L("报表项目", "Line"),
             "basis": L("计算依据", "Basis"), "cause": L("说明", "Detail"),
             "who": L("公司", "Companies")}
    out = df[list(names)].rename(columns=names)
    cfg = _num(out, [names["expected"], names["client"], names["difference"]])
    cfg[names["item"]] = st.column_config.TextColumn(width="medium", pinned=True)
    st.dataframe(out, hide_index=True, width="stretch", column_config=cfg)


# ============================================================ six layers
def _layers(c, eid: int) -> None:
    lay = consol.layers(c, eid)
    st.caption(L("六层数据分开列示（集团财务数据处理要求）：① 单体原始财务数据，② 单体调整后财务数据"
                 "（仅含已更正的审计调整，模块 12），③ 抵销前集团汇总数据，④ 合并调整分录，⑤ 合并抵销分录，"
                 "⑥ 抵销后集团合并数据（按客户分录对 ③ 重算）。各公司按现行本期科目余额表及映射结果；外币公司按"
                 "已录入汇率折算。",
                 "Six layers kept apart: ① companies as received, ② after corrected audit "
                 "adjustments (module 12), ③ pre-elimination sum, ④ consolidation "
                 "adjustments, ⑤ eliminations, ⑥ consolidated, recomputed from ③ with the "
                 "client's entries. Current TBs as mapped; foreign companies at the rates "
                 "entered."))
    if lay["missing"]:
        st.warning(L("集团数据不完整，以下公司未包含：", "Incomplete group data - not included: ")
                   + "；".join(lay["missing"]))
    if not lay["has_entries"]:
        st.warning(L("尚未导入合并调整及抵销分录：④ ⑤ 为空，⑥ 等于抵销前汇总数，不是合并财务报表。",
                     "No adjustment and elimination entries imported: ④ and ⑤ are empty "
                     "and ⑥ equals the pre-elimination sum - this is not a consolidation."))
    else:
        st.info(L("⑥ 是用客户的分录对 ③ 重算的结果，用于与客户底稿的合并数比较，不是系统编制的合并财务报表。",
                  "⑥ recomputes ③ with the client's entries to compare with the client's "
                  "workpaper; it is not a consolidation prepared by the system."))
    if not lay["has_workpaper"]:
        st.caption(L("尚未导入合并报表底稿：没有客户合并数可比较。",
                     "No workpaper imported: no client figures to compare."))
    if not lay["rows"]:
        return
    stmt = st.radio(L("报表", "Statement"), ["BS", "IS"], horizontal=True,
                    format_func=lambda k: L(*STATEMENT[k]), key="cs_layer_stmt")
    df = pd.DataFrame(lay["rows"])
    df = df[df["statement"] == stmt].sort_values("order")
    names = {"line": L("报表项目", "Line"), **{k: L(z, e) for k, z, e in LAYERS}}
    cols = ["line"] + [k for k, _, _ in LAYERS if k not in ("client", "difference")
                       or lay["has_workpaper"]]
    out = df[cols].rename(columns=names)
    st.dataframe(out, hide_index=True, width="stretch", height=520,
                 column_config=_num(out, [names[k] for k in cols[1:]]))
    tot = lay["totals"]
    trow = []
    for k in tot["raw"]:
        trow.append({L("合计项目", "Total"): L(k, TOTALS_EN.get(k, k)),
                     L(*LAYERS[0][1:]): tot["raw"][k], L(*LAYERS[2][1:]): tot["pre_elim"][k],
                     L(*LAYERS[5][1:]): tot["consolidated"][k],
                     **({L(*LAYERS[6][1:]): tot["client"][k]} if tot["client"] else {})})
    tdf = pd.DataFrame(trow)
    st.markdown(L("**主要合计**", "**Key totals**"))
    st.dataframe(tdf, hide_index=True, width="stretch",
                 column_config=_num(tdf, [x for x in tdf.columns
                                          if x != L("合计项目", "Total")]))
    with st.expander(L("各公司 ① 原始数与 ② 调整后数", "Per company: ① as received and ② adjusted")):
        meta = lay["meta"]
        rows = []
        for ent, v in lay["per_entity"].items():
            for line in set(v["raw"]) | set(v["adjusted"]):
                m = meta.get(line) or {}
                if m.get("statement") != stmt:
                    continue
                raw = cons.to_amount(line, v["raw"].get(line, 0.0), meta)
                adj = cons.to_amount(line, v["adjusted"].get(line, 0.0), meta)
                rows.append({"entity": ent, "order": m.get("order", 9999), "line": line,
                             "raw": raw, "adjusted": adj})
        if rows:
            pe = pd.DataFrame(rows)
            piv = pe.pivot_table(index=["order", "line"], columns="entity", values="adjusted",
                                 aggfunc="sum", fill_value=0.0).reset_index()
            piv = piv.drop(columns="order").rename(columns={"line": L("报表项目", "Line")})
            st.caption(L("下表为 ② 调整后数；与 ① 不同的公司及项目：",
                         "② adjusted figures; companies and lines that differ from ①: ")
                       + ("、".join(f"{r.entity} {r.line}" for r in pe.itertuples()
                                    if abs(r.raw - r.adjusted) > 0.005) or NONE))
            st.dataframe(piv, hide_index=True, width="stretch",
                         column_config=_num(piv, [x for x in piv.columns
                                                  if x != L("报表项目", "Line")]))


# ============================================================ client data
def _client_data(c, eid: int) -> None:
    en_id, wp_id = consol.current(c, eid, "entries"), consol.current(c, eid, "workpaper")
    if en_id is None and wp_id is None:
        st.info(L("尚未导入合并报表底稿或分录。", "Nothing imported yet."))
    if en_id is not None:
        st.markdown(L(f"**合并调整及抵销分录 v{consol._ver(c, en_id)}**",
                      f"**Adjustment and elimination entries v{consol._ver(c, en_id)}**"))
        en = pd.DataFrame(consol.entries(c, en_id))
        en["kind"] = en["kind"].map(lambda k: L(k, KIND_EN.get(k, k)))
        en["category"] = en["category"].map(lambda k: L(k, CATEGORY_EN.get(k, k)))
        en["line"] = en["line"].fillna(L("（无法对应）", "(no match)"))
        names = {"entry_no": L("分录编号", "Entry"), "kind": L("分类", "Kind"),
                 "category": L("类别", "Category"), "description": L("摘要", "Description"),
                 "label": L("原表项目", "As written"), "line": L("报表项目", "Line"),
                 "debit": L("借方", "Debit"), "credit": L("贷方", "Credit"),
                 "entities": L("涉及公司", "Companies"), "sheet": L("工作表", "Sheet"),
                 "source_row": L("原始行", "Row")}
        out = en[list(names)].rename(columns=names)
        st.dataframe(out, hide_index=True, width="stretch",
                     column_config=_num(out, [names["debit"], names["credit"]]))
        st.caption(L("“分类”按客户填写的分录类型区分合并调整与合并抵销；“类别”按摘要识别，仅用于筛选。",
                     "Kind follows the client's entry type; category is read from the "
                     "description and is only a filter."))
    if wp_id is not None:
        st.markdown(L(f"**合并报表底稿 v{consol._ver(c, wp_id)}**",
                      f"**Consolidation workpaper v{consol._ver(c, wp_id)}**"))
        rows = []
        for r in consol.wp_rows(c, wp_id):
            rows.append({L("工作表", "Sheet"): r["sheet"], L("原始行", "Row"): r["source_row"],
                         L("原表项目", "As written"): r["label"],
                         L("报表项目", "Line"): r["line"] or (L("合计行", "total")
                                                          if r["is_total"] else NONE),
                         **{k: v for k, v in r["entities"].items()},
                         L("汇总数", "Sum"): r["aggregate"],
                         L("调整借方", "Adj. Dr"): r["adj_dr"], L("调整贷方", "Adj. Cr"): r["adj_cr"],
                         L("抵销借方", "Elim. Dr"): r["elim_dr"],
                         L("抵销贷方", "Elim. Cr"): r["elim_cr"],
                         L("合并数", "Consolidated"): r["consolidated"]})
        wdf = pd.DataFrame(rows)
        st.dataframe(wdf, hide_index=True, width="stretch", height=420,
                     column_config=_num(wdf, [x for x in wdf.columns if x not in (
                         L("工作表", "Sheet"), L("原始行", "Row"), L("原表项目", "As written"),
                         L("报表项目", "Line"))]))
    for k in ("ic_transaction", "ic_balance"):
        cid = consol.current(c, eid, k)
        if cid is None:
            continue
        st.markdown(f"**{_kind_label(k)} v{consol._ver(c, cid)}**")
        d = pd.DataFrame(consol.ic_details(c, cid))
        keep = ["source_row", "company", "counterparty", "item", "line", "amount"] + (
            ["cost", "unsold"] if k == "ic_transaction" else []) + ["note"]
        out = d[keep].rename(columns=_preview_names())
        st.dataframe(out, hide_index=True, width="stretch",
                     column_config=_num(out, [x for x in (L("金额", "Amount"),
                                                          L("销售方成本", "Seller's cost"),
                                                          L("期末结存", "Unsold"))
                                              if x in out.columns]))
