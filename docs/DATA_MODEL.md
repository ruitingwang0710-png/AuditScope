# AuditScope - Data Model (ERD)

**Database:** SQLite, one file per engagement plus a registry (V4.0: client data intake tables; V4.1: planning and fieldwork tables; V4.2: the client's consolidation; V4.3: e-invoices; V4.4: bank statements; V4.5: data security - see those sections)
All amounts are stored as decimals; every table carries `created_at`.
`transaction_hash` is the **business key** that threads through sampling, evidence
and alerts.

---

## ERD

```mermaid
erDiagram
    ENGAGEMENTS ||--o{ MATERIALITY_VERSIONS : has
    ENGAGEMENTS ||--o{ COMPONENTS : contains
    ENGAGEMENTS ||--o{ SAMPLES : scopes
    ENGAGEMENTS ||--o{ ALERTS : raises
    COMPONENTS  ||--o{ ACCOUNTS : "has TB"
    COMPONENTS  ||--o{ TRANSACTIONS : records
    ACCOUNTS    ||--o{ TRANSACTIONS : "posts to"
    TRANSACTIONS ||--o{ SAMPLES : "selected as"
    TRANSACTIONS ||--o{ EVIDENCE_TESTS : "tested in"
    TRANSACTIONS ||--o{ ALERTS : "flagged in"
    SAMPLES     ||--o{ EVIDENCE_TESTS : "produces"
    ASSERTION_REQUIREMENTS ||--o{ EVIDENCE_TESTS : "governs reuse"

    ENGAGEMENTS {
        int engagement_id PK
        string group_name
        int financial_year
        string currency
        string industry
        string risk_level
        string prepared_by
        string reviewed_by
        datetime created_at
    }
    MATERIALITY_VERSIONS {
        int version_id PK
        int engagement_id FK
        string benchmark_type
        real benchmark_amount
        real percentage
        real adjustment_factor
        real pm
        real te
        real sad
        string reason_for_revision
        int is_active
        datetime created_at
        string created_by
    }
    COMPONENTS {
        int entity_id PK
        int engagement_id FK
        string entity_name
        real revenue
        real pbt
        real assets
        real liabilities
        string risk_rating
        real prior_year_adjustment
        real contribution_pct
        string scope_decision
        string scope_reason
    }
    ACCOUNTS {
        int account_id PK
        int entity_id FK
        string account_code
        string account_name
        string account_type
        real balance
        real movement
        string risk_rating
        int testing_required
        string testing_type
        string testing_reason
    }
    TRANSACTIONS {
        int transaction_id PK
        int entity_id FK
        string account_code
        date transaction_date
        string document_number
        string invoice_number
        string contract_number
        string bank_reference_number
        string counterparty_id
        real amount
        string currency
        string debit_account
        string credit_account
        string transaction_hash
    }
    SAMPLES {
        int sample_id PK
        int engagement_id FK
        int entity_id FK
        string account_code
        string transaction_hash
        string sample_type
        string selection_reason
        string selected_by
        datetime selected_at
        string testing_status
        string reuse_status
    }
    EVIDENCE_TESTS {
        int test_id PK
        string transaction_hash
        string tested_account
        string assertion
        string evidence_type
        string evidence_reference
        string test_result
        string prepared_by
        string reviewed_by
        date test_date
    }
    ASSERTION_REQUIREMENTS {
        int req_id PK
        string account_type
        string assertion
        int is_required
    }
    ALERTS {
        int alert_id PK
        int engagement_id FK
        string transaction_hash
        string alert_type
        string severity
        real alert_score
        string description
        string recommended_action
        datetime created_at
    }
```

---

## Core tables

### 1. engagements - audit engagement
Entry point; isolates data across multiple groups.

| Field | Type | Notes |
|---|---|---|
| engagement_id | INTEGER PK | |
| group_name | TEXT | e.g. ABC Holdings Ltd |
| financial_year | INTEGER | e.g. 2026 |
| currency | TEXT | reporting currency |
| industry | TEXT | |
| risk_level | TEXT | Low / Medium / High |
| prepared_by / reviewed_by | TEXT | preparer / reviewer |
| created_at | DATETIME | |

### 2. materiality_versions - materiality (revisable)
Each recalculation writes a row; `is_active = 1` is the live version.

| Field | Type | Notes |
|---|---|---|
| version_id | INTEGER PK | |
| engagement_id | INTEGER FK | |
| benchmark_type | TEXT | PBT / Revenue / Assets / Equity |
| benchmark_amount | REAL | |
| percentage | REAL | benchmark percentage |
| adjustment_factor | REAL | |
| pm / te / sad | REAL | computed results |
| reason_for_revision | TEXT | e.g. "After audit adjustment" |
| is_active | INTEGER | whether currently live; a Reviewer can switch it (logged in `review_logs`) |
| created_at | DATETIME | |
| created_by | TEXT | signed-in user who saved the version (V3.10; added to older databases on open) |

### 3. components - group entities (with scope decision)

| Field | Type | Notes |
|---|---|---|
| entity_id | INTEGER PK | |
| engagement_id | INTEGER FK | |
| entity_name | TEXT | |
| revenue / pbt / assets / liabilities | REAL | entity financials |
| risk_rating | TEXT | Low / Medium / High |
| prior_year_adjustment | REAL | |
| contribution_pct | REAL | engine writeback: contribution |
| scope_decision | TEXT | Full / Specific / Analytical / Out |
| scope_reason | TEXT | engine writeback: rationale |

### 4. accounts - trial-balance accounts (with testing decision)

| Field | Type | Notes |
|---|---|---|
| account_id | INTEGER PK | |
| entity_id | INTEGER FK | |
| account_code / account_name | TEXT | |
| account_type | TEXT | Revenue / Asset / Liability / Expense / Equity |
| balance / movement | REAL | |
| risk_rating | TEXT | |
| testing_required | INTEGER | engine writeback 0/1 |
| testing_type | TEXT | Target+NSS / NSS / Specific / None |
| testing_reason | TEXT | engine writeback rationale |

### 5. transactions - transaction detail (core)
`transaction_hash` is generated by Module 6 and is the cross-table business key.

| Field | Type | Notes |
|---|---|---|
| transaction_id | INTEGER PK | row-level technical key |
| entity_id | INTEGER FK | |
| account_code | TEXT | |
| transaction_date | DATE | |
| document_number | TEXT | voucher number |
| invoice_number | TEXT | |
| contract_number | TEXT | |
| bank_reference_number | TEXT | |
| counterparty_id | TEXT | |
| amount | REAL | |
| currency | TEXT | |
| debit_account / credit_account | TEXT | |
| transaction_hash | TEXT | unique transaction ID (business key) |

### 6. samples - sampling results

| Field | Type | Notes |
|---|---|---|
| sample_id | INTEGER PK | |
| engagement_id / entity_id | INTEGER FK | |
| account_code | TEXT | |
| transaction_hash | TEXT | points to the selected transaction |
| sample_type | TEXT | Target / NSS / Reuse Candidate |
| selection_reason | TEXT | why selected |
| selected_by | TEXT | |
| selected_at | DATETIME | |
| testing_status | TEXT | Not tested / Tested |
| reuse_status | TEXT | Reusable / Partially reusable / Not reusable / - |
| reuse_reason | TEXT | explanation of the reuse decision (Week 4) |
| assertions_reused | TEXT | required assertions covered by evidence from other accounts |
| assertions_to_perform | TEXT | required assertions still to test on this sample |

### 7. evidence_tests - test evidence (basis for reuse)
The same hash can have multiple rows (different accounts / assertions).

| Field | Type | Notes |
|---|---|---|
| test_id | INTEGER PK | |
| transaction_hash | TEXT | |
| tested_account | TEXT | account it was tested under |
| assertion | TEXT | Occurrence / Existence / Accuracy / Valuation / Cutoff / Completeness / Rights |
| evidence_type | TEXT | invoice / contract / bank slip ... |
| evidence_reference | TEXT | working-paper reference |
| test_result | TEXT | Pass / Exception |
| prepared_by / reviewed_by | TEXT | |
| test_date | DATE | |

### 8. alerts - red-flag alerts (V2)

| Field | Type | Notes |
|---|---|---|
| alert_id | INTEGER PK | |
| engagement_id | INTEGER FK | |
| entity_id | INTEGER | component the alert relates to (Week 5) |
| transaction_hash | TEXT | related transaction (nullable; concentration is aggregate) |
| alert_type | TEXT | DUPLICATE_INVOICE / DUPLICATE_CONTRACT / DUPLICATE_BANK_REF / SAME_AMOUNT_FREQUENCY / MISSING_CONTRACT / MISSING_BANK_RECEIPT / PERIOD_END_CONCENTRATION / COUNTERPARTY_CONCENTRATION |
| severity | TEXT | Low / Medium / High |
| alert_score | REAL | 0-100 |
| description | TEXT | |
| recommended_action | TEXT | |
| created_at | DATETIME | |

---

## Supporting tables

### assertion_requirements - account type -> required assertions (drives reuse)
Defines which assertions each account type must cover, used by the Evidence Reuse
Tracker for the coverage comparison.

| account_type | Required assertions (example) |
|---|---|
| Revenue | Occurrence, Accuracy, Cutoff, Completeness |
| Asset (AR) | Existence, Valuation, Accuracy, Rights |
| Expense | Occurrence, Accuracy, Cutoff |
| Liability | Completeness, Valuation, Rights |

### alert_reviews - review decision per alert (V3)
Keyed by `(engagement_id, alert_key)`; `alert_key` is a stable hash of rule +
subject (transaction hash, or entity / account type for aggregate rules), so a
decision survives re-running detection.

| Field | Type | Notes |
|---|---|---|
| engagement_id | INTEGER | |
| alert_key | TEXT | also stored on `alerts.alert_key` |
| status | TEXT | Open / Under review / Cleared / Escalated |
| note | TEXT | rationale (required for Cleared / Escalated) |
| reviewed_by / reviewed_at | TEXT | |

### transaction_links - fuzzy-match decisions (V3)
Keyed by `(engagement_id, hash_a, hash_b)` with the two hashes sorted.

| Field | Type | Notes |
|---|---|---|
| hash_a / hash_b | TEXT | the two transaction hashes |
| score / kind / reason | REAL / TEXT / TEXT | from the fuzzy matcher |
| status | TEXT | Confirmed / Rejected |
| note / decided_by / decided_at | TEXT | |

Confirmed links are applied with union-find, so evidence on any hash in a
linked group counts for all of them.

### review_logs - append-only review trail (V3)

| Field | Type | Notes |
|---|---|---|
| log_id | INTEGER PK | |
| engagement_id | INTEGER | |
| object_type / object_key | TEXT | `alert` / `ALR-...`, `link` / `TXN-a ~ TXN-b`, `scope` / `Account: ...`, or `materiality` / `active version` |
| from_status / to_status | TEXT | |
| note / changed_by / changed_at | TEXT | |

### sampling_runs - one row per sampling run (V3.4)

| Field | Type | Notes |
|---|---|---|
| run_id | INTEGER PK | |
| engagement_id | INTEGER | |
| run_at / run_by | TEXT | run_by = signed-in user |
| method | TEXT | NSS / MUS |
| params | TEXT | JSON: sample size, red-flag threshold, MUS confidence ... |
| materiality_version_id / te | INTEGER / REAL | materiality the run used |
| n_samples / n_target / n_other | INTEGER | |
| note | TEXT | optional reason for the run |

### scoping_runs - one row per scoping run (V3.10)

| Field | Type | Notes |
|---|---|---|
| run_id | INTEGER PK | |
| engagement_id | INTEGER | |
| run_at / run_by | TEXT | |
| materiality_version_id | INTEGER | active version whose TE / SAD the run used; NULL if TE / SAD were entered by hand |
| te / sad | REAL | thresholds used |
| full_scope_components / accounts_to_test | INTEGER | outcome counts |
| note | TEXT | e.g. the reason for a re-scope |

Comparing the latest run's `materiality_version_id` with the active version
tells the dashboard (and page 3) when scope no longer matches materiality.

### sample_history - copy of each run's samples (V3.4)

| Field | Type | Notes |
|---|---|---|
| run_id | INTEGER | -> sampling_runs |
| entity_id / account_code / transaction_hash | | comparison key between runs |
| sample_type / selection_reason / testing_status / reuse_status | TEXT | as selected in that run |

### audit_adjustments - adjustment lines (V3.5)

| Field | Type | Notes |
|---|---|---|
| adjustment_id | INTEGER PK | |
| engagement_id / entity_id / account_code | | |
| account_type | TEXT | Revenue / Expense / Asset / Liability |
| amount | REAL | signed: + increases the account as presented |
| description / posted_by / posted_at | TEXT | |
| applied_in_version | INTEGER | materiality version that applied it; NULL = pending |

### mus_plans - MUS plan per account population (V3.6)

| Field | Type | Notes |
|---|---|---|
| engagement_id / entity_id / account_code | | |
| book_value / sample_size / interval | REAL / INTEGER / REAL | n = BV x RF / (TE - EM x EF), J = BV / n |
| confidence / expected_misstatement / te | | planning inputs |
| random_start / items_selected | REAL / INTEGER | |

`samples` also carries `book_amount` and `audited_amount` for the MUS
evaluation.

### anomaly_scores - ML anomaly ranking (V3.8)

| Field | Type | Notes |
|---|---|---|
| engagement_id / transaction_hash | PK | one row per unique transaction |
| entity_id / account_code / document_number / counterparty_id / transaction_date / amount | | for display |
| anomaly_score | REAL | 0-100, 100 = most unusual in the population |
| rank / flagged | INTEGER | flagged rows are also ML_ANOMALY alerts |
| factors | TEXT | top contributing features in plain words |
| model / scored_at | TEXT | e.g. `IsolationForest n_estimators=300 seed=2026 top_share=0.05` |

### Dashboard (V3.9) - no new tables
The dashboard is derived on read from the tables above: `components` /
`accounts` (scope), `materiality_versions`, `samples` (testing and reuse
status, audited amounts), `alerts` + `alert_reviews`, `transaction_links`,
`mus_plans`, `audit_adjustments` (`applied_in_version` NULL = not yet
re-scoped), `scoping_runs.materiality_version_id` (scope decided under a
version that is no longer active), `sampling_runs.materiality_version_id` / `run_at` (stale-sample
check against the active version, `alerts.created_at` and scope entries in
`review_logs`) and `review_logs` (activity feed).

---

## Client data intake (V4.0, P0)

V4.0 adds the tables behind modules 1-3: original files, legal entities and
audit components, standardised trial balances with data versions, check
results, and account mappings. All are created by `db.init_db` with
`CREATE TABLE IF NOT EXISTS`, so an existing database gains them on open.

```mermaid
erDiagram
    ENGAGEMENTS ||--o{ SOURCE_FILES : receives
    SOURCE_FILES ||--|| SOURCE_BLOBS : "original bytes"
    ENGAGEMENTS ||--o{ LEGAL_ENTITIES : "group structure"
    ENGAGEMENTS ||--o{ AUDIT_COMPONENTS : "auditor decides"
    AUDIT_COMPONENTS ||--o{ COMPONENT_ENTITIES : contains
    LEGAL_ENTITIES ||--o{ COMPONENT_ENTITIES : "belongs to"
    LEGAL_ENTITIES ||--o{ TB_DATASETS : "one per import (version)"
    SOURCE_FILES ||--o{ TB_DATASETS : "parsed into"
    TB_DATASETS ||--o{ TB_LINES : "standardised rows"
    TB_DATASETS ||--o{ VALIDATION_RESULTS : "checked by"
    VALIDATION_RESULTS ||--o| VALIDATION_FOLLOWUPS : "item_key"
    LEGAL_ENTITIES ||--o{ ACCOUNT_MAPPINGS : "client code -> reference"
    AUDIT_COMPONENTS ||--o| COMPONENTS : "prepare_scoping (source='tb')"
```

### Sign convention
`net = debit - credit` everywhere (`opening_net_balance`, `closing_net_balance`).
Amounts are stored in yuan after the unit chosen at import (元/千元/万元/百万元/亿元)
is applied; `tb_datasets.amount_unit` records that unit and `unit_in_file`
what the file said. Statement-line amounts are derived (`net x line sign`),
never stored.

### source_files / source_blobs - client documents as received

| Field | Type | Notes |
|---|---|---|
| file_id | INTEGER PK | |
| original_name, file_type, size_bytes | TEXT / INTEGER | as uploaded |
| file_hash | TEXT | SHA-256; an identical upload is reported, not stored twice |
| doc_type | TEXT | 科目余额表 / 集团架构及子公司清单 / 财务报表 / 科目组成及明细 … (`intake.DOC_TYPES`) |
| doc_stage, entity_id, period_start/end, currency, amount_unit | TEXT | what the file is, as far as known |
| uploaded_by / uploaded_at | TEXT | |
| status, note, validation_status, parsing_config, mapping_config, data_version | TEXT | intake bookkeeping |
| source_blobs.content | BLOB | the original bytes (`file_id` PK) |

### legal_entities - group structure (client information + auditor's view)

| Field | Type | Notes |
|---|---|---|
| entity_id | INTEGER PK | |
| entity_name, short_name, uscc, registered_place | TEXT | `uscc` = 统一社会信用代码 (18 characters, format checked) |
| parent_name, direct_pct, indirect_pct, voting_pct | TEXT / REAL | ownership chain |
| is_parent | INTEGER | 1 for the reporting parent |
| functional_currency, segment, region, finance_system, coa_segments | TEXT | `coa_segments` e.g. `4-2-2` |
| client_in_scope | TEXT | what the client's list says (是 / 否) |
| auditor_scope_view, control_basis, scope_basis | TEXT | the auditor's view (纳入 / 不纳入 / 待评价) and why; it overrides the client's list |
| scope_change, scope_change_date, scope_change_reason | TEXT | acquisitions / disposals in the period |
| source, updated_by, updated_at | TEXT | |

### audit_components / component_entities - components decided by the auditor

| Field | Type | Notes |
|---|---|---|
| component_id | INTEGER PK | |
| component_name, basis | TEXT | basis: 法律实体 / 多个法律实体 / 业务板块/职能 / 地区 / 其他 |
| significance, significance_reason | TEXT | the auditor's assessment in current CSA 1401 terms: 重要组成部分 (financial significance, or likely significant risk) / 非重要组成部分 / 待评价 |
| status | TEXT | 建议 (system suggestion) / 已确认 |
| decided_by / decided_at, note | TEXT | |
| component_entities (component_id, entity_id) | PK | many entities per component |

### tb_datasets - one row per confirmed import (a data version)

| Field | Type | Notes |
|---|---|---|
| dataset_id | INTEGER PK | |
| entity_id, source_file_id, source_sheet | | where it came from |
| tb_kind | TEXT | 本期 / 上期 |
| tb_stage | TEXT | 初步 / 审定前 / 客户调整后 / 最终 |
| version_no, is_current | INTEGER | per (entity, kind): 1, 2, 3 …; old versions are kept |
| period_start/end, currency, amount_unit, unit_in_file, entity_in_file | TEXT | confirmed values and what the file said |
| is_complete_ledger | TEXT | 是 / 否 / 不确定 - decides Failed vs Warning vs N/A for TB-01..03 |
| sign_convention, coa_segments | TEXT | single signed column; coding scheme |
| field_sources | TEXT (JSON) | per field: client column / calculated / missing |
| parse_issues | TEXT (JSON) | rows or cells that could not be read |
| confirmed_by / confirmed_at, note | TEXT | |

### tb_lines - the standardised trial balance

| Field | Type | Notes |
|---|---|---|
| line_id | INTEGER PK | |
| dataset_id, engagement_id, entity_id | INTEGER | index `ix_tb_lines_ds` on dataset_id |
| source_file_id, source_sheet, source_row | | traceable to the original cell row |
| account_code, account_name, auxiliary_dimension | TEXT | auxiliary = 客户 / 供应商 / 部门 … |
| parent_account_code, account_level, is_leaf_account, root_code | | from `engines/account_tree` |
| root_inferred, hierarchy_source, client_level | | how the parent was found; the client's level column kept for comparison |
| opening/closing _debit/_credit _balance, period_debit/credit, ytd_debit/credit | REAL | in yuan |
| opening_net_balance, closing_net_balance | REAL | debit - credit |
| comparative_balance, currency, amount_unit, account_nature | | |
| financial_statement_line, mapping_status, data_version | TEXT / INTEGER | snapshot at import |

### validation_results / validation_followups

| Field | Notes |
|---|---|
| check_id, check_name | TB-01 … TB-14 (`engines/tb_checks.CHECKS`) |
| status | Passed / Failed / Warning / Not Applicable / Insufficient Data |
| account_code, field, method, expected, actual, difference, source_ref, cause | what was compared and the result |
| standard_refs | effective standards the rule relates to (from the standards registry) |
| item_key | stable key of an issue, so follow-ups survive re-running the checks |
| followups: mgmt_explanation, auditor_response, follow_up_status, updated_by/at | PK (engagement_id, item_key) |

### account_mappings - client account -> reference account -> statement line

| Field | Notes |
|---|---|
| (engagement_id, entity_id, client_code) | PK |
| client_name | |
| std_id, std_code, std_name | reference account (`data/reference/cas_accounts.csv`) |
| fs_line | optional override of the reference account's statement line |
| method, score | history / code+name / peer / name / synonym / normalised / code only / fuzzy / manual |
| status | Suggested / Confirmed / Unmapped (Inherited is derived on read, not stored) |
| mapping_version, reason, decided_by, decided_at | every decision also goes to `review_logs` |

### Columns added to existing tables (V4.0)

| Table | Columns | Why |
|---|---|---|
| engagements | client_name, project_name, period_start, period_end, presentation_currency, entity_type, listing_status, engagement_type, accounting_framework, auditing_framework, first_or_recurring, audit_scope_type, partner, team_members, status, acceptance_status, independence_status, engagement_letter_ref, jurisdiction | engagement profile entered by the auditor (no CSV needed) |
| components, accounts | source | `tb` = written by `intake.prepare_scoping` from trial balances; NULL = V3 CSV import. CSV rows are only replaced when the user ticks the replace box |
| materiality_versions | benchmark_source | which entities and data versions the benchmark came from |

### Migration
`db.init_db` creates missing tables and adds missing columns
(`_MIGRATIONS`); nothing is dropped or rewritten. Tested on a V3.11 database
dump (`tests/fixtures/auditscope_v3_11.sql`,
`test_intake.py::test_v3_11_database_migrates_without_losing_data`): every
V3.11 row is still there and the old pages keep working.

### Planning and fieldwork (V4.1, P1)

Sixteen tables added by P1. Like the intake tables they never change the
client's data: checks, flags, decisions and misstatements are stored beside it,
and a re-import creates a new version.

```
legal_entities 1──* fx_rates                     (rates + source per foreign entity)
engagement 1──* cross_check_results              (X-01..X-10, J-01..J-07; scope cross / journal)
legal_entities 1──* journal_datasets 1──* journal_lines ──> transactions (population rows)
journal_datasets 1──* je_flags ──1 je_flag_reviews (by flag_key: survives a re-run)
journal_datasets 1──* populations 1──* transactions 1──* samples (population_id)
engagement 1──* risks *──1 audit_components / legal_entities
audit_components 1──* scoping_decisions          (versioned, one is_current)
audit_components 1──1 component_auditors
engagement 1──* pbc_requests ──> risks, source_files (file_ids)
engagement 1──* misstatements 1──* misstatement_lines ──> risks
```

| Table | Key | Columns (main) | Notes |
|---|---|---|---|
| engagement_settings | engagement_id + key | value (JSON), updated_by, updated_at | engagement parameters (analytics, scoping, JE thresholds - example parameters), last analytics run, IC pairs, dismissed prompts; every change logged |
| fx_rates | engagement_id + entity_id | currency, closing_rate, average_rate, historical_rate, opening_rate, opening_re_cny, rate_source | CAS 19 rates entered by the auditor; `rate_source` required |
| cross_check_results | result_id | scope (cross / journal), ref_id (journal dataset), entity_id, check_id, check_name, status, account_code, field, method, expected, actual, difference, source_ref, cause, item_key | replaced on each run; follow-ups live in `validation_followups` keyed by `item_key` ("check\|entity\|account\|field") so they survive re-runs |
| journal_datasets | jds_id | entity_id, source_file_id, source_sheet, doc_kind (本期序时账 / 期后序时账), period_start/end, amount_unit, version_no, is_current, field_map, n_lines, n_vouchers, total_debit, total_credit, n_out_of_period, excluded_rows, parse_issues, reconcile_basis, confirmed_by/at | one row per confirmed journal import (a version) |
| journal_lines | jline_id | jds_id, source_row, voucher_date, period, voucher_type, voucher_no, voucher_key ("YYYY-MM 记-N"), line_no, account_code/name, tb_account_code, fs_line, description, debit, credit, net, counterparty, department, project, preparer, reviewer, poster, attachments, in_period | each line keeps its file row; date and voucher no. carried down within a voucher |
| je_flags | flag_id | jds_id, entity_id, flag_key, rule, rule_name, severity, voucher_key, voucher_date, account_code, counterparty, description, amount, source_row, message | journal-entry prompts, one per voucher and rule; replaced on re-run |
| je_flag_reviews | engagement_id + flag_key | status, note, further_procedure, reviewed_by/at | the auditor's outcome; note required unless 待处理 |
| populations | population_id | entity_id, component_id, jds_id, fs_line, account_codes, objective, test_type, assertions, sampling_unit, side, period, n_items, amount, n_excluded, excluded_amount, exclusions (JSON, each excluded item), tb_amount, completeness_status, completeness_note, is_current | defined before sampling and reconciled to the TB movement |
| analytics_followups | engagement_id + item_key | scope, item, stage, mgmt_explanation, auditor_analysis, status, risk_id, further_procedure | one per analytics finding |
| entity_understanding | engagement_id + entity_id + topic | content, source | entity_id 0 = the group as a whole; 8 topics (CSA 1211) |
| risks | risk_id | risk_no (R-001), level, kind, title, description, entity_id, component_id, fs_line, account_code, assertions (JSON), inherent_risk, control_risk, is_significant, significance_reason, is_fraud, rebutted, rebuttal_reason, source, prompt_key, response, procedures, test_results, findings, status | the override risk cannot be closed; a rebutted revenue presumption needs a reason |
| scoping_decisions | decision_id | component_id, version_no, is_current, shares (JSON), financial_pointer, financial_significance, risk_significance, significance, significant_risks, other_factors, work_type, specific_scope, component_materiality, component_te, reporting_threshold, rationale, change_reason, materiality_version_id, decided_by/at | CSA 1401 decision per component, versioned; `audit_components.significance` is updated from the current one |
| component_auditors | engagement_id + component_id | firm, partner, competence, independence, communications, work_assigned, component_materiality, reporting_threshold, status, involvement, findings, open_matters | |
| pbc_requests | engagement_id + request_id | request_id (PBC-001), entity_id, component_id, cycle, fs_line, risk_id, procedure, item, purpose, reason, requested_on, due_on, owner, file_ids (JSON), status, follow_up (appended log) | overdue is derived (due_on passed, not received) |
| misstatements | mis_id | mis_no (AJE-001 / RJE-001 / DIS-001), entity_id, component_id, type, kind, description, amount (disclosure items), tax_effect, disclosure_effect, found_by, evidence_ref, mgmt_response, status, qualitative, qualitative_reason, prior_year, auditor_evaluation, review_status, reviewed_by, risk_id, source_key | effects are computed on read from the lines |
| misstatement_lines | mis_id + line_no | account_code, account_name, fs_line, debit, credit | accounts from the current TB; the client TB is never changed |

### Columns added to existing tables (V4.1)

| Table | Columns | Why |
|---|---|---|
| samples | population_id, selection_kind | which population a sample came from; 选取特定项目（非审计抽样）/ 非统计抽样 / 统计抽样（货币单元抽样） |
| transactions | source, journal_line_id, population_id, description | population rows written from the journal (`source = 'journal'`) next to V3 CSV rows |

Migration from V4.0 is tested on `tests/fixtures/auditscope_v4_0.sql`
(`test_p1_demo.py::test_v4_0_database_gets_p1_tables_and_columns`).

### The client's consolidation (V4.2, P2)

Four tables. The client's consolidation workpaper, entries and intercompany
details are kept as read; the system checks them and never changes them. Each
confirmed import is a version (`is_current` marks the one in use; older ones
stay). Results of X-07..X-10 go to `cross_check_results` (scope `cross`) with
their follow-ups.

```
source_files 1──* consol_datasets (kind: workpaper / entries / ic_transaction / ic_balance)
consol_datasets 1──* consol_wp_lines             (kind = workpaper)
consol_datasets 1──* consol_entries              (kind = entries)
consol_datasets 1──* ic_details                  (kind = ic_transaction / ic_balance)
```

| Table | Key | Columns (main) | Notes |
|---|---|---|---|
| consol_datasets | cds_id | engagement_id, kind, file_id, sheets (JSON), version_no, is_current, unit, config (JSON: column roles or field map per sheet), row_count, imported_by/at, note | one row per confirmed import; `source_files` of the file is set to 已导入 with the version |
| consol_wp_lines | cds_id + row_id | sheet, source_row, label (as in the file), line (matched statement line), is_total, entity_amounts (JSON {company: amount}), aggregate, adj_dr, adj_cr, elim_dr, elim_cr, consolidated | amounts in RMB yuan as presented (positive for liabilities, equity and revenue); total and subtotal rows kept but not matched to a line |
| consol_entries | cds_id + row_id | sheet, source_row, entry_no, entry_type (as the client wrote it), kind (合并调整 / 合并抵销), category, description, label, line, debit, credit, entities | number, type, description and companies carried down from an entry's first row |
| ic_details | cds_id + row_id | sheet, source_row, kind (transaction / balance), company (seller), counterparty (buyer), item, line, amount, cost, unsold, note | intercompany sales with the seller's cost and the buyer's unsold stock; intercompany balances per company and line |

Migration from V4.1 is tested on `tests/fixtures/auditscope_v4_1.sql`
(`test_p2_demo.py::test_v4_1_database_gets_the_p2_tables`).

### E-invoices (V4.3)

One table. Each 数电票 read from XML is kept as issued; the system never
changes an invoice. The leading-digit test (JE-14) adds no table: its flags
go to `je_flags` with the other JE rules. Results of X-11 go to
`cross_check_results` (scope `cross`; one row per difference, keyed on the
voucher, or the invoice number when there is no voucher, plus one summary row
per company) with their follow-ups.

```
source_files 1──* einvoices (one file: an XML or a ZIP of XML; `member` is the file inside the ZIP)
```

| Table | Key | Columns (main) | Notes |
|---|---|---|---|
| einvoices | einv_id; unique (engagement_id, entity_id, invoice_number) | entity_id, file_id, member, direction (销项 / 进项), invoice_number, invoice_type, issue_date, seller_name / seller_tax_id, buyer_name / buyer_tax_id, amount_ex_tax, tax, amount_inc_tax, is_red, original_number (the blue invoice a red one reverses), remark, items (JSON), issues (JSON: what did not add up when read), imported_by/at | amounts as issued (negative on a red invoice); tax IDs upper-case with full-width characters folded; a duplicate number for the same company is skipped on import |

Migration from V4.2 is tested on `tests/fixtures/auditscope_v4_2.sql`
(`test_v43_demo.py::test_v4_2_database_gets_the_einvoice_table`).

### Bank statements (V4.4)

Four tables. Statements and their transactions are kept as read (the
direction is turned round once: the bank's 借方 is a payment, its 贷方 a
receipt); the system never changes a transaction. Results of B-01..B-04 and
X-12 go to `cross_check_results` (scope `cross`; item key check | company |
account | field) with their follow-ups; reviews of the fund-flow prompts go
to `je_flag_reviews` on the prompt's `flag_key`, so a re-run keeps them.

```
source_files    1──* bank_statements   (one statement per account in a file)
bank_statements 1──* bank_txns
legal_entities  1──* bank_accounts     (account number -> 银行存款 ledger account)
legal_entities  1──* bank_flags        (BF-01..BF-03, rebuilt on every run)
bank_flags      1──0..1 je_flag_reviews (on flag_key)
```

| Table | Key | Columns (main) | Notes |
|---|---|---|---|
| bank_statements | statement_id | engagement_id, entity_id, file_id, source_sheet, file_format (excel / csv / xml), account_number, account_name, bank_name, currency, period_start, period_end, txn_count, inflow, outflow, field_map (JSON), issues (JSON), is_current, imported_by/at | the period is the one printed above the header, else the first and last dates; importing the same account again sets `is_current = 0` on statements whose period overlaps |
| bank_txns | txn_id; index on statement_id | statement_id, engagement_id, entity_id, seq (time order), source_row, txn_date, txn_time, account_name / account_number / bank_name, certificate, counterparty, counterparty_account, counterparty_bank, counterparty_cert, txn_type, summary, currency, inflow, outflow, balance, serial, reference, remark | the 19 fields of T/CICPA 0104—2023 plus inflow / outflow; a statement printed newest first is stored oldest first; total and zero rows are not stored (counted in `issues`) |
| bank_accounts | (engagement_id, entity_id, account_number) | ledger_code, basis (why it was suggested or the reason for a change), set_by, set_at | suggested on import (last four digits, bank name, the only ledger account); a change is written to `review_logs` (object_type `bank_accounts`) and X-12 re-runs |
| bank_flags | flag_id | engagement_id, entity_id, flag_key (company \| rule \| account \| date \| serial \| amount [\| the paired transaction]), rule, rule_name, severity, account_number, txn_id, txn_date, counterparty, summary, amount, source_row, booked, message, run_by, run_at | deleted and rebuilt on each run; `flag_key` is built from the transaction, not its id, so reviews survive a re-import |

Account numbers were stored in full in V4.4; from V4.5 they are tokens (see
below) and shown as the last four digits on the pages and in the working
paper. Migration from V4.3 is tested on
`tests/fixtures/auditscope_v4_3.sql`
(`test_v44_demo.py::test_v4_3_database_gets_the_bank_tables`).

### Data security (V4.5)

`account_number`, `certificate`, `counterparty_account` and `counterparty_cert`
in `bank_statements`, `bank_txns`, `bank_accounts` and `bank_flags` hold
tokens (`AC-` / `ID-` / `CD-` + 12 hex characters of an HMAC-SHA256 + the
last four characters); the same number always gives the same token, so the
keys above, `bank_flags.flag_key` and the review keys in `je_flag_reviews`
contain tokens. `source_blobs.content` is `ASENC1` + a 12-byte nonce +
AES-256-GCM ciphertext.

| Table | Key | Columns | Notes |
|---|---|---|---|
| vault | token | kind (account / person_id / certificate), ciphertext (nonce + AES-256-GCM, the token as associated data), created_at | the full numbers; read only by `protect.reveal` |
| protect_meta | k | v | `fingerprint` of the key that made the tokens (another key is refused); `migrated` when a database from before V4.5 was converted; `trace_key` (V5.9): 32 random bytes for the fingerprints of this engagement's exports, in a new engagement from the start, in an older one from its first export on |
| data_inventory_reviews | item (table.column) | decision (keep / remediate), reason, decided_by, decided_at | the auditor's decision on a column holding personal data; also written to `review_logs` (object_type `data_inventory`) |

A database from before V4.5 is converted when first opened
(`test_v45_security.py::test_a_v44_database_is_protected_when_opened`, which
rebuilds a V4.4 database from the demo and reads the raw file afterwards).

### Reference data (files, not tables)

| File | Contents |
|---|---|
| `data/reference/cas_accounts.csv` | 103 first-level accounts: code, name, category, normal side, statement line, contra flag, needs-detail flag, synonyms (Chinese and English), source |
| `data/reference/fs_lines.csv` | 77 statement lines of 财会〔2019〕6号 (format_version `GE2019`): statement, section, line, English name, order, sign, category |
| `data/standards/cn_standards.json` | standards registry and rules (see `docs/CN_REFACTOR_REVIEW.md`) |
| `data/incident_rules.json` | V6.0: 14 articles on leaks: key, law, article, number of the document, from / to (days in force, `to` null: still in force), url (where it was read), says / says_en (the gist); two entries with one key are two versions |

---

## Agent team (V5.0 - V5.6)

### agent_runs

| Field | Type | Notes |
|---|---|---|
| run_id | INTEGER PK | |
| model, model_digest, settings | TEXT | which model exactly; context size, seed, agents chosen |
| status, phase | TEXT | 运行中 / 已完成 / 已停止 / 失败; what it is doing now |
| plan | TEXT | JSON: tasks (agent, focus, set by the coordinator or added by the system), notes |
| summary, summary_by | TEXT | 调度 (the model, checked) or 系统 (counted by code) |
| started_by, started_at, finished_at, error | TEXT | |
| steps, tokens_in, tokens_out | INTEGER | |
| chain_head | TEXT | hash of the last step; also in the access log |
| coverage | TEXT | V5.1, JSON: `total` matters, and `left`: those no finding covers (area, record, amount, 只引用 = cited but not named, the agent's reason) |

### agent_steps

One row per model reply, look-up, refused call, check or limit. `input` and
`output` are kept in full, so a finding can be traced to what the model saw.
`hash` is HMAC-SHA256 (the access log's key) over the previous hash and the row.

### agent_findings

| Field | Type | Notes |
|---|---|---|
| agent, title, detail, kind, severity, entity, next_step | TEXT | the draft |
| refs, evidence | TEXT | JSON: records cited, and their content at the time |
| grounded, problems | INTEGER / TEXT | result of the checks in code: figures found (V5.0), read as the record says (V5.3) |
| verdict, verdict_reason, alternative | TEXT | the reviewer: 支持 / 证据不足 / 不同意 / 未复核 |
| status | TEXT | 待确认 / 未通过核验 / 已采纳 / 已驳回; the decision is also in review_logs |
| decision_reason, decided_by, decided_at, linked_to | TEXT | linked_to: risk or request number |
| origin | TEXT | V5.1: 首轮 (first look) or 补查 (second look) |
| rating | TEXT | V5.2, JSON, only when lowered: `kind` and `severity` as the agent wrote them, `why` |

### agent_evals (agent_evals.db, V5.1)

A file of its own beside the workspace, on this computer only; simulated data.
`eval_id`, `started_at`, `record` (JSON: model, digest, version of the agent
code, papers, attempts, and per attempt the findings with their evidence,
seconds and tokens). Marks are not stored: they are computed from the findings
with the present key.

## Registry database (V3.7)

`auditscope_registry.db` sits beside the engagement databases; every
engagement listed here has its own database file with all the tables above.

### users

| Field | Type | Notes |
|---|---|---|
| username | TEXT PK | lowercase, 3-32 characters |
| display_name | TEXT | written into run_by / posted_by / reviewer fields |
| role | TEXT | Preparer / Reviewer / Admin |
| password_hash / salt | TEXT | PBKDF2-SHA256, 200,000 iterations, 16-byte random salt; for an account with a key pair (V5.8) `scrypt$17$8$1$<hash>` (log2 N, r, p), so that the hash is no easier to try passwords on than the key beside it |
| chosen | TEXT | V5.8: the salt of the password the person chose themself; anything else means that somebody else knows the present one |
| active | INTEGER | inactive users cannot sign in; one active Admin always remains |

V6.1: what stands here counts only as far as the signed log says so too. Role and status are the
lower of the two. The rows that make an account or set a password hold a mark of the password
record (`#` and 8 characters of a keyed hash of it, in `object`), and so does each sign-in; a
record with another mark does not open the account. If a row on somebody was altered, nothing
holds for them until it is said anew, or a computer that has seen the row adds it again. The table
can still take something away.

### engagements (registry)

| Field | Type | Notes |
|---|---|---|
| eng_key | INTEGER PK | |
| name | TEXT | shown in the sidebar switcher |
| db_file | TEXT | e.g. `engagements/eng_0002.db` (relative to AUDITSCOPE_HOME) |
| status | TEXT | Active / Archived |
| created_by / created_at | TEXT | |

### engagement_members (V5.7)

Who may open which engagement, in which role and until when. Rows are never
deleted: a change ends one row and starts the next, so the table also answers who
could open what on a given day. At most one row per person and engagement has no
`ended_at` (a unique index).

| Field | Type | Notes |
|---|---|---|
| member_id | INTEGER PK | |
| eng_key / username | INTEGER / TEXT | |
| role | TEXT | Preparer / Reviewer; the lower of this and the account's role counts |
| kind | TEXT | creator / member / carried (could open it before V5.7) / emergency (an administrator, read-only, for hours) |
| reason, granted_by, granted_at | TEXT | `granted_by` is `system` for carried rows |
| until | TEXT | the last moment in UTC; none: no end |
| confirmed_by, confirmed_at | TEXT | the last review; never by the person themself |
| ended_by, ended_at, end_reason | TEXT | a row past `until` is no access either, even while `ended_at` is still empty |

Each of these steps is also a signed row of the access log. `access.verify` replays
the log against the table and reports what does not match; a row that was altered or
made up says nothing (V5.8), and what only the table says lets nobody in (V6.1).

The table is made together with its first rows when V5.7 opens a workspace: each
active account becomes a member of every engagement there is, as `carried`. An
engagement that a version before V5.7 adds to a shared folder later on goes to the
person who made it, or else to the administrators. V6.1 does either only if the log is
complete and shows such a version at work, and once for each engagement: otherwise it
would sign for whoever has deleted the table.

### user_keys (V5.8)

The key of each account, made when the person signs in to a team folder with encryption
on: 32 random bytes, from which two key pairs are derived (HKDF-SHA256), one that opens
(X25519) and one that signs (Ed25519). A reset password ends it: `replaced_at` is set and
the next password the person chooses comes with a new one. At most one row per account has
no `replaced_at` (a unique index).

| Field | Type | Notes |
|---|---|---|
| key_id | INTEGER PK | |
| username | TEXT | |
| public | TEXT | base64 of both public halves (32 + 32 bytes); its fingerprint (first 16 hex digits of its SHA-256) is what two people compare |
| private | TEXT | the 32 bytes: nonce + AES-256-GCM under a key from the password (scrypt); bound to the account and the public key |
| salt / kdf | TEXT | for scrypt; `17$8$1` |
| created_at / replaced_at | TEXT | UTC |

### engagement_keys (V5.8)

Hand-outs: the present file's key for somebody the file does not name yet. The next save
takes them into the file; a row counts for the one file whose `file_id` it carries.

| Field | Type | Notes |
|---|---|---|
| eng_key, file_id, username | PK | `file_id` as in the file's header; `*recovery` for a new recovery key |
| public / envelope | TEXT | the key it was given to; the file's key encrypted for it |
| link | TEXT | `{"name", "public", "number", "by", "sig"}`: whoever hands it out signs that this key, as this name, is let into this engagement as of the file with this number. Without a signature by somebody who is in the file the row is ignored |
| given_by / given_at | TEXT | |

### recovery_keys (V5.8)

The public half of the recovery key; a row without `replaced_at` means that encryption is
on. The private half is in no table and no folder of the workspace, only in the file or the
two files that were downloaded.

| Field | Type | Notes |
|---|---|---|
| key_id | INTEGER PK | |
| public / parts | TEXT / INTEGER | 1 or 2 files; of two, each alone is random |
| created_by, created_at, replaced_by, replaced_at | TEXT | |

### exports (V5.9)

One row for every file that was handed out (`exports.py`). Rows are only added.

| Field | Type | Notes |
|---|---|---|
| number | TEXT PK | `EX-K7M2-9QXD`: 8 random characters out of 32, none of which is read as another one |
| at / username | TEXT | UTC; who exported it |
| eng_key | INTEGER | null for what belongs to the workspace (log, access list, operations report) |
| content / file | TEXT | as the log names it; the file name, which has the number in it |
| rows / level | INTEGER / TEXT | rows of data; L2 to L4 as in `data/classification.json` |
| purpose / note | TEXT | papers / review / analysis / client / authority / other; for whom and what, required for the last three |
| cells | INTEGER | cells with a mark; 0 for CSV and databases |
| file_hash | TEXT | SHA-256 of the file as it was handed out |
| print_hash | TEXT | SHA-256 of `fingerprints/<number>.fp`; null if there is none (a list without dates or figures, a read-only copy without a key) |
| trace_id / key_id | TEXT | which key made the fingerprint, and which one the marks; neither gives the key away |
| scope | TEXT | V6.0: whom the file concerns, as JSON of figures (see incident_steps), without those that are 0 and without the rows; null if nobody has looked (an export from before, a file that cannot be read) |

The log row of an export ends with `; <number>; <purpose>; <digest>`, the digest being the
first 32 hex digits of the SHA-256 of the row above as JSON. As the log is signed, an entry that
was changed or deleted is found by comparing the two (`exports.check`). `scope` is not part of the
digest, as V5.9 on the same folder does not know it: from V6.0 it stands in the log row itself,
before the number.

### incident_steps (V6.0)

What was done about a file that got out (`incidents.py`). Rows are only added; an incident is the
sum of its steps.

| Field | Type | Notes |
|---|---|---|
| step_id | INTEGER PK | |
| number | TEXT | `IN-K7M2`: 4 random characters, of the same 32 as in the number of an export |
| at / username | TEXT | UTC; who did it |
| step | TEXT | report / assign / answer / note / done / skip / agree / refuse / hold / release / close / reopen |
| data | TEXT | JSON |

| Step | Its data |
|---|---|
| report | export, exporter, eng_key, drill, found_at (UTC), where, file and hash (of what was found), part (its figures; null if nobody has seen the content). Another one for the same export belongs to the incident that is open |
| answer | what has changed of: answers {reach, role, important, loss, crime}, more (people who are not named in the file), part and whole (the figures after somebody has looked through the names) |
| done / skip | duty, text; done also when (UTC) |
| agree / refuse | duty, text: the second person on a skip |
| hold / release | user, or else eng_key, and text; release also hold, the step_id of what it lifts |
| assign / note / close / reopen | to / text / cause and lessons / text |

The figures are those of `exposure.counts`: people, unsure (of these, named in a summary), team (the
firm's own staff), parties, masked, cn_id, bank_card, bank_account, certificate, mobile, email,
health, pay, money, rows. No name of a person concerned is kept.

Each step is also a row of the access log (`incident step`, object: the number of the incident) that
ends with the first 32 hex digits of the SHA-256 of the row above, without its step_id, as JSON.
`incidents.check` compares the two.

### access_log

Sign-ins, failed sign-ins, sign-outs, user and engagement changes
(username, event, detail, at - UTC). From V4.5 also module views, exports,
reveals, settings changes and prompt reviews, from V5.7 every access given,
changed, reviewed or ended, from V5.8 every key made, file encrypted or given a new key,
older or readable file accepted, key handed out and use of the recovery key, from V5.9 every
file traced (`file traced`) and every leak (`leak reported`), from V6.0 every step on an incident
(`incident step`). V6.1 adds:

| Event | What it says |
|---|---|
| `account carried over` | role, status and password mark of an account as an earlier version left it, signed once; by `system` |
| `account confirmed` | an administrator has checked an account after rows were gone or altered |
| `row restored` | a row that a computer had seen and the log has lost; by `system`. `detail`: `no. <number>, <time>, <user>: <event>: <detail> [<object>]`; `object`: `<16 characters of its hash> after <16 of the row before it>` |
| `sign-in refused` | the password was right, but the account is not as the log has it |
| `password confirmed` | the right password after wrong ones, at the cover or before a change |
| `security self-test` | the attacks were run, with the numbers of each result |

A name that nobody has is not written down at a failed sign-in: it may be a password in the wrong
field. `username` is then `?` and 8 characters of a keyed hash, the same for the same name.

Rows are numbered by SQLite (AUTOINCREMENT) and no version deletes any, so a jump in `log_id`, or
a last number lower than SQLite remembers, shows that rows are gone. The number itself is not
signed: what came first is told by the chain, then by the signed time (`registry.in_order`).

The columns:

| Field | Type | Notes |
|---|---|---|
| eng_key | INTEGER | the engagement the event happened in |
| object | TEXT | the page id, the exported file, the token revealed, the prompt reviewed, the person whose access it is |
| rows / cap | INTEGER | rows exported and the per-export limit in force |
| prev_hash / hash | TEXT | HMAC-SHA256 (key derived from the master key) of the previous row's hash and this row's at, username, event, detail, eng_key, object, rows, cap; rows from before V4.5 have none |
| key_id | TEXT | V5.6.3: fingerprint of the key that signed the row, not the key itself and not part of the signature; rows from before have none |

### security_reviews (V4.5; cases from V4.6)

One row per case. Columns after `reviewed_at` were added in V4.6; a V4.5
review keeps its status and has no outcome.

| Field | Type | Notes |
|---|---|---|
| flag_key | TEXT PK | source \| rule \| user \| start (`live`, `demo` or `file`); also the `object` of the case's rows in access_log |
| subject / rule | TEXT | who the prompt is about; DS-01..DS-10, or DS-ML for a user-day the model found |
| status | TEXT | Open / Under review / Cleared / Escalated (action not yet checked) / Closed |
| rationale / reviewed_by / reviewed_at | TEXT | the decision; never by the subject |
| severity, message, message_en, at, until, events | TEXT / INTEGER | snapshot of the prompt (`at`, `until` local time) |
| opened_at, owner, assigned_by, due | TEXT | `due` is a local date |
| outcome | TEXT | false_alarm / explained / confirmed |
| decided_events | INTEGER | events when decided; more later means new activity |
| action, action_owner, action_due | TEXT | for a confirmed problem |
| action_note, action_done_by, action_done_at | TEXT | what was done |
| verified_by, verified_at, verify_note | TEXT | the check; never by who did the action |

### security_settings (V4.5)

`export_cap` (rows per export, default 10,000), `timezone` (default
Asia/Shanghai, for the night window and, V6.2, for the times of an imported log), `rule_params`
(changes to the DS defaults; V6.2 adds `night_habit`, `export_min_count` and
`first_export_days`, 0 for not used), `case_sla_days` (V4.6: working days to decide, High 1 / Medium 3 /
Low 5), `access_review_days` (V5.7: days after which an access is due for review,
90), `unused_access_days` (V5.7: days without opening the engagement that are
pointed out, 60), `incident_hours` (V6.0: the firm's own target after a leak, where the rules
give no time, 24; 1 to 168) and `idle_minutes` (V6.1: minutes without a click until the page is
covered, 15; 5 to 60; four times as many until the sign-out); changes are logged, and a value that
the log does not know is pointed out (V6.1).

### data/public_check.json (V6.2)

How the rules and the model did on the public data set, written by `python publicdata.py <folder>
--out data/public_check.json`. Counts only: no record, name or id of the data set.

| Field | Notes |
|---|---|
| release / made | release of the data set; day of the check |
| days, people, events, insiders, exports, exporters | what the data set has, as this program reads it |
| around | days before the harm from which a wrong prompt about an insider is counted apart (30) |
| code | first 8 characters of the SHA-256 of `engines/behaviour.py` and `engines/user_days.py`: the page warns when they are no longer the files that were checked |
| halves.open / halves.held | people, insiders, and the four below |
| ... rules.6.1 / rules.6.2 | prompts, right, around, precision, per_week (for 1,000 people), cases, found, near, delay (median days), scenarios (cases and found for each way of doing harm), rules (prompts, right and found for each rule) |
| ... model.6.1 / model.6.2 | for 6, 10, 20 and 50 user-days a week per 1,000 people: looked, right, found, beyond (found, and missed by the rules of V6.2) |
| ... gained / lost | insiders found by the new rules only, by the old ones only |

## Team folder layout (V3.11)

A workspace in a shared OneDrive folder has the same files as a local one,
plus check-out locks. SQLite files are never opened in place there: the app
works on a local copy and swaps the file back in one step.

```
OneDrive - Contoso Audit/AuditScope/      (the shared team folder)
  auditscope_registry.db                  users, roles, engagements, access log
  auditscope.key                          V4.5 master key (owner-only), unless
                                          AUDITSCOPE_MASTER_KEY is set
  engagements/eng_0001.db                 one database per engagement; V5.8: encrypted
                                          for its members, if encryption is on
  engagements/eng_0001 (conflict r.wang 2026-12-04 090000).db   kept, never merged
  locks/eng_0001.json                     who has the engagement checked out
  fingerprints/EX-K7M2-9QXD.fp            V5.9: keyed hashes of an export's rows, to find it
                                          by its content (see below)

~/.auditscope/                            (each computer, not synced)
  config.json                             {"home": <workspace folder>, "team": true}
  cache/<sha1(folder)[:12]>/eng_0001.db           checked-out working copy (an ordinary
                                          database); goes with the check-in
  cache/<sha1(folder)[:12]>/eng_0001.readonly.db  read-only snapshot for others and for
                                          an emergency access (V5.7: also in a local
                                          workspace); goes when the access ends or, from
                                          V5.8, with the sign-out
  cache/<sha1(folder)[:12]>/eng_0001.seen.json    V5.8: the encrypted file this computer saw
                                          last; stays (see below)
  cache/<sha1(folder)[:12]>/log.copy.db   V6.1: the rows of the access log this computer has
                                          seen; stays (see below)
```

### An encrypted engagement file (V5.8)

```
"AUDITSCOPE SEALED 1\n"        20 bytes, instead of "SQLite format 3"
length of the header           4 bytes, big-endian
header (JSON)                  {"eng_key": 1, "id": <random>, "number": 7, "at": <UTC>,
                                "signer": {"name": <username>, "public": ..., "line": [...]},
                                "to": {<username>: {"public": ..., "line": [...],
                                                    "once": ..., "box": ...},
                                       "*recovery": {...}}}
nonce                          12 bytes
the whole database             AES-256-GCM under the file's key; everything above is covered
signature                      64 bytes, Ed25519: the signer's, on everything above
```

`once` is a public key made for this one envelope, `box` the file's key encrypted with a key
from both (X25519, HKDF-SHA256, AES-256-GCM), bound to the engagement, the file and the name.
Anybody can read who can open the file; nobody can change it unnoticed. A header without an
envelope for the recovery key is not one of this program's and is refused.

`number` is one more than that of the file before. `line` says how a key got in: links as in
`engagement_keys.link`, from whoever encrypted the engagement first (an empty line) down to
this person. Each link is signed by the key that the one before lets in.

`eng_0001.seen.json` holds, for the latest file that this computer read or wrote, `eng_key`,
`id`, `number`, `signer`, and `to` without the envelopes, and in `past` the public keys known
from earlier ones. A file with a higher number must be signed by a key in `to` or by one whose
line leads there over links with this number or a later one; one with the same number or a lower
one, by a key that was in the engagement at some time. Without the note, on the first look, the
signer's key and the recovery key must have a valid signed row in the log.

### The copy of the log on each computer (V6.1)

`log.copy.db` has one table, `seen`: the columns of `access_log` and `covered`: 0, the log has the
row; 1, the log has lost it and says so in a row of its own; 2, the log has it with something else in
it. Compared each time the registry is opened: about 0.7 ms more for 300 rows, 6 ms for 10,000. A
computer that has a new workspace in the same folder puts the copy aside (`log.copy-<time>.db`).
The self-test keeps its last runs in `attacks.json`, in the workspace, or for a team folder in this
folder: they say how well one computer does and are not synced. There is no data of an engagement in
them.

### The fingerprint of an export (V5.9)

```
"ASFP1"                        5 bytes
limit                          1 byte: the pairs that are kept, see below
rows                           4 bytes, little-endian: rows of the export that can be compared
texts                          4 bytes: how many different texts they have
for each text                  4 bytes: 28 bits of its hash, and 4 bits for how often it occurs
                               (n stands for 2^n rows up to twice as many), sorted
for each pair                  4 bytes: 32 bits of the sum of two texts' hashes, sorted
```

A text's hash is BLAKE2b with the engagement's `trace_key` (for what belongs to the workspace,
with a key derived from the master key), of the text in one form: "1,265,100.00", 1265100 and
-1265100.0 are the same, and so are 2026/1/9 and 2026年1月9日. A pair is two texts of one row, at
least one of them telling (an amount with four significant figures or more, or six characters). It is kept if
two texts that occur as often as these two would by accident meet in at most a quarter of a row
of this export. All others stand together in some row anyway and say nothing. 20 to 100 bytes for
a row; a repeated row, a heading and line numbers are left out.

### locks/eng_NNNN.json

| Field | Notes |
|---|---|
| eng_key | engagement in the registry |
| user / display_name | who checked it out |
| machine | computer name (a check-out on another computer is read-only, even for the same user) |
| checked_out_at / seen_at | `seen_at` is refreshed every 5 minutes while open; a lock idle for 12 hours can be taken over |
| saved_at | last save back to the team folder |
| base_hash | SHA-256 of the team file at check-out / last save; a save is refused if the team file no longer matches |
| work_hash | V5.8: SHA-256 of the working copy at that moment, to see whether anything changed: it differs from the team file when that is encrypted |
| taken_over_from | set when a stale lock was taken over |

Registry writes in a team folder copy the registry to a temp file, change it
and replace the original, under a short `auditscope_registry.db.lock`
(O_EXCL) file lock. `AUDITSCOPE_HOME` (+ `AUDITSCOPE_TEAM=1`) and
`AUDITSCOPE_CONFIG` override the workspace and config folder.

### Not built: `reference_links`, `counterparty_exposure`
- `reference_links`: cross-reference graph of invoice/contract/bank references, for
  red-flag reference-chain analysis.
- `counterparty_exposure`: concentration exposure aggregated by counterparty.

---

## Relationship notes

- An **engagement** has many **materiality_versions** (only one active) and many
  **components**.
- A **component** has many **accounts** (TB) and many **transactions**.
- **transaction_hash** links transactions <-> samples <-> evidence_tests <->
  alerts - the **technical foundation of evidence reuse and de-duplication**.
- **assertion_requirements** is not linked to specific transactions; it provides
  the "required coverage set" per `account_type` used in the reuse assessment.
