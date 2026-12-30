# AuditScope - Resume Bullets & Interview Talking Points

## Resume entry

```
AuditScope - Group Audit Sampling, Evidence Reuse & Red-Flag Analytics System
Python · Pandas · scikit-learn · cryptography · SQLite · Streamlit · pytest   github.com/ruitingwang0710-png/AuditScope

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
- Limited each engagement to its members: least-privilege roles per engagement,
  access that expires, a periodic access review by somebody else, and
  time-limited, read-only emergency access for administrators instead of a super user.
- Encrypted each engagement file in the shared folder for its members only: a new
  AES-256-GCM key with every save, wrapped for each member's X25519 key, and signed
  (Ed25519) by whoever saves. Removed members cannot open later saves, administrators
  cannot let themselves in, and a recovery key in two parts covers forgotten passwords.
- Made every export traceable: purpose and entry before the file, a keyed mark in the font
  colour of each cell (no value changed), and keyed row fingerprints for copies without
  colours. Four or five cells of a leaked workbook name its export, with the chance of a
  wrong match below one in a million; a reported leak becomes a case for somebody else.
- Built the response to a leak: counts the people in a file, also those named only in ledger
  summaries (92% found, 99% right on unseen made-up ledgers), derives nine duties from six Chinese
  laws and regulations in the version of the day, with legal deadlines kept apart from internal
  targets, stops exports, drafts the notices, and takes two people to leave a duty out.
- Attacked the system itself with 39 scripted attacks (traps in client files, an edited database,
  password guessing, other web sites, misled agents): 23 got through the version before, now 36
  are blocked and 3 detected. Hardened it with a Content-Security-Policy, limits for files, growing
  sign-in waits, a screen lock, and a signed log that outranks the database tables.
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
- Extended it to PRC group audits: reads the client's own trial balances,
  journal, consolidation, e-invoices and bank statements, reconciles them to
  each other, and matches every revenue voucher to output invoices and every
  bank line to the journal, not a sample.
- Added data security controls across the data lifecycle: sensitive-data
  discovery and classification, tokenised account and ID numbers with an
  AES-256-GCM vault, reveal with a recorded reason, an HMAC-chained access
  log, masked and capped exports, and 10 behaviour rules (e.g. night exports,
  unusual volume, exports just under the limit) with independent review.
- Turned those alerts into a risk operation: cases with owner, deadline and
  verified remediation, false-alarm rates per rule, threshold back-testing that
  shows confirmed problems a change would miss, a model for user-days no rule
  catches, and a periodic report.
- Validated the behaviour rules on a public data set with known answers (CERT insider threat,
  1,000 users, 70 insiders), with half of the users held out until the rules were final: on
  that half detection rose from 15 to 30 of 35 insiders while alerts fell 82% (1,359 to 249) and
  precision rose from 3% to 39%. Published the misses and what the data cannot show beside it.
- Added a seven-agent team on a local LLM (coordinator, five audit specialists,
  reviewer) with read-only tools, a code check of every figure against its cited
  evidence, a signed step log and human approval of each finding; it found 30 of 35
  planted mistakes (86%) on a simulated group never used for tuning.
- Kept calculation engines as pure, configurable functions behind a service
  layer; 2,080 unit and end-to-end tests, reproducible seeded sampling, one-command
  demo build.
```

Shorter (2 lines) version:

```
- Built AuditScope, a Python/Streamlit audit analytics app covering materiality, scoping,
  target + NSS sampling, assertion-level evidence reuse, an 8-rule red-flag engine
  feeding sample selection, ML anomaly ranking, MUS, re-scoping, a status dashboard and
  Excel export and OneDrive team sharing (2,080 tests).
- Added data security controls: sensitive-data classification, tokenisation, engagement files
  encrypted for their members only, periodic access review, exports that can be traced after
  a leak, a leak response with the duties and deadlines of Chinese law, a tamper-evident access
  log, a self-test of 39 attacks on the system itself, and 10 rules for risky user behaviour that
  find 30 of 35 insiders on the held-out half of a public data set, with 7 alerts a week per 1,000 users.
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

### 45-second version for a data security or internal control role

> Audit files hold bank accounts, ID numbers and staff names, so I asked of my own
> system what I would ask of a client's. Know what is there: every column is scanned
> and graded. Protect it: account numbers become tokens on import, and seeing a full
> one takes a role and a written reason. Limit who gets in: an engagement opens for its
> members only, its file can be encrypted for them, and somebody else reviews each
> right. Watch how it is used: the log is signed and chained, and ten rules ask
> questions that the person concerned cannot clear themself. I tried those rules on a
> public data set with known answers: on the half I had not looked at, they went from
> 15 to 30 of 35 insiders, with a fifth of the alerts. Trace what leaves: a few cells
> of a leaked table still name the export, and the system lists who has to be told and
> by when. Then I attacked it myself. 23 of 39 attacks got through. Now 36 are blocked,
> and the three that nobody can prevent are detected.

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
reusing it. The requirement table is editable on module 11.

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
  plan and the dashboard says so and points to module 10.1.
- **Misstatements vs materiality:** adjustments (net P&L effect) plus MUS
  projected misstatement are compared with TE and PM - above TE it suggests
  revisiting the audit plan (the CSA 1251 / ISA 450 question), above PM it is High.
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

### 12. From the client's own files (V4.0-V4.4)
- **Start where the team starts:** trial balances as the finance system
  exported them (multi-row headers, 万元, debit / credit columns), checked and
  mapped, every import kept as a data version.
- **Whole population instead of a sample where the data allows it:** every
  revenue voucher against the output invoices (X-11), every bank line against
  the journal (X-12). What does not match is listed by cause.
- **Check, do not prepare:** the client's consolidation is tested and
  recomputed for comparison; preparing it would be the client's job.
- **Example to tell:** a row was deleted from a demo bank statement. The
  running balance breaks by 380,000, and the book entry of the same amount is
  reported as a missing statement row, not as an ordinary reconciling item.
- **Benford's law (JE-14):** a skewed digit is a pointer, so the rule narrows
  it to the magnitude that holds the excess. In the demo that is 19 expense
  claims just under a 50,000 approval limit.

### 13. Data security (V4.5)
- **Controls follow the data lifecycle:** collect (classify), store (tokenise,
  encrypt), use (mask, reveal with a reason), export (masked, row limit,
  logged), audit (signed log, behaviour rules).
- **Tokenisation vs encryption:** encryption turns back with the key; a token
  is a stand-in used in daily work. The same number always gives the same
  token, so bank matching, grouping and saved reviews still work without the
  real number. The real number is encrypted separately and rarely opened.
- **The trade-off in that choice:** a token that is always the same shows that
  two records share an account, and it keeps the last four digits. I accepted
  that because matching needs it. The token uses a secret key (HMAC), since a
  plain hash of an account number can be guessed by trying numbers.
- **Log first, then show:** a reveal is written to the log before the number is
  decrypted; if the log cannot be written, nothing is shown.
- **Tamper-evident, not tamper-proof:** each log row signs its content plus the
  previous signature. Edits, deletions in the middle and unsigned rows are
  located. The chain alone does not show that the newest rows were deleted; the
  numbers of the rows and a copy on each computer do (V6.1, see 26).
- **Old data counts too:** a V4.4 database is converted on opening. Updating
  the rows is not enough, because SQLite can leave old text in free pages, so
  it is compacted afterwards and a test reads the raw file for the numbers.
- **Behaviour rules, in the order I'd explain them:** failed sign-ins then a
  success (DS-01), night exports (DS-02), far above the person's own usual
  volume (DS-03), repeatedly just under the limit (DS-04), a deactivated user
  or archived engagement (DS-05), a role raised and then an export (DS-06),
  many reveals in a day (DS-07).
- **Three false positives I found and fixed:**
  - Comparing a person with colleagues flagged a heavy but normal exporter
    twice in his first week. With under 5 days of own history the rule now
    says "not judged" instead.
  - Bank serial numbers looked like card numbers: about 1 in 10 random numbers
    pass the Luhn check. The scan now looks at the pass rate of the column.
  - Four-character ledger names such as 应收账款 looked like people's names.
    A common surname is now required and accounting words are excluded.
- **Link to IT general controls:** the same rules read another system's log
  (CSV / Excel), which is the user-access part of an ITGC test: leavers still
  active, privileges raised, segregation of duties.
- **Say what the result proves:** on a simulated 60-day log all 9 planted cases
  are found and nothing else. I wrote both the cases and the rules, so this
  shows the rules work as designed, not how accurate they are on real logs.
  That is why I tried them on data that others made (V6.2, see 27).
- **Limits I'd raise myself:** in a shared folder the key file sits beside the
  data unless it is set on each computer; the names, accounts and the log are not
  encrypted (the engagement files can be since V5.8, see 23); the levels and
  thresholds are examples, not legal advice.

### 14. Running the alerts as an operation (V4.6)
- **An alert nobody closes is noise:** each becomes a case with an owner, a
  deadline, one of three outcomes and, for a real problem, an action that
  someone else checks before it closes.
- **Why "explained" is not "false alarm":** an authorised night export was worth
  asking about. Counting it as false would push the threshold up and lose the
  next real one.
- **Tuning is a trade-off:** a trial shows false alarms removed next to
  confirmed problems missed. On the demo, one change removes a false alarm at no
  cost; another loses a confirmed case. Fewer alerts alone proves nothing.
- **What the rules miss:** eight small exports on a Saturday stay under every
  threshold. The model asks how rare such a day is among the person's own earlier
  days and ranks it first of 206.
- **The honest version of that result:** I planted that day. Of the 6 days it
  suggests, 3 were already caught by rules and 2 are ordinary, so it suggests and
  a person decides. How it does on somebody else's data is in 27.
- **A feature I removed:** counting role changes put the administrator's normal
  work at the top, because it is rare for everyone.
- **Two holes I found in my own controls:** a table's built-in download button
  skipped the export log, and a user name typed as `=...` would have become a
  formula in the exported log. Also, a cleared alert used to hide what the same
  account did afterwards.

### 15. A team of agents on a local model (V5.0)
- **Shape:** a coordinator, five specialists by audit area, a check in code, a
  reviewing agent, then a person. Seven agents, 16 read-only look-ups.
- **Why local:** client data cannot go to a hosted model. The price is a 9B
  model, so the design has to assume it will be wrong.
- **What I don't leave to the model:** arithmetic, which areas are covered, the
  first look-ups, whether a figure is in the evidence, and the decision.
- **What running a real model taught me:** all my tests passed with a scripted
  one, then the first real run showed (1) my own check misread figures written
  straight after a Chinese character and failed good findings, (2) the reviewer
  answered "disagree" to everything until I asked it statement by statement and
  derived the verdict in code, (3) it never opened the recorded misstatements
  until code did that first.
- **Prompt injection:** a voucher description can contain orders. The defence is
  not the prompt: no tool can write, send or adopt anything.
- **Numbers I can defend:** five areas in about 18 minutes on a laptop, 19
  findings, every one passing the check in the end, 10 of the 12 planted
  problems I looked for. The reviewer got 6 of 7 calibration cases.
- **What they don't show:** the demo's problems are ones my rules already
  prompt. The agents connect and explain them (a bank transfer in and out, the
  missing journal entries and the similar company names became one finding);
  I have not shown they find something new, and I have not tested real data.

### 16. How do I know the agents are any good? (V5.1)
- **The miss that started it:** V5.0 lost a 380,000 break in a bank statement.
  The record had been on the agent's screen; it wrote four findings and stopped.
  More prompting does not fix that, a comparison in code does.
- **Coverage check:** every failed check and flag against the findings. Cited is
  not enough: in the first test the agent cited that very record and wrote only
  "the balance is not continuous", so the text also has to name the amount,
  date, voucher or party. One second look, then a list for a person.
- **Test papers:** 31 planted mistakes with a key, marked in code. Beside it a
  paper of ordinary business, because finding more is easy if you flag
  everything; planted instructions; and wrong statements for the reviewer.
- **Numbers:** 27 of 31 found, 17 by the first look and 10 by the second; the
  version before (two runs), marked with the same key, found 22. No planted instruction
  obeyed. The reviewer caught 5 of 6 wrong statements.
- **The bad number, which I would bring up myself:** on ordinary business 4 of 5
  findings were false alarms, and at least 2 of 35 findings misread a right
  figure. I only know that because I built the paper for it. The agents give
  leads; they do not judge what is ordinary.
- **What they don't show:** one simulated group, and the prompts were tuned on
  it. A real test needs a second group the prompts have never seen (built in V5.4).

### 17. Cutting the false alarms without fooling myself (V5.2)
- **Cause:** the model chose "possible misstatement / High" freely; the records it
  cited were only medium prompts or warnings. Nothing compared the two.
- **Fix:** the cited records set the ceiling, in code. If a record gives an
  ordinary reason, the model points at the words, code checks they are there, and
  the finding becomes "needs documents". It is lowered, never deleted.
- **Where text is not accepted:** revenue, approvals, duplicates, unbooked items.
  The text is written by the people being audited.
- **How I kept myself honest:** I found that my own V5.1 test was too easy (I had
  typed one severity in by hand, lower than the rules give), so I rebuilt it and
  measured the old version again. I wrote a second paper before the change and
  did not tune on it. And I count serious mistakes still rated serious, because
  false alarms also fall to zero if you lower everything.
- **Numbers, two attempts each:** 4 and 5 false alarms to 0 and 0; on the held-out
  paper 4 and 4 to 1 and 1; serious mistakes 9 of 10 before and after.
- **What is left:** one false alarm I saw and did not fix, to keep the paper
  usable; and misreadings, which this does not touch.

### 18. When the numbers are right and the sentence is wrong (V5.3)
- **Problem:** every figure was in the evidence, but the agent called a
  difference a balance, or said "not in the books" when the record did not.
- **Fix, three layers:** name the figure in our own records first (part of the
  fault was ours); code compares what fixed wording can settle; the reviewer has
  to point at the original line for each statement, and code draws the verdict.
- **What went wrong on the way:** I asked the reviewer to copy the original; it
  copied the statement instead, so I had it point at line numbers. Then my
  held-out set showed right statements being refused, 7 of 14. I repaired it, but
  that set was used up, so I wrote a new one before the repair.
- **Numbers against V5.2:** on the new held-out set 8 to 12 of 14 misreadings
  caught, 14 to 13 of 14 right ones passed. On real findings, read with the
  version hidden, 6 of 29 misread to 4 of 30 - small, could be chance, and I say so.
- **What it cost, and the repair (V5.3.1):** fewer planted mistakes found, 55 of
  62 to 47 of 62 over two attempts. I only saw it because I measure recall beside
  every fix. Reading what was lost gave two causes: an older check refused right
  findings that cite a range ("CHK:113-115"), and a new instruction seemed to make
  the agents too careful. I taught the check the short form, took the instruction
  out, and measured again: 57 of 62, false alarms unchanged. I changed both at
  once, so I cannot say how much each one gave.
- **Not solved:** made-up causes. Comparing words does not check reasoning.

### 19. Does it work on another company? (V5.4)
- **Problem:** every number came from the group I had adjusted the agents on. That is
  marking your own homework.
- **What I did:** a second group in another trade, 34 planted mistakes, 6 of a kind the
  first does not have. I wrote the answer key before the first run and did not touch the
  agents afterwards.
- **Numbers, two attempts:** 30 and 29 of 34, against 29 and 28 of 31 on the first group;
  5 and 6 of the 6 new kinds. Serious ones still rated serious: 6 and 8 of 10, against 9
  and 9. That one is clearly worse, and I would say so first.
- **Why:** among mistakes my second look compares, the two groups are the same, 57 of 60
  and 56 of 58. The gap is in warnings, which I had left out of that comparison. It is a
  hole in my code rather than in the model.
- **What else it found:** a safeguard that backfires. I lower a finding when the record
  gives an ordinary reason; here the suspect entry's own description was taken as the
  reason. And two faults in ordinary rules that the first group could never show.
- **What I did not do:** repair these by looking at this group. Then it would be used up.
- **Limits:** I wrote both groups, and the rules raise every mistake before an agent sees
  it. It does not show what the rules miss.

### 20. Repairing without spoiling the test (V5.5)
- **Problem:** the second group showed four faults. If I repair them while looking at that
  group, its marks go up and mean nothing.
- **What I did:** I looked for the same faults on the first group, repaired them there, froze
  the code, and ran the second group once. Whatever came out is what I report.
- **Numbers, two attempts:** second group 30 and 29 to 32 and 32 of 34; serious ones still
  rated serious 6 and 8 to 7 and 9 of 10; right findings the reviewer doubted, 6 of 63 to 2
  of 68. First group 31 of 31 twice - I would not quote that alone, it is where I tried the
  repairs.
- **What it cost:** a reviewer that refuses fewer right findings lets more wrong ones pass.
  On the held-out statements it catches 10 of 14 misreadings instead of 12, and passes all
  14 right ones. I stopped there: tuning until that number is good uses up the statements.
- **The idea I would keep:** do not ask a small model "is this wrong?". Ask it to point at
  the words that say the opposite, then let code check that the words exist and differ.
- **Limits:** the faults were found on the second group, so it is no longer unseen. The next
  honest test needs a third one.

### 21. The unseen test (V5.6)
- **Problem:** I had repaired what the second group showed, so 32 of 34 there no longer
  says how the agents do on a new company.
- **What I did:** a third group, in software: 35 planted mistakes, 11 of kinds neither other
  group has. The key came first. I finished my two repairs before I knew the old version's
  result on it, then ran the new version once.
- **Numbers, two attempts:** 30 and 30 of 35, which is 86%. On the groups I had worked with
  it is 31 of 31 and 32 of 34. I quote the 86%. Known kinds of mistakes: 22 of 24. New
  kinds: 8 of 11.
- **What it says about the version before:** the rise on the second group, from 87% to 94%,
  is what repairing a known fault gives. The first unseen group gave 87%, this one 86%. I
  cannot claim that the agents got better at new companies.
- **The two repairs:** a straight quotation mark ended the model's answer in the middle of a
  sentence. I did not ask it in the prompt to stop; the form of the answer no longer
  allows that mark. And the reviewer asked for a record for plain advice.
- **How I know they broke nothing else:** the runs repeat exactly (no randomness in the
  first attempt, a fixed seed in the second), so I compared them word for word. Of the 190
  findings on the earlier papers 186 are identical, and the four that changed are the four
  I meant to repair.
- **The weak point I would name myself:** none of the five it missed is on the list for a
  person either. An empty list is not proof that nothing is missing.
- **Limits:** I wrote all three groups, and the rules raise every mistake before an agent
  sees it. I have since seen which cases the old version found, so my next repair must not
  start from this group.

### 22. Who may open which engagement (V5.7)
- **The gap in my own system:** the log said who opened what, but every account
  could open every client. Watching is not limiting.
- **Two roles, and the lower counts:** the account says what somebody is
  qualified for, the engagement what they are there for. A reviewer who only
  prepares in one engagement clears nothing there.
- **Nobody decides on their own access,** administrators included. If there is
  nobody else who could, it is possible and raises a High prompt, because a
  one-person workspace must not be locked for good.
- **An administrator is not a super user:** no standing access to clients. If
  something breaks, they get a read-only copy for 1 to 24 hours, with a reason,
  and somebody else checks what was opened and exported each time.
- **Rights have to be looked at again:** people change teams and nobody tells the
  system. What nobody else has confirmed for 90 days comes up for review, next to
  when it was last used. 90 is my example, not a rule.
- **A right that ends has to end on the screen too:** checking at sign-in is not
  enough. Every page asks again and an open window asks every half minute. In a
  shared folder the work is saved and the lock handed back first.
- **The table can be forged, the log only with the key:** SQLite has no users, so
  whoever has the file can write themself in. Each grant also has a signed log
  row, and the two are compared. Since V6.1 a right that only the table knows opens
  nothing (see 26).
- **The update takes nothing away:** closing every engagement on that day would
  stop every team. Everybody keeps their access, marked as never reviewed.
- **Where the rule ends and my design begins:** the PRC measures for accounting
  firms (财会〔2024〕6号) ask for least privilege, a periodic review and access
  records, and rule out accounts without limits or monitoring. They name neither
  rights per engagement nor an interval, so I do not call those "required".
- **Limits I'd raise myself:** it is a control of the program. Whoever has the
  folder can open the databases with other tools. That is what V5.8 is about.

### 23. Encrypting the files for their members (V5.8)
- **The gap V5.7 left:** the program asked who may open an engagement, the file did
  not. With the folder and any database viewer everybody could read every balance.
- **The question is who holds the key, not which algorithm:** one key for the folder
  would be simple, and everybody with the folder would have it. Here each account has
  a key pair, and the key of a file goes into the file once for each member.
- **Somebody leaves:** taking away their copy of the key is worth nothing if the key
  stays the same. Every save has a new one, without them. What they have already
  seen stays seen, and I say so.
- **An administrator decides, but cannot read:** they put people on the list and reset
  passwords, and neither opens a file. A key gets in only through somebody who can open
  the engagement already, after comparing a fingerprint on the phone. It is segregation
  of duties that follows from who has the key, not from a rule in the program.
- **A password the administrator knows protects nothing from them,** so one they set is
  good for one sign-in, then the person chooses their own.
- **The weak point was the list, not the encryption:** a file is only as safe as the
  list of people it is encrypted for. I tried nine forgeries against my own check: a
  member written into the database, a made-up log row, a removal cut out of the log and
  so on. Seven got through the first version. Now eight are refused or wait for a person.
  The ninth, a person's old key put back, is marked beside its fingerprint, because only
  its owner can say whether it is still theirs.
- **Then the file itself:** encryption says who can read a file, not who wrote it. Public
  keys are public, so anybody with the folder could make a file that opens for every
  member, and for themself, and read whatever was saved over it next. And a file deleted
  while somebody worked on it was written back readable. The signed log does not help
  there: everybody in the workspace has the key that signs it. So whoever saves signs,
  whoever hands out a key signs, and each computer remembers, outside the folder, the file
  it saw last. I tried 24 ways to get at later work, each before somebody opens the
  engagement and while they work on it, among them a colleague who makes the log say
  whatever they like. None got through. On a computer that opens the engagement for the
  first time, so without that memory, 25 of the 48 attempts did.
- **A check can be turned against you:** if an altered log took keys away, cutting out one
  row would lock everybody out. So it stops new keys, not the ones already in the file.
- **What if everybody forgets their password?** A recovery key, made and read back before
  the first file is encrypted, kept outside the folder, if they like in two parts with
  two people. Each hand-out with it is a prompt for somebody else.
- **Limits I'd raise myself:** a computer that opens an engagement for the first time has
  nothing to compare with and goes by the log, like SSH with a new server; the names and
  the log stay readable; so does the copy on a computer while an engagement is open, which
  is what disk encryption is for; whoever can write to the folder can delete a file, or put
  an older one back, which is pointed out; the algorithms are standard ones, but how I put
  them together has not been reviewed. A firm should use a server with a key-management
  service.

### 24. Tracing what was exported (V5.9)
- **The gap V5.7 and V5.8 left:** they decide who can open an engagement. An export is an
  ordinary file. The log said "lead exported 5,000 rows", and if a table turned up in a
  chat group nobody could say which export it was.
- **Audit evidence must not change:** the usual tricks are a digit in the amounts,
  invisible characters in names, another order of rows. Each makes the file worthless as
  evidence or breaks matching. I use the last two bits of the font colour, three steps out
  of 255, and change no value.
- **A mark for each cell, not one pattern over the sheet:** what leaks is a part, sorted and
  pasted somewhere else. Six bits from a key of that export and the cell's own text, so every
  cell speaks for itself.
- **How sure is sure:** a cell of another file fits by accident in 1 of 64 cases. The export
  is named only if that many fits are less likely than one in a million, with the number of
  exports counted in. That is four or five cells. The result points at a person, so it needs
  a number and not a feeling.
- **When the colours are gone:** values only, CSV, typed off a screen. Then I compare which
  texts stand together in a row, as keyed hashes. From three rows on that names the export
  in all cases if nothing was altered, in 70% if only some columns are left. It is a clue
  only, because the client has the same rows, and the page says so.
- **The mistake I would tell about:** my first way of comparing rows passed all its tests. Then
  I tried the group's other company: same days, same clerks, same suppliers. In the larger
  exports 30 of its rows were taken for the export every single time. The tests had only asked
  easy questions. The new version counts only what would hardly meet by accident and names
  none of those rows.
- **Look for the side door:** the export form was finished, and in the browser I selected a
  table and copied it: all of it was in the clipboard, with no purpose, no entry and no mark.
  Now tables cannot be copied. That costs something, a single value cannot be copied either.
- **A protection can open a hole somewhere else:** to compare contents I have to keep something
  about them beside the registry, where people who are no members can read it. Plain hashes
  would let them test guesses: is this company in that engagement? So the hashes have a key,
  and it lies in the engagement's own database.
- **The file is not the person:** the result names an export. It may have been forwarded by
  somebody who had it for good reasons. So a leak is a case for somebody else (DS-09), not a
  verdict, and a file for the client has no names in it.
- **Limits I'd raise myself:** whoever sets the font colour removes the marks; PDF and pictures
  are not read; everybody in the workspace has the key for the marks, so a colleague who can
  program could forge one; I tested sorting, copying and saving with a library, not in Excel or
  WPS. A company would add a DLP gateway that reads the level from the file's properties.

### 25. Dealing with a leak (V6.0)
- **The gap V5.9 left:** it says which export is outside. The next question is who has to be told
  and by when, and the answer was nowhere in the program.
- **I read the rules first, at their source:** six laws and regulations. The law on personal
  information says "at once" and gives no hours. The 72 hours that everybody quotes are the
  GDPR's. The Chinese measures on reporting network security incidents do have hours, 4 for an
  ordinary operator, but only from the grade "fairly serious" on, for example the data of 1 million
  people. The ledger of one client is far below that.
- **So nothing is made up:** a time is called a legal one only where a rule has one (4 hours, 30
  days). Everywhere else the page shows the firm's own target and says so. Each duty links to its
  article, in the version of the day of discovery: one of them changes on 1 January 2027.
- **Processor or entrusted** is the question that decides who notifies. An audit firm decides itself
  what it looks at and how, so in my reading it is usually a processor and notifies itself. If it
  only does what the client says, the client notifies and the firm helps. The program asks for the
  answer and shows what follows from it; the lawyer decides.
- **How many people are in a ledger?** The preparers have a column. The others stand in the
  summaries: "报销差旅费 赵磊", or "工伤赔偿 王芳", which is health information in an ordinary journal.
  安装 and 安娜 look alike, so I look at the words beside a name. On ledgers I had not tuned on: 92%
  found, 99% right. So it says "at least", and a person looks through the list.
- **Do not build the next leak:** a list of all the people concerned, in a folder that the whole
  office can read, would be one. The registry keeps figures; the names are read from the file again
  by somebody who has it.
- **"Not known" is not "no":** in the first hour most answers are open. A duty that depends on one
  says so and does not turn green, and "no name recognised" has to be confirmed by a person.
- **Doing takes one person, leaving out takes two.** New facts undo that decision. Whoever exported
  the file may report it and takes no further part, and somebody who has not worked on the case
  closes it. It is the segregation of duties that I know from auditing.
- **The mistake I would tell about:** when I tried the letters, all facts were filled in. Then I
  wrote a test for the first hour, when hardly anything is, and the page crashed. After that I took
  the checks out of the code one at a time, 143 of them: 19 times no test had noticed.
- **Drills:** the same steps, but nobody is alarmed and nothing is stopped. A plan that was never
  tried is only a document.
- **Limits I'd raise myself:** it is a list to work through and no legal advice; nobody has checked
  my reading of the rules; names were only measured on ledgers I made up; the letters are in Chinese
  only; and it reminds nobody who does not open the program.

### 26. Attacking it myself (V6.1)
- **Why:** for six versions I had closed the gaps I had thought of. That says nothing about the
  others. So I wrote down who might want something - whoever made the client's file, somebody with
  the shared folder, somebody at the desk, another web site, a colleague, a misled model - and what
  each of them would try.
- **A control can be designed well and still not work.** Auditors test the two separately, so I did
  too. Each of the 39 attacks is a small program that tries it on the real code and looks at what
  comes out, not at whether a check exists. With V6.0 23 got through. Now 36 are blocked, and 3 that
  nobody can prevent are detected, such as deleting a row of the log with another tool.
- **The one that surprised me:** a remark in a ledger that is a picture in Markdown,
  `![](https://...)`. The page fetched it by itself, and with it went whatever stood in the address.
  A model that repeats the remark does the attacker's work. More than 40 kinds of places on a page
  behave like that: text, labels, tooltips. Now one place cleans all of them, and the browser has an
  order of its own to load nothing from outside. Two lines, because Markdown has more spellings of a
  link than I know.
- **A small file can stop a program:** 5 KB that unfold to 4 million cells; one voucher number of a
  hundred million, and the check for missing numbers wanted a list of all before it. The limits are
  counted while reading: what a zip file says of its size was written by whoever made it.
- **Guessing passwords:** each wrong one after the fifth doubles the wait, up to an hour. No lock
  after five: anybody could then shut out the only administrator.
- **Who says who is an administrator?** Up to V6.0 a table in a file, which anybody with a database
  tool can edit. Now the signed log has to say it, too, and the lower of the two counts. I thought
  that was the end of it. It was the beginning:
  - **A copy of a genuine row.** The signature proves what a row says, not where it belongs. The old
    row "made an administrator", copied to the end, was the last word again. So the order comes from
    the chain of hashes, not from the number.
  - **My own upgrade code signed for the attacker.** When the table of members was missing, the
    program took the workspace for an old one and gave everybody access, properly signed. A program
    that carries old data over must not sign what somebody else may have put there.
  - **A forged right turned into a real one.** A reviewer who had written themself into the table
    could let a friend in, and that row was genuine. Rights are now proved again at each use.
- **I did not find those by thinking.** I wrote down on one page what may come out at most, and let
  random sequences of honest and dishonest steps run against it, on several computers with clocks
  days apart. Each contradiction became a fix and a test.
- **The defence can be wrong in the other direction:** my first repair shut out honest workspaces that
  an older version had made. "Nobody gets more" needs a second test, "nobody is shut out".
- **My own lock had a fault that the tests did not see.** When a computer wakes up, the first click is
  quicker than the cover. My first version did not draw the page then, so the browser forgot what had
  been typed, and the menu showed another module than the page. The tests had put the module into
  the session instead of choosing it in the menu, and so missed it; a real browser showed it. Now
  that click does nothing, and the page is still there.
- **Are the tests any good?** I put 259 faults into the code one at a time. 49 were not noticed at first.
  More useful was the run without any fault: 19 tests failed by themselves, for a reason that had
  nothing to do with the faults. They would have looked like 19 good tests.
- **Beside the national standard (GB/T 22239-2019, 等保 2.0, level 3):** 11 control points, each with
  what I have and what is missing: a second factor, separate people for administration and audit, a
  backup, a check of the program itself at its start. It is a self-assessment, and I say so: nobody
  has assessed the system.
- **Limits I'd raise myself:** whoever has the workspace's key and can program can sign log rows. A
  computer that opens a workspace for the first time cannot know what was deleted before. The cover
  over an unattended page is no replacement for the lock of the computer. And 39 attacks that fail
  do not prove that the fortieth does: nobody from outside has tried.

### 27. My rules on data that I did not make (V6.2)
- **Why:** "9 of 9 found, no false alarm" was on a log that I had written, together with the cases in
  it. An auditor would not take that from a client either. So I looked for data that others had made
  and given the answers to: the CERT insider threat data set, 1,000 made-up employees over 17 months,
  70 of whom take data away at night, copy much before they leave, or plant a keylogger.
- **How I kept myself honest:** before the first run I wrote down what the records mean in my system
  and what counts as right. A hash of the names split the people into two halves. I measured the old
  rules, changed them looking at one half only, and opened the other once, at the very end.
- **The first look was sobering:** 13 of 35 found with 1,221 alerts, 2% of them right. Five people out
  of 500 had nine in ten of the alerts. They simply work at night. And the two other kinds of harm
  were not found at all, because my volume rule needs row counts and that log has none.
- **I did not turn a threshold.** I asked what each miss had in common. A night alert is silent now
  where such nights are usual for the person and this one is no bigger. Without row counts, the
  number of exports is compared. And the first export of somebody who never had one is a rule of its
  own.
- **The result, on the half I had not seen:** 30 of 35 instead of 15, 249 alerts instead of 1,359,
  39% right instead of 3%. For 1,000 people that is 7 alerts a week instead of 38.
- **What a baseline can be used for:** whoever exports every night would teach the rule that this is
  normal. So a night that a reviewer has confirmed as a problem never counts as a habit, and the
  first five nights always alert.
- **The simpler model won.** The Isolation Forest compared a day with the person's median. Now I ask
  of each count: on how many of your own earlier days was it as high? The logs of those chances are
  added up. For the same work, 20 days a week for 1,000 people, it finds 32 of 35; the forest found
  11. And its reasons are the score itself, not an explanation written afterwards.
- **The price:** one person whom the old rules had alerted on is missed by the new ones. They had
  used drives on more than a hundred nights before. I know that now, and I left the rules as they
  are: changing them after looking at the closed half would have made it an open one.
- **39% is not what a company would see.** In this data 7% of the people do harm. With a tenth of
  that and all else the same, about 6% of the alerts would be right. The share of right alerts
  depends on how rare the thing is, and I would say that before anybody asks.
- **Limits I'd raise myself:** it is simulated, too. It tests three of my ten rules and the model;
  for role changes, deactivated accounts or row limits it has nothing. A connected drive stands for
  an export, and what was copied is not known. Both halves come from one data set. And a review of
  131 machine-learning studies says that most use this same release, and that their good results do
  not carry over to real use. Mine have to be read the same way until somebody tries them on a real
  log.
- **Found by using somebody else's log:** my import took a time in UTC for local time, dropped 10:05
  among times with seconds, and counted "Connect" as nothing without saying so. No log of my own
  would have shown me that.

### 28. What I'd do next
FastAPI + PostgreSQL backend with SSO and a second factor, so that a server and not a
shared file decides who gets which data; the key in a key-management service, log rows
signed with each person's own key and sent to a log server; reminders by chat or
e-mail for overdue cases and duties; keeping and destroying client data by its term;
the rules measured on a real company's log, with mail and web logs beside the drives; a
supervised model once reviewer decisions (cleared vs escalated) give enough labels.

---

## Likely questions

| Question | Short answer |
|---|---|
| How is PM calculated? | Benchmark x % x adjustment factor; TE and SAD as % of PM; each revision stored as a version with one active, and any two can be compared for their effect on scope and samples |
| Why NSS and MUS? | NSS for judgemental transaction testing; MUS when a statistical conclusion is needed - UML compared with TE |
| How do you avoid false-positive duplicates? | Compare distinct transaction hashes only; same-counterparty duplicates score higher than different-counterparty ones |
| What if thresholds don't suit a client? | All rule thresholds and the red-flag cut-off are configurable in the UI |
| Is any of this real client data? | No - simulated data and general audit concepts only (see disclaimer) |
| How did you test it? | 2,080 pytest tests: engine units, DB migrations, review / link workflows, workbook contents, team-folder check-out / conflict cases, planted issues in the demo client files and activity log, and end-to-end runs |
| What if someone clicks Save twice? | It is saved once. The page starts again at every click, so a second one used to save again, or change the next record of the list: 35 of 90 buttons. Each button now gets a new key once its work is done, so the late click finds nothing. The tests send it between the write and the note that it is done |
| Can two people edit the same engagement? | Not at once: the first checks it out, others get a read-only copy; a save that would overwrite someone's work is refused and kept as a conflict copy |
| Can everybody in the team see every client? | No. An engagement opens for its members only, in a role that can be lower than their own, up to a last day if one is set. Somebody else confirms each right every 90 days or takes it away, and an open window closes within half a minute |
| Isn't the administrator a super user? | Not for client data. They manage accounts and members but have to be a member themself to work in an engagement. Without that they get a read-only copy for a few hours, with a reason, and somebody else checks each one. If the files are encrypted, that needs the recovery key as well, which two people can hold between them |
| Why not BitLocker or SQLCipher? | BitLocker and FileVault protect a lost laptop: everybody the folder is shared with still sees plain files. SQLCipher encrypts a database with one key and leaves the real question open, who gets that key. In a team folder a file is only replaced as a whole, so I encrypt it as a whole and put the key in once per member |
| Did you write your own cryptography? | No, the algorithms come from the `cryptography` library: X25519, Ed25519, HKDF, AES-256-GCM, scrypt. How they are put together is mine, and that is where mistakes happen. So I tried to break it. The holes were not in the encryption but around it: in the check of the member list, and in taking any file for a colleague's. I closed those, and I say that no specialist has reviewed it |
| How do you find out who leaked a file? | I find out which export it was: who made it, when, for what. Every cell of an exported workbook has a mark in its font colour; four or five are enough. Who passed it on is a question for a person, so it becomes a case that somebody other than the exporter deals with |
| Can't I just remove the watermark? | Yes: set the font colour, or paste the values only. Then the rows are compared, which gives a clue but no proof. It is there for the ordinary case, a table forwarded without a thought, and people who know that files are marked think twice |
| A file with client data turns up outside. What do you do? | Trace it to its export and note when it was found, because the time runs from there. Stop the exports concerned. Count the people. Then go through the duties: remedial measures, the firm's data security officer, the client, the authority, the individuals and so on. Leaving one out needs a second person. How the file got out is a case of its own, for somebody other than the exporter |
| How soon must a leak be reported in China? | Personal information: at once, to the authority and the individuals, with no hours and no minimum number of people (Art. 57). As a network security incident: within 4 hours for an ordinary operator, from the grade "fairly serious" on, such as 1 million people or 5 million yuan. 72 hours is the GDPR. The program shows hours only where a rule has them |
| When do the individuals not have to be told? | When the measures effectively avoid harm, for example the only recipient has deleted the file and confirms it. The authority can still ask for it. In the program it takes a reason and a second person, and it is decided again if the file turns up somewhere else |
| Isn't ML a black box for audit? | Each flag lists its top factors in plain words, features are ones an auditor already uses, the model is seeded and reproducible, and a human clears or escalates every flag |
| How do you stop fuzzy matching merging the wrong things? | Hard gates first, a minimum score, and a human confirm / reject step that is logged |
| Why tokenise as well as encrypt? | Daily work needs to match and group accounts, not read them. Tokens allow that; the encrypted number is opened only for a stated reason |
| Can an administrator change the log? | They can change the file, but without the key they cannot re-sign it, so the check shows where. Rows deleted at the end leave a gap in the numbers, and every computer that has seen them adds them again. Someone who holds the key and can program could re-sign it: against that only a log server helps |
| What if somebody edits the database and makes themself an administrator? | Nothing happens. A role counts only if the signed log says so too, and the lower of the two holds. The page tells the administrators that the two do not agree. If they alter the log row as well, nothing holds for that account until another administrator has confirmed it |
| And if they copy an old, genuine log row to the end? | That got through up to V6.0. The signature is right, but it proves the contents, not the place. Now each signed row counts once, and the order comes from the chain: each row holds the hash of the one before it |
| Two computers have different clocks. Which row came first? | The chain says it: a row that holds the hash of another was written after it, whatever the clocks showed. The signed time only decides where rows are missing in between |
| What if the table of members is deleted? | Then nobody opens anything until an administrator has added the members again, unless the log shows that a version from before that table was at work. The first version of my upgrade code gave everybody access and signed it, which I count as my worst mistake in this part |
| Somebody puts an old backup back? | It opens, that is what backups are for. A computer that has seen the later rows adds them again, so whoever was deactivated stays so, and the accounts have to be confirmed. A computer that has never seen them cannot know: I say so |
| Why not lock the account after five wrong passwords? | Because then anybody can lock out the only administrator by typing nonsense. The waits grow from 30 seconds to an hour, that is about 35 guesses a day. Common passwords are refused when they are set, so 35 a day lead nowhere |
| SQL injection, path traversal, macro viruses? | All three are among the 39. Values never become part of a command, names from a file never become a path, macros are not run and formulas are exported as text. These were blocked before V6.1. The holes were elsewhere: in how a text is shown, in the size of a file, and in trusting my own tables |
| What can a ledger remark do to your agents? | It can mislead what they write, and I test for that. It cannot carry anything out: the tools only read, the page loads nothing from other sites, an address in a finding is not a link and has to be looked at before the finding is adopted |
| Does it meet 等保 2.0? | I cannot say that: it has not been filed or assessed. I went through the 11 control points for the computing environment at level 3 and wrote beside each what there is and what is missing. The largest gaps are a second factor, separate administrator and auditor accounts, and a backup |
| You wrote the attacks and the defence. What is that worth? | Less than a test by somebody else, and I say so. What makes it more than a claim: the same attacks got through the version before, they get through again when I take a defence out, and random sequences found holes that I had not thought of |
| What if the key is lost or swapped? | If the key has never signed the log, nobody signs in, because nobody could be proved to be an administrator, and the page says how to put the right one back (V6.1). If only one engagement has another key, it still opens: balances, mapping and working papers need none, the client's files and full numbers stay shut. A lost key cannot be replaced, so it has to be backed up. Log rows signed with another key count as "cannot be checked", neither intact nor altered |
| Why rules and not ML for user behaviour? | Few users, no labels, and a reviewer has to be able to explain the prompt. Each rule also says when it lacks the data to run; reviewed prompts could become labels later. A ranking runs beside them, for days that stay under every threshold |
| Does it only work on data that you made up? | That is what I wanted to know. On a public data set with known answers, on the half of the people that I kept closed until the rules were final, they find 30 of 35 insiders, before the changes 15. It is simulated data as well, so it is a better test than my own, not proof for a real company |
| 39% of the alerts right. Is that good? | It means about 7 alerts a week for 1,000 people, of which nearly 3 are real, where it had been 38 and one. But 7% of the people in that data do harm. If a tenth as many did, about 6% would be right. So I give the number of alerts a week as well: that is what a team has to work through |
| How do I know you didn't tune on the answers? | A hash of the names decides who is in the closed half, so I could not pick. I opened it once, for old and new rules together. One of my changes costs somebody the old rules had found, and I left it in. A mark of the rule files stands with the figures: if I change a rule, the page says that they are out of date |
| Why not train a classifier on that data set? | It would learn how its makers simulate harm, in this one made-up company, from 70 people. The rules only compare a person with their own past, which any log offers |
| Whom do you miss? | Whoever does slowly, or as a habit, what others do suddenly: three of the five missed use a drive every day. A count cannot tell two harmful connections from two others. That takes what was copied and how sensitive it is, that is the levels of the data and a DLP log |
| How do you set the thresholds? | They are examples an Admin can change, and each change is logged. Before saving, a trial on the log shows what would be gained and lost. On real data I would start from the distribution per person and role, then adjust on the reviewers' cleared vs escalated results |
| How do you know a rule is any good? | Two ways. Where the answers are known: who is found, how many alerts are right, how many a week (27). In use: outcomes per rule, false alarms, explained, confirmed, with no rate under 5 decided cases. That measures what was prompted; for what was missed I look at the model's list and at incidents found another way |
| How do you evaluate an LLM agent? | A key for planted mistakes, marked in code; false alarms on ordinary business measured beside recall; injected instructions; repeated attempts for stability. No model judges another |
| How good is it on a company it has never seen? | 86% of the planted mistakes, 30 of 35 in both attempts, on a third simulated group I did not tune on. The two groups I worked with give 100% and 94%, which is why I quote the 86%. Not measured on a real engagement |
| Isn't "multi-agent" just several prompts? | Partly. What makes it more: separate tools and context per agent, a reviewer that never sees the reasoning, and code between them that can refuse a result |
| How do you stop hallucinated numbers? | Code extracts every figure, date and voucher number and looks for it in the records cited. One correction, then it is marked and cannot be adopted. Since V5.3 code and the reviewer also compare what the figure is said to be. A wrong cause still gets through, so a person decides |
| Does a prompt mean someone did wrong? | No. It is a reason to ask; someone other than the subject reviews it and writes why it was cleared or escalated |
