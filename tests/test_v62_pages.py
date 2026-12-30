"""
V6.2 on the pages: the check on public data, the new parameters, what a confirmed case does to an
imported log, the model's explanation, and an engagement that was archived, looked at and restored.
"""
import datetime as dt
import json
import re

import pytest

import pages_publicdata
import pages_security
import publicdata as P
import screen
import security
import security_cases as SC
from engines import behaviour as B
from engines import detection as D
from engines import user_days as U
from registry import Registry
from test_v561_choices import _open
from test_v562_once import field, press, upload
from test_v57_access_pages import says


def _tiles(b) -> dict[str, tuple[str, str]]:
    return {m.label: (m.value, m.delta) for m in b.at.metric}


# ------------------------------------------------------------------ the check on public data
def test_the_figures_that_come_with_the_program():
    r = P.load()
    assert (r["people"], r["insiders"], r["days"], r["release"]) == (1000, 70, 501, "4.2")
    for h in r["halves"].values():
        assert h["people"] == 500 and h["insiders"] == 35
        for x in h["rules"].values():
            assert sum(k["prompts"] for k in x["rules"].values()) == x["prompts"]
            assert sum(k["found"] for k in x["scenarios"].values()) == x["found"]
            assert sum(k["right"] for k in x["rules"].values()) == x["right"]
            assert x["right"] + x["around"] <= x["prompts"] and x["near"] <= 35 - x["found"]
        assert h["rules"]["6.2"]["found"] - h["rules"]["6.1"]["found"] == h["gained"] - h["lost"]
    closed = r["halves"][D.HELD]["rules"]                        # what the documents say
    assert [(x["found"], x["prompts"], x["right"]) for x in closed.values()] == [
        (15, 1359, 42), (30, 249, 96)]


def test_nobody_of_the_data_set_is_named():
    """Its terms allow figures, not the data."""
    with open(P.RESULT, encoding="utf-8") as f:
        text = f.read()
    assert not re.search(r"[A-Z]{3}\d{4}|\{[A-Z0-9-]+\}|PC-\d+|@", text) and len(text) < 8000


@pytest.mark.parametrize("lang, tiles, words", [
    ("zh", {"找到的作案者": ("30 / 35", "V6.1：15 / 35"), "每千人每周提示": ("7.0", "V6.1：38.0"),
            "提示正确率": ("38.6%", "V6.1：3.1%"), "作案到提示（中位数）": ("当天", "V6.1：1 天")},
     ["它也是模拟数据", "正确率约为 6%", "漏掉了 5 人", "有 1 人旧规则能提示、新规则漏掉", "CC BY 4.0"]),
    ("en", {"Insiders found": ("30 / 35", "V6.1: 15 / 35"),
            "Prompts a week per 1,000 people": ("7.0", "V6.1: 38.0"),
            "Prompts that are right": ("38.6%", "V6.1: 3.1%"),
            "Harm to prompt (median)": ("same day", "V6.1: 1 day(s)")},
     ["It is simulated, too", "about 6%", "5 people were missed", "CC BY 4.0"])])
def test_the_page_shows_them(home, lang, tiles, words):
    b = _open("15", lang)
    got = _tiles(b)
    assert {k: got[k] for k in tiles} == tiles
    assert all(says(b, w) for w in words)
    source = next(str(m.value) for m in b.at.markdown if pages_publicdata.SOURCE in str(m.value))
    assert screen.tame(source) == source                # the link still leads to the data set
    table = next(d.value for d in b.at.dataframe
                 if any("V6.1" in str(c) and "Forest" not in str(c) for c in d.value.columns))
    row = table.iloc[0].tolist()
    assert "13 / 35" in row[1] and "31 / 35" in row[2] and "15 / 35" in row[3]
    assert "30 / 35" in row[4] and "71%–94%" in row[4]
    assert not any("改动过" in w.value or "were changed after" in w.value for w in b.at.warning)


def test_figures_of_other_rules_are_called_so(home, monkeypatch):
    r = json.loads(json.dumps(P.load()))
    r["halves"][D.HELD]["lost"] = 0
    monkeypatch.setattr(pages_publicdata.P, "load", lambda: {**r, "code": "00000000", "around": 45})
    b = _open("15")
    assert says(b, "作案前 45 天以后") and says(b, "作案前后 45 天内")     # as they were worked out
    assert any("在这次检验之后改动过" in w.value for w in b.at.warning)
    assert not says(b, "旧规则能提示、新规则漏掉")
    monkeypatch.setattr(pages_publicdata.P, "load", lambda: None)
    b.click()
    assert any("没有检验结果" in x.value for x in b.at.info)


# ------------------------------------------------------------------ parameters
def test_every_parameter_that_can_be_tried_has_a_name_and_a_rule():
    assert set(security.SWEEPS) == set(security.SWEEP_RULE) <= set(B.DEFAULTS)
    assert set(security.SWEEPS) <= set(pages_security.PARAM_NAMES)
    for k in B.UNTIL_V61:
        assert B.DEFAULTS[k] in security.SWEEPS[k] and 0 in security.SWEEPS[k]


def _nights(n: int) -> list[dict]:
    return [{"at": dt.datetime(2026, 3, 2 + k, 23), "user": "li", "kind": "export", "rows": 100,
             "ref": k, "engagement": 1, "member": True} for k in range(n)]


def test_the_new_parameters_are_saved_and_used(home, monkeypatch):
    monkeypatch.setattr(security, "workspace_events", lambda _reg, _st: _nights(9))
    reg = Registry(home)
    b = _open("15")
    assert says(b, "其中 4 个夜晚与平时相当") or any(
        "其中 4 个夜晚与平时相当" in str(d.value.values) for d in b.at.dataframe)
    assert len(security.workspace_prompts(reg, reg.security_settings())["flags"]) == 5
    for text, value in (("DS-02 几个夜晚算习惯", 0), ("DS-03 没有行数时的最少次数", 8),
                        ("DS-10 此前没有导出的天数", 40)):
        field(b, text).set_value(value)
    press(b, "保存参数")
    assert reg.security_settings()["rule_params"] == {
        "night_habit": 0, "export_min_count": 8, "first_export_days": 40}
    assert len(security.workspace_prompts(reg, reg.security_settings())["flags"]) == 9


# ------------------------------------------------------------------ cases and habits
def test_a_confirmed_case_judges_an_imported_log_anew(home):
    log = "time,user,event,rows\n" + "".join(                     # half a second past the hour
        f"{e['at']:%Y-%m-%d %H:%M:%S}.500,li,export,100\n" for e in _nights(9))
    b = _open("15")
    b.choose("ds_source", b.option("ds_source", "导入"))
    upload(b, "日志文件（CSV / Excel）", ("copies.csv", log.encode()))
    b.click()

    def kept(what: str):
        return b.at.session_state["ds_log"]["kept"][what][1]

    def nights() -> list[dict]:
        return sorted(kept("res")["flags"], key=lambda f: f["at"])

    def trial(value: int) -> tuple[int, int]:
        field(b, "DS-02 几个夜晚算习惯").set_value(value)
        press(b, "回测这些参数")
        return kept("trial")["now"], kept("trial")["then"]
    assert len(nights()) == 5 and trial(3) == (5, 3)
    b.choose("ds_sweep", "DS-02 几个夜晚算习惯")
    table = next(d.value for d in b.at.dataframe if "取值" in d.value.columns)
    assert table["取值"].tolist() == ["0（不使用）", "3", "5（当前）", "8", "15"]
    assert table["提示数"].tolist() == [9, 3, 5, 8, 9]
    reg = Registry(home)
    reg.create_user("other", "Other", "Admin", "only-for-this-test")
    st_ = reg.security_settings()
    SC.decide(reg, nights()[0], "confirmed", "带走了资料", "other", st_, "收回权限", "lead",
              dt.date(2030, 1, 10))
    b.click()
    assert len(nights()) == 6                                      # and so are the trials of it
    assert [x["prompts"] for x in kept("sweep")] == [9, 4, 6, 9, 9]
    assert trial(3) == (6, 4) and trial(4) == (6, 5)
    assert [x["lost_false"] for x in kept("sweep")] == [0] * 5
    SC.decide(reg, nights()[4], "false_alarm", "加班，经理知道", "other", st_)
    b.click()
    assert [x["lost_false"] for x in kept("sweep")] == [0, 1, 0, 0, 0]     # what was decided counts


# ------------------------------------------------------------------ the model
def test_the_model_says_how_it_ranks(home):
    b = _open("15")
    b.choose("ds_source", b.option("ds_source", "演示"))
    press(b, "运行模型")
    assert says(b, "共 206 个用户日，建议先看 6 个；其中 3 个规则没有提示")
    assert says(b, "且每周不超过 5 个。每人最初 5 个有操作的日子没有以往可比，不评分（共 40 个）")
    assert not says(b, "模型（Isolation Forest）把每个人")
    table = next(d.value for d in b.at.dataframe if "异常分" in d.value.columns)
    assert table.iloc[0].tolist()[1:3] == ["liqiang", "2026-11-21"]
    assert "34（以往 27 个活动日中最高 3）" in table.iloc[0]["原因"]
    assert U.DEFAULTS["per_week"] == 5


# ------------------------------------------------------------------ archived and restored
@pytest.mark.parametrize("page", ["0", "15"])
def test_an_engagement_that_was_archived_looked_at_and_restored(home, page):
    """Up to V6.1 both pages ended in an error from then on (KeyError in DS-05)."""
    reg = Registry(home)
    reg.set_engagement_status(1, "Archived", "lead")
    reg.log("lead", "view", "项目概览", eng_key=1)
    reg.set_engagement_status(1, "Active", "lead")
    b = _open(page)
    assert b.at.title[0].value.startswith(page + " ") and not b.at.error
    assert security.workspace_prompts(reg, reg.security_settings())["flags"]
