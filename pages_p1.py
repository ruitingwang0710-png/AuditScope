"""
pages_p1.py - Streamlit pages for V4 P1
=======================================
Module 4 (preliminary analytics), 6 (risk assessment), 8 (client request
list) and 12 (misstatements), plus the P1 sections placed at the top of
existing modules: 2 (cross-document checks), 3 (FX translation), 7 (group
scope under CSA 1401), 9 (journal import and X-02), 10.1 (population
definition) and 10.2 (journal-entry testing). The work is done in
planning.py / fieldwork.py; this file only lays out the screens.
"""
from __future__ import annotations

import datetime as dt
import json

import pandas as pd
import streamlit as st

import db
import fieldwork
import intake
import planning
from engines import group_scoping, journal_checks, misstatements, pbc, risk
from engines import sampling, tb_checks
from ingest import journal as jn
from ingest import reader
from ingest.amounts import UNIT_FACTORS
from pages_cn import L, Once, _num, distinct, pick_record, status_label

NONE = "—"
SEV = {"High": ("高", "High"), "Medium": ("中", "Medium"), "Low": ("低", "Low")}
SEV_ICON = {"High": "🔴", "Medium": "🟠", "Low": "⚪"}


def _money(df: pd.DataFrame, cols: list[str]) -> dict:
    return _num(df, cols)


def _start(ctx: dict, title: tuple[str, str], need_entities: bool = True):
    st.title(L(*title))
    c = ctx["con"]()
    eid = intake.engagement_id(c)
    if eid is None or (need_entities and not intake.entities(c, eid)):
        st.info(L("请先在“1 客户资料接收”创建项目、建立集团架构并导入科目余额表。",
                  "Create the engagement, group structure and trial balances on page 1 "
                  "first."))
        c.close()
        return None, None
    return c, eid


def _ent_names(c, eid) -> dict[int, str]:
    return {e["entity_id"]: e["entity_name"] for e in intake.entities(c, eid)}


def _date(s: str | None, default: dt.date) -> dt.date:
    try:
        return dt.date.fromisoformat(str(s)[:10]) if s else default
    except ValueError:
        return default


GROUP_CHECKS = {"X-04", "X-07", "X-08", "X-09", "X-10"}       # run on the group, no one company


def _text(v) -> str:
    return v if isinstance(v, str) else ""


def _who(check_id: str, entity_name) -> str:
    """The company a result is about; the group for the group-level checks."""
    return _text(entity_name) or (L("集团", "Group") if check_id in GROUP_CHECKS else "")


def _followup_form(c, eid, df: pd.DataFrame, key: str, ctx: dict) -> None:
    """Management explanation / auditor response on a check result (validation_followups)."""
    if not len(df):
        return
    items = {}
    for r in df.itertuples():
        item, field = _text(r.account_code), _text(r.field)
        items[r.item_key] = " ".join(x for x in (
            r.check_id, _who(r.check_id, r.entity_name), item,
            field if field not in item else "") if x)
    k = pick_record(st, L("记录跟进", "Record follow-up"), items, f"{key}_key")
    row = df[df["item_key"] == k].iloc[0]
    once = Once(key)
    with st.form(f"{once.key}_{k}"):
        mg = st.text_area(L("管理层解释", "Management explanation"),
                          row.get("mgmt_explanation") or "")
        au = st.text_area(L("审计人员处理", "Auditor response"),
                          row.get("auditor_response") or "")
        fs = ["待处理", "已要求客户补充", "已解决", "不需处理（附理由）"]
        stt = st.selectbox(L("跟进状态", "Status"), fs,
                           index=fs.index(row["follow_up_status"])
                           if row.get("follow_up_status") in fs else 0)
        if once(st.form_submit_button(L("保存", "Save"))):
            intake.save_followup(c, eid, k, mg or None, au or None, stt, ctx["me"])
            once.done("已保存跟进记录。", "Follow-up saved.")
    once.said()


def _results_table(df: pd.DataFrame) -> None:
    if not len(df):
        return
    view = df.assign(status=df["status"].map(status_label))
    if "entity_name" in view.columns:
        view["entity_name"] = [_who(k, n) for k, n in zip(view["check_id"],
                                                          view["entity_name"])]
    cols = [x for x in ["entity_name", "check_id", "check_name", "status", "account_code",
                        "expected", "actual", "difference", "method", "cause", "source_ref",
                        "mgmt_explanation", "auditor_response", "follow_up_status"]
            if x in view.columns]
    names = {"entity_name": L("公司", "Company"), "check_id": L("检查", "Check"),
             "check_name": L("名称", "Name"), "status": L("结果", "Result"),
             "account_code": L("项目 / 科目", "Item"), "expected": L("预期", "Expected"),
             "actual": L("实际", "Actual"), "difference": L("差异", "Difference"),
             "method": L("方法", "Method"), "cause": L("说明", "Detail"),
             "source_ref": L("来源", "Source"), "mgmt_explanation": L("管理层解释", "Management"),
             "auditor_response": L("审计人员处理", "Auditor"),
             "follow_up_status": L("跟进状态", "Follow-up")}
    out = view[cols].rename(columns=names)
    st.dataframe(out, hide_index=True, width="stretch",
                 column_config=_money(out, [names["expected"], names["actual"],
                                            names["difference"]]))


# ============================================================ module 2: cross-document
def cross_checks_section(c, eid: int, ctx: dict) -> None:
    st.markdown(L("**跨资料勾稽**", "**Cross-document checks**"))
    st.caption(L("X-01 财务报表与映射结果、X-02 序时账与发生额（模块 9 导入时运行）、X-03 科目组成与余额表、"
                 "X-04 集团内部往来、X-05 外币折算、X-06 余额表与集团架构、X-07 至 X-10 客户合并底稿及抵销分录"
                 "（在“3 集团财务数据”导入后运行）、X-11 序时账收入与销项数电票（模块 9 导入发票后运行）。"
                 "差异是向客户询问的事项，不是结论。",
                 "X-01 statements vs mapped TB, X-02 journal vs movements (run in module 9), "
                 "X-03 schedules vs TB, X-04 intercompany, X-05 translation, X-06 TBs vs "
                 "structure, X-07 to X-10 the client's consolidation workpaper and entries "
                 "(run when imported on page 3), X-11 journal revenue vs output e-invoices "
                 "(run when invoices are imported in module 9). A difference is a question "
                 "for the client, not a conclusion."))
    summ = pd.DataFrame(intake.cross_document_checks(c, eid))
    st.dataframe(summ.assign(status=summ["status"].map(status_label)).rename(columns={
        "check_id": L("检查", "Check"), "check_name": L("名称", "Name"),
        "status": L("结果", "Result"), "cause": L("说明", "Detail")}),
        hide_index=True, width="stretch")
    once = Once("x_run")
    if once(st.button(L("运行跨资料勾稽", "Run cross-document checks"), type="primary",
                      key=once.key)):
        try:
            planning.run_cross_checks(c, eid, ctx["me"])
            once.done("已运行跨资料勾稽。", "Cross-document checks run.")
        except ValueError as err:
            st.error(str(err))
    once.said()
    det = planning.cross_results(c, eid)
    if len(det):
        last = det["run_at"].max()
        st.caption(L(f"上次运行：{last}", f"Last run: {last}"))
        show = st.toggle(L("只显示未通过、警告及数据不足", "Only failed / warning / insufficient"),
                         value=True, key="x_only_bad")
        d = det[det["status"] != tb_checks.PASSED] if show else det
        _results_table(d)
        _followup_form(c, eid, d, "x_follow", ctx)
    ic = planning.ic_rows(c, eid)
    if ic:
        with st.expander(L("集团内部往来余额对照（X-04）", "Intercompany balances (X-04)")):
            df = pd.DataFrame(ic).drop(columns=["a_lines", "b_lines"], errors="ignore")
            df = df.rename(columns={
                "company_a": L("公司 A", "Company A"), "a_records": L("A 记录", "A records"),
                "company_b": L("公司 B", "Company B"), "b_records": L("B 记录", "B records"),
                "difference": L("差额", "Difference"), "a_accounts": L("A 科目", "A accounts"),
                "b_accounts": L("B 科目", "B accounts")})
            st.dataframe(df, hide_index=True, width="stretch",
                         column_config=_money(df, [L("A 记录", "A records"),
                                                   L("B 记录", "B records"),
                                                   L("差额", "Difference")]))
            st.caption(L("借方为正、贷方为负：A 的应收与 B 的应付之和应为零。",
                         "Debit positive, credit negative: A's receivable and B's payable "
                         "should sum to zero."))


# ============================================================ module 3: FX
def fx_section(c, eid: int, ctx: dict) -> None:
    fes = planning.foreign_entities(c, eid)
    if not fes:
        return
    st.divider()
    st.markdown(L("**外币报表折算（企业会计准则第19号）**", "**Translation of foreign operations "
                                                     "(CAS 19)**"))
    st.caption(L("资产负债按资产负债表日即期汇率，所有者权益（未分配利润除外）按发生时即期汇率，收入费用按交易发生日"
                 "即期汇率或按系统合理方法确定的近似汇率（平均汇率）折算，差额列示于其他综合收益。汇率由审计人员录入并"
                 "记录来源，系统不自动取数。",
                 "Assets and liabilities at the closing rate, equity (except retained "
                 "earnings) at historical rates, income and expenses at an average rate; "
                 "the difference goes to OCI. Rates are entered with their source."))
    for fe in fes:
        e = fe["entity"]
        r = fe["rates"] or {}
        with st.expander(f"{e['entity_name']}（{e.get('functional_currency')}）"
                         + L(" · 已折算" if fe["basis"] == "translated" else " · 未折算",
                             " · translated" if fe["basis"] == "translated"
                             else " · not translated"), expanded=fe["basis"] != "translated"):
            once = Once(f"fx_{e['entity_id']}")
            with st.form(once.key):
                cc = st.columns(4)
                closing = cc[0].number_input(L("期末汇率", "Closing rate"), 0.0, 1000.0,
                                             float(r.get("closing_rate") or 0.0), format="%.4f")
                average = cc[1].number_input(L("平均汇率", "Average rate"), 0.0, 1000.0,
                                             float(r.get("average_rate") or 0.0), format="%.4f")
                hist = cc[2].number_input(L("历史汇率（实收资本等）", "Historical rate"), 0.0,
                                          1000.0, float(r.get("historical_rate") or 0.0),
                                          format="%.4f")
                op = cc[3].number_input(L("上年末汇率（可选）", "Prior year-end rate (optional)"),
                                        0.0, 1000.0, float(r.get("opening_rate") or 0.0),
                                        format="%.4f")
                ore = st.number_input(L("期初未分配利润人民币金额（来自上年折算报表，可选）",
                                        "Opening retained earnings in RMB (optional)"),
                                      value=float(r["opening_re_cny"]) if r.get(
                                          "opening_re_cny") is not None else None,
                                      placeholder=L("未提供则按历史汇率近似", "Approximated if blank"))
                src = st.text_input(L("汇率来源（必填）", "Rate source (required)"),
                                    r.get("rate_source") or "")
                if once(st.form_submit_button(L("保存汇率", "Save rates"))):
                    try:
                        planning.save_fx(c, eid, e["entity_id"], closing=closing,
                                         average=average, historical=hist,
                                         opening_rate=op or None, opening_re_cny=ore,
                                         source=src, by=ctx["me"])
                        once.done("已保存汇率。", "Rates saved.")
                    except ValueError as err:
                        st.error(str(err))
            if fe["basis"] == "translated":
                s_ = fe["statements"]
                for f in s_["flags"]:
                    st.warning(f)
                fx = s_["fx"]
                st.caption(L(f"折算差额 {fx['translation_difference']:,.2f} 计入其他综合收益；"
                             f"净利润 {fx['net_profit_fc']:,.2f} → 人民币 {fx['net_profit_cny']:,.2f}",
                             f"Translation difference {fx['translation_difference']:,.2f} "
                             f"to OCI; net profit {fx['net_profit_fc']:,.2f} → RMB "
                             f"{fx['net_profit_cny']:,.2f}"))
                df = pd.DataFrame([{L("项目", "Line"): ln["line"],
                                    L("折算汇率", "Rate"): ln.get("rate_basis"),
                                    L("人民币金额", "RMB"): ln["amount"]}
                                   for ln in s_["lines"] if abs(ln["amount"]) >= 0.005])
                st.dataframe(df, hide_index=True, width="stretch", height=260,
                             column_config=_money(df, [L("人民币金额", "RMB")]))
        once.said(corner=True)                   # not in the box: it shuts when the rates are in


# ============================================================ module 4: analytics
def page_analytics(ctx: dict) -> None:
    c, eid = _start(ctx, ("4 初步分析程序", "4 Preliminary Analytical Review"))
    if c is None:
        return
    st.caption(L("风险评估阶段的分析程序（第1211号、第1313号）：比较、比率、结构及异常关系，用于识别可能存在重大错报"
                 "风险的领域。初步分析不构成实质性分析程序：没有形成预期值，也不提供实质性保证。",
                 "Analytical procedures as risk-assessment procedures (CSA 1211 / 1313). "
                 "They are not substantive analytical procedures: no expectation is "
                 "developed and no assurance is obtained."))
    p = planning.analytics_params(c, eid)
    with st.expander(L("参数（示例参数，可按项目调整）", "Parameters (examples, adjustable)")):
        once = Once("an_params")
        with st.form(once.key):
            cc = st.columns(4)
            pct = cc[0].number_input(L("变动比例阈值 %", "Change threshold %"), 0.0, 1000.0,
                                     float(p["pct_threshold"]))
            amt = cc[1].number_input(L("变动金额阈值（0 = 不设）", "Amount threshold (0 = none)"),
                                     0.0, 1e12, float(p["amount_threshold"] or 0.0), step=10000.0)
            pp = cc[2].number_input(L("比率变动（百分点）", "Ratio change (points)"), 0.0, 100.0,
                                    float(p["pp_threshold"]))
            ar = cc[3].number_input(L("应收增长超过收入（百分点）", "AR growth above revenue (pts)"),
                                    0.0, 1000.0, float(p["ar_vs_revenue_pp"]))
            st.caption(L("阈值为项目参数，不是审计准则规定。", "Thresholds are engagement "
                                                    "parameters, not requirements of the "
                                                    "standards."))
            if once(st.form_submit_button(L("保存参数", "Save parameters"))):
                planning.set_setting(c, eid, "analytics", {
                    "pct_threshold": pct, "amount_threshold": amt or None,
                    "pp_threshold": pp, "ar_vs_revenue_pp": ar}, ctx["me"])
                once.done("已保存参数。", "Parameters saved.")
    once.said()
    basis = st.radio(L("比较基础", "Compare with"), planning.COMPARE_BASES, horizontal=True,
                     format_func=lambda b: L(b, {"上期科目余额表": "Prior-year TB",
                                                 "本期期初余额": "Opening balances"}[b]))
    last = planning.get_setting(c, eid, "analytics_findings")
    cols = st.columns([1, 3])
    once = Once("an_run")
    if once(cols[0].button(L("运行初步分析", "Run analytics"), type="primary", key=once.key)):
        n = len(planning.run_analytics(c, eid, ctx["me"], basis)["findings"])
        once.done(f"已运行初步分析：{n} 项需关注。", f"Analytics run: {n} items to look at.")
    once.said()
    if last:
        cols[1].caption(L(f"上次运行：{last['run_at']}（{last['by']}，比较基础：{last['basis']}），"
                          f"{len(last['items'])} 项需关注",
                          f"Last run {last['run_at']} by {last['by']}: "
                          f"{len(last['items'])} items"))
    tabs = st.tabs([L("集团汇总", "Group"), L("单体公司", "Companies"),
                    L("需跟进事项", "Follow-up"), L("数据不足的分析", "Not possible yet")], key="an_tabs")
    with tabs[0]:
        g = planning.group_analysis(c, eid)
        st.info(L("口径：抵销前汇总（不是合并报表）。包含：", "Basis: pre-elimination sum "
                                                  "(not a consolidation). Included: ")
                + "、".join(g["used"]))
        con = pd.DataFrame(g["contributions"])
        if len(con):
            st.markdown(L("**各公司收入、资产及利润贡献**", "**Contribution by company**"))
            con = con.rename(columns={"entity": L("公司", "Company")})
            st.dataframe(con, hide_index=True, width="stretch",
                         column_config=_money(con, [c_ for c_ in con.columns
                                                    if not c_.endswith("%")
                                                    and c_ != L("公司", "Company")]))
        _ratios(g)
        _structure(g)
        _comparisons(g)
    with tabs[1]:
        names = {e: n for e, n in _ent_names(c, eid).items()
                 if intake.current_dataset_id(c, eid, e)}
        if names:
            ent = st.selectbox(L("公司", "Company"), list(names), format_func=names.get,
                               key="an_ent")
            a = planning.entity_analysis(c, eid, ent, basis)
            if a:
                st.caption(L("比较基础：", "Comparison: ") + a["basis"])
                _comparisons(a)
                _ratios(a)
                if a["relationships"]:
                    st.markdown(L("**异常财务关系**", "**Unusual relationships**"))
                    st.dataframe(pd.DataFrame(a["relationships"]).rename(columns={
                        "key": "ID", "item": L("关系", "Relationship"),
                        "detail": L("说明", "Detail")}), hide_index=True, width="stretch")
                if a["opposite"]:
                    st.markdown(L("**科目余额方向异常**", "**Balances on the unusual side**"))
                    st.dataframe(pd.DataFrame(a["opposite"]).rename(columns={
                        "line": L("项目", "Line"), "detail": L("说明", "Detail")}),
                        hide_index=True, width="stretch")
                if a["account_changes"]:
                    st.markdown(L("**新增或消失的一级科目**", "**New or disappeared accounts**"))
                    st.dataframe(pd.DataFrame(a["account_changes"]).rename(columns={
                        "account_code": L("科目", "Account"), "account_name": L("名称", "Name"),
                        "change": L("变化", "Change")}), hide_index=True, width="stretch")
                _structure(a)
    with tabs[2]:
        _analytics_followups(c, eid, ctx, last)
    with tabs[3]:
        g = planning.group_analysis(c, eid)
        st.dataframe(pd.DataFrame(g["insufficient"]).rename(columns={
            "item": L("分析", "Analysis"), "detail": L("原因", "Why")}),
            hide_index=True, width="stretch")
    c.close()


def _comparisons(a: dict) -> None:
    df = pd.DataFrame(a["comparisons"])
    if not len(df):
        st.caption(L("没有可比较的项目。", "Nothing to compare."))
        return
    only = st.toggle(L("只显示超过阈值的变动", "Only changes above the thresholds"), value=False,
                     key=f"an_only_{id(a)}")
    if only:
        df = df[df["significant"]]
    df = df.assign(statement=df["statement"].map({"BS": L("资产负债表", "BS"),
                                                  "IS": L("利润表", "IS")}),
                   significant=df["significant"].map({True: "⚠️", False: ""}))
    out = df[["statement", "line", "current", "comparative", "change", "change_pct", "note",
              "basis", "significant"]].rename(columns={
                  "statement": L("报表", "Statement"), "line": L("项目", "Line"),
                  "current": L("本期", "Current"), "comparative": L("比较期间", "Comparative"),
                  "change": L("变动额", "Change"), "change_pct": L("变动 %", "Change %"),
                  "note": L("说明", "Note"), "basis": L("比较基础", "Basis"),
                  "significant": L("超过阈值", "Above threshold")})
    st.markdown(L("**本期与比较期间**", "**Current vs comparative**"))
    st.dataframe(out, hide_index=True, width="stretch", height=360,
                 column_config=_money(out, [L("本期", "Current"), L("比较期间", "Comparative"),
                                            L("变动额", "Change")]))


def _ratios(a: dict) -> None:
    rows = [{L("比率", "Ratio"): k, L("本期", "Current"): v,
             L("比较期间", "Comparative"): (a.get("prior_ratios") or {}).get(k)}
            for k, v in a["ratios"].items()]
    st.markdown(L("**主要财务比率**", "**Ratios**"))
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    st.caption(L("周转天数按期初、期末平均余额计算；没有比较期间或分母为零时不计算。",
                 "Turnover days use the average of opening and closing; not computed "
                 "without a base."))


def _structure(a: dict) -> None:
    for k, rows in a["structure"].items():
        if rows:
            with st.expander(L(k, {"成本费用结构": "Cost and expense structure",
                                   "资产结构": "Asset structure"}.get(k, k))):
                df = pd.DataFrame(rows).rename(columns={
                    "item": L("项目", "Line"), "amount": L("金额", "Amount"),
                    "share%": L("占比 %", "Share %")})
                st.dataframe(df, hide_index=True, width="stretch",
                             column_config=_money(df, [L("金额", "Amount")]))


def _analytics_followups(c, eid, ctx, last) -> None:
    if not last or not last["items"]:
        st.info(L("尚未运行初步分析，或没有需关注的事项。", "Run the analytics first."))
        return
    fu = planning.analytics_followups(c, eid).set_index("item_key") if len(
        planning.analytics_followups(c, eid)) else pd.DataFrame()
    rows = []
    for f in last["items"]:
        r = fu.loc[f["item_key"]] if len(fu) and f["item_key"] in fu.index else None
        rows.append({**f, "status": r["status"] if r is not None else "待跟进",
                     "mgmt": r["mgmt_explanation"] if r is not None else None,
                     "analysis": r["auditor_analysis"] if r is not None else None,
                     "risk_id": r["risk_id"] if r is not None else None,
                     "procedure": r["further_procedure"] if r is not None else None})
    df = pd.DataFrame(rows)
    st.dataframe(df[["scope", "kind", "item", "detail", "status", "mgmt", "analysis",
                     "procedure"]].rename(columns={
                         "scope": L("范围", "Scope"), "kind": L("类型", "Type"),
                         "item": L("项目", "Item"), "detail": L("说明", "Detail"),
                         "status": L("跟进状态", "Status"), "mgmt": L("管理层解释", "Management"),
                         "analysis": L("审计人员分析", "Auditor analysis"),
                         "procedure": L("后续审计程序", "Further procedure")}),
                 hide_index=True, width="stretch", height=320)
    rk = planning.risks(c, eid)
    risk_opts = {None: NONE} | {int(r.risk_id): f"{r.risk_no} {r.title}" for r in rk.itertuples()}
    keys = {r["item_key"]: f"{r['scope']} · {r['kind']} · {r['item']}" for r in rows}
    k = pick_record(st, L("记录跟进", "Record follow-up"), keys, "an_fu_key")
    row = next(r for r in rows if r["item_key"] == k)
    once = Once("an_fu")
    with st.form(f"{once.key}_{k}"):
        mg = st.text_area(L("管理层解释", "Management explanation"), row["mgmt"] or "")
        an = st.text_area(L("审计人员分析", "Auditor analysis"), row["analysis"] or "")
        cc = st.columns(2)
        stt = cc[0].selectbox(L("跟进状态", "Status"), planning.FOLLOW_STATUSES,
                              index=planning.FOLLOW_STATUSES.index(row["status"])
                              if row["status"] in planning.FOLLOW_STATUSES else 0,
                              format_func=lambda s: L(s, planning.FOLLOW_STATUSES_EN[s]))
        cur_r = int(row["risk_id"]) if row["risk_id"] == row["risk_id"] and row["risk_id"] \
            else None
        rid = cc[1].selectbox(L("关联重大错报风险", "Linked risk"), list(risk_opts),
                              index=list(risk_opts).index(cur_r) if cur_r in risk_opts else 0,
                              format_func=risk_opts.get)
        proc = st.text_input(L("关联后续审计程序", "Further audit procedure"),
                             row["procedure"] or "")
        new_risk = st.checkbox(L("据此在风险登记表中新增一项待评估风险", "Add a risk to assess "
                                                               "from this item"))
        if once(st.form_submit_button(L("保存", "Save"))):
            try:
                # Before the risk is written: a refusal afterwards would leave it behind.
                planning.check_analytics_followup(stt, an)
                if new_risk:
                    line = row["item"] if row["kind"] in ("重大变动", "余额方向异常") else None
                    rid = planning.save_risk(c, eid, {
                        "level": "认定层次" if line else "财务报表层次", "kind": "一般风险",
                        "title": f"{row['item']}：{row['kind']}", "description": row["detail"],
                        "entity_id": _ent_id(c, eid, row["scope"]), "fs_line": line,
                        "assertions": ["准确性、计价和分摊"] if line else [],
                        "source": "初步分析程序", "prompt_key": row["item_key"],
                        "status": "待评估"}, ctx["me"])
                    stt = "已关联风险" if stt == "待跟进" else stt
                planning.save_analytics_followup(c, eid, row, mg or None, an or None, stt,
                                                 rid, proc or None, ctx["me"])
                once.done("已保存跟进记录。" + ("已新增一项待评估风险。" if new_risk else ""),
                          "Follow-up saved." + (" Risk added." if new_risk else ""))
            except ValueError as err:
                st.error(str(err))
    once.said()


def _ent_id(c, eid, name) -> int | None:
    return next((i for i, n in _ent_names(c, eid).items() if n == name), None)


# ============================================================ module 6: risk
RISK_KINDS = ["一般风险", "舞弊风险", risk.REVENUE_FRAUD, risk.OVERRIDE]


def page_risk(ctx: dict) -> None:
    c, eid = _start(ctx, ("6 重大错报风险评估", "6 Risk Assessment"))
    if c is None:
        return
    st.caption(L("第1211号、第1231号、第1141号：了解被审计单位及其环境，识别和评估财务报表层次及认定层次的重大错报"
                 "风险。系统只提供识别提示；是否构成风险、固有风险及控制风险的评估、特别风险的认定均由审计人员作出。",
                 "CSA 1211 / 1231 / 1141. The system only prompts; whether a matter is a "
                 "risk and how it is assessed is the auditor's judgement."))
    issues = planning.presumption_status(c, eid)
    place = st.container()                   # comes and goes, see Once
    for i in issues:
        place.warning(i)
    once = Once("rk_1141")
    if issues and once(place.button(L("记录第1141号要求考虑的两项事项（待评估）",
                                      "Record the two CSA 1141 matters (to assess)"),
                                    key=once.key)):
        n = len(planning.add_presumed_risks(c, eid, ctx["me"]))
        once.done(f"已在风险登记表中新增 {n} 项待评估风险。",
                  f"{n} risks to assess added to the register.")
    once.said()
    tabs = st.tabs([L("风险登记表", "Risk register"), L("风险识别提示", "Prompts"),
                    L("了解被审计单位及其环境", "Understanding the entity")], key="rk_tabs")
    with tabs[0]:
        _risk_register(c, eid, ctx)
    with tabs[1]:
        _risk_prompts(c, eid, ctx)
    with tabs[2]:
        _understanding(c, eid, ctx)
    c.close()


def _risk_register(c, eid, ctx, prefill: dict | None = None) -> None:
    rk = planning.risks(c, eid)
    place = st.container()                   # comes and goes, see Once
    if len(rk):
        v = rk.assign(assertions=rk["assertions"].map(lambda s: "、".join(json.loads(s or "[]"))),
                      is_significant=rk["is_significant"].map({1: "✔", 0: ""}),
                      is_fraud=rk["is_fraud"].map({1: "✔", 0: ""}),
                      rebutted=rk["rebutted"].map({1: L("已推翻", "Rebutted"), 0: ""}))
        place.dataframe(v[["risk_no", "level", "kind", "title", "entity_name", "component_name",
                           "fs_line", "assertions", "inherent_risk", "control_risk",
                           "is_significant", "is_fraud", "rebutted", "status", "response",
                           "updated_by", "updated_at"]].rename(columns={
                            "risk_no": L("编号", "No."), "level": L("层次", "Level"),
                            "kind": L("类别", "Kind"), "title": L("风险", "Risk"),
                            "entity_name": L("公司", "Company"),
                            "component_name": L("组成部分", "Component"),
                            "fs_line": L("报表项目", "FS line"),
                            "assertions": L("认定", "Assertions"),
                            "inherent_risk": L("固有风险", "Inherent"),
                            "control_risk": L("控制风险", "Control"),
                            "is_significant": L("特别风险", "Significant"),
                            "is_fraud": L("舞弊", "Fraud"), "rebutted": L("假定", "Presumption"),
                            "status": L("状态", "Status"), "response": L("总体应对", "Response"),
                            "updated_by": L("更新人", "By"), "updated_at": L("时间", "At")}),
                        hide_index=True, width="stretch")
        place.caption(L("已评估的风险会同步到“7 集团审计范围”及抽样使用的组成部分 / 报表项目风险评级。",
                        "Assessed risks are copied to the component / line risk ratings used "
                        "by scoping and sampling."))
    opts = {0: L("新增风险", "New risk")} | {int(r.risk_id): f"{r.risk_no} {r.title}"
                                         for r in rk.itertuples()}
    sel = pick_record(st, L("新增或修改", "Add or edit"), opts, "rk_sel")
    cur = (planning._records(rk[rk["risk_id"] == sel])[0] if sel else (prefill or {}))
    ents = {None: L("集团层面", "Group level")} | _ent_names(c, eid)
    comps = {None: NONE} | {int(x["component_id"]): x["component_name"]
                            for x in intake.components(c, eid)}
    _, _, fs = intake.reference()
    lines = [NONE] + [r["line"] for r in fs]
    once = Once("rk_form")
    with st.form(f"{once.key}_{sel}"):
        cc = st.columns(3)
        level = cc[0].selectbox(L("层次", "Level"), risk.LEVELS,
                                index=risk.LEVELS.index(cur.get("level") or risk.LEVELS[1]))
        kind = cc[1].selectbox(L("类别", "Kind"), RISK_KINDS,
                               index=RISK_KINDS.index(cur["kind"]) if cur.get("kind")
                               in RISK_KINDS else 0)
        status = cc[2].selectbox(L("状态", "Status"), planning.RISK_STATUSES,
                                 index=planning.RISK_STATUSES.index(cur["status"])
                                 if cur.get("status") in planning.RISK_STATUSES else 0)
        title = st.text_input(L("风险描述", "Risk"), cur.get("title") or "")
        desc = st.text_area(L("具体情况（可能发生什么错报、如何发生）", "What could go wrong"),
                            cur.get("description") or "")
        cc = st.columns(3)
        ent = cc[0].selectbox(L("公司", "Company"), list(ents), format_func=ents.get,
                              index=list(ents).index(cur.get("entity_id"))
                              if cur.get("entity_id") in ents else 0)
        comp = cc[1].selectbox(L("审计组成部分", "Component"), list(comps), format_func=comps.get,
                               index=list(comps).index(cur.get("component_id"))
                               if cur.get("component_id") in comps else 0)
        line = cc[2].selectbox(L("报表项目", "FS line"), lines,
                               index=lines.index(cur["fs_line"]) if cur.get("fs_line")
                               in lines else 0)
        acct = st.text_input(L("相关科目（可选）", "Account (optional)"),
                             cur.get("account_code") or "")
        a_opts = list(dict.fromkeys(risk.TRANSACTION_ASSERTIONS + risk.BALANCE_ASSERTIONS))
        cur_a = cur.get("assertions")
        cur_a = json.loads(cur_a) if isinstance(cur_a, str) else (cur_a or [])
        assertions = st.multiselect(
            L("相关认定（交易类：发生、完整性、准确性、截止、分类、列报；余额类：存在、权利和义务、完整性、"
              "准确性、计价和分摊、分类、列报）", "Assertions"), a_opts,
            default=[a for a in cur_a if a in a_opts],
            format_func=lambda a: L(a, risk.ASSERTIONS_EN.get(a, a)))
        cc = st.columns(3)
        ir_opts = [None] + risk.RATINGS
        ir = cc[0].selectbox(L("固有风险", "Inherent risk"), ir_opts,
                             index=ir_opts.index(cur.get("inherent_risk"))
                             if cur.get("inherent_risk") in ir_opts else 0,
                             format_func=lambda x: x or L("尚未评估", "Not assessed"))
        cr_opts = [None] + risk.CONTROL_RISK
        cr = cc[1].selectbox(L("控制风险（适用时）", "Control risk (if applicable)"), cr_opts,
                             index=cr_opts.index(cur.get("control_risk"))
                             if cur.get("control_risk") in cr_opts else 0,
                             format_func=lambda x: x or L("尚未评估", "Not assessed"))
        sig = cc[2].checkbox(L("特别风险", "Significant risk"), bool(cur.get("is_significant")))
        sig_reason = st.text_input(L("特别风险判断理由", "Why significant"),
                                   cur.get("significance_reason") or "")
        cc = st.columns(2)
        fraud = cc[0].checkbox(L("舞弊风险", "Fraud risk"), bool(cur.get("is_fraud")))
        rebut = cc[1].checkbox(L("认为收入确认舞弊风险假定不适用（仅限收入确认事项）",
                                 "Revenue presumption rebutted"), bool(cur.get("rebutted")))
        rebut_reason = st.text_area(L("推翻假定的判断依据", "Reasons for rebutting"),
                                    cur.get("rebuttal_reason") or "")
        resp = st.text_area(L("总体应对 / 进一步审计程序", "Response / further procedures"),
                            cur.get("response") or "")
        proc = st.text_input(L("关联审计程序（底稿索引）", "Procedures (WP refs)"),
                             cur.get("procedures") or "")
        cc = st.columns(2)
        tests = cc[0].text_input(L("测试结果", "Test results"), cur.get("test_results") or "")
        finds = cc[1].text_input(L("审计发现", "Findings"), cur.get("findings") or "")
        if once(st.form_submit_button(L("保存", "Save"), type="primary")):
            data = {"level": level, "kind": kind, "title": title, "description": desc,
                    "entity_id": ent, "component_id": comp,
                    "fs_line": None if line == NONE else line, "account_code": acct or None,
                    "assertions": assertions, "inherent_risk": ir, "control_risk": cr,
                    "is_significant": sig, "significance_reason": sig_reason,
                    "is_fraud": fraud or kind in (risk.REVENUE_FRAUD, risk.OVERRIDE, "舞弊风险"),
                    "rebutted": rebut and kind == risk.REVENUE_FRAUD,
                    "rebuttal_reason": rebut_reason, "source": cur.get("source") or "审计人员",
                    "prompt_key": cur.get("prompt_key"), "response": resp, "procedures": proc,
                    "test_results": tests, "findings": finds, "status": status}
            try:
                rid = planning.save_risk(c, eid, data, ctx["me"], risk_id=sel or None)
                once.done("已保存风险。", "Risk saved.", choose=("rk_sel", rid))
            except ValueError as err:
                st.error(str(err))
    once.said()


def _risk_prompts(c, eid, ctx) -> None:
    st.caption(L("提示来自初步分析、科目余额、集团内部往来和分录测试。提示不是风险评估结论。",
                 "Prompts come from analytics, balances, intercompany and journal testing. "
                 "They are not assessments."))
    ps = planning.risk_prompts(c, eid)
    if not ps:
        st.info(L("暂无提示。", "No prompts."))
        return
    df = pd.DataFrame(ps)
    df["assertions"] = df["assertions"].map("、".join)
    st.dataframe(df[["entity", "title", "fs_line", "assertions", "detail", "source",
                     "state", "dismiss_reason"]].rename(columns={
                         "entity": L("公司", "Company"), "title": L("提示", "Prompt"),
                         "fs_line": L("报表项目", "FS line"), "assertions": L("可能影响的认定",
                                                                            "Assertions"),
                         "detail": L("依据", "Basis"), "source": L("来源", "Source"),
                         "state": L("处理", "State"), "dismiss_reason": L("不作为风险的理由",
                                                                       "Why not a risk")}),
                 hide_index=True, width="stretch")
    open_ = {p["key"]: f"{p['entity']} · {p['title']}" for p in ps if p["state"] == "待判断"}
    once = Once("rk_prompt")
    if not open_:
        once.said()                              # the last prompt took the form along
        return
    k = st.selectbox(L("处理提示", "Handle a prompt"), list(open_), format_func=open_.get,
                     key="rk_prompt")
    p = next(x for x in ps if x["key"] == k)
    cc = st.columns(2)
    if once(cc[0].button(L("转为风险（待评估）", "Add as a risk to assess"), key=once.key)):
        planning.save_risk(c, eid, {
            "level": "认定层次" if p["fs_line"] else "财务报表层次",
            "kind": "舞弊风险" if p["fraud"] else "一般风险", "title": p["title"],
            "description": p["detail"], "entity_id": p["entity_id"], "fs_line": p["fs_line"],
            "assertions": p["assertions"], "source": p["source"], "prompt_key": p["key"],
            "is_fraud": p["fraud"], "status": "待评估"}, ctx["me"])
        once.done(f"已转为待评估风险：{p['title']}", f"Added as a risk to assess: {p['title']}")
    with cc[1].form(f"{once.key}_no"):
        why = st.text_input(L("不作为风险的理由", "Why not a risk"))
        if once(st.form_submit_button(L("不作为风险", "Not a risk"))):
            try:
                planning.dismiss_prompt(c, eid, k, why, ctx["me"])
                once.done(f"已记录为不作为风险：{p['title']}", f"Not a risk: {p['title']}")
            except ValueError as err:
                st.error(str(err))
    once.said()


def _understanding(c, eid, ctx) -> None:
    ents = {planning.GROUP_ID: L("集团整体", "Group as a whole")} | _ent_names(c, eid)
    ent = st.selectbox(L("对象", "For"), list(ents), format_func=ents.get, key="und_ent")
    u = planning.understanding(c, eid)
    have = {r["topic"]: r for r in planning._records(u[u["entity_id"] == ent])} if len(u) else {}
    once = Once("und")
    with st.form(f"{once.key}_{ent}"):
        vals = {}
        for t in risk.UNDERSTANDING_TOPICS:
            r = have.get(t, {})
            vals[t] = (st.text_area(t, r.get("content") or "", height=80), r.get("source"))
        src = st.text_input(L("信息来源（访谈、文件、观察等）", "Sources"),
                            next((r.get("source") for r in have.values() if r.get("source")),
                                 ""))
        if once(st.form_submit_button(L("保存", "Save"))):
            for t, (content, _) in vals.items():
                if content.strip() or t in have:
                    planning.save_understanding(c, eid, ent, t, content, src or None, ctx["me"])
            once.done("已保存。", "Saved.")
    once.said()
    done = sum(1 for t in risk.UNDERSTANDING_TOPICS if (have.get(t) or {}).get("content"))
    st.caption(L(f"已记录 {done}/{len(risk.UNDERSTANDING_TOPICS)} 个方面。",
                 f"{done}/{len(risk.UNDERSTANDING_TOPICS)} topics recorded."))


# ============================================================ module 7: CSA 1401
def scope_1401(ctx: dict) -> None:
    c = ctx["con"]()
    eid = intake.engagement_id(c)
    if eid is None or not intake.components(c, eid):
        c.close()
        return
    st.subheader(L("重要组成部分及审计工作范围（第1401号）", "Significant components and scope "
                                                      "(CSA 1401)"))
    st.caption(L("依据现行第1401号准则：财务重大性与特别风险分别判断；工作类型由集团项目组确定并记录理由。占比及覆盖率"
                 "仅为分析指标，系统提示所用的百分比是示例参数，不是准则规定；未采用2024年征求意见稿的规则。",
                 "Current CSA 1401: financial significance and significant risks are "
                 "judged separately; the group team chooses the work and records why. "
                 "Shares and coverage are indicators; the % is an example parameter."))
    ov = planning.scoping_overview(c, eid)
    p = ov["params"]
    with st.expander(L("提示参数（示例参数）", "Pointer parameters (examples)")):
        once = Once("sc_params")
        with st.form(once.key):
            pct = st.number_input(L("单个组成部分占比达到 % 时提示可能具有财务重大性",
                                    "Point at financial significance from %"), 0.0, 100.0,
                                  float(p["fin_sig_pct"]))
            ms = st.multiselect(L("考虑的指标", "Measures"), list(group_scoping.MEASURES),
                                default=p["measures"])
            if once(st.form_submit_button(L("保存", "Save"))):
                planning.set_setting(c, eid, "scoping", {"fin_sig_pct": pct, "measures": ms},
                                     ctx["me"])
                once.done("已保存参数。", "Parameters saved.")
    once.said()
    place = st.container()                   # comes and goes, see Once
    for n in ov["notes"]:
        place.warning(n)
    mat = db.active_materiality(c, eid)
    rows = []
    for r in ov["rows"]:
        d = r["decision"] or {}
        rows.append({
            L("组成部分", "Component"): r["component"],
            L("收入 %", "Revenue %"): r["shares"].get("营业收入"),
            L("资产 %", "Assets %"): r["shares"].get("资产总计"),
            L("利润总额 %", "PBT %"): r["shares"].get("利润总额"),
            L("费用 %", "Expenses %"): r["shares"].get("营业成本及期间费用"),
            L("系统提示", "Pointer"): ("📌 " if r["pointer"] else "") + r["pointer_text"],
            L("特别风险", "Significant risks"): "、".join(r["significant_risks"]) or NONE,
            L("内部往来", "Intercompany"): r["intercompany"],
            L("判断", "Significance"): d.get("significance") or L("尚未判断", "Not decided"),
            L("工作类型", "Work"): d.get("work_type") or NONE,
            L("组成部分重要性", "Component materiality"): d.get("component_materiality"),
            L("需重新评估", "Reassess"): "；".join(r["reassess"]) or ""})
    df = pd.DataFrame(rows)
    st.dataframe(df, hide_index=True, width="stretch",
                 column_config=_money(df, [L("组成部分重要性", "Component materiality")]))
    if mat:
        st.caption(L(f"集团财务报表整体的重要性 {mat['pm']:,.0f}；组成部分重要性应低于该金额。",
                     f"Group materiality {mat['pm']:,.0f}; component materiality must be "
                     f"lower."))
    else:
        st.warning(L("尚未确定集团重要性（模块 5），无法检查组成部分重要性。",
                     "No group materiality yet (module 5)."))
    _decision_form(c, eid, ctx, ov, mat)
    cov = planning.scope_coverage(c, eid)
    if len(cov["undecided"]) < len(ov["rows"]):
        st.markdown(L("**覆盖情况（分析指标，不是范围决定因素）**", "**Coverage (indicator only)**"))
        cdf = pd.DataFrame(cov["coverage"]).fillna(0).reset_index().rename(
            columns={"index": L("工作类型", "Work")})
        st.dataframe(cdf, hide_index=True, width="stretch")
        if cov["uncovered"]:
            st.markdown(L("**主要在仅实施集团层面分析程序的组成部分中的报表项目（≥ 整体重要性）**",
                          "**Lines mostly outside detailed work (≥ materiality)**"))
            u = pd.DataFrame(cov["uncovered"]).rename(columns={
                "line": L("项目", "Line"), "not_in_detailed_scope": L("未纳入详细工作金额",
                                                                      "Not in detailed work"),
                "share%": L("占该项目 %", "Share %")})
            st.dataframe(u, hide_index=True, width="stretch",
                         column_config=_money(u, [L("未纳入详细工作金额", "Not in detailed work")]))
            st.caption(L("请考虑是否需要对其他组成部分追加工作，以获取充分、适当的审计证据。",
                         "Consider whether further work on other components is needed."))
    _component_auditors(c, eid, ctx)
    h = planning.decision_history(c, eid)
    if len(h):
        with st.expander(L("范围判断历史版本", "Scope decision history")):
            st.dataframe(h, hide_index=True, width="stretch")
    c.close()


def _decision_form(c, eid, ctx, ov, mat) -> None:
    comps = {r["component_id"]: r for r in ov["rows"]}
    cid = st.selectbox(L("记录 / 修改范围判断", "Record a scope decision"), list(comps),
                       format_func=lambda k: comps[k]["component"], key="sc_comp")
    r = comps[cid]
    d = r["decision"] or {}
    sugg = group_scoping.suggest_work(bool(d.get("financial_significance", r["pointer"])),
                                      bool(d.get("risk_significance", bool(
                                          r["significant_risks"]))))
    once = Once("sc_form")
    with st.form(f"{once.key}_{cid}"):
        st.caption(L("系统提示：", "Pointer: ") + r["pointer_text"] + "；"
                   + L("特别风险：", "Significant risks: ")
                   + ("、".join(r["significant_risks"]) or L("登记表中无", "none recorded")))
        cc = st.columns(2)
        yn = [True, False]
        fin = cc[0].radio(L("对集团具有财务重大性", "Financially significant"), yn, horizontal=True,
                          index=0 if d.get("financial_significance", r["pointer"]) else 1,
                          format_func=lambda b: L("是", "Yes") if b else L("否", "No"))
        rsk = cc[1].radio(L("由于特定性质或情况，可能存在导致集团财务报表重大错报的特别风险",
                            "Likely to include significant risks"), yn, horizontal=True,
                          index=0 if d.get("risk_significance", bool(r["significant_risks"]))
                          else 1, format_func=lambda b: L("是", "Yes") if b else L("否", "No"))
        other = st.text_area(L("其他考虑因素（业务复杂程度、关联交易、内部控制、以前年度审计发现等）",
                               "Other factors"), d.get("other_factors") or "")
        wts = group_scoping.WORK_TYPES
        wt = st.selectbox(L("工作类型", "Type of work"), wts,
                          index=wts.index(d["work_type"]) if d.get("work_type") in wts
                          else wts.index(sugg[0]),
                          format_func=lambda w: ("✓ " if w in sugg else "") + L(
                              w, group_scoping.WORK_TYPES_EN[wts.index(w)]))
        st.caption(L("✓ 表示按准则结构与当前判断对应的工作类型（集团项目组可选择其他类型并说明理由）。",
                     "✓ marks the work types that follow from the current judgements."))
        scope_txt = st.text_input(L("针对的交易、账户余额、披露或特定程序", "Specific balances / "
                                                                     "procedures"),
                                  d.get("specific_scope") or "")
        cc = st.columns(3)
        cm = cc[0].number_input(L("组成部分重要性", "Component materiality"), 0.0, 1e13,
                                float(d.get("component_materiality") or 0.0), step=10000.0)
        cte = cc[1].number_input(L("组成部分实际执行的重要性", "Component performance materiality"),
                                 0.0, 1e13, float(d.get("component_te") or 0.0), step=10000.0)
        rt = cc[2].number_input(L("错报沟通临界值", "Threshold for communicating misstatements"),
                                0.0, 1e13, float(d.get("reporting_threshold") or 0.0),
                                step=1000.0)
        why = st.text_area(L("判断理由（必填）", "Rationale (required)"), d.get("rationale") or "")
        chg = st.text_input(L("修改依据（修改已有判断时必填）", "Reason for change"), "") \
            if d else None
        if once(st.form_submit_button(L("保存范围判断", "Save decision"), type="primary")):
            try:
                planning.save_decision(c, eid, cid, {
                    "financial_significance": fin, "risk_significance": rsk,
                    "other_factors": other, "work_type": wt, "specific_scope": scope_txt,
                    "component_materiality": cm or None, "component_te": cte or None,
                    "reporting_threshold": rt or None, "rationale": why,
                    "change_reason": chg}, ctx["me"])
                once.done("已保存范围判断。", "Scope decision saved.")
            except ValueError as err:
                st.error(str(err))
    once.said()


def _component_auditors(c, eid, ctx) -> None:
    with st.expander(L("组成部分注册会计师", "Component auditors")):
        ca = planning.component_auditors(c, eid)
        place = st.container()               # comes and goes, see Once
        if len(ca):
            place.dataframe(ca.drop(columns=["engagement_id"]), hide_index=True, width="stretch")
        comps = {int(x["component_id"]): x["component_name"] for x in intake.components(c, eid)}
        cid = st.selectbox(L("组成部分", "Component"), list(comps), format_func=comps.get,
                           key="ca_comp")
        cur = planning._records(ca[ca["component_id"] == cid])[0] if len(ca) and \
            cid in set(ca["component_id"]) else {}
        once = Once("ca")
        with st.form(f"{once.key}_{cid}"):
            cc = st.columns(2)
            vals = {}
            labels = {"firm": ("组成部分审计机构", "Firm"), "partner": ("项目负责人", "Partner"),
                      "competence": ("专业胜任能力评价", "Competence"),
                      "independence": ("独立性及职业道德要求", "Independence & ethics"),
                      "communications": ("集团项目组沟通事项", "Communications"),
                      "work_assigned": ("分配的审计工作", "Work assigned"),
                      "involvement": ("集团项目组参与及复核情况", "Group team involvement"),
                      "findings": ("重大审计发现", "Significant findings"),
                      "open_matters": ("未解决事项", "Open matters")}
            for i, (k, lab) in enumerate(labels.items()):
                vals[k] = cc[i % 2].text_input(L(*lab), cur.get(k) or "")
            vals["component_materiality"] = cc[0].number_input(
                L("组成部分重要性", "Component materiality"), 0.0, 1e13,
                float(cur.get("component_materiality") or 0.0), step=10000.0) or None
            vals["reporting_threshold"] = cc[1].number_input(
                L("错报沟通要求（临界值）", "Reporting threshold"), 0.0, 1e13,
                float(cur.get("reporting_threshold") or 0.0), step=1000.0) or None
            vals["status"] = st.selectbox(L("工作完成状态", "Status"), planning.AUDITOR_STATUSES,
                                          index=planning.AUDITOR_STATUSES.index(cur["status"])
                                          if cur.get("status") in planning.AUDITOR_STATUSES
                                          else 0)
            if once(st.form_submit_button(L("保存", "Save"))):
                try:
                    planning.save_component_auditor(c, eid, cid, vals, ctx["me"])
                    once.done(f"已保存：{comps[cid]}。", f"Saved: {comps[cid]}.")
                except ValueError as err:
                    st.error(str(err))
    once.said()


# ============================================================ module 8: PBC
def page_pbc(ctx: dict) -> None:
    c, eid = _start(ctx, ("8 客户资料清单", "8 Client Request List (PBC)"))
    if c is None:
        return
    st.caption(L("根据已收到及缺失的资料、勾稽差异、报表项目、重要性水平、风险和审计范围建议后续资料需求；每条建议注明"
                 "原因，由审计人员决定是否提出。",
                 "Suggestions from what is received or missing, check differences, lines, "
                 "materiality, risks and scope - each with its reason; the auditor decides."))
    df = planning.pbc_requests(c, eid)
    place = st.container()                   # comes and goes, see Once
    if len(df):
        cnt = df["status"].value_counts()
        m = place.columns(5)
        m[0].metric(L("资料需求", "Requests"), len(df))
        m[1].metric(L("待发送", "To send"), int(cnt.get("待发送", 0)))
        m[2].metric(L("已发送 / 部分收到", "Sent / partly"),
                    int(cnt.get("已发送", 0) + cnt.get("部分收到", 0)))
        m[3].metric(L("已收到", "Received"), int(cnt.get("已收到", 0)))
        m[4].metric(L("逾期", "Overdue"), int(df["overdue"].sum()))
    tabs = st.tabs([L("资料清单", "Request list"), L("系统建议", "Suggestions"),
                    L("手工新增", "Add manually")], key="pbc_tabs")
    with tabs[0]:
        _pbc_list(c, eid, ctx, df)
    with tabs[1]:
        _pbc_suggest(c, eid, ctx)
    with tabs[2]:
        _pbc_manual(c, eid, ctx)
    c.close()


def _pbc_list(c, eid, ctx, df) -> None:
    if not len(df):
        st.info(L("尚无资料需求。可从“系统建议”中选择或手工新增。",
                  "No requests yet: pick from the suggestions or add one."))
        return
    v = df.assign(status=[f"{s}{L('（逾期）', ' (overdue)') if o else ''}"
                          for s, o in zip(df["status"], df["overdue"])])
    st.dataframe(v[[k for k in planning.PBC_COLS]].rename(
        columns={k: L(*planning.PBC_HEAD[k]) for k in planning.PBC_COLS}),
        hide_index=True, width="stretch", height=360)
    cc = st.columns(2)
    audit = ctx.get("audit") or (lambda *a, **k: None)
    cc[0].download_button(L("导出中文 Excel", "Export (Chinese)"), planning.pbc_excel(c, eid),
                          "客户资料清单.xlsx", width="stretch", on_click=audit,
                          args=("export", "客户资料清单"),
                          kwargs={"obj": "客户资料清单.xlsx", "rows": len(df)})
    cc[1].download_button(L("导出中英双语 Excel", "Export (bilingual)"),
                          planning.pbc_excel(c, eid, bilingual=True),
                          "客户资料清单_PBC_bilingual.xlsx", width="stretch", on_click=audit,
                          args=("export", "客户资料清单（双语）"),
                          kwargs={"obj": "客户资料清单_PBC_bilingual.xlsx", "rows": len(df)})
    ids = list(df["request_id"])
    rid = st.selectbox(L("更新资料需求", "Update a request"), ids,
                       format_func=lambda r: f"{r} {df.set_index('request_id').loc[r, 'item']}",
                       key="pbc_upd")
    row = df.set_index("request_id").loc[rid]
    files = intake.list_files(c, eid)
    fopts = distinct({int(f.file_id): f"{f.original_name}（{f.doc_type}）"
                      for f in files.itertuples()})
    cur_f = [int(x) for x in json.loads(row["file_ids"] or "[]") if int(x) in fopts]
    once = Once("pbc_upd_form")
    with st.form(f"{once.key}_{rid}"):
        cc = st.columns(3)
        stt = cc[0].selectbox(L("状态", "Status"), pbc.STATUSES,
                              index=pbc.STATUSES.index(row["status"]),
                              format_func=lambda s: L(s, pbc.STATUSES_EN[s]))
        due = cc[1].date_input(L("截止日期", "Due"), _date(row["due_on"], dt.date.today()))
        owner = cc[2].text_input(L("负责人", "Owner"), row["owner"] or "")
        fsel = st.multiselect(L("收到的文件（来自“资料接收”）", "Files received (from page 1)"),
                              list(fopts), default=cur_f, format_func=fopts.get)
        note = st.text_input(L("跟进记录", "Follow-up note"))
        if row["follow_up"]:
            st.caption(row["follow_up"].replace("\n", "  \n"))
        if once(st.form_submit_button(L("保存", "Save"))):
            try:
                planning.update_pbc(c, eid, rid, ctx["me"], status=stt, note=note or None,
                                    file_ids=fsel, due_on=due.isoformat(), owner=owner or None)
                once.done(f"已保存 {rid}。", f"{rid} saved.")
            except ValueError as err:
                st.error(str(err))
    once.said()


def _pbc_suggest(c, eid, ctx) -> None:
    sug = planning.pbc_suggestions(c, eid)
    if not sug:
        st.info(L("暂无新的建议（已提出的资料不会重复建议）。", "No new suggestions."))
        return
    df = pd.DataFrame(sug)
    df.insert(0, "add", False)
    cyc = st.multiselect(L("业务循环", "Cycles"), sorted(df["cycle"].unique()),
                         placeholder=L("全部", "All"), key="pbc_cyc")
    if cyc:
        df = df[df["cycle"].isin(cyc)]
    ed = st.data_editor(df[["add", "cycle", "item", "entity", "fs_line", "reason", "purpose"]]
                        .rename(columns={"add": L("加入", "Add"), "cycle": L("业务循环", "Cycle"),
                                         "item": L("资料", "Document"),
                                         "entity": L("公司", "Company"),
                                         "fs_line": L("报表项目", "FS line"),
                                         "reason": L("建议原因", "Why"),
                                         "purpose": L("用途", "Purpose")}),
                        hide_index=True, width="stretch", height=380,
                        disabled=[L("业务循环", "Cycle"), L("资料", "Document"),
                                  L("公司", "Company"), L("报表项目", "FS line"),
                                  L("建议原因", "Why"), L("用途", "Purpose")], key="pbc_ed")
    picked = df[ed[L("加入", "Add")].values]
    cc = st.columns(3)
    due = cc[0].date_input(L("截止日期", "Due"), dt.date.today() + dt.timedelta(days=10),
                           key="pbc_due")
    owner = cc[1].text_input(L("客户负责人", "Client owner"), key="pbc_owner")
    once = Once("pbc_add")
    if once(cc[2].button(L(f"加入资料清单（{len(picked)}）", f"Add to the list ({len(picked)})"),
                         disabled=not len(picked), type="primary", key=once.key)):
        planning.add_pbc(c, eid, planning._records(picked), ctx["me"], due.isoformat(),
                         owner or None)
        once.done(f"已加入 {len(picked)} 项。", f"{len(picked)} added.")
    once.said()


def _pbc_manual(c, eid, ctx) -> None:
    cyc = st.selectbox(L("业务循环", "Cycle"), list(pbc.CATALOG), key="pbc_m_cyc")
    items = [i for i, _ in pbc.CATALOG[cyc]]
    ents = {None: NONE} | _ent_names(c, eid)
    rk = planning.risks(c, eid)
    risks_ = {None: NONE} | {int(r.risk_id): f"{r.risk_no} {r.title}" for r in rk.itertuples()}
    once = Once("pbc_manual")
    with st.form("pbc_manual_form"):
        item = st.selectbox(L("资料", "Document"), items + [L("其他（下方填写）", "Other")])
        other = st.text_input(L("其他资料名称", "Other document"))
        cc = st.columns(2)
        ent = cc[0].selectbox(L("公司", "Company"), list(ents), format_func=ents.get)
        rid = cc[1].selectbox(L("关联风险", "Risk"), list(risks_), format_func=risks_.get)
        line = cc[0].text_input(L("报表项目", "FS line"))
        proc = cc[1].text_input(L("关联审计程序", "Procedure"))
        purpose = st.text_input(L("资料用途", "Purpose"))
        due = cc[0].date_input(L("截止日期", "Due"), dt.date.today() + dt.timedelta(days=10))
        owner = cc[1].text_input(L("负责人", "Owner"))
        # The key on the button only: owner and due date stay for the next request.
        if once(st.form_submit_button(L("新增", "Add"), key=once.key)):
            name = other if item not in items else item
            try:
                planning.add_pbc(c, eid, [{"cycle": cyc, "item": name, "entity_id": ent,
                                           "fs_line": line or None, "risk_id": rid,
                                           "procedure": proc or None, "purpose": purpose or None,
                                           "reason": "审计人员手工新增"}], ctx["me"],
                                 due.isoformat(), owner or None)
                once.done(f"已新增资料需求：{name}", f"Request added: {name}")
            except ValueError as err:
                st.error(str(err))
    once.said()


# ============================================================ module 9: journal
def journal_section(ctx: dict) -> None:
    c = ctx["con"]()
    eid = intake.engagement_id(c)
    if eid is None or not intake.entities(c, eid):
        st.info(L("请先在“1 客户资料接收”创建项目并建立集团架构。", "Set up the engagement on "
                                                           "page 1 first."))
        c.close()
        return
    st.subheader(L("序时账导入及总体完整性检查", "Journal import and completeness"))
    st.caption(L("导入客户财务系统导出的原始序时账：识别字段、按凭证保留原始行号，检查凭证借贷平衡、编号连续性、重复分录、"
                 "期间，并与科目余额表发生额勾稽（X-02）。分录行、凭证、业务交易和原始单据不是相同的抽样单位，"
                 "抽样单位在“10.1 审计抽样”定义总体时选择。",
                 "Import the client's own journal export: fields are recognised, file rows "
                 "and vouchers are kept, vouchers are checked and the journal is "
                 "reconciled to the TB movements (X-02). The sampling unit is chosen when "
                 "the population is defined (10.1)."))
    tabs = st.tabs([L("导入序时账", "Import"), L("已导入序时账及勾稽", "Imported journals"),
                    L("电子发票（数电票）", "E-invoices (数电票)"),
                    L("银行流水", "Bank statements")], key="td_tabs")
    with tabs[0]:
        _journal_import(c, eid, ctx)
    with tabs[1]:
        _journal_results(c, eid, ctx)
    with tabs[2]:
        import pages_einvoice           # late import: it imports helpers from this module
        pages_einvoice.einvoice_tab(c, eid, ctx)
    with tabs[3]:
        import pages_bank               # V4.4; late import for the same reason
        pages_bank.bank_tab(c, eid, ctx)
    c.close()


def _journal_import(c, eid, ctx) -> None:
    files = intake.list_files(c, eid)
    jf = files[files["doc_type"] == "序时账"] if len(files) else files
    src = "upload"
    if len(jf):
        src = st.radio(L("文件", "File"), ["upload", "received"], horizontal=True,
                       format_func=lambda k: {"upload": L("上传新文件", "Upload"),
                                              "received": L("选择已接收的序时账",
                                                            "Use a received journal")}[k],
                       key="jn_src")
    content = name = fid = None
    if src == "upload":
        up = st.file_uploader(L("序时账文件（Excel / CSV）", "Journal file (Excel / CSV)"),
                              type=["xlsx", "xlsm", "xls", "csv"], key="jn_up")
        if up:
            content, name = up.getvalue(), up.name
    else:
        opts = {int(r.file_id): r.original_name for r in jf.itertuples()}
        fid = pick_record(st, L("已接收的序时账", "Received journal"), opts, "jn_fid")
        try:
            content, name = intake.file_content(c, fid), opts[fid]
        except ValueError as err:
            st.error(str(err))
            return
    if not content:
        return
    try:
        wb = reader.read_workbook(content, name)
    except Exception as err:          # noqa: BLE001 - shown to the user as is
        st.error(L(f"无法读取文件：{err}", f"Cannot read the file: {err}"))
        return
    sheet = st.selectbox(L("工作表", "Sheet"), [s.name for s in wb.sheets], key="jn_sheet")
    sh = wb.sheet(sheet)
    p = fieldwork.parse_journal(sh, name)
    names = _ent_names(c, eid)
    guess = next((i for i, n in names.items() if p["meta"].get("entity_name") and
                  (p["meta"]["entity_name"] in n or n in p["meta"]["entity_name"])), None)
    cc = st.columns(3)
    ent = cc[0].selectbox(L("公司", "Company"), list(names), format_func=names.get,
                          index=list(names).index(guess) if guess in names else 0,
                          key="jn_ent")
    later = any(k in sheet for k in ("期后", "2027")) or (
        p["meta"].get("period_start") or "") > (intake.get_profile(c) or {}).get(
        "period_end", "9999")
    kind = cc[1].radio(L("类别", "Kind"), fieldwork.DOC_KINDS, index=1 if later else 0,
                       format_func=lambda k: L(k, fieldwork.DOC_KINDS_EN[k]), key="jn_kind")
    units = list(UNIT_FACTORS)
    unit = cc[2].selectbox(L("金额单位", "Unit"), units,
                           index=units.index(p["meta"]["unit"]) if p["meta"].get("unit")
                           in units else units.index("元"), key="jn_unit")
    prof = intake.get_profile(c) or {}
    ps = _date(prof.get("period_start"), dt.date(dt.date.today().year, 1, 1))
    pe = _date(prof.get("period_end"), dt.date(dt.date.today().year, 12, 31))
    if kind == fieldwork.DOC_KINDS[1]:
        ps, pe = pe + dt.timedelta(days=1), pe + dt.timedelta(days=31)
    cc = st.columns(2)
    d0 = cc[0].date_input(L("期间开始", "Period from"), ps, key=f"jn_ps_{kind}")
    d1 = cc[1].date_input(L("期间结束", "Period to"), pe, key=f"jn_pe_{kind}")
    labels = p["header"]["labels"]
    col_opts = [None] + list(range(len(labels)))
    mapping = {}
    with st.expander(L("字段识别（可修改）", "Recognised fields (editable)"),
                     expanded=bool(p["missing"])):
        grid = st.columns(3)
        for i, (f, zh) in enumerate(jn.JOURNAL_FIELDS.items()):
            cur = p["fields"].get(f, {}).get("col")
            v = grid[i % 3].selectbox(L(zh, jn.JOURNAL_FIELDS_EN[f]), col_opts,
                                      index=col_opts.index(cur) if cur in col_opts else 0,
                                      format_func=lambda j: NONE if j is None else
                                      f"{j + 1}: {labels[j]}", key=f"jn_f_{sheet}_{f}")
            if v is not None:
                mapping[f] = v
    miss = jn.required_missing(mapping)
    if miss:
        st.error(L("必需字段尚未识别：", "Required fields missing: ") + "、".join(miss))
        return
    try:
        res = fieldwork.standardise_journal(sh, p["header"], mapping, unit,
                                            (d0.isoformat(), d1.isoformat()))
    except ValueError as err:
        st.error(str(err))
        return
    s = res["stats"]
    m = st.columns(6)
    m[0].metric(L("分录行", "Lines"), s["lines"])
    m[1].metric(L("凭证", "Vouchers"), s["vouchers"])
    m[2].metric(L("借方合计", "Debits"), f"{s['debit']:,.2f}")
    m[3].metric(L("贷方合计", "Credits"), f"{s['credit']:,.2f}")
    m[4].metric(L("期间外", "Out of period"), s["out_of_period"])
    m[5].metric(L("排除 / 问题行", "Excluded / issues"), f"{s['excluded']} / {s['issues']}")
    prev = pd.DataFrame(res["lines"][:40])
    if len(prev):
        st.dataframe(prev[["source_row", "voucher_date", "voucher_key", "line_no",
                           "account_code", "account_name", "description", "debit", "credit",
                           "counterparty", "preparer", "reviewer"]],
                     hide_index=True, width="stretch", height=260,
                     column_config=_money(prev, ["debit", "credit"]))
    if res["excluded"] or res["issues"]:
        with st.expander(L("未导入的行", "Rows not imported")):
            st.dataframe(pd.DataFrame(res["excluded"] + res["issues"]), hide_index=True,
                         width="stretch")
    once = Once("jn_import")
    if once(st.button(L("确认导入（生成新的序时账版本）", "Confirm import (new version)"),
                      type="primary", key=once.key)):
        try:
            if fid is None:
                fid, _dup = intake.store_file(c, eid, content, name, "序时账", ctx["me"],
                                              entity_id=ent)
            jds = fieldwork.confirm_journal(c, eid, ent, fid, sheet, res, kind=kind,
                                            period_start=d0.isoformat(),
                                            period_end=d1.isoformat(), unit=unit,
                                            by=ctx["me"], mapping=mapping)
            once.done(f"已导入（编号 {jds}）。", f"Imported (id {jds}).")
        except ValueError as err:
            st.error(str(err))
    once.said()


def _journal_results(c, eid, ctx) -> None:
    ds = fieldwork.journal_datasets(c, eid)
    if not len(ds):
        st.info(L("尚未导入序时账。", "No journal imported yet."))
        return
    v = ds.assign(is_current=ds["is_current"].map({1: "✔", 0: ""}))
    st.dataframe(v[["entity_name", "doc_kind", "version_no", "is_current", "period_start",
                    "period_end", "n_lines", "n_vouchers", "total_debit", "total_credit",
                    "original_name", "source_sheet", "confirmed_by", "confirmed_at"]].rename(
        columns={"entity_name": L("公司", "Company"), "doc_kind": L("类别", "Kind"),
                 "version_no": L("版本", "Version"), "is_current": L("当前", "Current"),
                 "period_start": L("期间开始", "From"), "period_end": L("期间结束", "To"),
                 "n_lines": L("分录行", "Lines"), "n_vouchers": L("凭证", "Vouchers"),
                 "total_debit": L("借方合计", "Debits"), "total_credit": L("贷方合计", "Credits"),
                 "original_name": L("文件", "File"), "source_sheet": L("工作表", "Sheet"),
                 "confirmed_by": L("确认人", "By"), "confirmed_at": L("时间", "At")}),
        hide_index=True, width="stretch",
        column_config=_money(ds, [L("借方合计", "Debits"), L("贷方合计", "Credits")]))
    cur = ds[(ds["is_current"] == 1) & (ds["doc_kind"] == fieldwork.DOC_KINDS[0])]
    if not len(cur):
        return
    opts = {int(r.jds_id): r.entity_name for r in cur.itertuples()}
    jds = st.selectbox(L("查看勾稽结果", "Reconciliation of"), list(opts), format_func=opts.get,
                       key="jn_view")
    res = planning.cross_results(c, eid, "journal")
    res = res[res["ref_id"] == jds]
    _results_table(res)
    _followup_form(c, eid, res[res["status"] != tb_checks.PASSED], f"jn_fu_{jds}", ctx)
    rec = fieldwork.reconciliation(c, eid, jds)
    if rec["rows"]:
        st.markdown(L(f"**X-02 一级科目发生额勾稽**（科目余额表 v{rec['tb_version']}，"
                      f"{'本期发生额' if rec['use'] == 'period' else '本年累计发生额'}，"
                      f"容差 {rec['tolerance']:,.2f}）",
                      f"**X-02 by first-level account** (TB v{rec['tb_version']}, "
                      f"tolerance {rec['tolerance']:,.2f})"))
        df = pd.DataFrame(rec["rows"])
        df["ok"] = df["ok"].map({True: "🟢", False: "🔴"})
        df = df.rename(columns={"account_code": L("科目", "Account"),
                                "account_name": L("名称", "Name"),
                                "tb_debit": L("余额表借方", "TB debit"),
                                "journal_debit": L("序时账借方", "Journal debit"),
                                "debit_diff": L("借方差异", "Debit diff"),
                                "tb_credit": L("余额表贷方", "TB credit"),
                                "journal_credit": L("序时账贷方", "Journal credit"),
                                "credit_diff": L("贷方差异", "Credit diff"),
                                "ok": L("结果", "Result")})
        st.dataframe(df, hide_index=True, width="stretch", height=320,
                     column_config=_money(df, [k for k in df.columns if k not in (
                         L("科目", "Account"), L("名称", "Name"), L("结果", "Result"))]))
    once = Once("jn_rerun")
    if once(st.button(L("按当前科目余额表重新勾稽", "Re-run against the current TB"),
                      key=once.key)):
        fieldwork.run_journal_checks(c, eid, jds, ctx["me"])
        once.done("已按当前科目余额表重新勾稽。", "Checked again against the current TB.")
    once.said()


# ============================================================ module 10.1: population
def population_section(ctx: dict) -> None:
    c = ctx["con"]()
    eid = intake.engagement_id(c)
    if eid is None:
        c.close()
        return
    st.subheader(L("抽样总体定义及完整性", "Population definition and completeness"))
    st.caption(L("第1314号：根据审计目标定义总体及抽样单位，抽样前核对总体完整性。选取特定项目（大额、关键或异常项目）"
                 "逐项测试，不属于审计抽样，也不据以推断总体；剩余部分可采用统计抽样（货币单元抽样）或非统计抽样。"
                 "没有合理依据时，不应仅根据重要性机械计算样本量。",
                 "CSA 1314: define the population and sampling unit for the objective and "
                 "check it is complete before selecting. Specific items are tested in full "
                 "and are not sampling; the remainder can be sampled statistically (MUS) or "
                 "non-statistically."))
    with st.expander(L("选样方式说明", "Selection methods")):
        st.dataframe(pd.DataFrame([{L("类型", "Type"): k,
                                    L("含义", "Meaning"): L(v, sampling.SELECTION_KIND_EN[k])}
                                   for k, v in sampling.SELECTION_KIND.items()]),
                     hide_index=True, width="stretch")
    names = {e: n for e, n in _ent_names(c, eid).items() if fieldwork.current_journal(c, eid, e)}
    pops = fieldwork.populations(c, eid)
    place = st.container()                   # comes and goes, see Once
    if len(pops):
        cur = {e: fieldwork.current_journal(c, eid, e) for e in set(pops["entity_id"])}
        stale = pops[[j != cur.get(e) for e, j in zip(pops["entity_id"], pops["jds_id"])]]
        if len(stale):
            place.warning(L(f"{len(stale)} 个总体基于已被替换的序时账版本定义，请重新定义并重新抽样。",
                            f"{len(stale)} population(s) were defined on a replaced journal "
                            f"version: define them again and re-sample."))
        place.dataframe(pops[["entity_name", "component_name", "fs_line", "side",
                              "sampling_unit", "objective", "assertions", "n_items", "amount",
                              "n_excluded", "excluded_amount", "tb_amount",
                              "completeness_status", "created_by", "created_at"]].assign(
            assertions=pops["assertions"].map(lambda s: "、".join(json.loads(s or "[]"))))
            .rename(columns={"entity_name": L("公司", "Company"),
                             "component_name": L("组成部分", "Component"),
                             "fs_line": L("报表项目", "FS line"), "side": L("方向", "Side"),
                             "sampling_unit": L("抽样单位", "Unit"),
                             "objective": L("审计目标", "Objective"),
                             "assertions": L("认定", "Assertions"),
                             "n_items": L("项目数", "Items"), "amount": L("总体金额", "Amount"),
                             "n_excluded": L("排除项目", "Excluded"),
                             "excluded_amount": L("排除金额", "Excluded amount"),
                             "tb_amount": L("余额表发生额", "TB movement"),
                             "completeness_status": L("完整性", "Completeness"),
                             "created_by": L("定义人", "By"), "created_at": L("时间", "At")}),
            hide_index=True, width="stretch")
    if not names:
        st.info(L("从序时账定义总体：请先在“9 明细数据接收”导入本期序时账。",
                  "Import a journal in module 9 to define a population from it."))
        c.close()
        return
    with st.expander(L("定义新的总体", "Define a population"), expanded=not len(pops)):
        cc = st.columns(3)
        ent = cc[0].selectbox(L("公司", "Company"), list(names), format_func=names.get,
                              key="pop_ent")
        jl = fieldwork.journal_lines(c, fieldwork.current_journal(c, eid, ent))
        lines = sorted({x["fs_line"] for x in jl if x.get("fs_line")})
        if not lines:
            st.warning(L("序时账科目尚未对应到报表项目（请先确认科目映射）。",
                         "Journal accounts are not mapped to statement lines yet."))
            c.close()
            return
        line = cc[1].selectbox(L("报表项目", "FS line"), lines,
                               index=lines.index("营业收入") if "营业收入" in lines else 0,
                               key="pop_line")
        side = cc[2].selectbox(L("发生额方向", "Side"), fieldwork.SIDES,
                               format_func=lambda s: L(s, fieldwork.SIDES_EN[s]), key="pop_side")
        cc = st.columns(2)
        unit = cc[0].selectbox(L("抽样单位", "Sampling unit"), fieldwork.UNITS,
                               format_func=lambda u: L(u, fieldwork.UNITS_EN[u]), key="pop_unit")
        ttype = cc[1].selectbox(L("测试类型", "Test type"), fieldwork.TEST_TYPES, key="pop_tt")
        ex = st.multiselect(L("排除规则（排除项目单独记录）", "Exclusions (recorded)"),
                            list(fieldwork.EXCLUSION_RULES),
                            default=["closing", "negative", "out_of_period"],
                            format_func=lambda k: fieldwork.EXCLUSION_RULES[k], key="pop_ex")
        manual = st.text_input(L("另行排除的凭证（凭证键，逗号分隔，例如 2026-12 记-35）",
                                 "Vouchers to exclude (comma separated)"), key="pop_manual")
        obj = st.text_input(L("审计目标", "Objective"),
                            L(f"测试{line}的{'发生' if side == fieldwork.SIDES[0] else '准确性'}",
                              ""), key="pop_obj")
        asr = st.multiselect(L("认定", "Assertions"), risk.TRANSACTION_ASSERTIONS +
                             [a for a in risk.BALANCE_ASSERTIONS
                              if a not in risk.TRANSACTION_ASSERTIONS],
                             default=["发生"] if side == fieldwork.SIDES[0] else ["完整性"],
                             key="pop_asr")
        try:
            pv = fieldwork.population_preview(c, eid, ent, line, side, unit, ex,
                                              [x for x in manual.split(",") if x.strip()])
        except ValueError as err:
            st.error(str(err))
            c.close()
            return
        m = st.columns(4)
        m[0].metric(L("总体项目", "Items"), pv["n"])
        m[1].metric(L("总体金额", "Amount"), f"{pv['amount']:,.2f}")
        m[2].metric(L("排除", "Excluded"), f"{pv['n_excluded']} / {pv['excluded_amount']:,.2f}")
        m[3].metric(L("余额表发生额", "TB movement"),
                    f"{pv['tb_amount']:,.2f}" if pv["tb_amount"] is not None else NONE)
        msg = pv["completeness_note"]
        jt, tba = pv["journal_side_total"], pv["tb_amount"]
        msg_en = ("Cannot verify: the trial balance has no movement for this line, or the "
                  "line is not mapped" if tba is None else
                  f"Agrees to the trial balance: journal {jt:,.2f} = TB {tba:,.2f} "
                  f"({', '.join(pv['tb_accounts'])})" if pv["completeness_status"].startswith("已")
                  else f"Difference: journal {jt:,.2f}, TB {tba:,.2f}, difference "
                       f"{jt - tba:,.2f} - the population may be incomplete; resolve it "
                       "before sampling")
        (st.success if pv["completeness_status"].startswith("已") else
         st.error if pv["completeness_status"] == "存在差异" else st.warning)(
            L(f"{pv['completeness_status']}：{msg}", msg_en))
        if pv["excluded"]:
            st.dataframe(pd.DataFrame(pv["excluded"])[["voucher_key", "voucher_date",
                                                       "account_code", "description", "amount",
                                                       "exclusion"]],
                         hide_index=True, width="stretch", height=160)
        mark = st.checkbox(L("将该报表项目纳入下方抽样运行（审计人员决定测试该总体）",
                             "Include this line in the sampling run below"), value=True,
                           key="pop_mark")
        once = Once("pop_save")
        if once(st.button(L("保存总体并写入抽样数据", "Save the population"), type="primary",
                          key=once.key)):
            try:
                fieldwork.save_population(c, eid, ent, line, side, unit, ex, ctx["me"],
                                          objective=obj, test_type=ttype, assertions=asr,
                                          manual_exclude=[x for x in manual.split(",")
                                                          if x.strip()],
                                          mark_for_testing=mark)
                once.done(f"已保存总体：{line}。", f"Population saved: {line}.")
            except ValueError as err:
                st.error(str(err))
    once.said(corner=True)                       # not in the box: it shuts after the first one
    c.close()


# ============================================================ module 10.2: JE testing
def je_section(ctx: dict) -> None:
    c = ctx["con"]()
    eid = intake.engagement_id(c)
    if eid is None:
        c.close()
        return
    st.subheader(L("会计分录测试（序时账）", "Journal-entry testing"))
    st.caption(L("第1141号要求测试会计分录及其他调整。规则根据序时账中可获得的字段决定能否执行，缺少字段的规则显示"
                 "为未运行，不显示为通过。异常提示不等于已确认舞弊或错报。阈值为示例参数。",
                 "CSA 1141 journal-entry testing. A rule whose fields are missing is shown "
                 "as not run, never as passed. A flag is not a finding of fraud or error."))
    names = {e: n for e, n in _ent_names(c, eid).items() if fieldwork.current_journal(c, eid, e)}
    if not names:
        st.info(L("请先在“9 明细数据接收”导入本期序时账。", "Import a journal in module 9 first."))
        c.close()
        return
    tabs = st.tabs([L("分录测试规则", "Journal-entry rules"),
                    L("首位数字检验（本福特定律）", "Leading digits (Benford's law)")], key="je_tabs")
    with tabs[0]:
        _je_rules(c, eid, ctx, names)
    with tabs[1]:
        _benford_tab(c, eid, ctx, names)
    c.close()


def _je_rules(c, eid, ctx, names) -> None:
    p = fieldwork.je_params(c, eid)
    with st.expander(L("规则参数（示例参数）", "Rule parameters (examples)")):
        once = Once("je_params")
        with st.form(once.key):
            cc = st.columns(4)
            thr = cc[0].number_input(L("金额阈值", "Amount threshold"), 0.0, 1e13,
                                     float(p["threshold"]), step=10000.0)
            ped = cc[1].number_input(L("期末前天数", "Days before period end"), 1, 60,
                                     int(p["period_end_days"]))
            aft = cc[2].number_input(L("期后冲回检查天数", "Days after period end"), 1, 120,
                                     int(p["after_days"]))
            ru = cc[3].number_input(L("整数金额单位", "Round-amount unit"), 0.0, 1e9,
                                    float(p["round_unit"]), step=1000.0)
            cc = st.columns(3)
            sd = cc[0].number_input(L("拆分交易天数", "Split window (days)"), 1, 31,
                                    int(p["split_days"]))
            sl = cc[1].number_input(L("拆分交易单笔上限", "Split limit"), 0.0, 1e12,
                                    float(p["split_limit"]), step=10000.0)
            rare = cc[2].number_input(L("不常使用科目（全年行数 ≤）", "Rare account (lines ≤)"),
                                      1, 50, int(p["rare_max_lines"]))
            cc = st.columns(3)
            bn = cc[0].number_input(L("JE-14 每个科目同方向最少行数", "JE-14 minimum lines per "
                                      "account and side"), 100, 1_000_000,
                                    int(p["benford_min_n"]), step=100)
            bz = cc[1].number_input(L("JE-14 z 值阈值", "JE-14 z threshold"), 1.0, 10.0,
                                    float(p["benford_z"]), step=0.5)
            bx = cc[2].number_input(L("JE-14 最少超出预期行数", "JE-14 minimum excess lines"),
                                    1, 1000, int(p["benford_min_excess"]))
            kw = st.text_input(L("异常摘要关键词（正则表达式）", "Unusual description keywords"),
                               p["keywords"])
            if p.get("threshold_basis"):
                st.caption(L("金额阈值默认取", "Threshold defaults to ") + p["threshold_basis"])
            if once(st.form_submit_button(L("保存参数", "Save parameters"))):
                planning.set_setting(c, eid, "je_params", {
                    "threshold": thr, "period_end_days": ped, "after_days": aft,
                    "round_unit": ru, "split_days": sd, "split_limit": sl,
                    "rare_max_lines": rare, "keywords": kw, "benford_min_n": bn,
                    "benford_z": bz, "benford_min_excess": bx}, ctx["me"])
                once.done("已保存参数。", "Parameters saved.")
    once.said()
    cc = st.columns([2, 1])
    ent = cc[0].selectbox(L("公司", "Company"), list(names), format_func=names.get,
                          key="je_ent")
    once = Once("je_run")
    if once(cc[1].button(L("运行分录测试", "Run journal-entry tests"), type="primary",
                         key=once.key)):
        try:
            fieldwork.run_je_flags(c, eid, ent, ctx["me"])
            once.done("已运行分录测试。", "Journal-entry tests run.")
        except ValueError as err:
            st.error(str(err))
    once.said()
    nr = fieldwork.je_not_run(c, eid, ent)
    if nr:
        st.warning(L("未运行的规则：", "Rules not run: ") + "；".join(
            f"{r} {L(journal_checks.JE_RULES[r][0], journal_checks.JE_RULES_EN[r])}（{why}）"
            for r, why in nr.items()))
    fl = fieldwork.je_flags(c, eid)
    fl = fl[fl["entity_id"] == ent] if len(fl) else fl
    if len(fl) and set(fl["jds_id"]) != {fieldwork.current_journal(c, eid, ent)}:
        st.warning(L("序时账在上次运行后已重新导入：以下提示基于旧版本，请重新运行分录测试"
                     "（已记录的处理结果按凭证保留）。",
                     "The journal was re-imported after the last run: re-run the tests "
                     "(recorded outcomes are kept by voucher)."))
    if not len(fl):
        st.info(L("尚无提示（或尚未运行）。", "No flags (or not run yet)."))
        return
    fl = fl.assign(review_status=fl["review_status"].fillna("待处理"))
    f = st.columns(3)
    rules = f[0].multiselect(L("规则", "Rule"), sorted(fl["rule"].unique()),
                             placeholder=L("全部", "All"), key="je_rules")
    stts = f[1].multiselect(L("处理状态", "Status"), fieldwork.REVIEW_STATUSES,
                            placeholder=L("全部", "All"), key="je_stts")
    sev = f[2].multiselect(L("风险提示等级", "Severity"), ["High", "Medium", "Low"],
                           placeholder=L("全部", "All"), key="je_sev",
                           format_func=lambda s: L(*SEV[s]))
    v = fl
    if rules:
        v = v[v["rule"].isin(rules)]
    if stts:
        v = v[v["review_status"].isin(stts)]
    if sev:
        v = v[v["severity"].isin(sev)]
    out = v.assign(severity=v["severity"].map(lambda s: f"{SEV_ICON[s]} {L(*SEV[s])}"))[[
        "severity", "rule", "rule_name", "voucher_key", "voucher_date", "account_code",
        "account_name", "counterparty", "description", "amount", "source_row", "message",
        "review_status", "review_note"]].rename(columns={
            "severity": L("等级", "Severity"), "rule": L("规则", "Rule"),
            "rule_name": L("异常类型", "Type"), "voucher_key": L("凭证", "Voucher"),
            "voucher_date": L("日期", "Date"), "account_code": L("科目", "Account"),
            "account_name": L("科目名称", "Account name"), "counterparty": L("往来单位",
                                                                         "Counterparty"),
            "description": L("摘要", "Description"), "amount": L("金额", "Amount"),
            "source_row": L("原始行号", "File row"), "message": L("触发原因", "Why"),
            "review_status": L("处理结果", "Outcome"), "review_note": L("处理说明", "Note")})
    st.dataframe(out, hide_index=True, width="stretch", height=360,
                 column_config=_money(out, [L("金额", "Amount")]))
    keys = {r.flag_key: f"{r.rule} {r.voucher_key} {r.account_code} {r.amount:,.0f}"
            for r in v.itertuples()}
    if not keys:
        return
    k = pick_record(st, L("处理提示", "Review a flag"), keys, "je_key")
    row = fl[fl["flag_key"] == k].iloc[0]
    once = Once("je_rev")
    with st.form(f"{once.key}_{k}"):
        stt = st.selectbox(L("处理结果", "Outcome"), fieldwork.REVIEW_STATUSES,
                           index=fieldwork.REVIEW_STATUSES.index(row["review_status"])
                           if row["review_status"] in fieldwork.REVIEW_STATUSES else 0,
                           format_func=lambda s: L(s, fieldwork.REVIEW_STATUSES_EN[s]))
        note = st.text_area(L("处理说明（检查的凭证及附件、取得的解释、追加的程序）",
                              "Note (documents inspected, explanation, procedures)"),
                            row["review_note"] or "")
        if once(st.form_submit_button(L("保存", "Save"))):
            try:
                fieldwork.save_je_review(c, eid, k, stt, note, ctx["me"])
                once.done("已保存处理结果。", "Outcome saved.")
            except ValueError as err:
                st.error(str(err))
    once.said()


BF_BLUE, BF_SPIKE, BF_INK = "#257de0", "#c8610f", "#344054"


def _benford_chart(res: dict) -> None:
    """Actual share per digit (spikes in amber, labelled) against the law's expectation."""
    import altair as alt
    two = res["digits"] == 2
    spk = {x["digit"] for x in res["spikes"]}
    act, hi, exp = (L("实际占比", "Actual share"), L("显著高于预期", "Significantly above"),
                    L("本福特定律预期", "Benford expectation"))
    df = pd.DataFrame(res["rows"])
    df["d"] = df["digit"].astype(str)
    df["kind"] = df["digit"].map(lambda d: hi if d in spk else act)
    df["series"] = exp
    df["mark"] = df["digit"].map(lambda d: f"▲ {d}" if d in spk else "")
    order = list(df["d"])
    x = alt.X("d:O", sort=order, title=L("前两位数字", "first two digits") if two else
              L("首位数字", "first digit"),
              axis=alt.Axis(labelAngle=0, **({"values": [str(v) for v in range(10, 100, 10)]}
                                             if two else {})),
              scale=alt.Scale(paddingInner=0.25 if two else 0.35))
    cscale = alt.Scale(domain=[act, hi, exp], range=[BF_BLUE, BF_SPIKE, BF_INK])
    color = alt.Color("kind:N", title=None, legend=alt.Legend(orient="top"), scale=cscale)
    tip = [alt.Tooltip("d:N", title=L("数字", "digits")),
           alt.Tooltip("count:Q", title=L("实际行数", "count"), format=","),
           alt.Tooltip("actual:Q", title=L("实际占比", "actual"), format=".2%"),
           alt.Tooltip("expected:Q", title=L("预期占比", "expected"), format=".2%"),
           alt.Tooltip("expected_count:Q", title=L("预期行数", "expected count"), format=",.1f"),
           alt.Tooltip("z:Q", title="z", format=".2f")]
    bars = alt.Chart(df).mark_bar(cornerRadiusEnd=2 if two else 4).encode(
        x=x, y=alt.Y("actual:Q", title=None, axis=alt.Axis(format="%", grid=True,
                                                            gridColor="#e7ebf0")),
        color=color, tooltip=tip)
    line = alt.Chart(df).mark_line(strokeWidth=2, point=alt.OverlayMarkDef(
        size=0 if two else 64, filled=True, stroke="white", strokeWidth=2)).encode(
        x=x, y="expected:Q", color=alt.Color("series:N", scale=cscale, title=None,
                                             legend=alt.Legend(orient="top")), tooltip=tip)
    labels = alt.Chart(df[df["mark"] != ""]).mark_text(dy=-8, color=BF_INK, fontSize=11).encode(
        x=x, y="actual:Q", text="mark:N")
    st.altair_chart((bars + line + labels).resolve_scale(color="shared").properties(height=260),
                    width="stretch")


def _benford_tab(c, eid, ctx, names) -> None:
    from engines import benford
    st.caption(L("本福特定律：自然形成、跨越几个数量级的金额，首位数字为 1 的约占 30.1%，为 9 的约占 4.6%。某个数字"
                 "或数字组合明显偏多（例如报销金额集中在审批限额以下）是查看这些分录的提示，不代表存在舞弊或错报。"
                 "方法参照 Nigrini《Forensic Analytics》（第 2 版）：首位数字、前两位数字检验，逐个数字的 z 检验"
                 "（连续性校正）及平均绝对偏差（MAD）；开源工具 benford_py（BSD-3）作参照，本系统按公式自行实现。"
                 "编号、单价、受限额约束的金额本身不服从该定律；小于 10 的金额不计入。前两位数字有 90 个组合，"
                 "即使金额完全服从该定律，按默认阈值（z ≥ 3.5）约 4% 的总体也会因随机波动出现一个提示（模拟测算）。"
                 "分录测试规则 JE-14 对每个科目同方向的分录行运行前两位数字检验。",
                 "Benford's law: amounts that arise naturally and span several orders of "
                 "magnitude start with 1 about 30.1% of the time and with 9 about 4.6%. A "
                 "digit (or pair) far above expectation - e.g. claims just under an approval "
                 "limit - is a prompt to look at those entries, not a finding. Method after "
                 "Nigrini, Forensic Analytics (2nd ed.): first-digit and first-two-digits "
                 "tests, per-digit z with continuity correction, mean absolute deviation "
                 "(MAD); benford_py (BSD-3) was the reference, the formulas are implemented "
                 "here. Assigned numbers, prices and capped amounts do not follow the law; "
                 "amounts under 10 are left out. With 90 digit pairs, about 4% of "
                 "populations that follow the law exactly still show one spike by chance at "
                 "the default z ≥ 3.5 (simulated). Rule JE-14 runs the first-two-digits "
                 "test per account and side."))
    cc = st.columns([2, 3, 2])
    ent = cc[0].selectbox(L("公司", "Company"), list(names), format_func=names.get,
                          key="bf_ent")
    groups = [g for g in fieldwork.benford_groups(c, eid, ent) if g["n"]]
    if not groups:
        st.info(L("序时账中没有可检验的金额。", "No amounts to test in the journal."))
        return
    side_en = {"借方": "debits", "贷方": "credits"}

    def label(g):
        if g["account_code"] == fieldwork.ALL_LINES:
            return L(f"全部分录行 · {g['side']} · {g['n']:,} 行",
                     f"All lines · {side_en[g['side']]} · {g['n']:,}")
        return L(f"{g['account_code']} {g['account_name']} · {g['side']} · {g['n']:,} 行",
                 f"{g['account_code']} {g['account_name']} · {side_en[g['side']]} · {g['n']:,}")

    by_key = {g["key"]: g for g in groups}
    key = cc[1].selectbox(L("总体（科目及方向）", "Population (account and side)"), list(by_key),
                          format_func=lambda k: label(by_key[k]), key=f"bf_pop_{ent}")
    g = by_key[key]
    digits = cc[2].radio(L("检验", "Test"), [2, 1], horizontal=True,
                         index=0 if g["n"] >= 1000 else 1, key=f"bf_d_{ent}_{key}",
                         format_func=lambda d: L("前两位数字", "First two") if d == 2
                         else L("首位数字", "First digit"))
    p = fieldwork.je_params(c, eid)
    res = fieldwork.benford_analysis(g, digits, p)
    conf = res["conformity"]
    m = st.columns(4)
    m[0].metric(L("参与检验的金额", "Amounts tested"), f"{res['n']:,}",
                help=L(f"小于 10 的 {res['n_small']} 行不计入", f"{res['n_small']} under 10 "
                       f"left out"))
    m[1].metric("MAD", f"{res['mad']:.4f}")
    m[2].metric(L("仅随机误差时的预期 MAD", "MAD from noise alone"),
                f"{res['mad_noise']:.4f}" if res["mad_noise"] else "—")
    m[3].metric(L("符合程度（Nigrini 区间）", "Conformity (Nigrini)"),
                L(benford.CONFORMITY[conf], benford.CONFORMITY_EN[conf]))
    if res["n"] < res["min_n"]:
        st.warning(L(f"金额不足 {res['min_n']:,} 个，不判断符合程度，也不提示异常数字；图表仅供参考。",
                     f"Fewer than {res['min_n']:,} amounts: no conformity and no spikes; "
                     f"the chart is for reference only."))
    else:
        ub = benford.MAD_RANGES[digits][1][0]
        if res["mad_noise"] > ub * 0.8:
            st.caption(L(f"按此数量，即使金额完全服从本福特定律，随机误差也会使 MAD 约为 {res['mad_noise']:.4f}"
                         f"（“可接受”上限 {ub}）。Nigrini 的 MAD 区间按大量数据设定，金额较少时以逐个数字的 z 检验为主。",
                         f"With this many amounts, noise alone gives a MAD of about "
                         f"{res['mad_noise']:.4f} (acceptable up to {ub}). Nigrini's MAD "
                         f"ranges assume large data sets; rely on the per-digit z test."))
    _benford_chart(res)
    with st.expander(L("逐个数字的结果（表格）", "Per-digit results (table)")):
        t = pd.DataFrame(res["rows"]).rename(columns={
            "digit": L("数字", "Digits"), "count": L("实际行数", "Count"),
            "actual": L("实际占比", "Actual"), "expected": L("预期占比", "Expected"),
            "expected_count": L("预期行数", "Expected count"), "excess": L("超出行数", "Excess"),
            "z": "z"})
        st.dataframe(t, hide_index=True, width="stretch", height=280, column_config={
            L("实际占比", "Actual"): st.column_config.NumberColumn(format="percent"),
            L("预期占比", "Expected"): st.column_config.NumberColumn(format="percent"),
            L("预期行数", "Expected count"): st.column_config.NumberColumn(format="%.1f"),
            L("超出行数", "Excess"): st.column_config.NumberColumn(format="%.1f"),
            "z": st.column_config.NumberColumn(format="%.2f")})
    if not res["spikes"]:
        if res["n"] >= res["min_n"]:
            st.success(L(f"没有数字显著高于预期（z ≥ {p['benford_z']}，且至少超出 "
                         f"{p['benford_min_excess']} 行）。",
                         f"No digit significantly above expectation (z ≥ {p['benford_z']} "
                         f"and at least {p['benford_min_excess']} more lines)."))
        return
    st.markdown(L("**显著高于预期的数字**", "**Digits significantly above expectation**"))
    for s in res["spikes"]:
        where = "；".join(L(f"其中 {b['count']} 行在 {b['low']:,.0f} 至 {b['high'] - 0.01:,.2f}"
                           f"（按该数量级行数预期约 {b['expected']:.1f} 行）",
                           f"{b['count']} between {b['low']:,.0f} and {b['high'] - 0.01:,.2f} "
                           f"(about {b['expected']:.1f} expected at that magnitude)")
                         for b in s["bands"])
        with st.expander(L(f"▲ {s['digit']}：实际 {s['count']} 行，预期约 {s['expected_count']:.1f} 行，"
                           f"z = {s['z']:.2f}", f"▲ {s['digit']}: {s['count']} lines, about "
                           f"{s['expected_count']:.1f} expected, z = {s['z']:.2f}")
                         + (f" — {where}" if where else "")):
            ls = pd.DataFrame(s["lines"])
            ls["amount"] = ls.apply(benford.line_amount, axis=1)
            cols = ["voucher_key", "voucher_date", "account_code", "description", "counterparty",
                    "amount", "source_row"]
            out = ls[cols].sort_values("amount", ascending=False).rename(columns={
                "voucher_key": L("凭证", "Voucher"), "voucher_date": L("日期", "Date"),
                "account_code": L("科目", "Account"), "description": L("摘要", "Description"),
                "counterparty": L("往来单位", "Counterparty"), "amount": L("金额", "Amount"),
                "source_row": L("原始行号", "File row")})
            st.dataframe(out, hide_index=True, width="stretch", height=min(38 + 35 * len(out), 320),
                         column_config=_money(out, [L("金额", "Amount")]))
    st.caption(L("每个科目同方向的分录行达到 JE-14 最少行数时，分录测试规则会把集中数量级内的分录列为提示，"
                 "在“分录测试规则”中逐条处理。",
                 "When an account and side has at least JE-14's minimum lines, the lines in "
                 "the magnitude holding the excess are listed as JE-14 flags under "
                 "Journal-entry rules, to be reviewed one by one."))


# ============================================================ module 12: misstatements
def page_misstatements(ctx: dict) -> None:
    c, eid = _start(ctx, ("12 审计错报管理", "12 Misstatements"))
    if c is None:
        return
    st.caption(L("第1251号、第1401号：累积审计中识别的错报（明显微小的除外），区分事实错报、判断错报及推断错报，"
                 "单独及汇总评价未更正错报，同时考虑金额、性质及发生的环境。客户原始科目余额表不被修改，"
                 "审计调整后余额表单独列示。",
                 "CSA 1251 / 1401: accumulate misstatements, evaluate uncorrected ones "
                 "individually and in aggregate, considering size and nature. The client's "
                 "TB is never changed."))
    items = fieldwork.misstatement_items(c, eid)
    mat = db.active_materiality(c, eid) or {}
    s = fieldwork.misstatement_summary(c, eid)
    m = st.columns(5)
    m[0].metric(L("未更正错报", "Uncorrected"), s["uncorrected"])
    m[1].metric(L("已更正错报", "Corrected"), s["corrected"])
    m[2].metric(L("未更正：对利润总额净影响", "Uncorrected: net effect on PBT"),
                f"{s['net_pl']:,.0f}")
    m[3].metric(L("未更正：绝对值合计", "Uncorrected: gross"), f"{s['gross_pl']:,.0f}")
    m[4].metric(L("整体重要性 / 实际执行", "PM / TE"),
                f"{mat.get('pm') or 0:,.0f} / {mat.get('te') or 0:,.0f}" if mat else NONE)
    place = st.container()                   # comes and goes, see Once
    for w in s["warnings"]:
        place.warning(w)
    st.caption(s["note"])
    tabs = st.tabs([L("错报清单", "Misstatements"), L("新增 / 修改", "Add / edit"),
                    L("未更正错报汇总", "Uncorrected summary"),
                    L("审计调整后科目余额表", "Adjusted trial balance")], key="mis_tabs")
    with tabs[0]:
        _mis_list(c, eid, ctx, items)
    with tabs[1]:
        _mis_form(c, eid, ctx, items)
    with tabs[2]:
        _mis_summary(s)
    with tabs[3]:
        _adjusted_tb(c, eid)
    c.close()


def _mis_list(c, eid, ctx, items) -> None:
    if not items:
        st.info(L("尚未记录错报。", "No misstatements recorded."))
        return
    rows = []
    for m in items:
        e = m["effects"]
        rows.append({L("编号", "No."): m["mis_no"], L("公司", "Company"): m["entity_name"],
                     L("组成部分", "Component"): m["component_name"],
                     L("类型", "Type"): L(m["type"], misstatements.TYPES_EN[m["type"]]),
                     L("性质", "Kind"): L(m["kind"], misstatements.KINDS_EN[m["kind"]]),
                     L("描述", "Description"): m["description"],
                     L("利润总额影响", "PBT effect"): e["pl_before_tax"],
                     L("资产影响", "Assets"): e["assets"], L("负债影响", "Liabilities"):
                         e["liabilities"],
                     L("披露金额", "Disclosure amount"): m.get("amount"),
                     L("状态", "Status"): L(m["status"], misstatements.STATUSES_EN[m["status"]]),
                     L("性质重大", "Qualitative"): "✔" if m.get("qualitative") else "",
                     L("以前年度", "Prior year"): "✔" if m.get("prior_year") else "",
                     L("管理层反馈", "Management"): m.get("mgmt_response"),
                     L("复核", "Review"): m.get("review_status"),
                     L("复核人", "Reviewer"): m.get("reviewed_by")})
    df = pd.DataFrame(rows)
    st.dataframe(df, hide_index=True, width="stretch",
                 column_config=_money(df, [L("利润总额影响", "PBT effect"), L("资产影响", "Assets"),
                                           L("负债影响", "Liabilities"),
                                           L("披露金额", "Disclosure amount")]))
    for kind, title in (("审计调整分录", ("审计调整分录（AJE）", "Audit adjusting entries")),
                        ("审计重分类分录", ("审计重分类分录（RJE）", "Reclassification entries"))):
        ls = [dict(x, mis_no=m["mis_no"], status=m["status"]) for m in items
              if m["kind"] == kind for x in m["lines"]]
        if ls:
            with st.expander(L(*title)):
                d = pd.DataFrame(ls)[["mis_no", "status", "account_code", "account_name",
                                      "fs_line", "debit", "credit"]]
                st.dataframe(d, hide_index=True, width="stretch",
                             column_config=_money(d, ["debit", "credit"]))
    if ctx.get("can_review"):
        ids = {m["mis_id"]: f"{m['mis_no']} {m['description'][:30]}" for m in items}
        once = Once("mis_review")
        k = pick_record(st, L("复核", "Review"), ids, "mis_rev_key")
        with st.form(once.key):
            stt = st.selectbox(L("复核结果", "Result"), fieldwork.REVIEW[1:])
            if once(st.form_submit_button(L("保存复核", "Save review"))):
                try:
                    fieldwork.review_misstatement(c, eid, k, stt, ctx["me"])
                    once.done(f"已保存复核结果：{ids[k]}", f"Review saved: {ids[k]}")
                except ValueError as err:
                    st.error(str(err))
        once.said()


def _mis_form(c, eid, ctx, items) -> None:
    opts = {0: L("新增错报", "New")} | {m["mis_id"]: f"{m['mis_no']} {m['description'][:30]}"
                                       for m in items}
    pre = st.session_state.pop("mis_prefill", None)
    sel = pick_record(st, L("新增或修改", "Add or edit"), opts, "mis_sel")
    cur = next((m for m in items if m["mis_id"] == sel), None) or pre or {}
    names = _ent_names(c, eid)
    cc = st.columns(4)
    ent = cc[0].selectbox(L("公司", "Company"), list(names), format_func=names.get,
                          index=list(names).index(cur["entity_id"]) if cur.get("entity_id")
                          in names else 0, key=f"mis_ent_{sel}")
    typ = cc[1].selectbox(L("错报类型", "Type"), misstatements.TYPES,
                          index=misstatements.TYPES.index(cur["type"]) if cur.get("type")
                          in misstatements.TYPES else 0,
                          format_func=lambda t: L(t, misstatements.TYPES_EN[t]),
                          key=f"mis_type_{sel}")
    kind = cc[2].selectbox(L("性质", "Kind"), misstatements.KINDS,
                           index=misstatements.KINDS.index(cur["kind"]) if cur.get("kind")
                           in misstatements.KINDS else 0,
                           format_func=lambda t: L(t, misstatements.KINDS_EN[t]),
                           key=f"mis_kind_{sel}")
    stt = cc[3].selectbox(L("更正状态", "Status"), misstatements.STATUSES,
                          index=misstatements.STATUSES.index(cur["status"]) if cur.get("status")
                          in misstatements.STATUSES else 0,
                          format_func=lambda t: L(t, misstatements.STATUSES_EN[t]),
                          key=f"mis_stt_{sel}")
    desc = st.text_area(L("错报描述", "Description"), cur.get("description") or "",
                        key=f"mis_desc_{sel}")
    accts = fieldwork.tb_accounts(c, eid, ent)
    a_opts = [a["account_code"] for a in accts]
    a_lab = {a["account_code"]: f"{a['account_code']} {a['account_name'] or ''} → "
                                f"{a['fs_line'] or L('未映射', 'unmapped')}" for a in accts}
    amount = tax = None
    if kind != "列报及披露错报":
        base = pd.DataFrame(cur.get("lines") or [], columns=["account_code", "debit", "credit"])
        if not len(base):
            base = pd.DataFrame([{"account_code": None, "debit": 0.0, "credit": 0.0}] * 2)
        ed = st.data_editor(base[["account_code", "debit", "credit"]], num_rows="dynamic",
                            width="stretch", key=f"mis_lines_{sel}_{ent}",
                            column_config={
                                "account_code": st.column_config.SelectboxColumn(
                                    L("科目（来自当前科目余额表）", "Account (current TB)"),
                                    options=a_opts, width="large"),
                                "debit": st.column_config.NumberColumn(L("借方", "Debit"),
                                                                       format="localized"),
                                "credit": st.column_config.NumberColumn(L("贷方", "Credit"),
                                                                        format="localized")})
        lines = planning._records(ed)
        d = sum(float(x.get("debit") or 0) for x in lines)
        cr = sum(float(x.get("credit") or 0) for x in lines)
        st.caption(L(f"借方合计 {d:,.2f} · 贷方合计 {cr:,.2f}", f"Debits {d:,.2f} · credits "
                                                          f"{cr:,.2f}")
                   + (" ⚠️" if abs(d - cr) > 0.01 else " ✔"))
        with st.expander(L("科目对照", "Accounts")):
            st.caption("；".join(a_lab[a] for a in a_opts[:200]))
        tax = st.number_input(L("所得税影响（可选；分录中含所得税费用科目时可不填）",
                                "Tax effect (optional)"), value=float(cur.get("tax_effect") or 0),
                              key=f"mis_tax_{sel}")
    else:
        lines = []
        amount = st.number_input(L("涉及金额", "Amount involved"), 0.0, 1e13,
                                 float(cur.get("amount") or 0.0), step=10000.0,
                                 key=f"mis_amt_{sel}")
    dis = st.text_input(L("披露影响", "Disclosure effect"), cur.get("disclosure_effect") or "",
                        key=f"mis_dis_{sel}")
    cc = st.columns(2)
    found = cc[0].text_input(L("发现程序", "Found by"), cur.get("found_by") or "",
                             key=f"mis_found_{sel}")
    evid = cc[1].text_input(L("相关审计证据（底稿索引）", "Evidence ref"),
                            cur.get("evidence_ref") or "", key=f"mis_ev_{sel}")
    mg = st.text_input(L("管理层反馈", "Management response"), cur.get("mgmt_response") or "",
                       key=f"mis_mg_{sel}")
    cc = st.columns(2)
    q = cc[0].checkbox(L("性质上可能重大（金额以外的因素）", "Possibly material by nature"),
                       bool(cur.get("qualitative")), key=f"mis_q_{sel}")
    py = cc[1].checkbox(L("以前年度未更正错报对本期的影响", "Prior-year uncorrected"),
                        bool(cur.get("prior_year")), key=f"mis_py_{sel}")
    qr = st.text_input(L("性质因素说明", "Nature factors"), cur.get("qualitative_reason") or "",
                       key=f"mis_qr_{sel}")
    ev = st.text_area(L("审计人员评价", "Auditor evaluation"), cur.get("auditor_evaluation") or "",
                      key=f"mis_ev2_{sel}")
    rk = planning.risks(c, eid)
    risks_ = {None: NONE} | {int(r.risk_id): f"{r.risk_no} {r.title}" for r in rk.itertuples()}
    rid = st.selectbox(L("关联风险", "Risk"), list(risks_), format_func=risks_.get,
                       index=list(risks_).index(cur.get("risk_id")) if cur.get("risk_id")
                       in risks_ else 0, key=f"mis_rk_{sel}")
    once = Once("mis_save")
    if once(st.button(L("保存错报", "Save"), type="primary", key=f"{once.key}_{sel}")):
        try:
            mid = fieldwork.save_misstatement(c, eid, {
                "entity_id": ent, "type": typ, "kind": kind, "description": desc,
                "amount": amount, "tax_effect": tax or None, "disclosure_effect": dis or None,
                "found_by": found or None, "evidence_ref": evid or None,
                "mgmt_response": mg or None, "status": stt, "qualitative": q,
                "qualitative_reason": qr or None, "prior_year": py,
                "auditor_evaluation": ev or None, "risk_id": rid,
                "source_key": cur.get("source_key")}, lines, ctx["me"], mis_id=sel or None)
            once.done("已保存，等待复核。", "Saved - awaiting review.", choose=("mis_sel", mid))
        except ValueError as err:
            st.error(str(err))
    once.said()


def _mis_summary(s: dict) -> None:
    if s["by_line"]:
        st.markdown(L("**按报表项目（未更正，借方为正）**", "**By statement line (uncorrected, "
                                                   "debit positive)**"))
        df = pd.DataFrame([{L("项目", "Line"): k, L("金额", "Amount"): v}
                           for k, v in s["by_line"].items()])
        st.dataframe(df, hide_index=True, width="stretch",
                     column_config=_money(df, [L("金额", "Amount")]))
    if s["by_component"]:
        st.markdown(L("**按组成部分（未更正）**", "**By component (uncorrected)**"))
        df = pd.DataFrame([{L("组成部分", "Component"): k, L("笔数", "Count"): v["n"],
                            L("利润总额净影响", "Net PBT effect"): v["pl"],
                            L("绝对值合计", "Gross"): v["gross"]}
                           for k, v in s["by_component"].items()])
        st.dataframe(df, hide_index=True, width="stretch",
                     column_config=_money(df, [L("利润总额净影响", "Net PBT effect"),
                                               L("绝对值合计", "Gross")]))
    if s["disclosure"]:
        st.info(L("列报及披露错报（单独评价）：", "Presentation / disclosure misstatements "
                                          "(evaluated separately): ") + "、".join(s["disclosure"]))
    if s["below_sad"]:
        st.caption(L("低于明显微小错报临界值：", "Below the clearly trivial threshold: ")
                   + "、".join(s["below_sad"]))


def _adjusted_tb(c, eid) -> None:
    names = {e: n for e, n in _ent_names(c, eid).items() if intake.current_dataset_id(c, eid, e)}
    if not names:
        return
    ent = st.selectbox(L("公司", "Company"), list(names), format_func=names.get, key="atb_ent")
    rows = fieldwork.adjusted_tb(c, eid, ent)
    df = pd.DataFrame(rows)
    if not len(df):
        return
    only = st.toggle(L("只显示有调整的科目", "Only adjusted accounts"), value=True, key="atb_only")
    if only:
        df = df[(df["corrected_adj"].abs() > 0.005) | (df["uncorrected"].abs() > 0.005)]
    df = df.rename(columns={"account_code": L("科目", "Account"),
                            "account_name": L("名称", "Name"), "level": L("级次", "Level"),
                            "client": L("客户余额（借正贷负）", "Client (Dr+)"),
                            "corrected_adj": L("已更正调整", "Corrected adjustments"),
                            "adjusted": L("审计调整后余额", "Adjusted"),
                            "uncorrected": L("未更正错报（未计入）", "Uncorrected (not applied)")})
    st.dataframe(df, hide_index=True, width="stretch", height=380,
                 column_config=_money(df, [k for k in df.columns if k not in (
                     L("科目", "Account"), L("名称", "Name"), L("级次", "Level"))]))
    st.caption(L("客户原始科目余额表未被修改：调整后余额 = 客户余额 + 已更正调整；未更正错报单列。",
                 "The client's TB is unchanged: adjusted = client + corrected adjustments; "
                 "uncorrected misstatements are shown apart."))
