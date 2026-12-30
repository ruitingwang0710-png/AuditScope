"""V6.1: a page that nobody looks after is covered and asks for the password. Whatever a click
does then, it does not bring the page back; what was being typed is still there afterwards."""
import sqlite3
import time

import pytest
from streamlit.testing.v1 import AppTest

import agents
import evals
import pages_lock
import registry
import teamfolder
from registry import Registry
from test_v561_choices import ROOT, Browser
from test_v562_once import field
from test_v563_key import errors
from test_v57_access_pages import copies, events, shown, sign_in
from test_v58_sealing_pages import enter, team  # noqa: F401
from test_v61_signin import too_quick  # noqa: F401

PW = "only-for-this-test"                                         # of "lead" in the demo workspace
MINUTE = 60


def _open(page: str | None, lang: str = "zh") -> Browser:
    """Signed in, and the module chosen in the menu. The _open of the other tests puts it into the
    session before there is a menu. A browser is told of such a value whenever the menu is drawn;
    a menu that has forgotten the module would go unnoticed here."""
    at = AppTest.from_file(str(ROOT / "main.py"), default_timeout=60)
    at.session_state["lang"] = lang
    if page:
        at.session_state["user"] = {"username": "lead", "display_name": "Lead", "role": "Admin"}
    b = Browser(at)
    if page not in (None, "0"):
        b.choose("nav", b.option("nav", f"{page} "))
    return b


def part(b: Browser) -> str:
    """The part of the page that looks at the clock: it is sent once with the page."""
    b.clock = next((m.auto_rerun.fragment_id for m in b.at._last_run_msgs
                    if m.HasField("auto_rerun") and m.auto_rerun.interval == pages_lock.EVERY),
                   None) or b.clock
    return b.clock


def later(b: Browser, seconds: float, look: bool = True) -> None:
    """So long after the last click; look: the page has looked at the clock again."""
    b.at.session_state["_active"] = time.time() - seconds, time.monotonic() - seconds
    if look:
        b.click(fragment=part(b))


def click_there(b: Browser, text: str) -> None:
    """A button on the cover or in the note: only that part runs again."""
    fid = part(b)
    field(b, text, button=True).click()
    b._look(b.at._run(b.states(), fragment_id=fid))


def covered(b: Browser) -> bool:
    """The rule that hides the page is there, and the question for the password."""
    text = "\n".join(m.value for m in b.at.markdown)
    asked = [w for w in b.at.text_input if w.label in ("密码", "Password")]
    if ":material/lock:" not in text:
        return False
    assert asked and "body:has(.st-key-lock_cover) * {visibility: hidden" in text
    return True


def kept(b: Browser) -> dict:
    """What the browser would send: all fields of the page, but not the one for the password."""
    pw = {w.id for w in b.at.text_input if w.label == "密码"}
    return {w.id: str(w).replace('string_value: "—"\n', "") for w in b.states().widgets      # "—"
            if w.id not in pw}                                     # and nothing are the same


def write_everywhere(b: Browser) -> None:
    for w in [*b.at.text_area, *b.at.text_input]:
        if not w.disabled:
            w.set_value("写到一半的一句话")
    for w in b.at.toggle:
        w.set_value(True)
    b.click()


def unlock(b: Browser, password: str) -> None:
    field(b, "密码").set_value(password)
    click_there(b, "继续")


def test_first_a_note_then_the_cover(home):
    b = _open("0")
    for seconds in (0, 5 * MINUTE, 14 * MINUTE - 5):
        later(b, seconds)
        assert not covered(b) and "我还在" not in [x.label for x in b.at.button]
    later(b, 14 * MINUTE + 5)
    assert not covered(b) and "一分钟内会锁定页面。" in shown(b, "markdown")
    click_there(b, "我还在")
    later(b, 0)
    assert "我还在" not in [x.label for x in b.at.button]          # and the time begins again
    later(b, 15 * MINUTE + 1)
    assert covered(b) and "**Lead**" in shown(b, "markdown")
    row, = [m for m in b.at.markdown if "已锁定" in m.value]
    assert row.value == "### :material/lock: 已锁定"


def test_any_click_brings_the_page_back_to_the_start_of_the_time(home):
    b = _open("0")
    later(b, 14 * MINUTE, look=False)
    b.click()
    later_by = max(time.time() - b.at.session_state["_active"][0],
                   time.monotonic() - b.at.session_state["_active"][1])
    assert later_by < MINUTE and not covered(b)


def test_a_look_at_the_clock_is_not_a_click(home):
    b = _open("0")
    later(b, 10 * MINUTE)
    b.click(fragment=part(b))
    assert time.time() - b.at.session_state["_active"][0] > 10 * MINUTE - 1


def test_a_click_that_comes_before_the_cover_does_not_do_its_work(home):
    """The page looks at the clock every 20 seconds, and not while the computer sleeps. Whoever is
    quicker, twice even, saves nothing and gets the cover. The page is still there below it, with
    all that is in its fields."""
    def notes() -> list:
        with sqlite3.connect(Registry(home).engagement_path(1)) as c:
            return c.execute("SELECT * FROM misstatements ORDER BY mis_id").fetchall()
    b = _open("12")
    b.choose("mis_sel", b.option("mis_sel", "AJE-002"))
    mid = b.at.session_state["mis_sel"]
    write_everywhere(b)
    before, typed = notes(), kept(b)
    assert len(typed) > 20 and str(typed).count("写到一半的一句话") > 3
    later(b, 15 * MINUTE + 1, look=False)
    for _ in range(2):
        b.click(f"mis_save_{mid}")
        assert covered(b) and notes() == before
        assert typed.items() <= kept(b).items() and b.text("nav") == "12 审计错报管理"
    unlock(b, PW)
    assert not covered(b) and kept(b) == typed and notes() == before
    b.click(f"mis_save_{mid}")
    assert notes() != before and "写到一半的一句话" in str(notes())


def test_a_click_on_the_menu_that_comes_before_the_cover(home):
    """The other module is not shown to whoever this is. The person finds it open afterwards, and
    the menu knows it, too: it stood on the first module, and the next click would have led there.
    """
    b = _open("12")
    later(b, 15 * MINUTE + 1, look=False)
    b.choose("nav", "5 重要性水平")
    assert covered(b) and not b.at.title and not b.at.dataframe and not b.at.sidebar
    later(b, 0)
    unlock(b, PW)
    for _ in range(2):
        assert (b.text("nav"), b.at.title[0].value) == ("5 重要性水平", "5 重要性水平")
        b.click()


def test_locked_stays_locked(home):
    b = _open("5")
    later(b, 20 * MINUTE)
    b.click()                                                      # sent before the cover was there
    assert covered(b) and b.at.title[0].value == "5 重要性水平"
    b.at.session_state["_late"] -= pages_lock.LATE + 1
    for go in (lambda: b.click(), lambda: later(b, 0), lambda: b.click()):
        go()
        assert covered(b)
    assert not b.at.title and not b.at.sidebar                     # nothing of the client is sent
    unlock(b, PW)
    for _ in range(2):
        assert not covered(b)
        assert (b.text("nav"), b.at.title[0].value) == ("5 重要性水平", "5 重要性水平")
        b.click()
    later(b, 20 * MINUTE, look=False)                              # and the next time as the first
    b.click()
    assert covered(b) and b.at.title[0].value == "5 重要性水平"


def test_only_the_password_of_this_person_opens_it(home):
    reg = Registry(home)
    reg.create_user("other", "Other", "Admin", "marble-kettle-62", by="lead")
    b = _open("0")
    later(b, 20 * MINUTE)
    for wrong in ("marble-kettle-62", PW.upper(), PW + " "):
        unlock(b, wrong)
        assert covered(b) and errors(b) == ["密码不正确。"], wrong
    click_there(b, "继续")                                        # nothing typed: no try
    assert covered(b)
    assert [(r["username"], r["detail"]) for r in events(reg, "failed sign-in")] == [
        ("lead", "while signed in")] * 3
    unlock(b, PW)
    assert not covered(b) and b.at.title[0].value.startswith("0 ")
    assert len(events(reg, "password confirmed")) == 1


def test_the_name_on_the_cover_is_shown_as_it_is_written(home):
    with sqlite3.connect(Registry(home).path) as c:
        c.execute("UPDATE users SET display_name='*L* [x](https://evil.example/d)'")
    c.close()
    b = _open("0")
    later(b, 20 * MINUTE)
    told = [m.value for m in b.at.markdown if "evil" in m.value and m.value.startswith("**")]
    assert told and all("\\*L\\*" in x and "](https" not in x for x in told)


def test_who_tries_there_waits_like_at_the_sign_in(home):
    b = _open("0")
    later(b, 20 * MINUTE)
    for _ in range(registry.FREE_TRIES):
        unlock(b, "not-the-one")
    unlock(b, PW)
    told, = errors(b)
    assert covered(b) and told.startswith("连续输错密码的次数太多，请等 ") and told.endswith("秒后再试。")
    assert len(events(Registry(home), "failed sign-in")) == registry.FREE_TRIES


@pytest.mark.parametrize("whole", [False, True])
def test_two_quick_clicks_are_one_try(home, too_quick, whole):  # noqa: F811
    """whole: the click came together with one on the page, which then runs as a whole."""
    b = _open("0")
    later(b, 20 * MINUTE)
    b.click()                                                      # the page is gone
    field(b, "密码").set_value("not-the-one")
    fid = part(b)
    field(b, "继续", button=True).click()
    sent = b.states()
    b._look(b.at._run(sent, fragment_id="" if whole else fid))
    assert covered(b) and errors(b) == ["密码不正确。"]
    too_quick(b, sent, "" if whole else fid)
    assert covered(b) and len(events(Registry(home), "failed sign-in")) == 1
    unlock(b, PW)
    assert not covered(b)


def test_an_account_changed_meanwhile_does_not_open_it(home):
    reg = Registry(home)
    reg.create_user("other", "Other", "Admin", "marble-kettle-62", by="lead")
    b = sign_in(reg, "other", "0")
    later(b, 20 * MINUTE)
    made = registry.hashed("written-in-from-outside")
    with reg.write() as c:
        c.execute("UPDATE users SET password_hash=?, salt=? WHERE username='other'", made)
    for password in ("written-in-from-outside", "marble-kettle-62"):
        unlock(b, password)
        assert covered(b)
        b.click()
        assert covered(b)
    assert "密码不正确。" in errors(b)                                # as the table has it now
    click_there(b, "退出，换别人登录")
    assert "user" not in b.at.session_state


def test_a_deactivated_person_does_not_get_back_in(home):
    reg = Registry(home)
    reg.create_user("other", "Other", "Admin", "marble-kettle-62", by="lead")
    b = sign_in(reg, "other", "0")
    later(b, 20 * MINUTE)
    reg.set_active("other", False, "lead")
    unlock(b, "marble-kettle-62")
    assert covered(b) and errors(b) == ["密码不正确。"]
    b.click()
    assert "user" not in b.at.session_state and "你的账户已停用" in shown(b, "warning")


def test_somebody_else_can_take_over_the_computer(home):
    b = _open("0")
    later(b, 20 * MINUTE)
    click_there(b, "退出，换别人登录")
    assert "user" not in b.at.session_state and not covered(b)
    assert [w.label for w in b.at.text_input] == ["用户名", "密码"]
    assert [r["username"] for r in events(Registry(home), "sign-out")] == ["lead"]


# ----------------------------------------------------------------- and what was being typed
@pytest.mark.parametrize("page", ["4", "12", "15"])
@pytest.mark.parametrize("clicks", [0, 1, 2])
def test_what_was_typed_is_still_there(home, page, clicks):
    """clicks: sent before the cover was there, say when the cursor left a field."""
    b = _open(page)
    write_everywhere(b)
    before = kept(b)
    assert page != "12" or "写到一半的一句话" in str(before)
    later(b, 20 * MINUTE)
    for _ in range(clicks):
        b.click()
        assert covered(b) and before.items() <= kept(b).items()
    unlock(b, PW)
    assert kept(b) == before


def test_what_the_browser_has_forgotten_is_handed_over(home):
    """When nothing of the page was drawn for a while. The fields with a key get it back, and show
    it: set_value is what tells the browser."""
    b = _open("12")
    write_everywhere(b)
    typed = [w.key for w in b.at.text_area if w.key and not w.disabled]
    later(b, 20 * MINUTE)
    b.at.session_state["_late"] = time.monotonic() - pages_lock.LATE - 1
    b.click()
    assert covered(b) and not b.at.text_area
    unlock(b, PW)
    again = {w.key: w for w in b.at.text_area}
    assert typed and all(again[k].proto.set_value and again[k].value == "写到一半的一句话"
                         for k in typed)
    b.click()                                                      # once: who types now is not
    again = {w.key: w for w in b.at.text_area}                     # interrupted by an older text
    assert not any(again[k].proto.set_value for k in typed)


# ----------------------------------------------------------------- after a long while
def test_after_four_times_as_long_the_person_is_signed_out(home):
    b = _open("0")
    later(b, 60 * MINUTE - 5)
    assert covered(b)
    later(b, 60 * MINUTE + 1)
    assert "user" not in b.at.session_state
    assert "长时间没有操作，系统已保存你的工作并让你退出。请重新登录。" in shown(b, "warning")
    row, = events(Registry(home), "signed out")
    assert (row["username"], row["detail"]) == ("system", "lead: left alone")


@pytest.mark.parametrize("busy", ["agents", "test"])
def test_not_while_something_is_running_here(home, monkeypatch, busy):
    class Job:
        def alive(self):
            return True
    if busy == "agents":
        monkeypatch.setitem(agents.JOBS, "somewhere", Job())
    else:
        monkeypatch.setattr(evals, "active", lambda: True)
    b = _open("0")
    later(b, 600 * MINUTE)
    assert covered(b) and not events(Registry(home), "signed out")
    monkeypatch.undo() if busy == "test" else agents.JOBS.pop("somewhere")
    monkeypatch.setenv("AUDITSCOPE_HOME", home)
    later(b, 600 * MINUTE)
    assert "user" not in b.at.session_state


def test_a_computer_that_slept_and_a_clock_that_was_set_back(home):
    """One of the two clocks is enough."""
    b = _open("0")
    for wall, steady in ((20, 0), (0, 20), (-600, 20)):
        b.at.session_state["_active"] = (time.time() - wall * MINUTE,
                                         time.monotonic() - steady * MINUTE)
        b.click(fragment=part(b))
        assert covered(b), (wall, steady)
        unlock(b, PW)
        assert not covered(b)


# ----------------------------------------------------------------- the rest
def test_the_time_that_was_set_counts_from_the_next_look(home):
    b = _open("0")
    Registry(home).set_security_setting("idle_minutes", 5, "lead")
    later(b, 5 * MINUTE + 1)
    assert covered(b)
    unlock(b, PW)
    Registry(home).set_security_setting("idle_minutes", 60, "lead")
    later(b, 59 * MINUTE - 5)
    assert not covered(b)


def test_in_english(home):
    b = _open("0", "en")
    later(b, 14 * MINUTE + 5)
    assert "The page is locked within a minute." in shown(b, "markdown")
    later(b, 20 * MINUTE)
    text = shown(b, "markdown")
    assert covered(b) and "Locked" in text and "Nothing was done here for a while" in text
    field(b, "Password").set_value("x")
    click_there(b, "Go on")
    assert errors(b) == ["Wrong password."]
    later(b, 60 * MINUTE + 1)
    assert "Nothing was done for a long while" in shown(b, "warning")


def test_nobody_signed_in_nothing_to_lock(home):
    b = _open(None)
    b.at.session_state["_active"] = time.time() - 9999, time.monotonic() - 9999
    b.click()
    assert [w.label for w in b.at.text_input] == ["用户名", "密码"]
    assert not any(m.HasField("auto_rerun") for m in b.at._last_run_msgs)


def test_the_work_in_a_team_folder_is_saved_first(team, tmp_path):  # noqa: F811
    """Signed out after a long while: what was done is in the folder, the engagement is free for the
    others, and no readable copy stays behind."""
    b = enter("rev", "from-lead", "12")
    assert teamfolder.read_lock(team.home, 1)["user"] == "rev"

    def name(path) -> str:
        con = sqlite3.connect(path)
        try:
            return con.execute("SELECT group_name FROM engagements").fetchone()[0]
        finally:
            con.close()
    con = sqlite3.connect(copies(tmp_path, "")[0])
    con.execute("UPDATE engagements SET group_name='夜里写的'")
    con.commit()
    con.close()
    assert name(team.engagement_path(1)) != "夜里写的"
    later(b, 30 * MINUTE)                                          # covered: still checked out
    assert covered(b) and teamfolder.read_lock(team.home, 1)["user"] == "rev"
    later(b, 60 * MINUTE + 1)
    assert "user" not in b.at.session_state and "系统已保存你的工作" in shown(b, "warning")
    assert teamfolder.read_lock(team.home, 1) is None
    assert not copies(tmp_path, "") and not copies(tmp_path, ".readonly")
    assert name(team.engagement_path(1)) == "夜里写的"
