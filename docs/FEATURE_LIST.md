# AuditScope - Feature List (V1 / V2 / V3 / V4)

Delivered as three product iterations rather than one big system.

---

## Version 1 - MVP (2-3 weeks)
Goal: get the core logic working, put it on GitHub, put it on the CV.

| # | Feature | Module | Status |
|---|---|---|---|
| 1 | Upload simulated group data (4 CSV types) | M1 | done |
| 2 | Compute PM / TE / SAD (versioned) | M2 | done |
| 3 | Component scope decision (with rationale) | M3 | done |
| 4 | Account scope decision (with rationale) | M4 | done |
| 5 | Generate target samples + NSS samples | M5 | done |
| 6 | Unique transaction ID (exact-match hash) | M6 | done |
| 7 | Record tested / not tested | M7 | planned (Week 4) |
| 8 | Evidence reuse: reusable / partial / not (assertion coverage) | M7 | planned (Week 4) |
| 9 | Lite dashboard (key metrics) | M9 | done (page 8; full dashboard in V3.9) |

Tech stack: `Python . Pandas . SQLite . Streamlit . GitHub`

---

## Version 2 - Red-Flag Analytics (4-6 weeks)
Goal: make it look more like audit analytics / data assurance.

| # | Feature | Module |
|---|---|---|
| 1 | Duplicate contract number alert | M8 |
| 2 | Duplicate bank reference alert | M8 |
| 3 | Duplicate invoice number alert | M8 |
| 4 | Same counterparty + same amount high frequency alert | M8 |
| 5 | High amount missing contract number alert | M8 |
| 6 | Revenue without matching bank receipt alert | M8 |
| 7 | Month-end / year-end revenue concentration alert | M8 |
| 8 | Bank / customer / supplier concentration analysis | M8 |
| 9 | Red-flag -> high-score transaction auto-enters target | M5 x M8 |

New tables: `alerts`, `reference_links`, `counterparty_exposure`

One-line pitch: *"I designed a red-flag alert engine based on audit trail
references and transaction patterns."*

---

## Version 3 - Full Product (long-term portfolio project)
Goal: behave like a real product.

| # | Feature |
|---|---|
| 1 | User login - **done (V3.7)** |
| 2 | Multi-engagement management - **done (V3.7)** |
| 3 | Multi-version materiality revision (full UI) - **done (V3.10)** |
| 4 | Sampling history - **done (V3.4)** |
| 5 | Auto re-scope after audit adjustments - **done (V3.5)** |
| 6 | AI-generated audit memo |
| 7 | Export Excel working paper - **done (V3.2)** |
| 8 | Dashboard summary (full) - **done (V3.9)** |
| 9 | ML anomaly detection - **done (V3.8)** |
| 10 | Role-based access control - **done (V3.7)** |
| 11 | Fuzzy transaction match - **done (V3.3)** |
| + | Alert review / clearance workflow - **done (V3.1)** |
| + | Statistical sampling (MUS) - **done (V3.6)** |
| + | Team sharing through a OneDrive folder (check-out / check-in) - **done (V3.11)** |

Upgraded stack: `React/Next.js . FastAPI . PostgreSQL . Pandas . scikit-learn .
Plotly/Power BI . Docker . Render/Railway/AWS`

> Recommendation: get the V1 Streamlit version solid first, then upgrade
> incrementally - don't jump to the production architecture up front.

---

## Version 4 - PRC group audit (CSA / CAS), in phases
Goal: start from the client's own trial balances, as a PRC CPA team receives
them, instead of CSVs prepared in the database's shape. Review, mapping to the
standards and the full done / not-done list: [`CN_REFACTOR_REVIEW.md`](CN_REFACTOR_REVIEW.md).

### P0 - core financial data processing (V4.0, done)

| # | Feature | Module | Status |
|---|---|---|---|
| 1 | Engagement created without any CSV; profile (entity type, listing, first / recurring, acceptance, independence) | 1 | done |
| 2 | Original files kept with SHA-256; duplicate uploads reported; missing-document list | 1 | done |
| 3 | xlsx / xls / csv (GBK), multi-row Chinese headers, merged cells, hidden rows, formulas | 1 | done |
| 4 | 20 fields recognised with confidence; manual field mapping | 1 | done |
| 5 | Units (元 - 亿元), debit/credit directions (two columns, direction column, signed column) | 1 | done |
| 6 | Multi-level accounts without double counting | 1-2 | done |
| 7 | Standardised trial balance traceable to file / sheet / row | 1-2 | done |
| 8 | Checks TB-01..TB-14 with five statuses; follow-ups | 2 | done |
| 9 | Mapping to the CAS chart of accounts: suggestions only, auditor confirms | 2 | done |
| 10 | Statement-line mapping (财会〔2019〕6号), reclassification of opposite balances, R&D presentation | 2 | done |
| 11 | Group structure; no 50% rule; legal entities separate from audit components | 1 | done |
| 12 | Pre-elimination aggregate by entity / component / segment; FX not translated flagged | 3 | done |
| 13 | Data versions, version diff, impact on materiality / scope / samples | 2 | done |
| 14 | Materiality benchmark from the trial balances, with its source | 5 | done |
| 15 | Scoping inputs written from the trial balances | 3 -> 7 | done |
| 16 | Standards registry (CN profile) with rule basis and tests | 14 | done |
| 17 | 华辰科技集团 demo: 12 client files, 22 planted issues, each with an expected result and a test | 1 | done |
| 18 | 14-module CSA workflow navigation; zh / en, default zh | all | done |
| 19 | Working paper: data versions, TB checks, mappings, aggregate sheets | 13 | done |

### P1 - core group audit work (V4.1, done)

| # | Feature | Module | Status |
|---|---|---|---|
| 1 | Preliminary analytical review: group and entity comparisons, ratios, structure, unusual relationships, what cannot be computed and why; follow-ups linked to risks | 4 | done |
| 2 | Risk assessment: understanding of the entity (8 topics), prompts the auditor accepts or dismisses with a reason, risk register (two levels, assertions, inherent / control risk, significant and fraud risks), CSA 1141 presumptions; ratings fed to scoping and sampling | 6 | done |
| 3 | CSA 1401 significant components: financial significance and significant risk judged separately with reasons, type of work, component materiality below group PM, versioned decisions, coverage as an indicator, component auditors; 15% pointer and 15% / 5% line suggestion kept as example parameters | 7 | done |
| 4 | Client request list (PBC): suggestions with a reason, manual items, status and follow-up log, linked files, Chinese / bilingual Excel | 8 | done |
| 5 | Journal import (序时账): field recognition, voucher carry-down, file rows kept, versions; J-01..J-07 and reconciliation to TB movements (X-02) | 9 | done |
| 6 | Cross-document checks X-01, X-03..X-06 with follow-ups and an intercompany pair table (X-07..X-10 in V4.2) | 2 | done |
| 7 | Populations defined and reconciled before sampling; exclusions recorded; specific items vs statistical / non-statistical sampling labelled (CSA 1314) | 10.1 | done |
| 8 | Journal-entry testing JE-01..JE-13 by voucher; rules lacking fields shown as not run; reviewed outcomes kept across re-runs (JE-14 in V4.3) | 10.2 | done |
| 9 | Misstatements (CSA 1251): AJE / RJE / DIS, effects, net vs gross, disclosure items evaluated separately, review by someone else, adjusted TB beside the client TB | 12 | done |
| 10 | Foreign-currency translation (CAS 19) with rates and their source; translated entities included in aggregate, benchmarks and scope | 3 | done |
| 11 | Dashboard planning and fieldwork metrics and open items | 0 | done |
| 12 | Working paper: 16 draft sheets (analytics, risks, scope, component materiality, PBC, journals, populations, JE testing, AJE / RJE, SUM, adjusted TB, open items) | 13 | done |
| 13 | Chinese text for the bodies of the V3 pages, setup and sign-in (language switch before sign-in), dashboard stages and open items; stored values unchanged | all | done (engine-generated V3 texts such as red-flag descriptions stay English: P2) |

### P2, part 1 - the client's consolidation, checked (V4.2, done)
The system checks the consolidation the client prepared; it does not prepare one.

| # | Feature | Module | Status |
|---|---|---|---|
| 1 | Read the client's consolidation workpaper: two-row headers (adjustment / elimination debit and credit), company columns by full name, short name or 母公司, units, total and signature rows skipped; column roles editable | 3 | done |
| 2 | Read adjustment and elimination entries (number, type, description and companies carried down from the first row) and intercompany transaction and balance details; two new document types | 3 | done |
| 3 | X-07 company columns vs each company's current TB (translated with the auditor's rates), naming an older TB version that agrees | 3 | done |
| 4 | X-08 workpaper arithmetic and balance, naming the unbalanced company column | 3 | done |
| 5 | X-09 entries balance and agree to the workpaper's adjustment and elimination columns | 3 | done |
| 6 | X-10 reference eliminations from the client's own data vs the client's entries: investment vs equity, NCI and NCI profit, intercompany balances per side, intercompany sales, unrealised profit in inventory; insufficient data stated | 3 | done |
| 7 | X-04 uses the intercompany balance detail when a TB has no counterparty | 2 | done |
| 8 | Six layers kept apart: as received, after corrected audit adjustments, pre-elimination sum, consolidation adjustments, eliminations, recomputed consolidated figures vs the client's | 3 | done |
| 9 | Versions per import; stale results flagged after new TBs, rates or misstatements; re-run | 3 | done |
| 10 | Dashboard open items routed to module 3; working-paper sheets 合并抵销分析 and 合并六层数据 | 0, 13 | done |
| 11 | Demo: workpaper, 9 entries, intercompany details; 9 planted consolidation issues, each with a test; demo files rebuilt byte for byte | 1, 3 | done |

### V4.3 - leading digits and e-invoices (done)
Two analyses now common in practice. Method after Nigrini, *Forensic
Analytics* (2nd ed.); benford_py (BSD-3) used as a reference, the test
implemented from the formulas. cninvoice (MIT) also reads 数电票 but was not
added as a dependency: the standard-library XML reader needs no OCR models.

| # | Feature | Module | Status |
|---|---|---|---|
| 1 | Leading-digit test (Benford's law) per account and side: first and first-two digits, per-digit z with continuity correction, MAD vs Nigrini's ranges and the MAD noise alone gives at that size; no conformity call when there are too few amounts | 10.2 | done |
| 2 | JE-14: flags only the lines in the magnitude holding the excess (e.g. 49,000 to 49,999.99); default z >= 3.5 (simulated: about 4% of conforming populations show a chance spike, 18% at 3.0) | 10.2 | done |
| 3 | Chart (actual share, spike in a second colour, expected line), per-digit table and the lines behind each spike | 10.2 | done |
| 4 | 数电票 XML / ZIP reader: element names with or without a namespace (published samples, not an official schema), full-width digits, red-letter invoices, items; DOCTYPE / entity declarations refused; size limits; PDF / OFD listed with the reason | 9 | done |
| 5 | Import: output / input by tax ID then name, other companies' invoices refused, duplicates skipped; new document type, module 1 takes ZIP / XML | 1, 9 | done |
| 6 | X-11 every revenue voucher vs the output invoices, five matching steps stated per pair: cut-off, revenue without invoice, invoice without revenue (with a possible advance-receipt line), reversal without red invoice, amount, buyer, red invoice with revenue not reversed | 9 | done |
| 7 | X-11 saved with the cross-document checks and follow-ups; re-run on a new journal and with the cross-document checks; stale flag | 2, 9 | done |
| 8 | Samples show their voucher's X-11 outcome; module 11 prefills the invoice as evidence and an exception when it does not agree | 10.1, 11 | done |
| 9 | Dashboard open items routed to module 9; working-paper sheets 首位数字检验 and 收入与发票核对 | 0, 13 | done |
| 10 | Demo: 1,059 expense claims (19 just under a 50,000 limit, closing balances unchanged); 38 simulated output invoices marked as demo data with fictional tax IDs, 7 planted differences; 8 more expected results (53 in total); files rebuilt byte for byte | 1, 9, 10.2 | done |
| 11 | V4.2 database migration (einvoices table) | - | done |

### V4.4 - bank statements (done)
Bank statements read from the online-banking export or the CICPA bank-data
XML (T/CICPA 0104—2023), checked on their own and matched line by line to the
journal. Prompts follow the fund-flow review in CSRC 发行类第5号 5-15.
RapidFuzz (MIT) compares counterparty names; Splink was not used: record
linkage with training is out of proportion for one company's statements.

| # | Feature | Module | Status |
|---|---|---|---|
| 1 | Excel / CSV reader: header and fields recognised (debit / credit or one amount with a direction flag, balance, counterparty, serial...), account, holder, bank, currency and dates read from above the header; totals and zero rows excluded; reversals; statements printed newest first reordered | 9 | done |
| 2 | CICPA XML reader (Bank_Transaction, with or without the namespace prefix); DOCTYPE / entity declarations refused; 50 MB limit | 9 | done |
| 3 | One statement per account; overlapping older statements replaced; new document type 银行流水 on module 1 | 1, 9 | done |
| 4 | Bank account -> 银行存款 ledger account suggested (last four digits, bank name), confirmed or changed with a reason, X-12 re-run; account numbers shown as the last four digits | 9 | done |
| 5 | B-01 balance continuity (where and how much is missing), B-02 period covered (opening balance implied by the first line vs the books), B-03 duplicate serials, B-04 counterparty details | 9 | done |
| 6 | X-12 every bank line vs the journal: timing items, booked after the period, in the books only, in the statement only, wrong bank account (across one company's accounts), third-party receipts, payee differs; a book entry equal to a balance break is a missing statement row | 9 | done |
| 7 | Closing balance vs the TB (agrees / timing only / with book errors / unexplained); draft bank reconciliation with wrong-account items on their own line; credit balance and ledger accounts with no statement flagged; foreign-currency accounts not matched to RMB books | 9 | done |
| 8 | BF-01 individuals, BF-02 same amount in and out within 7 days, BF-03 counterparty in neither the books nor the group (example thresholds); reviews kept across re-runs | 9 | done |
| 9 | Saved with the cross-document checks and follow-ups; re-run on import, remap, new journal and with the cross-document checks; stale flag | 2, 9 | done |
| 10 | Samples from a cash population show their voucher's bank line; module 11 prefills the statement as evidence, the serial number and an exception when it does not agree | 10.1, 11 | done |
| 11 | Dashboard open items and open prompts routed to module 9; working-paper sheets 银行流水核对, 银行存款余额调节表 and 资金流水提示 (account numbers masked) | 0, 13 | done |
| 12 | Demo: the sales company's 中国银行 export (Excel) and 建设银行 CICPA XML; five receipts booked to the wrong account, a deleted statement row, a third-party receipt, a payment to an individual, an unbooked receipt, money in and out, a year-end outstanding payment; 9 more expected results (62 in total); files rebuilt byte for byte | 1, 9 | done |
| 13 | V4.3 database migration (four bank tables) | - | done |

### V4.5 - data security (done)
The data the system holds is protected and its use watched, as a data
security team would ask of any internal tool. Uses the `cryptography`
package (Apache-2.0 / BSD) for AES-256-GCM and HKDF. Levels are examples set
following the approach of GB/T 43697-2024, not legal advice.

| # | Feature | Module | Status |
|---|---|---|---|
| 1 | Master key from AUDITSCOPE_MASTER_KEY or an owner-only key file; three keys derived (tokens, encryption, log); fingerprint stored per database, another key refused; key copied when a workspace is published to a team folder | 15 | done |
| 2 | Account and certificate numbers tokenised on import (HMAC, last four kept; same number, same token); numbers encrypted in a vault (AES-256-GCM); original files encrypted; look-ups accept the number or its token | 9, 15 | done |
| 3 | Migration of a database written before V4.5 on first opening: tokens, review keys rewritten, files encrypted, VACUUM with secure_delete; logged | - | done |
| 4 | Reveal a full number: Reviewer / Admin, a reason, written to the access log before it is decrypted; on module 15 and the bank tab of module 9 | 9, 15 | done |
| 5 | Sensitive-data inventory: every column sampled; ID numbers (check digit, date), cards (Luhn), accounts, mobile, e-mail, social credit codes, names; level, basis, protection, masked examples; false positives from ledger names and serial numbers handled; keep personal data with a reason or mark it to fix; export | 15 | done |
| 6 | Access log extended (views, exports with rows and limit, reveals, settings, reviews); every row signed (HMAC) and chained; chain check locates edits, deletions and unsigned rows; rows from before V4.5 counted | 14, 15 | done |
| 7 | DS-01..DS-07 behaviour prompts with coverage (what each rule could see); reviews by someone other than the subject, reasons to clear or escalate; parameters, row limit and time zone set by an Admin | 15 | done |
| 8 | Another system's log (CSV / Excel): columns and event names recognised (Chinese and English), mapping editable - the user-access review of IT general controls | 15 | done |
| 9 | Controlled detail export on module 13: journal lines or bank transactions, masked, refused above the row limit, rows logged; other exports logged | 8, 13 | done |
| 10 | Dashboard open items for reviewers: plaintext left, a broken log, open prompts | 0 | done |
| 11 | Demo: a simulated 60-day log of 8 fictional users (2,639 events) with 9 planted cases, exactly 9 prompts | 15 | done |

### V4.6 - risk operations (done)
The prompts of V4.5 run as an operation: who deals with what by when, what
came of it, whether the rules are any good, and what they miss.

| # | Feature | Module | Status |
|---|---|---|---|
| 1 | Cases: owner, deadline in working days by severity, outcome (false alarm / explained / confirmed), action with owner and date, check by someone else, reopen; overdue marks; the subject can do none of the steps | 15 | done |
| 2 | Case history from the signed access log; snapshot of the prompt kept when parameters change; new activity after a decision brings the case back | 15 | done |
| 3 | Rule results: outcomes, false-alarm and confirmed rate (from 5 decided cases), median time to decide, on time | 15 | done |
| 4 | Trying parameters on the log before saving: prompts gained and lost, false alarms removed, confirmed problems missed; one parameter over a range | 15 | done |
| 5 | Unusual user-days against the person's own usual day, with reasons (by an Isolation Forest until V6.1); filed as a case by a reviewer | 15 | done |
| 6 | Report for a period (Excel, 7 sheets) and a paragraph to paste; position at the end rebuilt from the times of the steps | 15 | done |
| 7 | Dashboard: cases to deal with, overdue, assigned to you; actions not closed | 0 | done |
| 8 | Text stays text in every exported workbook and CSV (formula injection); the unlogged table download of Streamlit hidden | all | done |
| 9 | V4.5 registries extended on opening, their reviews kept | - | done |
| 10 | Demo: a day under every threshold (2,673 events in total) and simulated handling of the 9 prompts, never stored | 15 | done |

### V5.0 - agent team (done)
Agents over the results of modules 1-12, on a model that runs on this computer.

| # | Feature | Module | Status |
|---|---|---|---|
| 1 | Coordinator, five specialists (data, risk, journal, cash, consolidation), reviewer; areas with open items cannot be left out | 16 | done |
| 2 | 16 read-only look-ups, 3 to 5 per specialist, paged, account numbers masked; calls outside its own tools refused and recorded | 16 | done |
| 3 | Check in code of figures, dates, voucher numbers, identifiers, references and companies; one correction; failed findings shown, not adoptable | 16 | done |
| 4 | Reviewer compares each statement with the evidence; verdict derived in code; possible ordinary explanation | 16 | done |
| 5 | A person adopts (note, risk to assess, client request) or rejects with a reason | 16, 6, 8 | done |
| 6 | Local only: loopback address, no proxy, cloud models refused; memory released after a run | 16 | done |
| 7 | Runs in the background, stops at once; a closed app's run is marked interrupted; a team check-in waits for it | 16 | done |
| 8 | Every step recorded in full, signed and chained; start and end in the access log | 16, 14 | done |
| 9 | Dashboard: findings waiting for a decision | 0 | done |

### V5.1 - what was left out, and test papers (done)

| # | Feature | Module | Status |
|---|---|---|---|
| 1 | Failed checks and flags compared with the findings in code: cited and named, or not covered | 16 | done |
| 2 | Second look: up to six uncovered matters back to the agent once; its findings pass the same check and reviewer | 16 | done |
| 3 | List of what no finding covers, with the agent's reason, which does not close it | 16 | done |
| 4 | Four test papers on temporary copies of simulated data: 31 planted mistakes, ordinary business, planted instructions, 12 statements for the reviewer | 16 | done |
| 5 | Marks in code, first look beside second; case by case; findings outside the key listed for a person | 16 | done |
| 6 | Up to three attempts with changed seeds; two tests compared; results marked again when the key changes | 16 | done |
| 7 | Command line (`evals.py`) and a shipped result | - | done |
| 8 | The app listens on this computer only | - | done |

### V5.2 - fewer false alarms (done)

| # | Feature | Module | Status |
|---|---|---|---|
| 1 | "Possible misstatement" and "High" bounded by the cited records, in code; only ever lowered | 16 | done |
| 2 | Ordinary reason quoted from the record, looked up in code: "needs documents"; not for revenue, controls or unbooked items | 16 | done |
| 3 | The card shows what the agent wrote and why it was lowered | 16 | done |
| 4 | Ordinary-business papers rated by the rules themselves; a second, held-out paper | 16 | done |
| 5 | Serious planted mistakes still rated serious, as a mark | 16 | done |

### V5.3 - misread records (done)

| # | Feature | Module | Status |
|---|---|---|---|
| 1 | Records given to the agents name each figure: difference, reference amount, effect on profit | 16 | done |
| 2 | Code check of readings: what a figure is, "from A to B", states the record does not have, who paid whom | 16 | done |
| 3 | Reviewer compares every statement and points at the originals | 16 | done |
| 4 | Test paper of 84 statements, 28 of them held out | 16 | done |
| 5 | V5.3.1: ranges of records ("CHK:113-115") and missing vouchers named by month pass the check | 16 | done |

### V5.4 - a second group (done)

| # | Feature | Module | Status |
|---|---|---|---|
| 1 | A second simulated group in another trade with 34 planted mistakes, 6 of a new kind; the key written before the agents ran on it | 16 | done |
| 2 | Its own marks, case list and comparison on the test page | 16 | done |
| 3 | X-03 compares payables and other credit accounts on the credit side | 2 | done |
| 4 | JE-05 no longer flags a company from 无锡 | 10.2 | done |

### V5.5 - what the second group showed (done)

| # | Feature | Module | Status |
|---|---|---|---|
| 1 | Warnings about one voucher, invoice or payment are compared with the findings too; up to three rounds of six | 16 | done |
| 2 | An entry that raises the profit is not lowered because of its own description | 16 | done |
| 3 | "Nothing unbooked" no longer refused; a figure given to another account or company, money in and out the wrong way round, and a new balance called an increase, are | 16 | done |
| 4 | The reviewer disagrees only with words of a record that say otherwise, looked up in code | 16 | done |

### V5.6 - a third group, two repairs (done)

| # | Feature | Module | Status |
|---|---|---|---|
| 1 | A third simulated group, in software, with 35 planted mistakes, 11 of kinds neither other group has; the agents were finished before any result on it was known | 16 | done |
| 2 | Findings no longer break off at a straight quotation mark | 16 | done |
| 3 | The reviewer asks for no record for the reason of an advice, nor for a guess that leaves the cause open | 16 | done |
| 4 | V5.6.1: what is on screen is what is saved: after a switch of language or engagement, after saving, and with two records of the same name | all | done |
| 5 | V5.6.1: the first-digit test shows its chart | 10.2 | done |
| 6 | V5.6.2: a click does its work once and says so: a second click adds no copy and leaves the next record alone; the confirmation stays in sight, and so does the place on the page | all | done |
| 7 | V5.6.2: each of several notes in a row is saved; what nobody wrote is an empty field, not "nan" | all | done |
| 8 | V5.6.3: a key that does not fit is explained: what does not work, what still does, how to put the right one back; what another key signed is reported as "cannot be checked", not as altered | 0, 1, 2, 3, 9, 15, 16 | done |
| 9 | V5.6.3: a statement or schedule received as PDF no longer stops the cross-document checks | 2 | done |

### V5.7 - who may open which engagement (done)

| # | Feature | Module | Status |
|---|---|---|---|
| 1 | An engagement opens for its members only; the role there and the role of the account, the lower counts; an optional last day | all | done |
| 2 | Members added, changed and removed by an administrator or a reviewer of the engagement, with a reason, never by the person themself | 14 | done |
| 3 | Emergency access for an administrator: read-only, 1 to 24 hours, with a reason, prompted as DS-08 | 14, 15 | done |
| 4 | Periodic review: due after 90 days, unused for 60, deactivated accounts, access that ends soon; keep or remove; list to export | 15 | done |
| 5 | An engagement closes by itself when the access ends; work in a team folder is saved and handed back first | all | done |
| 6 | Members compared with the signed log; DS-05 for work by somebody who is no member | 0, 15 | done |
| 7 | A missing key file is reported before the sign-in and not replaced unasked | - | done |

### V5.8 - encrypted engagement files (done)

| # | Feature | Module | Status |
|---|---|---|---|
| 1 | Team folder: each engagement's file opens with a key of its members only, whatever tool is used; a new key with every save | all | done |
| 2 | A key pair for each account, locked with a password that only the person knows; changing one's own password | sign-in, 14 | done |
| 3 | Whoever is removed, deactivated or past their last day cannot open the next save; the program makes it by itself | all | done |
| 4 | Handing out the key to a new member or after a reset password, by somebody who can open the engagement, after comparing a fingerprint | 14 | done |
| 5 | Recovery key in one or two parts, kept outside the folder; for emergency access and for the day when no member can open an engagement (DS-08); replacing it | 14, 15 | done |
| 6 | Keys and members that have no valid signed row in the log are named; nothing is encrypted for them or handed to them. If the log was altered, earlier access is due for review and counts again once somebody else has kept it; earlier keys are marked | 14, 15 | done |
| 7 | A readable copy of an encrypted conflict copy, for the members | 14 | done |
| 8 | Each file is numbered and signed by the member who saved it, each hand-out by whoever made it. A computer remembers the file it saw last: one that no member has saved is not opened, nor a readable one in the place of an encrypted one; an older one opens with a notice and brings back its content, not its list | all | done |

### V5.9 - exports that can be traced (done)

| # | Feature | Module | Status |
|---|---|---|---|
| 1 | One way out for every file with data: what it is for is asked, the export is entered in a register and the signed log, and only then there is a file | 8, 13, 14, 15 | done |
| 2 | A number in the file name, at the foot of each page and on a sheet with who, when and what for; a file for the client or an inspector names nobody | 8, 13, 14, 15 | done |
| 3 | A mark out of sight in the font colour of every cell of a workbook; no value, text or order of rows is changed | 8, 13, 14, 15 | done |
| 4 | Tracing a file that was found, some lines of text or a number: by the file itself, by its marks (four or five cells are enough), or without colours by its rows, as a clue. The client's own file is recognised as such | 15 | done |
| 5 | Contents are compared with a key from the engagement's own database: whoever is no member cannot try out guesses, and learns only that there is a match | 15 | done |
| 6 | Reporting a leak: a case for somebody other than the person who exported the file (DS-09) | 0, 15 | done |
| 7 | Tables on the pages can be neither downloaded nor copied: that went past the form, the register and the marks (Streamlit 1.60 or later) | all | done |
| 8 | The register is compared with the signed log; entries that were changed, deleted or lost in syncing are named | 0, 15 | done |

### V6.0 - dealing with a leak (done)

| # | Feature | Module | Status |
|---|---|---|---|
| 1 | How many people an export or a found file concerns, from its columns and its summaries, with ID card and card numbers, illness and pay; figures only are kept, never a name | 8, 13, 14, 15 | done |
| 2 | An incident for each leak: who deals with it, what is known, and nine duties, each with its articles in the version of the day and a time; legal times are kept apart from the firm's own target | 15 | done |
| 3 | A duty is left out with a reason and a second person's consent, which new facts undo; the case is closed by somebody who has not worked on it; whoever exported the file takes no part | 15 | done |
| 4 | The exports of a person or from an engagement are stopped until somebody releases them | 8, 13, 14, 15 | done |
| 5 | Drafts in Word: letter to the client with the list of the people, report to the authority, letter to the individuals, internal report. What the program does not know is yellow. Each has an export number | 15 | done |
| 6 | Drills: the same steps, but no prompt and nothing is really stopped | 15 | done |
| 7 | Open incidents and overdue duties on the overview and in the operations report; every step is compared with the signed log | 0, 15 | done |

### V6.1 - attacking it myself (done)

| # | Feature | Module | Status |
|---|---|---|---|
| 1 | 39 attacks tried on the real program in a temporary folder with made-up data, started on the page, under a minute: how each works, what stops it, what was seen, how it ended with V6.0, what is left | 15 | done |
| 2 | The controls beside the 11 control points of GB/T 22239-2019 (等保 2.0), 8.1.4, level 3, with what is missing: a self-assessment, not an assessment by an authorised body | 15 | done |
| 3 | No text of a client, a colleague or a model loads anything from another site or leads there. An address in an agent's finding is pointed out, and the finding is adopted only after a look | all, 16 | done |
| 4 | Limits for files: size unpacked, cells, rows, letters. Impossible dates and amounts are said, not calculated with; characters that nobody sees are taken out and named | 1, 3, 9, 15 | done |
| 5 | Growing waits after five wrong passwords, passwords that are guessed first refused, wrong ones told to the person at the next sign-in | sign-in, 14 | done |
| 6 | The page is covered after 15 minutes without a click (5 to 60, set by an administrator), and what was being typed stays; after four times as long the work is saved and the person signed out | all, 14 | done |
| 7 | Accounts, roles, passwords and members count as far as the signed log proves them; what differs is listed, and an administrator confirms accounts after damage | 14, 15 | done |
| 8 | Each computer keeps the log rows it has seen and adds again what is gone; rows missing at the end show by their numbers | 15 | done |
| 9 | A key in the folder that has not signed the log is explained before the sign-in | sign-in | done |
| 10 | Roles are asked again where something is done, not only where a button is shown | all | done |
| 11 | Repaired: "only changes above the threshold" | 4 | done |

### V6.2 - the rules on public data (done)

| # | Feature | Module | Status |
|---|---|---|---|
| 1 | The rules and the model on a public data set that others made and gave the answers to (CERT insider threat data, 1,000 made-up employees, 70 insiders): who is found, prompts a week, how many are right, how long it takes, rule by rule, V6.1 beside V6.2 | 15 | done |
| 2 | Half of the people kept closed until the rules were finished, dealt out by a hash of the names and opened once | 15 | done |
| 3 | What the figures do not say, on the same page: who was missed and why, rules that could not be tested, the share of right prompts if harm were rarer. A warning when the rules have changed since | 15 | done |
| 4 | Exports at night: not prompted where such nights are usual for the person and this one is no bigger (DS-02) | 0, 15 | done |
| 5 | Export volume by the number of exports where a log gives no row counts (DS-03) | 0, 15 | done |
| 6 | The first export of somebody long active without any (DS-10) | 0, 15 | done |
| 7 | Nights and days confirmed as a problem are nobody's habit | 15 | done |
| 8 | The model asks how rare each count is among the person's own earlier days; at most five days of one week are suggested | 15 | done |
| 9 | Logs of other systems: times with a zone or in seconds since 1970, day and month in either order, files with one kind of event, names of events that the program does not know. What the file does not say is asked, and a log is read once, not at every click | 15 | done |
| 10 | The check can be repeated on one's own computer: `python publicdata.py <folder>` | - | done |
| 11 | Repaired: an engagement archived, opened and restored crashed the page (since V4.5); an export without a row count read as "0 rows"; a log of which no rule can use anything read as "no prompts" | 0, 15 | done |

### P2 - still to do
Consolidation beyond part 1 (indirect subsidiaries, fair-value adjustments at
acquisition and goodwill, dividends and investment income, opening retained
earnings, deferred tax on unrealised profit, upstream sales, consolidated cash
flow statement); cross-account and cross-file matching; evidence-transaction-
assertion-procedure model; prior-year income statement from last year's financial statements; aging and
cash-flow analytics; input invoices against purchases and expenses; reading
数电票 PDF / OFD and invoice verification results; delivery notes for cut-off;
bank statements as PDF; foreign-currency accounts matched line by line; bank
confirmations and the list of accounts opened; related individuals' accounts;
group instruction letters; Chinese text for the
messages the V3 engines generate (red-flag descriptions, scope reasons, activity
feed); one record for the module 7 adjustments and module 12 misstatements; full
working-paper set; preparer / reviewer workflow; permissions per module or
company; the 2026 CAS 30 statement formats once the Ministry of Finance issues them.

---

## CV bullet (after reaching V1 + part of V2)

> Final version with numbers and interview talking points:
> [`INTERVIEW_NOTES.md`](INTERVIEW_NOTES.md).

```
AuditScope - Group Audit Sampling & Red-Flag Analytics System
Python . SQL . Streamlit . SQLite . Pandas . Audit Analytics

- Built an audit analytics platform to calculate group materiality, determine
  component and account scoping, and generate target and non-statistical samples
  for transaction testing across multiple entities.
- Designed a unique transaction identification and evidence reuse mechanism to
  detect previously tested items across related accounts, reducing duplicated
  voucher testing and supporting assertion-level reuse decisions.
- Implemented a rule-based red-flag alert engine to identify duplicate bank
  references, repeated same-amount transactions, missing contract references and
  counterparty concentration risks, feeding high-risk items into sample selection.
```
