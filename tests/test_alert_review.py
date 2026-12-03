import pytest

import db
import pipeline
from engines import (alerts_for_sampling, detect_red_flags, merge_reviews,
                     review_summary)
from engines.alert_review import validate_review
from engines.red_flags import make_alert_key


def test_clearing_needs_rationale_and_reviewer():
    with pytest.raises(ValueError):
        validate_review("Open", "Cleared", "", "S. Manager")
    with pytest.raises(ValueError):
        validate_review("Open", "Escalated", "needs follow-up", "")
    with pytest.raises(ValueError):
        validate_review("Open", "Open", None, None)
    validate_review("Open", "Under review", None, None)          # no note needed
    validate_review("Cleared", "Open", None, None)               # re-open allowed


def test_alert_key_is_stable_across_amount_changes():
    t = {"entity_id": 1, "invoice_number": "X", "counterparty_id": "S",
         "transaction_date": "2026-01-01", "amount": 100.0}
    a1 = detect_red_flags([t, {**t, "amount": 200.0}])
    a2 = detect_red_flags([t, {**t, "amount": 200.0}])
    assert [a["alert_key"] for a in a1] == [a["alert_key"] for a in a2]
    assert make_alert_key("R", "h1") != make_alert_key("R", "h2")


def test_cleared_alerts_stop_driving_sampling():
    alerts = [{"alert_key": "K1", "transaction_hash": "H1", "alert_type": "A",
               "alert_score": 85, "severity": "High"},
              {"alert_key": "K2", "transaction_hash": "H2", "alert_type": "A",
               "alert_score": 85, "severity": "High"}]
    reviews = {"K1": {"status": "Cleared"}, "K2": {"status": "Escalated"}}
    kept = alerts_for_sampling(alerts, reviews)
    assert [a["alert_key"] for a in kept] == ["K2"]
    merged = merge_reviews(alerts, {})
    assert {a["review_status"] for a in merged} == {"Open"}
    s = review_summary(alerts, reviews)
    assert s["Cleared"] == 1 and s["Escalated"] == 1 and s["Outstanding"] == 0


def test_review_survives_redetection_and_is_logged(tmp_path):
    path = str(tmp_path / "r.db")
    pipeline.build_demo(path)
    c = db.connect(path)
    eid = pipeline.first_engagement_id(c)
    key = db.read_alerts(c, eid)[0]["alert_key"]
    db.set_alert_review(c, eid, key, "Under review", None, "J. Auditor")
    db.set_alert_review(c, eid, key, "Cleared", "Explained by credit note", "S. Manager")
    with pytest.raises(ValueError):
        db.set_alert_review(c, eid, key, "Escalated", "", "S. Manager")
    pipeline.run_red_flags(c, eid)                       # re-run detection
    assert db.read_alert_reviews(c, eid)[key]["status"] == "Cleared"
    log = db.read_review_log(c, eid)
    assert list(log["to_status"]) == ["Under review", "Cleared"]
    assert log.iloc[0]["from_status"] == "Open"


def test_clearing_removes_red_flag_target_pick(tmp_path):
    path = str(tmp_path / "s.db")
    pipeline.build_demo(path)
    c = db.connect(path)
    eid = pipeline.first_engagement_id(c)
    te = db.active_materiality(c, eid)["te"]
    rf = [a for a in db.read_alerts(c, eid) if a["alert_type"] == "DUPLICATE_BANK_REF"]
    assert rf
    h = rf[0]["transaction_hash"]

    def reason():
        s = db.read_table(c, "samples")
        return " ".join(s.loc[s["transaction_hash"] == h, "selection_reason"])

    assert "DUPLICATE_BANK_REF" in reason()
    for a in rf:
        if a["transaction_hash"] == h:
            db.set_alert_review(c, eid, a["alert_key"], "Cleared",
                                "Bank statement shows two receipts", "S. Manager")
    pipeline.run_sampling(c, eid, te)
    assert "DUPLICATE_BANK_REF" not in reason()
