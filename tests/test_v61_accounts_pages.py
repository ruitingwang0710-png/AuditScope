"""V6.1: what the pages say when the registry was changed past the program: at the sign-in, under
the accounts and the members, in the access review and beside the log. The rules are in
test_v61_accounts.py and test_v61_log.py."""
import re

import pytest

import access
import security
import teamfolder
from registry import RESTORED, Registry, Said
from test_v561_choices import _open
from test_v562_once import field, pick, press
from test_v563_key import errors
from test_v57_access_pages import events, says, shown, sign_in
from test_v61_keys import edit
from test_v61_tamper import RESET

PW = {u: f"{u}-harbour-59-tulip" for u in ("boss", "rev", "pre", "gone", "other", "swap")}
MINE = "event='user created' AND detail LIKE '{} (%'"


@pytest.fixture
def reg(home):
    """The demo engagement of lead. The others are members of nothing."""
    r = Registry(home)
    for u, role in (("boss", "Admin"), ("rev", "Reviewer"), ("pre", "Preparer"),
                    ("gone", "Preparer"), ("other", "Preparer"), ("swap", "Preparer")):
        r.create_user(u, u.title(), role, PW[u], by="lead")
    access.add(r, 1, "rev", "Reviewer", "复核收入循环", "lead")
    return r


def tables(b) -> str:
    return "\n".join(x.value.to_csv(index=False) for x in b.at.dataframe)


def head(b) -> list[str]:
    return [str(h) for x in b.at.dataframe for h in x.value.columns]


def note(b) -> str:
    """The red list, without the backslashes that keep its names from being Markdown."""
    return next((x.replace("\\", "") for x in errors(b) if "\n- " in x), "")


def offered(b) -> list[str]:
    """The accounts that an administrator can confirm."""
    return sorted(o.split(" · ")[0] for x in b.at.multiselect if x.form_id.startswith("vouch")
                  for o in x.options)


# ----------------------------------------------------------------- what stands there
PAST = [     # with a database tool; what an administrator reads
    ("UPDATE users SET role='Admin' WHERE username='pre'",
     "账号 pre：账号表写的是“管理员，启用”，日志记的是“编制人，启用”",
     "Account pre: the table says Admin, active, the log Preparer, active"),
    ("DELETE FROM users WHERE username='gone'", "账号 gone：日志中有，账号表中没有，已被人删掉",
     "Account gone: in the log, but gone from the table"),
    ("INSERT INTO users (username, display_name, role, active) VALUES ('mole', 'M', 'Admin', 1)",
     "账号 mole（管理员，启用）：日志中没有能证明它的记录", "Account mole (Admin, active): no valid row"),
    ("UPDATE users SET (password_hash, salt)=(SELECT password_hash, salt FROM users WHERE "
     "username='pre') WHERE username='swap'", "账号 swap：密码记录被换过，日志中没有这次修改",
     "Account swap: another password was put in"),
    ("INSERT OR REPLACE INTO security_settings (k, v) VALUES ('export_cap', '900000')",
     "设置“单次导出上限”：现在的值与日志最后记录的不同", "Setting 'Rows per export': not the value"),
    (f"UPDATE access_log SET hash='x' WHERE {MINE.format('other')}",
     "账号 other（编制人，启用）：日志中没有能证明它的记录",
     "Account other (Preparer, active): no valid row")]


@pytest.mark.parametrize("lang", [0, 1])
def test_who_reads_what(reg, home, lang):
    """All of it an administrator, on both pages, with a list to choose from: all accounts of which
    nothing was said since the altered row. A reviewer reads it in the access review and passes it
    on. Somebody else sees nothing of it."""
    edit(home, *(sql for sql, *_ in PAST))
    name = ("zh", "en")[lang]
    for page in ("14", "15"):
        b = sign_in(reg, "boss", page, name)
        assert all(x[1 + lang] in note(b) for x in PAST), note(b)
        assert ("请转告他们", "please tell them")[lang] not in note(b)
        assert ("请重新核对这些账号", "Check these again")[lang] in note(b)
        assert offered(b) == ["boss", "lead", "mole", "other", "pre", "rev"]
    assert ("设置与操作日志不一致", "Accounts or settings that differ")[lang] in "\n".join(
        x["item" if not lang else "item_en"] for x in security.open_items(
            _con(home), Registry(home), me="boss"))
    b = sign_in(reg, "rev", "15", name)
    assert PAST[0][1 + lang] in note(b) and not offered(b)
    assert ("请转告他们", "please tell them")[lang] in note(b)
    assert not errors(sign_in(reg, "rev", "14", name))
    edit(home, "UPDATE users SET role='Preparer' WHERE username='pre'")
    assert not errors(sign_in(reg, "pre", "14", name))


def _con(home):
    import db
    return db.connect(Registry(home).engagement_path(1))


def test_nothing_is_said_when_all_is_well(reg):
    for page in ("14", "15"):
        b = sign_in(reg, "boss", page)
        assert not errors(b) and not offered(b)


def test_a_name_from_the_table_cannot_be_a_picture(reg, home):
    """Whoever writes into the table also chooses the name. It is shown as it is written."""
    edit(home, "INSERT INTO users (username, display_name, role, active) VALUES "
               "('**b** ![x](https://evil.example/a)', 'M', 'Admin', 1)")
    told = next(x for x in errors(sign_in(reg, "boss", "14")) if "evil" in x)
    assert "![x](https" not in told and "**" not in told and "\\*\\*b\\*\\*" in told


def test_a_name_in_the_review_is_shown_as_it_is_written(reg, home):
    edit(home, "UPDATE users SET display_name='*R* [x](https://evil.example/b)' "
               "WHERE username='rev'")
    b = sign_in(reg, "lead", "15")
    told = [m.value for m in b.at.markdown if "evil" in m.value]
    assert told and all("\\*R\\*" in x and "](https" not in x for x in told)


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_a_name_from_the_file_of_a_check_out(reg, home, monkeypatch, lang):
    """Anybody who has the team folder can write into that file."""
    monkeypatch.setenv("AUDITSCOPE_TEAM", "1")
    name = "*B* [x](https://evil.example/c)"
    teamfolder._write_json(teamfolder.lock_path(home, 1), teamfolder._new_lock(
        1, reg.engagement_path(1), "boss", name, name, None))
    b = sign_in(reg, "lead", "0", lang)
    for told in (shown(b, "info"), shown(b, "markdown")):               # the person, the computer
        assert told.count("\\*B\\*") == 2 and "](https" not in told


# ----------------------------------------------------------------- confirming
CHECKED = "核对过、现在的角色和状态正确的账号"


@pytest.mark.parametrize("lang", [0, 1])
def test_an_administrator_confirms(reg, home, lang):
    name = ("zh", "en")[lang]
    assert Registry(home).authenticate("pre", PW["pre"])                    # notes the password
    edit(home, f"UPDATE access_log SET hash='x' WHERE {MINE.format('pre')}",
         "UPDATE users SET role='Admin' WHERE username='rev'")
    b = sign_in(reg, "boss", "14", name)
    label = (CHECKED, "Accounts whose role and status you have checked and found right")[lang]
    go = ("确认", "Confirm")[lang]
    press(b, go, label)
    assert ("请至少选择一个账号", "Choose at least one account")[lang] in errors(b)
    w = field(b, label)
    b.shown[w.id] = [next(o for o in w.options if o.startswith("pre · "))]
    assert ("已确认 1 个账号，并记入操作日志。", "1 accounts confirmed, with a row in the log.")[
        lang] in press(b, go, label)
    row = events(reg, "account confirmed")
    assert [(r["username"], r["detail"]) for r in row] == [("boss", "pre (Preparer)")]
    b.click()
    assert offered(b) == ["boss", "lead", "rev"]                            # still to look at
    assert Registry(home).authenticate("pre", PW["pre"])["role"] == "Preparer"


def test_ones_own_account_somebody_else_confirms(reg, home):
    edit(home, f"DELETE FROM access_log WHERE {MINE.format('gone')}")       # all are to be checked
    b = sign_in(reg, "boss", "14")
    w = field(b, CHECKED)
    b.shown[w.id] = [next(o for o in w.options if o.startswith("boss · "))]
    press(b, "确认", CHECKED)
    assert "自己的账号须由另一位管理员确认" in errors(b) and not events(reg, "account confirmed")


@pytest.mark.parametrize("by, may", [("pre", False), ("rev", False), ("lead", True),
                                     ("system", True)])
def test_what_only_an_administrator_can_do(reg, by, may):
    """Also when a page has forgotten to ask."""
    for what in (lambda: reg.create_user("new", "New", "Admin", "velvet-anchor-14", by=by),
                 lambda: reg.set_role("gone", "Reviewer", by),
                 lambda: reg.set_active("gone", False, by),
                 lambda: reg.reset_password("gone", "velvet-anchor-14", by),
                 lambda: reg.confirm_accounts(["gone"], by),
                 lambda: reg.set_engagement_status(1, "Archived", by)):
        if may:
            what()
        else:
            with pytest.raises(Said, match="只有管理员可以这样做"):
                what()
    assert ("new" in [u["username"] for u in reg.list_users()]) == may
    assert bool(reg.list_engagements()) != may


# ----------------------------------------------------------------- signing in
@pytest.mark.parametrize("lang", ["zh", "en"])
@pytest.mark.parametrize("alone", [False, True])
def test_an_altered_account_does_not_sign_in(reg, home, lang, alone):
    """With whose help it opens again depends on whether there is another administrator."""
    who = "lead" if alone else "pre"
    if alone:
        reg.set_active("boss", False, "lead")
    pw = {"lead": "only-for-this-test"}.get(who, PW["pre"])
    edit(home, f"UPDATE access_log SET hash='x' WHERE {MINE.format(who)}")
    b = _open(None, lang)
    field(b, L(lang, "用户名", "Username")).set_value(who)
    field(b, L(lang, "密码", "Password")).set_value(pw)
    press(b, L(lang, "登录", "Sign in"))
    told = "\n".join(errors(b))
    assert L(lang, "这个账号与操作日志对不上", "This account is not as the log has it") in told
    assert (L(lang, "请从备份放回", "from your backup") in told) == alone
    assert (L(lang, "权限复核", "Access review") in told) == (not alone)
    assert not b.at.sidebar.radio and events(reg, "sign-in refused")[0]["username"] == who
    assert not events(reg, "sign-in")


def L(lang, zh, en):
    return zh if lang == "zh" else en


# ----------------------------------------------------------------- members
@pytest.mark.parametrize("lang", ["zh", "en"])
def test_a_member_the_log_does_not_know(reg, home, lang):
    edit(home, "INSERT INTO engagement_members (eng_key, username, role, kind, granted_by, "
               "granted_at) VALUES (1, 'pre', 'Reviewer', 'member', 'lead', '2026-12-01 00:00:00')")
    b = sign_in(reg, "lead", "14", lang)
    assert L(lang, "日志中没有，不能打开", "not in the log: closed to them") in tables(b)
    b = sign_in(reg, "lead", "15", lang)
    assert any(L(lang, "以下权限与操作日志不一致", "This access differs from the log") in x
               for x in errors(b))
    assert says(b, L(lang, "系统按较低的一方执行：日志中没有的授权打不开项目",
                     "The lower of the two counts: what the log does not know opens nothing"))
    assert L(lang, "日志中没有这次授权，不能打开项目", "Not in the log, so it opens nothing") in shown(
        b, "markdown")
    b = sign_in(reg, "pre", "14", lang)                # and it opens nothing for them
    assert not [o for w in b.at.sidebar.selectbox for o in w.options]
    assert L(lang, "你目前不是任何进行中项目的成员", "You are a member of no active engagement") in shown(
        b, "info")


def test_who_can_be_added_as_a_member(reg, home):
    """Somebody whom only the table calls a member, in the usual way; not somebody whose account the
    log has as deactivated, whatever the table says."""
    reg.set_active("gone", False, "lead")
    edit(home, "INSERT INTO engagement_members (eng_key, username, role, kind, granted_by, "
               "granted_at) VALUES (1, 'pre', 'Reviewer', 'member', 'lead', '2026-12-01 00:00:00')",
         "UPDATE users SET active=1 WHERE username='gone'")
    b = sign_in(reg, "lead", "14")
    names = sorted(o.split("（")[0] for o in field(b, "要添加的用户").options)
    assert names == ["Boss", "Other", "Pre", "Swap"], names
    pick(b, "要添加的用户", "Pre")
    pick(b, "项目角色", "编制人", near="要添加的用户")
    field(b, "授权理由").set_value("负责收入循环")
    assert "已将 pre 加入项目" in press(b, "添加成员")
    assert access.mine(Registry(home), "pre")[1]["role"] == "Preparer"


# ----------------------------------------------------------------- the log
@pytest.mark.parametrize("lang", ["zh", "en"])
def test_what_this_computer_remembers(reg, home, lang):
    """An altered row with what stood in it, for administrators: a reviewer may not read every
    row. The row that was taken out is in the log again."""
    reg.log("pre", "export", "secret.xlsx")
    sign_in(reg, "lead", "15", lang)                                         # it has seen them all
    edit(home, "UPDATE access_log SET detail='nothing' WHERE detail='secret.xlsx'",
         "DELETE FROM access_log WHERE event='member added' AND object='rev'")
    check, column = L(lang, ("校验日志完整性", "这台电脑记得的原文"),
                      ("Check the log", "What this computer remembers"))
    b = sign_in(reg, "lead", "15", lang)
    press(b, check)
    assert column in head(b) and "secret.xlsx" in tables(b)
    assert len(events(reg, RESTORED)) == 2
    for text in (L(lang, "“补记缺失的日志”：", "'row restored':"),
                 L(lang, "以“#”开头的 8 位字符", "Objects that begin with '#'")):
        assert says(b, text)
    assert any(L(lang, "条操作日志消失后由电脑自动补记", "had disappeared and were added again") in x[
        L(lang, "item", "item_en")] and x["priority"] == "High"
        for x in security.open_items(_con(home), Registry(home), me="lead"))
    b = sign_in(reg, "rev", "15", lang)
    press(b, check)
    assert column not in head(b) and any(L(lang, "处问题", "problems") in x for x in errors(b))


@pytest.mark.parametrize("lang, ok, back", [
    ("zh", "完整：", r"其中 \d 条是原记录消失后补记的"),
    ("en", "Intact:", r"\d of them stand for rows that had disappeared")])
def test_a_log_that_is_whole_again(reg, home, lang, ok, back):
    """The newest rows were cut off and the counter set back: no number is missing any more. Only
    this computer knows, and says so."""
    check = L(lang, "校验日志完整性", "Check the log")
    reg.log("pre", "export", "secret.xlsx")
    b = sign_in(reg, "lead", "15", lang)
    press(b, check)
    assert ok in shown(b, "success") and not re.search(back, shown(b, "success"))
    edit(home, "DELETE FROM access_log WHERE log_id>=(SELECT log_id FROM access_log WHERE "
               "detail='secret.xlsx')", RESET)
    b = sign_in(reg, "lead", "15", lang)
    press(b, check)
    assert ok in shown(b, "success") and re.search(back, shown(b, "success"))
    assert "secret.xlsx" in tables(b)


def test_the_notes_come_only_with_such_rows(reg, home):
    b = sign_in(reg, "lead", "15")
    assert not says(b, "补记缺失的日志”：") and not says(b, "以“?”开头的用户名")
    Registry(home).authenticate("nobody-here", "x")
    b.click()
    assert says(b, "以“?”开头的用户名") and "nobody-here" not in tables(b)
