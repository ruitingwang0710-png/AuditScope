"""
pages_publicdata.py - Module 15, 行为风险提示 › 公开数据检验 (V6.2)
====================================================================
How the rules and the model of this program do on a data set that others made and gave the answers
to (publicdata.py), before and after V6.2. Shown are the figures that come with the program
(data/public_check.json): counts only, the data set itself is not part of it.

The half of the people that was kept closed until the rules were finished comes first: it is the
one that says something. Then what these figures do not say.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

import publicdata as P
from engines import behaviour as B
from engines import detection as D
from pages_cn import L

OLD, NEW = P.VERSIONS
SOURCE = "https://www.sei.cmu.edu/library/insider-threat-test-dataset/"
KINDS = {"1": ("一：夜间带走资料", "1: takes data at night"),
         "2": ("二：离职前大量拷走资料", "2: copies much before leaving"),
         "3": ("三：植入键盘记录程序", "3: plants a keylogger")}


def _pct(x: float | None, digits: int = 1) -> str:
    return "—" if x is None else f"{x:.{digits}%}"


def _of(found: int, cases: int) -> str:
    """With Wilson's interval: how sure so few cases make it."""
    lo, hi = D.interval(found, cases) or (0, 1)
    return f"{found} / {cases}" + L(f"（{lo:.0%}–{hi:.0%}）", f" ({lo:.0%}–{hi:.0%})")


def _days(n: float | None) -> str:
    return "—" if n is None else L("当天", "same day") if n < 1 else L(f"{n:g} 天", f"{n:g} day(s)")


def check_tab() -> None:
    r = P.load()
    if not r:
        st.info(L("没有检验结果（data/public_check.json）。", "No figures (data/public_check.json)."))
        return
    held, opened = r["halves"][D.HELD], r["halves"][D.OPEN]
    st.caption(L(
        "演示日志是写规则的人自己编的，在它上面全部命中说明不了多少。这里用别人制作、自带答案的公开数据检验同一套规则和模型："
        f"{r['people']:,} 名虚构员工、{r['days']} 天、{r['events']:,} 条登录和移动存储记录，其中 {r['insiders']} "
        "人以三种方式作案。先把人按姓名的哈希值分成两半：改规则时只看打开的一半；另一半一直封存，"
        "规则定稿后才打开一次，新旧规则一起检验。",
        "The demo log was made up by whoever wrote the rules, so finding everything in it says "
        "little. Here the same rules and model run on public data that others made, with their "
        f"answers: {r['people']:,} fictional employees over {r['days']} days, {r['events']:,} "
        f"sign-ins and uses of removable drives, {r['insiders']} people doing harm in one of "
        "three ways. A hash of the names dealt the people into two halves: the rules were changed "
        "looking at the open one only, and the other was opened once, when they were finished, "
        "for the old and the new rules together."))
    if r["code"] != D.code():
        st.warning(L("规则或模型在这次检验之后改动过，下面的数字说的是改动之前的版本。",
                     "The rules or the model were changed after this check: the figures below are "
                     "about them as they were."))
    st.markdown(L("**封存的一半：规则定稿后的结果**", "**The half kept closed until the rules were "
                                             "finished**"))
    a, b = held["rules"][OLD], held["rules"][NEW]
    m = st.columns(4)
    for col, label, show in (
            (m[0], L("找到的作案者", "Insiders found"), lambda x: f"{x['found']} / {x['cases']}"),
            (m[1], L("每千人每周提示", "Prompts a week per 1,000 people"),
             lambda x: f"{x['per_week']:.1f}"),
            (m[2], L("提示正确率", "Prompts that are right"), lambda x: _pct(x["precision"])),
            (m[3], L("作案到提示（中位数）", "Harm to prompt (median)"), lambda x: _days(x["delay"]))):
        col.metric(label, show(b), f"V{OLD}{L('：', ': ')}{show(a)}", delta_color="off",
                   delta_arrow="off")
    _halves(opened, held, r["around"])
    _by_rule(held)
    _model(held)
    _changes()
    _limits(r, held)
    _again(r)


def _halves(opened: dict, held: dict, around: int) -> None:
    cols = {(L("打开的一半", "Open half") if h is opened else L("封存的一半", "Closed half")) + f" V{v}":
            h["rules"][v] for h in (opened, held) for v in (OLD, NEW)}
    items = [(L("找到（95% 区间）", "Found (95% interval)"), lambda x: _of(x["found"], x["cases"]))]
    items += [(L(*KINDS[k]), lambda x, k=k: "{found} / {cases}".format(**x["scenarios"][k]))
              for k in KINDS]
    items += [
        (L("提示数", "Prompts"), lambda x: f"{x['prompts']:,}"),
        (L("每千人每周提示", "Prompts a week per 1,000 people"), lambda x: f"{x['per_week']:.1f}"),
        (L("正确的提示", "Prompts that are right"),
         lambda x: f"{x['right']}" + L("（", " (") + _pct(x["precision"]) + L("）", ")")),
        (L("错误，但在作案前后（见下）", "Wrong, but around the harm"),
         lambda x: f"{x['around']}")]
    st.dataframe(pd.DataFrame([{"": name, **{c: show(x) for c, x in cols.items()}}
                               for name, show in items]), hide_index=True, width="stretch",
                 height="content", column_config={"": st.column_config.TextColumn(width="medium")})
    st.caption(L(
        "三种作案方式：一，以前不用移动存储、不在夜间工作的人，开始夜里登录并用移动存储带走资料；二，求职的人离职前用移动存储拷走"
        "资料，远多于平时；三，不满的系统管理员用移动存储把键盘记录程序装到上级的电脑上。提示所依据的记录中至少有一条在答案里，才算"
        f"正确；关于作案者本人、但不在答案里的提示仍算错误，其中作案前 {around} 天以后的单独列出。",
        "Three ways of doing harm: 1, somebody who never used a drive or worked at night begins to "
        "sign in at night and takes data away on one; 2, somebody looking for another job copies "
        "far more to drives than usual before leaving; 3, a disgruntled administrator uses one to "
        "put a keylogger on a superior's computer. A prompt is right when at least one record it "
        "rests on is in the answers. Other prompts about the same person count as wrong; those "
        f"from {around} days before the harm on are shown by themselves."))


def _by_rule(held: dict) -> None:
    st.markdown(L(f"**每条规则（封存的一半，V{NEW}）**", f"**Rule by rule (closed half, V{NEW})**"))
    st.dataframe(pd.DataFrame([{
        L("规则", "Rule"): f"{k} {L(*B.RULES[k][:2])}", L("提示数", "Prompts"): x["prompts"],
        L("正确", "Right"): x["right"], L("正确率", "Share"): _pct(x["right"] / x["prompts"]),
        L("找到的作案者", "Insiders found"): x["found"]}
        for k, x in held["rules"][NEW]["rules"].items()]), hide_index=True, width="stretch")


def _model(held: dict) -> None:
    st.markdown(L("**模型：每周看同样多的用户日，能找到几人（封存的一半）**",
                  "**The model: how many are found for the same number of days looked at (closed "
                  "half)**"))
    old, new = held["model"][OLD], held["model"][NEW]
    st.dataframe(pd.DataFrame([{
        L("每千人每周看几个用户日", "User-days looked at a week, per 1,000 people"): int(n),
        L(f"V{OLD}（Isolation Forest）", f"V{OLD} (Isolation Forest)"): f"{old[n]['found']} / "
                                                                    f"{held['insiders']}",
        L(f"V{NEW}（与本人以往相比有多少见）", f"V{NEW} (how rare for this person)"):
            f"{new[n]['found']} / {held['insiders']}",
        L("其中规则没有找到的", "of these missed by the rules"): new[n]["beyond"]}
        for n in new]), hide_index=True, width="stretch")


def _changes() -> None:
    with st.expander(L("根据打开的一半改了什么", "What was changed, going by the open half")):
        st.markdown(L(
            "- **DS-02 夜间导出**：旧规则的夜间提示九成来自 500 人中的 5 人，多半是本来就常在夜间工作的人。现在同类的夜晚满 "
            "5 个之后，与平时相当的不再提示；量明显更大的仍然提示。被确认为问题的夜晚不算习惯。\n"
            "- **DS-03 导出量**：日志没有给出行数时，旧规则一律“未判断”；现在按每天的次数与本人平时比较。\n"
            "- **DS-10 首次导出**（新增）：长期有操作却从没有导出过的人，第一次导出时提示。\n"
            "- **模型**：旧模型把每天与本人的中位数相比，再由 Isolation Forest 排序；现在直接计算“这样的量在本人以往的日子里"
            "有多少见”，各项相加。同样的工作量找到的人更多，得分的理由就是排序的依据。",
            "- **DS-02, exports at night**: five of 500 people had nine in ten of the old night "
            "prompts, most of them people who often work at night. Once a person has five such "
            "nights, one like the others is not prompted; one with much more is. Nights confirmed "
            "as a problem are no habit.\n"
            "- **DS-03, export volume**: where a log gives no row counts, the old rule judged "
            "nothing. Now the number of exports a day is compared with the person's own.\n"
            "- **DS-10, first export** (new): somebody long active without any export makes the "
            "first one.\n"
            "- **The model**: the old one compared a day with the person's median and let an "
            "Isolation Forest rank the days. Now it adds up how rare each count is among the "
            "person's earlier days. It finds more for the same work, and its reasons are its "
            "score."))


def _limits(r: dict, held: dict) -> None:
    x = held["rules"][NEW]
    wrong, missed = x["prompts"] - x["right"], x["cases"] - x["found"]
    rare = x["right"] / 10 / (x["right"] / 10 + wrong)
    share = r["insiders"] / r["people"]
    lost, lost_en = (
        (f"有 {held['lost']} 人旧规则能提示、新规则漏掉：本来就常在夜间导出，作案的夜晚与平时相当。",
         f"{held['lost']} person(s) prompted by the old rules are missed by the new ones: they "
         f"often export at night, and the nights of the harm were like the others. ")
        if held["lost"] else ("", ""))
    st.markdown(L("**这些数字不能说明什么**", "**What these figures do not say**") + "\n" + L(
        f"- **它也是模拟数据**，不是真实公司的日志，而且作案者占 {share:.0%}，远高于现实。作案者越少，提示的正确率越低：如果只有这里的"
        f"十分之一、其余不变，正确率约为 {rare:.0%}。\n"
        f"- **漏掉了 {missed} 人**，其中 {x['near']} 人在作案前后 {r['around']} 天内有过别的提示。平时就天天使用移动存储的人，当天的"
        f"次数与平时相差不大，只看次数看不出来。{lost}\n"
        "- **只检验了三条规则和模型**。其余规则需要的记录（行数、单次上限、角色变更、停用账号、查看完整号码等）这份数据里没有。\n"
        "- **答案只标出部分行为**：例如第一类只标出带走资料的几次连接，前几晚的提示都按错误计。\n"
        "- **两半来自同一份数据**：封存的一半说明改动不是只对看过的人有效，不说明换一家公司也有这样的结果。",
        f"- **It is simulated, too**, not a real company's log, and {share:.0%} of its people do "
        f"harm, far more than in life. The rarer they are, the fewer prompts are right: with a "
        f"tenth of them and all else the same, about {rare:.0%}.\n"
        f"- **{missed} people were missed**; {x['near']} of them had some other prompt within "
        f"{r['around']} days of the harm. Of somebody who uses a drive every day, one more use "
        f"is nothing unusual, and a count cannot tell. {lost_en}\n"
        "- **Only three rules and the model were tested.** The data has none of what the others "
        "need: row counts and limits, role changes, deactivated accounts, full numbers revealed.\n"
        "- **The answers mark only part of what was done**: of the first kind only the few "
        "connections that took data away, so the prompts for the nights before count as wrong.\n"
        "- **Both halves come from one data set.** The closed one shows that the changes do not "
        "only fit the people looked at, not that another company would see the same."))


def _again(r: dict) -> None:
    with st.expander(L("数据来源与重复检验的方法", "Where the data is from, and how to repeat this")):
        st.markdown(L(
            f"数据集：[Insider Threat Test Dataset]({SOURCE})，第 4.2 版，Brian Lindauer，Carnegie "
            "Mellon University（CERT 部门与 ExactData, LLC 制作），DOI 10.1184/R1/12841247，CC BY 4.0。"
            "本程序只保存汇总的数字，不含其中的任何记录、姓名或编号。\n\n"
            "从该页面进入下载页，下载 r4.2.tar.bz2（4.8 GB）和 answers.tar.bz2，把 logon.csv、device.csv "
            "和 answers 文件夹解压到同一个文件夹，然后在程序所在的文件夹运行：",
            f"Data set: [Insider Threat Test Dataset]({SOURCE}), release 4.2, Brian Lindauer, "
            "Carnegie Mellon University (made by the CERT Division with ExactData, LLC), DOI "
            "10.1184/R1/12841247, CC BY 4.0. This program keeps counts only, no record, name or id "
            "of it.\n\nThat page leads to the download: r4.2.tar.bz2 (4.8 GB) and answers.tar.bz2. "
            "Unpack logon.csv, device.csv and the answers folder into one folder, and run in the "
            "program's own folder:"))
        st.code("python publicdata.py <folder>", language="bash")
        st.caption(L(f"结果由 {r['made']} 的检验得出；规则文件的标记为 {r['code']}。",
                     f"Figures from the check of {r['made']}; mark of the rules' files: "
                     f"{r['code']}."))
