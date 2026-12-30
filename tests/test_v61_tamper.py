"""V6.1: the signed log against somebody with a database tool, or with an older copy of the file.
Each case here got through at first and was found by the random worlds of test_v61_worlds.py. A
right that was taken away does not come back, and the program signs nothing that it cannot know."""
import shutil

import pytest

import access
import registry
from registry import RESTORED, Changed, Registry
from test_v61_log import PW, added, again, edit, new

COLS = "at, username, event, detail, eng_key, object, rows, cap, prev_hash, hash, key_id"
AGAIN = f"INSERT INTO access_log ({COLS}) SELECT {COLS} FROM access_log WHERE "
RESET = ("UPDATE sqlite_sequence SET seq=(SELECT MAX(log_id) FROM access_log) WHERE "
         "name='access_log'")


@pytest.fixture
def day(monkeypatch):
    """day("2026-12-20"): from now on it is that second."""
    return lambda x: monkeypatch.setattr(registry, "_utc_now", lambda: f"{x} 01:00:00")


def role(reg, who, password=None):
    try:
        return (reg.authenticate(who, password or PW[who]) or {}).get("role")
    except Changed:
        return "refused"


def as_by(reg, version: str, since: int = 0, unsigned: int = 0) -> None:
    """The rows after no. since and the members, as an older version leaves them: up to V6.0 no
    marks of the passwords, before V5.7 no members and the engagement's number in the text only,
    before V5.6.3 no name of the key, before V4.5 no signature. unsigned: so many are that old."""
    named = registry.protect.keys().fingerprint if version >= "V5.6.3" else None
    with reg.write() as c:
        rows = [r for r, _ in registry._rows(c, "log_id>?", (since,)) if r["event"] not in (
            *registry.CARRIED, RESTORED, "account confirmed", "password confirmed") and (
                version >= "V5.7" or r["event"] not in registry.MEMBER)]
        c.execute("DELETE FROM access_log WHERE log_id>?", (since,))
        c.execute("UPDATE sqlite_sequence SET seq=? WHERE name='access_log'", (since,))
        made = [r["eng_key"] for r in rows if r["event"] == "engagement created"]
        for n, r in enumerate(rows):
            if str(r["object"] or "").startswith("#"):
                r["object"] = None
            if version < "V5.7":
                r["eng_key"] = None
            r["prev_hash"] = (c.execute("SELECT hash FROM access_log WHERE hash IS NOT NULL ORDER "
                                        "BY log_id DESC LIMIT 1").fetchone() or [""])[0]
            r["hash"] = registry._chain_hash(r["prev_hash"], r, registry.protect.log_key())
            r["key_id"] = named
            if n < unsigned:
                r |= dict.fromkeys(("prev_hash", "hash", "key_id"))
            c.execute(f"INSERT INTO access_log ({COLS}) VALUES ({', '.join('?' * 11)})",
                      [r[x] for x in COLS.split(", ")])
        if version < "V5.7" and since:                 # the table is there, of a newer one
            c.executemany("DELETE FROM engagement_members WHERE eng_key=?", [(k,) for k in made])
        elif version < "V5.7":
            c.execute("DROP TABLE engagement_members")


# ----------------------------------------------------------------- rows that come a second time
def test_the_copy_of_a_row_that_was_gone_does_not_count(tmp_path, day):
    """All in one second, so that only the numbers say what came first. The row that once made them
    an administrator is gone; this computer adds it again, for the place where it stood. Its copy
    behind the lowered role is one too many."""
    day("2026-12-30")
    reg = new(tmp_path)
    reg.set_role("second", "Preparer", "boss")
    reg = again(reg)
    row = "event='user created' AND detail LIKE 'second %'"
    edit(reg, AGAIN + row, f"DELETE FROM access_log WHERE {row} AND log_id<4",
         "UPDATE users SET role='Admin' WHERE username='second'")
    reg = again(reg)
    assert len(added(reg)) == 1 and role(reg, "second") == "Preparer"
    assert role(again(reg, None), "second") == "Preparer"


def test_the_copy_of_a_row_from_a_clock_that_was_ahead(tmp_path, day):
    """Its time is still to come and says nothing, so a copy at the end would be the last word."""
    reg = new(tmp_path)
    day("2027-12-30")
    reg.set_role("pre", "Reviewer", "boss")
    day("2026-12-30")
    reg.set_role("pre", "Preparer", "boss")
    edit(reg, AGAIN + "detail='pre -> Reviewer'",
         "UPDATE users SET role='Reviewer' WHERE username='pre'")
    assert role(again(reg, None), "pre") == "Preparer"


def test_a_time_to_come_behind_a_gap(tmp_path, day):
    """A row in between is gone, so the chain does not say which of the two came first. The times
    would, but one of them cannot be right."""
    reg = new(tmp_path)
    day("2027-12-30")
    reg.set_role("pre", "Reviewer", "boss")
    day("2026-12-30")
    reg.log("boss", "view", "x")
    reg.set_role("pre", "Preparer", "boss")
    edit(reg, "DELETE FROM access_log WHERE event='view'",
         "UPDATE users SET role='Reviewer' WHERE username='pre'")
    assert role(again(reg, None), "pre") == "Preparer"


def test_a_copied_row_makes_an_altered_one_no_better(tmp_path):
    """The row that says they are deactivated is altered. Somebody has to say anew what they may
    do: a copy of the row that once made the account does not."""
    reg = new(tmp_path)
    reg.set_active("pre", False, "boss")
    edit(reg, "UPDATE access_log SET at='2026-01-01 00:00:00' WHERE event='user deactivated'",
         AGAIN + "event='user created' AND detail LIKE 'pre %'",
         "UPDATE users SET active=1 WHERE username='pre'")
    reg = again(reg, None)
    assert role(reg, "pre") == "refused"
    reg.confirm_accounts(["pre"], "boss")
    assert role(reg, "pre") == "Preparer"


def test_the_older_file_is_put_back_again_and_again(tmp_path):
    """The second time the file had exactly the rows that were not missing the first time."""
    reg = new(tmp_path)
    k = reg.create_engagement("甲项目", "boss")
    access.add(reg, k, "pre", "Preparer", "执行审计程序", "boss")
    reg = again(reg)
    shutil.copyfile(reg.path, tmp_path / "older.db")
    access.remove(reg, k, "pre", "已离开项目组", "boss")
    reg.set_active("second", False, "boss")
    reg = again(reg)
    for _ in range(3):
        shutil.copyfile(tmp_path / "older.db", reg.path)
        assert k in access.mine(again(reg, None), "pre")
        reg = again(reg)
        assert k not in access.mine(reg, "pre") and role(reg, "second") is None
        assert len([x for x in added(again(reg)) if "sign-in" not in x]) == 2


# ----------------------------------------------------------------- what the program would sign
def test_an_engagement_cut_out_of_the_log_is_given_to_nobody(tmp_path):
    """It looked like one of an older version, and every administrator was let in, with a signature.
    Every version has noted a new engagement."""
    reg = new(tmp_path)
    reg.log("boss", "view", "x")
    k = reg.create_engagement("甲项目", "boss")
    edit(reg, "DELETE FROM access_log WHERE event IN ('engagement created', 'member added')", RESET,
         "DELETE FROM engagement_members", "UPDATE engagements SET created_by='second'")
    reg = again(reg, None)
    assert reg.verify_log()["ok"]                                  # nothing to be seen here
    assert not access.mine(reg, "second") and not access.mine(reg, "boss")
    assert not [r for r in reg.access_log(None) if r["event"] == "access carried over"]
    access.add(reg, k, "boss", "Reviewer", "日志被截断，重新登记", "second")      # with a name on it
    assert [*access.mine(reg, "boss")] == [k]


def test_nothing_is_signed_after_a_row_that_cannot_be_checked(tmp_path, day):
    """An older version was at work. Then somebody has altered the row that ended an account, and
    named another key in it, so that it does not count as altered. What the table says now is
    theirs: the program does not sign it, and an administrator has to look at it."""
    day("2026-12-20")
    reg = Registry(str(tmp_path / "ws"))
    for u, r in (("boss", "Admin"), ("second", "Admin"), ("pre", "Reviewer")):
        reg.create_user(u, u, r, PW[u], by="boss" if u != "boss" else None)
    reg.set_active("second", False, "boss")
    reg.log("boss", "view", "x")
    as_by(reg, "V6.0")
    edit(reg, "UPDATE access_log SET detail='x', key_id='aaaa' WHERE event='user deactivated'",
         "UPDATE users SET active=1 WHERE username='second'")
    day("2026-12-30")
    reg = again(reg, None)
    assert not reg.verify_log()["problems"] and len(reg.verify_log()["unchecked"]) == 1
    assert not [r for r in reg.access_log(None) if r["event"] == "account carried over"]
    assert "second" in access.to_confirm(reg)


def test_a_new_engagement_is_never_from_before_v57(tmp_path):
    """The table of members dropped, the log cut right behind the new engagement: whoever made it
    can open it, as was so at that moment; not everybody, as before V5.7."""
    reg = new(tmp_path)
    k = reg.create_engagement("甲项目", "second")
    edit(reg, "DELETE FROM access_log WHERE event='member added'", RESET,
         "DROP TABLE engagement_members")
    reg = again(reg, None)
    assert reg.verify_log()["ok"]
    assert {u: [*access.mine(reg, u)] for u in PW} == {"boss": [], "second": [k], "pre": []}
    edit(reg, "DELETE FROM access_log WHERE event='access carried over'", RESET,
         "DELETE FROM engagement_members", "UPDATE users SET active=0 WHERE username='second'")
    assert not access.mine(again(reg, None), "boss")               # nor an administrator instead


def test_whoever_made_it_and_left_does_not_get_back_in(tmp_path):
    """All rows on its members are cut out, and what came after them is still there: the engagement
    looks like one that an older version has made, which goes to its maker. The gap says no."""
    reg = new(tmp_path)
    k = reg.create_engagement("甲项目", "second")
    access.add(reg, k, "boss", "Reviewer", "复核货币资金", "second")
    access.remove(reg, k, "second", "已离开项目组", "boss")
    reg.log("boss", "view", "x")
    edit(reg, "DELETE FROM access_log WHERE event LIKE 'member %'",
         "DELETE FROM engagement_members")
    reg = again(reg, None)
    assert {u: [*access.mine(reg, u)] for u in PW} == dict.fromkeys(PW, [])
    assert "access carried over" not in {r["event"] for r in reg.access_log(None)}


def test_what_is_carried_over_counts_once(tmp_path, day):
    """A backup from before the upgrade is put back, and a computer that has never seen the
    workspace opens it first: it takes everything over again, as it stood in the backup. For one
    that has seen the rest the first time counts, and what came after it."""
    day("2026-12-20")
    reg = Registry(str(tmp_path / "ws"), local=str(tmp_path / "pc"))
    for u, r in (("boss", "Admin"), ("second", "Admin"), ("pre", "Reviewer")):
        reg.create_user(u, u, r, PW[u], by="boss" if u != "boss" else None)
    k = reg.create_engagement("甲项目", "boss")
    reg.log("boss", "sign-in")
    as_by(reg, "V5.6.3", unsigned=3)
    shutil.copyfile(reg.path, tmp_path / "backup.db")
    day("2026-12-30")
    reg = again(reg)
    assert {u: [*access.mine(reg, u)] for u in PW} == {u: [k] for u in PW}
    reg.set_active("second", False, "boss")
    reg.set_role("pre", "Preparer", "boss")
    reg.reset_password("pre", "velvet-anchor-14", "boss")
    access.remove(reg, k, "pre", "已离开项目组", "boss")
    reg = again(reg)

    shutil.copyfile(tmp_path / "backup.db", reg.path)
    day("2026-12-31")
    other = again(reg, None)
    assert (role(other, "second"), role(other, "pre")) == ("Admin", "Reviewer")
    reg = again(reg)
    for r in (reg, again(reg, None)):                  # also after the sign-in just now
        assert role(r, "second") is None and role(r, "pre") == "refused"
        assert not access.mine(r, "pre") and r.user("pre")["role"] == "Preparer"
        assert role(r, "boss") == "Admin"
    reg.reset_password("pre", "velvet-anchor-14", "boss")
    assert role(reg, "pre", "velvet-anchor-14") == "Preparer"


@pytest.mark.parametrize("new_key, members", [
    ("2026-12-22", True), ("2026-12-28", True), ("2026-12-30", False)])
def test_accounts_and_members_go_by_the_same_day(tmp_path, day, monkeypatch, new_key, members):
    """The key file was gone, and an older version has made a new one without a word (up to
    V5.6.3). Before the day of V6.1 that was the program; later it may be somebody's trick."""
    monkeypatch.delenv(registry.protect.KEY_ENV)
    monkeypatch.setattr(registry.protect, "_home", str(tmp_path / "ws"))
    day("2026-12-20")
    reg = Registry(str(tmp_path / "ws"))
    reg.create_user("boss", "Boss", "Admin", PW["boss"])
    reg.create_user("pre", "Pre", "Preparer", PW["pre"], by="boss")
    k = reg.create_engagement("甲项目", "boss")
    as_by(reg, "V5.6.3")
    (tmp_path / "ws" / "auditscope.key").unlink()
    registry.protect.new_key(reg.home)
    registry.protect._cache.clear()
    day(new_key)
    with reg.write() as c:
        registry.append_log(c, "boss", "sign-in")
    day("2026-12-31")
    reg = again(reg)
    assert (role(reg, "boss"), role(reg, "pre")) == (
        ("Admin", "Preparer") if members else ("refused", "refused"))
    assert ([*access.mine(reg, "boss")], [*access.mine(reg, "pre")]) == (
        ([k], [k]) if members else ([], []))


# ----------------------------------------------------------------- passwords
def test_an_earlier_password_is_for_the_only_administrator(tmp_path):
    """After a backup was put back, somebody has to get in who can set new passwords. That is not a
    way in for everybody else, also if the administrator's own record was spoilt."""
    reg = Registry(str(tmp_path / "ws"), local=str(tmp_path / "pc"))
    reg.create_user("boss", "Boss", "Admin", PW["boss"])
    reg.create_user("pre", "Pre", "Preparer", PW["pre"], by="boss")
    reg = again(reg)
    shutil.copyfile(reg.path, tmp_path / "older.db")
    reg.reset_password("pre", "velvet-anchor-14", "boss")
    reg.reset_password("boss", "marble-kettle-62", "boss")
    reg = again(reg)
    shutil.copyfile(tmp_path / "older.db", reg.path)
    edit(reg, "UPDATE users SET password_hash='x' WHERE username='boss'")
    reg = again(reg)
    assert (role(reg, "boss"), role(reg, "pre")) == (None, "refused")
    shutil.copyfile(tmp_path / "older.db", reg.path)
    reg = again(reg)
    assert (role(reg, "pre"), role(reg, "boss"), role(reg, "pre")) == (
        "refused", "Admin", "refused")
    reg.reset_password("pre", "velvet-anchor-14", "boss")
    assert role(reg, "pre", "velvet-anchor-14") == "Preparer"


@pytest.mark.parametrize("knows", [False, True])
def test_two_administrators_after_a_backup(tmp_path, knows):
    """Neither has the present password in the table. The first one in is taken at their word; the
    other one is no longer without help. knows: this computer has seen the later passwords."""
    reg = new(tmp_path)
    shutil.copyfile(reg.path, tmp_path / "older.db")
    for u in ("boss", "second"):
        reg.reset_password(u, "velvet-anchor-14", "boss")
    reg = again(reg)
    shutil.copyfile(tmp_path / "older.db", reg.path)
    if not knows:                                      # they sign in elsewhere first
        assert {role(again(reg, None), u) for u in ("boss", "second")} == {"Admin"}
    reg = again(reg)
    assert (role(reg, "second"), role(reg, "boss"), role(reg, "second")) == (
        "Admin", "refused", "Admin")
    reg.reset_password("boss", "velvet-anchor-14", "second")
    assert role(reg, "boss", "velvet-anchor-14") == "Admin"


@pytest.mark.parametrize("who, altered", [("pre", True), ("boss", False)])
def test_the_earlier_record_put_back_into_the_table(tmp_path, who, altered):
    """Somebody has written down the record of a password that they know. altered: they spoil the
    row on the new one as well, so that the log would end with the earlier. If all rows are there
    and in their places, no file was put back, and the only administrator is refused, too."""
    reg = Registry(str(tmp_path / "ws"))
    reg.create_user("boss", "Boss", "Admin", PW["boss"])
    reg.create_user("pre", "Pre", "Preparer", PW["pre"], by="boss")
    with reg._con() as c:
        record = c.execute("SELECT password_hash, salt FROM users WHERE username=?",
                           (who,)).fetchone()
    reg.reset_password(who, "velvet-anchor-14", "boss")
    edit(reg, *["UPDATE access_log SET at='2026-01-01 00:00:00' WHERE event='password reset'"]
         * altered, "UPDATE users SET password_hash='{}', salt='{}' WHERE username='{}'".format(
             *record, who))
    reg = again(reg)
    assert role(reg, who) == "refused"
    assert [(x["username"], x["password"]) for x in reg.odd_accounts()] == [
        (who, "earlier" if altered else "other")]


@pytest.mark.parametrize("event, by, detail", [
    ("password reset", "boss", "pre"), ("password changed", "pre", "")])
def test_a_password_from_before_one_that_an_older_version_has_set(tmp_path, event, by, detail):
    """An older version does not note which record is the new one, but it is none of the earlier."""
    reg = new(tmp_path)
    assert role(reg, "pre") == "Preparer"
    shutil.copyfile(reg.path, tmp_path / "older.db")
    made = registry.hashed("velvet-anchor-14")
    with reg.write() as c:
        registry.store_password(c, "pre", made, False)
        registry.append_log(c, by, event, detail)
    reg = again(reg)
    assert (role(reg, "pre"), role(reg, "pre", "velvet-anchor-14")) == (None, "Preparer")
    shutil.copyfile(tmp_path / "older.db", reg.path)
    reg = again(reg)
    assert role(reg, "pre") == "refused"
    reg.reset_password("pre", "velvet-anchor-14", "boss")
    assert role(reg, "pre", "velvet-anchor-14") == "Preparer"
