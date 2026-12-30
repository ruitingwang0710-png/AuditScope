"""
pages_cn.py - Pages 1-3: client data intake, validation & mapping, group data
============================================================================
The P0 workflow under the PRC standards. Every action calls intake.py (the
same functions the tests and the demo builder use); this module only lays
out the screens. Text is Chinese by default, English when the user switches.
"""
from __future__ import annotations

import io
import os
import time
import zipfile
from collections import Counter

import pandas as pd
import streamlit as st
from streamlit.errors import StreamlitAPIException

import intake
import protect
import standards
from engines import coa_mapping, tb_checks, tb_versions
from ingest import header as hdr
from ingest import reader, trial_balance
from screen import literal

NONE = "—"


def L(zh: str, en: str) -> str:
    """Text in the selected language (Chinese by default)."""
    return en if st.session_state.get("lang") == "en" else zh


def distinct(opts: dict) -> dict:
    """Records with the same text in a drop-down get their number. The browser knows an option by
    its text only, and of two equal ones the last is always taken: when a client sent a corrected
    file under the old name, the new one was shown and the old one read."""
    n, nth, out = Counter(opts.values()), Counter(), {}
    for k, t in opts.items():
        nth[t] += 1
        out[k] = t if n[t] == 1 else f"{t} #{k if isinstance(k, int) else nth[t]}"
    return out


def _kept(name: str) -> dict:
    return st.session_state.setdefault(name, {})


DOUBLE_CLICK = 0.7         # seconds between the work of a click and a second one that belongs to it
SAID = 3                   # seconds for which what was said is said again if the page starts anew


def choose(key: str, record) -> None:
    """The app itself chooses in the list of this key (see keep_choice)."""
    _kept("_choose")[key] = record, time.monotonic(), False


def keep_choice(opts: dict, key: str) -> None:
    """Before a list {record: text} is drawn. The browser remembers the choice by its text on
    screen. When that text has changed (the record was edited or renamed), the choice is handed
    over again, or the next click would send the old text and fall back to the first record.
    The second of two quick clicks still sends the old one, so the earlier texts are known, too;
    and what the app itself has chosen stays chosen for as long as such a click can come. A
    record that is gone gives way to the first one."""
    now, held = st.session_state.get(key), _kept("_choose")
    last, texts = st.session_state.get(key + "_texts", ({}, {}))
    want = [now, texts.get(now)]
    if key in held:
        record, at, used = held[key]
        if not used or st.session_state.get("_run_at", at) - at < DOUBLE_CLICK:
            want.insert(0, record)
            held[key] = record, at, True
    v = next((x for x in [*want, *opts] if x in opts), None)
    if opts and (v != now or last.get(v, opts[v]) != opts[v]):
        st.session_state[key] = v
    st.session_state[key + "_texts"] = opts, {**texts, **{t: k for k, t in opts.items()}}


def pick_record(box, label: str, opts: dict, key: str):
    """A drop-down of records. One just saved (Once.done(choose=...)) becomes the choice: a second
    Save then changes it and adds no copy."""
    opts = distinct(opts)
    keep_choice(opts, key)
    return box.selectbox(label, list(opts), format_func=opts.get, key=key)


def rerun_part() -> None:
    """In a part of the page that runs by itself (st.fragment): draw it again. A click there may
    come together with one on the page; then the whole page is running, and is drawn again."""
    try:
        st.rerun(scope="fragment")
    except StreamlitAPIException:
        st.rerun()


class Once:
    """A form or button that does its work once per click, and says so afterwards.

    A second click while the page still works on the first starts it again with the same button
    pressed: the record was written twice, or the next one in the list was changed as well. After
    its work the button therefore has another key, and a click on the old one finds nothing; one
    on the new button within DOUBLE_CLICK still belongs to the first. This needs one run at a
    time in a window (fastReruns = false in .streamlit/config.toml), or both write side by side.

    The first run may also stop before it has done anything; the second click then does the work,
    and must bring the same input. A form with clear_on_submit is emptied by the browser at the
    first click: the files of the second were none, and nothing was received.

    A message right before st.rerun() is wiped out unread: done() keeps it for the next run, where
    said() shows it - at the button, not a screen above it, and not in a box that folds. Buttons
    that share the guard are named "group.place": each place shows its own message.

    What the save makes come or go above the button (a warning, the first line of a list) is drawn
    into a container that is always there. Else the form or the tabs below move by one place, the
    browser tears them down and builds them anew, and jumps to the top of the page meanwhile.

    On a read-only copy nothing is saved, whatever the button says (V5.7: main.py sets
    _readonly)."""

    def __init__(self, name: str, now: float | None = None):
        # Fetched before the work: a second click can cut in at every look into session_state,
        # also between the write and the note that it is done. A plain dict has no such gap.
        self.all, self.choose, self.name, self.out = _kept("_once"), _kept("_choose"), name, []
        self.copy = st.session_state.get("_readonly", False)
        self.group = name.split(".")[0]
        self.n, at, text, more, place = self.all.get(self.group,
                                                     (0, float("-inf"), [], None, ""))
        self.key = f"{self.group}#{self.n}"
        if now is None:                      # when the run began; an on_click runs before that
            now = st.session_state.get("_run_at", time.monotonic())
        self.since = now - at
        # Also for the run that a second click starts, or it would wipe the message out.
        self.text, self.more = (text, more) if self.since < SAID and place == name else ([], None)
        if more is not None and self.since >= SAID:          # a full account number does not stay
            self.all[self.group] = self.n, at, [], None, place

    def __call__(self, pressed: bool) -> bool:
        return pressed and self.since > DOUBLE_CLICK

    def say(self, zh: str, en: str, kind: str = "success") -> None:
        self.out.append((kind, zh, en))

    def noted(self, zh: str = "", en: str = "", choose: tuple | None = None, more=None) -> None:
        """Right after the write. The texts are plain: L() would be one of the gaps."""
        if zh:
            self.say(zh, en)
        if self.copy and any(kind == "success" for kind, *_ in self.out):
            self.out = [("warning", "这是只读副本，刚才的更改没有保存。",
                         "This is a read-only copy: the change was not saved.")]
        self.all[self.group] = self.n + 1, time.monotonic(), self.out, more, self.name
        if choose:
            self.choose[choose[0]] = choose[1], time.monotonic(), False

    def done(self, *args, **kw) -> None:
        self.noted(*args, **kw)
        st.rerun()

    def said(self, corner: bool = False) -> None:
        """corner: in the corner of the window, too, where the button does not keep its place: a box
        that shuts itself takes it away, a table that comes in above pushes it down."""
        with st.container():          # there without a message too: what is below keeps its place
            for kind, zh, en in self.text:
                getattr(st, kind)(L(zh, en))
                if corner:
                    st.toast(L(zh, en))

    @staticmethod
    def other_engagement() -> None:
        """What was said belongs to one engagement, except what module 14 says about engagements.
        The count goes on: archiving the open one is itself a click that opens another."""
        kept = _kept("_once")
        for g, (n, at, text, more, place) in list(kept.items()):
            if g != "eng":
                kept[g] = n, at, [], None, place
        _kept("_files").clear()              # V5.9: exports made and files traced


def unseen_note(sh: reader.Sheet) -> None:
    """V6.1, on every page that reads a sheet: names in it that only look like others."""
    if not sh.unseen:
        return
    n, first = len(sh.unseen), "、".join(sh.unseen[:5])
    more = n >= reader.MOST_UNSEEN
    st.warning(L(f"{n:,} 个{'以上的' * more}单元格里有看不见的字符（{first}{'…' * (n > 5)}）。导入时会去掉，否则同一个名称"
                 "对不上；客户的原始文件没有改动。如果出现在客户、供应商或关联方的名称里，请问清楚来源。",
                 f"{n:,}{' or more' * more} cell(s) hold characters that cannot be seen "
                 f"({first}{'…' * (n > 5)}). They are left out on import, or the same name would "
                 f"not match; the client's file stays as it is. In the name of a customer, a "
                 f"supplier or a related party, ask where they come from."))


STATUS_ZH = {"Passed": "通过", "Failed": "未通过", "Warning": "警告",
             "Not Applicable": "不适用", "Insufficient Data": "数据不足"}
STATUS_ICON = {"Passed": "🟢", "Failed": "🔴", "Warning": "🟠", "Not Applicable": "⚪",
               "Insufficient Data": "🟡"}
MAP_STATUS = {"Suggested": ("建议", "Suggested"), "Confirmed": ("已确认", "Confirmed"),
              "Unmapped": ("不映射", "Not mapped")}
SIGNIFICANCE = ["待评价", "重要组成部分（单个组成部分对集团具有财务重大性）",
                "重要组成部分（由于特定性质或情况，可能存在导致集团财务报表发生重大错报的特别风险）",
                "非重要组成部分"]
COMPONENT_BASIS = ["法律实体", "多个法律实体", "业务板块/职能", "地区", "其他"]


def status_label(s: str) -> str:
    return f"{STATUS_ICON.get(s, '')} {L(STATUS_ZH.get(s, s), s)}"


def field_label(f: str) -> str:
    return L(hdr.TB_FIELDS.get(f, f), hdr.TB_FIELDS_EN.get(f, f))


LINE_COLS = {"source_row": ("源行号", "Row"), "account_code": ("科目编码", "Code"),
             "account_name": ("科目名称", "Name"), "auxiliary": ("辅助核算", "Auxiliary"),
             "account_level": ("级次", "Level"), "parent_code": ("上级科目", "Parent"),
             "opening_net": ("期初净额", "Opening net"), "period_debit": ("本期借方", "Debit"),
             "period_credit": ("本期贷方", "Credit"), "ytd_debit": ("本年累计借方", "YTD debit"),
             "ytd_credit": ("本年累计贷方", "YTD credit"),
             "closing_net": ("期末净额", "Closing net")}
STATEMENT = {"BS": ("资产负债表", "Balance sheet"), "IS": ("利润表", "Income statement")}


def _num(df: pd.DataFrame, cols: list[str]) -> dict:
    return {c: st.column_config.NumberColumn(c, format="localized") for c in cols
            if c in df.columns}


# ============================================================ page 1
def page_intake(ctx: dict) -> None:
    st.title(L("1 客户资料接收", "1 Client Data Intake"))
    st.caption(L("录入项目信息，接收客户原始资料，导入科目余额表并建立集团架构。资料不完整时也可以开始工作，"
                 "缺失资料会在项目概览中列示。",
                 "Enter the engagement, receive the client's files, import trial balances "
                 "and set up the group structure. Work can start with incomplete data; "
                 "what is missing is listed on the dashboard."))
    c = ctx["con"]()
    eid = intake.engagement_id(c)
    # All tabs have a key. The browser knows those without one by their place on the page: with a
    # warning more or less above them, the first was open again and the message out of sight.
    tabs = st.tabs([L("项目信息", "Engagement"), L("资料接收", "Files received"),
                    L("集团架构", "Group structure"),
                    L("科目余额表导入", "Trial balance import")], key="cn_tabs")
    with tabs[0]:
        _engagement_form(c, ctx)
    eid = intake.engagement_id(c)
    if eid is None:
        for t in tabs[1:]:
            with t:
                st.info(L("请先在“项目信息”中创建审计项目。", "Create the engagement first."))
        c.close()
        return
    with tabs[1]:
        _files_tab(c, eid, ctx)
    with tabs[2]:
        _structure_tab(c, eid, ctx)
    with tabs[3]:
        _tb_import_tab(c, eid, ctx)
    c.close()


def _engagement_form(c, ctx) -> None:
    p = intake.get_profile(c) or {}
    place = st.container()                   # comes and goes, see Once
    if p and not p.get("client_name") and p.get("group_name"):
        place.info(L("该项目由旧版 CSV 模板创建，请补充客户名称、期间等信息。",
                     "This engagement came from the old CSV templates - complete the profile."))

    def pick(options, value, default=0):
        return options.index(value) if value in options else default

    once = Once("cn_profile")
    with st.form(once.key):
        a = st.columns(3)
        client = a[0].text_input(L("客户名称（法人主体）*", "Client (legal entity) *"),
                                 p.get("client_name") or p.get("group_name") or "")
        group = a[1].text_input(L("集团名称", "Group name"), p.get("group_name") or "")
        proj = a[2].text_input(L("项目名称", "Engagement name"), p.get("project_name") or "")
        b = st.columns(4)
        ps = b[0].date_input(L("财务报表期间开始", "Period start"),
                             pd.to_datetime(p.get("period_start") or "2026-01-01").date())
        pe = b[1].date_input(L("财务报表期间结束", "Period end"),
                             pd.to_datetime(p.get("period_end") or "2026-12-31").date())
        cur = b[2].text_input(L("记账本位币", "Functional currency"), p.get("currency") or "CNY")
        pres = b[3].text_input(L("列报货币", "Presentation currency"),
                               p.get("presentation_currency") or "CNY")
        d = st.columns(4)
        etype = d[0].selectbox(L("企业类型", "Entity type"), intake.ENTITY_TYPES,
                               index=pick(intake.ENTITY_TYPES, p.get("entity_type")))
        listing = d[1].text_input(L("上市状态", "Listing status"),
                                  p.get("listing_status") or "非上市")
        industry = d[2].text_input(L("行业", "Industry"), p.get("industry") or "")
        eng_type = d[3].selectbox(L("审计业务类型", "Engagement type"), intake.ENGAGEMENT_TYPES,
                                  index=pick(intake.ENGAGEMENT_TYPES, p.get("engagement_type")))
        e = st.columns(4)
        fr = ["首次审计", "连续审计"]
        first = e[0].selectbox(L("首次 / 连续审计", "First-year / recurring"), fr,
                               index=pick(fr, p.get("first_or_recurring"), 1))
        scope_types = ["集团审计", "单体审计"]
        scope = e[1].selectbox(L("审计范围类型", "Scope"), scope_types,
                               index=pick(scope_types, p.get("audit_scope_type")))
        acc_fw = e[2].text_input(L("适用的财务报告编制基础", "Financial reporting framework"),
                                 p.get("accounting_framework") or "企业会计准则")
        aud_fw = e[3].text_input(L("审计准则", "Auditing standards"),
                                 p.get("auditing_framework") or "中国注册会计师审计准则")
        f = st.columns(4)
        partner = f[0].text_input(L("项目合伙人", "Engagement partner"), p.get("partner") or "")
        team = f[1].text_input(L("项目组成员", "Team members"), p.get("team_members") or "")
        prep = f[2].text_input(L("编制人", "Prepared by"), p.get("prepared_by") or ctx["me"])
        rev = f[3].text_input(L("复核人", "Reviewed by"), p.get("reviewed_by") or "")
        g = st.columns(4)
        stt = ["计划中", "执行中", "完成", "归档"]
        status = g[0].selectbox(L("项目状态", "Status"), stt, index=pick(stt, p.get("status")))
        acc_st = ["未开始", "进行中", "已完成"]
        acceptance = g[1].selectbox(L("业务承接 / 保持", "Acceptance / continuance"), acc_st,
                                    index=pick(acc_st, p.get("acceptance_status")))
        ind_st = ["未确认", "已确认"]
        indep = g[2].selectbox(L("独立性确认", "Independence"), ind_st,
                               index=pick(ind_st, p.get("independence_status")))
        letter = g[3].text_input(L("业务约定书编号", "Engagement letter ref."),
                                 p.get("engagement_letter_ref") or "")
        st.caption(L("系统只记录承接、独立性等状态，不代替审计人员的判断，也不生成任何结论。",
                     "The system records these statuses only; it draws no conclusions."))
        ok = st.form_submit_button(L("保存项目信息", "Save engagement"), type="primary")
    if once(ok):
        try:
            intake.save_profile(c, {
                "client_name": client, "group_name": group or client, "project_name": proj,
                "period_start": str(ps), "period_end": str(pe), "currency": cur,
                "presentation_currency": pres, "entity_type": etype, "listing_status": listing,
                "industry": industry, "engagement_type": eng_type, "first_or_recurring": first,
                "audit_scope_type": scope, "accounting_framework": acc_fw,
                "auditing_framework": aud_fw, "partner": partner, "team_members": team,
                "prepared_by": prep, "reviewed_by": rev, "status": status,
                "acceptance_status": acceptance, "independence_status": indep,
                "engagement_letter_ref": letter}, ctx["me"])
            once.done("已保存。", "Saved.")
        except ValueError as err:
            st.error(str(err))
    once.said()

    if p:
        _standards_for_period(p)
    _demo_box(c, ctx)


def _standards_for_period(p: dict) -> None:
    with st.expander(L("本项目期间适用的准则状态（准则库）", "Standards status for this period")):
        rows = []
        for sid in ("CSA-1401", "CSA-1401-ED2024", "CAS-30-2014", "CAS-30-2026", "CAS-FMT-2019"):
            s = standards.get(sid)
            if not s:
                continue
            stat = standards.status_for(s, p.get("period_start"), p.get("entity_type"))
            rows.append({L("准则", "Standard"): s["name"],
                         L("本期状态", "Status for this period"):
                             L(standards.STATUS_ZH.get(stat, stat), stat),
                         L("修订文号", "Revision"): s.get("revision"),
                         L("来源", "Source"): s.get("source")})
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch",
                     column_config={L("来源", "Source"): st.column_config.LinkColumn()})
        st.caption(L("征求意见稿不作为现行准则使用；第30号准则 2026 年修订版按企业类型分阶段施行，"
                     "执行前继续使用财会〔2019〕6号报表格式。完整清单见“14 系统管理”。",
                     "Exposure drafts are never treated as current. The 2026 revision of "
                     "CAS 30 is phased by entity type. Full registry on page 14."))


def _demo_box(c, ctx) -> None:
    import demo_cn
    once = Once("cn_demo")
    once.said()
    with st.expander(L("演示数据：华辰科技集团（模拟客户资料）",
                       "Demo: 华辰科技集团 (simulated client files)")):
        st.write(L("6 家公司、5 种财务系统导出格式的科目余额表，以及序时账、客户的合并报表底稿、合并调整及"
                   "抵销分录、集团内部交易 / 往来明细和销售子公司的模拟销项数电票（XML）及两个银行账户的流水"
                   "（网银 Excel、中注协 XML），含预设的数据问题（不平衡、上年期末不符、遗漏下级科目、万元单位、"
                   "外币、49% 纳入合并、合并底稿按旧版余额表编制、漏抵销、报销集中在审批限额以下、收入与发票不符、"
                   "回款记错银行账户、流水被删除一行、第三方回款等）。可以下载后按页面逐步上传，"
                   "也可以一键导入到当前空项目。",
                   "Six companies' trial balances in five system formats, a journal, the "
                   "client's consolidation workpaper, entries and intercompany detail, and "
                   "the sales company's simulated output e-invoices (XML) and two bank "
                   "statements (online-banking Excel, CICPA XML), with planted "
                   "issues. Download them and upload step by step, or import in one click "
                   "into an empty engagement."))
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for name in demo_cn.FILES.values():
                path = os.path.join(demo_cn.DEMO_DIR, name)
                if os.path.exists(path):
                    z.write(path, name)
        col = st.columns(2)
        col[0].download_button(L("下载演示客户资料（zip）", "Download demo files (zip)"),
                               buf.getvalue(), "华辰科技集团_演示客户资料.zip",
                               "application/zip", width="stretch",
                               on_click=ctx.get("audit") or (lambda *a, **k: None),
                               args=("export", "演示客户资料"),
                               kwargs={"obj": "华辰科技集团_演示客户资料.zip"})
        empty = not len(intake.list_files(c, intake.engagement_id(c) or -1)) and \
            not c.execute("SELECT COUNT(*) FROM components").fetchone()[0]
        if once(col[1].button(L("一键导入演示数据", "Import the demo in one click"), key=once.key,
                              disabled=not empty, width="stretch",
                              help=None if empty else L("仅适用于没有任何资料的项目",
                                                        "Only for an engagement with no data"))):
            with st.spinner(L("正在导入…", "Importing…")):
                res = demo_cn.import_demo(c, ctx["me"])
                once.done(f"已导入 {res['entities']} 家公司；{res['confirmed']} 个高分映射建议已由"
                          f"演示批量确认（真实项目中由审计人员逐项确认）。",
                          f"Imported {res['entities']} companies; {res['confirmed']} "
                          f"high-score suggestions confirmed in bulk for the demo.")
        with st.popover(L("预设问题及预期结果", "Planted issues and expected results")):
            st.dataframe(pd.DataFrame(demo_cn.EXPECTED, columns=[
                L("问题", "Issue"), L("文件", "File"), L("预期结果", "Expected")]),
                hide_index=True, width="stretch")


def _files_tab(c, eid, ctx) -> None:
    stt = intake.intake_status(c, eid)
    m = st.columns(4)
    m[0].metric(L("已接收文件", "Files"), stt["files"])
    m[1].metric(L("法律实体", "Legal entities"), stt["entities"])
    m[2].metric(L("已导入本期科目余额表", "Entities with a TB"), stt["entities_with_tb"])
    m[3].metric(L("缺少的核心资料", "Core documents missing"), len(stt["missing_core"]))
    place = st.container()                   # comes and goes, see Once
    if stt["missing_core"]:
        place.warning(L("尚未收到：", "Not yet received: ") + "、".join(stt["missing_core"]))

    once = Once("cn_receive")
    with st.form(once.key):                  # not clear_on_submit, see Once
        files = st.file_uploader(L("上传客户资料（可多选）", "Upload client files"),
                                 accept_multiple_files=True,
                                 type=["xlsx", "xlsm", "xls", "csv", "txt", "pdf", "docx",
                                       "doc", "png", "jpg", "jpeg", "zip", "xml"])
        a = st.columns(3)
        doc_type = a[0].selectbox(L("资料类型", "Document type"), intake.DOC_TYPES)
        ents = intake.entities(c, eid)
        ent_names = [NONE] + [e["entity_name"] for e in ents]
        ent = a[1].selectbox(L("所属公司（可不选）", "Company (optional)"), ent_names)
        stage = a[2].selectbox(L("报表阶段（财务报表适用）", "Statement stage"),
                               [NONE] + intake.FS_STAGES)
        note = st.text_input(L("备注", "Note"))
        go = st.form_submit_button(L("接收", "Receive"), type="primary")
    if once(go) and not files:
        st.error(L("请先选择文件。", "Choose a file first."))
    elif once(go):
        ids = {e["entity_name"]: e["entity_id"] for e in ents}
        for f in files:
            try:
                fid, dup = intake.store_file(c, eid, f.getvalue(), f.name, doc_type, ctx["me"],
                                             doc_stage=None if stage == NONE else stage,
                                             entity_id=ids.get(ent), note=note or None)
                once.say(f"已接收 {f.name}" + (f"（与已接收的“{dup}”内容相同）" if dup else ""),
                         f"Received {f.name}" + (f" (same content as {dup})" if dup else ""))
            except protect.KeyMismatchError as err:      # the same for every file
                once.say(str(err), str(err), "error")
                break
            except ValueError as err:
                once.say(f"{f.name}：{err}", f"{f.name}: {err}", "error")
        once.done()
    once.said()
    df = intake.list_files(c, eid)
    if len(df):
        df = df.assign(file_hash=df["file_hash"].str[:12] + "…")
        st.dataframe(df.rename(columns={
            "file_id": L("编号", "No."),
            "original_name": L("文件名", "file"), "doc_type": L("资料类型", "type"),
            "doc_stage": L("阶段", "stage"), "entity_name": L("公司", "company"),
            "status": L("状态", "status"), "data_version": L("数据版本", "version"),
            "amount_unit": L("单位", "unit"), "validation_status": L("校验", "checks"),
            "uploaded_by": L("上传人", "by"), "uploaded_at": L("上传时间", "at"),
            "size_bytes": L("大小", "bytes"), "file_hash": "SHA-256"}),
            hide_index=True, width="stretch")
        st.caption(L("原始文件及其 SHA-256 哈希值保存在项目数据库中，不会被导入过程修改。",
                     "Original files and their SHA-256 hashes are kept unchanged."))


# ------------------------------------------------------------ group structure
def _structure_tab(c, eid, ctx) -> None:
    st.markdown(L("**法律实体**（来自客户的集团架构及子公司清单）",
                  "**Legal entities** (from the client's group structure list)"))
    up = st.file_uploader(L("上传集团架构及子公司清单（Excel / CSV）",
                            "Upload the group structure list"),
                          type=["xlsx", "xls", "csv"], key="cn_struct_up")
    once = Once("cn_struct_go")
    if up is not None:
        try:
            wb = reader.read_workbook(up.getvalue(), up.name)
            sheet = st.selectbox(L("工作表", "Sheet"), [s.name for s in wb.sheets],
                                 key="cn_struct_sheet")
            rows, info = intake.entities_from_sheet(wb.sheet(sheet))
            st.caption(L(f"表头在第 {info['header_row']} 行；识别的列：", "Header row "
                         f"{info['header_row']}; columns: ")
                       + "、".join(f"{v}→{k}" for k, v in info["columns"].items()))
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
            if once(st.button(L("用此清单更新实体（新增，不删除已有实体）",
                                "Add these entities (existing ones are kept)"), type="primary",
                              key=once.key)):
                have = {e["entity_name"]: e for e in intake.entities(c, eid)}
                merged = [dict(have[r["entity_name"]], **{k: v for k, v in r.items()
                                                         if v is not None})
                          if r["entity_name"] in have else r for r in rows]
                merged += [e for n, e in have.items() if n not in {r["entity_name"]
                                                                   for r in rows}]
                fid, _ = intake.store_file(c, eid, up.getvalue(), up.name,
                                           "集团架构及子公司清单", ctx["me"])
                try:
                    res = intake.save_entities(c, eid, merged, ctx["me"], source=up.name)
                    once.done(f"新增 {res['new']}，更新 {res['updated']}",
                              f"{res['new']} added, {res['updated']} updated")
                except ValueError as err:
                    st.error(str(err))
        except ValueError as err:
            st.error(str(err))
    once.said()

    ents = intake.entities(c, eid)
    cols = ["entity_id", "entity_name", "short_name", "uscc", "parent_name", "is_parent",
            "direct_pct", "indirect_pct", "voting_pct", "functional_currency", "segment",
            "region", "finance_system", "client_in_scope", "auditor_scope_view",
            "control_basis", "scope_change", "scope_change_date", "scope_change_reason"]
    df = pd.DataFrame(ents)[cols] if ents else pd.DataFrame(columns=cols)
    df["is_parent"] = df["is_parent"].fillna(0).astype(bool)
    st.caption(L("可直接在表格中修改或新增行；合并范围由审计人员结合控制关系评价，系统不按持股比例自动判断。",
                 "Edit or add rows. Consolidation scope is the auditor's evaluation of "
                 "control - never decided from a shareholding percentage."))
    edited = st.data_editor(
        df, num_rows="dynamic", hide_index=True, width="stretch", key="cn_entities",
        disabled=["entity_id"],
        column_config={
            "entity_id": None,
            "entity_name": st.column_config.TextColumn(L("公司名称", "Company"), required=True),
            "short_name": L("简称", "Short name"), "uscc": L("统一社会信用代码", "USCC"),
            "parent_name": L("母公司", "Parent"),
            "is_parent": st.column_config.CheckboxColumn(L("集团母公司", "Group parent")),
            "direct_pct": st.column_config.NumberColumn(L("直接持股%", "Direct %")),
            "indirect_pct": st.column_config.NumberColumn(L("间接持股%", "Indirect %")),
            "voting_pct": st.column_config.NumberColumn(L("表决权%", "Voting %")),
            "functional_currency": L("记账本位币", "Currency"),
            "segment": L("业务板块", "Segment"), "region": L("地区", "Region"),
            "finance_system": L("财务系统", "System"),
            "client_in_scope": st.column_config.SelectboxColumn(
                L("客户：纳入合并", "Client: consolidated"), options=["是", "否"]),
            "auditor_scope_view": st.column_config.SelectboxColumn(
                L("审计人员评价", "Auditor's view"), options=["纳入", "不纳入", "待评价"]),
            "control_basis": L("控制 / 判断依据", "Control basis"),
            "scope_change": L("本期变动", "Change"), "scope_change_date": L("变动日期", "Date"),
            "scope_change_reason": L("变动原因", "Reason")})
    once = Once("cn_ent_save")
    if once(st.button(L("保存实体清单", "Save entities"), key=once.key)):
        rows = intake._records(edited)
        for r in rows:
            r["is_parent"] = int(bool(r.get("is_parent")))
        try:
            res = intake.save_entities(c, eid, rows, ctx["me"])
            once.done(f"新增 {res['new']}，更新 {res['updated']}，删除 {res['removed']}",
                      f"{res['new']} added, {res['updated']} updated, {res['removed']} removed")
        except ValueError as err:
            st.error(str(err))
    once.said()
    from engines import group_structure as gs
    issues = gs.validate_entities(ents)
    place = st.container()                   # comes and goes, see Once
    if issues:
        place.dataframe(pd.DataFrame(issues).rename(columns={
            "entity": L("公司", "Company"), "severity": L("级别", "Severity"),
            "message": L("提示", "Message")}), hide_index=True, width="stretch")

    st.divider()
    st.markdown(L("**审计组成部分**（由集团项目组确定，可以是一个或多个法律实体，或某项业务活动）",
                  "**Audit components** (decided by the group engagement team)"))
    comps = intake.components(c, eid)
    place = st.container()                   # comes and goes, see Once
    if comps:
        cdf = pd.DataFrame(comps)
        cdf["entities"] = cdf["entities"].apply("、".join)
        place.dataframe(cdf[["component_name", "basis", "entities", "significance",
                             "significance_reason", "status", "decided_by", "decided_at"]]
                        .rename(columns={"component_name": L("组成部分", "Component"),
                                         "basis": L("划分依据", "Basis"),
                                         "entities": L("包含的法律实体", "Entities"),
                                         "significance": L("重要性评价", "Significance"),
                                         "significance_reason": L("理由", "Reason"),
                                         "status": L("状态", "Status"),
                                         "decided_by": L("确定人", "By"),
                                         "decided_at": L("时间", "At")}),
                        hide_index=True, width="stretch")
    a = st.columns(2)
    once = Once("cn_suggest")
    if once(a[0].button(L("按法律实体生成建议组成部分", "Suggest one component per entity"),
                        disabled=not ents, width="stretch", key=once.key)):
        n = intake.suggest_components(c, eid, ctx["me"])
        once.done(f"新增 {n} 个建议组成部分（状态“建议”，需确认后才用于范围确定）",
                  f"{n} suggested components added (status 'suggested')")
    once.said()
    by_id = {x["component_id"]: x for x in comps}
    sel = pick_record(st, L("修改已有组成部分或新建", "Edit a component or add one"),
                      {0: L("（新建）", "(new)")} | {k: f"{k} {x['component_name']}"
                                                 for k, x in by_id.items()}, "cn_comp_sel")
    once = Once("cn_component")
    with st.form(f"{once.key}_{sel}"):
        cur = by_id.get(sel, {})
        b = st.columns(3)
        name = b[0].text_input(L("组成部分名称", "Name"), cur.get("component_name") or "")
        basis = b[1].selectbox(L("划分依据", "Basis"), COMPONENT_BASIS,
                               index=COMPONENT_BASIS.index(cur["basis"])
                               if cur.get("basis") in COMPONENT_BASIS else 0)
        status = b[2].selectbox(L("状态", "Status"), ["已确认", "建议"],
                                index=1 if cur.get("status") == "建议" else 0)
        members = st.multiselect(L("包含的法律实体", "Entities"),
                                 [e["entity_name"] for e in ents],
                                 default=[n for n in cur.get("entities", [])])
        sig = st.selectbox(L("重要性评价（第1401号：重要组成部分）",
                             "Significance (CSA 1401)"), SIGNIFICANCE,
                           index=SIGNIFICANCE.index(cur["significance"])
                           if cur.get("significance") in SIGNIFICANCE else 0)
        reason = st.text_area(L("判断理由", "Reason"), cur.get("significance_reason") or "")
        d = st.columns(2)
        save = d[0].form_submit_button(L("保存组成部分", "Save component"), type="primary")
        delete = d[1].form_submit_button(L("删除所选组成部分", "Delete selected"),
                                         disabled=not cur)
    if once(save):
        try:
            cid = intake.save_component(c, eid, name, members, ctx["me"], basis=basis,
                                        significance=sig, reason=reason or None, status=status,
                                        component_id=cur.get("component_id"))
            once.done(f"已保存组成部分“{name}”。", f"Component {name} saved.",
                      choose=("cn_comp_sel", cid))
        except ValueError as err:
            st.error(str(err))
    if once(delete) and cur:
        intake.delete_component(c, eid, int(cur["component_id"]), ctx["me"])
        once.done(f"已删除组成部分“{cur['component_name']}”。",
                  f"Component {cur['component_name']} deleted.")
    once.said()
    st.caption(L("系统不自动判断重要组成部分。第1401号（2022 年修订）以“重要组成部分”为核心概念；"
                 "2024 年征求意见稿的“组成部分实际执行的重要性”等概念尚未生效，未被采用。",
                 "Significance is not decided by the system. The 2024 exposure draft "
                 "of CSA 1401 is not in force and is not used."))


# ------------------------------------------------------------ trial balance
def _tb_import_tab(c, eid, ctx) -> None:
    files = intake.list_files(c, eid)
    tb_files = files[files["doc_type"] == "科目余额表"] if len(files) else files
    up = st.file_uploader(L("上传科目余额表（xlsx / xls / csv），或从已接收文件中选择",
                            "Upload a trial balance, or pick a received file"),
                          type=["xlsx", "xlsm", "xls", "csv", "txt"], key="cn_tb_up")
    once = Once("cn_tb_receive")
    if up is not None and once(st.button(L("接收该文件", "Receive this file"), key=once.key)):
        try:
            fid, dup = intake.store_file(c, eid, up.getvalue(), up.name, "科目余额表", ctx["me"])
            once.say(f"已接收 {up.name}，请在下方核对后确认导入。",
                     f"Received {up.name}. Check it below, then confirm the import.")
            if dup:
                once.say(f"该文件与已接收的“{dup}”内容相同（将在校验 TB-08 中提示）",
                         f"Same content as {dup} (flagged by TB-08)", "warning")
            once.done(choose=("cn_tb_file", fid))
        except ValueError as err:
            st.error(str(err))
    once.said()
    if not len(tb_files):
        st.info(L("尚未接收科目余额表。", "No trial balance received yet."))
        return
    opts = {int(r.file_id): f"{r.original_name}（#{r.file_id}，{r.status}）"
            for r in tb_files.itertuples()}
    fid = pick_record(st, L("要导入的文件", "File to import"), opts, "cn_tb_file")
    name = files.set_index("file_id").loc[fid, "original_name"]
    try:
        wb = reader.read_workbook(intake.file_content(c, fid), name)
    except ValueError as err:
        st.error(str(err))
        return
    sheet_name = st.selectbox(L("工作表", "Sheet"), [s.name for s in wb.sheets],
                              key=f"cn_sheet_{fid}")
    sh = wb.sheet(sheet_name)
    p = intake.parse_sheet(sh, name)
    h = p["header"]
    info = [L(f"表头：第 {h['start'] + 1}–{h['end'] + 1} 行（置信度 {h['confidence']:.0%}）",
              f"Header rows {h['start'] + 1}-{h['end'] + 1} "
              f"(confidence {h['confidence']:.0%})")]
    if sh.encoding:
        info.append(L(f"编码 {sh.encoding}", f"encoding {sh.encoding}"))
    if sh.merged:
        info.append(L(f"合并单元格 {sh.merged} 处", f"{sh.merged} merged ranges"))
    if sh.hidden_rows or sh.hidden_cols:
        info.append(L(f"隐藏行 {len(sh.hidden_rows)}、隐藏列 {len(sh.hidden_cols)}",
                      f"{len(sh.hidden_rows)} hidden rows, {len(sh.hidden_cols)} hidden cols"))
    if sh.formulas_without_value:
        info.append(L(f"⚠️ {sh.formulas_without_value} 个公式没有计算结果",
                      f"⚠️ {sh.formulas_without_value} uncalculated formulas"))
    st.caption(" · ".join(info))
    unseen_note(sh)
    with st.expander(L("原始数据（前 15 行）", "Raw rows (first 15)")):
        st.dataframe(pd.DataFrame(sh.rows[:15]).astype(str), width="stretch")

    st.markdown(L("**字段映射**（系统识别结果，可修改）", "**Field mapping** (recognised; editable)"))
    labels = h["labels"]
    col_opts = [-1] + list(range(len(labels)))
    col_fmt = lambda j: NONE if j < 0 else f"{j + 1}: {labels[j]}"  # noqa: E731
    mapping = {}
    fields = list(hdr.TB_FIELDS)
    grid = st.columns(4)
    for i, f in enumerate(fields):
        rec = p["fields"].get(f)
        default_col = rec["col"] if rec else -1
        j = grid[i % 4].selectbox(field_label(f), col_opts, format_func=col_fmt,
                                  index=col_opts.index(default_col),
                                  key=f"cn_map_{fid}_{sheet_name}_{f}")
        if j >= 0:
            mapping[f] = j
    missing = hdr.required_missing(mapping)
    if missing:
        st.error(L("必须映射：", "Required: ") + "、".join(field_label(f) for f in missing))
        return

    meta = p["meta"]
    ents = intake.entities(c, eid)
    st.markdown(L("**导入设置**", "**Import settings**"))
    a = st.columns(4)
    names = [e["entity_name"] for e in ents]
    guess = 0
    if meta.get("entity_name"):
        import unicodedata
        nf = unicodedata.normalize("NFKC", meta["entity_name"])
        guess = next((i for i, n in enumerate(names)
                      if unicodedata.normalize("NFKC", n) in nf or nf in
                      unicodedata.normalize("NFKC", n)), 0)
    new_label = L("（新增法律实体）", "(new entity)")
    ent_sel = a[0].selectbox(L("所属法律实体", "Legal entity"), names + [new_label],
                             index=guess if names else 0)
    new_name = None
    if ent_sel == new_label:
        new_name = a[0].text_input(L("新实体名称", "New entity name"),
                                   meta.get("entity_name") or "")
    kind = a[1].selectbox(L("数据类型", "Kind"), intake.TB_KINDS)
    stage = a[2].selectbox(L("数据阶段", "Stage"), intake.TB_STAGES)
    complete = a[3].selectbox(L("是否为完整总账余额表", "Complete general ledger TB?"),
                              intake.COMPLETE, index=2,
                              help=L("部分客户只提供部分科目；不完整时借贷平衡检查不适用",
                                     "Balance checks do not apply to a partial list"))
    b = st.columns(4)
    ps = b[0].text_input(L("期间开始", "Period start"), meta.get("period_start") or "")
    pe = b[1].text_input(L("期间结束", "Period end"), meta.get("period_end") or "")
    units = list(trial_balance.UNIT_FACTORS)
    unit = b[2].selectbox(L("金额单位", "Amount unit"), units,
                          index=units.index(meta["unit"]) if meta.get("unit") in units else 0,
                          help=L("文件未注明单位时默认“元”，请确认", "Defaults to 元 if not stated"))
    ccy = b[3].text_input(L("币种", "Currency"), meta.get("currency") or
                          (next((e.get("functional_currency") for e in ents
                                 if e["entity_name"] == ent_sel), None) or "CNY"))
    d = st.columns(3)
    single = {"opening_balance", "closing_balance"} & set(mapping) and not (
        {"opening_direction", "closing_direction", "nature_direction"} & set(mapping))
    conv = trial_balance.DEBIT_POSITIVE
    if single:
        conv = d[0].radio(L("单列余额的符号", "Signed balance column"),
                          [trial_balance.DEBIT_POSITIVE, trial_balance.CREDIT_POSITIVE],
                          format_func=lambda x: L("借方为正、贷方为负", "Debit +, credit -")
                          if x == trial_balance.DEBIT_POSITIVE else
                          L("贷方为正、借方为负", "Credit +, debit -"), horizontal=True)
    excl = d[1].checkbox(L("排除隐藏行", "Exclude hidden rows"), value=False,
                         disabled=not sh.hidden_rows)
    seg = d[2].text_input(L("科目编码方案（可选，如 4-2-2）", "Code scheme (optional)"), "",
                          help=L("仅在文件没有一级科目行时用于推断一级科目",
                                 "Only used when first-level rows are absent"))

    res = intake.standardise(sh, h, mapping, unit, conv, excl, seg or None)
    lines = res["lines"]
    from engines import account_tree
    tops = account_tree.top_level(lines)
    s = {k: round(sum((x.get(k) or 0) for x in tops), 2) for k in ("opening_net",
                                                                    "closing_net")}
    m = st.columns(4)
    m[0].metric(L("科目行", "Account rows"), len(lines))
    m[1].metric(L("排除行", "Excluded rows"), len(res["excluded"]))
    m[2].metric(L("一级科目期初净额合计", "Opening net (1st level)"), f"{s['opening_net']:,.2f}")
    m[3].metric(L("一级科目期末净额合计", "Closing net (1st level)"), f"{s['closing_net']:,.2f}",
                help=L("借方为正、贷方为负；完整余额表应为 0", "Debit +; 0 for a complete TB"))
    show = pd.DataFrame(lines)
    if len(show):
        keep = [k for k in ("source_row", "account_code", "account_name", "auxiliary",
                            "account_level", "parent_code", "opening_net", "period_debit",
                            "period_credit", "ytd_debit", "ytd_credit", "closing_net")
                if k in show.columns and show[k].notna().any()]
        view = show[keep].rename(columns={k: L(*LINE_COLS[k]) for k in keep})
        st.dataframe(view, hide_index=True, width="stretch", height=280,
                     column_config=_num(view, [L(*LINE_COLS[k]) for k in keep
                                               if k not in ("source_row", "account_code",
                                                            "account_name", "auxiliary",
                                                            "account_level",
                                                            "parent_code")]))
        st.caption(L("期初/期末净额：借方为正、贷方为负（系统内部口径），原借贷方金额同时保留。",
                     "Net balances: debit positive, credit negative; original debit and "
                     "credit amounts are kept."))
    if res["excluded"]:
        with st.expander(L(f"未导入的行（{len(res['excluded'])}）",
                           f"Rows not imported ({len(res['excluded'])})")):
            st.dataframe(pd.DataFrame(res["excluded"]), hide_index=True, width="stretch")
    issues = res["issues"] + res.get("tree_issues", [])
    if issues:
        with st.expander(L(f"解析提示（{len(issues)}）", f"Parsing notes ({len(issues)})"),
                         expanded=True):
            st.dataframe(pd.DataFrame(issues), hide_index=True, width="stretch")
    once = Once("cn_tb_import")
    if once(st.button(L("确认导入（形成新的数据版本）", "Confirm import (new data version)"),
                      type="primary", disabled=not lines, key=once.key)):
        try:
            if new_name is not None:
                ent_id = intake.add_entity(c, eid, new_name, ctx["me"],
                                           functional_currency=ccy or None)
            else:
                ent_id = next(e["entity_id"] for e in ents if e["entity_name"] == ent_sel)
            ds = intake.confirm_tb(
                c, eid, ent_id, fid, sheet_name, res, kind=kind, stage=stage,
                period_start=ps or None, period_end=pe or None, unit=unit, by=ctx["me"],
                currency=ccy or None, unit_in_file=meta.get("unit"),
                entity_in_file=meta.get("entity_name"), complete=complete,
                convention=conv if single else None, segments=seg or None, mapping=mapping)
            d = intake.dataset(c, ds)
            got = [(k, v) for k, v in tb_checks.summary(
                intake.run_validation(c, eid, ds))["counts"].items() if v]
            once.done(f"已导入为 v{d['version_no']}；校验："
                      + "，".join(f"{STATUS_ZH[k]} {v}" for k, v in got)
                      + "。请到“2 数据校验及科目映射”处理。",
                      f"Imported as v{d['version_no']}; checks: "
                      + ", ".join(f"{k} {v}" for k, v in got) + ". Continue on page 2.")
        except (ValueError, StopIteration) as err:
            st.error(str(err) or L("请选择法律实体", "Choose an entity"))
    once.said()


# ============================================================ page 2
def page_validation(ctx: dict) -> None:
    st.title(L("2 数据校验及科目映射", "2 Data Validation & Mapping"))
    c = ctx["con"]()
    eid = intake.engagement_id(c)
    if eid is None or not len(intake.datasets(c, eid)):
        st.info(L("请先在“1 客户资料接收”导入科目余额表。",
                  "Import a trial balance on page 1 first."))
        c.close()
        return
    tabs = st.tabs([L("数据校验", "Checks"), L("科目映射", "Account mapping"),
                    L("报表项目", "Statement lines"), L("数据版本", "Versions")], key="dv_tabs")
    with tabs[0]:
        _checks_tab(c, eid, ctx)
    with tabs[1]:
        _mapping_tab(c, eid, ctx)
    with tabs[2]:
        _statements_tab(c, eid)
    with tabs[3]:
        _versions_tab(c, eid)
    c.close()


def _entity_pick(c, eid, key, with_tb=True) -> dict | None:
    ents = intake.entities(c, eid)
    if with_tb:
        ds = intake.datasets(c, eid)
        have = set(ds["entity_id"]) if len(ds) else set()
        ents = [e for e in ents if e["entity_id"] in have]
    if not ents:
        st.info(L("没有已导入科目余额表的公司。", "No company has a trial balance yet."))
        return None
    names = {e["entity_id"]: e["entity_name"] for e in ents}
    eid_ = st.selectbox(L("公司", "Company"), list(names), format_func=names.get, key=key)
    return next(e for e in ents if e["entity_id"] == eid_)


def _checks_tab(c, eid, ctx) -> None:
    vt = intake.validation_table(c, eid)
    if not len(vt):
        st.info(L("尚无校验结果。", "No results yet."))
        return
    vt["key"] = vt["entity_name"] + " / " + vt["tb_kind"] + " v" + vt["version_no"].astype(str)
    order = {s: i for i, s in enumerate(["Failed", "Warning", "Insufficient Data",
                                         "Not Applicable", "Passed"])}
    worst = (vt.assign(o=vt["status"].map(order)).sort_values("o")
             .groupby(["key", "check_id"])["status"].first().unstack())
    worst = worst.reindex(columns=sorted(worst.columns)).map(
        lambda s: STATUS_ICON.get(s, "") if isinstance(s, str) else "")
    worst.index.name = L("数据", "Data")
    st.markdown(L("**校验概览**（每格为该项检查的最差结果）", "**Overview** (worst result)"))
    st.dataframe(worst, width="stretch")
    with st.popover(L("检查项目说明", "What each check is")):
        st.dataframe(pd.DataFrame([{"ID": k, L("检查", "Check"): L(v, tb_checks.CHECKS_EN[k])}
                                   for k, v in tb_checks.CHECKS.items()]),
                     hide_index=True, width="stretch")
    st.caption(" · ".join(f"{STATUS_ICON[s]} {L(STATUS_ZH[s], s)}" for s in STATUS_ICON)
               + L("。通过只表示数据勾稽一致，不代表数据真实、完整或不存在错报。",
                   ". Passing means the figures reconcile - not that they are correct."))
    f = st.columns([2, 3])
    sel = f[0].multiselect(L("显示状态", "Show"), list(STATUS_ZH),
                           default=["Failed", "Warning", "Insufficient Data"],
                           format_func=status_label)
    who = f[1].multiselect(L("公司", "Company"), sorted(vt["entity_name"].dropna().unique()),
                           placeholder=L("全部公司", "All companies"))
    det = vt[vt["status"].isin(sel)]
    if who:
        det = det[det["entity_name"].isin(who)]
    view = det.assign(status=det["status"].map(status_label))
    st.dataframe(view[["key", "check_id", "check_name", "status", "account_code", "field",
                       "expected", "actual", "difference", "method", "cause", "source_ref",
                       "standard_refs", "mgmt_explanation", "auditor_response",
                       "follow_up_status"]].rename(columns={
                           "key": L("数据", "Data"), "check_id": L("检查", "Check"),
                           "check_name": L("名称", "Name"), "status": L("结果", "Result"),
                           "account_code": L("科目", "Account"), "field": L("字段", "Field"),
                           "expected": L("预期", "Expected"), "actual": L("实际", "Actual"),
                           "difference": L("差异", "Difference"), "method": L("方法", "Method"),
                           "cause": L("原因", "Cause"), "source_ref": L("来源", "Source"),
                           "standard_refs": L("相关准则", "Standards"),
                           "mgmt_explanation": L("管理层解释", "Management"),
                           "auditor_response": L("审计人员处理", "Auditor"),
                           "follow_up_status": L("跟进状态", "Follow-up")}),
                 hide_index=True, width="stretch",
                 column_config={k: st.column_config.NumberColumn(k, format="localized")
                                for k in (L("预期", "Expected"), L("实际", "Actual"),
                                          L("差异", "Difference"))})
    if len(det):
        items = {r.item_key: f"{r.key} · {r.check_id} {r.account_code or ''} "
                             f"{r.field or ''}".strip() for r in det.itertuples()}
        k = pick_record(st, L("记录跟进", "Record follow-up"), items, "cn_fu_key")
        row = det[det["item_key"] == k].iloc[0]
        once = Once("cn_followup")
        with st.form(f"{once.key}_{k}"):
            mg = st.text_area(L("管理层解释", "Management explanation"),
                              row["mgmt_explanation"] or "")
            au = st.text_area(L("审计人员处理", "Auditor response"),
                              row["auditor_response"] or "")
            fs = ["待处理", "已要求客户补充", "已解决", "不需处理（附理由）"]
            stt = st.selectbox(L("跟进状态", "Status"), fs,
                               index=fs.index(row["follow_up_status"])
                               if row["follow_up_status"] in fs else 0)
            if once(st.form_submit_button(L("保存", "Save"))):
                intake.save_followup(c, eid, k, mg or None, au or None, stt, ctx["me"])
                once.done("已保存跟进记录。", "Follow-up saved.")
        once.said()
    once = Once("cn_rerun")
    if once(st.button(L("重新运行科目余额表校验", "Re-run trial balance checks"), key=once.key)):
        ds = intake.datasets(c, eid)
        cur = ds[ds["is_current"] == 1]["dataset_id"]
        for d in cur:
            intake.run_validation(c, eid, int(d))
        once.done(f"已重新校验 {len(cur)} 份现行科目余额表。",
                  f"{len(cur)} current trial balances checked again.")
    once.said()
    st.divider()
    import pages_p1                     # late import: pages_p1 imports this module
    pages_p1.cross_checks_section(c, eid, ctx)


def _ref_options() -> tuple[list[str], dict]:
    ref, idx, _ = intake.reference()
    opts = {coa_mapping.std_id(r): f"{r['code'] or '—'} {r['name']} → {r['fs_line']}"
            for r in ref}
    return list(opts), opts


def _mapping_tab(c, eid, ctx) -> None:
    ent = _entity_pick(c, eid, "cn_map_entity")
    if not ent:
        return
    e_id = ent["entity_id"]
    prog = intake.mapping_progress(c, eid, e_id)
    m = st.columns(4)
    m[0].metric(L("待映射科目", "Accounts"), prog["total"])
    m[1].metric(L("已确认", "Confirmed"), prog["confirmed"])
    m[2].metric(L("建议（待确认）", "Suggested"), prog["suggested"])
    m[3].metric(L("未映射", "Unmapped"), prog["unmapped"])
    st.caption(L("列示一级科目及单独映射的下级科目；其余下级科目和辅助核算行继承上级映射。"
                 "系统只给出建议，确认由审计人员完成并记录。",
                 "First-level accounts and separately mapped sub-accounts; the rest "
                 "inherit. The system only suggests; confirmation is the auditor's."))
    df = intake.mapping_table(c, eid, e_id)
    if not len(df):
        return
    view = df.assign(status=df["status"].map(lambda s: L(*MAP_STATUS.get(s, (s, s)))))
    st.dataframe(view[["client_code", "client_name", "level", "closing_net", "std_name",
                       "fs_line", "method", "score", "status", "reason", "version",
                       "decided_by"]].rename(columns={
                           "client_code": L("客户科目编码", "Code"),
                           "client_name": L("客户科目名称", "Name"),
                           "level": L("级次", "Level"), "closing_net": L("期末净额", "Closing"),
                           "std_name": L("参考科目", "Reference account"),
                           "fs_line": L("报表项目", "Statement line"),
                           "method": L("依据", "Method"), "score": L("分数", "Score"),
                           "status": L("状态", "Status"), "reason": L("说明", "Reason"),
                           "version": L("版本", "Ver."), "decided_by": L("确认人", "By")}),
                 hide_index=True, width="stretch", height=360,
                 column_config={L("期末净额", "Closing"): st.column_config.NumberColumn(
                     format="localized")})
    sugg = df[df["status"] == "Suggested"]
    a = st.columns([3, 1])
    pick = a[0].multiselect(L("确认所选建议", "Confirm selected suggestions"),
                            list(sugg["client_code"]),
                            format_func=lambda k: f"{k} {sugg.set_index('client_code').loc[k, 'client_name']}")
    once = Once("cn_map_ok")
    if once(a[1].button(L("确认", "Confirm"), disabled=not pick, width="stretch", key=once.key)):
        n = intake.confirm_suggestions(c, eid, e_id, pick, ctx["me"])
        once.done(f"已确认 {n} 项", f"{n} confirmed")
    hi = sugg[sugg["score"] >= 95]
    place = st.container()                   # comes and goes, see Once
    if len(hi) and once(place.button(L(f"确认全部分数 ≥95 的建议（{len(hi)} 项，逐项记录）",
                                       f"Confirm all suggestions scoring ≥95 ({len(hi)})"),
                                     key=once.key + "_all")):
        n = intake.confirm_suggestions(c, eid, e_id, list(hi["client_code"]), ctx["me"])
        once.done(f"已确认 {n} 项", f"{n} confirmed")
    once.said()

    st.markdown(L("**修改映射**", "**Change a mapping**"))
    ds = intake.current_dataset_id(c, eid, e_id)
    all_codes = sorted({x["account_code"] for x in intake.lines(c, ds)
                        if not x.get("auxiliary")}) if ds else []
    ids, opts = _ref_options()
    code = pick_record(st, L("客户科目（含下级科目）", "Client account (incl. sub-accounts)"),
                       {x: x for x in all_codes}, "cn_map_code")
    once = Once("cn_set_map")
    with st.form(f"{once.key}_{e_id}_{code}"):
        cur = df.set_index("client_code").to_dict("index").get(code, {})
        std = st.selectbox(L("参考科目 → 报表项目", "Reference account → line"),
                           [NONE] + ids, format_func=lambda k: k if k == NONE else opts[k],
                           index=(ids.index(cur["std_id"]) + 1)
                           if cur.get("std_id") in ids else 0)
        _, _, fs = intake.reference()
        lines_ = [NONE] + [r["line"] for r in fs]
        d = st.columns(2)
        fs_over = d[0].selectbox(L("报表项目（可覆盖，一般不需要）", "Line override (rarely)"),
                                 lines_)
        stt = d[1].radio(L("决定", "Decision"), ["Confirmed", "Unmapped"], horizontal=True,
                         format_func=lambda s: L(*MAP_STATUS[s]))
        reason = st.text_input(L("修改原因（修改系统建议时必填）",
                                 "Reason (required when changing the suggestion)"))
        go = st.form_submit_button(L("保存映射", "Save mapping"), type="primary")
    if once(go):
        try:
            intake.set_mapping(c, eid, e_id, code, None if std == NONE else std, ctx["me"],
                               status=stt, reason=reason or None,
                               fs_line=None if fs_over == NONE else fs_over)
            once.done(f"已保存科目 {code} 的映射。", f"Mapping of {code} saved.")
        except ValueError as err:
            st.error(str(err))
    once.said()
    if code:
        name = next((x.get("account_name") for x in intake.lines(c, ds)
                     if x["account_code"] == code), "")
        cands = coa_mapping.suggest({"account_code": code, "account_name": name},
                                    intake.reference()[1])
        if cands:
            st.caption(L("系统候选：", "Candidates: ") + "；".join(
                f"{x['std_name']}（{x['method_label']} {x['score']:.0f}）" for x in cands))


def _statements_tab(c, eid) -> None:
    ent = _entity_pick(c, eid, "cn_st_entity")
    if not ent:
        return
    ds = intake.datasets(c, eid)
    mine = ds[(ds["entity_id"] == ent["entity_id"]) & (ds["tb_kind"] == "本期")]
    if not len(mine):
        st.info(L("该公司只有上期数据。", "Only prior-year data for this company."))
        return
    vers = {int(r.dataset_id): f"v{r.version_no}（{r.tb_stage}）" + (
        L(" 当前", " current") if r.is_current else "") for r in mine.itertuples()}
    dsid = st.selectbox(L("数据版本", "Version"), list(vers), format_func=vers.get)
    st_ = intake.statements(c, eid, ent["entity_id"], dsid)
    t = st_["totals"]
    m = st.columns(5)
    for col, k in zip(m, ("资产总计", "负债合计", "所有者权益合计", "营业收入", "利润总额")):
        col.metric(k, f"{t[k]:,.0f}")
    if abs(t["资产负债差额"]) > 0.01:
        st.error(L(f"资产 − 负债 − 所有者权益 = {t['资产负债差额']:,.2f}（数据不平衡或映射不完整）",
                   f"Assets - liabilities - equity = {t['资产负债差额']:,.2f}"))
    if abs(t["未映射净额"]) > 0.01:
        st.warning(L(f"未映射科目净额 {t['未映射净额']:,.2f}", f"Unmapped net {t['未映射净额']:,.2f}"))
    for n in st_["notes"]:
        st.caption(n)
    st.caption(L(f"报表格式：财会〔2019〕6号 一般企业财务报表格式（附件2）。币种 {ent.get('functional_currency') or 'CNY'}。"
                 "金额为客户数据按映射汇总的结果（审计调整前），不是审定数。",
                 "Format: 财会〔2019〕6号. Amounts are client data before audit adjustments."))
    df = pd.DataFrame(st_["lines"])
    for stmt, title in (("BS", L("资产负债表", "Balance sheet")),
                        ("IS", L("利润表", "Income statement"))):
        part = df[df["statement"].isin([stmt, "?"] if stmt == "BS" else [stmt])]
        if not len(part):
            continue
        st.markdown(f"**{title}**")
        part = part.assign(flags=part["flags"].apply("；".join),
                           accounts=part["accounts"].apply(lambda a: "、".join(a[:6]) + (
                               f" 等 {len(a)} 个" if len(a) > 6 else "")))
        st.dataframe(part[["section", "line", "amount", "opening_amount", "status", "flags",
                           "accounts"]].rename(columns={
                               "section": L("类别", "Section"), "line": L("项目", "Line"),
                               "amount": L("期末/本期", "Current"),
                               "opening_amount": L("期初", "Opening"),
                               "status": L("状态", "Status"), "flags": L("待确认事项", "Flags"),
                               "accounts": L("构成科目", "Accounts")}),
                     hide_index=True, width="stretch",
                     column_config=_num(part.rename(columns={
                         "amount": L("期末/本期", "Current"),
                         "opening_amount": L("期初", "Opening")}),
                         [L("期末/本期", "Current"), L("期初", "Opening")]))
    if st_["reclass"]:
        st.markdown(L("**系统重分类（需确认）**", "**Reclassifications (to confirm)**"))
        rc = pd.DataFrame(st_["reclass"])
        rc["details"] = rc["details"].apply("；".join)
        st.dataframe(rc, hide_index=True, width="stretch")


def _versions_tab(c, eid) -> None:
    ds = intake.datasets(c, eid)
    st.dataframe(ds.drop(columns=["dataset_id", "entity_id"]).rename(columns={
        "entity_name": L("公司", "Company"), "tb_kind": L("类型", "Kind"),
        "tb_stage": L("阶段", "Stage"), "version_no": L("版本", "Version"),
        "is_current": L("当前", "Current"), "original_name": L("来源文件", "File"),
        "source_sheet": L("工作表", "Sheet"), "lines": L("行数", "Rows")}),
        hide_index=True, width="stretch")
    ent = _entity_pick(c, eid, "cn_ver_entity")
    if not ent:
        return
    kind = st.selectbox(L("数据类型", "Kind"), intake.TB_KINDS, key="cn_ver_kind")
    vs = sorted(ds[(ds["entity_id"] == ent["entity_id"]) & (ds["tb_kind"] == kind)]
                ["version_no"])
    if len(vs) < 2:
        st.info(L("只有一个版本，无可比较的内容。", "Only one version."))
        return
    a = st.columns(2)
    v1 = a[0].selectbox(L("旧版本", "Older"), vs, index=len(vs) - 2)
    v2 = a[1].selectbox(L("新版本", "Newer"), vs, index=len(vs) - 1)
    d = intake.version_diff(c, eid, ent["entity_id"], kind, v1, v2)
    s = d["summary"]
    m = st.columns(5)
    for col, k, lab in zip(m, ("added", "removed", "renamed", "changed", "unchanged"),
                           (L("新增", "Added"), L("删除", "Removed"), L("改名", "Renamed"),
                            L("金额变化", "Changed"), L("未变", "Unchanged"))):
        col.metric(lab, s[k])
    rows = tb_versions.changed_rows(d)
    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    if kind == "本期" and v2 == vs[-1]:
        imp = intake.version_impact(c, eid, ent["entity_id"], kind)
        if imp:
            st.markdown(L("**对已完成工作的影响**", "**Impact on work done**"))
            st.dataframe(pd.DataFrame(imp).rename(columns={"area": L("领域", "Area"),
                                                           "impact": L("影响", "Impact")}),
                         hide_index=True, width="stretch")


# ============================================================ page 3
def page_group(ctx: dict) -> None:
    st.title(L("3 集团财务数据", "3 Group Financial Data"))
    c = ctx["con"]()
    eid = intake.engagement_id(c)
    if eid is None or not intake.entities(c, eid):
        st.info(L("请先在“1 客户资料接收”建立集团架构并导入科目余额表。",
                  "Set up the group structure and trial balances on page 1 first."))
        c.close()
        return
    import pages_p1                     # late imports: both import this module
    import pages_p2
    tabs = st.tabs([L("抵销前汇总", "Pre-elimination sum"),
                    L("外币报表折算", "Translation"),
                    L("合并底稿及抵销", "Consolidation"),
                    L("范围确定数据", "Scoping data")], key="gf_tabs")
    with tabs[0]:
        by = st.radio(L("汇总口径", "Aggregate by"), ["entity", "component", "segment"],
                      horizontal=True, format_func=lambda k: {
                          "entity": L("法律实体", "Legal entity"),
                          "component": L("审计组成部分", "Audit component"),
                          "segment": L("业务板块", "Segment")}[k])
        agg = intake.group_aggregate(c, eid, by)
        st.info(L("口径：", "Basis: ") + agg["basis"] + L("。这不是合并财务报表。",
                                                       ". This is not a consolidation."))
        for f in agg["flags"]:
            st.warning(f"{literal(f['entity'])}：{literal(f['message'])}")
        if agg["rows"]:
            df = pd.DataFrame(agg["rows"])
            piv = df.pivot_table(index=["statement", "order", "line"], columns="group",
                                 values="amount", aggfunc="sum", fill_value=0.0)
            piv[L("合计", "Total")] = piv.sum(axis=1)
            piv = piv.reset_index().sort_values(["statement", "order"]).drop(columns="order")
            piv["statement"] = piv["statement"].map(lambda k: L(*STATEMENT.get(k, (k, k))))
            piv = piv.rename(columns={"statement": L("报表", "Statement"),
                                      "line": L("项目", "Line")})
            st.dataframe(piv, hide_index=True, width="stretch", height=480,
                         column_config={k: st.column_config.NumberColumn(k, format="localized")
                                        for k in piv.columns
                                        if k not in (L("报表", "Statement"), L("项目", "Line"))})
        rows = []
        for e in intake.entities(c, eid):
            st_ = intake.statements(c, eid, e["entity_id"])
            prog = intake.mapping_progress(c, eid, e["entity_id"])
            t = st_["totals"] if st_ else {}
            rows.append({L("公司", "Company"): e["entity_name"],
                         L("币种", "Currency"): e.get("functional_currency") or "CNY",
                         L("营业收入", "Revenue"): t.get("营业收入"),
                         L("利润总额", "PBT"): t.get("利润总额"),
                         L("资产总计", "Total assets"): t.get("资产总计"),
                         L("映射确认", "Mapping confirmed"):
                             f"{prog['confirmed']}/{prog['total']}" if prog["total"] else "—",
                         L("状态", "Status"): L("未导入", "No TB") if not st_ else
                         (L("映射未全部确认", "Mapping open") if prog["confirmed"] < prog["total"]
                          else L("已映射", "Mapped"))})
        st.markdown(L("**各公司关键数据**（单体，未抵销、未调整）", "**Per company** (unadjusted)"))
        pdf = pd.DataFrame(rows)
        st.dataframe(pdf, hide_index=True, width="stretch",
                     column_config=_num(pdf, [L("营业收入", "Revenue"), L("利润总额", "PBT"),
                                              L("资产总计", "Total assets")]))

    with tabs[1]:
        pages_p1.fx_section(c, eid, ctx)
    with tabs[2]:
        pages_p2.consolidation_section(c, eid, ctx)
    with tabs[3]:
        st.markdown(L("**生成范围确定数据**", "**Prepare scoping data**"))
        st.write(L("按已确认的审计组成部分，把映射后的报表项目写入“5 重要性水平”和“7 集团审计范围”使用的"
                   "组成部分及报表项目数据。已录入的风险评级会保留。未确认的组成部分、尚未录入汇率的外币公司"
                   "不包含在内；已录入汇率的外币公司按折算后人民币金额写入。",
                   "Writes the mapped statement lines of confirmed components into the data "
                   "used by pages 5 and 7. Risk ratings already entered are kept."))
        last = intake.last_prepared(c, eid)
        if last:
            st.caption(L(f"上次生成：{last}", f"Last prepared: {last}"))
        legacy = c.execute("SELECT COUNT(*) FROM components WHERE source IS NULL OR "
                           "source!='tb'").fetchone()[0]
        rep = False
        if legacy:
            rep = st.checkbox(L(f"替换通过 CSV 模板导入的 {legacy} 个组成部分数据",
                                f"Replace {legacy} components imported from CSV templates"))
        once = Once("cn_prepare")
        if once(st.button(L("生成 / 更新范围确定数据", "Prepare scoping data"), type="primary",
                          key=once.key)):
            try:
                r = intake.prepare_scoping(c, eid, ctx["me"], replace_legacy=rep)
                once.say(f"已写入 {r['components']} 个组成部分、{r['accounts']} 个报表项目行。",
                         f"{r['components']} components, {r['accounts']} rows written.")
                if r["skipped"]:
                    once.say("未包含：" + "、".join(r["skipped"]),
                             "Not included: " + ", ".join(r["skipped"]), "warning")
                once.done()
            except ValueError as err:
                st.error(str(err))
        once.said()
    c.close()


# ============================================================ helpers for other pages
def benchmark_box(c, eid: int) -> dict | None:
    """Candidate benchmarks from the mapped trial balances; returns the one picked."""
    cands = intake.benchmark_candidates(c, eid)
    if not cands:
        return None
    with st.expander(L("候选基准（来自已映射的科目余额表）", "Candidate benchmarks (mapped TBs)"),
                     expanded=True):
        df = pd.DataFrame(cands)
        df["label"] = [f"{r.level}{' · ' + r.entity if isinstance(r.entity, str) else ''}"
                       f" · {r.benchmark} {r.amount:,.0f} {r.currency}"
                       for r in df.itertuples()]
        st.dataframe(df[["level", "entity", "benchmark", "benchmark_type", "amount",
                         "currency", "source"]].rename(columns={
                             "level": L("层级", "Level"), "entity": L("公司", "Company"),
                             "benchmark": L("基准", "Benchmark"),
                             "benchmark_type": L("类型", "Type"),
                             "amount": L("金额", "Amount"), "currency": L("币种", "Currency"),
                             "source": L("来源（数据版本）", "Source (data version)")}),
                     hide_index=True, width="stretch",
                     column_config={L("金额", "Amount"): st.column_config.NumberColumn(
                         format="localized")})
        st.caption(L("基准及百分比由审计人员根据职业判断选择；系统提供的百分比仅为示例参数，"
                     "不是审计准则规定。集团汇总为抵销前金额，外币公司未折算的不含在内。",
                     "Benchmark and percentage are the auditor's judgement; the defaults "
                     "are examples, not requirements of the standards."))
        cny = df[df["currency"] == "CNY"]
        i = st.selectbox(L("选择作为本次计算的基准", "Use as benchmark"), list(cny.index),
                         format_func=lambda k: cny.loc[k, "label"], key="cn_bench_pick")
        if st.button(L("填入下方计算表", "Fill the form below")):
            r = cny.loc[i]
            st.session_state["cn_bench"] = {"benchmark_type": r["benchmark_type"],
                                            "benchmark_amount": float(r["amount"]),
                                            "benchmark_source": r["source"]}
            st.rerun()
    return st.session_state.get("cn_bench")


def intake_panel(c) -> None:
    """Dashboard panel: what has been received, versions, mapping, open checks."""
    eid = intake.engagement_id(c)
    s = intake.intake_status(c, eid)
    st.subheader(L("客户资料及数据状态", "Client data status"))
    if not s.get("profile"):
        st.info(L("尚未创建项目。请从“1 客户资料接收”开始。", "Start on page 1."))
        return
    m = st.columns(5)
    m[0].metric(L("已接收文件", "Files"), s["files"])
    m[1].metric(L("已导入科目余额表的公司", "Companies with TB"),
                f"{s['entities_with_tb']} / {s['entities']}")
    mp = s["mapping"]
    m[2].metric(L("科目映射已确认", "Mappings confirmed"),
                f"{mp['confirmed']} / {mp['total']}")
    m[3].metric(L("校验未通过", "Checks failed"), s["checks_failed"])
    m[4].metric(L("校验警告", "Warnings"), s["checks_warning"])
    if s["missing_core"]:
        st.warning(L("缺少核心资料：", "Core documents missing: ") + "、".join(s["missing_core"]))
    if s["affected"]:
        st.markdown(L("**数据更新影响**", "**Impact of updated data**"))
        st.dataframe(pd.DataFrame(s["affected"]).rename(columns={
            "entity": L("公司", "Company"), "area": L("领域", "Area"),
            "impact": L("影响", "Impact")})[[L("公司", "Company"), L("领域", "Area"),
                                             L("影响", "Impact")]],
            hide_index=True, width="stretch")


def standards_registry() -> None:
    """Page 14 tab: the standards registry and the rules that cite it."""
    data = standards.load()
    st.caption(f"{data.get('profile_name')} · {L('核对日期', 'reviewed')} "
               f"{data.get('reviewed_at')}")
    st.caption(data.get("review_note", ""))
    df = pd.DataFrame(standards.standards())
    df["status"] = df["status"].map(lambda s: L(standards.STATUS_ZH.get(s, s), s))
    df["rules"] = df["rules"].apply(lambda r: ", ".join(r or []))
    st.dataframe(df[["id", "name", "status", "revision", "effective_date",
                     "applicable_period", "entity_types", "source", "verified", "rules"]],
                 hide_index=True, width="stretch",
                 column_config={"source": st.column_config.LinkColumn(),
                                "verified": st.column_config.CheckboxColumn()})
    st.markdown(L("**系统规则及其依据类型**", "**System rules and their basis**"))
    st.caption(data.get("basis_note", ""))
    rdf = pd.DataFrame(standards.rules())
    rdf["standards"] = [standards.refs(r) for r in rdf["id"]]
    rdf["tests"] = rdf["tests"].apply(lambda t: "\n".join(t or []))
    st.dataframe(rdf[["id", "name", "module", "basis", "kind", "description", "standards",
                      "tests"]], hide_index=True, width="stretch")
