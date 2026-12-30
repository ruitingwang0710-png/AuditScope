"""
pages_attacks.py - Module 15, 攻击自测: the system as a target (V6.1)
====================================================================
Starts attacks.py and shows how each attack ended, what was measured, how the same attack ended
with V6.0, and what the defence does not cover. Below it the controls beside the items of
GB/T 22239-2019 (等保 2.0) for a level 3 system, with what is missing: a self-assessment, not an
assessment by an authorised body.

The attacks have a process and a folder of their own and made-up data; nothing here reads or
changes the workspace. Those on the server ask the address on which this page was opened.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

import access
import attacks as A
from pages_cn import L, Once, pick_record, rerun_part
from screen import literal

STATE = {A.THROUGH: ("❌ 得手", "❌ Got through"), A.ERROR: ("⚠️ 自测出错", "⚠️ Test failed"),
         A.HELD: ("✅ 挡住", "✅ Kept out"), A.SEEN: ("🔎 能发现", "🔎 Pointed out"),
         A.SKIPPED: ("— 没有试", "— Not tried")}
SECONDS = 40                                             # until this computer has a run of its own

STANDARD = "https://std.samr.gov.cn/gb/search/gbDetailed?id=88F4E6DA63434198E05397BE0A0ADE2D"
OWASP = "https://genai.owasp.org/top-10-for-llm-applications-2026/"
CWE = {22: "Improper Limitation of a Pathname to a Restricted Directory",
       79: "Improper Neutralization of Input During Web Page Generation",
       89: "Improper Neutralization of Special Elements used in an SQL Command",
       116: "Improper Encoding or Escaping of Output",
       176: "Improper Handling of Unicode Encoding",
       201: "Insertion of Sensitive Information Into Sent Data",
       204: "Observable Response Discrepancy",
       208: "Observable Timing Discrepancy",
       307: "Improper Restriction of Excessive Authentication Attempts",
       312: "Cleartext Storage of Sensitive Information",
       346: "Origin Validation Error",
       350: "Reliance on Reverse DNS Resolution for a Security-Critical Action",
       354: "Improper Validation of Integrity Check Value",
       359: "Exposure of Private Personal Information to an Unauthorized Actor",
       407: "Inefficient Algorithmic Complexity",
       409: "Improper Handling of Highly Compressed Data (Data Amplification)",
       471: "Modification of Assumed-Immutable Data (MAID)",
       521: "Weak Password Requirements",
       532: "Insertion of Sensitive Information into Log File",
       611: "Improper Restriction of XML External Entity Reference",
       732: "Incorrect Permission Assignment for Critical Resource",
       770: "Allocation of Resources Without Limits or Throttling",
       776: "Improper Restriction of Recursive Entity References in DTDs",
       829: "Inclusion of Functionality from Untrusted Control Sphere",
       862: "Missing Authorization",
       1021: "Improper Restriction of Rendered UI Layers or Frames",
       1236: "Improper Neutralization of Formula Elements in a CSV File",
       1284: "Improper Validation of Specified Quantity in Input",
       1327: "Binding to an Unrestricted IP Address",
       1333: "Inefficient Regular Expression Complexity",
       1427: "Improper Neutralization of Input Used for LLM Prompting",
       1463: "Insufficient Session Timeout Value"}
LLM = {1: "Prompt Injection", 2: "Sensitive Information Disclosure", 3: "Excessive Agency",
       7: "Misinformation", 10: "Improper Output Handling"}

ITEMS = {   # GB/T 22239-2019, level 3: what the items ask for, in short
    "8.1.4.1 a": ("口令有复杂度要求", "passwords that are not simple"),
    "8.1.4.1 b": ("限制登录失败次数，超时自动退出", "a limit for failed sign-ins, and a sign-out"),
    "8.1.4.2 a": ("按账号分配权限", "rights by account"),
    "8.1.4.2 d": ("最小权限", "no more rights than needed"),
    "8.1.4.2 e": ("由授权的人规定谁能访问什么", "who may open what is set by those entitled"),
    "8.1.4.3 a": ("审计覆盖每个用户和重要操作", "an audit trail for every user"),
    "8.1.4.3 c": ("保护审计记录不被删改", "audit records that cannot be altered"),
    "8.1.4.4 b": ("关闭不需要的服务和端口", "no service or port that is not needed"),
    "8.1.4.4 c": ("限制从哪里可以接入", "limits on where a connection may come from"),
    "8.1.4.4 d": ("检查输入内容是否有效", "input that is checked"),
    "8.1.4.5": ("防范恶意代码", "protection from malicious code"),
    "8.1.4.7 b": ("保证存储数据的完整性", "integrity of what is stored"),
    "8.1.4.8 a": ("保证传输数据的保密性", "confidentiality in transfer"),
    "8.1.4.8 b": ("保证存储数据的保密性", "confidentiality in storage"),
    "8.1.4.11 b": ("禁止未经授权访问和使用个人信息", "no unauthorised use of personal information")}

CLASSIFIED = [   # 8.1.4.n: name, what the system has, what is missing
    (("身份鉴别", "Identity authentication"),
     ("每人一个账号，没有默认密码；拒收最先会被猜到的密码；连错后等待时间加倍；无操作时锁定页面。",
      "An account for each person and no default password; passwords that would be guessed first "
      "are refused; growing waits after wrong ones; the page locks itself."),
     ("只有密码一种鉴别方式，三级要求两种以上；不强制定期更换密码（美国 NIST SP 800-63B-4 不主张定期更换，"
      "两者要求不同）。",
      "The password is the only factor, level 3 asks for two. Passwords need not be changed "
      "regularly (NIST SP 800-63B-4 advises against that, so the two differ).")),
    (("访问控制", "Access control"),
     ("三种角色，项目只对成员开放，权限可以到期并定期复核；执行时再查一次角色。",
      "Three roles; an engagement opens for its members only; access can end by itself and is "
      "reviewed; the role is checked again where something is done."),
     ("管理员同时管账号、设置和日志，没有把系统管理、安全管理和审计管理分给不同的人；没有安全标记。",
      "One administrator looks after accounts, settings and the log: these are not separate "
      "people. There are no security labels.")),
    (("安全审计", "Security audit"),
     ("登录、查看、导出、改权限都记入日志，逐条签名、相连、编号，改动和缺少能指出位置；每台打开过工作区的电脑另存一份见过的日志，"
      "少了的自动补记。",
      "Sign-ins, views, exports and changes of rights are logged; the rows are signed, linked "
      "and numbered, so what was changed or is missing is found; each computer that opens the "
      "workspace keeps a copy of the log it has seen and adds again what is gone."),
     ("只在一台电脑上使用时，留底也在这台电脑上，没有单独的日志服务器；没有规定保存多久。",
      "Used on one computer only, the copy is on the same one: there is no log server. How long "
      "the log is kept is not laid down.")),
    (("入侵防范", "Intrusion prevention"),
     ("只在本机监听，核对主机名和来源；检查上传文件的大小、结构和内容；行为规则提示异常操作。",
      "It listens on this computer only and checks host and origin; the size, structure and "
      "contents of files are checked; rules prompt unusual behaviour."),
     ("没有自动检查第三方组件的漏洞，要人工更新；行为提示要有人打开页面才看得到，不会主动报警。",
      "Known weaknesses of third-party components are not looked for: they are updated by hand. "
      "Prompts are on a page and raise no alarm by themselves.")),
    (("恶意代码防范", "Malicious code"),
     ("不运行宏，不打开外部链接；客户的文件只当数据读取。",
      "No macros are run and no links followed: a client's file is read as data."),
     ("系统自己不查杀病毒，靠电脑上的防病毒软件。",
      "It does not look for viruses: that is left to the computer's own software.")),
    (("可信验证", "Trusted verification"), ("没有。", "None."),
     ("没有做：启动时不验证程序本身是否被改过。",
      "Not done: whether the program itself was altered is not checked at its start.")),
    (("数据完整性", "Data integrity"),
     ("账号、成员、设置、导出登记和日志被改动能发现；原始文件留有 SHA-256；加密的项目文件带保存人签名。",
      "Changes to accounts, members, settings, the export register and the log are found; "
      "original files have their SHA-256; encrypted engagement files are signed."),
     ("没有加密的项目文件里，金额、结论被人用别的工具改了，看不出来。",
      "In an engagement file that is not encrypted, an amount or a conclusion changed with "
      "another tool does not show.")),
    (("数据保密性", "Data confidentiality"),
     ("账号、证件号用代号代替，完整号码和原始文件用 AES-256-GCM 加密；团队文件夹里的项目文件可以整个加密。",
      "Account and ID numbers are replaced by tokens; full numbers and original files are "
      "encrypted with AES-256-GCM; engagement files in a team folder can be encrypted whole."),
     ("项目文件加密要管理员开启，单机工作区没有；没有使用国密算法。",
      "Encrypting engagement files has to be switched on and is for team folders only. No Chinese "
      "national algorithms (SM2, SM3, SM4) are used.")),
    (("数据备份恢复", "Backup and recovery"),
     ("保存时发现冲突会留下两份；忘记密码可以用恢复密钥打开。",
      "A conflict on saving keeps both versions; a recovery key opens files when a password is "
      "lost."),
     ("没有备份功能，也没有异地备份；放在 OneDrive 时只能靠它的版本记录。",
      "There is no backup, here or elsewhere; in OneDrive there is only its own version "
      "history.")),
    (("剩余信息保护", "Residual information"),
     ("删除和改写的内容随即清零；加密的项目关闭后删除本机副本。",
      "What is deleted or overwritten is zeroed; the local copy of an encrypted engagement is "
      "deleted when it is closed."),
     ("程序运行期间，密钥和打开的内容在内存里；操作系统的交换文件不受控制。",
      "While the program runs, keys and open contents are in memory, and the system's swap file "
      "is out of its reach.")),
    (("个人信息保护", "Personal information"),
     ("逐列识别敏感数据并分级；导出脱敏、有上限、登记用途；查看完整号码要写理由；外流后可以查出涉及多少人。",
      "Sensitive columns are found and graded; exports are masked, limited and registered; a "
      "full number needs a reason; after a leak the people concerned can be counted."),
     ("没有保存期限，到期不会自动删除。", "Nothing has a last day of storage and is deleted then."))]


# ----------------------------------------------------------------- the tab
def attack_tab(ctx: dict) -> None:
    st.caption(L(
        f"把系统当目标，按攻击者的做法逐条去试，共 {len(A.ATTACKS)} 种。打的是真实的程序，用的是临时工作区和编造的数据，"
        "不读取、也不改动这个工作区。结果只说明试过的这些做法能不能得手，不能证明没有别的漏洞。",
        f"The system as a target: {len(A.ATTACKS)} attacks, each tried on the real program in a "
        "temporary workspace with made-up data. This workspace is neither read nor changed. The "
        "results say whether these attacks get through, not that there is no other way in."))
    recs = A.load(A.store_path(ctx["local_home"]))
    with st.container():                                 # comes and goes, see Once
        if A.active():
            _progress()
        else:
            _start(ctx, recs)
    if recs:
        _results(recs[0], ctx["reg"].security_settings()["timezone"])
    _details(recs[0]["results"] if recs else [])
    _standard({r["id"]: r["state"] for r in recs[0]["results"]} if recs else {})


def _port() -> int | None:
    """Of the program as the browser has it open; none in a test without a browser."""
    port = (st.context.headers.get("Host") or "").rpartition(":")[2]
    return int(port) if port.isdigit() else None


def _start(ctx: dict, recs: list[dict]) -> None:
    once = Once("attacks")
    cc = st.columns([2, 5], vertical_alignment="center")
    press = cc[0].button(L("开始自测", "Start the test"), type="primary", key=once.key,
                         icon=":material/play_arrow:")
    about = max(recs[0]["seconds"], 5) if recs else SECONDS
    cc[1].caption(L(f"约 {about:.0f} 秒，期间可以离开本页面，其他人不受影响。",
                    f"About {about:.0f} seconds. You can leave the page meanwhile, and nobody "
                    f"else is held up."))
    if once(press):
        reg, me = ctx["reg"], ctx["username"]
        port, store, version = _port(), A.store_path(ctx["local_home"]), ctx["version"]
        try:
            A.start(port, me, store, version, log=lambda event, detail: reg.log(me, event, detail))
        except ValueError as e:
            once.say(str(e), str(e), "error")
        once.done()
    once.said()
    if failed := A.last_failure():
        st.error(L("自测没有完成：", "The test did not finish: ") + literal(failed))


@st.fragment(run_every="2s")
def _progress() -> None:
    run = A.active()
    if not run:
        st.rerun()
    done, all_, now = len(run.results), len(run.ids), run.now
    with st.container(border=True):
        cc = st.columns([5, 1], vertical_alignment="center")
        cc[0].progress(done / all_, text=L(
            f"正在试 {min(done + 1, all_)} / {all_}：", f"Trying {min(done + 1, all_)} of {all_}: ") + (
            L(*A.ATTACKS[now].name) if now else L("准备中", "getting ready")))
        if cc[1].button(L("停止", "Stop"), icon=":material/stop:", width="stretch",
                        disabled=run.stopping):
            run.stop()
            rerun_part()


def _state(r: dict) -> str:
    return L(*STATE[r["state"]])


def _results(rec: dict, tz: str) -> None:
    got = {r["id"]: r for r in rec["results"] if r["id"] in A.ATTACKS}
    n = A.count([*got.values()])
    m = st.columns(4)
    m[0].metric(L("得手", "Got through"), n[A.THROUGH],
                help=L("攻击达到了目的，或者达到了目的而没有任何提示",
                       "The attack worked, or worked and nothing was said"))
    m[1].metric(L("挡住", "Kept out"), n[A.HELD])
    m[2].metric(L("能发现", "Pointed out"), n[A.SEEN],
                help=L("无法事先挡住，但事后能查出来并有提示",
                       "Nobody can prevent it, but it is found and pointed out"))
    m[3].metric(L("没有结果", "No answer"), n[A.SKIPPED] + n[A.ERROR],
                help=L("这台电脑上没法试，或者自测本身出错",
                       "It cannot be tried on this computer, or the test itself failed"))
    before = sum(a.was is not None for a in A.ATTACKS.values())
    st.caption(L(f"{access.local(rec['at'], tz):%Y-%m-%d %H:%M}，版本 {rec['version']}，由 {rec['by']} 运"
                 f"行，用时 {rec['seconds']:.0f} 秒。同样的 {len(A.ATTACKS)} 种攻击，在 V6.0 上有 {before} 种得手。",
                 f"{access.local(rec['at'], tz):%Y-%m-%d %H:%M}, version {rec['version']}, run by "
                 f"{rec['by']} in {rec['seconds']:.0f} seconds. Of the same {len(A.ATTACKS)} "
                 f"attacks {before} got through with V6.0."))
    bad = [i for i, r in got.items() if r["state"] == A.THROUGH]
    if bad:
        st.error(L("这些攻击得手了，请先处理，再放入真实资料：",
                   "These got through. Deal with them before any real data comes in: ")
                 + L("、", "; ").join(f"{i} {L(*A.ATTACKS[i].name)}" for i in bad))
    if broken := [i for i, r in got.items() if r["state"] == A.ERROR]:
        st.warning(L("自测在这些攻击上出错，等于没有验证：",
                     "The test itself failed on these, so they prove nothing: ")
                   + L("、", "; ").join(f"{i} {L(*A.ATTACKS[i].name)}" for i in broken))
    if missing := len(A.ATTACKS) - len(got):
        st.warning(L(f"这是旧版本的结果，还有 {missing} 种攻击没有试过，请重新运行。",
                     f"These results are from an older version and lack {missing} attacks: run the "
                     f"test again."))
    st.dataframe(pd.DataFrame([{
        L("攻击者", "Attacker"): L(*A.BY[a.by]),
        L("攻击", "Attack"): f"{i} {L(*a.name)}",
        L("结果", "Result"): _state(got[i]),
        L("V6.0 时", "With V6.0"): L(*STATE[A.THROUGH if a.was else a.good]),
        L("这次看到的", "What was seen"): got[i][L("zh", "en")]}
        for i, a in A.ATTACKS.items() if i in got]), hide_index=True, width="stretch",
        column_config={L("这次看到的", "What was seen"): st.column_config.TextColumn(width="large")})


# ----------------------------------------------------------------- one attack
def _refs(a: A.Attack) -> str:
    out = []
    for r in a.refs:
        n = int(r[-2:]) if r.startswith("LLM") else int(r[4:])
        out.append(f"[OWASP LLM{n:02}:2026 {LLM[n]}]({OWASP})" if r.startswith("LLM") else
                   f"[CWE-{n} {CWE[n]}](https://cwe.mitre.org/data/definitions/{n}.html)")
    return L("；", "; ").join(out)


def _details(results: list[dict]) -> None:
    got = {r["id"]: r for r in results}
    i = pick_record(st, L("看一种攻击的做法和防护", "How an attack works and what stops it"), {
        i: f"{i} {L(*a.name)}" for i, a in A.ATTACKS.items()}, "attack")
    a, n = A.ATTACKS[i], A.ATTACKS[i].item.split()[0].rpartition(".")[2]
    with st.container(border=True):
        lines = [(L("怎么攻击", "The attack"), literal(L(*a.does))),
                 (L("靠什么挡", "What stops it") if a.good == A.HELD else
                  L("靠什么发现", "What finds it"), literal(L(*a.line)))]
        if i in got:
            lines.append((L("这次的结果", "This time"),
                          f"{_state(got[i])}{L('。', '. ')}{literal(got[i][L('zh', 'en')])}"))
        lines.append((L("V6.0 时", "With V6.0"), literal(L(*a.was)) if a.was else
                      L("同样挡住。", "Kept out as well.") if a.good == A.HELD else
                      L("同样能发现。", "Pointed out as well.")))
        if a.left:
            lines.append((L("还挡不住的", "What is left"), literal(L(*a.left))))
        about = L("；", "; ").join(x for x in (_refs(a), L("等保 2.0 三级 ", "GB/T 22239, level 3, ")
                                              + f"{a.item}{L('）', ')') if ' ' in a.item else ''} "
                                              + L(*CLASSIFIED[int(n) - 1][0])
                                              + L("：", ": ") + L(*ITEMS[a.item])) if x)
        lines.append((L("依据", "See"), about))
        st.markdown("\n".join(f"- **{k}**{L('：', ': ')}{v}" for k, v in lines))


# ----------------------------------------------------------------- the standard
def _standard(state: dict[str, str]) -> None:
    with st.expander(L("对照等保 2.0 三级“安全计算环境”（自查，不是测评）",
                       "Beside the national standard for a level 3 system (a self-assessment)"),
                     icon=":material/checklist:"):
        st.markdown(L(
            f"依据：[GB/T 22239-2019 《信息安全技术 网络安全等级保护基本要求》]({STANDARD})，推荐性国家标准，"
            "2019-12-01 起实施，现行有效。这里只对照第三级 8.1.4 “安全计算环境”的 11 个控制点；机房、网络边界、"
            "管理制度等不在范围内。条款内容按公开转载的摘录核对，正式使用时以标准全文为准。系统没有定级备案，也没有经过测评。",
            f"Source: [GB/T 22239-2019, the baseline for classified protection of cybersecurity]"
            f"({STANDARD}), a recommended national standard in force since 2019-12-01. Only the 11 "
            "control points of 8.1.4 'Secure computing environment' at level 3 are looked at; "
            "premises, networks and management are not. The items were read in a published "
            "excerpt: for formal use take the full text. The system has not been filed or "
            "assessed."))
        rows = []
        for n, (name, has, lacks) in enumerate(CLASSIFIED, 1):
            tried = sorted(i for i, a in A.ATTACKS.items() if a.item.split()[0] == f"8.1.4.{n}")
            mark = " ".join(i[3:] + {A.THROUGH: "❌", A.ERROR: "⚠️"}.get(state.get(i), "")
                            for i in tried)
            rows.append(f"| 8.1.4.{n} {L(*name)} | {L(*has)} | {L(*lacks)} | {mark or '—'} |")
        st.markdown(L("| 控制点 | 系统的做法 | 还缺什么 | 自测 AT- |\n",
                      "| Control point | What there is | What is missing | Tests AT- |\n")
                    + "|---|---|---|---|\n" + "\n".join(rows))
        st.caption(L(
            "自测覆盖不到的：第三方组件（Streamlit、openpyxl、Ollama 等）自己的漏洞；电脑本身已被木马或他人控制；"
            "没有请外部人员做过渗透测试，这些攻击是开发时想到和查到的。",
            "What the test does not reach: weaknesses inside third-party components (Streamlit, "
            "openpyxl, Ollama and others), and a computer that is itself under somebody's "
            "control. No outsider has tested the system: these are the attacks that came to mind "
            "and were read about while it was built."))
