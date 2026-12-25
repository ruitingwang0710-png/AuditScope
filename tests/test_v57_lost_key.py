"""V5.7: a key file that is gone is not replaced by a new one without being asked.

Until now the next click made a new key. That was the usual way to a key that does not fit: the file
had been deleted, or OneDrive had not brought it yet."""
import os
import sqlite3

import pytest

import protect
from registry import Registry
from test_v561_choices import _open
from test_v562_once import press
from test_v563_key import FILE, errors


@pytest.fixture
def folder(home, monkeypatch):
    """The demo workspace with its key in a file."""
    path = protect.key_path(home)
    with open(path, "w") as f:
        f.write(FILE.format(os.environ[protect.KEY_ENV]))
    monkeypatch.delenv(protect.KEY_ENV)
    monkeypatch.setattr(protect, "_home", home)
    Registry(home).create_user("prep", "Prep", "Preparer", "only-for-this-test", by="lead")
    return home


def fill(b, who, pw="only-for-this-test"):
    b.at.text_input[0].set_value(who)
    b.at.text_input[1].set_value(pw)
    press(b, "新建密钥 / Make a new key")


def test_the_first_key_is_made_by_itself(tmp_path, monkeypatch):
    monkeypatch.delenv(protect.KEY_ENV)
    monkeypatch.setattr(protect, "_home", str(tmp_path))
    assert protect.lost_key(str(tmp_path)) is None
    Registry(str(tmp_path)).create_user("lead", "Lead", "Admin", "only-for-this-test")
    assert os.path.exists(protect.key_path(str(tmp_path)))


def test_a_lost_key_is_not_replaced(folder):
    path, own = protect.key_path(folder), protect.keys().fingerprint
    os.remove(path)
    assert protect.lost_key(folder) == own
    with pytest.raises(protect.KeyMissingError):
        protect.keys()
    with pytest.raises(ValueError):                  # nor by anything that signs or encrypts
        Registry(folder).log("lead", "view")
    assert not os.path.exists(path)


def test_the_page_says_so_before_the_sign_in(folder):
    path = protect.key_path(folder)
    os.rename(path, path + ".away")
    os.rename(path + ".away", str(folder) + "/../kept")          # not in the folder any more
    b = _open("0")
    zh, en = errors(b)
    assert "找不到密钥文件" in zh and "同步" in zh and "The key file is missing" in en
    assert protect._used_before(folder)[:8] in zh and len(b.at.sidebar.selectbox) == 0
    assert not os.path.exists(path)
    os.rename(str(folder) + "/../kept", path)
    b.click()
    assert not errors(b) and "项目概览" in b.at.title[0].value


def test_it_names_the_file_under_another_name(folder):
    path = protect.key_path(folder)
    os.rename(path, folder + "/auditscope-PC2.key")
    zh, en = errors(_open("0"))
    assert "`auditscope-PC2.key`" in zh and "改名为" in zh and "`auditscope-PC2.key`" in en
    assert "备份" not in zh                         # one thing to do, not four


def test_only_an_administrator_makes_a_new_one(folder):
    path, own = protect.key_path(folder), protect.keys().fingerprint
    os.remove(path)
    b = _open("0")
    for who, pw in (("lead", "wrong-password"), ("prep", "only-for-this-test"), ("", "")):
        fill(b, who, pw)
        assert "不是管理员" in errors(b)[-1] and not os.path.exists(path)
    fill(b, "lead")
    assert os.path.exists(path) and protect.keys().fingerprint != own
    row = Registry(folder).access_log(limit=None)
    made = [r for r in row if r["event"] == "key created"]
    assert len(made) == 1 and made[0]["username"] == "lead"
    v = Registry(folder).verify_log()                # the rows of the lost key: neither intact
    assert not v["problems"] and v["unchecked"]      # nor altered
    assert any("由另一把密钥保护" in e for e in errors(b))          # and the engagement says why


def test_a_key_that_goes_while_the_app_is_open(folder):
    b = _open("0")
    assert not errors(b)
    path = protect.key_path(folder)
    os.remove(path)
    b.click()
    assert "找不到密钥文件" in errors(b)[0] and not os.path.exists(path)


def test_a_log_from_before_v563_does_not_name_the_key(folder):
    with sqlite3.connect(Registry(folder).path) as c:
        c.execute("ALTER TABLE access_log DROP COLUMN key_id")
    os.remove(protect.key_path(folder))
    assert protect.lost_key(folder) == ""
    zh = errors(_open("0"))[0]
    assert "找不到密钥文件" in zh and "指纹" not in zh


def test_a_workspace_from_before_v45_had_no_key(folder):
    with sqlite3.connect(Registry(folder).path) as c:
        c.execute("UPDATE access_log SET hash=NULL, prev_hash=NULL, key_id=NULL")
    os.remove(protect.key_path(folder))
    assert protect.lost_key(folder) is None and protect.keys().fingerprint


def test_the_variable_needs_no_file(folder, monkeypatch):
    with open(protect.key_path(folder)) as f:
        monkeypatch.setenv(protect.KEY_ENV, f.read().split()[1])
    os.remove(protect.key_path(folder))
    assert protect.lost_key(folder) is None and not errors(_open("0"))
