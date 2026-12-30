"""
pages_incidents.py - Module 15, 泄露处置: what is done about a file that got out (V6.0)
======================================================================================
The incidents that were recorded under 导出与溯源, and for the one chosen
  事实         who deals with it, how many people it concerns, and the questions on which it
              depends what has to be done
  义务         what has to be done, for whom, until when and by which article; done, or left out
              with the consent of a second person
  暂停导出      of the person who exported the file, or from the engagement
  文稿         drafts of the letters and of the report
  经过与结案    every step, notes, and closing

incidents.py does the work. The registry only knows how many people are concerned. Their names are
read from the file again when they are needed, and stay in the session of whoever has the file.

Each form has a guard of its own (Once): with one for all of them, saving one would empty what was
entered in the others.
"""
from __future__ import annotations

import hashlib

import pandas as pd
import streamlit as st

import access
import exports as X
import incidents as I
from engines import docx, exposure
from engines import duties as D
from engines import notices as N
from pages_cn import L, Once, _kept, pick_record
from pages_exports import by_clock, export_box, whom
from screen import literal

STATUS = {"no": ("— 不适用", "— Does not apply"), "ask": ("❔ 待判断", "❔ To be judged"),
          "open": ("🔴 待办理", "🔴 To do"), "waits": ("🟠 待另一人同意", "🟠 Needs a second person"),
          "done": ("✅ 已办理", "✅ Done"), "skipped": ("⚪ 不办理，已同意", "⚪ Left out, agreed")}
AGAIN = {"facts": ("登记“不办理”之后事实有了变化，请重新决定。",
                   "The facts have changed since it was to be left out: decide again."),
         "refused": ("另一人不同意不办理，请办理。", "The second person did not agree to leave it out.")}
HELP = {
    "role": ("示例判断：审计由本所决定查什么、怎么查，通常是处理者；只按客户的指示加工数据，才是受托人。以律师意见为准。",
             "An example: in an audit the firm decides what to look at and how, so it is usually "
             "the processor; it is entrusted if it only does with the data what the client says. "
             "The firm's lawyer decides."),
    "important": ("重要数据、核心数据由客户告知，写在业务约定书或确认函中（财会〔2024〕6号第九条）。不确定时先不回答，向客户核实。",
                  "The client says what is important or core data, in the engagement letter or a "
                  "confirmation. If in doubt leave it open and ask the client."),
    "loss": ("网络安全事件“较大”以上的标准之一。", "One of the criteria of a 'fairly serious' incident.")}
DRAFTS = {
    "client": ("告诉客户发生了什么、涉及哪些信息、已采取的措施和需要的协助，附涉及人员名单。",
               "Tells the client what happened, what it concerns, what was done and what help is "
               "needed, with the list of the people concerned."),
    "authority": ("按《个人信息保护法》第五十七条的内容写；可能要按网络安全事件报告时，另加"
                  "《国家网络安全事件报告管理办法》第七条要求的各项。",
                  "Has what the Personal Information Protection Law asks for and, if a network "
                  "security incident may have to be reported, the items of those rules, too."),
    "person": ("给每个涉及的人：涉及他的哪些信息、可能的影响、可以做什么、怎样联系。",
               "For each of the people concerned: what of theirs, what may follow, what they can "
               "do and whom to contact."),
    "internal": ("全部事实、每项义务的办理情况和全部经过，用于归档和结案。",
                 "All facts, what was done about each duty, and every step: for the file.")}


def _t(pair) -> str:
    return L(*pair[:2])


def _said(who: str, text: str) -> str:
    """who: with its link, if it has one; text: as somebody wrote it."""
    return L(f"{who}：", f"{who}: ") + literal(text)


def _work(once: Once, zh: str, en: str, fn, *args, **kw) -> None:
    try:
        fn(*args, **kw)
    except ValueError as e:
        st.error(str(e))
        return
    once.done(zh, en)


# ----------------------------------------------------------------- the tab
def incident_tab(ctx: dict) -> None:
    reg, me = ctx["reg"], ctx["username"]
    st_ = reg.security_settings()
    st.caption(L(
        "文件流到外面以后要做的事：谁处理、涉及多少人、要告诉谁、什么时限。先在“导出与溯源”中查出来源并登记，再到这里"
        "逐项办理。依据是法规的大意，按发现之日施行的版本列出；合同和行业规定可能要求更多，不是法律意见。",
        "What has to be done once a file is outside: who deals with it, how many people it "
        "concerns, who has to be told and by when. First trace the file under 'Exports & tracing' "
        "and record it. The rules are given in short, in the version in force on the day it was "
        "found; contracts and the rules of an industry may ask for more. Not legal advice."))
    all_ = I.listing(reg, me)
    with st.container():                     # comes and goes, see Once
        if wrong := I.check(reg):
            st.error(L("处置记录与操作日志不一致，可能被改动或丢失：",
                       "Steps that differ from the access log, altered or lost: ")
                     + L("、", ", ").join(n for n, _p in wrong))
    if not all_:
        st.info(L("没有登记过文件外流。", "No leak has been recorded."))
    else:
        exports = {r["number"]: r for r in X.register(reg)}
        ds = {x["number"]: I.duties(x, exports.get(x["export"]), st_) for x in all_}
        _list(all_, exports, ds, st_)
        n = pick_record(st, L("处理事件", "Work on an incident"), {
            x["number"]: f"{x['number']} · {x['exporter']} · {_when(x['found_at'], st_)}"
            + L("（演练）", " (drill)") * x["drill"] for x in all_}, "incident")
        x = next(x for x in all_ if x["number"] == n)
        _incident(ctx, x, exports.get(x["export"]), ds[n], st_)
    if ctx["can_admin"]:
        _hours(ctx, st_)


def _when(at: str, st_: dict) -> str:
    return f"{access.local(at, st_['timezone']):%Y-%m-%d %H:%M}"


def _state(x: dict, far: dict) -> str:
    return L("已结案", "Closed") if x["closed"] else L("处置中", "Open") + (
        L(f"，⏰ 超期 {far['late']} 项", f", ⏰ {far['late']} overdue") if far["late"] else "")


def _people(x: dict, export: dict | None) -> str:
    f = I.figures(x, export)
    if f["most"] is None:
        return L("未知", "Unknown")
    return f"{f['most']:,}" if f["least"] in (None, f["most"]) else \
        f"{f['least']:,} – {f['most']:,}"


def _list(all_: list[dict], exports: dict, ds: dict, st_: dict) -> None:
    rows = []
    for x in all_:
        far = I.progress(ds[x["number"]])
        rows.append({
            L("事件", "Incident"): x["number"] + L("（演练）", " (drill)") * x["drill"],
            L("状态", "Status"): _state(x, far), L("发现时间", "Found"): _when(x["found_at"], st_),
            L("导出编号", "Export"): x["export"], L("导出人", "Exported by"): x["exporter"],
            L("涉及人数", "People"): _people(x, exports.get(x["export"])),
            L("负责人", "Handler"): x["handler"] or "",
            L("已办理", "Settled"): f"{far['all'] - far['left']} / {far['all']}",
            L("下一个时限", "Next due"): f"{far['next']:%m-%d %H:%M}" if far["next"] else ""})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", column_config={
        L("事件", "Incident"): st.column_config.TextColumn(width=130)})    # else as for the first one


def _incident(ctx: dict, x: dict, export: dict | None, ds: list[dict], st_: dict) -> None:
    me, able = ctx["username"], I.able(ctx["reg"], x)
    with st.container():                     # comes and goes, see Once
        if x["closed"]:
            st.success(L(f"已由 {x['closed']['by']} 结案。原因：{x['closed']['cause']}　教训和改进："
                         f"{x['closed']['lessons']}",
                         f"Closed by {x['closed']['by']}. Cause: {x['closed']['cause']} Lessons: "
                         f"{x['closed']['lessons']}"))
        elif me not in able:
            st.info(L("这个文件是你导出的，由其他复核人或管理员处置（职责分离）。你可以查看，不能办理。",
                      "You exported this file: another reviewer or administrator deals with it "
                      "(segregation of duties). You can look, but not act."))
        elif able == [me]:
            st.warning(L("能处置这个事件的只有你一人。决定“不办理”和结案都须有第二个人，请先让另一位复核人加入项目。",
                         "You are the only one who can deal with this. Leaving something out and "
                         "closing need a second person: add another reviewer to the engagement."))
        if export is None:
            st.error(L("登记中已经没有这次导出，无法生成文稿。",
                       "The export is no longer in the register: no drafts can be made."))
        if x["drill"]:
            st.info(L("这是演练：不产生行为风险提示，暂停导出也不真的生效。",
                      "This is a drill: there is no behaviour prompt, and exports are not really "
                      "stopped."))
    may, hand = me in able and not x["closed"], _at_hand(x, export)
    tabs = st.tabs([L("事实", "Facts"), L("义务", "Duties"), L("暂停导出", "Stop exports"),
                    L("文稿", "Drafts"), L("经过与结案", "History & closing")], key="inc_tabs")
    with tabs[0]:
        _facts(ctx, x, export, st_, able, may, hand)
    with tabs[1]:
        _duties(ctx, x, ds, st_, may)
    with tabs[2]:
        _holds(ctx, x, st_, may)
    with tabs[3]:
        if me in able and export:
            _drafts(ctx, x, export, st_, hand)
        else:
            st.info(L("文稿由处置的人生成。", "Drafts are for those who deal with the incident."))
    with tabs[4]:
        _history(ctx, x, export, st_, may, me in able)


# ----------------------------------------------------------------- facts
def _at_hand(x: dict, export: dict | None) -> tuple[set[str], dict | None]:
    """(what this session has: "part", what was found, "whole", the export itself; whom it
    concerns, by name)."""
    known = {y["hash"]: {"part"} for y in x["finds"] if y["hash"]}
    if export:
        known.setdefault(export["file_hash"], set()).add("whole")
    files = _kept("_files")
    name, res = files.get("traced", ("", {}))
    have = {res.get("hash"): res.get("concerns"), **dict([files.get("again", ("", None))])}
    return next(((known[h], c) for h, c in have.items() if h in known and c), (set(), None))


def _struck(x: dict) -> list[str]:
    return _kept("_files").get(("struck", x["number"]), [])


def _facts(ctx: dict, x: dict, export: dict | None, st_: dict, able: list[str], may: bool,
           hand: tuple[set[str], dict | None]) -> None:
    f = I.figures(x, export)
    st.dataframe(pd.DataFrame([{L("发现时间", "Found"): _when(y["found_at"], st_),
                                L("在哪里、怎样发现的", "Where and how"): y["where"],
                                L("文件", "File"): y["file"], L("登记人", "Recorded by"): y["by"]}
                               for y in x["finds"]]), hide_index=True, width="stretch")
    for zh, en, n in (("**发现的内容**：", "**What was found**: ", f["part"]),
                      ("**整份导出文件**：", "**The whole export**: ", f["whole"])):
        st.markdown(L(zh, en) + (L("还没有统计涉及多少人。", "nobody has counted the people yet.")
                                 if n is None else whom(n) + L("。", ".")))
    once = Once("inc_assign")
    with st.form(f"{once.key}_assign_{x['number']}"):
        a = st.columns([3, 1], vertical_alignment="bottom")
        to = a[0].selectbox(L("负责人", "Handler"), able, placeholder=L("请选择", "Choose"),
                            index=able.index(x["handler"]) if x["handler"] in able else None)
        go = a[1].form_submit_button(L("指定", "Assign"), disabled=not may, width="stretch")
    if once(go):
        _work(once, "已指定负责人。", "Assigned.", I.assign, ctx["reg"], x["number"], to,
              ctx["username"])
    once.said()
    _names(x, export, hand)
    which, found = hand
    once = Once("inc_facts")
    with st.form(f"{once.key}_facts_{x['number']}"):
        st.markdown(L("**影响要办理什么的几个问题**（不确定就先空着）",
                      "**What the duties depend on** (leave open what is not known)"))
        said = {q: st.radio(L(zh, en), list(of), horizontal=True,
                            index=list(of).index(x["answers"][q]) if q in x["answers"] else None,
                            format_func=lambda a, of=of: _t(of[a]),
                            help=_t(HELP[q]) if q in HELP else None)
                for q, (zh, en, of) in D.QUESTIONS.items()}
        more = st.number_input(
            L("另外还涉及多少人（文件里没有写姓名的；没有就填 0）",
              "How many more people it concerns (not named in the file; 0 if there are none)"),
            0, None, x["more"], step=1)
        if unsure := {n: t for n, t in sorted(found["people"].items()) if t} if found else {}:
            struck = st.multiselect(
                L("下面这些从摘要中认出，请选出不是人名的", "Found in summaries: choose what is no name"),
                list(unsure), [n for n in _struck(x) if n in unsure],
                format_func=lambda n: f"{n}（{unsure[n]}）", placeholder=L("没有就不选", "None"))
        else:
            struck = []
        go = st.form_submit_button(L("保存事实", "Save the facts"), type="primary",
                                   disabled=not may)
    if once(go):
        if found:
            _kept("_files")["struck", x["number"]] = struck
        n = dict.fromkeys(which, exposure.counts(found, struck)) if found else {}
        _work(once, "已保存，义务和时限已重新判断。", "Saved: the duties have been judged again.",
              I.answer, ctx["reg"], x["number"], {q: a for q, a in said.items() if a},
              ctx["username"], more, **n)
    once.said()


def _names(x: dict, export: dict | None, hand: tuple[set[str], dict | None]) -> None:
    """The list of the people, from a file that somebody chooses again."""
    _which, found = hand
    files = _kept("_files")
    up = st.file_uploader(
        L("核对姓名、生成名单时，请重新选择发现的文件，或当时导出的那个文件（系统不保存姓名）",
          "To check the names or list them, choose the found file or the export once more (names "
          "are not kept)"),
        type=["xlsx", "xlsm", "xls", "csv", "txt"], key=f"inc_file_{x['number']}")
    if up:
        sha = hashlib.sha256(up.getvalue()).hexdigest()
        if sha not in {*(y["hash"] for y in x["finds"]), export and export["file_hash"]}:
            st.error(L("这不是登记的那个文件，也不是那次导出的文件（内容不同）。",
                       "This is neither the file that was recorded nor the export (its content "
                       "differs)."))
        elif files.get("again", ("",))[0] != sha:
            files["again"] = sha, X.concerns(up.getvalue(), up.name)
            st.rerun()
    if found:
        with st.expander(L(f"涉及的人：{len(found['people'])} 个姓名（只在本次会话中显示）",
                           f"People concerned: {len(found['people'])} names (in this session "
                           f"only)")):
            st.dataframe(pd.DataFrame([{
                L("姓名", "Name"): n, L("从哪里认出", "Found in"): t or L("人员列", "A column of names"),
                L("还涉及", "Also"): L("、", ", ").join(L(zh, en) for k, zh, en in (
                    ("money", "金额", "amounts"), ("pay", "收入", "pay"),
                    ("health", "医疗、工伤、产假", "health")) if n in found[k])}
                for n, t in sorted(found["people"].items())]), hide_index=True, width="stretch")


# ----------------------------------------------------------------- duties
def _until(d: dict) -> str:
    if not d["due"]:
        return L("其他事项办完后 30 日内", "30 days after the rest is done") \
            if d["days"] and d["status"] != "no" else ""
    return f"{d['due']:%Y-%m-%d %H:%M}" + ("" if d["legal"] else L("（内部目标）", " (own target)"))


def _status(d: dict) -> str:
    return _t(STATUS[d["status"]]) + (L("（⏰ 超期）", " (⏰ late)") if d["late"] else "")


def _duties(ctx: dict, x: dict, ds: list[dict], st_: dict, may: bool) -> None:
    st.dataframe(pd.DataFrame([{
        L("事项", "Duty"): L(*D.DUTIES[d["key"]][:2]), L("向谁", "To whom"): L(*D.DUTIES[d["key"]][2:]),
        L("时限", "Until"): _until(d), L("状态", "Status"): _status(d),
        L("依据", "Basis"): "；".join(f"《{b['law']}》{b['article']}" for b in d["basis"])}
        for d in ds]), hide_index=True, width="stretch", height="content")
    st.caption(L(f"只有法规写明小时数或天数的，才按法规列时限。法规只说“及时”“立即”的，列的是本所的内部目标："
                 f"发现后 {st_['incident_hours']} 小时（示例，管理员可改）。",
                 f"A time is a legal one only where the rule gives hours or days. Where it says "
                 f"'promptly' or 'at once', the firm's own target is shown: "
                 f"{st_['incident_hours']} hours after discovery (an example, an administrator can "
                 f"change it)."))
    key = pick_record(st, L("办理哪一项", "Work on"), {
        d["key"]: f"{L(*D.DUTIES[d['key']][:2])} · {_status(d)}" for d in ds}, "duty")
    d = next(d for d in ds if d["key"] == key)
    with st.container(border=True):
        st.markdown(f"**{L(*D.DUTIES[key][:2])}**　{L(d['why'], d['why_en'])}\n"
                    + "".join("- " + _said(f"[《{b['law']}》{b['article']}]({b['url']})",
                                           L(b["says"], b["says_en"])) + "\n"
                              for b in d["basis"]))
        if d["again"]:
            st.warning(_t(AGAIN[d["again"]]))
        if s := d["settled"]:
            st.markdown(L("**办理情况**：", "**What was done**: ")
                        + _said(f"{_when(s['when'], st_)} {s['by']}", s["text"])
                        + (L(f"（{s['agreed']} 同意）", f" (agreed by {s['agreed']})")
                           if s["agreed"] else ""))
        if d["status"] in ("open", "ask"):
            _settle(ctx, x, d, st_, may)
        elif d["status"] == "waits":
            _agree(ctx, x, d, may)
    Once("inc_duty").said()


def _settle(ctx: dict, x: dict, d: dict, st_: dict, may: bool) -> None:
    key, by, reg = d["key"], ctx["username"], ctx["reg"]
    once, (a, b) = Once("inc_duty"), st.columns(2)
    with a, st.form(f"{once.key}_done_{x['number']}_{key}"):
        at = st.datetime_input(L("办理时间", "Done at"), None, step=60)
        text = st.text_area(L("找了谁、用什么方式、对方怎样答复", "Whom, how, and what they answered"),
                            max_chars=1000, height=100)
        st.caption(by_clock(st_["timezone"]))
        go = st.form_submit_button(L("登记已办理", "Record as done"), type="primary",
                                   disabled=not may)
    if once(go):
        _work(once, "已登记办理。", "Recorded.", I.done, reg, x["number"], key, at, text, by)
    with b, st.form(f"{once.key}_skip_{x['number']}_{key}"):
        why = st.text_area(L("不办理的理由", "Why it need not be done"), max_chars=1000, height=100)
        st.caption(L("须由另一人同意。事实有变化时，要重新决定。",
                     "A second person has to agree. It is decided again if the facts change."))
        go = st.form_submit_button(L("决定不办理", "Leave it out"),
                                   disabled=not may or d["status"] == "ask")
    if once(go):
        _work(once, "已登记，等另一人同意。", "Recorded; a second person has to agree.", I.skip, reg,
              x["number"], key, why, by)


def _agree(ctx: dict, x: dict, d: dict, may: bool) -> None:
    key, by, reg = d["key"], ctx["username"], ctx["reg"]
    once, mine = Once("inc_duty"), by == d["settled"]["by"]
    with st.form(f"{once.key}_agree_{x['number']}_{key}"):
        st.caption(L("这是你自己的决定，须由另一人同意。", "Your own decision: somebody else has to agree.")
                   if mine else L("请核对理由和依据，再决定是否同意。",
                                  "Look at the reason and at the rule before you agree."))
        why = st.text_input(L("不同意的理由", "Why not, if you do not agree"), max_chars=300)
        a, b = st.columns(2)
        yes = a.form_submit_button(L("同意不办理", "Agree"), type="primary",
                                   disabled=not may or mine)
        no = b.form_submit_button(L("不同意，须办理", "Do not agree"), disabled=not may or mine)
    if once(yes):
        _work(once, "已同意不办理。", "Agreed.", I.agree, reg, x["number"], key, True, by)
    if once(no):
        _work(once, "已退回，须办理。", "Sent back: it has to be done.", I.agree, reg, x["number"],
              key, False, by, why)


# ----------------------------------------------------------------- stopped exports
def _holds(ctx: dict, x: dict, st_: dict, may: bool) -> None:
    names = {e["eng_key"]: e["name"] for e in ctx["reg"].list_engagements(True)}
    st.caption(L("查清之前，可以先停止这个人或这个项目的全部导出；解除后恢复。处置用的文稿不受影响。各人电脑上的 "
                 "AuditScope 须为 V6.0 或以上才会照办。",
                 "Until the matter is clear, all exports of the person or from the engagement can "
                 "be stopped; they go on after the release. The drafts here are not concerned. "
                 "It needs V6.0 or later on each computer."))
    once = Once("inc_hold")
    with st.form(f"{once.key}_hold_{x['number']}"):
        who = st.radio(L("暂停谁的导出", "Whose exports"), [
            x["exporter"], *([None] if x["eng_key"] is not None else [])], horizontal=True,
            format_func=lambda u: literal(
                L(f"导出人 {u}", f"{u}, who exported the file") if u else
                L(f"整个项目：{names.get(x['eng_key'], '')}",
                  f"The whole engagement: {names.get(x['eng_key'], '')}")))
        why = st.text_input(L("暂停的理由", "Why"), max_chars=300)
        go = st.form_submit_button(L("暂停导出", "Stop the exports"), disabled=not may)
    if once(go):
        _work(once, "已暂停。", "Stopped.", I.hold, ctx["reg"], x["number"], why, ctx["username"],
              who)
    once.said()
    with st.container():                     # comes and goes, see Once
        for i, h in x["holds"].items():
            with st.form(f"{once.key}_release_{i}"):
                st.markdown(L("**暂停中**：", "**Stopped**: ")
                            + f"{h['user'] or literal(names.get(h['eng_key']))}　"
                            + _said(f"{_when(h['at'], st_)} {h['by']}", h["text"]))
                why = st.text_input(L("解除的理由", "Why it can go on"), max_chars=300)
                go = st.form_submit_button(L("解除暂停", "Release"), disabled=not may)
            if once(go):
                _work(once, "已解除。", "Released.", I.release, ctx["reg"], x["number"], i, why,
                      ctx["username"])


# ----------------------------------------------------------------- drafts
def _drafts(ctx: dict, x: dict, export: dict, st_: dict,
            hand: tuple[set[str], dict | None]) -> None:
    kind = st.selectbox(L("文稿", "Draft"), list(N.LETTERS), key="inc_draft",
                        format_func=lambda k: _t(N.LETTERS[k]))
    name, name_en, purpose, stem = N.LETTERS[kind]
    _which, found = hand
    struck, number = _struck(x), x["number"]
    st.caption(_t(DRAFTS[kind]) + L(
        "黄色的【】是系统不知道的内容，请补齐；发出前由数据安全负责人和律师审阅。文稿为中文。",
        " Yellow 【】 is what the program does not know: fill it in, and have the data security "
        "officer and the lawyer read it before it is sent. The drafts are in Chinese."))
    with st.container():                     # comes and goes, see Once
        if kind == "client" and not found:
            st.info(L("附件的人员名单现在是空的：请先在“事实”中重新选择文件，再生成。",
                      "The list of people would be empty: choose the file again under 'Facts' "
                      "first."))
    engagement = next((e["name"] for e in ctx["reg"].list_engagements(True)
                       if e["eng_key"] == x["eng_key"]), "")

    def make() -> tuple[bytes, int]:
        f = I.facts(x, export, st_, engagement, found if kind == "client" else None, struck)
        return docx.build(N.DRAFT[kind](f)), len(f["names"] or ())

    people = len(found["people"].keys() - set(struck)) if kind == "client" and found else 0
    export_box(ctx, "letter", L(f"{name}（.docx）", f"{name_en} (.docx)"), name,
               f"{stem}_{number}.docx", make, eng=x["eng_key"],
               about=(number, kind, len(x["steps"]), people),
               letter=(purpose, (f"外流事件 {number}" + "（演练）" * x["drill"],
                                 f"Incident {number}" + " (drill)" * x["drill"]),
                       {"people": people}))


# ----------------------------------------------------------------- history, closing
def _history(ctx: dict, x: dict, export: dict | None, st_: dict, may: bool, able: bool) -> None:
    reg, me, number = ctx["reg"], ctx["username"], x["number"]
    st.dataframe(pd.DataFrame([{
        L("时间", "Time"): _when(s["at"], st_), L("用户", "User"): s["username"],
        L("步骤", "Step"): _t(I.label(s["step"])), L("内容", "Detail"): _t(I.describe(s))}
        for s in x["steps"]]), hide_index=True, width="stretch")
    once = Once("inc_note")
    with st.form(f"{once.key}_note_{number}"):
        a = st.columns([4, 1], vertical_alignment="bottom")
        text = a[0].text_input(L("记录进展", "Note"), max_chars=1000)
        go = a[1].form_submit_button(L("记录", "Record"), disabled=not may, width="stretch")
    if once(go):
        _work(once, "已记录。", "Recorded.", I.note, reg, number, text, me)
    once.said()
    once = Once("inc_close")
    if x["closed"]:
        with st.form(f"{once.key}_reopen_{number}"):
            why = st.text_input(L("重新打开的理由", "Why it is opened again"), max_chars=300)
            go = st.form_submit_button(L("重新打开", "Reopen"), disabled=not able)
        if once(go):
            _work(once, "已重新打开。", "Opened again.", I.reopen, reg, number, why, me)
    else:
        left = I.to_do(x, export, st_)
        with st.form(f"{once.key}_close_{number}"):
            st.markdown(L("**结案**", "**Close it**"))
            st.caption(L("还差：", "Still to do: ") + L("；", "; ").join(_t(p) for p in left)
                       if left else L("各项都已办完。由没有参与处置的复核人或管理员结案。",
                                      "Everything is settled. Somebody who has not worked on it "
                                      "closes it."))
            cause = st.text_area(L("原因：文件是怎样流出的", "Cause: how the file got out"),
                                 max_chars=1000, height=80)
            lessons = st.text_area(L("教训和改进", "Lessons and what will change"), max_chars=1000,
                                   height=80)
            go = st.form_submit_button(L("结案", "Close"), type="primary",
                                       disabled=not may or bool(left))
        if once(go):
            _work(once, "已结案。", "Closed.", I.close, reg, number, cause, lessons, me)
    once.said()


def _hours(ctx: dict, st_: dict) -> None:
    once = Once("inc_hours")
    with st.form(once.key + "_hours"):
        a = st.columns([3, 1], vertical_alignment="bottom")
        n = a[0].number_input(L("内部目标：法规没有写明时限的，发现后多少小时内办理（示例参数）",
                                "Own target: hours after discovery where the rules give no time "
                                "(an example)"), 1, 168, st_["incident_hours"])
        go = a[1].form_submit_button(L("保存", "Save"), width="stretch")
    if once(go):
        if n == st_["incident_hours"]:
            st.info(L("没有改动。", "Nothing has changed."))
        else:
            _work(once, "已保存。", "Saved.", ctx["reg"].set_security_setting, "incident_hours",
                  int(n), ctx["username"])
    once.said()
