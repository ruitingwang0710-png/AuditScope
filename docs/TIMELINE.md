# AuditScope - Iteration Timeline

Cadence: design clearly first, then ship a demoable result each week.

---

## Week 1 - Design Doc + Data Model (done)
No rush to write complex code this week; get the system design clear first.

Deliverables:
- [x] Design document (`docs/DESIGN_DOC.md`)
- [x] ERD data model (`docs/DATA_MODEL.md`)
- [x] Sample CSV templates (`data/templates/`)
- [x] GitHub repo structure
- [x] README skeleton (with disclaimer)

## Week 2 - Materiality + Scoping (done)
Deliverables:
- [x] Materiality calculator (PM/TE/SAD + versioning) - `engines/materiality.py`
- [x] Component scoping engine - `engines/component_scoping.py`
- [x] Account scoping engine - `engines/account_scoping.py`
- [x] Streamlit first 3 pages (Upload / Materiality / Scoping) - `app.py`
- [x] SQLite schema script - `db.py`
- [x] 15 engine unit tests (`tests/`), end-to-end verified

## Week 3 - Sampling + Unique ID (done)
Deliverables:
- [x] Transaction hash generator (exact match) - `engines/hashing.py`
- [x] Target sampling (>= TE / round amount / month-year-end) - `engines/sampling.py`
- [x] NSS sampling (fixed-size, from remainder, seeded) - `engines/sampling.py`
- [x] Sample result table + Streamlit sampling page (page 4) - `app.py`
- [x] 12 more unit tests (hashing + sampling); end-to-end verified

## Week 4 - Evidence Reuse (done)
Deliverables:
- [x] Evidence test recording (form + `evidence_tests.csv` import) - `db.py`, `app.py`
- [x] Assertion coverage assessment (configurable `assertion_requirements`) - `engines/evidence_reuse.py`
- [x] Reusable / partial / not reusable logic (Pass-only evidence, exceptions flagged)
- [x] Evidence reuse dashboard + time-saved metric (page 5) - `app.py`
- [x] Sampling keeps already-tested hashes out of fresh NSS
- [x] 12 more unit tests (evidence reuse + DB migration); end-to-end verified

## Week 5 - Red-Flag Alerts (enter V2) (done)
Deliverables:
- [x] Duplicate invoice / contract / bank reference alerts - `engines/red_flags.py`
- [x] Same-amount high-frequency alert
- [x] Missing evidence (missing contract number / missing bank receipt) alerts
- [x] Counterparty concentration + year-end revenue concentration alerts
- [x] Red-flag -> target sample linkage (score >= threshold forces Target) - `engines/sampling.py`
- [x] Red-Flag Alerts page (page 6) with configurable thresholds - `app.py`
- [x] 3 planted transactions in the sample data so every rule fires in the demo
- [x] 11 more unit tests (50 total); end-to-end verified
- Deferred to V3: `reference_links` / `counterparty_exposure` tables, bank-account
  concentration (needs a bank-account field), alert review/clearance workflow

## Week 6 - Polish + GitHub + Resume (done)
Deliverables:
- [x] README (complete): quick start, page guide, decision logic, architecture
- [x] Screenshots - `docs/screenshots/`
- [x] Demo GIF - `docs/screenshots/demo.gif`
- [x] Clean repo: workflow steps moved to `pipeline.py` (shared by UI, CLI and
      tests), one-click / one-command demo, `?page=N` deep links, Streamlit
      deprecations removed, theme config
- [x] Resume bullet + interview talking points - `docs/INTERVIEW_NOTES.md`
- [x] 2 more end-to-end tests (52 total)

## V3 iterations (after the 6-week plan)

### V3.1 - Alert review & clearance (done)
- [x] Stable `alert_key` per alert so decisions survive re-detection - `engines/red_flags.py`
- [x] Open -> Under review -> Cleared / Escalated, rationale + reviewer required - `engines/alert_review.py`
- [x] `alert_reviews` + append-only `review_logs` tables - `db.py`
- [x] Cleared alerts stop forcing target picks; Escalated keep them - `pipeline.py`
- [x] Review form, status filter, review log on page 6; 5 more tests

### V3.2 - Excel working paper export (done)
- [x] `workpaper.py`: Cover (engagement, materiality, key figures, sign-off),
      Materiality, Component / Account scope, Samples (WP refs + source document),
      Evidence, Red flags (with review status), Review log
- [x] Page 7 "Summary & Export" with key metrics and a download button
- [x] CLI: `python pipeline.py --export wp.xlsx [--no-build]`; 2 more tests

### V3.3 - Fuzzy transaction matching (done)
- [x] `engines/fuzzy_match.py`: gated candidates (entity, counterparty, amount
      tolerance, date window) scored on reference edit distance + date closeness
- [x] Cross-account "same transaction" vs same-account "possible duplicate"
- [x] Confirm / reject with reviewer + note (`transaction_links`, logged)
- [x] Confirmed links feed evidence reuse (union-find) and NSS exclusion
- [x] Page 7 "Fuzzy Matching" (export moved to page 8); links sheet in the
      working paper; planted mis-keyed AR posting (txn 61) in the sample data
- [x] 10 more tests (69 total); screenshots and demo GIF refreshed

### V3.4 - Sampling history (done)
- [x] `sampling_runs` + `sample_history` tables: every run keeps its parameters,
      materiality version / TE, counts, note, and a snapshot of its samples
- [x] `engines/sampling_history.py`: compare two runs (added / removed / re-classified)
- [x] History table and run comparison on page 4; "Sampling runs" sheet in the
      working paper; 3 more tests

### V3.5 - Re-scope after audit adjustments (done)
- [x] `audit_adjustments` table; add / load sample / delete pending lines on page 3
- [x] `engines/rescope.py`: apply adjustments (Revenue -> revenue & PBT, Expense
      -> PBT, all -> account balance), benchmark change by benchmark type,
      scope comparison
- [x] Scoping always runs on adjusted figures; "Re-scope" saves a new active
      materiality version, re-scopes, lists and logs every changed decision
- [x] Each line records the materiality version that applied it, so re-scoping
      twice never double-counts; applied lines can only be reversed, not deleted
- [x] Sample adjustments (impairment at AU Tech, unrecorded revenue at Support
      Co) change PM 195k -> 135k, Support Co -> Specific Scope, Tax payable ->
      Target + NSS; adjustments sheet in the working paper; 6 more tests

### V3.6 - Monetary unit sampling (done)
- [x] `engines/mus.py`: sample size n = BV x RF / (TE - EM x EF), interval
      J = BV / n, seeded systematic selection, top stratum (items >= J)
- [x] Evaluation: basic precision + projected misstatement + incremental
      allowance (+ top-stratum misstatement) = UML, compared with TE
- [x] Method choice on page 4 (Target + NSS or Target + MUS); per-account MUS
      plans stored; audited amounts entered in the app; UML vs TE conclusion
- [x] MUS evaluation sheet in the working paper; 6 more tests

### V3.7 - Sign-in and multi-engagement (done)
- [x] `registry.py`: users with salted PBKDF2-SHA256 passwords, roles
      (Preparer / Reviewer / Admin), engagement list, access log
- [x] First run creates an administrator (no default password); an existing
      `auditscope.db` is adopted as the first engagement
- [x] One SQLite file per engagement; sidebar switcher; page 9 to create /
      rename / archive engagements and manage users
- [x] Reviewer-only actions: clear / escalate alerts, fuzzy-match decisions,
      re-scope, assertion requirements; the signed-in user fills every
      run by / posted by / reviewer field and the working-paper cover
- [x] 11 more tests (95 in total) plus an end-to-end sign-in check

### V3.8 - ML anomaly detection (done)
- [x] `engines/anomaly.py`: Isolation Forest (scikit-learn, seeded) over eight
      explainable features; one-sided amount features; scores 0-100, rank and
      plain-word factors per transaction; order-independent
- [x] Top share (default 5%) raised as ML_ANOMALY alerts with stable keys:
      same review workflow and red-flag -> target sample linkage as the rules
- [x] Page 6: model toggle and share slider, ranking chart and table, "flagged
      and missed by every rule" comparison; `anomaly_scores` table; "ML
      anomalies" sheet in the working paper
- [x] 13 more tests (108 in total) plus an end-to-end check

### V3.9 - Engagement dashboard (done)
- [x] `engines/dashboard.py` (pure): stage status (Done / In progress / Not
      started / Needs attention) with detail and progress share; prioritised
      open items; account and scope coverage; red-flag review matrix; MUS
      acceptance; misstatements (adjustments + MUS projections) vs SAD / TE / PM;
      activity feed
- [x] Stale-sample detection: last sampling run under an older materiality
      version, red flags re-run afterwards, or scope changed afterwards
- [x] `pipeline.dashboard_facts` / `dashboard` / `portfolio`; page 0 is the new
      landing page with jump-to-page buttons and an "All engagements" tab
- [x] "Status" sheet and overall progress on the working-paper cover
- [x] 11 more tests (119 in total) plus an end-to-end check

### V3.10 - Materiality version comparison (done)
- [x] `engines/materiality_compare.py` (pure): side-by-side comparison of two
      versions; PM change split over benchmark amount, percentage and
      adjustment factor (log-mean Divisia, adds up exactly); account scope and
      samples under each version on the same population, red flags and evidence
- [x] Page 2 rebuilt: active version, revision form pre-filled from it with
      "Preview impact" before saving, version history table and PM / TE / SAD
      chart, compare any two versions, change the active version (Reviewer,
      reason required, logged, re-scope optional)
- [x] `created_by` on materiality versions; `scoping_runs` table records the
      materiality version behind every scoping run; page 3 history and a
      warning when scope ran under a version that is no longer active
- [x] Dashboard: Scoping needs attention when scope and the active version
      disagree; activity feed shows scoping runs and who saved each version
- [x] Working paper: version number and author on the Materiality sheet, new
      "Scoping runs" sheet
- [x] 9 more tests (128 in total) plus end-to-end checks of preview, save,
      compare and activate

### V3.11 - Sign-in redesign and OneDrive team folders (done)
- [x] Sign-in and first-time setup rebuilt in the style of finance software:
      brand panel, sign-in card, workspace shown on the card; matching logo in
      the app
- [x] `workspace.py`: data on this computer or in a OneDrive team folder,
      chosen at setup and remembered per computer; OneDrive folders detected on
      macOS and Windows; "Publish to OneDrive" moves a local workspace
- [x] `teamfolder.py`: check-out lock files, local working copies, read-only
      copies for teammates, atomic save / check-in, conflict copies instead of
      overwrites, stale-lock take-over and administrator release
- [x] Team registry written by copy-and-replace under a short lock; sidebar
      check-out status (Save / Check in), auto check-in on switching
      engagement or signing out; "Workspace" tab on page 9
- [x] 11 more tests (139 in total) plus a two-computer end-to-end check

### V4.0 - PRC group audit, P0: client data intake (done)
- [x] Review of V3.11 against the PRC CSA / CAS workflow and standards
      (`docs/CN_REFACTOR_REVIEW.md`), with a Standards-to-Feature Mapping
- [x] `ingest/` parsing layer and six new engines (account tree, TB checks,
      CAS account mapping, statement mapping, group structure, versions)
- [x] `intake.py` service; 10 new tables and 22 added columns, additive
      migration tested on a V3.11 database
- [x] Modules 1-3 rebuilt in Chinese; 14-module sidebar; zh / en switch
- [x] Materiality benchmarks and scoping inputs taken from the trial balances
- [x] Standards registry (CN profile) with rule basis and linked tests
- [x] 华辰科技集团 demo (12 files, 22 planted issues with expected results)
- [x] 107 more tests (246 in total); every module opened in zh and en with
      Streamlit AppTest; checked in the browser

### V4.1 - PRC group audit, P1: planning and fieldwork (done)
- [x] Eight new engines (FX translation, cross-document checks, journal checks
      and journal-entry rules, analytics, risk, CSA 1401 scoping, PBC,
      misstatements) and `ingest/journal.py`
- [x] `planning.py` and `fieldwork.py` services; 16 new tables and 6 added
      columns, additive migration tested on a V4.0 database
- [x] Modules 4, 6, 8 and 12; P1 sections on modules 2, 3, 7, 9, 10.1 and 10.2;
      dashboard metrics and open items; 16 draft working-paper sheets
- [x] V3 page bodies, setup and sign-in (language switch before sign-in) and
      the dashboard's stages and open items in Chinese and English
- [x] 华辰科技集团 demo: sales subsidiary journal (2026 and January 2027),
      example FX rates, three misstatements; 36 planted issues in total
- [x] 41 more tests (287 in total); every module opened in zh
      and en with Streamlit AppTest; checked in the browser

### V4.2 - PRC group audit, P2 part 1: the client's consolidation, checked (done)
- [x] `ingest/consolidation.py` readers for the client's consolidation
      workpaper (two-row headers), adjustment and elimination entries and
      intercompany transaction and balance details
- [x] `engines/consolidation.py`: X-07..X-10 and the six layers; `consol.py`
      service; 4 new tables, additive migration tested on a V4.1 database
- [x] Module 3 in four tabs (pre-elimination sum, translation, consolidation,
      scoping data); consolidation import, check results, eliminations, six
      layers and the client's entries; stale results flagged
- [x] Dashboard open items routed to module 3; two draft working-paper sheets
- [x] 华辰科技集团 demo: consolidation workpaper, 9 entries, intercompany
      details; 45 planted issues in total; demo files rebuilt byte for byte
- [x] 33 more tests (320 in total); modules 0, 2, 3 and 13 opened in zh and en
      with Streamlit AppTest, module 3 imports and re-runs driven in AppTest;
      modules 0 and 3 checked in the browser

### V4.3 - leading digits (Benford's law) and e-invoices (数电票) (done)
- [x] `engines/benford.py`: first and first-two digits tests, per-digit z,
      MAD with Nigrini's ranges and the noise-only MAD, spikes located by
      magnitude; JE-14 in `engines/journal_checks.py` (default z >= 3.5,
      chosen by simulation)
- [x] `ingest/einvoice.py` standard-library XML / ZIP reader with an entity
      guard and size limits; `engines/einvoice_match.py` X-11; `einvoice.py`
      service; `einvoices` table, additive migration tested on a V4.2 database
- [x] Module 10.2 leading-digit tab with a chart; module 9 e-invoice tab;
      sample outcome on 10.1 and evidence prefill on 11; dashboard open items;
      two draft working-paper sheets; two rules in the standards registry
- [x] 华辰科技集团 demo: 1,059 expense claims with 19 planted near a limit;
      38 simulated output invoices with 7 planted differences; 53 planted
      issues in total; demo files rebuilt byte for byte
- [x] 35 more tests (355 in total); modules 0, 2, 9, 10.1, 10.2 and 11
      opened in zh and en with Streamlit AppTest; modules 9 and 10.2 checked
      in the browser

### V4.4 - bank statements (done)
- [x] `ingest/bank.py` header, meta and field recognition for online-banking
      exports; T/CICPA 0104—2023 XML reader with an entity guard
- [x] `engines/bank_checks.py` B-01..B-04, X-12 matching, wrong-account
      pairs, balance breaks, reconciliation, BF-01..BF-03 (RapidFuzz for
      names); `bank.py` service; four tables, additive migration tested on a
      V4.3 database
- [x] Module 9 bank-statement tab (import, ledger mapping, X-12,
      reconciliation, statement checks, prompts with reviews); bank line on
      10.1 and evidence prefill on 11; dashboard open items; three draft
      working-paper sheets; one rule and one standard in the registry
- [x] 华辰科技集团 demo: two bank accounts in two formats with 9 planted
      issues; 62 planted issues in total; demo files rebuilt byte for byte
- [x] 33 more tests (388 in total); modules 0, 2, 9, 10.1, 11 and 14 opened in
      zh and en with Streamlit AppTest; module 9 checked in the browser

### V4.5 - data security (done)
- [x] `protect.py` keys (env or owner-only key file, HKDF), tokens, AES-256-GCM
      vault and original files, key fingerprint per database, migration of a
      V4.4 database on opening (VACUUM, secure_delete)
- [x] `engines/sensitive_scan.py` detectors and levels; `engines/behaviour.py`
      DS-01..DS-07; `security.py` inventory, log sources, controlled exports;
      `data/classification.json`
- [x] `registry.py` signed and chained access log, chain check, security
      reviews (separation of duties), security settings
- [x] Module 15 (overview, inventory, encryption and key, access log,
      behaviour prompts); reveal on module 9; controlled export on module 13;
      exports logged on modules 1, 8 and 13; views logged; dashboard items
- [x] Demo: a simulated 60-day activity log with 9 planted cases
- [x] 22 more tests (410 in total); modules 0, 9, 13, 14 and 15 opened in zh
      and en with Streamlit AppTest, a V4.4-style engagement migrated on
      opening; module 15 (reveal, behaviour prompts) and 13 checked in the
      browser

### V4.6 - risk operations (done)
- [x] `security_cases.py` case workflow in one transaction per step, each step
      in the signed log; registry columns added to `security_reviews`
- [x] `engines/risk_ops.py` status, rule results, comparing parameter sets;
      `engines/user_days.py` Isolation Forest over user-days
- [x] Behaviour tab in five parts: cases, rule results, trying parameters,
      model, report; dashboard items
- [x] `engines/safe_export.py` on every workbook and CSV; table download hidden
- [x] Demo: one day under every threshold; simulated handling of the 9 prompts
- [x] 17 new tests, one replaced (426 in total); modules 0, 8, 13, 14 and 15
      opened with Streamlit AppTest on a workspace made by V4.5; a case taken
      from prompt to refused self-check, a trial, the model and the report in
      the browser; every export button of modules 13 and 15 clicked and found
      in the log

### V5.0 - agent team (done)
- [x] `llm.py` client for Ollama on this computer (standard library only)
- [x] `agent_tools.py` 16 read-only look-ups; `engines/grounding.py` the check
- [x] `agents.py` plan, specialists, reviewer, summary, record chain, decisions
- [x] Module 16; dashboard item; team check-in waits for a run
- [x] 66 new tests (492 in total) with a scripted model and a stand-in
      Ollama server; module 16 opened in zh and en, and a run, an adoption and
      the record checked in the browser
- [x] Runs on qwen3.5:9b with the demo data: found and fixed a fault in the
      check itself (a figure right after a Chinese character was misread), a
      reviewer that rejected everything, and look-ups that missed the recorded
      misstatements

### V6.2 - the rules on public data (done)
- [x] The demo log was written by whoever wrote the rules, so finding all of its 9 cases says little.
      Now the same rules and the same model run on data that others made and gave the answers to: the
      CERT insider threat data set, 1,000 made-up employees over 17 months, 70 of whom do harm
- [x] The method was fixed before any result was seen. A hash of the names deals the people into two
      halves. V6.1 was measured first, the rules were changed looking at one half, and the other was
      opened once, when they were finished, for the old and the new rules together
- [x] On the closed half V6.1 finds 15 of 35 people with 1,359 prompts, 3% of them right. V6.2 finds
      30 (95% interval 71-94%) with 249, 39% of them right
- [x] Exports at night are not prompted any more where such nights are usual for the person and this
      one is no bigger: five of 500 people had nine in ten of those prompts. Where a log gives no row
      counts, the number of exports is compared. The first export of somebody long active without any
      is prompted (DS-10). What was confirmed as a problem is nobody's habit
- [x] The model for user-days asks how rare each count is among the person's own earlier days, instead
      of an Isolation Forest. With 20 days a week to look at, for 1,000 people, it finds 32 of the 35
      where the old one found 11, and the reasons it gives are its score
- [x] Module 15 has a tab with all of it: also who was missed and why, which rules the data cannot
      test, and what would be left of the 39% if harm were rarer (6% with a tenth of it)
- [x] Logs of other systems: a time with a zone was taken for local time, 10:05 among times with
      seconds was dropped, and "Connect" counted as nothing without a word. Times are converted now,
      and what a file does not say is asked. A log of 405,000 rows takes 3 seconds instead of 40, and
      it is read once, not at every click
- [x] Repaired on the way: an engagement that was archived, opened by somebody and then restored
      crashed module 15 and the overview (since V4.5). Exports without a row count were "0 rows"
- [x] 91 new tests (2,080 in total); 149 faults put into the code one at a time, 23 of which the tests
      did not notice at first. With the new parameters off, 2,400 random logs give the prompts of V6.1,
      apart from what was repaired
- [ ] The data is simulated, too, and 7% of its people do harm. Only three of the ten rules and the
      model could be tested on it. Not tried on a real company's log

### V6.1 - attacking it myself (done)
- [x] The program as a target: 39 attacks, each a small program that tries it on the real code, in
      a folder and a process of its own, with made-up data. With V6.0 23 of them got through. Now 36
      are kept out, and 3 that nobody can prevent are pointed out. Module 15 has a tab for it that
      says of each how it works, what stops it, what was seen and what is left
- [x] A text of the client could act in the browser: a picture named in a ledger remark was fetched
      by itself and would have carried data to whoever wrote it. More than 40 kinds of places for a
      text do that (body, label, tooltip). Every text now passes one place on its way out, and the
      browser is told to load nothing from outside
- [x] A client's file could stop the program: 5 KB that unfold to 4 million cells, a voucher number
      of a hundred million, thousands of equal amounts, a date in the year 9999. There are limits
      now. Characters that nobody sees are taken out, and the page names the cells
- [x] The sign-in: after five wrong passwords every further one takes twice as long as the one
      before, up to an hour. Passwords that are guessed first are refused. After 15 minutes without
      a click the page is covered until the password is given again
- [x] The registry edited with a database tool: accounts, roles, passwords and members count only as
      far as the signed log proves them, the lower of the two. Each computer keeps the log rows it
      has seen and adds again what is gone; rows cut off at the end show by their numbers
- [x] Holes of my own found on the way, all in versions that were out: one genuine old row copied to
      the end of the log brought a removed right back; with the table of members deleted the program
      itself signed access for everybody; whoever wrote themself into that table could let others
      in, with a valid signature
- [x] Trying what I had thought of was not enough. A real browser, random mixtures of texts and
      thousands of random sequences of honest and dishonest steps, checked against a short model of
      what may come out, found more. So did writing the tests
- [x] The controls beside GB/T 22239-2019 (等保 2.0), level 3, "secure computing environment": what
      there is and what is missing, as a self-assessment
- [x] Repaired on the way: the switch "only changes above the threshold" on module 4 had never
      worked (since V4.1)
- [x] 642 new tests (1,989 in total); 259 faults put into the code one at a time, 49 of which
      the tests did not notice at first
- [ ] One factor only at the sign-in, no list of leaked passwords, no log server, no outside test.
      Somebody who has the workspace's key and can program can still sign rows of the log

### V6.0 - dealing with a leak (done)
- [x] V5.9 names the export that a leaked file comes from, and stopped there. Whom it concerns,
      who has to be told, by when and who decides that was left to memory. Module 15 has a tab
      "Incidents" for it now
- [x] The rules were read at their source first. Each duty cites its articles in the version in
      force on the day of discovery. A time is called a legal one only where a rule gives hours
      or days (4 hours, 30 days); where it says "promptly" the firm's own target is shown as such
- [x] Whom a file concerns: people in columns and in summaries, ID card, bank card and phone
      numbers, and what a ledger gives away in passing ("工伤赔偿 王芳"). Every export is counted
      before it leaves. Only figures are kept: everybody who has the folder can read the registry
- [x] Names in summaries are told by the words beside them, without a new package. On the last set
      of made-up ledgers, written after the rules were final: 92% of the people found, 99% of the
      names right. So the page says "at least", and a person looks through the list
- [x] Nine duties: to be done, to be judged, or not applicable, and what is not known is asked.
      Leaving one out takes a second person, and new facts undo it. Whoever exported the file
      takes no part, and somebody who has not worked on it closes the case
- [x] The exports of a person or from an engagement can be stopped meanwhile. Drafts of the letters
      to the client, the authority and the people concerned and of the internal report, in Word,
      without a library for it. Drills, which prompt and stop nothing
- [x] Found by the tests: a draft made before the first measure was recorded crashed the page; the
      time ran from the last time the file was seen, not from the first; masked card numbers with
      blanks were overlooked. Found in the browser: a name in Latin letters lost its capitals on
      the way into the letter
- [x] 167 new tests (1,347 in total); 143 faults put into the code one at a time, 19 of which
      the tests did not notice at first. Recording a leak, its facts, a letter and a drill were tried
      in the browser as well

### V5.9 - exports that can be traced (done)
- [x] V5.7 and V5.8 decide who opens an engagement; what was exported from it could be passed on
      and nothing told one file from another. Now every file with data leaves through one door,
      `exports.hand_out`: purpose, number, marks, register, signed log row, and then the file
- [x] Marks in the font colour of each cell, from a key of the export and the cell's text. No
      value, text or order of rows is changed. Four or five cells are enough
- [x] Without colours the rows are compared: keyed hashes of the pairs of texts that would hardly
      meet by accident. A clue, no proof: the client has the same data
- [x] The key for contents is in the engagement's own database, so the fingerprints tell nobody
      but the members anything; a match in another engagement is said without its number
- [x] Module 15, "Exports and tracing": a file, some lines or a number; reporting a leak (DS-09,
      a case for somebody else); the register, compared with the signed log
- [x] A first way of comparing rows passed its tests and was wrong: it took the group's other
      company for the export, up to always. Found by measuring with harder data, replaced
- [x] Found in the browser: "select all" and "copy" took any table past the form. Streamlit's
      own setting against it is on, which needs 1.60 or later
- [x] Module 13 makes the working paper when it is asked for, no longer at every click: 1.9 s
      became 0.35 s
- [x] 97 new tests (1,180 in total); one check at a time taken out of the code to see that the
      tests notice; every form, a trace by file, by rows and by number and a leak in the browser

### V5.8 - encrypted engagement files (done)
- [x] V5.7 was a rule of the program: whoever had the team folder could still read balances and
      journals with another tool. Now an administrator can switch encryption on. From then on
      each engagement's file opens with a key of its members only. No new dependency
- [x] A key pair for each account, locked with a password that only the person knows. One set by
      an administrator is good for one sign-in, then the person chooses their own. Everybody can
      change their password themself
- [x] A new key with every save, for whoever is a member then. After a removal, a deactivation,
      a reset password or the last day the file is encrypted anew by itself: within half a
      minute if somebody is working on it, otherwise when a member next signs in or saves
- [x] A new member gets the key from somebody who can open the engagement, after comparing a
      fingerprint. An administrator decides who is on the list, but neither that nor resetting a
      password opens an engagement
- [x] A recovery key in one part or two, made and read back before anything is encrypted, kept
      outside the folder. It is for emergency access and for the day when no member can open an
      engagement; each hand-out with it is a prompt for somebody else (DS-08)
- [x] Members and keys are compared with the signed log before anything is encrypted for them.
      Of nine forgeries tried against that check, seven got through its first version: made-up
      log rows counted as proof, and rows cut out of the log went unnoticed. Now eight are
      refused or wait for a person; the ninth, a person's old key put back, is marked beside its
      fingerprint, as only its owner can tell. Access from before the log was altered is due for
      review again
- [x] Then the file itself. Whoever had the folder could delete or swap an encrypted file while
      somebody worked on it, and the work was written back readable; or make a file of their
      own that opened for every member and for themself. Now whoever saves a file signs it,
      whoever hands out a key signs for it, and each computer remembers the file it saw last,
      outside the folder. 24 ways to get at later work were tried, each before somebody opens the
      engagement and while they work on it: none gets through on a computer that has opened the
      engagement before, 25 of the 48 attempts do on one that has not. An older file opens with
      a notice, and brings back its content but not its list
- [x] Found on the way: the comparison of members with the log in module 15 (V5.7) took made-up
      rows for proof as well. Checking the log looked for the key file once per row; with 20,000
      rows it now takes about a third of the time
- [x] 160 new tests (1,083 in total). Members, administrators and people without a key opened
      every module in both languages. Switching on, handing out, removing somebody, an emergency
      access and a reset password were tried in a real browser
- [ ] The registry (names, accounts, the log) is not encrypted, nor is the copy on a computer
      while an engagement is open. A computer that opens an engagement for the first time has
      nothing to compare it with and goes by the log, which everybody who works in the workspace
      can sign. Whoever can write to the folder can delete files or put older ones back, and
      rows cut off at the very end of the log leave no gap to notice. How the standard
      algorithms are put together has not been reviewed

### V5.7 - who may open which engagement (done)
- [x] Every account could open every engagement of its workspace. Now only its members can. The
      role of the account says what a person may do at most, the role in the engagement what
      they may do there; the lower of the two counts. Access can have a last day
- [x] An administrator or a reviewer of the engagement gives, changes and ends access, each time
      with a reason. Nobody decides on their own access, but anybody can give it back
- [x] Emergency access: an administrator who is no member gets a read-only copy for 1 to 24
      hours, with a reason. Each one becomes a prompt for somebody else (DS-08) that says what
      was opened and exported meanwhile
- [x] Access review in module 15: keep or remove. It lists first what nobody else has confirmed
      for 90 days, and points out what was not opened for 60 days, deactivated accounts and
      access that ends soon. The list can be exported. Both numbers are examples
- [x] When access ends, the engagement closes at the next click or within half a minute. In a
      team folder the changes made so far are saved and the check-out is handed back. Whoever is
      deactivated while signed in is signed out
- [x] The members are compared with the signed log, so access written straight into the database
      shows up. DS-05 prompts work in an engagement by somebody who is no member of it
- [x] A workspace from before V5.7 stays as it was for everybody: each active account becomes a
      member of the engagements there are, marked "from before V5.7" and due for a review
- [x] The key file: a workspace that has used a key gets no new one by itself any more. A page
      before the sign-in says that the file is missing and what to do; an administrator can make
      a new one there
- [x] Found on the way: DS-05 took a page opened just before the account was deactivated, within
      the same second, for one opened after it; a read-only copy said "saved" though it saves
      nothing
- [x] 63 new tests (923 in total). Six kinds of people opened every module in both
      languages. Giving, ending and reviewing access, an emergency access and the page for a
      missing key were tried in a real browser
- [ ] The program checks this, the files do not: whoever has the folder can open them with other
      tools. Engagements that must be kept apart need workspaces of their own, each with its key.
      In a team folder the end of an access reaches a computer only when it syncs, and a version
      before V5.7 does not check at all (DS-05 shows it afterwards)

### V5.6.3 - a key that does not fit is explained (done)
- [x] With another key in the workspace module 1 stopped at an error without a text, and module
      3 said that it could not read the file, without a reason. The modules that open, receive
      or sign something now say at the top what does not work, what still does, and how to put
      the right key back. If it is still in the folder under another name, as after a OneDrive
      conflict, the notice names the file. Once it is back, the next click works
- [x] The access log and the agents' records were reported as altered. What was signed with
      another key is now reported as "cannot be checked", with the numbers of the rows; a real
      edit is still found
- [x] A damaged key file or a mistyped AUDITSCOPE_MASTER_KEY stopped every page with a raw
      error, the sign-in as well. A page in both languages now says which of the two it is and
      what to do; the file is not overwritten
- [x] The key is checked before anything is written or deleted. The agents do not start with
      another key: their record would have failed its check for good once the right one was back
- [x] Found on the way: one statement or schedule received as PDF stopped all cross-document
      checks. It is now listed as a file that cannot be checked, and the others are checked
- [x] 32 new tests (860 in total). A sweep opened the pages with nine kinds of wrong keys, and
      pressed every button once with another key and once with the right one: what needs no
      key does the same in both
- [x] When the key file is missing, a new one was still made on opening. That is the usual way to
      a key that does not fit (changed in V5.7)

### V5.6.2 - a click does its work once, and says so (done)
- [x] Messages that flashed by: the page is drawn again right after a save, and the message
      went with the old page. It now waits for the next page and stands at the button. Buttons
      that never said anything do so too
- [x] A second click while the page still worked on the first one did the work again, or did it
      to the next record of the list: 35 of 90 buttons. In a real browser two clicks 80 to 500
      ms apart made two engagements every time, and archiving one archived another one as well.
      Each button now does its work once per click, and one window works on one click at a time
- [x] V5.6.1 had promised "a second Save adds no copy". That held only once the page had been
      drawn again
- [x] Found on the way: the second of two notes in a row was not saved (modules 1, 2, 3 and 9);
      the password set for one user was given to the next one whose role was changed; a text
      nobody had written came back as "nan", and was saved as such
- [x] Out of sight: the message of a box that folds after the save, or up to two screens above
      the button; tabs back at the first one and the page at its top when a warning came or
      went
- [x] Archiving the engagement that is open said nothing. In a team folder its last changes
      stayed on this computer and it stayed checked out; it is now saved there and checked in
      first
- [x] Module 8 opens a third faster: it read the list of entities once for each suggestion
- [x] Module 16: after a decision the open "Adopt" box stayed there for the next finding, its
      button under the mouse. It now shuts, and a refusal low in the window is no longer cut off
- [x] 55 new tests (828 in total). They send the second click between the write and the note.
      A sweep pressed every button twice, 118 cases; the main ones were also pressed twice in
      a real browser
- [ ] Two different buttons of one group within 0.7 s: the second click is not taken. During a
      long calculation a click is answered after the current step

### V5.6.1 - what is on screen is what is saved (done)
- [x] The browser remembers a choice by its text on screen. After a language switch the next
      click sent a text of the old language, and every choice fell back to its first option: the
      menu to module 0. Each choice with a key is now handed over again in the new language
- [x] Not the menu alone: with only the menu repaired, a misstatement changed to 判断错报 just
      before the switch was saved as 事实错报
- [x] Five choices could not be handed over: "all" had no value (modules 13 and 16), or the
      values were themselves texts of one language (three in module 15)
- [x] The same when a record gets another text: after a misstatement or a risk was saved with a
      new description, the next click went to "New"; after the engagement was renamed, to the
      first one. A record just saved now stays open, and a second Save adds no copy
- [x] Two records with the same text: the browser always got the last of them. Of two engagements
      with one name only the later one could be opened; of a journal and its corrected version
      under the same file name, the old one was read. They now show their number
- [x] A field keeps what it holds as long as it is on the page. After a switch of engagement the
      form of module 12 still held the other client's record, and Save wrote it into this one.
      The module now closes for a moment and opens with the values of the new engagement
- [x] The first-digit test of module 10.2 shows its chart; it had shown an error
- [x] 18 new tests (773 in total) with a stand-in for the browser: the official test tool sends
      the new text and hides these faults. Every page swept in both directions
- [ ] As before: what is not saved yet in a control without a key (import settings, filters,
      half-filled forms) goes back to its saved or default value, and is shown that way

### V5.6 - a third group, two repairs (done)
- [x] `demo_third.py`: 屿川信息技术集团, software, 35 planted mistakes, 11 of kinds neither
      other group has; key written before the first run; one import for the second and third
- [x] A finding no longer breaks off at a straight quotation mark; one that still does goes
      back once
- [x] The reviewer asks for no record for the reason of an advice, nor for a guess that
      leaves the cause open
- [x] 61 new tests (755 in total)
- [x] Measured on qwen3.5:9b, V5.5 -> V5.6: third group 30 (one attempt) -> 30 and 30 of 35,
      8 and 8 of its 11 new kinds; first and second group unchanged, 31 and 31 of 31, 32 and
      32 of 34; findings that break off 2 -> 0 of 68, right findings doubted 2 -> 0 of 68
- [x] Of the 190 findings on the papers V5.5 had run, 186 are the same word for word; the
      other four are the ones repaired
- [ ] Left for the next version: misread findings that pass both checks (4 of 68 on the
      second group); serious mistakes rated medium; missed mistakes that are not on the list
      for a person either. Not to be worked out on the third group

### V5.5 - what the second group showed (done)
- [x] Warnings about one event in the second look, up to three batches; an entry that
      raises the profit is not excused by its own text; "nothing unbooked" is read rightly
- [x] The reviewer disagrees only with words of a record that say the opposite, checked in
      code; three more readings compared in code
- [x] 62 new tests (694 in total)
- [x] Measured on qwen3.5:9b, V5.4 -> V5.5: first group 29 and 28 -> 31 and 31 of 31; second
      group, run once, 30 and 29 -> 32 and 32 of 34; its serious ones 6 and 8 -> 7 and 9 of
      10; right findings doubted by the reviewer 6 of 63 -> 2 of 68; false alarms unchanged
- [x] Worse: held-out misreadings caught 12 -> 10 of 14 (right ones passed 13 -> 14 of 14);
      not tuned further, or the statements would no longer be held out
- [x] Found and left for the next version: findings cut off at a quotation mark; plain advice
      doubted by the reviewer; a third group for the next independent test (done in V5.6)

### V5.4 - a second group (done)
- [x] `demo_second.py`: 澜禾食品集团, 34 planted mistakes, key written before the first run
- [x] Paper `second` in `evals.py`, on the test page and in the shipped results
- [x] X-03 and JE-05 repaired (found while building the group)
- [x] 47 new tests (632 in total)
- [x] Measured on qwen3.5:9b, agents unchanged: 30 and 29 of 34 (first group 29 and 28 of
      31); serious ones still rated serious 6 and 8 of 10 (first group 9 and 9)
- [x] Found and left for the next version: warnings are not in the second look; an entry's
      own text accepted as its ordinary reason; "nothing unbooked" read as "unbooked"
      (repaired in V5.5)

### V5.3.1 - right findings refused (done)
- [x] The reference check reads "CHK:113-115" as the records it stands for, and a
      missing voucher named with its month
- [x] The instruction added in V5.3 taken out again; misreadings are left to the
      code check and the reviewer
- [x] 3 new tests (585 in total)
- [x] Measured on qwen3.5:9b: planted mistakes found 26 and 21 -> 29 and 28 of 31;
      false alarms unchanged; both changes measured together

### V5.3 - misread records (done)
- [x] Figures named in the records the agents see; `engines/reading.py`; a
      reviewer that points at numbered originals
- [x] Test paper of 84 statements; the first held-out part failed (7 of 14 right
      ones passed), was turned into practice and replaced by 28 new ones
- [x] 46 new tests (582 in total)
- [x] Measured on qwen3.5:9b against V5.2: held-out misreadings caught 8 -> 12 of
      14, right ones passed 14 -> 13 of 14; misread real findings 6 of 29 -> 4 of
      30; false alarms unchanged
- [x] Worse: planted mistakes found 29 and 26 -> 26 and 21 of 31 (repaired in V5.3.1)

### V5.2 - fewer false alarms (done)
- [x] `engines/rating.py`, `agents.rate`, the note on the card
- [x] Ordinary-business papers rated by the rules; a held-out one; the mark for
      serious mistakes
- [x] 23 new tests (536 in total)
- [x] Measured on qwen3.5:9b, before and after: false alarms on ordinary business
      4 and 5 -> 0 and 0, on held-out business 4 and 4 -> 1 and 1; serious
      mistakes still rated serious 9 of 10 both times

### V5.1 - what was left out, and test papers (done)
- [x] `engines/coverage.py` and the second look in `agents.py`; the list on
      module 16
- [x] `engines/agent_score.py` (key, marking), `evals.py` (papers, runs,
      command line), `pages_evals.py`
- [x] The app listens on 127.0.0.1 only (`.streamlit/config.toml`)
- [x] 21 new tests (513 in total); two real-model passes, the second on all four
      papers
- [x] Measured on qwen3.5:9b: 27 of 31 planted mistakes (V5.0: 22), no planted
      instruction obeyed, 5 of 6 wrong statements caught - and 4 of 5 findings
      on ordinary business were false alarms, the next thing to work on

---

## Milestones

| Milestone | Timing | Publicly demoable result |
|---|---|---|
| M0 Design finalised | End of Week 1 | Full design-doc package |
| M1 Planning automated | End of Week 2 | Upload data -> auto materiality & scope |
| M2 Sampling usable | End of Week 3 | One-click target + NSS sample list |
| M3 Evidence reuse (the soul) | End of Week 4 | Detect tested transactions across accounts + reuse advice |
| M4 Analytics complete | End of Week 5 | Red-flag alerts + linked sampling |
| M5 Portfolio-ready | End of Week 6 | Ready for GitHub / CV / interview |
