# AuditScope - Resume Bullets & Interview Talking Points

## Resume entry

```
AuditScope - Group Audit Sampling, Evidence Reuse & Red-Flag Analytics System
Python · Pandas · scikit-learn · SQLite · Streamlit · pytest   github.com/ruitingwang0710-png/AuditScope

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
- Added a reviewer workflow (clear / escalate alerts with logged rationale),
  fuzzy matching of mis-keyed postings (edit distance + date/amount gates) that
  links records for evidence reuse, and a formatted Excel working-paper export
  with a sign-off cover.
- Added monetary unit sampling (sample size, systematic selection, UML vs TE
  evaluation), sampling-run history with run-to-run diffs, and automatic
  re-scoping when audit adjustments move the materiality benchmark.
- Made it multi-user and multi-engagement: salted PBKDF2 sign-in,
  Preparer / Reviewer / Admin roles, one isolated database per engagement.
- Added an explainable ML anomaly model (Isolation Forest) that ranks every
  transaction, states why each is unusual, and feeds the same review and
  target-sampling workflow as the rules - surfacing items no rule caught.
- Built an engagement dashboard that derives each workflow stage's status, a
  prioritised open-items list (e.g. samples drawn under a superseded
  materiality version, accumulated misstatements approaching PM) and a
  portfolio view across engagements from the audit trail itself.
- Built materiality version comparison: any two versions side by side, the PM
  change attributed exactly to its inputs (log-mean Divisia), and the effect of
  a revision on account scope and sample size previewed before it is saved.
- Let an engagement team share work through a OneDrive folder without a
  server: check-out locks, atomic save-back and hash-based conflict detection,
  so a sync client never overwrites or corrupts a teammate's work.
- Kept calculation engines as pure, configurable functions behind a service
  layer; 139 unit and end-to-end tests, reproducible seeded sampling, one-command
  demo build.
```

Shorter (2 lines) version:

```
- Built AuditScope, a Python/Streamlit audit analytics app covering materiality, scoping,
  target + NSS sampling, assertion-level evidence reuse, an 8-rule red-flag engine
  feeding sample selection, ML anomaly ranking, MUS, re-scoping, a status dashboard and
  Excel export and OneDrive team sharing (139 tests).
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

### 5. Review, fuzzy matching and export (V3)
- **Why alerts need a review state:** an alert is a question, not a finding.
  A reviewer clears it with a rationale (e.g. "two receipts on the bank
  statement") or escalates it; the decision is logged and keyed to a stable
  alert ID so it survives re-running detection. Cleared alerts stop forcing
  target picks - analytics shouldn't keep re-selecting explained items.
- **Fuzzy matching complements the hash:** the hash is deliberately exact;
  fuzzy matching handles messy keying (INV-1902 vs INV1902, a day apart). Hard
  gates (entity, counterparty, amount, date window) keep false positives down;
  edit distance on references ranks the rest. A human confirms - the system
  never merges records silently - and confirmed links let evidence reuse work
  across the two records.
- **Excel working paper:** auditors live in workbooks; the export turns the
  app's decisions into a reviewable file with WP references and sign-off.

### 6. Sampling history, re-scope and MUS (V3)
- **Sampling history:** a sample list changes whenever materiality, scope or
  red flags change. Each run is stored with who ran it and why, so a reviewer
  can see exactly which items came in or dropped out between runs.
- **Re-scope after adjustments:** a 1.6m impairment cuts PBT, which cuts PM
  from 195k to 135k; Support Co moves from analytical review to specific
  scope and Tax payable gains an NSS sample. The app does this as a new
  materiality version, and each adjustment line is applied once, so pressing
  the button twice never double-counts.
- **MUS vs NSS:** MUS gives a sample size and a statistical conclusion (upper
  misstatement limit vs TE); NSS stays for judgemental testing. Both share the
  same target-item logic, so red flags still force items in.

### 7. Users and engagements (V3)
- One database file per engagement keeps clients physically separate and
  makes archiving trivial. Passwords are salted PBKDF2 hashes with no default
  account. Roles mirror the audit team: a preparer can raise but not clear an
  alert; only a reviewer can sign it off.

### 8. ML anomaly detection (V3)
- **Why Isolation Forest:** there are no labels in audit data (nobody marks
  transactions "fraud"), so a supervised model is out. Isolation Forest is
  unsupervised, fast on small populations and needs no distance metric.
- **Explainability over accuracy:** eight features an auditor would recognise
  (multiple of the usual amount, days to year end, weekend, round amount,
  counterparty frequency, missing references), and each flag lists its top
  factors in words. A score without a reason would be useless in a file.
- **One-sided amounts:** an unusually small posting is rarely material, so
  only larger-than-usual amounts count - a design choice from audit risk,
  not from the algorithm.
- **Same workflow as the rules:** flags become ML_ANOMALY alerts with stable
  keys, so they are reviewed and cleared like any other alert and push items
  into the target sample. On the demo data the model's top 3 include one
  transaction no rule caught.
- **Reproducible:** seeded, and rows sorted by hash before fitting, so the same
  population always gets the same scores (tested by shuffling the input).

### 9. Engagement dashboard (V3)
- **Derived, not entered:** no one types a status. Each stage's status comes
  from the data the workflow already writes (scope decisions, alerts and
  their reviews, samples and evidence, MUS audited amounts), so the dashboard
  cannot drift from the file.
- **Stale samples are the useful catch:** sampling records the materiality
  version it used; if a re-scope activates a new version, red flags are re-run
  or scope decisions change afterwards, the sample no longer reflects the
  plan and the dashboard says so and points to page 4.
- **Misstatements vs materiality:** adjustments (net P&L effect) plus MUS
  projected misstatement are compared with TE and PM - above TE it suggests
  revisiting the audit plan (the ISA 450 question), above PM it is High.
- **Open items as actions:** every item names the page that resolves it, and
  the button goes there; the same list is the "Status" sheet in the working
  paper, so the open-items list travels with the file.
- **Pure engine:** the rules run on a plain facts dict, so they are unit-tested
  without a database; the service layer only gathers facts.

### 10. Materiality version comparison (V3)
- **A revision is a decision about the audit, not a number:** before saving,
  "Preview impact" shows what the new TE / SAD would do to account scope and
  to the sample (target and NSS / MUS items) on today's data - the same scoping
  and sampling engines, run in memory.
- **Same figures, different materiality:** both sides are measured on the
  same adjusted balances, population, red flags and evidence, so the
  difference is the materiality alone.
- **Exact attribution:** PM = benchmark x % x factor, so a log-mean Divisia
  split assigns the PM change to each input with no residual and no
  dependence on order (a sequential "change one at a time" split gives
  different answers depending on which input you change first).
- **Controlled switching:** going back to an earlier version is Reviewer-only,
  needs a reason and is logged; each scoping run stores the version it used,
  so the dashboard flags scope or samples that no longer match.

### 11. OneDrive team folder (V3)
- **Why not just put the database in OneDrive?** SQLite assumes one machine's
  file locks; a sync client can upload a file mid-write or keep both people's
  edits as conflict copies. So the app never edits the shared file in place.
- **Check-out / check-in** (the way desktop audit software handles working
  papers on a shared drive): a lock file says who is editing; they work on a
  local copy; Save replaces the team file in one step (temp file + rename);
  everyone else sees a read-only snapshot.
- **Conflicts are detected, not guessed:** the lock stores the hash of the
  file the user started from; if the team file no longer matches, the save is
  refused and the work kept as a named conflict copy for a reviewer.
- **Recovering:** a lock idle for 12 hours can be taken over; an Admin can
  release any lock, with the reason in the access log.

### 12. What I'd do next
FastAPI + PostgreSQL backend with SSO; an AI-drafted audit memo from the
logged decisions; a supervised model once reviewer decisions (cleared vs
escalated) give enough labels.

---

## Likely questions

| Question | Short answer |
|---|---|
| How is PM calculated? | Benchmark x % x adjustment factor; TE and SAD as % of PM; each revision stored as a version with one active, and any two can be compared for their effect on scope and samples |
| Why NSS and MUS? | NSS for judgemental transaction testing; MUS when a statistical conclusion is needed - UML compared with TE |
| How do you avoid false-positive duplicates? | Compare distinct transaction hashes only; same-counterparty duplicates score higher than different-counterparty ones |
| What if thresholds don't suit a client? | All rule thresholds and the red-flag cut-off are configurable in the UI |
| Is any of this real client data? | No - simulated data and general audit concepts only (see disclaimer) |
| How did you test it? | 139 pytest tests: engine units, DB migrations, review / link workflows, workbook contents, team-folder check-out / conflict cases, and end-to-end pipeline runs on the sample data |
| Can two people edit the same engagement? | Not at once: the first checks it out, others get a read-only copy; a save that would overwrite someone's work is refused and kept as a conflict copy |
| Isn't ML a black box for audit? | Each flag lists its top factors in plain words, features are ones an auditor already uses, the model is seeded and reproducible, and a human clears or escalates every flag |
| How do you stop fuzzy matching merging the wrong things? | Hard gates first, a minimum score, and a human confirm / reject step that is logged |
