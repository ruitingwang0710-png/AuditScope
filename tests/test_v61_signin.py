"""V6.1: the sign-in. Wrong passwords cost more and more time; a name that nobody has looks like any
other; a password that is guessed first is not taken; and nobody else on the computer reads the
files of a workspace."""
import datetime as dt
import os
import stat
import threading
import time

import pytest

import pages_cn
import protect
import registry
import sealing
from engines.passwords import guessed_first
from registry import Locked, Registry, Weak
from test_v561_choices import _open
from test_v562_once import field, pick, press
from test_v563_key import errors
from test_v57_access_pages import events, shown, sign_in

PW = {"boss": "tulip-harbour-59", "pre": "maple-violin-73"}
HOME = "only-for-this-test"                                       # of "lead" in the demo workspace


@pytest.fixture
def later(monkeypatch):
    """later(60): a minute later."""
    now = [dt.datetime(2026, 12, 29, 3, 0, 0)]
    monkeypatch.setattr(registry, "_utc_now", lambda: f"{now[0]:%Y-%m-%d %H:%M:%S}")

    def go(seconds: float) -> None:
        now[0] += dt.timedelta(seconds=seconds)
    return go


@pytest.fixture
def too_quick(monkeypatch):
    """The second of two clicks, sent before the browser had the new page."""
    def go(b, sent, part: str = "") -> None:
        monkeypatch.setattr(pages_cn, "DOUBLE_CLICK", 60)
        b._look(b.at._run(sent, fragment_id=part))
        monkeypatch.setattr(pages_cn, "DOUBLE_CLICK", 0)
    return go


@pytest.fixture
def reg(tmp_path, later):
    r = Registry(str(tmp_path / "ws"))
    r.create_user("boss", "Boss", "Admin", PW["boss"])
    r.create_user("pre", "Pre", "Preparer", PW["pre"], by="boss")
    return r


def tried(reg, who, password="not-the-one"):
    """The role, None if it is wrong, or the seconds to wait."""
    try:
        return (reg.authenticate(who, password) or {}).get("role")
    except Locked as e:
        return e.seconds


# ----------------------------------------------------------------- wrong ones
def test_each_wrong_password_after_the_fifth_costs_twice_as_long(reg, later):
    assert [tried(reg, "boss") for _ in range(5)] == [None] * 5
    waits = []
    for _ in range(10):
        waits.append(tried(reg, "boss"))
        assert tried(reg, "boss", PW["boss"]) == waits[-1]         # the right one waits, too
        later(waits[-1] - 1)
        assert tried(reg, "boss", PW["boss"]) == 1
        later(1)
        assert tried(reg, "boss") is None
    assert waits == [30, 60, 120, 240, 480, 960, 1920, 3600, 3600, 3600]
    assert tried(reg, "pre", PW["pre"]) == "Preparer"              # nobody else waits
    later(3600)
    assert tried(reg, "boss", PW["boss"]) == "Admin"
    assert [tried(reg, "boss") for _ in range(6)] == [None] * 5 + [30]     # it begins again


def test_only_tries_that_were_looked_at_are_counted(reg, later):
    """Whoever keeps pressing the button does not make it longer for the person."""
    for _ in range(30):
        tried(reg, "boss")
    assert len(events(reg, "failed sign-in")) == 5
    later(30)
    assert tried(reg, "boss", PW["boss"]) == "Admin"


def test_many_at_the_same_time_wait_for_each_other(reg, monkeypatch):
    """Else all of them would look at the count before any of them is in it."""
    looked, start = [], threading.Barrier(20)

    def slow(self, password, row):
        looked.append(password)
        time.sleep(.02)
        return False
    monkeypatch.setattr(Registry, "_fits", slow)

    def one(n):
        start.wait()
        tried(reg, "boss", f"guess-number-{n}")
    at_once = [threading.Thread(target=one, args=(n,)) for n in range(20)]
    for t in at_once:
        t.start()
    for t in at_once:
        t.join()
    assert len(looked) == len(events(reg, "failed sign-in")) == 5


def test_a_new_password_ends_the_wait(reg):
    for _ in range(6):
        tried(reg, "pre")
    assert tried(reg, "pre", PW["pre"]) == 30
    reg.reset_password("pre", "velvet-anchor-14", "boss")
    assert tried(reg, "pre", "velvet-anchor-14") == "Preparer"


def test_a_clock_that_was_wrong_shuts_nobody_out(reg, later):
    later(86_400 * 300)
    for _ in range(6):
        tried(reg, "boss")
    later(-86_400 * 300)
    assert tried(reg, "boss", PW["boss"]) == "Admin"


def test_the_words_for_it():
    assert str(Locked(30)) == "连续输错密码的次数太多，请等 30 秒后再试" and Locked(30).en.endswith("30 s")
    assert "2 分钟" in str(Locked(61)) and "60 分钟" in str(Locked(3600)) and "1 min" in Locked(60).en


def test_the_question_at_an_open_window_counts_too(reg, later):
    """Asked before a password or the encryption is changed, and at the lock page."""
    for _ in range(5):
        assert reg.confirm("boss", "not-the-one") is False
    for right in (PW["boss"], "not-the-one"):
        with pytest.raises(Locked):
            reg.confirm("boss", right)
    assert tried(reg, "boss", PW["boss"]) == 30
    later(30)
    assert reg.confirm("boss", PW["boss"])
    assert [r["event"] for r in reversed(reg.access_log(6))] == ["failed sign-in"] * 5 + [
        "password confirmed"]
    assert reg.confirm("boss", PW["boss"]) and len(events(reg, "password confirmed")) == 1
    assert not reg.confirm("nobody", PW["boss"])


def test_the_page_for_a_new_key_counts_by_itself(reg, monkeypatch):
    """It has no key to sign a row with."""
    now = [1000.0]
    monkeypatch.setattr(registry.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(registry, "_wrong_admin", {})
    home, n = reg.home, len(reg.access_log(None))
    assert registry.is_admin(home, " BOSS ", PW["boss"])
    assert not registry.is_admin(home, "pre", PW["pre"])           # one
    assert not any(registry.is_admin(home, u, "x") for u in ("boss", "boss", "nobody", ""))
    with pytest.raises(Locked) as e:
        registry.is_admin(home, "boss", PW["boss"])
    assert e.value.seconds == 30
    now[0] += 31
    assert registry.is_admin(home, "boss", PW["boss"])
    assert not registry.is_admin(home, "boss", "x")                # and it begins again
    assert registry.is_admin(home, "boss", PW["boss"]) and len(reg.access_log(None)) == n


# ----------------------------------------------------------------- names
def test_a_name_that_nobody_has_costs_as_much_work(reg, monkeypatch):
    """Two ways of hashing are in use: PBKDF2, and scrypt for whoever has a key of their own."""
    with reg.write() as c:
        made = registry.hashed(PW["boss"], "10$8$1")
        registry.store_password(c, "boss", made, True)
        registry.append_log(c, "boss", "password changed", registry._mark(*made))
    reg.create_user("gone", "Gone", "Preparer", "copper-lantern-41", by="boss")
    reg.set_active("gone", False, "boss")
    work, real = [], registry._password_ok

    def counted(password, stored, salt):
        work.append(stored.rpartition("$")[0])
        return real(password, stored, salt)
    monkeypatch.setattr(registry, "_password_ok", counted)
    for who in ("boss", "pre", "gone", "nobody", "", "两个字", "x" * 200):
        work.clear()
        assert tried(reg, who) is None
        assert work == ["", "scrypt$10$8$1"], who
    assert tried(reg, "gone", "copper-lantern-41") is None
    assert (tried(reg, "boss", PW["boss"]), tried(reg, "pre", PW["pre"])) == ("Admin", "Preparer")


def test_a_password_in_the_wrong_field_does_not_stand_in_the_log(reg):
    assert tried(reg, PW["boss"], "") is None and tried(reg, PW["boss"].upper(), "x") is None
    assert tried(reg, "somebody", "x") is None
    names = [r["username"] for r in events(reg, "failed sign-in")]
    assert names[1] == names[2] == registry.nobodys(PW["boss"]) != names[0]
    assert all(len(n) == 9 and n[0] == "?" for n in names)
    with open(reg.path, "rb") as f:
        assert PW["boss"].encode() not in f.read().lower()
    for _ in range(4):
        tried(reg, "somebody")
    assert tried(reg, "somebody") == 30 and tried(reg, "someone") is None    # no list of names


# ----------------------------------------------------------------- what the person sees
def go_in(b, who, password):
    field(b, "用户名").set_value(who)
    field(b, "密码").set_value(password)
    press(b, "登录")


def test_the_page_says_how_long(home):
    b = _open(None)
    for _ in range(5):
        go_in(b, "lead", "not-the-one")
        assert errors(b) == ["用户名或密码错误，或账户已停用。"]
    go_in(b, "lead", HOME)
    told, = errors(b)
    assert told.startswith("连续输错密码的次数太多，请等 ") and told.endswith(
        " 秒后再试。忘记密码时，可以请管理员重置。") and "user" not in b.at.session_state
    b = _open(None, "en")
    field(b, "Username").set_value("lead")
    press(b, "Sign in")
    assert errors(b)[0].startswith("Too many wrong passwords in a row: try again in ")


@pytest.mark.parametrize("wrong, kind", [(0, None), (2, "caption"), (5, "warning")])
def test_who_signs_in_hears_of_the_wrong_ones_before(home, monkeypatch, wrong, kind):
    reg = Registry(home)
    monkeypatch.setattr(registry, "FIRST_WAIT", 0)
    tried(reg, "lead", HOME)
    for _ in range(wrong):
        tried(reg, "lead")
    b = _open(None)
    go_in(b, "lead", HOME)
    text = f"有人用你的用户名输错密码 {wrong} 次，最近一次是 "
    for k in ("caption", "warning"):
        assert (text in shown(b, k)) is (k == kind)
    b.click()
    assert kind is None or text in shown(b, kind)                  # it stays for this session
    b = _open(None)
    go_in(b, "lead", HOME)
    assert "输错密码" not in shown(b, "caption") + shown(b, "warning")


def test_one_click_too_many_is_one_try(home, too_quick):
    b = _open(None)
    field(b, "用户名").set_value("lead")
    field(b, "密码").set_value("not-the-one")
    field(b, "登录", button=True).click()
    sent = b.states()
    b.click()
    too_quick(b, sent)
    assert errors(b) == ["用户名或密码错误，或账户已停用。"]
    assert len(events(Registry(home), "failed sign-in")) == 1


# ----------------------------------------------------------------- passwords
@pytest.mark.parametrize("password, names, why", [
    ("13800138000", (), "只有数字"), ("2026-12-29", (), "只有数字"), ("abc-abc-abc-", (), "重复"),
    ("zq7zq7zq7", (), "重复"), ("qwer1234", (), "相邻"), ("!@#$qwer", (), "相邻"),
    ("1q2w3e4r", (), "相邻"), ("abcdefgh1", (), "相邻"), ("tyuighjk", (), "相邻"),
    ("rtyu!@#$fghj", (), "相邻"), ("Password1!", (), "常见的词"),
    ("P@ssw0rd2026", (), "常见的词"), ("woaini520", (), "常见的词"), ("Admin@123", (), "常见的词"),
    ("happysummer99", (), "常见的词"), ("r.wang2026", ("r.wang",), "用户名"),
    ("2026rwang!", ("r.wang",), "用户名"), ("AuditScope#1", (), "系统名称")])
def test_what_is_guessed_first(password, names, why):
    zh, en = guessed_first(password, names)
    assert why in zh and en.isascii() and "密码" in zh


@pytest.mark.parametrize("password, names", [
    ("tulip-harbour-59", ()), ("rwang likes marmots", ("r.wang",)), ("马蹄莲在雨里开", ()),
    ("correct horse battery staple", ()), ("Zk4!vTq9", ()), ("x" * 3 + "Lm0#p" * 2 + "Qe", ()),
    ("wangxiaoer-hai-mei-lai", ("wang",))])
def test_what_is_not(password, names):
    """No rule on capitals or symbols, and a long one may be as long as it likes."""
    assert guessed_first(password, names) is None
    Registry.check_password(password if len(password) > 7 else password * 2 + "!", *names)
    Registry.check_password(password + " 以及很多很多别的字" * 20, *names)


def test_a_weak_one_is_not_taken(reg):
    for password, why in (("Zk4!vTq", "至少 8 个字符"), ("", "至少 8 个字符"), ("password1", "常见的词"),
                          ("pre-2026", "用户名")):
        with pytest.raises(Weak, match=why) as e:
            reg.reset_password("pre", password, "boss")
        assert e.value.en.isascii()
        with pytest.raises(Weak):                                  # nor from the person
            sealing.change_password(reg, "pre", PW["pre"], password)
    with pytest.raises(Weak, match="常见的词"):                      # long enough for that, but
        sealing.change_password(reg, "pre", PW["pre"], "Password2026!")
    with pytest.raises(Weak):
        reg.create_user("newer", "N", "Preparer", "newer123", by="boss")
    assert tried(reg, "pre", PW["pre"]) == "Preparer" and reg.user("newer") is None


def test_a_refused_password_leaves_the_role_as_it_was(home):
    """Role, status and password are set together: all of it is written or nothing."""
    reg = Registry(home)
    reg.create_user("prep", "Prep", "Preparer", "maple-violin-73", by="lead")
    b = _open("14")
    pick(b, "用户", "prep", near="重置密码")
    pick(b, "设置角色", "管理员", near="重置密码")
    field(b, "重置密码").set_value("prep-2026")
    press(b, "应用", "重置密码")
    assert "密码只是在用户名或系统名称上加了几个字符" in errors(b)
    assert reg.user("prep")["role"] == "Preparer" and not events(reg, "role changed")


@pytest.mark.parametrize("lang, told, go", [
    ("zh", "属于最先被试的一批。请在“14 系统管理”的“用户”中修改你的密码。", ("用户名", "密码", "登录")),
    ("en", "those are tried first. Change your password under 'Users'", (
        "Username", "Password", "Sign in"))])
def test_a_weak_one_from_before_is_pointed_out(home, monkeypatch, lang, told, go):
    with monkeypatch.context() as m:                               # as V6.0 took it
        m.setattr(registry, "guessed_first", lambda *a: None)
        Registry(home).create_user("old", "Old", "Preparer", "password1", by="lead")
    b = _open(None, lang)
    field(b, go[0]).set_value("old")
    field(b, go[1]).set_value("password1")
    press(b, go[2])
    assert told in shown(b, "warning")


# ----------------------------------------------------------------- how long the page stays open
def test_the_time_until_the_page_is_locked(home):
    reg = Registry(home)
    assert reg.security_settings()["idle_minutes"] == 15
    for value in (4, 61, 0, -5, "30", None, 7.5):
        with pytest.raises(ValueError, match="5 – 60 分钟"):
            reg.set_security_setting("idle_minutes", value, "lead")
    b = _open("14")
    field(b, "多久没有操作就锁定（分钟）").set_value(30)
    assert "已改为 30 分钟。" in press(b, "保存", near="多久没有操作就锁定（分钟）")
    assert "30 分钟没有操作时锁定页面；120 分钟没有操作时保存、签入并退出" in shown(b, "caption")
    row, = events(reg, "security setting changed")
    assert (row["username"], row["detail"]) == ("lead", "idle_minutes: 15 -> 30")
    press(b, "保存", near="多久没有操作就锁定（分钟）")                 # the same once more
    assert len(events(reg, "security setting changed")) == 1
    reg.create_user("rev", "Rev", "Reviewer", "marble-kettle-62", by="lead")
    b = sign_in(reg, "rev", "14")
    assert "30 分钟没有操作时锁定页面" in shown(b, "caption")
    assert not [w for w in b.at.number_input if "锁定" in w.label]


# ----------------------------------------------------------------- other people on the computer
@pytest.fixture
def usual():
    """What most computers give a new file: everybody on it may read it."""
    old = os.umask(0o022)
    yield
    os.umask(old)


@pytest.mark.skipif(os.name != "posix", reason="Windows closes the user's folder as a whole")
def test_nobody_else_on_the_computer_reads_the_files(tmp_path, monkeypatch, usual):
    monkeypatch.delenv(protect.KEY_ENV)
    monkeypatch.setattr(protect, "_home", str(tmp_path / "ws"))
    reg = Registry(str(tmp_path / "ws"), local=str(tmp_path / "pc"))
    reg.create_user("boss", "Boss", "Admin", PW["boss"])
    Registry(reg.home, local=reg.local)

    def rights() -> dict:
        return {n: oct(stat.S_IMODE(os.stat(p).st_mode)) for n, p in {
            "log": reg.path, "key": protect.key_path(reg.home), "files": reg.eng_dir,
            "copy": os.path.join(reg.local, "log.copy.db"), "pc": reg.local}.items()}
    want = {"log": "0o600", "key": "0o600", "files": "0o700", "copy": "0o600", "pc": "0o700"}
    assert rights() == want
    for p in (reg.path, reg.eng_dir, os.path.join(reg.local, "log.copy.db")):
        os.chmod(p, 0o755)                                         # as V6.0 has left them
    Registry(reg.home, local=reg.local)
    assert rights() == want
