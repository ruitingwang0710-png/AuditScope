from engines import (assess_reuse, assess_samples, normalize_assertion,
                     required_assertions, requirements_from_rows, reuse_summary,
                     own_testing_status)

H = "TXN-AAAA"


def _t(account, assertion, result="Pass", h=H):
    return {"transaction_hash": h, "tested_account": account,
            "assertion": assertion, "test_result": result}


REV_TESTS = [_t("REV4000", a) for a in ("Occurrence", "Accuracy", "Cutoff")]


def test_design_doc_example_is_partially_reusable():
    # Revenue tested Occurrence/Accuracy/Cutoff; AR needs Existence/Valuation/Accuracy/Rights
    r = assess_reuse(REV_TESTS, "AR1200", "Asset")
    assert r["reuse_status"] == "Partially reusable"
    assert r["covered"] == ["Accuracy"]
    assert r["missing"] == ["Existence", "Valuation", "Rights"]
    assert "perform only Existence, Valuation, Rights" in r["reuse_reason"]


def test_fully_covered_is_reusable():
    tests = [_t("REV4000", a) for a in ("Existence", "Valuation", "Accuracy", "Rights")]
    assert assess_reuse(tests, "AR1200", "Asset")["reuse_status"] == "Reusable"


def test_no_overlap_is_not_reusable():
    tests = [_t("REV4000", "Occurrence"), _t("REV4000", "Cutoff")]
    r = assess_reuse(tests, "AR1200", "Asset")
    assert r["reuse_status"] == "Not reusable" and r["covered"] == []


def test_no_prior_evidence():
    assert assess_reuse([], "AR1200", "Asset")["reuse_status"] == "-"


def test_same_account_evidence_is_not_reuse():
    # tests under the sample's own account are its own testing, not reuse
    tests = [_t("AR1200", "Existence")]
    assert assess_reuse(tests, "AR1200", "Asset")["reuse_status"] == "-"


def test_exception_is_not_reused_and_flagged():
    tests = [_t("REV4000", "Accuracy", "Exception"), _t("REV4000", "Existence")]
    r = assess_reuse(tests, "AR1200", "Asset")
    assert "Accuracy" not in r["covered"]
    assert r["exceptions"] == ["Accuracy"]
    assert "EXCEPTION" in r["reuse_reason"]


def test_assertion_names_normalised():
    assert normalize_assertion("cut-off") == "Cutoff"
    assert normalize_assertion(" ACCURACY ") == "Accuracy"
    r = assess_reuse([_t("REV4000", "accuracy")], "AR1200", "Asset")
    assert r["covered"] == ["Accuracy"]


def test_requirements_from_table_rows():
    rows = [{"account_type": "Asset", "assertion": "Existence", "is_required": 1},
            {"account_type": "Asset", "assertion": "Rights", "is_required": 0}]
    reqs = requirements_from_rows(rows)
    assert reqs == {"Asset": ["Existence"]}
    assert required_assertions("Asset", reqs) == ["Existence"]


def test_testing_status():
    assert own_testing_status([], "Expense") == "Not tested"
    assert own_testing_status([_t("EXP6000", "Occurrence")], "Expense") == "In progress"
    full = [_t("EXP6000", a) for a in ("Occurrence", "Accuracy", "Cutoff")]
    assert own_testing_status(full, "Expense") == "Tested"


def test_assess_samples_and_summary():
    samples = [
        {"sample_id": 1, "entity_id": 101, "account_code": "REV4000", "transaction_hash": H},
        {"sample_id": 2, "entity_id": 101, "account_code": "AR1200", "transaction_hash": H},
        {"sample_id": 3, "entity_id": 101, "account_code": "AR1200", "transaction_hash": "TXN-B"},
    ]
    types = {(101, "REV4000"): "Revenue", (101, "AR1200"): "Asset"}
    out = assess_samples(samples, REV_TESTS, types)
    by_id = {s["sample_id"]: s for s in out}
    assert by_id[1]["testing_status"] == "In progress"     # 3 of 4 revenue assertions
    assert by_id[1]["reuse_status"] == "-"
    assert by_id[2]["reuse_status"] == "Partially reusable"
    assert by_id[2]["assertions_to_perform"] == "Existence, Valuation, Rights"
    assert by_id[3]["reuse_status"] == "-"

    summ = reuse_summary(out, types, minutes_per_sample=20)
    assert summ["partially_reusable"] == 1 and summ["reusable"] == 0
    assert summ["equivalent_samples_saved"] == 0.25          # 1 of 4 AR assertions
    assert summ["estimated_minutes_saved"] == 5.0
