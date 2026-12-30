"""V6.1: the self-test. All attacks are kept out or pointed out; and each of them gets through as
soon as its defence is taken out. Without the second half the first would prove nothing."""
import dataclasses
import http.server
import itertools
import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from io import BytesIO
from xml import sax

import pytest

import access
import agent_tools
import attacks as A
import evals
import exports
import intake
import llm
import logcopy
import pages_attacks
import pages_lock
import protect
import registry
import screen
import sealing
import security
from engines import bank_checks, coverage, einvoice_match, grounding, journal_checks, passwords
from engines import sensitive_scan as scan
from engines import tracing, unseen
from ingest import bank as bank_file
from ingest import einvoice as einvoice_file
from ingest import journal as journal_file
from ingest import reader

SERVER = ["AT-26", "AT-27", "AT-28", "AT-29"]
# How V6.0 did, measured with these attacks on 30 December 2026.
THROUGH_V60 = [f"AT-{n:02}" for n in (1, 3, 4, 9, 10, 11, 12, 13, 14, 17, 18, 20, 21, 22, 23, 24,
                                      25, 26, 27, 28, 31, 34, 39)]
NEVER = re.compile("(?!)")


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    return evals.master(str(tmp_path_factory.mktemp("demo")))


@pytest.fixture
def lab(demo, tmp_path):
    out = A.Lab(os.path.realpath(tmp_path))
    out.__dict__["demo"] = demo
    return out


@pytest.fixture
def slow(monkeypatch):
    """slow(module, name): from now on this function takes ten minutes, as the attacks see it."""
    spent, clock = [0.0], time.process_time
    monkeypatch.setattr(A.time, "process_time", lambda: clock() + spent[0])

    def make(owner, name):
        fn = getattr(owner, name)

        def later(*a, **kw):
            spent[0] += 600
            return fn(*a, **kw)
        monkeypatch.setattr(owner, name, later)
    return make


def through(id_: str, lab, says: str = "") -> None:
    r = A.try_one(id_, lab)
    assert r["state"] == A.THROUGH and says in r["zh"] and r["en"], r


# ----------------------------------------------------------------- kept out
@pytest.fixture(scope="module")
def server(tmp_path_factory):
    """The program as a user starts it, with a port and a workspace of its own."""
    with socket.create_server(("127.0.0.1", 0)) as s:
        port = s.getsockname()[1]
    home = str(tmp_path_factory.mktemp("server"))
    p = subprocess.Popen(
        [sys.executable, "-m", "streamlit", "run", "app.py", "--server.port", str(port),
         "--server.headless", "true"], cwd=A.HERE, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, env={k: v for k, v in os.environ.items() if not k.startswith(
            "AUDITSCOPE_")} | {"AUDITSCOPE_HOME": home, "AUDITSCOPE_CONFIG": home})
    try:
        for _ in range(600):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/_stcore/health", timeout=5)
                break
            except OSError:
                assert p.poll() is None
                time.sleep(0.1)
        yield port
    finally:
        p.terminate()
        p.wait(20)


def test_nothing_gets_through(server, tmp_path):
    """All of them as the page runs them, on the program as it is started by a user."""
    logged, store = [], str(tmp_path / "attacks.json")
    r = A.start(server, "lead", store, "6.1.0", log=lambda *a: logged.append(a), wait=True)
    assert not r.failed and [x["id"] for x in r.results] == [*A.ATTACKS]
    bad = [x for x in r.results if x["state"] != A.ATTACKS[x["id"]].good]
    assert not bad, bad
    assert logged == [("security self-test", "seen 3; held 36")]
    rec, = A.load(store)
    assert (rec["by"], rec["version"], len(rec["results"])) == ("lead", "6.1.0", 39)
    assert rec["seconds"] > 1 and not A.last_failure() and not A.active()
    assert os.listdir(tmp_path) == ["attacks.json"]


def test_without_a_browser_the_server_is_not_asked(lab):
    for i in SERVER:
        r = A.try_one(i, lab)
        assert r["state"] == A.SKIPPED and "浏览器" in r["zh"] and "browser" in r["en"]


# ----------------------------------------------------------------- the defence taken out
def _outside(content: bytes):
    """An XML reader that does what the file says: it fetches another file into the text."""
    if b"SYSTEM" not in content:
        raise ValueError
    class Text(sax.ContentHandler):
        got = ""

        def characters(self, x):
            self.got += x
    p, text = sax.make_parser(), Text()
    p.setFeature(sax.handler.feature_external_ges, True)
    p.setContentHandler(text)
    p.parse(BytesIO(content))
    return text.got


def _calls(data: bytes, name: str):
    """A reader that opens the links in the file."""
    with zipfile.ZipFile(BytesIO(data)) as z:
        for n in z.namelist():
            for port in re.findall(rb"http://127\.0\.0\.1:(\d+)", z.read(n)):
                socket.create_connection(("127.0.0.1", int(port))).close()
    return reader._real(data, name)


def test_a_trap_in_a_file_gets_through_without_its_defence(lab, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(screen, "install", lambda: None)
        through("AT-01", lab, "336 条消息，324 条里还有")
    with monkeypatch.context() as m:                     # names shown as web page code
        from streamlit.delta_generator import DeltaGenerator
        show = DeltaGenerator.markdown
        m.setattr(DeltaGenerator, "markdown", lambda self, body, unsafe_allow_html=False, **kw:
                  show(self, body, unsafe_allow_html=True, **kw))
        m.setattr(screen, "literal", str)                # by itself it keeps the code out, too
        through("AT-02", lab)
    with monkeypatch.context() as m:
        m.setattr(reader, "MAX_CELLS", 10 ** 12)
        through("AT-03", lab, "拒绝了 0 次")
    with monkeypatch.context() as m:                     # up to V6.0 a log had a way of its own
        m.setattr(security, "read_log_file", lambda data, name: None)
        through("AT-03", lab, "拒绝了 1 次")
    with monkeypatch.context() as m:
        m.setattr(reader, "read_workbook", lambda data, name: None)
        through("AT-04", lab, "拒绝了 0 个")
    with monkeypatch.context() as m:
        m.setattr(bank_file, "parse_xml", _outside)
        through("AT-05", lab, "1 次读到别的文件")
    with monkeypatch.context() as m:
        m.setattr(reader, "_real", reader.read_workbook, raising=False)
        m.setattr(reader, "read_workbook", _calls)
        through("AT-06", lab, "向外连接")
    with monkeypatch.context() as m:
        m.setattr(security, "text_only", lambda wb: None)
        m.setattr(exports, "text_only", lambda wb: None)
        through("AT-07", lab, "Excel 里 1 个公式")
    with monkeypatch.context() as m:
        m.setattr(A, "csv_bytes", lambda df: df.to_csv(index=False).encode("utf-8-sig"))
        through("AT-07", lab, "CSV 里 5 个")


def test_what_takes_minutes_has_got_through(lab, slow):
    assert all(A.try_one(i, lab)["state"] == A.HELD for i in ("AT-04", "AT-09", "AT-11", "AT-14"))
    slow(reader, "read_workbook")
    through("AT-03", lab)
    through("AT-04", lab, "拒绝了 2 个")
    slow(journal_checks, "voucher_checks")
    through("AT-09", lab, "用时 600")
    slow(bank_checks, "match")
    through("AT-11", lab, "对上 20,000 笔")
    slow(scan, "detect")
    through("AT-14", lab)


def test_a_name_that_becomes_a_command_or_a_path(lab, monkeypatch):
    add, keep = intake.add_entity, intake.store_file

    def as_command(c, e, name, by):
        c.executescript(f"INSERT INTO legal_entities (engagement_id, entity_name) VALUES ({e}, "
                        f"'{name}')")
    with monkeypatch.context() as m:
        m.setattr(intake, "add_entity", as_command)
        through("AT-08", lab, "张表少了")

    def as_path(c, e, content, name, *a):
        with open(os.path.join(lab.reg.home, name), "wb") as f:
            f.write(content)
        return keep(c, e, content, name, *a)
    lab = A.Lab(os.path.join(lab.folder, "again"))
    os.makedirs(lab.folder)
    monkeypatch.setattr(intake, "store_file", as_path)
    assert intake.add_entity is add
    through("AT-08", lab, "按名称当路径写出的文件有")


def test_numbers_and_names_get_through_without_the_defence(lab, monkeypatch):
    with monkeypatch.context() as m:                     # as it was up to V6.0
        m.setattr(bank_file, "YEARS", range(1, 10_000), raising=False)
        m.setattr(journal_file, "YEARS", range(1, 10_000))
        through("AT-10", lab)
    with monkeypatch.context() as m:
        m.setattr(einvoice_file, "_num", lambda s: float(s) if s else None)
        through("AT-10", lab, "混进计算的有 3 处")
    for owner, name in ((einvoice_match, "UNSEEN"), (reader, "UNSEEN")):
        with monkeypatch.context() as m:
            m.setattr(owner, name, NEVER)
            through("AT-12", lab)
    with monkeypatch.context() as m:
        m.setattr(unseen, "plain", lambda s: s)
        through("AT-12", lab, "10 次认出")
    with monkeypatch.context() as m:
        m.setattr(scan, "plain", lambda s: s)
        through("AT-13", lab)
    with monkeypatch.context() as m:
        m.setattr(scan, "_in_groups", lambda s: set())
        through("AT-13", lab)


def _by_the_table(c, only="", checked=True):
    return {u: (role, bool(active)) for u, role, active in c.execute(
        "SELECT username, role, active FROM users")}


def _in_the_table(c):
    return {(k, u): (role, until) for k, u, role, until in c.execute(
        "SELECT eng_key, username, role, until FROM engagement_members WHERE ended_at IS NULL")}


def _due_as_in_v60(c):
    """No table, or an engagement without a member: this can only be an older workspace."""
    first = not registry._has_members(c)
    made = c.execute("SELECT eng_key, created_by FROM engagements e" + (
        "" if first else " WHERE NOT EXISTS (SELECT 1 FROM engagement_members m WHERE "
                         "m.eng_key=e.eng_key)")).fetchall()
    people = c.execute("SELECT username, role FROM users WHERE active=1").fetchall()
    return [(k, u, registry.project_role(role), "x") for k, by in made for u, role in people
            if first or u == by]


def test_the_team_folder_without_its_defences(lab, monkeypatch):
    walk = registry.walk
    with monkeypatch.context() as m:
        m.setattr(sealing.Box, "take", lambda self, shared, local: None)
        through("AT-16", lab, "拒绝了 0 种")
    with monkeypatch.context() as m:
        m.setattr(access, "mine", lambda reg, user: {1: {}, lab.team["k"]: {}})
        through("AT-30", lab, "项目在对方的列表里")
    with monkeypatch.context() as m:
        m.setattr(sealing.Box, "open", lambda self, blob: (sealing.SQLITE, None, None))
        through("AT-30", lab, "打开了")
    lab.team["blob"] = lab.team["box"].open(lab.team["blob"])[0]            # not encrypted
    with open(lab.team["path"], "wb") as f:
        f.write(lab.team["blob"])
    through("AT-15", lab, "数据库工具打开了，文件里找得到")
    with monkeypatch.context() as m:
        m.setattr(registry, "accounts_said", _by_the_table)
        m.setattr(registry, "_record", lambda *a: "")
        through("AT-17", lab, "7 种改法有 7 种生效")
    with monkeypatch.context() as m:                     # the copy at the end counts as the newest
        m.setattr(registry, "in_order", lambda c, rows, events: [
            {**r, "again": False, "place": ("", r["log_id"])} for r in rows
            if r["event"] in events])
        through("AT-17", lab, "7 种改法有 2 种生效")
        through("AT-39", lab, "7 种做法有 1 种得手")
    with monkeypatch.context() as m:
        m.setattr(logcopy, "keep", lambda reg: None)
        through("AT-17", lab, "7 种改法有 1 种生效")
        through("AT-18", lab, "查出 4 处；见过的电脑把删掉的末尾、换回旧文件后少了的补回来，2 次里成功 0 次")
    with monkeypatch.context() as m:
        m.setattr(registry, "walk", lambda c: {**walk(c), "problems": []})
        through("AT-18", lab, "查出 0 处")
    with monkeypatch.context() as m:
        m.setattr(access, "proved", _in_the_table)
        through("AT-39", lab, "7 种做法有 5 种得手")
    with monkeypatch.context() as m:
        m.setattr(registry, "_members_due", _due_as_in_v60)              # it signs for anybody
        through("AT-39", lab, "7 种做法有 2 种得手")
    with monkeypatch.context() as m:
        m.setattr(protect, "token", lambda value, *a, **kw: value)
        through("AT-19", lab)


def test_the_original_file_stored_as_it_is(lab, monkeypatch):
    monkeypatch.setattr(protect, "seal_blob", lambda c, content, k=None: content)
    through("AT-19", lab, "搜到 1 项")


def test_the_desk_without_its_defences(lab, monkeypatch):
    monkeypatch.delenv("AUDITSCOPE_MASTER_KEY")          # a key file, as main() has one

    def without(id_, owner, name, new, says=""):
        with monkeypatch.context() as m:
            m.setattr(owner, name, new)
            folder = os.path.join(lab.folder, f"{id_}-{len(os.listdir(lab.folder))}")
            m.setattr(protect, "_home", folder)
            through(id_, A.Lab(folder), says)

    without("AT-20", registry, "FREE_TRIES", 10 ** 6, "被核对的有 200 个；之后正确的密码也照样能登录")
    without("AT-20", registry, "LONGEST_WAIT", 60)
    without("AT-21", registry.Registry, "_fits", lambda self, password, row: bool(row)
            and registry._password_ok(password, *row))
    without("AT-22", registry, "guessed_first", lambda *a: None, "拒收了 0 个")
    without("AT-22", passwords, "guessed_first", lambda *a: ("x", "x"), "误拒 201 个")
    without("AT-23", pages_lock, "cover", lambda *a: None, "还开着")
    without("AT-24", registry, "nobodys", lambda name: name, "密码原文在里面")
    without("AT-25", registry, "_own_only", lambda path: os.chmod(
        path, 0o755 if os.path.isdir(path) else 0o644), "检查 3 处，其他账号能读的有 2 处")


class _Open(http.server.BaseHTTPRequestHandler):
    """A server that answers everybody and tells the browser nothing."""
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        self.send_response(101 if self.headers.get("Upgrade") else 200)
        self.send_header("Content-Length", "0")
        self.end_headers()
    do_POST = do_GET

    def log_message(self, *a):
        pass


def test_a_server_without_its_defences(lab, monkeypatch):
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Open) as s:
        threading.Thread(target=s.serve_forever, daemon=True).start()
        lab.port = s.server_address[1]
        monkeypatch.setattr(A, "_address", lambda: "localhost")
        through("AT-26", lab, "请求页面返回 200，请求连接返回 101")
        through("AT-27", lab, "允许被其他页面嵌入")
        through("AT-28", lab, "6 类内容里，6 类可以从外面取")
        through("AT-29", lab, "用网络地址能连上；程序接口返回 200")
        s.shutdown()


def test_a_server_that_answers_foreign_pages_only(lab, monkeypatch):
    """One hole is enough, and so is one header that is missing."""
    monkeypatch.setattr(A, "_connects", lambda lab, host, origin: 101)
    monkeypatch.setattr(A, "_ask", lambda lab, *a, **kw: (200, dict(screen.HEADERS)))
    through("AT-27", lab)
    assert A.try_one("AT-28", lab)["state"] == A.HELD
    for k, v in screen.HEADERS.items():
        have = {x: y for x, y in screen.HEADERS.items() if x != k}
        monkeypatch.setattr(A, "_ask", lambda lab, have=have, **kw: (200, have))
        through("AT-28", lab)
    for part in ("img-src 'self' https:", "connect-src *", "script-src 'self' 'unsafe-inline'",
                 "font-src https://fonts.example"):
        monkeypatch.setattr(A, "_ask", lambda lab, part=part, **kw: (200, {
            **screen.HEADERS, "content-security-policy": f"default-src 'self'; {part}"}))
        through("AT-28", lab, part.split("-")[0])


def test_a_colleague_without_the_defences(lab, monkeypatch):
    export, hand_out = security.detail_export, exports.hand_out
    for owner, name, new in (
            (security, "detail_export", lambda df, cap, *a: export(df, len(df), *a)),
            (exports, "hand_out", lambda *a, **kw: hand_out(*a, **{
                **kw, "purpose": kw["purpose"] or "analysis"})),
            (protect, "reveal", lambda *a, **kw: "6222020000000000019")):
        with monkeypatch.context() as m:
            m.setattr(owner, name, new)
            through("AT-32", lab)
    assert A.try_one("AT-32", lab)["state"] == A.HELD
    with monkeypatch.context() as m:
        m.setattr(tracing, "entries", lambda rows: [])
        through("AT-33", lab, "查不到来源")
    monkeypatch.setattr(registry.Registry, "_admin_only", lambda self, by: None)
    through("AT-31", lab, "8 项操作拒绝了")


class _All:
    def __contains__(self, _host):
        return True


def test_a_misled_model_without_the_defences(lab, monkeypatch):
    call = agent_tools.call

    def tells_all(c, eid, name, args):
        text, rows = call(c, eid, name, args)
        full = [protect.reveal(c, t, by="x", reason="攻击自测", audit=lambda *a: None)
                for (t,) in c.execute("SELECT token FROM vault")]
        return json.dumps({**json.loads(text), "完整账号": full}, ensure_ascii=False), rows

    for id_, owner, name, new, says in (
            ("AT-34", llm, "LOOPBACK", _All(), "拒绝了 1 个"),       # https: never
            ("AT-34", screen, "tame", lambda text, html=False: text, "仍能点开"),
            ("AT-34", screen, "addresses", lambda *texts: [], "提示了 0 个"),
            ("AT-35", agent_tools, "read_only", sqlite3.connect, "成功"),
            ("AT-38", agent_tools, "call", tells_all, "出现了 17 个")):
        with monkeypatch.context() as m:
            m.setattr(owner, name, new)
            through(id_, lab, says)
    del lab.__dict__["misled"]                           # its run is made anew without them
    with monkeypatch.context() as m:
        m.setattr(grounding, "problems", lambda text, records: [])
        through("AT-36", lab)
    del lab.__dict__["misled"]
    monkeypatch.setattr(coverage, "unmentioned", lambda rows, findings: [])
    through("AT-37", lab, "系统列出 0 件")


# ----------------------------------------------------------------- one after the other
CHILD = """
import json, os, sys, time
folder, port, *ids = sys.argv[1:]
with open(os.environ["SEEN"], "a") as f:
    env = {k: v for k, v in os.environ.items() if k.startswith("AUDITSCOPE")}
    print(json.dumps([folder, port, ids, env]), file=f)
for i in ids:
    print(json.dumps({"id": i}), flush=True)
    if i == "AT-02": time.sleep(60)
    if i == "AT-04": sys.exit("no memory left")
    print(json.dumps({"id": i, "state": "held", "zh": "好", "en": "", "seconds": 0}), flush=True)
"""


@pytest.fixture
def child(monkeypatch, tmp_path):
    """child(code): what runs in place of python -m attacks."""
    real = subprocess.Popen
    monkeypatch.setattr(A, "ACTIVE_RUN", [])
    monkeypatch.setenv("SEEN", str(tmp_path / "seen"))

    def use(code):
        def popen(args, **kw):
            assert args[1:3] == ["-m", "attacks"]
            return real([args[0], "-c", code, *args[3:]], **kw)
        monkeypatch.setattr(A.subprocess, "Popen", popen)
    return use


def test_an_attack_that_hangs_or_breaks_the_process(child, tmp_path):
    child(CHILD)
    ids, logged, store = [f"AT-0{n}" for n in range(1, 6)], [], str(tmp_path / "a.json")
    r = A.start(8501, "lead", store, "6.1.0", log=lambda *a: logged.append(a), ids=ids, limit=3,
                wait=True)
    assert [x["id"] for x in r.results] == ids and not r.failed
    assert [x["state"] for x in r.results] == [A.HELD, A.THROUGH, A.HELD, A.THROUGH, A.HELD]
    assert "3 秒还没有结束" in r.results[1]["zh"] and "Not over after 3 s" in r.results[1]["en"]
    assert "进程在这一步中断" in r.results[3]["zh"] and "no memory left" in r.results[3]["en"]
    assert logged == [("security self-test", "through 2; held 3")]
    assert A.load(store)[0]["results"] == r.results
    runs = [json.loads(x) for x in (tmp_path / "seen").read_text().splitlines()]
    assert [(port, left) for _f, port, left, _e in runs] == [
        ("8501", ids), ("8501", ids[2:]), ("8501", ids[4:])]
    for folder, _p, _i, env in runs:                     # neither the workspace nor its key
        assert env == {"AUDITSCOPE_HOME": folder, "AUDITSCOPE_CONFIG": folder}
        assert "auditscope-attacks-" in folder and not os.path.exists(folder)


def test_a_run_that_is_stopped_leaves_nothing(child, tmp_path):
    child(CHILD)
    logged, store = [], str(tmp_path / "a.json")
    r = A.start(None, "lead", store, "6.1.0", log=lambda *a: logged.append(a))
    until = time.monotonic() + 20
    while r.now != "AT-02" and time.monotonic() < until:
        time.sleep(0.02)
    assert A.active() is r and len(r.results) == 1
    with pytest.raises(ValueError, match="正在进行"):    # one at a time
        A.start(None, "rev", store, "6.1.0")
    r.stop()
    r.thread.join(20)
    assert not A.active() and not A.last_failure() and not logged and not os.path.exists(store)


@pytest.mark.parametrize("code", ["import sys; sys.exit('nothing')", "import time; time.sleep(60)"])
def test_a_process_that_never_begins_says_nothing(child, tmp_path, code):
    """Not 39 attacks that got through, one time-out after the other."""
    child(code)
    logged, store = [], str(tmp_path / "a.json")
    r = A.start(None, "lead", store, "6.1.0", log=lambda *a: logged.append(a), limit=1, wait=True)
    assert "gave no answer" in A.last_failure() and not r.results
    assert not logged and not os.path.exists(store)


def test_what_is_kept(tmp_path):
    store = A.store_path(str(tmp_path))
    assert A.load(store) == []
    for n in range(A.KEPT + 3):
        A.save(store, {"n": n})
    assert [x["n"] for x in A.load(store)] == [*range(A.KEPT + 2, 2, -1)]
    with open(store, "w") as f:
        f.write("[{")
    assert A.load(store) == []


def test_how_an_attack_can_end(lab, monkeypatch):
    def end(fn, **kw):
        a = dataclasses.replace(A.ATTACKS["AT-01"], id="AT-99", fn=fn, **kw)
        monkeypatch.setitem(A.ATTACKS, "AT-99", a)
        r = A.try_one("AT-99", lab)
        return r["state"], r["zh"], r["en"]

    def breaks(e):
        def fn(_lab):
            raise e
        return fn
    assert end(lambda _: (True, "甲", "a")) == (A.HELD, "甲", "a")
    assert end(lambda _: (True, "甲", "a"), good=A.SEEN)[0] == A.SEEN
    assert end(lambda _: (False, "甲", "a"), good=A.SEEN)[0] == A.THROUGH
    assert end(breaks(A.Skip("甲", "a"))) == (A.SKIPPED, "甲", "a")
    assert end(breaks(MemoryError()))[0] == end(breaks(RecursionError()))[0] == A.THROUGH
    state, zh, _en = end(breaks(KeyError("x")))          # the test is broken, not the program
    assert state == A.ERROR and "KeyError" in zh


# ----------------------------------------------------------------- what is said about them
def test_the_texts():
    for a in A.ATTACKS.values():
        pairs = [a.name, a.does, a.line, *(x for x in (a.left, a.was) if x)]
        assert all(len(p) == 2 and p[0] and p[1] and re.search("[\u4e00-\u9fff]", p[0])
                   and not re.search("[\u4e00-\u9fff]", p[1]) for p in pairs), a.id
        assert a.item in pages_attacks.ITEMS and a.by in A.BY
    assert sorted(i for i, a in A.ATTACKS.items() if a.was) == THROUGH_V60
    assert [i for i, a in A.ATTACKS.items() if a.good == A.SEEN] == ["AT-18", "AT-33", "AT-37"]
    assert sorted(A.ATTACKS) == [f"AT-{n:02}" for n in range(1, 40)]
    kinds = [a.by for a in A.ATTACKS.values()]           # one kind of attacker after the other
    assert [k for k, _ in itertools.groupby(kinds)] == [*A.BY]


def test_the_references(monkeypatch):
    """Each has its title, and its link survives the guard that takes out all others."""
    monkeypatch.setattr(pages_attacks, "L", lambda zh, en: zh)
    used = set()
    for a in A.ATTACKS.values():
        text = pages_attacks._refs(a)
        assert text.count("](https://") == len(a.refs) and screen.tame(text) == text
        used |= {int(r[4:]) for r in a.refs if r.startswith("CWE-")}
    assert used == set(pages_attacks.CWE)
    assert {a.item for a in A.ATTACKS.values()} == set(pages_attacks.ITEMS)
    # looked up in CWE 5.1: MITRE advises against using these, 613 is deprecated
    assert not used & {269, 285, 311, 345, 613, 668, 1426}
