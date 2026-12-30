"""V6.1: module 15, the tab 攻击自测. What the attacks do is tested in test_v61_attacks.py."""
import json
import re
import time

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import attacks as A
import pages_attacks
from registry import Registry
from test_v561_choices import _open
from test_v562_once import press
from test_v57_access_pages import events, shown
from test_v61_attacks import child  # noqa: F401
from test_v563_key import errors

QUICK = """
import json, sys
for i in sys.argv[3:]:
    print(json.dumps({"id": i}), flush=True)
    print(json.dumps({"id": i, "state": "held", "zh": "挡住了", "en": "kept out", "seconds": 0}),
          flush=True)
"""
SLOW = QUICK.replace("import json, sys", "import json, sys, time") + "    time.sleep(60)\n"


def kept(home: str, version: str = "6.1.0", **states) -> None:
    """A run that was made before: held, unless told otherwise (AT_03=..., None: not tried)."""
    out = [{"id": i, "state": states.get(i.replace("-", "_"), a.good), "zh": "量到 3 秒",
            "en": "3 s measured", "seconds": 0.1} for i, a in A.ATTACKS.items()
           if states.get(i.replace("-", "_"), 1)]
    A.save(A.store_path(home), {"at": "2026-12-29 15:17:32", "by": "lead", "version": version,
                                "seconds": 17.9, "results": out})


def numbers(b) -> dict:
    return {m.label: m.value for m in b.at.metric}


def table(b):
    return next(d.value for d in b.at.dataframe if {"攻击", "Attack"} & {*d.value.columns})


def standard(b) -> str:
    return next(m.value for m in b.at.markdown if "| 8.1.4.1 " in m.value)


@pytest.mark.parametrize("lang, start", [("zh", "开始自测"), ("en", "Start the test")])
def test_before_the_first_run(home, lang, start):
    b = _open("15", lang)
    assert not errors(b) and any(x.label == start for x in b.at.button)
    assert not {"得手", "Got through"} & {*numbers(b)}
    text = standard(b)
    assert len(re.findall(r"^\| 8\.1\.4\.\d+ ", text, re.M)) == 11
    assert not re.search("[❌⚠✅]", text) and "| 20 21 22 23 |" in text


def test_a_run_from_the_page(home, child):  # noqa: F811
    child(SLOW)
    b = _open("15")
    press(b, "开始自测")
    run = A.active()
    assert run and run.port is None and not errors(b)
    assert not any(x.label == "开始自测" for x in b.at.button)
    part, = {m.auto_rerun.fragment_id for m in b.at._last_run_msgs if m.HasField("auto_rerun")
             and m.auto_rerun.interval == 2}
    until = time.monotonic() + 20
    while len(run.results) < 1 and time.monotonic() < until:
        time.sleep(0.02)
    b.click(fragment=part)
    assert any("正在试 2 / 39" in (p.proto.text or "") for p in b.at.get("progress"))
    next(x for x in b.at.button if x.label == "停止").click()
    b._look(b.at._run(b.states(), fragment_id=part))
    run.thread.join(20)
    b.click(fragment=part)
    b.click()
    assert not A.active() and any(x.label == "开始自测" for x in b.at.button)
    assert not events(Registry(home), "security self-test")      # stopped: nothing to tell

    child(QUICK)
    press(b, "开始自测")
    if A.active():
        A.active().thread.join(20)
    b.click()
    assert numbers(b) | {"得手": "0", "挡住": "39", "能发现": "0", "没有结果": "0"} == numbers(b)
    row, = events(Registry(home), "security self-test")
    assert (row["username"], row["detail"]) == ("lead", "held 39")
    b.choose("lang", "English")
    assert not errors(b) and "kept out" in table(b).to_string()


def test_a_run_that_did_not_begin(home, child):  # noqa: F811
    child("import sys; sys.exit('x')")
    b = _open("15")
    press(b, "开始自测")
    if A.active():
        A.active().thread.join(20)
    b.click()
    assert "自测没有完成：" in shown(b, "error") and "gave no answer" in shown(b, "error")
    assert any(x.label == "开始自测" for x in b.at.button)


def test_what_got_through_is_said_first(home):
    kept(home, AT_03=A.THROUGH, AT_20=A.THROUGH, AT_26=A.SKIPPED, AT_30=A.ERROR)
    b = _open("15")
    assert numbers(b) | {"得手": "2", "挡住": "32", "能发现": "3", "没有结果": "2"} == numbers(b)
    assert ("这些攻击得手了，请先处理，再放入真实资料：AT-03 一个很远的单元格、AT-20 一个接一个地猜密码"
            in shown(b, "error"))
    assert "等于没有验证：AT-30 打开别人的项目" in shown(b, "warning")
    df = table(b).set_index("攻击")
    assert df.loc["AT-03 一个很远的单元格", "结果"] == "❌ 得手"
    assert df.loc["AT-26 让别的域名指向本机", "结果"] == "— 没有试"
    assert df.loc["AT-18 改掉或删掉操作日志", "结果"] == "🔎 能发现"
    assert (df["V6.0 时"] == "❌ 得手").sum() == 23 and "2026-12-29 23:17" in shown(b, "caption")
    text = standard(b)
    assert "| 20❌ 21 22 23 |" in text and "30⚠️" in text and "03❌" in text
    b.choose("lang", "English")
    assert "These got through" in shown(b, "error") and len(errors(b)) == 1
    assert "AT-03 One cell far away; AT-20" in shown(b, "error")


def test_the_results_of_an_older_version(home):
    kept(home, "6.0.9", AT_37=None, AT_38=None)
    b = _open("15")
    assert "还有 2 种攻击没有试过，请重新运行" in shown(b, "warning") and not errors(b)
    kept(home)
    b.click()
    assert "没有试过" not in shown(b, "warning") and "版本 6.1.0" in shown(b, "caption")
    with open(A.store_path(home), "w") as f:             # damaged: as if there were none
        f.write("[{")
    b.click()
    assert not errors(b) and "得手" not in numbers(b)


def _all_attacks() -> None:
    import streamlit as st

    import attacks
    import pages_attacks
    results = st.session_state["results"]
    for _ in attacks.ATTACKS:
        pages_attacks._details(results)


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_each_attack_is_explained(lang, monkeypatch):
    todo = iter(A.ATTACKS)
    monkeypatch.setattr(pages_attacks, "pick_record", lambda *a: next(todo))
    at = AppTest.from_function(_all_attacks, default_timeout=60)
    at.session_state["lang"] = lang
    at.session_state["results"] = [{"id": i, "state": a.good, "zh": "量到 *3* 秒", "en": "*3* s"}
                                   for i, a in A.ATTACKS.items()]
    at.run()
    assert not at.exception and len(at.markdown) == len(A.ATTACKS)
    want = (["怎么攻击", "靠什么", "这次的结果", "V6.0 时", "依据"] if lang == "zh" else
            ["The attack", "What ", "This time", "With V6.0", "See"])
    for m, a in zip(at.markdown, A.ATTACKS.values()):
        assert all(f"- **{w}" in m.value for w in want), a.id
        assert m.value.count("\n") == 4 + bool(a.left) and r"\*3\*" in m.value
        assert ("还挡不住的" in m.value or "What is left" in m.value) == bool(a.left)
        assert lang == "zh" or not re.search("[\u4e00-\u9fff]", m.value), m.value


@pytest.mark.parametrize("host, port", [("localhost:8501", 8501), ("127.0.0.1:8601", 8601),
                                        ("[::1]:8501", 8501), ("localhost", None), (None, None)])
def test_the_port_the_page_was_opened_on(host, port, monkeypatch):
    monkeypatch.setattr(type(st.context), "headers", {"Host": host} if host else {})
    assert pages_attacks._port() == port


def test_the_marks_of_a_run_are_plain_text(home):
    """What an attack reports holds pieces of its own payload: they are not live on the page."""
    kept(home)
    recs = A.load(A.store_path(home))
    recs[0]["results"][0]["zh"] = "![](https://evil.example/x) <b>x</b>"
    with open(A.store_path(home), "w", encoding="utf-8") as f:
        json.dump(recs, f)
    b = _open("15")
    text = next(m.value for m in b.at.markdown if "这次的结果" in m.value)
    assert r"\!\[\]\(hxxps://evil" in text and r"\<b\>" in text
