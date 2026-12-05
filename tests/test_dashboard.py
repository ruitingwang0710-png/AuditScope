import os

import pytest

import db
import pipeline
from engines.dashboard import (ATTENTION, DONE, HIGH, IN_PROGRESS, LOW, MEDIUM,
                               NOT_STARTED, activity_feed, build_dashboard,
                               misstatement_position, mus_results, open_items,
                               snapshot, coverage_category, workflow_stages)


def _demo(tmp_path, name="d.db"):
    path = str(tmp_path / name)
    pipeline.build_demo(path)
    c = db.connect(path)
    return c, pipeline.first_engagement_id(c)


def _stage(dash, name):
    return next(s for s in dash["stages"] if s["stage"] == name)


def _items(dash, area):
    return [i for i in dash["open_items"] if i["area"] == area]


# ----------------------------------------------------------------- empty / pure
def test_empty_engagement_points_to_import():
    dash = build_dashboard({"engagement": None})
    assert all(s["status"] == NOT_STARTED for s in dash["stages"])
    assert dash["progress"] == 0
    assert dash["open_items"] == [{"priority": HIGH, "area": "Import data",
                                   "item": "Next step: Receive the client's trial balances "
                                           "(or build the demo)", "page": "1",
                                   "item_zh": "下一步：接收客户科目余额表（或生成演示数据）"}]
    assert snapshot(dash)["current_stage"] == "Import data"


def test_coverage_category():
    assert coverage_category({"testing_status": "Tested", "reuse_status": "-"}) == "Covered"
    assert coverage_category({"testing_status": "Not tested",
                             "reuse_status": "Reusable"}) == "Covered"
    assert coverage_category({"testing_status": "Not tested",
                             "reuse_status": "Partially reusable"}) == IN_PROGRESS
    assert coverage_category({"testing_status": "In progress"}) == IN_PROGRESS
    assert coverage_category({"testing_status": "Not tested"}) == NOT_STARTED


def _mus_facts(audited):
    plan = {"entity_id": 1, "account_code": "REV", "sample_size": 2, "interval": 50_000,
            "te": 100_000, "confidence": 95}
    samples = [{"entity_id": 1, "account_code": "REV", "sample_type": "MUS",
                "transaction_hash": f"h{i}", "book_amount": 10_000, "audited_amount": a}
               for i, a in enumerate(audited)]
    return {"mus_plans": [plan], "samples": samples,
            "materiality": {"version_id": 1, "pm": 200_000, "te": 100_000, "sad": 10_000}}


def test_mus_awaiting_accepted_and_rejected():
    waiting = _mus_facts([10_000, None])
    assert mus_results(waiting["mus_plans"], waiting["samples"])[0]["evaluated"] is False
    assert any("awaiting audited amounts" in i["item"] for i in open_items(waiting))

    clean = _mus_facts([10_000, 10_000])      # no errors: UML = 3.0 x 50,000 = 150,000
    m = mus_results(clean["mus_plans"], clean["samples"])[0]
    assert m["evaluated"] and m["upper_misstatement_limit"] == 150_000
    assert m["accepted"] is False             # interval too wide for TE 100,000
    stage = next(s for s in workflow_stages(clean) if s["stage"] == "MUS evaluation")
    assert stage["status"] == ATTENTION
    assert any(i["priority"] == HIGH and "exceeds TE" in i["item"]
               for i in open_items(clean))

    clean["mus_plans"][0]["interval"] = 20_000          # UML 60,000 <= TE
    m = mus_results(clean["mus_plans"], clean["samples"])[0]
    assert m["accepted"] is True
    stage = next(s for s in workflow_stages(clean) if s["stage"] == "MUS evaluation")
    assert stage["status"] == DONE


def test_misstatement_position_against_te_and_pm():
    accounts = [{"entity_id": 1, "account_code": "REV", "account_type": "Revenue"},
                {"entity_id": 1, "account_code": "AR", "account_type": "Asset"},
                {"entity_id": 1, "account_code": "EXP", "account_type": "Expense"}]
    mat = {"version_id": 1, "pm": 200_000, "te": 120_000, "sad": 10_000}
    adj = [{"entity_id": 1, "account_code": "REV", "amount": -90_000},
           {"entity_id": 1, "account_code": "AR", "amount": -90_000},
           {"entity_id": 1, "account_code": "EXP", "amount": 40_000}]
    facts = {"accounts": accounts, "materiality": mat, "adjustments": adj}
    pos = misstatement_position(facts)
    assert pos["adjustments_pbt"] == -130_000 and pos["total"] == 130_000
    assert pos["share_of_pm"] == 0.65
    item = next(i for i in open_items(facts) if i["area"] == "Misstatements")
    assert item["priority"] == MEDIUM and "exceed TE" in item["item"]

    facts["adjustments"].append({"entity_id": 1, "account_code": "EXP", "amount": 80_000})
    item = next(i for i in open_items(facts) if i["area"] == "Misstatements")
    assert item["priority"] == HIGH and "exceed PM" in item["item"]


def test_activity_feed_newest_first_with_alert_names():
    facts = {
        "alerts": [{"alert_key": "k1", "alert_type": "DUPLICATE_INVOICE"}],
        "review_log": [{"changed_at": "2026-01-02 10:00:00", "object_type": "alert",
                        "object_key": "k1", "from_status": "Open",
                        "to_status": "Cleared", "note": "Credit note",
                        "changed_by": "S. Manager"}],
        "sampling_runs": [{"run_id": 2, "run_at": "2026-01-03 09:00:00",
                           "run_by": "R. Wang", "method": "Target + NSS",
                           "n_samples": 40},
                          {"run_id": 1, "run_at": "2026-01-01 09:00:00",
                           "run_by": "R. Wang", "method": "Target + NSS",
                           "n_samples": 1}],
        "materiality_versions": [{"version_id": 7, "created_at": "2026-01-01 08:00:00",
                                  "pm": 100_000, "reason_for_revision": None}],
    }
    feed = activity_feed(facts)
    assert [e["what"][:16] for e in feed] == ["Sampling run #2 ", "Alert DUPLICATE_",
                                             "Sampling run #1 ", "Materiality v1 s"]
    assert feed[1]["what"].endswith("Open -> Cleared - Credit note")
    assert feed[2]["what"].endswith("1 sample") and feed[3]["who"] == "-"
    assert len(activity_feed(facts, limit=2)) == 2


# ----------------------------------------------------------------- demo database
def test_demo_dashboard(tmp_path):
    c, eid = _demo(tmp_path)
    dash = pipeline.dashboard(c, eid)
    assert [s["stage"] for s in dash["stages"]] == [
        "Import data", "Materiality", "Scoping", "Red flags", "Alert review",
        "Fuzzy matching", "Sampling", "Testing"]
    for name in ("Import data", "Materiality", "Scoping", "Red flags", "Sampling"):
        assert _stage(dash, name)["status"] == DONE, name
    assert _stage(dash, "Alert review")["status"] == NOT_STARTED
    assert _stage(dash, "Testing")["status"] == IN_PROGRESS
    assert 0.5 < dash["progress"] < 0.8

    n_alerts = len(db.read_alerts(c, eid))
    n_high = sum(a["severity"] == "High" for a in db.read_alerts(c, eid))
    assert dash["counts"]["alerts"] == n_alerts
    assert dash["open_items"][0] == {
        "priority": HIGH, "area": "Red flags", "page": "10.2",
        "item": f"{n_high} high-severity alerts still open or under review",
        "item_zh": f"{n_high} 条高风险提示仍未处理或在复核中"}
    prios = [i["priority"] for i in dash["open_items"]]
    assert prios == sorted(prios, key=[HIGH, MEDIUM, LOW].index)

    acc = db.read_table(c, "accounts")
    assert len(dash["account_coverage"]) == int((acc["testing_required"] == 1).sum())
    assert sum(r["samples"] for r in dash["account_coverage"]) == dash["counts"]["samples"]
    assert all(0 <= r["coverage"] <= 1 for r in dash["account_coverage"])
    assert sum(r["share"] for r in dash["scope_coverage"]) == pytest.approx(1)
    assert sum(r["count"] for r in dash["alert_matrix"]) == n_alerts
    assert dash["activity"][0]["what"].startswith("Sampling run #1")


def test_dashboard_text_in_both_languages(tmp_path):
    """V4.1: every stage detail and open item carries Chinese beside the English."""
    import re
    c, eid = _demo(tmp_path)
    dash = pipeline.dashboard(c, eid)
    han = re.compile(r"[\u4e00-\u9fff]")
    assert dash["stages"] and dash["open_items"]
    for s in dash["stages"]:
        assert han.search(s["detail_zh"]) and not han.search(s["detail"]), s
    for i in dash["open_items"]:
        assert han.search(i["item_zh"]) and not han.search(i["item"]), i
    sampling = _stage(dash, "Sampling")["detail_zh"]
    assert "个样本" in sampling and "特定项目" in sampling


def test_review_progress_moves_the_stage(tmp_path):
    c, eid = _demo(tmp_path)
    alerts = db.read_alerts(c, eid)
    db.set_alert_review(c, eid, alerts[0]["alert_key"], "Under review", None, "A")
    assert _stage(pipeline.dashboard(c, eid), "Alert review")["status"] == IN_PROGRESS
    for a in alerts:
        db.set_alert_review(c, eid, a["alert_key"], "Escalated" if a is alerts[0]
                            else "Cleared", "Explained", "S. Manager")
    dash = pipeline.dashboard(c, eid)
    assert _stage(dash, "Alert review")["status"] == DONE
    red = _items(dash, "Red flags")
    assert [i["priority"] for i in red] == [MEDIUM]
    assert red[0]["item"].startswith("1 escalated alert need")
    assert dash["activity"][0]["who"] == "S. Manager"


def test_new_materiality_version_makes_sampling_stale(tmp_path):
    c, eid = _demo(tmp_path)
    db.add_adjustments(c, eid, [{"entity_id": 101, "account_code": "REV4000",
                                 "amount": -400_000, "description": "Cut-off"}])
    dash = pipeline.dashboard(c, eid)
    assert _stage(dash, "Scoping")["status"] == ATTENTION
    assert "re-scope" in _items(dash, "Scoping")[0]["item"]

    pipeline.run_rescope(c, eid, by="R. Wang")
    dash = pipeline.dashboard(c, eid)
    assert _stage(dash, "Scoping")["status"] == DONE
    assert _stage(dash, "Materiality")["detail"].startswith("v3 active")
    assert _stage(dash, "Sampling")["status"] == ATTENTION
    assert any("v2; v3 is now active" in i["item"] for i in _items(dash, "Sampling"))
    assert dash["position"]["adjustments_pbt"] == -400_000

    act = db.active_materiality(c, eid)
    pipeline.run_sampling(c, eid, act["te"], run_by="R. Wang")
    dash = pipeline.dashboard(c, eid)
    assert _stage(dash, "Sampling")["status"] == DONE
    assert not _items(dash, "Sampling")


def test_red_flags_rerun_after_sampling_is_flagged(tmp_path):
    c, eid = _demo(tmp_path)
    c.execute("UPDATE alerts SET created_at=datetime('now', '+1 minute')")
    c.commit()
    dash = pipeline.dashboard(c, eid)
    assert _stage(dash, "Sampling")["status"] == ATTENTION
    assert _items(dash, "Sampling")[0]["item"].startswith(
        "Red flags were re-run after the last sampling run")


def test_fuzzy_decisions_count(tmp_path):
    c, eid = _demo(tmp_path)
    fz = pipeline.dashboard_facts(c, eid)["fuzzy"]
    assert fz["candidates"] >= 1 and fz["undecided"] == fz["candidates"]
    from engines import find_candidates
    cand = find_candidates(db.read_table(c, "transactions").to_dict("records"))[0]
    db.set_transaction_link(c, eid, cand, "Confirmed", "Same sale", "S. Manager")
    fz = pipeline.dashboard_facts(c, eid)["fuzzy"]
    assert fz["confirmed"] == 1 and fz["undecided"] == fz["candidates"] - 1


def test_portfolio_rows(tmp_path):
    c, _ = _demo(tmp_path, "a.db")
    c.close()
    empty = str(tmp_path / "b.db")
    db.init_db(empty)
    rows = pipeline.portfolio([
        ({"eng_key": 1, "name": "ABC FY2025", "status": "Active"}, str(tmp_path / "a.db")),
        ({"eng_key": 2, "name": "New", "status": "Active"}, empty),
        ({"eng_key": 3, "name": "Gone", "status": "Active"}, str(tmp_path / "x.db")),
    ])
    assert rows[0]["group"] == "ABC Holdings Ltd" and rows[0]["current_stage"] == "Alert review"
    assert rows[0]["high_items"] >= 1 and 0 < rows[0]["progress"] < 1
    assert rows[1]["current_stage"] == "Import data" and rows[1]["progress"] == 0
    assert rows[2]["current_stage"] == "No database file"
    assert not os.path.exists(tmp_path / "x.db")
