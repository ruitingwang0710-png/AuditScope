import sqlite3

import pandas as pd

import db
from engines import generate_transaction_hash


def test_init_seeds_requirements_and_migrates_old_samples(tmp_path):
    path = str(tmp_path / "old.db")
    con = sqlite3.connect(path)   # pre-Week-4 samples table without new columns
    con.execute("CREATE TABLE samples (sample_id INTEGER PRIMARY KEY, "
                "transaction_hash TEXT, testing_status TEXT, reuse_status TEXT)")
    con.commit(); con.close()
    db.init_db(path)
    c = db.connect(path)
    cols = {r[1] for r in c.execute("PRAGMA table_info(samples)")}
    assert {"reuse_reason", "assertions_reused", "assertions_to_perform"} <= cols
    assert c.execute("SELECT COUNT(*) FROM assertion_requirements").fetchone()[0] > 0
    db.init_db(path)              # idempotent: no double seeding
    n = c.execute("SELECT COUNT(*) FROM assertion_requirements").fetchone()[0]
    assert n == 14


def test_load_evidence_resolves_transaction_id(tmp_path):
    path = str(tmp_path / "a.db")
    db.init_db(path)
    c = db.connect(path)
    txn = {"transaction_id": 18, "entity_id": 101, "account_code": "REV4000",
           "transaction_date": "2026-03-15", "invoice_number": "INV-1001",
           "contract_number": "C-500", "bank_reference_number": "BR-900",
           "counterparty_id": "CUST-01", "amount": 250000.0, "currency": "AUD"}
    db.load_transactions(c, pd.DataFrame([txn]))
    ev = pd.DataFrame([{"transaction_id": 18, "tested_account": "REV4000",
                        "assertion": "Accuracy", "test_result": "Pass"}])
    assert db.load_evidence_tests(c, ev) == 1
    assert db.tested_hashes(c) == {generate_transaction_hash(txn)}
