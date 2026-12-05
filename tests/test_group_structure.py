"""Legal entities, consolidation-scope prompts, components and aggregation."""
from engines import group_structure as gs

PARENT = {"entity_name": "母公司", "is_parent": 1, "client_in_scope": "是",
          "functional_currency": "CNY"}


def _sub(name, pct, **kw):
    d = {"entity_name": name, "parent_name": "母公司", "direct_pct": pct, "voting_pct": pct,
         "client_in_scope": "是", "functional_currency": "CNY"}
    d.update(kw)
    return d


def test_no_fifty_percent_rule_only_prompts_for_control_basis():
    issues = gs.validate_entities([PARENT, _sub("数字服务", 49)])
    msg = [i for i in issues if i["entity"] == "数字服务"]
    assert any("控制依据" in i["message"] and i["severity"] == "Info" for i in msg)
    assert not any(i["severity"] == "Error" for i in issues)
    # once the basis is recorded the prompt goes away; nothing is decided for the auditor
    issues = gs.validate_entities([PARENT, _sub("数字服务", 49, control_basis="董事会多数席位",
                                                auditor_scope_view="纳入")])
    assert not [i for i in issues if i["entity"] == "数字服务"]


def test_structural_errors():
    issues = gs.validate_entities([PARENT, _sub("A", 120), _sub("A", 60),
                                   {"entity_name": "B", "parent_name": "C"},
                                   {"entity_name": "C", "parent_name": "B"}])
    msgs = {(i["entity"], i["message"]) for i in issues if i["severity"] == "Error"}
    assert ("A", "公司名称重复") in msgs
    assert any("0-100" in m for _, m in msgs)
    assert ("B", "股权关系存在循环") in msgs


def test_uscc_format_is_checked():
    assert gs.USCC_RE.match("91310115MA1K4C2X3B")
    issues = gs.validate_entities([dict(PARENT, uscc="12345")])
    assert any("统一社会信用代码" in i["message"] for i in issues)


def test_effective_ownership_follows_the_chain():
    own = gs.effective_ownership([PARENT, _sub("子", 80),
                                  {"entity_name": "孙", "parent_name": "子", "direct_pct": 50}])
    assert own == {"母公司": 100.0, "子": 80.0, "孙": 40.0}


def test_components_are_suggestions_and_exclude_unconsolidated_entities():
    comps = gs.suggest_components([PARENT, _sub("子", 100),
                                   _sub("联营", 30, client_in_scope="否")])
    assert [c["entity_names"] for c in comps] == [["母公司"], ["子"]]
    assert all(c["status"] == "建议" for c in comps)


LINES = {"母公司": [{"statement": "IS", "line": "营业收入", "order": 601, "amount": 100.0}],
         "子": [{"statement": "IS", "line": "营业收入", "order": 601, "amount": 50.0}],
         "香港": [{"statement": "IS", "line": "营业收入", "order": 601, "amount": 999.0}]}
META = {"母公司": PARENT, "子": _sub("子", 100), "香港": _sub("香港", 100,
                                                          functional_currency="HKD"),
        "新设": _sub("新设", 100)}


def test_aggregation_is_labelled_pre_elimination():
    agg = gs.aggregate(LINES, META, {"制造板块": ["母公司", "子"]})
    assert agg["rows"] == [{"group": "制造板块", "statement": "IS", "line": "营业收入",
                            "order": 601, "amount": 150.0}]
    assert agg["basis"].startswith("抵销前汇总")
    assert agg["complete"] is False


def test_foreign_currency_entity_is_flagged():
    agg = gs.aggregate(LINES, META)
    assert not any(r["group"] == "香港" for r in agg["rows"])
    flags = {f["entity"]: f["message"] for f in agg["flags"]}
    assert "尚未折算" in flags["香港"]
    assert "尚未导入科目余额表" in flags["新设"]


def test_entities_outside_consolidation_are_not_summed_or_chased():
    meta = {"母公司": PARENT, "联营": _sub("联营", 30, client_in_scope="否"),
            "未提供": _sub("未提供", 30, client_in_scope="否")}
    lines = {"母公司": LINES["母公司"],
             "联营": [{"statement": "IS", "line": "营业收入", "order": 601, "amount": 70.0}]}
    agg = gs.aggregate(lines, meta)
    assert [r["group"] for r in agg["rows"]] == ["母公司"]
    flags = {f["entity"]: f["message"] for f in agg["flags"]}
    assert flags == {"联营": "不在合并范围内，未计入汇总"}       # nothing asked of 未提供
    assert agg["complete"] is True
    # the auditor's view overrides the client's list
    assert gs.in_consolidation(_sub("x", 49, client_in_scope="否", auditor_scope_view="纳入"))
