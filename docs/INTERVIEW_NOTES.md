# AuditScope - Resume Bullets & Interview Talking Points

## Resume entry

```
AuditScope - Group Audit Sampling, Evidence Reuse & Red-Flag Analytics System
Python · Pandas · SQLite · Streamlit · pytest            github.com/ruitingwang0710-png/AuditScope

- Built an audit analytics app that computes group materiality (PM/TE/SAD with
  versioned revisions), scopes components and accounts against materiality and
  risk, and generates explainable target and non-statistical samples.
- Designed a deterministic transaction ID (SHA-256 over key reference fields) and
  an assertion-level evidence reuse engine that classifies re-selected items as
  reusable / partially reusable / not reusable and lists the assertions still to
  test, with an estimated-hours-saved metric.
- Implemented an 8-rule red-flag engine (duplicate invoice / contract / bank
  reference, same-amount frequency, missing contract or bank receipt, year-end
  and counterparty concentration) whose risk scores feed directly into target
  sample selection.
- Kept calculation engines as pure, configurable functions behind a service
  layer; 52 unit and end-to-end tests, reproducible seeded sampling, one-command
  demo build.
```

Shorter (2 lines) version:

```
- Built AuditScope, a Python/Streamlit audit analytics app covering materiality, scoping,
  target + NSS sampling, assertion-level evidence reuse and an 8-rule red-flag engine
  whose risk scores feed sample selection (52 tests, simulated group data).
```

---

## 60-second pitch

> In a group audit the same transaction often gets vouched more than once - a
> sale is tested under Revenue, then picked again under Receivables, and nobody
> connects the two. AuditScope gives every transaction a stable ID built from its
> references, so it is recognised wherever it appears. When it is selected again,
> the system doesn't just say "already tested" - it compares the assertions
> already covered with the ones the new account needs, and tells the auditor
> exactly what is left, for example "Accuracy is covered, perform only Existence,
> Valuation and Rights". On top of that, a red-flag engine scans reference fields
> and patterns - a bank receipt used twice, the same supplier paid the same amount
> three times, a large payment with no contract - and anything scoring high is
> forced into the target sample. Every decision in the system carries a written
> reason, so it can be reviewed.

---

## Talking points by topic

### 1. Why the account code is excluded from the hash
The hash identifies the **economic transaction**, not the posting. A credit sale
appears in Revenue and AR; including the account code would give two IDs and
the link would be lost. That single design choice is what makes cross-account
reuse and correct duplicate detection possible (the duplicate rules compare
distinct hashes, so a Revenue/AR pair is never flagged as a duplicate).
*Limitation I'd raise:* exact match only - a typo in an invoice number breaks the
link. V3 idea: fuzzy matching on counterparty + amount + date window.

### 2. Why reuse is assertion-based, not "tested = skip"
Evidence obtained for one account answers that account's assertions. Revenue
testing gives Occurrence/Accuracy/Cut-off; AR needs Existence/Valuation/Rights.
Skipping the AR test because "it was tested" would leave Existence and
Valuation unsupported. The engine intersects covered and required assertions,
only counts tests that passed, and calls out a prior exception rather than
reusing it. The requirement table is editable on page 5.

### 3. How red flags connect to sampling
Each rule produces a scored, explained alert. Transaction-level alerts are
combined into one score per transaction (highest alert + 5 per additional alert,
capped at 100). Sampling treats score >= threshold as a target criterion, next
to amount >= TE, round amounts and period-end postings, and records it in the
selection reason - so analytics changes *what gets tested*, not just what gets
reported. Aggregate alerts (concentration) describe a population, so they inform
the auditor rather than force individual items.

### 4. Engineering choices
- **Pure engines + service layer:** engines take lists of dicts and return
  results; `pipeline.py` wires them to SQLite; the UI only calls the pipeline.
  This is why the same code runs in the app, the CLI demo builder and the tests.
- **Explainability:** every scope, sample, reuse and alert row has a reason field.
- **Reproducibility:** NSS sampling is seeded; a test checks two demo builds
  produce identical samples.
- **Schema evolution:** new columns are added with a lightweight migration in
  `init_db`, so older databases keep working.
- **End-to-end runs found real bugs:** driving the app page by page caught a
  stale UI variable in the test form and a NaN-vs-None issue that made aggregate
  alerts look like a transaction.

### 5. What I'd do next (V3)
Alert review / clearance with reviewer sign-off; multi-engagement and users;
working-paper export; fuzzy transaction matching; statistical (MUS) sampling
alongside NSS; anomaly models once there is labelled data; FastAPI + PostgreSQL
backend.

---

## Likely questions

| Question | Short answer |
|---|---|
| How is PM calculated? | Benchmark x % x adjustment factor; TE and SAD as % of PM; each revision stored as a version with one active |
| Why NSS rather than statistical sampling? | V1 scope; NSS is common for transaction testing; MUS is a planned extension |
| How do you avoid false-positive duplicates? | Compare distinct transaction hashes only; same-counterparty duplicates score higher than different-counterparty ones |
| What if thresholds don't suit a client? | All rule thresholds and the red-flag cut-off are configurable in the UI |
| Is any of this real client data? | No - simulated data and general audit concepts only (see disclaimer) |
| How did you test it? | 52 pytest tests: engine units, DB migrations, and end-to-end pipeline runs on the sample data |
