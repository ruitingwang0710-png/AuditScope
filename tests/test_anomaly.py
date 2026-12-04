import random

import pytest

from engines.anomaly import (anomaly_alerts, build_features, score_anomalies,
                             _round_level)
from engines.red_flags import make_alert_key, transaction_risk_scores


def _population(n=40, seed=1):
    rnd = random.Random(seed)
    rows = []
    for i in range(n):
        rows.append({
            "entity_id": 101, "account_code": "EXP6000",
            "transaction_date": f"2026-0{rnd.randint(3, 9)}-1{rnd.randint(0, 5)}",
            "document_number": f"DOC-{i:04d}", "invoice_number": f"INV-{i}",
            "contract_number": f"C-{i}", "bank_reference_number": f"BR-{i}",
            "counterparty_id": f"SUP-{i % 5}",
            "amount": round(rnd.uniform(9000, 11000), 2)})
    return rows


def _outlier():
    # large, round, no contract, posted on Saturday 2026-12-26, one-off supplier
    return {"entity_id": 101, "account_code": "EXP6000",
            "transaction_date": "2026-12-26", "document_number": "DOC-9999",
            "invoice_number": "INV-9999", "contract_number": None,
            "bank_reference_number": "BR-9999", "counterparty_id": "SUP-99",
            "amount": 500000.0}


def test_planted_outlier_ranks_first_with_reasons():
    s = score_anomalies(_population() + [_outlier()])
    top = s[0]
    assert top["document_number"] == "DOC-9999" and top["rank"] == 1
    assert top["anomaly_score"] == 100.0 and top["flagged"]
    assert "missing contract number" in top["factors"] or "median" in top["factors"]
    assert all(0 <= r["anomaly_score"] <= 100 for r in s)


def test_scores_do_not_depend_on_row_order():
    rows = _population() + [_outlier()]
    a = {r["transaction_hash"]: r["anomaly_score"] for r in score_anomalies(rows)}
    random.Random(7).shuffle(rows)
    b = {r["transaction_hash"]: r["anomaly_score"] for r in score_anomalies(rows)}
    assert a == b


def test_small_unusual_amounts_are_not_flagged():
    tiny = dict(_outlier(), amount=3.0, contract_number="C-x",
                transaction_date="2026-05-12", counterparty_id="SUP-1",
                document_number="DOC-TINY")
    s = score_anomalies(_population() + [tiny])
    assert next(r for r in s if r["document_number"] == "DOC-TINY")["rank"] > 3


def test_top_share_controls_alert_count():
    rows = _population(60) + [_outlier()]
    assert sum(r["flagged"] for r in score_anomalies(rows, {"top_share": 0.05})) == 3
    assert sum(r["flagged"] for r in score_anomalies(rows, {"top_share": 0.10})) == 6


def test_small_population_is_skipped():
    assert score_anomalies(_population(10)) == []
    assert anomaly_alerts([]) == []


def test_same_transaction_in_two_accounts_scored_once():
    rows = _population()
    rev = dict(rows[0], account_code="AR1200")      # same hash: account excluded
    feats = build_features(rows + [rev])
    assert len(feats) == len(rows)


def test_alerts_use_red_flag_structure_and_stable_keys():
    s = score_anomalies(_population() + [_outlier()])
    alerts = anomaly_alerts(s)
    assert len(alerts) == sum(r["flagged"] for r in s)
    a = alerts[0]
    assert a["alert_type"] == "ML_ANOMALY"
    assert a["alert_key"] == make_alert_key("ML_ANOMALY", a["transaction_hash"])
    assert a["severity"] == "High" and "DOC-9999" in a["description"]
    # feeds the same red-flag -> target sample linkage
    assert transaction_risk_scores(alerts)[a["transaction_hash"]]["score"] == 100.0


@pytest.mark.parametrize("amount,level", [(1234.56, 0), (1234.0, 0), (1200.0, 1),
                                          (95000.0, 2), (250000.0, 3)])
def test_round_level(amount, level):
    assert _round_level(amount) == level


def test_pipeline_ml_alerts_reviews_and_toggle(tmp_path):
    import db
    import pipeline
    path = str(tmp_path / "ml.db")
    pipeline.build_demo(path)
    c = db.connect(path)
    eid = pipeline.first_engagement_id(c)
    scores = db.read_anomaly_scores(c, eid)
    assert len(scores) == 59 and scores["flagged"].sum() == 3
    assert scores.iloc[0]["document_number"] == "DOC-0038"
    ml = [a for a in db.read_alerts(c, eid) if a["alert_type"] == "ML_ANOMALY"]
    assert len(ml) == 3
    # a review decision survives re-running detection (stable key)
    db.set_alert_review(c, eid, ml[0]["alert_key"], "Cleared",
                        "Approved capex invoice, board minute 14", "Reviewer")
    pipeline.run_red_flags(c, eid, ml=True)
    assert db.read_alert_reviews(c, eid)[ml[0]["alert_key"]]["status"] == "Cleared"
    # rules only: ML alerts and scores go away
    pipeline.run_red_flags(c, eid)
    assert not [a for a in db.read_alerts(c, eid) if a["alert_type"] == "ML_ANOMALY"]
    assert db.read_anomaly_scores(c, eid).empty
    c.close()
