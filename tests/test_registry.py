import os
import secrets
import sqlite3

import pytest

import db
import pipeline
from registry import Registry, can


def _pw():
    return secrets.token_urlsafe(12)


def test_roles_are_cumulative():
    assert can("Preparer", "prepare") and not can("Preparer", "review")
    assert can("Reviewer", "review") and not can("Reviewer", "admin")
    assert can("Admin", "admin") and not can(None, "prepare")


def test_create_and_authenticate(tmp_path):
    r = Registry(str(tmp_path))
    assert not r.has_users()
    pw = _pw()
    r.create_user("Admin.One", "Admin One", "Admin", pw)
    assert r.has_users()
    u = r.authenticate("admin.one", pw)
    assert u == {"username": "admin.one", "display_name": "Admin One", "role": "Admin"}
    assert r.authenticate("admin.one", pw + "x") is None
    assert r.authenticate("nobody", pw) is None
    events = [e["event"] for e in r.access_log()]
    assert events.count("failed sign-in") == 2 and "sign-in" in events


def test_password_is_salted_not_stored(tmp_path):
    r = Registry(str(tmp_path))
    pw = _pw()
    r.create_user("a.user", "A", "Preparer", pw)
    r.create_user("b.user", "B", "Preparer", pw)
    with sqlite3.connect(r.path) as c:
        rows = c.execute("SELECT password_hash, salt FROM users").fetchall()
    assert rows[0][0] != rows[1][0]                    # different salts
    assert all(pw not in h for h, _ in rows)


@pytest.mark.parametrize("username,pw,role", [
    ("ab", "longenough1", "Admin"),             # username too short
    ("Has Space", "longenough1", "Admin"),
    ("valid.user", "short", "Admin"),           # password too short
    ("valid.user", "longenough1", "Boss"),      # unknown role
])
def test_validation(tmp_path, username, pw, role):
    with pytest.raises(ValueError):
        Registry(str(tmp_path)).create_user(username, "X", role, pw)


def test_last_admin_cannot_be_removed(tmp_path):
    r = Registry(str(tmp_path))
    r.create_user("boss", "Boss", "Admin", _pw())
    with pytest.raises(ValueError):
        r.set_role("boss", "Reviewer", "boss")
    with pytest.raises(ValueError):
        r.set_active("boss", False, "boss")
    r.create_user("boss2", "Boss 2", "Admin", _pw())
    r.set_role("boss", "Reviewer", "boss2")             # fine now


def test_deactivated_user_cannot_sign_in(tmp_path):
    r = Registry(str(tmp_path))
    r.create_user("boss", "Boss", "Admin", _pw())
    pw = _pw()
    r.create_user("prep", "Prep", "Preparer", pw)
    r.set_active("prep", False, "boss")
    assert r.authenticate("prep", pw) is None
    new = _pw()
    r.reset_password("prep", new, "boss")
    r.set_active("prep", True, "boss")
    assert r.authenticate("prep", new) and not r.authenticate("prep", pw)


def test_engagements_are_separate_databases(tmp_path):
    r = Registry(str(tmp_path))
    a = r.create_engagement("ABC Holdings FY2026", "boss")
    b = r.create_engagement("XYZ Group FY2026", "boss")
    pa, pb = r.engagement_path(a), r.engagement_path(b)
    assert pa != pb and os.path.exists(pa) and os.path.exists(pb)
    pipeline.build_demo(pa)
    assert len(db.read_table(db.connect(pa), "transactions")) == 61
    assert len(db.read_table(db.connect(pb), "transactions")) == 0
    r.set_engagement_status(b, "Archived", "boss")
    assert [e["eng_key"] for e in r.list_engagements()] == [a]
    assert len(r.list_engagements(include_archived=True)) == 2
    r.rename_engagement(a, "ABC Holdings FY2026 (final)", "boss")
    assert r.list_engagements()[0]["name"].endswith("(final)")


def test_legacy_database_is_adopted_once(tmp_path):
    legacy = str(tmp_path / "auditscope.db")
    pipeline.build_demo(legacy)
    r = Registry(str(tmp_path))
    key = r.migrate_legacy(legacy)
    assert r.list_engagements()[0]["name"] == "ABC Holdings Ltd FY2026"
    assert r.engagement_path(key) == legacy
    assert r.migrate_legacy(legacy) is None
