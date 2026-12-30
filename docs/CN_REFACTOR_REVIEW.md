# AuditScope V4 — 中国审计准则下的集团审计辅助系统：审查结果与 P0、P1、P2（第一部分）实施记录

审查日期：2026-12-05。审查对象：V3.11（提交 `cff4cfc`）全部代码、15 个引擎、数据库结构与 139 项测试。
本文件记录审查结论、准则与功能的对应关系、已完成与未完成的工作。准则状态以
`data/standards/cn_standards.json`（准则库）为准。

---

## 一、审查结果（10 项）

### 1. 与中国注册会计师实际审计流程的主要差异

| V3.11 的做法 | 实际工作中 | V4.0 处理 |
|---|---|---|
| 必须先准备 6 个符合数据库结构的 CSV 才能开始 | 项目在承接后即建立，资料陆续到达、格式各异、经常不完整 | 项目信息由审计人员录入；资料缺失时可以开始工作并列出缺失清单（P0 已完成） |
| `components.csv` 直接给出各组成部分收入、利润、资产 | 收到的是各公司财务软件导出的科目余额表（用友、金蝶、NC、SAP 等） | 原始 Excel/CSV 导入 → 标准化余额表 → 科目映射 → 报表项目 → 组成部分数据（P0 已完成） |
| 法律实体 = 组成部分 | 组成部分由集团项目组确定，可能是一个或多个法律实体，也可能是业务板块 | 法律实体、审计组成部分分开保存，一个组成部分可含多个实体（P0 已完成） |
| 一次性导入，覆盖旧数据 | 客户会提供更新版余额表，需知道哪些已完成的工作受影响 | 每次导入形成新数据版本，旧版本保留，提示对重要性、范围的影响（P0 已完成） |
| 9 个按技术功能划分的页面 | 按审计阶段推进，各阶段可反复更新 | 14 个按审计流程划分的模块，未开发的模块只在侧边栏标注“规划中”，不做空页面 |

### 2. 与中国注册会计师审计准则的主要差异

- **第1401号（集团审计）**：V3.11 以“贡献比例 >15% 全面审计、5%–15% 特定范围”自动决定范围，
  并把这一比例写成规则。现行第1401号以“重要组成部分”（财务重大性，或可能存在导致集团财务报表
  重大错报的特别风险）为核心概念，具体比例属于职业判断。V4.0 已将 15%/5% 明确标为
  **示例参数（事务所政策）**，页面提示其不是准则规定；按“重要组成部分”两个维度重建范围模块列入 P1。
- **第1401号征求意见稿（2024-09-30）**：取消“重要组成部分”、引入“组成部分实际执行的重要性”
  和“汇总风险”，但尚无生效日期。准则库将其标为 Exposure Draft，系统不将其作为现行要求。
- **第1221号（重要性）**：准则未规定固定百分比。V3.11 页面把 5%/10% 等写成默认值且无说明；
  V4.0 标注为示例参数，基准改为可从科目余额表映射结果中选择，并记录基准来源。
- **第1131号（审计工作底稿）**：原始文件未保存；V4.0 保存原始文件及 SHA-256 哈希，标准化后的
  每一行可追溯到原文件、工作表和行号。
- **第1331号（首次审计的期初余额）**：期初与上期期末核对（TB-05）只是数据核对，
  不替代准则要求的审计程序，页面与规则说明均已注明。
- **第1141号（舞弊）**：异常提示与机器学习排名只作为需要审计人员处理的提示，不等于确认舞弊或错报；
  现有设计符合这一点，予以保留。
- **第1251号（错报评价）**：仪表板中“ISA 450”引用改为“第1251号”；完整错报管理列入 P1。

### 3. 与中国企业会计准则及常见财务数据格式的差异

- V3.11 使用自定义科目编码（REV4000、AR1200），没有中国会计科目体系，也没有财务报表项目。
  V4.0 内置参考科目表（`data/reference/cas_accounts.csv`，依据《企业会计准则应用指南——附录
  会计科目和主要账务处理》，103 个一级科目）和报表项目表（`fs_lines.csv`，依据
  财会〔2019〕6号一般企业财务报表格式附件2，77 个项目）。
- 中国财务软件的导出格式：多行合并表头、期初/本期/本年累计/期末 × 借/贷、单列余额加方向列、
  带符号单列、万元单位、千分位、括号负数、GBK 编码、合计行、表尾签字、隐藏行列、公式无缓存值。
  V4.0 均已支持并有测试。
- 报表列报：往来科目明细的反向余额重分类、抵减科目（坏账准备、累计折旧）、研发费用从管理费用
  单独列示、未结转损益并入未分配利润、一年内到期的非流动负债提示。V4.0 已实现前四项，最后一项
  标记为待确认。
- **2026 年修订的第30号准则**（财会〔2026〕11号）按企业类型分阶段于 2027 / 2029 / 2030 年施行，
  新报表格式截至核对日尚未发布。系统继续使用 2019 年格式，待格式发布后增加新的 `format_version`。

### 4. 可以继续使用的代码模块

全部保留，未重写：`materiality`、`materiality_compare`、`component_scoping`、`account_scoping`、
`hashing`、`sampling`、`mus`、`evidence_reuse`、`red_flags`、`alert_review`、`fuzzy_match`、
`sampling_history`、`rescope`、`anomaly`、`dashboard`，以及登录、角色、多项目、OneDrive 团队文件夹、
Excel 底稿导出。这些引擎是不依赖界面和数据库的纯函数，算法本身与司法辖区无关；
需要调整的是**输入从哪里来**和**参数如何标注**，而不是算法。

### 5. 需要调整的数据模型

新增 10 张表并对 3 张已有表增量加列（详见 `docs/DATA_MODEL.md` 第 V4 节）：

- `source_files`、`source_blobs`：原始文件、哈希、文件类型、资料阶段；
- `legal_entities`、`audit_components`、`component_entities`：法律实体与组成部分分离；
- `tb_datasets`、`tb_lines`：标准化科目余额表及其数据版本；
- `validation_results`、`validation_followups`：检查结果与管理层解释、审计人员回应；
- `account_mappings`：客户科目 → 参考科目 → 报表项目，含状态和决定人；
- `engagements` 增加客户名称、期间、企业类型、上市状态、审计类型、首次/连续审计等 19 列；
- `components`、`accounts` 增加 `source`（`tb` = 由科目余额表生成），`materiality_versions`
  增加 `benchmark_source`。

迁移只增不删，V3.11 数据库可直接打开（有测试与真实数据库副本验证）。

### 6. 需要调整的用户界面

- 14 个审计流程模块，中文为默认语言，可切换英文；
- 新的“客户资料接收”：项目信息、资料接收（缺失清单）、集团架构、科目余额表导入（字段识别 +
  人工字段映射 + 单位/方向/期间设置 + 预览 + 确认）；
- 新的“数据校验及科目映射”：检查矩阵、问题跟进、映射确认、报表、版本比较；
- 新的“集团财务数据”：按实体/组成部分/板块的抵销前汇总，生成范围确定数据；
- 原有页面保留，标题和导航改为模块编号；重要性页面可直接从余额表选择基准。

原有页面正文（抽样、红旗、模糊匹配、证据复用等）和登录页仍为英文，完整本地化列入 P1（V4.1 已完成，范围及例外见“已完成（P1，V4.1）”）。

### 7. 需要修改的审计业务算法

| 模块 | 审查结论 | V4.0 处理 | 后续 |
|---|---|---|---|
| Materiality | 公式合理；百分比无依据说明；基准来自上传 CSV | 标注示例参数；基准从映射后的余额表计算并记录来源；增加“费用”“其他”基准 | — |
| Group Scoping | 15%/5% 被当作规则；无“重要组成部分”概念 | 标注示例参数；数据改由余额表生成 | P1：按财务重大性 / 特别风险识别重要组成部分，审计人员确定工作类型 |
| Sampling | 统计与非统计抽样可重复，算法正确；“目标项目”与“审计抽样”未区分（第1314号） | 保留 | P1：区分选取特定项目与审计抽样；总体须来自已勾稽的序时账 |
| Evidence Reuse | 认定覆盖逻辑合理；认定名称为英文且未完全对应第1211号认定分类 | 保留 | P2：证据—交易—认定—程序模型 |
| Red-Flag Analytics | 规则阈值是产品参数；结果作为提示，符合第1141号 | 保留 | P1：期末异常分录、跨期收入等中国常见场景 |
| Fuzzy Matching | 与审计准则无关的通用算法 | 保留 | P2：跨科目、跨文件匹配 |

### 8. 建议的目标架构（已按此实施 P0）

```
界面层        main.py（原有模块；V6.0 及以前为 app.py）+ pages_cn.py（模块 1–3、准则库）
服务层        intake.py（项目、文件、导入、校验、映射、报表、集团、版本、范围数据）
              pipeline.py（原有流程）
文件解析层    ingest/reader.py  ingest/header.py  ingest/amounts.py  ingest/trial_balance.py
业务引擎      engines/account_tree  tb_checks  coa_mapping  fs_mapping  group_structure  tb_versions
              （新增，纯函数）+ 原有 15 个引擎
准则库        standards.py + data/standards/cn_standards.json（默认 Jurisdiction Profile：CN）
参考数据      data/reference/cas_accounts.csv  fs_lines.csv
持久层        db.py（SQLite，增量迁移）
导出层        workpaper.py
```

数据解析不依赖准则；准则只在准则库和规则说明中出现；百分比等参数与算法分离。

### 9. 分阶段实施计划

- **P0（本次完成）**：项目创建、中文余额表导入、表头识别、人工字段映射、单位、借贷方向、多级科目、
  标准化余额表、14 项检查、科目映射、报表项目映射、集团架构、实体与组成部分区分、数据版本、
  与重要性及范围模块连接、准则库、华辰科技集团模拟数据。
- **P1**：初步分析程序（模块 4）、风险评估（模块 6）、按第1401号重建范围、客户资料清单（模块 8）、
  序时账导入及与余额表勾稽、抽样区分特定项目与审计抽样、错报管理（模块 12）、原有页面中文化。
- **P2**：跨科目/跨文件匹配、证据关联与复用模型、合并抵销分析（V4.2 已完成第一部分：检查客户的
  合并底稿及抵销分录，见“已完成（P2 第一部分，V4.2）”；V4.3 增加首位数字检验及数电票与收入核对，
  见“已完成（V4.3）”；V4.4 增加银行流水导入、流水与账面逐笔核对及余额调节表，见“已完成（V4.4）”）、高级错报评价、完整底稿、复核流程、
  细化权限、2026 年第30号准则新报表格式。

### 10. 需要审计人员专业判断的问题

见本文末“待确认的专业判断问题”。

---

## 二、Standards-to-Feature Mapping

“依据类型”说明规则与准则的关系，避免把示例参数说成准则要求：

- **准则要求的系统支持**：系统帮助记录或执行准则要求的工作，不替代审计人员判断；
- **会计准则列报要求的系统支持**：依据财务报表格式文件；
- **实务做法**：常见审计实务，非准则直接规定；
- **示例参数（事务所政策）**：数值由事务所或项目组设定；
- **系统设计**：产品设计选择。

| 准则 | 相关要求（概括） | 系统功能 | 规则 | 依据类型 | 测试 |
|---|---|---|---|---|---|
| 第1111号 业务约定 / 第1121号 质量管理 / 第1201号 计划审计工作 | 承接、独立性、约定条款、总体审计策略 | 项目信息：企业类型、审计类型、首次/连续、承接与独立性状态（只记录，不生成结论） | ENG-01 | 准则要求的系统支持 | `test_intake.py::test_engagement_setup_saves_profile` |
| 第1131号 审计工作底稿 | 底稿记录执行的程序、获取的证据、得出的结论，可追溯 | 原始文件与哈希；行级来源（文件、工作表、行号）；数据版本；状态变更日志；Excel 底稿 | VER-01、WF-02、WP-01 | 准则要求的系统支持 / 系统设计 | `test_intake.py::test_new_version_keeps_old_and_reports_impact`、`test_workpaper.py` |
| 第1301号 审计证据 | 评价信息的相关性和可靠性（含被审计单位生成的信息的准确性和完整性） | 14 项余额表检查；“通过”仅表示勾稽一致 | TB-CHK | 实务做法 | `test_tb_checks.py` |
| 第1331号 首次审计业务涉及的期初余额 | 获取期初余额的审计证据 | TB-05 上期期末 = 本期期初（数据核对，不替代审计程序） | TB-05 | 实务做法 | `test_tb_checks.py::test_prior_year_closing_vs_opening` |
| 第1221号 重要性 | 确定财务报表整体重要性和实际执行的重要性；修改时记录 | 基准从余额表计算并记录来源；百分比为用户参数；版本与修改原因 | MAT-01、MAT-02、MAT-03 | 示例参数 / 实务做法 / 准则要求的系统支持 | `test_materiality.py`、`test_intake.py::test_scoping_bridge_and_benchmarks`、`test_materiality_compare.py` |
| 第1401号 集团审计（现行） | 识别组成部分、重要组成部分；确定对组成部分执行的工作类型；了解合并过程 | 法律实体与组成部分分离；不按持股比例自动判断合并范围；组成部分为建议，须审计人员确认 | GRP-01 | 准则要求的系统支持 | `test_group_structure.py` |
| 第1401号 | 同上 | 15%/5% 范围阈值 | SCOPE-01 | 示例参数（事务所政策） | `test_component_scoping.py` |
| 第1211号 / 第1231号 | 识别评估重大错报风险并应对 | 账户范围按实际执行的重要性、明显微小错报临界值和审计人员录入的风险等级给出建议 | SCOPE-02 | 示例参数（事务所政策） | `test_account_scoping.py` |
| 第33号 合并财务报表 / 第1401号 | 合并范围以控制为基础；合并过程 | 按实体/组成部分/板块汇总，标明“抵销前汇总，不是合并报表” | GRP-02 | 系统设计 | `test_group_structure.py::test_aggregation_is_labelled_pre_elimination` |
| 第19号 外币折算 | 境外经营报表折算 | 记账本位币非人民币且尚未录入汇率时，汇总标识为不完整，不计入 | GRP-03 | 实务做法 | `test_group_structure.py::test_foreign_currency_entity_is_flagged`、`test_demo_cn.py::test_foreign_entity_without_rates_is_flagged_not_summed` |
| 第19号 外币折算 | 资产负债按期末汇率、权益按历史汇率、收支按平均汇率，差额计入其他综合收益 | 审计人员录入汇率及来源后折算；期初未分配利润人民币金额缺失时近似折算并提示（P1） | FX-01 | 准则要求的系统支持 | `test_p1_engines.py::test_translation_rates_and_oci_difference`、`test_p1_demo.py::test_translation_follows_cas19` |
| 第1301号 审计证据 / 第1401号 / 第33号 | 被审计单位生成信息的准确性和完整性；集团内部往来 | 跨资料勾稽 X-01 – X-06，差异记录跟进（P1） | XCHK-01 | 实务做法 | `test_p1_demo.py::test_cross_document_checks_find_the_planted_differences` |
| 第33号 合并财务报表 / 第1401号（了解合并过程，对合并调整及抵销执行程序） | 合并以控制为基础；抵销母公司投资与子公司权益、内部往来及交易、未实现损益；确认少数股东权益及损益 | 检查客户编制的合并：X-07 单体数据、X-08 底稿运算及平衡、X-09 分录与底稿、X-10 按客户资料重算的抵销参考金额；六层数据分开列示；不代为编制合并报表（P2，V4.2） | CONS-01 | 准则要求的系统支持 / 实务做法 | `test_p2_demo.py`、`test_p2_consolidation.py` |
| 第1301号 / 第1141号 | 会计分录测试所用数据的完整性 | 序时账导入（保留原始行号、按凭证延续）、J-01 – J-07、与余额表发生额勾稽 X-02（P1） | JNL-01 | 实务做法 | `test_p1_demo.py::test_missing_voucher_gap_and_x02_difference` |
| 第1211号 / 第1313号 | 风险评估程序包括分析程序 | 比较、比率、结构、异常关系；不构成实质性分析程序；阈值为示例参数（P1） | ANA-01、ANA-02 | 准则要求的系统支持 / 示例参数 | `test_p1_demo.py::test_analytics_compare_with_prior_and_say_what_is_missing` |
| 第1211号 / 第1231号 | 识别和评估两个层次的重大错报风险；特别风险；应对 | 风险登记表、识别提示（转为风险或记录理由）、风险等级同步至范围和抽样（P1） | RISK-01、RISK-03 | 准则要求的系统支持 / 示例参数 | `test_p1_demo.py::test_prompt_to_risk_and_dismissal` |
| 第1141号 | 收入确认舞弊风险假定；管理层凌驾于控制之上；会计分录测试 | 两项事项必须记录，凌驾风险不能关闭，推翻假定需依据；JE-01 – JE-13 以凭证为单位提示，缺字段规则显示未运行（P1） | RISK-02、JET-01 | 准则要求的系统支持 / 实务做法 | `test_p1_demo.py::test_csa1141_presumptions_are_recorded_and_override_cannot_be_closed`、`test_p1_demo.py::test_planted_journal_entries_are_flagged` |
| 第1141号 / 第1313号 | 会计分录测试；分析程序识别异常 | 首位数字检验（本福特定律）：按科目及借贷方向，首位、前两位数字，逐个数字 z 检验及 MAD，显示随机误差下的预期 MAD；JE-14 只提示偏高数字所在数量级内的分录行（V4.3） | JET-02 | 实务做法 | `test_v43_engines.py::test_je14_flags_the_band_not_every_line_with_the_digits`、`test_v43_demo.py::test_je14_flags_the_claims_just_under_the_approval_limit` |
| 第1301号 审计证据 / 第1141号（收入确认舞弊风险假定） | 被审计单位生成信息的准确性和完整性；外部证据较内部证据可靠 | 数电票 XML 导入（按公开资料的元素名，非官方规范）；序时账全部收入凭证与销项发票逐笔核对 X-11（跨期、收入无发票、发票无收入、金额、购买方、红字发票）；样本显示核对结果，记录测试时作为证据（V4.3） | XCHK-02 | 实务做法 | `test_v43_engines.py::test_matching_rules_and_their_basis`、`test_v43_demo.py::test_x11_finds_every_planted_difference` |
| 第1301号 审计证据 / 第1141号 / T/CICPA 0104—2023 | 外部证据较内部证据可靠，审计人员亲自获取；银行流水数据项及格式 | 网银 Excel / CSV 及中注协 XML 银行流水导入；流水检查 B-01 – B-04（余额连续、期间覆盖、流水号重复、对方信息）；全部流水与序时账银行存款分录逐笔核对 X-12（未达账项、漏记、串户、第三方回款、期末余额）及余额调节表草稿；资金流水提示 BF-01 – BF-03（参考发行类第5号 5-15）；样本显示核对结果，记录测试时作为证据（V4.4） | XCHK-03 | 实务做法 | `test_v44_engines.py::test_continuity_finds_the_missing_row`、`test_v44_engines.py::test_entry_booked_to_the_wrong_account`、`test_v44_demo.py::test_balances_and_reconciliation` |
| 第1401号（现行） | 重要组成部分（财务重大性；特别风险）；工作类型；组成部分重要性 | 两项分别判断并记录理由，工作类型由项目组选择，组成部分重要性低于集团重要性，修改留痕；15% 提示为示例参数（P1） | SCOPE-03、SCOPE-04 | 准则要求的系统支持 / 示例参数 | `test_p1_demo.py::test_scope_decision_rules_and_versions`、`test_p1_engines.py::test_decision_validation` |
| 第1201号 / 第1312号 | 计划审计工作；获取资料 | 客户资料清单：建议附原因，状态及跟进记录，中文 / 双语导出（P1） | PBC-01 | 实务做法 | `test_p1_demo.py::test_pbc_suggestions_have_reasons_and_requests_keep_a_log` |
| 第1314号 | 定义总体及抽样单位、总体完整性；选取特定项目不属于审计抽样 | 总体定义、排除项目记录、与余额表核对；选样方式标签（P1） | POP-01、SAMP-03 | 准则要求的系统支持 | `test_p1_demo.py::test_population_is_reconciled_before_sampling`、`test_p1_engines.py::test_specific_items_are_not_sampling` |
| 应用指南附录 会计科目 | 一级科目体系 | 客户科目 → 参考科目映射（编码、名称、同义词、历史、跨公司、模糊）；只建议不自动确认 | MAP-01 | 系统设计 | `test_coa_mapping.py` |
| 第30号（2014）/ 财会〔2019〕6号 | 报表项目及列报 | 参考科目 → 报表项目；按一级科目汇总、抵减科目、未结转损益并入未分配利润、研发费用单独列示 | MAP-02 | 会计准则列报要求的系统支持 | `test_fs_mapping.py` |
| 财会〔2019〕6号 / 第14号 / 第22号 | 往来款项按性质列示 | 明细反向余额重分类；缺明细时标记待确认；一年内到期部分标记待确认 | MAP-03 | 实务做法 | `test_fs_mapping.py::test_opposite_balances_are_reclassified_from_detail` |
| 第1314号 审计抽样 | 样本设计、规模、选取、评价 | 固定种子、MUS 样本量与推断错报上限 | SAMP-01、SAMP-02 | 实务做法 | `test_sampling.py`、`test_mus.py` |
| 第1141号 舞弊 | 保持职业怀疑，评价舞弊风险因素 | 红旗规则与 ML 排名只作提示，须审计人员处理 | RF-01、ML-01 | 实务做法 / 系统设计 | `test_red_flags.py`、`test_anomaly.py` |
| 第1251号 错报评价 | 累积识别出的错报，评价未更正错报 | 审计调整单独保存，不覆盖客户原始余额；仪表板比较累计错报与重要性 | MIS-01 | 准则要求的系统支持 | `test_rescope.py`、`test_dashboard.py` |
| 第1251号 / 第1401号 | 区分错报类型，单独及汇总评价未更正错报，考虑金额和性质 | 错报清单（AJE / RJE / DIS）、净额与绝对值、列报披露错报单独评价、复核人不能是编制人、调整后余额表（P1） | MIS-02 | 准则要求的系统支持 | `test_p1_demo.py::test_misstatement_summary_and_adjusted_tb`、`test_p1_engines.py::test_disclosure_items_are_evaluated_separately` |
| 第1131号 | 底稿记录 | Excel 底稿增加 16 张计划及执行阶段工作表，复核前标注草稿（P1） | WP-02 | 准则要求的系统支持 | `test_p1_demo.py::test_dashboard_status_and_workpaper_sheets` |

规则与测试的对应关系由 `tests/test_standards.py` 自动检查：每条规则引用的测试文件和函数必须存在，
含百分比的规则必须标为“示例参数（事务所政策）”，征求意见稿不能被规则引用为现行准则。

---

## 三、准则核对记录（2026-12-05）

依据财政部、中注协公开页面核对；准则库中 `verified: false` 的条目尚未在官方页面直接确认。

| 事项 | 结论 |
|---|---|
| 第1401号现行版本 | 2019 年修订内容，经财会〔2022〕36号随附修订，2023-07-01 起执行；术语“重要组成部分”“组成部分重要性”为现行 |
| 第1401号征求意见稿 | 中注协 2024-09-30 发布，意见截止 2024-11-15，无生效日期；仅作参考 |
| 第1221号 | 财会〔2019〕5号，2019-07-01 起执行 |
| 第30号（2026 年修订） | 财会〔2026〕11号（2026-07-24 签发、2026-08-05 发布）；境内外同时上市及境外上市企业 2027-01-01，A 股上市公司 2029-01-01，其他企业 2030-01-01，允许提前执行；新报表格式尚未发布 |
| 一般企业财务报表格式 | 财会〔2019〕6号附件2；执行 2026 年修订版第30号前继续适用 |

未能确认的事项（如实记录）：

- 财会〔2022〕36号随附修订的 23 项准则清单是按中注协各准则修订日期推断的，未打开通知附件核对；
- 一个第三方网站显示 36号文件 2026-10-10 失效，官方页面未找到相应废止文件；中注协 2026-10-10 的
  通知涉及审计数据规范，不是审计准则；
- 第30号征求意见稿文号（财办会〔2025〕51号）及意见截止日期只见于二手资料；
- 新利润表取消营业外收支等说法未在官方文本中确认；
- 第6、18、28、36号企业会计准则的修订情况未在官方页面确认。

---

## 四、完成情况

### 已完成（P0）

| 功能 | 位置 | 测试 |
|---|---|---|
| 项目创建（无需 CSV）、项目信息 | 模块 1 · 项目信息；`intake.save_profile` | `test_intake.py` |
| 原始文件保存、哈希、重复文件识别、缺失资料清单 | 模块 1 · 资料接收 | `test_intake.py`、`test_ingest.py` |
| xlsx / xls / csv 读取（GBK、隐藏行列、合并单元格、公式无缓存） | `ingest/reader.py` | `test_ingest.py` |
| 多行中文表头识别、20 个字段识别及置信度、人工字段映射 | `ingest/header.py`；模块 1 · 科目余额表导入 | `test_ingest.py` |
| 金额单位（元/千元/万元/百万元/亿元）、借贷方向（双列、方向列、带符号单列） | `ingest/amounts.py`、`ingest/trial_balance.py` | `test_ingest.py` |
| 合计行、表尾签字、空行排除 | `ingest/trial_balance.py` | `test_ingest.py`、`test_demo_cn.py` |
| 多级科目（客户上级科目列、辅助核算行、编码前缀、用户设定的编码规则；不单凭编码长度判断） | `engines/account_tree.py` | `test_tb_checks.py` |
| 14 项余额表检查（5 种状态）及问题跟进 | `engines/tb_checks.py`；模块 2 | `test_tb_checks.py` |
| 中国会计科目映射（建议 → 确认，附原因与日志） | `engines/coa_mapping.py`；模块 2 | `test_coa_mapping.py` |
| 财务报表项目映射、重分类、研发费用列示 | `engines/fs_mapping.py`；模块 2 | `test_fs_mapping.py` |
| 集团架构、合并范围提示（不按 50% 判断）、组成部分 | `engines/group_structure.py`；模块 1 · 集团架构 | `test_group_structure.py` |
| 抵销前汇总（实体/组成部分/板块），外币未折算标识 | 模块 3 | `test_group_structure.py`、`test_demo_cn.py` |
| 数据版本、版本差异、对重要性和范围的影响 | `engines/tb_versions.py`；模块 2 · 数据版本 | `test_tb_versions.py`、`test_intake.py` |
| 与重要性连接（基准候选及来源） | 模块 5 | `test_intake.py`、`test_demo_cn.py` |
| 与范围模块连接（生成 components / accounts） | 模块 3 → 模块 7 | `test_intake.py`、`test_demo_cn.py` |
| 准则库及规则依据 | 模块 14 · 准则库 | `test_standards.py` |
| 华辰科技集团模拟数据（12 个文件、22 项预期结果） | 模块 1 · 资料接收；`demo_cn.py` | `test_demo_cn.py` |
| 14 模块导航、中英文切换（默认中文） | `main.py` | AppTest（全部模块，中英文） |
| Excel 底稿增加数据版本、余额表校验、科目映射、抵销前汇总 | 模块 13 | `test_workpaper.py` |
| V3.11 数据库迁移 | `db.init_db` | `test_intake.py::test_v3_11_database_migrates_without_losing_data` |

### 已完成（P1，V4.1）

| 功能 | 位置 | 测试 |
|---|---|---|
| 外币报表折算（企业会计准则第19号），汇率及来源由审计人员录入；折算后计入集团汇总、重要性基准和范围数据 | 模块 3；`engines/fx.py`、`intake.statements_cny` | `test_p1_engines.py`、`test_p1_demo.py`、`test_demo_cn.py` |
| 跨资料勾稽 X-01、X-03 – X-06（X-02 见序时账），结果可记录跟进；集团内部往来对照表 | 模块 2；`engines/cross_checks.py`、`planning.run_cross_checks` | `test_p1_demo.py` |
| 序时账导入（字段识别、按凭证延续日期及凭证号、原始行号、版本），J-01 – J-07 及 X-02 勾稽 | 模块 9；`ingest/journal.py`、`engines/journal_checks.py`、`fieldwork.py` | `test_p1_demo.py`、`test_p1_engines.py` |
| 初步分析程序：集团及单体比较、比率、结构、异常关系、数据不足说明；跟进及关联风险 | 模块 4；`engines/analytics.py` | `test_p1_demo.py`、`test_p1_engines.py` |
| 重大错报风险评估：了解被审计单位（8 个方面）、识别提示、风险登记表、第1141号两项事项；风险等级同步 | 模块 6；`engines/risk.py` | `test_p1_demo.py`、`test_p1_engines.py` |
| 按现行第1401号确定重要组成部分及工作类型、组成部分重要性、修改留痕、覆盖率指标、组成部分注册会计师 | 模块 7 上部；`engines/group_scoping.py` | `test_p1_demo.py`、`test_p1_engines.py` |
| 客户资料清单：建议（附原因）、手工新增、状态及跟进、关联收到的文件、中文 / 双语 Excel | 模块 8；`engines/pbc.py` | `test_p1_demo.py` |
| 抽样总体定义及完整性核对，写入抽样数据；选样方式标签（选取特定项目不属于审计抽样） | 模块 10.1 上部 | `test_p1_demo.py`、`test_p1_engines.py` |
| 会计分录测试 JE-01 – JE-13（以凭证为单位；缺字段显示未运行；处理结果及说明） | 模块 10.2 上部 | `test_p1_demo.py`、`test_p1_engines.py` |
| 审计错报管理：AJE / RJE / DIS、影响计算、汇总评价、复核、审计调整后余额表 | 模块 12；`engines/misstatements.py` | `test_p1_demo.py`、`test_p1_engines.py` |
| 项目概览增加计划及执行阶段指标及未结事项 | 模块 0；`fieldwork.p1_status` | `test_p1_demo.py` |
| Excel 底稿增加 16 张工作表（草稿状态） | 模块 13；`workpaper._p1_sheets` | `test_p1_demo.py` |
| 演示数据增加销售子公司序时账（2026 年及 2027 年 1 月）、示例汇率及 3 项错报，14 项新增预期结果 | `demo_cn.py` | `test_p1_demo.py` |
| V4.0 数据库迁移（新增 16 张表，samples / transactions 增加字段） | `db.init_db` | `test_p1_demo.py::test_v4_0_database_gets_p1_tables_and_columns` |
| 原有模块正文、首次设置及登录页中英文（登录前可切换语言）；项目概览的阶段说明及待办事项中英文；保存的数据值（状态、范围、样本类型等）不变，只在显示时翻译 | `main.py`、`engines/dashboard.py`、`fieldwork.p1_status` | AppTest（全部模块，中英文）、`test_dashboard.py::test_dashboard_text_in_both_languages` |

### 已完成（P2 第一部分，V4.2）：检查客户的合并，不代为编制

系统读取客户合并组编制的合并报表底稿、合并调整及抵销分录和集团内部交易 / 往来明细，与已收到的
各公司科目余额表勾稽。重算金额是向客户询问的参考数，不是审计结论，也不是系统编制的合并报表。

| 功能 | 位置 | 测试 |
|---|---|---|
| 合并报表底稿读取：两行表头（合并调整 / 合并抵销 下分借方 / 贷方）、公司列按名称、简称或“母公司”识别、“（折算后）”等后缀、金额单位、合计行及签字行；各列角色可人工修改 | 模块 3 · 合并底稿及抵销；`ingest/consolidation.py` | `test_p2_consolidation.py`、`test_p2_demo.py` |
| 合并调整及抵销分录读取：分录编号、类型、摘要、涉及公司只填首行时向下延续；按客户填写的类型区分合并调整与合并抵销 | 同上 | 同上 |
| 集团内部交易明细（销售方、购买方、金额、销售方成本、期末结存）及往来明细（本公司、往来单位、报表项目、余额）读取；新增两种资料类型 | 同上；`intake.DOC_TYPES` | 同上 |
| X-07 单体数据与合并底稿勾稽：底稿各公司列 vs 该公司现行本期余额表的映射结果（外币按审计人员录入的汇率折算）；与旧版余额表一致时指出版本 | `engines/consolidation.py`、`consol.py` | 同上 |
| X-08 合并底稿内部勾稽：各公司列之和 = 汇总数；汇总数 ± 调整 ± 抵销 = 合并数；合并资产负债表平衡，不平衡时指出来自哪个公司列 | 同上 | 同上 |
| X-09 分录借贷平衡；底稿调整、抵销列（借贷净额）= 分录；利润表项目的分录同时影响未分配利润 | 同上 | 同上 |
| X-10 抵销完整性：长期股权投资 vs 子公司（按母公司明细科目）、少数股东权益及损益（（1 − 持股比例）× 子公司所有者权益 / 净利润）、内部往来（按双方各自记录的余额，在途可先调整）、内部销售、期末存货中的未实现利润（结存 × 销售方毛利率）；缺资料时为“数据不足”并说明 | 同上 | 同上 |
| X-04 内部往来：一方余额表没有往来单位辅助核算时，用往来明细补充 | `planning.run_cross_checks` | `test_p2_demo.py` |
| 六层数据分开列示：单体原始、已更正审计调整后、抵销前汇总、合并调整、合并抵销、按客户分录重算的合并数，以及客户底稿合并数及差异 | 模块 3 · 六层数据；`consol.layers` | 同上 |
| 每次导入为一个版本，旧版本保留；导入后自动运行 X-04、X-07 – X-10；余额表、汇率或审计错报在上次运行后有变化时提示重新运行 | `consol.confirm`、`consol.stale` | 同上 |
| 项目概览：合并勾稽未结事项（指向模块 3）、已收到未导入、需重新运行；Excel 底稿增加“合并抵销分析”“合并六层数据” | `fieldwork.p1_status`、`workpaper.py` | 同上 |
| 演示数据：合并底稿（母公司列按 v1 余额表编制、研发子公司不平衡 5,000）、9 笔分录（漏抵研发往来、未抵未实现利润、少数股东权益按股本计算、未确认少数股东损益）、内部交易及往来明细；9 项新增预期结果；演示文件每次生成内容一致 | `demo_cn.py` | `test_p2_demo.py` |
| V4.1 数据库迁移（新增 4 张表） | `db.init_db` | `test_p2_demo.py::test_v4_1_database_gets_the_p2_tables` |

### 已完成（V4.3）：首位数字检验及数电票与收入核对

参照当前审计实务中常用的两项数据分析：首位数字检验（本福特定律）和全面数字化电子发票（数电票）的
结构化数据。方法参照 Nigrini《Forensic Analytics》（第 2 版）；开源项目 benford_py（BSD-3）作参照，
cninvoice（MIT）也能读取数电票，但为尚在早期的第三方包且涉及 OCR 模型下载，未作为依赖引入，
本系统用标准库读取 XML。

| 功能 | 位置 | 测试 |
|---|---|---|
| 首位数字、前两位数字检验：逐个数字 z 检验（连续性校正）、MAD 及 Nigrini 区间、随机误差下的预期 MAD；金额不足时不判断 | 模块 10.2 · 首位数字检验；`engines/benford.py` | `test_v43_engines.py` |
| 偏高数字按数量级定位（如 49,000 至 49,999.99），JE-14 只提示该数量级内的分录行；默认 z ≥ 3.5（模拟测算：服从定律的总体约 4% 因随机波动出现提示，3.0 时约 18%） | `engines/journal_checks.py` | `test_v43_engines.py`、`test_v43_demo.py` |
| 图表：实际占比柱、偏高数字另色标注、本福特定律预期线；逐个数字表；偏高数字所在分录行 | `pages_p1._benford_tab` | AppTest、浏览器检查 |
| 数电票 XML / ZIP 读取：按元素名（有无命名空间）、全角数字、红字发票及对应蓝字发票号码、明细行；拒绝 DOCTYPE / 实体声明；文件大小及数量上限；PDF / OFD 列出原因 | `ingest/einvoice.py` | `test_v43_engines.py` |
| 导入：按纳税人识别号（其次名称）判断销项 / 进项，不是本公司的发票不导入，重复发票号码跳过；新增资料类型“电子发票（数电票）”，模块 1 可接收 ZIP / XML | `einvoice.py`、`intake.py` | `test_v43_demo.py` |
| X-11 收入与销项发票核对（全部收入凭证）：五步匹配并列示依据；跨期、收入无发票、发票无收入（列出可能相关的预收款分录）、冲减收入无红字发票、金额、购买方、红字发票未冲减收入 | `engines/einvoice_match.py`、模块 9 · 电子发票 | `test_v43_engines.py`、`test_v43_demo.py` |
| X-11 与其他跨资料勾稽一起保存及跟进；确认新的序时账、运行跨资料勾稽时重新运行；序时账变化后提示过时 | `einvoice.run_check`、`planning.run_cross_checks`、`fieldwork.confirm_journal` | `test_v43_demo.py` |
| 样本显示所属凭证的核对结果（模块 10.1）；记录测试时预填证据类型及发票号码，结果不一致时预选“异常”（模块 11） | `main.py`、`einvoice.sample_invoices` | `test_v43_demo.py`、AppTest |
| 项目概览：X-11 未结事项（指向模块 9）、已收到未导入、需重新运行；Excel 底稿增加“首位数字检验”“收入与发票核对” | `fieldwork.p1_status`、`workpaper.py` | `test_v43_demo.py` |
| 演示数据：销售子公司 1,059 笔费用报销（19 笔在审批限额 50,000 元以下），期末余额不变；38 张模拟销项数电票（备注“演示数据，非真实发票”，税号为虚构），7 项差异；8 项新增预期结果；演示文件每次生成内容一致 | `demo_cn.py` | `test_v43_demo.py` |
| V4.2 数据库迁移（新增 einvoices 表） | `db.init_db` | `test_v43_demo.py::test_v4_2_database_gets_the_einvoice_table` |

### 已完成（V4.4）：银行流水

银行存款是集团审计中几乎每家公司都要核对的科目，首发企业还需按证监会《监管规则适用指引——发行类第5号》5-15
核查资金流水。中注协 2023 年发布团体标准《注册会计师审计数据规范 银行流水》（T/CICPA 0104—2023），规定了 19 个数据项及
XML 格式；系统同时读取网银导出的 Excel / CSV。对方名称比较使用 RapidFuzz（MIT）；Splink 等记录链接工具需要训练数据，
对一家公司几百笔流水不必要，未引入。

| 功能 | 位置 | 测试 |
|---|---|---|
| 网银 Excel / CSV：表头识别（借方 / 贷方或单列金额及收付方向、余额、对方户名 / 账号 / 开户行、流水号等），表头上方的账号、户名、开户行、币种、起止日期作为默认值；合计行、零金额行排除；冲正；倒序打印的流水重排 | `ingest/bank.py`、`bank.import_statement` | `test_v44_engines.py` |
| 中注协 XML（T/CICPA 0104—2023）按 Bank_Transaction 元素读取，有无命名空间前缀均可；拒绝 DOCTYPE / 实体声明；50 MB 上限 | `ingest/bank.parse_xml` | `test_v44_engines.py::test_cicpa_xml_uses_the_standard_element_names`、`test_xml_guard_and_wrong_xml` |
| 按账号分为对账单；同一账号期间重叠的旧对账单不再为当前版本；新增资料类型“银行流水”，模块 1 可接收 | `bank.py`、`intake.py` | `test_v44_demo.py` |
| 银行账户与银行存款明细科目对应：按账号后四位、银行名称建议，审计人员确认，修改记录原因并重新核对；账号只显示后四位 | `bank.suggest_ledger`、`bank.set_ledger` | `test_v44_demo.py::test_remapping_an_account_reruns_x12` |
| B-01 余额连续性（列出断档及可能缺少的金额）、B-02 期间覆盖（期初无流水时按推算期初余额与账面比较）、B-03 流水号重复、B-04 对方信息 | `engines/bank_checks.statement_checks` | `test_v44_engines.py`、`test_v44_demo.py::test_statement_checks` |
| X-12 逐笔核对：金额、日期窗口（跨期末 45 天）、对方名称；未达账项、期后入账、账面漏记、流水无对应分录、第三方回款、收款方不一致；同一公司账户之间的串户；与 B-01 断档金额相同的账面分录判断为流水缺行 | `engines/bank_checks.match`、`cross_account`、`link_breaks` | `test_v44_engines.py`、`test_v44_demo.py` |
| 期末余额核对（一致 / 仅未达账项 / 含账面差错 / 无法调节）及银行存款余额调节表草稿，记错账户单列；贷方余额提示透支或记错账户；有余额无流水的明细科目；外币账户不与人民币账面逐笔核对 | `engines/bank_checks.reconciliation`、`results`、`bank.reconcile` | `test_v44_demo.py::test_balances_and_reconciliation`、`test_a_foreign_currency_account_is_not_matched_to_rmb_books` |
| BF-01 与个人往来、BF-02 快进快出、BF-03 对方不是账面往来单位（示例参数），处理记录在重新运行后保留 | `engines/bank_checks.fund_flags`、模块 9 · 资金流水提示 | `test_v44_engines.py::test_fund_flow_prompts`、`test_v44_demo.py::test_flag_review_survives_a_rerun` |
| X-12 与其他跨资料勾稽一起保存及跟进；导入流水、修改对应科目、确认序时账、运行跨资料勾稽时重新运行；序时账或余额表变化后提示过时 | `bank.run_check`、`planning.run_cross_checks`、`fieldwork.confirm_journal` | `test_v44_demo.py` |
| 样本显示所属凭证的银行流水核对结果（模块 10.1）；记录测试时预填证据类型“银行流水”及交易流水号，有差异时预选“异常”（模块 11） | `main.py`、`bank.sample_rows` | `test_v44_demo.py::test_a_sample_shows_its_bank_line`、AppTest |
| 项目概览：X-12 未结事项及未处理的资金流水提示（指向模块 9）、已收到未导入、需重新运行；Excel 底稿增加“银行流水核对”“银行存款余额调节表”“资金流水提示”（账号只显示后四位） | `fieldwork.p1_status`、`workpaper.py` | `test_v44_demo.py` |
| 演示数据：销售子公司中国银行网银流水（Excel）及建设银行中注协格式流水（XML）；5 笔回款记错账户、删除一行流水、第三方回款、付给个人、未入账收款、快进快出、期末未达账项；9 项新增预期结果；演示文件每次生成内容一致 | `demo_cn.py` | `test_v44_demo.py` |
| V4.3 数据库迁移（新增 4 张银行流水表） | `db.init_db` | `test_v44_demo.py::test_v4_3_database_gets_the_bank_tables` |

### 已完成（V4.5）：数据安全

审计项目组接收的客户资料含大量个人信息和金融账户信息（银行流水中的个人账号、身份证号，序时账中的制单人、审核人）。
《个人信息保护法》第二十八条将金融账户、特定身份等列为敏感个人信息，第五十一条要求采取加密、去标识化等安全技术措施；
《数据安全法》第二十一条要求数据分类分级保护。V4.5 对系统自身保存的数据落实这些要求，并记录、分析使用行为。
分级为示例，参照 GB/T 43697-2024《数据安全技术 数据分类分级规则》的思路由项目组自定义，不是法律意见。
加密使用 cryptography（Apache-2.0 / BSD）；未采用 SQLCipher 整库加密（需要本机编译依赖，对原型过重），改为对敏感字段和原始文件加密，并说明局限。

| 功能 | 位置 | 测试 |
|---|---|---|
| 主密钥（环境变量或仅本人可读的密钥文件），HKDF 派生令牌、加密、日志三把密钥；数据库记录密钥指纹，拒绝另一把密钥；发布到团队文件夹时复制密钥 | `protect.py`、`workspace.publish` | `test_v45_security.py::test_a_key_file_is_created_owner_only`、`test_blobs_are_sealed_and_a_database_refuses_another_key`、`test_publishing_a_workspace_takes_its_key` |
| 银行账号、证件号入库即令牌化（HMAC，保留后四位），完整号码 AES-256-GCM 加密保存；原始文件加密 | `protect.py`、`bank.import_statement`、`intake.store_file` | `test_v45_security.py::test_tokens_are_stable_keyed_and_keep_the_last_four`、`test_the_demo_stores_no_full_number_and_no_plaintext_file` |
| V4.4 及以前的数据库打开时转换：令牌化、复核记录的键改写、原始文件加密、VACUUM（secure_delete），检查数据库文件中不再有明文 | `protect.protect_db`、`db.init_db` | `test_v45_security.py::test_a_v44_database_is_protected_when_opened` |
| 查看完整号码：复核人及管理员，须写明理由，先记录后解密 | `protect.reveal`、模块 15、模块 9 | `test_v45_security.py::test_reveal_needs_a_reason_and_is_recorded_first`、浏览器检查 |
| 敏感数据清单：身份证号（校验位及出生日期）、银行卡（Luhn）、银行账号、手机号、邮箱、统一社会信用代码（校验位）、个人姓名（常见姓氏）；级别、依据、保护状态；个人信息保留须说明理由 | `engines/sensitive_scan.py`、`security.inventory`、`data/classification.json` | `test_v45_security.py::test_detectors`、`test_serial_numbers_are_not_taken_for_cards`、`test_the_demo_inventory` |
| 操作日志签名链（HMAC），校验发现改动、删除及未签名插入；V4.5 之前的记录单独计数 | `registry.append_log`、`verify_log` | `test_v45_security.py::test_the_access_log_is_chained_and_edits_are_found`、`test_rows_from_before_v45_are_counted_not_failed` |
| 行为规则 DS-01 – DS-07，说明各规则是否有数据可运行；提示由提示对象以外的人复核 | `engines/behaviour.py`、`security_cases.decide`（V4.6 起） | `test_v45_security.py::test_every_planted_case_is_found_and_nothing_else`、`test_v46_operations.py::test_separation_of_duties_and_states` |
| 导入其他系统的日志（CSV / Excel，列及操作名称识别），即信息技术一般控制中的用户访问审查 | `security.file_events` | `test_v45_security.py::test_another_systems_log_with_english_names` |
| 明细数据受控导出（脱敏、单次行数上限、记录行数）；其他导出记入日志 | `security.detail_frame`、模块 13 | `test_v45_security.py::test_detail_exports_are_masked_and_capped` |
| 演示：模拟 60 天、8 个用户、2,639 条操作日志，埋设 9 个案例，结果恰为这 9 条 | `demo_security.py` | `test_v45_security.py` |

### 已完成（V4.6）：风险运营

| 功能 | 位置 | 测试 |
|---|---|---|
| 提示转为案件：负责人、期限、三类结论、整改、他人验证、重新打开；每步与日志在同一事务中写入 | `security_cases.py` | `test_v46_operations.py::test_a_case_from_prompt_to_closed`、`test_separation_of_duties_and_states` |
| 处置后又有新活动时重新提醒；参数变化后案件保留 | `engines/risk_ops.py`、`security_cases.sync` | `test_activity_after_a_decision_comes_back`、`test_a_case_survives_a_parameter_change` |
| 规则效果，处置不足 5 件不给比率 | `engines/risk_ops.metrics` | `test_rates_need_enough_cases` |
| 阈值回测：减少的误报与漏掉的确认问题 | `security.backtest`、`security.sweep` | `test_a_trial_shows_what_would_be_lost` |
| 异常用户日（V6.1 及以前用 Isolation Forest，V6.2 起按在本人以往日子里有多少见） | `engines/user_days.py` | `test_the_model_finds_the_day_under_every_threshold` |
| 期间运营报告 | `security.ops_report` | `test_the_report_rebuilds_the_position_at_the_end` |
| 导出文件中的文本不会变成公式；隐藏不记日志的表格下载按钮 | `engines/safe_export.py`、`main.py` | `test_text_stays_text_in_exports`、浏览器检查 |

### 已完成（V5.0）：智能体协作

| 功能 | 位置 | 测试（`test_v50_agents.py`） |
|---|---|---|
| 只使用本机模型：拒绝非本机地址及云端模型 | `llm.py` | `test_only_a_loopback_address_is_accepted`、`test_cloud_models_are_refused` |
| 只读查询、账号脱敏、分页 | `agent_tools.py` | `test_tools_cannot_write_and_hide_account_numbers`、`test_long_lists_are_paged_not_cut` |
| 调度不能漏掉有待处理事项的领域；基本记录必查 | `agents.plan`、`agents.specialist` | `test_the_plan_cannot_leave_an_area_out`、`test_the_basic_records_are_always_read` |
| 金额、日期、凭证号核验，退回更正一次 | `engines/grounding.py` | `test_unsupported_statements_do_not`、`test_made_up_figures_are_sent_back_then_marked` |
| 每个 agent 只能用自己的工具；客户资料中的指令不能触发写入 | `agents._tool` | `test_an_agent_keeps_to_its_own_tools`、`test_instructions_in_client_data_reach_no_tool` |
| 由人采纳或驳回，采纳后登记风险或客户资料 | `agents.adopt`、`agents.reject` | `test_adopting_and_rejecting` |
| 停止立即生效；过程记录被改动可以发现 | `agents.Job`、`agents.verify_steps` | `test_stop_takes_effect_at_once`、`test_a_changed_record_is_noticed` |

### 已完成（V5.1）：防漏核对与评测

| 功能 | 位置 | 测试（`test_v51_evals.py`） |
|---|---|---|
| 没有写进结论的事项由代码找出；只引用、没写明的不算 | `engines/coverage.py` | `test_the_lost_bank_break_is_on_the_list`、`test_citing_without_naming_is_not_enough` |
| 退回补查一次，结论同样核验；agent 的理由不能关闭事项 | `agents.second_look` | `test_the_second_look_finds_and_the_rest_is_listed`、`test_a_second_finding_is_checked_like_any_other` |
| 标准答案与打分 | `engines/agent_score.py` | `test_every_case_can_be_found_from_the_records`、`test_citing_is_not_enough_and_saying_is_not_enough` |
| 各套题在临时副本上运行，结束后删除 | `evals.py` | `test_an_evaluation_from_start_to_marks`、`test_ordinary_business_has_no_planted_mistake_left` |
| 只监听本机地址 | `.streamlit/config.toml` | 用局域网地址访问被拒绝（手工检查） |

### 已完成（V5.2）：降低误报

| 功能 | 位置 | 测试（`test_v52_rating.py`） |
|---|---|---|
| 定性和严重程度由所引用的记录封顶，只降不升 | `engines/rating.py` | `test_a_finding_is_as_strong_as_its_records`、`test_nothing_is_ever_raised` |
| 正常原因须是记录中的原文；假指令、规则的说明不算 | `rating.quoted` | `test_a_quotation_has_to_be_there_and_in_a_text_that_counts` |
| 收入、审核等情况不因摘要降低 | `rating.answerable` | `test_some_records_cannot_be_explained_by_their_own_text`、`test_revenue_reversed_after_the_year_end_is_never_talked_down` |
| 留作检验的正常业务题；重大问题被降级会扣分 | `evals.py`、`engines/agent_score.py` | `test_the_held_out_paper`、`test_lowering_a_serious_mistake_costs_a_mark` |

### 已完成（V5.3）：检查读错的记录

| 功能 | 位置 | 测试（`test_v53_reading.py`） |
|---|---|---|
| 工具返回的记录写明数字是什么（差额、参考金额、金额） | `agent_tools._figure` | `test_a_checks_figure_is_named_by_what_it_is` |
| 数字含义、由甲变为乙、记录没有写的情况、收付方向 | `engines/reading.py` | `test_a_right_figure_read_wrongly_is_reported`、`test_a_right_reading_passes` |
| 退回更正一次，仍读错的不能采纳 | `agents.check` | `test_a_misreading_goes_back_once_and_then_cannot_be_adopted` |
| 复核逐个说法指出原文，结论由代码得出 | `agents.critique` | `test_the_verdict_needs_an_original_for_every_statement` |
| 读错题，其中 28 个留作检验 | `evals.py`、`data/evals/reading.json` | `test_the_paper_has_a_record_for_every_statement` |
| V5.3.1：“CHK:113-115”按其中每一条记录核对 | `grounding.unfold` | `test_a_range_must_be_cited_in_full` |
| V5.3.1：缺号凭证可以连同月份写出 | `grounding._missing` | `test_a_missing_voucher_can_be_named_with_its_month` |

### 已完成（V5.4）：用第二家集团检验

| 功能 | 位置 | 测试（`test_v54_second.py`） |
|---|---|---|
| 第二家模拟集团（食品及冷链物流），34 处预设问题，其中 6 处为新错法 | `demo_second.py` | `test_the_checks_raise_what_was_planted_and_little_else` |
| 答案先写、每处都有对应记录 | `agent_score.SECOND` | `test_every_planted_mistake_can_be_found` |
| agent 和规则代码中没有这家集团的任何名称 | - | `test_the_agents_know_nothing_of_it` |
| 评测题“第二家集团”、分开列示及对比 | `evals.py`、`pages_evals.py` | `test_an_evaluation_on_both_groups` |
| X-03 更正：贷方科目按贷方余额比较 | `cross_checks.schedule_vs_tb` | `test_a_schedule_of_payables_is_compared_on_the_credit_side` |
| JE-05 更正：公司名中的“无”不再命中 | `journal_checks.DEFAULT_JE` | `test_a_place_name_is_not_an_odd_description` |

### 已完成（V5.5）：修复第二家集团测出的问题

| 功能 | 位置 | 测试（`test_v55_missed.py`） |
|---|---|---|
| 针对某一凭证、发票或收付款的警告纳入防漏，时间差除外 | `agent_tools.pending` | `test_warnings_about_one_event_are_pending`、`test_every_kind_of_timing_difference_is_known` |
| 补查分批进行，每项都问到一次 | `agents.second_look` | `test_the_second_look_goes_on_until_everything_was_asked_about` |
| 使利润增加的凭证不因自己的摘要降级 | `agent_tools._raises_profit`、`engines/rating.py` | `test_an_entry_that_raises_the_profit_cannot_explain_itself` |
| 否定的说法（“没有未入账”）不再误拒 | `reading._DENIED` | `test_a_denied_claim_is_not_refused`、`test_a_claim_is_still_refused` |
| 金额安错科目或公司、收付先后说反 | `reading._owners`、`reading._orders` | `test_a_figure_of_another_account_or_company_is_reported`、`test_the_order_of_money_in_and_out` |
| 复核的“不一致”须指出相反的原文，由代码核对 | `agents._conflict`、`reading.repeats` | `test_a_disagreement_needs_words_that_contradict` |
| 变动后的金额说成变动额；原文没有写到的事实或原因；不含事实的评语 | `reading._amounts_of_change`、`agents._conflict`、`reading.judges` | `test_a_new_balance_is_not_the_increase`、`test_a_disagreement_needs_words_that_contradict`、`test_an_opinion_needs_no_record_and_a_fact_does` |
| 更正：以“应收账款”开头的句子曾被当成建议，没有复核 | `reading._ADVICE` | `test_a_sentence_about_receivables_is_not_advice` |

### 已完成（V5.6）：第三家集团，两处修复

| 功能 | 位置 | 测试（`test_v56_third.py`、`test_v56_repairs.py`） |
|---|---|---|
| 第三家模拟集团（软件行业），35 处问题，11 处为新错法，答案先于运行写好 | `demo_third.py`、`agent_score.THIRD` | `test_every_planted_mistake_can_be_found`、`test_the_checks_raise_what_was_planted_and_little_else` |
| agent、规则和前两家集团的代码中没有这家集团的任何名称 | - | `test_the_agents_know_nothing_of_it` |
| 各家集团共用导入步骤；凭证可记入与日期不同的会计期间 | `demo_second.import_group`、`demo_second._number` | `test_a_voucher_is_numbered_in_its_period_not_its_date` |
| 结论不再在直引号处中断；仍中断的退回更正一次 | `agents._TEXT`、`reading.cut_off` | `test_the_form_of_an_answer_leaves_no_way_to_break_off`、`test_a_finding_that_breaks_off_goes_back_once` |
| 建议的理由（“否则……”）不当作事实 | `reading._MORE` | `test_the_reason_of_an_advice_is_part_of_it` |
| 没有断定原因的并列猜测不要求原文 | `reading.judges` | `test_a_guess_that_leaves_the_cause_open_needs_no_record`、`test_no_misread_practice_statement_is_let_through` |
| 评测页分别列出三家的成绩，并注明新错法是与哪几家相比 | `pages_evals._numbers` | `test_the_page_names_the_groups_a_new_kind_is_compared_with` |
| V5.6.1：切换语言后停留在当前模块，屏幕上显示的选择与保存的一致 | `app._relabel` | `test_v561_choices.py`：`test_the_menu_keeps_the_module`、`test_a_choice_made_before_the_switch_is_the_one_saved` |
| V5.6.1：以某一种语言的文字或空值作选项的五处改用固定值 | `app._detail_export`、`pages_agents._trace_tab`、`pages_security.VIEWS` | `test_all_companies_is_shown_in_the_new_language`、`test_a_case_keeps_its_outcome` |
| V5.6.1：保存错报或风险后停留在该记录，再次保存不会多出一条；项目改名后仍停留在该项目 | `pages_cn.pick_record` | `test_a_saved_misstatement_stays_open`、`test_a_new_misstatement_is_added_once`、`test_a_risk_is_added_once_and_stays_open`、`test_a_renamed_engagement_stays_open` |
| V5.6.1：切换审计项目后，表单中不再留有上一个项目的内容 | `app._open_module` | `test_another_engagement_has_its_own_values_in_the_form`、`test_compared_versions_follow_the_active_one` |
| V5.6.1：同名项目、同名文件和文字相同的提示带编号，选哪一条就是哪一条 | `pages_cn.distinct` | `test_two_engagements_with_the_same_name_can_both_be_opened`、`test_a_corrected_file_under_the_old_name_is_the_one_read`、`test_equal_lines_of_a_voucher_are_two_flags` |
| V5.6.1：10.2 的首位数字检验显示图表，不再报错 | `pages_p1._benford_chart` | `test_the_first_digit_test_opens` |
| V5.6.2：保存类按钮连按两次只做一次，不多出一条，也不改动列表中的下一条 | `pages_cn.Once`、`.streamlit/config.toml` | `test_v562_once.py`：各模块连按测试、`test_each_button_that_writes_goes_through_once`、`test_a_second_click_waits_for_the_first` |
| V5.6.2：每次保存都有提示，留在所按的按钮旁；按钮随输入框一起收起时，右上角同时显示 | `pages_cn.Once.said` | `test_a_message_is_kept_and_shown`、`test_no_message_is_in_a_box_that_folds`、`test_a_box_that_shuts_itself_says_it_in_the_corner` |
| V5.6.2：保存后停留在原标签页、原位置和原来的选择 | 带 key 的标签页、固定位置的容器、`pages_cn.keep_choice` | `test_tabs_are_known_by_a_key`、`test_a_message_moves_nothing`、`test_a_jump_stays_where_it_went`、`test_a_language_clicked_twice_is_the_one_chosen` |
| V5.6.2：连续为几条记录写说明，每条都保存；没有填写的文字显示为空，不再出现“nan” | `Once.key`、`db.read_sql` | `test_a_note_stays_with_its_record`、`test_a_missing_text_is_none`、`test_what_was_never_written_is_an_empty_field` |
| V5.6.2：为一个用户重置的密码不会带给下一个用户 | `main.py`（模块 14） | `test_a_password_is_for_one_user` |
| V5.6.2：归档当前打开的项目有提示；在团队文件夹中先写回最后的修改并签入 | `main.py`、`pages_cn.Once.other_engagement` | `test_the_open_project_is_archived_once`、`test_an_archived_project_is_checked_in` |
| V5.6.2：采纳或驳回一条结论后弹出框关闭，不会停在下一条结论上；没有通过的原因同时显示在右上角 | `pages_agents._card`、`_refused` | `test_a_decision_is_for_one_finding` |
| V5.6.2：没有选择文件就点“接收”会提示 | `pages_cn._files_tab`、`pages_p2._import` | `test_receiving_nothing_says_so` |
| V5.6.3：工作区的密钥与项目不符时，相关模块顶部说明哪些功能不能用、怎样放回原来的密钥；原来的密钥还在文件夹里时指出是哪个文件，放回后立即恢复 | `pages_security.key_notice`、`protect.other_key`、`key_file_for` | `test_v563_key.py`：`test_a_page_opens_and_says_why`、`test_the_notice_in_english`、`test_the_right_key_put_back_works_at_once` |
| V5.6.3：接收文件、跨资料勾稽、立即保护和运行智能体先核对密钥，不符时说明原因，不写入也不删除 | `protect.check_key`、`intake.store_file`、`planning.run_cross_checks`、`pages_agents._start_box` | `test_no_file_is_received_with_another_key`、`test_the_old_results_stay_when_the_checks_cannot_run`、`test_plaintext_is_not_protected_with_another_key`、`test_no_run_is_signed_with_another_key` |
| V5.6.3：由另一把密钥签名的日志和智能体记录显示为“无法校验”，并列出日志编号，不再误报“被改动”；真正的改动仍能发现 | `registry.verify_log`、`pages_security._access_log`、`pages_agents._trace_tab` | `test_the_log_of_another_key_is_not_called_altered`、`test_rows_from_before_v563_do_not_name_their_key`、`test_the_agents_record_is_not_called_altered` |
| V5.6.3：密钥文件损坏或环境变量填错时，登录前用中英文说明原因和处理办法，不覆盖原文件 | `main.py` | `test_a_damaged_key_file_is_explained_before_the_sign_in`、`test_a_mistyped_variable_is_explained_and_not_shown` |
| V5.6.3：某个原始文件损坏时说明是文件损坏；财务报表或科目明细为 PDF 时，其他资料照常勾稽 | `protect.open_blob`、`planning._workbook` | `test_a_damaged_file_is_called_damaged`、`test_a_statement_as_pdf_does_not_stop_the_checks` |

### 已完成（V5.7）：项目权限

| 功能 | 位置 | 测试（`test_v57_access.py`、`test_v57_access_pages.py`、`test_v57_lost_key.py`） |
|---|---|---|
| 只有项目成员能打开项目；账号角色与项目角色以较低的为准；权限可设到期日 | `access.mine`、`main.py`、`pages_access.nothing_open` | `test_an_engagement_opens_for_its_members_only`、`test_the_lower_role_counts`、`test_access_runs_out` |
| 由管理员或本项目的复核人添加、修改、移除成员，须写理由，不能办理自己的权限；本人可以退出 | `access.add`、`change`、`remove`、`pages_access.members_tab` | `test_who_decides`、`test_nobody_changes_their_own_access`、`test_ones_own_access_can_only_be_given_back` |
| 管理员临时进入：只读副本、1 – 24 小时、须写理由，每次由他人核对（DS-08） | `access.enter`、`db.snapshot`、`behaviour.ds08` | `test_an_emergency_access_reads_and_ends`、`test_somebody_else_looks_at_an_emergency_access` |
| 定期复核：待复核、长期未打开、账号停用、即将到期；保留或移除；导出权限清单 | `access.listing`、`review`、`report`、`pages_access.review_tab` | `test_a_review`、`test_a_review_shows_what_was_not_used`、`test_the_review_on_the_page` |
| 权限结束后，打开着的项目在下一次操作时或半分钟内关闭；团队文件夹中先写回修改并签入；停用的账号被退出 | `pages_access._watch`、`main.py`、`teamfolder.forget` | `test_access_that_ends_closes_the_engagement`、`test_the_work_in_a_shared_folder_is_saved_and_released`、`test_a_deactivated_account_is_signed_out` |
| 成员表与已签名的操作日志逐条比对；非成员的操作由 DS-05 提示 | `access.verify`、`access.mark`、`behaviour` | `test_access_written_into_the_database`、`test_work_by_somebody_who_is_no_member` |
| 操作日志按权限显示：管理员看全部，复核人看所参与项目的，编制人看自己的；中文界面显示中文事件名 | `access.visible`、`pages_access.event_label` | `test_who_reads_which_rows_of_the_log`、`test_every_event_of_the_log_has_a_name_in_chinese` |
| 升级后每个在用账号保留原有权限，标为“升级前已有”并列为待复核 | `registry._give_members` | `test_an_upgrade_takes_nothing_away`、`test_a_published_workspace_keeps_its_members` |
| 用过密钥的工作区找不到密钥文件时，登录前说明原因和处理办法，不再自动新建；管理员可以在同一页面新建 | `protect.lost_key`、`pages_security.key_gate` | `test_a_lost_key_is_not_replaced`、`test_the_page_says_so_before_the_sign_in`、`test_only_an_administrator_makes_a_new_one` |
| 更正：同一秒内先打开页面、后停用账号，曾被 DS-05 当作停用后的操作 | `security.live_events` | `test_what_came_first_within_one_second` |
| 更正：只读副本上的保存曾显示“已保存”，现在说明没有保存 | `pages_cn.Once.noted` | `test_an_emergency_access_reads_and_ends` |

### 已完成（V5.8）：项目文件加密

V5.7 的权限由程序检查，团队文件夹中的文件仍是普通数据库，拿到文件夹的人用其他工具就能读。V5.8 用程序对整个项目文件加密
（不需要 SQLCipher，没有新增依赖），由管理员开启，只用于团队文件夹。登记库（项目名称、用户、操作日志）没有加密。

| 功能 | 位置 | 测试（`test_v58_sealing.py`、`test_v58_sealing_pages.py`） |
|---|---|---|
| 项目文件整体加密（AES-256-GCM），每次保存换新钥匙；钥匙按成员逐份封装在文件中（X25519） | `sealing.seal`、`Box.put` | `test_the_file_is_no_database_any_more`、`test_every_save_has_a_new_key`、`test_a_changed_file_is_noticed`、`test_nobody_can_add_themself_or_swap_files` |
| 文件编号并由保存人签名，发放钥匙也要签名（Ed25519）；每台电脑记得上次看到的文件，不是由其中的人或其依次签名发放过钥匙的人保存的，不打开 | `Box._ours`、`_known`、`_leads_to`、`_seen` | `test_a_file_that_no_member_has_saved`（规则及页面）、`test_a_hand_out_that_nobody_has_signed`、`test_nobody_can_sign_for_somebody_else`、`test_a_hand_out_counts_for_one_engagement_and_from_then_on`、`test_a_computer_that_was_away_follows_the_signatures`、`test_what_a_computer_remembers` |
| 放回旧文件时提示，只带回内容，不带回当时的名单；不会自动变成最新版，接着保存时写入操作日志 | `Box.older`、`_lines`、`pages_sealing.older` | `test_a_former_member_puts_an_older_file_back`、`test_an_older_version_is_restored`、`test_an_older_file_in_its_place`、`test_a_recovery_key_that_was_replaced_stays_out` |
| 每个账号一把钥匙，由只有本人知道的密码锁住；管理员设置的密码只能用来登录一次；可修改自己的密码 | `sealing.sign_in`、`choose_password`、`pages_sealing.first_password`、`my_password` | `test_a_key_pair_needs_a_password_of_ones_own`、`test_the_password_from_somebody_else_cannot_be_kept`、`test_my_own_password` |
| 移除成员、停用账号、权限到期后自动换钥匙，对方打不开之后的文件；其最后的修改先保存 | `Box.due`、`Box.renew`、`teamfolder.reseal`、`app._renew` | `test_a_removed_member_cannot_open_the_next_save`、`test_whoever_works_on_it_locks_the_removed_member_out`、`test_the_work_of_a_removed_member_is_saved_for_the_others` |
| 新成员、重置过密码的成员由能打开项目的成员核对指纹后发放钥匙；管理员改名单、重置密码都打不开项目 | `Box.give`、`pages_sealing.members_keys` | `test_who_may_hand_out`、`test_a_new_member_waits_for_the_key`、`test_resetting_a_password_does_not_give_the_data`、`test_a_reset_password_opens_nothing` |
| 直接写进数据库的成员或钥匙会被指出，不加密、不发放，签名不对的日志记录不能作为依据 | `sealing.log_says`、`in_doubt`、`access.verify`、`pages_sealing.doubts` | `test_the_registry_alone_opens_nothing`、`test_a_member_from_nowhere_gets_no_key`、`test_a_made_up_log_row_does_not_hide_it`、`test_who_is_not_in_the_log_is_looked_at_first` |
| 操作日志被改动或删除过的，之前的权限列为待复核，由其他人保留后才算数；之前的钥匙标出 ⚠️ 由人核对指纹，之前的恢复密钥须再更换一次 | `access.doubtful`、`listing`、`sealing.in_doubt`、`is_older` | `test_access_from_before_the_log_was_altered_is_due_again`、`test_the_review_clears_the_doubt`、`test_what_has_ended_does_not_come_back`、`test_a_key_that_ended_is_pointed_out`、`test_the_first_encryption_waits_after_the_log_was_altered`、`test_a_key_from_before_the_log_was_altered_is_marked`、`test_a_recovery_key_from_before_the_log_was_altered_is_not_confirmed` |
| 恢复密钥：开启前生成，一份或两份，存好后才启用；用于临时进入和没有成员能打开时；每次用它发放钥匙由他人核对（DS-08）；更换后由各项目成员确认 | `sealing.new_recovery`、`read_recovery`、`replace_recovery`、`behaviour.ds08` | `test_a_recovery_key_in_two_parts`、`test_emergency_access_needs_the_recovery_key`、`test_the_last_resort`、`test_another_recovery_key`、`test_the_use_of_the_recovery_key_is_prompted` |
| 开启后，一个项目的成员都有钥匙时自动加密，也可以不等；加密过的项目换成明文后不打开，也不会再以明文保存；不保存没有成员能打开的文件 | `sealing.seal_all`、`Box._first`、`was_sealed` | `test_an_engagement_waits_until_everybody_has_a_key`、`test_one_engagement_without_waiting`、`test_new_work_is_never_written_readable_again`、`test_a_readable_file_in_its_place_is_not_opened`、`test_no_save_that_no_member_could_open`、`test_nothing_is_saved_that_nobody_can_open` |
| 开启前就登录的窗口、旧版本、损坏或没有同步完的文件：说明原因，不丢失修改，不覆盖 | `main.py`、`pages_sealing.shut`、`teamfolder.py` | `test_the_window_from_before`、`test_work_from_before_is_not_lost`、`test_an_older_version_can_do_no_harm`、`test_a_file_that_is_damaged` |
| 签入后删除本机的工作副本，退出时删除只读副本；冲突副本同样加密，成员可解密后下载比较 | `teamfolder.forget`、`pages_sealing.conflicts` | `test_nothing_readable_stays_after_signing_out`、`test_a_conflict_copy_can_be_read_by_its_members` |

### 已完成（V5.9）：导出水印与溯源

V5.7、V5.8 管的是谁能打开项目；导出后的文件是普通文件，谁都能转发，日志中只有文件名和行数。V5.9 让每次导出都有登记、编号和
看不见的标记，外流的文件可以查到是哪一次导出。没有新增依赖。

| 功能 | 位置 | 测试（`test_v59_exports.py`、`test_v59_exports_pages.py`） |
|---|---|---|
| 含数据的文件只有一个出口：先问用途，登记并写入操作日志，然后才有文件；登记不成功就不给文件 | `exports.hand_out`、`pages_exports.export_box` | `test_every_file_with_data_goes_through_the_register`、`test_the_purpose_is_asked_for`、`test_what_cannot_be_recorded_is_not_handed_out`、`test_every_file_is_recorded_before_it_is_offered`、`test_one_click_makes_one_file` |
| 页面上的表格不能下载、不能复制（可编辑的除外），堵住绕过登记的出口 | `.streamlit/config.toml` 的 `disableDataExport`（Streamlit 1.60 起） | `test_a_table_on_a_page_is_no_way_out`；浏览器中全选后复制，得不到内容（手工检查） |
| 编号写在文件名、页脚和“导出信息”工作表；发给客户、监管或检查人员的文件不写姓名、用途和级别 | `exports._stamp` | `test_a_file_says_who_when_and_what_for`、`test_a_file_that_leaves_the_team_names_nobody`、`test_the_sheets_keep_their_layout` |
| Excel 每一格的字体颜色带有标记，由编号和内容算出；数值、文字、行序不变；不超过 Excel 的字体数量上限 | `tracing.put_marks`、`mark` | `test_marks_change_nothing_but_a_shade`、`test_a_theme_colour_is_left_alone`、`test_a_workbook_never_gets_more_fonts_than_excel_opens`、`test_text_stays_text` |
| 按标记溯源：删行、排序、复制到别的工作簿、重新保存后仍能查出；两次导出相同数据也能分清；碰巧吻合的可能性不超过百万分之一才下结论 | `exports._by_marks`、`tracing.by_chance` | `test_marks_name_the_export`、`test_two_exports_of_the_same_data_are_told_apart`、`test_a_file_put_together_from_two_exports`、`test_how_many_cells_are_enough`、`test_marks_of_another_workspace_do_not_fit` |
| 没有标记时按内容比对，结果写明是线索；含有同样几行的导出全部列出，占比最大的排在前面 | `tracing.fingerprint`、`compare`、`holders`、`exports._by_rows` | `test_rows_without_marks_are_a_clue`、`test_random_parts_name_the_right_export_and_no_other`、`test_every_export_with_these_rows_is_listed`、`test_how_much_of_an_export_is_in_the_file`、`test_of_a_large_file_a_part_is_compared` |
| 不冤枉人：集团内另一家公司、其他月份、从未导出的内容不会认成某次导出；客户提供的原件直接说明 | `tracing.compare`、`exports.trace` | `test_another_company_of_the_group_is_not_taken_for_the_export`、`test_what_was_never_exported_is_not_found`、`test_the_clients_own_file_is_not_taken_for_an_export`、`test_the_clients_original_is_said_to_be_one`、`test_a_number_is_only_a_number` |
| 内容指纹的钥匙在项目自己的数据库中，不是成员的人不能比对，也不能拿来猜内容；不参与的项目只告知有吻合 | `protect.trace_key`、`pages_exports._mine` | `test_a_fingerprint_says_nothing_without_the_engagement`、`test_a_copy_without_a_key_keeps_no_fingerprint`、`test_a_reviewer_sees_their_own_engagements_only`、`test_an_older_engagement_gets_its_key_with_the_first_export` |
| 登记文件外流后生成 DS-09 提示，由导出人以外的人作为案件处理 | `exports.report`、`behaviour.ds09` | `test_a_leak_is_a_prompt_for_somebody_else`、`test_reporting_is_no_work_in_the_engagement`、`test_a_leak_is_looked_into_by_somebody_else` |
| 导出登记与已签名的操作日志逐条核对，被修改、删除或同步丢失的列出编号 | `exports.check`、`security.open_items` | `test_the_entry_and_the_signed_log_belong_together`、`test_an_edit_of_the_register_shows`、`test_an_altered_register_is_shown`、`test_a_damaged_or_missing_fingerprint_is_said` |

### 已完成（V6.0）：泄露事件处置

V5.9 能查出外流的是哪一次导出，查到之后要告诉谁、什么时限、谁来决定，系统里没有。V6.0 先核实法规原文，再做成可以逐项办理的流程。
没有新增依赖。

核实的法规（条文大意、施行起止日期和官方网址见 `data/incident_rules.json`，核实日期 2026-12-27）：

| 法规 | 施行 | 用到的条文 |
|---|---|---|
| 《个人信息保护法》 | 2021-11-01 | 第二十八条、第五十七条、第五十九条 |
| 《网络数据安全管理条例》（国务院令第790号） | 2025-01-01 | 第十一条 |
| 《国家网络安全事件报告管理办法》 | 2025-11-01 | 第四条、第七条、第八条、附件 |
| 《会计师事务所数据安全管理暂行办法》（财会〔2024〕6号） | 2024-10-01 | 第二条、第八条、第十七条 |
| 《注册会计师法》 | 现行；修改决定 2027-01-01 起施行 | 第十九条，2027 年起为第二十一条 |
| 《小型个人信息处理者个人信息保护简化措施规定》 | 2026-09-01 | 第十六条 |

| 功能 | 位置 | 测试（`test_v60_scope.py`、`test_v60_incidents.py`、`test_v60_incidents_pages.py`） |
|---|---|---|
| 算出文件涉及多少人：人员列、摘要中的姓名、完整的证件号和账号、与医疗和收入有关的人；只保存数字，不保存姓名 | `exposure.concerns`、`counts`、`people.named_in` | `test_the_people_in_a_ledger`、`test_a_person_named_in_a_summary`、`test_words_and_places_are_no_persons`、`test_only_figures_are_kept`、`test_no_name_of_a_person_concerned_is_kept` |
| 每次导出时统计并登记，写入已签名的日志；同事的 V5.9 不会因此误报登记被改动 | `exports.hand_out`、`scope`、`check` | `test_what_is_found_counts_as_what_was_exported`、`test_the_scope_is_in_the_signed_log`、`test_a_colleagues_v59_on_the_same_folder_raises_no_alarm` |
| 九项义务，按发现之日施行的版本引用条文；只有法规写明小时数或天数的才列为法定时限 | `duties.duties`、`cite`、`deadline` | `test_what_has_to_be_done`、`test_the_version_in_force_when_it_was_found`、`test_every_rule_can_be_looked_up`、`test_until_when`、`test_four_hours_for_a_large_leak` |
| 不知道的显示“待判断”；没有认出个人信息的，须由人确认 | `duties.duties`、`incidents.figures` | `test_that_nobody_is_concerned_is_for_a_person_to_say`、`test_an_export_from_before_nobody_has_counted`、`test_a_number_off_a_print_counts_nobody` |
| 不办理的须由另一人同意，事实有变化时作废；导出人不参与处置，结案由没有参与处置的人办理 | `incidents.skip`、`agree`、`close`、`able` | `test_two_people_leave_something_out`、`test_new_facts_undo_it`、`test_whoever_exported_it_takes_no_part`、`test_who_closes_it` |
| 时限从最早一次发现起算；再次发现归入同一事件 | `incidents.report`、`_apply` | `test_found_again`、`test_after_closing_it_is_a_new_incident`、`test_the_times_are_those_of_the_workspace` |
| 暂停导出人或整个项目的导出，解除后恢复；处置用的文稿不受影响 | `incidents.hold`、`hold_on`、`exports.on_hold` | `test_exports_are_stopped`、`test_nobody_lifts_their_own_stop`、`test_the_letters_leave_while_exports_are_stopped` |
| 四种文稿（Word）：不知道的内容标黄；对外的文稿不写本所人员姓名 | `notices.py`、`docx.build` | `test_the_letter_to_the_client`、`test_the_report_to_the_authority`、`test_a_letter_that_leaves_the_firm_names_nobody_of_the_team`、`test_a_word_file` |
| 每一步与已签名的操作日志核对；写坏的记录不影响其他功能 | `incidents.check`、`_sum` | `test_an_altered_step_is_found`、`test_a_damaged_step_stops_nothing`、`test_an_altered_step_is_shown` |
| 演练：流程相同，不提示、不真的暂停 | `incidents.report`、`hold_on` | `test_a_drill_stops_and_prompts_nothing`、`test_a_drill_on_the_page` |
| 项目概览列出处置中的事件和超期事项；运营报告增加“外流事件” | `security.open_items`、`_leaks` | `test_what_is_open_is_on_the_overview`、`test_the_operations_report_has_them` |
| 更正：以日期开头的单据号曾可能被当作银行卡号 | `sensitive_scan._SERIAL` | `test_a_number_that_begins_with_a_date_is_no_card` |

### 已完成（V6.1）：攻击自测与加固

此前有关数据安全的各版，每次补上一个想到的缺口。V6.1 反过来，把系统当作目标，按攻击者的做法去试：39 种攻击中，V6.0 有 23 种得手；现在 36 种挡住，
另有 3 种谁也挡不住（例如用别的工具删日志），但能发现。没有新增依赖；`streamlit` 须为 1.61 以上。界面代码从 `app.py` 移到 `main.py`，
`app.py` 只负责启动，启动命令不变。

| 功能 | 位置 | 测试（`tests/test_v61_*.py`） |
|---|---|---|
| 攻击自测页：39 种攻击在单独的进程和临时文件夹中用虚构数据去试，列出怎么攻击、靠什么挡住、测得什么、V6.0 的结果、还剩什么 | `attacks.py`、`pages_attacks.py` | `test_nothing_gets_through`、`test_a_run_from_the_page`、`test_each_attack_is_explained`；去掉防护后攻击确实得手：`test_the_desk_without_its_defences` 等 7 个 |
| 与等保 2.0 第三级“安全计算环境”11 个控制点的对照，写明缺什么；只是自查 | `pages_attacks.CLASSIFIED` | `test_the_references` |
| 客户文件、同事或模型写的文字，在页面上不会自动加载外部图片，也不会成为指向外部的链接 | `screen.py`、`app.py`（响应头） | `test_nothing_is_loaded_and_nothing_leads_away`、`test_any_mixture_of_these_marks`、`test_a_trap_in_every_text_of_the_program`、`test_every_text_field_is_known` |
| 只用本机的名称访问，其他网站不能把页面嵌进去 | `app.py`、`.streamlit/config.toml` | `test_the_headers_stand_on_every_answer`、`test_the_settings_of_the_server` |
| 上传文件的上限：解压后的大小、单元格、行、文字；在读取过程中检查 | `ingest/reader.py` | `test_more_than_can_be_read_is_refused`、`test_what_a_file_unpacks_to`、`test_rows_that_excel_cannot_have` |
| 看不见的字符去掉并列出位置；全角数字按数字读取 | `engines/unseen.py`、`ingest/reader.py` | `test_what_nobody_sees_is_taken_out_and_said`、`test_the_note_on_the_page` |
| 不可能的日期、金额和凭证号不会使程序停下 | `ingest/amounts.py`、`journal_checks.missing_numbers`、`bank_checks.match` | `test_a_ledger_with_impossible_lines_can_be_used`、`test_one_number_of_ten_digits`、`test_thousands_of_equal_amounts` |
| 连续输错密码后等待时间加倍；不存在的用户名同样处理；下次登录时告诉本人 | `registry._wait_after`、`authenticate`、`pages_lock.came_before` | `test_each_wrong_password_after_the_fifth_costs_twice_as_long`、`test_a_name_that_nobody_has_costs_as_much_work`、`test_many_at_the_same_time_wait_for_each_other` |
| 拒收最先会被猜到的密码 | `engines/passwords.py` | `test_what_is_guessed_first`、`test_a_weak_one_is_not_taken` |
| 无操作时锁定页面，正在填写的内容保留；锁定前一刻点的按钮不执行；更久则保存、签入并退出 | `pages_lock.py` | `test_first_a_note_then_the_cover`、`test_what_was_typed_is_still_there`、`test_a_click_that_comes_before_the_cover_does_not_do_its_work`、`test_the_work_in_a_team_folder_is_saved_first` |
| 账号、角色、密码、成员、设置以已签名的日志为准，与表不同时按较低的一方执行；列出不一致之处，由管理员确认 | `registry.accounts`、`in_order`、`spoilt`、`_record`、`access.past_the_program` | `test_the_table_alone_changes_nothing`、`test_nobody_gets_more`、`test_nobody_is_shut_out`、`test_the_earlier_record_put_back_into_the_table` |
| 每台电脑留存见过的日志，少了的自动补记；末尾被删的按编号发现 | `logcopy.py`、`registry.walk` | `test_rows_cut_off_at_the_end`、`test_an_older_file_put_back`、`test_any_rows_at_any_time` |
| 密钥与日志对不上时，登录前说明原因和处理办法 | `pages_security.key_gate`、`registry.other_key` | `test_which_key_has_signed_the_log`、`test_the_first_key_comes_back` |
| 智能体的发现中有网址或邮箱时标出，看过以后才能采用 | `screen.addresses`、`pages_agents.py` | `test_a_finding_with_an_address_waits_for_a_look` |
| 执行时再查一次角色，不只是隐藏按钮；工作区的文件只有本人的电脑账户能读 | `registry._admin_only`、`_own_only` | `test_what_only_an_administrator_can_do`、`test_nobody_else_on_the_computer_reads_the_files` |
| 更正：模块 4 的“只显示超过阈值的变动”从 V4.1 起一直不起作用 | `pages_p1.py` | `test_a_switch_stays_where_it_was_put`（`test_v561_choices.py`） |

### 已完成（V6.2）：用公开数据检验规则

此前的行为规则只在自己编写的演示日志上试过，“9 个案例全部找到、没有误报”只能说明规则按设计运行。V6.2 用别人制作、自带答案的公开数据
（Insider Threat Test Dataset 第 4.2 版，Carnegie Mellon University，CC BY 4.0，DOI 10.1184/R1/12841247）检验同一套规则和模型。
先把人分成两半，只看一半改规则；另一半封存，规则定稿后打开一次。封存的 35 名作案者中，V6.1 找到 15 人、提示 1,359 条；V6.2 找到 30 人、
提示 249 条。没有新增依赖。数据集不在本仓库中，只保存汇总的数字。

| 功能 | 位置 | 测试（`tests/test_v62_*.py`） |
|---|---|---|
| 检验程序：读取数据集，V6.1 与 V6.2 的规则和模型在两半上各测一次，只保存汇总数字 | `publicdata.py`、`data/public_check.json` | `test_what_the_files_are_read_as`、`test_the_whole_check`、`test_no_name_and_no_id_gets_into_the_figures`、`test_the_command_line` |
| 分成两半、判断对错、95% 区间、每周工作量 | `engines/detection.py` | `test_people_are_dealt_out_by_a_hash_of_their_names`、`test_a_prompt_is_right_when_it_rests_on_what_was_done`、`test_the_interval_of_a_share`、`test_a_reviewer_who_looks_at_so_many_a_week` |
| 结果页：新旧对照、每条规则、改了什么、不能说明什么；规则再改动时提示数字已过时 | `pages_publicdata.py` | `test_the_page_shows_them`、`test_figures_of_other_rules_are_called_so`、`test_nobody_of_the_data_set_is_named` |
| DS-02：与本人的习惯相当的夜晚不再提示，量明显更大的仍提示 | `behaviour._usual_night`、`ds02` | `test_a_night_like_the_others_is_not_prompted`、`test_a_night_with_far_more_than_usual_is_prompted`、`test_a_habit_is_one_of_a_kind` |
| DS-03：日志没有行数时按导出次数判断 | `behaviour.ds03` | `test_exports_without_rows_are_judged_by_their_number`、`test_where_rows_are_known_they_decide` |
| DS-10：长期没有导出的人首次导出 | `behaviour.ds10` | `test_the_first_export_of_somebody_long_active_without_any`、`test_days_before_the_first_export_in_the_log_show_nothing` |
| 确认为问题的夜晚和日子不算习惯 | `security.problems`、`behaviour.run` | `test_what_was_confirmed_as_a_problem_is_nobodys_habit`、`test_a_confirmed_case_brings_the_later_nights_back` |
| 三个新参数为 0 时，规则与 V6.1 相同 | `behaviour.UNTIL_V61` | `test_the_rules_of_v61_are_the_new_ones_with_three_values` |
| 模型：按这样的量在本人以往的日子里有多少见评分，每周最多建议 5 个 | `engines/user_days.py` | `test_what_a_day_scores`、`test_what_comes_later_changes_no_score`、`test_the_days_suggested_are_few_in_a_week_and_few_in_all` |
| 导入其他系统的日志：时区、秒数、日月顺序、只有一种操作的文件、不认识的操作名称 | `security.log_times`、`file_events`、`pages_security._file_source` | `test_a_time_is_read_as_what_it_says`、`test_whether_the_day_or_the_month_comes_first`、`test_names_of_events_that_say_nothing_to_this_program`、`test_the_page_asks_what_unknown_names_are` |
| 导入的日志只读取一次，不再每次点击都重读 | `pages_security._of_log` | `test_the_page_reads_a_log_once`、`test_a_log_of_a_companys_size` |
| 更正：项目归档后有人打开过、再恢复，模块 15 和项目概览打不开（从 V4.5 起） | `behaviour.ds05` | `test_an_engagement_that_was_archived_looked_at_and_restored`、`test_an_engagement_restored_after_a_look_at_it` |
| 更正：没有行数的导出曾写成“共 0 行”；规则用不上的日志曾显示“没有行为风险提示” | `behaviour._exported`、`pages_security._behaviour` | `test_the_other_rules_do_not_call_unknown_rows_none`、`test_the_page_asks_what_unknown_names_are` |

### 未完成

| 内容 | 阶段 | 说明 |
|---|---|---|
| 多层控股（孙公司）、非同一控制下企业合并购买日公允价值调整、商誉及其减值的重算 | P2 | X-10 的少数股东权益按子公司账面所有者权益计算，未考虑购买日公允价值调整；长期股权投资按母公司直接投资的明细科目 |
| 子公司分红与母公司投资收益、期初未分配利润（以前年度未实现利润、少数股东权益）的抵销检查 | P2 | 目前只检查本年数 |
| 未实现利润的递延所得税、内部固定资产 / 无形资产交易、逆流交易中少数股东分担 | P2 | 未实现利润只按期末存货结存 × 销售方毛利率计算 |
| 合并现金流量表及所有者权益变动表的勾稽 | P2 | 只读取合并资产负债表及合并利润表 |
| 利润表同比使用上年财务报表 | P2 | 上期余额表为结账后余额（无损益）时，利润表项目不比较，只说明原因；尚未改为读取上年利润表 |
| 现金流量与净利润关系分析 | P2 | 需要现金流量表；V4.4 已导入银行流水，尚未按收支类别汇总 |
| 风险提示中的账龄分析 | P2 | 引擎已支持“一年以上占比”提示，但尚未导入账龄明细表，目前不会触发 |
| 序时账的抽样单位“业务交易”“原始单据” | P2 | 目前支持分录行和凭证（同方向合并）两种 |
| 期后序时账以外的截止测试资料（出库单、签收单）匹配 | P2 | V4.3 已用销项数电票检查收入跨期（X-11），出库单、签收单尚未读取 |
| 进项发票与采购、成本费用的核对 | P2 | V4.3 导入时区分销项、进项，进项发票只列示，未与序时账核对 |
| 数电票 PDF / OFD 版式文件、增值税发票查验平台结果 | P2 | 只读取 XML；元素名按公开资料，未取得税务机关的官方规范；发票真伪仍需在查验平台确认 |
| PDF / 图片格式的银行对账单 | P2 | 只读取 Excel / CSV 及中注协 XML；不做 OCR |
| 外币银行账户逐笔核对 | P2 | 外币账户只运行流水检查及资金流水提示，序时账没有原币金额时无法逐笔核对 |
| 银行询证函及回函核对、《已开立银行结算账户清单》与账户完整性 | P2 | 目前只提示有余额无流水的明细科目；未读取账户清单，未生成询证函 |
| 实际控制人、董监高等关联自然人的个人账户流水核查（发行类第5号 5-15） | P2 | 只导入公司账户；BF-01 提示与个人的往来，未与关联方清单比对 |
| 组成部分注册会计师的集团审计指令文本生成 | P2 | 目前只记录沟通、工作分配及完成状态 |
| 证据—交易—认定—程序模型 | P2 | — |
| 2026 年修订第30号准则的新报表格式 | P2 | 等待财政部发布格式 |
| 原有引擎生成的文字（异常交易提示说明及建议、范围确定原因、最近动态、各类错误信息）中文化 | P2 | 界面框架已为中英文，这些文字仍按原有引擎输出（英文）显示；P1、P2 服务生成的说明（勾稽原因、风险及错报提示、抵销参考金额的计算依据）为中文，英文界面中原样显示 |
| “7 集团审计范围”的审计调整与“12 审计错报管理”合并为一套记录 | P2 | 目前为两套记录：前者用于重新确定范围及仪表板的累计错报图，后者按第1251号汇总评价；仪表板图下注明后者未计入 |

## 五、待确认的专业判断问题

以下问题尚未得到回复。P1 按括号中的默认做法实施，均可在页面上修改，答复后调整：

1. **重要组成部分的默认识别方式**：P1 重建范围模块时，“财务重大性”是否沿用实务常见的
   单个组成部分占集团基准 15% 作为默认示例参数（可修改），还是不设默认值、由项目组每次输入？
   （P1 默认：15% 作为可修改的示例参数，只用于提示，判断由集团项目组记录。）
2. **2026 年修订的第30号准则**：是否需要支持提前执行的客户（例如境外上市企业 2027 年起执行）？
   若需要，在财政部发布新报表格式前，是否接受系统先按准则正文的分类搭建，待格式发布后调整？
   （P1 默认：暂不支持，继续使用财会〔2019〕6号格式。）
3. **重要性示例百分比**：页面默认值（利润总额 5%；实际执行的重要性为重要性的 65%；明显微小错报临界值为重要性的 5%）
   是否保留作为示例，还是改为空白、由项目组按事务所政策填写？
   （P1 默认：保留并标注为示例参数。）
4. **应收账款贷方余额的重分类方向**：当前默认重分类至“合同负债”（执行新收入准则的企业）。
   对未执行新收入准则或款项性质不是合同负债的情况，是否需要按客户逐项选择“预收款项”？
   （P1 默认：保持合同负债。）
5. **范围阈值过渡**：在 P1 完成之前，是否保留现有 15%/5% 范围建议（已标为示例参数），
   还是暂时隐藏自动建议、只显示各组成部分的贡献比例？
   （P1 默认：保留，移至模块 7 下部“报表项目测试范围（示例参数）”，重要组成部分按第1401号判断。）
