"""
pages_access.py - Who may open which engagement, on screen (V5.7)
=================================================================
The rules are in access.py. Here:

  status        sidebar: the role in the open engagement, if it differs from
                the account's, and until when; an emergency access, and
                ending it. Looks again every half minute, so that a right
                taken away closes the engagement without a click
  closed        says that the access to the engagement that was open has ended
  nothing_open  for an account that is a member of no engagement
  log_note      above the access log: whose rows are shown; event_label: what
                a row of it is called on screen
  members_tab   module 14: members, adding, changing, removing, emergency access
  review_tab    module 15: the periodic review, and the table against the log
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

import access
import pages_exports
import pages_sealing
import registry
import security_cases as SC
from pages_cn import L, Once, pick_record
from screen import literal

ROLE = {"Preparer": ("编制人", "Preparer"), "Reviewer": ("复核人", "Reviewer"),
        "Admin": ("管理员", "Admin")}
EVENTS = {   # as the signed log has it: how the Chinese pages show it
    "sign-in": "登录", "failed sign-in": "登录失败", "sign-out": "退出",
    "signed out": "被系统退出", "view": "打开模块", "export": "导出", "reveal": "查看完整号码",
    "user created": "新建账号", "role changed": "修改账号角色", "user activated": "启用账号",
    "user deactivated": "停用账号", "password reset": "重置密码",
    "engagement created": "新建项目", "engagement registered": "登记已有项目",
    "engagement renamed": "项目改名", "engagement archived": "归档项目",
    "engagement active": "恢复项目", "access carried over": "沿用原有的项目权限",
    "member added": "添加成员", "member changed": "修改成员权限", "member removed": "移除成员",
    "emergency access": "临时进入", "emergency access ended": "结束临时进入",
    "access reviewed": "复核项目权限", "security setting changed": "修改安全设置",
    "data protected": "加密已有数据", "key created": "新建密钥", "check-out released": "释放签出",
    "workspace published": "发布到团队文件夹", "agent run": "运行智能体",
    "password confirmed": "输错后确认了密码", "sign-in refused": "拒绝登录（账号与日志不符）",
    "account carried over": "沿用原有的账号", "account confirmed": "核对并确认账号",
    "row restored": "补记缺失的日志",
    "password changed": "修改自己的密码", "personal key created": "生成个人钥匙",
    "encryption on": "开启项目文件加密", "recovery key replaced": "更换恢复密钥",
    "recovery key used": "使用恢复密钥发放", "opened with the recovery key": "用恢复密钥打开项目",
    "file encrypted": "加密项目文件", "older file continued": "在较旧的文件上继续",
    "readable file accepted": "接受没有加密的文件",
    "file key replaced": "更换项目文件的钥匙", "key given": "发放项目钥匙",
    "case opened": "建案", "case assigned": "指派案件", "case decided": "处理案件",
    "case action done": "整改完成", "case action rejected": "整改未通过", "case closed": "结案",
    "case reopened": "重新打开案件", "file traced": "溯源文件",
    "leak reported": "登记文件外流", "incident step": "处置外流事件",
    "security self-test": "运行攻击自测"}
ENDED = {"changed": ("已修改", "Changed"), "expired": ("到期", "Expired"),
         "review": ("定期复核时移除", "Removed in a review"), "left": ("提前结束", "Ended early"),
         "became a member": ("已成为成员", "Became a member"),
         "not in the log": ("日志中没有这次授权", "Not in the log")}


def _t(pair) -> str:
    return L(pair[0], pair[1])


def _role(r: str) -> str:
    return _t(ROLE.get(r, (r, r)))


def _person(name: str, username: str, role: str) -> str:
    return L(f"{name}（{username}，{_role(role)}）", f"{name} ({username}, {_role(role)})")


def _day(at: str | None, tz: str, empty: str = "") -> str:
    return f"{access.local(at, tz):%Y-%m-%d %H:%M}" if at else empty


def _by(who: str | None) -> str:
    return L("系统", "system") if who == "system" else who or ""


def _hints(r: dict) -> str:
    return "；".join(_t(access.HINTS[h]) for h in r["hints"])


# ----------------------------------------------------------------- around the pages
def status(reg, user: dict, row: dict, waits: str, keep_up) -> None:
    """V5.8: waits: who needs this person to hand out the engagement's key. keep_up: called every
    half minute; its file is closed to somebody who has been removed soon after, too."""
    tz = reg.security_settings()["timezone"]
    until = access.local(row["until"], tz)
    if row["kind"] == "emergency":
        st.warning(L(f"**临时进入（只读）**  \n至 {until:%m-%d %H:%M}",
                     f"**Emergency access (read-only)**  \nuntil {until:%m-%d %H:%M}"),
                   icon=":material/timer:")
        once = Once("access.leave")
        if once(st.button(L("结束临时进入", "End it now"), key=once.key + "_leave",
                          width="stretch")):
            access.leave(reg, row["eng_key"], row["username"])
            once.done()
        once.said()
    else:
        says = []
        if row["rights"] != registry.project_role(user["role"]):
            says.append(L("本项目角色：", "Role here: ") + _role(row["rights"]))
        if until:
            says.append(L(f"权限至 {until:%Y-%m-%d}", f"Access until {until:%Y-%m-%d}"))
        with st.container():                   # always there: what is below keeps its place
            if says:
                st.caption(" · ".join(says))
            if waits:
                st.warning(L(f"{waits} 在等项目钥匙：请在“14 系统管理”的“项目成员”中核对并发放。",
                             f"Waiting for the engagement's key: {waits}. Hand it out under "
                             f"'Members' on '14 Administration'."), icon=":material/key:")
    _watch(reg, row, keep_up)


@st.fragment(run_every="30s")
def _watch(reg, row: dict, keep_up) -> None:
    now = access.mine(reg, row["username"]).get(row["eng_key"])
    if now is None or (now["rights"], now["until"]) != (row["rights"], row["until"]):
        st.rerun()
    keep_up()


def closed(reg, eng_key: int) -> None:
    name = next((e["name"] for e in reg.list_engagements(include_archived=True)
                 if e["eng_key"] == eng_key), eng_key)
    once = Once("access")
    once.say(f"你对“{name}”的访问权限已结束，该项目已关闭。",
             f"Your access to {name} has ended and it was closed.", "warning")
    once.noted()


def messages() -> None:
    Once("access").said()


def nothing_open(ctx: dict) -> None:
    able = ctx["reg"].proved()
    admins = "、".join(u["display_name"] for u in ctx["reg"].list_users()
                      if able[u["username"]] == ("Admin", True))
    if ctx["can_admin"]:
        st.info(L("你目前不是任何进行中项目的成员，所以没有打开项目。在“14 系统管理”的“项目成员”中可以管理各项目的"
                  "成员；需要查看某个项目的内容时，请其他管理员或该项目的复核人把你加入，紧急时使用“临时进入”。",
                  "You are a member of no active engagement, so none is open. Members are managed "
                  "under 'Members' on '14 Administration'. To see an engagement, ask another "
                  "administrator or one of its reviewers to add you; in an emergency use "
                  "'Emergency access'."), icon=":material/lock:")
    else:
        st.info(L(f"你目前不是任何进行中项目的成员，所以没有打开项目。请联系项目的复核人或管理员（{admins}）"
                  "把你加入；也可以在“14 系统管理”中新建项目。",
                  f"You are a member of no active engagement, so none is open. Ask a reviewer of "
                  f"the engagement or an administrator ({admins}) to add you, or create one on "
                  f"'14 Administration'."), icon=":material/lock:")


def log_note(role: str, rows: list[dict]) -> None:
    if role == "Reviewer":
        st.caption(L("这里显示你自己的操作、你参与的项目的操作，以及登录、账号等不属于任何项目的记录；"
                     "其他项目的记录只有管理员能看。",
                     "Shown: what you did, what happened in your engagements, and what belongs to "
                     "none, such as sign-ins and accounts. Only an administrator sees the rest."))
    elif role != "Admin":
        st.caption(L("这里只显示你自己的操作。", "Shown: what you did yourself."))
    if any((r["username"] or "").startswith("?") for r in rows):
        st.caption(L("以“?”开头的用户名：登录时输入的名称不属于任何账户。这里不显示原文，因为它可能是误填在用户名一栏的"
                     "密码；标记相同，输入的就是同一个名称。",
                     "Usernames that begin with '?': somebody tried to sign in with a name that no "
                     "account has. What was typed is not kept, for it may be a password in the "
                     "wrong field; the same mark stands for the same name."))
    if any((r["object"] or "").startswith("#") for r in rows):
        st.caption(L("“对象”中以“#”开头的 8 位字符，是当时那条密码记录的指纹（不是密码，也推不出密码）。下次登录时对不上，"
                     "就说明有人绕过系统换过密码。",
                     "Objects that begin with '#': a fingerprint of the password record at that "
                     "time. It is not the password and does not lead to it. If it does not fit at "
                     "the next sign-in, somebody has put in another password past the program."))
    if any(r["event"] == registry.RESTORED for r in rows):
        st.caption(L("“补记缺失的日志”：这些记录曾从日志中消失（被人删掉、换回了旧的备份，或两台电脑同时保存只留下一份），由"
                     "一台见过它们的电脑自动补上，说明中是原来的编号、时间、用户和内容。补记只作为证据，不会恢复当时给出的权限；"
                     "停用、降低和移除照样有效。",
                     "'row restored': these rows had disappeared from the log (deleted, an older "
                     "backup put back, or two computers saved at once and one file was kept). A "
                     "computer that had seen them added them again, with their number, time, user "
                     "and contents. They are evidence and give no right back; what they ended or "
                     "lowered stays so."))


def past_note(reg, admin: str | None = None) -> None:
    """V6.1: what somebody has changed in the registry with another tool. admin: who is signed in,
    if an administrator: they can confirm the accounts that are right."""
    log = reg.verify_log()
    past, names = access.past_the_program(reg, log), access.to_confirm(reg, log)
    once = Once("vouch")
    with st.container():
        if past:
            st.error("\n".join([L("以下账号或设置与操作日志对不上，可能有人绕过系统修改了数据库：",
                                  "These accounts or settings do not agree with the log. Somebody "
                                  "may have changed the database outside the program:"), "",
                                *(f"- {literal(L(*x))}" for x in past),
                                *(["", L("账号和设置由管理员处理，请转告他们。",
                                         "Administrators look after accounts and settings: "
                                         "please tell them.")] if not admin else [])]))
        if admin and names:
            with st.form(once.key):
                a = st.columns([3, 1], vertical_alignment="bottom")
                who = a[0].multiselect(
                    L("核对过、现在的角色和状态正确的账号",
                      "Accounts whose role and status you have checked and found right"),
                    list(names), format_func=lambda u: f"{u} · {L(*access.as_words(names[u]))}",
                    placeholder=L("请选择", "Choose"))
                if once(a[1].form_submit_button(L("确认", "Confirm"), width="stretch")):
                    try:
                        reg.confirm_accounts(who, admin)
                        once.done(f"已确认 {len(who)} 个账号，并记入操作日志。",
                                  f"{len(who)} accounts confirmed, with a row in the log.")
                    except ValueError as e:
                        st.error(L(str(e), getattr(e, "en", str(e))))
    once.said()


def event_label(event: str) -> str:
    return L(EVENTS.get(event, event), event)


# ----------------------------------------------------------------- module 14: members
def members_tab(ctx: dict, engagements: list[dict]) -> None:
    reg, me = ctx["reg"], ctx["username"]
    st.caption(L("只有项目成员能打开项目。账号角色决定一个人最多能做什么，项目角色决定在这个项目中能做什么，"
                 "两者以较低的为准。每一步都记入操作日志；自己的权限由其他人办理。",
                 "Only its members can open an engagement. The account's role says what a person "
                 "may do at most, the role here what they may do in this engagement; the lower "
                 "of the two counts. Every step is logged, and nobody decides on their own "
                 "access."))
    if not engagements:
        st.info(L("没有可以显示的项目。", "There is no engagement to show."))
        return
    tz = reg.security_settings()["timezone"]
    names = {e["eng_key"]: e["name"] for e in engagements}
    if ctx["eng_key"] in names:
        st.session_state.setdefault("mem_eng", ctx["eng_key"])
    k = pick_record(st, L("审计项目", "Engagement"), names, "mem_eng")
    rows = access.members(reg, k)
    keys = pages_sealing.state(ctx, k)
    _table(rows, tz, keys)
    pages_sealing.members_keys(ctx, k, keys, rows)
    if k in access.manages(reg, me):
        alone = access.alone(reg, k, me)
        _add(ctx, k, rows, tz, alone)
        _edit(ctx, k, rows, tz, alone)
    else:
        st.caption(L("只有管理员和本项目的复核人可以添加、修改或移除成员。",
                     "Only an administrator or a reviewer of this engagement can add, change or "
                     "remove members."))
    if ctx["can_admin"] and me not in {r["username"] for r in rows} and next(
            e["status"] for e in engagements if e["eng_key"] == k) == "Active":
        _enter(ctx, k, keys)
    old = access.former(reg, k)
    if old:
        with st.expander(L(f"以前的权限（{len(old)}）", f"Access that has ended ({len(old)})")):
            st.dataframe(pd.DataFrame([{
                L("用户", "User"): r["username"], L("项目角色", "Role here"): _role(r["role"]),
                L("来源", "How"): _t(access.KINDS[r["kind"]]),
                L("理由", "Reason"): r["reason"] or "", L("授权人", "Given by"): _by(r["granted_by"]),
                L("开始", "From"): _day(r["granted_at"], tz),
                L("结束", "Until"): _day(r["ended_at"], tz),
                L("结束原因", "Why it ended"): _t(ENDED.get(r["end_reason"],
                                                        (r["end_reason"], r["end_reason"]))),
                L("结束人", "Ended by"): _by(r["ended_by"])} for r in old]),
                hide_index=True, width="stretch")


def _table(rows: list[dict], tz: str, keys: dict | None) -> None:
    if not rows:
        st.info(L("这个项目现在没有成员，任何人都不能打开。", "This engagement has no member: nobody "
                                                      "can open it."))
        return
    st.dataframe(pd.DataFrame([{
        L("姓名", "Name"): r["display_name"], L("用户名", "Username"): r["username"],
        L("项目角色", "Role here"): _role(r["role"]) + (
            L("（日志中没有，不能打开）", " (not in the log: closed to them)") if not r["log"] else
            "" if r["rights"] == r["role"] else L("（按编制人）", " (counts as Preparer)")),
        L("来源", "How"): _t(access.KINDS[r["kind"]]) + (
            "" if r["active"] else L("（账号已停用）", " (account deactivated)")),
        **({L("钥匙", "Key"): pages_sealing.label(keys, r)} if keys else {}),
        L("理由", "Reason"): r["reason"] or "", L("授权人", "Given by"): _by(r["granted_by"]),
        L("授权时间", "Given"): _day(r["granted_at"], tz),
        L("到期", "Until"): _day(r["until"], tz, L("长期", "No end")),
        L("最近打开", "Last opened"): _day(r["used"], tz, L("从未", "Never"))} for r in rows]),
        hide_index=True, width="stretch")


def _add(ctx: dict, k: int, rows: list[dict], tz: str, alone: bool) -> None:
    reg, me = ctx["reg"], ctx["username"]
    have = {r["username"] for r in rows if r["kind"] != "emergency" and r["log"]}
    able = reg.proved()
    people = {u["username"]: _person(u["display_name"], u["username"], able[u["username"]][0])
              for u in reg.list_users() if able[u["username"]][1] and u["username"] not in have
              and (alone or u["username"] != me)}
    once = Once("mem.add")
    st.markdown(L("**添加成员**", "**Add a member**"))
    if not people:
        st.caption(L("没有可以添加的账号：在用的账号都已是成员，或者只剩你自己。新账号在“用户”中创建。",
                     "No account to add: every active one is a member, or only you are left. New "
                     "accounts are created under 'Users'."))
    else:
        with st.form(f"{once.key}_add_{k}"):
            a = st.columns([3, 2, 2])
            who = a[0].selectbox(L("要添加的用户", "User to add"), list(people),
                                 format_func=people.get)
            role = a[1].selectbox(L("项目角色", "Role here"), access.PROJECT_ROLES,
                                  format_func=_role)
            until = a[2].date_input(L("到期日（可不填）", "Last day (optional)"), value=None)
            why = st.text_input(L("授权理由", "Reason"), placeholder=L(
                "例如：项目组成员，负责收入循环", "e.g. team member, works on revenue"))
            if once(st.form_submit_button(L("添加成员", "Add member"), type="primary")):
                box, shared = ctx["box"](k), reg.engagement_path(k)
                try:
                    access.add(reg, k, who, role, why, me, access.last_moment(until, tz))
                    zh, en = pages_sealing.ADDED[
                        pages_sealing.after_adding(box, shared, who) if ctx["team"] else None]
                    ctx["renew"](box)
                    once.done(zh.format(who), en.format(who))
                except ValueError as e:
                    st.error(str(e))
        if me in people:
            st.caption(L("没有其他管理员或本项目的复核人，所以你可以把自己加入；这一步会作为行为提示留下记录（DS-08）。",
                         "There is no other administrator and no reviewer here, so you can add "
                         "yourself. It is prompted for a look by somebody else (DS-08)."))
    once.said(corner=True)               # the table above grows by a line


def _edit(ctx: dict, k: int, rows: list[dict], tz: str, alone: bool) -> None:
    reg, me = ctx["reg"], ctx["username"]
    able = {r["username"]: r for r in rows if r["kind"] != "emergency"}
    once = Once("mem.edit")
    if able:
        with st.container(border=True):
            who = pick_record(st, L("修改或移除成员", "Change or remove a member"),
                              {u: _person(r["display_name"], u, r["role"])
                               for u, r in able.items()}, "mem_who")
            r, fixed = able[who], who == me and not alone
            with st.form(f"{once.key}_edit_{r['member_id']}", border=False):
                a = st.columns([2, 2, 4])
                role = a[0].selectbox(L("项目角色", "Role here"), access.PROJECT_ROLES,
                                      index=access.PROJECT_ROLES.index(r["role"])
                                      if r["role"] in access.PROJECT_ROLES else 0,
                                      format_func=_role, disabled=fixed)
                now = access.local(r["until"], tz)
                until = a[1].date_input(L("到期日（可不填）", "Last day (optional)"),
                                        value=now and now.date(), disabled=fixed)
                why = a[2].text_input(L("理由", "Reason"), placeholder=L(
                    "例如：已转到其他项目", "e.g. moved to another engagement"))
                b = st.columns(2)
                save = b[0].form_submit_button(L("保存修改", "Save the change"), disabled=fixed)
                drop = b[1].form_submit_button(
                    L("退出项目", "Leave the engagement") if who == me else
                    L("移除", "Remove"))
            if fixed:
                st.caption(L("自己的角色和期限由其他人修改；你可以退出项目。",
                             "Somebody else changes your own role and last day; you can leave."))
            if once(save):
                try:
                    access.change(reg, k, who, role, why, me, access.last_moment(until, tz))
                    once.done(f"已修改 {who} 的权限。", f"The access of {who} was changed.")
                except ValueError as e:
                    st.error(str(e))
            if once(drop):
                box = ctx["box"](k)
                try:
                    access.remove(reg, k, who, why, me)
                    ctx["renew"](box)
                    if who == me:
                        once.done("你已退出该项目，不能再打开它。",
                                  "You have left the engagement and can no longer open it.")
                    else:
                        once.done(f"已移除 {who}：对方下一次操作或半分钟内即不能再打开本项目。",
                                  f"{who} removed: the engagement closes for them at their next "
                                  f"click, or within half a minute.")
                except ValueError as e:
                    st.error(str(e))
    once.said(corner=True)               # the form to add somebody may come in above


def _enter(ctx: dict, k: int, keys: dict | None) -> None:
    once = Once("access.enter")
    with st.expander(L("🚨 临时进入（管理员）", "🚨 Emergency access (administrator)")):
        st.caption(L("你不是这个项目的成员。确有需要时可以临时进入：只读，到时自动关闭；理由、打开的模块和导出都会记录，"
                     "并作为行为提示（DS-08）由其他人核对。",
                     "You are no member of this engagement. If you must, you can enter for a few "
                     "hours: read-only, and it closes by itself. The reason, the modules opened "
                     "and every export are logged and prompted for a look by somebody else "
                     "(DS-08)."))
        if keys and keys["sealed"]:
            st.caption(pages_sealing.entering(keys["sealed"]))
        with st.form(f"{once.key}_enter_{k}", border=False):
            a = st.columns([4, 1])
            why = a[0].text_input(L("理由", "Reason"), placeholder=L(
                "例如：项目组报告数据打不开，核对数据库状态",
                "e.g. the team cannot open its data; look at the database"))
            hours = a[1].number_input(L("时长（小时）", "Hours"), *access.HOURS, 4)
            if once(st.form_submit_button(L("临时进入", "Enter"))):
                try:
                    access.enter(ctx["reg"], k, why, int(hours), ctx["username"])
                    once.done(choose=("eng_key", k))
                except ValueError as e:
                    st.error(str(e))
    once.said()


# ----------------------------------------------------------------- module 15: the review
def review_tab(ctx: dict) -> None:
    reg, me = ctx["reg"], ctx["username"]
    st_ = reg.security_settings()
    tz = st_["timezone"]
    log = reg.verify_log()
    rows, odd = access.listing(reg, st_, me, log), access.verify(reg)
    due = [r for r in rows if r["state"] == "due" and r["username"] != me]
    m = st.columns(3)
    m[0].metric(L("待你复核的权限", "Access for you to review"), len(due))
    m[1].metric(L("你可以管理的成员权限", "Access you manage"), len(rows))
    m[2].metric(L("成员表与操作日志", "Members against the log"),
                L("❌ 不一致", "❌ Differ") if odd else L("✅ 一致", "✅ Match"),
                help=L("每次授权和移除都有一条签名的日志。绕过系统直接改数据库，会在这里显示出来。",
                       "Every access given or ended has a signed log row. Access written straight "
                       "into the database shows up here."))
    if odd:
        def says(x):
            return L("没有", "None") if x is None else _role(x[0]) + (
                L(f"，至 {_day(x[1], tz)}", f", until {_day(x[1], tz)}") if x[1] else "")

        st.error(L("以下权限与操作日志不一致，可能有人绕过系统修改了数据库：",
                   "This access differs from the log. Somebody may have changed the database "
                   "outside the program:"))
        st.dataframe(pd.DataFrame([{
            L("项目编号", "Engagement"): x["eng_key"], L("用户", "User"): x["username"],
            L("成员表", "Members table"): says(x["table"]),
            L("操作日志", "Access log"): says(x["log"])} for x in odd]),
            hide_index=True, width="stretch")
        st.caption(L("系统按较低的一方执行：日志中没有的授权打不开项目。确认对方应当参与的，请在“14 系统管理”的“项目成员”中"
                     "重新添加或修改；不应当的，请移除。",
                     "The lower of the two counts: what the log does not know opens nothing. If "
                     "somebody should be a member, add or change them again under 'Members' on "
                     "'14 Administration'; if not, remove them."))
    past_note(reg, me if ctx["can_admin"] else None)
    if any("altered" in r["hints"] for r in rows):
        st.warning(L("操作日志被改动过（见“操作日志”），被删掉的可能正是某个人离开项目的记录。在那之前得到的权限请逐人重新确认。",
                     "The access log was altered (see 'Access log'): the row on somebody leaving "
                     "may have been cut out. Confirm the access given before that once more, "
                     "person by person."))
    st.caption(L(f"每项权限至少每 {st_['access_review_days']} 天由本人以外的人确认一次；超过 "
                 f"{st_['unused_access_days']} 天没有打开的会提示。天数是示例，不是规定。依据：《会计师事务所"
                 "数据安全管理暂行办法》（财会〔2024〕6号）第七条要求按最小授权原则设置权限并定期复核；"
                 "办法没有规定间隔。",
                 f"Somebody other than the person confirms each access at least every "
                 f"{st_['access_review_days']} days; what was not opened for "
                 f"{st_['unused_access_days']} days is pointed out. The numbers are examples. "
                 f"Art. 7 of the PRC Interim Measures for data security at accounting firms "
                 f"(财会〔2024〕6号) asks for least privilege and a periodic review; it sets no "
                 f"interval."))
    if not rows:
        st.info(L("没有需要你复核的项目权限。", "There is no access for you to review."))
    else:
        _review(ctx, rows, tz)
        pages_exports.export_box(
            ctx, "access", L("权限清单（.xlsx）", "The list of access (.xlsx)"), "项目权限清单",
            f"AuditScope_access_list_{SC.today(tz)}.xlsx",
            lambda: (access.report(rows, tz), len(rows)), eng=None)
    if ctx["can_admin"]:
        _days(ctx, st_)


def _review(ctx: dict, rows: list[dict], tz: str) -> None:
    reg, me = ctx["reg"], ctx["username"]
    todo = {k: sum(r["eng_key"] == k and r["state"] == "due" and r["username"] != me for r in rows)
            for k in dict.fromkeys(r["eng_key"] for r in rows)}
    name = {r["eng_key"]: r["engagement"] for r in rows}
    k = pick_record(st, L("审计项目", "Engagement"), {
        x: name[x] + (L(f"（待复核 {n}）", f" ({n} to review)") if n else "")
        for x, n in sorted(todo.items(), key=lambda t: (not t[1], t[0]))}, "rev_eng")
    order = {"due": 0, "nobody": 1, "ok": 2}
    once = Once("mem.review")
    pick = {}
    with st.form(f"{once.key}_review_{k}"):
        for r in sorted((r for r in rows if r["eng_key"] == k),
                        key=lambda r: (order[r["state"]], r["username"])):
            a = st.columns([3, 4, 3], vertical_alignment="center")
            a[0].markdown(f"**{literal(r['display_name'])}**（{literal(r['username'])}）  \n"
                          f"{_role(r['role'])} · {_t(access.KINDS[r['kind']])}")
            looked = _day(r["looked"], tz, L("从未复核", "never reviewed"))
            a[1].markdown("  \n".join(x for x in (
                L(f"最近打开：{_day(r['used'], tz, '从未')}",
                  f"Last opened: {_day(r['used'], tz, 'never')}"),
                (L("最近复核：", "Reviewed: ") if r["confirmed_at"] or r["kind"] == "carried"
                 else L("授权：", "Given: ")) + looked + (
                    f"（{r['confirmed_by']}）" if r["confirmed_by"] else ""),
                f":orange[⚠️ {_hints(r)}]" if r["hints"] else "") if x))
            if r["username"] == me:
                a[2].caption(L("你自己的权限，须由其他人复核", "Your own: somebody else reviews it"))
            else:
                pick[r["username"]] = a[2].radio(
                    r["username"], ["keep", "drop"], index=None, horizontal=True,
                    label_visibility="collapsed",
                    format_func={"keep": L("保留", "Keep"), "drop": L("移除", "Remove")}.get)
        go = st.form_submit_button(L("保存复核结果", "Save the review"), type="primary",
                                   disabled=not pick)
    if once(go):
        keep, drop = ([u for u, v in pick.items() if v == x] for x in ("keep", "drop"))
        box = ctx["box"](k)
        try:
            access.review(reg, k, keep, drop, me)
            ctx["renew"](box)                    # V5.8: for whoever is left, or was waited for
            once.done(f"已保存：保留 {len(keep)} 人，移除 {len(drop)} 人。",
                      f"Saved: {len(keep)} kept, {len(drop)} removed.")
        except ValueError as e:
            st.error(str(e))
    once.said()


def _days(ctx: dict, st_: dict) -> None:
    once = Once("mem.days")
    with st.form(f"{once.key}_days"):
        a = st.columns([2, 2, 1], vertical_alignment="bottom")
        new = {"access_review_days": int(a[0].number_input(
            L("复核间隔（天）", "Days between reviews"), 7, 366, st_["access_review_days"])),
            "unused_access_days": int(a[1].number_input(
                L("多少天没有打开时提示", "Point out access not used for (days)"), 7, 366,
                st_["unused_access_days"]))}
        if once(a[2].form_submit_button(L("保存", "Save"), width="stretch")):
            for key, v in new.items():
                if v != st_[key]:
                    ctx["reg"].set_security_setting(key, v, ctx["username"])
            once.done("已保存。", "Saved.")
    once.said()
