# AuditScope

**Group Audit Sampling, Evidence Reuse & Red-Flag Analytics System**

`Python` · `Pandas` · `SQLite` · `Streamlit` · `Altair` · `openpyxl` · `pytest`

AuditScope turns the planning-to-testing part of a group audit into a traceable,
explainable workflow. Upload a group's components, trial balances and
transaction detail, and it:

1. computes **materiality** (PM / TE / SAD, with versioned revisions),
2. decides **which components and accounts need testing**, and why,
3. gives every transaction a **unique ID (hash)** so the same economic
   transaction is recognised across ledgers and accounts,
4. runs **red-flag analytics** over audit-trail references and transaction patterns,
5. generates **target + non-statistical (NSS) samples**, pulling high-risk
   red-flag items into the target sample,
6. tracks **evidence reuse at assertion level**: when a transaction already
   tested under Revenue is selected again under AR, it says exactly which
   assertions can be reused and which still need testing,
7. lets reviewers **clear or escalate** each red flag with a written rationale
   (logged), **fuzzy-matches** mis-keyed postings of the same transaction, and
   **exports an Excel working paper** with a sign-off cover.

> The core idea: **not just finding anomalous transactions, but systematising the
> audit workflow** - every scope, sample, reuse and alert decision carries a reason.

![Demo walkthrough](docs/screenshots/demo.gif)

---

## Quick start

```bash
git clone https://github.com/ruitingwang0710-png/AuditScope.git
cd AuditScope
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

On page 1 click **"Build the full demo in one click"**, then browse pages 2-8.
Or build the demo database from the command line:

```bash
python pipeline.py
```

Export the Excel working paper from the command line:

```bash
python pipeline.py --export auditscope_wp.xlsx
```

Open any page directly with `?page=N`, e.g. `http://localhost:8501/?page=6`.

Run the tests (69):

```bash
python -m pytest -q
```

---

## What each page does

| Page | What you see |
|---|---|
| **1 - Upload Data** | Upload 6 CSVs (or use the sample group "ABC Holdings FY2026") into a local SQLite database |
| **2 - Materiality** | PM = benchmark x % x adjustment; TE and SAD as % of PM; every revision kept as a version, one active |
| **3 - Scoping** | Component scope (Full / Specific / Analytical review) from contribution and risk; account scope (Target + NSS / Target / NSS / Specific / None) from TE, SAD, risk and account type |
| **4 - Sampling** | Target items (>= TE, round amounts, period-end postings, **red-flag score >= threshold**) + seeded NSS from the remainder |
| **5 - Evidence Reuse** | Reusable / Partially reusable / Not reusable per sample, the assertions still to perform, a test-recording form, editable assertion requirements, and estimated time saved |
| **6 - Red-Flag Alerts** | 8 rules with score, severity, description and recommended action; configurable thresholds; **review workflow** (Open / Under review / Cleared / Escalated, rationale required, logged); red flag -> target sample linkage |
| **7 - Fuzzy Matching** | Candidate pairs of differently-keyed postings that are probably the same transaction, with score and reasons; confirm or reject; confirmed links feed evidence reuse |
| **8 - Summary & Export** | Engagement dashboard and the **Excel working paper** download |

### Screenshots

| Scoping | Sampling |
|---|---|
| ![Scoping](docs/screenshots/3-scoping.png) | ![Sampling](docs/screenshots/4-sampling.png) |
| **Evidence reuse** | **Red-flag alerts** |
| ![Evidence reuse](docs/screenshots/5-evidence-reuse.png) | ![Red-flag alerts](docs/screenshots/6-red-flags.png) |
| **Alert review** | **Fuzzy matching** |
| ![Alert review](docs/screenshots/6-red-flags-review.png) | ![Fuzzy matching](docs/screenshots/7-fuzzy-matching.png) |

---

## How the key decisions work

### Unique transaction ID
`TXN-` + the first 16 hex characters of SHA-256 over entity, invoice, contract,
bank reference, counterparty, date, amount and currency (normalised). The
account code is deliberately **excluded**, so a sale posted to both Revenue and
AR collapses to one ID. This is what makes de-duplication and evidence reuse
possible.

### Evidence reuse (assertion coverage)
Each test is recorded per transaction x account x assertion. When a sampled
transaction already has evidence under **another** account:

```
assertions already tested (Pass only)  ∩  assertions this account requires
  all covered   -> Reusable
  some covered  -> Partially reusable   (lists the assertions still to perform)
  none covered  -> Not reusable
```

```
Revenue already tested:  Occurrence, Accuracy, Cutoff
AR requires:             Existence, Valuation, Accuracy, Rights
Result:                  Partially reusable -> perform only Existence, Valuation, Rights
```

A test that ended in an **Exception** is never reused and is called out.
Time saved = fully reusable samples x minutes per test + the covered share of
partially reusable ones.

### Red-flag rules

| Rule | Flags | Base score |
|---|---|---|
| Duplicate bank reference | One bank receipt used by two transactions | 85 |
| Duplicate invoice | Same invoice number on different transactions (+10 if same counterparty) | 80 |
| Missing bank receipt | Revenue with no bank reference | 75 |
| Missing contract | Amount >= 50,000 with no contract number | 70 |
| Same-amount frequency | Same counterparty + same amount, >= 3 times | 65 |
| Year-end concentration | >= 30% of an entity's revenue in the last 7 days of the year | 60+ |
| Duplicate contract | Same contract number on different transactions | 55 |
| Counterparty concentration | One customer / supplier >= 40% of an entity's revenue / expense | 50+ |

Severity: High >= 70, Medium >= 40. A transaction's red-flag score is its
highest alert + 5 per extra alert (max 100); at or above the threshold
(default 70) it is forced into the target sample. The same economic
transaction in two accounts is never reported as a duplicate. All thresholds
are adjustable on page 6.

### Alert review (V3)
Each alert has a stable key (rule + transaction, or rule + entity for
aggregate rules), so a review decision survives re-running detection.
Open -> Under review -> **Cleared** (explained) or **Escalated** (needs
follow-up); clearing or escalating requires a rationale and a reviewer, and
every change is appended to a review log. Cleared alerts stop forcing items
into the target sample; escalated ones keep doing so.

### Fuzzy transaction matching (V3)
Exact hashes miss a posting keyed slightly differently. Candidate pairs must
share entity and counterparty, have amounts within tolerance (1.00 or 0.5%)
and dates within 3 days; they are scored
`50 + 30 x reference similarity + 20 x date closeness`, where reference
similarity is edit distance on invoice / contract / bank references after
removing punctuation and case. A cross-account pair is labelled *same
transaction, different accounts*; a same-account pair *possible duplicate
posting*. Once an auditor confirms a link, evidence on either record counts
for both.

```
DOC-0017  REV4000  INV-1902  2026-12-31  CUST-04  68,000
DOC-0061  AR1200   INV1902   2026-12-30  CUST-04  68,000   -> score 95, confirmed
AR sample for DOC-0061: Partially reusable -> perform only Existence, Valuation, Rights
```

### Excel working paper (V3)
Cover (engagement, active materiality, key figures, prepared / reviewed
sign-off), then Materiality, Component scope, Account scope, Samples (WP
references and source documents), Evidence, Red flags (with review status),
Transaction links and Review log, all with frozen headers and filters.

---

## Architecture

```
Streamlit UI (app.py)          8 pages, deep-linkable with ?page=N
        |
Service layer (pipeline.py)    import -> scoping -> red flags -> sampling -> reuse
        |
Engines (engines/)             pure functions, no UI/DB, unit-tested
  materiality . component_scoping . account_scoping . hashing
  sampling . evidence_reuse . red_flags . alert_review . fuzzy_match
Export (workpaper.py)          Excel working paper (openpyxl)
        |
Data layer (db.py)             sqlite3 + pandas; schema, imports, migrations
        |
SQLite (auditscope.db)         see docs/DATA_MODEL.md
```

Design principles: engines separated from UI; thresholds centralised and
configurable; every decision produces a reason field; sampling is seeded and
reproducible.

## Project structure

```
AuditScope/
├── app.py                    # Streamlit front end (8 pages)
├── pipeline.py               # workflow steps + one-command demo / export
├── workpaper.py              # Excel working-paper export
├── db.py                     # SQLite schema, imports, read/write, migrations
├── engines/
│   ├── materiality.py        #   PM / TE / SAD
│   ├── component_scoping.py  #   component scope
│   ├── account_scoping.py    #   account scope
│   ├── hashing.py            #   unique transaction ID
│   ├── sampling.py           #   Target + NSS sampling (+ red-flag linkage)
│   ├── evidence_reuse.py     #   assertion-coverage evidence reuse
│   ├── red_flags.py          #   red-flag rules + risk scores
│   ├── alert_review.py       #   review / clearance workflow
│   └── fuzzy_match.py        #   fuzzy transaction matching
├── tests/                    # 69 unit + end-to-end tests
├── data/templates/           # 6 sample CSVs (simulated group, planted anomalies)
├── docs/
│   ├── DESIGN_DOC.md         # problem, 9 modules, formulas
│   ├── DATA_MODEL.md         # ERD + table definitions
│   ├── FEATURE_LIST.md       # V1 / V2 / V3 tiers
│   ├── TIMELINE.md           # 6-week delivery plan
│   ├── INTERVIEW_NOTES.md    # resume bullets + talking points
│   └── screenshots/
└── .streamlit/config.toml    # theme
```

## Input files

| File | Required | Key columns |
|---|---|---|
| `engagements.csv` | yes | engagement_id, group_name, financial_year, currency |
| `components.csv` | yes | entity_id, revenue, pbt, assets, risk_rating |
| `accounts.csv` | yes | entity_id, account_code, account_type, balance, movement, risk_rating |
| `materiality_inputs.csv` | no | benchmark_type, benchmark_amount, percentage, te_percentage, sad_percentage |
| `transactions.csv` | for sampling | entity_id, account_code, date, invoice / contract / bank reference, counterparty, amount |
| `evidence_tests.csv` | no | transaction_id or transaction_hash, tested_account, assertion, test_result |

The sample data contains deliberately planted cases (a sale posted to both
Revenue and AR, the same sale mis-keyed in AR, duplicate invoices and bank
references, repeated same-amount payments, missing contracts, year-end
revenue) so every feature has something to show.

## Roadmap

V1 (MVP), V2 (red-flag analytics) and the first V3 features (alert review,
working-paper export, fuzzy matching) are delivered. Next V3 ideas:
multi-engagement and user login, sampling history, auto re-scope after audit
adjustments, statistical (MUS) sampling, ML anomaly detection, FastAPI +
PostgreSQL.
See [`docs/FEATURE_LIST.md`](docs/FEATURE_LIST.md) and
[`docs/TIMELINE.md`](docs/TIMELINE.md).

---

## Disclaimer

> This project is a personal educational prototype based on general audit concepts
> and simulated data. It does not use confidential client data or proprietary firm
> methodology. All thresholds, rules and examples are for technical demonstration
> only and do not constitute an audit opinion or methodology guidance.
