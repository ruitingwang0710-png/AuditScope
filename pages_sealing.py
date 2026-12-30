"""
pages_sealing.py - What the pages show of encrypted engagement files (V5.8)
===========================================================================
  first_password    after sign-in, until a person has a password that only they know
  shut              instead of an engagement that the person's key does not open yet
  older             above an engagement whose file is older than the one seen here last
  members_keys      module 14, members: who can open the file, who waits for the key, handing out
  workspace_keys    module 14, workspace: switching encryption on, the state of each engagement,
                    the recovery key
  my_password       module 14, users
  conflicts         module 14, workspace: a readable copy of an encrypted conflict copy

The rules are in sealing.py. ctx["keys"] is a plain dict that lives as long as the session:
  mine      the person's open key pair        recovery  {engagement: the recovery key, given for
  choose    why a password must be set first             emergency access}
  new       a recovery key just made, not in use yet
A plain dict, as a look into session_state right after a write lets a second click in (Once).
"""
from __future__ import annotations

import os

import pandas as pd
import streamlit as st

import access
import pages_exports
import sealing
import teamfolder
from pages_cn import L, Once, pick_record
from sealing import RECOVERY


def _names(users) -> str:
    return L("、", ", ").join(users)


def _files(label_zh: str, label_en: str) -> list:
    return st.file_uploader(L(label_zh, label_en), type=["txt"], accept_multiple_files=True)


def _read(files: list, public: str) -> sealing.Key:
    return sealing.read_recovery([f.getvalue() for f in files or []], public)


# ----------------------------------------------------------------- passwords
WHY = {"given": ("你现在的密码是管理员设置的。这个工作区开启了项目文件加密，打开项目的钥匙由你的密码锁住，"
                 "所以密码只能由你本人知道。",
                 "Your present password was set by an administrator. This workspace encrypts its "
                 "engagement files, and your password locks the key that opens them: nobody else "
                 "may know it."),
       "weak": ("这个工作区开启了项目文件加密，打开项目的钥匙由你的密码锁住。你现在的密码太短或太简单，请换一个。",
                "This workspace encrypts its engagement files, and your password locks the key "
                "that opens them. Your present one is too short or too simple.")}


def first_password(reg, username: str, keys: dict) -> None:
    once = Once("own_pw")
    with st.form(once.key, border=False):
        a = st.text_input(L("新密码", "New password"), type="password", placeholder=L(
            f"至少 {sealing.MIN_OWN_PASSWORD} 个字符", f"{sealing.MIN_OWN_PASSWORD}+ characters"))
        b = st.text_input(L("再输入一次", "Once more"), type="password")
        if once(st.form_submit_button(L("设置密码并继续", "Set the password and go on"),
                                      type="primary", width="stretch")):
            if a != b:
                st.error(L("两次输入的密码不一致。", "Passwords do not match."))
            else:
                try:
                    keys["mine"], keys["choose"] = sealing.choose_password(reg, username, a), None
                    once.done()
                except ValueError as e:
                    st.error(L(str(e), getattr(e, "en", str(e))))
    once.said()
    st.caption(L("请记住这个密码：管理员看不到它。忘记后可以请管理员重置，但要由各项目的其他成员重新发放钥匙，"
                 "你才能再打开项目。",
                 "Remember it: an administrator cannot see it. They can reset it, but then the "
                 "other members of each engagement have to hand you its key again."))


def my_password(ctx: dict) -> None:
    once = Once("my_pw")
    with st.expander(L("修改我的密码", "Change my password")):
        with st.form(once.key, border=False):
            a = st.columns(3)
            old = a[0].text_input(L("现在的密码", "Present password"), type="password")
            new = a[1].text_input(L("新密码", "New password"), type="password", placeholder=L(
                f"至少 {sealing.MIN_OWN_PASSWORD} 个字符",
                f"{sealing.MIN_OWN_PASSWORD}+ characters"))
            again = a[2].text_input(L("再输入一次", "Once more"), type="password")
            if once(st.form_submit_button(L("修改密码", "Change it"))):
                if new != again:
                    st.error(L("两次输入的新密码不一致。", "The new passwords do not match."))
                else:
                    try:
                        key = sealing.change_password(ctx["reg"], ctx["username"], old, new)
                        ctx["keys"]["mine"] = key or ctx["keys"].get("mine")
                        ctx["keys"].pop("weak", None)
                        once.done("已修改你的密码。", "Your password was changed.")
                    except ValueError as e:
                        st.error(L(str(e), getattr(e, "en", str(e))))
    once.said()


# ----------------------------------------------------------------- one engagement
def state(ctx: dict, k: int, says: dict | None = None) -> dict | None:
    """sealing.Box.state of the team file; None where there is nothing to say about keys."""
    if not ctx["team"]:
        return None
    try:
        s = ctx["box"](k).state(ctx["reg"].engagement_path(k), says)
    except (ValueError, OSError):                    # not completely synced yet
        return None
    return s if s["sealed"] or s["swapped"] or sealing.is_on(ctx["reg"]) else None


def in_brief(ctx: dict, k: int) -> None:
    """Module 15: who can open the team file of the engagement."""
    if not ctx["team"]:
        return
    st.subheader(L("团队文件夹中的项目文件", "The engagement's file in the team folder"))
    s = state(ctx, k)
    if s and s["foreign"]:
        st.error(L(*DOUBT["file"]))
    elif s and s["sealed"]:
        st.success(L(f"已加密（AES-256-GCM，每次保存换新钥匙）。能打开的成员：{_names(s['open'])}；另有恢复密钥。",
                     f"Encrypted (AES-256-GCM, a new key with every save). Members who can open "
                     f"it: {_names(s['open'])}; and the recovery key."))
    elif s and s["swapped"]:
        st.error(L(*SWAPPED))
    elif s:
        todo = _todo(s, teamfolder.read_lock(ctx["home"], k),
                     doubts(ctx, k, s, sealing.log_says(ctx["reg"])))
        st.warning(L(f"加密已开启，这个项目还没有加密：{todo}。在此之前，拿到团队文件夹的人用其他工具就能读到余额、序时账和底稿。",
                     f"Encryption is on, but this engagement is not encrypted yet: {todo}. Until "
                     f"then whoever has the team folder can read balances, journals and working "
                     f"papers with another tool."))
    elif sealing.is_on(ctx["reg"]):
        st.info(L("暂时读不到团队文件夹中的项目文件，可能还没有同步完整。",
                  "The engagement's file in the team folder cannot be read at the moment: it may "
                  "not be completely synced yet."))
    else:
        st.warning(L("没有加密：拿到团队文件夹的人，用其他工具就能读到余额、序时账和底稿。由管理员在“14 系统管理”的“工作区”中"
                     "开启加密。",
                     "Not encrypted: whoever has the team folder can read balances, journals and "
                     "working papers with another tool. An administrator switches encryption on "
                     "under 'Workspace' on '14 Administration'."))


SWAPPED = ("这个项目的文件以前已加密，现在不见了，或者被换成了没有加密的。程序不会打开它，也不会再以明文写入。"
           "请在 OneDrive 的版本历史中恢复上一个版本。确认现在的文件可用时，由参与这个项目的管理员在“14 系统管理”的"
           "“工作区”中点“立即加密”。",
           "This engagement's file was encrypted before. Now it is gone, or a readable one lies in "
           "its place. It is not opened, and nothing readable is written there. Restore the "
           "previous version from OneDrive's version history. If the present file is the right "
           "one, an administrator who is a member of the engagement chooses 'Encrypt now' under "
           "'Workspace' on '14 Administration'.")
DOUBT = {
    "key": ("操作日志中没有 {} 现在的钥匙的有效签名记录，可能有人直接修改了数据库。查明原因之前，不会为它加密或发放。"
            "之后由管理员重置对方的密码：设置新密码后会有新的钥匙。",
            "The access log has no valid signed row on the present key of {}: somebody may have "
            "written it straight into the database. Nothing is encrypted for it or handed to it. "
            "Find out why, then let an administrator reset the password: with a new one they get "
            "a new key."),
    "access": ("操作日志中没有 {} 在本项目的权限的有效签名记录，可能有人直接修改了数据库，所以不会为其加密或发放钥匙。"
               "请先查明原因；确认对方应当参与后，移除并重新添加。",
               "The access log has no valid signed row on the access of {} to this engagement: "
               "somebody may have written it straight into the database. So nothing is encrypted "
               "for them and no key is handed to them. Find out why; if they are to take part, "
               "remove them and add them again."),
    "log": ("操作日志被改动过（见“15 数据安全”的“操作日志”）。{} 的权限在那之前就有了，可能已经结束过，所以不会自动为其"
            "加密，也不能发放钥匙。请核对名单：应当参与的，由其他人在“15 数据安全”的“权限复核”中保留，或移除后重新添加；"
            "不该参与的，移除。",
            "The access log was altered (see 'Access log' on '15 Data Security'). {} had access "
            "before that, and it may have ended since. So nothing is encrypted for them by "
            "itself, and no key is handed to them. Look at the list: whoever belongs here is kept "
            "by somebody else in the 'Access review' on '15 Data Security', or removed and added "
            "again; the others are removed."),
    "recovery key": (
        "操作日志中没有这个恢复密钥的有效签名记录，可能有人直接修改了数据库。在查明原因并更换恢复密钥之前，"
        "不会用它加密任何项目。",
        "The access log has no valid signed row on this recovery key: somebody may have written it "
        "straight into the database. Until you have looked into it and replaced the key, no "
        "engagement is encrypted with it."),
    "recovery log": (
        "操作日志在现在的恢复密钥启用之后被改动过，它可能已经作废，所以这个项目不能改用它。请查明原因，"
        "再由管理员更换一次恢复密钥。",
        "The access log was altered since the present recovery key came into use, so it may have "
        "been replaced already: this engagement cannot change over to it. Find out why, then let "
        "an administrator replace the recovery key once more."),
    "file": (
        "团队文件夹中的文件不是由这个项目的成员保存的，可能被人换成了别的文件。程序不会打开它，也不会保存到它上面。"
        "请在 OneDrive 的版本历史中恢复上一个版本。",
        "The file in the team folder was not saved by a member of this engagement: somebody may "
        "have put another one in its place. It is not opened, and nothing is saved over it. "
        "Restore the previous version from OneDrive's version history.")}


def doubts(ctx: dict, k: int, s: dict, says: dict) -> dict[str, list[str]]:
    """Who has to be looked at before the file is encrypted for them or its key handed to them, by
    the reason (DOUBT)."""
    out: dict = {}
    if s["foreign"]:
        out["file"] = [RECOVERY]
    for n, what in sealing.in_doubt(says, k, ctx["box"](k).now()).items():
        why = f"recovery {what}" if n == RECOVERY else what
        # the others keep the key they have, or do not hold up the first encryption
        if n in s["waits"] or what != "log" if s["sealed"] else why != "recovery log":
            out.setdefault(why, []).append(n)
    return out


def no_key_yet(ctx: dict) -> None:
    """Signed in before encryption was switched on: the engagement cannot be encrypted before all
    its members have a key."""
    if ctx["team"] and not ctx["keys"].get("mine") and sealing.is_on(ctx["reg"]):
        st.warning(L("项目文件加密已开启。请在方便时退出，再登录一次：你会得到自己的钥匙，之后项目才能加密。",
                     "Encryption is on. When it suits you, sign out and sign in again: you get a "
                     "key of your own, and only then can the engagement be encrypted."),
                   icon=":material/key:")


def waiting(s: dict | None) -> str:
    """Who waits for a key that the person at the screen can hand out: for the sidebar."""
    if not s or not s["can"] or not s["waits"] or s["foreign"]:
        return ""
    return _names([L("新的恢复密钥", "the new recovery key") if n == RECOVERY else n
                   for n in s["waits"]])


def label(s: dict, r: dict) -> str:
    """In the list of members."""
    u = r["username"]
    if r["kind"] == "emergency":
        return L("恢复密钥", "Recovery key") if s["sealed"] else ""
    if u in s["no_pair"]:
        return L("登录一次后生成", "Made at their next sign-in") if r["active"] else ""
    if s["foreign"] or not s["sealed"]:              # a file that opens for them is still to come
        return L("已生成", "Made") if r["active"] else ""
    if u in s["waits"]:
        return L("⏳ 等待发放", "⏳ Not handed out yet")
    return L("✅ 有", "✅ Yes") if r["active"] else ""


def after_adding(box, shared: str, who: str) -> str | None:
    """What is still to be done for somebody who was just added (ADDED); None if nothing is
    encrypted. Their key is not let in at once: whoever adds them has not seen its fingerprint."""
    try:
        s = box.state(shared)
    except (ValueError, OSError):
        return "ask"
    if not s["sealed"]:
        return None
    return "sign in" if who in s["no_pair"] else "ask" if who in s["waits"] else "has it"


ADDED = {None: ("已将 {} 加入项目。", "{} added to the engagement."),
         "has it": ("已将 {} 加入项目，对方可以打开。", "{} added to the engagement and can open it."),
         "sign in": ("已将 {} 加入项目。对方登录并设置自己的密码后，请在这里发放项目钥匙。",
                     "{} added to the engagement. Once they have signed in and set a password of "
                     "their own, hand out the engagement's key here."),
         "ask": ("已将 {} 加入项目。项目文件已加密：请能打开项目的成员核对指纹后在这里发放钥匙，对方才能打开。",
                 "{} added to the engagement. Its file is encrypted: a member who can open it "
                 "compares the fingerprint and hands out the key here.")}


def members_keys(ctx: dict, k: int, s: dict | None, rows: list[dict]) -> None:
    """Under the list of members: who waits for the engagement's key."""
    once, again = Once("mem.key"), Once("mem.recovery")
    reg, box = ctx["reg"], ctx["box"](k)
    shared = reg.engagement_path(k)
    with st.container():                             # what is below keeps its place
        if s and s["gone"] and not s["foreign"]:
            st.caption(L(f"{_names(s['gone'])} 以前的钥匙还能打开团队文件夹中现在的文件，下次保存后作废。",
                         f"The former key of {_names(s['gone'])} still opens the file as it is in "
                         f"the team folder now; no longer after the next save."))
        if s and s["swapped"]:
            st.error(L(*SWAPPED))
        elif s:
            says = sealing.log_says(reg)
            for what, who in doubts(ctx, k, s, says).items():
                zh, en = DOUBT[what]
                st.error(L(zh.format("、".join(who)), en.format(", ".join(who))))
        if s and s["waits"] and not s["foreign"]:
            have, rec = sealing.user_keys(reg), sealing.recovery(reg)
            name = {r["username"]: r["display_name"] for r in rows}
            old = L(" · ⚠️ 此后操作日志被改动过", " · ⚠️ the access log was altered since")
            what = {u: f"{name.get(u, u)}（{u}）· "
                    + L("指纹 ", "fingerprint ") + sealing.fingerprint(have[u]["public"])
                    + (old if sealing.is_older(says, u) else "")
                    for u in s["waits"] if u != RECOVERY}
            if RECOVERY in s["waits"]:
                what[RECOVERY] = L(f"新的恢复密钥（{rec['created_by']} 更换）· 指纹 ",
                                   f"New recovery key (by {rec['created_by']}) · fingerprint ") \
                    + sealing.fingerprint(rec["public"])
            with st.container(border=True):
                st.markdown(L("**🔑 等待发放项目钥匙**", "**🔑 Waiting for the engagement's key**"))
                if s["can"]:
                    _give(ctx, k, box, shared, what)
                else:
                    st.write("  \n".join(what.values()))
                    st.caption(L(f"能发放的成员：{_names(s['open']) or '没有'}。管理员管理名单，"
                                 "但没有项目的钥匙。",
                                 f"Members who can hand it out: {_names(s['open']) or 'none'}. An "
                                 "administrator decides who is on the list, but has no key."))
                    if ctx["can_admin"]:
                        _give_by_recovery(ctx, k, box, shared, what,
                                          s["sealed"]["to"][RECOVERY]["public"])
    once.said(corner=True)
    again.said(corner=True)


def _give(ctx: dict, k: int, box, shared: str, what: dict) -> None:
    once = Once("mem.key")
    st.caption(L("新成员、重置过密码的成员和新的恢复密钥，要由能打开项目的人确认后才能解开项目文件。发放前请当面或打电话"
                 "核对指纹：对方在自己的页面上能看到。",
                 "A new member, somebody whose password was reset and a new recovery key open the "
                 "file only once somebody who can open it says so. Compare the fingerprint first, "
                 "in person or on the phone: they see it on their page."))
    with st.form(f"{once.key}_give_{k}", border=False):
        who = st.multiselect(L("发放给", "Hand it to"), list(what), format_func=what.get,
                             placeholder=L("请选择", "Choose"))
        if once(st.form_submit_button(L("发放钥匙", "Hand out the key"), type="primary")):
            try:
                box.give(shared, who)
                ctx["renew"](box)
                once.done("已发放项目钥匙。", "The engagement's key was handed out.")
            except ValueError as e:
                st.error(L(str(e), getattr(e, "en", str(e))))


def _give_by_recovery(ctx: dict, k: int, box, shared: str, what: dict, public: str) -> None:
    once = Once("mem.recovery")
    with st.expander(L("没有成员能发放时：用恢复密钥", "When no member can: use the recovery key")):
        with st.form(f"{once.key}_recover_{k}", border=False):
            files = _files("恢复密钥文件（分成两份的，两份一起选）",
                           "Recovery key file (of two parts, choose both)")
            a = st.columns([2, 3])
            people = [u for u in what if u != RECOVERY]
            who = a[0].multiselect(L("发放给", "Hand it to"), people, format_func=what.get,
                                   placeholder=L("请选择", "Choose"))
            why = a[1].text_input(L("理由", "Reason"), placeholder=L(
                "例如：全体成员都重置过密码", "e.g. every member's password was reset"))
            if once(st.form_submit_button(L("用恢复密钥发放", "Hand out with the recovery key"))):
                try:
                    by_file = sealing.Box(ctx["reg"], k, _read(files, public), ctx["username"])
                    by_file.give(shared, who, why)
                    once.done("已用恢复密钥发放项目钥匙，并留下记录（DS-08）。",
                              "Handed out with the recovery key. It is prompted for a look by "
                              "somebody else (DS-08).")
                except ValueError as e:
                    st.error(L(str(e), getattr(e, "en", str(e))))


@st.fragment(run_every="5s")
def _until(box, shared: str) -> None:
    """The page opens the engagement by itself once the key is there."""
    try:
        box.check(shared)
    except (ValueError, OSError):
        return
    st.rerun()


def shut(ctx: dict, k: int, name: str, row: dict) -> None:
    """Instead of an engagement that the key at hand does not open."""
    box, shared = ctx["box"](k), ctx["reg"].engagement_path(k)
    if row["kind"] == "emergency":
        _ask_recovery(ctx, k, name, shared)
        return
    if box.key is None:
        st.warning(L(f"“{name}”已加密，而你登录时还没有钥匙。请点侧边栏的“退出”，再登录一次。",
                     f"{name} is encrypted, and you had no key yet when you signed in. Sign out in "
                     f"the sidebar and sign in again."), icon=":material/key:")
        return
    s = state(ctx, k, sealing.log_says(ctx["reg"])) or {"open": [], "foreign": False}
    if s["foreign"]:
        st.error(L(*DOUBT["file"]))
        return
    st.info(L(f"**你是“{name}”的成员，但项目钥匙还没有发给你。** 请联系：{_names(s['open']) or '管理员'}。"
              "对方在“14 系统管理”的“项目成员”中发放后，这里会自动打开。",
              f"**You are a member of {name}, but its key was not handed to you yet.** Ask "
              f"{_names(s['open']) or 'an administrator'}: they hand it out under 'Members' on "
              f"'14 Administration'. Then it opens here by itself."), icon=":material/key:")
    st.markdown(L("你的钥匙指纹，请对方发放前与你核对：", "The fingerprint of your key, for them to compare "
                                             "with you first: ")
                + f"`{sealing.fingerprint(box.key.public)}`")
    _until(box, shared)


def older(box, shared: str, tz: str) -> None:
    """Somebody has restored an older version, on purpose or not."""
    try:
        head = box.older(shared)
        at = f"{access.local(head['at'], tz):%Y-%m-%d %H:%M}" if head else ""
    except (ValueError, OSError):
        return
    if head:
        who = head["signer"]["name"]
        who = L("恢复密钥", "the recovery key") if who == RECOVERY else who
        st.warning(L(f"团队文件夹中的文件里没有这台电脑上次看到的更改：它是更早的版本，或者是在更早的版本上继续做的"
                     f"（文件中写明由 {who} 于 {at} 保存）。如果不是有意恢复的，请先不要编辑，"
                     f"在 OneDrive 的版本历史中找回较新的版本。",
                     f"What this computer saw last is not in the file in the team folder: it is an "
                     f"earlier version, or was made from one ({who} saved it on {at}, it says). If "
                     f"nobody restored it on purpose, do not edit it: get the later version back "
                     f"from OneDrive's version history first."), icon=":material/history:")


def entering(head: dict) -> str:
    """Before an emergency access, which is logged: what else it takes to see anything."""
    fp = sealing.fingerprint(head["to"][RECOVERY]["public"])
    return L(f"项目文件已加密：进入后还要选择恢复密钥文件（指纹 `{fp}`）才能打开，请先取得。",
             f"The engagement's file is encrypted: it opens with the recovery key file only "
             f"(fingerprint `{fp}`). Get hold of that first.")


def _ask_recovery(ctx: dict, k: int, name: str, shared: str) -> None:
    keys = ctx["keys"].setdefault("recovery", {})
    public = sealing.read_header(shared)["to"][RECOVERY]["public"]
    fp = sealing.fingerprint(public)
    st.info(L(f"👁 临时进入“{name}”：项目文件已加密，需要恢复密钥（指纹 `{fp}`）才能打开。它只留在本次登录的内存中，"
              "结束临时进入或退出后清除。",
              f"👁 Emergency access to {name}: its file is encrypted and opens with the recovery "
              f"key only (fingerprint `{fp}`). The key stays in the memory of this session until "
              f"the access ends or you sign out."))
    once, leave = Once("access.recovery"), Once("access.leave")
    with st.form(f"{once.key}_open_{k}"):
        files = _files("恢复密钥文件（分成两份的，两份一起选）",
                       "Recovery key file (of two parts, choose both)")
        if once(st.form_submit_button(L("打开", "Open"), type="primary")):
            try:
                keys[k] = _read(files, public)
                ctx["reg"].log(ctx["username"], "opened with the recovery key", fp, eng_key=k)
                once.done()
            except ValueError as e:
                st.error(str(e))
    once.said()
    if leave(st.button(L("结束临时进入", "End it now"), key=leave.key + "_leave")):
        access.leave(ctx["reg"], k, ctx["username"])
        leave.done()
    leave.said()


# ----------------------------------------------------------------- module 14: the workspace
def workspace_keys(ctx: dict, names: dict[int, str]) -> None:
    reg, once = ctx["reg"], Once("enc")
    rec = sealing.recovery(reg)
    st.subheader(L("项目文件加密", "Encryption of the engagement files"))
    with st.container():
        for path in sealing.misplaced(ctx["home"]):
            st.error(L(f"恢复密钥文件 `{path}` 就放在团队文件夹里：能打开这个文件夹的人都能用它解开全部项目。请移到别处，"
                       "并更换恢复密钥。",
                       f"The recovery key file `{path}` lies in the team folder itself: whoever "
                       f"has the folder can open every engagement with it. Move it elsewhere and "
                       f"replace the recovery key."))
    if rec:
        _status(ctx, rec, names)
    elif ctx["can_admin"]:
        _introduce()
        _recovery_key(ctx, None)
    else:
        st.caption(L("未开启。开启后，团队文件夹中的项目文件只有项目成员能打开；由管理员开启。",
                     "Off. With it on, only its members can open an engagement's file in the team "
                     "folder. An administrator switches it on."))
    once.said(corner=True)


def _introduce() -> None:
    st.warning(L("团队文件夹中的项目文件现在没有加密：拿到这个文件夹的人，用其他工具就能读到余额、序时账和底稿。",
                 "The engagement files in the team folder are not encrypted: whoever has the "
                 "folder can read balances, journals and working papers with another tool."),
               icon=":material/lock_open:")
    st.markdown(L(
        f"开启后：\n"
        f"- 每个项目的文件只有它的成员能用自己的密码打开。移出成员后，从下一次保存起对方就打不开了。\n"
        f"- 每个人要设置只有自己知道的密码（至少 {sealing.MIN_OWN_PASSWORD} 个字符）。管理员可以重置密码，"
        f"但要由项目成员重新发放钥匙，对方才能再打开项目。\n"
        f"- 需要一个**恢复密钥**，保存在团队文件夹以外。成员都忘记密码、恢复密钥又丢失时，数据无法找回。\n"
        f"- 开启后不能关闭。V5.8 以前的版本打不开加密后的项目：请先让所有人升级。\n"
        f"- OneDrive 的版本历史中还留有加密前的文件，请在全部加密后到 OneDrive 中删除旧版本。",
        f"With encryption on:\n"
        f"- Only its members can open an engagement's file, each with their own password. Whoever "
        f"is removed can no longer open it from the next save on.\n"
        f"- Everybody sets a password that only they know ({sealing.MIN_OWN_PASSWORD}+ "
        f"characters). An administrator can reset it, but a member then has to hand out the "
        f"engagement's key again.\n"
        f"- A **recovery key** is needed, kept outside the team folder. If all members have "
        f"forgotten their passwords and it is lost, the data cannot be recovered.\n"
        f"- It cannot be switched off again. Versions before V5.8 cannot open an encrypted "
        f"engagement: let everybody update first.\n"
        f"- OneDrive's version history still holds the files from before: delete the old versions "
        f"there once everything is encrypted."))


def _recovery_key(ctx: dict, rec: dict | None) -> None:
    """Make a recovery key, keep it, show that it was kept: only then it is put to use. rec: the
    one it replaces."""
    keys, once = ctx["keys"], Once("enc")
    if not keys.get("new"):
        two = L("分成两份，由两个人分别保管（推荐）：一个人打不开任何项目",
                "Two parts, each kept by another person (recommended): one alone opens nothing")
        parts = st.radio(L("恢复密钥", "Recovery key"), [2, 1], key="enc_parts", format_func={
            2: two, 1: L("一份：持有它的人能打开全部项目", "One file: whoever has it opens every "
                                              "engagement")}.get)
        if once(st.button(L("生成恢复密钥", "Make a recovery key"), key=once.key + "_make")):
            keys["new"] = (*sealing.new_recovery(parts, ctx["username"]), parts)
            once.done()
        return
    key, files, parts = keys["new"]
    st.markdown(L("**1. 下载并保存恢复密钥**", "**1. Download the recovery key and keep it**")
                + f" · `{sealing.fingerprint(key.public)}`")
    for i, ((name, blob), col) in enumerate(zip(files, st.columns([1] * parts + [2])), 1):
        col.download_button(L(f"第 {i} 份（共 {parts} 份）", f"Part {i} of {parts}"), blob,
                            file_name=name, mime="text/plain", key=f"{once.key}_part_{i}",
                            width="stretch")
    st.caption(L("放在团队文件夹以外" + ("，两份交给两个人" if parts == 2 else "") + "。启用后不能再次下载。",
                 "Keep it outside the team folder" + (", each part with another person"
                                                      if parts == 2 else "")
                 + ". Once it is in use it cannot be downloaded again."))
    st.markdown(L("**2. 重新选择刚保存的文件，确认已经存好**",
                  "**2. Choose the files you have just kept, to show that they are there**"))
    with st.form(f"{once.key}_use", border=False):
        got = _files("恢复密钥文件" + ("（两份一起选）" if parts == 2 else ""),
                     "Recovery key file" + (" (both parts)" if parts == 2 else ""))
        pw = st.text_input(L("你的密码", "Your password"), type="password")
        b = st.columns([2, 1, 3])
        go = b[0].form_submit_button(L("更换恢复密钥", "Replace the recovery key") if rec else
                                     L("开启加密", "Switch encryption on"), type="primary",
                                     width="stretch")
        drop = b[1].form_submit_button(L("放弃", "Cancel"), width="stretch")
    if once(drop):
        keys["new"] = None
        once.done()
    if once(go):
        try:
            _read(got, key.public)
            (_replace if rec else _switch_on)(ctx, key, parts, pw)
        except ValueError as e:
            st.error(L(str(e), getattr(e, "en", str(e))))


def _switch_on(ctx: dict, key: sealing.Key, parts: int, pw: str) -> None:
    reg, keys, me, once = ctx["reg"], ctx["keys"], ctx["username"], Once("enc")
    keys["mine"], keys["new"] = sealing.switch_on(reg, key, parts, me, pw), None
    n = len(sealing.seal_all(reg, ctx["home"], keys["mine"], me)["done"])
    once.done(f"已开启加密，{n} 个项目已加密。其余项目在成员都登录过一次后自动加密，进度见下表。",
              f"Encryption is on; {n} engagement(s) encrypted. The others follow once all their "
              f"members have signed in again: see the list.")


def _replace(ctx: dict, key: sealing.Key, parts: int, pw: str) -> None:
    reg, keys, me, n, once = ctx["reg"], ctx["keys"], ctx["username"], 0, Once("enc")
    if not reg.confirm(me, pw):
        raise ValueError("你的密码不正确")
    sealing.replace_recovery(reg, key, parts, me)
    keys["new"] = None
    for k in access.mine(reg, me):                   # whoever replaces it can say so for their own
        box, shared = ctx["box"](k), reg.engagement_path(k)
        try:
            s = box.state(shared)
            if s["can"] and RECOVERY in s["waits"]:
                box.give(shared, [RECOVERY])
                ctx["renew"](box)
                n += 1
        except (ValueError, OSError):
            pass
    once.done(f"已更换恢复密钥。你参与的 {n} 个项目已改用新的；其他项目由各自的成员在“项目成员”中确认后改用。",
              f"The recovery key was replaced. {n} engagement(s) of yours use the new one; for the "
              f"others a member confirms it under 'Members'.")


def _status(ctx: dict, rec: dict, names: dict[int, str]) -> None:
    reg, me, once = ctx["reg"], ctx["username"], Once("enc")
    tz = reg.security_settings()["timezone"]
    st.success(L(f"已开启。现在的恢复密钥由 {rec['created_by']} 于 "
                 f"{access.local(rec['created_at'], tz):%Y-%m-%d} 生成，"
                 f"{'分成两份' if rec['parts'] == 2 else '一份'}，"
                 f"指纹 `{sealing.fingerprint(rec['public'])}`。",
                 f"On. The present recovery key was made by {rec['created_by']} on "
                 f"{access.local(rec['created_at'], tz):%Y-%m-%d}, "
                 f"{'in two parts' if rec['parts'] == 2 else 'in one file'}, fingerprint "
                 f"`{sealing.fingerprint(rec['public'])}`."), icon=":material/lock:")
    says = sealing.log_says(reg)
    what = sealing.in_doubt(says, None, {RECOVERY: rec["public"]}).get(RECOVERY)
    if what == "key":
        st.error(L(*DOUBT["recovery key"]))
    elif what:
        st.warning(L("操作日志在这个恢复密钥启用之后被改动过，可能有一条更换的记录被删掉了。请与保管人核对指纹，"
                     "不一致时立即更换。",
                     "The access log was altered since this recovery key came into use: its "
                     "replacement may have been cut out. Compare the fingerprint with whoever "
                     "keeps the key, and replace it at once if it differs."))
    rows, plain, odd, swapped, later = [], {}, {}, set(), {}
    for k, name in names.items():
        s = state(ctx, k, says)
        if s is None:
            rows.append((name, L("⚠️ 读不出来", "⚠️ Cannot be read"), "",
                         L("可能还在同步", "Perhaps still being synced")))
            continue
        if s["swapped"]:
            swapped.add(k)
        # one that was encrypted before: the computers of the others believe a member only
        if not s["sealed"] and os.path.exists(reg.engagement_path(k)) and (
                k not in swapped or me in s["open"]):
            plain[k] = name
        odd[k], later[k] = doubts(ctx, k, s, says), s["no_pair"]
        rows.append((name, L("⚠️ 不是成员保存的", "⚠️ Not saved by a member") if s["foreign"] else
                     L("🔒 已加密", "🔒 Encrypted") if s["sealed"] else
                     L("⚠️ 不再加密", "⚠️ No longer encrypted") if s["swapped"] else
                     L("🔓 未加密", "🔓 Not encrypted"),
                     "" if s["swapped"] or s["foreign"] else _names(s["open"]),
                     _todo(s, teamfolder.read_lock(ctx["home"], k), odd[k])))
    st.dataframe(pd.DataFrame(rows, columns=[
        L("审计项目", "Engagement"), L("团队文件", "Team file"), L("有钥匙的成员", "Members with a key"),
        L("待办", "Still to do")]), hide_index=True, width="stretch")
    if not ctx["can_admin"] or not ctx["keys"].get("mine"):      # signed in before: no key yet
        return
    if plain:
        a = st.columns([3, 1], vertical_alignment="bottom")
        k = pick_record(a[0], L("不等其余成员，先加密一个项目", "Encrypt one without waiting for the others"),
                        plain, "enc_now")
        if once(a[1].button(L("立即加密", "Encrypt now"), key=once.key + "_now", width="stretch")):
            r = sealing.seal_all(reg, ctx["home"], ctx["keys"].get("mine"), me, only=k)
            if r["done"]:
                once.done("已加密。" + ("还没有钥匙的成员登录后，由能打开项目的成员发放。" if later[k] else ""),
                          "Encrypted." + (" Members without a key get it handed out once they have "
                                          "signed in." if later[k] else ""))
            elif r["busy"]:
                st.error(L("有人正在编辑这个项目，请等对方签入。",
                           "Somebody is working on this engagement: wait until it is checked in."))
            elif k in swapped:
                st.error(L("没有加密：请由以前就能打开这个项目的管理员来做，或者在 OneDrive 中恢复上一个版本。",
                           "Not encrypted: it takes an administrator who could open this "
                           "engagement before. Or restore the previous version from OneDrive."))
            elif odd[k].keys() - {"log"}:
                st.error(L("没有加密：请先按上表核对。", "Not encrypted: see the list above for what has to "
                                               "be looked at first."))
            else:
                st.error(L("这个项目还没有任何成员有钥匙：至少要有一名成员重新登录过。",
                           "No member of this engagement has a key yet: at least one of them has "
                           "to sign in again."))
        if odd[k].keys() == {"log"}:
            st.caption(L("操作日志被改动过，“立即加密”会为名单上的所有成员加密：请先在“项目成员”中核对名单。",
                         "The access log was altered. 'Encrypt now' encrypts it for everybody on "
                         "the list: look at the list under 'Members' first."))
        st.caption(L("OneDrive 的版本历史中还留有加密前的文件，请在全部加密后到 OneDrive 中删除旧版本。",
                     "OneDrive's version history still holds the files from before: delete the old "
                     "versions there once everything is encrypted."))
    with st.expander(L("更换恢复密钥", "Replace the recovery key")):
        st.caption(L("恢复密钥丢失、泄露，或保管人离开时更换。每个项目要由一名成员确认后才改用新的，所以管理员不能靠更换恢复密钥"
                     "打开项目。",
                     "When it is lost or known to somebody else, or whoever kept it leaves. A "
                     "member of each engagement confirms the new one, so an administrator cannot "
                     "open an engagement by replacing it."))
        _recovery_key(ctx, rec)


def _todo(s: dict, lock: dict | None, odd: dict[str, list[str]]) -> str:
    if s["swapped"]:
        return L("不见了或被换过：从 OneDrive 恢复；确认可用的，立即加密",
                 "Gone or swapped: restore it from OneDrive; if it is right, encrypt now")
    if s["foreign"]:
        return L("可能被人换过：从 OneDrive 恢复", "Perhaps swapped: restore it from OneDrive")
    busy = lock and lock.get("display_name")
    out = [L("比上次看到的旧：见打开项目时的提示", "Older than the one seen last: see the notice in it")] \
        if s["older"] else []
    look = sorted(n for names in odd.values() for n in names if n != RECOVERY)
    recovery = bool(odd.keys() & {"recovery key", "recovery log"})
    if recovery:
        out.append(L("先更换恢复密钥", "Replace the recovery key first"))
    if look:
        out.append(L(f"先核对 {_names(look)}，见“项目成员”",
                     f"Look at {_names(look)} first: see 'Members'"))
    if not s["sealed"]:
        if out:
            return L("；", "; ").join(out)
        if s["no_pair"]:
            return L(f"等 {_names(s['no_pair'])} 重新登录一次", f"Waits for {_names(s['no_pair'])} to "
                                                         f"sign in again")
        return L(f"{busy} 正在编辑，保存时加密", f"{busy} is editing it: encrypted with the next "
                                       f"save") if busy else \
            L("成员下次登录时加密", "Encrypted when a member signs in next")
    if s["gone"]:
        out.append(L(f"{_names(s['gone'])} 在下次保存后打不开",
                     f"Closed to {_names(s['gone'])} from the next save on"))
    people = [n for n in s["waits"] if n != RECOVERY and n not in look]
    if people:
        out.append(L(f"等待发放钥匙：{_names(people)}", f"Waiting for the key: {_names(people)}"))
    if s["no_pair"]:
        out.append(L(f"还没有钥匙：{_names(s['no_pair'])}", f"No key yet: {_names(s['no_pair'])}"))
    if RECOVERY in s["waits"] and not recovery:
        out.append(L("新的恢复密钥待成员确认", "A member has to confirm the new recovery key"))
    return L("；", "; ").join(out)


def conflicts(ctx: dict, paths: list[str]) -> None:
    """A conflict copy of an encrypted engagement cannot be read with another tool: whoever can
    open it gets a readable one, as an export. One from before is still an ordinary database."""
    reg, able, plain = ctx["reg"], {}, []
    for p in paths:
        path = os.path.join(ctx["home"], p)
        try:
            head = sealing.read_header(path)
            if head:
                box = ctx["box"](head["eng_key"])
                box.check(path)
                able[p] = head["eng_key"]
            elif p.startswith("engagements") and sealing.is_on(reg):
                plain.append(p)
        except (ValueError, OSError):
            continue
    if plain:
        st.warning(L("这些冲突副本没有加密，拿到文件夹的人都能读：请比较后尽快删除。  \n",
                     "These conflict copies are not encrypted, whoever has the folder can read "
                     "them. Compare them and delete them soon:  \n")
                   + "  \n".join(f"`{p}`" for p in plain))
    if not able:
        return
    p = st.selectbox(L("已加密的冲突副本，解密后下载", "Encrypted conflict copy, to download decrypted"),
                     list(able), index=None, placeholder=L("请选择", "Choose"), key="enc_conflict")
    if p:
        def make() -> tuple[bytes, None]:
            with open(os.path.join(ctx["home"], p), "rb") as f:
                return ctx["box"](able[p]).open(f.read())[0], None
        pages_exports.export_box(
            ctx, "conflict", L("解密后的冲突副本（.db）", "The decrypted conflict copy (.db)"),
            "冲突副本", os.path.basename(p), make, level="L4", about=p, eng=able[p])
        st.caption(L("下载的文件没有加密，比较后请删除。", "The downloaded file is not encrypted: delete it "
                                             "after comparing."))
