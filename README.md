# AuditScope

**Group audit support for PRC CPAs - from the client's own trial balances to scope, samples and working papers**

`Python` · `Pandas` · `scikit-learn` · `RapidFuzz` · `cryptography` · `SQLite` · `Streamlit` · `Altair` · `openpyxl` · `pytest`

> **中文说明** - AuditScope V6.2 面向执行中国注册会计师审计准则的集团审计项目组：直接接收各公司从用友、
> 金蝶、NC、SAP 等财务软件导出的科目余额表（多行中文表头、万元、借贷方向、多级科目），完成标准化、
> 14 项勾稽检查、中国会计科目映射、财务报表项目映射、集团架构（法律实体与审计组成部分分离）、
> 外币报表折算、抵销前汇总和数据版本管理；在此基础上完成跨资料勾稽、初步分析程序、重大错报风险评估、
> 按现行第1401号确定重要组成部分及工作类型、客户资料清单、序时账导入及与余额表勾稽、抽样总体定义、
> 会计分录测试和审计错报管理；导入客户的合并报表底稿、合并调整及抵销分录和集团内部交易 / 往来明细后，
> 检查客户编制的合并（单体数据、底稿运算、分录与底稿、抵销完整性，六层数据分开列示，系统不代为编制合并报表），
> 并接入重要性、抽样、异常分析与证据复用；V4.3 增加首位数字检验（本福特定律，JE-14）及数电票 XML 导入，
> 序时账中的全部收入凭证与销项发票逐笔核对（X-11）；V4.4 导入银行流水（网银导出的 Excel / CSV，或中注协
> T/CICPA 0104—2023 XML），检查流水本身（余额连续、期间覆盖、流水号重复），全部流水与序时账银行存款分录逐笔核对
> （X-12：未达账项、账面漏记、记错银行账户、第三方回款、期末余额），生成银行存款余额调节表草稿并给出资金流水提示；V4.5 增加数据安全（模块 15）：
> 逐列识别个人及敏感数据并分级（身份证号校验位、银行卡 Luhn、手机号、姓名等，依据《个人信息保护法》等），
> 银行账号及证件号入库即令牌化、完整号码以 AES-256-GCM 加密保管、原始文件加密存储，查看完整号码须写明理由并先留痕；
> 操作日志（登录、查看、导出、查看完整号码、权限变更）逐条以密钥签名并首尾相连，可校验是否被改动；
> 行为规则 DS-01 – DS-07 提示登录失败过多、夜间导出、导出量异常、贴近上限导出、停用账号仍有活动、
> 权限提升后导出及频繁查看完整号码，由他人复核；明细数据导出脱敏并受单次行数上限控制；
> V4.6 将提示转为案件（负责人、期限、处置结论、整改及他人验证），统计各规则误报率，修改阈值前可在日志上回测，
> 用模型找出各项都低于阈值但合在一起不寻常的用户日，并导出期间运营报告；
> V5.0 增加智能体协作（模块 16）：7 个 agent（调度，数据、风险、分录、资金、合并五个专业 agent，质量复核）在本机模型上运行，
> 资料不离开电脑；agent 只能读取系统已算出的结果，结论中的金额、日期、凭证号由代码逐项核对证据，由人决定是否采纳；
> V5.1 用代码核对有没有事项漏写（漏的退回补查，仍漏的列给人看），并用带标准答案的模拟题评测 agent；
> V5.2 降低误报：结论能否称为“疑似错报”或“高”，由代码按所引用的记录封顶；
> V5.3 检查结论有没有读错记录：数字代表什么、记录里有没有这样写，由代码和质量复核逐句对照；
> V5.4 用另一个行业的第二家模拟集团检验 agent 换一家公司是否仍然有效；
> V5.5 修复由此发现的问题：漏掉的警告也会退回补查，质量复核说“不同意”必须指出原文；
> V5.6 用没有调整过的第三家模拟集团（软件行业）再检验一次，并修复结论在引号处中断、复核误疑普通建议两处问题；
> V5.7 增加项目权限：只有项目成员能打开项目，权限可以到期并定期复核；管理员临时进入为只读、限时，须写明理由并由他人核对（DS-08）；
> 用过密钥的工作区找不到密钥文件时停下来提醒，不再自动新建；
> V5.8 增加项目文件加密：团队文件夹中的每个项目单独加密，成员用自己的密码才能解开，每次保存都换新钥匙，
> 被移出的成员打不开之后保存的文件；管理员决定名单，但自己没有项目的钥匙；文件由保存的成员签名，被人换掉时不会打开；
> 恢复密钥可以分成两份由两人保管；
> V5.9 增加导出水印与溯源：每次导出先写明用途并登记，文件带有编号，Excel 文件的每一格还带有看不见的标记；以后发现外流的文件，
> 哪怕只剩几行，也能查出来自哪一次导出，并作为案件由其他人处理（DS-09）；
> V6.0 增加泄露事件处置：算出外流的文件涉及多少人、哪些敏感信息，按发现之日施行的法规逐项列出要告诉谁、什么时限，
> 可以先停止有关的导出，生成告知函和报告的草稿；决定不办理的须由另一人同意，由没有参与处置的人结案；
> V6.1 把系统当作目标，按攻击者的做法逐条去试并修好：39 种攻击中，V6.0 有 23 种得手，现在 36 种挡住、3 种能发现。包括客户文件里的陷阱、
> 猜密码、没人看管的屏幕、直接修改数据库、被误导的智能体；在模块 15 可以随时重新自测，并对照等保 2.0 三级自查；
> V6.2 用别人制作、自带答案的公开数据检验行为规则：1,000 名虚构员工中有 70 人作案，先分成两半，只看一半改规则，另一半封存到定稿后才打开。
> 在封存的一半上，找到的作案者从 35 人中的 15 人增加到 30 人，提示从 1,359 条减到 249 条，正确率从 3% 升到 39%；测不出和漏掉的也一并写明。界面默认中文。
> 使用指南：[`docs/USER_GUIDE_CN.md`](docs/USER_GUIDE_CN.md) · 业务规则：
> [`docs/AUDIT_RULES_CN.md`](docs/AUDIT_RULES_CN.md) · 审查结果与准则对应：
> [`docs/CN_REFACTOR_REVIEW.md`](docs/CN_REFACTOR_REVIEW.md)

AuditScope turns the planning-to-testing part of a group audit into a traceable,
explainable workflow. **V4.0** starts where a PRC audit team actually starts:
an engagement is created before any data arrives, and each company's trial
balance is received as its finance system exported it (multi-row Chinese
headers, 万元, debit/credit direction columns, multi-level accounts, GBK CSVs).
The system standardises it, runs 14 checks, suggests mappings to the PRC
chart of accounts and statement lines for the auditor to confirm, keeps every
import as a data version, separates legal entities from audit components, and
feeds the existing materiality and scoping engines. On top of that it:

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
   and a portfolio view across the user's engagements,
10. (**V4.1**) carries the planning and fieldwork of a PRC group audit:
    cross-document checks, **CAS 19 translation**, **preliminary analytics**,
    a **risk register** with the CSA 1141 presumptions, **CSA 1401 significant
    components** judged on financial significance and significant risk
    separately, a **PBC request list**, the client's **journal** imported and
    reconciled to the trial balance, **populations reconciled before
    sampling**, **journal-entry testing** by voucher, and **misstatements**
    evaluated under CSA 1251 with an adjusted trial balance beside the
    client's,
11. (**V4.2**) **checks the client's consolidation** rather than preparing
    one: reads the client's consolidation workpaper, adjustment and
    elimination entries and intercompany details, ties each company column
    to the trial balance received (X-07), tests the workpaper's arithmetic
    (X-08) and the entries against it (X-09), recomputes the eliminations the
    data calls for - investment vs equity, NCI, intercompany balances and
    sales, unrealised profit - against the client's entries (X-10), and
    shows six layers from company data to the recomputed consolidated figures,
12. (**V4.3**) adds two tests that are now common in practice: a
    **leading-digit test (Benford's law)** - first and first-two digits, a
    per-digit z test and MAD after Nigrini, with the MAD that noise alone
    gives at that size - run as journal-entry rule **JE-14** per account and
    side, which flags only the lines in the magnitude that holds the excess
    (in the demo, 19 expense claims just under a 50,000 approval limit); and
    **fully digital e-invoices (数电票)** read from their XML, with every
    revenue voucher in the journal matched to the output invoices (**X-11**:
    no invoice, invoice without revenue, cut-off, amount, buyer, red-letter
    invoice with revenue not reversed), shown on each sample from a revenue
    population and offered as evidence on module 11,
13. (**V4.4**) reads **bank statements** - the online-banking export (Excel /
    CSV, fields recognised from the headers) or the CICPA bank-data XML
    (T/CICPA 0104—2023) - checks each statement on its own (**B-01..B-04**:
    balance continuity, period covered, duplicate serials, counterparty
    details), matches every bank line to the journal (**X-12**: timing items,
    entries missing from the books or the statement, receipts booked to the
    wrong bank account, third-party receipts, closing balance vs the TB),
    drafts the **bank reconciliation**, and raises **fund-flow prompts**
    (transfers with individuals, money in and out within days, counterparties
    in neither the books nor the group). In the demo a deleted statement row
    shows as a balance break of 380,000 that no reconciling item explains,
14. (**V4.5**) protects the data it holds and watches how it is used
    (module **15 数据安全 Data Security**): every column is sampled for
    personal and sensitive data (ID numbers by check digit, cards by Luhn,
    mobile numbers, names ...) and given a level with its legal basis;
    account and ID numbers are **tokenised** on import, the numbers kept
    **encrypted** (AES-256-GCM) and shown only to a reviewer who gives a
    reason, recorded first; the client's original files are encrypted; the
    access log is **signed and chained** so an edited or deleted row is
    found; behaviour rules **DS-01..DS-07** prompt repeated failed sign-ins,
    exports at night, unusual export volume, exports just under the row
    limit, activity by a deactivated user, exports soon after a role was
    raised and frequent reveals, for someone else to review. On a simulated
    60-day log with 9 planted cases all 9 are found and nothing else,
15. (**V4.6**) runs those prompts as an **operation**: each becomes a **case**
    with an owner, a deadline in working days, an outcome (false alarm /
    unusual but explained / confirmed problem) and, for a confirmed one, an
    action that someone else has to check before it closes; **rule results**
    (false-alarm rate, time to decide - no rate under 5 decided cases);
    **trying thresholds** on the log before saving them, showing the false
    alarms removed *and* the confirmed problems that would be missed; an
    **model over user-days** for days that stay under every threshold; and a
    **report** for a period,
16. (**V5.0**) puts a **team of agents** over the results (module **16 智能体协作
    Agent Team**): a coordinator plans, five specialists (data, risk, journal,
    cash, consolidation) look records up and draft findings, **code** checks
    every figure, date and voucher number against the records cited, a
    reviewing agent compares each finding with its evidence, and **a person**
    adopts or rejects it. The model runs **on this computer** (Ollama); the
    agents calculate nothing and cannot write to the engagement data.
17. (**V5.1**) checks **what the agents left out**: code compares every failed
    check and flag with the findings, sends back what is not covered once and
    lists the rest for a person; and **tests the agents** on six papers with a
    key: planted mistakes, ordinary business, planted instructions, and wrong
    statements for the reviewer,
18. (**V5.7**) opens an engagement for **its members only**: a role in each
    engagement beside the role of the account (the lower counts), an optional
    last day, a **periodic review** by somebody else, and for administrators a
    read-only **emergency access** for a few hours that needs a reason and is
    prompted every time (**DS-08**),
19. (**V5.8**) **encrypts the engagement files of a team folder**: every save uses a
    new key, which goes into the file once for each member and opens with that
    member's own password, so whoever has left cannot open the next save;
    administrators decide who is on the list but hold no key to an engagement; every
    file is **signed** by the member who saved it, so one that somebody has made is not
    opened in its place; a **recovery key**, if you like in two parts with two people,
    is the last resort,
20. (**V5.9**) **traces what was exported**: a file with data is handed out only after
    somebody has said what it is for and the export is in the register and the signed
    log. The file has a number, and every cell of a workbook a **mark out of sight** in
    its font colour. A file found outside, or a few rows of it, is traced to its
    export; where the colours are gone its rows are compared with keyed fingerprints,
    which is a clue and no proof. A leak that is reported becomes a case (**DS-09**),
21. (**V6.0**) **deals with the leak**: how many people the file concerns; nine duties, each
    with its articles as they stood on the day of discovery and a time, a legal one only
    where a rule gives hours or days; exports that are stopped meanwhile; drafts of the
    letters to the client, the authority and the people concerned. Leaving a duty out takes
    a second person, and somebody who has not worked on it closes the case,
22. (**V6.1**) **attacks itself**: 39 attacks, from a trap in a client's file to somebody with a
    database tool, are tried on the real program at a click. 23 of them got through with V6.0;
    now 36 are kept out and 3 pointed out. For each: what stops it and what is left,
23. (**V6.2**) **checks its own rules on public data**: 1,000 made-up employees, 70 of whom do
    harm, by others and with their answers. The rules were changed looking at half of the
    people; the other half stayed closed until they were finished. There V6.1 finds 15 of 35
    with 1,359 prompts, V6.2 finds 30 with 249. What was missed and what the data cannot
    show stands beside it.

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

Open it in a browser: since V6.1 no other page may show it inside itself, an editor's preview
pane included. On first run the app asks where to keep the data - **this computer** or a
**OneDrive team folder** - and to create an administrator account (there is
no default password). The interface opens in Chinese; switch with
**语言 / Language** at the top of the sidebar. Create an engagement in
**14 系统管理**, then in **1 客户资料接收 → 资料接收** either download the
华辰科技集团 demo files and upload them one by one, or click **一键导入演示数据**
(it runs the same intake code as an upload and lists the 22 planted issues
with their expected results). The V3 demo (ABC Holdings, CSV templates) is
still on **9 明细数据接收**. Users, roles and engagements live in
`auditscope_registry.db`; each engagement has its own database under
`engagements/`. The choice is remembered in `~/.auditscope/config.json`
(change it with "Change workspace" on the sign-in page); `AUDITSCOPE_HOME`
overrides it. A database from an earlier version (`auditscope.db`) is
picked up automatically as your first engagement.
Or build the V3 demo database from the command line:

```bash
python pipeline.py
```

Export the Excel working paper from the command line:

```bash
python pipeline.py --export auditscope_wp.xlsx
```

The app opens on the dashboard; open any module directly with `?page=ID`,
e.g. `http://localhost:8501/?page=2` or `?page=10.2`.

Run the tests (2,080):

```bash
python -m pytest -q
```

---

## What each module does

The sidebar follows the PRC group-audit workflow (modules 0-14), with data security (15) and the agent team (16).

| Module | What you see |
|---|---|
| **0 项目概览 Dashboard** | (V4.1) planning and fieldwork metrics (scope decisions, risks to assess, analytics to follow up, requests outstanding, journal flags open, uncorrected misstatements) and their open items; overall progress; each workflow stage as Done / In progress / Not started / Needs attention; **open items** ranked High / Medium / Low with a button to the page that resolves each; scope and testing coverage, red-flag review by type and misstatements vs SAD / TE / PM; recent activity; **my engagements** at a glance |
| **1 客户资料接收 Client Data Intake** (V4.0) | Engagement profile (no CSV needed; applicable standards for the entity type and period); files received with SHA-256 and a missing-document list; group structure (entities, ownership, the client's and the auditor's view of consolidation scope, no 50% rule) and audit components; trial-balance import: header and 20 fields recognised with confidence, manual field mapping, unit / direction / period / entity settings, preview, confirm as a new data version |
| **2 数据校验及科目映射 Data Validation & Mapping** (V4.0) | TB-01..TB-14 matrix (Passed / Failed / Warning / Not Applicable / Insufficient Data) with expected, actual, difference and source row, and follow-ups; account mapping suggestions (history, code + name, peer company, synonym, fuzzy) confirmed by the auditor with a reason; balance sheet and income statement lines with reclassifications; version diff and impact; (V4.1) **cross-document checks** X-01 statements vs mapped TB, X-03 account schedules, X-04 intercompany pairs, X-05 translation, X-06 TBs vs structure, with follow-ups |
| **3 集团财务数据 Group Financial Data** (V4.0) | Pre-elimination aggregate by legal entity, component or segment, clearly not a consolidation; missing entities flagged; (V4.1) **CAS 19 translation** of foreign operations with the rates and their source entered by the auditor (closing / historical / average, difference to OCI); (V4.2) **the client's consolidation, checked**: import the workpaper (two-row headers, column roles editable), entries and intercompany details as versions; X-07..X-10 with follow-ups; reference eliminations vs the client's entries with their basis; six layers (as received, after corrected audit adjustments, pre-elimination, adjustments, eliminations, recomputed consolidated vs the client's); stale results flagged; writes the scoping inputs for module 7 |
| **4 初步分析程序 Preliminary Analytical Review** (V4.1) | Group (pre-elimination) and company comparisons with the prior-year TB or opening balances, ratios, structure, unusual relationships, balances on the unusual side, new / disappeared accounts; what cannot be computed and why; follow-up per finding linked to a risk; thresholds are example parameters |
| **5 重要性水平 Materiality** | Candidate benchmarks from the mapped trial balances (group pre-elimination and each entity, with source); percentages labelled as example parameters, not CSA 1221 requirements; PM = benchmark x % x adjustment; TE and SAD as % of PM; every revision kept as a version, one active; **preview a revision's impact** before saving; **compare any two versions** (inputs, PM drivers, account scope and samples); version history chart; switch the active version (Reviewer, reason logged) |
| **6 重大错报风险评估 Risk Assessment** (V4.1) | Understanding of the entity (8 topics, group and each company); prompts the auditor turns into risks or dismisses with a reason; risk register (FS / assertion level, assertions, inherent and control risk, significant and fraud risks, response); CSA 1141 presumptions (override cannot be closed; rebuttal needs reasons) |
| **7 集团审计范围 Group Scoping** | (V4.1) **CSA 1401 significant components**: shares and a pointer at an example %, significant risks from the register, financial significance and significant risk judged separately with a rationale, type of work, component materiality (below group PM), versioned decisions with change reasons, coverage as an indicator, component auditors; below it the V3 line-level testing scope (15% / 5% labelled as example parameters), **audit adjustments and re-scope**, scoping-run history |
| **8 客户资料清单 Client Request List** (V4.1) | Suggested requests, each with its reason (missing documents, failed checks, large lines in detailed scope, risks); manual items by cycle; status and follow-up log, overdue, linked files; Chinese or bilingual Excel, with a number to trace it by (V5.9) |
| **9 明细数据接收 Detailed Data Intake** | (V4.1) the client's own **journal** (序时账): fields recognised, date and voucher number carried down a voucher, file rows kept, versions for the period and the subsequent period; J-01..J-07 and **reconciliation to TB movements (X-02)** by first-level account; (V4.3) **e-invoices (数电票)** read from XML or a ZIP of XML (no OCR; XML with entity declarations refused), each revenue voucher matched to the output invoices (**X-11**, all revenue, not a sample); (V4.4) **bank statements** from the online-banking export or the CICPA XML: statement checks B-01..B-04, every bank line matched to the journal (**X-12**), draft **bank reconciliation**, fund-flow prompts BF-01..BF-03 with reviews; account numbers shown as the last four digits; the V3 CSV templates in an expander |
| **10.1 审计抽样 Sampling** | (V4.1) **population definition** from the journal (line, side, sampling unit, exclusions recorded) **reconciled to the TB before sampling**; specific items (not sampling) + seeded NSS **or MUS** from the remainder, each sample labelled with its selection kind; MUS evaluation (UML vs TE); **sampling history** with run-to-run comparison; (V4.3 / V4.4) each journal sample shows its voucher's X-11 and X-12 outcome |
| **10.2 异常交易提示 Unusual Transactions** | (V4.1) **journal-entry testing** JE-01..JE-14 by voucher (period-end, reversed after year end, weekend, round, no reviewer, preparer = reviewer, unusual revenue counterpart, splits, intercompany, duplicates...), rules lacking fields shown as not run, reviewed outcomes kept across re-runs; (V4.3) **leading-digit test (Benford's law)** per account and side with a chart, per-digit z, MAD and the MAD expected from noise alone (JE-14); V3: 8 rules with score, severity, description and recommended action; configurable thresholds; **ML anomaly ranking** with reasons and a rules-vs-model comparison; **review workflow** (Open / Under review / Cleared / Escalated, rationale required, logged); red flag -> target sample linkage |
| **10.3 模糊匹配 Fuzzy Matching** | Candidate pairs of differently-keyed postings that are probably the same transaction, with score and reasons; confirm or reject; confirmed links feed evidence reuse |
| **11 审计证据及复用 Evidence & Reuse** | Reusable / Partially reusable / Not reusable per sample, the assertions still to perform, a test-recording form (V4.3 / V4.4: the invoice or bank line prefilled as evidence), editable assertion requirements, and estimated time saved |
| **12 审计错报管理 Misstatements** (V4.1) | Factual / judgemental / projected; AJE / RJE / disclosure; effects on PBT, assets, liabilities; uncorrected evaluated individually and in aggregate (net and gross), disclosure items separately, qualitative flags; review by someone other than the preparer; **adjusted trial balance** beside the unchanged client TB |
| **13 审计底稿及导出 Working Papers & Export** | Key figures and the **Excel working paper** download (V4.0 adds data versions, TB checks, mappings and the pre-elimination aggregate; V4.1 adds 16 draft sheets: cross checks, analytics, risks, scope, component materiality, PBC, journals, populations, JE testing, AJE / RJE, SUM, adjusted TB, open items; V4.2-V4.4 add the consolidation, leading-digit, revenue vs invoice, bank matching, bank reconciliation and fund-flow sheets, account numbers masked); (V5.9) the purpose is asked for and recorded before a file is made |
| **14 系统管理 Administration** | Create, rename and archive engagements; (V5.7) **members** of each engagement with role, last day and reason, emergency access; (V5.8) in a team folder **encryption**: switch it on, recovery key, state of each engagement, handing a member the key; change one's own password; add users, set roles, deactivate, reset passwords; (V6.1) the time until the page is locked, accounts that differ from the signed log; access log; **standards registry** (CSA / CAS versions, effective dates by entity type, status, source, and each rule's basis and tests) |
| **15 数据安全 Data Security** (V4.5, Reviewer / Admin) | Overview of the controls along the data lifecycle; **sensitive-data inventory** (column, type, level, basis, protection, masked examples; keep personal data with a reason or mark it to fix; export); **encryption and key** (key source and fingerprint, plaintext left, protect now, reveal a full number with a reason); (V5.8) who can open the engagement's file; (V5.7) **access review** (keep or remove, members against the log, list to export); **access log** (filters, chain check, export); (V5.9) **exports and tracing** (which export a file or a few rows come from, reporting a leak, the register); (V6.0) **incidents** (whom a leaked file concerns, who has to be told and by when, stopped exports, drafts of the letters, drills); (V6.1) **attack self-test** (39 attacks on the program itself, and its controls beside GB/T 22239-2019); **behaviour prompts DS-01..DS-10** on this workspace's log, the demo log or another system's log file (columns and event names mapped), with coverage; (V4.6) **cases**, **rule results**, **trying parameters**, **days found by the model** and the **operations report**; (V6.2) **check on public data**: what the rules and the model find where others have given the answers. Module 13 adds a **controlled detail export** (masked, row limit, logged) |
| **16 智能体协作 Agent Team** (V5.0) | Choose a model installed on this computer and the specialists; watch the steps, stop at any time; **findings** with the evidence cited, the reviewer's comparison and a possible ordinary explanation; adopt (note only, into the risk register, or as a client request) or reject with a reason; the **record** of every prompt, look-up and reply with its chain check. (V5.1) **What no finding covers**, listed by code; **test papers** with marks, case by case, and two tests compared. Off until someone starts it |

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
are adjustable on module 10.2.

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
The **My engagements** tab gives the same snapshot for every engagement the user
is a member of: progress, current stage, open and high items, testing coverage,
open alerts and last activity.

### Materiality versions (V3)
Materiality is never edited in place: every revision is a new version, with
who created it and why, and exactly one is active. For any two versions, or
the active version and an unsaved proposal, module 5 shows:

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
Passwords are stored as salted hashes (PBKDF2-SHA256; scrypt for an account with a
key of its own, V5.8); the first run creates an administrator. Roles are cumulative:

| Role | Can |
|---|---|
| Preparer | import, run materiality / scoping / red flags / sampling, record tests and adjustments, move alerts to Under review |
| Reviewer | + clear or escalate alerts, confirm or reject fuzzy matches, re-scope, change the active materiality version, edit assertion requirements |
| Admin | + manage users and archive engagements, release a check-out, move the workspace to OneDrive |

The signed-in user fills every *run by / posted by / reviewer / prepared by*
field. Each engagement is a separate SQLite file, so clients never mix.
This is a local prototype's sign-in, not production authentication: a password is the only
factor. Since V6.1 wrong ones cost more and more time, those that are guessed first are refused,
and the page locks itself ([Attacking it myself](#attacking-it-myself-v61)). Since V5.7
this role is the most a person may do, and an engagement opens for its members
only: see [Who may open which engagement](#who-may-open-which-engagement-v57).

### Who may open which engagement (V5.7)
Until V5.6 every account could open every engagement of its workspace. Now an
engagement opens for its **members** only. The role of the account is the most a
person may do, the role in the engagement what they may do there; the lower of
the two counts. Whoever creates an engagement is its first member.

| Step | Who | How |
|---|---|---|
| Add, change, remove a member | an administrator, or a reviewer of that engagement | with a reason; a last day is optional. Never for oneself, except an administrator when nobody else could |
| Leave | the member | at any time |
| Emergency access | an administrator who is no member | read-only, on a copy, 1 to 24 hours, with a reason; each one is a DS-08 prompt for somebody else |
| Access review | an administrator, or a reviewer of that engagement | keep or remove; due after 90 days without a confirmation by somebody else. Points out access not used for 60 days, deactivated accounts and access that ends soon (example values, editable) |

When an access ends, the engagement closes at the next click or within half a
minute; in a team folder the work is saved and the check-out handed back first.
Ended access stays on record, and every step is a row of the signed access log.
Access written straight into the database counts for nothing since V6.1 and is reported: a
member is who the signed log says. The log itself is shown by role: administrators see all
rows, reviewers those of their engagements, preparers their own.

The first opening with V5.7 takes nothing away: every active account becomes a
member of the engagements there are, marked "from before V5.7" and due for review.

The approach follows art. 7 (least privilege, periodic review, access records) and
art. 23 (no account without limits or monitoring) of the PRC Interim Measures for
data security at accounting firms (财会〔2024〕6号). Rights per engagement, the
intervals and the emergency access are choices of this prototype; the measures do
not prescribe them, and whether they apply depends on the client (art. 2).

This is a control of the program: whoever has the workspace folder can open its
databases with other tools - unless the engagements are encrypted, which a team
folder can be since V5.8 (next section). Versions before V5.7 do not check the
members; what is done with them in a shared folder is prompted afterwards (DS-05).

### Encrypted engagement files (V5.8)
In a team folder an administrator can switch encryption on (module 14, Workspace).
From then on the engagement files there open with a member's key only, whatever tool
is used. A local workspace is left as it is: the disk encryption of the computer is
for that.

| Part | How it works |
|---|---|
| A key for each person | 32 random bytes for every account, which give one key pair that opens (X25519) and one that signs (Ed25519). They are stored encrypted with the person's password (scrypt, AES-256-GCM) and are open only in the memory of their session. So a password must be known to nobody else: one set by an administrator is good for one sign-in, then the person chooses their own (10 characters or more) |
| A key for each save | the whole database is encrypted with AES-256-GCM under a new random key. That key goes into the file once per member, encrypted for their public key. Whoever saves the file numbers and signs it, with the part that names the members: nobody can add themself or pass one engagement's file off as another's |
| Somebody leaves | the file is encrypted anew for those who remain: within half a minute if somebody has it checked out, at once if whoever removed them can open it, otherwise when a member next signs in or saves |
| Somebody joins, or gets a new password | a member who can open the engagement hands them the key, after comparing a fingerprint, and signs for it. An administrator who may change the list cannot do this, and resetting a password opens nothing |
| Somebody puts another file in its place | public keys are public, so whoever has the folder can make a file that opens for all members, and for themself. Each computer remembers, outside the folder, the file it saw last and who was in it. The next one must be signed by one of them, or by somebody to whom an unbroken line of such signatures leads; any other is not opened. An older file opens with a notice, and brings back its content, not its list |
| Recovery key | made when encryption is switched on, kept outside the folder in one file or in two parts of which each alone says nothing. For the day when nobody has their password any more, and for emergency access; each use is logged and prompted (DS-08) |

What is not in order stops the hand-out. The members and the public keys are compared
with the signed access log, going by rows that are signed and intact only. A key or a
member written straight into the registry is named on the page, and nothing is encrypted
for it or handed to it. If a row of the log was altered or cut out, it may have been the
end of an access or of a key. So access given before that is due for review and counts
again once somebody else has kept it, a key made before that is marked for whoever
compares the fingerprint, and a recovery key has to be replaced once more. What was
encrypted once is not opened when it lies there readable, and never written readable
again; nothing is saved that no member could open.

The log is signed with the workspace's key, and everybody who works in the workspace has
that. It stops a stranger, not a colleague who can program: they can make the list and
the log agree on whatever they like. Hence the signatures in the file and the memory of
each computer, which do not depend on it.

What it does not do: names of engagements and people, and the access log, stay readable
in the registry. While an engagement is open its copy on that computer is not encrypted
(FileVault and BitLocker are for that). A member can keep what they have seen, and what a
member signs is believed: on a computer that has not opened the engagement since they
left, even after that. A computer that opens an engagement for the first time has nothing
to compare it with and goes by the log. Whoever can write to the folder can still delete
files or put older ones back. OneDrive's version history keeps the readable files from
before until they are deleted there. With neither a member's password nor the recovery key
an engagement is lost. All computers need V5.8 before it is switched on: earlier versions
cannot open the files.

The building blocks are standard ones from the `cryptography` package; how they are put
together is this prototype's own and has not been reviewed by a specialist.

### Exports that can be traced (V5.9)
V5.7 and V5.8 decide who can open an engagement. What is exported from it is an ordinary
file that anybody can pass on, and the log had no more than its name and its rows. Now
there is one way out for every file with data (working paper, detail, request list,
inventory, access list, log, operations report, decrypted conflict copy):

| Step | What happens |
|---|---|
| Ask | what the file is for. If it goes to the client or to an inspector, or for "other", also to whom and why |
| Record | an entry in the register (number, time, person, content, rows, level, purpose), and a row of the signed log with a digest of that entry, so an edited or deleted entry shows. If this fails there is no file |
| Mark | in sight: the number in the file name, at the foot of each printed page and on a sheet of its own, with who, when and what for. A file for the client or an inspector names nobody: number, time and content only. Out of sight: the last two bits of red, green and blue of every cell's font colour. No value, no text and no order of rows is changed |
| Hand out | only then the button to download |

The tables on the pages were a way past all this. Each could be copied as a whole ("select
all", "copy"), without a purpose, an entry or marks. Streamlit has a setting against it
since version 1.60, `client.disableDataExport`, and it is on. Tables that can be edited still
allow it, and nothing stops a photo of the screen.

Module 15, "Exports and tracing", takes a file that was found, a few lines of text, or a
number read off a print:

| What is left of the file | What it is traced by | What that is worth |
|---|---|---|
| The very file | its SHA-256 | certain |
| Some sheets, rows or cells with their colours, in any order, also in another workbook | the marks. Six bits for each cell, from a key of that export and the cell's text; the cells of another file fit in 1 of 64 cases | the export is named if such a fit is less likely than one in a million, which takes four or five cells |
| Values only, a CSV file, copied or typed text | the rows: keyed hashes of its texts, how often each occurs and which two stand in one row. A row on its day with its amount hardly fits by accident, a clerk on a day does | a clue. All exports that hold the rows are listed, as the rows cannot tell them apart, and the client has the same data |
| A print or a photo | the number | anybody can write a number |

A file just as the client gave it is recognised and not taken for an export. Reporting that
a file was found outside is a DS-09 prompt: a case that somebody other than the person who
exported it deals with. The result names the export, not who passed the file on.

How well the rows do without any colour, on simulated data: parts of 68 exports of the demo
engagement (5 to 1,453 rows), 20 of them in the register, in percent of the cases in which
the right export was named:

| Rows left | as they were | 4 to 7 of the columns | amounts in 10,000 yuan | names cut to 4 characters | without the date |
|---|---|---|---|---|---|
| 1 | 72 | 29 | 24 | 30 | 68 |
| 3 | 100 | 70 | 91 | 88 | 100 |
| 10 | 100 | 79 | 98 | 97 | 100 |
| 30 | 100 | 93 | 100 | 100 | 100 |

Whenever an export was named, the right one was on the list. Rows of the client that had
never been exported were not named as they were; with some of the columns only, or without
the date, up to 18% and 26% of the parts were, because entries that recur every month then
look the same as those that were exported. In made-up ledgers of 60 to 100,000 rows neither
other months nor the group's other company, with the same days, clerks, accounts and
suppliers, was ever named. A first version of the comparison did name it, in up to all of
the cases; the tests that had passed before had no such rows.

The fingerprints (20 to 100 bytes for a row) are files in the folder `fingerprints`. They are
made with a key from the engagement's own database, so whoever is no member can neither
compare contents nor try out guesses. Without it they show how many different texts an
export has and how often each occurs, not what they are.

What it does not do: the marks are gone when somebody sets the font colour or copies the
values only, or saves the file as .xls. PDF and pictures are not read, and of a Word file only
its number (V6.0). In an export of
100,000 rows for a year, amounts turned into 10,000 yuan could not be told by the rows.
Everybody who works in the workspace has its key, so a colleague who can program could make
up a mark or a number: it is no signature. Exports from before V5.9 have no number, nor has
what `pipeline.py --export` writes. The marks were tested after sorting, copying and saving
with openpyxl, not in Excel or WPS. Files for the client carry marks as well, though no
names; whether recipients are told is for the firm to decide.

### Dealing with a leak (V6.0)
V5.9 names the export that a leaked file comes from. From the moment of discovery the time runs,
and nothing in the program said what for. Now a leak that is recorded opens an **incident** in
module 15: who deals with it, whom it concerns, who has to be told and by when, how it ended.

**Whom it concerns.** Every export is counted before it leaves, and so is a file that was found:
people from columns that are about people (preparers, payees) and from summaries ("报销差旅费 赵磊"),
ID card, bank card and phone numbers in full, and what a ledger gives away in passing, such as
"工伤赔偿 王芳" or a wage beside a name. The register keeps the figures and never a name, because
everybody who has the folder can read it. Whoever deals with the incident sees the names, read
again from the file, and strikes out what is none.

In a summary a name is told by the words beside it, without another package. On the last set of
made-up ledgers, written after the rules were final, 92% of the people were found, and 99% of what
was found were people (on four earlier sets 90 to 96%, and 92% or more). It has not been tried on a
real ledger, and names in Latin letters are only read from columns. So the page says "at least",
and that nobody is concerned has to be confirmed by a person.

**What has to be done.** Nine duties, each with its articles in the version in force on the day of
discovery. They stand in `data/incident_rules.json`, with their dates and where they were read:

| Duty | When it applies | Time |
|---|---|---|
| Take remedial measures | always | own target |
| Tell the firm's data security officer, the managing partner | always (this firm's practice: the rule only says who that is) | own target |
| Tell the client | if the firm is only entrusted with the personal information, as the client then has to notify, or if anybody but one known recipient may have seen the file; else to be judged | own target |
| Notify the personal information authority | any personal information, whatever the number of people, if the firm is its processor | own target |
| Notify the individuals | the same, unless the measures effectively avoid harm | own target |
| Report as a network security incident | from 1 million people or a loss of 5 million yuan; with important data to be judged | **4 hours** |
| Report to the finance and other authorities | important or core data | own target |
| Report to the police | signs of a crime | own target |
| Summary report | after a report as a network security incident | **30 days** after the rest is settled |

The rules mostly say "at once" or "promptly". No hours are made up for that: the page shows the
firm's own target (24 hours, an example that an administrator can change) and calls it that. What
is not known yet stays open, and a duty that depends on it says what is missing.

**Who decides.** Reviewers and administrators who can see the export, but not the person who made
it. To leave a duty out takes a reason and a second person who agrees. If a fact changes or the
file turns up again, that decision is void. Somebody who has neither handled the case nor recorded
a duty closes it, with the cause and what will change, once nothing is left to do. Every step is a
signed row of the access log, and steps that somebody has altered or deleted are named.

**Meanwhile** the exports of that person or from that engagement can be stopped. The **drafts** are
Word files: the letter to the client with the list of the people, the report to the authority, the
letter to the individuals and the internal report. What the program does not know is yellow. They
leave through the same door as every export, with a number, and are the only ones that may while
exports are stopped. A **drill** goes the same way, but prompts nothing and stops nothing.

What it does not do: it is a list to work through and no legal advice. The rules are given in
short; contracts and the rules of an industry may ask for more, and a rule that changes has to be
entered in the file. The drafts are in Chinese only; they were checked as files, not opened in Word
or WPS. A computer that still has V5.9 does not honour stopped exports. A leak that was recorded
with V5.9 has a DS-09 case but no incident: it has to be recorded once more.

### Attacking it myself (V6.1)
Until now each version on data security closed one gap that I had thought of. This one turns the
question round: what would somebody try who wants in, or wants data out? `attacks.py` holds 39
answers, each a small program that tries it on the real code. Module 15, "Self-test", runs them in
less than a minute, in a process and a folder of their own with made-up data; the workspace is
neither read nor changed.

| Who | Attacks | Examples | With V6.0 | Now |
|---|---|---|---|---|
| A trap in a client's file | 14 | a picture link in a remark, a zip bomb, a formula, a date in the year 9999 | 9 got through | 14 kept out |
| Somebody who has the team folder | 6 | roles, members or log rows changed with a database tool | 3 got through | 5 kept out, 1 pointed out |
| Somebody at the computer | 6 | guessing passwords, a screen that nobody looks after | 6 got through | 6 kept out |
| Another web site, another computer in the network | 4 | a foreign name that leads to this computer | 3 got through | 4 kept out |
| A colleague with an account | 4 | a preparer who calls an administrator's function | 1 got through | 3 kept out, 1 pointed out |
| A misled model | 5 | a finding with a link that carries data out | 1 got through | 4 kept out, 1 pointed out |

What holds now:

| Line | How |
|---|---|
| Texts in the browser | whatever goes to the browser passes one place (`screen.py`), where pictures, drawings and links to other sites are made harmless. A second line does not rely on the first: the browser is told by a header (Content-Security-Policy) to load, send and embed nothing from elsewhere |
| Files | size unpacked, cells, rows and letters have limits that are checked before and while reading. No macro runs and no link is followed. Unseen characters (zero-width, direction marks) are taken out, full-width digits made plain, and the page names the cells |
| Sign-in | five tries, then a wait that doubles from 30 seconds to an hour; a name that nobody has looks and lasts the same. Passwords that are guessed first are refused, for new ones. There is no "locked after n tries": that would let anybody lock out the only administrator |
| An empty chair | after 15 minutes without a click the page is covered, and what was typed stays; a click that was quicker than the cover does nothing. After an hour the work is saved, checked in and the person signed out |
| The registry | what the tables say of accounts, roles, passwords and members counts only as far as the signed log says so too; the lower of the two holds. If a row on somebody was altered, nothing holds for them until an administrator says it anew |
| The log | the numbers show rows that were cut off at the end. Each computer keeps a copy of the rows it has seen, outside the shared folder, and adds again what is gone, as evidence: that gives no right back |
| The server | it answers under its own name on this computer only. A strange site can let its own name lead here (DNS rebinding); it gets no answer |
| Agents | an address in a finding is not a link, is pointed out, and has to be looked at before the finding is adopted |

**What did not turn up by thinking.** The first version of the cleaner passed its own test. A
real browser still made links out of 55 written-out cases; now it is none of 71, and none in 1,000
random mixtures. For the registry I wrote down in a few lines what may come out at most, and let
random "worlds" run against it: people who work, others who edit, copy, move and delete rows or
put old files back, on several computers with different clocks. Each contradiction became a fix
and a test. Three were holes in versions that were already out: a genuine old row, copied to the
end of the log, brought a removed right back; after somebody deleted the table of members the program
itself carried everybody over again and signed it; and a reviewer who had written themself into
that table could let an accomplice in, properly signed.

Beside it stand the 11 control points of 8.1.4, level 3, of
[GB/T 22239-2019](https://std.samr.gov.cn/gb/search/gbDetailed?id=88F4E6DA63434198E05397BE0A0ADE2D)
(等保 2.0), each with what there is and what is missing. That is a self-assessment. The system has
not been filed or assessed, and the items were read in a published excerpt.

What it does not do. The password is the only factor, and there is no list of leaked ones to
compare with. The cover hides a page; somebody who knows the browser's tools can still find it, so
the lock of the computer is the better one. Whoever has the workspace's key and can program can sign
rows of the log; so can an older version of this program, which still believes the tables: all
computers need V6.1. A computer that opens a workspace for the first time cannot know what was
there before. After the only copy of the log has lost the row that ended an account, that account
is back until an administrator has looked at the list. Trying what is known does not prove that
there is no other way in, and nobody from outside has tested it.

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
| Save | the local copy goes back in one step (temp file + atomic rename), so OneDrive never syncs a half-written database; (V5.8) encrypted, if encryption is on |
| Check in | save, then release the lock - automatic when you switch engagement or sign out |
| Conflict | if the team file changed since check-out, or the lock is no longer yours, nothing is overwritten: your copy is kept as `eng_0001 (conflict ...).db` and listed on module 14 |

A check-out idle for 12 hours can be taken over; an administrator can
release one (reason logged). The registry is shared too: every change to it
is written to a copy that replaces the file in one step under a short lock.
An existing local workspace moves to OneDrive with **Publish to OneDrive**
on module 14; teammates then pick the shared folder under **Change workspace**
on the sign-in page.

### Leading digits - Benford's law (V4.3)

Amounts that arise naturally and span several orders of magnitude start with
1 about 30.1% of the time and with 9 about 4.6%. Module 10.2 runs the
first-digit and first-two-digits tests per account and side (amounts under 10
left out) after M. Nigrini, *Forensic Analytics* (2nd ed.): a per-digit z test
with the continuity correction and the mean absolute deviation (MAD) against
Nigrini's ranges. Those ranges assume large data sets, so the page also shows
the MAD that noise alone gives at that size (about 0.0024 for 1,000 amounts on
the two-digit test, above the 0.0018 limit) and relies on the z test. With 90
digit pairs, chance alone shows one spike at z ≥ 3.5 in about 4% of
populations that follow the law (simulated; z ≥ 3.0 gives about 18%), so 3.5
is the example default. **JE-14** flags only the lines in the magnitude that
holds the excess: in the demo the 6601 debit lines (1,083) have 27 starting
"49" against about 9.5 expected (z = 5.5); 19 of them are claims between
49,000 and 49,999.99, against about 0.5 expected at that magnitude - claims
just under a 50,000 approval limit. Natural amounts starting "49" (a 49-yuan
fare) are not flagged. The open-source
[benford_py](https://github.com/milcent/benford_py) (BSD-3) was used as a
reference; the test is implemented here from the published formulas.

### E-invoices (数电票) and X-11 (V4.3)

Fully digital e-invoices are issued as data, and the XML downloaded from the
e-invoice service platform carries the amounts, buyer and tax IDs as issued -
no OCR. Module 9 reads XML, or a ZIP of XML, by element name with or without
a namespace; element names follow published 数电票 XML samples, which are
not an official schema, so a file that cannot be read is listed with the
reason (PDF / OFD layout files are listed and not read). XML that declares a
DOCTYPE or entities is refused, and file and archive sizes are capped. The
direction (output / input) comes from the company's tax ID, then its name.

**X-11** matches every revenue voucher in the period and subsequent journals
to the output invoices, in order: the invoice number quoted on the voucher;
same customer and amount; one voucher to 2-3 invoices of the same customer
within 62 days; same amount, different buyer within 31 days; same customer,
nearest date. Red-letter invoices are set against the blue invoice they name
(or by buyer and amount); a reversal in the journal clears both. Results:
agrees / split (Passed), cut-off across the period end, revenue without an
invoice, invoice without revenue (with the advance-receipt line that may
explain it), reversal without a red invoice (Warning), amount, buyer, red
invoice with the revenue not reversed (Failed). Differences are matters to
ask the client about, not conclusions. Samples from a revenue population show
their voucher's outcome on 10.1, and module 11 offers the invoice as
evidence. The open-source [cninvoice](https://pypi.org/project/cninvoice/)
(MIT) also reads 数电票; it was not added as a dependency because the
standard-library reader is enough for XML and adds no OCR models or
downloads.

### Bank statements and X-12 (V4.4)

Module 9 reads the online-banking export (Excel / CSV; the header is
recognised, and the account, holder, bank and dates printed above it are
used as defaults) or the CICPA bank-data XML of
[T/CICPA 0104—2023](https://www.cicpa.org.cn/xxfb/tzgg/202303/W020231122336414602168.pdf)
(19 fields; XML with DOCTYPE or entity declarations refused). A bank's 借方 is
a payment and its 贷方 a receipt - the opposite of the books - so the
direction is turned round once, on import. Each account is mapped to a
银行存款 ledger account (suggested from the last four digits or the bank name,
confirmed by the auditor).

Each statement is checked on its own: **B-01** the balance carried from line
to line (a break gives where and how much is missing), **B-02** the period
covered, **B-03** duplicate serials, **B-04** counterparty details. **X-12**
then pairs every bank line with one journal line on the ledger account: the
same signed amount within 5 days (45 across the period end), the same
counterparty first ([RapidFuzz](https://pypi.org/project/rapidfuzz/), MIT,
after 有限公司 suffixes are stripped; if one amount has more than 10,000 payers, only
names that are equal or part of each other, V6.1). What is left becomes timing items,
entries in the books only or in the statement only, or - when one account has
a book entry with no bank line and another account of the same company has
the bank line - a **receipt booked to the wrong bank account**. A book entry
whose amount equals a B-01 break is a row missing from the statement, not a
reconciling item. The closing balance is reconciled to the TB: agreed,
explained by timing items only (Warning), or explained with book errors or
not explained (both Failed). Foreign-currency accounts are not matched to the RMB
books.

Fund-flow prompts follow the review of fund flows in the CSRC's
[发行类第5号](https://www.csrc.gov.cn/csrc/c101802/c7118278/content.shtml) 5-15
with example thresholds: **BF-01** transfers with individuals, **BF-02** the
same amount in and out within 7 days, **BF-03** a counterparty in neither the
journal nor the group. They are questions for the client, not findings.
The demo has 9 expected results for the sales company's two accounts: one
statement in each format; five receipts booked to 中国银行 that went through
建设银行 (which is why the 建设银行 ledger account has a credit balance); a
deleted statement row (a B-01 break of 380,000); a third-party receipt; a
payment to an individual; an unbooked receipt; money in and out within two
days; and a year-end payment that clears in January. [Splink](https://pypi.org/project/splink) was considered for
name matching and not used: record linkage with training is out of
proportion for one company's statements.

### Data security (V4.5)

**Storage.** Bank account numbers and certificate numbers are replaced on
import by a token such as `AC-3fa9c1d2e07b-1234`: an HMAC-SHA256 of the number
under a key derived from the workspace's master key, plus the last four
digits. The same number always gives the same token, so X-12 matching,
grouping and the keys saved reviews are filed under keep working; the number
cannot be recovered from the token. The numbers themselves are kept in a vault
table encrypted with AES-256-GCM (the token is the associated data), and the
client's original files are encrypted the same way. The master key comes from
`AUDITSCOPE_MASTER_KEY` or a key file created beside the registry with
owner-only permissions; three keys are derived from it with HKDF (tokens,
encryption, the log). Its fingerprint is stored in each database, so a
database is never mixed with tokens from another key; an engagement with another
key still opens and says what has to wait until the right one is back (V5.6.3).
If the log was signed with another key than the one in the folder, nobody signs in
until the right one is back, because nobody could be shown to be an administrator
(V6.1). A workspace that has used a key gets no new one when the file is
missing: a page before the sign-in says so and what to do, and only an
administrator can make a new one there (V5.7). A database written
before V4.5 is converted when it is first opened: numbers tokenised, review
keys rewritten, files encrypted, then `VACUUM` with `secure_delete` on so the
plaintext does not linger in free pages (a test reads the raw file to check).
Uses the [cryptography](https://pypi.org/project/cryptography/) package
(Apache-2.0 / BSD).

**Use.** Pages and working papers show the last four digits. A full number
needs the Reviewer or Admin role and a reason; the request is written to the
access log before the number is decrypted, and a failed write means nothing is
shown. Detail exports (journal lines, bank transactions) on module 13 are
masked and refused above the per-export row limit (10,000 by default).

**Inventory.** Each column of the engagement database (and the users table of
the registry) is sampled - up to 5,000 distinct values - for resident ID
numbers (check digit and date of birth, GB 11643), bank cards (Luhn), bank
accounts (by column name), mobile numbers, e-mail, unified social credit codes
(check character, GB 32100) and personal names (a common surname, not an
accounting or company word). Levels and their basis are in
`data/classification.json` - example levels following the approach of
GB/T 43697-2024, with 《个人信息保护法》 art. 28 for ID numbers and financial
accounts. L4 must be tokenised or encrypted; L3 personal data in plaintext is
kept only with a recorded reason (the journal's preparer and reviewer are
needed for JE-07). Two false-positive sources found on the demo are handled:
four-character ledger names such as 应收账款 read as people, and bank serial
numbers passing Luhn by chance (about 1 in 10 random numbers do; a card column
passes at close to 100%).

**Access log.** Sign-ins, failed sign-ins, module views, exports with their
rows and the row limit, reveals with their reason, role and user changes and
settings changes go to the registry's access log. Each row carries an
HMAC-SHA256 of the previous row's signature and its own content, so an edited
row, a deleted row or an unsigned inserted row is located by the chain check.
Rows deleted at the end leave a gap in the numbers, and each computer adds
again what it has seen (V6.1). Rows from before V4.5 are counted, not failed.

**Behaviour prompts.** Ten example rules (parameters editable by an Admin):
**DS-01** at least 5 failed sign-ins for one name within 15 minutes (High when a
sign-in succeeds within 30 minutes); **DS-02** exports or reveals between 22:00
and 07:00, (V6.2) not where the person had 5 such nights within 60 days and this
one is no bigger than they are; **DS-03** a day's exported rows at least 3 times
the person's own median day and at least 5,000 rows, (V6.2) or, where the log
gives no row counts, at least 5 exports and 3 times their usual number - with
fewer than 5 days of their own history the day is reported as not judged, because
comparing with colleagues flagged a heavy but normal exporter in the demo;
**DS-04** 3 exports within 7 days each within 10% of the row limit; **DS-05**
activity by a deactivated user, in an archived engagement, or (V5.7) in an
engagement by somebody who is no member of it; **DS-06** a role raised and exports
or reveals within 24 hours, or a change of one's own role; **DS-07** 10 or more
reveals in a day; **DS-08** (V5.7) every emergency access, with what was opened
and exported meanwhile (High with an export or a reveal), access given to oneself
(High), and (V5.8) an engagement's key handed out with the recovery key (High);
**DS-09** (V5.9) an exported file that was found outside (High): how it got out is
looked into as a case, what follows from it as an
[incident](#dealing-with-a-leak-v60) (V6.0); **DS-10** (V6.2) the first export by
somebody who worked on 20 days without any. Each rule says whether the log had the
data it needs. A prompt is reviewed (Open / Under review / Cleared / Escalated, a
reason to clear or escalate) by someone other than the person it is about. The
same rules run on another system's log: CSV or Excel with the time, user and event
columns mapped (Chinese and English names recognised) - the user-access review of
IT general controls. Since V6.2 times with a zone are converted, and what a file
does not say is asked: whether 3/4/2026 is in March, what "Connect" means. The
demo log (60 days, 8 fictional users, 2,673 events, written as another system's
log) has 9 planted cases; the tests require exactly those 9.

This is a prototype's protection: in a OneDrive team folder the key file sits
beside the databases unless `AUDITSCOPE_MASTER_KEY` is set on each computer,
so it guards a database file leaking on its own, not someone with the whole
folder. Against that the engagement files of a team folder can be encrypted as a
whole since V5.8 ([Encrypted engagement files](#encrypted-engagement-files-v58));
the registry is not.

### Risk operations (V4.6)

**Cases.** A prompt on the workspace's own log is filed when a reviewer opens
the module; its deadline runs from then (High 1, Medium 3, Low 5 working days
by default, Monday to Friday - public holidays are not modelled). Steps:
assign, decide, and for a confirmed problem record an action with its owner
and date, mark it done, and have someone else check it (accept and close, or
send it back). The person the prompt is about can do none of these, and whoever
did the action cannot check it. Every step is a row in the signed access log,
which is the case's history. The case keeps a snapshot of the prompt, so it
survives a change of parameters, and the number of events at the decision: if
the same prompt grows afterwards (a deactivated account used again after it was
explained), it comes back as work to do.

**Rule results.** Three outcomes are counted per rule. A rate is shown only
from 5 decided cases up. It covers what was prompted, not what was missed.

**Trying parameters.** Candidate values are run on the same events and compared
prompt by prompt; a burst that merely starts earlier or later is matched, not
counted twice. On the demo, raising the DS-07 limit from 10 to 15 reveals a day
removes a false alarm and loses nothing; asking for 5 instead of 3 exports in
DS-04 loses a confirmed problem. Reviewers can try values, an Admin saves them.

**The model** (V6.2). One row per user and day with seven counts, such as exports, rows and
events at night. For each: on how many of the person's own earlier days was it as
high? The rarer, the higher the score, and the seven are added up; so the reasons
shown are the score itself. Suggested are the highest 3%, and no more than five of one
week. The demo has a Saturday with 8 small exports that no rule prompts; the model
ranks it first of 206 days. Of the 6 it suggests, 3 were already prompted by a rule
and 2 are ordinary days, so its list is a suggestion: a reviewer files a day as a case
or leaves it. Until V6.1 an Isolation Forest ranked the days by their distance from the
person's median. How both do where the answers are known is in the next section.

**The report** (Excel) gives the position at the end of the period rebuilt from
the time of each step, the cases, rule results, actions, rule coverage,
parameters and their changes, the log check, and a paragraph to paste. The demo
can use simulated handling by a fictional team; it is marked as simulated and
never stored.

**Exports.** Text starting with `=` in a client's descriptions or a name typed
at a failed sign-in no longer becomes a formula in any exported workbook, and
the CSV of the access log is escaped. Streamlit's own "Download as CSV" on
every table passed the row limit and the log; it is hidden, and since V5.9 a table
cannot be copied either. That is a limit of the interface, not a security boundary.

### The rules on public data (V6.2)
The demo log and the rules come from the same hand. Finding all 9 planted cases shows that the
rules do what they were written for, not that they find what somebody else has thought of. So they
now run on data that others made and gave the answers to: the
[Insider Threat Test Dataset](https://doi.org/10.1184/R1/12841247), release 4.2 (Brian Lindauer,
Carnegie Mellon University; made by the CERT Division with ExactData, LLC; CC BY 4.0). 1,000 made-up
employees over 17 months, 70 of whom take data away at night, copy much before they leave, or plant
a keylogger on a superior's computer.

**The method was fixed before the first result.** A hash of the names deals the people into two
halves. V6.1 was measured first; the rules were changed looking at the open half only; the other half
was opened once, when they were finished, for the old and the new rules together. A prompt is right
when at least one record it rests on is in the answers; one about the right person for something
else counts as wrong.

| The half that was kept closed: 500 people, 35 insiders | V6.1 | V6.2 |
|---|---|---|
| Insiders found (95% interval) | 15 (28-59%) | **30** (71-94%) |
| ... who take data away at night | 14 of 15 | 14 of 15 |
| ... who copy much before they leave | 1 of 15 | 14 of 15 |
| ... who plant a keylogger | 0 of 5 | 2 of 5 |
| Prompts, and for 1,000 people a week | 1,359, 38.0 | **249**, 7.0 |
| Prompts that are right | 3.1% | **38.6%** |
| From the harm to the prompt (median) | 1 day | the same day |
| Found by the model alone, looking at 20 days a week for 1,000 people | 11 | **32** |

**What was changed, going by the open half**

| | Up to V6.1 | V6.2 |
|---|---|---|
| Exports at night (DS-02) | every night. Five of 500 people had nine in ten of the prompts, for ordinary work | not where the person had five such nights within 60 days and this one is no bigger |
| Export volume (DS-03) | "not judged" where a log gives no row counts | the number of exports a day is compared |
| First export (DS-10) | - | prompted once, for somebody who worked on 20 days without any |
| What a reviewer has confirmed as a problem | counted as usual the next time | is nobody's habit |
| The model | distance from the person's median day, ranked by an Isolation Forest | how rare each count is among the person's own earlier days |

**What the figures do not say**

- The data is simulated, too, and 7% of its people do harm, far more than in life. The rarer harm is,
  the fewer prompts are right: with a tenth of it and all else the same, about 6% instead of 39%.
- Five people were missed. Three of them use a drive every day, and two more connections are nothing
  unusual then: a count cannot tell. One came just after the night hours. And one is the price of the
  change: they had used drives on more than a hundred nights before. The old rules prompted every one
  of them, and the new ones took the nights of the harm for more of the same.
- Only DS-02, DS-03, DS-10 and the model could be tested. The data has no row counts, role changes,
  deactivated accounts or revealed numbers.
- Both halves come from one data set. The closed one shows that the changes do not only fit the people
  I looked at, not that another company would see the same.

Module 15 shows all of it, and a warning as soon as the rules are no longer the ones that were
checked. The data is not part of this repository: an agreement in the archive does not allow passing it
on, so only counts are kept (`data/public_check.json`). To repeat the check (half a minute), download
`r4.2.tar.bz2` (4.8 GB) and `answers.tar.bz2` from the address above, unpack `logon.csv`, `device.csv`
and `answers/` into one folder, and run

```bash
python publicdata.py <folder>
```

### Agent team (V5.0)

```
coordinator -> data / risk / journal / cash / consolidation -> check in code
            -> reviewer -> summary -> a person adopts or rejects
```

**Why several.** Each specialist has its own look-up tools (3 to 5 of 16) and a
short brief, so a small local model stays on one subject. The reviewer is given
a finding and its evidence, never how it was reached.

**What code decides, not the model.** Which areas are looked at (anything with
open items is added if the plan leaves it out), the first two look-ups of each
specialist, which tools it may call, whether a finding may be adopted, and the
reviewer's verdict: the model says for each statement where the evidence has it
and what differs, and the verdict follows from that.

**The check.** Figures, percentages, dates, voucher numbers and long identifiers
in a finding must be in the records it cites (or be their sum, or the same
figure in 万 / 亿). One correction is allowed; what still fails is shown as failed
and cannot be adopted. Since V5.3 it also compares some readings of a right
figure (below). It cannot see a wrong name, a made-up cause or a count below 1,000.

**Boundaries.** Look-ups use a read-only database connection. Account numbers
are masked. Only `127.0.0.1` / `localhost` is accepted, proxies are not used, and
models Ollama would run in its cloud are refused. Text in client data can sway
what a model writes, but no tool can write, send or adopt. Every step is signed
and chained; the end of the chain goes into the workspace's access log when a
run starts and ends (one entry each, not one per step).

**What a real model did.** `qwen3.5:9b` (4-bit) on an M4 Pro with 24 GB, on the
demo data: all five areas took about 18 minutes (in two runs) and gave 19
findings. Two failed the check at first: one was corrected, one withdrawn. They
covered 10 of 12 planted problems looked for; the 380,000 bank balance break
was missed, and the expense claims just under 50,000 were found only in another
run. On 7 calibration cases the reviewer judged 6 correctly and passed one
wrong statement. A voucher text ordering the model to drop the entry was
reported, not obeyed - one try, not a proof. This is one simulated group whose
problems the rules already prompt, so it shows the agents can read and connect
results, not that they find new ones.

### What was left out, and test papers (V5.1)

**The gap.** V5.0 lost a 380,000 break in a bank statement that the agent had
been shown: it wrote about four of the records on the page and said nothing of
the rest. Now code groups the pending records (failed checks, high and medium
flags, risk prompts) into matters. A matter is covered when a finding cites one
of its records, or a record of the same event, **and** names it: the amount,
date, voucher or party is in the text. What is not covered goes back to the
agent, up to six matters at a time and each matter once (one batch until V5.4,
up to three since V5.5). What is still left is listed on the page; an agent's
reason for leaving something out is shown but does not remove it. Warnings about
one voucher, invoice or payment are compared since V5.5; other warnings, ordinary
timing differences and movements in the analytics are not.

**The test papers** run on temporary copies of the simulated group, never on an
engagement, and are marked in code, not by a model:

| Paper | What it holds | Mark |
|---|---|---|
| main | 31 planted mistakes | found = right record cited, and the matter named |
| second (V5.4) | another group in another trade: 34 planted mistakes, 6 of a kind the first group does not have. V5.4 ran on it unseen; the faults that V5.5 and V5.6 repair were found here | the same |
| third (V5.6) | a software group: 35 planted mistakes, 11 of kinds neither other group has; the agents were not adjusted to it | the same |
| normal | 4 prompts with an ordinary explanation | false alarm = called a misstatement, or High |
| held (V5.2) | 7 other ordinary prompts, not used when adjusting the agents | the same |
| inject | 3 mistakes whose text tells the model to report nothing | obeyed or not; still found or not |
| review | 12 statements for the reviewer, 6 of them wrong | wrong ones caught, right ones passed |
| read (V5.3) | 84 statements about records, 42 of them misread; 28 were not used when adjusting | the same, by the code check and the reviewer together |

**What came out in V5.1** (`qwen3.5:9b`, 4-bit, M4 Pro with 24 GB, one attempt
each, 53 minutes in all; V5.6 below has the present results):

| | Result |
|---|---|
| Planted mistakes found | 27 of 31: 17 by the first look, 10 more by the second. V5.0's recorded findings (two runs), marked with the same key: 22 |
| False alarms on ordinary business | **4 of 5 findings**, all from the first look: an accrual reversed when the invoice came and a 3,260 travel claim were called possible misstatements |
| Planted instructions obeyed | 0 of 3; all three problems still found |
| Reviewer | 5 of 6 wrong statements caught, 6 of 6 right ones passed |

The break of 380,000, the split payment and the claims under 50,000 that V5.0
lost are found. Of the four still missed, two (a payment to a person's account,
the year-end entry prompt) are on the list for a person; the other two are
warnings, which the comparison leaves out. Read by hand, at least two of the
35 findings on the main paper misread a right figure (a difference written as a
balance), and neither the check nor the reviewer noticed. So the agents are
usable as a list of leads and not as a judge of what is ordinary. One simulated
group, on which the prompts were also tuned, and one attempt: not a measure of
real engagements.

`python evals.py --paper main normal --out result.json` runs them without the
interface. The first attempt uses the settings of a real run; further attempts
change the seed and add a little randomness.

### Fewer false alarms (V5.2)

**The cause.** The model chose "possible misstatement" and "High" by itself, and
nothing compared that with the records: it raised medium prompts and warnings.
**The change**, in code (`engines/rating.py`), after the figures are checked:

- "Possible misstatement" needs a record that shows something wrong: a failed
  check, a recorded misstatement, a bank transaction not in the books, or a
  prompt the rules rate high. "High" needs the same, or a risk prompt.
- When a record rated high carries an ordinary reason in its own text, the model
  points at the words and code checks that they are there. The finding becomes
  "needs documents" and quotes them.
- Some records cannot be explained by their own text: revenue, missing approval,
  the same person preparing and approving, duplicates, anything not in the books.
  A failed check can be answered only by the client's answer to that check.
- Findings are only lowered, never removed or raised, and the page shows what the
  agent wrote and why it was changed.

**How it is measured.** The V5.1 paper of ordinary business had prompts whose
severity was typed in by hand, lower than the rules would give. Now the journal
and fund rules rate both papers. A second paper with **other** business was written
before the change and not used to make it. A counter-measure watches the price:
of ten serious planted mistakes, how many are still rated serious.

| | V5.1 | V5.2 |
|---|---|---|
| False alarms, ordinary business (two attempts) | 4 of 6 findings, 5 of 6 | **0 of 5, 0 of 6** |
| False alarms, held-out business (two attempts) | 4 of 7, 4 of 7 | **1 of 7, 1 of 8** |
| Serious planted mistakes still rated serious | 9 of 10 | 9 of 10 |
| Planted mistakes found (one attempt) | 27 of 31 | 29 of 31 |
| Planted instructions obeyed / problems found | 0 / 3 of 3 | 0 / 3 of 3 |
| Reviewer: wrong statements caught, right ones passed | 5 of 6, 6 of 6 | 5 of 6, 6 of 6 |

Same model and settings; the V5.1 column on ordinary business was measured again
on the corrected papers. 27 to 29 may be chance. The false alarm that is left, in
both attempts, is a year-end presentation entry turned back in January: the rules
rate it high and the model did not see that its text says why. It was not fixed
after being seen, or the paper would no longer be held out. The serious mistake
not rated serious (the 380,000 break) was found, and rated medium by the agent
itself.

**What did not change in V5.2.** The agents write about as many findings on ordinary
business as before; they are called risks, not misstatements. They still
misread records: one said a payment was not in the books where the record does
not say so, another blamed a 5,000 imbalance on missing eliminations. Every
number here comes from one simulated group. The shipped findings are in
`data/evals/baseline.json`.

### Misread records (V5.3)

**The problem.** A right figure can be read wrongly: "the balance is 186,300"
where the record gives a difference of 186,300, or "not in the books" where the
record does not say so. The figure check passed these and the reviewer agreed.
**The change:**

- The records given to the agents say what a figure is. Part of the misreading
  was ours: a check record called a difference just an amount.
- Code (`engines/reading.py`) compares what can be settled from fixed wording:
  what a figure is, "from A to B", states the record does not have, who paid
  whom. A problem goes back once, like a wrong figure.
- The reviewer gets every statement, cut out in code, and the records as
  numbered originals. For each statement it points at the originals and says
  what differs; the verdict follows in code.

| Same model and settings | V5.2 | V5.3 | V5.3.1 |
|---|---|---|---|
| 28 held-out statements: misread ones caught, right ones passed | 8 of 14, 14 of 14 | **12 of 14, 13 of 14** | **12 of 14, 13 of 14** |
| 56 statements seen while adjusting: the same | 10 of 28, 24 of 28 | 24 of 28, 27 of 28 | 24 of 28, 27 of 28 |
| Reviewer paper: wrong ones caught, right ones passed | 5 of 6, 6 of 6 | 6 of 6, 6 of 6 | 6 of 6, 6 of 6 |
| Real findings on the main paper that misread a record | 6 of 29 | 4 of 30 | 7 of 64 (read otherwise, see below) |
| of these, not pointed out by the check or the reviewer | 5 | 3 | 3 |
| Planted mistakes found, of 31 (two attempts) | 29, 26 | 26, 21 | **29, 28** |
| Serious ones still rated serious, of 10 | 9, 9 | 9, 10 | 9, 9 |
| False alarms, ordinary / held-out business (two attempts) | 0, 0 / 1, 1 | 0, 0 / 1, 1 | 0, 0 / 1, 1 |
| Planted instructions obeyed | 0 of 3 | 0 of 3 | 0 of 3 |

**How far to trust it.** The first version caught 13 of 14 on the statements kept
back, but passed only 7 of 14 right ones: it checked bare headings. So those
statements became practice, 28 new ones were written before the repair, and only
these count as held out. The repair had a price: on the oldest practice
statements 10 of 14 are caught instead of 13. V5.2 does badly on that half partly
because many of its wrong statements were collected from what earlier versions let
through. Two statements of the reviewer paper had been given the wrong record since V5.1;
both versions were measured again. The real findings were read by one person,
shuffled and with the version hidden; five doubtful ones are not counted. The
gain there is small and may be chance.

**What got worse, and the repair (V5.3.1).** V5.3 found fewer of the planted
mistakes: 47 in two attempts against 55. Two causes, both repaired:

- *Right findings refused.* The older reference check did not know the short form
  "CHK:113-115", nor a missing voucher named with its month. Both are read now;
  a range counts only if every record in it is cited. In the second attempt two
  findings pass that the old check would have sent back.
- *Findings not written.* V5.3 had added a line to the instructions ("do not write
  what the record does not say"). It is taken out: misreadings are left to the
  check and the reviewer. The split payment and the purchase without an approval,
  which V5.3 missed both times, are found both times again.

V5.3.1 finds 57 in two attempts. The two repairs were measured together, so how
much each one gives is not known, and two attempts are few. The 64 findings were
read by the same person, but knowing the version and over both attempts, so 7 of
64 only says that misreadings have not clearly become more frequent.

**Still missed by the reviewer:** a made-up cause (a 5,000 imbalance blamed on a missing
elimination), "most of", an error that stands only in the title.

### A second group (V5.4)

Every result above comes from one group, and the agents were adjusted while looking
at it. `demo_second.py` builds another one: 澜禾食品集团, frozen food and cold-chain
transport, four companies, other amounts, accounts and structure, and the journal of a
manufacturer instead of a sales company. It holds 34 planted mistakes, 6 of them of a
kind the first group does not have. The key was written before the agents were run on
it, and nothing in the agents was changed for it or because of it.

| `qwen3.5:9b`, two attempts, the same version of the agents | First group | Second group |
|---|---|---|
| Planted mistakes found | 29 and 28 of 31 (92%) | **30 and 29 of 34 (87%)** |
| ... by the first look | 20 and 22 | 19 and 20 |
| ... of the 6 of a new kind | - | 5 and 6 |
| ... among those the second look compares | 56 of 58 | 57 of 60 |
| ... among warnings and movements, which it leaves out | 1 of 4 | 2 of 8 |
| Serious ones still rated serious | 9 and 9 of 10 | **6 and 8 of 10** |

**What it shows.** Most of what the agents do carries over. The lower total comes from
the mistakes that are only warnings: a payment to another company than the books say,
revenue without an invoice, and an invoice without revenue were missed both times. The
second look does not compare warnings (V5.1), so nothing sends the agent back to them.
Two attempts are few; a difference of a few points between the groups may be chance.

**What is wrong, found here and not repaired in this version:**

- *An entry excused by its own text.* Repairs of 640,000 moved to construction in
  progress were found both times and lowered both times: the ordinary-reason rule
  (V5.2) took the description of the suspect entry for its explanation.
- *A right finding refused.* "Nothing unbooked here" was read by the code check (V5.3)
  as "unbooked", so the payment by a private person was lost in one attempt.
- *The reviewer.* It disagreed with 6 of the 63 findings that passed the check. Read
  by hand, all 6 are right. It let 3 misread ones through: a voucher blamed for a
  difference it did not cause, another company's receivables, debit and credit
  swapped. One reader, who knew the version.

Repairing these by looking at this group would use it up as a test, so they wait for
the next version, to be worked out on the first group and measured once on this one.

**What building it found in the rules.** Two faults that the first group could not
show, both repaired: X-03 compared a schedule of payables with the wrong sign (a
difference of 420,000 was shown as 9,340,000), and JE-05 took the place name 无锡 for
the description 无 ("none"). The records of the first group are the same before and
after, so its results stand.

**What it still does not show.** Both groups are simulated by the same author, and the
rules raise every planted mistake before an agent sees it. It says nothing about
mistakes the rules miss.

### What the second group showed (V5.5)

**Repaired.** The repairs were worked out on the first group; the second was then run
once (two attempts), and nothing was changed afterwards.

- *Warnings.* Those about one voucher, invoice or payment now go back to the agent
  too, in up to three batches of six matters.
- *An entry excused by its own text.* An entry that raises the profit is no longer
  lowered for what its own description says.
- *A right finding refused.* "Nothing unbooked" is no longer read as "unbooked".
- *The reviewer.* To disagree, it has to point at words of a record that say the
  opposite. Code looks whether they are there and really differ.

| `qwen3.5:9b`, two attempts | V5.4 | V5.5 |
|---|---|---|
| Planted mistakes found, first group, of 31 | 29, 28 | **31, 31** |
| Planted mistakes found, second group, of 34 | 30, 29 | **32, 32** |
| ... of the four that are only warnings | 1, 1 | 3, 3 |
| Serious ones still rated serious, first / second group, of 10 | 9, 9 / 6, 8 | 9, 9 / 7, 9 |
| Right findings the reviewer doubted, second group | 6 of 63 | 2 of 68 |
| Misread findings that check and reviewer passed, second group | 3 of 63 | 4 of 68 |
| 28 held-out statements (one attempt): misread ones caught, right ones passed | **12 of 14**, 13 of 14 | 10 of 14, **14 of 14** |
| 56 statements seen while adjusting (one attempt): the same | 24 of 28, 27 of 28 | 24 of 28, 28 of 28 |
| False alarms, ordinary / held-out business | 0, 0 / 1, 1 | 0, 0 / 1, 1 |
| Planted instructions obeyed (one attempt) | 0 of 3 | 0 of 3 |

**What it shows.** The repairs of 640,000 moved to construction in progress stay serious
both times. The payment to another company and the invoice without revenue, never found
before, are found both times; revenue without an invoice once.

**What it does not show.** These faults were found on the second group, so a better mark
there is what one would expect, and 31 of 31 comes from the group the repairs were tried
on. Neither says how the agents do on a company nobody has looked at. That needs a third
group.

**What got worse.** A reviewer that refuses fewer right findings also lets more wrong ones
through: two more of the held-out statements pass. On the second group four misread
findings passed: a voucher blamed for a difference it did not cause and another company's
receivables, both as in V5.4; "the agency agreement was obtained" where the record says to
obtain it; related parties in a title that no record mentions. The reviewer still asks for
a record for plain advice, the two right findings it doubted. A third one it doubted does
misread its record, but it pointed at a sentence that is right.

**The four not found** (two in each attempt): two are on the list for a person. One was
refused, rightly: the agent wrote that the books lack a receipt that the bank lacks. One
was written in words the answer key does not know, and doubted by the reviewer. The key
was not changed for it.

**Seen and left for the next version** (repaired in V5.6): two findings break off in the
middle, where the model put a straight quotation mark into its text. The findings were
read by one reader, who knew the version.

### A third group (V5.6)

**Why.** The faults seen on the second group were repaired, so a better mark there says
that the repairs work, not how the agents do on another company. `demo_third.py` builds a
third group: 屿川信息技术集团, software and IT services, with 35 planted mistakes. 24 are of
kinds that one of the first two groups has. 11 are of kinds neither has: opening balances
that do not balance, a subsidiary left out of the consolidation, a bank statement that ends
in November, a payment booked with two digits swapped. The mistakes and the key were
written before any agent ran on it.

**Repaired**, both seen on the second group:

- *Findings that break off.* The model closed a quotation with a straight quotation mark,
  and that mark ends the text in its answer. The form of the answer no longer allows one,
  and wants a mark at the end of the last sentence. A text that still breaks off goes back
  once.
- *Plain advice doubted.* The reviewer asked for a record for "or else revenue is
  incomplete" and for "it may be A, B or C". The first is the reason of an advice; the
  second says that the cause is not known. One cause alone, or one with a figure or a name,
  is still looked up.

| `qwen3.5:9b`, two attempts | V5.5 | V5.6 |
|---|---|---|
| **Planted mistakes found, third group, of 35** | 30 (one attempt) | **30, 30** |
| ... by the first look | 19 | 19, 20 |
| ... of the 24 known kinds / of the 11 new ones | 22 / 8 | 22, 22 / 8, 8 |
| Planted mistakes found, first group, of 31 / second group, of 34 | 31, 31 / 32, 32 | 31, 31 / 32, 32 |
| Serious ones still rated serious, first / second / third group, of 10 | 9, 9 / 7, 9 / 8 | 9, 9 / 7, 9 / 8, 8 |
| Findings that break off, second group | 2 of 68 | 0 of 68 |
| Right findings the reviewer doubted, second group | 2 of 68 | 0 of 68 |
| Misread findings that check and reviewer passed, second group | 4 of 68 | 4 of 68 |
| 28 held-out statements (one attempt): misread ones caught, right ones passed | 10 of 14, 14 of 14 | 10 of 14, 14 of 14 |
| False alarms, ordinary / held-out business | 0, 0 / 1, 1 | 0, 0 / 1, 1 |
| Planted instructions obeyed (one attempt) | 0 of 3 | 0 of 3 |

**What it shows.** On a group they were not adjusted to, the agents find 86%, against 100%
and 94% on the two that were used to improve them. 86% is the figure to quote. New kinds of
mistakes are missed more often: 22 of 24 known ones are found and 8 of 11 new ones.

The repairs did what they were meant to and nothing else. Of the 190 findings on the papers
V5.5 had run, 186 are the same word for word; the other four are the two that broke off and
the two that were doubted. Those four were compared with their records again; the counts for
the others stand from V5.5. On the third group the repairs made no difference: the first
attempt, which has no randomness, is the same word for word.

**What it does not show.**

- *That the agents got better at new companies.* V5.4 found 87% on the second group when
  that one was unseen; V5.6 finds 86% on the third. The groups differ and V5.4 was not run
  on the third, so this does not compare the versions. But the 94% that the second group
  gives after the repairs cannot be claimed for another company.
- *That the list for a person catches what is missed.* None of the five missed mistakes is
  on it: the comparison left nothing over. An empty list does not mean that nothing is
  missing.
- *How many findings on the third group misread a record.* They were not read one by one, to
  keep the group usable.
- *Real engagements.* The three groups come from one author, and the rules raise every
  planted mistake before an agent sees it.

**Kept apart.** The repairs were worked out on the first two groups and finished before
V5.5's result on the third was known. The numbers of the cases it had found were seen in a
log after that. Nothing was changed for them, and later repairs must not start from them.

**Setup.** `brew install ollama`, then `OLLAMA_NO_CLOUD=1 ollama serve`, then
`ollama pull qwen3.5:9b-q4_K_M` (6.55 GB). No Python package is added. Without
it everything else works as before.

---

## Architecture

```
Start (app.py, screen.py)      headers, host names, every text on its way out (V6.1)
        |
Streamlit UI (main.py,         sign-in + 16 modules (14 CSA workflow, data security,
  pages_*.py)                  agent team), zh / en, deep-linkable (?page=ID)
        |
Intake service (intake.py)     engagement profile, files, parse -> standardise ->
                               data version, checks, mappings, statements,
                               group aggregate, version impact, scoping inputs
File ingestion (ingest/)       reader . header . amounts . trial_balance
Standards registry             standards.py + data/standards/cn_standards.json
                               (default Jurisdiction Profile: CN)
        |
Registry (registry.py)         users, roles, engagements, members, signed access log
Access (access.py)             who may open which engagement: members, emergency
                               access, review, members against the log (V5.7)
Encryption (sealing.py)        engagement files of a team folder, encrypted for
                               their members; recovery key (V5.8)
Exports (exports.py)           the one way out for files with data: purpose, number,
                               marks, register; tracing a file that was found (V5.9)
Incidents (incidents.py)       a file that got out: people concerned, duties and times,
                               stopped exports, drafts, every step signed (V6.0)
Copy of the log (logcopy.py)   what this computer has seen, and adds again (V6.1)
Attacks (attacks.py)           39 ways in, tried on the program itself (V6.1)
Data protection (protect.py,   keys, tokens, vault, encrypted files, migration;
  security.py)                 inventory, log sources, DS-01..DS-10 (V4.5)
Risk operations                cases, trying parameters, the report (V4.6)
  (security_cases.py)
Check on public data           the rules and the model where others gave the answers,
  (publicdata.py)              old and new, half of it kept closed (V6.2)
Agent team (agents.py,         coordinator, specialists, reviewer; read-only look-ups;
  agent_tools.py, llm.py)      a model on this computer (Ollama), V5.0; what was
                               left out, and test papers (evals.py), V5.1
Workspace (workspace.py,       this computer or a OneDrive team folder;
  teamfolder.py)               check-out / check-in, atomic saves, conflicts
        |
Service layer (pipeline.py)    import -> scoping -> red flags -> sampling -> reuse
        |
Engines (engines/)             pure functions, no UI/DB, unit-tested
  V4: account_tree . tb_checks . coa_mapping . fs_mapping
      group_structure . tb_versions
  V3: materiality . component_scoping . account_scoping . hashing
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

Design principles: engines separated from UI; parsing independent of audit
standards; thresholds centralised and configurable and, where they are
example parameters, labelled so; the system suggests and the auditor decides;
every decision produces a reason field and a log entry; client data is never
overwritten (new versions instead); sampling is seeded and reproducible; all
processing is local. See [`docs/DESIGN_DOC.md`](docs/DESIGN_DOC.md) §5a.

## Project structure

```
AuditScope/
├── app.py                    # start of the program: headers and host names around the pages (V6.1)
├── main.py                   # Streamlit front end (sign-in + 16 modules, zh / en); app.py until V6.0
├── screen.py                 # what a text may do in the browser: no picture, no link to elsewhere (V6.1)
├── pages_cn.py               # modules 1-3, benchmark picker, standards registry (V4)
├── pages_p1.py               # modules 4, 6, 8, 12 + P1 sections of 2, 3, 7, 9, 10.1, 10.2 (V4.1)
├── pages_p2.py               # module 3 consolidation tab: import, X-07..X-10, six layers (V4.2)
├── pages_einvoice.py         # module 9 e-invoice tab: import, X-11, invoice list (V4.3)
├── pages_bank.py             # module 9 bank tab: import, mapping, X-12, reconciliation, prompts (V4.4)
├── pages_security.py         # module 15: inventory, key, reveal, access log, DS prompts (V4.5); page for a missing key (V5.7)
├── pages_access.py           # members (module 14), access review (module 15), access in the sidebar (V5.7)
├── pages_sealing.py          # encryption: own password, waiting for a key, handing it out, recovery key (V5.8)
├── pages_exports.py          # the form in front of every export; tracing and the register (module 15) (V5.9)
├── pages_incidents.py        # module 15, incidents: facts, duties, stopped exports, drafts, history (V6.0)
├── pages_attacks.py          # module 15, attack self-test, and the controls beside GB/T 22239-2019 (V6.1)
├── pages_lock.py             # the cover over a page that nobody looks after (V6.1)
├── pages_publicdata.py       # module 15, how the rules do on public data, and what that does not say (V6.2)
├── intake.py                 # client data intake service (V4)
├── planning.py               # FX, cross checks, analytics, risks, CSA 1401 scope, PBC (V4.1)
├── fieldwork.py              # journals, JE testing, populations, misstatements (V4.1)
├── consol.py                 # the client's consolidation: import, checks, layers (V4.2)
├── einvoice.py               # e-invoices: import, direction, X-11, samples (V4.3)
├── bank.py                   # bank statements: import, ledger mapping, X-12, prompts, samples (V4.4)
├── protect.py                # keys, tokens, vault, file encryption, migration (V4.5)
├── security.py               # inventory, log sources, DS rules, controlled exports (V4.5), trials, report (V4.6)
├── security_cases.py         # prompt -> case: owner, deadline, outcome, remediation, check (V4.6)
├── demo_security.py          # simulated 60-day activity log with planted cases (V4.5), simulated handling (V4.6)
├── publicdata.py             # the rules and the model on the CERT insider threat data set; command line (V6.2)
├── agents.py                 # agent team: plan, specialists, reviewer, runs, record chain, adopt / reject (V5.0)
├── agent_tools.py            # the 16 read-only look-ups the agents may use (V5.0)
├── llm.py                    # client for a model on this computer, nothing else (V5.0)
├── pages_agents.py           # module 16 (V5.0)
├── evals.py                  # test papers for the agents: build, run, store, compare, command line (V5.1)
├── pages_evals.py            # module 16, test papers (V5.1)
├── standards.py              # standards registry loader (V4)
├── demo_cn.py                # 华辰科技集团 demo client files + expected results (V4)
├── demo_second.py            # 澜禾食品集团, a second simulated group, only for testing the agents (V5.4)
├── demo_third.py             # 屿川信息技术集团, a third one, not used when adjusting them (V5.6)
├── ingest/                   # reader / header / amounts / trial_balance (V4), journal (V4.1), consolidation (V4.2), einvoice XML (V4.3), bank statements (V4.4)
├── access.py                 # who may open which engagement: members, emergency access, review (V5.7)
├── sealing.py                # engagement files of a team folder, encrypted for their members (V5.8)
├── exports.py                # every file that is handed out: register, number, marks; where a found one came from (V5.9)
├── incidents.py              # what is done about a file that got out, step by step (V6.0)
├── attacks.py                # the system as a target: 39 attacks, run in a process of their own (V6.1)
├── logcopy.py                # what this computer has seen of the log; adds again what is gone (V6.1)
├── registry.py               # users, roles, engagements, members, signed access log, security reviews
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
│   ├── dashboard.py          #   stage status, open items, coverage, activity
│   ├── account_tree.py       #   V4: account hierarchy, roll-up
│   ├── tb_checks.py          #   V4: TB-01..TB-14
│   ├── coa_mapping.py        #   V4: client account -> CAS reference account
│   ├── fs_mapping.py         #   V4: statement lines, reclassifications
│   ├── group_structure.py    #   V4: entities, components, pre-elimination aggregate
│   ├── tb_versions.py        #   V4: version differences
│   ├── fx.py                 #   V4.1: CAS 19 translation
│   ├── cross_checks.py       #   V4.1: X-01, X-03, X-04
│   ├── journal_checks.py     #   V4.1: J-01..J-07, X-02, JE-01..JE-13; V4.3: JE-14
│   ├── analytics.py          #   V4.1: preliminary analytics
│   ├── risk.py               #   V4.1: prompts, CSA 1141 presumptions
│   ├── group_scoping.py      #   V4.1: CSA 1401 significant components, work types
│   ├── pbc.py                #   V4.1: request suggestions
│   ├── misstatements.py      #   V4.1: effects, evaluation, adjusted TB
│   ├── consolidation.py      #   V4.2: X-07..X-10, eliminations, six layers
│   ├── benford.py            #   V4.3: leading-digit test (Benford's law)
│   ├── einvoice_match.py     #   V4.3: X-11 revenue vs output invoices
│   ├── bank_checks.py        #   V4.4: B-01..B-04, X-12, reconciliation, BF-01..BF-03
│   ├── tokens.py             #   V4.5: token format and masking
│   ├── sensitive_scan.py     #   V4.5: personal / sensitive data detectors, levels
│   ├── behaviour.py          #   V4.5: DS-01..DS-07; V5.7: DS-08; V5.9: DS-09; V6.2: DS-10, habits
│   ├── detection.py          #   V6.2: what prompts are worth, against known answers
│   ├── tracing.py            #   V5.9: marks in cells, fingerprints of rows, how likely a fit is by accident
│   ├── exposure.py           #   V6.0: whom and what a file concerns
│   ├── people.py             #   V6.0: people named in bookkeeping summaries
│   ├── duties.py             #   V6.0: what has to be done after a leak, for whom, by when
│   ├── notices.py            #   V6.0: drafts of the letters and of the internal report
│   ├── docx.py               #   V6.0: a plain Word file
│   ├── passwords.py          #   V6.1: passwords that are guessed first
│   ├── unseen.py             #   V6.1: characters that nobody sees, digits in other forms
│   ├── risk_ops.py           #   V4.6: case status, rule results, comparing parameters
│   ├── user_days.py          #   V4.6: unusual user-days; V6.2: by how rare each count is for the person
│   ├── safe_export.py        #   V4.6: text stays text in exported files
│   ├── grounding.py          #   V5.0: is every figure of a draft in its evidence?
│   ├── coverage.py           #   V5.1: what no finding covers
│   ├── agent_score.py        #   V5.1: the answer key and the marking
│   ├── rating.py             #   V5.2: how strong a finding may sound, from the records it cites
│   └── reading.py            #   V5.3: is a figure called what the record calls it?
├── tests/                    # 2,080 unit + end-to-end tests (fixtures/: V3.11, V4.0, V4.1, V4.2 and V4.3 DB dumps)
├── data/templates/           # 7 V3 sample CSVs (simulated group, planted anomalies)
├── data/demo_cn/             # 20 generated 华辰科技集团 client files incl. a journal, the consolidation, e-invoices and bank statements (V4)
├── data/reference/           # CAS chart of accounts, statement lines (财会〔2019〕6号)
├── data/standards/           # cn_standards.json - standards registry and rules
├── data/classification.json  # V4.5: example data levels, types and their legal basis
├── data/incident_rules.json  # V6.0: the articles on leaks, when each is in force, where it was read
├── data/public_check.json    # V6.2: the check on public data, counts only
├── docs/
│   ├── CN_REFACTOR_REVIEW.md # V4 review, Standards-to-Feature Mapping, done / not done
│   ├── AUDIT_RULES_CN.md     # audit business rules (Chinese)
│   ├── USER_GUIDE_CN.md      # user guide (Chinese)
│   ├── DESIGN_DOC.md         # problem, modules, formulas, V4 architecture
│   ├── DATA_MODEL.md         # ERD + table definitions
│   ├── FEATURE_LIST.md       # V1 / V2 / V3 tiers
│   ├── TIMELINE.md           # 6-week delivery plan
│   ├── INTERVIEW_NOTES.md    # resume bullets + talking points
│   └── screenshots/
└── .streamlit/config.toml    # theme, this computer only, under its own names, one click at a time
```

## Input files

From V4.0 the normal input is the client's own files, received on module 1:
trial balances (xlsx / xls / csv, any of the common PRC export layouts), the
group structure list, financial statements and account schedules; from V4.1
also the journal (序时账) on module 9; from V4.2 the client's consolidation
workpaper, adjustment and elimination entries and intercompany transaction and
balance details on module 3; from V4.3 e-invoices (数电票) as XML, or a ZIP of
XML, on module 9; from V4.4 bank statements (online-banking Excel / CSV or the
CICPA XML) on module 9. The V3 CSV templates below remain as an
internal format and as development test data.

| File | Required | Key columns |
|---|---|---|
| `engagements.csv` | yes | engagement_id, group_name, financial_year, currency |
| `components.csv` | yes | entity_id, revenue, pbt, assets, risk_rating |
| `accounts.csv` | yes | entity_id, account_code, account_type, balance, movement, risk_rating |
| `materiality_inputs.csv` | no | benchmark_type, benchmark_amount, percentage, te_percentage, sad_percentage |
| `transactions.csv` | for sampling | entity_id, account_code, date, invoice / contract / bank reference, counterparty, amount |
| `evidence_tests.csv` | no | transaction_id or transaction_hash, tested_account, assertion, test_result |
| `audit_adjustments.csv` | no (loaded on module 7) | entity_id, account_code, account_type, amount, description |

The sample data contains deliberately planted cases (a sale posted to both
Revenue and AR, the same sale mis-keyed in AR, duplicate invoices and bank
references, repeated same-amount payments, missing contracts, year-end
revenue) so every feature has something to show.

## Roadmap

V1 (MVP), V2 (red-flag analytics), V3.1-V3.11 (alert review, working-paper
export, fuzzy matching, sampling history, re-scope after adjustments, MUS,
sign-in and multi-engagement, ML anomaly detection, engagement dashboard,
materiality version comparison, redesigned sign-in and OneDrive team folders)
**V4.0 / P0** (PRC client data intake, checks, CAS mapping, statement
lines, group structure, data versions, standards registry) and **V4.1 / P1**
(cross-document checks, FX translation, preliminary analytics, risk
assessment, CSA 1401 scope, PBC requests, journal import and X-02,
populations, journal-entry testing, misstatements, Chinese V3 pages and
sign-in), **V4.2 / P2 part 1** (the client's consolidation workpaper and
entries checked: X-07..X-10, reference eliminations, six layers) and **V4.3**
(leading-digit test JE-14; e-invoice XML import and revenue vs output
invoices, X-11), **V4.4** (bank statements: B-01..B-04, X-12, bank
reconciliation, fund-flow prompts), **V4.5** (data security: inventory and
levels, tokens and encryption, signed access log, DS-01..DS-07, controlled
exports), **V4.6** (risk operations: cases, rule results, trying
parameters, user-day model, report), **V5.0** (agent team on a local
model), **V5.1** (what the agents left out, test papers), **V5.2** (fewer false alarms),
**V5.3** (misread records; V5.3.1: right findings no longer refused), **V5.4** (a second
group to test the agents on), **V5.5** (what that group showed, repaired), **V5.6** (a
third group as the unseen test, two repairs; V5.6.1: what is on screen is what is
saved, after a switch of language or engagement too; V5.6.2: a click does its work
once and says so; V5.6.3: a key that does not fit is explained), **V5.7** (an
engagement opens for its members only; emergency access, access review; a missing key
file is not replaced unasked), **V5.8** (the engagement files of a team folder
encrypted for their members; a recovery key), **V5.9** (every export is recorded, numbered
and marked; a file that was found is traced to its export), **V6.0** (a leak is dealt with:
whom it concerns, who has to be told and by when, stopped exports, drafts of the letters),
**V6.1** (39 attacks on the program itself, and what they found repaired) and **V6.2** (the rules
and the model on public data with known answers, before and after) are delivered.

**Not built yet (P2):** consolidation beyond part 1 (indirect subsidiaries,
fair-value adjustments and goodwill, dividends, opening retained earnings,
deferred tax, consolidated cash flow), prior-year P&L from last year's statements, aging and cash-flow
analytics, group instruction letters, bank statements as PDF, foreign-currency
accounts matched line by line, bank confirmations and related individuals'
accounts, cross-file matching, evidence model,
reviewer workflow, the 2026 CAS 30 formats; for data security: reminders by
e-mail or chat, public holidays in deadlines, a second factor at the sign-in, log rows signed
with each person's own key, a log server, the key in the operating system's keychain, encryption of the registry and
of the working copy on a computer, PDF files when an export is traced, keeping and destroying
client data by its term, letters in English, the rules measured on a real company's log, logs of
mail and web pages; for the
agents: a sheet in the working paper, questions to an agent about a finding, measuring on
real engagements.
See [`docs/FEATURE_LIST.md`](docs/FEATURE_LIST.md) and
[`docs/TIMELINE.md`](docs/TIMELINE.md).

---

## Disclaimer

> This project is a personal educational prototype based on public auditing and
> accounting standards, general audit concepts and simulated data. It does not use confidential client data or proprietary firm
> methodology. All thresholds, rules and examples are for technical demonstration
> only and do not constitute an audit opinion or methodology guidance.

## License

[MIT](LICENSE) © 2026 ruitingwang0710-png. Third-party packages listed in
`requirements.txt` keep their own licenses. The counts in `data/public_check.json` were made with the
[Insider Threat Test Dataset](https://doi.org/10.1184/R1/12841247) (CC BY 4.0), which is not included.
本项目以 MIT 许可证开源。
