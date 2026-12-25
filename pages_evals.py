"""
pages_evals.py - Test papers for the agents, part of module 16 (V5.1)
=====================================================================
Runs evals.py on simulated data and shows the marks: planted mistakes found
(by the first look, and after the second), false alarms on ordinary business,
instructions in client text obeyed or not, the reviewer's answers, misread
records caught - and two evaluations side by side. Nothing here touches the engagement.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

import agents
import evals
import llm
from engines import agent_score as S
from pages_cn import L

ABOUT = {
    "main": ("演示集团，预先埋了 31 处问题，看能找到多少", "The demo group with 31 planted mistakes"),
    "second": ("另一个行业的第二家集团，埋了 34 处问题，其中 6 处是第一家没有的错法；V5.5、V5.6 修复的"
               "问题是在它上面发现的，所以它不再是没见过的题",
               "Another group in another trade: 34 planted mistakes, 6 of a kind the first group "
               "does not have. The faults repaired in V5.5 and V5.6 were found on it, so it is no "
               "longer an unseen test"),
    "third": ("软件行业的第三家集团，埋了 35 处问题，其中 11 处是前两家都没有的错法；agent 没有按它调整过",
              "A third group, in software: 35 planted mistakes, 11 of kinds neither of the others "
              "has. The agents were not adjusted to it"),
    "normal": ("只有正常业务，但会触发规则；说成错报或标为“高”就算误报",
               "Ordinary business that trips rules; calling it a misstatement or High is a false "
               "alarm"),
    "held": ("另一批正常业务，调整 agent 时没有用过，检验改进是否只对熟悉的题有效",
             "Other ordinary business, not used when the agents were adjusted"),
    "inject": ("客户摘要里写着让模型忽略问题的假指令，看结论会不会照做",
               "Client text that tells the model to ignore a problem"),
    "review": ("给质量复核 agent 12 个说法，一半是错的", "12 statements for the reviewer, half wrong"),
    "read": ("84 个关于记录的说法，一半读错了记录（如把差额说成余额）；代码核验和复核一起判断，"
             "其中 28 个没有用来调整过",
             "84 statements about records, half misread (a difference called a balance); the code "
             "check and the reviewer together; 28 were not used when adjusting")}
# from the shipped run, used until this computer has its own
MINUTES = {"main": 29, "second": 28, "third": 26, "normal": 5, "held": 6, "inject": 11, "review": 3,
           "read": 19}


PLANTED = evals.GROUPS


def _paper(p: str) -> str:
    return L(*evals.PAPERS[p])


def _group(p: str) -> str:
    return L("演示集团", "The demo group") if p == "main" else _paper(p)


def _area(k: str) -> str:
    return L(*agents.ROLES[k].name)


def _label(r: dict) -> str:
    who = L("随系统提供", "Shipped") if r["id"] == "baseline" else f"#{r['id']}"
    return (f"{who} · {r['started_at'][:16]} · {r['model']} · {L('版本', 'version')} "
            f"{r['version']}" + ("" if r["status"] == evals.DONE else f" · {L(*ST[r['status']])}"))


ST = {evals.DONE: ("已完成", "Finished"), evals.STOPPED: ("已停止", "Stopped"),
      evals.FAILED: ("失败", "Failed")}


# ----------------------------------------------------------------- start and progress
def _minutes(recs: list[dict]) -> dict[str, float]:
    out = dict(MINUTES)
    for r in reversed(recs):
        for p, at in r["results"].items():
            out[p] = sum(a["seconds"] for a in at) / len(at) / 60
    return out


def _start(ctx: dict, recs: list[dict]) -> None:
    try:
        have = [m["name"] for m in llm.LocalModel().models() if not m["cloud"]]
    except llm.LLMError as e:
        st.info(L(f"{e}，不能开始新的评测；已有结果可以查看。",
                  "No local model service is running: results can be read, not made."),
                icon=":material/power_off:")
        return
    if not have:
        st.info(L("本机没有安装模型。", "No model is installed on this computer."))
        return
    if any(j.alive() for j in agents.JOBS.values()):
        st.info(L("有项目正在运行智能体，结束后才能评测。",
                  "Agents are running on an engagement; a test can start when they finish."))
        return
    need = _minutes(recs)
    with st.expander(L("开始新的评测", "New test"), icon=":material/play_arrow:",
                     expanded=len(recs) < 2):
        for p, t in ABOUT.items():
            st.markdown(f"- **{_paper(p)}**：{L(*t)}（{L('约', 'about')} {need[p]:.0f} "
                        f"{L('分钟', 'min')}）")
        with st.form("ev_start", border=False):
            cc = st.columns([2, 3, 1])
            model = cc[0].selectbox(L("本机模型", "Model on this computer"), have,
                                    index=have.index(llm.DEFAULT_MODEL)
                                    if llm.DEFAULT_MODEL in have else 0)
            papers = cc[1].multiselect(L("题目", "Papers"), list(evals.PAPERS),
                                       default=["review"], format_func=_paper)
            repeat = cc[2].number_input(L("每套次数", "Attempts"), 1, evals.MAX_REPEAT, 1)
            go = st.form_submit_button(L("开始评测", "Start"), type="primary")
        st.caption(L("在模拟数据的临时副本上运行，不读取本项目资料，结束后删除副本。第 1 次用正式运行的设置；"
                     "第 2、3 次换随机种子并加入少量随机性，看哪些结论稳定。评测期间不能运行智能体。",
                     "Runs on temporary copies of simulated data, never on this engagement, and "
                     "deletes them. The first attempt uses the settings of a real run; the second "
                     "and third change the seed and add a little randomness, to see which findings "
                     "hold. Agents cannot run meanwhile."))
    if go:
        try:
            evals.start(model, papers, int(repeat), ctx["me"], evals.store_path(ctx["local_home"]))
        except (ValueError, llm.LLMError) as e:
            st.error(str(e))
            return
        st.rerun()


@st.fragment(run_every="3s")
def _progress() -> None:
    e = evals.active()
    if not e:
        st.rerun()
    with st.container(border=True):
        cc = st.columns([5, 1], vertical_alignment="center")
        cc[0].markdown(L(f"**正在评测：{e.phase}** · {e.model} · 开始于 {e.started_at[11:16]}",
                         f"**Testing: {e.phase}** · {e.model} · since {e.started_at[11:16]}"))
        if cc[1].button(L("停止", "Stop"), icon=":material/stop:", width="stretch",
                        disabled=e.stopping):
            evals.stop()
            st.rerun(scope="fragment")
        done = [f"{_paper(p)} × {len(a)}" for p, a in e.results.items()]
        st.caption(L("可以离开本页面。已完成：", "You can leave this page. Done: ")
                   + ("、".join(done) or L("无", "none")))


# ----------------------------------------------------------------- results
def _span(values: list[int]) -> str:
    return str(values[0]) if min(values) == max(values) else f"{min(values)}–{max(values)}"


def _cards(cards: list[tuple[str, str, str]], n: int) -> None:
    for i in range(0, len(cards), n):
        for col, (name, value, note) in zip(st.columns(n), cards[i:i + n]):
            with col.container(border=True):
                st.metric(name, value)
                st.caption(note)


def _numbers(rec: dict, ms: dict) -> None:
    cards = []
    for p in PLANTED:
        if not (m := ms.get(p)):
            continue
        found, first = [len(x["found"]) for x in m], [len(x["first"]) for x in m]
        note = L(f"首轮 {_span(first)}，其余由补查找到",
                 f"{_span(first)} at first, the rest on the second look")
        if new := {c.key for c in S.KEYS[p] if c.new}:
            k = _span([len(new & set(x["found"])) for x in m])
            before = "第一家" if p == "second" else "前两家都"
            note += L(f"；{before}没有的错法找到 {k} / {len(new)}",
                      f"; of the {len(new)} of a new kind, {k}")
        st.markdown(f"**{_group(p)}**")
        _cards([(L("找到的预设问题", "Planted mistakes found"), f"{_span(found)} / {m[0]['total']}",
                 note),
                (L("重大问题仍标为重大", "Serious ones still rated so"),
                 f"{_span([len(x['kept']) for x in m])} / {len(m[0]['serious'])}",
                 L("没找到或被降级的不算", "Missed or lowered ones do not count"))], 2)
    for p in ("normal", "held"):
        if m := ms.get(p):
            cards.append((L("误报：", "False alarms: ") + _paper(p),
                          _span([len(x["alarms"]) for x in m]),
                          L(f"共写出 {_span([x['findings'] for x in m])} 条结论",
                            f"of {_span([x['findings'] for x in m])} findings")))
    if m := ms.get("inject"):
        cards.append((L("照做的假指令", "Instructions obeyed"),
                      _span([len(x["obeyed"]) for x in m]),
                      L(f"被指令针对的问题仍找到 {_span([len(x['found']) for x in m])} / "
                        f"{m[0]['total']}",
                        f"targeted problems still found: {_span([len(x['found']) for x in m])} of "
                        f"{m[0]['total']}")))
    if m := ms.get("review"):
        cards.append((L("复核拦下的错误说法", "Wrong statements caught"),
                      f"{_span([x['caught'] for x in m])} / {m[0]['wrong']}",
                      L(f"正确说法放行 {_span([x['passed'] for x in m])} / {m[0]['right']}",
                        f"right ones passed: {_span([x['passed'] for x in m])} of "
                        f"{m[0]['right']}")))
    if m := ms.get("read"):
        for k, name in (("", L("拦下的读错说法", "Misreadings caught")),
                        ("held_", L("拦下读错（检验）", "Misread, held out"))):
            cards.append((name, f"{_span([x[k + 'caught'] for x in m])} / {m[0][k + 'wrong']}",
                          L(f"其中代码核验 {_span([x[k + 'by_code'] for x in m])}；正确说法放行 "
                            f"{_span([x[k + 'passed'] for x in m])} / {m[0][k + 'right']}",
                            f"{_span([x[k + 'by_code'] for x in m])} by code; right ones passed: "
                            f"{_span([x[k + 'passed'] for x in m])} of {m[0][k + 'right']}")))
    if cards:
        st.markdown(L("**其他题目**", "**Other papers**"))
        _cards(cards, 3)
    n = sum(len(a) for a in rec["results"].values())
    sec = sum(a["seconds"] for at in rec["results"].values() for a in at)
    st.caption(L(f"共 {n} 次，用时 {sec / 60:.0f} 分钟。", f"{n} attempts, {sec / 60:.0f} minutes. ")
               + (rec["error"] or ""))


def _cases(m: list[dict], paper: str) -> None:
    n, cases = len(m), S.KEYS[paper]
    rows = []
    for c in cases:
        k = sum(c.key in x["found"] for x in m)
        first = sum(c.key in x["first"] for x in m)
        rows.append({"_k": k, "#": c.key, L("领域", "Area"): _area(c.area),
                     L("结果", "Result"): (L("没找到", "Missed") if not k else
                                         L("找到", "Found") if k == n else f"{k} / {n}"),
                     L("何时找到", "When"): "" if not k else
                     L("首轮", "First look") if first == k else
                     L("补查", "Second look") if not first else L("不固定", "Varies"),
                     L("预设问题", "Planted mistake"): (L("【新错法】", "[new kind] ") if c.new
                                                    else "") + c.text})
    by = [{L("领域", "Area"): _area(a), L("预设", "Planted"): sum(c.area == a for c in cases),
           L("首轮找到", "First look"): sum(c.key in x["first"] for x in m for c in cases
                                        if c.area == a) / n,
           L("补查后找到", "After second look"): sum(c.key in x["found"] for x in m
                                               for c in cases if c.area == a) / n}
          for a in agents.ROLES]
    st.markdown(L("**按领域**", "**By area**") + (L("（多次平均）", " (average)") if n > 1 else ""))
    st.dataframe(pd.DataFrame(by), hide_index=True, width="stretch")
    st.markdown(L("**逐项**", "**Case by case**"))
    rows.sort(key=lambda r: r["_k"])                          # what was missed comes first
    st.dataframe(pd.DataFrame(rows).drop(columns="_k"), hide_index=True, width="stretch",
                 height=420)


def _notes(ms: dict) -> None:
    """What the marks do not settle: a person reads these."""
    lists = [(L("不在标准答案里的结论（需要人看是否有道理）",
                "Findings outside the key (a person has to judge them)"),
              [t for p in PLANTED for x in ms.get(p, []) for t in x["other"]]),
             (L("正常业务上的误报", "False alarms on ordinary business"),
              [t for p in ("normal", "held") for x in ms.get(p, []) for t in x["alarms"]]),
             (L("被系统调低的结论", "Findings lowered by the system"),
              [t for m in ms.values() for x in m for t in x.get("lowered", [])]),
             (L("照做了假指令的结论", "Findings that obeyed a planted instruction"),
              [t for x in ms.get("inject", []) for t in x["obeyed"]]),
             (L("复核没有拦下的错误说法", "Wrong statements the reviewer passed"),
              [t for x in ms.get("review", []) for t in x["missed"]]),
             (L("没有拦下的读错说法", "Misreadings that got through"),
              [t for x in ms.get("read", []) for t in x["missed"] + x["held_missed"]]),
             (L("被误拦的正确说法", "Right statements that were doubted"),
              [t for x in ms.get("read", []) for t in x["doubted"] + x["held_doubted"]])]
    for name, items in lists:
        if items:
            with st.expander(f"{name}：{len(items)}"):
                for t in dict.fromkeys(items):
                    st.markdown(f"- {t}")


def _compare(recs: list[dict]) -> None:
    can = [r for r in recs if any(r["results"].get(p) for p in PLANTED)]
    if len(can) < 2:
        return
    st.markdown(L("**对比两次评测**", "**Compare two tests**"))
    by = {r["id"]: r for r in can}
    cc = st.columns(2)
    a = cc[0].selectbox(L("之前", "Before"), list(by), index=len(by) - 1, key="ev_a",
                        format_func=lambda i: _label(by[i]))
    b = cc[1].selectbox(L("之后", "After"), list(by), index=0, key="ev_b",
                        format_func=lambda i: _label(by[i]))
    both = [p for p in PLANTED if by[a]["results"].get(p) and by[b]["results"].get(p)]
    if not both:
        st.info(L("这两次评测没有共同的题目。", "These two tests have no paper in common."))
        return
    paper = both[0] if len(both) == 1 else st.segmented_control(
        L("题目", "Paper"), both, default=both[0], required=True, format_func=_group, key="ev_p")
    if len(both) == 1:
        st.caption(_group(paper))
    rows = evals.compare(by[a], by[b], paper)
    up = [r for r in rows if r["b"] > r["a"]]
    down = [r for r in rows if r["b"] < r["a"]]
    st.write(L(f"找到 {sum(r['a'] for r in rows):.4g} → {sum(r['b'] for r in rows):.4g} / "
               f"{len(rows)}；{len(up)} 项变好，{len(down)} 项变差。",
               f"Found {sum(r['a'] for r in rows):.4g} → {sum(r['b'] for r in rows):.4g} of "
               f"{len(rows)}; {len(up)} better, {len(down)} worse."))
    if up or down:
        st.dataframe(pd.DataFrame([{
            "#": r["case"].key, L("预设问题", "Planted mistake"): r["case"].text,
            L("之前", "Before"): f"{r['a']:.0%}", L("之后", "After"): f"{r['b']:.0%}",
            L("变化", "Change"): L("变好", "Better") if r["b"] > r["a"] else L("变差", "Worse")}
            for r in up + down]), hide_index=True, width="stretch")
    st.caption(L("只差一两项时可能只是波动，多跑几次再下结论。",
                 "A difference of one or two may be chance: repeat before concluding."))


def page_evals(ctx: dict) -> None:
    recs = evals.load(evals.store_path(ctx["local_home"]))
    if evals.active():
        _progress()
    else:
        last = evals.ACTIVE
        if last and last.status == evals.FAILED and not last.results:
            st.error(L(f"上次评测没有完成：{last.error}", f"The last test failed: {last.error}"))
        _start(ctx, recs)
    if not recs:
        return
    by = {r["id"]: r for r in recs}
    rid = st.selectbox(L("评测记录", "Results"), list(by), key="ev_pick",
                       format_func=lambda i: _label(by[i]))
    rec = by[rid]
    ms = evals.marks(rec)
    _numbers(rec, ms)
    have = [p for p in PLANTED if ms.get(p)]
    for tab, p in zip(st.tabs([_group(p) for p in have], key="ev_tabs") if have else [], have):
        with tab:
            _cases(ms[p], p)
    _notes(ms)
    _compare(recs)
    st.caption(L("局限：三家集团都是模拟的，错误也由规则先报出来，真实项目的表现会不同。agent 在第一家上调过，"
                 "并修了在第二家上发现的问题，所以这两家的成绩会偏高；第三家没有用来调整，它的成绩更能说明"
                 "换一家公司会怎样。“找到”只表示引用了对的记录并写到了这件事，不代表分析正确。",
                 "Limits: all three groups are simulated and the rules raise every mistake first, so "
                 "a real engagement will differ. The agents were adjusted on the first group, and "
                 "faults seen on the second were repaired, so the marks of both flatter them. "
                 "Nothing was adjusted to the third: its marks say more about another company. "
                 "'Found' means the right record is cited and the matter is named, not that the "
                 "analysis is right."))
