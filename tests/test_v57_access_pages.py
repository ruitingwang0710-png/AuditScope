"""V5.7: who may open which engagement - on the pages. The rules are in test_v57_access.py."""
import os
import re
import shutil
import sqlite3

import pytest
from streamlit.testing.v1 import AppTest

import access
import db
import pages_access
import protect
import registry
import security
import teamfolder
import workspace
from registry import Registry
from test_v561_choices import ROOT, Browser
from test_v562_once import field, late, pick, press, sql, twice  # noqa: F401
from test_v563_key import errors


@pytest.fixture
def people(home):
    """The demo engagement with its creator (lead, Admin); nobody else is a member."""
    reg = Registry(home)
    for u, role in (("boss", "Admin"), ("rev", "Reviewer"), ("prep", "Preparer")):
        reg.create_user(u, u.title(), role, "only-for-this-test", by="lead")
    return reg


def sign_in(reg, who: str, page: str | None = None, lang: str = "zh") -> Browser:
    at = AppTest.from_file(str(ROOT / "main.py"), default_timeout=60)
    at.session_state["lang"], at.session_state["user"] = lang, reg.user(who)
    if page:
        at.session_state["nav"] = page
    return Browser(at)


def pages(b) -> list[str]:
    return [o.split(" ")[0] for o in b._get("nav").options]


def shown(b, kind: str) -> str:
    return "\n".join(x.value for x in [*getattr(b.at.sidebar, kind), *getattr(b.at.main, kind)])


def says(b, text: str) -> bool:
    return any(text in str(getattr(x, "value", "")) for x in b.at.main)


def opened(b) -> list[str]:
    return [o for w in b.at.sidebar.selectbox for o in w.options]


def events(reg, event: str) -> list[dict]:
    return [x for x in reg.access_log(None) if x["event"] == event]


def prompts(reg) -> dict:
    return security.run_rules(security.workspace_events(reg, reg.security_settings()), "live")


def copies(tmp_path, kind: str) -> list:
    return list(tmp_path.glob(f"cfg/cache/*/eng_0001{kind}.db"))


# ----------------------------------------------------------------- members only
@pytest.mark.parametrize("who, can_open", [("prep", ["14"]), ("rev", ["14", "15"]),
                                           ("boss", ["14", "15"])])
def test_an_engagement_opens_for_its_members_only(people, who, can_open):
    b = sign_in(people, who, "9")
    assert pages(b) == can_open and opened(b) == [] and not errors(b)
    assert "你目前不是任何进行中项目的成员" in shown(b, "info")
    if who != "boss":
        assert "Boss" in shown(b, "info") and "Lead" in shown(b, "info")    # whom to ask
        assert not says(b, "华辰")                                         # not even its name
    b.at.session_state["eng_key"] = 1                                      # nor by asking for it
    b.click()
    assert opened(b) == [] and "华辰" not in shown(b, "title")
    assert all(x["eng_key"] is None for x in events(people, "view") if x["username"] == who)
    for p in can_open:
        b.choose("nav", b.option("nav", p))
        assert not errors(b)
    access.add(people, 1, who, "Preparer", "负责收入循环", "lead")
    b.click()
    assert "华辰" in opened(b) and pages(b)[0] == "0"


@pytest.mark.parametrize("page", ["14", "15"])
def test_the_pages_of_the_workspace_in_english(people, page):
    b = sign_in(people, "boss", page, "en")
    assert not errors(b) and "You are a member of no active engagement" in shown(b, "info")


def test_my_engagements(people):
    people.create_engagement("乙项目", "boss")
    b = sign_in(people, "boss", "0")
    table = next(x.value for x in b.at.dataframe if "乙项目" in x.value.to_string())
    assert opened(b) == ["乙项目"] and "华辰" not in table.to_string()


def test_the_creator_of_an_engagement_can_open_it(people):
    b = sign_in(people, "prep")
    field(b, "新审计项目名称").set_value("丙项目")
    assert "已创建审计项目 2" in press(b, "创建审计项目")
    assert opened(b) == ["丙项目"] and access.mine(people, "prep")[2]["kind"] == "creator"


def test_the_role_in_the_engagement_counts(people):
    access.add(people, 1, "rev", "Preparer", "只做编制工作", "lead")
    b = sign_in(people, "rev", "15")
    assert "本项目角色：编制人" in shown(b, "caption") and "15" in pages(b)
    assert "查看完整号码需要本项目的复核人权限" in shown(b, "caption")
    access.change(people, 1, "rev", "Reviewer", "改为负责复核", "lead",
                  access.last_moment(__import__("datetime").date(2030, 6, 30), "Asia/Shanghai"))
    b.click()
    assert "权限至 2030-06-30" in shown(b, "caption") and "本项目角色" not in shown(b, "caption")
    assert "查看完整号码需要本项目的复核人权限" not in shown(b, "caption")


# ----------------------------------------------------------------- taken away meanwhile
def test_access_that_ends_closes_the_engagement(people):
    access.add(people, 1, "prep", "Preparer", "负责收入循环", "lead")
    b = sign_in(people, "prep", "12")
    assert b.at.title[0].value == "12 审计错报管理"
    access.remove(people, 1, "prep", "转到其他项目", "lead")
    b.click()
    assert "你对“华辰”的访问权限已结束" in shown(b, "warning")
    assert opened(b) == [] and b.at.title[0].value == "14 系统管理" and not errors(b)
    flags = prompts(people)
    assert not [f for f in flags["flags"] if f["rule"] == "DS-05"]


def test_a_role_that_was_lowered_counts_at_once(people):
    b = sign_in(people, "boss", "14")
    assert any(x.label == "添加用户" for x in b.at.button)
    people.set_role("boss", "Preparer", "lead")
    b.click()
    assert pages(b) == ["14"] and not any(x.label == "添加用户" for x in b.at.button)


@pytest.mark.parametrize("lang, text", [("zh", "你的账户已停用"), ("en", "Your account was deactivated")])
def test_a_deactivated_account_is_signed_out(people, lang, text):
    access.add(people, 1, "prep", "Preparer", "负责收入循环", "lead")
    b = sign_in(people, "prep", "12", lang)
    people.set_active("prep", False, "lead")
    b.click()
    assert text in shown(b, "warning") and not b.at.sidebar.radio and not b.at.title
    assert (b.at.session_state["lang"], "user" in b.at.session_state) == (lang, False)
    row, = events(people, "signed out")
    assert (row["username"], row["detail"]) == ("system", "prep: account deactivated")
    b.click()                                                             # said once
    assert text not in shown(b, "warning")
    flags = prompts(people)
    assert not flags["flags"]


@pytest.fixture
def shared(people, monkeypatch):
    """The same workspace as a team folder; prep has checked the engagement out and changed it."""
    monkeypatch.setenv("AUDITSCOPE_TEAM", "1")
    access.add(people, 1, "prep", "Preparer", "负责收入循环", "lead")
    return Registry(people.home, team=True)


def work(tmp_path) -> None:
    c = db.connect(str(copies(tmp_path, "")[0]))
    c.execute("UPDATE legal_entities SET entity_name = '新名称'")
    c.commit()
    c.close()


@pytest.mark.parametrize("open_meanwhile", [True, False])
def test_the_work_in_a_shared_folder_is_saved_and_released(shared, tmp_path, open_meanwhile):
    """Nobody else could edit the engagement until somebody took the check-out over."""
    b = sign_in(shared, "prep", "0")
    assert teamfolder.read_lock(shared.home, 1)["user"] == "prep"
    work(tmp_path)
    access.remove(shared, 1, "prep", "转到其他项目", "lead")
    if open_meanwhile:
        b.click()
    else:
        b = sign_in(shared, "prep", "0")                                  # a day later
    assert opened(b) == [] and teamfolder.list_locks(shared.home) == []
    assert set(sql(shared.home, "SELECT entity_name FROM legal_entities")) == {"新名称"}
    assert not copies(tmp_path, "")


def test_no_copy_stays_behind(shared, tmp_path):
    lead = sign_in(shared, "lead", "0")                                   # holds the check-out
    b = sign_in(shared, "prep", "0")
    assert "只读" in "".join(x.value for x in b.at.sidebar.markdown) and copies(tmp_path, ".readonly")
    access.remove(shared, 1, "prep", "转到其他项目", "lead")
    b.click()
    assert not copies(tmp_path, ".readonly") and copies(tmp_path, "") and opened(b) == []
    lead.click()
    assert teamfolder.read_lock(shared.home, 1)["user"] == "lead"


# ----------------------------------------------------------------- emergency access
def enter(b) -> None:
    pick(b, "审计项目", "华辰") if len(opened(b)) > 1 else None
    field(b, "理由", near="时长（小时）").set_value("项目组报告数据打不开")
    press(b, "临时进入")


@pytest.mark.parametrize("team", [False, True])
def test_an_emergency_access_reads_and_ends(people, tmp_path, monkeypatch, team):
    if team:
        monkeypatch.setenv("AUDITSCOPE_TEAM", "1")
    reg = Registry(people.home, team=team)
    b = sign_in(reg, "boss", "14")
    press(b, "临时进入")                                                  # without a reason
    assert "请写明临时进入的理由" in errors(b)[0] and opened(b) == []
    enter(b)
    assert opened(b) == ["华辰"] and "临时进入（只读）" in shown(b, "warning")
    assert "只读副本" in shown(b, "info") and teamfolder.list_locks(reg.home) == []
    before = sql(reg.home, "SELECT * FROM misstatements")
    b.choose("nav", b.option("nav", "12"))
    pick(b, "新增或修改", "AJE-001")
    field(b, "错报描述").set_value("不会保存的改动")
    press(b, "保存错报")
    assert sql(reg.home, "SELECT * FROM misstatements") == before
    assert "刚才的更改没有保存" in shown(b, "warning") and not shown(b, "success")   # and it says so
    copy = db.connect(str(copies(tmp_path, ".readonly")[0]))
    assert [tuple(x) for x in copy.execute("SELECT * FROM misstatements")] == before
    copy.close()
    b.choose("nav", b.option("nav", "15"))
    assert "查看完整号码需要本项目的复核人权限" in shown(b, "caption")            # no full numbers
    assert copies(tmp_path, ".readonly")
    press(b, "结束临时进入")
    assert opened(b) == [] and "访问权限已结束" in shown(b, "warning")
    assert not copies(tmp_path, ".readonly") and not access.verify(reg)
    b.choose("nav", b.option("nav", "14"))
    enter(b)                                                              # and once more
    b.choose("nav", b.option("nav", "12"))
    two = [f for f in security.run_rules(security.workspace_events(
        reg, reg.security_settings()), "live")["flags"] if f["rule"] == "DS-08"]
    assert len(two) == 2 and all("打开模块 0 次" not in f["message"] for f in two)


def test_an_emergency_access_is_for_administrators(people):
    for who in ("rev", "prep"):
        assert not [x for x in sign_in(people, who, "14").at.button if x.label == "临时进入"]
    assert not [x for x in sign_in(people, "lead", "14").at.button if x.label == "临时进入"]


# ----------------------------------------------------------------- managing the members
def test_members_are_added_changed_and_removed(people):
    b = sign_in(people, "lead", "14")
    assert not [o for o in field(b, "要添加的用户").options if "lead" in o]    # nobody themself
    pick(b, "要添加的用户", "Prep")
    press(b, "添加成员")
    assert "请写明授权理由" in errors(b)[0]
    field(b, "授权理由").set_value("负责收入循环")
    field(b, "到期日（可不填）", near="授权理由").set_value(__import__("datetime").date(2030, 6, 30))
    assert "已将 prep 加入项目" in press(b, "添加成员")
    row = access.mine(people, "prep")[1]
    assert (row["role"], row["until"], row["reason"]) == (
        "Preparer", "2030-06-30 15:59:59", "负责收入循环")
    pick(b, "修改或移除成员", "Prep")
    pick(b, "项目角色", "复核人", near="理由")
    field(b, "理由").set_value("改为负责复核")
    press(b, "保存修改")
    assert "也只能是编制人" in errors(b)[0]                                 # by the account
    field(b, "到期日（可不填）", near="理由").set_value(None)
    pick(b, "项目角色", "编制人", near="理由")
    field(b, "理由").set_value("改为长期")
    assert "已修改 prep 的权限" in press(b, "保存修改")
    assert access.mine(people, "prep")[1]["until"] is None
    pick(b, "修改或移除成员", "Prep")
    field(b, "理由").set_value("转到其他项目")
    assert "已移除 prep" in press(b, "移除")
    assert 1 not in access.mine(people, "prep") and not access.verify(people)
    assert "转到其他项目" in "".join(x.value.to_string() for x in b.at.dataframe)


def test_a_second_click_does_nothing_more(people, twice):  # noqa: F811
    """Not an error either: "already a member" after a click that worked."""
    def rows() -> list:
        with sqlite3.connect(people.path) as c:
            return [c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                    for t in ("engagement_members", "access_log")]
    b = sign_in(people, "lead", "14")
    for text, label, said in (("授权理由", "添加成员", "已将 boss 加入项目"),
                              ("授权理由", "添加成员", "已将 prep 加入项目")):
        members, log = rows()
        field(b, text).set_value("负责收入循环")
        assert said in twice(b, label) and not errors(b)
        assert rows() == [members + 1, log + 1]
    pick(b, "修改或移除成员", "Prep")
    field(b, "理由", near="理由").set_value("转到其他项目")
    members, log = rows()
    assert "已移除 prep" in twice(b, "移除") and not errors(b)
    assert rows() == [members, log + 1] and len(access.members(people, 1)) == 2


def test_ones_own_access_can_only_be_given_back(people):
    b = sign_in(people, "lead", "14")
    save = next(x for x in b.at.button if x.label == "保存修改")
    assert save.proto.disabled                                             # boss could do it
    field(b, "理由").set_value("不再参与")
    press(b, "退出项目")
    assert opened(b) == [] and "访问权限已结束" in shown(b, "warning") and not errors(b)


def test_leaving_an_engagement_that_is_not_the_open_one(people):
    people.create_engagement("乙项目", "lead")
    b = sign_in(people, "lead", "14")
    b.choose("mem_eng", b.option("mem_eng", "乙项目"))
    pick(b, "修改或移除成员", "Lead")
    field(b, "理由").set_value("不再参与")
    assert "你已退出该项目" in press(b, "退出项目") and not errors(b)          # not "lead removed"
    assert opened(b) == ["华辰"] and "lead" not in {r["username"] for r in access.members(people, 2)}


def test_a_preparer_manages_nobody(people):
    access.add(people, 1, "prep", "Preparer", "负责收入循环", "lead")
    b = sign_in(people, "prep", "14")
    labels = {x.label for x in b.at.button}
    assert not {"添加成员", "保存修改", "移除", "临时进入", "重命名", "归档"} & labels
    assert "只有管理员和本项目的复核人可以添加" in shown(b, "caption")
    log = next(x.value for x in b.at.dataframe if "event" in x.value.columns)
    assert set(log["username"]) == {"prep"}


def test_every_event_of_the_log_has_a_name_in_chinese():
    call = re.compile(r'(?:append_log\(c, |_log\(c, by, |\.log\()'
                      r'(?:[^(),]+(?:\([^)]*\))*[^(),"]*, )?"([a-z][a-z -]+)"')
    events = {"failed sign-in", "user activated", "user deactivated", "engagement archived",
              "engagement active", "member added", "member changed", "emergency access",
              "case action rejected", "case closed", "view", "export", "reveal",
              "file encrypted", registry.RESTORED}  # by a condition or a name
    for p in ROOT.glob("*.py"):
        events |= set(call.findall(p.read_text(encoding="utf-8"))) - {"system"}     # who, not what
    assert len(events) > 30 and events <= set(pages_access.EVENTS)


# ----------------------------------------------------------------- the review
def test_the_review_on_the_page(people):
    for who in ("prep", "rev"):
        access.add(people, 1, who, "Preparer", "协助编制底稿", "lead")
    with sqlite3.connect(people.path) as c:
        c.execute("UPDATE engagement_members SET granted_at='2026-01-05 00:00:00'")
    assert "2 项项目权限待复核" in " ".join(
        x["item"] for x in security.open_items(db.connect(people.engagement_path(1)), people,
                                               me="lead"))
    b = sign_in(people, "lead", "15")
    metric = {m.label: m.value for m in b.at.metric}
    assert (metric["待你复核的权限"], metric["成员表与操作日志"]) == ("2", "✅ 一致")
    assert "你自己的权限，须由其他人复核" in shown(b, "caption")
    asked = [r for r in b.at.radio if r.options == ["保留", "移除"]]
    assert [(r.label, b.shown[r.id]) for r in asked] == [("prep", None), ("rev", None)]
    press(b, "保存复核结果")                                               # nothing is chosen for you
    assert "至少对一名成员" in errors(b)[0]
    pick(b, "prep", "保留")
    pick(b, "rev", "移除")
    assert "保留 1 人，移除 1 人" in press(b, "保存复核结果")
    assert access.mine(people, "prep") and not access.mine(people, "rev")
    assert {m.label: m.value for m in b.at.metric}["待你复核的权限"] == "0"
    with sqlite3.connect(people.path) as c:
        c.execute("UPDATE engagement_members SET role='Reviewer' WHERE username='prep'")
    b.click()
    assert "❌ 不一致" in [m.value for m in b.at.metric] and "与操作日志不一致" in errors(b)[0]


# ----------------------------------------------------------------- a workspace's first minutes
@pytest.fixture
def computer(tmp_path, monkeypatch):
    """The program in a folder of its own, where nothing has been set up yet."""
    prog = tmp_path / "program"
    prog.mkdir()
    shutil.copy(ROOT / "main.py", prog)
    for v in ("AUDITSCOPE_HOME", "AUDITSCOPE_TEAM", protect.KEY_ENV):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("AUDITSCOPE_CONFIG", str(tmp_path / "cfg"))
    monkeypatch.setattr(workspace, "onedrive_roots", lambda *a, **k: [])
    monkeypatch.setattr(protect, "_home", str(prog))
    return prog


def test_a_shared_folder_from_the_first_minute(computer, tmp_path):
    """Its first rows were signed with a key in the program's folder, and the folder had another."""
    team = str(tmp_path / "Team")
    b = Browser(AppTest.from_file(str(computer / "main.py"), default_timeout=60))
    b.choose("setup_kind", b.option("setup_kind", "OneDrive"))
    field(b, "已同步的文件夹").set_value(team)
    b.click()
    for label, text in (("用户名", "lead"), ("密码", "only-for-this-test"),
                        ("确认密码", "only-for-this-test")):
        field(b, label).set_value(text)
    press(b, "创建工作区")
    assert not errors(b) and opened(b) == ["New engagement"]
    assert os.path.exists(protect.key_path(team)) and not list(computer.glob("*.key"))
    reg = Registry(team, team=True)
    assert reg.verify_log()["ok"] and not reg.verify_log()["unchecked"]
    assert not access.verify(reg)

    os.rename(protect.key_path(team), tmp_path / "kept")                   # not synced yet
    b.click()
    assert "找不到密钥文件" in errors(b)[0]
    press(b, "先用本机工作区 / Use this computer's workspace for now")
    assert not errors(b) and workspace.load("").home == str(computer)      # the setup page again
    assert any(x.label == "创建工作区" for x in b.at.button)
