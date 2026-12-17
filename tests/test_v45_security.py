"""
V4.5 data security: tokens and the vault, encrypted original files, the
migration of a database written before V4.5, the signed access log, the
sensitive-data inventory, the behaviour prompts DS-01..DS-07 on the demo log
(every planted case found, nothing else), log import and controlled export.
"""
import datetime as dt
import os
import sqlite3
import stat

import pandas as pd
import pytest

import bank
import db
import demo_cn as D
import demo_security as DS
import protect
import registry
import security
import workspace
from engines import behaviour as B
from engines import sensitive_scan as S
from engines import tokens as T

BOC_NO = D.SALES_BANKS["100201"]["account"]
CCB_NO = D.SALES_BANKS["100202"]["account"]


def _id_number(body17: str) -> str:
    w = [7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2]
    return body17 + "10X98765432"[sum(int(a) * b for a, b in zip(body17, w)) % 11]


def _luhn_card(body: str) -> str:
    for d in "0123456789":
        if S.luhn(body + d):
            return body + d
    raise AssertionError


PERSON_ID = _id_number("11010519900307123")     # fictional; valid check digit and date


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("v45")
    files = D.build_files(str(tmp / "files"))
    path = str(tmp / "demo.db")
    db.init_db(path)
    c = db.connect(path)
    res = D.import_demo(c, "tester", files, with_p2=False)
    yield {"c": c, "eid": res["engagement_id"], "path": path, "tmp": tmp}
    c.close()


def _copy(src: str, dst: str) -> sqlite3.Connection:
    a, b = sqlite3.connect(src), sqlite3.connect(dst)
    a.backup(b)
    a.close()
    b.close()
    return db.connect(dst)


# ------------------------------------------------------------------ tokens
def test_tokens_are_stable_keyed_and_keep_the_last_four():
    t1 = protect.token(BOC_NO, "account")
    assert T.is_token(t1) and t1 == protect.token(BOC_NO, "account")
    assert t1.endswith(BOC_NO[-4:]) and BOC_NO not in t1
    other = BOC_NO[:-5] + "9" + BOC_NO[-4:]                   # same last four digits
    assert protect.token(other, "account") != t1
    assert protect.token(f"{BOC_NO[:4]} {BOC_NO[4:]}", "account") == t1   # spaces ignored
    assert protect.token(t1, "account") == t1 and protect.token(None, "account") is None
    assert T.kind(protect.token(PERSON_ID, "cert")) == "person_id"
    assert T.kind(protect.token("91310115MA1K8N5R2C", "cert")) == "certificate"
    assert T.masked(t1) == "****" + BOC_NO[-4:] and T.last4(t1) == BOC_NO[-4:]
    assert bank.mask_account(t1).endswith(BOC_NO[-4:])
    from engines import bank_checks as K
    assert K.is_individual(None, protect.token(PERSON_ID, "cert"))


def test_a_key_file_is_created_owner_only(tmp_path, monkeypatch):
    monkeypatch.delenv(protect.KEY_ENV, raising=False)
    info = protect.key_info(str(tmp_path))
    assert not info["exists"]
    k = protect.keys(str(tmp_path))
    path = protect.key_path(str(tmp_path))
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert open(path).read().startswith(protect.KEY_HEADER)
    info = protect.key_info(str(tmp_path))
    assert info["fingerprint"] == k.fingerprint and info["owner_only"]
    assert protect.keys(str(tmp_path)).fingerprint == k.fingerprint      # read back, not remade


def test_blobs_are_sealed_and_a_database_refuses_another_key(tmp_path):
    path = str(tmp_path / "k.db")
    db.init_db(path)
    c = db.connect(path)
    sealed = protect.seal_blob(c, b"hello")
    assert protect.is_sealed(sealed) and b"hello" not in sealed
    assert protect.open_blob(sealed) == b"hello"
    assert protect.open_blob(b"legacy bytes") == b"legacy bytes"
    other = protect.Keys(b"x" * 32, "test", None)
    with pytest.raises(protect.KeyMismatchError):
        protect.protect_value(c, BOC_NO, "account", other)
    c.close()


def test_reveal_needs_a_reason_and_is_recorded_first(demo):
    c = demo["c"]
    tok = protect.token(BOC_NO, "account")
    seen = []
    with pytest.raises(ValueError, match="理由"):
        protect.reveal(c, tok, by="r", reason=" ", audit=lambda *a: seen.append(a))
    assert not seen

    def refuse(*a):
        raise RuntimeError("log unavailable")
    with pytest.raises(RuntimeError):
        protect.reveal(c, tok, by="r", reason="编制银行询证函", audit=refuse)
    full = protect.reveal(c, tok, by="r", reason="编制银行询证函", audit=lambda *a: seen.append(a))
    assert full == BOC_NO and seen == [("r", tok, "编制银行询证函")]


# ------------------------------------------------------------------ storage
def test_the_demo_stores_no_full_number_and_no_plaintext_file(demo):
    c, path = demo["c"], demo["path"]
    assert protect.plaintext_counts(c) == {}
    raw = open(path, "rb").read()
    for n in (BOC_NO, CCB_NO, D.BANK_PERSON[2]):
        assert n.encode() not in raw
    assert c.execute("SELECT COUNT(*) FROM vault").fetchone()[0] == 17
    fid = c.execute("SELECT file_id FROM bank_statements WHERE file_format='xml'").fetchone()[0]
    import intake
    assert CCB_NO.encode() in intake.file_content(c, fid)          # decrypted on the way out


def _unprotect(c) -> None:
    """Rebuild what V4.4 wrote: full numbers in the tables, files in plaintext."""
    k = protect.keys()
    plain = {}
    for tok, blob in c.execute("SELECT token, ciphertext FROM vault").fetchall():
        plain[tok] = k.aead.decrypt(blob[:12], blob[12:], tok.encode()).decode()
    for table, cols in protect.PROTECTED.items():
        for col in cols:
            for tok, num in plain.items():
                c.execute(f"UPDATE {table} SET {col}=? WHERE {col}=?", (num, tok))
    for table, col in protect.KEY_COLUMNS:
        for (key,) in c.execute(f"SELECT {col} FROM {table}").fetchall():
            new = "|".join(plain.get(p, p) for p in key.split("|"))
            c.execute(f"UPDATE {table} SET {col}=? WHERE {col}=?", (new, key))
    for fid, blob in c.execute("SELECT file_id, content FROM source_blobs").fetchall():
        c.execute("UPDATE source_blobs SET content=? WHERE file_id=?",
                  (protect.open_blob(blob), fid))
    c.execute("DELETE FROM vault")
    c.execute("DELETE FROM protect_meta")
    c.commit()


def test_a_v44_database_is_protected_when_opened(tmp_path, demo):
    c = _copy(demo["path"], str(tmp_path / "v44.db"))
    eid = demo["eid"]
    key = bank.flags(c, eid).query("rule == 'BF-02'").iloc[0]["flag_key"]
    bank.save_review(c, eid, key, "需追加审计程序", "询问资金往来性质", "tester")
    flags_before = len(bank.flags(c, eid))
    _unprotect(c)
    assert BOC_NO in c.execute("SELECT GROUP_CONCAT(account_number) FROM bank_txns").fetchone()[0]
    assert any(BOC_NO in k or CCB_NO in k for (k,) in
               c.execute("SELECT flag_key FROM je_flag_reviews").fetchall())
    inv = security.inventory(c)
    bad = set(inv[inv["status"] == "Failed"]["table"] + "." + inv[inv["status"] == "Failed"]["column"])
    assert {"bank_txns.account_number", "bank_txns.counterparty_account",
            "source_blobs.content"} <= bad
    n_files = c.execute("SELECT COUNT(*) FROM source_blobs").fetchone()[0]
    c.close()
    path = str(tmp_path / "v44.db")
    assert CCB_NO.encode() in open(path, "rb").read()

    out = db.init_db(path, "tester")
    assert out["files"] == n_files and out["values"] >= 17     # a number counts once per table
    raw = open(path, "rb").read()
    for n in (BOC_NO, CCB_NO, D.BANK_PERSON[2]):
        assert n.encode() not in raw, n                 # VACUUM: no copy left in free pages
    c = db.connect(path)
    assert protect.plaintext_counts(c) == {}
    fl = bank.flags(c, eid)
    assert len(fl) == flags_before
    assert fl[fl["flag_key"] == key].iloc[0]["review_status"] == "需追加审计程序"
    log = c.execute("SELECT note FROM review_logs WHERE object_type='data_protection'").fetchone()
    assert log and f"{n_files} 个原始文件加密" in log[0]
    assert db.init_db(path) is None                            # once only
    c.close()


# ------------------------------------------------------------------ access log
def test_the_access_log_is_chained_and_edits_are_found(tmp_path):
    reg = registry.Registry(str(tmp_path))
    for i in range(5):
        reg.log("u", "view", f"page {i}", eng_key=1, obj=str(i))
    assert reg.verify_log()["ok"] and reg.verify_log()["checked"] == 5
    path = reg.path
    with sqlite3.connect(path) as c:
        c.execute("UPDATE access_log SET detail='page 9' WHERE log_id=2")
    v = reg.verify_log()
    assert not v["ok"] and v["problems"] == [{"log_id": 2, "problem": "记录内容被改动"}]
    with sqlite3.connect(path) as c:
        c.execute("UPDATE access_log SET detail='page 1' WHERE log_id=2")
        c.execute("DELETE FROM access_log WHERE log_id=3")
    v = reg.verify_log()
    assert [p["log_id"] for p in v["problems"]] == [4]
    with sqlite3.connect(path) as c:
        c.execute("INSERT INTO access_log (username, event, detail) VALUES ('x','export','')")
    assert any(p["problem"] == "插入了未签名的记录" for p in reg.verify_log()["problems"])


def test_rows_from_before_v45_are_counted_not_failed(tmp_path):
    p = tmp_path / "auditscope_registry.db"
    with sqlite3.connect(p) as c:
        c.executescript("""CREATE TABLE access_log (log_id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT, event TEXT, detail TEXT, at TEXT DEFAULT (datetime('now')));
            INSERT INTO access_log (username, event) VALUES ('a', 'sign-in'), ('a', 'sign-out');""")
    reg = registry.Registry(str(tmp_path))
    reg.log("a", "sign-in")
    v = reg.verify_log()
    assert v["ok"] and v["legacy"] == 2 and v["checked"] == 1


def test_a_prompt_is_reviewed_by_someone_else_with_a_reason(tmp_path):
    reg = registry.Registry(str(tmp_path))
    with pytest.raises(ValueError, match="职责分离"):
        reg.review_security_flag("live|DS-02|u|x", "u", "DS-02", "Cleared", "加班", "u")
    with pytest.raises(ValueError, match="理由"):
        reg.review_security_flag("live|DS-02|u|x", "u", "DS-02", "Cleared", "", "r")
    reg.review_security_flag("live|DS-02|u|x", "u", "DS-02", "Cleared", "已核实为加班导出", "r")
    assert reg.security_reviews()["live|DS-02|u|x"]["status"] == "Cleared"
    assert reg.access_log(1)[0]["event"] == "security flag reviewed"
    assert reg.verify_log()["ok"]


def test_live_events_use_local_time(tmp_path):
    reg = registry.Registry(str(tmp_path))
    rows = [{"log_id": 1, "at": "2026-11-12 15:46:00", "username": "u", "event": "export",
             "detail": "", "eng_key": 1, "object": "x.xlsx", "rows": 2400, "cap": 10000},
            {"log_id": 2, "at": "2026-11-12 16:00:00", "username": "a", "event": "role changed",
             "detail": "u -> Admin", "eng_key": None, "object": None, "rows": None, "cap": None}]
    ev = security.live_events(rows, "Asia/Shanghai")
    assert ev[0]["at"] == dt.datetime(2026, 11, 12, 23, 46) and ev[0]["kind"] == "export"
    assert ev[1]["target"] == "u" and ev[1]["role"] == "Admin"
    res = security.run_rules(ev, "live")
    assert {f["rule"] for f in res["flags"]} == {"DS-02"}
    assert res["flags"][0]["flag_key"].startswith("live|DS-02|u|")
    assert reg.verify_log()["ok"]


# ------------------------------------------------------------------ behaviour
@pytest.fixture(scope="module")
def demo_run():
    ev, info = security.demo_events()
    return ev, info, security.run_rules(ev, "demo", known_users=DS.KNOWN_USERS)


def test_every_planted_case_is_found_and_nothing_else(demo_run):
    ev, info, res = demo_run
    assert info["skipped"] == 0 and len(ev) > 2000
    got = sorted((f["rule"], f["user"], f["severity"]) for f in res["flags"])
    assert got == sorted(DS.EXPECTED)
    assert all(x["ran"] for x in res["coverage"])
    msg = {(f["rule"], f["user"]): f["message"] for f in res["flags"]}
    assert "9,600、9,850、9,990、9,720" in msg[("DS-04", "zhaolei")]
    assert "密码可能被猜中" in msg[("DS-01", "chenjing")]
    assert "系统中没有这个用户名" in msg[("DS-01", "admin")]
    assert "18,000 行" in msg[("DS-03", "wangfang")]


def test_comparing_with_colleagues_flags_a_heavy_normal_exporter(demo_run):
    ev, _, _ = demo_run
    res = B.run(ev, {"peer_fallback": True}, DS.KNOWN_USERS)
    extra = [f for f in res["flags"] if (f["rule"], f["user"], f["severity"]) not in DS.EXPECTED]
    assert extra and all(f["rule"] == "DS-03" and f["user"] == "zhaolei" for f in extra)


def test_rules_without_the_data_they_need_say_so():
    t = dt.datetime(2026, 11, 2, 10)
    ev = [{"at": t + dt.timedelta(hours=i), "user": "u", "kind": "export", "rows": 9900,
           "cap": None} for i in range(4)]
    cov = {x["rule"]: x for x in B.run(ev)["coverage"]}
    assert not cov["DS-04"]["ran"] and "上限" in cov["DS-04"]["basis"]
    assert not cov["DS-01"]["ran"] and not cov["DS-05"]["ran"]


def test_a_self_change_of_role_is_flagged():
    t = dt.datetime(2026, 11, 2, 10)
    ev = [{"at": t, "user": "boss", "kind": "role_change", "target": "boss", "role": "Admin"}]
    f = B.run(ev)["flags"]
    assert [x["rule"] for x in f] == ["DS-06"] and "本人修改自己的权限" in f[0]["message"]


def test_another_systems_log_with_english_names(demo_run):
    df = DS.frame().rename(columns={"时间": "timestamp", "用户": "user", "操作": "action",
                                    "对象": "object", "项目": "project", "行数": "rows",
                                    "单次上限": "limit", "说明": "detail"})
    names = {"登录成功": "LOGIN_SUCCESS", "登录失败": "LOGIN_FAIL", "退出": "LOGOUT",
             "查看模块": "VIEW_PAGE", "导出": "EXPORT_FILE", "查看完整号码": "REVEAL_PAN",
             "修改角色": "ROLE_CHANGE", "停用账号": "USER_DISABLE", "归档项目": "ARCHIVE_PROJECT"}
    df["action"] = df["action"].map(names)
    df["detail"] = df["detail"].str.replace("角色改为 ", "role -> ")
    raw = df.to_csv(index=False).encode("utf-8")
    back = security.read_log_file(raw, "log.csv")
    m = security.suggest_columns(back)
    assert m == {"at": "timestamp", "user": "user", "kind": "action", "object": "object",
                 "engagement": "project", "rows": "rows", "cap": "limit", "detail": "detail"}
    ev, info = security.file_events(back, m)
    assert info["kinds"] == demo_run[1]["kinds"]
    res = security.run_rules(ev, "file", known_users=DS.KNOWN_USERS)
    assert sorted((f["rule"], f["user"], f["severity"]) for f in res["flags"]) == sorted(DS.EXPECTED)
    with pytest.raises(ValueError, match="时间"):
        security.file_events(back, {**m, "at": None})


def test_event_names_are_read_in_the_right_order():
    assert security.event_kind("登录失败") == "login_failed"
    assert security.event_kind("LOGIN_FAIL") == "login_failed"
    assert security.event_kind("sign-out") == "logout"
    assert security.event_kind("USER_DISABLE") == "deactivate"
    assert security.event_kind("用户启用") == "activate"
    assert security.event_kind("取消归档") == "unarchive"
    assert security.event_kind("下载文件") == "export"


# ------------------------------------------------------------------ inventory
def test_detectors():
    assert S.valid_cn_id(PERSON_ID) and not S.valid_cn_id(PERSON_ID[:-1] + "0" if
                                                           PERSON_ID[-1] != "0" else PERSON_ID[:-1] + "1")
    assert not S.valid_cn_id(_id_number("11010519901307123"))     # month 13
    assert S.valid_uscc("91310115MA1K8N5R2C") and not S.valid_uscc("91310115MA1K8N5R2D")
    card = _luhn_card("622202123456789012")
    assert S.detect(card) == {"bank_card"} and S.detect("13812345678") == {"mobile"}
    assert S.detect("报销 13812345678 张三", free_text=True) == {"mobile"}
    assert S.detect("应收账款", "person_name") == set()
    assert S.detect("张敏、李强", "person_name") == {"person_name"}


def test_serial_numbers_are_not_taken_for_cards():
    import random
    rng = random.Random(1)
    serials = [str(rng.randrange(10 ** 17, 10 ** 18)) for _ in range(200)]
    assert "bank_card" not in S.classify_column("serial", serials)["types"]
    cards = [_luhn_card(str(rng.randrange(10 ** 17, 10 ** 18))) for _ in range(50)]
    assert "bank_card" in S.classify_column("card", cards)["types"]


def test_the_demo_inventory(demo):
    c = demo["c"]
    df = security.inventory(c)
    s = security.inventory_summary(df)
    assert s["failed"] == 0 and s["l4"] == s["l4_protected"] >= 6
    items = set(df["table"] + "." + df["column"])
    assert {"bank_txns.account_number", "source_blobs.content", "vault.ciphertext",
            "journal_lines.preparer", "journal_lines.reviewer"} <= items
    assert not {"tb_lines.account_name", "accounts.account_name", "bank_txns.serial"} & items
    row = df[(df["table"] == "journal_lines") & (df["column"] == "preparer")].iloc[0]
    assert row["level"] == "L3" and row["status"] == "Warning" and "*" in row["examples"]
    with pytest.raises(ValueError, match="理由"):
        security.decide(c, "journal_lines.preparer", "keep", "", "tester")
    security.decide(c, "journal_lines.preparer", "keep", "JE-07 比对制单人与审核人", "tester")
    after = security.apply_decisions(df, security.decisions(c))
    assert after[after["item"] == "journal_lines.preparer"].iloc[0]["status"] == "Passed"


# ------------------------------------------------------------------ exports, team folder
def test_detail_exports_are_masked_and_capped(demo):
    c, eid = demo["c"], demo["eid"]
    df = security.detail_frame(c, eid, "bank")
    text = df.to_csv()
    assert len(df) == 95 and BOC_NO not in text and "AC-" not in text and "****" in text
    with pytest.raises(ValueError, match="上限"):
        security.detail_export(df, 50)
    assert security.workbook_rows(security.detail_export(df, 100)) == 95
    j = security.detail_frame(c, eid, "journal", start="2026-12-01", end="2026-12-31")
    assert len(j) and j["日期"].between("2026-12-01", "2026-12-31").all()


def test_publishing_a_workspace_takes_its_key(tmp_path, monkeypatch):
    monkeypatch.delenv(protect.KEY_ENV, raising=False)
    src, dst = tmp_path / "src", tmp_path / "team"
    reg = registry.Registry(str(src))
    protect.use_home(str(src))
    try:
        reg.create_engagement("E", "a")
        reg.log("a", "sign-in")
        assert workspace.publish(str(src), str(dst), "a") == 1
        assert open(protect.key_path(str(src)), "rb").read() == \
            open(protect.key_path(str(dst)), "rb").read()
        assert stat.S_IMODE(os.stat(protect.key_path(str(dst))).st_mode) == 0o600
        assert registry.Registry(str(dst), team=True).verify_log()["ok"]
    finally:
        protect.use_home(None)


def test_dashboard_items(tmp_path, demo):
    reg = registry.Registry(str(tmp_path))
    reg.log("u", "failed sign-in")
    c = _copy(demo["path"], str(tmp_path / "d.db"))
    assert security.open_items(c, reg) == []
    c.execute("UPDATE source_blobs SET content=x'00' WHERE file_id=(SELECT MIN(file_id) FROM "
              "source_blobs)")
    for i in range(5):
        reg.log("ghost", "failed sign-in")
    items = security.open_items(c, reg)
    assert [i["page"] for i in items] == [15, 15] and items[0]["priority"] == "High"
    assert pd.Series([i["item"] for i in items]).str.contains("未加密|行为风险").all()
    c.close()
