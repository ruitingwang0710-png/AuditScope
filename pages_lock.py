"""
pages_lock.py - A screen that nobody looks after (V6.1)
=======================================================
Somebody goes for a coffee, and the client's bank statements stay on the screen. After a while
without a click (15 minutes, unless an administrator sets another time) the page is covered and
asks for the password. What was being typed stays in its field. After four times as long the work
is saved, the engagement checked in and the person signed out; not while agents or a test are
running here.

The cover is drawn by a fragment that looks at the clock from time to time, and a click that comes
before it brings it up instead of doing its work (rest). It hides the page and lets no click
through; still, the browser holds what is below it, for somebody who knows the developer tools. So
the lock of the computer itself is the better one, and this is for the day when it was forgotten.
"""
from __future__ import annotations

import datetime as dt
import time

import streamlit as st
from streamlit.runtime.scriptrunner import get_script_run_ctx

import agents
import evals
import registry
import security_cases as SC
from pages_cn import L, Once, rerun_part
from screen import literal

EVERY, SOON, OUT = 20, 60, 4       # seconds between two looks, of warning, and times the minutes
LATE = 5                           # seconds in which a click still belongs to the one before

CSS = """<style>
body:has(.st-key-lock_cover) * {visibility: hidden !important;}
body:has(.st-key-lock_cover) .st-key-lock_cover,
body:has(.st-key-lock_cover) .st-key-lock_cover * {visibility: visible !important;}
.st-key-lock_cover {position: fixed; inset: 0; z-index: 10000000; background: #f3f5f9;
  align-items: center; justify-content: center;}
.st-key-lock_card {width: min(430px, 92vw) !important; margin: 0 auto !important;
  background: #fff; border: 1px solid #e2e7ef; border-radius: 14px; padding: 34px 38px 28px;
  box-shadow: 0 16px 40px rgba(16,40,80,.08);}
.st-key-lock_soon {position: fixed; right: 24px; bottom: 24px; z-index: 1000000; width: 320px;
  background: #fff; border: 1px solid #e2e7ef; border-radius: 12px; padding: 16px 18px;
  box-shadow: 0 10px 30px rgba(16,40,80,.18);}
</style>"""


def touch() -> None:
    """The person has just done something."""
    st.session_state["_active"] = time.time(), time.monotonic()


def locked() -> bool:
    return bool(st.session_state.get("_locked"))


def _idle() -> float:
    """Seconds since then. One clock stands still while the computer sleeps, the other one can be
    set back: the longer time counts."""
    wall, steady = st.session_state.get("_active") or (time.time(), time.monotonic())
    return max(time.time() - wall, time.monotonic() - steady)


def _busy() -> bool:
    """Something is running for hours that leaving would cut off."""
    return any(j.alive() for j in list(agents.JOBS.values())) or bool(evals.active())


@st.fragment(run_every=f"{EVERY}s")
def cover(reg, user: dict, sign_out) -> None:
    limit, idle = 60 * reg.security_settings()["idle_minutes"], _idle()
    if idle >= OUT * limit and not _busy():
        sign_out("left alone")
        st.rerun()
    if not locked() and idle < limit:
        if idle >= limit - SOON:
            _soon()
        return
    st.session_state["_locked"] = True
    st.markdown(CSS, unsafe_allow_html=True)
    once = Once("unlock", time.monotonic())
    with st.container(key="lock_cover"), st.container(key="lock_card"):
        st.markdown(f"### :material/lock: {L('已锁定', 'Locked')}")
        st.markdown(f"**{literal(user['display_name'])}**")
        st.markdown(L("一段时间没有操作，页面已盖住。输入你的密码继续：正在填写的内容还在原处。",
                      "Nothing was done here for a while, so the page is covered. Your password "
                      "opens it again; what you were typing is still there."))
        with st.form(once.key, border=False):
            pw = st.text_input(L("密码", "Password"), type="password", max_chars=200)
            go = st.form_submit_button(L("继续", "Go on"), type="primary", width="stretch")
        once.said()
        if st.button(L("退出，换别人登录", "Sign out"), width="stretch"):
            sign_out()
            st.rerun()
    if once(go) and pw:
        try:
            if reg.confirm(user["username"], pw):
                st.session_state["_locked"] = False
                touch()
                st.rerun()
            once.say("密码不正确。", "Wrong password.", "error")
        except (registry.Locked, registry.Changed) as e:
            once.say(f"{e}。", f"{e.en}.", "error")
        once.noted()
        rerun_part()


def here() -> tuple:
    """The module and the engagement that are chosen."""
    return st.session_state.get("nav"), st.session_state.get("eng_key")


def rest(choices) -> None:
    """In a run of the whole page, after cover(): what becomes of the rest of it.

    A click that came before the cover does not do its work. That is the usual case: a laptop wakes
    up, and the person is quicker than the next look at the clock. But the browser forgets the
    fields of a page that is not drawn. So for this click, and what follows right behind it, the
    page is drawn below the cover as if no button had been pressed. Another module or engagement
    is not, and whoever gets past the cover later on finds nothing there.

    choices(): {key: value} of the fields that have a key. After a page that was not drawn they
    are handed over to the browser, or its menu would show the first module instead of this one."""
    s = st.session_state
    if locked():
        first = s.setdefault("_late", time.monotonic())
        if here() == s.get("_place") and time.monotonic() - first < LATE:
            # The buttons of this run. Streamlit has no word of its own for it.
            get_script_run_ctx().session_state._state._reset_triggers()
            return
        s["_left_out"] = True
        st.stop()
    touch()
    s.pop("_late", None)
    if s.get("_left_out"):
        for k, v in choices().items():
            s[k] = v
        del s["_left_out"]


def _soon() -> None:
    st.markdown(CSS, unsafe_allow_html=True)
    with st.container(key="lock_soon"):
        st.markdown(L("一分钟内会锁定页面。", "The page is locked within a minute."))
        if st.button(L("我还在", "I am still here"), type="primary", width="stretch"):
            touch()
            rerun_part()


def came_before(reg, keys: dict) -> None:
    """In the sidebar: the wrong passwords before this sign-in, and one's own if it is weak."""
    n, last = keys.get("tried") or (0, None)
    if n:
        at = SC.to_local(dt.datetime.fromisoformat(last), reg.security_settings()["timezone"])
        text = L(f"你这次登录之前，有人用你的用户名输错密码 {n} 次，最近一次是 {at:%m-%d %H:%M}。"
                 "如果不是你本人，请告诉管理员。",
                 f"Before you signed in, a wrong password was tried {n} time(s) with your "
                 f"username, last on {at:%m-%d %H:%M}. If that was not you, tell an "
                 f"administrator.")
        (st.warning if n >= registry.FREE_TRIES else st.caption)(text)
    if keys.get("weak"):
        zh, en = keys["weak"]
        st.warning(L(f"{zh}。请在“14 系统管理”的“用户”中修改你的密码。",
                     f"{en}. Change your password under 'Users' on '14 Administration'."))


def settings(reg, by: str, may: bool) -> None:
    """Module 14: the rules, and for an administrator the time."""
    now = reg.security_settings()["idle_minutes"]
    st.caption(L(f"连续输错 {registry.FREE_TRIES} 次密码后，要等 {registry.FIRST_WAIT} 秒才能再试，之后每错一次"
                 f"等待时间加倍，最长 {registry.LONGEST_WAIT // 60} 分钟；登录成功或重置密码后重新计算。"
                 f"{now} 分钟没有操作时锁定页面；{OUT * now} 分钟没有操作时保存、签入并退出"
                 "（智能体或评测正在运行时除外）。",
                 f"After {registry.FREE_TRIES} wrong passwords in a row the next try has to wait "
                 f"{registry.FIRST_WAIT} seconds, then twice as long each time, at most "
                 f"{registry.LONGEST_WAIT // 60} minutes; a sign-in or a password reset starts "
                 f"the count again. After {now} minutes without a click the page is locked, after "
                 f"{OUT * now} the work is saved and checked in and the person signed out (not "
                 f"while agents or a test are running)."))
    if not may:
        return
    once = Once("idle")
    with st.form(once.key):
        new = st.number_input(L("多久没有操作就锁定（分钟）", "Lock after so many minutes"),
                              *registry.IDLE_RANGE, int(now), step=5)
        if once(st.form_submit_button(L("保存", "Save"))) and int(new) != now:
            reg.set_security_setting("idle_minutes", int(new), by)
            once.done(f"已改为 {int(new)} 分钟。", f"Set to {int(new)} minutes.")
    once.said()
