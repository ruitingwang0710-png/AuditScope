"""V5.6.3: a key that does not fit is explained; nothing is half written or called altered.

The original files, the full account numbers, the access log and the agents' records depend on
the workspace's key. With another one in place module 1 stopped at an error without a text, the
log and the agents' records were reported as altered, and with a damaged key file nobody could
even sign in."""
import base64
import datetime as dt
import io
import os
import sqlite3

import openpyxl
import pytest

import agents
import db
import demo_cn as D
import intake
import llm
import planning
import protect
import security
from engines import tb_checks
from pages_security import _ranges
from registry import Registry
from test_v50_agents import LOOK, Scripted, finding
from test_v561_choices import ROOT, _open
from test_v562_once import count, press, sql, upload


def key(letter: bytes) -> str:
    return base64.urlsafe_b64encode(letter * 32).decode()


WHY = "该项目由另一把密钥保护"
FILE = protect.KEY_HEADER + "\n{}\n"


def errors(b) -> list[str]:
    return [x.value for x in b.at.error]


@pytest.fixture
def other(home, monkeypatch):
    """The demo engagement in a workspace that now has another key: the first one was lost, and an
    administrator has made a new one. Until then V6.1 stops before the sign-in: test_v61_keys."""
    monkeypatch.setenv(protect.KEY_ENV, key(b"o"))
    Registry(home).key_replaced("lead")
    return home


@pytest.fixture
def con(home):
    c = db.connect(Registry(home).engagement_path(1))
    yield c
    c.close()


# ----------------------------------------------------------------- the pages say why
@pytest.mark.parametrize("page, here", [("0", 0), ("1", 1), ("2", 0), ("3", 1), ("7", None),
                                        ("9", 0), ("15", 0), ("16", 0)])
def test_a_page_opens_and_says_why(other, page, here):
    """At the top what to do; and once more where the content of a file is missing."""
    told = [e for e in errors(_open(page)) if WHY in e]
    if here is None:                                     # nothing on this page needs the key
        assert not told
        return
    assert "放回之前" in told[0] and "AUDITSCOPE_MASTER_KEY" in told[0]
    assert len(told) == 1 + here


def test_the_notice_in_english(other):
    told = errors(_open("2", "en"))[0]
    assert "protected with another key" in told and "restart AuditScope" in told


@pytest.mark.parametrize("replaced", [False, True])
def test_the_variable_is_removed_only_if_the_file_has_the_right_key(home, monkeypatch, replaced):
    """Without that file a new key would be made, which does not fit either. Said before the
    sign-in (V6.1), and in the engagement if an administrator has made a new key since."""
    with open(protect.key_path(home), "w") as f:
        f.write(FILE.format(os.environ[protect.KEY_ENV]))
    monkeypatch.setenv(protect.KEY_ENV, key(b"o"))
    if replaced:
        Registry(home).key_replaced("lead")
    b = _open("2")
    told = errors(b)[0]
    assert bool(b.at.metric or b.at.dataframe) is replaced
    assert "请去掉这个变量" in told and protect.key_path(home) in told
    os.remove(protect.key_path(home))
    told = errors(_open("2"))[0]
    assert "请改回原来的密钥" in told and protect.key_path(home) not in told
    assert ("去掉" not in told.partition("如果原来的密钥已经丢失")[0]) and (
        "如果原来的密钥已经丢失" in told) is not replaced


def test_without_a_fault_nothing_is_said(home):
    for page in ("0", "1", "15"):
        assert not [e for e in errors(_open(page)) if "密钥" in e], page


def test_the_right_key_put_back_works_at_once(home, monkeypatch):
    """After a conflict OneDrive keeps both files and renames one: the notice names it."""
    here, there = protect.key_path(home), os.path.join(home, "auditscope-PC2.key")
    for path, text in ((here, key(b"o")), (there, os.environ[protect.KEY_ENV]),
                       (os.path.join(home, "slides.key"), "x")):       # not every .key is one
        with open(path, "w") as f:
            f.write(FILE.format(text))
    os.utime(there, (1, 1))
    monkeypatch.delenv(protect.KEY_ENV)
    b = _open("1")
    assert there in errors(b)[0] and here in errors(b)[0] and "改名保留" in errors(b)[0]
    os.replace(there, here)
    b.click()
    assert not [e for e in errors(b) if WHY in e]


# ----------------------------------------------------------------- refused, and nothing written
def test_no_file_is_received_with_another_key(other):
    """The list of files had an entry without its file."""
    def rows() -> list[int]:
        return [count(other, t) for t in ("source_files", "source_blobs", "bank_statements",
                                          "einvoices", "tb_datasets")]
    n = rows()
    b = _open("1")
    upload(b, "上传客户资料（可多选）", ("甲.csv", b"a,b\n1,2\n"), ("乙.csv", b"a,b\n3,4\n"))
    press(b, "接收", near="资料类型")
    assert len([e for e in errors(b) if e.startswith(WHY)]) == 2     # not one for each file
    b = _open("1")
    upload(b, "上传科目余额表…", ("丙.csv", b"a,b\n1,2\n"))
    press(b, "接收该文件")
    assert len([e for e in errors(b) if e.startswith(WHY)]) == 2
    b = _open("9")
    for text, name in (("银行流水…", "bank_boc"), ("数电票…", "einvoices")):
        path = ROOT / D.DEMO_DIR / D.FILES[name]
        upload(b, text, (path.name, path.read_bytes()))
        press(b, "确认导入…")
        assert [e for e in errors(b) if e.startswith(WHY)], name
    assert rows() == n


def test_a_refused_file_leaves_no_record(con, monkeypatch):
    n = con.execute("SELECT COUNT(*) FROM source_files").fetchone()[0]
    monkeypatch.setenv(protect.KEY_ENV, key(b"o"))
    with pytest.raises(protect.KeyMismatchError):
        intake.store_file(con, 1, b"a,b\n1,2\n", "甲.csv", "其他", "t")
    con.commit()                                          # what a later step on the page does
    assert con.execute("SELECT COUNT(*) FROM source_files").fetchone()[0] == n


def test_the_old_results_stay_when_the_checks_cannot_run(other):
    def results() -> list:
        return sql(other, "SELECT result_id FROM cross_check_results ORDER BY 1")
    n, b = results(), _open("2")
    press(b, "运行跨资料勾稽")
    assert n and [e for e in errors(b) if e.startswith(WHY)] and results() == n


def test_plaintext_is_not_protected_with_another_key(other, con):
    con.execute("UPDATE bank_txns SET counterparty_account='6222020200112233445' "
                "WHERE txn_id=(SELECT MIN(txn_id) FROM bank_txns)")
    con.commit()
    b = _open("15")
    press(b, "立即保护")
    assert [e for e in errors(b) if e.startswith(WHY)]
    assert "bank_txns.counterparty_account" in str(protect.plaintext_counts(con))


# ----------------------------------------------------------------- the right key, a bad file
def test_a_damaged_file_is_called_damaged(home, con):
    """The key fits and one file has changed on the disk: that is another fault."""
    fid, blob = con.execute("SELECT b.file_id, b.content FROM source_blobs b JOIN source_files f "
                            "USING (file_id) WHERE doc_type='财务报表' LIMIT 1").fetchone()
    con.execute("UPDATE source_blobs SET content=? WHERE file_id=?",
                (blob[:-1] + bytes([blob[-1] ^ 1]), fid))
    con.commit()
    with pytest.raises(ValueError, match="原始文件已损坏或被改动") as e:
        intake.file_content(con, fid)
    assert not isinstance(e.value, protect.KeyMismatchError)
    planning.run_cross_checks(con, 1, "t")                # the other files are still checked
    got = [r[0] or "" for r in con.execute(
        "SELECT cause FROM cross_check_results WHERE check_id='X-01'")]
    assert sum("原始文件已损坏或被改动" in x for x in got) == 1 and len(got) > 1


def test_a_statement_as_pdf_does_not_stop_the_checks(home, con):
    """One PDF among the statements, and the button ended in an error."""
    intake.store_file(con, 1, b"%PDF-1.7", "审定报表.pdf", "财务报表", "t")
    b = _open("2")
    assert "已运行跨资料勾稽" in press(b, "运行跨资料勾稽")
    got = con.execute("SELECT status, cause FROM cross_check_results WHERE source_ref="
                      "'审定报表.pdf'").fetchall()
    assert [tuple(r) for r in got] == [
        (tb_checks.INSUFFICIENT, "审定报表.pdf：不是 Excel 或 CSV 文件，不能自动勾稽")]


# ----------------------------------------------------------------- neither intact nor altered
def edit(reg: Registry, text: str, *args) -> None:
    c = sqlite3.connect(reg.path)
    c.execute(text, args)
    c.commit()
    c.close()


def test_the_log_of_another_key_is_not_called_altered(con, tmp_path, monkeypatch):
    reg = Registry(str(tmp_path / "reg"))
    for i in range(3):
        reg.log("u", "view", f"page {i}")
    monkeypatch.setenv(protect.KEY_ENV, key(b"o"))
    reg.log("u", "view", "page 3")
    reg.log("u", "view", "page 4")
    v = reg.verify_log()
    assert (v["checked"], v["unchecked"], v["problems"], v["ok"]) == (2, [1, 2, 3], [], False)
    assert [(i["priority"], i["item"]) for i in security.open_items(con, reg)
            if "日志" in i["item"]] == [("Medium", "操作日志有 3 条由另一把密钥签名，无法校验")]
    day, st = dt.date(2026, 12, 1), reg.security_settings()
    book = openpyxl.load_workbook(io.BytesIO(security.ops_report(
        reg, security.run_rules([], "live", st), [], "live", st, day, day)))
    assert ("操作日志校验", "3 条由另一把密钥签名，无法校验") in [
        r[:2] for r in book.worksheets[0].iter_rows(values_only=True)]
    # What the key in use can tell is still told: an edit, and a row that is gone
    edit(reg, "UPDATE access_log SET detail='page 9' WHERE log_id=5")
    edit(reg, "DELETE FROM access_log WHERE log_id=2")
    v = reg.verify_log()
    assert [p["log_id"] for p in v["problems"]] == [3, 5] and v["unchecked"] == [1, 3]
    # An edit that hides behind the name of another key is not called intact: it stands out
    edit(reg, "UPDATE access_log SET key_id='0' WHERE log_id=5")
    v = reg.verify_log()
    assert not v["ok"] and v["unchecked"] == [1, 3, 5] and _ranges(v["unchecked"]) == "1, 3, 5"


def test_rows_from_before_v563_do_not_name_their_key(tmp_path, monkeypatch):
    reg = Registry(str(tmp_path))
    for i in range(3):
        reg.log("u", "view", f"page {i}")
    edit(reg, "UPDATE access_log SET key_id=NULL")
    assert reg.verify_log()["ok"]
    edit(reg, "UPDATE access_log SET detail='page 9' WHERE log_id=2")
    assert reg.verify_log()["problems"] == [
        {"log_id": 2, "problem": "记录内容被改动，或由另一把密钥签名"}]
    monkeypatch.setenv(protect.KEY_ENV, key(b"o"))        # now none of them fits
    v = reg.verify_log()
    assert v["unchecked"] == [1, 2, 3] and not v["problems"] and not v["ok"]


def test_module_15_says_unchecked_not_altered(home, monkeypatch):
    n = Registry(home).verify_log()["rows"]
    monkeypatch.setenv(protect.KEY_ENV, key(b"o"))
    Registry(home).key_replaced("lead")
    b = _open("15")
    press(b, "校验日志完整性")
    assert f"{n} 条由另一把密钥签名（编号 1–{n}）" in str([x.value for x in b.at.warning])
    log = next(m.value for m in b.at.metric if m.label == "操作日志")
    assert log == "⚠️ 无法校验"                            # longer, the page cuts it off


def test_the_agents_record_is_not_called_altered(home, monkeypatch):
    path = Registry(home).engagement_path(1)
    agents.start(path, 1, "lead", Scripted(LOOK, {"journal": [finding()]}), only=("journal",),
                 wait=True)
    assert "记录链完整" in str([x.value for x in _open("16").at.success])
    monkeypatch.setenv(protect.KEY_ENV, key(b"o"))
    Registry(home).key_replaced("lead")
    b = _open("16")
    assert "现在无法校验记录链" in str([x.value for x in b.at.warning])
    assert not [e for e in errors(b) if "被改动" in e]


def test_no_run_is_signed_with_another_key(other, monkeypatch):
    """Back with the right key, its record would have failed the check for good."""
    began = []
    monkeypatch.setattr(llm.LocalModel, "models", lambda self: [
        {"name": "m", "size": 1e9, "cloud": False}])
    monkeypatch.setattr(agents, "start", lambda *a, **kw: began.append(a))
    b = _open("16")
    press(b, "开始运行")
    assert [e for e in errors(b) if e.startswith(WHY)] and not began
    monkeypatch.setenv(protect.KEY_ENV, "YXVkaXRzY29wZS10ZXN0cy1vbmx5LWtleS0zMmJ5dGU=")
    press(_open("16"), "开始运行")
    assert len(began) == 1


# ----------------------------------------------------------------- a key that is none
@pytest.mark.parametrize("text", ["", "not a key", FILE.format("%%%"), FILE.format("eHh4"),
                                  FILE.format("密钥")])
def test_a_damaged_key_file_is_explained_before_the_sign_in(home, monkeypatch, text):
    monkeypatch.delenv(protect.KEY_ENV)
    path = protect.key_path(home)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    for page in (None, "1"):
        b = _open(page)
        assert [path in e for e in errors(b)] == [True, True]        # Chinese and English
        assert "密钥文件读不出来" in errors(b)[0] and "cannot be read" in errors(b)[1]
        assert not b.at.text_input and not b.at.button
    with open(path, encoding="utf-8") as f:
        assert f.read() == text                           # not replaced by a new key


def test_a_mistyped_variable_is_explained_and_not_shown(home, monkeypatch):
    for text in ("my secret words", key(b"x")[:20], "暗号"):
        monkeypatch.setenv(protect.KEY_ENV, text)
        told = errors(_open(None))
        assert len(told) == 2 and all("AUDITSCOPE_MASTER_KEY" in e for e in told)
        assert text not in "".join(told)


def test_a_key_file_nobody_may_read(home, monkeypatch):
    monkeypatch.delenv(protect.KEY_ENV)
    path = protect.key_path(home)
    with open(path, "w") as f:
        f.write(FILE.format(key(b"o")))

    def refuse(p):
        raise PermissionError(13, "Permission denied", p)
    monkeypatch.setattr(protect, "_read_key_file", refuse)
    assert "没有读取权限" in errors(_open(None))[0]


def test_the_first_thing_signed_ties_the_engagement_to_its_key(tmp_path, monkeypatch):
    path = str(tmp_path / "e.db")
    db.init_db(path)
    c = db.connect(path)
    protect.check_key(c)                                  # looking ties nothing
    assert protect.other_key(c) is None
    monkeypatch.setenv(protect.KEY_ENV, key(b"o"))
    protect.check_key(c, bind=True)
    monkeypatch.setenv(protect.KEY_ENV, key(b"p"))
    with pytest.raises(protect.KeyMismatchError):
        protect.check_key(c)
    assert protect.other_key(c)
    c.close()


def test_the_message_shows_no_key(other, con):
    with pytest.raises(ValueError) as e:
        intake.file_content(con, 1)
    told = str(e.value)
    assert key(b"o") not in told and os.environ[protect.KEY_ENV] not in told
    assert protect.other_key(con)[:8] in told                          # which one is needed
