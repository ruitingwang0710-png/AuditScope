"""
pages_security.py - Module 15 数据安全 Data Security (V4.5)
===========================================================
Nine tabs for reviewers and administrators (by their account; without an open
engagement only what belongs to the workspace):

  概览        what is protected, the key, the log chain, prompts open
  敏感数据清单  columns holding personal or sensitive data, their level and
              legal basis, protection, and the decision to keep or fix
  加密与密钥    the key, unprotected values, revealing a full number
  权限复核      who may open which engagement, looked at again (V5.7,
              pages_access.py)
  导出与溯源    the register of exports, and which one a found file comes from
              (V5.9, pages_exports.py)
  泄露处置      what is done about a file that got out: who has to be told, by when,
              and by which article (V6.0, pages_incidents.py)
  操作日志      the access log, its chain check, export
  行为风险提示   DS-01..DS-10 on this workspace's log, the demo log or another
              system's log file. From V4.6 run as an operation: cases with
              owner, deadline, outcome and remediation; how each rule does;
              trying parameters before saving them; user-days a model finds;
              the report for a period; how all of it does on public data with known
              answers (V6.2, pages_publicdata.py)
  攻击自测      the attacks of attacks.py on this program, and the national standard for
              classified protection beside it (V6.1, pages_attacks.py)

Also reveal_widget(), used by the bank-statement tab of module 9.
"""
from __future__ import annotations

import datetime as dt
import io
import os

import pandas as pd
import streamlit as st

import access
import demo_security
import logcopy
import pages_access
import pages_attacks
import pages_exports
import pages_incidents
import pages_publicdata
import pages_sealing
import protect
import registry
import sealing
import security
import security_cases as SC
import workspace
from engines import behaviour as B
from engines import risk_ops as R
from engines import tokens as T
from engines import user_days as U
from engines.safe_export import csv_bytes, text_only
from pages_cn import L, Once, distinct, status_label
from screen import literal
from pages_p1 import SEV, SEV_ICON

STATUS_REVIEW = {"Open": ("待处理", "Open"), "Under review": ("复核中", "Under review"),
                 "Cleared": ("已排除", "Cleared"), "Escalated": ("整改中", "Remediation"),
                 "Closed": ("已关闭", "Closed")}
PROTECTION = {"tokenised": ("已令牌化", "Tokenised"), "encrypted": ("已加密", "Encrypted"),
              "hashed": ("加盐哈希", "Salted hash"), "plaintext": ("明文", "Plaintext"),
              "partly tokenised": ("部分令牌化", "Partly tokenised"),
              "partly encrypted": ("部分加密", "Partly encrypted")}
SOURCES = {"live": ("本工作区操作日志", "This workspace's access log"),
           "demo": ("演示日志（模拟 60 天、8 个用户）", "Demo log (60 days, 8 users, simulated)"),
           "file": ("导入其他系统的日志文件", "Another system's log file")}
VIEWS = {"todo": ("待办", "To do"), "mine": ("分派给我", "Mine"), "all": ("全部", "All")}
TIMEZONES = ["Asia/Shanghai", "Asia/Hong_Kong", "Asia/Singapore", "Europe/London", "UTC"]


def _t(pair) -> str:
    return L(*pair)


# ----------------------------------------------------------------- shared widgets
def key_gate(ws: workspace.Workspace, here: str) -> None:
    """Before the sign-in: a damaged key file or a mistyped variable (V5.6.3), a key file that is
    gone (V5.7), a key that has not signed the log (V6.1). In both languages: the switch only comes
    with the sign-in page. here: the workspace of this computer, for somebody who has chosen a team
    folder too early."""
    home, path, other = ws.home, protect.key_path(ws.home), None
    try:
        protect.key_info(home)
        lost = protect.lost_key(home)
        if lost is None:
            other = registry.other_key(home, ws.cache)
            if other is None:
                return
    except (ValueError, OSError):
        lost = None
    st.title("AuditScope")
    if other is not None:
        texts = _misfit(other, home)
    elif os.environ.get(protect.KEY_ENV):
        texts = (
            "**环境变量 AUDITSCOPE_MASTER_KEY 的内容不是有效的密钥**（应为 32 字节的 base64 文本）。\n\n"
            "请改正或去掉这个变量，然后重新启动 AuditScope。",
            "**The environment variable AUDITSCOPE_MASTER_KEY does not hold a valid key** (32 "
            "bytes as base64 text).\n\nCorrect or remove it and restart AuditScope.")
    elif lost is None:
        texts = (
            f"**密钥文件读不出来：** `{path}` 的内容不完整或被改动过，或者没有读取权限。\n\n"
            "请从备份放回原来的文件，然后刷新页面。如果没有备份，请把它改名保留，不要删除，再刷新页面：管理员"
            "可以新建一把密钥，但以前接收的客户文件和完整账号将打不开，其他内容不受影响。",
            f"**The key file cannot be read:** `{path}` is incomplete or altered, or you may not "
            "open it.\n\nPut the original file back from your backup and reload the page. Without "
            "a backup, rename the file, do not delete it, and reload the page: an administrator "
            "can then make a new key, but the client files and full account numbers received so "
            "far cannot be opened; everything else stays as it is.")
    else:
        there = protect.key_file_for(lost, home) if lost else None
        name = f"`{lost[:8]}`" if lost else ""
        texts = (
            f"**找不到密钥文件：** `{path}`。这个工作区用过密钥" + (f"（指纹 {name}）" if name else "")
            + "，客户文件和完整账号都由它加密，所以系统不会自动新建一把。\n\n"
            + (f"原来的密钥就在同一个文件夹里：`{os.path.basename(there)}`。"
               f"请把它改名为 `{protect.KEY_FILE}`，再刷新页面。" if there else
               "- 团队文件夹可能还没有同步完：请等同步结束，再刷新页面。\n"
               "- 否则请从备份放回原来的文件，再刷新页面。\n"
               "- 如果密钥原来来自环境变量 AUDITSCOPE_MASTER_KEY，请重新设置，再重新启动 AuditScope。"),
            f"**The key file is missing:** `{path}`. This workspace has used a key"
            + (f" (fingerprint {name})" if name else "")
            + ", and the client files and full account numbers are encrypted with it. A new one is "
            "therefore not made by itself.\n\n"
            + (f"The original key is in the same folder: `{os.path.basename(there)}`. Rename it to "
               f"`{protect.KEY_FILE}` and reload the page." if there else
               "- A team folder may still be syncing: wait until it has finished and reload the "
               "page.\n- Otherwise put the original file back from your backup and reload the "
               "page.\n- If the key came from the environment variable AUDITSCOPE_MASTER_KEY, set "
               "it again and restart AuditScope."))
    for text in texts:
        st.error(text, icon=":material/key_off:")
    if ws.source == "config" and os.path.realpath(home) != os.path.realpath(here):
        once = Once("home")
        if once(st.button("先用本机工作区 / Use this computer's workspace for now", key=once.key)):
            workspace.save(here, False)
            once.done()
        once.said()
    if lost is not None:
        _replace_key(home, ws.team)
    st.stop()


def _misfit(own: str, home: str) -> tuple[str, str]:
    """V6.1: with a key that has not signed the log nobody can say who is an administrator. own:
    the fingerprint of the one that has, "" if it is not known."""
    now, there = protect.keys(), own and protect.key_file_for(own, home)
    zh, en = _put_back(there, home)
    if now.path and not there:
        zh += "\n\n团队文件夹可能还没有同步完：可以先等同步结束，再刷新页面。"
        en += ("\n\nA team folder may still be syncing: you can wait until it has finished and "
               "reload the page first.")
    if not there:
        zh += ("\n\n如果原来的密钥已经丢失：" + (
            "把现在的文件改名保留后刷新页面" if now.path else "去掉这个变量后重新启动 AuditScope")
            + "，管理员可以新建一把；以前接收的客户文件和完整账号将打不开，其他内容不受影响。")
        en += ("\n\nIf the original key is lost: " + (
            "rename the present file, keep it and reload the page" if now.path else
            "remove the variable and restart AuditScope")
            + ". An administrator can then make a new one; the client files and full account "
              "numbers received so far cannot be opened any more, everything else stays as it is.")
    was = f"`{own[:8]}`" if own else ""
    return (
        "**密钥与这个工作区对不上：** 操作日志是用另一把密钥签名的" + f"（指纹 {was}）" * bool(own)
        + f"，现在用的是 `{now.fingerprint[:8]}`。这时无法核对谁是管理员、谁能打开哪个项目，也打不开客户文件，"
          "所以暂时不能登录。\n\n" + zh,
        "**The key does not fit this workspace:** its log was signed with another key"
        + f" (fingerprint {was})" * bool(own) + f"; the one in use is `{now.fingerprint[:8]}`. "
          "Nobody can check then who is an administrator or may open which engagement, and client "
          "files cannot be opened, so nobody can sign in for now.\n\n" + en)


def _put_back(there: str | None, home: str) -> tuple[str, str]:
    """How to get the key back that is needed in place of the one in use. there: its file, if it is
    still in the folder."""
    now = protect.keys()
    if now.path:
        zh, en = (f"请把现在的 `{now.path}` 改名保留（其他项目可能要用），把原来的密钥文件放回这个位置，再刷新页面。",
                  f"Rename the present `{now.path}` and keep it (other engagements may need it), "
                  f"put the original key file in its place and reload the page. ")
    elif there == protect.key_path(home):        # without the variable this file is used
        zh, en = ("现在用的是环境变量 AUDITSCOPE_MASTER_KEY 中的密钥：请去掉这个变量，再重新启动 AuditScope。",
                  "The key in use comes from the environment variable AUDITSCOPE_MASTER_KEY: "
                  "remove the variable and restart AuditScope. ")
    else:
        zh, en = ("现在用的是环境变量 AUDITSCOPE_MASTER_KEY 中的密钥：请改回原来的密钥，再重新启动 AuditScope。",
                  "The key in use comes from the environment variable AUDITSCOPE_MASTER_KEY: set "
                  "it to the original key again and restart AuditScope. ")
    return (zh + (f"原来的密钥就是工作区中的 `{there}`。" if there else ""),
            en + (f"The original key is `{there}`." if there else ""))


def _replace_key(home: str, team: bool) -> None:
    once = Once("new_key")
    with st.expander("没有备份？由管理员新建一把密钥 / "
                     "No backup? An administrator can make a new key"):
        st.markdown("新建之后，以前接收的客户文件和完整账号打不开，其他内容不受影响。以后找到原来的文件，放回去就能"
                    "恢复；这时请把新的密钥文件改名保留，期间新建的项目要用它。"
                    "\n\nThe client files and full account numbers received so far can then not be "
                    "opened; everything else stays as it is. If the original file turns up, put it "
                    "back and they work again; then keep the new key file under another name: "
                    "engagements created in between need it.")
        with st.form(once.key):
            who = st.text_input("管理员用户名 / Administrator's username")
            pw = st.text_input("密码 / Password", type="password")
            go = once(st.form_submit_button("新建密钥 / Make a new key"))
        if go:
            try:
                if registry.is_admin(home, who, pw):
                    protect.new_key(home)
                    registry.Registry(home, team=team).key_replaced(who.strip().lower())
                    once.done()
                st.error("用户名或密码错误，或者不是管理员。 / Wrong username or password, or not an "
                         "administrator.")
            except registry.Locked as e:
                st.error(f"{e}。 / {e.en}.")
    once.said()


def key_notice(c, home: str) -> None:
    """V5.6.3, at the top of the modules that open, receive or sign something: the engagement
    needs another key. What to do, and which file it is if it is still in the folder."""
    own = protect.other_key(c)
    if not own:
        return
    st.error(
        L("**该项目由另一把密钥保护。** 原来的密钥放回之前，不能打开或接收客户文件，不能查看完整账号，也不能运行"
          "跨资料勾稽和智能体。其他功能照常使用，已有数据不受影响。",
          "**This engagement is protected with another key.** Until the original key is back, "
          "client files cannot be opened or received, full account numbers cannot be shown, and "
          "the cross-document checks and the agents cannot run. Everything else works as usual, "
          "and the data already entered is not affected.")
        + "\n\n" + _t(_put_back(protect.key_file_for(own, home), home))
        + "\n\n" + L(f"密钥指纹：项目 `{own[:8]}`，当前 `{protect.keys().fingerprint[:8]}`。",
                     f"Key fingerprints: engagement `{own[:8]}`, in use "
                     f"`{protect.keys().fingerprint[:8]}`."),
        icon=":material/key_off:")


def reveal_widget(c, ctx: dict, options: list[tuple[str, str]], key: str) -> None:
    """
    Choose a token, give a reason, see the full number once. The request is
    written to the access log before the number is decrypted.
    """
    if not ctx.get("can_review"):
        st.caption(L("查看完整号码需要本项目的复核人权限。",
                     "Only a reviewer of this engagement can reveal a full number."))
        return
    if not options:
        st.caption(L("没有可查看的号码。", "Nothing to reveal."))
        return
    labels = distinct(dict(options))
    once = Once(f"reveal_{key}")
    with st.form(once.key):
        tok = st.selectbox(L("号码", "Number"), list(labels), format_func=labels.get)
        reason = st.text_input(L("理由（将记录在操作日志中）", "Reason (written to the access log)"),
                               placeholder=L("例如：编制银行询证函", "e.g. preparing a bank "
                                                                  "confirmation"))
        go = st.form_submit_button(L("查看完整号码", "Reveal"))
    if once(go):
        try:
            full = protect.reveal(c, tok, by=ctx["username"], reason=reason,
                                  audit=lambda by, t, r: ctx["audit"]("reveal", r, obj=t))
            once.done(f"{labels[tok]}：已记录查看理由。完整号码只显示这一次：",
                      f"{labels[tok]}: reason recorded. The full number is shown this once:",
                      more=full)
        except ValueError as e:
            st.error(str(e))
    once.said()
    if once.more:
        st.code(once.more, language=None)


def bank_reveal_options(c, eid: int) -> list[tuple[str, str]]:
    rows = c.execute(
        "SELECT DISTINCT t.account_number, e.entity_name, t.bank_name FROM bank_txns t LEFT JOIN "
        "legal_entities e ON e.entity_id=t.entity_id WHERE t.engagement_id=? AND "
        "t.account_number IS NOT NULL ORDER BY e.entity_name", (eid,)).fetchall()
    out = [(r[0], f"{r[1] or ''} {r[2] or ''} {T.masked(r[0])}（{L('本方账户', 'own account')}）")
           for r in rows if T.is_token(r[0])]
    rows = c.execute(
        "SELECT DISTINCT counterparty_account, MAX(counterparty) FROM bank_txns WHERE "
        "engagement_id=? AND counterparty_account IS NOT NULL GROUP BY counterparty_account "
        "ORDER BY 2", (eid,)).fetchall()
    out += [(r[0], f"{r[1] or L('对方', 'counterparty')} {T.masked(r[0])}") for r in rows
            if T.is_token(r[0])]
    return out


# ----------------------------------------------------------------- page
def page_security(ctx: dict) -> None:
    if not ctx["reviewer"]:
        st.info(L("数据安全模块含其他用户的操作记录，仅复核人及管理员可用。",
                  "The data security module shows other users' activity: Reviewers and "
                  "Admins only."))
        return
    c = ctx["con"]() if ctx["eng_key"] is not None else None
    parts = [(L("概览", "Overview"), lambda: _overview(c, ctx)),
             (L("敏感数据清单", "Sensitive data"), c and (lambda: _inventory(c, ctx))),
             (L("加密与密钥", "Encryption & key"), c and (lambda: _protection(c, ctx))),
             (L("权限复核", "Access review"), lambda: pages_access.review_tab(ctx)),
             (L("导出与溯源", "Exports & tracing"), lambda: pages_exports.trace_tab(ctx)),
             (L("泄露处置", "Incidents"), lambda: pages_incidents.incident_tab(ctx)),
             (L("操作日志", "Access log"), lambda: _access_log(ctx)),
             (L("行为风险提示", "Behaviour prompts"), lambda: _behaviour(ctx)),
             (L("攻击自测", "Self-test"), lambda: pages_attacks.attack_tab(ctx))]
    parts = [p for p in parts if p[1]]
    try:
        for tab, (_name, show) in zip(st.tabs([p[0] for p in parts], key="sec_tabs"), parts):
            with tab:
                show()
    finally:
        if c:
            c.close()


# ----------------------------------------------------------------- overview
def _overview(c, ctx: dict) -> None:
    reg = ctx["reg"]
    info = protect.key_info(ctx["home"])
    plain = protect.plaintext_counts(c) if c else None
    chain = reg.verify_log()
    st_ = reg.security_settings()
    res = security.workspace_prompts(reg, st_)
    cases, _ = security.case_views(reg, res["flags"], "live", st_)
    todo = [x for x in cases if x["needs_work"]]
    late = sum(x["overdue"] or x["action_overdue"] for x in todo)
    m = st.columns(4)
    m[0].metric(L("明文敏感数据", "In plaintext"), "—" if plain is None else sum(plain.values()),
                help=L("本项目的银行账号、证件号及原始文件中仍为明文的数量",
                       "Account and ID numbers and original files of this engagement still in "
                       "plaintext"))
    fp = info["fingerprint"] or ""
    m[1].metric(L("密钥指纹", "Key fingerprint"), fp[:8] or "—",
                help=L(f"完整指纹 {fp}；同一工作区的所有电脑应显示相同指纹",
                       f"Full fingerprint {fp}; every computer of a workspace should show "
                       f"the same"))
    odd = len(chain["unchecked"])
    m[2].metric(L("操作日志", "Access log"),
                L("✅ 完整", "✅ Intact") if chain["ok"] else L("❌ 被改动", "❌ Altered")
                if chain["problems"] else L("⚠️ 无法校验", "⚠️ Unchecked"),
                help=L(f"已校验 {chain['checked']} 条，V4.5 之前的 {chain['legacy']} 条未签名",
                       f"{chain['checked']} rows checked, {chain['legacy']} from before V4.5 "
                       f"unsigned")
                + (L(f"；{odd} 条由另一把密钥签名，无法校验",
                     f"; {odd} signed with another key, cannot be checked") if odd else ""))
    m[3].metric(L("风险案件待办", "Cases to work on"), len(todo),
                delta=L(f"超期 {late} 件", f"{late} overdue") if late else None,
                delta_color="inverse")
    st.markdown(L(
        "**本模块按数据生命周期设置的控制：**\n"
        "- **采集**：只接收审计所需资料；原始文件保存 SHA-256，并以 AES-256-GCM 加密存储。\n"
        "- **存储**：银行账号、证件号入库即令牌化（同一号码同一令牌，核对和复核记录照常），"
        "完整号码加密保存在保管库；删除或改写的数据随即清零（secure_delete），迁移后整理数据库（VACUUM）。"
        "团队文件夹中的项目文件可以整个加密，只有成员的钥匙能打开（在“14 系统管理”的“工作区”中开启）。\n"
        "- **使用**：项目只对成员开放，权限可以到期并定期复核；管理员临时进入为只读、限时，须写明理由。页面及"
        "底稿只显示后四位；查看完整号码须为本项目的复核人并写明理由，先记录后显示。\n"
        "- **导出**：明细数据导出时脱敏，并受单次行数上限控制；每次导出先填用途、登记，再给出文件。文件带有编号，"
        "Excel 文件的每一格还带有看不见的标记，流到外面后可以查出是哪一次导出（见“导出与溯源”）。\n"
        "- **应急**：文件流到外面后，在“泄露处置”中逐项办理：涉及多少人、要告诉谁、什么时限，附依据的条文；"
        "可以先停止有关导出；决定不办理的须由另一人同意，由没有参与处置的人结案。\n"
        "- **审计**：登录、查看、导出、查看完整号码、权限变更均写入操作日志，每条用密钥签名并与上一条相连，"
        "任何改动可定位；DS-01 – DS-10 行为规则提示异常，建案后由他人限期处置，确认的问题跟踪到整改验证。\n"
        "- **防攻击**：客户文件先检查大小和结构再读取，宏和外部链接不读；页面上的文字不能到外面取图片，也带不走数据；"
        "连续输错密码要等待，长时间无操作会锁定页面；绕过系统改动账号和设置会被发现。“攻击自测”可以随时逐条验证。",
        "**Controls along the data lifecycle:**\n"
        "- **Collect**: only what the audit needs; original files kept with SHA-256 and "
        "encrypted with AES-256-GCM.\n"
        "- **Store**: account and ID numbers become tokens on import (same number, same "
        "token, so matching and saved reviews keep working); the numbers are encrypted in a "
        "vault; overwritten data is zeroed (secure_delete) and the database VACUUMed after "
        "migration. In a team folder whole engagement files can be encrypted so that only their "
        "members' keys open them (switched on under 'Workspace' on '14 Administration').\n"
        "- **Use**: an engagement opens for its members only; access can have a last day and is "
        "reviewed periodically; an administrator's emergency access is read-only, short and "
        "needs a reason. Screens and working papers show the last four digits; a full number "
        "needs a reviewer of the engagement and a reason, recorded before it is shown.\n"
        "- **Export**: detail exports are masked and limited in rows per export. What a file is "
        "for is recorded before it is handed out; it has a number, and every cell of an Excel "
        "file a mark that cannot be seen, so that a file found outside can be traced to its "
        "export (see 'Exports & tracing').\n"
        "- **Respond**: what has to be done about a file that got out is worked through under "
        "'Incidents': how many people it concerns, who has to be told and by when, with the "
        "articles. Exports can be stopped meanwhile; leaving something out needs a second "
        "person's consent, and somebody who has not worked on it closes the case.\n"
        "- **Audit**: sign-ins, views, exports, reveals and role changes go to an access log "
        "whose rows are signed with the key and chained; DS-01 - DS-10 prompt unusual "
        "behaviour, handled as cases by someone else within a deadline and followed until "
        "the remediation is checked.\n"
        "- **Withstand attacks**: the size and structure of a client's file are checked before it "
        "is read, without its macros and links; a text on a page cannot fetch a picture from "
        "elsewhere or carry data out; wrong passwords bring waits, and a page left alone locks "
        "itself; accounts and settings changed past the program are found. 'Self-test' tries all "
        "of this at any time."))
    if ctx["team"] and sealing.is_on(reg):
        st.caption(L("原型的保护措施：项目文件按成员加密，加密后，拿到团队文件夹的人打不开（各项目是否已加密，见“14 系统管理”的"
                     "“工作区”）。没有加密的有：用户库（项目和人员名称、操作日志），以及项目打开期间留在本机的副本（请开启 "
                     "FileVault 或 BitLocker）。成员看过的内容无法收回；能写入文件夹的人仍能删除文件或换回旧版本。",
                     "A prototype's protection: the engagement files are encrypted for their "
                     "members, and once they are, whoever gets hold of the team folder cannot "
                     "open them ('Workspace' on '14 Administration' shows which ones are). Not "
                     "encrypted are the registry (names of engagements and people, the access "
                     "log) and the copy on this computer while an engagement is open (switch on "
                     "FileVault or BitLocker). What a member has seen cannot be taken back, and "
                     "whoever can write to the folder can still delete files or put old ones "
                     "back."))
    else:
        st.caption(L("原型的保护措施：密钥文件与数据库放在一起，除非设置 AUDITSCOPE_MASTER_KEY；这能防止数据库文件单独外泄，"
                     "不能防止能访问整个文件夹的人。项目权限也只在系统内生效：拿到文件夹的人用其他工具仍能打开项目文件。"
                     "要防止这一点，请使用团队文件夹，并开启项目文件加密。",
                     "A prototype's protection: the key file sits beside the databases unless "
                     "AUDITSCOPE_MASTER_KEY is set; it guards a database file leaking on its "
                     "own, not someone with the whole folder. Access to an engagement, too, is a "
                     "control of the program: whoever has the folder can still open its file "
                     "with another tool. To prevent that, use a team folder and switch on the "
                     "encryption of the engagement files."))


# ----------------------------------------------------------------- inventory
def _inventory(c, ctx: dict) -> None:
    pol = security.policy()
    st.caption(L("逐列抽样（每列最多 5,000 个不同值）识别身份证号（校验位）、银行卡号（Luhn）、银行账号、"
                 "手机号、邮箱、个人姓名、统一社会信用代码。分级为示例：项目组参照 GB/T 43697-2024"
                 "《数据安全技术 数据分类分级规则》的思路自定义（data/classification.json），不是法律意见。",
                 "Each column is sampled (up to 5,000 distinct values) for ID numbers (check "
                 "digit), card numbers (Luhn), bank accounts, mobile numbers, e-mail, personal "
                 "names and unified social credit codes. The levels are examples set following "
                 "the approach of GB/T 43697-2024 (data/classification.json), not legal advice."))
    key = f"inv_{ctx['eng_key']}"
    if st.button(L("扫描本项目数据库", "Scan this engagement's database"), type="primary") \
            or key not in st.session_state:
        st.session_state[key] = security.inventory(c, ctx["reg"].path)
    df = security.apply_decisions(st.session_state[key], security.decisions(c))
    if df.empty:
        st.info(L("没有发现个人信息或敏感数据。", "No personal or sensitive data found."))
        return
    s = security.inventory_summary(df)
    m = st.columns(4)
    m[0].metric(L("含敏感或个人数据的列", "Columns with such data"), s["columns"])
    m[1].metric(L("L4 已保护", "L4 protected"), f"{s['l4_protected']} / {s['l4']}")
    m[2].metric(L("未通过", "Failed"), s["failed"])
    m[3].metric(L("待说明（个人信息明文保存）", "To explain (personal data in plaintext)"),
                s["warning"])
    view = pd.DataFrame({
        L("状态", "Status"): df["status"].map(status_label),
        L("级别", "Level"): df["level"] + " " + df[L("level_name", "level_name_en")],
        L("位置", "Where"): df["database"].map({"engagement": L("项目库", "engagement"),
                                                "registry": L("用户库", "registry")})
        + " · " + df["table"] + "." + df["column"],
        L("类型", "Type"): df[L("type_name", "type_name_en")]
        + df["confidence"].map({"high": "", "possible": L("（疑似）", " (possible)")}),
        L("保护", "Protection"): df["protection"].map(lambda p: _t(PROTECTION.get(p, (p, p)))),
        L("命中 / 抽样", "Matches / sampled"): df["matches"].astype(str) + " / "
        + df["sampled"].astype(str),
        L("示例（脱敏）", "Examples (masked)"): df["examples"],
        L("要求", "Requirement"): df[L("requirement", "requirement_en")],
        L("依据", "Basis"): df["basis"],
        L("决定", "Decision"): df["decision"].map(lambda d: _t(security.DECISIONS[d]) if d else ""),
        L("理由", "Reason"): df["reason"].fillna("") + df["note"].map(lambda n: f" {n}" if n else ""),
    })
    st.dataframe(view, hide_index=True, width="stretch")
    todo = df[(df["database"] == "engagement") & (df["level"] == "L3")]
    if len(todo) and ctx["can_review"]:
        with st.expander(L("记录保留或整改决定（个人信息）", "Record a decision (personal data)"),
                         expanded=bool((todo["status"] == "Warning").any())):
            once = Once("inv_decide")
            with st.form(once.key):
                item = st.selectbox(L("列", "Column"), list(todo["item"]))
                dec = st.radio(L("决定", "Decision"), list(security.DECISIONS),
                               format_func=lambda d: _t(security.DECISIONS[d]), horizontal=True)
                reason = st.text_input(L("理由", "Reason"), placeholder=L(
                    "例如：JE-07 需要比对制单人与审核人", "e.g. JE-07 compares preparer and "
                                                    "reviewer"))
                if once(st.form_submit_button(L("保存", "Save"))):
                    try:
                        security.decide(c, item, dec, reason, ctx["me"])
                        once.done(f"已记录 {item} 的决定。", f"Decision on {item} recorded.")
                    except ValueError as e:
                        st.error(str(e))
        once.said(corner=True)                   # not in the box: it shuts after the last one
    st.caption(L("L4（敏感个人信息）只能通过令牌化或加密满足要求，不能以“保留理由”代替。",
                 "L4 (sensitive personal information) is met only by tokens or encryption, "
                 "not by a reason to keep it."))
    pages_exports.export_box(
        ctx, "inventory", L("敏感数据清单（.xlsx）", "The inventory (.xlsx)"), "敏感数据清单",
        "AuditScope_data_inventory.xlsx",
        lambda: (_xlsx({L("敏感数据清单", "Inventory"): view}), len(view)), level="L2")
    with st.expander(L("分级及依据", "Levels and basis")):
        st.dataframe(pd.DataFrame([{
            L("级别", "Level"): k, L("名称", "Name"): L(v["name"], v["name_en"]),
            L("要求", "Requirement"): L(v["requirement"], v["requirement_en"])}
            for k, v in pol["levels"].items()]), hide_index=True, width="stretch")
        st.dataframe(pd.DataFrame([{
            L("类型", "Type"): L(v["name"], v["name_en"]), L("级别", "Level"): v["level"],
            L("依据", "Basis"): v["basis"]} for v in pol["types"].values()]),
            hide_index=True, width="stretch")


def _xlsx(sheets: dict[str, pd.DataFrame]) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        for name, df in sheets.items():
            df.to_excel(w, sheet_name=name[:31], index=False)
        text_only(w.book)
    return buf.getvalue()


# ----------------------------------------------------------------- protection
def _protection(c, ctx: dict) -> None:
    info = protect.key_info(ctx["home"])
    st.subheader(L("主密钥", "Master key"))
    if info["source"] == "env":
        st.success(L("密钥来自环境变量 AUDITSCOPE_MASTER_KEY（不在工作区文件夹中）。",
                     "The key comes from AUDITSCOPE_MASTER_KEY (not in the workspace folder)."))
    elif info["exists"]:
        st.write(L(f"密钥文件：`{info['path']}`", f"Key file: `{info['path']}`"))
        if not info.get("owner_only"):
            st.warning(L("密钥文件可被其他用户读取：建议改为仅本人可读（chmod 600）。",
                         "Other users can read the key file: make it owner-only (chmod 600)."))
    st.write(L(f"指纹：`{info['fingerprint'] or '尚未生成'}`",
               f"Fingerprint: `{info['fingerprint'] or 'not created yet'}`"))
    st.warning(L("请把密钥文件备份到数据库以外的安全位置：丢失后完整号码和原始文件无法恢复。",
                 "Back the key file up somewhere other than beside the databases: without it "
                 "the full numbers and original files cannot be recovered."))
    pages_sealing.in_brief(ctx, ctx["eng_key"])
    st.subheader(L("本项目的保护状态", "This engagement"))
    plain = protect.plaintext_counts(c)
    n_vault = c.execute("SELECT COUNT(*) FROM vault").fetchone()[0]
    n_files = c.execute("SELECT COUNT(*) FROM source_blobs").fetchone()[0]
    st.write(L(f"保管库中加密保存的号码 {n_vault} 个；原始文件 {n_files} 个。",
               f"{n_vault} numbers encrypted in the vault; {n_files} original files."))
    if plain:
        st.error(L("仍为明文：", "Still in plaintext: ")
                 + "、".join(f"{k}（{v}）" for k, v in plain.items()))
        if ctx["can_admin"] and not ctx["readonly"]:
            if st.button(L("立即保护", "Protect now"), type="primary"):
                try:
                    r = protect.protect_db(c, ctx["me"], force=True)
                except ValueError as e:                      # another key
                    st.error(str(e))
                else:
                    if r:
                        ctx["audit"]("data protected", f"{r['values']} values, "
                                     f"{r['files']} files")
                    st.rerun()
        else:
            st.caption(L("请身为本项目成员的管理员执行“立即保护”。",
                         "An Admin who is a member of the engagement can run 'Protect now'."))
    else:
        st.success(L("没有明文保存的账号、证件号或原始文件。",
                     "No account or ID numbers or original files in plaintext."))
    st.subheader(L("查看完整号码", "Reveal a full number"))
    eid = c.execute("SELECT MIN(engagement_id) FROM engagements").fetchone()[0]
    reveal_widget(c, ctx, bank_reveal_options(c, eid) if eid is not None else [], "p15")
    rev = [r for r in _visible(ctx) if r["event"] == "reveal"]
    if rev:
        st.caption(L("最近的查看记录", "Recent reveals"))
        st.dataframe(pd.DataFrame([{
            L("时间（UTC）", "Time (UTC)"): r["at"], L("用户", "User"): r["username"],
            L("号码", "Number"): T.masked(r["object"]), L("理由", "Reason"): r["detail"]}
            for r in rev[:50]]), hide_index=True, width="stretch")


# ----------------------------------------------------------------- access log
def _ranges(ids: list[int], most: int = 8) -> str:
    """[1, 2, 3, 7] -> '1–3, 7'"""
    out = []
    for i in ids:
        if out and i == out[-1][1] + 1:
            out[-1][1] = i
        else:
            out.append([i, i])
    return ", ".join(f"{a}–{b}" if b > a else str(a) for a, b in out[:most]) \
        + ("…" if len(out) > most else "")


def _visible(ctx: dict) -> list[dict]:
    return access.visible(ctx["reg"].access_log(limit=None), ctx["username"], ctx["role"],
                          ctx["mine"])


def _access_log(ctx: dict) -> None:
    reg = ctx["reg"]
    rows = _visible(ctx)
    pages_access.log_note(ctx["role"], rows)
    if st.button(L("校验日志完整性", "Check the log"), type="primary"):
        v = reg.verify_log()
        if v["ok"]:
            back = len(v["restored"])
            st.success(L(f"完整：{v['checked']} 条签名记录首尾相连、内容未改动"
                         + (f"；其中 {back} 条是原记录消失后补记的" if back else "")
                         + (f"；V4.5 之前的 {v['legacy']} 条没有签名" if v["legacy"] else "") + "。",
                         f"Intact: {v['checked']} signed rows linked and unchanged"
                         + (f"; {back} of them stand for rows that had disappeared" if back else "")
                         + (f"; {v['legacy']} rows from before V4.5 are unsigned"
                            if v["legacy"] else "") + "."))
            st.caption(L("最新一条的签名。末尾的记录被删掉、整个文件被换成旧的，编号和见过它们的电脑都会发现；另行保存这个"
                         "签名，可以多一道核对：",
                         "Signature of the latest row. If the newest rows are deleted, or the "
                         "whole file is replaced by an older one, the numbers and the computers "
                         "that have seen them will tell; keep this signature elsewhere for one "
                         "more check:"))
            st.code(v["head"] or "", language=None)
        elif v["problems"]:
            st.error(L(f"发现 {len(v['problems'])} 处问题：", f"{len(v['problems'])} problems:"))
            was = logcopy.original(reg.local, v["altered"]) if ctx["role"] == "Admin" else {}
            st.dataframe(pd.DataFrame(v["problems"]).assign(**{
                L("这台电脑记得的原文", "What this computer remembers"): [
                    was.get(p["log_id"], "") for p in v["problems"]]} if was else {}),
                hide_index=True, width="stretch")
        if v["unchecked"]:
            n, where = len(v["unchecked"]), _ranges(v["unchecked"])
            st.warning(L(f"{n} 条由另一把密钥签名（编号 {where}），用现在的密钥无法校验，不能确认是否被改动；"
                         f"另外 {v['checked']} 条已校验。换过密钥的那段时间会有连续的一段；如果只有零星几条，"
                         f"请逐条查看。",
                         f"{n} rows are signed with another key (no. {where}). The key in use "
                         f"cannot tell whether they were altered; the other {v['checked']} rows "
                         f"were checked. A time with another key leaves one block of rows; look "
                         f"at single ones."))
    df = pd.DataFrame(rows)
    if df.empty:
        st.info(L("还没有操作记录。", "No activity yet."))
        return
    f = st.columns(3)
    users = f[0].multiselect(L("用户", "User"), sorted(df["username"].dropna().unique()))
    events = f[1].multiselect(L("操作", "Event"), sorted(df["event"].dropna().unique()),
                              format_func=pages_access.event_label)
    days = f[2].number_input(L("最近天数", "Last days"), 1, 3650, 30)
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=int(days))).strftime(
        "%Y-%m-%d %H:%M:%S")
    v = df[df["at"] >= since]
    if users:
        v = v[v["username"].isin(users)]
    if events:
        v = v[v["event"].isin(events)]
    v = v.assign(object=v["object"].map(lambda o: T.masked(o) if T.is_token(o) else o))
    st.dataframe(v.assign(event=v["event"].map(pages_access.event_label)).rename(columns={
        "log_id": "#", "at": L("时间（UTC）", "Time (UTC)"), "username": L("用户", "User"),
        "event": L("操作", "Event"), "detail": L("说明", "Detail"),
        "eng_key": L("项目", "Engagement"), "object": L("对象", "Object"),
        "rows": L("行数", "Rows"), "cap": L("上限", "Limit")}),
        hide_index=True, width="stretch")
    pages_exports.export_box(
        ctx, "log", L(f"所选的 {len(v):,} 条记录（.csv）", f"These {len(v):,} rows (.csv)"),
        "操作日志", "AuditScope_access_log.csv", lambda: (csv_bytes(v), len(v)),
        about=(users, events, days), eng=None)


# ----------------------------------------------------------------- behaviour
def _behaviour(ctx: dict) -> None:
    reg = ctx["reg"]
    st_ = reg.security_settings()
    src = st.radio(L("日志来源", "Log"), list(SOURCES), format_func=lambda s: _t(SOURCES[s]),
                   horizontal=True, key="ds_source")
    known, simulated = None, False
    if src == "live":
        events = security.workspace_events(reg, st_)
        known = {u["username"] for u in reg.list_users()}
    elif src == "demo":
        events, _info = security.demo_events()
        known = demo_security.KNOWN_USERS
        st.caption(L(f"模拟日志 {len(events):,} 条，埋设 {len(demo_security.EXPECTED)} 个规则案例"
                     "和 1 个低于所有阈值的案例；列名和操作名称与本系统不同，用于演示导入时的列映射。",
                     f"{len(events):,} simulated events with {len(demo_security.EXPECTED)} "
                     f"planted cases for the rules and one under every threshold; column and "
                     f"event names differ from this system's, as another system's log would."))
        a, b = st.columns([1, 2])
        a.download_button(L("下载演示日志（.csv）", "Download the demo log (.csv)"),
                          demo_security.csv_bytes(), file_name="activity_log_demo.csv")
        simulated = b.checkbox(
            L("规则效果、回测和报告使用模拟的处理记录（虚构团队，截至 2026-11-30）",
              "Use simulated handling for rule results, trials and the report (a fictional "
              "team, as of 2026-11-30)"), value=True, key="ds_simulated")
    else:
        events = _file_source(st_["timezone"])
        if events is None:
            return
    bad = security.problems(reg, src)
    res = _of_log(src, "res", _params_of(st_) + str(bad),
                  lambda: security.run_rules(events, src, st_, known, bad))
    if src == "live":                    # the deadline of a case runs from here
        SC.sync(reg, res["flags"], "live", st_)
    if res["period"]:
        st.caption(L(f"{res['events']:,} 条记录，{res['period'][0]:%Y-%m-%d} 至 "
                     f"{res['period'][1]:%Y-%m-%d}（{st_['timezone']} 时间）",
                     f"{res['events']:,} events, {res['period'][0]:%Y-%m-%d} to "
                     f"{res['period'][1]:%Y-%m-%d} ({st_['timezone']} time)"))
    cases, _day = security.case_views(reg, res["flags"], src, st_)
    judged, day = security.case_views(reg, res["flags"], src, st_, simulated)
    Once("ds").said()
    t = st.tabs([L("提示与案件", "Prompts & cases"), L("规则效果", "Rule results"),
                 L("阈值回测", "Try parameters"), L("模型发现", "Found by the model"),
                 L("运营报告", "Report"), L("公开数据检验", "Check on public data")],
                key="ds_tabs")
    with t[0]:
        _coverage(res)
        if cases or any(x["ran"] for x in res["coverage"]):
            _cases(ctx, cases, st_)
        else:                                            # V6.2: no prompts is not all is well
            st.warning(L("这份日志里没有规则能用的记录，所以没有做出任何判断。",
                         "Nothing in this log is of use to the rules, so nothing was judged."))
    with t[1]:
        _results(judged, simulated)
    with t[2]:
        _tuning(ctx, events, src, st_, judged, known, bad)
    with t[3]:
        _model(ctx, events, src, st_, res["flags"], cases, known)
    with t[4]:
        _report(ctx, res, judged, src, st_, day, simulated)
    with t[5]:
        pages_publicdata.check_tab()


def _coverage(res: dict) -> None:
    short = [x["rule"] for x in res["coverage"] if not x["ran"]]
    with st.expander(L("规则覆盖情况", "What the rules could see")
                     + (L(f"（{'、'.join(short)} 数据不足）", f" ({', '.join(short)}: not enough data)")
                        if short else "")):
        st.dataframe(pd.DataFrame([{
            L("规则", "Rule"): f"{x['rule']} {L(x['rule_name'], x['rule_name_en'])}",
            L("运行", "Ran"): "✅" if x["ran"] else L("🟡 数据不足", "🟡 Insufficient data"),
            L("依据", "Basis"): x["basis"]} for x in res["coverage"]]),
            hide_index=True, width="stretch")


# ----------------------------------------------------------------- cases (V4.6)
def _when(x) -> str:
    return f"{x:%Y-%m-%d %H:%M}" if x else ""


def _state(x: dict) -> str:
    s = _t(STATUS_REVIEW.get(x["status"], (x["status"], x["status"])))
    if x["status"] == "Escalated" and x["action_done_at"]:
        s = L("待验证", "To be checked")
    if x["overdue"] or x["action_overdue"]:
        s = "⏰ " + s + L("（超期）", " (overdue)")
    if x["grown"]:
        s += L(" 🔁 处置后有新活动", " 🔁 new activity since")
    return s


def _outcome(o) -> str:
    return _t(R.OUTCOMES[o]) if o else ""


def _cases(ctx: dict, cases: list[dict], st_: dict) -> None:
    if not cases:
        st.success(L("没有行为风险提示。", "No behaviour prompts."))
        return
    todo = [x for x in cases if x["needs_work"]]
    late = sum(x["overdue"] or x["action_overdue"] for x in cases)
    st.subheader(L(f"提示 {len(cases)} 条（待办 {len(todo)} 条，超期 {late} 条）",
                   f"{len(cases)} prompts ({len(todo)} to work on, {late} overdue)"))
    show = st.radio(L("显示", "Show"), list(VIEWS), format_func=lambda k: _t(VIEWS[k]),
                    index=0 if todo else 2, horizontal=True, key="ds_show",
                    label_visibility="collapsed")
    me = ctx["username"]
    rows = {"todo": todo, "all": cases}.get(
        show, [x for x in todo if me in (x["owner"], x["action_owner"])])
    if not rows:
        st.info(L("没有符合条件的案件。", "Nothing here."))
        return
    st.dataframe(pd.DataFrame([{
        L("风险", "Severity"): f"{SEV_ICON[x['severity']]} {_t(SEV[x['severity']])}",
        L("规则", "Rule"): x["rule"] + " " + L(x["rule_name"], x["rule_name_en"]),
        L("用户", "User"): x["user"], L("时间", "Time"): _when(x["at"]),
        L("状态", "Status"): _state(x), L("负责人", "Owner"): x["owner"] or "",
        L("期限", "Due"): str((x["action_due"] if x["status"] == "Escalated" else x["due"]) or ""),
        L("结论", "Outcome"): _outcome(x["outcome"]),
        L("说明", "Detail"): L(x["message"], x["message_en"])} for x in rows]),
        hide_index=True, width="stretch")
    labels = {f"{x['rule']} · {x['user']} · {_when(x['at'])}": x for x in rows}
    pick = st.selectbox(L("处理案件", "Work on a case"), list(labels), key="ds_case")
    if pick in labels:
        _case(ctx, labels[pick], st_)


def _do(once: Once, zh: str, en: str, fn, *args) -> None:
    try:
        fn(*args)
    except ValueError as e:
        st.error(str(e))
        return
    once.say(f"✅ {zh}", f"✅ {en}", "toast")
    once.done()


def _case(ctx: dict, x: dict, st_: dict) -> None:
    reg, me = ctx["reg"], ctx["username"]
    with st.container(border=True):
        st.markdown(f"**{x['rule']} {L(x['rule_name'], x['rule_name_en'])}** · {_state(x)}")
        st.write(literal(L(x["message"], x["message_en"]))
                 or L("（V4.5 的复核记录，没有保存提示内容）", "(reviewed in V4.5: text not kept)"))
        if not x["current"]:
            st.caption(L("本次运行没有再出现这条提示（参数或日志已变化），案件按建案时的内容保留。",
                         "This run no longer raises the prompt (parameters or log changed); "
                         "the case keeps what was filed."))
        facts = [(L("建案", "Filed"), _when(x["opened_at"])),
                 (L("负责人", "Owner"), x["owner"]), (L("处理期限", "Due"), x["due"]),
                 (L("结论", "Outcome"), _outcome(x["outcome"])),
                 (L("理由", "Reason"), x["rationale"]),
                 (L("处置人", "Decided by"), x["reviewed_by"]),
                 (L("整改措施", "Action"), x["action"]),
                 (L("整改负责人", "Action owner"), x["action_owner"]),
                 (L("整改期限", "Action due"), x["action_due"]),
                 (L("完成情况", "Done"), x["action_note"]),
                 (L("完成人", "Done by"), x["action_done_by"]),
                 (L("验证", "Check"), x["verify_note"]),
                 (L("验证人", "Checked by"), x["verified_by"])]
        facts = [{L("项目", "Item"): k, L("内容", "Value"): str(v)} for k, v in facts if v]
        if facts:                                                 # none before it is filed
            st.dataframe(pd.DataFrame(facts), hide_index=True, width="stretch", height="content")
        if x["user"] and me == x["user"]:
            st.info(L("这条提示涉及你本人，须由其他复核人处理（职责分离）。",
                      "This prompt is about you: another reviewer has to deal with it."))
        else:
            _steps(ctx, x, st_)
        if x["filed"]:
            with st.expander(L("处理记录（取自已签名的操作日志）", "History (from the signed access log)")):
                st.dataframe(pd.DataFrame([{
                    L("时间", "Time"): _when(SC.to_local(dt.datetime.fromisoformat(h["at"]),
                                                       st_["timezone"])),
                    L("用户", "User"): h["username"],
                    L("操作", "Step"): pages_access.event_label(h["event"]),
                    L("说明", "Detail"): h["detail"]} for h in SC.history(reg, x["flag_key"])]),
                    hide_index=True, width="stretch")


def _steps(ctx: dict, x: dict, st_: dict) -> None:
    reg, me, k = ctx["reg"], ctx["username"], x["flag_key"]
    people = [u for u, (role, active) in reg.proved().items()
              if active and role in ("Reviewer", "Admin") and u != x["user"]]
    day = SC.today(st_["timezone"])
    once = Once("ds")
    if x["status"] in R.ACTIVE:
        if not people:
            st.warning(L("没有其他在用的复核人或管理员可以处理这条提示。",
                         "No other active Reviewer or Admin can deal with this prompt."))
            return
        a, b = st.columns(2)
        with a, st.form(f"ds_assign_{k}"):
            st.markdown(L("**分派**", "**Assign**"))
            owner = st.selectbox(L("负责人", "Owner"), people, index=people.index(x["owner"])
                                 if x["owner"] in people else 0)
            due = st.date_input(L("处理期限", "Due"), x["due"] or R.add_working_days(
                day, st_["case_sla_days"][x["severity"]]))
            if once(st.form_submit_button(L("分派", "Assign"), key=once.key + "_assign")):
                _do(once, "已分派。", "Assigned.", SC.assign, reg, x, owner, due, me, st_)
        with b:
            st.markdown(L("**处置**", "**Decide**"))
            o = st.radio(L("结论", "Outcome"), list(R.OUTCOMES), key=f"ds_out_{k}",
                         format_func=_outcome, help=L(
                "误报：正常工作，规则不该提示；异常但已解释：确实异常，但经过批准或有合理原因；"
                "确认问题：需要整改。规则效果按这三类统计。",
                "False alarm: ordinary work the rule should not have raised. Explained: unusual "
                "but authorised or accounted for. Confirmed: needs remediation. The rule results "
                "count these three."))
            with st.form(f"ds_decide_{k}_{o}"):
                why = st.text_input(L("理由", "Reason"), placeholder=L(
                    "例如：已与本人及项目经理核实，为编制询证函加班导出",
                    "e.g. confirmed with the person and the manager: overtime for confirmations"))
                act, who, by_when = "", None, None
                if o == "confirmed":
                    act = st.text_input(L("整改措施", "Action"))
                    who = st.selectbox(L("整改负责人", "Action owner"), people)
                    by_when = st.date_input(L("整改期限", "Action due"),
                                            R.add_working_days(day, 10))
                if once(st.form_submit_button(L("保存处置", "Save the decision"), type="primary",
                                              key=once.key + "_decide")):
                    _do(once, "已处置。", "Decided.", SC.decide, reg, x, o, why, me, st_, act, who,
                        by_when)
        return
    if x["status"] == "Escalated" and x["action"]:
        done = bool(x["action_done_at"])
        with st.form(f"ds_action_{k}_{done}"):
            note = st.text_input(L("验证情况", "What was checked") if done else
                                 L("整改完成情况", "What was done"))
            if not done:
                if once(st.form_submit_button(L("登记整改完成", "Mark the action done"),
                                              type="primary", key=once.key + "_action")):
                    _do(once, "已登记，等待他人验证。", "Recorded; someone else has to check it.",
                        SC.complete_action, reg, x, note, me, st_)
            else:
                st.caption(L("须由完成人以外的人验证。", "Someone other than who did it checks."))
                a, b = st.columns(2)
                if once(a.form_submit_button(L("验证通过，关闭案件", "Accept and close"),
                                             type="primary", key=once.key + "_close")):
                    _do(once, "案件已关闭。", "Case closed.", SC.verify_action, reg, x, True, note,
                        me, st_)
                if once(b.form_submit_button(L("不通过，退回整改", "Reject"),
                                             key=once.key + "_back")):
                    _do(once, "已退回整改。", "Sent back.", SC.verify_action, reg, x, False, note,
                        me, st_)
    with st.form(f"ds_reopen_{k}"):
        why = st.text_input(L("重新打开的理由", "Reason to reopen"))
        if once(st.form_submit_button(L("重新打开", "Reopen"), key=once.key + "_reopen")):
            _do(once, "已重新打开，期限重新计算。", "Reopened with a new deadline.", SC.reopen, reg,
                x, why, me, st_)


# ----------------------------------------------------------------- rule results
def _rate(v) -> str:
    return L("样本不足", "Too few") if v is None else f"{v:.0%}"


def _results(cases: list[dict], simulated: bool) -> None:
    if simulated:
        st.info(L("以下使用模拟的处理记录，只用于演示。", "Simulated handling, for demonstration."))
    m = R.metrics(cases, [*B.RULES, U.RULE])
    t = m["total"]
    a = st.columns(4)
    a[0].metric(L("已处置", "Decided"), f"{t['decided']} / {t['prompts']}")
    a[1].metric(L("误报率", "False alarms"), _rate(t["false_rate"]))
    a[2].metric(L("确认问题率", "Confirmed"), _rate(t["confirmed_rate"]))
    a[3].metric(L("按期处置", "On time"), f"{t['on_time']} / {t['timed']}" if t["timed"] else "—")
    names = {**{r: L(v[0], v[1]) for r, v in B.RULES.items()},
             U.RULE: L(U.RULE_NAME[0], U.RULE_NAME[1])}
    st.dataframe(pd.DataFrame([{
        L("规则", "Rule"): f"{r} {names[r]}", L("提示", "Prompts"): v["prompts"],
        L("未处置", "Open"): v["open"], L("误报", "False alarms"): v["false_alarm"],
        L("已解释", "Explained"): v["explained"], L("确认问题", "Confirmed"): v["confirmed"],
        L("误报率", "False-alarm rate"): _rate(v["false_rate"]),
        L("处置用时中位数（小时）", "Median hours to decide"):
            "" if v["median_hours"] is None else f"{v['median_hours']:.1f}"}
        for r, v in m["rules"].items()]), hide_index=True, width="stretch")
    st.caption(L(f"单条规则处置满 {R.MIN_DECIDED} 件才计算比率：一两件算出的 100% 没有意义。"
                 "误报率只说明已提示的案件，不说明漏报；漏报可参考“模型发现”。",
                 f"A rate needs {R.MIN_DECIDED} decided cases: 100% of one or two says nothing. "
                 f"It covers what was prompted, not what was missed (see Found by the model)."))
    noisy = [r for r, v in m["rules"].items() if v["noisy"]]
    if noisy:
        st.warning(L(f"{'、'.join(noisy)} 的误报率不低于 {R.HIGH_FALSE_RATE:.0%}，建议在“阈值回测”中调整。",
                     f"{', '.join(noisy)}: at least {R.HIGH_FALSE_RATE:.0%} false alarms. Try "
                     f"other parameters."))
    if t["unclassified"]:
        st.caption(L(f"{t['unclassified']} 件在 V4.5 中复核，没有结论分类，未计入比率。",
                     f"{t['unclassified']} reviewed in V4.5 without an outcome: not in the rates."))


# ----------------------------------------------------------------- trying parameters
PARAM_NAMES = {
    "fail_count": ("DS-01 失败次数", "DS-01 failures"),
    "night_start": ("DS-02 夜间开始（时）", "DS-02 night from (h)"),
    "export_multiple": ("DS-03 倍数", "DS-03 multiple"),
    "export_min_rows": ("DS-03 最少行数", "DS-03 minimum rows"),
    "near_cap_low": ("DS-04 贴近上限比例", "DS-04 share of limit"),
    "near_cap_count": ("DS-04 次数", "DS-04 exports"),
    "escalation_hours": ("DS-06 提权后小时数", "DS-06 hours after"),
    "reveal_per_day": ("DS-07 每日查看次数", "DS-07 reveals a day"),
    "night_habit": ("DS-02 几个夜晚算习惯", "DS-02 nights that make a habit"),
    "export_min_count": ("DS-03 没有行数时的最少次数", "DS-03 fewest exports where rows are unknown"),
    "first_export_days": ("DS-10 此前没有导出的天数", "DS-10 days before without an export")}


def _tuning(ctx: dict, events: list[dict], src: str, st_: dict, cases: list[dict],
            known, bad: list[tuple]) -> None:
    st.caption(L("先在当前日志上回测，再保存。减少误报是目的，漏掉已确认的问题是代价，两者一起看。",
                 "Try values on the log shown above before saving. Fewer false alarms is the "
                 "aim; losing a confirmed problem is the price: look at both."))
    cand = _params(ctx, st_)
    if cand is not None:
        st.session_state["ds_candidate"] = cand
    cand = st.session_state.get("ds_candidate")
    if cand:
        r = _of_log(src, "trial", _params_of(st_, cases) + str(sorted(cand.items())),
                    lambda: security.backtest(events, src, st_, cand, cases, known, bad))
        a = st.columns(4)
        a[0].metric(L("提示数", "Prompts"), r["then"], delta=r["then"] - r["now"],
                    delta_color="off")
        a[1].metric(L("新增", "Gained"), len(r["gained"]))
        a[2].metric(L("减少的误报", "False alarms lost"), r["lost_false"])
        a[3].metric(L("漏掉的确认问题", "Confirmed lost"), r["lost_confirmed"])
        if r["lost_confirmed"]:
            st.error(L("这组参数会漏掉已确认的问题，不建议保存。",
                       "These parameters would miss a confirmed problem: not recommended."))
        diff = [(L("新增", "Gained"), f, "") for f in r["gained"]] + [
            (L("减少", "Lost"), f, _outcome(f["outcome"]) or L("未处置", "Undecided"))
            for f in r["lost"]]
        if diff:
            st.dataframe(pd.DataFrame([{
                L("变化", "Change"): w, L("规则", "Rule"): f["rule"], L("用户", "User"): f["user"],
                L("时间", "Time"): _when(f["at"]), L("原结论", "Outcome"): o,
                L("说明", "Detail"): L(f["message"], f["message_en"])} for w, f, o in diff]),
                hide_index=True, width="stretch")
        else:
            st.info(L("在这份日志上，提示没有变化。", "No change on this log."))
    st.markdown(L("**单个参数的敏感性**", "**One parameter at a time**"))
    par = st.selectbox(L("参数", "Parameter"), list(PARAM_NAMES), key="ds_sweep",
                       format_func=lambda p: _t(PARAM_NAMES[p]))
    cur = security.rule_params(st_)[par]
    st.dataframe(pd.DataFrame([{
        L("取值", "Value"): f"{x['value']:g}" + (L("（不使用）", " (not used)")
                                               if not x["value"] and par in B.UNTIL_V61 else "")
        + (L("（当前）", " (now)") if x["value"] == cur else ""),
        L("提示数", "Prompts"): x["prompts"], L("新增", "Gained"): x["gained"],
        L("减少", "Lost"): x["lost"], L("其中误报", "of which false alarms"): x["lost_false"],
        L("其中确认问题", "of which confirmed"): x["lost_confirmed"]}
        for x in _of_log(src, "sweep", _params_of(st_, cases) + par,
                         lambda: security.sweep(events, src, st_, par, cases, known, bad))]),
        hide_index=True, width="stretch")


# ----------------------------------------------------------------- the model
def _model(ctx: dict, events: list[dict], src: str, st_: dict, flags: list[dict],
           cases: list[dict], known) -> None:
    st.caption(L("规则只能发现事先想到的情形。模型逐日统计每个人的操作，看这样的量在本人以往的日子里有多少见，"
                 "越少见得分越高，各项相加后排序：每一项都没有超过阈值、但合在一起少见的日子也会排到前面。"
                 "模型总会排出前几名，不代表有问题；由复核人决定是否建案。",
                 "Rules find what someone thought of. The model counts what each person did in a "
                 "day and asks how rare that much is among their own earlier days; the rarer, the "
                 "higher the score, and the counts are added up. So a day under every threshold "
                 "can still come first when it is rare taken together. There is always a top of "
                 "the list, right or wrong: a reviewer decides what becomes a case."))
    key = (src, len(events), str(events[-1]["at"]) if events else "")
    if st.button(L("运行模型", "Run the model"), type="primary", key="ds_model_run"):
        with st.spinner(L("计算中…", "Working…")):
            st.session_state["ds_model"] = (key, U.score(events, security.rule_params(st_), known))
    have = st.session_state.get("ds_model")
    if not have or have[0] != key:
        return
    r = have[1]
    if r["unjudged"]:
        st.caption(L("历史不足、未排名：", "Too little history, not ranked: ") + "、".join(r["unjudged"]))
    if not r["enough"]:
        st.info(L(f"用户日不足 {U.DEFAULTS['min_rows']} 个，模型没有意义，未运行。",
                  f"Fewer than {U.DEFAULTS['min_rows']} user-days: the model would mean "
                  f"nothing and was not run."))
        return
    top = [x for x in r["days"] if x["top"]]
    ruled = [U.ruled(x, flags) for x in top]
    new = [x for x, by in zip(top, ruled) if not by]
    d = U.DEFAULTS
    st.markdown(L(f"共 {len(r['days']):,} 个用户日，建议先看 {len(top)} 个；其中 {len(new)} 个规则没有提示。",
                  f"{len(r['days']):,} user-days, {len(top)} worth looking at first; the rules did "
                  f"not prompt {len(new)} of them."))
    st.caption(L(f"取得分最高的 {d['top_share']:.0%}，且每周不超过 {d['per_week']} 个。每人最初 {d['min_days']} "
                 f"个有操作的日子没有以往可比，不评分（共 {r['early']:,} 个）。",
                 f"The highest {d['top_share']:.0%}, and no more than {d['per_week']} of one week. "
                 f"A person's first {d['min_days']} active days have nothing to be compared with "
                 f"and are not scored ({r['early']:,} in all)."))
    st.dataframe(pd.DataFrame([{
        "#": x["rank"], L("用户", "User"): x["user"], L("日期", "Day"): str(x["day"]),
        L("异常分", "Score"): x["score"],
        L("规则", "Rules"): "、".join(by) or L("🆕 规则未提示", "🆕 not prompted"),
        L("原因", "Reasons"): L(x["reasons"], x["reasons_en"])} for x, by in zip(top, ruled)]),
        hide_index=True, width="stretch")
    filed = {x["flag_key"] for x in cases}
    todo = {f"{x['user']} · {x['day']}": x for x in new
            if U.as_flag(x, src)["flag_key"] not in filed}
    if todo:
        a, b = st.columns([3, 1], vertical_alignment="bottom")
        pick = a.selectbox(L("建案", "File as a case"), list(todo), key="ds_model_pick")
        once = Once("ds")
        if once(b.button(L("建案", "File"), key=once.key + "_file")) and pick in todo:
            _do(once, "已建案，见“提示与案件”。", "Filed: see Prompts & cases.", SC.file,
                ctx["reg"], U.as_flag(todo[pick], src), ctx["username"], st_)


# ----------------------------------------------------------------- the report
def _report(ctx: dict, res: dict, cases: list[dict], src: str, st_: dict, day: dt.date,
            simulated: bool) -> None:
    a = st.columns(2)
    start = a[0].date_input(L("开始日期", "From"), day - dt.timedelta(days=29),
                            key=f"ds_rep_from_{src}_{simulated}")
    end = a[1].date_input(L("结束日期", "To"), day, key=f"ds_rep_to_{src}_{simulated}")
    if end < start:
        st.error(L("结束日期早于开始日期。", "The end is before the start."))
        return
    fig = security.period_figures(cases, start, end)
    st.dataframe(pd.DataFrame([{L("项目", "Item"): L(zh, en), L("数量", "Number"): fig[k]}
                               for k, zh, en in security.FIGURES]), hide_index=True,
                 height="content")
    st.markdown(L("**摘要（可直接粘贴）**", "**Summary (Chinese, to paste)**"))
    st.code(security.summary_text(fig, start, end, simulated), language=None, wrap_lines=True)

    def make() -> tuple[bytes, int]:
        data = security.ops_report(ctx["reg"], res, cases, src, st_, start, end, simulated)
        return data, security.workbook_rows(data)
    pages_exports.export_box(ctx, "ops", L("运营报告（.xlsx）", "The report (.xlsx)"), "数据安全运营报告",
                             f"AuditScope_risk_report_{start}_{end}.xlsx", make,
                             about=(src, simulated, start, end), eng=None)


KINDS = {"export": ("导出、拷贝或外发", "Export, copy or sending out"), "login": ("登录", "Sign-in"),
         "login_failed": ("登录失败", "Failed sign-in"), "view": ("查看", "View"),
         "reveal": ("查看完整号码", "Full number revealed")}
ORDERS = {"mdy": ("月/日/年", "month/day/year"), "dmy": ("日/月/年", "day/month/year")}


def _file_source(tz: str):
    """The events of an uploaded log. V6.2: read once, not again at every click."""
    up = st.file_uploader(L("日志文件（CSV / Excel）", "Log file (CSV / Excel)"),
                          type=["csv", "xlsx", "xls"], key="ds_file")
    if not up:
        st.session_state.pop("ds_log", None)
        st.caption(L("需要至少三列：时间、用户、操作。有行数时按行数判断导出量，没有时按次数；有单次上限时还能判断是否"
                     "贴近上限。可下载演示日志试用。",
                     "At least three columns: time, user, event. How much was exported is judged "
                     "by rows where the log gives them, else by the number of exports; with the "
                     "row limit also exports just under it. Try the demo log."))
        return None
    log = st.session_state.get("ds_log") or {}
    if log.get("id") != up.file_id:
        try:
            log = {"id": up.file_id, "df": security.read_log_file(up.getvalue(), up.name)}
        except Exception as e:                       # noqa: BLE001 - shown to the user
            st.error(L(f"无法读取：{e}", f"Cannot read it: {e}"))
            return None
        st.session_state["ds_log"] = log
    df = log["df"]
    sug = security.suggest_columns(df)
    cols = ["—"] + list(df.columns)
    mapping = {}
    grid = st.columns(4)
    for i, (f, (zh, en, _p, req)) in enumerate(security.FIELDS.items()):
        cur = sug.get(f)
        pick = grid[i % 4].selectbox(L(zh, en) + (" *" if req else ""), cols,
                                     index=cols.index(cur) if cur in cols else 0,
                                     key=f"ds_map_{f}")
        mapping[f] = None if pick == "—" else pick
    every = None
    if not mapping["kind"]:
        every = st.selectbox(
            L("没有“操作”列：每一行都是", "No column for the event: every row is"), list(KINDS), None,
            format_func=lambda k: _t(KINDS[k]), key="ds_every",
            help=L("有些日志一份只记一种操作，例如 U 盘拷贝记录。",
                   "Some logs hold one kind of event only, such as a list of files copied to "
                   "drives."))
    order, names = log.get("order"), log.get("names") or {}      # chosen below, for this file
    key = (up.file_id, *mapping.values(), tz, every, order, *sorted(names.items()))
    if log.get("key") != key:
        try:
            log["events"], log["info"] = security.file_events(df, mapping, tz, every, order, names)
        except ValueError as e:
            st.warning(str(e))
            return None
        log["key"] = key
    events, info = log["events"], log["info"]
    if info["order"]:
        want = st.radio(L("日期的写法", "Dates are written"), list(ORDERS),
                        list(ORDERS).index(info["order"]), horizontal=True,
                        format_func=lambda k: _t(ORDERS[k]), key=f"ds_order_{up.file_id}",
                        help=None if info["sure"] else L(
                            "从日志本身看不出来，请确认。", "The log itself does not tell: please check."))
        if want != info["order"]:
            log["order"] = want
            st.rerun()
    if info["unknown"]:
        want = _unknown_names(info, up.file_id, mapping["kind"])
        if want != names:
            log["names"] = want
            st.rerun()
    st.caption(L(f"读取 {len(events):,} 条，跳过 {info['skipped']} 条（没有有效的时间，或用户为空）；操作类型：",
                 f"{len(events):,} events read, {info['skipped']} skipped (no valid time or user); "
                 f"event kinds: ") + "、".join(f"{k} {v}" for k, v in sorted(info["kinds"].items()))
               + (L(f"。{info['zoned']:,} 条的时间带时区，已换算为 {tz}",
                    f". {info['zoned']:,} times had a zone and were converted to {tz}")
                  if info["zoned"] else ""))
    return events


def _unknown_names(info: dict, file_id: str, column: str) -> dict[str, str]:
    """V6.2: names of events that say nothing to this program were counted as "other" and lost."""
    names, out = list(info["unknown"].items()), {}
    n = sum(info["unknown"].values())
    with st.expander(L(f"没有认出的操作名称：{len(names):,} 种，{n:,} 条",
                       f"Event names not recognised: {len(names):,}, in {n:,} rows"),
                     expanded=not info["kinds"].keys() & {"export", "reveal"}):
        st.caption(L("指定它们算哪一种操作，规则才能用上；不指定的只说明这个人当天有操作。",
                     "Say what they are, or the rules cannot use them: a name left out only shows "
                     "that the person was active."))
        grid = st.columns(3)
        for i, (name, k) in enumerate(names[:12]):
            kind = grid[i % 3].selectbox(
                literal(" ".join(name.split())[:60]) + L(f"（{k:,} 条）", f" ({k:,})"),
                list(KINDS), None,
                format_func=lambda v: _t(KINDS[v]), key=f"ds_name_{file_id}_{column}_{name}",
                placeholder=L("不使用", "Not used"))
            if kind:
                out[name] = kind
        if len(names) > 12:
            st.caption(L(f"只列出最多的 12 种，另有 {len(names) - 12:,} 种。种类很多时，“操作”可能选错了列。",
                         f"The 12 most frequent are listed, {len(names) - 12:,} are not. So many "
                         f"may mean that the wrong column was chosen for the event."))
    return out


def _params_of(st_: dict, cases: list[dict] = ()) -> str:
    """What prompts depend on besides the log, and with cases, what has been decided about them."""
    return str((sorted(security.rule_params(st_).items()),
                [(x["flag_key"], x.get("outcome")) for x in cases if x.get("outcome")]))


def _of_log(src: str, what: str, key: str, make):
    """What was worked out from an imported log is kept until something it depends on changes
    (V6.2): a company's log has a million rows, and every click asks for all of this."""
    log = st.session_state.get("ds_log") if src == "file" else None
    if not log:
        return make()
    kept, key = log.setdefault("kept", {}), (log["key"], key)
    if what not in kept or kept[what][0] != key:
        kept[what] = key, make()
    return kept[what][1]


def _params(ctx: dict, st_: dict) -> dict | None:
    """The parameter form. Returns the values to try, None unless a trial was asked for."""
    p = security.rule_params(st_)
    with st.form("ds_params"):
        st.markdown(L("**规则参数**（示例参数，不是标准；复核人可回测，管理员可保存）",
                      "**Rule parameters** (examples, not a standard; reviewers can try them, "
                      "an Admin can save them)"))
        a = st.columns(3)
        cap = a[0].number_input(L("单次导出上限（行）", "Rows per export"), 100, 1_000_000,
                                int(st_["export_cap"]), step=1000)
        tz = a[1].selectbox(L("时区", "Time zone"), TIMEZONES,
                            index=TIMEZONES.index(st_["timezone"]) if st_["timezone"] in TIMEZONES
                            else 0)
        new = dict(p)
        new["fail_count"] = a[2].number_input("DS-01 " + L("失败次数", "failures"), 2, 50,
                                              int(p["fail_count"]))
        b = st.columns(3)
        new["night_start"] = b[0].number_input("DS-02 " + L("夜间开始（时）", "night from (h)"),
                                               0, 23, int(p["night_start"]))
        new["night_end"] = b[1].number_input("DS-02 " + L("夜间结束（时）", "night until (h)"),
                                             0, 23, int(p["night_end"]))
        new["export_multiple"] = b[2].number_input("DS-03 " + L("倍数", "multiple"), 1.5, 20.0,
                                                   float(p["export_multiple"]), step=0.5)
        d = st.columns(3)
        new["export_min_rows"] = d[0].number_input("DS-03 " + L("最少行数", "minimum rows"),
                                                   100, 1_000_000, int(p["export_min_rows"]),
                                                   step=500)
        new["near_cap_low"] = d[1].number_input("DS-04 " + L("贴近上限比例", "share of limit"),
                                                0.5, 0.99, float(p["near_cap_low"]), step=0.01)
        new["reveal_per_day"] = d[2].number_input("DS-07 " + L("每日查看次数", "reveals a day"),
                                                  1, 500, int(p["reveal_per_day"]))
        q = st.columns(3)
        off = L("0 = 不使用", "0 = not used")
        new["night_habit"] = q[0].number_input(
            _t(PARAM_NAMES["night_habit"]), 0, 60, int(p["night_habit"]), help=off + L(
                "。本人 60 天内已有这么多个夜晚导出过、且这一晚的量与平时相当，就不再提示；"
                "被确认为问题的夜晚不算。", ". Not prompted when this person exported on so many "
                "nights within 60 days, and no more than usual. Nights confirmed as a problem "
                "do not count."))
        new["export_min_count"] = q[1].number_input(
            _t(PARAM_NAMES["export_min_count"]), 0, 500, int(p["export_min_count"]), help=off + L(
                "。日志没有给出行数的导出，按每天的次数与本人平时比较。",
                ". Exports without a row count in the log are compared by their number a day."))
        new["first_export_days"] = q[2].number_input(
            _t(PARAM_NAMES["first_export_days"]), 0, 365, int(p["first_export_days"]),
            help=off + L("。在这么多个日子里有操作、却从没有导出过的人，第一次导出时提示。",
                         ". Prompts the first export of somebody who worked on so many days "
                         "without any."))
        new["peer_fallback"] = st.checkbox(
            L("DS-03：本人历史不足时与其他用户比较（演示中会把正常的大量导出者误报）",
              "DS-03: compare with colleagues when a user has too little history (flags "
              "heavy but normal exporters in the demo)"), value=bool(p["peer_fallback"]))
        n = st.columns(4)
        new["near_cap_count"] = n[0].number_input("DS-04 " + L("次数", "exports"), 2, 20,
                                                  int(p["near_cap_count"]))
        sla = {s: int(n[i + 1].number_input(
            L(f"处理期限·{_t(SEV[s])}（工作日）", f"Days to decide, {_t(SEV[s])}"), 1, 60,
            int(st_["case_sla_days"][s]))) for i, s in enumerate(("High", "Medium", "Low"))}
        go, keep = st.columns(2)
        trial = go.form_submit_button(L("回测这些参数", "Try these values"), type="primary")
        once = Once("ds")
        if once(keep.form_submit_button(L("保存参数", "Save"), disabled=not ctx["can_admin"],
                                        key=once.key + "_params")):
            st.session_state.pop("ds_candidate", None)
            me = ctx["username"]
            if sla != st_["case_sla_days"]:
                ctx["reg"].set_security_setting("case_sla_days", sla, me)
            if int(cap) != st_["export_cap"]:
                ctx["reg"].set_security_setting("export_cap", int(cap), me)
            if tz != st_["timezone"]:
                ctx["reg"].set_security_setting("timezone", tz, me)
            changed = {k: v for k, v in new.items() if v != B.DEFAULTS.get(k)}
            if changed != (st_.get("rule_params") or {}):
                ctx["reg"].set_security_setting("rule_params", changed, me)
            once.say("✅ 参数已保存。", "✅ Parameters saved.", "toast")
            once.done()
    return new if trial else None
