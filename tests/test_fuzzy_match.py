import pytest

import db
import pipeline
from engines import expand_tests_with_links, find_candidates, link_groups
from engines.fuzzy_match import levenshtein, ref_similarity, score_pair

BASE = {"entity_id": 101, "account_code": "REV4000", "transaction_date": "2026-12-31",
        "document_number": "DOC-17", "invoice_number": "INV-1902",
        "contract_number": "C-1902", "bank_reference_number": "BR-1902",
        "counterparty_id": "CUST-04", "amount": 68000.0, "currency": "AUD"}
AR = {**BASE, "account_code": "AR1200", "transaction_date": "2026-12-30",
      "document_number": "DOC-61", "invoice_number": "INV1902"}


def test_reference_similarity_ignores_punctuation_and_case():
    assert levenshtein("KITTEN", "SITTING") == 3
    assert ref_similarity("INV-1902", "inv1902") == 1.0
    assert ref_similarity("INV-1902", "INV-1903") == pytest.approx(6 / 7)
    assert ref_similarity("", "INV-1") is None


def test_mis_keyed_cross_account_posting_is_found():
    c = find_candidates([BASE, AR])
    assert len(c) == 1
    assert c[0]["kind"] == "Same transaction, different accounts"
    assert c[0]["score"] >= 90 and "1 day(s) apart" in c[0]["reason"]


def test_same_account_pair_is_possible_duplicate():
    dup = {**BASE, "document_number": "DOC-99", "invoice_number": "INV-1902A"}
    c = find_candidates([BASE, dup])
    assert c and c[0]["kind"] == "Possible duplicate posting"


@pytest.mark.parametrize("change", [
    {"counterparty_id": "CUST-99"},             # different counterparty
    {"amount": 69000.0},                        # outside tolerance
    {"transaction_date": "2026-12-20"},         # outside date window
    {"entity_id": 102},                         # different entity
])
def test_gates(change):
    assert score_pair(BASE, {**AR, **change}) is None


def test_exact_duplicates_are_not_candidates():
    assert find_candidates([BASE, {**BASE, "account_code": "AR1200"}]) == []


def test_link_groups_and_test_expansion():
    groups = link_groups([("A", "B"), ("B", "C")])
    assert groups["A"] == {"A", "B", "C"}
    tests = [{"transaction_hash": "A", "assertion": "Accuracy",
              "evidence_reference": "WP-1"}]
    out = expand_tests_with_links(tests, [("A", "B")])
    assert {t["transaction_hash"] for t in out} == {"A", "B"}
    assert "via linked A" in out[1]["evidence_reference"]


def test_confirming_a_link_enables_reuse(tmp_path):
    path = str(tmp_path / "f.db")
    pipeline.build_demo(path)
    c = db.connect(path)
    eid = pipeline.first_engagement_id(c)
    cand = find_candidates(db.read_table(c, "transactions").to_dict("records"))
    assert len(cand) == 1
    h61 = cand[0]["hash_a"] if cand[0]["account_a"] == "AR1200" else cand[0]["hash_b"]

    def ar_status():
        s = db.read_table(c, "samples")
        row = s[(s["transaction_hash"] == h61) & (s["account_code"] == "AR1200")]
        return row.iloc[0]["reuse_status"], row.iloc[0]["assertions_to_perform"]

    assert ar_status()[0] == "-"
    with pytest.raises(ValueError):
        db.set_transaction_link(c, eid, cand[0], "Confirmed", "same sale", "")
    db.set_transaction_link(c, eid, cand[0], "Confirmed", "same sale", "S. Manager")
    pipeline.run_reuse_assessment(c)
    assert ar_status() == ("Partially reusable", "Existence, Valuation, Rights")
    log = db.read_review_log(c, eid)
    assert log.iloc[-1]["object_type"] == "link" and log.iloc[-1]["to_status"] == "Confirmed"
