"""
pages_agents.py - Module 16 智能体协作 Agent Team (V5.0, V5.1)
==============================================================
Start a run on a model installed on this computer, watch it, read what each
agent looked at, and decide on every finding: adopt it (noted, into the risk
register, or as a client request) or reject it with a reason. Findings are
written in Chinese in either interface language, as the client data is.
V5.1 lists what no finding mentions; the test papers are in pages_evals.py.
V6.1: a text of a model, or of a client, is shown as it was written (literal),
and one with a web or mail address is not adopted without a look at it.
"""
from __future__ import annotations

import json

import pandas as pd
import streamlit as st

import agents
import evals
import intake
import llm
import pages_evals
import planning
import protect
from engines import risk
from pages_cn import L, Once
from screen import addresses, literal

VERDICT = {"支持": (":material/check_circle: 支持", ":material/check_circle: Supported"),
           "证据不足": (":material/help: 证据不足", ":material/help: Not enough evidence"),
           "不同意": (":material/cancel: 不同意", ":material/cancel: Disagrees"),
           "未复核": (":material/remove: 未复核", ":material/remove: Not reviewed")}
SEV = {"高": ("red", "High"), "中": ("orange", "Medium"), "低": ("gray", "Low")}
STATUS_EN = {agents.RUNNING: "Running", agents.DONE: "Finished", agents.STOPPED: "Stopped",
             agents.FAILED: "Failed", agents.DRAFT: "To decide",
             agents.UNVERIFIED: "Failed the check", agents.ADOPTED: "Adopted",
             agents.REJECTED: "Rejected"}
KIND_EN = {"疑似错报": "Possible misstatement", "风险": "Risk", "数据问题": "Data issue",
           "需补充资料": "Needs documents", "可以解释": "Explainable"}
STEP = {"model": ("模型回答", "Model reply"), "tool": ("查询", "Look-up"),
        "refused": ("拒绝的调用", "Refused call"), "check": ("代码核验", "Code check"),
        "gap": ("防漏核对", "Coverage"),
        "plan": ("计划", "Plan"), "limit": ("限制", "Limit"), "error": ("错误", "Error")}
VIEWS = {"run": ("本项目", "This engagement"), "eval": ("评测", "Test papers")}
TARGETS = {"note": ("仅记录采纳", "Adopt, note only"),
           "risk": ("采纳并登记风险", "Adopt into the risk register"),
           "pbc": ("采纳并加入客户资料清单", "Adopt as a client request")}


def _name(key: str) -> str:
    return L(*agents.NAMES.get(key, (key, key)))


def _st(s: str) -> str:
    return L(s, STATUS_EN.get(s, s))


def _setup() -> None:
    st.markdown(L("**首次使用：在终端依次运行**（模型约 6.6 GB，只需下载一次）",
                  "**First use: run these in a terminal** (the model is about 6.6 GB, once)"))
    st.code("brew install ollama\nOLLAMA_NO_CLOUD=1 ollama serve\n"
            f"ollama pull {llm.DEFAULT_MODEL}", language="bash")
    st.caption(L("第二条命令需保持运行，第三条在另一个终端窗口中执行。OLLAMA_NO_CLOUD=1 会关闭 Ollama 的"
                 "云端模型；即使没有设置，本系统也拒绝使用云端模型和非本机地址。",
                 "Keep the second command running and use another window for the third. "
                 "OLLAMA_NO_CLOUD=1 turns off Ollama's cloud models; AuditScope refuses "
                 "cloud models and other addresses in any case."))


# ----------------------------------------------------------------- start
def _start_box(c, ctx: dict, eid: int) -> None:
    try:
        have = llm.LocalModel().models()
    except llm.LLMError as e:
        st.warning(L(f"{e}，智能体暂时不能运行。",
                     "No local model service is running, so the agents cannot start."),
                   icon=":material/power_off:")
        _setup()
        return
    local = [m for m in have if not m["cloud"]]
    if len(local) < len(have):
        st.caption(L(f"已隐藏 {len(have) - len(local)} 个云端模型（会把内容发送到外部服务器）。",
                     f"Cloud models hidden, as they send content away: {len(have) - len(local)}."))
    if not local:
        st.warning(L("本机没有安装模型。", "No model is installed on this computer."))
        _setup()
        return
    if ctx["readonly"]:
        st.info(L("只读副本中不能运行，请先签出。", "Check the engagement out to run agents."))
        return
    names = [m["name"] for m in local]
    size = {m["name"]: (m["size"] or 0) / 1e9 for m in local}
    with st.form("ag_start"):
        cc = st.columns([2, 3])
        model = cc[0].selectbox(L("本机模型", "Model on this computer"), names,
                                index=names.index(llm.DEFAULT_MODEL)
                                if llm.DEFAULT_MODEL in names else 0,
                                format_func=lambda n: f"{n}（{size[n]:.1f} GB）")
        only = cc[1].multiselect(L("参与的专业 agent", "Specialists"), list(agents.ROLES),
                                 default=list(agents.ROLES), format_func=_name)
        go = st.form_submit_button(L("开始运行", "Start"), type="primary",
                                   icon=":material/play_arrow:")
    st.caption(L("模型运行时约占用 6 GB 内存，结束后立即释放。内存不足时会明显变慢，请先关闭不用的程序；"
                 "也可以每次只选一两个 agent。运行期间可以离开本页面。",
                 "The model uses about 6 GB of memory while it runs and gives it back at the end. "
                 "Short of memory it slows down a lot: close programs you do not need, or pick one "
                 "or two agents at a time. You can leave this page while it runs."))
    if go:
        reg, user, key = ctx["reg"], ctx["username"], ctx["eng_key"]
        try:
            protect.check_key(c, bind=True)              # it signs every step: see _trace_tab
            c.commit()
            agents.start(ctx["db_path"], eid, ctx["me"], llm.LocalModel(model),
                         log=lambda ev, d, obj: reg.log(user, ev, d, eng_key=key, obj=obj),
                         only=tuple(only))
        except (ValueError, llm.LLMError) as e:
            st.error(str(e))
            return
        st.rerun()


@st.fragment(run_every="2s")
def _progress(path: str, eid: int, run_id: int) -> None:
    import db
    c = db.connect(path)
    try:
        r = agents.get_run(c, run_id)
        ss = agents.steps(c, run_id)[-6:]
        done = [k for (k,) in c.execute("SELECT DISTINCT agent FROM agent_findings WHERE "
                                        "run_id=?", (run_id,))]
    finally:
        c.close()
    if r["status"] != agents.RUNNING or not agents.active(path):
        st.rerun()
    with st.container(border=True):
        cc = st.columns([5, 1], vertical_alignment="center")
        cc[0].markdown(L(f"**正在运行：{r['phase']}** · 第 {r['steps']} 步 · {r['model']}",
                         f"**Running: {r['phase']}** · step {r['steps']} · {r['model']}"))
        if cc[1].button(L("停止", "Stop"), icon=":material/stop:", width="stretch"):
            agents.stop(path)
            st.rerun()
        for s in ss:
            st.caption(f"{s['at'][11:]} · {_name(s['agent'])} · {L(*STEP[s['kind']])} "
                       f"{s['name'] or ''}" + (f" · {s['seconds']:.0f} s" if s["seconds"] else ""))
        if done:
            st.caption(L("已有结论：", "Findings from: ") + "、".join(_name(k) for k in done))


# ----------------------------------------------------------------- findings
def _refused(e: ValueError) -> None:
    """In the corner, too: low in the window the box is cut off right below its button."""
    st.error(str(e))
    st.toast(str(e), icon=":material/error:")


def _decide(c, eid: int, f: dict, ctx: dict, held: bool) -> None:
    """held: the finding names an address, which would go into the working papers with it, or
    into a list that is sent to the client."""
    fid, once = f["finding_id"], Once("ag")
    cc = st.columns([1, 1, 3])
    with cc[0].popover(L("采纳", "Adopt"), icon=":material/check:", width="stretch"):
        to = st.radio(L("采纳方式", "How"), list(TARGETS), format_func=lambda k: L(*TARGETS[k]),
                      key=f"ag_to_{fid}")
        kw: dict = {"to": None if to == "note" else to}
        if kw["to"]:
            _, _, fs = intake.reference()
            kw["fs_line"] = st.selectbox(L("报表项目", "FS line"), [r["line"] for r in fs],
                                         index=None, key=f"ag_line_{fid}",
                                         placeholder=L("请选择", "Choose"))
        if to == "risk":
            opts = list(dict.fromkeys(risk.TRANSACTION_ASSERTIONS + risk.BALANCE_ASSERTIONS))
            kw["assertions"] = st.multiselect(
                L("相关认定", "Assertions"), opts, key=f"ag_as_{fid}",
                placeholder=L("请选择", "Choose"),
                format_func=lambda a: L(a, risk.ASSERTIONS_EN.get(a, a)))
        if to == "pbc":
            kw["item"] = st.text_input(L("资料名称", "Document"), key=f"ag_item_{fid}",
                                       placeholder=L("例如：代付协议", "e.g. payment agreement"))
        note = st.text_input(L("备注（可选）", "Note (optional)"), key=f"ag_note_{fid}")
        sure = not held or st.checkbox(L("我已核对这里的网址或邮箱，仍要采纳",
                                         "I have checked the address and adopt it all the same"),
                                       key=f"ag_sure_{fid}")
        if once(st.button(L("确认采纳", "Adopt"), key=f"{once.key}_ok_{fid}", type="primary",
                          disabled=not sure)):
            try:
                link = agents.adopt(c, eid, fid, ctx["me"], note, **kw)
            except ValueError as e:
                _refused(e)
            else:
                once.say("✅ 已采纳" + (f"：{link}" if link else ""),
                         "✅ Adopted" + (f": {link}" if link else ""), "toast")
                once.done()
    with cc[1].popover(L("驳回", "Reject"), icon=":material/close:", width="stretch"):
        why = st.text_input(L("驳回理由", "Reason"), key=f"ag_why_{fid}")
        if once(st.button(L("确认驳回", "Reject"), key=f"{once.key}_no_{fid}")):
            try:
                agents.reject(c, eid, fid, why, ctx["me"])
            except ValueError as e:
                _refused(e)
            else:
                once.say("✅ 已驳回", "✅ Rejected", "toast")
                once.done()


def _card(c, eid: int, f: dict, ctx: dict) -> None:
    color, sev_en = SEV[f["severity"]]
    # With a key: the browser knows a box without one by its place in the list. After a decision
    # the "Adopt" box stayed open there for the next finding, its button under the mouse.
    with st.container(border=True, key=f"ag_card_{f['finding_id']}"):
        st.markdown(f":{color}-badge[{L(f['severity'], sev_en)}] **{literal(f['title'])}**")
        st.caption(" · ".join(x for x in (
            f"#{f['finding_id']}", _name(f["agent"]), literal(f["entity"]),
            L(f["kind"], KIND_EN.get(f["kind"], f["kind"])), _st(f["status"]),
            L("补查时写出", "From the second look") if f["origin"] == agents.SECOND else None,
            f["linked_to"]) if x))
        st.write(literal(f["detail"]))
        if f["rating"]:
            was = f["rating"]
            st.markdown(L("**系统调低**：", "**Lowered by the system:** ")
                        + L(f"agent 原来写的是“{was['severity']} / {was['kind']}”。",
                            f"the agent wrote {SEV[was['severity']][1]} / "
                            f"{KIND_EN.get(was['kind'], was['kind'])}. ")
                        + literal(was["why"]))
        if f["next_step"]:
            st.markdown(L("**下一步**：", "**Next step:** ") + literal(f["next_step"]))
        found = addresses(f["title"], f["detail"], f["next_step"])
        if found:
            what = literal(L("、", ", ").join(found[:3]))
            st.warning(L(f"这条结论里有网址或邮箱：{what}。智能体不能上网，它只可能来自客户资料里的文字，"
                         "或者是编的。有人可能想借智能体骗你打开它，或把资料发过去：请先核对原始记录，"
                         "不要访问。",
                         f"This finding names a web or mail address: {what}. The agents cannot "
                         "reach the network, so it comes from a text in the client's data, or it "
                         "is made up. Somebody may want you to open it or to send documents "
                         "there: look at the original record first and do not visit it."),
                       icon=":material/link_off:")
        if f["problems"]:
            st.error(L("没有通过核验，不能采纳：", "Failed the check, cannot be adopted: ")
                     + literal("；".join(f["problems"])))
        elif f["verdict"]:
            st.markdown(L("**质量复核**：", "**Reviewer:** ") + L(*VERDICT[f["verdict"]])
                        + (f" - {literal(f['verdict_reason'])}" if f["verdict_reason"] else ""))
            if f["alternative"]:
                st.markdown(L("**可能的正常解释**：", "**Possible ordinary explanation:** ")
                            + literal(f["alternative"]))
        with st.expander(L(f"引用的证据（{len(f['evidence'])} 条）",
                           f"Evidence cited ({len(f['evidence'])})")):
            for e in f["evidence"]:
                st.markdown(f"`{e['ref']}` " + "；".join(f"{k}：{literal(v)}" for k, v in e.items()
                                                        if k != "ref"))
        if f["status"] in (agents.ADOPTED, agents.REJECTED):
            st.caption(f"{literal(f['decided_by'])} · {f['decided_at']}" + (
                f" · {literal(f['decision_reason'])}" if f["decision_reason"] else ""))
        elif f["status"] == agents.DRAFT and not ctx["readonly"]:
            if ctx["can_review"]:
                _decide(c, eid, f, ctx, bool(found))
            else:
                st.caption(L("由复核人或管理员决定是否采纳。",
                             "A Reviewer or Admin decides on it."))


def _left_box(run: dict) -> None:
    """Failed checks and flags that no finding mentions: listed by code, for a person."""
    cov = json.loads(run["coverage"] or "null")
    if not cov:                                        # stopped, or a run from V5.0
        return
    left = cov["left"]
    if not left:
        st.success(L(f"{cov['total']} 项需要判断的事项都已写进结论。",
                     f"All {cov['total']} pending matters are in a finding."),
                   icon=":material/checklist:")
        return
    with st.expander(L(f"没有提到的事项（{len(left)} / {cov['total']}）",
                       f"Not covered by any finding ({len(left)} of {cov['total']})"),
                     expanded=True, icon=":material/checklist:"):
        st.caption(L("系统逐项核对的结果：这些未通过的检查、高中风险提示，以及指向某张凭证、发票或"
                     "某笔收付款的警告，没有写进任何结论，或者只被引用、正文没有写明是哪一笔。"
                     "agent 给出的理由仅供参考，不能代替判断，请在对应模块中处理。",
                     "Compared by the system: no finding covers these failed checks, flags and "
                     "warnings about one voucher, invoice or payment, or one cites them without "
                     "saying which item it is. An agent's reason is not a "
                     "decision; deal with them in their own module."))
        st.dataframe(pd.DataFrame([{
            L("领域", "Area"): _name(x["agent"]), L("事项", "Matter"): x["事项"],
            L("金额", "Amount"): x["金额"], L("说明", "Detail"): x["说明"],
            L("情况", "State"): L("只引用，没写明", "Cited, not named") if x["只引用"]
            else L("没有提到", "Not mentioned"),
            L("agent 的理由", "Agent's reason"): x["理由"] or L("没有说明", "None given"),
            L("公司", "Company"): x["公司"], L("项目", "Item"): x["项目"],
            L("同类条数", "Records"): x["条数"]}
            for x in left]), hide_index=True, width="stretch",
            column_config={L("金额", "Amount"): st.column_config.NumberColumn(format="accounting")})


def _findings_tab(c, eid: int, run: dict, ctx: dict) -> None:
    fs = agents.findings(c, run["run_id"])
    if run["summary"]:
        with st.container(border=True):
            st.markdown(L("**汇总**（", "**Summary** (")
                        + L("调度 agent 编写，待确认", "by the coordinator, to be confirmed")
                        * (run["summary_by"] == "调度")
                        + L("系统生成", "by the system") * (run["summary_by"] != "调度")
                        + L("）", ")"))
            st.write(literal(run["summary"]))
    _left_box(run)
    if not fs:
        st.info(L("本次运行没有结论。", "This run has no findings."))
        return
    n = {s: sum(f["status"] == s for f in fs) for s in
         (agents.DRAFT, agents.ADOPTED, agents.REJECTED, agents.UNVERIFIED)}
    for col, (s, k) in zip(st.columns(4), n.items()):
        col.metric(_st(s), k)
    pick = st.segmented_control(L("显示", "Show"), list(n), default=[s for s in n if n[s]],
                                selection_mode="multi", format_func=_st,
                                key=f"ag_show_{run['run_id']}")
    order = {"高": 0, "中": 1, "低": 2}
    for f in sorted((f for f in fs if f["status"] in (pick or [])),
                    key=lambda f: (order[f["severity"]], f["finding_id"])):
        _card(c, eid, f, ctx)


# ----------------------------------------------------------------- the record
def _trace_tab(c, run: dict) -> None:
    ss = agents.steps(c, run["run_id"])
    if run["status"] != agents.RUNNING:
        if protect.other_key(c):
            st.warning(L("现在无法校验记录链：记录由该项目原来的密钥签名，放回后才能校验。",
                         "The record chain cannot be checked now: it is signed with this "
                         "engagement's original key, which has to be back first."))
        elif agents.verify_steps(c, run["run_id"]):
            st.success(L("记录链完整：运行记录没有被改动。", "Record chain intact: no step changed."))
        else:
            st.error(L("记录链校验未通过：运行记录被改动或删除。",
                       "Record chain broken: a step was changed or removed."))
    p = json.loads(run["plan"] or "{}")
    if p.get("tasks"):
        st.markdown(L("**工作安排**", "**Plan**"))
        st.dataframe(pd.DataFrame([{L("顺序", "Order"): i, "Agent": _name(t["agent"]),
                                    L("重点", "Focus"): t["focus"] or "-",
                                    L("安排者", "Set by"): t["by"]}
                                   for i, t in enumerate(p["tasks"], 1)]),
                     hide_index=True, width="stretch")
        for n in p.get("notes") or []:
            st.caption(literal(n))
    if not ss:
        return
    st.markdown(L("**每一步**", "**Every step**"))
    who = st.selectbox("Agent", ["", *dict.fromkeys(s["agent"] for s in ss)],
                       format_func=lambda k: L("全部", "All") if k == "" else _name(k),
                       key=f"ag_who_{run['run_id']}")
    show = [s for s in ss if who in ("", s["agent"])]
    ev = st.dataframe(pd.DataFrame([{
        "#": s["seq"], L("时间", "Time"): s["at"][11:], "Agent": _name(s["agent"]),
        L("动作", "Action"): L(*STEP[s["kind"]]), L("名称", "Name"): s["name"],
        L("参数", "Arguments"): s["input"] if s["kind"] in ("tool", "refused") else "",
        L("用时（秒）", "Seconds"): s["seconds"] or None} for s in show]),
        hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row",
        key=f"ag_steps_{run['run_id']}_{who}")
    rows = ev.selection.rows
    if rows and rows[0] < len(show):
        s = show[rows[0]]
        for label, text in ((L("输入", "Input"), s["input"]), (L("输出", "Output"), s["output"])):
            if text:
                st.markdown(f"**{label}**")
                st.code(text, language=None, wrap_lines=True)
    else:
        st.caption(L("选中一行查看完整的输入和输出。", "Select a row to read its input and output."))


# ----------------------------------------------------------------- page
def page_agents(ctx: dict) -> None:
    st.caption(L("一组在本机运行的 agent 查看系统已算出的结果并写出待确认的结论：调度 → 数据、风险、分录、"
                 "资金、合并 → 代码核验 → 防漏补查 → 质量复核 → 汇总。agent 不计算金额、不能修改数据，"
                 "结论由人决定。",
                 "Agents on this computer read what the engines have computed and draft findings: "
                 "coordinator, five specialists, a check in code, a second look at what was left "
                 "out, a reviewer, a summary. They calculate nothing and change nothing; a person "
                 "decides."))
    view = st.segmented_control(L("视图", "View"), ["run", "eval"], default="run", required=True,
                                key="ag_view", label_visibility="collapsed",
                                format_func=lambda k: L(*VIEWS[k]))
    if view == "eval":
        pages_evals.page_evals(ctx)
        return
    Once("ag").said()
    c = ctx["con"]()
    try:
        eid = intake.engagement_id(c)
        if eid is None or not intake.entities(c, eid):
            st.info(L("该项目还没有客户资料，请先完成“1 客户资料接收”。",
                      "No client data yet: start on '1 Client Data Intake'."))
            return
        if not ctx["readonly"]:
            agents.close_interrupted(c, eid, ctx["db_path"])
        job = agents.active(ctx["db_path"])
        if evals.active():
            st.info(L("正在评测，模型被占用；评测结束后才能运行。",
                      "A test is using the model; runs can start when it ends."),
                    icon=":material/hourglass:")
        elif job:
            _progress(ctx["db_path"], eid, job.run_id)
        else:
            if not planning.get_setting(c, eid, "analytics_findings"):
                st.caption(L("提示：尚未运行“4 初步分析程序”，风险 agent 看不到变动分析。",
                             "Note: '4 Preliminary Analytical Review' has not been run, so the "
                             "risk agent has no movements to read."))
            _start_box(c, ctx, eid)
        rs = [r for r in agents.runs(c, eid) if not (job and r["run_id"] == job.run_id)]
        if not rs:
            return
        st.divider()
        by_id = {r["run_id"]: r for r in rs}
        rid = st.selectbox(L("运行记录", "Runs"), list(by_id), key="ag_run", format_func=lambda i: (
            f"#{i} · {by_id[i]['started_at']} · {by_id[i]['model']} · {_st(by_id[i]['status'])}"
            f" · {by_id[i]['started_by']}"))
        run = by_id[rid]
        if run["error"]:
            st.warning(literal(run["error"]))
        t = st.tabs([L("结论", "Findings"), L("过程记录", "Record")], key="ag_tabs")
        with t[0]:
            _findings_tab(c, eid, run, ctx)
        with t[1]:
            _trace_tab(c, run)
    finally:
        c.close()
