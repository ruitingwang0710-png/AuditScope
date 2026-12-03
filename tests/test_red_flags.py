import db
from engines import (alert_summary, detect_red_flags, generate_transaction_hash,
                     select_samples, transaction_risk_scores)

_n = 0


def _t(**kw):
    global _n
    _n += 1
    base = {"transaction_id": _n, "entity_id": 101, "account_code": "EXP6000",
            "transaction_date": "2026-06-10", "document_number": f"DOC-{_n}",
            "invoice_number": f"INV-{_n}", "contract_number": f"C-{_n}",
            "bank_reference_number": f"BR-{_n}", "counterparty_id": f"SUP-{_n}",
            "amount": 1000.0 + _n, "currency": "AUD"}
    base.update(kw)
    return base


def _types(alerts):
    return [a["alert_type"] for a in alerts]


def test_duplicate_invoice_same_counterparty_scores_higher():
    same = detect_red_flags([_t(invoice_number="X1", counterparty_id="S"),
                             _t(invoice_number="X1", counterparty_id="S")])
    diff = detect_red_flags([_t(invoice_number="X2", counterparty_id="A"),
                             _t(invoice_number="X2", counterparty_id="B")])
    s1 = [a for a in same if a["alert_type"] == "DUPLICATE_INVOICE"]
    s2 = [a for a in diff if a["alert_type"] == "DUPLICATE_INVOICE"]
    assert len(s1) == 2 and len(s2) == 2
    assert s1[0]["alert_score"] > s2[0]["alert_score"]


def test_same_economic_txn_in_two_accounts_is_not_a_duplicate():
    rev = _t(account_code="REV4000", invoice_number="INV-S", contract_number="C-S",
             bank_reference_number="BR-S", counterparty_id="CUST-1")
    ar = {**rev, "transaction_id": 999, "account_code": "AR1200"}
    assert detect_red_flags([rev, ar]) == []


def test_duplicate_bank_ref_and_contract():
    al = detect_red_flags([_t(bank_reference_number="BR-D", contract_number="C-D"),
                           _t(bank_reference_number="BR-D", contract_number="C-D")])
    assert _types(al).count("DUPLICATE_BANK_REF") == 2
    assert _types(al).count("DUPLICATE_CONTRACT") == 2


def test_same_amount_frequency_threshold():
    rows = [_t(counterparty_id="SUP-9", amount=15000.0) for _ in range(3)]
    assert _types(detect_red_flags(rows)).count("SAME_AMOUNT_FREQUENCY") == 3
    assert "SAME_AMOUNT_FREQUENCY" not in _types(
        detect_red_flags(rows, rules={"same_amount_min_count": 4}))


def test_missing_contract_only_above_amount():
    al = detect_red_flags([_t(contract_number="", amount=800000.0),
                           _t(contract_number=None, amount=100.0)])
    miss = [a for a in al if a["alert_type"] == "MISSING_CONTRACT"]
    assert len(miss) == 1 and miss[0]["severity"] == "High"


def test_missing_bank_receipt_only_for_revenue():
    al = detect_red_flags([_t(account_code="REV4000", bank_reference_number=""),
                           _t(account_code="EXP6000", bank_reference_number="")])
    assert _types(al).count("MISSING_BANK_RECEIPT") == 1


def test_period_end_concentration_is_aggregate():
    rows = [_t(account_code="REV4000", transaction_date="2026-12-30", amount=900.0),
            _t(account_code="REV4000", transaction_date="2026-06-01", amount=100.0)]
    al = [a for a in detect_red_flags(rows) if a["alert_type"] == "PERIOD_END_CONCENTRATION"]
    assert len(al) == 1
    assert al[0]["transaction_hash"] is None and al[0]["entity_id"] == 101
    assert "90%" in al[0]["description"]


def test_counterparty_concentration():
    rows = [_t(counterparty_id="BIG", amount=9000.0), _t(amount=500.0), _t(amount=500.0)]
    al = [a for a in detect_red_flags(rows) if a["alert_type"] == "COUNTERPARTY_CONCENTRATION"]
    assert len(al) == 1 and "BIG" in al[0]["description"]


def test_risk_scores_stack_and_cap():
    alerts = [{"transaction_hash": "H", "alert_type": "A", "alert_score": 80},
              {"transaction_hash": "H", "alert_type": "B", "alert_score": 70},
              {"transaction_hash": None, "alert_type": "C", "alert_score": 99}]
    s = transaction_risk_scores(alerts)
    assert s == {"H": {"score": 85.0, "alert_types": ["A", "B"]}}
    summ = alert_summary([{**a, "severity": "High"} for a in alerts])
    assert summ["total"] == 3 and summ["flagged_transactions"] == 1


def test_high_red_flag_score_forces_target_selection():
    small = _t(amount=123.45, transaction_date="2026-06-10")
    h = generate_transaction_hash(small)
    flags = {h: {"score": 85.0, "alert_types": ["DUPLICATE_BANK_REF"]}}
    s = select_samples([small], te=1e9, config={"nss_sample_size": 0},
                       red_flag_scores=flags)
    assert len(s) == 1 and s[0]["sample_type"] == "Target"
    assert "red flag score 85" in s[0]["selection_reason"]
    low = select_samples([small], te=1e9, config={"nss_sample_size": 0,
                                                 "red_flag_threshold": 90},
                         red_flag_scores=flags)
    assert low == []


def test_save_and_read_alerts(tmp_path):
    path = str(tmp_path / "a.db")
    db.init_db(path)
    c = db.connect(path)
    alerts = detect_red_flags([_t(invoice_number="Z"), _t(invoice_number="Z")])
    n = len(alerts)
    assert db.save_alerts(c, 1, alerts) == n
    assert db.save_alerts(c, 1, alerts) == n          # replaces, not appends
    rows = db.read_alerts(c, 1)
    assert len(rows) == n and rows[0]["alert_type"] == "DUPLICATE_INVOICE"
    assert rows[0]["alert_score"] >= rows[-1]["alert_score"]
    agg = [r for r in rows if r["alert_type"] == "COUNTERPARTY_CONCENTRATION"]
    assert agg and agg[0]["transaction_hash"] is None   # not NaN after the DB trip
    assert all(isinstance(h, str) for h in transaction_risk_scores(rows))
