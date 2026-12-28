"""
pages_exports.py - Handing out files, and tracing one that was found (V5.9)
===========================================================================
export_box   the form in front of every file with data: what it is for, then its entry
             in the register, and only then the button that hands it out
trace_tab    module 15, 导出与溯源: which export a file or a few lines come from and whom it
             concerns, noting that a file was found outside (prompt DS-09, and from V6.0 an
             incident: pages_incidents.py), and the register

exports.py does the work.
"""
from __future__ import annotations

import datetime as dt
from contextlib import closing
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

import access
import exports as X
import incidents
import protect
from engines import exposure
from pages_cn import L, Once, _kept

OPEN = object()                              # the engagement that is open
HOW = {"file": ("就是导出的那个文件", "The very file that was exported"),
       "marks": ("看不见的标记", "Marks out of sight"),
       "rows": ("内容相同（线索）", "The same rows (a clue)"),
       "number": ("只写有编号", "Only its number is written")}
WRONG = {"changed": ("登记的内容与操作日志不符", "The entry differs from the access log"),
         "missing": ("操作日志中有，登记中没有", "In the access log, but not in the register"),
         "lost": ("有内容指纹，没有登记：可能是同步时被另一台电脑的用户库覆盖了",
                  "A fingerprint without an entry: another computer's registry may have replaced "
                  "it while syncing")}
SKIPPED = {"other engagement": ("其他项目的 {n} 次（打开那个项目再查）",
                                "{n} of other engagements (open that one and trace again)"),
           "no fingerprint": ("没有内容指纹的 {n} 次", "{n} without a fingerprint"),
           "fingerprint gone": ("指纹文件缺失或损坏的 {n} 次",
                                "{n} whose fingerprint is missing or damaged"),
           "other key": ("标记由另一把密钥做的 {n} 次", "{n} marked with another key")}


def _t(pair) -> str:
    return L(*pair)


# ----------------------------------------------------------------- out
def _trace_key(ctx: dict, create: bool = False) -> bytes | None:
    """create: an engagement from before V5.9 gets its key with its first export, not when it is
    opened: that alone must not leave unsaved changes in a team folder."""
    if ctx["eng_key"] is None:
        return None
    with closing(ctx["con"]()) as c:
        return protect.trace_key(c, create and not ctx["readonly"])


def _open_engagement(ctx: dict) -> tuple[list[bytes], dict[str, str]]:
    """What tracing takes from it: its key, and the files that the client gave."""
    if ctx["eng_key"] is None:
        return [], {}
    with closing(ctx["con"]()) as c:
        key = protect.trace_key(c)
        return [key] if key else [], dict(c.execute("SELECT file_hash, original_name "
                                                    "FROM source_files").fetchall())


def export_box(ctx: dict, key: str, title: str, content: str, file: str, make, *,
               level: str = "L3", cap: int | None = None, about=(), eng=OPEN,
               letter: tuple[str, tuple[str, str], dict] | None = None) -> None:
    """
    content: what is exported, as the log names it. make() -> (bytes, rows), after the click.
    about: what the file holds, such as the filters: with other ones, the file made before is no
    longer offered. eng: None for what belongs to the workspace. letter: (purpose, (note, note_en),
    whom it concerns) of a letter about a leak, where nothing is asked (V6.0).
    """
    eng = ctx["eng_key"] if eng is OPEN else eng
    once, files = Once(f"export_{key}"), _kept("_files")          # both before the work, see Once
    once.copy = False                        # it goes into the registry, also from a copy
    with st.form(once.key):
        st.markdown(f"**{title}**")
        if letter:
            purpose, (note, note_en), concerns = letter
            st.caption(L(f"用途：{X.PURPOSES[purpose][0]}。{note}",
                         f"Purpose: {X.PURPOSES[purpose][1]}. {note_en}"))
        else:
            concerns, a = None, st.columns([1, 2])
            purpose = a[0].selectbox(L("用途", "Purpose"), list(X.PURPOSES), index=None,
                                     format_func=lambda p: _t(X.PURPOSES[p]),
                                     placeholder=L("请选择", "Choose"))
            note = a[1].text_input(L("给谁、做什么（发到项目组以外时必填）",
                                     "For whom and what (required if it leaves the team)"),
                                   max_chars=200)
        go = st.form_submit_button(L("登记并生成文件", "Record it and make the file"))
    if once(go):
        try:
            X.ask(purpose, note)             # before the work of making it
            if not letter:
                X.on_hold(ctx["reg"], ctx["username"], eng)
            with st.spinner(L("正在生成文件…", "Making the file…")):
                data, rows = make()
                name = next((e["name"] for e in ctx["reg"].list_engagements(True)
                             if e["eng_key"] == eng), "")
                done = X.hand_out(
                    ctx["reg"], by=ctx["username"], name=ctx["me"], content=content, file=file,
                    data=data, rows=rows, purpose=purpose, note=note, level=level, cap=cap,
                    eng_key=eng, engagement=name, concerns=concerns,
                    key=_trace_key(ctx, create=True) if eng == ctx["eng_key"] else None)
                files[key] = about, done
                n = exposure.everybody(X.scope(done) or {})
                once.noted(f"已登记，导出编号 {done['number']}"
                           + (f"，文件至少涉及 {n:,} 人" if n else "") + "。请点下面的按钮下载。",
                           f"Recorded, export number {done['number']}"
                           + (f"; it concerns at least {n:,} people" if n else "")
                           + ". Download it below.")
            st.rerun()                       # a second click may cut in where the spinner ends
        except ValueError as e:
            st.error(str(e))
    once.said()
    with st.container():                     # comes and goes, see Once
        held, done = files.get(key, (None, None))
        if done and held == about:
            st.download_button(L(f"下载 {done['file']}", f"Download {done['file']}"),
                               done["data"], file_name=done["file"], type="primary",
                               icon=":material/download:", key=f"get_{key}", on_click="ignore")


# ----------------------------------------------------------------- module 15
def _mine(ctx: dict, rows: list[dict]) -> list[dict]:
    """Entries and hits this person may see: by the rule for the access log."""
    return access.visible([{**r, "event": "export", "detail": ""} for r in rows],
                          ctx["username"], ctx["role"], ctx["mine"])


def trace_tab(ctx: dict) -> None:
    st.caption(L(
        "每次导出先登记用途，再给出文件。每个文件有自己的编号；Excel 文件的每一格还带有看不见的标记（字体颜色的微小差别），"
        "数值、文字和行序都不改动。文件流到外面后，在这里查它来自哪一次导出，只剩几行也可以。",
        "The purpose of each export is recorded before the file is handed out. Every file has a "
        "number of its own, and every cell of an Excel file a mark that cannot be seen (a tiny "
        "difference in the font colour); no value, text or order is changed. Here a file that got "
        "out is traced to its export, even if only a few rows are left."))
    rows = X.register(ctx["reg"])
    _trace(ctx)
    st.divider()
    _register(ctx, rows)


def _trace(ctx: dict) -> None:
    st.subheader(L("溯源", "Trace a file"))
    kind = st.radio(L("要查的是", "To trace"), ["file", "text"], horizontal=True, key="trace_kind",
                    format_func=lambda k: L("文件", "A file") if k == "file"
                    else L("文字或编号", "Text or a number"))
    if kind == "file":
        up = st.file_uploader(L("发现的文件", "The file that was found"), key="trace_file",
                              type=["xlsx", "xlsm", "xls", "csv", "txt", "docx"])
        found, name = (up.getvalue(), up.name) if up else (None, "")
    else:
        found, name = st.text_area(
            L("粘贴内容，或输入打印件上的编号", "Paste the text, or type the number from a print"),
            placeholder=L("每行一条，各项之间用 Tab、逗号或两个空格分开",
                          "One record per line, its items apart by tabs, commas or two spaces"),
            key="trace_text"), "text"
    once, files = Once("trace"), _kept("_files")
    once.copy = False
    if once(st.button(L("溯源", "Trace"), key=once.key, type="primary")):
        if not found or isinstance(found, str) and not found.strip():
            st.error(L("请先选择文件或粘贴内容。", "Choose a file or paste some text first."))
        else:
            try:
                with st.spinner(L("正在比对…", "Comparing…")):
                    res = X.trace(ctx["reg"], found, name, ctx["username"],
                                  *_open_engagement(ctx))
                    files["traced"] = name, res
                    once.noted()
                st.rerun()
            except ValueError as e:
                st.error(str(e))
    once.said()
    name, res = files.get("traced", ("", None))
    with st.container():                     # comes and goes, see Once
        if res:
            _result(ctx, name, res)


def _result(ctx: dict, name: str, res: dict) -> None:
    hits = _mine(ctx, res["hits"])
    sure = [h for h in hits if h["how"] in ("file", "marks")]
    clue = [h for h in hits if h["how"] == "rows"]
    only = [h["number"] for h in hits if h["how"] == "number"]
    what = L("输入的内容", "The text ") if name == "text" else f"“{name}” "
    if res["received"]:
        st.success(L(f"{what}就是客户提供的原件（收到时的文件名：{res['received']}），不是从系统导出的。",
                     f"{what}is a file as the client gave it (received as {res['received']}). It "
                     f"was not exported from here."), icon=":material/inventory_2:")
    if sure:
        st.success(L(f"{what}来自 {len(sure)} 次导出：",
                     f"{what}comes from {len(sure)} export(s): ")
                   + L("、", ", ").join(h["number"] for h in sure)
                   + (L("。标记碰巧吻合的可能性不到百万分之一。",
                        ". The chance of such marks fitting by accident is below one in a "
                        "million.") if any(h["how"] == "marks" for h in sure) else ""),
                   icon=":material/fingerprint:")
    if clue:
        part = L("另有没有标记的部分", "The part without marks stands") if sure else \
            L("没有可以认的标记，但这些行", "There are no marks to go by, but the rows stand")
        st.info(part + L(f"出现在 {len(clue)} 次导出中。", f" in {len(clue)} export(s). ")
                + (L("同一组的导出都含有这些行，只看内容分不清是哪一次。",
                     "Those of one group all hold these rows, so the rows cannot tell them apart. ")
                   if len(clue) > 1 else "")
                + L("客户自己也有同样的数据，所以只能作为线索。",
                    "The client has the same data, so it is a clue only."))
    if only:
        st.warning(L(f"{what}中写有编号 {'、'.join(only)}，但没有标记或内容可以印证。编号可以抄写，"
                     "请结合其他证据判断。",
                     f"{what}has the number {', '.join(only)} written in it, but neither marks "
                     f"nor rows confirm it. A number can be copied: look for other evidence."))
    if res["unknown"]:
        st.warning(L(f"{what}中写有编号 {'、'.join(res['unknown'])}，但登记中没有：可能来自另一个工作区，"
                     "或登记被删除。",
                     f"{what}has the number {', '.join(res['unknown'])} written in it, which is "
                     f"not in the register: it may come from another workspace, or the entry was "
                     f"deleted."))
    if len(hits) < len(res["hits"]):
        n = len(res["hits"]) - len(hits)
        st.info(L(f"还有 {n} 次吻合的导出属于你不参与的项目，请由管理员溯源。",
                  f"{n} more matching export(s) belong to engagements you are no member of: ask an "
                  f"administrator to trace the file."),
                icon=":material/lock:")
    if not res["hits"] and not res["unknown"] and not res["received"]:
        if not res["rows"] and not res["marked"]:
            st.info(L("没有可以比对的内容：每行至少要有两项，其中有日期或金额。",
                      "There is nothing to compare: a row needs at least two items, with a date or "
                      "an amount among them."))
        else:
            st.info(L(f"没有查到。共比对 {res['rows']:,} 行，其中带标记的格子 {res['marked']:,} 个。",
                      f"Nothing found in {res['rows']:,} rows with {res['marked']:,} marked cells.")
                    + (L("不到三行时往往不足以判断，能多给就多给几行。",
                         " Fewer than three rows are often too few to tell: give more if you can.")
                       if res["rows"] < 3 and not res["marked"] else ""))
    if hits:
        tz, names = _names(ctx)
        st.dataframe(pd.DataFrame([{
            L("编号", "Number"): h["number"], L("依据", "Because of"): _t(HOW[h["how"]])
            + (L("，并写有编号", "; its number is written, too")
               if h["written"] and h["how"] in ("marks", "rows") else ""),
            L("吻合", "Fits"): _fits(h), **(_by_rows(h, len(clue) > 1) if clue else {}),
            **_entry(h, tz, names)} for h in hits]), hide_index=True, width="stretch")
    left = [_t(SKIPPED[k]).format(n=n) for k, n in res["skipped"].items()]
    if left and not sure:
        st.caption(L("没能比对的导出：", "Exports that could not be compared: ")
                   + L("；", "; ").join(left))
    if hits:
        st.caption(L("结果说的是来自哪一次导出，不是谁传出去的：文件可能经过别人的手。",
                     "This names the export, not the person who passed the file on: it may have "
                     "gone through other hands."))
        _report(ctx, name, res, hits)


def _fits(h: dict) -> str:
    if h["how"] == "marks":
        return L(f"{h['fits']:,} / {h['of']:,} 格", f"{h['fits']:,} / {h['of']:,} cells")
    if h["how"] == "rows":
        return L(f"{h['fits']:,} / {h['of']:,} 行", f"{h['fits']:,} / {h['of']:,} rows")
    return ""


def _by_rows(h: dict, several: bool) -> dict:
    part = h.get("whole", 0)
    return {**({L("组", "Group"): str(h.get("group", ""))} if several else {}),
            L("占该次导出", "Of that export"):
                "" if not part else "<1%" if part < .01 else f"{part:.0%}"}


def whom(n: dict) -> str:
    """exposure.counts in words."""
    def said(*kinds) -> list[str]:
        return [L(zh, en).format(n=f"{n[k]:,}") for k, zh, en in kinds if n.get(k)]

    all_ = exposure.everybody(n)
    of = said(("unsure", "其中 {n} 人的姓名从摘要中认出，须核对",
               "{n} of them named in summaries, to be checked"),
              ("team", "本所人员 {n} 人", "{n} of the firm's own staff"))
    return L("，", ", ").join([
        (L(f"至少 {all_:,} 人", f"at least {all_:,} people")
         + (L(f"（{'；'.join(of)}）", f" ({'; '.join(of)})") if of else ""))
        if all_ else L("没有认出个人", "nobody recognised"),
        *said(("health", "{n} 人与医疗、工伤、产假有关", "{n} with an illness or a leave"),
              ("pay", "{n} 人与工资、奖金、劳务报酬有关", "{n} with their pay"),
              ("cn_id", "{n} 个完整的身份证号码", "{n} full ID card numbers"),
              ("bank_card", "{n} 个完整的银行卡号", "{n} full bank card numbers"),
              ("bank_account", "{n} 个完整的银行账号", "{n} full bank account numbers"),
              ("mobile", "{n} 个手机号码", "{n} mobile numbers"),
              ("parties", "{n} 家往来单位", "{n} companies"))])


def by_clock(tz: str) -> str:
    """In which time zone a time is entered: this computer may stand in another one."""
    now = dt.datetime.now(dt.timezone.utc)
    ahead = (now.astimezone().utcoffset() - now.astimezone(ZoneInfo(tz)).utcoffset()
             ) / dt.timedelta(hours=1)
    return L(f"时间按工作区的时区（{tz}）填写", f"Times are those of the workspace ({tz})") + (L(
        f"：比这台电脑的时钟{'慢' if ahead > 0 else '快'} {abs(ahead):g} 小时。",
        f", {abs(ahead):g} hours {'behind' if ahead > 0 else 'ahead of'} this computer's clock.")
        if ahead else L("。", "."))


def _report(ctx: dict, name: str, res: dict, hits: list[dict]) -> None:
    found = res["concerns"] and exposure.counts(res["concerns"])
    if found and exposure.everybody(found):
        st.markdown(L("**发现的内容涉及**：", "**It concerns** ") + whom(found) + L("。", "."))
    once = Once("leak")
    once.copy = False
    with st.form(once.key):
        a = st.columns([1, 1, 2])
        number = a[0].selectbox(L("在外部发现的是", "Found outside was"),
                                [h["number"] for h in hits])
        at = a[1].datetime_input(L("发现时间", "Found at"), None, step=60, help=L(
            "报告的时限从发现时起算，请按实际时间填写。",
            "The time for reporting runs from here: enter when it was really found."))
        where = a[2].text_input(L("在哪里、怎样发现的", "Where and how it was found"), max_chars=300)
        st.caption(by_clock(ctx["reg"].security_settings()["timezone"]))
        drill = st.checkbox(L("这是演练（不产生行为风险提示，暂停导出也不真的生效）",
                              "This is a drill (no behaviour prompt, and exports are not really "
                              "stopped)"))
        go = st.form_submit_button(L("登记文件外流", "Record the leak"))
    if once(go):
        try:
            how = next(h["how"] for h in hits if h["number"] == number)
            if how == "number" and not (found and exposure.everybody(found)):
                found = None                 # a number off a print: nobody has seen the rest
            file = "" if name == "text" else name
            n = incidents.report(ctx["reg"], number, at, where, ctx["username"], part=found,
                                 file=file, file_hash=res["hash"] if file or found else "",
                                 drill=drill)
            once.done(f"已登记为演练 {n}。请到“泄露处置”办理。" if drill else
                      f"已登记为事件 {n}。请到“泄露处置”逐项办理：报告和告知有时限。“行为风险提示”中另有一条"
                      "提示（DS-09），由导出人以外的人查明文件怎样流出。",
                      f"Recorded as drill {n}: go on under 'Incidents'." if drill else
                      f"Recorded as incident {n}. Go on under 'Incidents': reports and notices are "
                      "due by a time. 'Behaviour prompts' has a new prompt, too (DS-09): somebody "
                      "other than the person who exported the file finds out how it got out.",
                      choose=("incident", n))
        except ValueError as e:
            st.error(str(e))
    once.said()


# ----------------------------------------------------------------- the register
def _names(ctx: dict) -> tuple[str, dict]:
    reg = ctx["reg"]
    return reg.security_settings()["timezone"], {e["eng_key"]: e["name"]
                                                 for e in reg.list_engagements(True)}


def _entry(r: dict, tz: str, names: dict) -> dict:
    return {L("时间", "Time"): f"{access.local(r['at'], tz):%Y-%m-%d %H:%M}",
            L("导出人", "Exported by"): r["username"],
            L("项目", "Engagement"): names.get(r["eng_key"], ""),
            L("内容", "Content"): r["content"], L("用途", "Purpose"): _t(X.PURPOSES[r["purpose"]]),
            L("给谁、做什么", "For whom and what"): r["note"], L("行数", "Rows"): r["rows"],
            L("涉及人数", "People"): "" if (n := X.scope(r)) is None
            else f"{exposure.everybody(n):,}",
            L("级别", "Level"): r["level"]}


def _register(ctx: dict, rows: list[dict]) -> None:
    st.subheader(L("导出登记", "Register of exports"))
    wrong = X.check(ctx["reg"], rows)
    if wrong:
        st.error(L(f"{len(wrong)} 次导出的登记与操作日志不一致：",
                   f"{len(wrong)} entries differ from the access log:"))
        st.dataframe(pd.DataFrame([{L("编号", "Number"): n, L("问题", "Problem"): _t(WRONG[p])}
                                   for n, p in wrong]), hide_index=True, width="stretch")
    seen, older = _mine(ctx, rows), X.unnumbered(ctx["reg"])
    if not seen:
        st.info(L("还没有登记的导出。", "No exports recorded yet."))
        return
    if not wrong:
        st.caption(L(f"共 {len(seen)} 次，与操作日志逐条核对一致。",
                     f"{len(seen)} exports, each entry as the access log has it.")
                   + (L(f"另有 {older} 次由 V5.9 之前的版本导出，没有编号，只在操作日志中。",
                        f" {older} more were made with a version before V5.9: they have no number "
                        f"and are in the log only.") if older else ""))
    tz, names = _names(ctx)
    st.dataframe(pd.DataFrame([{L("编号", "Number"): r["number"], **_entry(r, tz, names),
                                L("文件", "File"): r["file"]} for r in seen]),
                 hide_index=True, width="stretch")
