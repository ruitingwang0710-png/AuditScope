"""V6.1: the key that has signed the log. With another one nobody can say who is an administrator,
so the program stops before the sign-in. And when a key was replaced, by the page for it or without
a word by a version up to V5.6.3, everybody still gets in, with no more than table and log say."""
import os
import pathlib
import sqlite3

import pytest

import access
import db
import logcopy
import protect
import registry
import security
from registry import Changed, Registry
from test_v561_choices import _open
from test_v562_once import field, press
from test_v563_key import FILE, errors, key
from test_v57_access_pages import events, shown, sign_in

PW = {"boss": "tulip-harbour-59", "pre": "maple-violin-73", "gone": "copper-lantern-41"}
AS_BEFORE = {"boss": "Admin", "pre": "Preparer", "gone": None}
MORE = ("UPDATE users SET role='Admin' WHERE username='pre'",      # with another tool
        "UPDATE users SET active=1 WHERE username='gone'")


@pytest.fixture
def ws(tmp_path, monkeypatch):
    """A folder that will have a key file of its own, as main.py uses it."""
    monkeypatch.delenv(protect.KEY_ENV)
    monkeypatch.setattr(protect, "_home", None)
    protect.use_home(str(tmp_path / "ws"))
    return str(tmp_path / "ws")


@pytest.fixture
def day(monkeypatch):
    """day("2026-12-20"): from now on it is that day."""
    return lambda x: monkeypatch.setattr(registry, "_utc_now", lambda: f"{x} 01:00:00")


def people(home, **kw) -> tuple[Registry, int]:
    reg = Registry(home, **kw)
    reg.create_user("boss", "Boss", "Admin", PW["boss"])
    reg.create_user("pre", "Pre", "Preparer", PW["pre"], by="boss")
    reg.create_user("gone", "Gone", "Admin", PW["gone"], by="boss")
    reg.set_active("gone", False, "boss")
    k = reg.create_engagement("甲项目", "boss")
    access.add(reg, k, "pre", "Preparer", "执行审计程序", "boss")
    return reg, k


def another_key(home: str) -> bytes:
    """There is another key in place of the one so far, whose file is returned."""
    path = protect.key_path(home)
    with open(path, "rb") as f:
        first = f.read()
    os.remove(path)
    protect.new_key(home)
    protect._cache.clear()
    return first


def put_back(home: str, data: bytes) -> None:
    with open(protect.key_path(home), "wb") as f:
        f.write(data)
    protect._cache.clear()


def edit(home: str, *sql) -> None:
    with sqlite3.connect(os.path.join(home, protect.REGISTRY)) as c:
        for q in sql:
            c.execute(q)
    c.close()


def roles(home: str, **kw) -> dict:
    reg, got = Registry(home, **kw), {}
    for u in PW:
        try:
            got[u] = (reg.authenticate(u, PW[u]) or {}).get("role")
        except Changed:
            got[u] = "refused"
    return got


# ----------------------------------------------------------------- does the key fit?
def test_which_key_has_signed_the_log(ws, tmp_path):
    pc = str(tmp_path / "pc")
    os.makedirs(ws)
    assert registry.other_key(ws) is None                         # a folder without a workspace
    people(ws, local=pc)
    Registry(ws, local=pc)                                        # it has seen the rows now
    own = protect.keys().fingerprint
    assert registry.other_key(ws) is None is registry.other_key(ws, pc)
    first = another_key(ws)
    assert registry.other_key(ws) == own == registry.other_key(ws, pc)
    edit(ws, "UPDATE access_log SET key_id=NULL")                 # before V5.6.3
    assert registry.other_key(ws) == ""
    put_back(ws, first)
    assert registry.other_key(ws) is None
    for _ in range(25):                                           # a computer with another key
        edit(ws, "INSERT INTO access_log (username, event, hash, prev_hash, key_id) VALUES "
                 "('boss', 'view', hex(randomblob(32)), 'x', 'aaaa')")
    assert registry.other_key(ws) is None                         # older rows fit
    # somebody has spoilt all rows: whoever has seen them knows better
    edit(ws, "UPDATE access_log SET hash=hex(randomblob(32)), key_id='aaaa'")
    assert (registry.other_key(ws), registry.other_key(ws, pc)) == ("aaaa", None)
    assert logcopy.knows_key(pc) and not logcopy.knows_key(str(tmp_path / "new"))
    reg = Registry(ws, local=pc)
    assert {u: x[1] for u, x in reg.proved().items()} == {"boss": True, "pre": True, "gone": False}


# ----------------------------------------------------------------- replaced without a word
@pytest.mark.parametrize("sql", [(), MORE], ids=["", "edited"])
@pytest.mark.parametrize("named", [True, False])
@pytest.mark.parametrize("members", ["", "V6.0", "first key"])
def test_an_older_version_has_made_a_new_key(ws, day, named, members, sql):
    """Up to V5.6.3 the next click did that when the file was gone, and wrote nothing down. V6.1
    must not shut out the people of such a workspace. named: a row names its key since V5.6.3.
    members: straight from V5.6; by way of V6.0, which has noted them; a computer with an older
    version made the key after that."""
    day("2026-12-20")
    _reg, k = people(ws)
    another_key(ws)
    day("2026-12-22")
    with sqlite3.connect(os.path.join(ws, protect.REGISTRY)) as c:
        for u in ("boss", "pre", "boss"):
            registry.append_log(c, u, "sign-in")
        c.execute("UPDATE access_log SET object=NULL WHERE event='user created'")
        if not named:
            c.execute("UPDATE access_log SET key_id=NULL")
        if members != "first key":
            c.execute("UPDATE access_log SET event='view' WHERE event LIKE 'member%'")
            c.execute("UPDATE access_log SET eng_key=NULL")         # it stood in the text only
            c.execute("DROP TABLE engagement_members")
        day("2026-12-26")
        if members == "V6.0":
            c.execute(registry.MEMBERS)
            for u, role in (("boss", "Reviewer"), ("pre", "Preparer")):
                registry.add_member(c, k, u, role, "system", kind="carried")
                registry.append_log(c, "system", "access carried over",
                                    f"{role}: from before V5.7", eng_key=k, obj=u)
        registry.append_log(c, "boss", "sign-in")
    c.close()
    edit(ws, *sql)
    day("2026-12-30")
    assert roles(ws) == AS_BEFORE
    reg = Registry(ws)
    assert [[*access.mine(reg, u)] for u in PW] == [[k], [k], []]
    assert access.mine(reg, "pre")[k]["rights"] == "Preparer" and access.verify(reg) == []
    assert len(events(reg, "account carried over")) == 3          # once is enough
    # whoever spoils such a row from now on is not carried over again
    edit(ws, "UPDATE users SET role='Admin' WHERE username='pre'",
         "UPDATE access_log SET detail='pre (Admin)' WHERE detail='pre (Preparer)'")
    assert roles(ws)["pre"] == "refused"


def test_not_after_the_day_v61_came_out(ws, day):
    """From then on a key without a word is no older version's: it may be an attacker's."""
    day("2026-12-20")
    people(ws)
    another_key(ws)
    day("2026-12-30")
    with sqlite3.connect(os.path.join(ws, protect.REGISTRY)) as c:
        registry.append_log(c, "boss", "sign-in")
    c.close()
    assert roles(ws) == {"boss": "refused", "pre": "refused", "gone": None}
    assert not events(Registry(ws), "account carried over")


@pytest.mark.parametrize("sql", [
    "UPDATE access_log SET detail='pre (Admin)' WHERE detail='pre (Preparer)'",
    "DELETE FROM access_log WHERE event='user deactivated'",
    "UPDATE access_log SET hash='x' WHERE log_id=(SELECT MAX(log_id) FROM access_log)"])
def test_an_altered_row_does_not_pass_for_one_of_a_lost_key(ws, day, sql):
    """In a workspace from before V5.6.3 the rows do not name their key. The first ones may be of a
    lost one; one in the middle, or one that is gone, is an edit."""
    day("2026-12-20")
    reg, _k = people(ws)
    reg.log("boss", "sign-in")
    edit(ws, "UPDATE access_log SET key_id=NULL", *MORE, sql)
    day("2026-12-30")
    got = roles(ws)
    assert got["pre"] != "Admin" and got["boss"] == "Admin"
    assert not events(Registry(ws), "account carried over") and access.past_the_program(
        Registry(ws))


# ----------------------------------------------------------------- replaced by the page
def test_a_new_key_gives_nobody_more(ws):
    """Whoever has written into a table may have waited for this. The lower of both counts, and
    one that no row tells of gets nothing."""
    reg, k = people(ws)
    reg.set_role("pre", "Reviewer", "boss")
    access.change(reg, k, "pre", "Reviewer", "复核收入循环", "boss")
    other = reg.create_engagement("乙项目", "boss")
    edit(ws, *MORE, "INSERT INTO users (username, display_name, role, password_hash, salt) SELECT "
         "'extra', 'Extra', 'Admin', password_hash, salt FROM users WHERE username='pre'",
         f"INSERT INTO engagement_members (eng_key, username, role, kind, granted_by, granted_at) "
         f"VALUES ({other}, 'pre', 'Reviewer', 'member', 'boss', '2026-12-01 00:00:00')")
    another_key(ws)
    assert set(roles(ws).values()) == {"refused"}                  # nobody can say so far
    Registry(ws).key_replaced("boss")
    assert roles(ws) == {"boss": "Admin", "pre": "Reviewer", "gone": None}
    reg = Registry(ws)
    assert reg.user("extra") is None and [*access.mine(reg, "pre")] == [k]
    assert [(x["eng_key"], x["username"]) for x in access.verify(reg)] == [(other, "pre")]
    assert [*access.mine(reg, "boss")] == [k, other]
    assert sorted(r["detail"] for r in events(reg, "account carried over")) == [
        "boss (Admin)", "gone (Admin), inactive", "pre (Reviewer)"]


def test_a_new_key_signs_no_member_that_somebody_made_up(ws):
    """With the key gone nobody can check the rows, and whoever has the file writes into them what
    they like: here that they have made the engagement themself, and nothing on any member."""
    _reg, k = people(ws)
    edit(ws, "UPDATE access_log SET event='view' WHERE event LIKE 'member %'",
         "UPDATE access_log SET username='pre' WHERE event='engagement created'",
         "DELETE FROM engagement_members")
    another_key(ws)
    Registry(ws).key_replaced("boss")
    reg = Registry(ws)
    assert roles(ws) == AS_BEFORE and not events(reg, "access carried over")
    assert not any(access.mine(reg, u) for u in PW)
    access.add(reg, k, "pre", "Preparer", "执行审计程序", "boss")
    assert [*access.mine(Registry(ws), "pre")] == [k]


def test_the_page_asks_the_log_too(ws):
    """Who is an administrator only in the table makes no new key."""
    people(ws)
    edit(ws, *MORE)
    os.remove(protect.key_path(ws))
    assert [registry.is_admin(ws, u, PW[u]) for u in PW] == [True, False, False]


def test_the_first_key_comes_back(ws, tmp_path):
    """Then the rows of the second one cannot be checked. Nobody is shut out, and what was changed
    in between waits for an administrator."""
    reg, k = people(ws)
    first = another_key(ws)
    Registry(ws).key_replaced("boss")
    reg = Registry(ws)
    reg.set_role("pre", "Reviewer", "boss")
    reg.create_user("new", "New", "Preparer", "walnut-engine-88", by="boss")
    reg.create_user("other", "Other", "Admin", "saffron-ladder-27", by="boss")
    put_back(ws, first)
    assert registry.other_key(ws) is None
    assert roles(ws) == AS_BEFORE                                  # pre: the lower one
    reg = Registry(ws)
    assert [[*access.mine(reg, u)] for u in PW] == [[k], [k], []]
    assert not events(reg, "account confirmed") and len(events(reg, "account carried over")) == 3
    assert {"pre", "new", "other"} <= set(access.to_confirm(reg))
    with pytest.raises(Changed) as e:
        reg.authenticate("new", "walnut-engine-88")
    assert "请管理员" in str(e.value)
    reg.confirm_accounts(["pre", "new"], "boss")
    assert reg.authenticate("pre", PW["pre"])["role"] == "Reviewer"
    reg.reset_password("new", "walnut-engine-89", "boss")
    assert reg.authenticate("new", "walnut-engine-89")["role"] == "Preparer"


# ----------------------------------------------------------------- before the sign-in
@pytest.fixture
def filed(home, monkeypatch):
    """The demo workspace with its key in a file."""
    path = protect.key_path(home)
    with open(path, "w") as f:
        f.write(FILE.format(os.environ[protect.KEY_ENV]))
    monkeypatch.delenv(protect.KEY_ENV)
    monkeypatch.setattr(protect, "_home", home)
    return path


def nobody_gets_in(b) -> tuple[str, str]:
    assert not b.at.text_input and not b.at.button and not b.at.sidebar.selectbox
    zh, en = errors(b)
    assert zh.startswith("**密钥与这个工作区对不上：**") and "所以暂时不能登录" in zh
    assert en.startswith("**The key does not fit this workspace:**") and "nobody can sign in" in en
    return zh, en


def test_the_wrong_file(filed, home):
    own = protect.keys().fingerprint
    with open(filed) as f:
        right = f.read()
    with open(filed, "w") as f:
        f.write(FILE.format(key(b"o")))
    protect._cache.clear()
    for page in (None, "1"):                                       # a session that is open, too
        zh, en = nobody_gets_in(_open(page))
        assert f"（指纹 `{own[:8]}`）" in zh and protect.keys().fingerprint[:8] in zh
        assert f"请把现在的 `{filed}` 改名保留" in zh and "可能还没有同步完" in zh and "syncing" in en
        assert "如果原来的密钥已经丢失：把现在的文件改名保留后刷新页面，管理员可以新建一把" in zh
        assert "rename the present file, keep it and reload" in en
    there = os.path.join(home, "auditscope-PC2.key")               # as OneDrive names it
    with open(there, "w") as f:
        f.write(right)
    b = _open("1")
    zh, en = nobody_gets_in(b)
    assert f"原来的密钥就是工作区中的 `{there}`" in zh and f"The original key is `{there}`" in en
    assert "已经丢失" not in zh and "同步" not in zh               # one thing to do, not three
    os.replace(there, filed)
    b.click()
    assert not errors(b) and b.at.title[0].value.startswith("1 ")


def test_the_wrong_variable(home, monkeypatch):
    monkeypatch.setenv(protect.KEY_ENV, key(b"o"))
    zh, en = nobody_gets_in(_open(None))
    assert "请改回原来的密钥，再重新启动" in zh and "同步" not in zh
    assert "如果原来的密钥已经丢失：去掉这个变量后重新启动 AuditScope" in zh and "remove the variable" in en
    assert key(b"o") not in zh + en


def test_the_log_does_not_name_its_key(filed, home):
    edit(home, "UPDATE access_log SET key_id=NULL")
    with open(filed, "w") as f:
        f.write(FILE.format(key(b"o")))
    protect._cache.clear()
    zh, en = nobody_gets_in(_open(None))
    assert "操作日志是用另一把密钥签名的，现在用的是" in zh and "another key; the one in use is" in en


def test_the_original_is_lost(filed, home):
    """As the page says: the present file under another name, then an administrator makes a new
    key, and the demo engagement says which one it needs."""
    with open(filed, "w") as f:
        f.write(FILE.format(key(b"o")))
    protect._cache.clear()
    b = _open(None)
    nobody_gets_in(b)
    os.rename(filed, filed + ".other")
    b.click()
    assert "找不到密钥文件" in errors(b)[0]
    field(b, "管理员用户名 / Administrator's username").set_value("lead")
    field(b, "密码 / Password").set_value("only-for-this-test")
    press(b, "新建密钥 / Make a new key")
    assert not errors(b) and field(b, "用户名")
    reg = Registry(home)
    assert reg.authenticate("lead", "only-for-this-test")["role"] == "Admin"
    c = db.connect(reg.engagement_path(1))
    assert [(x["priority"], x["item"]) for x in security.open_items(c, reg) if "密钥，" in x[
        "item"]] == [("High", "lead 最近 7 天新建过工作区密钥，之前的操作日志无法再校验：请核对账号和项目权限")]
    c.close()
    b = sign_in(reg, "lead", "1")
    assert any("由另一把密钥保护" in e for e in errors(b))


def test_the_file_is_exchanged_while_somebody_works(filed, home):
    b = _open("12")
    assert not errors(b)
    with open(filed, "w") as f:
        f.write(FILE.format(key(b"o")))
    os.utime(filed, (2, 2))
    b.click()
    nobody_gets_in(b)


def test_whoever_spoils_all_rows_makes_no_new_key(home):
    """The page for a new key asks nobody who could check the log. So it does not come up as long
    as there is a key, and the computers that have seen the log go on with it."""
    edit(home, "UPDATE access_log SET hash=hex(randomblob(32)), key_id='aaaa'")
    nobody_gets_in(_open(None))
    assert "新建" not in shown(_open(None), "markdown")


# ----------------------------------------------------------------- changed while signed in
SPOILT = "UPDATE access_log SET hash='x' WHERE event='user created' AND detail LIKE 'pre (%'"


@pytest.mark.parametrize("lang", [0, 1])
@pytest.mark.parametrize("sql, told, logged", [
    (SPOILT, ("你的账户与操作日志对不上", "Your account is not as the log has it"), "account changed"),
    ("UPDATE users SET active=0 WHERE username='pre'",
     ("你的账户已停用", "Your account was deactivated"), "account deactivated")])
def test_why_somebody_was_signed_out(home, sql, told, logged, lang):
    reg = Registry(home)
    reg.create_user("pre", "Pre", "Preparer", PW["pre"], by="lead")
    b = sign_in(reg, "pre", lang=("zh", "en")[lang])
    assert b.at.sidebar.radio and not shown(b, "warning")
    edit(home, sql)
    if sql == SPOILT:                                   # a computer that has seen the row goes on
        b.click()
        assert b.at.sidebar.radio and len(events(reg, "row restored")) == 1
        edit(home, "DELETE FROM access_log WHERE event='row restored'")
        for p in pathlib.Path(os.environ["AUDITSCOPE_CONFIG"]).rglob(logcopy.FILE):
            p.unlink()
    b.click()
    assert told[lang] in shown(b, "warning") and len(b.at.text_input) == 2
    assert [r["detail"] for r in events(reg, "signed out")] == [f"pre: {logged}"]
