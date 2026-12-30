import os
import sqlite3
from datetime import datetime, timedelta

import pytest

import db
import teamfolder as tf
import workspace
from registry import Registry

T0 = datetime(2026, 12, 4, 9, 0, 0)


def _team(tmp_path):
    """A team folder with one engagement, and two computers' caches."""
    home = str(tmp_path / "OneDrive" / "AuditScope")
    reg = Registry(home, team=True)
    reg.create_user("r.wang", "R. Wang", "Admin", "two-folders")
    key = reg.create_engagement("ABC FY2026", "r.wang")
    shared = reg.engagement_path(key)
    with sqlite3.connect(shared) as c:
        c.execute("INSERT INTO engagements (engagement_id, group_name) VALUES (1, 'ABC')")
    return home, key, shared, str(tmp_path / "cache-a"), str(tmp_path / "cache-b")


def _groups(path):
    with sqlite3.connect(path) as c:
        return [r[0] for r in c.execute("SELECT group_name FROM engagements "
                                        "ORDER BY engagement_id")]


def _add_group(path, name):
    with sqlite3.connect(path) as c:
        c.execute("INSERT INTO engagements (group_name) VALUES (?)", (name,))


def _open(home, cache, key, shared, user, machine, **kw):
    return tf.open_engagement(home, cache, key, shared, user, user.upper(),
                              machine=machine, now=kw.pop("now", T0), **kw)


# ----------------------------------------------------------------- check-out
def test_check_out_locks_and_others_get_a_read_only_copy(tmp_path):
    home, key, shared, ca, cb = _team(tmp_path)
    a = _open(home, ca, key, shared, "r.wang", "mac-a")
    assert a["mode"] == "edit" and not a["resumed"]
    assert a["path"] == os.path.join(ca, "eng_0001.db")
    assert tf.file_hash(a["path"]) == tf.file_hash(shared) == a["lock"]["base_hash"]
    lock = tf.read_lock(home, key)
    assert (lock["user"], lock["machine"], lock["checked_out_at"]) == (
        "r.wang", "mac-a", "2026-12-04 09:00:00")

    b = _open(home, cb, key, shared, "s.manager", "mac-b")
    assert b["mode"] == "readonly" and b["lock"]["user"] == "r.wang"
    assert b["path"].endswith("eng_0001.readonly.db") and _groups(b["path"]) == ["ABC"]
    same_user_other_pc = _open(home, cb, key, shared, "r.wang", "mac-b")
    assert same_user_other_pc["mode"] == "readonly"


def test_save_then_check_in_hands_the_engagement_over(tmp_path):
    home, key, shared, ca, cb = _team(tmp_path)
    a = _open(home, ca, key, shared, "r.wang", "mac-a")
    assert not tf.has_unsaved_changes(ca, key, a["lock"])
    _add_group(a["path"], "XYZ")
    assert tf.has_unsaved_changes(ca, key, a["lock"])
    assert _groups(shared) == ["ABC"]                 # nothing leaves until saved

    r = tf.save(home, ca, key, shared, "r.wang", "mac-a", now=T0 + timedelta(hours=1))
    assert r["saved"] and not r["released"]
    assert _groups(shared) == ["ABC", "XYZ"]
    assert r["lock"]["saved_at"] == "2026-12-04 10:00:00"
    assert not tf.has_unsaved_changes(ca, key, r["lock"])
    assert _groups(_open(home, cb, key, shared, "s.manager", "mac-b")["path"]) == [
        "ABC", "XYZ"]                                 # read-only copy refreshed

    r = tf.save(home, ca, key, shared, "r.wang", "mac-a", release=True)
    assert r == {"saved": False, "released": True, "lock": None}
    assert tf.read_lock(home, key) is None and not os.path.exists(a["path"])
    b = _open(home, cb, key, shared, "s.manager", "mac-b")
    assert b["mode"] == "edit" and _groups(b["path"]) == ["ABC", "XYZ"]
    assert not [f for f in os.listdir(os.path.dirname(shared)) if f.endswith(".tmp")]


def test_reopening_resumes_unsaved_work(tmp_path):
    home, key, shared, ca, _ = _team(tmp_path)
    a = _open(home, ca, key, shared, "r.wang", "mac-a")
    _add_group(a["path"], "draft")
    again = _open(home, ca, key, shared, "r.wang", "mac-a", now=T0 + timedelta(hours=2))
    assert again["resumed"] and _groups(again["path"]) == ["ABC", "draft"]
    assert again["lock"]["seen_at"] == "2026-12-04 11:00:00"     # heartbeat


def test_changed_team_copy_is_a_conflict_not_an_overwrite(tmp_path):
    home, key, shared, ca, _ = _team(tmp_path)
    a = _open(home, ca, key, shared, "r.wang", "mac-a")
    _add_group(a["path"], "mine")
    _add_group(shared, "theirs")                     # e.g. a late OneDrive sync
    with pytest.raises(tf.ConflictError, match="changed since you checked it out") as e:
        tf.save(home, ca, key, shared, "r.wang", "mac-a", now=T0)
    assert _groups(shared) == ["ABC", "theirs"]
    assert _groups(e.value.copy) == ["ABC", "mine"]
    assert os.path.basename(e.value.copy) == \
        "eng_0001 (conflict r.wang 2026-12-04 090000).db"
    assert tf.conflict_copies(home) == [os.path.join("engagements",
                                                     os.path.basename(e.value.copy))]


def test_lost_lock_is_a_conflict(tmp_path):
    home, key, shared, ca, cb = _team(tmp_path)
    a = _open(home, ca, key, shared, "r.wang", "mac-a")
    _add_group(a["path"], "mine")
    os.remove(tf.lock_path(home, key))               # both checked out within seconds:
    _open(home, cb, key, shared, "s.manager", "mac-b")   # the other lock won the sync
    with pytest.raises(tf.ConflictError, match="now: S.MANAGER on mac-b"):
        tf.save(home, ca, key, shared, "r.wang", "mac-a")
    assert _groups(shared) == ["ABC"]


def test_stale_lock_can_be_taken_over_and_admin_can_release(tmp_path):
    home, key, shared, ca, cb = _team(tmp_path)
    _open(home, ca, key, shared, "r.wang", "mac-a")
    early = T0 + timedelta(hours=tf.STALE_HOURS - 1)
    assert _open(home, cb, key, shared, "s.manager", "mac-b", now=early,
                 take_over=True)["mode"] == "readonly"
    late = T0 + timedelta(hours=tf.STALE_HOURS + 1)
    assert tf.is_stale(tf.read_lock(home, key), late)
    b = _open(home, cb, key, shared, "s.manager", "mac-b", now=late, take_over=True)
    assert b["mode"] == "edit" and b["lock"]["taken_over_from"] == "R.WANG (mac-a)"

    assert not tf.release(home, ca, key, "r.wang", "mac-a")      # not theirs any more
    assert tf.release(home, None, key, "admin", force=True)
    assert tf.read_lock(home, key) is None and tf.list_locks(home) == []


def test_file_lock_waits_then_times_out(tmp_path):
    path = str(tmp_path / "x.lock")
    with tf.file_lock(path):
        with pytest.raises(TimeoutError):
            with tf.file_lock(path, timeout=0.2):
                pass
    assert not os.path.exists(path)
    open(path, "w").close()
    os.utime(path, (0, 0))                           # left by a crashed writer
    with tf.file_lock(path, timeout=0.2):
        pass


# ----------------------------------------------------------------- registry
def test_team_registry_writes_replace_the_file(tmp_path):
    home = str(tmp_path / "team")
    reg = Registry(home, team=True)
    before = os.stat(reg.path).st_ino
    reg.create_user("r.wang", "R. Wang", "Admin", "two-folders")
    assert os.stat(reg.path).st_ino != before        # swapped in whole, not edited
    other = Registry(home, team=True)                 # a teammate's computer
    assert other.authenticate("r.wang", "two-folders")["role"] == "Admin"
    key = other.create_engagement("XYZ", "r.wang")
    assert os.path.exists(reg.engagement_path(key))
    left = [f for f in os.listdir(home) + os.listdir(reg.eng_dir)
            if f.endswith((".tmp", ".lock", "-journal"))]
    assert left == []
    ino = os.stat(reg.path).st_ino
    Registry(home, team=True)                         # opening never rewrites it
    assert os.stat(reg.path).st_ino == ino


# ----------------------------------------------------------------- workspace
def test_workspace_from_env_config_or_default(tmp_path, monkeypatch):
    monkeypatch.setenv("AUDITSCOPE_CONFIG", str(tmp_path / "cfg"))
    monkeypatch.delenv("AUDITSCOPE_HOME", raising=False)
    ws = workspace.load("/project")
    assert (ws.home, ws.team, ws.source) == ("/project", False, "default")
    workspace.save(str(tmp_path / "OneDrive" / "AuditScope"), team=True)
    ws = workspace.load("/project")
    assert ws.team and ws.source == "config" and ws.kind == "OneDrive team folder"
    assert ws.cache.startswith(str(tmp_path / "cfg" / "cache"))
    monkeypatch.setenv("AUDITSCOPE_HOME", str(tmp_path / "h"))
    monkeypatch.setenv("AUDITSCOPE_TEAM", "1")
    ws = workspace.load("/project")
    assert (ws.home, ws.team, ws.source) == (str(tmp_path / "h"), True, "env")


def test_onedrive_folders_are_found_once(tmp_path):
    home = tmp_path / "user"
    cs = home / "Library" / "CloudStorage" / "OneDrive-ContosoUniversity(Students)"
    cs.mkdir(parents=True)
    (home / "OneDrive - Contoso University (Students)").symlink_to(cs)
    win = tmp_path / "C" / "OneDrive - Fabrikam"
    win.mkdir(parents=True)
    roots = workspace.onedrive_roots(str(home), {"OneDriveCommercial": str(win)})
    assert [r["label"] for r in roots] == ["OneDrive - Contoso University (Students)",
                                          "OneDrive - Fabrikam"]
    assert workspace.describe(str(cs / "AuditScope" / "FY26"), roots) == \
        "OneDrive - Contoso University (Students) / AuditScope / FY26"
    assert workspace.onedrive_roots(str(tmp_path / "nobody"), {}) == []


def test_publish_moves_a_local_workspace_to_the_team_folder(tmp_path):
    local = str(tmp_path / "local")
    legacy = os.path.join(local, "auditscope.db")
    os.makedirs(local)
    db.init_db(legacy)
    _add_group(legacy, "Legacy Ltd")
    reg = Registry(local)
    reg.migrate_legacy(legacy)
    reg.create_user("r.wang", "R. Wang", "Admin", "two-folders")
    reg.create_engagement("New FY2027", "r.wang")
    team = str(tmp_path / "OneDrive" / "AuditScope")
    assert not workspace.has_users(team)
    assert workspace.publish(local, team, "r.wang") == 2
    assert workspace.has_users(team)
    treg = Registry(team, team=True)
    assert [e["name"] for e in treg.list_engagements()] == ["Legacy Ltd FYNone",
                                                           "New FY2027"]
    assert treg.engagement_path(1) == os.path.join(team, "engagements", "eng_0001.db")
    assert _groups(treg.engagement_path(1)) == ["Legacy Ltd"]
    assert treg.authenticate("r.wang", "two-folders")
    assert treg.access_log()[1]["event"] == "workspace published"
    assert os.path.exists(legacy)                    # the local copy stays as a backup
    with pytest.raises(ValueError, match="already has an AuditScope workspace"):
        workspace.publish(local, team)
