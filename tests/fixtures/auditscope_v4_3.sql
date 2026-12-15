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
CREATE TABLE analytics_followups (
    engagement_id INTEGER, item_key TEXT, scope TEXT, item TEXT, stage TEXT,
    mgmt_explanation TEXT, auditor_analysis TEXT, status TEXT, risk_id INTEGER,
    further_procedure TEXT, updated_by TEXT, updated_at TEXT,
    PRIMARY KEY (engagement_id, item_key)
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
CREATE TABLE component_auditors (
    component_id INTEGER, engagement_id INTEGER, firm TEXT, partner TEXT,
    competence TEXT, independence TEXT, communications TEXT, work_assigned TEXT,
    component_materiality REAL, reporting_threshold REAL, status TEXT,
    involvement TEXT, findings TEXT, open_matters TEXT, updated_by TEXT,
    updated_at TEXT, PRIMARY KEY (engagement_id, component_id)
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
CREATE TABLE consol_datasets (
    cds_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER, kind TEXT,
    file_id INTEGER, sheets TEXT, version_no INTEGER, is_current INTEGER DEFAULT 1,
    unit TEXT, config TEXT, row_count INTEGER, imported_by TEXT, imported_at TEXT,
    note TEXT
);
CREATE TABLE consol_entries (
    cds_id INTEGER, row_id INTEGER, sheet TEXT, source_row INTEGER, entry_no TEXT,
    entry_type TEXT, kind TEXT, category TEXT, description TEXT, label TEXT, line TEXT,
    debit REAL, credit REAL, entities TEXT, PRIMARY KEY (cds_id, row_id)
);
CREATE TABLE consol_wp_lines (
    cds_id INTEGER, row_id INTEGER, sheet TEXT, source_row INTEGER, label TEXT,
    line TEXT, is_total INTEGER DEFAULT 0, entity_amounts TEXT, aggregate REAL,
    adj_dr REAL, adj_cr REAL, elim_dr REAL, elim_cr REAL, consolidated REAL,
    PRIMARY KEY (cds_id, row_id)
);
CREATE TABLE cross_check_results (
    result_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER, scope TEXT,
    ref_id INTEGER, entity_id INTEGER, check_id TEXT, check_name TEXT, status TEXT,
    account_code TEXT, field TEXT, method TEXT, expected REAL, actual REAL,
    difference REAL, source_ref TEXT, cause TEXT, item_key TEXT, run_by TEXT,
    run_at TEXT DEFAULT (datetime('now'))
);
INSERT INTO "cross_check_results" VALUES(1,1,'cross',NULL,NULL,'X-04','集团内部往来余额核对','Insufficient Data',NULL,NULL,NULL,NULL,NULL,NULL,NULL,'示例',NULL,'tester','2026-12-05 10:00:00');
INSERT INTO "cross_check_results" VALUES(2,1,'cross',NULL,NULL,'X-11','序时账收入与销项发票核对','Insufficient Data',NULL,NULL,NULL,NULL,NULL,NULL,NULL,'示例','X-11|示例集团有限公司||','tester','2026-12-14 10:00:00');
CREATE TABLE einvoices (
    einv_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER, entity_id INTEGER,
    file_id INTEGER, member TEXT, direction TEXT, invoice_number TEXT, invoice_type TEXT,
    issue_date TEXT, seller_name TEXT, seller_tax_id TEXT, buyer_name TEXT,
    buyer_tax_id TEXT, amount_ex_tax REAL, tax REAL, amount_inc_tax REAL,
    is_red INTEGER DEFAULT 0, original_number TEXT, remark TEXT, items TEXT, issues TEXT,
    imported_by TEXT, imported_at TEXT
);
INSERT INTO "einvoices" VALUES(1,1,1,NULL,'a.xml','销项','26310000000000000001','增值税专用发票','2026-06-30','示例集团有限公司',NULL,'示例客户有限公司',NULL,1000.0,130.0,1130.0,0,NULL,NULL,NULL,'[]','tester','2026-12-14 10:00:00');
CREATE TABLE engagement_settings (
    engagement_id INTEGER, key TEXT, value TEXT, updated_by TEXT, updated_at TEXT,
    PRIMARY KEY (engagement_id, key)
);
CREATE TABLE engagements (
    engagement_id   INTEGER PRIMARY KEY,
    group_name      TEXT, financial_year INTEGER, currency TEXT,
    industry        TEXT, risk_level TEXT, prepared_by TEXT, reviewed_by TEXT,
    created_at      TEXT DEFAULT (datetime('now'))
, client_name TEXT, project_name TEXT, period_start TEXT, period_end TEXT, presentation_currency TEXT, entity_type TEXT, listing_status TEXT, engagement_type TEXT, accounting_framework TEXT, auditing_framework TEXT, first_or_recurring TEXT, audit_scope_type TEXT, partner TEXT, team_members TEXT, status TEXT, acceptance_status TEXT, independence_status TEXT, engagement_letter_ref TEXT, jurisdiction TEXT);
INSERT INTO "engagements" VALUES(1,'示例集团',2026,'CNY',NULL,NULL,NULL,NULL,'2026-12-05 05:55:03','示例集团有限公司',NULL,'2026-01-01','2026-12-31',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,'CN');
CREATE TABLE entity_understanding (
    engagement_id INTEGER, entity_id INTEGER, topic TEXT, content TEXT,
    source TEXT, updated_by TEXT, updated_at TEXT,
    PRIMARY KEY (engagement_id, entity_id, topic)
);
CREATE TABLE evidence_tests (
    test_id INTEGER PRIMARY KEY AUTOINCREMENT, transaction_hash TEXT,
    tested_account TEXT, assertion TEXT, evidence_type TEXT,
    evidence_reference TEXT, test_result TEXT, prepared_by TEXT,
    reviewed_by TEXT, test_date TEXT
);
CREATE TABLE fx_rates (
    engagement_id INTEGER, entity_id INTEGER, currency TEXT, closing_rate REAL,
    average_rate REAL, historical_rate REAL, opening_rate REAL, opening_re_cny REAL,
    rate_source TEXT, updated_by TEXT, updated_at TEXT,
    PRIMARY KEY (engagement_id, entity_id)
);
CREATE TABLE ic_details (
    cds_id INTEGER, row_id INTEGER, sheet TEXT, source_row INTEGER, kind TEXT,
    company TEXT, counterparty TEXT, item TEXT, line TEXT, amount REAL, cost REAL,
    unsold REAL, note TEXT, PRIMARY KEY (cds_id, row_id)
);
CREATE TABLE je_flag_reviews (
    engagement_id INTEGER, flag_key TEXT, status TEXT, note TEXT,
    further_procedure INTEGER DEFAULT 0, reviewed_by TEXT, reviewed_at TEXT,
    PRIMARY KEY (engagement_id, flag_key)
);
CREATE TABLE je_flags (
    flag_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER, jds_id INTEGER,
    entity_id INTEGER, flag_key TEXT, rule TEXT, rule_name TEXT, severity TEXT,
    voucher_key TEXT, voucher_date TEXT, account_code TEXT, account_name TEXT,
    counterparty TEXT, description TEXT, amount REAL, source_row INTEGER, message TEXT,
    run_by TEXT, run_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE journal_datasets (
    jds_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER, entity_id INTEGER,
    source_file_id INTEGER, source_sheet TEXT, doc_kind TEXT, period_start TEXT,
    period_end TEXT, amount_unit TEXT, version_no INTEGER, is_current INTEGER DEFAULT 1,
    field_map TEXT, n_lines INTEGER, n_vouchers INTEGER, total_debit REAL,
    total_credit REAL, n_out_of_period INTEGER, excluded_rows TEXT, parse_issues TEXT,
    reconcile_basis TEXT, confirmed_by TEXT, confirmed_at TEXT, note TEXT
);
CREATE TABLE journal_lines (
    jline_id INTEGER PRIMARY KEY AUTOINCREMENT, jds_id INTEGER, engagement_id INTEGER,
    entity_id INTEGER, source_row INTEGER, voucher_date TEXT, period TEXT,
    voucher_type TEXT, voucher_no INTEGER, voucher_key TEXT, line_no TEXT,
    account_code TEXT, account_name TEXT, tb_account_code TEXT, fs_line TEXT,
    description TEXT, debit REAL, credit REAL, net REAL, currency TEXT, fc_amount REAL,
    rate REAL, counterparty TEXT, department TEXT, project TEXT, preparer TEXT,
    reviewer TEXT, poster TEXT, attachments INTEGER, source_doc TEXT, in_period INTEGER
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
INSERT INTO "legal_entities" VALUES(1,1,'示例集团有限公司','示例集团',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,'CNY',NULL,NULL,1,'是',NULL,NULL,NULL,NULL,NULL,NULL,NULL,'2026-12-14 04:04:41');
CREATE TABLE materiality_versions (
    version_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    engagement_id   INTEGER, benchmark_type TEXT, benchmark_amount REAL,
    percentage REAL, adjustment_factor REAL, te_percentage REAL, sad_percentage REAL,
    pm REAL, te REAL, sad REAL, reason_for_revision TEXT,
    is_active INTEGER DEFAULT 0, created_at TEXT DEFAULT (datetime('now')),
    created_by TEXT
, benchmark_source TEXT);
CREATE TABLE misstatement_lines (
    mis_id INTEGER, line_no INTEGER, account_code TEXT, account_name TEXT,
    fs_line TEXT, debit REAL, credit REAL, PRIMARY KEY (mis_id, line_no)
);
CREATE TABLE misstatements (
    mis_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER, mis_no TEXT,
    entity_id INTEGER, component_id INTEGER, type TEXT, kind TEXT, description TEXT,
    amount REAL, tax_effect REAL, disclosure_effect TEXT, found_by TEXT,
    evidence_ref TEXT, mgmt_response TEXT, status TEXT, qualitative INTEGER DEFAULT 0,
    qualitative_reason TEXT, prior_year INTEGER DEFAULT 0, auditor_evaluation TEXT,
    review_status TEXT, reviewed_by TEXT, risk_id INTEGER, source_key TEXT,
    created_by TEXT, created_at TEXT, updated_by TEXT, updated_at TEXT
);
CREATE TABLE mus_plans (
    engagement_id INTEGER, entity_id INTEGER, account_code TEXT,
    book_value REAL, sample_size INTEGER, interval REAL, confidence INTEGER,
    expected_misstatement REAL, random_start REAL, items_selected INTEGER,
    te REAL, PRIMARY KEY (engagement_id, entity_id, account_code)
);
CREATE TABLE pbc_requests (
    engagement_id INTEGER, request_id TEXT, entity_id INTEGER, component_id INTEGER,
    cycle TEXT, fs_line TEXT, risk_id INTEGER, procedure TEXT, item TEXT, purpose TEXT,
    reason TEXT, requested_on TEXT, due_on TEXT, owner TEXT, file_ids TEXT,
    status TEXT, follow_up TEXT, created_by TEXT, created_at TEXT, updated_by TEXT,
    updated_at TEXT, PRIMARY KEY (engagement_id, request_id)
);
CREATE TABLE populations (
    population_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    entity_id INTEGER, component_id INTEGER, jds_id INTEGER, fs_line TEXT,
    account_codes TEXT, objective TEXT, test_type TEXT, assertions TEXT,
    sampling_unit TEXT, side TEXT, period_start TEXT, period_end TEXT, n_items INTEGER,
    amount REAL, n_excluded INTEGER, excluded_amount REAL, exclusions TEXT,
    tb_amount REAL, completeness_status TEXT, completeness_note TEXT,
    is_current INTEGER DEFAULT 1, created_by TEXT, created_at TEXT
);
CREATE TABLE review_logs (
    log_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    object_type TEXT, object_key TEXT, from_status TEXT, to_status TEXT,
    note TEXT, changed_by TEXT, changed_at TEXT DEFAULT (datetime('now'))
);
INSERT INTO "review_logs" VALUES(1,1,'engagement','1',NULL,'created','创建审计项目','tester','2026-12-05 05:55:03');
CREATE TABLE risks (
    risk_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER, risk_no TEXT,
    level TEXT, kind TEXT, title TEXT, description TEXT, entity_id INTEGER,
    component_id INTEGER, fs_line TEXT, account_code TEXT, assertions TEXT,
    inherent_risk TEXT, control_risk TEXT, is_significant INTEGER DEFAULT 0,
    significance_reason TEXT, is_fraud INTEGER DEFAULT 0, rebutted INTEGER DEFAULT 0,
    rebuttal_reason TEXT, source TEXT, prompt_key TEXT, response TEXT,
    procedures TEXT, test_results TEXT, findings TEXT, status TEXT,
    created_by TEXT, created_at TEXT, updated_by TEXT, updated_at TEXT
);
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
, population_id INTEGER, selection_kind TEXT);
INSERT INTO "samples" VALUES(1,1,1,'6001','abc','Target','amount >= TE',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL);
CREATE TABLE sampling_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    run_at TEXT DEFAULT (datetime('now')), run_by TEXT, method TEXT,
    params TEXT, materiality_version_id INTEGER, te REAL,
    n_samples INTEGER, n_target INTEGER, n_other INTEGER, note TEXT
);
CREATE TABLE scoping_decisions (
    decision_id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id INTEGER,
    component_id INTEGER, version_no INTEGER, is_current INTEGER DEFAULT 1,
    shares TEXT, financial_pointer TEXT, financial_significance INTEGER,
    risk_significance INTEGER, significance TEXT, significant_risks TEXT,
    other_factors TEXT, work_type TEXT, specific_scope TEXT,
    component_materiality REAL, component_te REAL, reporting_threshold REAL,
    rationale TEXT, change_reason TEXT, materiality_version_id INTEGER,
    decided_by TEXT, decided_at TEXT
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
, source TEXT, journal_line_id INTEGER, population_id INTEGER, description TEXT);
INSERT INTO "transactions" VALUES(1,1,'6001',NULL,NULL,NULL,NULL,NULL,NULL,1000.0,NULL,NULL,NULL,'abc',NULL,NULL,NULL,NULL);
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
CREATE INDEX ix_journal_lines_ds ON journal_lines (jds_id);
CREATE UNIQUE INDEX ux_einvoices ON einvoices (engagement_id, entity_id,
                                                             invoice_number);
DELETE FROM "sqlite_sequence";
INSERT INTO "sqlite_sequence" VALUES('assertion_requirements',14);
INSERT INTO "sqlite_sequence" VALUES('review_logs',1);
INSERT INTO "sqlite_sequence" VALUES('samples',1);
INSERT INTO "sqlite_sequence" VALUES('legal_entities',1);
INSERT INTO "sqlite_sequence" VALUES('cross_check_results',2);
INSERT INTO "sqlite_sequence" VALUES('einvoices',1);
COMMIT;
