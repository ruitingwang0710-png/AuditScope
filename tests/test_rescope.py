import os

import pandas as pd
import pytest

import db
import pipeline
from engines import apply_adjustments, benchmark_delta, compare_scopes

COMPS = [{"entity_id": 1, "entity_name": "A", "revenue": 1000.0, "pbt": 100.0}]
ACCTS = [{"entity_id": 1, "account_code": "REV", "account_type": "Revenue",
          "balance": 1000.0, "movement": 1000.0},
         {"entity_id": 1, "account_code": "EXP", "account_type": "Expense",
          "balance": 900.0, "movement": 900.0},
         {"entity_id": 1, "account_code": "AR", "account_type": "Asset",
          "balance": 300.0, "movement": 50.0}]


def test_apply_adjustments_effects_by_type():
    adj = [{"entity_id": 1, "account_code": "REV", "amount": 50},
           {"entity_id": 1, "account_code": "AR", "amount": 50},
           {"entity_id": 1, "account_code": "EXP", "amount": 20}]
    comps, accts = apply_adjustments(COMPS, ACCTS, adj)
    assert comps[0]["revenue"] == 1050 and comps[0]["pbt"] == 130   # +50 -20
    assert comps[0]["pbt_unadjusted"] == 100 and comps[0]["pbt_adjustment"] == 30
    by = {a["account_code"]: a for a in accts}
    assert by["AR"]["balance"] == 350 and by["AR"]["movement"] == 100
    assert by["EXP"]["adjustment_total"] == 20


def test_account_type_given_for_account_outside_tb():
    adj = [{"entity_id": 1, "account_code": "NEWREV", "account_type": "Revenue",
            "amount": 10}]
    comps, _ = apply_adjustments(COMPS, ACCTS, adj)
    assert comps[0]["pbt"] == 110
    assert benchmark_delta(adj, ACCTS, "PBT") == 10
    assert benchmark_delta(adj, ACCTS, "Assets") == 0


def test_compare_scopes_lists_only_changes():
    before = [{"entity_id": 1, "entity_name": "A", "scope_decision": "Analytical Review"}]
    after = [{"entity_id": 1, "entity_name": "A", "scope_decision": "Specific Scope",
              "scope_reason": "r"}]
    ch = compare_scopes(before, after, [], [])
    assert ch == [{"level": "Component", "entity_id": 1, "item": "A",
                   "before": "Analytical Review", "after": "Specific Scope",
                   "reason": "r"}]
    assert compare_scopes(before, before, [], []) == []


def _demo_with_adjustments(tmp_path):
    path = str(tmp_path / "a.db")
    pipeline.build_demo(path)
    c = db.connect(path)
    eid = pipeline.first_engagement_id(c)
    db.add_adjustments(c, eid, pd.read_csv(os.path.join(
        pipeline.TEMPLATE_DIR, "audit_adjustments.csv")).to_dict("records"))
    return c, eid


def test_rescope_demo_changes_materiality_and_scope(tmp_path):
    c, eid = _demo_with_adjustments(tmp_path)
    r = pipeline.run_rescope(c, eid, by="S. Manager")
    assert r["benchmark_delta"] == -1_200_000
    assert r["old"]["pm"] == 195_000 and r["new"]["pm"] == 135_000
    items = {(ch["level"], ch["item"]): (ch["before"], ch["after"]) for ch in r["changes"]}
    assert items[("Component", "ABC Support Co (AU)")] == ("Analytical Review",
                                                           "Specific Scope")
    assert items[("Account", "Income Tax Payable (TAX2300)")] == ("Specific",
                                                                 "Target + NSS")
    assert r["resample_recommended"]
    log = db.read_review_log(c, eid)
    assert (log["object_type"] == "scope").sum() == len(r["changes"])


def test_rescope_twice_does_not_move_benchmark_twice(tmp_path):
    c, eid = _demo_with_adjustments(tmp_path)
    pipeline.run_rescope(c, eid)
    r2 = pipeline.run_rescope(c, eid)
    assert r2["benchmark_delta"] == 0 and r2["new"]["pm"] == 135_000
    assert r2["changes"] == []
    applied = db.read_adjustments(c, eid)
    assert applied["applied_in_version"].notna().all()
    with pytest.raises(ValueError):
        db.delete_adjustment(c, eid, int(applied.iloc[0]["adjustment_id"]))


def test_rescope_without_adjustments_is_refused(tmp_path):
    path = str(tmp_path / "n.db")
    pipeline.build_demo(path)
    c = db.connect(path)
    with pytest.raises(ValueError):
        pipeline.run_rescope(c, pipeline.first_engagement_id(c))
