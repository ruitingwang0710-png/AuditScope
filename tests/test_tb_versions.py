"""Differences between two trial-balance versions."""
from engines import tb_versions


def _ln(code, closing, name=None, aux=None, parent=None):
    return {"account_code": code, "account_name": name or code, "auxiliary": aux,
            "closing_net": closing, "opening_net": 0.0, "parent_code": parent}


def test_added_removed_renamed_and_changed_accounts():
    old = [_ln("1002", 100, "银行存款"), _ln("6001", -500, "主营业务收入"),
           _ln("1122", 10, aux="客户A"), _ln("2241", -5, "其他应付款")]
    new = [_ln("1002", 100, "银行存款"), _ln("6001", -350, "主营业务收入"),
           _ln("1122", 10, aux="客户A"), _ln("2241", -5, "其他应付款-往来"),
           _ln("6301", -250, "营业外收入")]
    d = tb_versions.diff(old, new)
    assert [x["account_code"] for x in d["added"]] == ["6301"]
    assert d["removed"] == []
    assert d["renamed"] == [{"account_code": "2241", "auxiliary": "",
                             "old_name": "其他应付款", "new_name": "其他应付款-往来"}]
    assert [(x["account_code"], x["deltas"]["closing_net"]["change"]) for x in d["changed"]] \
        == [("6001", 150)]
    assert d["summary"] == {"added": 1, "removed": 0, "renamed": 1, "changed": 1,
                            "unchanged": 3}


def test_auxiliary_rows_are_compared_separately():
    old = [_ln("1122", 10, aux="客户A"), _ln("1122", 20, aux="客户B")]
    new = [_ln("1122", 10, aux="客户A")]
    d = tb_versions.diff(old, new)
    assert [(x["account_code"], x["auxiliary"]) for x in d["removed"]] == [("1122", "客户B")]


def test_structure_change_when_a_field_disappears():
    old = [dict(_ln("1002", 1), period_debit=5.0)]
    new = [_ln("1002", 1)]
    d = tb_versions.diff(old, new)
    assert d["structure"] == [{"field": "period_debit", "old": True, "new": False}]


def test_changed_rows_flatten_for_display():
    d = tb_versions.diff([_ln("1002", 1)], [_ln("1002", 2), _ln("1003", 3)])
    rows = tb_versions.changed_rows(d)
    assert {r["account_code"] for r in rows} == {"1002", "1003"}
