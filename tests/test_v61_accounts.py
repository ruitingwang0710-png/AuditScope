"""V6.1: what an account may do is what both the table and the signed log say. Somebody who opens
the registry with a database tool gets no more than a signed row has once given them."""
import sqlite3

import pytest

import access
import protect
import registry
import sealing
from registry import Changed, Registry

PW = {"boss": "tulip-harbour-59", "pre": "maple-violin-73", "gone": "copper-lantern-41"}
ADMIN = "UPDATE users SET role='Admin' WHERE username='pre'"
BACK = "UPDATE users SET active=1 WHERE username='gone'"
MINE = "event='user created' AND detail LIKE 'pre (%'"


@pytest.fixture
def reg(tmp_path):
    r = Registry(str(tmp_path / "ws"))
    r.create_user("boss", "Boss", "Admin", PW["boss"])
    r.create_user("pre", "Pre", "Preparer", PW["pre"], by="boss")
    r.create_user("gone", "Gone", "Admin", PW["gone"], by="boss")
    r.set_active("gone", False, "boss")
    r.log("boss", "export", "x")
    return r


def edit(reg, *sql):
    """With another tool; then the program starts again."""
    with sqlite3.connect(reg.path) as c:
        for q in sql:
            c.execute(q)
    c.close()
    return Registry(reg.home)


def role(reg, who):
    try:
        return (reg.authenticate(who, PW[who]) or {}).get("role")
    except Changed:
        return "refused"


def noted(reg):
    return [r["detail"] for r in reg.access_log(None) if r["event"] == "account carried over"]


@pytest.mark.parametrize("sql", [
    [f"UPDATE access_log SET hash='x' WHERE {MINE}"],
    [f"UPDATE access_log SET detail='pre (Admin)' WHERE {MINE}"],
    [f"UPDATE access_log SET detail='pre (Admin)', key_id='aaaa' WHERE {MINE}"],
    ["UPDATE access_log SET detail=replace(detail, 'Preparer', 'Admin'), at='2026-01-01 00:00:00', "
     "key_id='aaaa' WHERE log_id<=2"],
    [f"DELETE FROM access_log WHERE {MINE}", "INSERT INTO access_log (log_id, username, event, "
     "detail) VALUES (0, 'boss', 'user created', 'pre (Admin)')"],
    ["DELETE FROM access_log", "INSERT INTO access_log (log_id, username, event, detail) VALUES "
     "(1, 'boss', 'user created', 'pre (Admin)')"],
    ["UPDATE access_log SET hash='x'"]])
def test_spoiling_the_row_on_oneself_gives_nothing(reg, sql):
    reg = edit(reg, ADMIN, *sql)
    assert role(reg, "pre") == "refused" and reg.user("pre") is None
    assert noted(reg) == []                                       # the program has signed nothing
    assert "pre" in [x["username"] for x in reg.odd_accounts()]
    assert any("账号 pre（管理员，启用）" in zh and "没有能证明它的记录" in zh and "pre (Admin" in en
               for zh, en in access.past_the_program(reg))


def test_the_table_alone_changes_nothing(reg):
    reg = edit(reg, ADMIN, BACK)
    assert role(reg, "pre") == "Preparer" and role(reg, "gone") is None
    assert {x["username"] for x in reg.odd_accounts()} == {"pre", "gone"}


def test_an_administrator_of_the_table_only_is_not_another_one(reg):
    """The last real one could step down, and nobody would be left."""
    reg = edit(reg, ADMIN, BACK)
    for go in (lambda: reg.set_role("boss", "Reviewer", "boss"),
               lambda: reg.set_active("boss", False, "boss")):
        with pytest.raises(ValueError, match="one active Admin"):
            go()
    assert reg.proved()["boss"] == ("Admin", True)


def test_a_role_that_nobody_knows_is_the_lowest(reg):
    reg.set_role("pre", "Reviewer", "boss")
    reg = edit(reg, "UPDATE users SET role='Superuser' WHERE username='pre'")
    assert reg.proved()["pre"] == ("Preparer", True) and role(reg, "pre") == "Preparer"
    assert reg.user("pre")["role"] == "Preparer"
    assert registry.lowest("Admin", "") == registry.lowest("admin", "Admin") == "Preparer"


def test_a_spoilt_row_does_not_bring_back_a_deactivated_account(reg):
    reg = edit(reg, BACK, "UPDATE access_log SET hash='x' WHERE event='user deactivated'")
    assert role(reg, "gone") == "refused"


def test_a_removed_row_leaves_a_gap_and_the_accounts_are_checked(reg):
    """What it had before comes back, until a computer that has seen the row adds it again
    (test_v61_log.py). The gap shows at once."""
    reg = edit(reg, BACK, "DELETE FROM access_log WHERE event='user deactivated'")
    assert role(reg, "gone") == "Admin" and reg.verify_log()["problems"]
    assert "gone" in access.to_confirm(reg)


def test_an_administrator_vouches_for_the_account_again(reg):
    assert role(reg, "pre") == "Preparer"                         # that row tells of the password
    reg = edit(reg, f"UPDATE access_log SET hash='x' WHERE {MINE}")
    assert role(reg, "pre") == "refused" and "pre" in access.to_confirm(reg)
    reg.confirm_accounts(["pre"], "boss")
    assert role(reg, "pre") == "Preparer" and reg.user("pre")["role"] == "Preparer"
    assert reg.odd_accounts() == [] and "pre" not in access.to_confirm(reg)


def test_confirming_an_account_does_not_vouch_for_its_password(reg):
    """Nobody who looks at the role and the status can see whose password it is."""
    reg = edit(reg, "UPDATE users SET (password_hash, salt)=(SELECT password_hash, salt FROM users "
               "WHERE username='gone') WHERE username='pre'",
               f"UPDATE access_log SET hash='x' WHERE {MINE}")
    reg.confirm_accounts(["pre"], "boss")
    with pytest.raises(Changed):
        reg.authenticate("pre", PW["gone"])
    assert [(x["username"], x["password"]) for x in reg.odd_accounts()] == [("pre", "other")]
    assert any("账号 pre" in zh and "请重置密码" in zh for zh, _ in access.past_the_program(reg))
    reg.reset_password("pre", PW["pre"], "boss")
    assert role(reg, "pre") == "Preparer" and reg.odd_accounts() == []


@pytest.mark.parametrize("keys", [False, True])
def test_a_password_of_ones_own_is_not_exchanged_in_the_table(tmp_path, keys):
    """The log knows the record of it as well. keys: in a team folder with encrypted files, where
    the password locks the personal key, too."""
    reg = Registry(str(tmp_path / "ws"), team=keys)
    reg.create_user("boss", "Boss", "Admin", PW["boss"])
    if keys:
        rec, _ = sealing.new_recovery(1, "boss")
        sealing.switch_on(reg, rec, 1, "boss", PW["boss"])
    sealing.change_password(reg, "boss", PW["boss"], "marble-kettle-62")     # and not signed in yet
    made = registry.hashed("written-in-from-outside")
    with sqlite3.connect(reg.path) as c:
        c.execute("UPDATE users SET password_hash=?, salt=?", made)
    c.close()
    for r in (reg, Registry(reg.home, team=keys)):
        with pytest.raises(Changed):
            r.authenticate("boss", "written-in-from-outside")
        assert not r.authenticate("boss", "marble-kettle-62")


def test_a_setting_changed_past_the_program(reg):
    """The limit of an export, the hours of the night: shown, and right again once it is saved."""
    put = "INSERT OR REPLACE INTO security_settings (k, v) VALUES ('{}', '{}')".format
    assert reg.odd_settings() == []
    reg.set_security_setting("export_cap", 500, "boss")
    reg.set_security_setting("case_sla_days", {"High": 2, "Medium": 4, "Low": 6}, "boss")
    assert reg.odd_settings() == []
    reg = edit(reg, put("export_cap", 99_000), put("idle_minutes", 60))      # noted, never noted
    assert reg.odd_settings() == ["export_cap", "idle_minutes"]
    reg = edit(reg, "DELETE FROM security_settings")                         # 10,000 again
    assert reg.odd_settings() == ["export_cap", "case_sla_days"]
    reg.set_security_setting("export_cap", 700, "boss")
    assert reg.odd_settings() == ["case_sla_days"]
    lost = "UPDATE access_log SET key_id='aaaa', hash='x' WHERE event='security setting changed'"
    assert edit(reg, lost).odd_settings() == []                    # of a lost key: nobody can say


def test_an_account_nobody_needs_is_deactivated_and_done_with(reg):
    reg = edit(reg, "INSERT INTO users (username, display_name, role, password_hash, salt) SELECT "
               "'extra', 'Extra', 'Admin', password_hash, salt FROM users WHERE username='pre'")
    assert [x["username"] for x in reg.odd_accounts()] == ["extra"]
    reg.set_active("extra", False, "boss")
    assert reg.odd_accounts() == [] and access.past_the_program(reg) == []


@pytest.mark.parametrize("signed_since", [False, True])
def test_a_workspace_from_before_the_signed_log_is_noted_once(tmp_path, signed_since):
    reg = Registry(str(tmp_path / "old"))
    reg.create_user("boss", "Boss", "Admin", PW["boss"])
    reg.create_user("pre", "Pre", "Preparer", PW["pre"], by="boss")
    with sqlite3.connect(reg.path) as c:
        c.execute("UPDATE access_log SET hash=NULL, prev_hash=NULL, key_id=NULL")
        if signed_since:
            registry.append_log(c, "boss", "sign-in")
    c.close()
    reg = Registry(reg.home)
    assert sorted(noted(reg)) == ["boss (Admin)", "pre (Preparer)"]
    assert (role(reg, "boss"), role(reg, "pre")) == ("Admin", "Preparer")
    assert len(noted(Registry(reg.home))) == 2 and reg.verify_log()["ok"]
    # from here on, spoiling the rows gives nothing
    assert role(edit(reg, ADMIN, "UPDATE access_log SET hash='x' WHERE detail LIKE 'pre (%'"),
                "pre") == "refused"


def test_a_new_key_after_a_lost_one(tmp_path, monkeypatch):
    monkeypatch.delenv("AUDITSCOPE_MASTER_KEY")
    monkeypatch.setattr(protect, "_home", None)
    home = str(tmp_path / "ws")
    protect.use_home(home)
    reg = Registry(home)
    reg.create_user("boss", "Boss", "Admin", PW["boss"])
    with open(protect.key_path(home), "rb") as f:
        first = f.read()
    (tmp_path / "ws" / "auditscope.key").unlink()
    protect.new_key(home)
    protect._cache.clear()
    other = Registry(home)                          # another key: nothing can be checked
    with pytest.raises(Changed) as e:
        other.authenticate("boss", PW["boss"])
    assert "请先放回那把密钥" in str(e.value) and "put that key back first" in e.value.en
    other.key_replaced("boss")                      # what the page for a lost key does
    assert role(Registry(home), "boss") == "Admin"
    (tmp_path / "ws" / "auditscope.key").write_bytes(first)
