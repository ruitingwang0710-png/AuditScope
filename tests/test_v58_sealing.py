"""V5.8: engagement files in a team folder, encrypted for their members - the rules in sealing.py
and what teamfolder.py does with them. The pages are in test_v58_sealing_pages.py.

Until V5.7 the program opened an engagement for its members only, but the file could be read by
whoever had the folder."""
import base64
import json
import os
import shutil
import sqlite3

import pytest

import access
import db
import protect
import registry
import sealing
import security
import teamfolder as tf
import workspace
from registry import Registry
from sealing import RECOVERY, Box, Damaged, NoKey

PEOPLE = {"lead": "Admin", "rev": "Reviewer", "prep": "Preparer", "boss": "Admin"}
GROUP = "华辰集团股份有限公司"


def own(u: str) -> str:
    return f"{u[::-1]}-long-enough"


@pytest.fixture
def reg(tmp_path, monkeypatch):
    """A team folder: lead, rev and prep are members of engagement 1, boss is an administrator and
    no member. Everybody but lead has a password from lead."""
    monkeypatch.setattr(registry, "PBKDF2_ITERATIONS", 1000)
    monkeypatch.setattr(registry, "SCRYPT", "4$8$1")
    r = Registry(str(tmp_path / "team"), team=True)
    for u, role in PEOPLE.items():
        r.create_user(u, u.title(), role, own(u) if u == "lead" else "from-lead", by="lead")
    k = r.create_engagement("甲项目", "lead")
    for u, role in (("rev", "Reviewer"), ("prep", "Preparer")):
        access.add(r, k, u, role, "项目组成员", "lead")
    with sqlite3.connect(r.engagement_path(k)) as c:
        c.execute("INSERT INTO engagements (engagement_id, group_name) VALUES (1, ?)", (GROUP,))
    return r


@pytest.fixture
def on(reg):
    """Encryption is on and everybody has a key: {name: key}, with the recovery key."""
    rec, _ = sealing.new_recovery(2, "lead")
    keys = {RECOVERY: rec, "lead": sealing.switch_on(reg, rec, 2, "lead", own("lead"))}
    for u in ("rev", "prep", "boss"):
        assert sealing.sign_in(reg, u, "from-lead") == (None, "given")
        keys[u] = sealing.choose_password(reg, u, own(u))
    assert sealing.seal_all(reg, reg.home, keys["lead"], "lead")["done"] == [1]
    return keys


def file(r, k: int = 1) -> str:
    return r.engagement_path(k)


def groups(path: str) -> list[str]:
    with sqlite3.connect(path) as c:
        return [x for (x,) in c.execute("SELECT group_name FROM engagements ORDER BY 1")]


def reads(r, keys: dict) -> set[str]:
    """Whose key opens the team file as it is now."""
    out = set()
    for name, key in keys.items():
        try:
            data = Box(r, 1, key, name).open(open(file(r), "rb").read())[0]
        except NoKey:
            continue
        assert data.startswith(sealing.SQLITE)
        out.add(name)
    return out


def edit(r, keys, u: str, cache, text: str | None = None, **kw) -> dict:
    """u checks the engagement out, writes something and checks it in."""
    box = Box(r, 1, keys.get(u), u)
    work = tf.open_engagement(r.home, str(cache), 1, file(r), u, box=box)["path"]
    if text:
        with sqlite3.connect(work) as c:
            c.execute("INSERT INTO engagements (group_name) VALUES (?)", (text,))
    return tf.save(r.home, str(cache), 1, file(r), u, box=box, **{"release": True, **kw})


def log(r, *events: str) -> list[tuple]:
    return [(x["username"], x["event"], x["object"], x["detail"])
            for x in reversed(r.access_log(None)) if x["event"] in events]


def sql(r, text: str, *args) -> list:
    with sqlite3.connect(r.path) as c:
        return c.execute(text, args).fetchall()


# ----------------------------------------------------------------- the file
def test_the_file_is_no_database_any_more(reg, on, tmp_path):
    blob = open(file(reg), "rb").read()
    assert blob.startswith(sealing.MAGIC) and GROUP.encode() not in blob and b"SQLite" not in blob
    with pytest.raises(sqlite3.DatabaseError):
        groups(file(reg))
    assert reads(reg, on) == {"lead", "rev", "prep", RECOVERY}                    # not boss
    snap = tf.snapshot(str(tmp_path / "c"), 1, file(reg), Box(reg, 1, on["prep"], "prep"))
    assert groups(snap) == [GROUP]
    assert log(reg, "file encrypted") == [("lead", "file encrypted", None, "for lead, prep, rev")]


def test_every_save_has_a_new_key(reg, on, tmp_path):
    before = open(file(reg), "rb").read()
    head = sealing.read_header(file(reg))
    edit(reg, on, "prep", tmp_path / "c", "乙公司")
    after = sealing.read_header(file(reg))
    assert after["id"] != head["id"] and after["number"] == head["number"] + 1
    assert (after["signer"]["name"], after["signer"]["public"]) == ("prep", on["prep"].public)
    assert {n: e["public"] for n, e in after["to"].items()} == {
        n: e["public"] for n, e in head["to"].items()}
    old = Box(reg, 1, on["lead"], "lead").open(before)[2]
    with pytest.raises(NoKey):                             # the old file's key opens nothing new
        Box(reg, 1, None, "lead").file_key(after)
    assert old != Box(reg, 1, on["lead"], "lead").file_key(after)
    unchanged = open(file(reg), "rb").read()
    assert edit(reg, on, "rev", tmp_path / "c") == {"saved": False, "released": True, "lock": None}
    assert open(file(reg), "rb").read() == unchanged       # nothing to save, nothing written


@pytest.mark.parametrize("where", [30, 400, -5])
def test_a_changed_file_is_noticed(reg, on, tmp_path, where):
    """In the part that everybody can read, in an envelope, in the data."""
    blob = bytearray(open(file(reg), "rb").read())
    blob[where] ^= 1
    open(file(reg), "wb").write(blob)
    with pytest.raises((Damaged, NoKey)):
        tf.open_engagement(reg.home, str(tmp_path / "c"), 1, file(reg), "lead",
                           box=Box(reg, 1, on["lead"], "lead"))
    assert tf.list_locks(reg.home) == []                   # nobody is kept waiting by it


def test_nobody_can_add_themself_or_swap_files(reg, on, tmp_path):
    blob = open(file(reg), "rb").read()
    head = sealing.read_header(file(reg))
    fake = json.dumps({**head, "to": {**head["to"], "boss": head["to"]["lead"]}}).encode()
    front = sealing.MAGIC + len(fake).to_bytes(4, "big") + fake
    n = len(sealing.MAGIC) + 4 + int.from_bytes(blob[len(sealing.MAGIC):][:4], "big")
    with pytest.raises(Damaged):
        Box(reg, 1, on["lead"], "lead").open(front + blob[n:])
    k = reg.create_engagement("乙项目", "lead")
    shutil.copyfile(file(reg), file(reg, k))               # the other engagement's file
    with pytest.raises(Damaged, match="另一个项目"):
        Box(reg, k, on["lead"], "lead").check(file(reg, k))
    with pytest.raises(Damaged, match="不完整"):            # OneDrive is not done yet
        Box(reg, 1, on["lead"], "lead").open(blob[:len(blob) // 2])
    with pytest.raises(Damaged):
        Box(reg, 1, on["lead"], "lead").open(blob[:40])
    open(file(reg, k), "wb").close()
    with pytest.raises(Damaged, match="不是数据库"):
        Box(reg, k, on["lead"], "lead").take(file(reg, k), str(tmp_path / "x.db"))


# ----------------------------------------------------------------- the list
def test_a_removed_member_cannot_open_the_next_save(reg, on, tmp_path):
    before = open(file(reg), "rb").read()
    access.remove(reg, 1, "prep", "转到其他项目", "lead")
    box = Box(reg, 1, on["rev"], "rev")
    assert box.due(file(reg)) and "prep" in reads(reg, on)      # they could read this one anyway
    assert edit(reg, on, "rev", tmp_path / "c")["saved"] is False   # nothing changed, yet:
    assert reads(reg, on) == {"lead", "rev", RECOVERY} and not box.due(file(reg))
    assert log(reg, "file key replaced")[-1][3] == "for lead, rev; no longer prep"
    assert Box(reg, 1, on["prep"], "prep").open(before)[0]      # what they had, they have


@pytest.mark.parametrize("how", ["expired", "deactivated", "emergency"])
def test_only_a_member_in_force_gets_an_envelope(reg, on, monkeypatch, how):
    if how == "expired":
        access.change(reg, 1, "prep", "Preparer", "到月底为止", "lead", "2031-01-31 15:59:59")
        monkeypatch.setattr(registry, "_utc_now", lambda: "2031-02-01 00:00:00")
    elif how == "deactivated":
        reg.set_active("prep", False, "lead")
    else:
        access.enter(reg, 1, "项目组报告数据打不开", 4, "boss")
    box = Box(reg, 1, on["lead"], "lead")
    assert box.due(file(reg)) == (how != "emergency")
    box.renew(file(reg))
    assert reads(reg, on) == {"lead", "rev", RECOVERY} | ({"prep"} if how == "emergency" else set())


def test_the_work_of_a_removed_member_is_saved_for_the_others(reg, on, tmp_path):
    cache, box = str(tmp_path / "c"), Box(reg, 1, on["prep"], "prep")
    work = tf.open_engagement(reg.home, cache, 1, file(reg), "prep", box=box)["path"]
    with sqlite3.connect(work) as c:
        c.execute("INSERT INTO engagements (group_name) VALUES ('乙公司')")
    access.remove(reg, 1, "prep", "转到其他项目", "lead")
    assert tf.save(reg.home, cache, 1, file(reg), "prep", box=box, release=True)["saved"]
    assert reads(reg, on) == {"lead", "rev", RECOVERY}          # prep cannot open it themself
    assert GROUP in groups(tf.snapshot(cache, 1, file(reg), Box(reg, 1, on["rev"], "rev")))


def test_a_new_member_needs_a_hand_out(reg, on, tmp_path):
    access.add(reg, 1, "boss", "Reviewer", "接手复核", "lead")
    edit(reg, on, "rev", tmp_path / "c", "乙公司")
    assert "boss" not in reads(reg, on)                         # the list alone gives nothing
    box = Box(reg, 1, on["rev"], "rev")
    assert box.state(file(reg))["waits"] == ["boss"]
    tf.open_engagement(reg.home, str(tmp_path / "d"), 1, file(reg), "prep",
                       box=Box(reg, 1, on["prep"], "prep"))     # somebody is working on it
    box.give(file(reg), ["boss"])
    assert "boss" in reads(reg, on) and box.state(file(reg))["waits"] == []
    assert "boss" not in sealing.read_header(file(reg))["to"]
    tf.save(reg.home, str(tmp_path / "d"), 1, file(reg), "prep", release=True,
            box=Box(reg, 1, on["prep"], "prep"))
    assert "boss" in sealing.read_header(file(reg))["to"] and "boss" in reads(reg, on)
    assert log(reg, "key given") == [
        ("rev", "key given", "boss", sealing.fingerprint(on["boss"].public))]


def test_who_may_hand_out(reg, on):
    access.add(reg, 1, "boss", "Reviewer", "接手复核", "lead")
    with pytest.raises(NoKey):
        Box(reg, 1, on["boss"], "boss").give(file(reg), ["boss"])
    with pytest.raises(ValueError, match="不是项目成员"):
        Box(reg, 1, on["lead"], "lead").give(file(reg), ["somebody"])
    with pytest.raises(ValueError, match="请选择"):
        Box(reg, 1, on["lead"], "lead").give(file(reg), [])
    with pytest.raises(ValueError, match="只有管理员"):
        Box(reg, 1, on[RECOVERY], "rev").give(file(reg), ["boss"])
    access.remove(reg, 1, "prep", "转到其他项目", "lead")
    with pytest.raises(ValueError, match="已不是这个项目的成员"):
        Box(reg, 1, on["prep"], "prep").give(file(reg), ["boss"])
    assert not log(reg, "key given", "recovery key used") and not sql(
        reg, "SELECT 1 FROM engagement_keys")


def test_the_registry_alone_opens_nothing(reg, on, tmp_path):
    """An administrator changes the registry with another tool: another public key for a member, a
    member of their own, a hand-out that they sign themself, no recovery key, their own one."""
    theirs, rec = sealing._new_pair("rev"), sealing._new_pair(RECOVERY)
    head = sealing.read_header(file(reg))
    with sqlite3.connect(reg.path) as c:
        c.execute("UPDATE user_keys SET public=? WHERE username='rev'", (theirs.public,))
        c.execute("INSERT INTO engagement_members (eng_key, username, role, kind, granted_by, "
                  "granted_at) VALUES (1, 'boss', 'Reviewer', 'member', 'lead', '2026-01-01')")
        for u, key in (("rev", theirs), ("boss", on["boss"]), (RECOVERY, rec)):
            c.execute("INSERT INTO engagement_keys VALUES (1, ?, ?, ?, ?, ?, 'lead', '')",
                      (head["id"], u, key.public, json.dumps(head["to"]["lead"]), json.dumps(
                          Box(reg, 1, key, "")._link(1, u, key.public))))
        c.execute("UPDATE recovery_keys SET public=?", (rec.public,))
    edit(reg, on, "lead", tmp_path / "c", "乙公司")
    now, box = {**on, "rev": theirs, "other": rec}, Box(reg, 1, on["lead"], "lead")
    assert reads(reg, now) == {"lead", "prep", RECOVERY}        # the recovery key is the old one
    assert box.state(file(reg))["waits"] == ["boss", "rev", RECOVERY]
    for u in ("rev", "boss", RECOVERY):                         # nor does a careless member
        with pytest.raises(ValueError, match="可能有人直接修改了数据库，不能发放"):
            box.give(file(reg), [u])
    assert not log(reg, "key given")
    with sqlite3.connect(reg.path) as c:
        c.execute("DELETE FROM recovery_keys")                  # "off"
    edit(reg, on, "lead", tmp_path / "c", "丙公司")
    assert reads(reg, now) == {"lead", "prep", RECOVERY}        # once encrypted, always


def test_nothing_is_encrypted_for_a_key_from_nowhere(reg, tmp_path):
    """Written into the registry before encryption was on, for the day when it is."""
    theirs = sealing._new_pair("prep")
    with sqlite3.connect(reg.path) as c:
        c.execute("INSERT INTO user_keys (username, public) VALUES ('prep', ?)", (theirs.public,))
        c.execute("INSERT INTO recovery_keys (public, parts, created_by, created_at) VALUES "
                  "(?, 1, 'lead', '2026-12-26 00:00:00')", (sealing._new_pair(RECOVERY).public,))
    keys = {u: sealing.choose_password(reg, u, own(u) + "2") for u in ("lead", "rev")}
    edit(reg, keys, "rev", tmp_path / "c", "乙公司")
    assert sealing.read_header(file(reg)) is None                # not with their recovery key
    rec, _ = sealing.new_recovery(1, "lead")
    sealing.replace_recovery(reg, rec, 1, "lead")
    edit(reg, keys, "rev", tmp_path / "c", "丙公司")
    assert sealing.read_header(file(reg)) is None                # nobody is left out unasked
    assert sealing.in_doubt(sealing.log_says(reg), 1, Box(reg, 1, None, "").now()) == {
        "prep": "key"}
    assert sealing.seal_all(reg, reg.home, keys["lead"], "lead", only=1)["done"] == [1]
    keys = {**keys, "prep": theirs, RECOVERY: rec}
    assert reads(reg, keys) == {"lead", "rev", RECOVERY}
    assert Box(reg, 1, keys["rev"], "rev").state(file(reg))["waits"] == ["prep"]


def log_row(c, event: str, detail: str, who: str, about: str, first=False, sign="0" * 64,
            by_key=None) -> None:
    """Written into the log with another tool: after the last row, or before the first one."""
    i, prev = c.execute("SELECT log_id, hash FROM access_log ORDER BY log_id DESC LIMIT 1"
                        ).fetchone()
    c.execute("INSERT INTO access_log (log_id, at, username, event, detail, eng_key, object, "
              "prev_hash, hash, key_id) VALUES (?, '2026-12-26 00:00:00', ?, ?, ?, 1, ?, ?, ?, ?)",
              (-1 if first else i + 1, who, event, detail, about, "" if first else prev, sign,
               by_key))


FORGED = [None, {}, {"by_key": "deadbeef"}, {"sign": None}, {"first": True, "by_key": "deadbeef"},
          {"first": True, "sign": None}]


@pytest.mark.parametrize("row", FORGED)
def test_a_member_from_nowhere_gets_no_key(reg, on, row):
    """The log is a file, too: a row without a good signature is no proof, wherever it stands and
    whatever key it names."""
    with sqlite3.connect(reg.path) as c:
        c.execute("INSERT INTO engagement_members (eng_key, username, role, kind, granted_by, "
                  "granted_at) VALUES (1, 'boss', 'Reviewer', 'member', 'lead', '2026-12-26')")
        if row is not None:
            log_row(c, "member added", "Reviewer: 项目组成员", "lead", "boss", **row)
    box = Box(reg, 1, on["lead"], "lead")
    assert box.state(file(reg))["waits"] == ["boss"]
    with pytest.raises(ValueError, match="boss 在本项目的权限的有效签名记录.*移除并重新添加"):
        box.give(file(reg), ["boss"])
    access.remove(reg, 1, "boss", "查明后重新添加", "lead")
    access.add(reg, 1, "boss", "Reviewer", "加入项目组", "lead")
    box.give(file(reg), ["boss"])
    assert reads(reg, on) == {*on}


@pytest.mark.parametrize("row", FORGED)
def test_a_key_from_nowhere_gets_none_either(reg, on, row):
    theirs = sealing._new_pair("rev")
    with sqlite3.connect(reg.path) as c:
        c.execute("UPDATE user_keys SET public=? WHERE username='rev'", (theirs.public,))
        if row is not None:
            log_row(c, "personal key created", sealing.fingerprint(theirs.public), "rev", "rev",
                    **row)
    with pytest.raises(ValueError, match="rev 现在的钥匙的有效签名记录.*重置其密码"):
        Box(reg, 1, on["lead"], "lead").give(file(reg), ["rev"])
    reg.reset_password("rev", "from-lead-2", "lead")
    new = sealing.choose_password(reg, "rev", own("rev") + "2")
    if row is not None and "first" not in row:       # what came before it may be gone, too
        with pytest.raises(ValueError, match="在 rev 得到权限之后被改动过.*权限复核.*重新添加"):
            Box(reg, 1, on["lead"], "lead").give(file(reg), ["rev"])
        access.review(reg, 1, ["rev"], [], "lead")   # somebody else has looked again
    Box(reg, 1, on["lead"], "lead").give(file(reg), ["rev"])
    assert reads(reg, {"theirs": theirs, "new": new}) == {"new"}


@pytest.mark.parametrize("how", ["DELETE FROM access_log", "UPDATE access_log SET event='view'",
                                 "UPDATE access_log SET event='view', key_id='deadbeef'"])
def test_what_has_ended_does_not_come_back(reg, on, tmp_path, how):
    """A former member with the folder puts their row back and cuts the end of it out of the log;
    whoever knows an old password puts the key back that a reset had ended."""
    access.remove(reg, 1, "prep", "转到其他项目", "lead")
    reg.reset_password("rev", "from-lead-2", "lead")
    edit(reg, on, "lead", tmp_path / "c", "乙公司")
    assert reads(reg, on) == {"lead", RECOVERY}
    box = Box(reg, 1, on["lead"], "lead")
    with sqlite3.connect(reg.path) as c:
        c.execute("UPDATE user_keys SET replaced_at=NULL WHERE username='rev'")
    with pytest.raises(ValueError, match="rev 现在的钥匙的有效签名记录"):
        box.give(file(reg), ["rev"])
    with sqlite3.connect(reg.path) as c:
        c.execute("UPDATE engagement_members SET ended_at=NULL WHERE username='prep'")
    with pytest.raises(ValueError, match="prep 在本项目的权限的有效签名记录"):
        box.give(file(reg), ["prep"])
    with sqlite3.connect(reg.path) as c:
        c.execute(f"{how} WHERE event='member removed'")
    assert not access.verify(reg)                                # the table and the log agree
    with pytest.raises(ValueError, match="在 prep 得到权限之后被改动过"):
        box.give(file(reg), ["prep"])


def test_a_key_that_ended_is_pointed_out(reg, on, tmp_path):
    """The row that ended it is cut out of the log, and the table changed to match: a password that
    was reset, a recovery key that was replaced. A person's key is marked, as the fingerprint tells;
    the recovery key is refused, as another one is quickly made."""
    reg.local = str(tmp_path / "pc")                 # this computer has seen the new one
    reg.reset_password("rev", "from-lead-2", "lead")
    new, _ = sealing.new_recovery(1, "lead")
    sealing.replace_recovery(reg, new, 1, "lead")
    box = Box(reg, 1, on["lead"], "lead")
    box.give(file(reg), [RECOVERY])
    box.renew(file(reg))
    assert not any(sealing.is_older(sealing.log_says(reg), n) for n in on)
    with sqlite3.connect(reg.path) as c:
        c.execute("UPDATE user_keys SET replaced_at=NULL WHERE username='rev'")
        c.execute("DELETE FROM recovery_keys WHERE replaced_at IS NULL")
        c.execute("UPDATE recovery_keys SET replaced_at=NULL")
        c.execute("DELETE FROM access_log WHERE event IN ('password reset', "
                  "'recovery key replaced')")
    assert box.now()["rev"] == on["rev"].public and box.now()[RECOVERY] == on[RECOVERY].public
    assert all(sealing.is_older(sealing.log_says(reg), n) for n in on)
    for n, why in (("rev", "在 rev 得到权限之后被改动过"), (RECOVERY, "恢复密钥启用之后被改动过.*再更换一次")):
        with pytest.raises(ValueError, match=why):
            box.give(file(reg), [n])
    box.renew(file(reg))                             # and by itself nothing comes back
    assert reads(reg, {**on, "new": new}) == {"lead", "prep", "new"}
    newer, _ = sealing.new_recovery(1, "lead")
    sealing.replace_recovery(reg, newer, 1, "lead")
    box.give(file(reg), [RECOVERY])
    box.renew(file(reg))
    assert reads(reg, {**on, "new": new, "newer": newer}) == {"lead", "prep", "newer"}


# ----------------------------------------------------------------- the file is swapped
def switched_on(r, tmp_path) -> dict:
    """Encryption is on, and as in the app this computer remembers what it has seen. boss works in
    the same workspace, but not on this engagement. In tmp_path is what OneDrive's version history
    has from before."""
    shutil.copy(file(r), tmp_path / "readable.db")
    shutil.copy(r.path, tmp_path / "registry.db")
    r.local = str(tmp_path / "pc")
    rec, _ = sealing.new_recovery(1, "lead")
    keys = {RECOVERY: rec, "lead": sealing.switch_on(r, rec, 1, "lead", own("lead"))}
    for u in ("rev", "prep", "boss"):
        keys[u] = sealing.choose_password(r, u, own(u))
    assert sealing.seal_all(r, r.home, keys["lead"], "lead")["done"] == [1]
    return keys


def computer(r, name: str) -> Registry:
    """The same team folder on another computer, which has not seen the engagement yet."""
    return Registry(r.home, team=True, local=os.path.join(os.path.dirname(r.home), name))


def look(r, keys, u: str) -> list[str]:
    return groups(tf.snapshot(r.local, 1, file(r), Box(r, 1, keys[u], u)))


def put_back(r, blob: bytes) -> None:
    with open(file(r), "wb") as f:
        f.write(blob)


def current(r) -> bytes:
    with open(file(r), "rb") as f:
        return f.read()


def swap(r, tmp_path, how: str) -> None:
    """What somebody with the folder, but without any key, can do."""
    for what in how.split(" + "):
        if what == "gone":
            os.remove(file(r))
        elif what == "readable":
            shutil.copy(tmp_path / "readable.db", file(r))
        elif what == "older registry":
            shutil.copy(tmp_path / "registry.db", r.path)
        else:
            sql(r, {"log cut": "DELETE FROM access_log WHERE event='file encrypted'",
                    "newcomer": "INSERT INTO engagement_members (eng_key, username, role, kind, "
                                "granted_by, granted_at) VALUES (1, 'boss', 'Reviewer', 'member', "
                                "'lead', '2026-12-26 00:00:00')",
                    "off": "DELETE FROM recovery_keys"}[what])


def readable(r, text: str) -> list[str]:
    """The files in the team folder in which this can be read with any tool."""
    return [n for n in os.listdir(r.eng_dir)
            if text.encode() in open(os.path.join(r.eng_dir, n), "rb").read()]


SWAPS = ["gone", "gone + log cut", "gone + newcomer", "gone + off", "gone + older registry",
         "readable", "readable + log cut", "readable + newcomer", "readable + older registry"]


@pytest.mark.parametrize("how", SWAPS)
def test_new_work_is_never_written_readable_again(reg, tmp_path, how):
    """The encrypted file goes while rev works on it. With "older registry" nothing in the folder
    knows of encryption any more; this computer does."""
    keys = switched_on(reg, tmp_path)
    cache, box = reg.local, Box(reg, 1, keys["rev"], "rev")
    work = tf.open_engagement(reg.home, cache, 1, file(reg), "rev", box=box)["path"]
    with sqlite3.connect(work) as c:
        c.execute("INSERT INTO engagements (group_name) VALUES ('新的工作')")
    swap(reg, tmp_path, how)
    assert tf.open_engagement(reg.home, cache, 1, file(reg), "rev", box=box)["resumed"]
    with pytest.raises(tf.ConflictError) as e:
        tf.save(reg.home, cache, 1, file(reg), "rev", box=box, release=True)
    assert readable(reg, "新的工作") == [] and tf.read_lock(reg.home, 1)["user"] == "rev"
    copy = e.value.copy
    if "older registry" in how:                      # which knows nobody's key
        assert os.path.dirname(copy) == cache and f"{copy} on this computer" in str(e.value)
        assert "新的工作" in groups(copy)
    else:                                            # beside the team file, for the same people
        assert os.path.dirname(copy) == reg.eng_dir
        assert set(sealing.read_header(copy)["to"]) == {"lead", "rev", "prep", RECOVERY}


@pytest.mark.parametrize("how", SWAPS)
def test_a_readable_file_in_its_place_is_not_opened(reg, tmp_path, how):
    keys = switched_on(reg, tmp_path)
    swap(reg, tmp_path, how)
    box = Box(reg, 1, keys["rev"], "rev")
    for see in (lambda: tf.open_engagement(reg.home, reg.local, 1, file(reg), "rev", box=box),
                lambda: tf.snapshot(reg.local, 1, file(reg), box)):
        with pytest.raises(Damaged, match="被删除了" if "gone" in how else "以前已加密") as e:
            see()
        assert e.value.en.isascii()
    assert tf.list_locks(reg.home) == [] and box.state(file(reg))["swapped"]
    assert not box.due(file(reg))                    # nor does it become the right one by itself
    if "readable" in how and "older" not in how:     # an administrator says that it is
        now = {"only": 1, "reg": reg, "home": reg.home}
        assert not sealing.seal_all(reg, reg.home, keys["lead"], "lead")["done"]
        assert not sealing.seal_all(key=keys["boss"], by="boss", **now)["done"]    # no member
        assert sealing.seal_all(key=keys["lead"], by="lead", **now)["done"] == [1]
        assert reads(reg, keys) == {"lead", "rev", "prep", RECOVERY}
        assert look(reg, keys, "rev") == [GROUP] and not box.state(file(reg))["swapped"]
        assert [x[:2] for x in log(reg, "readable file accepted")] == [
            ("lead", "readable file accepted")]
        assert len(log(reg, "file encrypted")) == ("cut" not in how)


def test_the_first_look_goes_by_the_log(reg, tmp_path):
    """A computer that has not seen the file encrypted. An unsigned row does not make it so; and
    where the end of the log is cut off, there is no trace."""
    keys, there = switched_on(reg, tmp_path), computer(reg, "pc2")
    swap(reg, tmp_path, "readable")
    with pytest.raises(Damaged, match="以前已加密"):
        look(there, keys, "rev")
    swap(reg, tmp_path, "log cut")
    with sqlite3.connect(reg.path) as c:
        log_row(c, "file encrypted", "for lead", "lead", None)
    assert not Box(there, 1, None, "").was_sealed() and Box(reg, 1, None, "").was_sealed()


def made_up(r, tmp_path, key: sealing.Key, number: int, **more) -> None:
    """Public keys are public: a file that opens for every member, and for whoever made it."""
    box = Box(r, 1, key, "lead")
    to = {**box.now(), **{n: k.public for n, k in more.items()}}
    put_back(r, sealing.seal((tmp_path / "readable.db").read_bytes(), 1, {
        n: {"public": p, "line": [box._link(number - 1, n, p)]} for n, p in to.items()},
        key, number))


@pytest.mark.parametrize("number", ["the same", 2, 99])
@pytest.mark.parametrize("who", ["a colleague", "somebody else", "their recovery key"])
def test_a_file_that_no_member_has_saved(reg, tmp_path, monkeypatch, who, number):
    """A colleague who does not work on the engagement has the workspace's master key, so they can
    make the registry and its log say that they do."""
    keys = switched_on(reg, tmp_path)
    box = Box(reg, 1, keys["rev"], "rev")
    work = tf.open_engagement(reg.home, reg.local, 1, file(reg), "rev", box=box)["path"]
    with sqlite3.connect(work) as c:
        c.execute("INSERT INTO engagements (group_name) VALUES ('新的工作')")
    access.add(reg, 1, "boss", "Reviewer", "加入项目组", "lead")
    key = {"a colleague": keys["boss"], "somebody else": sealing._new_pair("boss"),
           "their recovery key": sealing._new_pair(RECOVERY)}[who]
    with monkeypatch.context() as m:
        if number == "the same":                     # and the same id
            right = sealing.read_header(file(reg))["id"]
            m.setattr(sealing.secrets, "token_hex", lambda n: right)
        made_up(reg, tmp_path, key, number if number != "the same" else 1,
                **{"boss": keys["boss"], key.name: key})
    made = current(reg)
    with pytest.raises(tf.ConflictError) as e:
        tf.save(reg.home, reg.local, 1, file(reg), "rev", box=box)
    assert os.path.dirname(e.value.copy) == reg.local and "新的工作" in groups(e.value.copy)
    os.remove(tf.lock_path(reg.home, 1))
    for act in (lambda: edit(reg, keys, "rev", reg.local, "新的工作"), lambda: look(reg, keys, "rev"),
                lambda: box.renew(file(reg)), lambda: box.give(file(reg), ["boss"])):
        with pytest.raises(Damaged, match="不是由这个项目的成员保存的"):
            act()
    assert box.state(file(reg))["foreign"] and not box.due(file(reg)) and current(reg) == made
    assert tf.list_locks(reg.home) == [] and tf.conflict_copies(reg.home) == []
    there = computer(reg, "pc2")                     # which has not seen the right one
    if who != "a colleague":
        with pytest.raises(Damaged, match="不是由这个项目的成员保存的"):
            look(there, keys, "rev")
    else:                                            # their key is in the log, so nobody can tell
        assert look(there, keys, "rev") == [GROUP]


def signed_as(name: str, public: str, key: sealing.Key) -> sealing.Key:
    """Says that it is somebody else's key; the secret is their own one."""
    out = sealing.Key(name, key.secret)
    out.__dict__["public"] = public
    return out


@pytest.mark.parametrize("memory", [True, False])
def test_a_hand_out_that_nobody_has_signed(reg, tmp_path, memory):
    """boss says that lead has let them in, or uses the signature by which lead let in rev."""
    keys = switched_on(reg, tmp_path)
    reg.reset_password("rev", "from-lead-2", "lead")
    keys["rev"] = sealing.choose_password(reg, "rev", own("rev") + "2")
    Box(reg, 1, keys["lead"], "lead").give(file(reg), ["rev"])
    link, = sql(reg, "SELECT link FROM engagement_keys")[0]
    access.add(reg, 1, "boss", "Reviewer", "加入项目组", "lead")
    head = sealing.read_header(file(reg))
    posing = signed_as("lead", keys["lead"].public, keys["boss"])
    made = json.dumps(Box(reg, 1, posing, "")._link(1, "boss", keys["boss"].public))
    before = current(reg)
    reg.local = reg.local if memory else None
    for x in (link, made):
        put_back(reg, before)
        sql(reg, "INSERT OR REPLACE INTO engagement_keys VALUES (1, ?, 'boss', ?, ?, ?, '', '')",
            head["id"], keys["boss"].public, json.dumps(head["to"]["lead"]), x)
        assert "boss" in Box(reg, 1, keys["lead"], "lead").state(file(reg))["waits"]
        Box(reg, 1, keys["lead"], "lead").renew(file(reg))
        assert reads(reg, keys) == {"lead", "rev", "prep", RECOVERY}
    if memory:                                       # nor do they get further with it in a file
        box = Box(reg, 1, keys["boss"], "boss")
        put_back(reg, sealing.seal((tmp_path / "readable.db").read_bytes(), 1, {
            n: {"public": p, "line": []} for n, p in box.now().items()}, keys["boss"], 99,
            [{**json.loads(made), "number": 98}]))
        with pytest.raises(Damaged, match="不是由这个项目的成员保存的"):
            look(reg, keys, "lead")


def test_nobody_can_sign_for_somebody_else(reg, tmp_path):
    keys = switched_on(reg, tmp_path)
    signer = sealing.read_header(file(reg))["signer"]
    posing = signed_as("lead", keys["lead"].public, keys["boss"])
    assert signer == {"name": "lead", "public": posing.public, "line": []}
    made_up(reg, tmp_path, posing, 2)
    with pytest.raises(Damaged, match="不完整"):
        look(reg, keys, "rev")


def test_a_hand_out_counts_for_one_engagement_and_from_then_on(reg, tmp_path):
    """boss was given the key of another engagement by lead, and once that of this one. Neither
    signature lets them in here now."""
    keys, k = switched_on(reg, tmp_path), reg.create_engagement("乙项目", "lead")
    lead = Box(reg, k, keys["lead"], "lead")
    lead.anyway = True
    lead.renew(file(reg, k))
    for e in (k, 1):
        access.add(reg, e, "boss", "Reviewer", "加入项目组", "lead")
        Box(reg, e, keys["lead"], "lead").give(file(reg, e), ["boss"])
    access.remove(reg, 1, "boss", "不再参与", "lead")
    edit(reg, keys, "rev", reg.local, "乙公司")
    access.add(reg, 1, "boss", "Reviewer", "加入项目组", "lead")          # by themself
    old = dict(sql(reg, "SELECT eng_key, link FROM engagement_keys"))
    assert reads(reg, keys) == {"lead", "rev", "prep", RECOVERY} and set(old) == {1, k}
    head, box = sealing.read_header(file(reg)), Box(reg, 1, keys["boss"], "boss")
    for link in (*old.values(), json.dumps(box._link(2, "boss", keys["boss"].public)), "[]", "{}"):
        sql(reg, "INSERT OR REPLACE INTO engagement_keys VALUES (1, ?, 'boss', ?, ?, ?, '', '')",
            head["id"], keys["boss"].public, json.dumps(head["to"]["lead"]), link)
        assert "boss" in box.state(file(reg))["waits"]
        with pytest.raises(NoKey):
            look(reg, keys, "boss")


def test_a_former_member_puts_an_older_file_back(reg, tmp_path):
    """And their name on the list; as they have the master key, the log agrees. The older file
    opens, somebody may have restored it on purpose, but the next one is not for them."""
    keys = switched_on(reg, tmp_path)
    before = current(reg)
    access.remove(reg, 1, "prep", "转到其他项目", "lead")
    edit(reg, keys, "lead", reg.local, "乙公司")
    box = Box(reg, 1, keys["lead"], "lead")
    assert reads(reg, keys) == {"lead", "rev", RECOVERY} and box.older(file(reg)) is None
    put_back(reg, before)
    access.add(reg, 1, "prep", "Preparer", "回到项目组", "lead")
    assert look(reg, keys, "lead") == [GROUP] and "prep" in reads(reg, keys)
    assert box.older(file(reg))["number"] == 1 and box.state(file(reg))["waits"] == ["prep"]
    assert not box.due(file(reg))                    # nor does it become the latest by itself
    edit(reg, keys, "lead", reg.local, "新的工作")
    assert [x[0] for x in log(reg, "older file continued")] == ["lead"]
    assert reads(reg, keys) == {"lead", "rev", RECOVERY} and box.older(file(reg)) is None
    assert sealing.read_header(file(reg))["number"] == 3
    made_up(reg, tmp_path, keys["prep"], 99)                     # nor do they save for others
    with pytest.raises(Damaged, match="不是由这个项目的成员保存的"):
        look(reg, keys, "lead")


def test_the_list_of_the_latest_file_counts(reg, tmp_path):
    """The other computer remembers prep, who has left and is on the registry's list again, by
    themself. And boss, whom a changed program has let in, unsigned."""
    keys, there = switched_on(reg, tmp_path), computer(reg, "pc2")
    assert look(there, keys, "rev") == [GROUP]
    access.remove(reg, 1, "prep", "转到其他项目", "lead")
    edit(reg, keys, "lead", reg.local, "乙公司")
    access.add(reg, 1, "prep", "Preparer", "回到项目组", "lead")
    box = Box(there, 1, keys["rev"], "rev")
    assert box.state(file(reg))["waits"] == ["prep"] and not box.due(file(reg))
    box.renew(file(reg))                             # without a look at it first
    assert reads(reg, keys) == {"lead", "rev", RECOVERY}
    access.add(reg, 1, "boss", "Reviewer", "加入项目组", "lead")
    now = Box(reg, 1, None, "").now()
    put_back(reg, sealing.seal((tmp_path / "readable.db").read_bytes(), 1, {
        n: {"public": p, "line": []} for n, p in now.items()}, keys["lead"], 9))
    assert look(there, keys, "rev") == [GROUP] and "boss" in reads(reg, keys)
    edit(there, keys, "rev", there.local, "丙公司")
    assert reads(reg, keys) == {"lead", "rev", RECOVERY}


def test_an_older_version_is_restored(reg, tmp_path):
    """On purpose. It brings back its content, not its list: who has joined since stays."""
    keys = switched_on(reg, tmp_path)
    before, there = current(reg), computer(reg, "pc2")
    edit(reg, keys, "rev", reg.local, "乙公司")
    access.add(reg, 1, "boss", "Reviewer", "加入项目组", "lead")
    Box(reg, 1, keys["lead"], "lead").give(file(reg), ["boss"])
    edit(reg, keys, "rev", reg.local)
    assert "boss" in reads(reg, keys) and "乙公司" in look(there, keys, "boss")
    put_back(reg, before)
    box = Box(reg, 1, keys["rev"], "rev")
    assert box.older(file(reg)) and box.state(file(reg))["waits"] == ["boss"]
    with pytest.raises(NoKey):                                   # until somebody works on it
        look(reg, keys, "boss")
    box.give(file(reg), ["boss"])                                # or hands it out
    assert look(reg, keys, "boss") == [GROUP]
    sql(reg, "DELETE FROM engagement_keys")
    edit(reg, keys, "rev", reg.local, "丙公司")
    assert reads(reg, keys) == {*keys} and sealing.read_header(file(reg))["number"] == 4
    assert look(there, keys, "boss") == sorted([GROUP, "丙公司"])
    edit(there, keys, "prep", there.local, "丁公司")
    assert reads(reg, keys) == {*keys} and "丁公司" in look(reg, keys, "rev")


def test_a_computer_that_was_away_follows_the_signatures(reg, tmp_path):
    """Everybody it knew but prep has left meanwhile, and prep has a new key."""
    keys, there = switched_on(reg, tmp_path), computer(reg, "pc2")
    assert look(there, keys, "prep") == [GROUP]
    reg.create_user("new", "New", "Preparer", "from-boss", by="boss")
    keys["new"] = sealing.choose_password(reg, "new", own("new-1"))
    access.add(reg, 1, "boss", "Reviewer", "加入项目组", "lead")
    Box(reg, 1, keys["rev"], "rev").give(file(reg), ["boss"])
    edit(reg, keys, "rev", reg.local, "乙公司")
    access.remove(reg, 1, "rev", "转到其他项目", "boss")
    reg.reset_password("prep", "from-boss-2", "boss")
    old, keys["prep"] = keys["prep"], sealing.choose_password(reg, "prep", own("prep") + "2")
    access.add(reg, 1, "new", "Preparer", "加入项目组", "boss")
    Box(reg, 1, keys["boss"], "boss").give(file(reg), ["new", "prep"])
    edit(reg, keys, "boss", reg.local, "丙公司")
    access.remove(reg, 1, "lead", "转到其他项目", "boss")
    edit(reg, keys, "new", reg.local, "丁公司")
    assert sealing.read_header(file(reg))["signer"]["name"] == "new"
    assert look(there, keys, "prep") == sorted([GROUP, "乙公司", "丙公司", "丁公司"])
    edit(there, keys, "prep", there.local, "戊公司")
    assert reads(reg, {**keys, "old": old}) == {"boss", "new", "prep", RECOVERY}


def test_a_computer_that_was_away_while_the_file_was_swapped(reg, tmp_path):
    """boss has joined meanwhile and accepts the readable one: the signatures go on."""
    keys, there = switched_on(reg, tmp_path), computer(reg, "pc2")
    assert look(there, keys, "prep") == [GROUP]
    access.add(reg, 1, "boss", "Reviewer", "加入项目组", "lead")
    Box(reg, 1, keys["rev"], "rev").give(file(reg), ["boss"])
    edit(reg, keys, "rev", reg.local, "乙公司")
    swap(reg, tmp_path, "readable")
    assert sealing.seal_all(reg, reg.home, keys["boss"], "boss", only=1)["done"] == [1]
    head = sealing.read_header(file(reg))
    assert (head["signer"]["name"], head["number"]) == ("boss", 3)
    assert look(there, keys, "prep") == [GROUP] and reads(reg, keys) == {*keys}


def test_the_last_save_of_a_removed_member_is_theirs(reg, tmp_path):
    """They still had it checked out. Not one that they put there later."""
    keys, there = switched_on(reg, tmp_path), computer(reg, "pc2")
    box = Box(there, 1, keys["prep"], "prep")
    work = tf.open_engagement(reg.home, there.local, 1, file(reg), "prep", box=box)["path"]
    with sqlite3.connect(work) as c:
        c.execute("INSERT INTO engagements (group_name) VALUES ('乙公司')")
    access.remove(reg, 1, "prep", "转到其他项目", "lead")
    assert tf.save(reg.home, there.local, 1, file(reg), "prep", box=box, release=True)["saved"]
    assert "乙公司" in look(reg, keys, "rev") and reads(reg, keys) == {"lead", "rev", RECOVERY}


def test_a_gap_in_the_log_shuts_nobody_out(reg, tmp_path):
    """Or else one row cut out would be enough to do so. Whose own row is gone is out alone."""
    keys = switched_on(reg, tmp_path)
    keys.pop("boss")
    sql(reg, "DELETE FROM access_log WHERE log_id=2")
    assert not reg.verify_log()["ok"]
    for r, u in ((reg, "rev"), (reg, "lead"), (computer(reg, "pc2"), "prep")):
        edit(r, keys, u, r.local, "新的工作")
        assert reads(reg, keys) == {*keys}
    sql(reg, "DELETE FROM access_log WHERE event='member added' AND object='prep'")
    edit(reg, keys, "rev", reg.local, "新的工作")
    assert reads(reg, keys) == {"lead", "rev", RECOVERY}


@pytest.mark.parametrize("how", ["older registry", "no rows"])
def test_no_save_that_no_member_could_open(reg, tmp_path, how):
    """With an older registry nobody has a key, without the rows of the log nobody is confirmed:
    the work stays where it is."""
    keys = switched_on(reg, tmp_path)
    box = Box(reg, 1, keys["rev"], "rev")
    work = tf.open_engagement(reg.home, reg.local, 1, file(reg), "rev", box=box)["path"]
    with sqlite3.connect(work) as c:
        c.execute("INSERT INTO engagements (group_name) VALUES ('新的工作')")
    before = current(reg)
    shutil.copy(reg.path, tmp_path / "keep.db")
    if how == "older registry":
        swap(reg, tmp_path, how)
    else:
        sql(reg, "DELETE FROM access_log WHERE event='personal key created'")
    with pytest.raises(Damaged, match="没有任何一名成员能打开"):
        tf.save(reg.home, reg.local, 1, file(reg), "rev", box=box, release=True)
    assert current(reg) == before and "新的工作" in groups(work)
    shutil.copy(tmp_path / "keep.db", reg.path)                  # the right one is back
    assert tf.save(reg.home, reg.local, 1, file(reg), "rev", box=box, release=True)["saved"]
    assert reads(reg, keys) == {"lead", "rev", "prep", RECOVERY}


def test_a_recovery_key_that_was_replaced_stays_out(reg, tmp_path):
    """Whoever has stolen it puts back a file from before."""
    keys = switched_on(reg, tmp_path)
    before, box = current(reg), Box(reg, 1, keys["lead"], "lead")
    new, _ = sealing.new_recovery(1, "lead")
    sealing.replace_recovery(reg, new, 1, "lead")
    now = {"lead": keys["lead"], "rev": keys["rev"], "old": keys[RECOVERY], "new": new}
    edit(reg, keys, "rev", reg.local, "乙公司")                    # not confirmed yet: as before
    assert reads(reg, now) == {"lead", "rev", "old"}
    box.give(file(reg), [RECOVERY])
    box.renew(file(reg))
    assert reads(reg, now) == {"lead", "rev", "new"}
    put_back(reg, before)
    edit(reg, keys, "rev", reg.local, "新的工作")
    assert reads(reg, now) == {"lead", "rev", "new"}
    assert look(computer(reg, "pc2"), keys, "rev") == sorted([GROUP, "新的工作"])
    put_back(reg, before)
    swap(reg, tmp_path, "off")                       # and there is no recovery key in the registry
    edit(reg, keys, "rev", reg.local, "丙公司")
    assert reads(reg, now) == {"lead", "rev", "new"}


def test_what_a_computer_remembers(reg, tmp_path, monkeypatch):
    """The latest file and whose keys were in it. Neither another registry nor another master key
    in the folder changes that; a new engagement with this number does."""
    keys = switched_on(reg, tmp_path)
    box, path = Box(reg, 1, keys["rev"], "rev"), reg.seen_path(1)
    first, head = json.load(open(path, encoding="utf-8")), sealing.read_header(file(reg))
    assert (first["number"], first["past"], first["signer"]) == (1, [], head["signer"])
    assert sealing._keys_in(first) == sealing._keys_in(head) and "box" not in first["to"]["rev"]
    access.remove(reg, 1, "prep", "转到其他项目", "lead")
    edit(reg, keys, "rev", reg.local, "乙公司")
    then = json.load(open(path, encoding="utf-8"))
    assert (then["number"], set(then["to"]), then["signer"]["name"]) == (
        2, {"lead", "rev", RECOVERY}, "rev")
    assert keys["prep"].public in then["past"]
    sql(reg, "DELETE FROM access_log")
    with monkeypatch.context() as m:
        m.setenv(protect.KEY_ENV, base64.urlsafe_b64encode(b"n" * 32).decode())
        assert box.was_sealed() and box._seen() == then
    for spoilt in ("", "[]", '{"to": {}}', json.dumps({**then, "to": {}}), json.dumps(
            {k: v for k, v in then.items() if k != "past"})):
        with open(path, "w", encoding="utf-8") as f:
            f.write(spoilt)
        assert not box.was_sealed()
    box._remember(sealing.read_header(file(reg)), then["to"])
    other = Registry(str(tmp_path / "again"), team=True, local=reg.local)
    assert box.was_sealed() and other.create_engagement("乙项目", "lead") == 1
    assert not box.was_sealed()


def test_the_first_encryption_waits_after_the_log_was_altered(reg, tmp_path):
    """Before encryption was on, a former member put their row back and cut the end of it out of
    the log. The table and the log agree, so somebody has to look at the list."""
    access.remove(reg, 1, "prep", "转到其他项目", "lead")
    rec, _ = sealing.new_recovery(1, "lead")
    keys = {RECOVERY: rec, "lead": sealing.switch_on(reg, rec, 1, "lead", own("lead"))}
    with sqlite3.connect(reg.path) as c:
        c.execute("UPDATE engagement_members SET ended_at=NULL WHERE username='prep'")
        c.execute("DELETE FROM access_log WHERE event='member removed'")
    for u in ("rev", "prep"):
        keys[u] = sealing.choose_password(reg, u, own(u))
    assert not access.verify(reg)
    assert sealing.in_doubt(sealing.log_says(reg), 1, Box(reg, 1, None, "").now()) == {
        "lead": "log", "rev": "log", "prep": "log"}
    assert sealing.seal_all(reg, reg.home, keys["lead"], "lead")["done"] == []
    edit(reg, keys, "rev", tmp_path / "c", "乙公司")
    assert sealing.read_header(file(reg)) is None
    access.review(reg, 1, ["rev"], ["prep"], "lead")             # what looking at it brought up
    edit(reg, keys, "rev", tmp_path / "c", "丙公司")
    assert sealing.read_header(file(reg)) is None
    access.review(reg, 1, ["lead"], [], "rev")                   # nobody keeps their own
    edit(reg, keys, "rev", tmp_path / "c", "丁公司")
    assert reads(reg, keys) == {"lead", "rev", RECOVERY}


def test_rows_of_a_master_key_from_before_still_count(reg, monkeypatch):
    """The key file was lost, an administrator made a new one: that is no reason to shut out the
    members from before."""
    monkeypatch.setenv(protect.KEY_ENV, base64.urlsafe_b64encode(b"n" * 32).decode())
    reg.key_replaced("lead")
    rec, _ = sealing.new_recovery(1, "lead")
    keys = {RECOVERY: rec, "lead": sealing.switch_on(reg, rec, 1, "lead", own("lead"))}
    for u in ("rev", "prep"):
        keys[u] = sealing.choose_password(reg, u, own(u))
    assert reg.verify_log()["unchecked"] and not reg.verify_log()["problems"]
    assert sealing.seal_all(reg, reg.home, keys["lead"], "lead")["done"] == [1]
    assert reads(reg, keys) == {*keys}
    with sqlite3.connect(reg.path) as c:                         # but only what was there then
        c.execute("INSERT INTO engagement_members (eng_key, username, role, kind, granted_by, "
                  "granted_at) VALUES (1, 'boss', 'Reviewer', 'member', 'lead', '2026-12-26')")
        log_row(c, "member added", "Reviewer: 项目组成员", "lead", "boss", by_key="deadbeef")
    sealing.choose_password(reg, "boss", own("boss"))
    with pytest.raises(ValueError, match="boss 在本项目的权限的有效签名记录"):
        Box(reg, 1, keys["lead"], "lead").give(file(reg), ["boss"])


def test_nothing_is_saved_that_nobody_can_open():
    with pytest.raises(ValueError, match="没有人能打开"):
        sealing.seal(b"SQLite format 3\x00", 1, {}, sealing._new_pair("prep"))


@pytest.mark.parametrize("spoil", [
    lambda h: h["to"].pop(RECOVERY), lambda h: h.update(to=["prep"]),
    lambda h: h.update(eng_key="1"), lambda h: h["to"]["prep"].update(public="AAAA"),
    lambda h: h["to"]["prep"].pop("box"), lambda h: h["to"].update(rev="x"), lambda h: h.pop("at"),
    lambda h: h.pop("signer"), lambda h: h["signer"].update(public="AAAA"),
    lambda h: h["to"]["prep"].update(line=[{"by": 1}]), lambda h: h.update(number="2"),
    lambda h: h["signer"].update(name="[lead](https://example.com)")])
def test_a_file_that_this_program_did_not_write(reg, on, spoil):
    """Every one of ours opens with the recovery key too: one that lacks it is not read, nor saved
    over, nor taken for an ordinary database."""
    with open(file(reg), "rb") as f:
        blob = f.read()
    front, head = sealing._front(blob)
    spoil(head)
    new = json.dumps(head).encode()
    bad = sealing.MAGIC + len(new).to_bytes(4, "big") + new + blob[len(front):]
    with open(file(reg), "wb") as f:
        f.write(bad)
    box = Box(reg, 1, on["prep"], "prep")
    for act in (sealing.read_header, box.state, box.check, box.renew):
        with pytest.raises(sealing.Damaged):
            act(file(reg))
    with open(file(reg), "rb") as f:
        assert f.read() == bad


# ----------------------------------------------------------------- passwords and key pairs
def test_a_key_pair_needs_a_password_of_ones_own(reg):
    assert sealing.sign_in(reg, "prep", "from-lead") == (None, None)               # not on yet
    rec, _ = sealing.new_recovery(1, "lead")
    lead = sealing.switch_on(reg, rec, 1, "lead", own("lead"))
    again, why = sealing.sign_in(reg, "lead", own("lead"))
    assert (again.public, why) == (lead.public, None)
    assert sealing.sign_in(reg, "prep", "from-lead") == (None, "given")
    for bad, says in (("short", "至少 10 个字符"), ("aaaaaaaaaaaa", "5 个不同"),
                      ("prep-2026-prep", "用户名")):
        with pytest.raises(ValueError, match=says):
            sealing.choose_password(reg, "prep", bad)
    key = sealing.choose_password(reg, "prep", own("prep"))
    assert reg.authenticate("prep", own("prep")) and not reg.authenticate("prep", "from-lead")
    assert sealing.sign_in(reg, "prep", own("prep"))[0].public == key.public
    raw = key.secret
    blob = open(reg.path, "rb").read()
    assert raw not in blob and sealing._b64(raw).encode() not in blob
    stored, = sql(reg, "SELECT password_hash FROM users WHERE username='prep'")[0]
    assert stored.startswith("scrypt$4$8$1$")                  # not the easier one to try


def test_the_password_from_somebody_else_cannot_be_kept(reg):
    reg.reset_password("prep", "long-enough-anyway", "lead")
    rec, _ = sealing.new_recovery(1, "lead")
    sealing.switch_on(reg, rec, 1, "lead", own("lead"))
    with pytest.raises(ValueError, match="别人设置"):
        sealing.choose_password(reg, "prep", "long-enough-anyway")
    assert not log(reg, "failed sign-in")


def test_a_short_password_of_ones_own_is_changed_first(reg):
    reg.create_user("short", "Short", "Preparer", "8-chars!")
    rec, _ = sealing.new_recovery(1, "lead")
    sealing.switch_on(reg, rec, 1, "lead", own("lead"))
    assert sealing.sign_in(reg, "short", "8-chars!") == (None, "weak")


def test_a_new_password_keeps_the_key(reg, on):
    with pytest.raises(ValueError, match="现在的密码不正确"):
        sealing.change_password(reg, "prep", "a guess, not it", "another-password")
    assert log(reg, "failed sign-in")[-1] == ("prep", "failed sign-in", None, "while signed in")
    key = sealing.change_password(reg, "prep", own("prep"), "another-password")
    assert key.public == on["prep"].public and "prep" in reads(reg, {"prep": key})
    assert not reg.authenticate("prep", own("prep"))
    assert sealing.sign_in(reg, "prep", "another-password")[0].public == key.public
    assert len(log(reg, "personal key created")) == 4
    assert log(reg, "password changed")[-1][0] == "prep"
    with pytest.raises(ValueError, match="修改我的密码"):        # would lose their key
        reg.reset_password("lead", "from-the-list-of-users", "lead")


def test_a_password_can_be_changed_without_encryption(reg):
    assert sealing.change_password(reg, "prep", "from-lead", own("prep")) is None
    assert reg.authenticate("prep", own("prep")) and not sealing.user_keys(reg)
    stored, = sql(reg, "SELECT password_hash FROM users WHERE username='prep'")[0]
    assert "$" not in stored                                   # an older version can check it


def test_resetting_a_password_does_not_give_the_data(reg, on, tmp_path):
    reg.reset_password("rev", "from-boss-now", "boss")
    assert sealing.sign_in(reg, "rev", "from-boss-now") == (None, "given")
    new = sealing.choose_password(reg, "rev", "chosen-by-boss")
    assert new.public != on["rev"].public and reads(reg, {"rev": new}) == set()
    edit(reg, on, "prep", tmp_path / "c", "乙公司")
    assert reads(reg, {**on, "new": new}) == {"lead", "prep", RECOVERY}
    assert reads(reg, {"rev": new}) == set()                   # and the old key is no good either
    box = Box(reg, 1, on["lead"], "lead")
    assert box.state(file(reg))["waits"] == ["rev"]
    box.give(file(reg), ["rev"])                               # after a call to rev
    assert reads(reg, {"rev": new}) == {"rev"}


def test_a_reset_by_an_older_version(reg, on):
    """It knows nothing of keys and leaves both columns as they are."""
    salt = "00" * 16
    import hashlib
    with sqlite3.connect(reg.path) as c:
        c.execute("UPDATE users SET password_hash=?, salt=? WHERE username='rev'",
                  (hashlib.pbkdf2_hmac("sha256", b"from-v57", bytes.fromhex(salt), 1000).hex(),
                   salt))
        registry.append_log(c, "lead", "password reset", "rev")
    assert reg.authenticate("rev", "from-v57")
    assert sealing.sign_in(reg, "rev", "from-v57") == (None, "given")
    new = sealing.choose_password(reg, "rev", own("rev"))
    assert new.public != on["rev"].public and sealing.user_keys(reg)["rev"]["public"] == new.public


@pytest.mark.parametrize("team", [False, True])
def test_who_chose_a_password_before_v58(tmp_path, monkeypatch, team):
    monkeypatch.setattr(registry, "PBKDF2_ITERATIONS", 1000)
    r = Registry(str(tmp_path / "old"))
    r.create_user("first_one", "First", "Admin", "own-password")
    r.create_user("second", "Second", "Reviewer", "from-first", by="first_one")
    r.create_user("firstxone", "Third", "Reviewer", "from-first", by="first_one")
    r.create_user("fourth", "Fourth", "Admin", "own-password")
    r.reset_password("fourth", "from-first", "first_one")
    with sqlite3.connect(r.path) as c:
        c.execute("ALTER TABLE users DROP COLUMN chosen")
        for t in ("user_keys", "engagement_keys", "recovery_keys"):
            c.execute(f"DROP TABLE {t}")
    r = Registry(r.home, team=team)
    assert [u for u in ("first_one", "second", "firstxone", "fourth")
            if sealing._is_own(r, u)] == ["first_one"]
    assert r.authenticate("second", "from-first") and r.verify_log()["ok"]
    assert not sealing.is_on(r) and sealing.sign_in(r, "second", "from-first") == (None, None)


def test_an_administrator_without_a_key_page_still_gets_in(reg, on):
    """The page that replaces a lost master key asks the registry directly."""
    assert registry.is_admin(reg.home, "lead", own("lead"))
    assert not registry.is_admin(reg.home, "lead", "from-lead")
    assert not registry.is_admin(reg.home, "rev", own("rev"))


# ----------------------------------------------------------------- switching on
def test_who_can_switch_it_on(reg, tmp_path):
    rec, _ = sealing.new_recovery(1, "lead")
    for who, pw, says in (("lead", "not-the-password", "不正确"), ("boss", "from-lead", "别人设置"),
                          ("rev", "from-lead", "别人设置")):
        with pytest.raises(ValueError, match=says):
            sealing.switch_on(reg, rec, 1, who, pw)
    sealing.choose_password(reg, "rev", own("rev"))
    with pytest.raises(ValueError, match="只有管理员"):
        sealing.switch_on(reg, rec, 1, "rev", own("rev"))
    assert not sealing.is_on(reg)
    r = Registry(str(tmp_path / "local"))
    r.create_user("solo", "Solo", "Admin", "own-password")
    with pytest.raises(ValueError, match="只有团队文件夹"):
        sealing.switch_on(r, rec, 1, "solo", "own-password")
    sealing.switch_on(reg, rec, 1, "lead", own("lead"))
    with pytest.raises(ValueError, match="已被其他人修改"):
        sealing.switch_on(reg, rec, 1, "lead", own("lead"))


def test_an_engagement_waits_until_everybody_has_a_key(reg, tmp_path):
    """Or else the others could not open it on the day it is switched on."""
    rec, _ = sealing.new_recovery(1, "lead")
    keys = {"lead": sealing.switch_on(reg, rec, 1, "lead", own("lead")), RECOVERY: rec}
    assert sealing.seal_all(reg, reg.home, keys["lead"], "lead") == {
        "done": [], "missing": {1: ["prep", "rev"]}, "busy": {}}
    edit(reg, keys, "prep", tmp_path / "c", "乙公司")            # prep works on as before
    assert groups(file(reg)) == sorted([GROUP, "乙公司"])
    keys["prep"] = sealing.choose_password(reg, "prep", own("prep"))
    edit(reg, keys, "prep", tmp_path / "c", "丙公司")
    assert groups(file(reg)) == sorted([GROUP, "乙公司", "丙公司"])
    keys["rev"] = sealing.choose_password(reg, "rev", own("rev"))
    assert edit(reg, keys, "prep", tmp_path / "c")["saved"] is False
    assert reads(reg, keys) == set(keys)                        # with the next save, as it is ready


def test_an_engagement_can_be_encrypted_without_waiting(reg, tmp_path):
    rec, _ = sealing.new_recovery(1, "lead")
    keys = {"lead": sealing.switch_on(reg, rec, 1, "lead", own("lead")), RECOVERY: rec}
    k = reg.create_engagement("乙项目", "rev")
    assert sealing.seal_all(reg, reg.home, keys["lead"], "lead", only=k)["missing"] == {k: ["rev"]}
    other = tf.open_engagement(reg.home, str(tmp_path / "c"), 1, file(reg), "prep")
    assert list(sealing.seal_all(reg, reg.home, keys["lead"], "lead", only=1)["busy"]) == [1]
    tf.save(reg.home, str(tmp_path / "c"), 1, file(reg), "prep", release=True)
    assert other["mode"] == "edit"
    assert sealing.seal_all(reg, reg.home, keys["lead"], "lead", only=1)["done"] == [1]
    assert not tf.list_locks(reg.home) and reads(reg, keys) == set(keys)
    keys["prep"] = sealing.choose_password(reg, "prep", own("prep"))
    assert "prep" not in reads(reg, keys)                       # and lead hands it out
    Box(reg, 1, keys["lead"], "lead").give(file(reg), ["prep"])
    assert "prep" in reads(reg, keys)


def test_a_new_engagement_is_encrypted_with_its_first_save(reg, on, tmp_path):
    k = reg.create_engagement("乙项目", "boss")
    box = Box(reg, k, on["boss"], "boss")
    assert box.due(file(reg, k))
    tf.open_engagement(reg.home, str(tmp_path / "c"), k, file(reg, k), "boss", box=box)
    tf.save(reg.home, str(tmp_path / "c"), k, file(reg, k), "boss", box=box)
    assert set(sealing.read_header(file(reg, k))["to"]) == {"boss", RECOVERY}


# ----------------------------------------------------------------- the recovery key
def test_a_recovery_key_in_two_parts(reg, on):
    key, files = sealing.new_recovery(2, "lead")
    one, two = (blob for _, blob in files)
    assert sealing.read_recovery([two, one]).public == key.public
    assert sealing.read_recovery([one.replace(b"\n", b"\r\n"), b"\xef\xbb\xbf" + two],
                                 key.public).public == key.public
    raw = sealing._b64(key.secret).encode()
    assert raw not in one and raw not in two
    _, (other, _) = sealing.new_recovery(2, "lead")
    for blobs, says in (([], "请选择"), ([one], "还缺第 2 份"), ([two, two], "还缺第 1 份"),
                        ([one, other[1]], "不同的恢复密钥"), ([b"hello"], "不是恢复密钥文件"),
                        ([one[:120], two], "不是恢复密钥文件"),
                        ([one, two.replace(b"part: 2/2", b"part: 1/2")], "还缺第 2 份")):
        with pytest.raises(ValueError, match=says):
            sealing.read_recovery(blobs)
    with pytest.raises(ValueError, match="不是需要的恢复密钥"):
        sealing.read_recovery([one, two], on[RECOVERY].public)
    i = two.index(b"key: ") + 5
    bad = two[:i] + (b"B" if two[i:i + 1] == b"A" else b"A") + two[i + 1:]
    with pytest.raises(ValueError, match="被改动过"):
        sealing.read_recovery([one, bad])
    solo, (only,) = sealing.new_recovery(1, "lead")
    assert sealing.read_recovery([only[1]]).public == solo.public and only[0].endswith("1of1.txt")


def test_everybody_has_forgotten_their_password(reg, on, tmp_path):
    for u in ("lead", "rev", "prep"):
        reg.reset_password(u, "from-boss-now", "boss")
    keys = {u: sealing.choose_password(reg, u, own(u) + "2") for u in ("lead", "rev", "prep")}
    assert reads(reg, keys) == set()
    box = Box(reg, 1, on[RECOVERY], "boss")
    box.give(file(reg), ["lead"], "全体成员忘记密码")
    assert reads(reg, keys) == {"lead"}
    Box(reg, 1, keys["lead"], "lead").give(file(reg), ["rev", "prep"])
    assert reads(reg, keys) == {"lead", "rev", "prep"}
    assert log(reg, "recovery key used") == [
        ("boss", "recovery key used", None, "全体成员忘记密码")]


def test_a_new_recovery_key_is_confirmed_by_a_member(reg, on, tmp_path):
    """Else an administrator could make one for themself and open every engagement."""
    new, _ = sealing.new_recovery(1, "boss")
    with pytest.raises(ValueError, match="只有管理员"):
        sealing.replace_recovery(reg, new, 1, "rev")
    sealing.replace_recovery(reg, new, 1, "boss")
    edit(reg, on, "lead", tmp_path / "c", "乙公司")
    keys = {**on, "new": new}
    assert "new" not in reads(reg, keys) and RECOVERY in reads(reg, keys)
    box = Box(reg, 1, on["rev"], "rev")
    assert box.state(file(reg))["waits"] == [RECOVERY]
    box.give(file(reg), [RECOVERY])
    assert box.due(file(reg))
    edit(reg, on, "lead", tmp_path / "c")
    assert "new" in reads(reg, {"new": sealing.Key(RECOVERY, new.secret)})
    assert RECOVERY not in reads(reg, on) and box.state(file(reg))["waits"] == []


def test_a_recovery_key_in_the_folder_it_protects(reg, on):
    _, files = sealing.new_recovery(1, "lead")
    assert sealing.misplaced(reg.home) == []
    with open(os.path.join(reg.eng_dir, "notes.txt"), "wb") as f:
        f.write(files[0][1])
    assert sealing.misplaced(reg.home) == [os.path.join("engagements", "notes.txt")]


# ----------------------------------------------------------------- the team folder
def test_the_read_only_copy_of_somebody_else(reg, on, tmp_path):
    """On a computer that two people use, boss finds the copy that lead has opened."""
    cache = str(tmp_path / "c")
    snap = tf.snapshot(cache, 1, file(reg), Box(reg, 1, on["lead"], "lead"))
    assert groups(snap) == [GROUP] and oct(os.stat(cache).st_mode)[-3:] == "700"
    for key in (on["boss"], None):
        with pytest.raises(NoKey):
            tf.snapshot(cache, 1, file(reg), Box(reg, 1, key, "boss"))
        with pytest.raises(NoKey):
            tf.open_engagement(reg.home, cache, 1, file(reg), "boss", box=Box(reg, 1, key, "boss"))
    assert tf.list_locks(reg.home) == []
    tf.forget(cache, ())
    assert os.listdir(cache) == []


def test_a_read_only_copy_is_as_fresh_as_the_team_file(reg, on, tmp_path):
    cache, box = str(tmp_path / "c"), Box(reg, 1, on["rev"], "rev")
    snap = tf.snapshot(cache, 1, file(reg), box)
    at = os.stat(snap).st_ino
    assert os.stat(tf.snapshot(cache, 1, file(reg), box)).st_ino == at     # nothing to do
    with sqlite3.connect(snap) as c:
        c.execute("DELETE FROM engagements")                     # a change that is not saved
    assert groups(tf.snapshot(cache, 1, file(reg), box)) == [GROUP]
    edit(reg, on, "lead", tmp_path / "d", "乙公司")
    assert groups(tf.snapshot(cache, 1, file(reg), box)) == sorted([GROUP, "乙公司"])


def test_unsaved_work_stays_unsaved_when_the_key_changes(reg, on, tmp_path):
    cache, box = str(tmp_path / "c"), Box(reg, 1, on["lead"], "lead")
    r = tf.open_engagement(reg.home, cache, 1, file(reg), "lead", box=box)
    assert r["lock"]["work_hash"] == tf.file_hash(r["path"]) != r["lock"]["base_hash"]
    assert not tf.has_unsaved_changes(cache, 1, r["lock"])
    with sqlite3.connect(r["path"]) as c:
        c.execute("INSERT INTO engagements (group_name) VALUES ('草稿')")
    access.remove(reg, 1, "prep", "转到其他项目", "lead")
    assert tf.reseal(reg.home, 1, file(reg), "lead", box)
    assert reads(reg, on) == {"lead", "rev", RECOVERY}
    other = tf.snapshot(str(tmp_path / "d"), 1, file(reg), Box(reg, 1, on["rev"], "rev"))
    lock = tf.read_lock(reg.home, 1)
    assert groups(other) == [GROUP] and tf.has_unsaved_changes(cache, 1, lock)
    assert not tf.reseal(reg.home, 1, file(reg), "rev", Box(reg, 1, on["rev"], "rev"))  # not theirs
    assert tf.save(reg.home, cache, 1, file(reg), "lead", box=box)["saved"]
    assert not tf.has_unsaved_changes(cache, 1, tf.read_lock(reg.home, 1))


def test_a_check_out_from_before_is_encrypted_in_place(reg, tmp_path):
    """Checked out with V5.7: the lock has one hash, for the file and the copy."""
    cache = str(tmp_path / "c")
    r = tf.open_engagement(reg.home, cache, 1, file(reg), "lead")
    assert "work_hash" not in r["lock"]
    with sqlite3.connect(r["path"]) as c:
        c.execute("INSERT INTO engagements (group_name) VALUES ('草稿')")
    rec, _ = sealing.new_recovery(1, "lead")
    key = sealing.switch_on(reg, rec, 1, "lead", own("lead"))
    assert sealing.seal_all(reg, reg.home, key, "lead", only=1)["done"] == [1]
    lock = tf.read_lock(reg.home, 1)
    assert tf.has_unsaved_changes(cache, 1, lock)
    assert tf.save(reg.home, cache, 1, file(reg), "lead", box=Box(reg, 1, key, "lead"))["saved"]


def test_a_conflict_copy_is_encrypted_too(reg, on, tmp_path):
    cache, box = str(tmp_path / "c"), Box(reg, 1, on["prep"], "prep")
    work = tf.open_engagement(reg.home, cache, 1, file(reg), "prep", box=box)["path"]
    with sqlite3.connect(work) as c:
        c.execute("INSERT INTO engagements (group_name) VALUES ('我的')")
    os.remove(tf.lock_path(reg.home, 1))
    edit(reg, on, "lead", tmp_path / "d", "别人的")
    with pytest.raises(tf.ConflictError) as e:
        tf.save(reg.home, cache, 1, file(reg), "prep", box=box)
    copy = e.value.copy
    assert os.path.dirname(copy) == reg.eng_dir and sealing.read_header(copy)
    data, _, _ = Box(reg, 1, on["rev"], "rev").open(open(copy, "rb").read())
    assert "我的".encode() in data
    # prep's key opens the team file no more: the work stays on their computer
    access.remove(reg, 1, "prep", "转到其他项目", "lead")
    edit(reg, on, "lead", tmp_path / "d", "更新")
    with pytest.raises(tf.ConflictError) as e:
        tf.save(reg.home, cache, 1, file(reg), "prep", box=box)
    assert os.path.dirname(e.value.copy) == cache and "我的" in groups(e.value.copy)
    assert len(tf.conflict_copies(reg.home)) == 1


def test_a_save_without_the_key_changes_nothing(reg, on, tmp_path):
    """The password was reset while prep had it checked out: the work waits for the hand-out."""
    cache = str(tmp_path / "c")
    work = tf.open_engagement(reg.home, cache, 1, file(reg), "prep",
                              box=Box(reg, 1, on["prep"], "prep"))["path"]
    with sqlite3.connect(work) as c:
        c.execute("INSERT INTO engagements (group_name) VALUES ('草稿')")
    reg.reset_password("prep", "from-lead-again", "lead")
    new = Box(reg, 1, sealing.choose_password(reg, "prep", own("prep") + "2"), "prep")
    before = open(file(reg), "rb").read()
    with pytest.raises(NoKey):
        tf.save(reg.home, cache, 1, file(reg), "prep", box=new, release=True)
    assert open(file(reg), "rb").read() == before and tf.read_lock(reg.home, 1)["user"] == "prep"
    Box(reg, 1, on["lead"], "lead").give(file(reg), ["prep"])
    assert tf.open_engagement(reg.home, cache, 1, file(reg), "prep", box=new)["resumed"]
    assert tf.save(reg.home, cache, 1, file(reg), "prep", box=new, release=True)["saved"]


def test_an_older_version_can_do_no_harm(reg, on, tmp_path):
    """V5.7 copies the file as it is: SQLite cannot read it, and nothing goes back."""
    before = open(file(reg), "rb").read()
    work = tf.open_engagement(reg.home, str(tmp_path / "c"), 1, file(reg), "rev")["path"]
    with pytest.raises(sqlite3.DatabaseError):
        db.init_db(work)
    assert not tf.save(reg.home, str(tmp_path / "c"), 1, file(reg), "rev", release=True)["saved"]
    assert open(file(reg), "rb").read() == before


def test_a_published_workspace_starts_without_encryption(tmp_path, monkeypatch):
    monkeypatch.setattr(registry, "PBKDF2_ITERATIONS", 1000)
    r = Registry(str(tmp_path / "local"))
    r.create_user("solo", "Solo", "Admin", "own-password")
    r.create_engagement("甲", "solo")
    monkeypatch.setenv("AUDITSCOPE_CONFIG", str(tmp_path / "cfg"))
    old = Registry(str(tmp_path / "old"), team=True,             # what lay in that folder before
                   local=workspace.Workspace(str(tmp_path / "team")).cache)
    entry = {"name": RECOVERY, "public": sealing._new_pair(RECOVERY).public, "line": []}
    Box(old, 1, None, "")._remember({"eng_key": 1, "id": "x", "number": 7, "signer": entry},
                                    {RECOVERY: entry})
    assert Box(old, 1, None, "").was_sealed()
    workspace.publish(r.home, str(tmp_path / "team"), "solo")
    t = Registry(str(tmp_path / "team"), team=True, local=old.local)
    assert not sealing.is_on(t) and sealing._is_own(t, "solo")
    assert not Box(t, 1, None, "").was_sealed()


# ----------------------------------------------------------------- what the log makes of it
def test_the_use_of_the_recovery_key_is_prompted(reg, on, tmp_path):
    def prompts():
        st_ = reg.security_settings()
        res = security.run_rules(security.workspace_events(reg, st_), "live", st_, set(PEOPLE))
        return [f for f in res["flags"]]
    access.add(reg, 1, "boss", "Reviewer", "接手复核", "lead")
    Box(reg, 1, on["lead"], "lead").give(file(reg), ["boss"])
    access.remove(reg, 1, "prep", "转到其他项目", "lead")
    edit(reg, on, "rev", tmp_path / "c", "乙公司")
    assert prompts() == []                                     # everyday work
    access.add(reg, 1, "prep", "Preparer", "回到项目组", "lead")
    Box(reg, 1, on[RECOVERY], "boss").give(file(reg), ["prep"], "成员都忘记了密码")
    flag, = prompts()
    assert (flag["rule"], flag["user"]) == ("DS-08", "boss") and "恢复密钥" in flag["message"]
    assert "成员都忘记了密码" in flag["message"] and reg.verify_log()["ok"]
