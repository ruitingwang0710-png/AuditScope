# AuditScope

**Group Audit Sampling, Evidence Reuse & Red-Flag Analytics System**

`Python` · `Pandas` · `scikit-learn` · `SQLite` · `Streamlit` · `Altair` · `openpyxl` · `pytest`

AuditScope turns the planning-to-testing part of a group audit into a traceable,
explainable workflow. Upload a group's components, trial balances and
transaction detail, and it:

1. computes **materiality** (PM / TE / SAD) as versioned revisions: compare any
   two versions, see what a revision does to **scope and sample size** before
   saving it, and switch the active version (reason required, logged),
2. decides **which components and accounts need testing**, and why,
3. gives every transaction a **unique ID (hash)** so the same economic
   transaction is recognised across ledgers and accounts,
4. runs **red-flag analytics** over audit-trail references and transaction patterns,
   plus an **ML anomaly model** (Isolation Forest) that ranks how unusual each
   transaction is and explains why,
5. generates **target + non-statistical (NSS) samples**, pulling high-risk
   red-flag items into the target sample,
6. tracks **evidence reuse at assertion level**: when a transaction already
   tested under Revenue is selected again under AR, it says exactly which
   assertions can be reused and which still need testing,
7. lets reviewers **clear or escalate** each red flag with a written rationale
   (logged), **fuzzy-matches** mis-keyed postings of the same transaction, and
   **exports an Excel working paper** with a sign-off cover,
8. keeps a **sampling history** you can diff run against run, **re-scopes
   automatically after audit adjustments**, offers **statistical sampling
   (MUS)** with an upper-misstatement-limit evaluation, and runs as a
   **multi-user, multi-engagement** app with sign-in and roles; an engagement
   team can keep its engagements in a **shared OneDrive folder**, with
   check-out / check-in so no one's work is overwritten,
9. opens on an **engagement dashboard**: where every workflow stage stands,
   a prioritised **open-items list** that links to the page that resolves each
   item, coverage and review charts, **misstatements against materiality**,
   and a portfolio view across all engagements.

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

On first run the app asks where to keep the data - **this computer** or a
**OneDrive team folder** - and to create an administrator account (there is
no default password). Then, on page 1, click **"Build the full demo in one
click"**, go back to **0 - Dashboard** and follow the open items, or browse
pages 2-9. Users, roles and engagements live in
`auditscope_registry.db`; each engagement has its own database under
`engagements/`. The choice is remembered in `~/.auditscope/config.json`
(change it with "Change workspace" on the sign-in page); `AUDITSCOPE_HOME`
overrides it. A database from an earlier version (`auditscope.db`) is
picked up automatically as your first engagement.
Or build the demo database from the command line:

```bash
python pipeline.py
```

Export the Excel working paper from the command line:

```bash
python pipeline.py --export auditscope_wp.xlsx
```

The app opens on the dashboard; open any page directly with `?page=N`
(0-9), e.g. `http://localhost:8501/?page=6`.

Run the tests (139):

```bash
python -m pytest -q
```

---

## What each page does

| Page | What you see |
|---|---|
| **0 - Dashboard** | Overall progress; each workflow stage as Done / In progress / Not started / Needs attention; **open items** ranked High / Medium / Low with a button to the page that resolves each; scope and testing coverage, red-flag review by type and misstatements vs SAD / TE / PM; recent activity; **all engagements** at a glance |
| **1 - Upload Data** | Upload 6 CSVs (or use the sample group "ABC Holdings FY2026") into a local SQLite database |
| **2 - Materiality** | PM = benchmark x % x adjustment; TE and SAD as % of PM; every revision kept as a version, one active; **preview a revision's impact** before saving; **compare any two versions** (inputs, PM drivers, account scope and samples); version history chart; switch the active version (Reviewer, reason logged) |
| **3 - Scoping** | Component scope (Full / Specific / Analytical review) from contribution and risk; account scope (Target + NSS / Target / NSS / Specific / None) from TE, SAD, risk and account type; **audit adjustments and re-scope**; scoping-run history with the materiality version each run used |
| **4 - Sampling** | Target items (>= TE, round amounts, period-end postings, **red-flag score >= threshold**) + seeded NSS **or MUS** from the remainder; MUS evaluation (UML vs TE); **sampling history** with run-to-run comparison |
| **5 - Evidence Reuse** | Reusable / Partially reusable / Not reusable per sample, the assertions still to perform, a test-recording form, editable assertion requirements, and estimated time saved |
| **6 - Red-Flag Alerts** | 8 rules with score, severity, description and recommended action; configurable thresholds; **ML anomaly ranking** with reasons and a rules-vs-model comparison; **review workflow** (Open / Under review / Cleared / Escalated, rationale required, logged); red flag -> target sample linkage |
| **7 - Fuzzy Matching** | Candidate pairs of differently-keyed postings that are probably the same transaction, with score and reasons; confirm or reject; confirmed links feed evidence reuse |
| **8 - Summary & Export** | Key figures and the **Excel working paper** download |
| **9 - Engagements & Users** | Create, rename and archive engagements; add users, set roles, deactivate, reset passwords; access log |

### Screenshots

| Dashboard | Dashboard charts |
|---|---|
| ![Dashboard](docs/screenshots/0-dashboard.png) | ![Dashboard charts](docs/screenshots/0-dashboard-charts.png) |
| **Materiality versions** | **Version comparison: scope and samples** |
| ![Materiality versions](docs/screenshots/2-materiality-history.png) | ![Version comparison](docs/screenshots/2-materiality-compare.png) |
| **Scoping** | **Sampling** |
| ![Scoping](docs/screenshots/3-scoping.png) | ![Sampling](docs/screenshots/4-sampling.png) |
| **Evidence reuse** | **Red-flag alerts** |
| ![Evidence reuse](docs/screenshots/5-evidence-reuse.png) | ![Red-flag alerts](docs/screenshots/6-red-flags.png) |
| **Alert review** | **Fuzzy matching** |
| ![Alert review](docs/screenshots/6-red-flags-review.png) | ![Fuzzy matching](docs/screenshots/7-fuzzy-matching.png) |
| **ML anomaly ranking** | **Summary & export** |
| ![ML anomalies](docs/screenshots/6-ml-anomalies.png) | ![Summary](docs/screenshots/8-summary-export.png) |
| **Re-scope after adjustments** | **Sampling history (NSS -> MUS)** |
| ![Re-scope](docs/screenshots/3-rescope.png) | ![Sampling history](docs/screenshots/4-sampling-history.png) |
| **Sign-in** | **First-time setup (OneDrive team folder)** |
| ![Sign-in](docs/screenshots/0-sign-in.png) | ![First-time setup](docs/screenshots/0-setup.png) |
| **Team folder: a teammate's read-only copy** | **Engagements & users** |
| ![Team folder](docs/screenshots/9-team-folder.png) | ![Engagements and users](docs/screenshots/9-engagements-users.png) |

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

### ML anomaly detection (V3)
Rules catch patterns someone thought of in advance; the model asks which
transactions look unlike the rest. An Isolation Forest (scikit-learn, seeded,
300 trees) scores every unique transaction on eight explainable features:
size, multiple of the account's and the counterparty's usual amount, days to
year end, weekend posting, round amount, counterparty frequency and missing
references. Amount features are one-sided - only larger than usual counts.

- Score 0-100 (100 = most unusual in this population) and a rank for every
  transaction, with the top contributing factors in plain words.
- The top 5% (adjustable) become **ML_ANOMALY** alerts with stable keys, so
  they are reviewed, cleared or escalated like rule alerts and feed the
  target sample the same way; a transaction flagged by both rules and the
  model gets the stacking bonus.
- The page shows which model picks the rules also caught and which they
  missed.

```
#1 DOC-0038 800,000 EXP  score 100  41.9x the median on EXP6000; missing contract number
#2 DOC-0058  64,350 REV  score  79  missing bank reference; 3.9x CUST-06's usual; Saturday
#3 DOC-0016 320,180 REV  score  76  4.2x CUST-03's usual; 5.0x the REV4000 median  <- no rule fired
```

The model ranks, it does not judge: an anomaly is a question for the
reviewer, not a finding.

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
Cover (engagement, active materiality, key figures, overall progress,
prepared / reviewed sign-off), Status (workflow stages and the open-items
list, as on the dashboard), then Materiality (every version, who created it), Component scope, Account
scope, Scoping runs (the materiality version each run used), Samples (WP
references and source documents), Evidence, Red flags (with review status),
ML anomalies, Transaction links, MUS evaluation, Audit adjustments, Sampling runs and
Review log, all with frozen headers and filters. The cover records who
generated it.

### Sampling history (V3)
Every sampling run is saved with who ran it, the method, TE, parameters and
an optional note, together with a copy of its samples. Two runs are compared
on (entity, account, transaction hash): items **added**, **removed**,
**re-classified** (e.g. NSS -> Target after a red flag) and unchanged.

### Re-scope after audit adjustments (V3)
Adjustment lines (both sides of a journal) move the planning figures:
Revenue lines change revenue and PBT, Expense lines change PBT, and every
line changes its account balance. Re-scoping moves the materiality benchmark
by the adjustment effect, saves a new active materiality version, re-runs
scoping on the adjusted figures and lists every decision that changed. Each
line is applied once, so re-scoping twice never double-counts.

```
AJE-01 impairment 1.6m (expense), AJE-02 unrecorded revenue 0.4m
PBT benchmark -1.2m -> PM 195,000 -> 135,000, TE 126,750 -> 87,750
Support Co: Analytical review -> Specific scope; TAX2300: Specific -> Target + NSS
```

### Statistical sampling - MUS (V3)
`n = BV x RF / (TE - EM x EF)`, interval `J = BV / n`; a seeded random start
and systematic selection every `J` currency units, so items >= J are always
picked (top stratum). After testing, enter audited amounts: taintings are
projected over the interval and the upper misstatement limit
`basic precision + incremental allowance + top-stratum errors` is compared
with TE. The reliability factors are textbook Poisson factors for
demonstration only.

### Engagement dashboard (V3)
The dashboard reads the engagement's existing tables; it stores nothing of
its own. Each stage gets a status, a one-line detail and a progress share, and
overall progress is their average:

| Stage | Done when | Needs attention when |
|---|---|---|
| Scoping | scoping has run | adjustment lines are not yet re-scoped, or scope ran under a materiality version that is no longer active |
| Alert review | every alert is cleared or escalated | - |
| Sampling | samples exist | the last run used an older materiality version, red flags were re-run afterwards, or a re-scope changed decisions afterwards |
| Testing | every sample is tested or fully covered by reusable evidence | - |
| MUS evaluation | every MUS account has audited amounts and UML <= TE | an account's UML exceeds TE |

Open items are derived the same way, each with the page that resolves it:
the next setup step while one is missing (High), high-severity alerts still
open (High), MUS accounts not accepted (High),
**accumulated misstatements** - the net P&L effect of audit adjustments plus
MUS projected misstatement - above TE (Medium; "consider revising the audit
plan", ISA 450) or above PM (High), adjustments not yet re-scoped, stale
samples, escalated alerts, MUS
accounts awaiting audited amounts, undecided fuzzy matches and untested
samples (Medium), partly tested samples and open lower-severity alerts (Low).
The **All engagements** tab gives the same snapshot for every engagement:
progress, current stage, open and high items, testing coverage, open alerts
and last activity.

### Materiality versions (V3)
Materiality is never edited in place: every revision is a new version, with
who created it and why, and exactly one is active. For any two versions, or
the active version and an unsaved proposal, page 2 shows:

- **inputs and outputs side by side** with the change in amount and %;
- **what drove the PM change** - PM = benchmark x % x adjustment, so the change
  is split over the three inputs with a log-mean Divisia split, whose effects
  always add up to the PM change exactly, whatever order the inputs moved in;
- **the impact on the audit** - account scope under each version, and the
  samples each would draw on today's population, red flags and evidence with
  the last sampling run's settings (nothing is saved).

```
v2 -> v3 (after AJE-01/02): PM 195,000 -> 135,000 (-30.8%), all from the benchmark amount
Accounts to test 13 -> 13, target items 21 -> 23, total samples 49 -> 51
TAX2300 Income Tax Payable: Specific -> Target + NSS (high risk and exceeds TE 87,750)
```
Both sides are measured on the same (adjusted) figures, so the difference is
the materiality alone.

A Reviewer can make an earlier version active again; the switch needs a
reason, is written to the review log, and re-runs scoping (every changed
decision logged). Each scoping run records the materiality version it used,
so the dashboard flags scope or samples that no longer match the active
version.

### Sign-in, roles and engagements (V3)
Passwords are stored as salted PBKDF2-SHA256 hashes; the first run creates an
administrator. Roles are cumulative:

| Role | Can |
|---|---|
| Preparer | import, run materiality / scoping / red flags / sampling, record tests and adjustments, move alerts to Under review |
| Reviewer | + clear or escalate alerts, confirm or reject fuzzy matches, re-scope, change the active materiality version, edit assertion requirements |
| Admin | + manage users and archive engagements, release a check-out, move the workspace to OneDrive |

The signed-in user fills every *run by / posted by / reviewer / prepared by*
field. Each engagement is a separate SQLite file, so clients never mix.
This is a local prototype's sign-in, not production authentication.

### OneDrive team folder (V3)
An engagement team shares one OneDrive folder holding the registry and the
engagement databases. A synced folder is not a database server - if two
people open the same SQLite file through OneDrive, one person's work is
overwritten or OneDrive keeps both as conflict copies, and a sync that
catches a database mid-write can damage it. So engagements are **checked
out**, as working papers are in desktop audit software:

| Step | What happens |
|---|---|
| Open | if nobody holds it, a lock file (`locks/eng_0001.json`: who, which computer, when, and the hash of the file they started from) goes into the team folder and the engagement is copied to a local cache; teammates get a **read-only copy** with a banner naming who is editing |
| Save | the local copy goes back in one step (temp file + atomic rename), so OneDrive never syncs a half-written database |
| Check in | save, then release the lock - automatic when you switch engagement or sign out |
| Conflict | if the team file changed since check-out, or the lock is no longer yours, nothing is overwritten: your copy is kept as `eng_0001 (conflict ...).db` and listed on page 9 |

A check-out idle for 12 hours can be taken over; an administrator can
release one (reason logged). The registry is shared too: every change to it
is written to a copy that replaces the file in one step under a short lock.
An existing local workspace moves to OneDrive with **Publish to OneDrive**
on page 9; teammates then pick the shared folder under **Change workspace**
on the sign-in page.

---

## Architecture

```
Streamlit UI (app.py)          sign-in + dashboard + 9 pages, deep-linkable (?page=N)
        |
Registry (registry.py)         users, roles, engagements, access log
Workspace (workspace.py,       this computer or a OneDrive team folder;
  teamfolder.py)               check-out / check-in, atomic saves, conflicts
        |
Service layer (pipeline.py)    import -> scoping -> red flags -> sampling -> reuse
        |
Engines (engines/)             pure functions, no UI/DB, unit-tested
  materiality . component_scoping . account_scoping . hashing
  sampling . evidence_reuse . red_flags . alert_review . fuzzy_match
  sampling_history . rescope . mus . anomaly (scikit-learn) . dashboard
  materiality_compare
Export (workpaper.py)          Excel working paper (openpyxl)
        |
Data layer (db.py)             sqlite3 + pandas; schema, imports, migrations
        |
SQLite                         auditscope_registry.db + one DB per engagement
                               (engagements/eng_NNNN.db), see docs/DATA_MODEL.md
```

Design principles: engines separated from UI; thresholds centralised and
configurable; every decision produces a reason field; sampling is seeded and
reproducible.

## Project structure

```
AuditScope/
├── app.py                    # Streamlit front end (sign-in + dashboard + 9 pages)
├── registry.py               # users, roles, engagements, access log
├── workspace.py              # where the data lives; OneDrive detection, publish
├── teamfolder.py             # check-out / check-in for a shared OneDrive folder
├── pipeline.py               # workflow steps + one-command demo / export
├── workpaper.py              # Excel working-paper export
├── db.py                     # SQLite schema, imports, read/write, migrations
├── engines/
│   ├── materiality.py        #   PM / TE / SAD
│   ├── materiality_compare.py #  version comparison, PM drivers, impact
│   ├── component_scoping.py  #   component scope
│   ├── account_scoping.py    #   account scope
│   ├── hashing.py            #   unique transaction ID
│   ├── sampling.py           #   Target + NSS sampling (+ red-flag linkage)
│   ├── evidence_reuse.py     #   assertion-coverage evidence reuse
│   ├── red_flags.py          #   red-flag rules + risk scores
│   ├── alert_review.py       #   review / clearance workflow
│   ├── fuzzy_match.py        #   fuzzy transaction matching
│   ├── sampling_history.py   #   run-to-run comparison
│   ├── rescope.py            #   audit adjustments -> materiality and scope
│   ├── mus.py                #   monetary unit sampling: plan, select, evaluate
│   ├── anomaly.py            #   ML anomaly detection (Isolation Forest)
│   └── dashboard.py          #   stage status, open items, coverage, activity
├── tests/                    # 139 unit + end-to-end tests
├── data/templates/           # 7 sample CSVs (simulated group, planted anomalies)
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
| `audit_adjustments.csv` | no (loaded on page 3) | entity_id, account_code, account_type, amount, description |

The sample data contains deliberately planted cases (a sale posted to both
Revenue and AR, the same sale mis-keyed in AR, duplicate invoices and bank
references, repeated same-amount payments, missing contracts, year-end
revenue) so every feature has something to show.

## Roadmap

V1 (MVP), V2 (red-flag analytics) and V3.1-V3.11 (alert review, working-paper
export, fuzzy matching, sampling history, re-scope after adjustments, MUS,
sign-in and multi-engagement, ML anomaly detection, engagement dashboard,
materiality version comparison, redesigned sign-in and OneDrive team folders)
are delivered. Next ideas: AI-drafted audit memo, FastAPI + PostgreSQL, SSO.
See [`docs/FEATURE_LIST.md`](docs/FEATURE_LIST.md) and
[`docs/TIMELINE.md`](docs/TIMELINE.md).

---

## Disclaimer

> This project is a personal educational prototype based on general audit concepts
> and simulated data. It does not use confidential client data or proprietary firm
> methodology. All thresholds, rules and examples are for technical demonstration
> only and do not constitute an audit opinion or methodology guidance.
