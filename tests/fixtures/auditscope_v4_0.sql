BEGIN TRANSACTION;
CREATE TABLE account_mappings (
    engagement_id INTEGER, entity_id INTEGER, client_code TEXT, client_name TEXT,
    std_id TEXT, std_code TEXT, std_name TEXT, fs_line TEXT, method TEXT,
    score REAL, status TEXT, mapping_version INTEGER DEFAULT 1, reason TEXT,
    decided_by TEXT, decided_at TEXT,
    PRIMARY KEY (engagement_id, entity_id, client_code)
);
CREATE TABLE accounts (
    account_id INTEGER PRIMARY KEY, entity_id INTEGER, account_code TEXT,
    account_name TEXT, account_type TEXT, balance REAL, movement REAL,
    risk_rating TEXT,
    testing_required INTEGER, testing_type TEXT, testing_reason TEXT
, source TEXT);
CREATE TABLE alert_reviews (
    engagement_id INTEGER, alert_key TEXT, status TEXT, note TEXT,
    reviewed_by TEXT, reviewed_at TEXT,
    PRIMARY KEY (engagement_id, alert_key)
);
CREATE TABLE alerts (
    alert_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    entity_id INTEGER, alert_key TEXT, transaction_hash TEXT, alert_type TEXT,
    severity TEXT, alert_score REAL, description TEXT, recommended_action TEXT,
    created_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE anomaly_scores (
    engagement_id INTEGER, transaction_hash TEXT, entity_id INTEGER,
    account_code TEXT, document_number TEXT, counterparty_id TEXT,
    transaction_date TEXT, amount REAL, anomaly_score REAL, rank INTEGER,
    flagged INTEGER, factors TEXT, model TEXT,
    scored_at TEXT DEFAULT (datetime('now')),
    PRIMARY KEY (engagement_id, transaction_hash)
);
CREATE TABLE assertion_requirements (
    req_id INTEGER PRIMARY KEY AUTOINCREMENT, account_type TEXT,
    assertion TEXT, is_required INTEGER DEFAULT 1
);
INSERT INTO "assertion_requirements" VALUES(1,'Revenue','Occurrence',1);
INSERT INTO "assertion_requirements" VALUES(2,'Revenue','Accuracy',1);
INSERT INTO "assertion_requirements" VALUES(3,'Revenue','Cutoff',1);
INSERT INTO "assertion_requirements" VALUES(4,'Revenue','Completeness',1);
INSERT INTO "assertion_requirements" VALUES(5,'Asset','Existence',1);
INSERT INTO "assertion_requirements" VALUES(6,'Asset','Valuation',1);
INSERT INTO "assertion_requirements" VALUES(7,'Asset','Accuracy',1);
INSERT INTO "assertion_requirements" VALUES(8,'Asset','Rights',1);
INSERT INTO "assertion_requirements" VALUES(9,'Expense','Occurrence',1);
INSERT INTO "assertion_requirements" VALUES(10,'Expense','Accuracy',1);
INSERT INTO "assertion_requirements" VALUES(11,'Expense','Cutoff',1);
INSERT INTO "assertion_requirements" VALUES(12,'Liability','Completeness',1);
INSERT INTO "assertion_requirements" VALUES(13,'Liability','Valuation',1);
INSERT INTO "assertion_requirements" VALUES(14,'Liability','Rights',1);
CREATE TABLE audit_adjustments (
    adjustment_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    entity_id INTEGER, account_code TEXT, account_type TEXT, amount REAL,
    description TEXT, posted_by TEXT, posted_at TEXT DEFAULT (datetime('now')),
    applied_in_version INTEGER
);
CREATE TABLE audit_components (
    component_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    component_name TEXT, basis TEXT, significance TEXT, significance_reason TEXT,
    status TEXT, decided_by TEXT, decided_at TEXT, note TEXT
);
CREATE TABLE component_entities (
    component_id INTEGER, entity_id INTEGER,
    PRIMARY KEY (component_id, entity_id)
);
CREATE TABLE components (
    entity_id INTEGER PRIMARY KEY, engagement_id INTEGER, entity_name TEXT,
    revenue REAL, pbt REAL, assets REAL, liabilities REAL, risk_rating TEXT,
    prior_year_adjustment REAL,
    contribution_pct REAL, scope_decision TEXT, scope_reason TEXT
, source TEXT);
CREATE TABLE engagements (
    engagement_id   INTEGER PRIMARY KEY,
    group_name      TEXT, financial_year INTEGER, currency TEXT,
    industry        TEXT, risk_level TEXT, prepared_by TEXT, reviewed_by TEXT,
    created_at      TEXT DEFAULT (datetime('now'))
, client_name TEXT, project_name TEXT, period_start TEXT, period_end TEXT, presentation_currency TEXT, entity_type TEXT, listing_status TEXT, engagement_type TEXT, accounting_framework TEXT, auditing_framework TEXT, first_or_recurring TEXT, audit_scope_type TEXT, partner TEXT, team_members TEXT, status TEXT, acceptance_status TEXT, independence_status TEXT, engagement_letter_ref TEXT, jurisdiction TEXT);
INSERT INTO "engagements" VALUES(1,'示例集团',2026,'CNY',NULL,NULL,NULL,NULL,'2026-12-05 05:55:03','示例集团有限公司',NULL,'2026-01-01','2026-12-31',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,'CN');
CREATE TABLE evidence_tests (
    test_id INTEGER PRIMARY KEY AUTOINCREMENT, transaction_hash TEXT,
    tested_account TEXT, assertion TEXT, evidence_type TEXT,
    evidence_reference TEXT, test_result TEXT, prepared_by TEXT,
    reviewed_by TEXT, test_date TEXT
);
CREATE TABLE legal_entities (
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
CREATE TABLE materiality_versions (
    version_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    engagement_id   INTEGER, benchmark_type TEXT, benchmark_amount REAL,
    percentage REAL, adjustment_factor REAL, te_percentage REAL, sad_percentage REAL,
    pm REAL, te REAL, sad REAL, reason_for_revision TEXT,
    is_active INTEGER DEFAULT 0, created_at TEXT DEFAULT (datetime('now')),
    created_by TEXT
, benchmark_source TEXT);
CREATE TABLE mus_plans (
    engagement_id INTEGER, entity_id INTEGER, account_code TEXT,
    book_value REAL, sample_size INTEGER, interval REAL, confidence INTEGER,
    expected_misstatement REAL, random_start REAL, items_selected INTEGER,
    te REAL, PRIMARY KEY (engagement_id, entity_id, account_code)
);
CREATE TABLE review_logs (
    log_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    object_type TEXT, object_key TEXT, from_status TEXT, to_status TEXT,
    note TEXT, changed_by TEXT, changed_at TEXT DEFAULT (datetime('now'))
);
INSERT INTO "review_logs" VALUES(1,1,'engagement','1',NULL,'created','创建审计项目','tester','2026-12-05 05:55:03');
CREATE TABLE sample_history (
    run_id INTEGER, entity_id INTEGER, account_code TEXT, transaction_hash TEXT,
    sample_type TEXT, selection_reason TEXT, testing_status TEXT, reuse_status TEXT
);
CREATE TABLE samples (
    sample_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    entity_id INTEGER, account_code TEXT, transaction_hash TEXT,
    sample_type TEXT, selection_reason TEXT, selected_by TEXT,
    selected_at TEXT, testing_status TEXT, reuse_status TEXT,
    reuse_reason TEXT, assertions_reused TEXT, assertions_to_perform TEXT,
    book_amount REAL, audited_amount REAL
);
INSERT INTO "samples" VALUES(1,1,1,'6001','abc','Target','amount >= TE',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL);
CREATE TABLE sampling_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    run_at TEXT DEFAULT (datetime('now')), run_by TEXT, method TEXT,
    params TEXT, materiality_version_id INTEGER, te REAL,
    n_samples INTEGER, n_target INTEGER, n_other INTEGER, note TEXT
);
CREATE TABLE scoping_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    run_at TEXT DEFAULT (datetime('now')), run_by TEXT,
    materiality_version_id INTEGER, te REAL, sad REAL,
    full_scope_components INTEGER, accounts_to_test INTEGER, note TEXT
);
CREATE TABLE source_blobs (
    file_id INTEGER PRIMARY KEY, content BLOB
);
CREATE TABLE source_files (
    file_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    original_name TEXT, file_hash TEXT, file_type TEXT, doc_type TEXT,
    doc_stage TEXT, entity_id INTEGER, period_start TEXT, period_end TEXT,
    currency TEXT, amount_unit TEXT, uploaded_by TEXT,
    uploaded_at TEXT DEFAULT (datetime('now')), data_version INTEGER,
    parsing_config TEXT, mapping_config TEXT, validation_status TEXT,
    status TEXT, note TEXT, size_bytes INTEGER
);
CREATE TABLE tb_datasets (
    dataset_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    entity_id INTEGER, source_file_id INTEGER, source_sheet TEXT, tb_kind TEXT,
    tb_stage TEXT, period_start TEXT, period_end TEXT, currency TEXT,
    amount_unit TEXT, unit_in_file TEXT, entity_in_file TEXT, version_no INTEGER,
    is_current INTEGER DEFAULT 1, is_complete_ledger TEXT, sign_convention TEXT,
    coa_segments TEXT, field_sources TEXT, parse_issues TEXT, confirmed_by TEXT,
    confirmed_at TEXT DEFAULT (datetime('now')), note TEXT
);
CREATE TABLE tb_lines (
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
CREATE TABLE transaction_links (
    engagement_id INTEGER, hash_a TEXT, hash_b TEXT, score REAL, kind TEXT,
    reason TEXT, status TEXT, note TEXT, decided_by TEXT, decided_at TEXT,
    PRIMARY KEY (engagement_id, hash_a, hash_b)
);
CREATE TABLE transactions (
    transaction_id INTEGER PRIMARY KEY, entity_id INTEGER, account_code TEXT,
    transaction_date TEXT, document_number TEXT, invoice_number TEXT,
    contract_number TEXT, bank_reference_number TEXT, counterparty_id TEXT,
    amount REAL, currency TEXT, debit_account TEXT, credit_account TEXT,
    transaction_hash TEXT
);
INSERT INTO "transactions" VALUES(1,1,'6001',NULL,NULL,NULL,NULL,NULL,NULL,1000.0,NULL,NULL,NULL,'abc');
CREATE TABLE validation_followups (
    engagement_id INTEGER, item_key TEXT, mgmt_explanation TEXT,
    auditor_response TEXT, follow_up_status TEXT, updated_by TEXT,
    updated_at TEXT DEFAULT (datetime('now')),
    PRIMARY KEY (engagement_id, item_key)
);
CREATE TABLE validation_results (
    result_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    dataset_id INTEGER, entity_id INTEGER, check_id TEXT, check_name TEXT,
    status TEXT, account_code TEXT, field TEXT, method TEXT, expected REAL,
    actual REAL, difference REAL, source_ref TEXT, cause TEXT,
    standard_refs TEXT, item_key TEXT, run_at TEXT DEFAULT (datetime('now'))
);
CREATE INDEX ix_tb_lines_ds ON tb_lines (dataset_id);
DELETE FROM "sqlite_sequence";
INSERT INTO "sqlite_sequence" VALUES('assertion_requirements',14);
INSERT INTO "sqlite_sequence" VALUES('review_logs',1);
INSERT INTO "sqlite_sequence" VALUES('samples',1);
COMMIT;
