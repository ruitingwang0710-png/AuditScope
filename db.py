"""
db.py - SQLite data layer
=========================
Creates the tables from DATA_MODEL.md and provides: initialisation, CSV
(DataFrame) import, writing decisions back, and reads. Uses only the standard
library sqlite3 plus pandas. Default database file: auditscope.db (git-ignored).
"""
from __future__ import annotations

import os
import sqlite3
from contextlib import closing
from typing import Iterable

import pandas as pd

DEFAULT_DB = os.path.join(os.path.dirname(__file__), "auditscope.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS engagements (
    engagement_id   INTEGER PRIMARY KEY,
    group_name      TEXT, financial_year INTEGER, currency TEXT,
    industry        TEXT, risk_level TEXT, prepared_by TEXT, reviewed_by TEXT,
    created_at      TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS materiality_versions (
    version_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    engagement_id   INTEGER, benchmark_type TEXT, benchmark_amount REAL,
    percentage REAL, adjustment_factor REAL, te_percentage REAL, sad_percentage REAL,
    pm REAL, te REAL, sad REAL, reason_for_revision TEXT,
    is_active INTEGER DEFAULT 0, created_at TEXT DEFAULT (datetime('now')),
    created_by TEXT
);
CREATE TABLE IF NOT EXISTS scoping_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    run_at TEXT DEFAULT (datetime('now')), run_by TEXT,
    materiality_version_id INTEGER, te REAL, sad REAL,
    full_scope_components INTEGER, accounts_to_test INTEGER, note TEXT
);
CREATE TABLE IF NOT EXISTS components (
    entity_id INTEGER PRIMARY KEY, engagement_id INTEGER, entity_name TEXT,
    revenue REAL, pbt REAL, assets REAL, liabilities REAL, risk_rating TEXT,
    prior_year_adjustment REAL,
    contribution_pct REAL, scope_decision TEXT, scope_reason TEXT
);
CREATE TABLE IF NOT EXISTS accounts (
    account_id INTEGER PRIMARY KEY, entity_id INTEGER, account_code TEXT,
    account_name TEXT, account_type TEXT, balance REAL, movement REAL,
    risk_rating TEXT,
    testing_required INTEGER, testing_type TEXT, testing_reason TEXT
);
CREATE TABLE IF NOT EXISTS transactions (
    transaction_id INTEGER PRIMARY KEY, entity_id INTEGER, account_code TEXT,
    transaction_date TEXT, document_number TEXT, invoice_number TEXT,
    contract_number TEXT, bank_reference_number TEXT, counterparty_id TEXT,
    amount REAL, currency TEXT, debit_account TEXT, credit_account TEXT,
    transaction_hash TEXT
);
CREATE TABLE IF NOT EXISTS samples (
    sample_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    entity_id INTEGER, account_code TEXT, transaction_hash TEXT,
    sample_type TEXT, selection_reason TEXT, selected_by TEXT,
    selected_at TEXT, testing_status TEXT, reuse_status TEXT,
    reuse_reason TEXT, assertions_reused TEXT, assertions_to_perform TEXT,
    book_amount REAL, audited_amount REAL
);
CREATE TABLE IF NOT EXISTS mus_plans (
    engagement_id INTEGER, entity_id INTEGER, account_code TEXT,
    book_value REAL, sample_size INTEGER, interval REAL, confidence INTEGER,
    expected_misstatement REAL, random_start REAL, items_selected INTEGER,
    te REAL, PRIMARY KEY (engagement_id, entity_id, account_code)
);
CREATE TABLE IF NOT EXISTS anomaly_scores (
    engagement_id INTEGER, transaction_hash TEXT, entity_id INTEGER,
    account_code TEXT, document_number TEXT, counterparty_id TEXT,
    transaction_date TEXT, amount REAL, anomaly_score REAL, rank INTEGER,
    flagged INTEGER, factors TEXT, model TEXT,
    scored_at TEXT DEFAULT (datetime('now')),
    PRIMARY KEY (engagement_id, transaction_hash)
);
CREATE TABLE IF NOT EXISTS evidence_tests (
    test_id INTEGER PRIMARY KEY AUTOINCREMENT, transaction_hash TEXT,
    tested_account TEXT, assertion TEXT, evidence_type TEXT,
    evidence_reference TEXT, test_result TEXT, prepared_by TEXT,
    reviewed_by TEXT, test_date TEXT
);
CREATE TABLE IF NOT EXISTS assertion_requirements (
    req_id INTEGER PRIMARY KEY AUTOINCREMENT, account_type TEXT,
    assertion TEXT, is_required INTEGER DEFAULT 1
);
CREATE TABLE IF NOT EXISTS alerts (
    alert_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    entity_id INTEGER, alert_key TEXT, transaction_hash TEXT, alert_type TEXT,
    severity TEXT, alert_score REAL, description TEXT, recommended_action TEXT,
    created_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS alert_reviews (
    engagement_id INTEGER, alert_key TEXT, status TEXT, note TEXT,
    reviewed_by TEXT, reviewed_at TEXT,
    PRIMARY KEY (engagement_id, alert_key)
);
CREATE TABLE IF NOT EXISTS transaction_links (
    engagement_id INTEGER, hash_a TEXT, hash_b TEXT, score REAL, kind TEXT,
    reason TEXT, status TEXT, note TEXT, decided_by TEXT, decided_at TEXT,
    PRIMARY KEY (engagement_id, hash_a, hash_b)
);
CREATE TABLE IF NOT EXISTS sampling_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    run_at TEXT DEFAULT (datetime('now')), run_by TEXT, method TEXT,
    params TEXT, materiality_version_id INTEGER, te REAL,
    n_samples INTEGER, n_target INTEGER, n_other INTEGER, note TEXT
);
CREATE TABLE IF NOT EXISTS sample_history (
    run_id INTEGER, entity_id INTEGER, account_code TEXT, transaction_hash TEXT,
    sample_type TEXT, selection_reason TEXT, testing_status TEXT, reuse_status TEXT
);
CREATE TABLE IF NOT EXISTS audit_adjustments (
    adjustment_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    entity_id INTEGER, account_code TEXT, account_type TEXT, amount REAL,
    description TEXT, posted_by TEXT, posted_at TEXT DEFAULT (datetime('now')),
    applied_in_version INTEGER
);
CREATE TABLE IF NOT EXISTS source_files (
    file_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    original_name TEXT, file_hash TEXT, file_type TEXT, doc_type TEXT,
    doc_stage TEXT, entity_id INTEGER, period_start TEXT, period_end TEXT,
    currency TEXT, amount_unit TEXT, uploaded_by TEXT,
    uploaded_at TEXT DEFAULT (datetime('now')), data_version INTEGER,
    parsing_config TEXT, mapping_config TEXT, validation_status TEXT,
    status TEXT, note TEXT, size_bytes INTEGER
);
CREATE TABLE IF NOT EXISTS source_blobs (
    file_id INTEGER PRIMARY KEY, content BLOB
);
CREATE TABLE IF NOT EXISTS legal_entities (
    entity_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    entity_name TEXT, short_name TEXT, uscc TEXT, registered_place TEXT,
    parent_name TEXT, direct_pct REAL, indirect_pct REAL, voting_pct REAL,
    control_basis TEXT, principal_business TEXT, segment TEXT, region TEXT,
    functional_currency TEXT, finance_system TEXT, coa_segments TEXT,
    is_parent INTEGER DEFAULT 0, client_in_scope TEXT, auditor_scope_view TEXT,
    scope_basis TEXT, scope_change TEXT, scope_change_date TEXT,
    scope_change_reason TEXT, source TEXT, updated_by TEXT,
    updated_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS audit_components (
    component_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    component_name TEXT, basis TEXT, significance TEXT, significance_reason TEXT,
    status TEXT, decided_by TEXT, decided_at TEXT, note TEXT
);
CREATE TABLE IF NOT EXISTS component_entities (
    component_id INTEGER, entity_id INTEGER,
    PRIMARY KEY (component_id, entity_id)
);
CREATE TABLE IF NOT EXISTS tb_datasets (
    dataset_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    entity_id INTEGER, source_file_id INTEGER, source_sheet TEXT, tb_kind TEXT,
    tb_stage TEXT, period_start TEXT, period_end TEXT, currency TEXT,
    amount_unit TEXT, unit_in_file TEXT, entity_in_file TEXT, version_no INTEGER,
    is_current INTEGER DEFAULT 1, is_complete_ledger TEXT, sign_convention TEXT,
    coa_segments TEXT, field_sources TEXT, parse_issues TEXT, confirmed_by TEXT,
    confirmed_at TEXT DEFAULT (datetime('now')), note TEXT
);
CREATE TABLE IF NOT EXISTS tb_lines (
    line_id INTEGER PRIMARY KEY AUTOINCREMENT, dataset_id INTEGER,
    engagement_id INTEGER, entity_id INTEGER, source_file_id INTEGER,
    source_sheet TEXT, source_row INTEGER, reporting_period_start TEXT,
    reporting_period_end TEXT, account_code TEXT, account_name TEXT,
    parent_account_code TEXT, account_level INTEGER, client_level TEXT,
    is_leaf_account INTEGER, root_code TEXT, root_inferred INTEGER,
    hierarchy_source TEXT, account_nature TEXT,
    opening_debit_balance REAL, opening_credit_balance REAL,
    period_debit REAL, period_credit REAL, ytd_debit REAL, ytd_credit REAL,
    closing_debit_balance REAL, closing_credit_balance REAL,
    opening_net_balance REAL, closing_net_balance REAL, comparative_balance REAL,
    currency TEXT, amount_unit TEXT, auxiliary_dimension TEXT,
    financial_statement_line TEXT, mapping_status TEXT, data_version INTEGER
);
CREATE INDEX IF NOT EXISTS ix_tb_lines_ds ON tb_lines (dataset_id);
CREATE TABLE IF NOT EXISTS validation_results (
    result_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    dataset_id INTEGER, entity_id INTEGER, check_id TEXT, check_name TEXT,
    status TEXT, account_code TEXT, field TEXT, method TEXT, expected REAL,
    actual REAL, difference REAL, source_ref TEXT, cause TEXT,
    standard_refs TEXT, item_key TEXT, run_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS validation_followups (
    engagement_id INTEGER, item_key TEXT, mgmt_explanation TEXT,
    auditor_response TEXT, follow_up_status TEXT, updated_by TEXT,
    updated_at TEXT DEFAULT (datetime('now')),
    PRIMARY KEY (engagement_id, item_key)
);
CREATE TABLE IF NOT EXISTS account_mappings (
    engagement_id INTEGER, entity_id INTEGER, client_code TEXT, client_name TEXT,
    std_id TEXT, std_code TEXT, std_name TEXT, fs_line TEXT, method TEXT,
    score REAL, status TEXT, mapping_version INTEGER DEFAULT 1, reason TEXT,
    decided_by TEXT, decided_at TEXT,
    PRIMARY KEY (engagement_id, entity_id, client_code)
);
CREATE TABLE IF NOT EXISTS review_logs (
    log_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    object_type TEXT, object_key TEXT, from_status TEXT, to_status TEXT,
    note TEXT, changed_by TEXT, changed_at TEXT DEFAULT (datetime('now'))
);
-- ---------------------------------------------------------------- V4 P1
CREATE TABLE IF NOT EXISTS engagement_settings (
    engagement_id INTEGER, key TEXT, value TEXT, updated_by TEXT, updated_at TEXT,
    PRIMARY KEY (engagement_id, key)
);
CREATE TABLE IF NOT EXISTS fx_rates (
    engagement_id INTEGER, entity_id INTEGER, currency TEXT, closing_rate REAL,
    average_rate REAL, historical_rate REAL, opening_rate REAL, opening_re_cny REAL,
    rate_source TEXT, updated_by TEXT, updated_at TEXT,
    PRIMARY KEY (engagement_id, entity_id)
);
CREATE TABLE IF NOT EXISTS cross_check_results (
    result_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER, scope TEXT,
    ref_id INTEGER, entity_id INTEGER, check_id TEXT, check_name TEXT, status TEXT,
    account_code TEXT, field TEXT, method TEXT, expected REAL, actual REAL,
    difference REAL, source_ref TEXT, cause TEXT, item_key TEXT, run_by TEXT,
    run_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS journal_datasets (
    jds_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER, entity_id INTEGER,
    source_file_id INTEGER, source_sheet TEXT, doc_kind TEXT, period_start TEXT,
    period_end TEXT, amount_unit TEXT, version_no INTEGER, is_current INTEGER DEFAULT 1,
    field_map TEXT, n_lines INTEGER, n_vouchers INTEGER, total_debit REAL,
    total_credit REAL, n_out_of_period INTEGER, excluded_rows TEXT, parse_issues TEXT,
    reconcile_basis TEXT, confirmed_by TEXT, confirmed_at TEXT, note TEXT
);
CREATE TABLE IF NOT EXISTS journal_lines (
    jline_id INTEGER PRIMARY KEY AUTOINCREMENT, jds_id INTEGER, engagement_id INTEGER,
    entity_id INTEGER, source_row INTEGER, voucher_date TEXT, period TEXT,
    voucher_type TEXT, voucher_no INTEGER, voucher_key TEXT, line_no TEXT,
    account_code TEXT, account_name TEXT, tb_account_code TEXT, fs_line TEXT,
    description TEXT, debit REAL, credit REAL, net REAL, currency TEXT, fc_amount REAL,
    rate REAL, counterparty TEXT, department TEXT, project TEXT, preparer TEXT,
    reviewer TEXT, poster TEXT, attachments INTEGER, source_doc TEXT, in_period INTEGER
);
CREATE INDEX IF NOT EXISTS ix_journal_lines_ds ON journal_lines (jds_id);
CREATE TABLE IF NOT EXISTS je_flags (
    flag_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER, jds_id INTEGER,
    entity_id INTEGER, flag_key TEXT, rule TEXT, rule_name TEXT, severity TEXT,
    voucher_key TEXT, voucher_date TEXT, account_code TEXT, account_name TEXT,
    counterparty TEXT, description TEXT, amount REAL, source_row INTEGER, message TEXT,
    run_by TEXT, run_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS je_flag_reviews (
    engagement_id INTEGER, flag_key TEXT, status TEXT, note TEXT,
    further_procedure INTEGER DEFAULT 0, reviewed_by TEXT, reviewed_at TEXT,
    PRIMARY KEY (engagement_id, flag_key)
);
CREATE TABLE IF NOT EXISTS populations (
    population_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    entity_id INTEGER, component_id INTEGER, jds_id INTEGER, fs_line TEXT,
    account_codes TEXT, objective TEXT, test_type TEXT, assertions TEXT,
    sampling_unit TEXT, side TEXT, period_start TEXT, period_end TEXT, n_items INTEGER,
    amount REAL, n_excluded INTEGER, excluded_amount REAL, exclusions TEXT,
    tb_amount REAL, completeness_status TEXT, completeness_note TEXT,
    is_current INTEGER DEFAULT 1, created_by TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS analytics_followups (
    engagement_id INTEGER, item_key TEXT, scope TEXT, item TEXT, stage TEXT,
    mgmt_explanation TEXT, auditor_analysis TEXT, status TEXT, risk_id INTEGER,
    further_procedure TEXT, updated_by TEXT, updated_at TEXT,
    PRIMARY KEY (engagement_id, item_key)
);
CREATE TABLE IF NOT EXISTS entity_understanding (
    engagement_id INTEGER, entity_id INTEGER, topic TEXT, content TEXT,
    source TEXT, updated_by TEXT, updated_at TEXT,
    PRIMARY KEY (engagement_id, entity_id, topic)
);
CREATE TABLE IF NOT EXISTS risks (
    risk_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER, risk_no TEXT,
    level TEXT, kind TEXT, title TEXT, description TEXT, entity_id INTEGER,
    component_id INTEGER, fs_line TEXT, account_code TEXT, assertions TEXT,
    inherent_risk TEXT, control_risk TEXT, is_significant INTEGER DEFAULT 0,
    significance_reason TEXT, is_fraud INTEGER DEFAULT 0, rebutted INTEGER DEFAULT 0,
    rebuttal_reason TEXT, source TEXT, prompt_key TEXT, response TEXT,
    procedures TEXT, test_results TEXT, findings TEXT, status TEXT,
    created_by TEXT, created_at TEXT, updated_by TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS scoping_decisions (
    decision_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    component_id INTEGER, version_no INTEGER, is_current INTEGER DEFAULT 1,
    shares TEXT, financial_pointer TEXT, financial_significance INTEGER,
    risk_significance INTEGER, significance TEXT, significant_risks TEXT,
    other_factors TEXT, work_type TEXT, specific_scope TEXT,
    component_materiality REAL, component_te REAL, reporting_threshold REAL,
    rationale TEXT, change_reason TEXT, materiality_version_id INTEGER,
    decided_by TEXT, decided_at TEXT
);
CREATE TABLE IF NOT EXISTS component_auditors (
    component_id INTEGER, engagement_id INTEGER, firm TEXT, partner TEXT,
    competence TEXT, independence TEXT, communications TEXT, work_assigned TEXT,
    component_materiality REAL, reporting_threshold REAL, status TEXT,
    involvement TEXT, findings TEXT, open_matters TEXT, updated_by TEXT,
    updated_at TEXT, PRIMARY KEY (engagement_id, component_id)
);
CREATE TABLE IF NOT EXISTS pbc_requests (
    engagement_id INTEGER, request_id TEXT, entity_id INTEGER, component_id INTEGER,
    cycle TEXT, fs_line TEXT, risk_id INTEGER, procedure TEXT, item TEXT, purpose TEXT,
    reason TEXT, requested_on TEXT, due_on TEXT, owner TEXT, file_ids TEXT,
    status TEXT, follow_up TEXT, created_by TEXT, created_at TEXT, updated_by TEXT,
    updated_at TEXT, PRIMARY KEY (engagement_id, request_id)
);
CREATE TABLE IF NOT EXISTS misstatements (
    mis_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER, mis_no TEXT,
    entity_id INTEGER, component_id INTEGER, type TEXT, kind TEXT, description TEXT,
    amount REAL, tax_effect REAL, disclosure_effect TEXT, found_by TEXT,
    evidence_ref TEXT, mgmt_response TEXT, status TEXT, qualitative INTEGER DEFAULT 0,
    qualitative_reason TEXT, prior_year INTEGER DEFAULT 0, auditor_evaluation TEXT,
    review_status TEXT, reviewed_by TEXT, risk_id INTEGER, source_key TEXT,
    created_by TEXT, created_at TEXT, updated_by TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS misstatement_lines (
    mis_id INTEGER, line_no INTEGER, account_code TEXT, account_name TEXT,
    fs_line TEXT, debit REAL, credit REAL, PRIMARY KEY (mis_id, line_no)
);
-- V4.2 (P2): the client's consolidation workpaper, entries and intercompany
-- detail, each import a version (kind: workpaper / entries / ic_transaction /
-- ic_balance); the client's figures are kept as read, never changed
CREATE TABLE IF NOT EXISTS consol_datasets (
    cds_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER, kind TEXT,
    file_id INTEGER, sheets TEXT, version_no INTEGER, is_current INTEGER DEFAULT 1,
    unit TEXT, config TEXT, row_count INTEGER, imported_by TEXT, imported_at TEXT,
    note TEXT
);
CREATE TABLE IF NOT EXISTS consol_wp_lines (
    cds_id INTEGER, row_id INTEGER, sheet TEXT, source_row INTEGER, label TEXT,
    line TEXT, is_total INTEGER DEFAULT 0, entity_amounts TEXT, aggregate REAL,
    adj_dr REAL, adj_cr REAL, elim_dr REAL, elim_cr REAL, consolidated REAL,
    PRIMARY KEY (cds_id, row_id)
);
CREATE TABLE IF NOT EXISTS consol_entries (
    cds_id INTEGER, row_id INTEGER, sheet TEXT, source_row INTEGER, entry_no TEXT,
    entry_type TEXT, kind TEXT, category TEXT, description TEXT, label TEXT, line TEXT,
    debit REAL, credit REAL, entities TEXT, PRIMARY KEY (cds_id, row_id)
);
CREATE TABLE IF NOT EXISTS ic_details (
    cds_id INTEGER, row_id INTEGER, sheet TEXT, source_row INTEGER, kind TEXT,
    company TEXT, counterparty TEXT, item TEXT, line TEXT, amount REAL, cost REAL,
    unsold REAL, note TEXT, PRIMARY KEY (cds_id, row_id)
);
-- V4.3: fully digital e-invoices (数电票) read from their XML, one row per invoice
-- and company (an intercompany invoice is one company's output and another's
-- input); the figures are kept as read
CREATE TABLE IF NOT EXISTS einvoices (
    einv_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER, entity_id INTEGER,
    file_id INTEGER, member TEXT, direction TEXT, invoice_number TEXT, invoice_type TEXT,
    issue_date TEXT, seller_name TEXT, seller_tax_id TEXT, buyer_name TEXT,
    buyer_tax_id TEXT, amount_ex_tax REAL, tax REAL, amount_inc_tax REAL,
    is_red INTEGER DEFAULT 0, original_number TEXT, remark TEXT, items TEXT, issues TEXT,
    imported_by TEXT, imported_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_einvoices ON einvoices (engagement_id, entity_id,
                                                             invoice_number);
-- V4.4: bank statements (银行流水), fields as in T/CICPA 0104—2023. One row per
-- imported statement of one account; a later import of the same account
-- whose period overlaps replaces it (is_current = 0), one that does not adds to it
CREATE TABLE IF NOT EXISTS bank_statements (
    statement_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    entity_id INTEGER, file_id INTEGER, source_sheet TEXT, file_format TEXT,
    account_number TEXT, account_name TEXT, bank_name TEXT, currency TEXT,
    period_start TEXT, period_end TEXT, txn_count INTEGER, inflow REAL, outflow REAL,
    field_map TEXT, issues TEXT, is_current INTEGER DEFAULT 1, imported_by TEXT,
    imported_at TEXT
);
CREATE TABLE IF NOT EXISTS bank_txns (
    txn_id INTEGER PRIMARY KEY AUTOINCREMENT, statement_id INTEGER, engagement_id INTEGER,
    entity_id INTEGER, seq INTEGER, source_row INTEGER, txn_date TEXT, txn_time TEXT,
    account_name TEXT, account_number TEXT, bank_name TEXT, certificate TEXT,
    counterparty TEXT, counterparty_account TEXT, counterparty_bank TEXT,
    counterparty_cert TEXT, txn_type TEXT, summary TEXT, currency TEXT, inflow REAL,
    outflow REAL, balance REAL, serial TEXT, reference TEXT, remark TEXT
);
CREATE INDEX IF NOT EXISTS ix_bank_txns ON bank_txns (statement_id);
-- which ledger account (银行存款明细科目) each bank account is booked to
CREATE TABLE IF NOT EXISTS bank_accounts (
    engagement_id INTEGER, entity_id INTEGER, account_number TEXT, ledger_code TEXT,
    basis TEXT, set_by TEXT, set_at TEXT,
    PRIMARY KEY (engagement_id, entity_id, account_number)
);
-- fund-flow prompts (BF-01..BF-03); reviews are kept in je_flag_reviews
CREATE TABLE IF NOT EXISTS bank_flags (
    flag_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER, entity_id INTEGER,
    flag_key TEXT, rule TEXT, rule_name TEXT, severity TEXT, account_number TEXT,
    txn_id INTEGER, txn_date TEXT, counterparty TEXT, summary TEXT, amount REAL,
    source_row INTEGER, booked INTEGER, message TEXT, run_by TEXT, run_at TEXT
);
-- V4.5: full account and certificate numbers, encrypted (AES-256-GCM); the bank
-- tables hold only their tokens. protect_meta: key fingerprint, migration date
CREATE TABLE IF NOT EXISTS vault (
    token TEXT PRIMARY KEY, kind TEXT, ciphertext BLOB, created_at TEXT
);
CREATE TABLE IF NOT EXISTS protect_meta (k TEXT PRIMARY KEY, v TEXT);
-- V4.5: the auditor's decision on a column holding personal data (table.column)
CREATE TABLE IF NOT EXISTS data_inventory_reviews (
    item TEXT PRIMARY KEY, decision TEXT, reason TEXT, decided_by TEXT, decided_at TEXT
);
-- V5.0: agent runs on a local model. agent_steps keeps every model reply, tool call and
-- check in order, chained by an HMAC; agent_findings are drafts until a person decides
CREATE TABLE IF NOT EXISTS agent_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER, model TEXT,
    model_digest TEXT, settings TEXT, status TEXT, phase TEXT, plan TEXT, summary TEXT,
    summary_by TEXT, error TEXT, started_by TEXT, started_at TEXT, finished_at TEXT,
    steps INTEGER, tokens_in INTEGER, tokens_out INTEGER, chain_head TEXT
);
CREATE TABLE IF NOT EXISTS agent_steps (
    run_id INTEGER, seq INTEGER, agent TEXT, kind TEXT, name TEXT, input TEXT, output TEXT,
    refs TEXT, seconds REAL, at TEXT, hash TEXT, PRIMARY KEY (run_id, seq)
);
CREATE TABLE IF NOT EXISTS agent_findings (
    finding_id INTEGER PRIMARY KEY AUTOINCREMENT, run_id INTEGER, engagement_id INTEGER,
    agent TEXT, title TEXT, detail TEXT, kind TEXT, severity TEXT, entity TEXT,
    next_step TEXT, refs TEXT, evidence TEXT, grounded INTEGER, problems TEXT,
    verdict TEXT, verdict_reason TEXT, alternative TEXT, status TEXT, decision_reason TEXT,
    decided_by TEXT, decided_at TEXT, linked_to TEXT
);
"""


def connect(db_path: str = DEFAULT_DB) -> sqlite3.Connection:
    con = sqlite3.connect(db_path)
    con.execute("PRAGMA foreign_keys = ON;")
    con.execute("PRAGMA secure_delete = ON;")    # V4.5: overwritten data is zeroed
    return con


def snapshot(src: str, dst: str) -> str:
    """A copy to look at, of a database that others may be writing to right now. SQLite copies it:
    a plain copy of the file could catch it half-way through a write."""
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with closing(sqlite3.connect(src)) as a, closing(sqlite3.connect(dst)) as b:
        a.backup(b)
    return dst


def empty_as_none(df: pd.DataFrame) -> pd.DataFrame:
    """A text that is missing is None. pandas 3 makes it NaN as soon as another row of the column
    has a text, and NaN counts as true: `note or ""` then gives the word "nan"."""
    for i, t in enumerate(df.dtypes):
        if isinstance(t, pd.StringDtype):
            texts = df.iloc[:, i].array.to_numpy(object, na_value=None)
            df.isetitem(i, pd.Series(texts, df.index, object))
    return df


def read_sql(sql: str, con, params=None) -> pd.DataFrame:
    """Every query of the app goes through here (pandas' own read_sql gives NaN, see above)."""
    return empty_as_none(pd.read_sql(sql, con, params=params))


# Columns added after the original schema; ALTERed into older databases.
_MIGRATIONS = {
    "samples": [("reuse_reason", "TEXT"), ("assertions_reused", "TEXT"),
                ("assertions_to_perform", "TEXT"), ("book_amount", "REAL"),
                ("audited_amount", "REAL"),
                # V4 P1: which population a sample came from and how it was picked
                ("population_id", "INTEGER"), ("selection_kind", "TEXT")],
    "alerts": [("entity_id", "INTEGER"), ("alert_key", "TEXT")],
    "materiality_versions": [("created_by", "TEXT"), ("benchmark_source", "TEXT")],
    # V4 (P0): engagement profile entered by the auditor, not uploaded
    "engagements": [(c, "TEXT") for c in (
        "client_name", "project_name", "period_start", "period_end",
        "presentation_currency", "entity_type", "listing_status", "engagement_type",
        "accounting_framework", "auditing_framework", "first_or_recurring",
        "audit_scope_type", "partner", "team_members", "status", "acceptance_status",
        "independence_status", "engagement_letter_ref", "jurisdiction")],
    # rows generated from trial balances carry source = 'tb'
    "components": [("source", "TEXT")],
    "accounts": [("source", "TEXT")],
    # V4 P1: transactions built from an imported journal carry their origin
    "transactions": [("source", "TEXT"), ("journal_line_id", "INTEGER"),
                     ("population_id", "INTEGER"), ("description", "TEXT")],
    # V5.1: what no finding mentions, and whether a finding came from the second look
    "agent_runs": [("coverage", "TEXT")],
    "agent_findings": [("origin", "TEXT"), ("rating", "TEXT")],
}


def _migrate(con) -> None:
    for table, cols in _MIGRATIONS.items():
        have = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
        for name, ctype in cols:
            if name not in have:
                con.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ctype}")


def seed_assertion_requirements(con, requirements: dict[str, list[str]] | None = None
                                ) -> int:
    """Fill assertion_requirements with defaults if the table is empty."""
    if con.execute("SELECT COUNT(*) FROM assertion_requirements").fetchone()[0]:
        return 0
    if requirements is None:
        from engines.evidence_reuse import DEFAULT_ASSERTION_REQUIREMENTS
        requirements = DEFAULT_ASSERTION_REQUIREMENTS
    rows = [(atype, a) for atype, lst in requirements.items() for a in lst]
    con.executemany("INSERT INTO assertion_requirements (account_type, assertion, "
                    "is_required) VALUES (?,?,1)", rows)
    return len(rows)


def init_db(db_path: str = DEFAULT_DB, by: str = "system") -> dict | None:
    """
    Create or upgrade the database. From V4.5 a database written earlier is
    also protected (protect.protect_db): returns what that changed, if anything.
    """
    import protect
    con = connect(db_path)
    try:
        con.executescript(SCHEMA)
        _migrate(con)
        seed_assertion_requirements(con)
        con.commit()
        return protect.protect_db(con, by)
    finally:
        con.close()


# -- import -------------------------------------------------------------------
def _import_df(con, df: pd.DataFrame, table: str, cols: Iterable[str]) -> int:
    keep = [c for c in cols if c in df.columns]
    df[keep].to_sql(table, con, if_exists="append", index=False)
    return len(df)


def load_engagements(con, df) -> int:
    return _import_df(con, df, "engagements",
                      ["engagement_id", "group_name", "financial_year", "currency",
                       "industry", "risk_level", "prepared_by", "reviewed_by"])


def load_components(con, df) -> int:
    return _import_df(con, df, "components",
                      ["entity_id", "engagement_id", "entity_name", "revenue", "pbt",
                       "assets", "liabilities", "risk_rating", "prior_year_adjustment"])


def load_accounts(con, df) -> int:
    return _import_df(con, df, "accounts",
                      ["account_id", "entity_id", "account_code", "account_name",
                       "account_type", "balance", "movement", "risk_rating"])


def load_transactions(con, df) -> int:
    return _import_df(con, df, "transactions",
                      ["transaction_id", "entity_id", "account_code", "transaction_date",
                       "document_number", "invoice_number", "contract_number",
                       "bank_reference_number", "counterparty_id", "amount", "currency",
                       "debit_account", "credit_account", "transaction_hash"])


def save_materiality_version(con, engagement_id: int, m: dict,
                             make_active: bool = True) -> int:
    """Insert one materiality version; if make_active, deactivate the others."""
    if make_active:
        con.execute("UPDATE materiality_versions SET is_active=0 WHERE engagement_id=?",
                    (engagement_id,))
    cur = con.execute(
        """INSERT INTO materiality_versions
           (engagement_id, benchmark_type, benchmark_amount, percentage,
            adjustment_factor, te_percentage, sad_percentage, pm, te, sad,
            reason_for_revision, is_active, created_by, benchmark_source)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (engagement_id, m["benchmark_type"], m["benchmark_amount"], m["percentage"],
         m["adjustment_factor"], m["te_percentage"], m["sad_percentage"],
         m["pm"], m["te"], m["sad"], m.get("reason_for_revision", ""),
         1 if make_active else 0, m.get("created_by"), m.get("benchmark_source")))
    con.commit()
    return cur.lastrowid


def set_active_materiality(con, engagement_id: int, version_id: int) -> None:
    """Make an existing version the active one (the others become inactive)."""
    if not con.execute("SELECT 1 FROM materiality_versions WHERE engagement_id=? AND "
                       "version_id=?", (engagement_id, int(version_id))).fetchone():
        raise ValueError(f"Unknown materiality version {version_id}")
    con.execute("UPDATE materiality_versions SET is_active = (version_id = ?) "
                "WHERE engagement_id=?", (int(version_id), engagement_id))
    con.commit()


def read_materiality_versions(con, engagement_id: int) -> pd.DataFrame:
    """All versions, oldest first, with version_no (1, 2, ...) for display."""
    df = read_sql("SELECT * FROM materiality_versions WHERE engagement_id=? "
                  "ORDER BY version_id", con, params=(engagement_id,))
    df.insert(0, "version_no", range(1, len(df) + 1))
    return df


def record_scoping_run(con, engagement_id: int, te: float, sad: float,
                       full_scope: int, accounts_to_test: int,
                       run_by: str | None = None, note: str | None = None) -> int:
    """Log a scoping run with the materiality version it used (the active one)."""
    act = active_materiality(con, engagement_id) or {}
    same = (act and abs(float(act["te"]) - float(te)) < 0.005
            and abs(float(act["sad"]) - float(sad)) < 0.005)
    cur = con.execute(
        "INSERT INTO scoping_runs (engagement_id, run_by, materiality_version_id, te, "
        "sad, full_scope_components, accounts_to_test, note) VALUES (?,?,?,?,?,?,?,?)",
        (engagement_id, run_by or "system", act.get("version_id") if same else None,
         float(te), float(sad), int(full_scope), int(accounts_to_test), note))
    con.commit()
    return cur.lastrowid


def read_scoping_runs(con, engagement_id: int) -> pd.DataFrame:
    return read_sql("SELECT * FROM scoping_runs WHERE engagement_id=? "
                    "ORDER BY run_id DESC", con, params=(engagement_id,))


def active_materiality(con, engagement_id: int) -> dict | None:
    row = con.execute(
        "SELECT * FROM materiality_versions WHERE engagement_id=? AND is_active=1 "
        "ORDER BY version_id DESC LIMIT 1", (engagement_id,)).fetchone()
    if not row:
        return None
    cols = [d[0] for d in con.execute(
        "SELECT * FROM materiality_versions LIMIT 0").description]
    return dict(zip(cols, row))


def update_component_scope(con, entity_id: int, contribution_pct, decision, reason):
    con.execute("UPDATE components SET contribution_pct=?, scope_decision=?, "
                "scope_reason=? WHERE entity_id=?",
                (contribution_pct, decision, reason, entity_id))
    con.commit()


def update_account_scope(con, account_id: int, required, ttype, reason):
    con.execute("UPDATE accounts SET testing_required=?, testing_type=?, "
                "testing_reason=? WHERE account_id=?",
                (required, ttype, reason, account_id))
    con.commit()


def set_transaction_hashes(con, id_hash_pairs) -> None:
    """Write back transaction_hash for a list of (transaction_id, hash)."""
    con.executemany("UPDATE transactions SET transaction_hash=? WHERE transaction_id=?",
                    [(h, tid) for tid, h in id_hash_pairs])
    con.commit()


def save_samples(con, engagement_id: int, rows: list[dict]) -> int:
    """Replace all samples for an engagement with the supplied rows."""
    con.execute("DELETE FROM samples WHERE engagement_id=?", (engagement_id,))
    from engines.sampling import SELECTION_KIND
    con.executemany(
        """INSERT INTO samples
           (engagement_id, entity_id, account_code, transaction_hash, sample_type,
            selection_reason, selected_by, selected_at, testing_status, reuse_status,
            book_amount, population_id, selection_kind)
           VALUES (?,?,?,?,?,?,?,datetime('now'),?,?,?,?,?)""",
        [(engagement_id, r.get("entity_id"), r.get("account_code"),
          r["transaction_hash"], r["sample_type"], r["selection_reason"],
          r.get("selected_by", "system"), r["testing_status"], r["reuse_status"],
          r.get("book_amount"), r.get("population_id"),
          SELECTION_KIND.get(r["sample_type"], r["sample_type"]))
         for r in rows])
    con.commit()
    return len(rows)


# -- evidence reuse (Week 4) -------------------------------------------------
EVIDENCE_COLS = ["transaction_hash", "tested_account", "assertion", "evidence_type",
                 "evidence_reference", "test_result", "prepared_by", "reviewed_by",
                 "test_date"]


def record_evidence_tests(con, rows: list[dict]) -> int:
    """Insert evidence_tests rows (one row per transaction x account x assertion)."""
    con.executemany(
        f"INSERT INTO evidence_tests ({', '.join(EVIDENCE_COLS)}) "
        f"VALUES ({', '.join('?' * len(EVIDENCE_COLS))})",
        [tuple(r.get(c) for c in EVIDENCE_COLS) for r in rows])
    con.commit()
    return len(rows)


def load_evidence_tests(con, df: pd.DataFrame) -> int:
    """
    Import an evidence_tests CSV. Rows may identify the transaction either by
    transaction_hash or by transaction_id (resolved to its hash here).
    """
    from engines.hashing import generate_transaction_hash
    df = df.copy()
    if "transaction_hash" not in df.columns:
        df["transaction_hash"] = None
    if "transaction_id" in df.columns:
        txns = read_table(con, "transactions").to_dict("records")
        id2hash = {int(t["transaction_id"]): (t.get("transaction_hash")
                                              or generate_transaction_hash(t))
                   for t in txns}
        missing = df["transaction_hash"].isna()
        df.loc[missing, "transaction_hash"] = (
            df.loc[missing, "transaction_id"].map(lambda i: id2hash.get(int(i))))
    df = df[df["transaction_hash"].notna()]
    rows = df.where(df.notna(), None).to_dict("records")
    return record_evidence_tests(con, rows)


def tested_hashes(con) -> set[str]:
    return {r[0] for r in con.execute(
        "SELECT DISTINCT transaction_hash FROM evidence_tests")}


def update_sample_assessments(con, rows: list[dict]) -> None:
    """Write testing/reuse assessment results back onto samples."""
    con.executemany(
        "UPDATE samples SET testing_status=?, reuse_status=?, reuse_reason=?, "
        "assertions_reused=?, assertions_to_perform=? WHERE sample_id=?",
        [(r["testing_status"], r["reuse_status"], r["reuse_reason"],
          r["assertions_reused"], r["assertions_to_perform"], int(r["sample_id"]))
         for r in rows])
    con.commit()


# -- red-flag alerts (Week 5) -------------------------------------------------
ALERT_COLS = ["entity_id", "alert_key", "transaction_hash", "alert_type", "severity",
              "alert_score", "description", "recommended_action"]


def save_alerts(con, engagement_id: int, alerts: list[dict]) -> int:
    """Replace all alerts for an engagement with a fresh detection run."""
    con.execute("DELETE FROM alerts WHERE engagement_id=?", (engagement_id,))
    con.executemany(
        f"INSERT INTO alerts (engagement_id, {', '.join(ALERT_COLS)}) "
        f"VALUES (?, {', '.join('?' * len(ALERT_COLS))})",
        [(engagement_id, *[a.get(c) for c in ALERT_COLS]) for a in alerts])
    con.commit()
    return len(alerts)


def read_alerts(con, engagement_id: int) -> list[dict]:
    df = read_sql("SELECT * FROM alerts WHERE engagement_id=? "
                  "ORDER BY alert_score DESC, alert_id", con, params=(engagement_id,))
    rows = df.astype(object).where(df.notna(), None).to_dict("records")
    return rows


# -- alert review workflow (V3) ----------------------------------------------
def read_alert_reviews(con, engagement_id: int) -> dict[str, dict]:
    """{alert_key: {status, note, reviewed_by, reviewed_at}}"""
    rows = con.execute("SELECT alert_key, status, note, reviewed_by, reviewed_at "
                       "FROM alert_reviews WHERE engagement_id=?",
                       (engagement_id,)).fetchall()
    return {k: {"status": st, "note": n, "reviewed_by": by, "reviewed_at": at}
            for k, st, n, by, at in rows}


def set_alert_review(con, engagement_id: int, alert_key: str, status: str,
                     note: str | None, reviewed_by: str | None) -> None:
    """
    Validate and record a review decision, and append it to review_logs.
    Raises ValueError (from engines.alert_review) for a disallowed change.
    """
    from engines.alert_review import OPEN, validate_review
    current = read_alert_reviews(con, engagement_id).get(alert_key, {}).get("status") or OPEN
    validate_review(current, status, note, reviewed_by)
    con.execute(
        "INSERT INTO alert_reviews (engagement_id, alert_key, status, note, "
        "reviewed_by, reviewed_at) VALUES (?,?,?,?,?,datetime('now')) "
        "ON CONFLICT(engagement_id, alert_key) DO UPDATE SET status=excluded.status, "
        "note=excluded.note, reviewed_by=excluded.reviewed_by, "
        "reviewed_at=excluded.reviewed_at",
        (engagement_id, alert_key, status, note, reviewed_by))
    log_change(con, engagement_id, "alert", alert_key, current, status, note,
               reviewed_by)


def log_change(con, engagement_id: int, object_type: str, object_key: str,
               from_status: str | None, to_status: str, note: str | None,
               changed_by: str | None) -> None:
    con.execute("INSERT INTO review_logs (engagement_id, object_type, object_key, "
                "from_status, to_status, note, changed_by) VALUES (?,?,?,?,?,?,?)",
                (engagement_id, object_type, object_key, from_status, to_status,
                 note, changed_by))
    con.commit()


def read_review_log(con, engagement_id: int) -> pd.DataFrame:
    return read_sql("SELECT changed_at, object_type, object_key, from_status, "
                    "to_status, note, changed_by FROM review_logs "
                    "WHERE engagement_id=? ORDER BY log_id", con,
                    params=(engagement_id,))


# -- fuzzy transaction links (V3) --------------------------------------------
LINK_STATUSES = ["Confirmed", "Rejected"]


def set_transaction_link(con, engagement_id: int, candidate: dict, status: str,
                         note: str | None, decided_by: str | None) -> None:
    """Record an auditor's decision on a fuzzy-match candidate (and log it)."""
    if status not in LINK_STATUSES:
        raise ValueError(f"Unknown link status '{status}'")
    if not (decided_by or "").strip():
        raise ValueError("A decision needs the reviewer's name")
    a, b = sorted([candidate["hash_a"], candidate["hash_b"]])
    row = con.execute("SELECT status FROM transaction_links WHERE engagement_id=? "
                      "AND hash_a=? AND hash_b=?", (engagement_id, a, b)).fetchone()
    con.execute(
        "INSERT INTO transaction_links (engagement_id, hash_a, hash_b, score, kind, "
        "reason, status, note, decided_by, decided_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,datetime('now')) "
        "ON CONFLICT(engagement_id, hash_a, hash_b) DO UPDATE SET "
        "status=excluded.status, note=excluded.note, decided_by=excluded.decided_by, "
        "decided_at=excluded.decided_at",
        (engagement_id, a, b, candidate.get("score"), candidate.get("kind"),
         candidate.get("reason"), status, note, decided_by))
    log_change(con, engagement_id, "link", f"{a} ~ {b}", row[0] if row else "Candidate",
               status, note, decided_by)


def read_transaction_links(con, engagement_id: int) -> pd.DataFrame:
    return read_sql("SELECT * FROM transaction_links WHERE engagement_id=? "
                    "ORDER BY decided_at", con, params=(engagement_id,))


def confirmed_links(con, engagement_id: int) -> list[tuple[str, str]]:
    return [(a, b) for a, b in con.execute(
        "SELECT hash_a, hash_b FROM transaction_links WHERE engagement_id=? "
        "AND status='Confirmed'", (engagement_id,))]


# -- sampling history (V3) ---------------------------------------------------
def record_sampling_run(con, engagement_id: int, method: str, params: dict,
                        run_by: str | None = None, note: str | None = None) -> int:
    """Snapshot the engagement's current samples as a new sampling run."""
    import json
    act = active_materiality(con, engagement_id) or {}
    smp = read_sql("SELECT * FROM samples WHERE engagement_id=?", con,
                   params=(engagement_id,))
    n_t = int((smp["sample_type"] == "Target").sum()) if len(smp) else 0
    cur = con.execute(
        "INSERT INTO sampling_runs (engagement_id, run_by, method, params, "
        "materiality_version_id, te, n_samples, n_target, n_other, note) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        (engagement_id, run_by or "system", method, json.dumps(params, sort_keys=True),
         act.get("version_id"), act.get("te"), len(smp), n_t, len(smp) - n_t, note))
    run_id = cur.lastrowid
    con.executemany(
        "INSERT INTO sample_history (run_id, entity_id, account_code, transaction_hash, "
        "sample_type, selection_reason, testing_status, reuse_status) "
        "VALUES (?,?,?,?,?,?,?,?)",
        [(run_id, int(r.entity_id), r.account_code, r.transaction_hash, r.sample_type,
          r.selection_reason, r.testing_status, r.reuse_status)
         for r in smp.itertuples()])
    con.commit()
    return run_id


def read_sampling_runs(con, engagement_id: int) -> pd.DataFrame:
    return read_sql("SELECT * FROM sampling_runs WHERE engagement_id=? "
                    "ORDER BY run_id DESC", con, params=(engagement_id,))


def read_run_samples(con, run_id: int) -> list[dict]:
    return read_sql("SELECT * FROM sample_history WHERE run_id=?", con,
                    params=(run_id,)).to_dict("records")


# -- audit adjustments (V3) --------------------------------------------------
ADJ_COLS = ["entity_id", "account_code", "account_type", "amount", "description",
            "posted_by"]


def add_adjustments(con, engagement_id: int, rows: list[dict]) -> int:
    for r in rows:
        if r.get("entity_id") in (None, "") or not str(r.get("account_code") or "").strip():
            raise ValueError("Each adjustment needs an entity and an account code")
        float(r.get("amount"))                       # raises if not numeric
    con.executemany(
        f"INSERT INTO audit_adjustments (engagement_id, {', '.join(ADJ_COLS)}) "
        f"VALUES (?, {', '.join('?' * len(ADJ_COLS))})",
        [(engagement_id, int(r["entity_id"]), str(r["account_code"]),
          r.get("account_type") or None, float(r["amount"]), r.get("description"),
          r.get("posted_by")) for r in rows])
    con.commit()
    return len(rows)


def read_adjustments(con, engagement_id: int) -> pd.DataFrame:
    return read_sql("SELECT * FROM audit_adjustments WHERE engagement_id=? "
                    "ORDER BY adjustment_id", con, params=(engagement_id,))


def delete_adjustment(con, engagement_id: int, adjustment_id: int) -> None:
    """Only adjustments not yet reflected in a materiality version can be deleted."""
    row = con.execute("SELECT applied_in_version FROM audit_adjustments WHERE "
                      "engagement_id=? AND adjustment_id=?",
                      (engagement_id, adjustment_id)).fetchone()
    if row and row[0] is not None:
        raise ValueError("Adjustment already applied to materiality version "
                         f"{row[0]}; post a reversing adjustment instead")
    con.execute("DELETE FROM audit_adjustments WHERE engagement_id=? AND "
                "adjustment_id=?", (engagement_id, adjustment_id))
    con.commit()


def mark_adjustments_applied(con, engagement_id: int, ids: list[int],
                             version_id: int) -> None:
    con.executemany("UPDATE audit_adjustments SET applied_in_version=? WHERE "
                    "engagement_id=? AND adjustment_id=?",
                    [(version_id, engagement_id, int(i)) for i in ids])
    con.commit()


# -- MUS (V3) ------------------------------------------------------------------
def save_mus_plans(con, engagement_id: int, plans: list[dict]) -> None:
    con.execute("DELETE FROM mus_plans WHERE engagement_id=?", (engagement_id,))
    con.executemany(
        "INSERT INTO mus_plans VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        [(engagement_id, int(p["entity_id"]), str(p["account_code"]), p["book_value"],
          p["sample_size"], p["interval"], p["confidence"], p["expected_misstatement"],
          p.get("random_start"), p.get("items_selected"), p.get("te")) for p in plans])
    con.commit()


def read_mus_plans(con, engagement_id: int) -> pd.DataFrame:
    return read_sql("SELECT * FROM mus_plans WHERE engagement_id=? ORDER BY "
                    "entity_id, account_code", con, params=(engagement_id,))


def set_audited_amounts(con, pairs: list[tuple[int, float | None]]) -> None:
    """(sample_id, audited_amount) pairs; None clears the value."""
    con.executemany("UPDATE samples SET audited_amount=? WHERE sample_id=?",
                    [(a, int(i)) for i, a in pairs])
    con.commit()


# -- ML anomaly scores (V3) -----------------------------------------------------
ANOMALY_COLS = ["transaction_hash", "entity_id", "account_code", "document_number",
                "counterparty_id", "transaction_date", "amount", "anomaly_score",
                "rank", "flagged", "factors"]


def save_anomaly_scores(con, engagement_id: int, rows: list[dict],
                        model: str | None = None) -> int:
    """Replace the engagement's anomaly scores with a fresh model run."""
    con.execute("DELETE FROM anomaly_scores WHERE engagement_id=?", (engagement_id,))
    con.executemany(
        f"INSERT INTO anomaly_scores (engagement_id, {', '.join(ANOMALY_COLS)}, model) "
        f"VALUES (?, {', '.join('?' * len(ANOMALY_COLS))}, ?)",
        [(engagement_id, *[int(r[c]) if c == "flagged" else r.get(c)
                           for c in ANOMALY_COLS], model) for r in rows])
    con.commit()
    return len(rows)


def read_anomaly_scores(con, engagement_id: int) -> pd.DataFrame:
    return read_sql("SELECT * FROM anomaly_scores WHERE engagement_id=? "
                    "ORDER BY rank", con, params=(engagement_id,))


def read_table(con, table: str) -> pd.DataFrame:
    return read_sql(f"SELECT * FROM {table}", con)
