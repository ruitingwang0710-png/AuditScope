# AuditScope - Data Model (ERD)

**Database:** SQLite (V1) -> PostgreSQL (V3)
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

## Registry database (V3.7)

`auditscope_registry.db` sits beside the engagement databases; every
engagement listed here has its own database file with all the tables above.

### users

| Field | Type | Notes |
|---|---|---|
| username | TEXT PK | lowercase, 3-32 characters |
| display_name | TEXT | written into run_by / posted_by / reviewer fields |
| role | TEXT | Preparer / Reviewer / Admin |
| password_hash / salt | TEXT | PBKDF2-SHA256, 200,000 iterations, 16-byte random salt |
| active | INTEGER | inactive users cannot sign in; one active Admin always remains |

### engagements (registry)

| Field | Type | Notes |
|---|---|---|
| eng_key | INTEGER PK | |
| name | TEXT | shown in the sidebar switcher |
| db_file | TEXT | e.g. `engagements/eng_0002.db` (relative to AUDITSCOPE_HOME) |
| status | TEXT | Active / Archived |
| created_by / created_at | TEXT | |

### access_log

Sign-ins, failed sign-ins, sign-outs, user and engagement changes
(username, event, detail, at).

## Team folder layout (V3.11)

A workspace in a shared OneDrive folder has the same files as a local one,
plus check-out locks. SQLite files are never opened in place there: the app
works on a local copy and swaps the file back in one step.

```
OneDrive - Contoso Audit/AuditScope/      (the shared team folder)
  auditscope_registry.db                  users, roles, engagements, access log
  engagements/eng_0001.db                 one database per engagement
  engagements/eng_0001 (conflict r.wang 2026-12-04 090000).db   kept, never merged
  locks/eng_0001.json                     who has the engagement checked out

~/.auditscope/                            (each computer, not synced)
  config.json                             {"home": <workspace folder>, "team": true}
  cache/<sha1(folder)[:12]>/eng_0001.db           checked-out working copy
  cache/<sha1(folder)[:12]>/eng_0001.readonly.db  read-only snapshot for others
```

### locks/eng_NNNN.json

| Field | Notes |
|---|---|
| eng_key | engagement in the registry |
| user / display_name | who checked it out |
| machine | computer name (a check-out on another computer is read-only, even for the same user) |
| checked_out_at / seen_at | `seen_at` is refreshed every 5 minutes while open; a lock idle for 12 hours can be taken over |
| saved_at | last save back to the team folder |
| base_hash | SHA-256 of the team file at check-out / last save; a save is refused if the team file no longer matches |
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
