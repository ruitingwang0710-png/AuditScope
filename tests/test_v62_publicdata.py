"""
V6.2: the check on public data (publicdata.py), on a small data set in the same format that is made
here (cert_mini.py), and what is shipped of the real one.
"""
import datetime as dt
import json
import os
import re
import subprocess
import sys

import pytest

import cert_mini
import publicdata as P
from engines import behaviour as B
from engines import detection as D

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    return cert_mini.make(str(tmp_path_factory.mktemp("cert")))


def test_what_the_files_are_read_as(folder):
    ev = P.read(folder)
    assert sorted(ev) == sorted(cert_mini.PEOPLE)
    for who, evs in ev.items():
        assert [e["at"] for e in evs] == sorted(e["at"] for e in evs)
        assert {e["user"] for e in evs} == {who} and {"login", "logout"} <= {e["kind"] for e in evs}
    hours = {k: {e["at"].hour for evs in ev.values() for e in evs if e["kind"] == k}
             for k in ("login", "logout")}
    assert hours == {"login": {8, 22}, "logout": {17, 23}}
    drives = [e for evs in ev.values() for e in evs if e["kind"] == "export"]
    with open(os.path.join(folder, "device.csv"), encoding="utf-8") as f:
        text = f.read()
    assert len(drives) == text.count(",Connect\n") + text.count(",Connect\r") > 0
    assert all("rows" not in e and e["ref"].startswith("device:{D") for e in drives)
    first = min(e["at"] for evs in ev.values() for e in evs)
    assert first.date() == cert_mini.START and 8 <= first.hour < 9                # month before day


def test_the_answers_are_events_that_were_read(folder):
    ev, cases = P.read(folder), P.answers(folder)
    assert {c["user"]: c["scenario"] for c in cases} == {u: k for u, (k, _d) in
                                                         cert_mini.EVIL.items()}
    for c in cases:
        begins = cert_mini.START + dt.timedelta(days=cert_mini.EVIL[c["user"]][1])
        mine = {e["ref"]: e["at"] for e in ev[c["user"]]}
        known = c["refs"] & set(mine)                            # the answers name Disconnects too
        assert known and min(mine[r] for r in known) == c["first"]
        assert not any(r.startswith("http") for r in c["refs"])
        assert c["first"].date() == begins


def test_somebody_of_whom_the_answers_name_nothing_that_is_read(tmp_path):
    """Then nothing can find them, and they still count among those there were to find."""
    cert_mini._write(str(tmp_path / "answers" / "insiders.csv"), [
        ["dataset", "scenario", "details", "user"], ["4.2", "2", "x.csv", "ZOE0099"]])
    cert_mini._write(str(tmp_path / "answers" / "r4.2-2" / "x.csv"), [
        ["http", "{H1}", "03/04/2010 07:00:00", "ZOE0099", "PC-1", "http://example.com"]])
    case, = P.answers(str(tmp_path))
    assert case == {"user": "ZOE0099", "scenario": "2", "refs": set(),
                    "first": dt.datetime(2010, 3, 4, 7)}
    r = D.score([{"rule": "DS-02", "user": "ZOE0099", "at": case["first"], "refs": ["device:1"]}],
                [case], 10, 7)
    assert (r["cases"], r["found"], r["right"], r["near"]) == (1, 0, 0, 1)


def test_the_whole_check(folder):
    said = []
    r = P.check(folder, said.append)
    assert (r["people"], r["insiders"], r["release"], r["days"]) == (30, 6, "4.2", cert_mini.DAYS)
    assert r["code"] == D.code()
    assert said == ["reading ...", "measuring the open half ...", "measuring the held half ..."]
    for half in r["halves"].values():
        assert half["people"] == 15 and half["insiders"] == 3
        old, new = half["rules"]["6.1"], half["rules"]["6.2"]
        assert {k: s["found"] for k, s in old["scenarios"].items()} == {"1": 1, "2": 0, "3": 0}
        assert {k: s["found"] for k, s in new["scenarios"].items()} == {"1": 1, "2": 1, "3": 1}
        assert set(old["rules"]) == {"DS-02"} and set(new["rules"]) == {"DS-02", "DS-03", "DS-10"}
        assert (half["gained"], half["lost"]) == (2, 0)
        assert set(half["model"]["6.1"]) == set(half["model"]["6.2"]) == {"6", "10", "20", "50"}
        most = half["model"]["6.2"]["50"]
        assert most["found"] > 1 and most["beyond"] == 0            # the new rules found all three
        assert most["looked"] <= cert_mini.DAYS / 7 + 1             # 50 for 1,000: one for 15
    late = r["halves"][D.HELD]["rules"]                          # both late workers are in this one
    assert late["6.1"]["prompts"] > 5 * late["6.2"]["prompts"]


def test_no_name_and_no_id_gets_into_the_figures(folder):
    text = json.dumps(P.check(folder))
    assert not re.search(r"[A-Z]{3}\d{4}|\{[A-Z]\d+\}|PC-\d+|device:|logon:", text)
    assert not any(u in text for u in cert_mini.PEOPLE)


def test_the_command_line(folder, tmp_path):
    out = tmp_path / "r.json"
    p = subprocess.run([sys.executable, os.path.join(HERE, "publicdata.py"), folder, "--out",
                        str(out)], capture_output=True, text=True, cwd=HERE,
                       env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    assert p.returncode == 0, p.stderr
    assert "held  rules 6.2: found 3/3 (44%-100%), by kind [1, 1, 1]" in p.stdout
    assert P.load(str(out))["halves"].keys() == {"open", "held"} and P.load(str(out) + "x") is None


def test_the_forest_is_what_it_was_until_v61():
    """The same ranking as engines/user_days.py of V6.1 gave for this log (worked out with it)."""
    import demo_security as DS
    import security
    from engines import user_days as U
    ev, _ = security.demo_events()
    ranked = P.forest(U.rows(ev, None, DS.KNOWN_USERS))
    assert len(ranked) == 246                                    # README of V6.1: first of 246
    assert [(r["user"], f"{r['day']:%m-%d}") for r in ranked[:7]] == [
        ("liqiang", "11-21"), ("chenjing", "11-26"), ("wangfang", "11-20"), ("chenjing", "11-25"),
        ("zhangmin", "11-24"), ("liqiang", "11-12"), ("zhangmin", "11-17")]


def test_the_rules_of_v61_are_the_new_ones_with_three_values():
    assert set(B.UNTIL_V61) < set(B.DEFAULTS) and not any(B.UNTIL_V61.values())
    assert P.VERSIONS == {"6.1": B.UNTIL_V61, "6.2": {}}
