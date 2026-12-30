"""V5.8: encrypted engagement files - on the pages. The rules are in test_v58_sealing.py."""
import os
import shutil
import sqlite3

import pytest
from streamlit.testing.v1 import AppTest

import access
import registry
import sealing
import teamfolder
from registry import Registry
from sealing import RECOVERY
from test_v561_choices import ROOT, Browser
from test_v562_once import field, late, pick, press, said, twice, upload  # noqa: F401
from test_v563_key import errors
from test_v57_access_pages import copies, events, opened, pages, prompts, shown

LEAD = "only-for-this-test"                                # conftest.home: chosen by lead


def own(u: str) -> str:
    return f"{u[::-1]}-long-enough"


@pytest.fixture
def team(home, monkeypatch):
    """The demo engagement in a team folder. lead (Admin) made it, rev and prep are members, boss
    (Admin) is none. Everybody but lead has a password from lead."""
    monkeypatch.setenv("AUDITSCOPE_TEAM", "1")
    monkeypatch.setattr(registry, "SCRYPT", "4$8$1")
    reg = Registry(home, team=True)
    for u, role in (("boss", "Admin"), ("rev", "Reviewer"), ("prep", "Preparer")):
        reg.create_user(u, u.title(), role, "from-lead", by="lead")
    for u in ("rev", "prep"):
        access.add(reg, 1, u, reg.user(u)["role"], "项目组成员", "lead")
    return reg


@pytest.fixture
def on(team):
    """Encryption is on, everybody has a key and engagement 1 is encrypted: the recovery files."""
    key, files = sealing.new_recovery(2, "lead")
    lead = sealing.switch_on(team, key, 2, "lead", LEAD)
    for u in ("boss", "rev", "prep"):
        sealing.choose_password(team, u, own(u))
    assert sealing.seal_all(team, team.home, lead, "lead")["done"] == [1]
    return files


def enter(who: str, password: str, page: str | None = None, lang: str = "zh") -> Browser:
    """Through the sign-in page: the key opens with the password."""
    at = AppTest.from_file(str(ROOT / "main.py"), default_timeout=60)
    at.session_state["lang"] = lang
    b = Browser(at)
    b.at.text_input[0].set_value(who)
    b.at.text_input[1].set_value(password)
    next(x for x in b.at.button if x.label in ("登录", "Sign in")).click()
    b.click()
    if page:
        b.choose("nav", b.option("nav", page))
    return b


def head(reg, k: int = 1) -> dict | None:
    return sealing.read_header(reg.engagement_path(k))


def can_open(reg, k: int = 1) -> set[str]:
    return set(head(reg, k)["to"])


def again(b: Browser, seconds: float) -> None:
    """A part of the page that runs by itself every so many seconds, since the last click."""
    b.parts = [(m.auto_rerun.interval, m.auto_rerun.fragment_id) for m in b.at._last_run_msgs
               if m.HasField("auto_rerun")] or b.parts
    for i in [i for every, i in b.parts if every == seconds]:
        b.click(fragment=i)


def table(b: Browser, column: str):
    return next(x.value for x in b.at.dataframe if column in x.value)


# ----------------------------------------------------------------- switching it on
def test_from_the_switch_to_the_first_encrypted_file(team, twice):  # noqa: F811
    b = enter("lead", LEAD, "14")
    assert "现在没有加密" in shown(b, "warning")
    press(b, "生成恢复密钥")
    files = b.at.session_state["_keys"]["new"][1]
    assert [n[-9:] for n, _ in files] == ["-1of2.txt", "-2of2.txt"]
    assert not sealing.is_on(team)                         # not before they are kept
    for got, pw, why in (([], LEAD, "请选择恢复密钥文件"), (files[:1], LEAD, "还缺第 2 份"),
                         (sealing.new_recovery(2, "lead")[1], LEAD, "这不是需要的恢复密钥"),
                         (files, "wrong", "你的密码不正确")):
        upload(b, "恢复密钥文件…", *got)
        field(b, "你的密码").set_value(pw)
        press(b, "开启加密")
        assert why in shown(b, "error") and not sealing.is_on(team)
    upload(b, "恢复密钥文件…", *files)
    field(b, "你的密码").set_value(LEAD)
    assert "已开启加密，0 个项目已加密" in twice(b, "开启加密")
    assert len(events(team, "encryption on")) == 1
    assert b.at.session_state["_keys"]["new"] is None and head(team) is None
    assert table(b, "待办")["待办"].tolist() == ["等 prep、rev 重新登录一次"]
    press(b, "签入")

    for u in ("rev", "prep"):
        x = enter(u, "from-lead")
        assert not x.at.sidebar.radio and "设置你自己的密码" in "".join(
            m.value for m in x.at.markdown)
        for a, c, why in (("short", "short", "至少 10 个字符"), (own(u), "other", "不一致"),
                          ("from-lead", "from-lead", "至少 10 个字符")):
            field(x, "新密码").set_value(a)
            field(x, "再输入一次").set_value(c)
            press(x, "设置密码并继续")
            assert why in shown(x, "error") and head(team) is None
        field(x, "新密码").set_value(own(u))
        field(x, "再输入一次").set_value(own(u))
        press(x, "设置密码并继续")
        assert opened(x) == ["华辰"] and pages(x)[0] == "0" and not errors(x)
        if u == "rev":
            assert head(team) is None                      # prep would not be able to open it
            press(x, "签入")
    assert can_open(team) == {"lead", "rev", "prep", RECOVERY}
    assert head(team)["signer"]["name"] == "prep"
    b.click()
    assert table(b, "待办")["团队文件"].tolist() == ["🔒 已加密"]
    assert table(b, "钥匙")["钥匙"].tolist() == ["✅ 有"] * 3
    assert team.verify_log()["ok"]
    with pytest.raises(sqlite3.DatabaseError):
        sqlite3.connect(team.engagement_path(1)).execute("SELECT * FROM engagements")


def test_one_engagement_without_waiting(team, twice):  # noqa: F811
    old = enter("rev", "from-lead", "12")
    key, _ = sealing.new_recovery(1, "lead")
    sealing.switch_on(team, key, 1, "lead", LEAD)
    b = enter("lead", LEAD, "14")
    press(b, "立即加密")
    assert "有人正在编辑这个项目" in shown(b, "error") and head(team) is None
    assert "已由你签出" in shown(old, "markdown") and "已保存" not in press(old, "签入")
    assert "已加密。还没有钥匙的成员登录后" in twice(b, "立即加密", after=(sealing, "seal_all"))
    assert can_open(team) == {"lead", RECOVERY} and head(team)["signer"]["name"] == "lead"
    assert len(events(team, "file encrypted")) == 1
    assert table(b, "待办")["待办"].tolist() == ["还没有钥匙：prep、rev"] and not errors(b)
    old.click()
    assert "你登录时还没有钥匙" in shown(old, "warning") and pages(old) == ["14", "15"]


def test_only_an_administrator_switches_it_on(team):
    b = enter("rev", "from-lead", "14")
    assert not any(x.label == "生成恢复密钥" for x in b.at.button) and not errors(b)
    assert "由管理员开启" in shown(b, "caption")


# ----------------------------------------------------------------- handing out
def test_a_new_member_waits_for_the_key(team, on):
    team.set_active("boss", True, "lead")
    team.create_user("neu", "Neu", "Preparer", "from-lead", by="lead")
    b = enter("lead", LEAD, "14")
    pick(b, "要添加的用户", "Neu")
    field(b, "授权理由").set_value("负责存货循环")
    assert "登录并设置自己的密码后，请在这里发放项目钥匙" in press(b, "添加成员")
    assert table(b, "钥匙")["钥匙"].tolist() == ["✅ 有", "登录一次后生成", "✅ 有", "✅ 有"]

    x = enter("neu", "from-lead")
    field(x, "新密码").set_value(own("neu"))
    field(x, "再输入一次").set_value(own("neu"))
    press(x, "设置密码并继续")
    fp = sealing.fingerprint(sealing.user_keys(team)["neu"]["public"])
    assert "项目钥匙还没有发给你" in shown(x, "info") and pages(x) == ["14"]
    assert "lead、prep、rev" in shown(x, "info") and fp in shown(x, "markdown")
    assert not copies(__import__("pathlib").Path(team.home).parent, ".readonly")
    again(x, 5)
    assert "项目钥匙还没有发给你" in shown(x, "info")

    b.click()
    assert "neu 在等项目钥匙" in shown(b, "warning")
    b.choose("nav", b.option("nav", "0"))
    assert any("neu 在等项目钥匙" in d.value.to_string() for d in b.at.dataframe) or \
        "neu 在等项目钥匙" in shown(b, "markdown")
    b.choose("nav", b.option("nav", "14"))
    w = field(b, "发放给")
    assert fp in w.options[0]
    b.shown[w.id] = [w.options[0]]
    assert "已发放项目钥匙" in press(b, "发放钥匙")
    assert "在等项目钥匙" not in shown(b, "warning")
    assert "neu" in can_open(team)                         # lead has it checked out: at once
    again(x, 5)
    assert opened(x) == ["华辰"] and pages(x)[0] == "0" and not errors(x)
    assert [(e["username"], e["object"]) for e in events(team, "key given")] == [("lead", "neu")]


def test_nobody_gets_the_key_before_the_fingerprint_was_seen(team, on, twice):  # noqa: F811
    """Not even somebody who has a key already: their password may have been reset meanwhile, and
    the key be that of whoever reset it."""
    b = enter("lead", LEAD, "14")
    pick(b, "要添加的用户", "Boss")
    pick(b, "项目角色", "复核人", near="授权理由")
    field(b, "授权理由").set_value("复核收入循环")
    assert "请能打开项目的成员核对指纹后在这里发放钥匙" in twice(b, "添加成员")
    assert "boss" not in can_open(team) and not events(team, "key given")
    w = field(b, "发放给")
    assert w.options == ["Boss（boss）· 指纹 " + sealing.fingerprint(
        sealing.user_keys(team)["boss"]["public"])]
    b.shown[w.id] = w.options
    assert "已发放项目钥匙" in twice(b, "发放钥匙")
    assert "boss" in can_open(team) and len(events(team, "key given")) == 1
    x = enter("boss", own("boss"))
    assert opened(x) == ["华辰"] and "0" in pages(x)


def test_somebody_who_has_no_key_adds_a_member(team, on):
    """An administrator decides who is on the list, and opens nothing by it: not for somebody
    else, not for themself."""
    team.create_user("neu", "Neu", "Admin", "from-lead", by="lead")
    sealing.choose_password(team, "neu", own("neu"))
    b = enter("boss", own("boss"), "14")
    pick(b, "要添加的用户", "Neu")
    field(b, "授权理由").set_value("负责存货循环")
    assert "请能打开项目的成员核对指纹后在这里发放钥匙" in press(b, "添加成员")
    assert "能发放的成员：lead、prep、rev" in shown(b, "caption") and "neu" not in can_open(team)
    assert not any(x.label == "发放钥匙" for x in b.at.button)
    access.add(team, 1, "boss", "Reviewer", "自己加自己", "neu")
    b.click()
    assert "项目钥匙还没有发给你" in shown(b, "info") and "boss" not in can_open(team)


def test_a_removed_member_is_locked_out(team, on):
    b, x = enter("lead", LEAD, "14"), enter("prep", own("prep"))
    assert x.at.title[0].value == "0 项目概览"
    kept = shutil.copyfile(team.engagement_path(1), team.home + "/../kept.db")
    pick(b, "修改或移除成员", "Prep")
    field(b, "理由", near="理由").set_value("转到其他项目")
    press(b, "移除")
    assert can_open(team) == {"lead", "rev", RECOVERY}
    x.click()
    assert opened(x) == [] and "访问权限已结束" in shown(x, "warning") and not errors(x)
    key = x.at.session_state["_keys"]["mine"]
    with pytest.raises(sealing.NoKey):
        sealing.Box(team, 1, key, "prep").check(team.engagement_path(1))
    sealing.Box(team, 1, key, "prep").check(kept)          # what they have, they can keep


def test_whoever_works_on_it_locks_the_removed_member_out(team, on):
    """Somebody else has it checked out: nobody but them writes the file, and they do so within
    half a minute."""
    x, b = enter("rev", own("rev"), "12"), enter("lead", LEAD, "14")
    assert teamfolder.read_lock(team.home, 1)["user"] == "rev"
    access.remove(team, 1, "prep", "转到其他项目", "lead")
    b.click()
    assert "prep" in can_open(team) and "prep 在下次保存后打不开" in table(b, "待办")["待办"][0]
    assert "prep 以前的钥匙还能打开" in shown(b, "caption")
    again(x, 30)
    assert can_open(team) == {"lead", "rev", RECOVERY} and head(team)["signer"]["name"] == "rev"
    assert "已保存" in press(x, "保存") or "没有需要保存的更改" in said(x)


# ----------------------------------------------------------------- passwords
def test_a_reset_password_opens_nothing(team, on, tmp_path):
    old, b = enter("prep", own("prep"), "12"), enter("lead", LEAD, "14")
    with sqlite3.connect(copies(tmp_path, "")[0]) as c:
        c.execute("UPDATE engagements SET group_name='新名称'")
    pick(b, "用户", "prep", near="重置密码")
    field(b, "重置密码").set_value("from-lead-again")
    assert press(b, "应用") and "原来的钥匙作废" in shown(b, "caption")
    again(old, 30)                                         # the open window: saves and closes
    assert "你的密码已被重置" in shown(old, "warning") and not old.at.sidebar.radio
    assert "prep" not in can_open(team) and not teamfolder.read_lock(team.home, 1)
    key = sealing.sign_in(team, "lead", LEAD)[0]
    data = sealing.Box(team, 1, key, "lead").open(open(team.engagement_path(1), "rb").read())[0]
    assert "新名称".encode() in data
    x = enter("prep", "from-lead-again")                   # as lead could, too
    assert not x.at.sidebar.radio
    field(x, "新密码").set_value("another-one-of-lead")
    field(x, "再输入一次").set_value("another-one-of-lead")
    press(x, "设置密码并继续")
    assert "项目钥匙还没有发给你" in shown(x, "info") and "prep" not in can_open(team)
    b.click()
    assert "prep 在等项目钥匙" in shown(b, "warning")


@pytest.mark.parametrize("how", ["reset", "deactivated"])
def test_a_key_that_ended_opens_nothing_at_once(team, on, how):
    """Not only from the next save on: nobody may save this engagement for months."""
    k = team.create_engagement("乙项目", "lead")
    access.add(team, k, "rev", "Reviewer", "项目组成员", "lead")
    b = enter("lead", LEAD, "14")
    assert can_open(team, k) == can_open(team) - {"prep"} == {"lead", "rev", RECOVERY}
    pick(b, "用户", "rev", near="重置密码")
    if how == "reset":
        field(b, "重置密码").set_value("from-lead-again")
    else:
        pick(b, "状态", "停用", near="重置密码")
    assert "已更新 rev" in press(b, "应用") and not errors(b)
    assert can_open(team, k) == {"lead", RECOVERY} and can_open(team) == {"lead", "prep", RECOVERY}


def test_my_own_password(team, on, twice):  # noqa: F811
    b = enter("rev", own("rev"), "14")
    for old, new, more, why in (("wrong", "a-new-password", "a-new-password", "现在的密码不正确"),
                                (own("rev"), "a-new-password", "other", "新密码不一致"),
                                (own("rev"), "short", "short", "至少 10 个字符")):
        for label, text in (("现在的密码", old), ("新密码", new), ("再输入一次", more)):
            field(b, label).set_value(text)
        press(b, "修改密码")
        assert why in shown(b, "error") and team.confirm("rev", own("rev"))
    for label, text in (("现在的密码", own("rev")), ("新密码", "a-new-password"),
                        ("再输入一次", "a-new-password")):
        field(b, label).set_value(text)
    assert "已修改你的密码" in twice(b, "修改密码")
    b.choose("nav", b.option("nav", "0"))
    assert not errors(b) and "0" in pages(b)               # the same key: nothing to hand out
    assert opened(enter("rev", "a-new-password")) == ["华辰"]
    assert "用户名或密码错误" in shown(enter("rev", own("rev")), "error")


def test_my_own_password_in_a_local_workspace(home):
    b = enter("lead", LEAD, "14")
    for label, text in (("现在的密码", LEAD), ("新密码", "a-new-password"),
                        ("再输入一次", "a-new-password")):
        field(b, label).set_value(text)
    assert "已修改你的密码" in press(b, "修改密码")
    assert Registry(home).authenticate("lead", "a-new-password")
    assert not sealing.user_keys(Registry(home)) and "项目文件加密" not in shown(b, "subheader")


# ----------------------------------------------------------------- the recovery key
def test_emergency_access_needs_the_recovery_key(team, on):
    b = enter("boss", own("boss"), "14")
    fp = sealing.fingerprint(sealing.recovery(team)["public"])
    assert f"进入后还要选择恢复密钥文件（指纹 `{fp}`）" in shown(b, "caption")      # before it is logged
    field(b, "理由", near="时长（小时）").set_value("核对数据库状态")
    press(b, "临时进入")
    assert f"需要恢复密钥（指纹 `{fp}`）才能打开" in shown(b, "info") and "0" not in pages(b)
    upload(b, "恢复密钥文件…", *sealing.new_recovery(2, "boss")[1])
    press(b, "打开")
    assert "这不是需要的恢复密钥" in shown(b, "error") and not b.at.session_state["_keys"]["recovery"]
    assert not events(team, "opened with the recovery key")
    upload(b, "恢复密钥文件…", *on)
    press(b, "打开")
    assert "所做的更改不会保存" in shown(b, "info") and "0" in pages(b) and not errors(b)
    assert list(b.at.session_state["_keys"]["recovery"]) == [1]
    e, = events(team, "opened with the recovery key")
    assert (e["username"], e["eng_key"], e["detail"]) == ("boss", 1, fp)
    press(b, "结束临时进入")
    assert not b.at.session_state["_keys"]["recovery"] and "0" not in pages(b)
    assert [f["rule"] for f in prompts(team)["flags"]] == ["DS-08"]
    assert "boss" not in can_open(team)


def test_the_last_resort(team, on, twice):  # noqa: F811
    """Every member's password was reset."""
    for u in ("lead", "rev", "prep"):
        team.reset_password(u, "from-boss", "boss")
        sealing.choose_password(team, u, own(u) + "-2")
    x, b = enter("prep", own("prep") + "-2"), enter("boss", own("boss"), "14")
    assert "请联系：管理员" in shown(x, "info")
    assert "能发放的成员：没有" in shown(b, "caption")
    w = field(b, "发放给")
    b.shown[w.id] = [o for o in w.options if o.startswith("Prep")]
    upload(b, "恢复密钥文件…", *on)
    press(b, "用恢复密钥发放")
    assert "使用恢复密钥的理由" in shown(b, "error") and not events(team, "key given")
    field(b, "理由", near="恢复密钥文件（分成两份的，两份一起选）").set_value("全体成员都重置过密码")
    w = field(b, "发放给")
    b.shown[w.id] = [o for o in w.options if o.startswith("Prep")]
    upload(b, "恢复密钥文件…", *on)
    assert "已用恢复密钥发放项目钥匙" in twice(b, "用恢复密钥发放")
    assert len(events(team, "recovery key used")) == 1
    again(x, 5)
    assert opened(x) == ["华辰"] and "0" in pages(x) and "prep" in can_open(team)
    assert [(f["rule"], f["severity"]) for f in prompts(team)["flags"]] == [("DS-08", "High")]


def test_another_recovery_key(team, on, twice):  # noqa: F811
    """A member of each engagement says so: an administrator cannot open one by a new key."""
    k = team.create_engagement("乙项目", "rev")
    box = sealing.Box(team, 1, sealing.read_recovery([f for _, f in on]), "x")
    shutil.copyfile(teamfolder.snapshot(team.home + "/../c", 1, team.engagement_path(1), box),
                    team.engagement_path(k))
    assert sealing.seal_all(team, team.home, sealing.sign_in(team, "lead", LEAD)[0],
                            "lead")["done"] == [k]
    b = enter("lead", LEAD, "14")
    press(b, "生成恢复密钥")
    files = b.at.session_state["_keys"]["new"][1]
    upload(b, "恢复密钥文件…", *files)
    field(b, "你的密码").set_value(LEAD)
    assert "你参与的 1 个项目已改用新的" in twice(b, "更换恢复密钥")
    assert len(events(team, "recovery key replaced")) == 1
    new = sealing.recovery(team)["public"]
    assert [head(team, x)["to"][RECOVERY]["public"] == new for x in (1, k)] == [True, False]
    assert table(b, "待办")["待办"].tolist() == ["", "新的恢复密钥待成员确认"]

    x = enter("rev", own("rev"), "14")
    x.choose("eng_key", "乙项目")
    assert "新的恢复密钥 在等项目钥匙" in shown(x, "warning")
    x.choose("mem_eng", x.option("mem_eng", "乙项目"))
    w = field(x, "发放给")
    x.shown[w.id] = [w.options[0]]
    assert "已发放项目钥匙" in press(x, "发放钥匙")
    assert head(team, k)["to"][RECOVERY]["public"] == new


# ----------------------------------------------------------------- written into the database
def test_who_is_not_in_the_log_is_looked_at_first(team, on):
    """A member and their key came with another tool: the page names them and what to do."""
    with sqlite3.connect(team.path) as c:
        c.execute("INSERT INTO engagement_members (eng_key, username, role, kind, granted_by, "
                  "granted_at) VALUES (1, 'boss', 'Reviewer', 'member', 'lead', "
                  "'2026-12-26 00:00:00')")
        c.execute("UPDATE user_keys SET public=? WHERE username='prep'",
                  (sealing._new_pair("prep").public,))
    b = enter("lead", LEAD, "14")
    assert table(b, "待办")["待办"].tolist() == ["先核对 boss、prep，见“项目成员”"]
    why = shown(b, "error")
    assert "没有 boss 在本项目的权限的有效签名记录" in why and "没有 prep 现在的钥匙的有效签名记录" in why
    for who, text in ((0, "boss 在本项目的权限"), (1, "prep 现在的钥匙")):
        w = field(b, "发放给")
        b.shown[w.id] = [w.options[who]]
        press(b, "发放钥匙")
        assert f"没有 {text}的有效签名记录，可能有人直接修改了数据库，不能发放" in shown(b, "error")
    assert not events(team, "key given") and can_open(team) == {"lead", "rev", RECOVERY}
    x = enter("rev", own("rev"), "14", "en")
    assert "no valid signed row on the access of boss" in shown(x, "error")
    assert table(x, "Still to do")["Still to do"].tolist() == [
        "Look at boss, prep first: see 'Members'"]


def test_nothing_is_encrypted_before_a_doubt_is_cleared(team):
    """Not by itself: the member in doubt would be shut out. An administrator can go ahead for the
    others - but not with a recovery key that nobody knows."""
    key, _ = sealing.new_recovery(1, "lead")
    sealing.switch_on(team, key, 1, "lead", LEAD)
    for u in ("rev", "prep"):
        sealing.choose_password(team, u, own(u))
    with sqlite3.connect(team.path) as c:
        was = c.execute("SELECT public FROM recovery_keys").fetchone()
        c.execute("UPDATE user_keys SET public=? WHERE username='prep'",
                  (sealing._new_pair("prep").public,))
        c.execute("UPDATE recovery_keys SET public=?", (sealing._new_pair(RECOVERY).public,))
    b = enter("lead", LEAD, "14")
    assert head(team) is None and table(b, "待办")["待办"].tolist() == [
        "先更换恢复密钥；先核对 prep，见“项目成员”"]
    assert "没有这个恢复密钥的有效签名记录" in shown(b, "error")
    press(b, "立即加密")
    assert "没有加密：请先按上表核对" in shown(b, "error") and head(team) is None
    b.choose("nav", b.option("nav", "15"))
    assert "这个项目还没有加密：先更换恢复密钥；先核对 prep" in shown(b, "warning")
    with sqlite3.connect(team.path) as c:
        c.execute("UPDATE recovery_keys SET public=?", was)
    b.choose("nav", b.option("nav", "14"))
    assert "已加密" in press(b, "立即加密") and can_open(team) == {"lead", "rev", RECOVERY}
    assert table(b, "待办")["待办"].tolist() == ["先核对 prep，见“项目成员”"]


def only_the_accounts(b) -> bool:
    """V6.1: a row that is missing may also have been the end of an account: that is said, too."""
    told, = errors(b)
    return "请重新核对这些账号" in told


def test_an_altered_log_leaves_the_list_to_a_person(team):
    """The members and the log agree, but a row is missing: it may have been somebody's end."""
    key, _ = sealing.new_recovery(1, "lead")
    sealing.switch_on(team, key, 1, "lead", LEAD)
    with sqlite3.connect(team.path) as c:
        c.execute("DELETE FROM access_log WHERE event='encryption on'")
    sealing.replace_recovery(team, sealing.new_recovery(1, "lead")[0], 1, "lead")
    for u in ("lead", "rev", "prep"):                    # keys from after that
        team.reset_password(u, "from-boss-2", "boss")
        sealing.choose_password(team, u, own(u))
    b = enter("lead", own("lead"), "14")
    wait = "先核对 lead、prep、rev，见“项目成员”"
    assert head(team) is None and table(b, "待办")["待办"].tolist() == [wait]
    assert "lead、prep、rev 的权限在那之前就有了，可能已经结束过" in shown(b, "error")
    b.choose("nav", b.option("nav", "15"))
    assert f"这个项目还没有加密：{wait}" in shown(b, "warning")
    b.choose("nav", b.option("nav", "14"))
    assert "“立即加密”会为名单上的所有成员加密" in shown(b, "caption")
    assert "已加密" in press(b, "立即加密") and only_the_accounts(b)
    assert can_open(team) == {"lead", "rev", "prep", RECOVERY}   # an administrator said so
    b.choose("nav", b.option("nav", "15"))
    assert "已加密（AES-256-GCM，每次保存换新钥匙）。能打开的成员：lead、prep、rev" in shown(b, "success")


def test_the_review_clears_the_doubt(team):
    """Where the page sends them: whoever belongs here is kept, and the rest goes by itself."""
    sealing.switch_on(team, sealing.new_recovery(1, "lead")[0], 1, "lead", LEAD)
    for u in ("rev", "prep"):
        sealing.choose_password(team, u, own(u))
    for event in ("export", "view"):
        team.log("lead", event)
    with sqlite3.connect(team.path) as c:
        c.execute("DELETE FROM access_log WHERE event='export'")
    b = enter("lead", LEAD, "15")
    assert {m.label: m.value for m in b.at.metric}["待你复核的权限"] == "2"
    assert "请逐人重新确认" in shown(b, "warning")
    assert shown(b, "markdown").count("此后操作日志被改动过，须重新确认") == 3
    pick(b, "rev", "保留")
    pick(b, "prep", "移除")
    assert "保留 1 人，移除 1 人" in press(b, "保存复核结果") and only_the_accounts(b)
    assert head(team) is None                            # lead's own: somebody else looks at it
    press(b, "签入")
    x = enter("rev", own("rev"), "15")
    pick(x, "lead", "保留")
    assert "保留 1 人，移除 0 人" in press(x, "保存复核结果") and only_the_accounts(x)
    assert "账号和设置由管理员处理，请转告他们" in errors(x)[0]          # rev is a reviewer
    assert "请逐人重新确认" not in shown(x, "warning")
    press(x, "签入")
    assert can_open(team) == {"lead", "rev", RECOVERY}


def test_a_key_from_before_the_log_was_altered_is_marked(team, on):
    """Only its owner can say whether it is still theirs: the page asks for the comparison."""
    team.log("lead", "view")
    with sqlite3.connect(team.path) as c:
        c.execute("DELETE FROM access_log WHERE event='file encrypted'")
    access.add(team, 1, "boss", "Reviewer", "复核收入循环", "lead")
    b = enter("lead", LEAD, "14")
    w = field(b, "发放给")
    assert w.options[0].endswith(" · ⚠️ 此后操作日志被改动过") and only_the_accounts(b)
    assert "请与保管人核对指纹，不一致时立即更换" in shown(b, "warning")
    b.shown[w.id] = w.options
    assert "已发放项目钥匙" in press(b, "发放钥匙") and "boss" in can_open(team)
    k = team.create_engagement("乙项目", "lead")      # nothing stays readable because of it
    b.click()
    b.choose("eng_key", "乙项目")
    b.choose("nav", b.option("nav", "0"))
    press(b, "签入")
    assert can_open(team, k) == {"lead", RECOVERY}


def test_a_recovery_key_from_before_the_log_was_altered_is_not_confirmed(team, on):
    sealing.replace_recovery(team, sealing.new_recovery(1, "lead")[0], 1, "lead")
    team.log("lead", "export")
    team.log("lead", "view")
    with sqlite3.connect(team.path) as c:
        c.execute("DELETE FROM access_log WHERE event='export'")
    b = enter("rev", own("rev"), "14")
    assert "所以这个项目不能改用它" in shown(b, "error")
    assert table(b, "待办")["待办"].tolist() == ["先更换恢复密钥"]
    w = field(b, "发放给")
    b.shown[w.id] = w.options
    press(b, "发放钥匙")
    assert "恢复密钥启用之后被改动过，它可能已经作废，不能发放" in shown(b, "error")
    assert not events(team, "key given")
    sealing.replace_recovery(team, sealing.new_recovery(1, "lead")[0], 1, "lead")
    b.click()
    assert not errors(b) and table(b, "待办")["待办"].tolist() == ["新的恢复密钥待成员确认"]
    w = field(b, "发放给")
    b.shown[w.id] = w.options
    assert "已发放项目钥匙" in press(b, "发放钥匙")
    assert head(team)["to"][RECOVERY]["public"] == sealing.recovery(team)["public"]


# ----------------------------------------------------------------- what else can be in the way
def test_the_window_from_before(team):
    """Signed in before encryption was on: there is no key in this session."""
    b = enter("rev", "from-lead", "12")
    press(b, "签入")
    key, _ = sealing.new_recovery(1, "lead")
    lead = sealing.switch_on(team, key, 1, "lead", LEAD)
    for u in ("rev", "prep"):
        sealing.choose_password(team, u, own(u))
    assert sealing.seal_all(team, team.home, lead, "lead")["done"] == [1]
    b.click()
    assert "你登录时还没有钥匙" in shown(b, "warning") and pages(b) == ["14", "15"]
    press(b, "退出")
    assert not errors(b) and any(x.label == "登录" for x in b.at.button)


def test_work_from_before_is_not_lost(team, tmp_path):
    """One window from before encryption was on, with unsaved work, and a new one of the same
    person: the file is encrypted by the new one."""
    b = enter("rev", "from-lead", "12")
    with sqlite3.connect(copies(tmp_path, "")[0]) as c:
        c.execute("UPDATE engagements SET group_name='新名称'")
    key, _ = sealing.new_recovery(1, "lead")
    sealing.switch_on(team, key, 1, "lead", LEAD)
    sealing.choose_password(team, "prep", own("prep"))
    mine = sealing.choose_password(team, "rev", own("rev"))
    b.click()
    again(b, 30)
    assert "加密已开启。请在方便时退出，再登录一次" in shown(b, "warning") and head(team) is None
    x = enter("rev", own("rev"), "12")
    assert can_open(team) == {"lead", "prep", "rev", RECOVERY} and not errors(x)
    field(b, "保存", button=True).click()
    b.click()
    assert "没有保存" in shown(b, "error") and "你登录时还没有钥匙" in shown(b, "warning")
    assert "已保存" in press(x, "签入")
    data = sealing.Box(team, 1, mine, "rev").open(open(team.engagement_path(1), "rb").read())[0]
    assert "新名称".encode() in data


def test_leaving_an_engagement_saves_the_last_changes(team, on, tmp_path):
    b = enter("rev", own("rev"), "14")
    with sqlite3.connect(copies(tmp_path, "")[0]) as c:
        c.execute("UPDATE engagements SET group_name='新名称'")
    pick(b, "修改或移除成员", "Rev")
    field(b, "理由", near="理由").set_value("转到其他项目")
    press(b, "退出项目")
    assert opened(b) == [] and can_open(team) == {"lead", "prep", RECOVERY} and not errors(b)
    key = sealing.sign_in(team, "lead", LEAD)[0]
    data = sealing.Box(team, 1, key, "lead").open(open(team.engagement_path(1), "rb").read())[0]
    assert "新名称".encode() in data and not teamfolder.read_lock(team.home, 1)


def test_an_encrypted_folder_opened_as_a_local_one(team, on, monkeypatch):
    monkeypatch.delenv("AUDITSCOPE_TEAM")
    b = enter("lead", LEAD)
    assert "只能作为团队文件夹打开" in errors(b)[0] and head(team)
    press(b, "退出")
    assert not errors(b)


def test_a_file_that_is_damaged(team, on):
    blob = open(team.engagement_path(1), "rb").read()
    open(team.engagement_path(1), "wb").write(blob[:-100])
    b = enter("lead", LEAD)
    assert "可能还在同步" in errors(b)[0] and "版本历史" in errors(b)[0] and "0" not in pages(b)
    open(team.engagement_path(1), "wb").write(blob)
    b.click()
    assert not errors(b) and "0" in pages(b)


def put(reg, blob: bytes) -> bytes:
    """Somebody puts another file in its place; returns the right one."""
    path = reg.engagement_path(1)
    with open(path, "rb") as f:
        right = f.read()
    with open(path, "wb") as f:
        f.write(blob)
    return right


@pytest.mark.parametrize("for_all", [True, False])
def test_a_file_that_no_member_has_saved(team, on, for_all):
    """boss has made it, for everybody or for themself alone."""
    press(enter("rev", own("rev")), "签入")                 # this computer has seen the right one
    key, now = sealing.sign_in(team, "boss", own("boss"))[0], sealing.Box(team, 1, None, "").now()
    to = now if for_all else {"boss": key.public, RECOVERY: now[RECOVERY]}
    right = put(team, sealing.seal(b"SQLite format 3\x00", 1, {
        n: {"public": p, "line": []} for n, p in to.items()}, key, 5))
    b = enter("rev", own("rev"), "14")
    assert "不是由这个项目的成员保存的" in errors(b)[0] and pages(b) == ["14", "15"]
    assert not shown(b, "warning")
    x = enter("lead", LEAD, "14", "en")
    assert "was not saved by a member" in errors(x)[0] and errors(x)[0].replace("华辰", "").isascii()
    assert all(o.isascii() for w in x.at.selectbox if w.label == "User to add" for o in w.options)
    x = enter("lead", LEAD, "14")
    t = table(x, "待办")
    assert (t["团队文件"][0], t["有钥匙的成员"][0]) == ("⚠️ 不是成员保存的", "")
    assert t["待办"][0] == "可能被人换过：从 OneDrive 恢复"
    assert table(x, "钥匙")["钥匙"].tolist() == ["已生成"] * 3
    assert "以前的钥匙还能打开" not in shown(x, "caption")
    assert "不是由这个项目的成员保存的，可能被人换成了别的文件" in shown(x, "error")
    assert not any(w.label == "发放给" for w in x.at.multiselect)
    put(team, right)
    b.click()
    assert not errors(b) and "0" in pages(b) and head(team)["number"] == 1


def test_an_older_file_in_its_place(team, on, tmp_path):
    b = enter("rev", own("rev"), "12")
    with sqlite3.connect(copies(tmp_path, "")[0]) as c:
        c.execute("UPDATE engagements SET group_name='新名称'")
    older = open(team.engagement_path(1), "rb").read()
    press(b, "签入")
    assert head(team)["number"] == 2 and "这台电脑上次看到的" not in shown(b, "warning")
    put(team, older)
    b.click()
    assert "没有这台电脑上次看到的更改" in shown(b, "warning") and not errors(b)
    b.choose("nav", b.option("nav", "14"))
    assert table(b, "待办")["待办"][0] == "比上次看到的旧：见打开项目时的提示"
    assert "文件中写明由 lead 于 20" in shown(b, "warning")
    x = enter("prep", own("prep"), "12", "en")
    assert "is not in the file in the team folder" in shown(x, "warning")
    assert "(lead saved it on 20" in shown(x, "warning") and head(team)["number"] == 1
    with sqlite3.connect(copies(tmp_path, "")[0]) as c:
        c.execute("UPDATE engagements SET group_name='又一个名称'")
    press(x, "Check in")
    assert head(team)["number"] == 3 and "saw last" not in shown(x, "warning")
    event, = events(team, "older file continued")
    assert (event["username"], event["detail"][:12]) == ("prep", "number 1 of ")


def test_a_readable_file_in_its_place(team, on):
    lead = sealing.sign_in(team, "lead", LEAD)[0]
    box = sealing.Box(team, 1, lead, "lead")
    put(team, box.open(open(team.engagement_path(1), "rb").read())[0])
    b = enter("rev", own("rev"), "14")
    assert "以前已加密，现在团队文件夹中的文件却没有加密" in errors(b)[0] and "0" not in pages(b)
    x = enter("boss", own("boss"), "14")                     # an administrator, but no member
    assert table(x, "待办")["团队文件"][0] == "⚠️ 不再加密"
    assert not any(w.label == "立即加密" for w in x.at.button) and head(team) is None
    x = enter("lead", LEAD, "14")
    assert "“立即加密”" in shown(x, "error") and head(team) is None
    said = press(x, "立即加密")
    assert "已加密。" in said and "还没有钥匙的成员" not in said
    assert can_open(team) == {"lead", "rev", "prep", RECOVERY} and not errors(x)
    assert len(events(team, "readable file accepted")) == 1
    b.click()
    assert not errors(b) and "0" in pages(b)


def test_my_engagements_without_a_key(team, on):
    k = team.create_engagement("乙项目", "boss")
    access.add(team, 1, "boss", "Reviewer", "复核收入循环", "lead")
    b = enter("boss", own("boss"))
    b.choose("eng_key", "乙项目")
    b.choose("nav", b.option("nav", "0"))
    t = next(x.value for x in b.at.dataframe if "乙项目" in x.value.to_string())
    assert not errors(b) and "还没有拿到项目钥匙" in t.to_string() and k == 2


def test_two_people_at_one_computer(team, on):
    """Whoever only looks on leaves, and the copy that the other one works on was kept as a
    conflict; an agent run of theirs was stopped as well."""
    b, x = enter("lead", LEAD, "12"), enter("rev", own("rev"), "12")
    assert "Lead 正在编辑" in shown(x, "markdown")
    press(x, "退出")
    assert teamfolder.conflict_copies(team.home) == [] and not errors(x)
    b.click()
    assert "已由你签出" in shown(b, "markdown") and "没有需要保存的更改" in press(b, "签入")


def test_archived_engagements_are_encrypted_too(team):
    """Nobody opens them: the last member who signs in does it."""
    team.set_engagement_status(1, "Archived", "lead")
    key, _ = sealing.new_recovery(1, "lead")
    sealing.switch_on(team, key, 1, "lead", LEAD)
    sealing.choose_password(team, "rev", own("rev"))
    b = enter("rev", own("rev"), "14")
    assert head(team) is None and table(b, "待办")["待办"][0] == "等 prep 重新登录一次"
    assert can_open(team, 2) == {"rev", RECOVERY}          # an empty one, made as none was active
    sealing.choose_password(team, "prep", own("prep"))
    enter("prep", own("prep"))
    assert can_open(team) == {"lead", "rev", "prep", RECOVERY}
    assert head(team)["signer"]["name"] == "prep"
    b.click()
    assert table(b, "待办")["团队文件"][0] == "🔒 已加密" and not errors(b)


def test_nothing_readable_stays_after_signing_out(team, on, tmp_path):
    b = enter("rev", own("rev"))
    press(b, "签入")
    assert copies(tmp_path, ".readonly") and not copies(tmp_path, "")
    press(b, "退出")
    assert not copies(tmp_path, ".readonly") and not copies(tmp_path, "")


def test_a_conflict_copy_can_be_read_by_its_members(team, on, tmp_path):
    b = enter("prep", own("prep"), "12")
    with sqlite3.connect(copies(tmp_path, "")[0]) as c:
        c.execute("UPDATE engagements SET group_name='新名称'")
    os.remove(teamfolder.lock_path(team.home, 1))
    field(b, "保存", button=True).click()
    b.click()
    assert "项目已不由你签出" in shown(b, "error") and "团队文件夹中的冲突副本" in shown(b, "error")
    folder = os.path.join(team.home, "engagements")
    name = next(n for n in os.listdir(folder) if "conflict" in n)
    sqlite3.connect(os.path.join(folder, "eng_0001-PC.db")).execute("CREATE TABLE t (a)")
    for who, may in (("lead", True), ("boss", False)):
        x = enter(who, LEAD if who == "lead" else own(who), "14")
        assert name in shown(x, "warning") and not errors(x)
        assert "没有加密，拿到文件夹的人都能读：请比较后尽快删除。  \n`engagements/eng_0001-PC.db`" in \
            shown(x, "warning")
        assert any(w.key == "enc_conflict" for w in x.at.selectbox) == may
        if may:
            x.choose("enc_conflict", x.option("enc_conflict", "engagements"))
            assert not errors(x) and "下载的文件没有加密" in shown(x, "caption")


@pytest.mark.parametrize("who, page", [("lead", "14"), ("rev", "14"), ("boss", "14"), ("rev", "0")])
def test_in_english(team, on, who, page):
    if who == "boss":
        access.add(team, 1, "boss", "Reviewer", "review", "lead")
    b = enter(who, LEAD if who == "lead" else own(who), page, "en")
    assert not errors(b)
    if who == "boss":
        assert "its key was not handed to you yet" in shown(b, "info")
