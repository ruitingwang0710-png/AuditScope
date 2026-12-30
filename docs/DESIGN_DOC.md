# AuditScope - System Design Document

**Version:** Design Doc v1.0 (Week 1)
**Scope:** Covers the full system vision; the V1 MVP implementation boundary is
clearly marked.
**Status:** Design finalised; V1 coding in progress.

---

## 1. Problem background

Group audits face several recurring pain points during planning and execution:

1. **Materiality is revised repeatedly.** After audit adjustments, PM is
   recalculated, which cascades into component/account scope and sample sizes.
   Maintaining this by hand is error-prone and lacks version traceability.
2. **Scoping relies on judgement.** Which subsidiaries need full scope and which
   accounts need detailed testing often lives in scattered spreadsheets and
   individual judgement, without a consistent, reviewable rule set.
3. **Duplicated voucher testing.** The same transaction gets sampled and tested
   repeatedly across different accounts and assertions, wasting effort - with no
   system recognising that "this one has already been tested".
4. **Late anomaly detection.** Duplicate invoice numbers, duplicate bank
   references, same-amount high-frequency transactions and concentration risk are
   often surfaced only late in review.

**AuditScope's positioning: systematise, ruleify and make reviewable the workflow
above** - not merely "find anomalous transactions".

## 2. System vision

```
Upload group data (TB + transaction detail)
        |
        v
  Materiality (PM/TE/SAD, versioned)
        |
        v
  Component scoping
        |
        v
  Account scoping
        |
        v
  Sampling engine (Target + NSS)
        |
        +-- unique transaction ID (hash) threads through the whole flow
        |
        v
  Evidence reuse (assertion coverage)
        |
        v
  Red-flag alerts (V2)
        |
        v
  Review dashboard
```

The system is made up of **6 core engines + 1 dashboard layer** (see Section 4).

## 3. Users and use case

| Role | Focus | Typical actions |
|---|---|---|
| Audit planning lead | Consistent, traceable materiality & scope | Set benchmark, review scope decisions |
| Field auditor | Sample lists, avoid duplicated testing | Generate samples, record test results |
| Reviewer / manager | Overall progress, risk hotspots, time saved | Review dashboard, review red flags |
| Data assurance | Anomaly patterns, reference-link integrity | Configure red-flag rules (V2) |

Core use case: *"Upload ABC Group's FY2026 trial balance and transaction detail ->
the system computes PM/TE/SAD -> it marks 3 full-scope components and the accounts
requiring testing -> it generates target + NSS samples -> the field team records
tests -> when AR later selects a transaction already tested under Revenue, the
system flags it as partially reusable, requiring only additional valuation
procedures."*

## 4. Module design (9 modules)

> Legend: **[V1]** = MVP; **[V2]** = Red-Flag phase; **[V3]** = productionisation.

### Module 1 - Engagement Setup **[V1]**
The entry point. Creates an audit engagement and isolates its data, so the system
supports **multiple group engagements** rather than a single CSV.
Fields: engagement name, group name, financial year, currency, industry, risk
level, prepared by, reviewed by.

### Module 2 - Materiality Calculator **[V1]**
Inputs: benchmark type (PBT / Revenue / Assets / Equity), benchmark amount,
percentage, adjustment factor, PM% (-> TE), SAD%.

Formulas:

```
PM  (Planning Materiality)     = Benchmark x Percentage x Adjustment Factor
TE  (Performance Materiality)  = PM x TE_Percentage        # typically 50%-75%
SAD (Clearly Trivial)          = PM x SAD_Percentage       # typically 5%
Target testing threshold       = TE                         # items >= TE go to target (see M5)
```

**Versioning (materiality revision) is key:** each recalculation writes a row to
`materiality_versions` recording `reason_for_revision` (e.g. V1 Initial planning /
V2 After audit adjustment / V3 Final). Scope and samples use the "currently active
version", with full history retained.

**Comparing versions [V3.10]:** any two versions (or the active one and an unsaved
proposal) are compared side by side. The PM change is split over its three inputs
with a log-mean Divisia split, `effect_i = L(PM_a, PM_b) x ln(x_i,b / x_i,a)` with
`L(a, b) = (b - a) / (ln b - ln a)`; because PM is a product, the effects add up to
the PM change exactly, whatever order the inputs moved in (with a zero input it
falls back to swapping inputs in one at a time). The impact on the audit is
measured by re-running account scoping and sample selection in memory under each
version on the same figures, population, red flags and evidence, with the last
sampling run's settings. A Reviewer can switch the active version back (reason
required, logged, re-scope optional); every scoping run records the version it
used, so scope decided under a superseded version is flagged.

### Module 3 - Component Scoping Engine **[V1]**
Inputs per entity: revenue / pbt / assets / liabilities / risk_rating /
prior_year_adjustment. First computes contribution:
`contribution% = entity_metric / group_total_metric` (computed for both revenue and
pbt, taking the more conservative = higher value).

Decision rules (thresholds configurable, defaults shown):

```
if revenue_contribution > 15%  or  pbt_contribution > 15%:   Full Scope
elif risk_rating == High:                                    Specific Scope
elif 5% <= contribution <= 15%:                              Specific Scope
else:                                                        Analytical Review
```

Output: Entity / Contribution% / Scope / Reason (every decision carries a readable
rationale).

### Module 4 - Account Scoping Engine **[V1]**
Assesses each in-scope entity's TB account by account.
Inputs: account_code / account_name / account_type / balance / movement /
risk_rating.

Decision logic:

```
if risk_rating == High:                         Testing required, type = Target (+ NSS if transactional)
elif balance > TE  or  movement > TE:           Testing required, type = Target + NSS
elif balance <= SAD:                            No detailed testing
else:                                           NSS only (or Analytical)
```

Example output:

```
Entity A | Revenue | 8,000,000 | Testing required | Target + NSS | Exceeds TE
Entity A | AR      | 2,000,000 | Testing required | NSS          | Exceeds TE
Entity B | Tax     |    80,000 | Testing required | Specific     | High risk (low balance, high risk)
Entity A | Office  |    12,000 | No testing        | -            | Below SAD
```

The point: **not every account is tested** - it is determined jointly by
materiality x risk x account type.

### Module 5 - Sampling Engine **[V1]**
For accounts flagged as "testing required", read the transaction population and
run two steps:

**A. Target testing (directed selection)** - automatically pick: large items
>= TE, over-threshold items, red-flag items (V2), related-party transactions,
manual adjustments, month-end/year-end transactions.

**B. NSS testing (non-statistical sampling)** - sample a fixed count from the
remainder:
```
population_remaining = all_txn - target_selected - reusable_already_tested
NSS sample = select a fixed sample size from population_remaining (stratifiable)
```

Output fields: sample_id / entity_id / account_code / transaction_hash /
sample_type / selection_reason / testing_status / reuse_status.
**Linkage:** transactions with a high red-flag score are pulled into target even if
the amount is small (V2).

### Module 6 - Unique Transaction ID Engine **[V1] technical core**
Solves "how to recognise that a transaction appearing across different ledgers /
accounts / tests is in fact the same one". Generates a stable hash:

```python
import hashlib

def generate_transaction_hash(row):
    key = "|".join([
        str(row["entity_id"]),
        str(row["invoice_number"]),
        str(row["contract_number"]),
        str(row["bank_reference_number"]),
        str(row["counterparty_id"]),
        str(row["transaction_date"]),
        str(row["amount"]),
        str(row["currency"]),
    ])
    return "TXN-" + hashlib.sha256(key.encode()).hexdigest()[:16].upper()
# -> TXN-8F3A91C2B7D4E102
```

Two matching layers:
- **Exact match (V1):** the key fields above match exactly.
- **Fuzzy match (V3):** same supplier + close date + same amount + similar invoice
  number (edit distance), for real-world messy data.

### Module 7 - Evidence Reuse Tracker **[V1] most distinctive feature**
Each test writes to `evidence_tests`: transaction_hash / tested_account /
tested_assertions / evidence_type / evidence_reference / test_result /
prepared_by / reviewed_by / test_date.

When the same hash is selected under another account, it performs an **assertion
coverage** check:

```
assertions already tested  ∩  assertions required by this account
= fully covered   -> Reusable
= partially       -> Partially reusable (lists the assertions still to perform)
= no overlap      -> Not reusable
```

Example:
```
Revenue already tested: Occurrence, Accuracy, Cut-off
AR requires:            Existence, Valuation, Accuracy
Assessment:             Accuracy reusable; Existence/Valuation not covered
Conclusion:             Partially reusable -> only perform Existence + Valuation
```

Key point: **not "if tested then skip", but fine-grained reuse via assertion
coverage** - the most professional differentiator of the project.

### Module 8 - Red-Flag Alert Engine **[V2]**
Rule-based anomaly detection; each alert carries alert_type / severity /
alert_score / description / recommended_action: duplicate contract number,
duplicate bank reference, duplicate invoice number, same counterparty + same amount
high frequency, high amount missing contract number, revenue without matching bank
receipt, month-end/year-end revenue concentration, bank/customer/supplier
concentration. Linked to M5: `high red_flag_score -> pulled into target sample`.

### Module 9 - Dashboard & Review Center **[V1 lite / V3 full - delivered in V3.9]**
Pages: Engagement Overview / Materiality & Scope / Component Scope / Account Scope
/ Sample Selection / Evidence Reuse / Red-Flag Alerts / Review Summary.
Key metrics: in-scope components, accounts requiring testing, target/NSS sample
counts, **duplicate samples avoided**, reusable evidence count, high-risk alert
count, **Estimated time saved**.

> **Estimated time saved turns technical results into business impact:**
> `42 duplicate samples avoided x 15 minutes each = 10.5 hours saved`.

## 5. Architecture (V1)

```
+----------------------------------------------+
|                Streamlit UI                  |  pages: Upload / Materiality / Scope / Sampling / Reuse / Dashboard
+----------------------------------------------+
|            Service layer (pure Python)       |
|  materiality . scoping . sampling . hashing  |
|  evidence_reuse . (redflag V2)               |
+----------------------------------------------+
|      Data access layer (repository, sqlite3) |
+----------------------------------------------+
|                 SQLite DB                     |  see DATA_MODEL.md
+----------------------------------------------+
       Pandas handles CSV load / cleaning / vectorised computation
```

Design principles: **engines separated from UI** (engines are unit-testable pure
functions); **rules are configurable** (thresholds centralised, not scattered in
code); **every decision is explainable** (scope/sample/reuse all produce a reason
field).

### Team folders (V3.11)

A team shares one OneDrive folder instead of a database server. Because a
sync client can upload a half-written SQLite file or keep two people's edits
as conflict copies, an engagement is **checked out** before it is edited
(`teamfolder.py`): a lock file records who has it, the work happens on a local
copy, and Save / Check in replace the team file atomically. A save is refused,
and the work kept as a conflict copy, if the team file changed since check-out
or the lock was lost. Everyone else sees a read-only snapshot. Stale locks
(12 hours idle) can be taken over; an Admin can release any lock with a logged
reason. `workspace.py` finds the OneDrive folders on the computer and remembers
the chosen workspace per computer.

## 5a. Architecture (V4.0 - PRC group audit, P0)

V4.0 changes where the data comes from, not the existing engines. Auditors
no longer prepare CSVs in the database's shape: they receive each company's
trial balance as exported from its finance system (用友, 金蝶, NC, SAP, CSV),
and the system standardises, checks and maps it, then writes the inputs the
V3 materiality and scoping engines already use. The full review is in
`docs/CN_REFACTOR_REVIEW.md`; the rules are in `docs/AUDIT_RULES_CN.md`.

```
UI                 main.py (sidebar: 14 CSA-workflow modules, zh/en, default zh)
                   pages_cn.py (modules 1-3, benchmark picker, standards registry)
                       |
Service            intake.py: engagement profile, files, parse -> standardise ->
                   confirm (data version), checks, mappings, statements,
                   group aggregate, version impact, prepare_scoping
                   pipeline.py (V3 workflow, unchanged)
                       |
File ingestion     ingest/reader.py      xlsx / xls / csv -> raw grid (GBK, hidden
                                         rows/cols, merged cells, formulas)
                   ingest/header.py      header rows, 20 fields + confidence, title
                                         metadata (entity, period, unit, currency)
                   ingest/amounts.py     amounts, units, debit/credit directions
                   ingest/trial_balance.py  grid -> standard rows + parse issues
                       |
Engines (pure)     account_tree   hierarchy, first-level totals, roll-up check
                   tb_checks      TB-01..TB-14, five statuses
                   coa_mapping    client account -> reference CAS account
                   fs_mapping     reference account -> statement line, reclasses
                   group_structure entities, consolidation prompts, components,
                                  pre-elimination aggregate
                   tb_versions    differences between two versions
                   + the 15 V3 engines (materiality, scoping, sampling, ...)
                       |
Standards          standards.py + data/standards/cn_standards.json
                   (default Jurisdiction Profile: CN; rule -> standard -> test)
Reference data     data/reference/cas_accounts.csv, fs_lines.csv
Persistence        db.py (SQLite; additive migrations)
Export             workpaper.py (adds data versions, checks, mappings, aggregate)
```

Separation, as the brief asks:

- **Parsing knows nothing about auditing standards.** `ingest/` only turns
  cells into numbers and fields; it is reusable for journals and schedules.
- **Engines are pure functions** with no Streamlit or SQLite import; they are
  unit-tested directly (`tests/test_tb_checks.py`, `test_coa_mapping.py` …).
- **Standards live in one registry.** Rules carry a `basis` (准则要求的系统支持 /
  会计准则列报要求的系统支持 / 实务做法 / 示例参数（事务所政策） / 系统设计) and the
  tests that prove them; `tests/test_standards.py` fails if a percentage is
  labelled as a standard requirement or an exposure draft is cited as current.
- **The system suggests; the auditor decides.** Mappings, components,
  consolidation scope and benchmarks are never confirmed automatically; every
  decision is written to `review_logs` with who, when and why.
- **Nothing is overwritten.** Each import is a new data version; V3 CSV data is
  replaced only on an explicit tick.
- **No external services.** All processing is local; no third-party API sees
  client data. V5.0 adds an optional language model that runs on the same
  computer (5h). Mapping uses deterministic, explainable scoring.

Choices made without asking (ordinary technical questions):

| Choice | Reason |
|---|---|
| Keep Streamlit + SQLite | works, tested, no performance or security reason to change |
| `xlrd` added for `.xls` | many PRC finance systems still export Excel 97-2003 |
| Store original files as BLOBs in the engagement database | one file per engagement keeps the OneDrive check-out model intact |
| Module ids `10.1`, `10.2`, `10.3` as strings | the brief's numbering; old `?page=N` links fall back to the dashboard |
| Planned modules (4, 6, 8, 12) listed, not built | the brief forbids fake pages (built in V4.1) |
| Statement format `GE2019` as a `format_version` | the 2026 CAS 30 formats are not issued yet; a new version can sit beside it |

## 5b. Architecture (V4.1 - planning and fieldwork, P1)

P1 adds the audit work that sits between the data (P0) and the V3 testing
engines. It follows the same layering: pure engines, two service modules over
SQLite, and Streamlit pages that only lay out screens.

```
UI          pages_p1.py  modules 4, 6, 8, 12 and the P1 sections placed on top of
                         2 (cross checks), 3 (FX), 7 (CSA 1401 scope), 9 (journal),
                         10.1 (populations), 10.2 (journal-entry testing)
                main.py  routing; dashboard adds fieldwork.p1_status
Service     planning.py  settings, FX rates, cross-document checks, analytics,
                         understanding / risks / CSA 1141, CSA 1401 decisions,
                         component auditors, PBC requests
            fieldwork.py journal import (parse -> standardise -> confirm version ->
                         J checks + X-02), JE flags and reviews, populations ->
                         transactions (read by the V3 sampling engine),
                         misstatements, adjusted TB, dashboard status
Engines     fx · cross_checks · journal_checks · analytics · risk ·
            group_scoping · pbc · misstatements      (pure functions, no I/O)
Ingest      ingest/journal.py  field recognition and standardisation of the
                               client's journal export
Output      workpaper._p1_sheets  16 draft sheets in the Excel working paper
```

How P1 connects to what was there:

- **FX** is applied in `intake.statements_cny`, so group aggregate, materiality
  benchmarks and the scoping bridge all use translated RMB figures once rates
  are entered; untranslated entities are still left out and flagged.
- **Risks** feed back into the V3 engines: assessed inherent risk is copied to
  `components.risk_rating` / `accounts.risk_rating` (`source = 'tb'`), which the
  line-level scoping and sampling already read.
- **CSA 1401 decisions** are stored per component (`scoping_decisions`,
  versioned) and copied to `audit_components.significance`; the V3 15% / 5%
  line-level suggestion stays below them, labelled as example parameters.
- **Populations** are defined from the current journal, reconciled to the TB
  movement, then written to `transactions` (`source = 'journal'`,
  `population_id`) and the line is marked for testing, so the existing Target /
  NSS / MUS sampling runs unchanged; samples carry `population_id` and a
  selection-kind label.
- **Journal-entry rules** work on vouchers (the journal entry), not lines: one
  flag per voucher and rule on its largest line; reviews are keyed by
  rule + voucher + row so they survive a re-run.
- **Misstatements** never touch `tb_lines`: the adjusted TB is computed on read.

Choices made without asking (ordinary technical questions):

| Choice | Reason |
|---|---|
| Two service modules instead of one per page | planning (before fieldwork) and fieldwork have different inputs; pages stay thin |
| Settings as JSON rows in `engagement_settings` | parameters change shape over time; no migration per new parameter |
| Cross-check follow-ups reuse `validation_followups` | one follow-up model for TB and cross-document checks |
| JE-11 aggregated per group company and account | a subsidiary trading with its parent monthly would otherwise produce one prompt per voucher |
| P1 sheets only for engagements with intake data | legacy V3 CSV engagements keep their original workbook |
| Demo journal dates moved off weekends unless planted | so JE-03 shows the planted Sunday entry, not noise |

## 5c. Architecture (V4.2 - the client's consolidation, checked; P2 part 1)

The system **checks** the consolidation the client's team prepared; it does not
prepare one (CSA 1401 asks the group team to understand the consolidation
process and perform procedures on consolidation adjustments). Same layering:

```
UI          pages_p2.py  module 3 tab "合并底稿及抵销": import (column roles and
                         field maps editable), check results with follow-ups,
                         eliminations, six layers, the client's entries
            pages_cn.py  module 3 in four tabs: pre-elimination sum, translation,
                         consolidation, scoping data
Service     consol.py    files received per kind, parse, confirm a version, run
                         X-07..X-10, company figures from the TBs (translated),
                         elimination analysis, six layers, stale results
Engines     consolidation   X-07..X-10, entry effects, expected eliminations,
                            six layers                   (pure functions, no I/O)
Ingest      ingest/consolidation.py  workpaper (two-row headers, company
                         columns), entries (carry-down), intercompany details
Output      workpaper.py "合并抵销分析" and "合并六层数据" draft sheets
```

How it connects to what was there:

- **Company figures** come from the same place as the pre-elimination sum
  (current TB, mapped lines, translated with the auditor's rates, after
  corrected audit adjustments for layer ②), so X-07 compares the client's
  workpaper with exactly what the auditor received.
- **X-04** (P1) now takes the intercompany balance detail for a company whose
  TB has no counterparty sub-ledger; `engines/cross_checks.intercompany`
  returns the lines on each side so X-10 can look for their elimination.
- **Results** are rows in `cross_check_results` (scope `cross`), so module 2's
  cross-document list, follow-ups, the dashboard and the working paper pick
  them up without new plumbing; the dashboard routes X-07..X-10 to module 3.
- **Staleness**: the last run time is compared with TB confirmations, rate
  changes and misstatement changes; the checks are not re-run silently.

Choices made without asking:

| Choice | Reason |
|---|---|
| The client's entry type decides adjustment vs elimination; description only gives a category for filtering | the client's own classification is what the workpaper columns follow |
| Lines missing from the client's workpaper compared as 0 | a line the client left out is itself a difference to ask about |
| X-10 reference amounts kept simple (book equity, stock × margin) and labelled as such | fair-value adjustments, deferred tax and prior-year items need data the client has not given; stated as not done |
| Demo workbooks written with a fixed timestamp | rebuilding the demo does not show 17 changed binary files in git |

## 5d. Architecture (V4.3 - leading digits and e-invoices)

Two analyses that are now common in practice, added in the same layers:

```
UI          pages_p1.py       module 10.2 tab "首位数字检验（本福特定律）": company,
                              population and test pickers, chart, per-digit table,
                              the lines behind each spike
            pages_einvoice.py module 9 tab "电子发票（数电票）": import, X-11 table
                              with follow-ups, invoice list
            main.py           sample outcome on 10.1, evidence prefill on 11
Service     fieldwork.py      populations for the test, spike lines, dashboard items
            einvoice.py       direction by tax ID, import, X-11 per company,
                              stale flag, the invoice behind a sample
Engines     benford           probabilities, z, MAD, noise-only MAD, spikes by
                              magnitude                   (pure functions, no I/O)
            journal_checks    JE-14 on top of the benford engine
            einvoice_match    revenue vouchers, five matching steps, red-letter
                              links, cut-off, X-11 results
Ingest      ingest/einvoice.py   standard-library XML / ZIP reader with a guard
Output      workpaper.py      "首位数字检验" and "收入与发票核对" draft sheets
```

How it connects to what was there:

- **JE-14** is one more JE rule: its flags go through the same review outcomes,
  not-run reasons and parameters as JE-01..JE-13. It flags lines, not vouchers,
  because the excess is in individual amounts.
- **X-11** results are rows in `cross_check_results`, so module 2, follow-ups,
  the dashboard and the working paper pick them up; the dashboard routes them
  to module 9. Confirming a journal and running the cross-document checks
  re-run X-11; otherwise a newer journal marks it stale.
- **Samples** link to X-11 through `transaction_hash` -> population line ->
  voucher, so the outcome follows the sample without a new link table.

Choices made without asking:

| Choice | Reason |
|---|---|
| Standard-library XML reader instead of cninvoice (MIT) | XML is structured, so no OCR is needed; cninvoice is a young third-party package with model downloads; fewer dependencies to vet |
| Element names from published samples, many aliases, with or without namespace | no official schema was found; unreadable files are listed with the reason rather than guessed |
| DOCTYPE / ENTITY refused, size and member limits | client files are untrusted input; refusing declarations blocks entity expansion and external entities without a new dependency |
| JE-14 default z >= 3.5 (two digits, at least 1,000 lines per account and side) | simulated on conforming data: chance spikes in about 4% of populations at 3.5 vs 18% at 3.0; at fewer lines the noise-only MAD already exceeds Nigrini's ranges |
| Noise-only MAD shown beside Nigrini's ranges | the ranges assume large data sets; without it a normal 1,000-line account reads as "nonconformity" |
| Revenue compared with the invoice amount net of VAT; matching steps in a fixed order, each stated | revenue is booked net; a stated rule lets the auditor judge each pair |
| Demo invoices marked "演示数据，非真实发票" with fictional tax IDs | simulated data must not look like a real invoice |

## 5e. Architecture (V4.4 - bank statements)

Bank statements against the books, in the same layers:

```
UI          pages_bank.py     module 9 tab "银行流水": import (sheet, fields,
                              defaults, preview), accounts and ledger mapping,
                              X-12 with follow-ups, reconciliation, B-checks,
                              fund-flow prompts with reviews
            main.py           bank line on 10.1, evidence prefill on 11
Service     bank.py           import per account, ledger suggestion and change,
                              reconcile one company, run_check, stale flag,
                              the bank line behind a sample
Engines     bank_checks       names (RapidFuzz), B-01..B-04, book entries,
                              match, cross-account, breaks, reconciliation,
                              X-12 results, BF-01..BF-03 (pure functions, no I/O)
Ingest      ingest/bank.py    header and meta recognition, standardise rows,
                              T/CICPA 0104-2023 XML reader with a guard
Output      workpaper.py      "银行流水核对", "银行存款余额调节表", "资金流水提示"
```

How it connects to what was there:

- **The books side** is the journal from V4.1: every line on the bank ledger
  account, with the counterparty taken from the voucher's other lines. The
  closing balance comes from the trial balance.
- **B-01..B-04 and X-12** are rows in `cross_check_results`, so module 2,
  follow-ups, the dashboard and the working paper pick them up; the dashboard
  routes them to module 9. Importing a statement, changing a ledger account,
  confirming a journal and running the cross-document checks re-run them;
  a newer journal or trial balance marks them stale.
- **Fund-flow prompts** reuse the JE review outcomes (`je_flag_reviews`), keyed
  on the transaction rather than its id, so a re-import keeps the reviews.
- **Samples** link to the bank line through `transaction_hash` -> population
  line -> voucher, as for X-11.

Choices made without asking:

| Choice | Reason |
|---|---|
| Read online-banking Excel / CSV and the CICPA XML; no PDF / OCR | the export and the XML carry the data as the bank holds it; OCR adds errors and models to vet |
| Direction turned round once on import (bank 借方 = payment) | the most common mistake when reading a statement; done once, everything after uses inflow / outflow |
| One book entry per bank line, same signed amount, 5 days (45 across the period end), same counterparty first | the simplest stated rule; splits and batches are left to the auditor rather than guessed |
| Wrong-account pairs only between accounts of the same company, same amount, within 5 days | a looser rule would pair unrelated items; both rows stay visible and the reconciliation shows them on their own line |
| A missing book entry whose amount equals a balance break is a missing statement row, not a reconciling item | the bank balance already contains it; adding it would count it twice |
| Balance difference explained only by timing items = Warning; with book errors = Failed | a reconciled difference can still hide errors that need an adjustment |
| Foreign-currency accounts not matched | the statement is in the original currency, the journal in RMB |
| RapidFuzz (MIT) for names; Splink not used | names need a ratio after the 有限公司 suffixes are stripped; record linkage with training is out of proportion for one company's statements |
| Prompts after 发行类第5号 5-15 with example thresholds | the rule is stated and the thresholds are labelled; prompts are questions, not findings |
| Account numbers shown as the last four digits | statements carry personal and company account numbers; the full number is only in the database (from V4.5 encrypted) |

## 5f. Architecture (V4.5 - data security)

The data the system holds, protected; how it is used, logged and watched.

```
UI          pages_security.py module 15: overview, inventory with decisions,
                              encryption and key (reveal), access log (chain
                              check), behaviour prompts (source, mapping,
                              coverage, reviews, parameters); reveal_widget
                              also on module 9; controlled export on 13
Service     protect.py        keys, tokens, vault, sealed files, migration
            security.py       inventory, live / demo / file events, rules,
                              controlled exports, dashboard items
            registry.py       signed access log, verify_log, security reviews
                              and settings
Engines     tokens            token format and masking (no keys)
            sensitive_scan    detectors (check digits, Luhn, surnames),
                              column classification, assessment vs level
            behaviour         DS-01..DS-07 (pure functions over events)
Data        classification.json  levels, types, basis, known columns
Demo        demo_security.py  60 days, 8 users, 9 planted cases
```

How it connects to what was there:

- **One choke point per kind of data.** Bank numbers enter only through
  `bank.import_statement` and files only through `intake.store_file` /
  `file_content`, so tokens and encryption are added there and nothing else
  in the matching, reconciliation or working papers changes: tokens keep the
  last four digits that `mask_account` already showed.
- **Migration** runs in `db.init_db`, which the app calls on every page: a
  `protect_meta.migrated` row makes it run once.
- **The access log** stays in the registry (one per workspace); the new
  columns are added in place. Prompts are computed when the page is opened
  (the log is small), and reviews are keyed on rule, user and start time, so
  they survive a recomputation.

Choices made without asking:

| Choice | Reason |
|---|---|
| Deterministic tokens (HMAC) rather than random ones | matching, grouping, unique keys and saved review keys keep working; random tokens would need a look-up for every comparison |
| Last four digits kept in the token | auditors and clients refer to accounts by them; the pages already showed them |
| AES-256-GCM with the token as associated data | authenticated: a ciphertext moved to another token fails to decrypt |
| Key outside the database, fingerprint inside | a copied database alone discloses nothing; a database is never mixed with another key's tokens |
| Log row signed with an HMAC chain, not a plain hash | without the key an edited log cannot be re-signed. The chain alone does not show that the newest rows were deleted; since V6.1 their numbers and a copy on each computer do (5s) |
| Reveal writes the log before decrypting | nothing is shown that was not recorded |
| Reviewer of a prompt must not be its subject | separation of duties, as for the misstatement review |
| DS-03 does not compare with colleagues by default | in the demo it flagged a heavy but normal exporter in his first week; too little own history is reported as not judged |
| Example levels in a JSON file | levels and their basis are the team's call, following GB/T 43697-2024; the code only applies them |
| No whole-file database encryption (SQLCipher) | a native dependency for a prototype; the sensitive columns and files are encrypted instead, and the limit is stated. Since V5.8 the files in a team folder can be encrypted as a whole, without SQLCipher (5p) |

## 5g. Architecture (V4.6 - risk operations)

```
UI          pages_security.py  behaviour tab in five parts: cases, rule
                               results, trying parameters, model, report
Service     security_cases.py  one function per step (file, assign, decide,
                               complete, verify, reopen), sync, views, history
            security.py        case_views, backtest, sweep, period figures,
                               report, dashboard items
            registry.py        case columns, write() = one transaction with
                               its log row
Engines     risk_ops           matching prompts, status, results, comparing
                               parameter sets (no database, no clock)
            user_days          features per user-day, Isolation Forest (until V6.1, see 5t)
            safe_export        text stays text in xlsx / csv
Demo        demo_security.py   HANDLING: a fictional team's decisions
```

| Choice | Reason |
|---|---|
| Extend `security_reviews` rather than add a table | a prompt has one record; two would disagree |
| State check, change and log row in one write transaction | two reviewers cannot both decide; no step without its log row |
| Case history read from the access log | the log is signed, a history table would not be |
| Prompts matched by key, else rule + user + overlapping times | a changed threshold moves where a burst starts; without this it would count as one lost and one gained |
| Events counted at the decision | a cleared prompt would otherwise hide the same account's later activity |
| Three outcomes, "explained" apart from "false alarm" | an authorised night export is a good prompt; counting it as false would push the thresholds the wrong way |
| No rate under 5 decided cases | 100% of one case says nothing |
| Lost confirmed problems shown beside removed false alarms | fewer prompts alone is not an improvement |
| Model on deviations from the person's own median, more than usual only (since V6.2 on how rare the day is for the person, see 5t) | comparing with colleagues produced DS-03's false alarms; a quiet day is no risk |
| Role and account changes left out of the model | they are rare for everyone, so an Admin's ordinary work topped the list; DS-06 covers them |
| Model days filed by hand | there is always a top 3%, whether or not anything is wrong |
| Simulated handling only in memory, marked | invented decisions must not reach a real register |
| Deadlines Monday to Friday | public holidays need a calendar that changes every year; stated instead |

## 5h. Architecture (V5.0 - agent team)

```
UI          pages_agents.py    start, progress, findings, decision, record
Service     agents.py          plan -> specialists -> check -> reviewer ->
                               summary; runs in a thread; adopt / reject
            agent_tools.py     16 look-ups over what the engines computed,
                               paged, masked, on a read-only connection
            llm.py             Ollama on 127.0.0.1: chat, tools, JSON schema
Engines     grounding          figures, dates, vouchers of a text against the
                               records it cites (no database, no model)
Tables      agent_runs, agent_steps (signed chain), agent_findings
```

| Choice | Reason |
|---|---|
| A local model | client data must not leave the computer; costs quality and speed against a hosted one |
| No agent framework | a plan, a loop and a check are a few hundred lines; every step has to be recorded and signed anyway |
| Specialists by audit area, few tools each | a 9B model loses its way with 16 tools and every record in one context |
| Agents read results and calculate nothing | the engines are tested; a model's arithmetic is not |
| The first two look-ups are made by code | left to itself the model queried company by company and never opened the recorded misstatements, so it reported AJE-001 as new |
| A look-up turn ends after 250 tokens | told to answer only "done", the model still wrote an essay of 100 to 150 seconds that nobody reads |
| The check in code comes before the reviewer | whether a figure is in a record needs no judgement and should not depend on a model |
| Verdict derived from statement-by-statement answers | asked for a verdict directly, the reviewer rejected all of 5 sound findings; asked statement by statement it got 6 of 7 calibration cases right |
| Companies chosen from a list in the schema | a finding naming three companies in one field failed the check for its form, not its content |
| Failed findings are shown, not dropped | how often the model is wrong is information |
| Adopted findings enter as "to assess" / a request not sent | adopting is the start of the usual workflow, not a way round it |
| Chain head in the access log, steps in the engagement | full prompts in the registry would copy client data out of the engagement |
| The model's memory is released after a run | about 6 GB; on a 24 GB computer with many programs open the first full run pushed it into heavy swapping |

## 5i. Architecture (V5.1 - what was left out, test papers)

```
UI          pages_agents.py    the list of matters no finding covers
            pages_evals.py     start a test, marks, case by case, compare
Service     agents.py          second_look: uncovered matters back to the agent
            evals.py           builds the papers on temporary copies, runs the
                               real team on them, stores what was written
Engines     coverage           pending records -> matters; covered or not
            agent_score        the key (31 cases) and the marking
Tables      agent_runs.coverage, agent_findings.origin
Files       agent_evals.db (this computer), data/evals/baseline.json (shipped)
```

| Choice | Reason |
|---|---|
| Coverage compared in code | the agent had been shown the record it missed; asking a model whether it forgot something is the same model again |
| Cited is not enough, the text must name the item | in the first test the agent cited the 380,000 break and wrote only "the balance is not continuous" |
| Records of one event count together | the same receipt is a bank flag, a bank check and a journal line; asking three times gives three findings |
| Three or more records of one shape are one matter | 19 expense claims under the limit are one pattern |
| A new, short conversation for the second look | only the uncovered records: cheaper, and the first ones do not draw the attention again |
| An agent's reason does not close a matter | otherwise a model could empty the list by writing excuses |
| Once, not until the list is empty | a loop would push the model to write something about everything, and false alarms cost an auditor's time |
| Marked by a key in code, no model as judge | the mistakes were planted, so the answer is known; a judge model would need its own test |
| A paper of ordinary business | finding more is easy by flagging everything; false alarms have to be measured beside it |
| What was written is stored, not only marks | the key can be corrected and old tests marked again |
| False alarms published, not tuned away before release | 4 of 5 on ordinary business; prompts changed to fit four examples would only look better |
| First-look marks kept beside the final ones | shows what the second look adds, from one run |
| Listening on 127.0.0.1 only | Streamlit listens on every network card by default; a team shares through the folder, not the port |

## 5j. Architecture (V5.2 - fewer false alarms)

`engines/rating.py` sits between the figure check and the reviewer. Column
`agent_findings.rating` keeps what the agent had written.

| Choice | Reason |
|---|---|
| Bound the kind and severity by the cited records | the rules have already rated them; the model raised medium prompts to High |
| The model quotes, code decides | asked for a judgement a small model agrees too easily; a quotation can be looked up |
| Lowered, not removed | the reason is written by the people being audited, so a person still gets the document |
| Revenue and control prompts cannot be explained by entry text | revenue recognition is a presumed fraud risk; a description does not show who approved |
| One question per record, only where it can matter | the demo's serious records mostly need none, so a run is hardly longer |
| Severity on the papers comes from the rules, not typed in | the V5.1 paper was easier than reality |
| A second paper, written first and not used for the change | otherwise the result only shows that four examples were fitted |
| Serious mistakes still rated serious, as a mark | false alarms fall to zero if everything is lowered |

## 5k. Architecture (V5.3 - misread records)

`engines/reading.py` runs with the figure check, before the reviewer; a problem
goes through the same single correction. No table changes.

| Choice | Reason |
|---|---|
| Our own records name the figure first (`差额`, `参考金额`, not `金额`) | part of the misreading was ours: a check record called a difference an amount |
| Code compares only what the engines' fixed wording settles | a finding wrongly refused costs more than one left to the reviewer |
| A figure with two meanings in the records is not judged | code cannot tell which one was meant |
| Hedged clauses ("needs checking whether ...") are not judged | a question is not a statement |
| Statements are cut out in code, not by the reviewer | asked to choose, it passed over the wrong one |
| The reviewer points at numbered originals | asked to copy them, it copied the statement and right findings were refused |
| The verdict still follows in code | as in V5.0 |
| The title is judged with the first sentence | alone it is a heading; the reviewer refused it for saying nothing |
| Part of the test paper kept back; right statements counted as well | a reviewer that doubts everything catches everything |
| A range of records counts as each record in it (V5.3.1) | right findings written as "CHK:113-115" were refused; every one must still be cited |
| No instruction against misreadings (V5.3.1) | with it the agents left things out; the check and the reviewer catch them afterwards |

## 5l. Architecture (V5.4 - a second group)

`demo_second.py` builds another group in a temporary folder when the paper `second` is
run; nothing of it is shipped or written to a workspace. No table changes, and the
agents' files are the same as in V5.3.1.

| Choice | Reason |
|---|---|
| A new group, not more mistakes in the first | the agents were adjusted on the first group's companies, accounts and wording |
| The key written before the first run, and not changed after it | otherwise the key drifts towards what the agents say |
| 6 kinds of mistake the first group does not have, marked apart | separates "knows this mistake" from "can read a record" |
| What it shows is reported, not repaired, in the same version | an agent adjusted on it would need a third group |
| The checks (X-03, JE-05) were repaired | they are rules with a right answer, not the thing under test; the first group's records are unchanged |
| The file writers of `demo_cn.py` take the group as a parameter | one set of formats; the first group's 20 files are byte for byte the same |

## 5m. Architecture (V5.5 - what the second group showed)

Four faults were found on the second group. They were looked for, repaired and tried on
the first group, where all four can be seen too; the second group was then run once.
No table changes and no new package.

| Choice | Reason |
|---|---|
| Warnings about one voucher, invoice or payment join the second look; the others stay out | a sale without an invoice is only a warning. Warnings about units or timing are many and ordinary |
| Up to three batches of six, each matter asked about once | with one batch, what came seventh was never asked about |
| An entry that raises the profit is not lowered for its own description | "moved to construction in progress" is what the entry does, not a reason |
| "Nothing unbooked" is not read as "unbooked" | the check looked for the word without looking at what stood before it |
| To disagree, the reviewer has to point at words of a record that say otherwise; code looks whether they are there and differ from the statement | it had refused right findings for being short, for a minus sign, for being a judgement |
| That question filters and does not search | asked about every statement, it caught none of 13 misread ones |
| The question has three answers: opposite, not in the record, the same. A quotation that gives the same name another figure or count is a contradiction; a bare opinion ("the data is inconsistent") needs no record | with only "opposite or not", a made-up cause was "not opposite" and passed; four plainly misread practice statements that the reviewer had caught were let through |
| Three more readings are compared in code: a figure given to another account or company, money in and out told the other way round, a new balance called an increase | the records settle these; on 300 stored findings of the first group they reported two, both misread |
| Tried and dropped: one question per part of a sentence; statements without record numbers; "an account that no cited record names" | half of the right findings refused; nearly everything passed; 4 of 7 hits were right findings |

## 5n. Architecture (V5.6 - a third group, two repairs)

No new package. V5.6.2 needs Streamlit 1.56 or later: from there on tabs with a key stay
open. V5.6.3 adds one column to the access log: which key signed the row.

| Choice | Reason |
|---|---|
| A third simulated group takes the second one's place as the unseen test | V5.5 repaired what the second had shown. A test whose faults were repaired measures the repairs, not the agents |
| Its key was written before any run. The repairs were finished before the old version's result on it was known; then the new version ran on it once | which mistakes were missed would say what to change, and the marks after that would only measure the change. The numbers of the cases the old version found were seen in a log later, with the code already frozen: nothing was changed for them, and later repairs must not start from them |
| 11 of its 35 mistakes are of kinds neither other group has | a group with only known kinds shows that names can change, not that the agents cope with something new |
| One import for the second and third group; each module holds only its data, files and names | a fourth group needs no second copy of the import. The records of the first two groups are the same before and after |
| The answer's form does not allow a straight quotation mark in the text, and wants a mark at the end | inside a JSON string that mark ends the string: the model meant to close a quotation and closed its answer. Asking it in words not to is not reliable; the form is enforced by the model service while the text is written |
| A text that still breaks off goes back once, like a wrong figure | another model service may not enforce the form |
| "Or else ..." after an advice belongs to the advice; "it may be A or B" needs no record | no record can hold either. One cause alone ("it may be booked twice") is a claim and is still looked up |
| On a language switch every choice with a key is set again to its own value (V5.6.1) | the browser keeps a choice as its text on screen and would send the old text, which falls back to the first option. With only the menu repaired, the other choices on the page fell back unseen and were saved that way |
| An option is a key and its text comes from `format_func`; "all" is an empty text, not None (V5.6.1) | a value that is itself a text of one language, or nothing at all, cannot be handed over |
| Records are chosen through one function, `pick_record` (V5.6.1) | a record's text changes when the record is edited, renamed or filtered; the choice is then set again, as on a language switch. A record just saved becomes the choice, so that a second Save changes it |
| Records with the same text show a number (V5.6.1) | the browser sends a text, and of two equal ones the last is always taken. Files and engagements show their own number, which modules 1 and 14 list; other records their place among the equal ones |
| After a switch of engagement one run is made without the module (V5.6.1) | the browser forgets a field only after a whole run without it. The other way is the engagement's number in the key of every control: one forgotten would write one client's text into another client's file |
| A button that writes goes through one class, `Once` (V5.6.2) | a second click while the page still works on the first starts it again with the same button pressed, and the work was done twice, or on the next record of the list. After its work a button has another key: the late click finds nothing. For 0.7 s a click on the new button still belongs to the first |
| "Done" is noted in a plain dict fetched before the write (V5.6.2) | the second click can cut in at every look into the session, also between the write and the note |
| One window works on one click at a time: `fastReruns = false` (V5.6.2) | by default the second click gets a run of its own beside the first, and both write. The price: during a long calculation another click is answered only after the current step |
| What was saved is said in the next run, at the button (V5.6.2) | a page is drawn again right after a save, which wiped the message out unread. Not in a box that folds, and not a screen above |
| It is said in the corner of the window as well where the button goes with its box, where a table comes in above it, and where archiving the open engagement opens another (V5.6.2) | the page then stands somewhere else, and the message is out of sight |
| The card of each finding has a key (V5.6.2) | the browser knows a box without one by its place in the list. After a decision the open "Adopt" box stayed there for the next finding, its button under the mouse |
| Tabs have a key, and what comes and goes above them or above a form is drawn into a container that is always there (V5.6.2) | the browser knows a block by its place in the page. One warning more or less, and the tabs below went back to the first one and the page to its top |
| No form is emptied by the browser (`clear_on_submit`) (V5.6.2) | it does so at the first click; the second sends an empty form, takes the place of the first, and the file was not received |
| Every query goes through `db.read_sql` (V5.6.2) | pandas 3 returns NaN for a missing text as soon as another row has one. NaN counts as true: it was shown as "nan" and saved as such |
| A key that does not fit is an ordinary refusal, a ValueError (V5.6.3) | the pages already show each of those where it happens. An error of another kind passed them all and stopped the page |
| The key is checked before anything is written or deleted (V5.6.3) | after a refusal the page goes on and may save something else; what was half done would be saved with it |
| An engagement with another key still opens, with a notice on the modules that open, receive or sign something (V5.6.3) | balances, mapping, scoping and working papers need no key. Locking the engagement would stop work that is not affected. Since V6.1 another key for the log stops everybody before the sign-in: without it nobody can say who may do what (5s) |
| The notice names the file with the right key if it is still in the folder, but does not use it by itself (V5.6.3) | after a OneDrive conflict both files are there. Which one the workspace keeps is for a person to decide: other engagements may need the present one |
| A signed row names its key. One of another key "cannot be checked": it is neither intact nor altered, and its number is shown (V5.6.3) | "altered" was a false alarm, and "intact" would let an edit hide behind the name of another key. A time with another key leaves one block of rows, such an edit a single one |
| Rows from before V5.6.3 name no key. If none of them fits, it is another key; if some do, the others are reported as altered or of another key (V5.6.3) | another key fits none of the older rows, an edit spoils only the rows it touched |

## 5o. Architecture (V5.7 - who may open which engagement)

```
UI          pages_access.py   status and watch in the sidebar; page without an
                              engagement; members (module 14); review (module 15)
            main.py           offers only the engagements in access.mine; the role
                              there, not the account's, decides what may be done
Service     access.py         giving, changing, ending, emergency access, review,
                              the table replayed from the log, who sees which rows
            registry.py       engagement_members; the first members of a workspace
                              from before V5.7
            protect.py        a missing key file is reported, not replaced
Engines     behaviour         DS-08 (emergency access, access given to oneself);
                              DS-05 also for somebody who is no member
```

What the rule asks and what is a choice: 《会计师事务所数据安全管理暂行办法》
(财会〔2024〕6号), in force since 1 October 2024, asks for rights by least privilege, a
periodic review and access records (art. 7), and rules out accounts without limits or
monitoring (art. 23). It names neither rights per engagement nor an interval. Those are
choices of this prototype, and whether the measures apply to an audit depends on the
client (art. 2).

| Choice | Reason |
|---|---|
| Two roles, and the lower counts | the account says what a person is qualified for, the engagement what they are there for. A reviewer who only prepares in one engagement clears nothing there, and a wrong entry in one of the two gives nobody more |
| A reviewer of the engagement decides on its members, not only an administrator | the people who run the engagement know who works on it; administrators do not have to become members to manage it |
| Nobody decides on their own access, except an administrator when there is nobody else who could | separation of duties. A workspace with one person would be locked for good otherwise; the exception is prompted as DS-08 |
| Emergency access instead of "an Admin sees everything" | an account that opens everything unseen is what art. 23 rules out. Refusing it altogether would leave a team without help when its data does not open |
| It is read-only, on a copy, for hours, and always prompted | looking is what the emergency needs. The prompt is not a suspicion: somebody else checks every one of them |
| Rows end and are not deleted | "who could open this on 12 November" has an answer, and DS-05 can tell a member's work from a stranger's |
| The table is replayed from the signed log | SQLite has no users: whoever has the file can write a row into it. Without the key they cannot sign one. Up to V6.0 the two were compared and a difference reported; since V6.1 such a row lets nobody in (5s) |
| Everybody keeps their access on the first opening, marked for review | closing the engagements would stop every team on the day of the update. Nobody has confirmed these rights, so they are due at once |
| The table is made together with its first rows, in one transaction | another window could otherwise find it empty, and every engagement closed to everybody |
| Every page asks again who may open what; an open window looks every half minute | sign-in is no longer the moment that counts: a right ends while somebody works |
| In a team folder the work is saved and handed back before the engagement closes | what was typed with the right to do so is not lost, and the engagement is not left locked by somebody who cannot open it |
| The log on screen: administrators see all rows, reviewers those of their engagements and those of none, preparers their own | the log names the engagements and who worked on them |
| A missing key file stops the program before the sign-in | in a team folder the file may still be on its way. A new key in its place makes everything encrypted before unreadable, and nobody had asked for it |

Limits: this is a control of the program. Whoever has the folder can open the databases
with other tools; client files and full account numbers are encrypted, balances and
journals are not, unless the team folder is encrypted (V5.8, 5p). A right taken away in a team folder reaches a computer when it
syncs. Versions before V5.7 do not ask; DS-05 reports what was done with them.

## 5p. Architecture (V5.8 - encrypted engagement files)

```
UI          pages_sealing.py  own password at sign-in; page while waiting for a
                              key; handing out and doubts (module 14, members);
                              switching on, state, recovery key (module 14,
                              workspace)
            main.py           the open keys, in the memory of the session only;
                              re-keys after sign-in, a reset, a removal
Service     sealing.py        keys, envelopes, signatures, the file format, hand-outs,
                              recovery key, what the signed log confirms, what this
                              computer remembers
            teamfolder.py     when a file goes to and from the folder; a "box"
                              says how: Plain copies it, sealing.Box encrypts it
            registry.py       user_keys, engagement_keys, recovery_keys; scrypt
Engines     behaviour         DS-08 also for a hand-out with the recovery key
```

The question was not how to encrypt a file but who can open it. One key for the whole
folder would have been simple, and everybody with the folder would have had it.

| Choice | Reason |
|---|---|
| The whole file is encrypted by the program, not the database page by page (SQLCipher) | in a team folder a file is only ever replaced as a whole, so nothing is lost by it; no native dependency; the working copy stays an ordinary SQLite file for everything that reads it |
| A new key with every save, wrapped for each member in force | taking an envelope away is worth nothing if the key stays the same: whoever has left may have kept it. The cost is one more wrap per member, a fraction of a millisecond |
| Key pairs, not a password per engagement | nobody has to be told a password, a member can be added while away, and one password opens all engagements a person has |
| The private key is locked with the person's own password (scrypt), and the password hash is no weaker | the folder holds both. PBKDF2 beside it would have been the easier way in, so the hash of such an account is scrypt, too |
| A password somebody else set is good for one sign-in | the key would otherwise be open to the administrator who set it |
| Administrators decide who is on the list, but a public key new to the file enters only by somebody who can open it | whoever controls the list would otherwise read everything by adding an account or resetting a password. The hand-out is signed, so a row written into the registry does nothing |
| Whoever saves a file signs it, whoever hands out a key signs for it (Ed25519) | encryption says who can read a file, not who wrote it. Public keys are public: with them anybody who has the folder can make a file that opens for all members, and for themself, and would read whatever is saved over it next |
| The signatures make a line, kept in the file for each person | somebody back from leave finds a file signed by a colleague they have never seen. The line leads there from the people they know |
| Each computer remembers the file it saw last, outside the folder | everything in the folder can be replaced, the log included: everybody who works in the workspace has the key that signs it. What is on one's own computer nobody else can change. Only the first look has nothing but the log to go by (as SSH does with a new server) |
| A signature that lets somebody in counts from the number of the file it was made for | whoever came in at number 5 and left at 8 cannot use it at 10 |
| An older file opens with a notice, brings back its content but not its list, and is not renewed by the program | restoring an earlier version is an everyday thing in OneDrive and has to work. It would bring back everybody who was in it then, though. And encrypted anew without being asked it would be the latest one, and the notice gone before anybody had seen it |
| A fingerprint to compare before the hand-out | the program cannot know whether the key on screen is the person's. Two people on the phone can |
| Adding a member does not hand them the key, even if whoever adds them could | nobody has seen the fingerprint at that moment, and the password of that account may have been reset the day before |
| Members and keys must match the signed log, by rows that are signed and intact | the hand-out is only as good as the list it goes by. A row without a good signature is no proof |
| After a row that was altered or cut out, access given before it counts again once somebody else has kept it in a review. A person's key from before it is marked, a recovery key refused at the hand-out | the missing row may have been the end of any of them. Whether somebody belongs here a reviewer can say, so it comes up as due in the access review; whether a key is still theirs only the person can, by its fingerprint, and to refuse them all would mean a new password for everybody. Another recovery key is quickly made |
| The first encryption of a file does not wait for that new recovery key | until then everybody with the folder can read the file, and an altered log must not keep it that way |
| An altered log takes no key away: only whoever has no valid row of their own is left out of the next save. An engagement is not encrypted by itself while a member is in doubt | a check that locks people out would be a way to lock everybody out, with one row cut out. A person looks first; an administrator who has done so can go ahead |
| Rows signed with a master key the workspace had before still count, if the first row of the present key follows on from them | a lost key file is replaced now and then. Shutting out every member of before would help nobody |
| A recovery key, made before anything is encrypted, shown to have been kept, in two parts if they like | without one, two forgotten passwords are the end of an engagement. With one in one hand, that person can read everything. Of two parts each is random by itself |
| A new recovery key is confirmed by a member of each engagement | an administrator could otherwise make one for themself and wait for the next save |
| Emergency access needs the recovery key | the account alone must not open an encrypted file; asking for the parts brings a second person in |
| Encryption starts for an engagement when all its members have a key | nobody is shut out on the day it is switched on. An administrator can go ahead for one engagement |
| No way back to a readable file, and no save that no member can open | the first draft took an encrypted file that had been deleted or swapped while somebody worked on it for one that had never been encrypted, and wrote the work back readable. Now a readable file in its place is not even opened; the work stays on the computer, or goes beside it encrypted for the members it remembers |
| Off until an administrator switches it on, and for team folders only | it asks something of everybody: a password of their own, an update, a recovery key to keep. On one computer the disk encryption does the same job |

Limits: the registry is not encrypted (names, accounts, the log). The working copy is an
ordinary database while the engagement is open. A member can keep what they have seen, and
what a member signs is believed - also after they have left, by a computer that has not opened
the engagement since. A computer that opens it for the first time goes by the log, which
everybody who works in the workspace can sign: with `auditscope.key` a colleague who can
program can make the list and the log agree on whatever they like, and then the fingerprints
are all there is to compare. Rows cut off at the end of the log left no gap in it up to V6.0: a
removed member could get back on the list that way, and into an engagement that is not
encrypted yet. Since V6.1 each computer that has seen the rows adds them again (5s). Whoever can
write to the folder can delete files or put back older ones; the first is plain to see, the second is
pointed out. OneDrive keeps earlier, readable versions until somebody deletes them. The
primitives are standard ones; their combination is this prototype's own and has not been
reviewed.

## 5q. Architecture (V5.9 - exports that can be traced)

```
UI          pages_exports.py  the form in front of every export; module 15, exports and
                              tracing: a found file, reporting a leak, the register
            main.py, pages_p1.py, pages_security.py, pages_access.py, pages_sealing.py
                              say what is exported and how it is made, nothing more
Service     exports.py        hand_out: number, marks, entry, signed log row, then the
                              file; trace: a file against all exports; report; check
            protect.py        the key for marks, from the master key; the key for
                              contents, in each engagement's own database
            registry.py       the table exports
Engines     tracing.py        one form for a cell's text; marks; fingerprints of rows;
                              how likely it is that so much fits by accident
            behaviour.py      DS-09
```

The question was what can still be known about a file that has left the program. The
person who passes it on decides what is left of it, so there are four answers, from the
strongest to the weakest, and each says what it is worth: the same file, marks, the same
rows, a number that is written in it.

| Choice | Reason |
|---|---|
| The mark is in the font colour, never in a value, a text or the order of rows | an export is audit evidence. Amounts changed in the last digit, invisible characters in a name or rows in another order would carry a mark just as well and make it worthless |
| Each cell has its own mark, from its own text | the usual case is not the file but a part of it: some sheets, rows sorted by amount, a block pasted into another workbook. A pattern over the whole sheet is lost with the first sort |
| A key of its own for every export, derived from the workspace's key and the number | whoever has two exports can see that the colours differ, but can neither tell whose they are nor make those of a third |
| Named only if such a fit is less likely than one in a million, the number of exports counted in | the result is held against somebody. With 500 exports in the register the fifth cell is needed, with four the fourth |
| The entry before the file | a file with a number that nobody can look up would be worse than none |
| Numbers are random | two computers may both export while OneDrive has not synced; the next number would be given twice |
| A digest of the entry in the signed log row | the register is a table that whoever has the file can edit; the log's signatures cover it, too |
| The key for contents lies in the engagement's own database | since V5.8 nobody but the members can read an engagement. Plain hashes of its rows beside the registry would undo that: anybody could try out whether a company or an amount is in it |
| Two texts of a row are compared, not whole rows | columns are deleted, names cut, amounts rounded. What is left of the row still fits |
| Only pairs that would hardly meet by accident are kept and counted | in a large export every clerk stands beside every account on every day. A row of the group's other company is made of the same texts |
| All exports that hold the rows are listed, the ones that hold them for the most part first | the rows cannot tell a month's export from the year's. Leaving out the one with the weaker evidence hid the true source |
| By rows it is a clue, and the page says so | the client has the same data. A file just as the client gave it is known by its hash and never listed |
| A file for the client names nobody | the recipient has no need to know who in the team made it, and the firm can look it up by the number |
| Tables on the pages can be neither downloaded nor copied | "select all" and "copy" took the whole table past the form: no purpose, no entry, no marks, no limit of rows. Streamlit has had a setting for it since 1.60 (`client.disableDataExport`); before, only its download button was hidden with a style. Copying a single value goes, too: the price of it |
| DS-09 is for the person who exported it, and somebody else deals with it | as with the other prompts. It is a reason to ask, not a finding: the file may have gone through other hands |

How the rows are compared. `fingerprint` keeps for every export how often each text occurs, as
a power of two, and which pairs of texts stand in one row, if two texts as frequent as these
would by accident meet in at most 1/4 of a row (x rows with the one, y with the other, n rows:
x · y / n). `compare` asks of each row of the file: do at least half of its pairs stand in the
export, also of those with its date, and three quarters of the rare ones? How likely that is by
accident follows from the rarest pair with a date or an amount. `holders` names an export if at
least 30% of the rows that can be told are in it and all of that has at most a 2% chance.

What measuring changed. The first version kept some hashes of each row and passed every test:
parts of the exports were found, other months were not. Then I tried the other company of the
group: the same days, clerks, accounts and suppliers. In the larger ledgers 30 rows of it were
taken for the export's every time. The tests had not asked that question. The version above
names no such row, in ledgers of 60 to 100,000 rows, and says "not found" more often for a
single row instead.

Limits: marks go with the colours (values only, .xls, a colour set by hand); PDF and pictures are
not read, and of a Word file only its number (V6.0); amounts in 10,000 yuan cannot be told by the rows in an export of
100,000 rows for a year; a table that can be edited can still be copied; everybody in the
workspace has the key for the marks, so they are no signature of a person; not tried in Excel
or WPS after editing there.

## 5r. Architecture (V6.0 - dealing with a leak)

```
UI          pages_incidents.py  module 15, incidents: facts, duties, stopped exports,
                                drafts, history and closing
            pages_exports.py    recording a leak opens one; whom an export concerns
Service     incidents.py        the steps, who may take them, what is left to do, the
                                facts for the drafts
            exports.py          counts whom a file concerns before it leaves; refuses
                                while exports are stopped
            security.py         overview, operations report
            registry.py         the table incident_steps
Engines     exposure.py         whom and what the cells of a file concern
            people.py           names in bookkeeping summaries
            duties.py           what has to be done, for whom, by when
            notices.py, docx.py the drafts, and a Word file made of them
Data        incident_rules.json the articles, when each is in force, where it was read
```

The question was what somebody needs in the first hours after a file was found: not the text of
the law, but what to do now, what has to be asked first, whom to tell by when, and who decides.

| Choice | Reason |
|---|---|
| A time is called a legal one only where a rule gives hours or days | the brief for this system: no rule of the firm is passed off as a legal one. Most rules say "at once" or "promptly". The 72 hours that people expect are from the GDPR |
| Each article has the days it is in force, and the day of discovery counts | the duty of secrecy moves from article 19 to article 21 of the CPA law on 1 January 2027, with another wording. What was found in December is judged by the rules of December, also when it is looked at in March |
| What is not known is "to be judged", never "does not apply" | in the first hour hardly anything is known. A missing answer must not look like the all-clear, and "no name was recognised" is not "nobody is concerned": a person has to confirm it |
| The whole export counts for the duties, not only the part that was found | the rest may be outside as well. Both figures are shown |
| Only figures in the registry, names in the session of whoever has the file | everybody who has the folder can read the registry, also since V5.8. A list of the people hurt by one leak would be the next one |
| Every export is counted when it is made | when it is found outside, the file of that day may be gone. The figures are still there |
| A name in a summary is told by its place | 安装 and 安娜 look alike; "付…差旅费" tells them apart. A list of names would miss the rare ones, a language model could not say why, and either is more to install |
| Steps are added, nothing is changed | who knew what at which time is what an inspector asks. The incident is the sum of its steps, and each of them is in the signed log, too |
| A second person for what is left out, none for what is done | leaving something out is what does harm if it is wrong |
| New facts undo it | the consent was given on other facts |
| Whoever exported the file can report it, and no more | they are often the first to know. They are also the one whose work is looked into |
| The time runs from the first time the file was seen | somebody may report later that they had seen it before |
| Exports are stopped at the one way out that V5.9 has made | one place to check, on every page. The drafts may pass: they are part of the work |
| A drill is an incident that prompts nothing and stops nothing | a plan that was never tried fails on the day. Whoever exported the file may take part in it |
| The figures of an export are not in the digest of its entry, but in the clear in the signed log row | a colleague's V5.9 on the same folder does not know them and would report every new entry as altered |
| The Word files are made by hand | a letter is edited before it is sent. Headings, paragraphs and tables need a few small parts of XML and no new package |

How a name is told in a summary. A name is a surname and one or two more characters, and so are
many words. `people.named_in` looks at what stands before and after it: a verb or a role before it
(付, 报销, 司机), a purpose or the end after it (差旅费, 工资), and it is on no list of words and
places. Where three or more names stand in one place of a summary and hardly anything else does,
whoever else stands there is a person as well, also with a rare surname. On made-up ledgers, 40
for each set:

| Set | Of the people found | Of what was found are people |
|---|---|---|
| the one the rules were written on | 100% | 100% |
| four that showed what was missing | 90 to 96% | 92 to 99.8% |
| the last one, written after the rules were final | 92% | 99% |

What the tests found. A draft that was made before the first measure was recorded crashed the
page. The time ran from the last report, so somebody who had seen the file earlier made no
difference. A masked card number with blanks was not seen as one. The browser showed another one:
whom a file concerns was read from the text that V5.9 compares, which has no capitals, so
"John Smith" stood in small letters in the list for the client, and the tokens of accounts were
not counted. Putting 143 faults into the code one at a time showed 19 that the tests had not
noticed. There are tests for them now, and a line that did nothing is gone.

Limits: a list to work through and no legal advice; the rules are gists, read on the day the file
says; names were only measured on made-up ledgers, and in a summary only Chinese ones are told; two
people of one name count once; the drafts are in Chinese only and were not opened in Word or WPS; a
computer with V5.9 does not honour stopped exports; reminders reach only those who open the
program.

## 5s. Architecture (V6.1 - attacking it myself)

```
UI          app.py              the start: headers on every answer, and the names under
                                which the program answers
            main.py             the pages (app.py until V6.0)
            screen.py           the one place every text passes on its way to the browser
            pages_lock.py       the cover over a page nobody looks after, the sign-out,
                                the wrong passwords before this sign-in
            pages_attacks.py    module 15: the attacks and what was seen; the controls
                                beside GB/T 22239-2019
            pages_security.py   the page before the sign-in for a key that does not fit;
                                rows of the log that were added again
Service     attacks.py          39 attacks, each in a process and a folder of its own
            registry.py         what the signed log says of accounts, passwords, members
                                and settings; the order of its rows; the waits
            logcopy.py          the copy of the log on each computer
            access.py           what does not agree, in words; who has to be confirmed
Engines     passwords           what somebody would guess first
            unseen              characters that nobody sees, digits in other forms
Ingest      reader              limits for a file, before and while it is read
```

The versions on data security, 4.5 to 6.0, each closed a gap that I had thought of. The question
here was the other way round: what would somebody try who wants in, or wants data out? And does it
work? A list of what is switched on does not answer that.

| Choice | Reason |
|---|---|
| An attack is a small program, and what counts is what comes out: was a picture fetched, is the role higher, did the program stop | "the check is there" is what the defender believes. The same programs run against V6.0: 23 of the 39 get through, so they are real |
| Three results: kept out, pointed out, got through | three things nobody can prevent here: that somebody with the file deletes rows of the log, that somebody wipes the number off an export, and that a model believes an instruction hidden in the records. Each leaves a trace that the program shows. Calling that "kept out" would be false |
| Each attack in a process and a folder of its own, for two minutes at most | one of them is a file that would fill the memory. The workspace is neither read nor changed |
| What is left stands beside each attack | a page that only shows green says nothing |
| Every text passes one place on its way to the browser | a page has more than 40 kinds of places for a text that fetch a picture by themselves (body, label, tooltip), and the next page would have forgotten one. Which fields the browser reads as Markdown is known there, and a test fails when Streamlit gets a new one |
| The browser is told by a header to load nothing from elsewhere (Content-Security-Policy), as a second line | Markdown has more ways to write a link than anybody remembers. The two lines do not rely on each other |
| An address stays readable (`hxxps://`) | it is part of what the client has written. Only the way there is gone |
| Size, cells, rows and letters are counted while reading | what a zip file says of its size was written by whoever made it |
| A cell with unseen characters is read without them and named on the page | refusing the file would stop the work. Saying nothing would hide that one name was made to look like another |
| Waits that grow, no account that is locked | a lock after five tries lets anybody shut out the only administrator. NIST SP 800-63B-4 names growing waits, 30 seconds to an hour, among the means; it also asks for a stop at 100 in a row, which is missing here for the same reason |
| The log is where wrong passwords are counted | nothing new that could be set back, and in a team folder every computer sees the same number |
| Passwords that are guessed first are refused. No rule on kinds of characters, no change every so many days | SP 800-63B-4 compares with a list and rules the other two out. 等保 2.0 asks for complexity and regular changes: the page shows the two side by side and says what is there |
| A cover first, the sign-out later | a sign-out loses what is being typed, and people would set the time to the longest |
| A click that comes before the cover does nothing, but the page is drawn below the cover all the same | a computer that wakes up looks at the clock some seconds later, and a person is quicker. A page that is not drawn loses its fields in the browser. Streamlit has no word for "as if no button had been pressed", so this leans on a private method of it; tests notice if an upgrade takes that away |
| An account may do what both the table and the signed log say; the lower counts | with a database tool anybody can write a role into the table, but not sign a row for it. That the table can still take something away is no way in |
| A row that was altered lets nothing hold for whom it tells of | it may have been the row that ended their access. To treat it as "not there" would be a way to undo that |
| What is gone is added again as a new row, not put back in its place | the log only ever grows. A row written into the middle would look like a forgery, and the new one also says that something was gone |
| A row that was added again gives no right back; what it ended or lowered stays so | it proves what was once so. Who had which rights before is for an administrator to say |
| The chain first, the signed time second, the number never | the number is not signed: a genuine old row copied to the end would be the last word. The clocks of two computers differ, sometimes by days; the chain says which row was there when the other was written |
| What an older version did not note is signed once, and only if the log shows an older version at work | before, whoever deleted the table of members had the program itself sign access for everybody |
| After damage an administrator confirms the accounts, by name, with a row in the log | only a person can say whether a colleague still works here |
| With a key that has not signed the log nobody signs in | nobody could be proved to be an administrator. To go on would be a way in: put another key file there |
| A right is asked again where something is done | a page that forgets to hide a button gives nothing away |
| No second factor, no log server, no rows signed by each person | each needs something outside this program or a key of each person's own for the log. They are named as missing |

How the order of the rows is found. Each signed row holds the hash of the row before it, its own
time and its contents, but not its number. `in_order` takes every signed row once, sorts by number,
gives each the time by which it must have been written (a time still to come counts for nothing),
and then lets the chain correct that: a row comes after the one whose hash it holds, however the
clocks were. A row that tells of one that was gone has two rows before it: the one it stands for,
and the one it follows itself.

What the tests found. The first cleaner for texts passed its own test. A real browser then made
links out of 55 written-out cases: a backslash inside the address, `&#58;` for a colon, a
full-width dot. It is none of 71 now, and none in 1,000 random mixtures. For the registry, a model
of what may come out at most stands in `test_v61_worlds.py`, and random "worlds" run against it:
several computers, clocks days apart, people who work, and somebody who edits, copies, moves and
deletes rows or puts old files back. It found, among others:

- one genuine old row, copied to the end of the log, brought a deactivated account, a higher role or
  a removed member back (all versions up to V6.0);
- after somebody had deleted the table of members, the program carried everybody over again and
  signed it (V5.7 to V6.0);
- a reviewer who had written themself into that table could let an accomplice in, who was then a
  member with a valid signature (V5.7 to V6.0);
- the first version of the repair shut out honest workspaces that an older version had made. The
  signed time of the rows now shows which ones those are.

259 faults were put into the code one at a time; the tests had not noticed 49 of them, and there are
tests for those now. A run without any fault showed something else: 19 tests of the pages failed all by
themselves. They set their trap by changing rows of the log, and since then such a row lets nobody
sign in. Without that run they would have counted as 19 tests that notice everything.

Limits: the password is the only factor, and there is no list of leaked ones. The cover hides a
page, but the browser's own tools can still find it; the lock of the computer is the better one.
Whoever has the workspace's key and can program can sign rows, and an older version still believes
the tables, so all computers need V6.1. A computer that opens a workspace for the first time cannot
know what was there before; without any copy, an account whose "deactivated" row was deleted is
back, shown as a gap until somebody confirms the accounts. Whoever uses a computer can change the
copy on it. After an old backup the only administrator gets in with the password of that day. Mail
addresses in a text stay links. A file at the limits keeps the program busy for half a minute, two
bank files made for it for about a minute. The controls beside GB/T 22239-2019 are a
self-assessment; the items were read in a published excerpt, not in the official text. And that no
known attack gets through does not prove that there is no other: nobody from outside has tried.

## 5t. Architecture (V6.2 - the rules on public data)

```
UI          pages_publicdata.py the figures, what was changed, what they do not say
            pages_security.py   an imported log is read once; what the file does not say is
                                asked: the order of day and month, unknown names of events
Service     publicdata.py       reads the data set, runs the rules and the model of V6.1 and
                                of V6.2 on each half, keeps counts (data/public_check.json)
            security.py         times in other forms, names of events; tells the rules what
                                has been confirmed as a problem
Engines     behaviour           habits (DS-02), exports by number (DS-03), first export (DS-10)
            user_days           how rare a day is for this person
            detection           the halves, the marking, intervals, the workload
```

Until now the rules had been tried on a log that I had written myself, together with the cases in
it. The question here was whether they find anything that somebody else has thought of, and what a
reviewer has to read for it.

| Choice | Reason |
|---|---|
| Data that others made, with their answers: the CERT insider threat data set, release 4.2 | whoever writes the rules cannot write the test as well. The ordinary days of my demo were built not to trip the rules |
| Two halves of the people, dealt out by a hash of the names, each of the three ways of doing harm by itself | nobody picks who is held back, and both halves have all three |
| What the records mean here, what counts as right, and the halves were fixed before the first run | each of them can be chosen so that the result looks better |
| The old rules measured first, and once more beside the new ones at the end | without a "before" the new figures say nothing |
| The closed half was opened once. Its misses are known now, and the rules stay as they are | a second look would make it part of the tuning |
| Right is a prompt that rests on at least one record in the answers. Another prompt about the same person is wrong, and counted apart if it comes near | a reviewer who is sent to the right person for ordinary work finds ordinary work. But the answers are narrow: they mark the taking away and not the nights before |
| Beside who is found: prompts a week for 1,000 people | rules that prompt everybody find everybody |
| An interval (Wilson) with each share | 30 of 35 is not 86%, it is 71 to 94% |
| For the model: who is found when a reviewer looks at the same number of days a week | two rankings have no other common measure |
| Night exports: silent only where the same kind of event came on five earlier nights within 60 days, and this night is no bigger | "often works at night" alone would also cover the night on which everything goes |
| What was confirmed as a problem is nobody's habit | else five nights of it would buy the sixth |
| Where rows are unknown, their number is not taken for 0: the exports are counted | "not judged" was honest, but blind to somebody who connects a drive 20 times instead of three |
| First export: once for a person at most, and only days since the log's first export count | a log that records exports from some day on would prompt everybody on that day |
| A parameter of 0 switches each change off | the comparison runs one and the same code, and whoever prefers the old behaviour can have it. With all three at 0 the prompts on 2,400 random logs were those of V6.1, apart from what was repaired: engagements restored from the archive, and "0 rows" where a log has none |
| The score of a day: for each count ln((n+1)/(k+1)), when k of the person's n earlier days had as much, plus the log of how far it is above the highest | it needs no training, no seed and no other people. What happens later does not change it, and the reasons shown are the score itself |
| The highest 3% of the days, and at most five of one week | 3% of the days of 1,000 people is more than anybody can look at |
| Counts in the repository, the data not | the download page says CC BY 4.0, an agreement inside the archive forbids passing the data on. The stricter one is followed |
| A mark of the rules' files is kept with the figures | after any change to them the page says that the figures are about the rules as they were |
| An unknown name of an event is asked for, not guessed | "Connect" is an export in a list of drives and a sign-in in a list of connections |
| No link to doi.org on the page, only the number | anybody can register a number that leads to a site of their own, so it cannot be on the list of sites that links may lead to (5s). A test noticed it |

What the first look showed. On the open half V6.1 found 13 of 35 people, all of the kind that takes
data away at night, with 1,221 prompts. Five of 500 people had 91% of them: they work at night. And
of the two other kinds nobody was found, for DS-03 needs row counts and the log has none. So there
were three things to do, and none was a threshold to turn: a habit for the nights, the number of
exports for the volume, and a rule for somebody who had never exported anything. After that 31 of 35
were found with 230 prompts. The closed half gave 30 with 249, so the changes did not only fit the
people I had looked at.

What the change costs. One person whom V6.1 had prompted is missed by V6.2: they had used drives on
more than a hundred nights before, and on the nights of the harm they did so more often than usual,
but less than three times as often. Three of the other four who were missed use a drive every day.

Limits: the data is simulated, too, and 7% of its people do harm. The share of right prompts depends
on that: with a tenth of them and all else the same it would be about 6% instead of 39%. The answers
mark only part of what was done. Only DS-02, DS-03, DS-10 and the model could be tested. A drive
that is connected stands for an export here, and what was copied is not known. Both halves come from
one data set, and nobody has tried the rules on a real company's log. A [review of 131
machine-learning studies](https://fvv.um.si/rV/arhiv/2026/2026-02-Jurisic-Tomicic-E.html) of these
data sets says that most use this same release, the less realistic one, and that their good results
do not carry over to real use. These figures have to be read the same way until the rules have been
tried elsewhere.

## 6. V1 MVP implementation boundary

**In:** Modules 1-7 + Module 9 lite dashboard; exact-match hash; SQLite
persistence; multi-page Streamlit; simulated data templates.
**Out (deferred to V2/V3):** Red-Flag engine (M8), fuzzy match, user login/RBAC,
AI audit memo, React/FastAPI, Docker deployment, ML anomaly detection.

Acceptance: upload 5 CSVs -> get scope decisions with reasons -> generate target +
NSS samples -> record a test -> when that transaction is selected under another
account, correctly show Reusable / Partial / Not.

## 7. Risks and boundaries

- **Data authenticity:** all data is simulated; thresholds are demonstration
  defaults and must be calibrated to firm policy.
- **Methodology compliance:** see README disclaimer - contains no proprietary firm
  methodology or client-confidential information.
- **Scalability:** V1 uses SQLite/Streamlit for fast validation; migrate to
  PostgreSQL/FastAPI per V3 once data volume or multi-user needs grow.
