"""
main.py - AuditScope: the pages (app.py until V6.0)
===================================================
Modules follow the audit under the PRC standards (中国注册会计师审计准则):
   0 项目概览 Dashboard            1 客户资料接收 Client Data Intake
   2 数据校验及科目映射            3 集团财务数据 Group Financial Data
   5 重要性水平 Materiality        7 集团审计范围 Group Scoping
   9 明细数据接收 Detailed Data    10.1 审计抽样  10.2 异常交易提示
  10.3 模糊匹配                    11 审计证据及复用
  13 审计底稿及导出                14 系统管理 Administration
Modules 4, 6, 8 and 12 are planned (P1/P2) and are not shown as pages.
Pages 1-3 live in pages_cn.py; workflow steps in intake.py and pipeline.py.
Sign-in and the engagement list live in registry.py (auditscope_registry.db);
each engagement has its own SQLite database.
Start with:  streamlit run app.py    (deep link a page with ?page=ID, e.g. 10.1)
"""
from __future__ import annotations

import html
import os
import time

import altair as alt
import pandas as pd
import streamlit as st

import access
import db
import agents
import bank
import einvoice
import fieldwork
import intake
import pages_access
import pages_agents
import pages_cn
import pages_exports
import pages_p1
import pages_bank
import pages_einvoice
import pages_lock
import pipeline
import pages_sealing
import pages_security
import protect
import screen
import sealing
import security
from pages_cn import L, Once, choose, distinct, keep_choice, pick_record
from engines import (compute_materiality, add_hashes, ASSERTIONS,
                     required_assertions, reuse_summary, transaction_risk_scores,
                     alert_summary, DEFAULT_RULES, REVIEW_STATUSES, merge_reviews,
                     alerts_for_sampling, review_summary,
                     DEFAULT_FUZZY, find_candidates, compare_runs,
                     evaluate_mus, RELIABILITY_FACTORS, DEFAULT_ANOMALY)
from engines import einvoice_match
from engines.dashboard import scoping_staleness
from engines.passwords import guessed_first
from engines.sampling import SELECTION_KIND, SELECTION_KIND_EN
from engines.red_flags import RULE_META
import teamfolder
import workspace
from registry import ROLES, Changed, Locked, Registry, can
from pipeline import (account_type_map, current_requirements, first_engagement_id,
                      run_reuse_assessment)

HERE = os.path.dirname(os.path.abspath(__file__))
TPL = os.path.join(HERE, "data", "templates")

LOGO_SVG = """<svg width="38" height="38" viewBox="0 0 38 38" aria-hidden="true">
<rect width="38" height="38" rx="9" fill="#ffffff" fill-opacity=".12"/>
<rect x=".5" y=".5" width="37" height="37" rx="8.5" fill="none" stroke="#ffffff"
 stroke-opacity=".25"/>
<path d="M11 13h11M11 18h8M11 23h6" stroke="#9cc8f5" stroke-width="2.2"
 stroke-linecap="round"/>
<path d="M19.5 24.5l3.2 3.2 6.3-7.7" fill="none" stroke="#ffffff" stroke-width="2.6"
 stroke-linecap="round" stroke-linejoin="round"/></svg>"""
# V6.1: drawn here. A ":material/...:" icon of the browser's tab is fetched from Google each time.
TAB_ICON = LOGO_SVG.replace('fill="#ffffff" fill-opacity=".12"', 'fill="#17466f"', 1)

screen.install()                             # V6.1: before anything is shown
st.set_page_config(page_title="AuditScope", page_icon=TAB_ICON, layout="wide")
APP_VERSION = "6.1.0"
st.session_state["_run_at"] = time.monotonic()         # when this click came: pages_cn.Once

# ============================================================ Language + display labels
LANGS = {"zh": "中文", "en": "English"}
if st.session_state.get("lang") not in LANGS:          # Chinese at first; the same one clicked
    st.session_state["lang"] = st.session_state.get("_lang", "zh")       # again changes nothing
st.session_state["_lang"] = st.session_state["lang"]

# Stored values (statuses, scope decisions, sample types, roles ...) stay in English in
# the databases; ZH is the label shown on screen when Chinese is selected.
ZH = {
    "Done": "已完成", "In progress": "进行中", "Not started": "未开始",
    "Needs attention": "需关注", "Covered": "已覆盖",
    "High": "高", "Medium": "中", "Low": "低",
    "Import data": "导入数据", "Materiality": "重要性水平", "Scoping": "审计范围",
    "Red flags": "异常交易提示", "Alert review": "异常提示复核",
    "Fuzzy matching": "模糊匹配", "Sampling": "审计抽样", "Testing": "测试",
    "MUS evaluation": "货币单元抽样评价", "Misstatements": "错报",
    "Full Scope": "全面审计", "Specific Scope": "特定项目审计",
    "Analytical Review": "集团层面分析程序", "Not scoped": "未确定范围",
    "Open": "未处理", "Under review": "复核中", "Cleared": "已排除", "Escalated": "已升级",
    "Closed": "已关闭",
    "Target": "特定项目", "NSS": "非统计抽样", "MUS": "货币单元抽样",
    "Reusable": "可复用", "Partially reusable": "部分可复用", "Not reusable": "不可复用",
    "Not tested": "未测试", "Tested": "已测试",
    "Candidate": "候选", "Confirmed": "已确认", "Rejected": "已拒绝",
    "Pass": "通过", "Exception": "例外",
    "Preparer": "编制人", "Reviewer": "复核人", "Admin": "管理员",
    "Occurrence": "发生", "Existence": "存在", "Completeness": "完整性",
    "Accuracy": "准确性", "Valuation": "计价和分摊", "Cutoff": "截止",
    "Rights": "权利和义务",
    "Revenue": "收入", "Expense": "费用", "Asset": "资产", "Liability": "负债",
    "Component": "组成部分", "Account": "科目",
    "Accept: UML within TE": "可以接受：错报上限未超过 TE",
    "Not accepted: UML exceeds TE - extend testing or propose an adjustment":
        "不能接受：错报上限超过 TE，应扩大测试范围或提出审计调整建议",
    "This computer": "本机", "OneDrive team folder": "OneDrive 团队文件夹",
    "Key not handed out yet": "还没有拿到项目钥匙", "No database file": "没有数据库文件",
    "File cannot be opened": "文件打不开",
}
BENCHMARK_ZH = {"PBT": "利润总额", "Revenue": "营业收入", "Assets": "资产总额",
                "Equity": "净资产", "Expenses": "费用总额", "Other": "其他"}
ENG_STATUS_ZH = {"Active": "进行中", "Archived": "已归档"}
USER_STATUS_ZH = {"(no change)": "（不变）", "Active": "启用", "Inactive": "停用"}
MAT_FIELD_ZH = {"benchmark_type": "基准", "benchmark_amount": "基准金额",
                "percentage": "百分比", "adjustment_factor": "调整系数",
                "te_percentage": "TE 占 PM 比例", "sad_percentage": "SAD 占 PM 比例",
                "pm": "PM（财务报表整体的重要性）", "te": "TE（实际执行的重要性）",
                "sad": "SAD（明显微小错报临界值）"}
DRIVER_ZH = {"Benchmark amount": "基准金额", "Percentage": "百分比",
             "Adjustment factor": "调整系数"}
COL_ZH = {   # raw column name -> Chinese header (English keeps the column name)
    "engagement": "审计项目", "eng_key": "项目编号", "name": "名称", "status": "状态",
    "created_by": "创建人", "created_at": "创建时间", "username": "用户名",
    "display_name": "显示名称", "role": "角色", "active": "启用", "at": "时间（UTC）",
    "event": "事件", "detail": "详情", "engagement_id": "项目编号",
    "group_name": "集团名称", "financial_year": "会计年度", "currency": "币种",
    "industry": "行业", "risk_level": "风险水平", "prepared_by": "编制人",
    "reviewed_by": "复核人", "entity_id": "公司编号", "entity_name": "公司",
    "account_id": "科目编号", "account_code": "科目编码", "account_name": "科目名称",
    "account_type": "科目类型", "balance": "余额", "movement": "发生额",
    "revenue": "收入", "pbt": "利润总额", "assets": "资产", "liabilities": "负债",
    "prior_year_adjustment": "上年审计调整", "pbt_adjustment": "利润总额调整",
    "adjustment_total": "调整合计", "risk_rating": "风险评级",
    "contribution_pct": "贡献占比", "scope_decision": "范围判断", "scope_reason": "判断理由",
    "testing_required": "需要测试", "testing_type": "测试方式", "testing_reason": "测试理由",
    "adjustment_id": "调整编号", "amount": "金额", "description": "说明",
    "posted_by": "录入人", "posted_at": "录入时间", "applied_in_version": "已用于版本",
    "level": "层级", "item": "项目", "before": "变更前", "after": "变更后", "reason": "理由",
    "run_id": "运行编号", "run_at": "运行时间", "run_by": "运行人",
    "materiality": "重要性水平", "method": "方法", "params": "参数", "note": "备注",
    "te": "TE", "sad": "SAD", "pm": "PM", "n_samples": "样本数",
    "n_target": "特定项目数", "n_other": "抽样样本数", "population_id": "总体编号",
    "transaction_hash": "交易哈希", "sample_id": "样本编号", "sample_type": "样本类型",
    "selection_reason": "选取理由", "testing_status": "测试状态", "reuse_status": "复用状态",
    "assertions_reused": "复用的认定", "assertions_to_perform": "待执行的认定",
    "reuse_reason": "复用理由", "book_value": "账面金额", "confidence": "置信水平 %",
    "expected_misstatement": "预计错报", "sample_size": "样本量", "interval": "抽样间隔",
    "random_start": "随机起点", "items_selected": "已选项目数", "book_amount": "账面金额",
    "audited_amount": "审定金额", "tested_account": "测试科目", "assertion": "认定",
    "evidence_type": "证据类型", "evidence_reference": "底稿索引", "test_result": "测试结果",
    "test_date": "测试日期", "is_required": "必需", "review_status": "复核状态",
    "severity": "严重程度", "alert_score": "提示分数", "alert_type": "提示类型",
    "recommended_action": "建议程序", "review_note": "复核说明",
    "object_type": "对象类型", "object_key": "对象", "from_status": "原状态",
    "to_status": "新状态", "changed_by": "变更人", "changed_at": "变更时间",
    "documents": "凭证号", "red_flag_score": "异常提示分数", "alert_types": "提示类型",
    "in_target_sample": "已选为特定项目", "rank": "排名", "anomaly_score": "异常分数",
    "document_number": "凭证号", "factors": "主要因素", "caught_by_rules": "规则提示",
    "score": "分数", "kind": "类型", "doc_a": "凭证 A", "account_a": "科目 A",
    "doc_b": "凭证 B", "account_b": "科目 B", "hash_a": "哈希 A", "hash_b": "哈希 B",
    "decided_by": "决定人", "decided_at": "决定时间", "change": "变动",
}


def tr(value, table: dict = ZH):
    """On-screen label of a stored English value; English shows the value itself."""
    return L(table.get(value, value), value) if isinstance(value, str) else value


def col_labels(columns, **cfg) -> dict:
    """column_config with Chinese headers for raw column names (English unchanged)."""
    out = {k: L(COL_ZH[k], k) for k in columns if k in COL_ZH}
    out.update(cfg)
    return out


# ============================================================ Workspace + sign-in
WS = workspace.load(HERE)
protect.use_home(WS.home)                  # V4.5: this workspace's key
pages_security.key_gate(WS, HERE)          # V5.6.3: no page without a key that can be read
REG = Registry(WS.home, team=WS.team, local=WS.cache)
if not WS.team:
    REG.migrate_legacy(os.path.join(REG.home, "auditscope.db"))   # pre-V3.7 database
KEYS = st.session_state.setdefault("_keys", {})    # V5.8: open for this session, pages_sealing.py

AUTH_CSS = """
<style>
.stApp {background: #f3f5f9;}
header[data-testid="stHeader"] {display: none;}
[data-testid="stMainBlockContainer"] {max-width: none; padding: 0 0 0 44vw;}
[data-testid="InputInstructions"], [data-testid="stHeaderActionElements"] {display: none;}
.as-brand {position: fixed; top: 0; bottom: 0; left: 0; width: 44vw; z-index: 1;
  display: flex; flex-direction: column; justify-content: space-between;
  padding: 44px 56px 36px; color: #fff; overflow: hidden;
  background: radial-gradient(1200px 600px at -10% 110%, #2a6bb0 0%, rgba(42,107,176,0) 60%),
              linear-gradient(160deg, #0a2140 0%, #12325d 55%, #1f4e79 100%);}
.as-brand::after {content: ""; position: absolute; right: -140px; top: -140px;
  width: 420px; height: 420px; border-radius: 50%;
  border: 1px solid rgba(255,255,255,.10); box-shadow: 0 0 0 60px rgba(255,255,255,.03);}
.as-logo {display: flex; align-items: center; gap: 12px; font-size: 21px;
  font-weight: 700; letter-spacing: .2px;}
.as-logo svg {flex: none;}
.as-hero {max-width: 520px;}
.as-eyebrow {font-size: 12px; font-weight: 700; letter-spacing: 1.6px;
  text-transform: uppercase; color: #8fb8e8; margin-bottom: 14px;}
.as-hero h1 {font-size: 34px; line-height: 1.2; font-weight: 700; color: #fff;
  margin: 0 0 16px; padding: 0;}
.as-hero p {font-size: 15.5px; line-height: 1.6; color: #c9d8ea; margin: 0 0 26px;}
.as-feat {display: flex; gap: 12px; align-items: flex-start; margin: 0 0 14px;
  font-size: 15px; color: #e6eef8;}
.as-feat b {flex: none; width: 22px; height: 22px; border-radius: 50%;
  background: rgba(132,185,243,.18); color: #9cc8f5; font-size: 13px;
  display: flex; align-items: center; justify-content: center;}
.as-legal {font-size: 12.5px; color: #8aa3c2; display: flex; gap: 18px;}
.st-key-auth_card {max-width: 448px; margin: 8vh auto 3vh; background: #fff;
  border: 1px solid #e2e7ef; border-radius: 14px; padding: 38px 40px 30px;
  box-shadow: 0 1px 2px rgba(16,40,80,.04), 0 16px 40px rgba(16,40,80,.08);}
.st-key-lang_auth {align-self: flex-end; margin: -18px -6px -6px 0;}
.as-title {font-size: 26px; font-weight: 700; color: #101828; margin: 2px 0 6px;}
.as-sub {font-size: 14.5px; color: #5b6677; margin: 0 0 6px;}
.as-kicker {font-size: 12px; font-weight: 700; letter-spacing: 1.2px;
  text-transform: uppercase; color: #1f4e79;}
.as-step {display: flex; align-items: center; gap: 10px; font-size: 14px;
  font-weight: 700; color: #101828; margin: 10px 0 2px;}
.as-step span {width: 22px; height: 22px; border-radius: 50%; background: #1f4e79;
  color: #fff; font-size: 12px; display: flex; align-items: center;
  justify-content: center;}
.st-key-auth_card label p {font-size: 13px; font-weight: 600; color: #344054;}
.st-key-auth_card [data-testid="stTextInputRootElement"] {background: #fff;
  border: 1px solid #cdd5e0; border-radius: 8px;}
.st-key-auth_card [data-testid="stTextInputRootElement"]:focus-within {
  border-color: #1f4e79; box-shadow: 0 0 0 3px rgba(31,78,121,.14);}
.st-key-auth_card [data-baseweb="base-input"], .st-key-auth_card input {
  background: #fff !important;}
.st-key-auth_card input {height: 42px; font-size: 15px;}
.st-key-auth_card [data-baseweb="select"] > div {background: #fff;
  border: 1px solid #cdd5e0; border-radius: 8px; min-height: 44px;}
.st-key-auth_card [data-testid="stFormSubmitButton"] button,
.st-key-auth_card .st-key-join_team button {min-height: 46px; border-radius: 8px;
  font-weight: 600;}
.st-key-auth_card [data-testid="stFormSubmitButton"] button p {font-size: 15.5px;}
.as-ws {display: flex; align-items: center; gap: 12px; padding: 12px 14px;
  border: 1px solid #e2e7ef; border-radius: 10px; background: #f8fafc;}
.as-ws-icon {flex: none; width: 34px; height: 34px; border-radius: 8px;
  background: #e8f0fa; display: flex; align-items: center; justify-content: center;
  font-size: 17px;}
.as-ws-k {font-size: 11.5px; font-weight: 700; letter-spacing: .8px;
  text-transform: uppercase; color: #667085;}
.as-ws-v {font-size: 14px; font-weight: 600; color: #101828; line-height: 1.35;}
.as-ws-v small {display: block; font-weight: 400; color: #5b6677; font-size: 12.5px;
  word-break: break-all;}
.as-help {font-size: 13px; color: #5b6677; margin-top: 2px;}
.as-foot {max-width: 560px; margin: 0 auto 6vh; text-align: center; font-size: 12px;
  color: #8a94a6;}
@media (max-width: 900px) {
  .as-brand {display: none;}
  [data-testid="stMainBlockContainer"] {padding-left: 0;}
}
</style>
"""


def _brand_html() -> str:
    """The brand panel beside the sign-in card, in the selected language."""
    eyebrow = L("集团审计 · 从计划到测试", "Group audit · planning to testing")
    title = L("范围、抽样和异常提示的每一项判断，都记录理由。",
              "Every scope, sample and alert decision - with its reason.")
    intro = L("从重要性水平到审计证据：组成部分及科目范围、选取特定项目和统计抽样、"
              "跨科目复用审计证据以及异常交易提示复核，在同一个可追溯的流程中完成。",
              "From materiality to evidence: component and account scoping, target and "
              "statistical sampling, evidence reuse across accounts and red-flag review, "
              "in one traceable workflow.")
    feats = (L("重要性水平分版本记录，并列示每次修订对审计范围和样本量的影响",
               "Materiality versions and what each revision does to scope and sample "
               "size"),
             L("选取特定项目、非统计抽样及货币单元抽样（MUS），按认定复用审计证据",
               "Target, NSS and MUS sampling with assertion-level evidence reuse"),
             L("基于规则和机器学习的异常交易提示，复核过程留痕",
               "Rule-based and ML red flags, reviewed and logged"),
             L("项目组共享 OneDrive 文件夹，签出后编辑，任何人的工作都不会被覆盖",
               "Engagement teams share a OneDrive folder, with check-out so no one's "
               "work is overwritten"))
    legal = L("教学原型 · 仅使用模拟数据", "Educational prototype · simulated data only")
    return ("<div class='as-brand'>"
            f"<div class='as-logo'>{LOGO_SVG}<span>AuditScope</span></div>"
            f"<div class='as-hero'><div class='as-eyebrow'>{eyebrow}</div>"
            f"<h1>{title}</h1><p>{intro}</p>"
            + "".join(f"<div class='as-feat'><b>✓</b><span>{t}</span></div>" for t in feats)
            + f"</div><div class='as-legal'><span>{legal}</span>"
            f"<span>v{APP_VERSION}</span></div></div>")


def _auth_shell() -> None:
    st.markdown(AUTH_CSS + _brand_html(), unsafe_allow_html=True)


def _relabel() -> None:
    """The language has changed. The browser remembers a choice by its text on screen, so each
    one is handed over again in the new language. Otherwise the next click sends a text that no
    longer exists, and the choice falls back to the first option (the menu: to module 0). The
    second of two quick clicks still sends the old texts: it gets the choices of the first."""
    held = st.session_state.setdefault("_labels", {})
    if time.monotonic() - held.get("at", float("-inf")) >= pages_cn.DOUBLE_CLICK:
        held.update(at=time.monotonic(), of=_choices())
    for k, v in held["of"].items():
        st.session_state[k] = v


def _choices() -> dict:
    """What the lists and fields of the page hold; no button, file or table."""
    of = {}
    for k in list(st.session_state):
        v = st.session_state[k]
        items = v if isinstance(v, list) else [v]
        if items and all(type(x) in (str, int) for x in items) and not k.startswith(("_", "lang")):
            of[k] = v
    return of


def _sync_lang() -> None:
    if st.session_state.get("lang_auth") in LANGS:
        st.session_state["lang"] = st.session_state["lang_auth"]
    _relabel()


def _auth_lang() -> None:
    """Language switch on the sign-in card; once signed in it is in the sidebar."""
    st.session_state["lang_auth"] = st.session_state["lang"]
    st.segmented_control("语言 / Language", list(LANGS), key="lang_auth",
                         format_func=LANGS.get, label_visibility="collapsed",
                         on_change=_sync_lang)


def _heading(kicker: str, title: str, sub: str) -> None:
    st.markdown(f"<div class='as-kicker'>{kicker}</div><div class='as-title'>{title}"
                f"</div><div class='as-sub'>{sub}</div>", unsafe_allow_html=True)


def _workspace_card(ws: workspace.Workspace) -> None:
    icon = "☁️" if ws.team else "💻"
    where = (L("由 AUDITSCOPE_HOME 指定", "set by AUDITSCOPE_HOME") if ws.source == "env"
             else html.escape(ws.label))
    st.markdown(f"<div class='as-ws'><div class='as-ws-icon'>{icon}</div><div>"
                f"<div class='as-ws-k'>{L('工作区', 'Workspace')}</div>"
                f"<div class='as-ws-v'>{tr(ws.kind)}"
                f"<small>{where}</small></div></div></div>", unsafe_allow_html=True)


def _workspace_picker(prefix: str) -> tuple[str, bool]:
    """Choose This computer or a OneDrive team folder. Returns (folder, team)."""
    roots = workspace.onedrive_roots()
    kinds = ["This computer", "OneDrive team folder"]
    here = workspace.describe(HERE, roots)
    kind = st.radio(L("AuditScope 的数据保存在哪里？", "Where should AuditScope keep its data?"),
                    kinds, index=int(WS.team), key=f"{prefix}_kind", format_func=tr,
                    captions=[L(f"仅保存在本机 - {here}", f"Only on this computer - {here}"),
                              L("通过 OneDrive 与项目组共享",
                                "Shared with your engagement team through OneDrive")])
    if kind == kinds[0]:
        return HERE, False
    if roots:
        rc = st.columns([3, 2])
        root = rc[0].selectbox(L("OneDrive 账户", "OneDrive account"),
                               [r["path"] for r in roots],
                               format_func=lambda p: next(r["label"] for r in roots
                                                          if r["path"] == p),
                               key=f"{prefix}_root")
        name = rc[1].text_input(L("文件夹", "Folder"), value=workspace.DEFAULT_TEAM_FOLDER,
                                key=f"{prefix}_folder")
        path = os.path.join(root, name.strip() or workspace.DEFAULT_TEAM_FOLDER)
        where = workspace.describe(path, roots)
        st.caption(L(f"{where}（不存在时自动创建）。请在 OneDrive 中将此文件夹共享给项目组。",
                     f"{where} - created if it does not exist. "
                     f"Share this folder with your team in OneDrive."))
    else:
        path = st.text_input(L("已同步的文件夹", "Synced folder"), key=f"{prefix}_path",
                             placeholder=L("OneDrive 文件夹路径",
                                           "Path to a OneDrive folder")).strip()
        st.caption(L("本机未找到 OneDrive 文件夹：请登录 OneDrive 应用，或输入已同步文件夹的路径。",
                     "No OneDrive folder found on this computer: sign in to the OneDrive "
                     "app, or enter the path of a synced folder."))
    return path, True


def _footer() -> None:
    st.markdown(f"<div class='as-foot'>AuditScope {APP_VERSION} · "
                + (L("已开启项目文件加密 · 教学原型",
                     "engagement file encryption on · educational prototype")
                   if sealing.is_on(REG) else
                   L("密码以加盐 PBKDF2-SHA256 哈希存储 · 教学原型",
                     "salted PBKDF2-SHA256 password hashes · educational prototype"))
                + "</div>", unsafe_allow_html=True)


if not REG.has_users():
    _auth_shell()
    with st.container(key="auth_card"):
        _auth_lang()
        _heading(L("首次设置", "First-time setup"), L("创建工作区", "Create your workspace"),
                 L("选择审计项目数据的存放位置，然后创建管理员账户。系统没有默认密码。",
                   "Choose where the engagement data lives, then create the "
                   "administrator account. There is no default password."))
        choice = (WS.home, WS.team)
        if WS.source != "env":
            st.markdown(f"<div class='as-step'><span>1</span>{L('工作区', 'Workspace')}"
                        f"</div>", unsafe_allow_html=True)
            choice = _workspace_picker("setup")
            if choice[1] and choice[0] and workspace.has_users(choice[0]):
                st.info(L("项目组已在使用此文件夹。请使用管理员为你创建的账户登录。",
                          "Your team already uses this folder. Sign in with the account "
                          "your administrator created for you."))
                if st.button(L("加入此团队文件夹", "Join this team folder"), type="primary",
                             width="stretch", key="join_team"):
                    workspace.save(*choice)
                    st.rerun()
                st.stop()
            st.markdown(f"<div class='as-step'><span>2</span>{L('管理员', 'Administrator')}"
                        f"</div>", unsafe_allow_html=True)
        with st.form("setup", border=False):
            u = st.text_input(L("用户名", "Username"), placeholder=L("例如 r.wang", "e.g. r.wang"))
            dn = st.text_input(L("显示名称", "Display name"),
                               placeholder=L("例如 R. Wang", "e.g. R. Wang"))
            pc = st.columns(2)
            p1 = pc[0].text_input(L("密码", "Password"), type="password",
                                  placeholder=L("至少 8 个字符", "8+ characters"))
            p2 = pc[1].text_input(L("确认密码", "Confirm password"), type="password")
            go = st.form_submit_button(L("创建工作区", "Create workspace"), type="primary",
                                       width="stretch")
        if go:
            home, team = choice
            if p1 != p2:
                st.error(L("两次输入的密码不一致。", "Passwords do not match."))
            elif not home:
                st.error(L("请选择团队文件夹。", "Choose the team folder."))
            else:
                try:
                    os.makedirs(home, exist_ok=True)
                    protect.use_home(home)         # its own key signs its first rows, too
                    reg = (REG if (home, team) == (WS.home, WS.team)
                           else Registry(home, team=team))
                    reg.create_user(u, dn, "Admin", p1)
                    if WS.source != "env":
                        workspace.save(home, team)
                    st.session_state["user"] = reg.authenticate(u, p1)
                    st.rerun()
                except (ValueError, OSError, TimeoutError) as e:
                    st.error(L(str(e), getattr(e, "en", str(e))))
    _footer()
    st.stop()

if not st.session_state.get("user"):
    _auth_shell()
    with st.container(key="auth_card"):
        _auth_lang()
        _heading("AuditScope", L("登录", "Sign in"),
                 L("欢迎回来。请使用你的 AuditScope 账户登录。",
                   "Welcome back. Sign in with your AuditScope account."))
        if _why := st.session_state.pop("_closed", None):
            st.warning(L(*{
                "account deactivated": (
                    "你的账户已停用，系统已让你退出。请联系管理员。",
                    "Your account was deactivated and you were signed out. Ask an administrator."),
                "account changed": (
                    "你的账户与操作日志对不上，可能有人绕过系统改动过，系统已让你退出。请联系管理员核对。",
                    "Your account is not as the log has it: somebody may have changed it outside "
                    "the program, and you were signed out. Ask an administrator to look into it."),
                "left alone": (
                    "长时间没有操作，系统已保存你的工作并让你退出。请重新登录。",
                    "Nothing was done for a long while: your work was saved and you were signed "
                    "out. Please sign in again.")}.get(_why, (
                        "你的密码已被重置，系统已保存你的工作并让你退出。请用新密码登录。",
                        "Your password was reset. Your work was saved and you were signed out: "
                        "sign in with the new password."))))
        _once = Once("login")                  # V6.1: a double click is one try, not two
        with st.form("login", border=False):
            u = st.text_input(L("用户名", "Username"), max_chars=32,
                              placeholder=L("例如 r.wang", "e.g. r.wang"))
            pw = st.text_input(L("密码", "Password"), type="password", max_chars=200,
                               placeholder=L("请输入密码", "Your password"))
            go = st.form_submit_button(L("登录", "Sign in"), type="primary", width="stretch")
        if _once(go):
            user = None
            try:
                user = REG.authenticate(u, pw)
                _once.say("用户名或密码错误，或账户已停用。",
                          "Unknown user, wrong password or inactive account.", "error")
            except Locked as e:
                _once.say(f"{e}。忘记密码时，可以请管理员重置。",
                          f"{e.en}. If you forgot it, ask an administrator to reset it.", "error")
            except Changed as e:
                _once.say(f"{e}。", f"{e.en}.", "error")
            if not user:
                _once.done()
            # The first of two clicks may stop at any look into the session, and the second one
            # signs in again: what the first has found out is kept.
            KEYS.setdefault("tried", REG.failed_before(user["username"]))
            KEYS["weak"] = guessed_first(pw, (user["username"],))
            KEYS["mine"], KEYS["choose"] = sealing.sign_in(REG, user["username"], pw)
            st.session_state["user"] = user
            st.rerun()
        _once.said()
        _workspace_card(WS)
        if WS.source != "env":
            with st.expander(L("更换工作区", "Change workspace")):
                home, team = _workspace_picker("signin")
                if team and home and not workspace.has_users(home):
                    st.caption(L("此文件夹中还没有 AuditScope 工作区：接下来将为其创建管理员。如需将本机的"
                                 "审计项目迁移到该文件夹，请在此登录后使用“14 系统管理”。",
                                 "No AuditScope workspace in this folder yet: you will "
                                 "create its administrator next. To move this computer's "
                                 "engagements there, sign in here and use "
                                 "'14 Administration' instead."))
                if st.button(L("使用此工作区", "Use this workspace"), disabled=not home or (
                        os.path.realpath(home) == os.path.realpath(WS.home)
                        and team == WS.team)):
                    os.makedirs(home, exist_ok=True)
                    workspace.save(home, team)
                    st.rerun()
        st.markdown("<div class='as-help'>"
                    + L("忘记密码？请联系管理员在“14 系统管理”中重置。",
                        "Forgot your password? Ask an administrator to reset it on "
                        "'14 Administration'.")
                    + "</div>", unsafe_allow_html=True)
    _footer()
    st.stop()

# V5.7: the account as it is now, at every click: a right taken away is gone with the next one.
_account = REG.user(st.session_state["user"]["username"])
USER = _account or st.session_state["user"]
ME = USER["display_name"]
CAN_ADMIN = can(USER["role"], "admin")


def con():
    return db.connect(DB_PATH)


def _box(key: int, emergency: bool = False) -> sealing.Box:
    """V5.8: how an engagement's file in the team folder is read and written: with the person's
    own key, or in an emergency access with the recovery key."""
    return sealing.Box(REG, key, KEYS.get("recovery", {}).get(key) if emergency
                       else KEYS.get("mine"), USER["username"])


def _renew(box: sealing.Box) -> None:
    """V5.8: other people may open the engagement than its file is encrypted for. It gets a new
    key: now, or if somebody else is working on it, with their next save. Whoever is not among
    them any more leaves that to their check-in: it still has to save their last changes."""
    shared = REG.engagement_path(box.eng_key)
    try:
        if WS.team and box.key and box.now().get(box.by) == box.key.public and box.due(shared):
            teamfolder.reseal(WS.home, box.eng_key, shared, box.by, box)
    except (ValueError, OSError):
        pass                                     # not completely synced yet: the next time


def _renew_mine() -> None:
    """Right after sign-in, and when an account's key has ended: archived engagements too, as
    nobody saves those any more."""
    for k in MINE if WS.team else ():
        _renew(_box(k))


def _check_in(key: int, release: bool = True, quiet: bool = False) -> None:
    """Team folder: save a checked-out engagement back (and release it)."""
    path = teamfolder.cache_paths(WS.cache, key)[0]
    if not teamfolder.has_work(WS.home, WS.cache, key, USER["username"]):
        return                                   # not checked out here
    # Fetched before the work, see Once: a project checked in but missing in this set would be
    # checked out again at once, and nobody else could edit it.
    view, once = st.session_state.setdefault("team_view", set()), Once("team", time.monotonic())
    if not quiet:
        st.session_state["team_rerun"] = True    # the message is not in the fragment
        if not once(True):
            return                               # the second of two clicks
    if agents.active(path):                      # V5.0: agents still write to this copy
        if not quiet:
            once.say("智能体正在运行，请等待完成，或在“16 智能体协作”中停止后再保存。",
                     "Agents are running: wait for them, or stop them on '16 Agent Team', "
                     "then save.", "error")
            once.noted()
            return
        agents.stop(path)
    try:
        r = teamfolder.save(WS.home, WS.cache, key, REG.engagement_path(key),
                            USER["username"], release=release, box=_box(key))
    except sealing.NoKey:
        once.say("没有保存：你现在的钥匙打不开加密后的团队文件。你的更改仍在本机，项目仍由你签出："
                 "请退出并重新登录，再保存。",
                 "Not saved: your present key does not open the encrypted team file. Your changes "
                 "are still on this computer and the engagement is still checked out to you: sign "
                 "out, sign in again and save.", "error")
        once.noted()
        st.session_state["team_rerun"] = True
        return
    except sealing.Damaged as e:                 # V5.8: it is not what was saved last
        once.say(f"没有保存：{e}。你的更改仍在本机，项目仍由你签出。",
                 f"Not saved: {e.en}. Your changes are still on this computer and the engagement "
                 f"is still checked out to you.", "error")
        once.noted()
        st.session_state["team_rerun"] = True
        return
    except teamfolder.ConflictError as e:
        shared = os.path.dirname(e.copy) == os.path.dirname(REG.engagement_path(key))
        once.say("没有写入团队文件：项目已不由你签出，或者团队文件在你签出后被改动过。你的工作另存为"
                 + (f"团队文件夹中的冲突副本“{os.path.basename(e.copy)}”。" if shared else
                    f"本机的 {e.copy}，没有放进团队文件夹。"), str(e), "error")
        once.noted()
        st.session_state["team_rerun"] = True
        return
    except ValueError as e:
        once.say(str(e), str(e), "error")
        once.noted()
        st.session_state["team_rerun"] = True
        return
    if release:
        view.add(key)
    if quiet:
        st.session_state["team_rerun"] = True
    else:
        once.noted(("已保存到团队文件夹" if r["saved"] else "没有需要保存的更改")
                   + ("；已签入，其他成员现在可以编辑。" if release else "；仍由你签出。"),
                   ("Saved to the team folder" if r["saved"] else "No changes to save")
                   + ("; checked in - others can edit it now." if release
                      else "; still checked out to you."))


def _holder(lk: dict) -> list[str]:
    """Who has the engagement checked out, on which computer and since when. That is what the file
    of the check-out says, and whoever has the folder can write into it."""
    return [screen.literal(x) for x in (lk["display_name"], lk["machine"],
                                        lk["checked_out_at"][5:16])]


def _check_out(key: int, take_over: bool = False) -> None:
    st.session_state.setdefault("team_view", set()).discard(key)
    st.session_state["take_over"] = take_over
    st.session_state["team_rerun"] = True


def _sign_out(closed: str = "") -> None:
    """closed: why the program signs the person out."""
    if WS.team and st.session_state.get("_last_eng") is not None:
        _check_in(st.session_state["_last_eng"], quiet=True)
    teamfolder.forget(WS.cache, ())              # V5.8: no readable copy is left behind
    if closed:
        REG.log("system", "signed out", f"{USER['username']}: {closed}")
    else:
        REG.log(USER["username"], "sign-out")
    lang = st.session_state.get("lang")
    for k in list(st.session_state):
        del st.session_state[k]
    st.session_state["lang"] = lang if lang in LANGS else "zh"   # sign-in page keeps it
    st.session_state["_closed"] = closed


if not _account or sealing.is_void(REG, KEYS.get("mine")):     # V5.8: with it, their key is void
    _sign_out("password reset" if _account else
              "account changed" if REG.in_use(USER["username"]) else "account deactivated")
    st.rerun()                                 # before the page is drawn: it clears the fields

pages_lock.cover(REG, USER, _sign_out)         # V6.1: after a while without a click
pages_lock.rest(_choices)

if KEYS.get("choose"):                         # V5.8: nothing opens before that
    _auth_shell()
    with st.container(key="auth_card"):
        _auth_lang()
        _heading(html.escape(ME), L("设置你自己的密码", "Set a password of your own"),
                 L(*pages_sealing.WHY[KEYS["choose"]]))
        pages_sealing.first_password(REG, USER["username"], KEYS)
        st.button(L("退出", "Sign out"), on_click=_sign_out)
    _footer()
    st.stop()


# ============================================================ Sidebar
st.sidebar.markdown(
    "<div style='display:flex;align-items:center;gap:10px;margin:0 0 4px'>"
    + LOGO_SVG.replace('fill="#ffffff" fill-opacity=".12"', 'fill="#1f4e79"')
    .replace('stroke="#ffffff"\n stroke-opacity=".25"', 'stroke="none"')
    + "<span style='font-size:1.45rem;font-weight:700;color:#0a2140'>AuditScope</span>"
    "</div>", unsafe_allow_html=True)
st.sidebar.segmented_control("语言 / Language", list(LANGS), key="lang", on_change=_relabel,
                             format_func=LANGS.get, label_visibility="collapsed")
st.sidebar.caption(L("集团审计辅助系统（中国注册会计师审计准则）",
                     "Group audit support under the PRC auditing standards"))
sc = st.sidebar.columns([3, 2])
sc[0].markdown(f"**{screen.literal(ME)}**  \n{tr(USER['role'])}")
sc[1].button(L("退出", "Sign out"), on_click=_sign_out)
with st.sidebar:
    pages_lock.came_before(REG, KEYS)

if not REG.list_engagements():
    REG.create_engagement("New engagement", USER["username"])
MINE = access.mine(REG, USER["username"])      # V5.7: an engagement opens for its members only
ENGS = [e for e in REG.list_engagements() if e["eng_key"] in MINE]
_names = distinct({e["eng_key"]: e["name"] for e in ENGS})
ENG_KEY = pick_record(st.sidebar, L("审计项目", "Engagement"), _names, "eng_key") if ENGS else None
EMERGENCY = ENG_KEY is not None and MINE[ENG_KEY]["kind"] == "emergency"
for k in [k for k in KEYS.get("recovery", {}) if MINE.get(k, {}).get("kind") != "emergency"]:
    del KEYS["recovery"][k]                    # V5.8: it was for that access only
CAN_REVIEW = ENG_KEY is not None and can(MINE[ENG_KEY]["rights"], "review")
if st.session_state.get("_mine") != set(MINE):
    if WS.team:                                # taken away while no window was open: hand it back
        for lk in teamfolder.list_locks(WS.home):
            if teamfolder.is_mine(lk, USER["username"]) and (
                    MINE.get(lk["eng_key"]) or {"kind": "emergency"})["kind"] == "emergency":
                _check_in(lk["eng_key"], quiet=True)
    teamfolder.forget(WS.cache, {k for k in MINE if WS.team or MINE[k]["kind"] == "emergency"})
    st.session_state["_mine"] = set(MINE)
    _renew_mine()
if st.session_state.get("_last_eng") != ENG_KEY:
    for k in ("rescope", "cn_bench", "cn_tb_file"):
        st.session_state.pop(k, None)          # results belong to one engagement
    Once.other_engagement()
    st.session_state["_choose"] = {k: v for k, v in st.session_state.get("_choose", {}).items()
                                   if k == "eng_key"}
    prev = st.session_state.get("_last_eng")
    if WS.team and prev is not None:
        _check_in(prev, quiet=True)            # leaving it (or archived): save and release
    if prev is not None:
        st.session_state["_turn"] = "new"      # and so do its fields: see _open_module
        if prev not in MINE:
            pages_access.closed(REG, prev)
    st.session_state["_last_eng"] = ENG_KEY
SHARED_DB = DB_PATH = TEAM = SHUT = BOX = None
if ENG_KEY is None:                            # only what belongs to the workspace: see PAGES
    pass
elif not WS.team and os.path.exists(p := REG.engagement_path(ENG_KEY)) and sealing.read_header(p):
    st.error(L("这个文件夹中的项目文件已加密，只能作为团队文件夹打开：请退出，在登录页的“更换工作区”中选择 OneDrive "
               "团队文件夹（用 AUDITSCOPE_HOME 指定工作区时，同时设置 AUDITSCOPE_TEAM=1）。",
               "The engagement files in this folder are encrypted, so it has to be opened as a "
               "team folder: sign out and choose the OneDrive team folder under 'Change "
               "workspace' (with AUDITSCOPE_HOME, set AUDITSCOPE_TEAM=1 as well)."))
    st.stop()
elif EMERGENCY and not WS.team:                # a copy, new at every click
    SHARED_DB = REG.engagement_path(ENG_KEY)
    TEAM = {"mode": "readonly", "lock": None, "resumed": False, "path": db.snapshot(
        SHARED_DB, teamfolder.cache_paths(WS.cache, ENG_KEY)[1])}
elif WS.team:
    SHARED_DB, BOX = REG.engagement_path(ENG_KEY), _box(ENG_KEY, EMERGENCY)
    try:
        if EMERGENCY or ENG_KEY in st.session_state.get("team_view", set()):
            lk = teamfolder.read_lock(WS.home, ENG_KEY)
            TEAM = {"mode": "readonly", "lock": lk, "resumed": False,
                    "path": teamfolder.snapshot(WS.cache, ENG_KEY, SHARED_DB, BOX)}
        else:
            TEAM = teamfolder.open_engagement(
                WS.home, WS.cache, ENG_KEY, SHARED_DB, USER["username"], ME,
                take_over=st.session_state.pop("take_over", False), box=BOX)
        if TEAM["mode"] == "edit":             # nobody else writes the file meanwhile
            _renew(BOX)
    except (sealing.NoKey, sealing.Damaged) as _e:         # V5.8: only the workspace opens
        SHUT = ENG_KEY, MINE[ENG_KEY], _e
        ENG_KEY, EMERGENCY, CAN_REVIEW, SHARED_DB = None, False, False, None
else:
    SHARED_DB = REG.engagement_path(ENG_KEY)
READONLY = bool(TEAM and TEAM["mode"] == "readonly")
DB_PATH = TEAM["path"] if TEAM else SHARED_DB
try:                                           # V4.5: protects an older database
    _protected = DB_PATH and db.init_db(DB_PATH, USER["username"])
except protect.KeyMismatchError as _e:
    st.error(L("无法打开该审计项目：", "Cannot open this engagement: ") + str(_e))
    st.stop()
if _protected and not READONLY:                # a copy is not the engagement
    REG.log(USER["username"], "data protected", f"{_protected['values']} values, "
            f"{_protected['files']} files", eng_key=ENG_KEY)


def audit(event: str, detail: str = "", **kw) -> None:
    """V4.5: write one row to the access log (views, exports, reveals)."""
    REG.log(USER["username"], event, detail, eng_key=ENG_KEY, **kw)


def go_to(pid: str) -> None:
    """Button callback: switch the sidebar navigation to another module."""
    choose("nav", pid)


def base_ctx() -> dict:
    return {"con": con, "me": ME, "can_review": CAN_REVIEW, "can_admin": CAN_ADMIN,
            "reviewer": can(USER["role"], "review"),             # by the account, not here
            "go_to": go_to, "username": USER["username"], "role": USER["role"], "mine": MINE,
            "audit": audit, "reg": REG, "home": WS.home, "eng_key": ENG_KEY,
            "local_home": WS.cache if WS.team else WS.home,      # never synced
            "version": APP_VERSION,
            "db_path": DB_PATH, "readonly": READONLY,
            "team": WS.team, "keys": KEYS, "box": _box, "renew": _renew}


@st.fragment(run_every="4s")
def _team_status() -> None:
    """Sidebar check-out status; refreshes on its own so it never lags an action."""
    if st.session_state.pop("team_rerun", False):
        st.rerun()                               # mode changed: rerun the whole page
    lk = teamfolder.read_lock(WS.home, ENG_KEY)
    if TEAM["mode"] == "edit" and teamfolder.is_mine(lk, USER["username"]):
        dirty = teamfolder.has_unsaved_changes(WS.cache, ENG_KEY, lk)
        since = lk["checked_out_at"][5:16]
        st.markdown(L(f"✏️ **已由你签出**  \n:gray[自 {since} 起 - "
                      f"{'有未保存的更改' if dirty else '所有更改均已保存'}]",
                      f"✏️ **Checked out to you**  \n:gray[since {since} - "
                      f"{'unsaved changes' if dirty else 'all changes saved'}]"))
        tc = st.columns(2)
        tc[0].button(L("保存", "Save"), on_click=_check_in, args=(ENG_KEY, False),
                     width="stretch",
                     help=L("将更改写入团队文件夹，并继续编辑",
                            "Write your changes to the team folder and keep editing"))
        tc[1].button(L("签入", "Check in"), on_click=_check_in, args=(ENG_KEY,),
                     width="stretch",
                     help=L("保存到团队文件夹，并释放该审计项目",
                            "Save to the team folder and release the engagement"))
    elif lk and not teamfolder.is_mine(lk, USER["username"]):
        who, pc, since = _holder(lk)
        st.markdown(L(f"🔒 **只读** - {who} 正在编辑  \n:gray[设备 {pc}，自 {since} 起]",
                      f"🔒 **Read-only** - {who} is editing"
                      f"  \n:gray[on {pc} since {since}]"))
        if teamfolder.is_stale(lk):
            st.button(L(f"接管（闲置超过 {teamfolder.STALE_HOURS} 小时）",
                        f"Take over (idle > {teamfolder.STALE_HOURS} h)"),
                      on_click=_check_out, args=(ENG_KEY, True), width="stretch")
    else:
        st.markdown(L("📖 **正在查看团队副本**  \n:gray[已签入 - 无人编辑]",
                      "📖 **Viewing the team copy**  \n:gray[checked in - nobody is "
                      "editing it]"))
        st.button(L("签出以编辑", "Check out to edit"), on_click=_check_out,
                  args=(ENG_KEY,), type="primary", width="stretch")
    st.caption(f"☁️ {html.escape(WS.label)}")


def _keep_up() -> None:
    """V5.8, every half minute: see pages_access.status."""
    if sealing.is_void(REG, KEYS.get("mine")):
        st.rerun()
    if BOX and TEAM["mode"] == "edit":
        _renew(BOX)


WAITS = pages_sealing.waiting(pages_sealing.state(base_ctx(), ENG_KEY)) \
    if ENG_KEY is not None and not EMERGENCY else ""       # V5.8: for a key this person has
with st.sidebar:
    if ENG_KEY is not None:
        pages_access.status(REG, USER, MINE[ENG_KEY], WAITS, _keep_up)
        pages_sealing.no_key_yet(base_ctx())
    if TEAM and not EMERGENCY:
        _team_status()
    if WS.team:                                # also why an engagement that is shut was not saved
        Once("team").said()

PAGE_NAMES = {   # id: (中文, English)
    "0": ("项目概览", "Dashboard"), "1": ("客户资料接收", "Client Data Intake"),
    "2": ("数据校验及科目映射", "Data Validation & Mapping"),
    "3": ("集团财务数据", "Group Financial Data"),
    "4": ("初步分析程序", "Preliminary Analytical Review"),
    "5": ("重要性水平", "Materiality"), "6": ("重大错报风险评估", "Risk Assessment"),
    "7": ("集团审计范围", "Group Scoping"), "8": ("客户资料清单", "Client Request List"),
    "9": ("明细数据接收", "Detailed Data Intake"),
    "10.1": ("审计抽样", "Sampling"), "10.2": ("异常交易提示", "Unusual Transactions"),
    "10.3": ("模糊匹配", "Fuzzy Matching"), "11": ("审计证据及复用", "Evidence & Reuse"),
    "12": ("审计错报管理", "Misstatements"),
    "13": ("审计底稿及导出", "Working Papers & Export"), "14": ("系统管理", "Administration"),
    "15": ("数据安全", "Data Security"), "16": ("智能体协作", "Agent Team")}
# Without an engagement: what belongs to the workspace
PAGES = list(PAGE_NAMES) if ENG_KEY is not None else [
    "14", *["15"] * can(USER["role"], "review")]


def page_label(pid: str) -> str:
    return f"{pid} {L(*PAGE_NAMES[pid])}"


if st.session_state.get("nav") is None:               # first run: honour ?page=ID
    st.session_state["nav"] = st.query_params.get("page")
keep_choice({p: page_label(p) for p in PAGES}, "nav")
page = st.sidebar.radio(L("功能模块", "Modules"), PAGES, key="nav", format_func=page_label)
st.session_state["_place"] = pages_lock.here()
st.session_state["_readonly"] = READONLY and page not in ("14", "15")      # these: the workspace
_views = st.session_state.setdefault("_views", set())
_seen = ENG_KEY is not None and MINE[ENG_KEY]["member_id"], page
if _seen not in _views:                               # V4.5: once per module and session
    _views.add(_seen)                                 # (V5.7: and per access given)
    audit("view", PAGE_NAMES[page][0], obj=page)
if st.session_state.get("_turn") == "new":
    page = None


@st.fragment(run_every=0.3)
def _open_module() -> None:
    """Another engagement was chosen. A field keeps what it holds as long as it is on the page,
    in the browser too: the last client's text would stand in this client's form and could be
    saved there. Both forget it only after a complete run without the field. This is that run;
    the module opens in the next one, which starts by itself."""
    if st.session_state.get("_turn") == "done":
        st.rerun()


def _detail_export(c, eid: int) -> None:
    """V4.5: detail data, masked, at most the per-export row limit."""
    st.subheader(L("明细数据导出（受控）", "Detail data export (controlled)"))
    cap = int(REG.security_settings()["export_cap"])
    st.caption(L(f"银行账号只显示后四位；单次最多 {cap:,} 行（管理员可在“15 数据安全”中调整），"
                 "超过时请按公司或日期缩小范围。",
                 f"Account numbers show the last four digits; at most {cap:,} rows per export "
                 f"(an Admin can change it on '15 Data Security'), narrow by company or date "
                 f"above that."))
    ents = {e["entity_id"]: e["entity_name"] for e in intake.entities(c, eid)}
    f = st.columns([2, 2, 1.3, 1.3])
    ds = f[0].selectbox(L("数据", "Data"), list(security.DETAIL_SETS),
                        format_func=lambda k: L(*security.DETAIL_SETS[k]), key="dx_set")
    ent = f[1].selectbox(L("公司", "Company"), ["", *ents],
                         format_func=lambda k: L("全部公司", "All companies") if k == ""
                         else ents[k], key="dx_ent") or None
    start = f[2].date_input(L("开始日期", "From"), value=None, key="dx_from")
    end = f[3].date_input(L("结束日期", "To"), value=None, key="dx_to")
    df = security.detail_frame(c, eid, ds, ent, start and start.isoformat(),
                               end and end.isoformat())
    if df.empty:
        st.info(L("没有符合条件的数据。", "Nothing matches."))
        return
    if len(df) > cap:
        st.warning(L(f"共 {len(df):,} 行，超过单次导出上限 {cap:,} 行：请缩小范围。",
                     f"{len(df):,} rows, above the {cap:,}-row limit: narrow it down."))
        return
    what = security.DETAIL_SETS[ds]
    pages_exports.export_box(
        base_ctx(), "detail", L(f"{what[0]}，{len(df):,} 行（.xlsx）",
                                f"{what[1]}, {len(df):,} rows (.xlsx)"),
        what[0], f"AuditScope_{ds}_{ent or 'all'}.xlsx",
        lambda: (security.detail_export(df, cap, L(*what)), len(df)),
        cap=cap, about=(ds, ent, start, end))


st.sidebar.divider()
st.sidebar.caption(L("教学原型 · 模拟数据 · 不含客户保密信息或事务所专有方法",
                     "Educational prototype - simulated data - no client-confidential "
                     "information or proprietary firm methodology"))

pages_access.messages()
if BOX and SHARED_DB:
    pages_sealing.older(BOX, SHARED_DB, REG.security_settings()["timezone"])
if SHUT and isinstance(SHUT[2], sealing.NoKey):
    pages_sealing.shut(base_ctx(), SHUT[0], _names[SHUT[0]], SHUT[1])
elif SHUT:
    st.error(L(f"“{_names[SHUT[0]]}”打不开：{SHUT[2]}。请稍后再试；仍打不开时，在 OneDrive 的版本历史中恢复上一个版本。",
               f"{_names[SHUT[0]]} cannot be opened: {SHUT[2].en}. Try again later; if it stays "
               f"so, restore the previous version from OneDrive's version history."))
elif ENG_KEY is None:
    pages_access.nothing_open(base_ctx())
elif EMERGENCY:
    st.info(L("👁 临时进入：这里显示项目的只读副本，所做的更改不会保存。打开的模块和导出都会记录，"
              "由其他人核对。",
              "👁 Emergency access: a read-only copy of the engagement; changes made here are not "
              "saved. The modules opened and every export are logged and looked at by somebody "
              "else."))
elif READONLY:
    lk = TEAM["lock"]
    who, pc, _ = _holder(lk) if lk else ("", "", "")
    st.info(L("📖 团队文件夹的只读副本 - ", "📖 Read-only copy of the team folder - ")
            + (L(f"{who} 已在 {pc} 上签出此审计项目。",
                 f"{who} has this engagement checked out on {pc}. ")
               if lk else L("项目已签入。", "it is checked in. "))
            + L("在此所做的更改不会保存；", "Changes made here are not saved; ")
            + (L("如需编辑，请在侧边栏签出。", "check it out in the sidebar to edit.")
               if not lk else
               L("请对方签入后再重新打开。", "ask them to check it in, then reopen it.")))


if ENG_KEY is not None and page in ("0", "1", "2", "3", "9", "15", "16"):
    # V5.6.3: what opens, receives or signs
    c = con()
    pages_security.key_notice(c, WS.home)
    c.close()


# ============================================================ Page 0: Dashboard
RAMP = ["#0e3d7e", "#257de0", "#84b9f3"]        # done -> in progress -> not started
STATUS_ICON = {"Done": "🟢", "In progress": "🟡", "Not started": "⚪",
               "Needs attention": "🔴"}
PRIORITY_BADGE = {"High": "red", "Medium": "orange", "Low": "gray"}   # badge colour


@st.cache_data(show_spinner=False)
def _portfolio(entries: tuple) -> list[dict]:
    """entries: ((registry row items, db path, file mtime), ...) - mtime keys the cache."""
    return pipeline.portfolio([(dict(e), path) for e, path, _ in entries])


def _open_engagement(key: int) -> None:
    choose("eng_key", key)


if page is None:
    _open_module()
    st.session_state["_turn"] = "done"
elif page == "0":
    st.title(page_label("0"))
    tab_eng, tab_all = st.tabs([L("本项目", "This engagement"),
                                L("我的项目", "My engagements")], key="home_tabs")

    with tab_eng:
        c = con()
        dash = pipeline.dashboard(c)
        pages_cn.intake_panel(c)
        eid0 = intake.engagement_id(c)
        p1 = (fieldwork.p1_status(c, eid0) if eid0 is not None
              and intake.entities(c, eid0) else None)
        c.close()
        e, act, cnt, pos = (dash["engagement"], dash["materiality"], dash["counts"],
                            dash["position"])
        if e:
            act_txt = (L(f" - 现行重要性水平：PM {act['pm']:,.0f}，TE {act['te']:,.0f}，"
                         f"SAD {act['sad']:,.0f}",
                         f" - active materiality: PM {act['pm']:,.0f}, "
                         f"TE {act['te']:,.0f}, SAD {act['sad']:,.0f}") if act else "")
            st.caption(L(f"**{e['group_name']}** - {e['financial_year']} 年度 - "
                         f"{e['currency']}",
                         f"**{e['group_name']}** - FY{e['financial_year']} - "
                         f"{e['currency']}") + act_txt)
        else:
            st.info(L("该项目尚无数据。请从“1 客户资料接收”开始：录入项目信息、上传客户资料，"
                      "或在“资料接收”中一键导入华辰科技集团演示数据。",
                      "This engagement has no data yet. Start on '1 Client Data Intake': "
                      "enter the engagement, upload client files, or import the 华辰 demo "
                      "in one click under 'Files received'."))
        order = {"High": 0, "Medium": 1, "Low": 2}
        if WAITS:
            dash["open_items"].append({
                "priority": "High", "area": "数据安全", "area_en": "Data security", "page": 14,
                "item": f"{WAITS} 在等项目钥匙：请在“项目成员”中核对并发放",
                "item_en": f"Waiting for the engagement's key: {WAITS}. Hand it out under "
                           f"'Members'"})
        if can(USER["role"], "review"):                  # V4.5: data security
            c = con()
            dash["open_items"] = dash["open_items"] + security.open_items(
                c, REG, me=USER["username"])
            n_ai = CAN_REVIEW and agents.open_findings(c, intake.engagement_id(c))
            if n_ai:                                     # V5.0: agents' drafts
                dash["open_items"].append({
                    "priority": "Medium", "area": "智能体协作", "area_en": "Agent team",
                    "item": f"{n_ai} 条智能体结论待人工确认",
                    "item_en": f"Agent findings waiting for a decision: {n_ai}", "page": 16})
            c.close()
        items = sorted((p1["open_items"] if p1 else []) + dash["open_items"],
                       key=lambda i: order.get(i["priority"], 3))
        n_high = sum(i["priority"] == "High" for i in items)
        m = st.columns(5)
        m[0].metric(L("总体进度", "Overall progress"), f"{dash['progress']:.0%}")
        m[1].metric(L("样本已覆盖", "Samples covered"), f"{cnt['covered']} / {cnt['samples']}",
                    help=L("已测试，或已由可复用的审计证据完全覆盖",
                           "Tested, or fully covered by reusable evidence"))
        m[2].metric(L("异常提示已关闭", "Red flags closed"),
                    f"{cnt['alerts_closed']} / {cnt['alerts']}",
                    help=L("已由复核人排除或升级", "Cleared or escalated by a reviewer"))
        m[3].metric(L("高优先级待办事项", "High-priority open items"), n_high)
        m[4].metric(L("错报占 PM 比例", "Misstatements vs PM"),
                    f"{pos['share_of_pm']:.0%}" if pos["share_of_pm"] is not None else "-",
                    help=L("审计调整对损益的净影响加上货币单元抽样推断错报，占财务报表整体的"
                           "重要性（PM）的比例",
                           "Net P&L effect of audit adjustments plus MUS projected "
                           "misstatement, as a share of planning materiality"))
        st.progress(dash["progress"])

        if p1:
            st.subheader(L("审计计划及执行", "Planning and fieldwork"))
            pm_ = p1["metrics"]
            m = st.columns(6)
            m[0].metric(L("组成部分范围判断", "Scope decisions"),
                        f"{pm_['components_decided']} / {pm_['components']}",
                        help=L("已记录重要性判断及工作类型的组成部分（第1401号）",
                               "Components with a recorded CSA 1401 decision"))
            m[1].metric(L("待评估风险", "Risks to assess"), pm_["risks_to_assess"],
                        help=L(f"风险登记表 {pm_['risks']} 项，其中特别风险 "
                               f"{pm_['significant_risks']} 项",
                               f"{pm_['risks']} in the register, "
                               f"{pm_['significant_risks']} significant"))
            m[2].metric(L("初步分析待跟进", "Analytics to follow up"),
                        pm_["analytics_open"] if pm_["analytics_run"] else "—",
                        help=L(f"需关注事项 {pm_['analytics_items']} 项",
                               f"{pm_['analytics_items']} items found"))
            m[3].metric(L("资料需求未收到", "Requests outstanding"),
                        f"{pm_['pbc_outstanding']} / {pm_['pbc']}",
                        help=L(f"逾期 {pm_['pbc_overdue']} 项", f"{pm_['pbc_overdue']} overdue"))
            m[4].metric(L("分录提示待处理", "Journal flags open"),
                        f"{pm_['je_open']} / {pm_['je_flags']}")
            m[5].metric(L("未更正错报（利润总额）", "Uncorrected (PBT)"),
                        f"{pm_['uncorrected_net']:,.0f}",
                        help=L(f"未更正 {pm_['uncorrected']} 项，未复核 "
                               f"{pm_['misstatements_unreviewed']} 项",
                               f"{pm_['uncorrected']} uncorrected, "
                               f"{pm_['misstatements_unreviewed']} not reviewed"))
            st.caption(L(f"序时账已导入 {pm_['entities_with_journal']}/{pm_['entities']} 家公司；"
                         f"抽样总体 {pm_['populations']} 个（与余额表存在差异 "
                         f"{pm_['populations_with_difference']} 个）；跨资料勾稽未通过或警告 "
                         f"{pm_['cross_issues']} 项（其中合并勾稽 {pm_['consol_issues']} 项）；"
                         f"客户合并资料已导入 {pm_['consol_imported']}/4 份；数电票已导入 "
                         f"{pm_['einvoices']} 张（收入与发票核对差异 {pm_['einvoice_issues']} 项）；"
                         f"银行流水已导入 {pm_['bank_accounts']} 个账户、{pm_['bank_txns']} 笔（核对差异 "
                         f"{pm_['bank_issues']} 项，资金流水提示未处理 {pm_['bank_flags_open']} 条）。",
                         f"Journals for {pm_['entities_with_journal']}/{pm_['entities']} "
                         f"companies; {pm_['populations']} populations "
                         f"({pm_['populations_with_difference']} not reconciled); "
                         f"{pm_['cross_issues']} cross-checks failed or warned "
                         f"({pm_['consol_issues']} on the consolidation); "
                         f"{pm_['consol_imported']}/4 consolidation files imported; "
                         f"{pm_['einvoices']} e-invoices ({pm_['einvoice_issues']} revenue vs "
                         f"invoice differences); {pm_['bank_accounts']} bank accounts, "
                         f"{pm_['bank_txns']} transactions ({pm_['bank_issues']} exceptions, "
                         f"{pm_['bank_flags_open']} fund-flow prompts open)."))

        st.subheader(L("工作流程", "Workflow"))
        sdf = pd.DataFrame(dash["stages"])
        sdf["status"] = [f"{STATUS_ICON[s]} {tr(s)}" for s in sdf["status"]]
        sdf["stage"] = sdf["stage"].map(tr)
        sdf["progress"] = sdf["progress"] * 100
        sdf["detail"] = [L(z, e) for z, e in zip(sdf["detail_zh"], sdf["detail"])]
        st.dataframe(
            sdf[["stage", "status", "progress", "detail", "page"]],
            hide_index=True, width="stretch",
            column_config={
                "stage": L("阶段", "stage"), "status": L("状态", "status"),
                "progress": st.column_config.ProgressColumn(
                    L("进度", "progress"), min_value=0, max_value=100, format="%.0f%%"),
                "detail": st.column_config.TextColumn(L("说明", "detail"), width="large"),
                "page": st.column_config.TextColumn(L("模块", "module"), width="small")})

        st.subheader(L(f"待办事项（{len(items)}）", f"Open items ({len(items)})"))
        if not items:
            st.success(L("没有待办事项，各阶段均已完成。",
                         "No open items - every stage is complete."))
        for i, it in enumerate(items):
            row = st.columns([8, 1], vertical_alignment="center")
            area = L(ZH.get(it["area"], it["area"]), it.get("area_en", it["area"]))
            text = L(it.get("item_zh", it["item"]), it.get("item_en", it["item"]))
            row[0].markdown(f":{PRIORITY_BADGE[it['priority']]}-badge[{tr(it['priority'])}] "
                            f"**{area}** - {text}")
            row[1].button(page_label(str(it["page"])), key=f"open_item_{i}",
                          on_click=go_to, args=(str(it["page"]),), width="stretch")

        st.subheader(L("覆盖情况", "Coverage"))
        g1, g2 = st.columns(2, gap="large")
        with g1:
            st.markdown(L("**各组成部分收入及审计范围**", "**Group revenue by component and scope**"))
            sc = pd.DataFrame(dash["scope_coverage"])
            if sc.empty or (sc["scope_decision"] == "Not scoped").all():
                st.info(L("请先运行“7 集团审计范围”，再查看范围覆盖情况。",
                          "Run '7 集团审计范围' to see scope coverage."))
            else:
                order = {"Full Scope": 0, "Specific Scope": 1, "Analytical Review": 2}
                dom = sorted(sc["scope_decision"].unique(),
                             key=lambda d: (order.get(d, 9), d))
                rng = (RAMP + ["#c8ced6"] * len(dom))[:len(dom)]
                sc["scope_label"] = sc["scope_decision"].map(tr)     # stored value stays
                st.altair_chart(
                    alt.Chart(sc).mark_bar(cornerRadiusEnd=4).encode(
                        x=alt.X("share:Q", title=L("占集团收入比例", "share of group revenue"),
                                axis=alt.Axis(format="%", grid=True)),
                        y=alt.Y("entity_name:N", sort="-x", title=None,
                                axis=alt.Axis(labelLimit=220)),
                        color=alt.Color("scope_label:N", title=None,
                                        scale=alt.Scale(domain=[tr(d) for d in dom],
                                                        range=rng),
                                        legend=alt.Legend(orient="top", columns=2)),
                        tooltip=[alt.Tooltip("entity_name:N",
                                             title=L("组成部分", "component")),
                                 alt.Tooltip("scope_label:N", title=L("范围", "scope")),
                                 alt.Tooltip("revenue:Q", title=L("收入", "revenue"),
                                             format=",.0f"),
                                 alt.Tooltip("share:Q", title=L("占比", "share"),
                                             format=".1%")],
                    ).properties(height=alt.Step(30)),
                    width="stretch")
                tested = sc[sc["scope_decision"].isin(["Full Scope", "Specific Scope"])]
                share = tested["share"].sum()
                st.caption(L(f"全面审计和特定项目审计覆盖集团收入的 {share:.0%}。",
                             f"Full and specific scope cover {share:.0%} "
                             f"of group revenue."))
        with g2:
            st.markdown(L("**各科目测试进度**", "**Testing progress by account**"))
            cov = pd.DataFrame(dash["account_coverage"])
            cov = cov[cov["samples"] > 0] if len(cov) else cov
            if cov.empty:
                st.info(L("请先运行“10.1 审计抽样”，再查看测试进度。",
                          "Run '10.1 审计抽样' to see testing progress."))
            else:
                cats = ["Covered", "In progress", "Not started"]
                long = cov.melt(id_vars=["label", "account_name", "coverage", "samples"],
                                value_vars=cats, var_name="status", value_name="n")
                long["stack"] = long["status"].map(cats.index)
                long["status_label"] = long["status"].map(tr)
                st.altair_chart(
                    alt.Chart(long[long["n"] > 0]).mark_bar(stroke="white",
                                                            strokeWidth=2).encode(
                        x=alt.X("n:Q", stack="zero", title=L("样本数", "samples"),
                                axis=alt.Axis(tickMinStep=1)),
                        y=alt.Y("label:N", sort=list(cov["label"]), title=None),
                        color=alt.Color("status_label:N", title=None,
                                        scale=alt.Scale(domain=[tr(x) for x in cats],
                                                        range=RAMP),
                                        legend=alt.Legend(orient="top")),
                        order=alt.Order("stack:Q"),
                        tooltip=[alt.Tooltip("label:N", title=L("科目", "account")),
                                 alt.Tooltip("account_name:N", title=L("名称", "name")),
                                 alt.Tooltip("status_label:N", title=L("状态", "status")),
                                 alt.Tooltip("n:Q", title=L("样本数", "samples")),
                                 alt.Tooltip("coverage:Q", format=".0%",
                                             title=L("抽样金额占比", "value sampled"))],
                    ).properties(height=alt.Step(24)),
                    width="stretch")
                pop_amt = cov["population_amount"].sum()
                ratio = cov["sampled_amount"].sum() / pop_amt if pop_amt else 0
                st.caption(L(f"样本金额占抽样总体金额的 {ratio:.0%}。",
                             f"Samples cover {ratio:.0%} of "
                             f"the value of the sampled populations.")
                           if pop_amt else "")

        st.subheader(L("异常提示及错报", "Red flags and misstatements"))
        g3, g4 = st.columns(2, gap="large")
        with g3:
            st.markdown(L("**各类异常提示的复核情况**", "**Red-flag review by alert type**"))
            am = pd.DataFrame(dash["alert_matrix"])
            if am.empty:
                st.info(L("尚无异常交易提示（“10.2 异常交易提示”）。",
                          "No red-flag alerts yet ('10.2 异常交易提示')."))
            else:
                piv = (am.pivot_table(index="alert_type", columns="review_status",
                                      values="count", aggfunc="sum", fill_value=0)
                       .reindex(columns=REVIEW_STATUSES, fill_value=0))
                groups = pd.DataFrame({
                    "Closed": piv["Cleared"] + piv["Escalated"],
                    "Under review": piv["Under review"], "Open": piv["Open"]})
                long = groups.reset_index().melt(id_vars="alert_type", var_name="status",
                                                 value_name="n")
                long = long.merge(piv[["Cleared", "Escalated"]].reset_index(),
                                  on="alert_type")
                states = ["Closed", "Under review", "Open"]
                long["stack"] = long["status"].map(states.index)
                long["status_label"] = long["status"].map(tr)
                type_order = list(groups.sum(axis=1).sort_values(ascending=False).index)
                st.altair_chart(
                    alt.Chart(long[long["n"] > 0]).mark_bar(stroke="white",
                                                            strokeWidth=2).encode(
                        x=alt.X("n:Q", stack="zero", title=L("提示数", "alerts"),
                                axis=alt.Axis(tickMinStep=1)),
                        y=alt.Y("alert_type:N", sort=type_order, title=None,
                                axis=alt.Axis(labelLimit=260, labelOverlap=False)),
                        color=alt.Color("status_label:N", title=None,
                                        scale=alt.Scale(domain=[tr(x) for x in states],
                                                        range=RAMP),
                                        legend=alt.Legend(orient="top")),
                        order=alt.Order("stack:Q"),
                        tooltip=[alt.Tooltip("alert_type:N",
                                             title=L("提示类型", "alert type")),
                                 alt.Tooltip("status_label:N", title=L("状态", "status")),
                                 alt.Tooltip("n:Q", title=L("提示数", "alerts")),
                                 alt.Tooltip("Cleared:Q", title=tr("Cleared")),
                                 alt.Tooltip("Escalated:Q", title=tr("Escalated"))],
                    ).properties(height=alt.Step(24)),
                    width="stretch")
                st.caption(L("已关闭 = 复核人说明理由后排除，或已升级。",
                             "Closed = cleared with a rationale or escalated by a reviewer."))
        with g4:
            st.markdown(L("**错报与重要性水平比较**", "**Misstatements against materiality**"))
            if not act:
                st.info(L("请先在“5 重要性水平”设定重要性水平。",
                          "Set materiality on '5 重要性水平' first."))
            else:
                bars = pd.DataFrame([
                    {"measure": L("审计调整（损益净额）", "Audit adjustments (net P&L)"),
                     "amount": abs(pos["adjustments_pbt"])},
                    {"measure": L("货币单元抽样推断错报", "MUS projected misstatement"),
                     "amount": pos["mus_projected"]},
                    {"measure": L("累计错报合计", "Accumulated total"),
                     "amount": pos["total"]}])
                levels = pd.DataFrame([{"level": f"{k.upper()} {pos[k]:,.0f}",
                                        "amount": pos[k]} for k in ("sad", "te", "pm")])
                top = max(pos["pm"], pos["total"]) * 1.3      # room for the PM label
                cur = e["currency"] if e else ""
                x = alt.X("amount:Q", title=L(f"金额（{cur}）", f"amount ({cur})"),
                          scale=alt.Scale(domain=[0, top]), axis=alt.Axis(format=",.0f"))
                base = alt.Chart(bars).encode(          # top padding: threshold labels
                    x=x, y=alt.Y("measure:N", sort=list(bars["measure"]), title=None,
                                 scale=alt.Scale(paddingOuter=0.9),
                                 axis=alt.Axis(labelLimit=220)))
                labels = [                       # staggered rows, never overlapping
                    alt.Chart(levels.iloc[[i]]).mark_text(
                        align="left", dx=3, baseline="top", color="#555555").encode(
                        x=x, y=alt.value(2 + 13 * i), text="level:N")
                    for i in range(len(levels))]
                chart = alt.layer(
                    base.mark_bar(cornerRadiusEnd=4, color=RAMP[1]).encode(
                        tooltip=[alt.Tooltip("measure:N", title=L("项目", "measure")),
                                 alt.Tooltip("amount:Q", title=L("金额", "amount"),
                                             format=",.0f")]),
                    base.mark_text(align="left", dx=4, color="#555555").encode(
                        text=alt.Text("amount:Q", format=",.0f"),
                        opacity=alt.condition("datum.amount > 0", alt.value(1),
                                              alt.value(0))),
                    alt.Chart(levels).mark_rule(color="#666666", strokeDash=[4, 3],
                                                strokeWidth=1.5).encode(
                        x=x, tooltip=[alt.Tooltip("level:N",
                                                  title=L("重要性水平", "threshold"))]),
                    *labels,
                ).properties(height=alt.Step(44))
                st.altair_chart(chart, width="stretch")
                n_adj = pos["adjustment_lines"]
                st.caption(L(f"已记录 {n_adj} 行审计调整；科目录入审定金额后，货币单元抽样推断错报"
                             f"才计入。虚线：SAD、TE 和 PM。",
                             f"{n_adj} adjustment line(s) recorded; MUS "
                             f"projections count once an account's audited amounts are "
                             f"entered. Dashed lines: SAD, TE and PM."))
                if p1 and p1["metrics"]["misstatements"]:
                    pm1 = p1["metrics"]
                    st.caption(L(
                        f"本图只含“7 集团审计范围”录入的审计调整和货币单元抽样推断错报。"
                        f"“12 审计错报管理”记录的 {pm1['misstatements']} 项错报（未更正 "
                        f"{pm1['uncorrected']} 项，对利润总额的影响 "
                        f"{pm1['uncorrected_net']:,.0f}）在该模块按第1251号单独汇总评价，"
                        f"未计入本图。",
                        f"This chart covers the audit adjustments entered on '7' and MUS "
                        f"projections only. The {pm1['misstatements']} misstatements on "
                        f"'12' ({pm1['uncorrected']} uncorrected, effect on profit before "
                        f"tax {pm1['uncorrected_net']:,.0f}) are evaluated there under "
                        f"CSA 1251 and are not included here."))

        st.subheader(L("最近动态", "Recent activity"))
        if dash["activity"]:
            st.dataframe(pd.DataFrame(dash["activity"]).rename(
                columns={"at": L("时间（UTC）", "when (UTC)"), "who": L("人员", "who"),
                         "what": L("事项", "what")}), hide_index=True, width="stretch")
        else:
            st.caption(L("尚无记录。", "Nothing recorded yet."))

    with tab_all:
        show_arch = st.checkbox(L("包括已归档的审计项目", "Include archived engagements"))
        engs = [e for e in REG.list_engagements(include_archived=show_arch)
                if e["eng_key"] in MINE]
        entries, shut = [], {}
        for eng in engs:
            path = REG.engagement_path(eng["eng_key"])
            if eng["eng_key"] == ENG_KEY:
                path = DB_PATH
            elif WS.team:                      # read local copies, never the team file
                try:
                    path = teamfolder.snapshot(WS.cache, eng["eng_key"], path, _box(
                        eng["eng_key"], MINE[eng["eng_key"]]["kind"] == "emergency"))
                except (sealing.NoKey, sealing.Damaged) as e:
                    path = ""
                    shut[eng["eng_key"]] = "Key not handed out yet" if isinstance(
                        e, sealing.NoKey) else "File cannot be opened"
            mtime = os.path.getmtime(path) if os.path.exists(path) else None
            entries.append((tuple(eng.items()), path, mtime))
        pf = pd.DataFrame(_portfolio(tuple(entries)))
        st.caption(L(f"你参与的 {len(pf)} 个审计项目。每个审计项目使用独立的数据库，数据变化时自动刷新。",
                     f"The {len(pf)} engagement(s) you are a member of. Each keeps its own "
                     f"database; figures refresh when it changes."))
        if len(pf):
            pf["current_stage"] = [shut.get(k, s) for k, s in zip(pf["eng_key"],
                                                                  pf["current_stage"])]
            pf["progress"] = pf.get("progress", pd.Series(0, index=pf.index)).fillna(0) * 100
            if "last_activity" in pf:
                pf["last_activity"] = pf["last_activity"].astype(object).fillna("-")
            pf["testing"] = pf.get("testing", pd.Series(0, index=pf.index)).fillna(0) * 100
            pf["stage"] = [f"{STATUS_ICON.get(s, '⚪')} {tr(cur)}" for s, cur in
                           zip(pf.get("stage_status", pd.Series(index=pf.index)),
                               pf["current_stage"])]
            if "status" in pf:
                pf["status"] = pf["status"].map(lambda s: tr(s, ENG_STATUS_ZH))
            cols = (["engagement"] + (["status"] if show_arch else [])
                    + ["progress", "stage", "high_items", "open_items", "testing",
                       "alerts_open", "last_activity"])
            st.dataframe(
                pf[[k for k in cols if k in pf.columns]], hide_index=True, width="stretch",
                column_config={
                    "engagement": L("审计项目", "engagement"), "status": L("状态", "status"),
                    "progress": st.column_config.ProgressColumn(
                        L("进度", "progress"), min_value=0, max_value=100, format="%.0f%%"),
                    "testing": st.column_config.ProgressColumn(
                        L("样本覆盖率", "samples covered"), min_value=0, max_value=100,
                        format="%.0f%%"),
                    "stage": L("当前阶段", "current stage"),
                    "high_items": L("高优先级事项", "high items"),
                    "open_items": L("待办事项", "open items"),
                    "alerts_open": L("未关闭提示", "alerts open"),
                    "last_activity": L("最近动态（UTC）", "last activity (UTC)")})
            active = [r for r in _portfolio(tuple(entries)) if r.get("status") == "Active"]
            if len(active) > 1:
                oc = st.columns([3, 1], vertical_alignment="bottom")
                pick = oc[0].selectbox(L("审计项目", "Engagement"), [r["eng_key"] for r in active],
                                       format_func=_names.get, key="portfolio_pick")
                oc[1].button(L("在项目概览中打开", "Open on the dashboard"),
                             key=f"open_from_{ENG_KEY}",     # the next page has one that goes back
                             on_click=_open_engagement, args=(pick,),
                             disabled=pick == ENG_KEY, width="stretch")

# ============================================================ Pages 1-3 (pages_cn.py)
elif page in ("1", "2", "3"):
    ctx = base_ctx()
    {"1": pages_cn.page_intake, "2": pages_cn.page_validation,
     "3": pages_cn.page_group}[page](ctx)


# ============================================================ Pages 4, 6, 8, 12 (pages_p1.py)
elif page in ("4", "6", "8", "12"):
    ctx = base_ctx()
    {"4": pages_p1.page_analytics, "6": pages_p1.page_risk, "8": pages_p1.page_pbc,
     "12": pages_p1.page_misstatements}[page](ctx)


# ============================================================ Page 9: Detailed data
elif page == "9":
    st.title(page_label("9"))
    st.write(L("明细数据（序时账 / 交易明细）供审计抽样、异常交易提示和模糊匹配使用。客户的科目余额表、"
               "集团架构等请在“1 客户资料接收”导入，不再需要上传 engagements.csv、"
               "materiality_inputs.csv 或 evidence_tests.csv。",
               "Transaction detail feeds sampling, red flags and fuzzy matching. Trial "
               "balances and the group structure are received on page 1; the "
               "engagements / materiality / evidence CSV templates are no longer needed."))
    ctx = base_ctx()
    pages_p1.journal_section(ctx)
    st.divider()
    with st.expander(L("旧版 CSV 模板导入（兼容旧版示例，不适用于客户原始资料）",
                       "Legacy CSV template import (old samples only)")):
        st.warning(L("以下导入会重建整个项目数据库：已导入的科目余额表、映射、集团架构、重要性及抽样记录都会被"
                     "替换。仅用于旧版模板数据或 ABC Holdings 示例。",
                     "The import below rebuilds the whole engagement database: trial "
                     "balances, mappings, group structure and all work are replaced. For "
                     "legacy template data or the ABC Holdings sample only."))

        c1, c2 = st.columns(2)
        with c1:
            f_eng = st.file_uploader("engagements.csv", type="csv", key="eng")
            f_comp = st.file_uploader("components.csv", type="csv", key="comp")
        with c2:
            f_acc = st.file_uploader("accounts.csv", type="csv", key="acc")
            f_mat = st.file_uploader(L("materiality_inputs.csv（可选）",
                                       "materiality_inputs.csv (optional)"),
                                     type="csv", key="mat")
        f_txn = st.file_uploader(L("transactions.csv（可选，抽样需要）",
                                   "transactions.csv (optional, needed for sampling)"),
                                 type="csv", key="txn")
        f_ev = st.file_uploader(L("evidence_tests.csv（可选，以前的测试证据）",
                                  "evidence_tests.csv (optional, prior test evidence)"),
                                type="csv", key="ev")

        use_tpl = st.checkbox(L("使用内置示例模板（ABC Holdings FY2026）",
                                "Use the built-in sample template (ABC Holdings FY2026)"),
                              value=False)

        if st.button(L("一键生成完整演示（示例数据，覆盖每个步骤）",
                       "Build the full demo in one click (sample data, every step)"),
                     width="stretch"):
            s = pipeline.build_demo(DB_PATH)
            st.success(L(f"演示数据已生成：{s['transactions']} 笔交易、{s['alerts']} 条异常提示、"
                         f"{s['samples']} 个样本，涉及 {s['testable_accounts']} 个需测试科目。"
                         f"请打开“0 项目概览”查看待办事项，或浏览第 2-8 页。",
                         f"Demo ready: {s['transactions']} transactions, {s['alerts']} "
                         f"red-flag alerts, {s['samples']} samples across "
                         f"{s['testable_accounts']} testable accounts. Open '0 项目概览' "
                         f"for the open items, or browse pages 2-8."))

        if st.button(L("导入 / 重新导入", "Import / Re-import"), type="primary",
                     width="stretch"):
            def rd(uploaded, name):
                if use_tpl:
                    return pd.read_csv(os.path.join(TPL, name))
                return pd.read_csv(uploaded) if uploaded else None

            eng = rd(f_eng, "engagements.csv")
            comp = rd(f_comp, "components.csv")
            acc = rd(f_acc, "accounts.csv")
            mat = rd(f_mat, "materiality_inputs.csv")
            txn = rd(f_txn, "transactions.csv")
            ev = rd(f_ev, "evidence_tests.csv")

            if eng is None or comp is None or acc is None:
                st.error(L("必须提供 engagements / components / accounts（或勾选示例模板）。",
                           "engagements / components / accounts are required "
                           "(or tick the sample template)."))
            else:
                n = pipeline.import_data(DB_PATH, {
                    "engagements": eng, "components": comp, "accounts": acc,
                    "materiality": mat, "transactions": txn, "evidence": ev})
                st.success(L("已导入：", "Imported: ")
                           + " - ".join(f"{k.replace('_', ' ')} {v}" for k, v in n.items()))
                st.info(L("下一步：打开“5 重要性水平”确认 PM/TE/SAD，然后打开“7 集团审计范围”。",
                          "Next, open '5 重要性水平' to confirm PM/TE/SAD, then "
                          "'7 集团审计范围'."))

        st.divider()
        c = con()
        for t, label in [("engagements", L("审计项目", "Engagements")),
                         ("components", L("组成部分", "Components")),
                         ("accounts", L("科目", "Accounts"))]:
            df = db.read_table(c, t)
            if len(df):
                st.markdown(L(f"**已导入 - {label}（{len(df)}）**",
                              f"**Loaded - {label} ({len(df)})**"))
                st.dataframe(df, width="stretch", hide_index=True,
                             column_config=col_labels(df.columns))
        c.close()


# ============================================================ Page 5: Materiality
elif page == "5":
    st.title(page_label("5"))
    st.caption(L("财务报表整体重要性、实际执行的重要性、明显微小错报临界值（第1221号）",
                 "Overall materiality (PM), performance materiality (TE), clearly trivial (SAD)"))
    c = con()
    eid = first_engagement_id(c)
    if eid is None:
        st.warning(L("请先在“1 客户资料接收”导入审计项目。",
                     "Please import an engagement on '1 客户资料接收' first."))
        st.stop()

    def _fmt(kind: str, v) -> str:
        if v is None:
            return "-"
        if kind == "text":
            return tr(str(v), BENCHMARK_ZH)
        fmt = {"amount": ",.0f", "pct": ".1%", "factor": ".2f"}.get(kind)
        return format(v, fmt) if fmt else str(v)

    def _fmt_change(kind: str, v) -> str:
        if v is None or kind == "text":
            return ""
        if abs(v) < 1e-9:
            return "-"
        if kind == "pct":
            return L(f"{v * 100:+.1f} 个百分点", f"{v * 100:+.1f} pts")
        return format(v, {"amount": "+,.0f", "factor": "+.2f"}[kind])

    def render_compare(a: dict, b: dict, la: str, lb: str) -> None:
        """Side-by-side comparison and the impact on scope and samples."""
        try:
            imp = pipeline.materiality_impact(c, eid, a, b)
        except ValueError as err:
            st.error(L(f"无法估计影响：{err}", f"Cannot estimate the impact: {err}"))
            return
        ch, ch_pct = L("变动", "change"), L("变动 %", "change %")
        rows = [{"": L(MAT_FIELD_ZH.get(r["field"], r["label"]), r["label"]),
                 la: _fmt(r["kind"], r["a"]), lb: _fmt(r["kind"], r["b"]),
                 ch: ((L("已变更", "changed") if r["a"] != r["b"] else "-")
                      if r["kind"] == "text" else _fmt_change(r["kind"], r["change"])),
                 ch_pct: (f"{r['change_pct']:+.1%}" if r["change_pct"] else "")}
                for r in imp["comparison"]]
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        pm = next(r for r in imp["comparison"] if r["field"] == "pm")
        moved = [d for d in imp["drivers"] if abs(d["effect"]) >= 0.5]
        if a.get("benchmark_type") != b.get("benchmark_type"):
            ba, bb = a.get("benchmark_type"), b.get("benchmark_type")
            st.caption(L(f"基准由{tr(ba, BENCHMARK_ZH)}变更为{tr(bb, BENCHMARK_ZH)}。",
                         f"Benchmark changed from {ba} to {bb}."))
        if moved:
            st.caption(f"PM {pm['change']:+,.0f}"
                       + (f" ({pm['change_pct']:+.1%})" if pm["change_pct"] else "")
                       + L(" - 主要来自：", " - driven by ")
                       + L("，", ", ").join(
                           L(f"{DRIVER_ZH.get(d['driver'], d['driver'])} ",
                             f"{d['driver'].lower()} ") + f"{d['effect']:+,.0f}"
                           for d in moved)
                       + L("。", "."))
        ta, tb = imp["totals"]["a"], imp["totals"]["b"]
        method = imp["sampling"].get("method", "NSS")
        mc = st.columns(4)
        for col, label, k in ((mc[0], L("需测试科目", "Accounts to test"), "accounts_to_test"),
                              (mc[1], L("特定项目", "Target items"), "target"),
                              (mc[2], L(f"{tr(method)}样本", f"{method} items"), "other"),
                              (mc[3], L("样本合计", "Total samples"), "samples")):
            col.metric(label, tb.get(k, 0), delta=tb.get(k, 0) - ta.get(k, 0),
                       delta_color="off",
                       help=L(f"{lb}；变动为与 {la} 比较", f"{lb}; the change is against {la}"))
        nss_n = imp["sampling"].get("nss_sample_size", 5)
        mus_c = imp["sampling"].get("mus_confidence", 95)
        desc = (L(f"非统计抽样每个科目 {nss_n} 个", f"NSS {nss_n} per account")
                if method == "NSS" else
                L(f"货币单元抽样，置信水平 {mus_c}%", f"MUS at {mus_c}% confidence"))
        st.caption(L(f"按当前的总体、异常提示和审计证据，以最近一次抽样的参数（{desc}）重新计算；"
                     f"不保存任何结果。",
                     f"Recomputed on today's population, red flags and evidence with the "
                     f"last sampling run's settings ({desc}); nothing is saved."))
        if imp["scope_changes"]:
            n_sc = len(imp["scope_changes"])
            st.markdown(L(f"**科目范围变化（{n_sc}）**", f"**Account scope changes ({n_sc})**"))
            scdf = pd.DataFrame(imp["scope_changes"])
            st.dataframe(scdf.rename(
                columns={"a": la, "b": lb,
                         "reason_b": L(f"{lb} 下的理由", f"reason under {lb}")}),
                hide_index=True, width="stretch", column_config=col_labels(scdf.columns))
        else:
            st.caption(L("两个版本之间没有科目范围判断的变化。",
                         "No account-scope decision changes between the two."))
        if imp["accounts"]:
            with st.expander(L("各科目样本", "Samples by account")):
                adf = pd.DataFrame(imp["accounts"])
                adf["change"] = (adf["target_b"] + adf["other_b"]
                                 - adf["target_a"] - adf["other_a"])
                show = ["entity_id", "account_code", "account_name", "target_a", "other_a",
                        "target_b", "other_b", "change"]
                st.dataframe(adf[show]
                             .rename(columns={"target_a": L(f"特定项目 {la}", f"target {la}"),
                                              "other_a": f"{tr(method)} {la}",
                                              "target_b": L(f"特定项目 {lb}", f"target {lb}"),
                                              "other_b": f"{tr(method)} {lb}"}),
                             hide_index=True, width="stretch",
                             column_config=col_labels(show))

    once, once_act = Once("mat"), Once("mat_act")

    def outcome(of: Once) -> None:
        """Below the button pressed: the message, what changed and what has to follow."""
        of.said()
        place = st.container()               # comes and goes, see Once
        if of.more and of.more["changes"]:
            fcols = ["level", "item", "before", "after", "reason"]
            place.dataframe(pd.DataFrame(of.more["changes"])[fcols],
                            hide_index=True, width="stretch", column_config=col_labels(fcols))
        if of.more and of.more["resample_recommended"]:
            fc = place.columns([4, 1], vertical_alignment="center")
            fc[0].warning(L("实际执行的重要性或审计范围已变化：请重新运行抽样，使样本与现行版本一致。",
                            "TE or scope changed: re-run sampling so the samples follow "
                            "the active version."))
            fc[1].button(L("前往 10.1 审计抽样", "Go to 10.1 Sampling"), on_click=go_to,
                         args=("10.1",), width="stretch", key=f"{of.name}_to_sampling")

    act = db.active_materiality(c, eid)
    vers = db.read_materiality_versions(c, eid)
    vno = dict(zip(vers["version_id"], vers["version_no"]))
    place = st.container()                   # comes and goes, see Once
    if act:
        n_act = vno.get(act["version_id"], "?")
        place.subheader(L(f"现行重要性水平 - v{n_act}", f"Active materiality - v{n_act}"))
        m1, m2, m3 = place.columns(3)
        m1.metric(L("财务报表整体的重要性（PM）", "PM"), f"{act['pm']:,.0f}")
        m2.metric(L("实际执行的重要性（TE）", "TE (performance)"), f"{act['te']:,.0f}")
        m3.metric(L("明显微小错报临界值（SAD）", "SAD (clearly trivial)"), f"{act['sad']:,.0f}")
        bt = act["benchmark_type"]
        place.caption(L(f"基准 {tr(bt, BENCHMARK_ZH)} {act['benchmark_amount']:,.0f} × "
                        f"{act['percentage']:.1%} × 调整系数 {act['adjustment_factor']} - "
                        f"修订原因：{act['reason_for_revision']}",
                        f"Benchmark {bt} {act['benchmark_amount']:,.0f} x "
                        f"{act['percentage']:.1%} x adjustment {act['adjustment_factor']} - "
                        f"revision: {act['reason_for_revision']}")
                      + (f" - {L('基准来源', 'source')}: {act['benchmark_source']}"
                         if act.get("benchmark_source") else ""))

    pick = pages_cn.benchmark_box(c, eid)
    st.subheader(L("新增 / 修订版本", "Add / revise a version"))
    base = act or {"benchmark_type": "PBT", "benchmark_amount": 4000000.0,
                   "percentage": 0.05, "adjustment_factor": 1.0, "te_percentage": 0.65,
                   "sad_percentage": 0.05}
    place = st.container()                   # comes and goes, see Once
    if pick:
        base = dict(base, benchmark_type=pick["benchmark_type"],
                    benchmark_amount=pick["benchmark_amount"])
        place.caption(L("已填入候选基准：", "Benchmark filled from: ") + pick["benchmark_source"])
    benchmarks = ["PBT", "Revenue", "Assets", "Equity", "Expenses", "Other"]
    with st.form(once.key):
        place = st.container()               # comes and goes, see Once
        if act:
            n_act = vno.get(act["version_id"])
            place.caption(L(f"以现行版本 v{n_act} 为起点；只修改需要修订的项目。",
                            f"Starts from the active version v{n_act}; "
                            f"change what you are revising."))
        cc = st.columns(3)
        btype = cc[0].selectbox(L("基准", "Benchmark"), benchmarks,
                                index=benchmarks.index(base["benchmark_type"])
                                if base["benchmark_type"] in benchmarks else 0,
                                format_func=lambda b: tr(b, BENCHMARK_ZH))
        amount = cc[1].number_input(L("基准金额", "Benchmark amount"),
                                    value=float(base["benchmark_amount"]), step=100000.0)
        pct = cc[2].number_input(L("百分比 %", "Percentage %"),
                                 value=float(base["percentage"]) * 100, step=0.5) / 100
        cc2 = st.columns(3)
        adj = cc2[0].number_input(L("调整系数", "Adjustment factor"),
                                  value=float(base["adjustment_factor"]), step=0.05)
        te_pct = cc2[1].number_input(L("实际执行的重要性 %（占 PM）", "TE % (of PM)"),
                                     value=float(base["te_percentage"]) * 100,
                                     step=5.0) / 100
        sad_pct = cc2[2].number_input(L("明显微小错报临界值 %（占 PM）", "SAD % (of PM)"),
                                      value=float(base["sad_percentage"]) * 100,
                                      step=1.0) / 100
        st.caption(L("百分比、实际执行的重要性比例、明显微小错报比例均为可修改的示例参数，由审计人员根据职业判断"
                     "确定，不是审计准则规定的数值。",
                     "Percentages are editable example parameters set by the auditor's "
                     "judgement, not values prescribed by the standards."))
        reason = st.text_input(L("修订原因", "Reason for revision"),
                               "" if act else L("V1 初始计划", "V1 Initial planning"),
                               placeholder=L("例如：预测利润总额更新为 9 月 30 日管理层报表数",
                                             "e.g. Forecast PBT updated to management "
                                             "accounts at 30 Sep"))
        do_rescope = st.checkbox(L("按新版本重新运行范围确定（留痕）",
                                   "Re-run scoping on the new version (logged)"), value=True)
        fb = st.columns([1, 1, 3])
        preview = fb[0].form_submit_button(L("预览影响", "Preview impact"), width="stretch")
        ok = once(fb[1].form_submit_button(L("保存为现行版本", "Save as active version"),
                                           type="primary", width="stretch"))
    if preview or ok:
        same = pick and btype == pick["benchmark_type"] and \
            abs(amount - pick["benchmark_amount"]) < 0.5
        inputs = {"benchmark_type": btype, "benchmark_amount": amount, "percentage": pct,
                  "adjustment_factor": adj, "te_percentage": te_pct,
                  "sad_percentage": sad_pct, "reason_for_revision": reason.strip(),
                  "benchmark_source": pick["benchmark_source"] if same else "人工输入"}
        try:
            proposal = compute_materiality(inputs)
            if ok and act and not reason.strip():
                raise ValueError(L("请填写修订原因", "give a reason for the revision"))
        except ValueError as e:
            st.error(L(f"输入无效：{e}", f"Invalid input: {e}"))
            st.stop()
        if preview:
            if act:
                n_act = vno.get(act["version_id"])
                st.markdown(L(f"**预览：拟议版本与现行版本 v{n_act} 比较**",
                              f"**Preview: proposal vs active v{n_act}**"))
                render_compare(act, proposal, f"v{vno.get(act['version_id'])}",
                               L("拟议版本", "proposal"))
            else:
                st.info(L(f"首个版本：PM {proposal['pm']:,.0f}，TE {proposal['te']:,.0f}，"
                          f"SAD {proposal['sad']:,.0f}。暂无可比较的版本。",
                          f"First version: PM {proposal['pm']:,.0f}, "
                          f"TE {proposal['te']:,.0f}, SAD {proposal['sad']:,.0f}. "
                          f"Nothing to compare yet."))
        if ok:
            st.session_state.pop("cn_bench", None)
            res = pipeline.save_materiality(c, eid, inputs, by=ME, rescope=do_rescope)
            n_new, n_chg = len(vers) + 1, len(res["changes"])
            once.done(f"已保存 v{n_new}（PM {res['new']['pm']:,.0f}）并设为现行版本"
                      + (f"；已重新运行范围确定，{n_chg} 项判断发生变化。" if res["rescoped"] else "。"),
                      f"Saved v{n_new} (PM {res['new']['pm']:,.0f}) as the active version"
                      + (f"; scoping re-run - {n_chg} decision(s) changed."
                         if res["rescoped"] else "."), more=res)
    outcome(once)

    if len(vers):
        st.subheader(L(f"版本历史（{len(vers)}）", f"Version history ({len(vers)})"))
        hv = vers.copy()
        hv["version"] = [f"v{n}" for n in hv["version_no"]]
        hv["status"] = [L("● 现行", "● Active") if x == 1 else "" for x in hv["is_active"]]
        hv["created_by"] = hv["created_by"].fillna("-")
        hv["benchmark_type"] = hv["benchmark_type"].map(lambda b: tr(b, BENCHMARK_ZH))
        for col in ("percentage", "te_percentage", "sad_percentage"):
            hv[col] = hv[col] * 100
        pct_col = lambda t: st.column_config.NumberColumn(t, format="%.1f%%")  # noqa: E731
        st.dataframe(
            hv[["version", "status", "created_at", "created_by", "benchmark_type",
                "benchmark_amount", "percentage", "adjustment_factor", "te_percentage",
                "sad_percentage", "pm", "te", "sad", "reason_for_revision"]],
            hide_index=True, width="stretch",
            column_config={"version": L("版本", "version"), "status": L("状态", "status"),
                           "percentage": pct_col("%"), "te_percentage": pct_col("TE %"),
                           "sad_percentage": pct_col("SAD %"),
                           "benchmark_amount": st.column_config.NumberColumn(
                               L("基准金额", "benchmark amount"), format="localized"),
                           "pm": st.column_config.NumberColumn("PM", format="localized"),
                           "te": st.column_config.NumberColumn("TE", format="localized"),
                           "sad": st.column_config.NumberColumn("SAD", format="localized"),
                           "adjustment_factor": st.column_config.NumberColumn(
                               L("调整系数", "adj."), format="%.2f"),
                           "benchmark_type": L("基准", "basis"),
                           "created_at": L("创建时间", "created"),
                           "created_by": L("创建人", "by"),
                           "reason_for_revision": L("修订原因", "reason")})
        if len(vers) >= 2:
            series = {"PM": "#257de0", "TE": "#f47230", "SAD": "#00b894"}
            long = hv.melt(id_vars=["version", "version_no"],
                           value_vars=["pm", "te", "sad"],
                           var_name="measure", value_name="amount")
            long["measure"] = long["measure"].str.upper()
            order = list(hv["version"])
            enc_x = alt.X("version:O", sort=order, title=None, axis=alt.Axis(labelAngle=0))
            enc_c = alt.Color("measure:N", title=None,
                              scale=alt.Scale(domain=list(series),
                                              range=list(series.values())),
                              legend=alt.Legend(orient="top"))
            lines = alt.Chart(long).mark_line(strokeWidth=2, point=alt.OverlayMarkDef(
                size=70, filled=True, stroke="white", strokeWidth=2)).encode(
                x=enc_x, y=alt.Y("amount:Q", title=None, axis=alt.Axis(format=",.0f")),
                color=enc_c,
                tooltip=[alt.Tooltip("version:N", title=L("版本", "version")),
                         alt.Tooltip("measure:N", title=L("指标", "measure")),
                         alt.Tooltip("amount:Q", title=L("金额", "amount"),
                                     format=",.0f")])
            ends = alt.Chart(long[long["version"] == order[-1]]).mark_text(
                align="left", dx=8, color="#555555").encode(
                x=enc_x, y="amount:Q", text="measure:N")
            st.altair_chart((lines + ends).properties(height=230), width="stretch")

    if len(vers) >= 2:
        st.subheader(L("版本比较", "Compare versions"))
        ids = list(vers["version_id"])
        rows_by_id = {int(r["version_id"]): r for r in vers.to_dict("records")}
        def _short(text, n=60):
            text = str(text or "")
            return text if len(text) <= n else text[:n - 1].rstrip() + "…"

        label = {int(r["version_id"]): f"v{r['version_no']} - "
                 f"{_short(r['reason_for_revision'])}"
                 + (L("（现行）", " (active)") if r["is_active"] == 1 else "")
                 for r in vers.to_dict("records")}
        act_i = ids.index(act["version_id"]) if act else len(ids) - 1
        cur = ids[act_i]                       # another active version: other defaults and texts
        cc = st.columns(2)
        va = cc[0].selectbox(L("版本 A", "Version A"), ids,
                             index=max(act_i - 1, 0) if act_i else 1,
                             format_func=lambda v: label[int(v)], key=f"cmp_a_{cur}")
        vb = cc[1].selectbox(L("版本 B", "Version B"), ids, index=act_i,
                             format_func=lambda v: label[int(v)], key=f"cmp_b_{cur}")
        if va == vb:
            st.info(L("请选择两个不同的版本。", "Pick two different versions."))
        else:
            render_compare(rows_by_id[int(va)], rows_by_id[int(vb)],
                           f"v{vno[va]}", f"v{vno[vb]}")

        st.subheader(L("更改现行版本", "Change the active version"))
        if not CAN_REVIEW:
            st.caption(L("更改现行版本需要复核人角色。",
                         "Changing the active version needs the Reviewer role."))
        else:
            others = [v for v in ids if not act or v != act["version_id"]]
            with st.form(once_act.key):
                ac = st.columns([1, 2])
                pick = ac[0].selectbox(L("要启用的版本", "Version to activate"), others,
                                       format_func=lambda v: label[int(v)])
                why = ac[1].text_input(L("原因（必填，留痕）", "Reason (required, logged)"),
                                       placeholder=L("例如：修订后的预测已撤回，恢复计划阶段的基准",
                                                     "e.g. Revised forecast withdrawn; "
                                                     "back to the planning benchmark"))
                re_scope = st.checkbox(L("按此版本重新运行范围确定（留痕）",
                                         "Re-run scoping on this version (logged)"),
                                       value=True)
                go_act = st.form_submit_button(L("启用版本", "Activate version"),
                                               type="primary")
            if once_act(go_act):
                try:
                    res = pipeline.activate_materiality(c, eid, int(pick), ME, why,
                                                        re_scope)
                except ValueError as e:
                    st.error(str(e))
                else:
                    n_chg = len(res["changes"])
                    once_act.done(
                        f"v{vno[pick]} 已设为现行版本（PM {res['new']['pm']:,.0f}）"
                        + (f"；已重新运行范围确定，{n_chg} 项判断发生变化。"
                           if res["rescoped"] else "。"),
                        f"v{vno[pick]} is now active (PM {res['new']['pm']:,.0f})"
                        + (f"; scoping re-run - {n_chg} decision(s) changed."
                           if res["rescoped"] else "."), more=res)
            outcome(once_act)
    c.close()


# ============================================================ Page 7: Group scoping
elif page == "7":
    st.title(page_label("7"))
    pages_p1.scope_1401(base_ctx())
    st.divider()
    st.subheader(L("报表项目测试范围（示例参数）", "Line-level testing scope (example parameters)"))
    st.info(L("以下为 V3 的报表项目层面测试范围建议：按收入 / 利润占比 15% / 5%、实际执行的重要性及风险评级"
              "建议需要测试的组成部分报表项目，供抽样使用。15% / 5% 是示例参数，不是第1401号准则的规定；"
              "重要组成部分及工作类型以上方集团项目组的判断为准。",
              "Below is the V3 line-level suggestion of what to test, used by sampling. "
              "The 15% / 5% thresholds are example parameters, not CSA 1401 "
              "requirements; significant components and the type of work are the "
              "group team's decisions above."))
    c = con()
    eid = first_engagement_id(c)
    if eid is None:
        st.warning(L("请先在“1 客户资料接收”导入审计项目。",
                     "Please import an engagement on '1 客户资料接收' first."))
        st.stop()
    act = db.active_materiality(c, eid)
    if not act:
        st.warning(L("请先在“5 重要性水平”计算并保存现行版本。",
                     "Please compute and save an active version on '5 重要性水平' first."))
        st.stop()

    te, sad = act["te"], act["sad"]
    vers = db.read_materiality_versions(c, eid)
    vno = dict(zip(vers["version_id"], vers["version_no"]))
    n_act = vno.get(act["version_id"], "?")
    st.caption(L(f"使用现行重要性水平 v{n_act}：TE {te:,.0f} - SAD {sad:,.0f}",
                 f"Using active materiality v{n_act}: TE {te:,.0f} - SAD {sad:,.0f}"))

    once = Once("sc_run")
    if once(st.button(L("运行范围确定", "Run scoping engines"), type="primary", key=once.key)):
        pipeline.run_scoping(c, te, sad, by=ME)
        once.done("范围确定已完成，结果已写回数据库。",
                  "Scoping complete and written back to the database.")
    once.said()
    runs = db.read_scoping_runs(c, eid)
    sfacts = {"scoping_runs": runs.to_dict("records"), "materiality": act,
              "materiality_versions": vers.to_dict("records")}
    stale = scoping_staleness(sfacts)
    if stale:
        st.warning(L(f"{scoping_staleness(sfacts, zh=True)}。请重新运行范围确定，"
                     f"或在“5 重要性水平”更改现行版本。",
                     f"{stale}. Run the scoping engines again, or change the active "
                     f"version on '5 重要性水平'."))
    if len(runs):
        with st.expander(L(f"范围确定历史（{len(runs)}）", f"Scoping run history ({len(runs)})")):
            hist = runs.copy()
            hist["materiality"] = [f"v{vno[v]}" if v in vno
                                   else L("手工输入的 TE", "TE entered by hand")
                                   for v in hist["materiality_version_id"]]
            hcols = ["run_id", "run_at", "run_by", "materiality", "te", "sad",
                     "full_scope_components", "accounts_to_test", "note"]
            st.dataframe(hist[hcols].fillna({"run_by": "-", "note": ""}),
                         hide_index=True, width="stretch",
                         column_config=col_labels(
                             hcols,
                             te=st.column_config.NumberColumn("TE", format="localized"),
                             sad=st.column_config.NumberColumn("SAD",
                                                               format="localized"),
                             full_scope_components=L("全面审计的组成部分",
                                                     "full-scope components"),
                             accounts_to_test=L("需测试科目", "accounts to test")))

    adj_comp, adj_acc = pipeline.adjusted_figures(c, eid)
    has_adj = any(r["adjustment_total"] for r in adj_acc) or \
        any(r["pbt_adjustment"] or r["revenue_adjustment"] for r in adj_comp)

    comp = db.read_table(c, "components")
    if len(comp) and comp["scope_decision"].notna().any():
        st.subheader(L("组成部分范围", "Component scope"))
        n_full = (comp["scope_decision"] == "Full Scope").sum()
        st.caption(L(f"全面审计的组成部分：{n_full} / {len(comp)}",
                     f"Full-scope components: {n_full} / {len(comp)}")
                   + (L(" - 金额为审计调整后金额", " - figures after audit adjustments")
                      if has_adj else ""))
        view = pd.DataFrame(adj_comp)[["entity_id", "revenue", "pbt",
                                       "pbt_adjustment"]].merge(
            comp.drop(columns=["revenue", "pbt"]), on="entity_id")
        cols = ["entity_name", "revenue", "pbt"] + (["pbt_adjustment"] if has_adj else []) \
            + ["risk_rating", "contribution_pct", "scope_decision", "scope_reason"]
        st.dataframe(view[cols].assign(scope_decision=view["scope_decision"].map(tr)),
                     width="stretch", hide_index=True, column_config=col_labels(cols))

    acc = db.read_table(c, "accounts")
    if len(acc) and acc["testing_type"].notna().any():
        st.subheader(L("科目范围", "Account scope"))
        n_test = (acc["testing_required"] == 1).sum()
        st.caption(L(f"需要测试的科目：{n_test} / {len(acc)}",
                     f"Accounts requiring testing: {n_test} / {len(acc)}"))
        view = pd.DataFrame(adj_acc)[["account_id", "balance", "adjustment_total"]].merge(
            acc.drop(columns=["balance"]), on="account_id")
        cols = ["entity_id", "account_name", "account_type", "balance"] + \
            (["adjustment_total"] if has_adj else []) + \
            ["risk_rating", "testing_required", "testing_type", "testing_reason"]
        st.dataframe(view[cols], width="stretch", hide_index=True,
                     column_config=col_labels(cols))

    # ---------------------------------------------------------- audit adjustments
    st.subheader(L("审计调整及重新确定范围", "Audit adjustments & re-scope"))
    st.caption(L("录入审计调整（一笔分录的借贷双方各录一行），然后重新确定范围：重要性基准按损益影响调整，"
                 "保存新的现行重要性水平版本，按调整后金额重新运行范围确定，每一项发生变化的判断都会列示并"
                 "留痕。",
                 "Record adjustments (both sides of a journal as two lines), then "
                 "re-scope: the materiality benchmark moves by the P&L effect, a new "
                 "active materiality version is saved, scoping re-runs on adjusted "
                 "figures, and every changed decision is listed and logged."))
    adj = db.read_adjustments(c, eid)
    place = st.container()                   # comes and goes, see Once
    if len(adj):
        acols = ["adjustment_id", "entity_id", "account_code", "account_type", "amount",
                 "description", "posted_by", "posted_at", "applied_in_version"]
        place.dataframe(adj[acols], width="stretch", hide_index=True,
                        column_config=col_labels(acols))
    ac = st.columns(3)
    once = Once("adj")
    if once(ac[0].button(L("载入示例审计调整（AJE-01、AJE-02）",
                           "Load sample adjustments (AJE-01, AJE-02)"),
                         key=once.key + "_sample")):
        rows = pd.read_csv(os.path.join(TPL, "audit_adjustments.csv")).to_dict("records")
        for r in rows:
            r["posted_by"] = ME
        db.add_adjustments(c, eid, rows)
        once.done(f"已载入 {len(rows)} 行示例审计调整。",
                  f"Loaded {len(rows)} sample adjustment lines.")
    pending = adj[adj["applied_in_version"].isna()] if len(adj) else adj
    if len(pending):
        del_id = ac[1].selectbox(L("待处理行", "Pending line"), list(pending["adjustment_id"]),
                                 label_visibility="collapsed")
        if once(ac[1].button(L("删除待处理行", "Delete pending line"), key=once.key + "_del")):
            db.delete_adjustment(c, eid, int(del_id))
            once.done(f"已删除待处理行 {del_id}。", f"Pending line {del_id} deleted.")
    once.said(corner=True)                   # the first lines bring a table in above
    once = Once("adj.add")
    with st.expander(L("新增一行审计调整", "Add an adjustment line"), key="adj_box"):
        with st.form("adj"):
            fc = st.columns(4)
            ent = fc[0].selectbox(L("公司", "Entity"), list(comp["entity_id"]),
                                  format_func=lambda e: f"{e} - "
                                  f"{comp.set_index('entity_id').loc[e, 'entity_name']}")
            code = fc[1].text_input(L("科目编码", "Account code"), "REV4000")
            atype = fc[2].selectbox(L("科目类型", "Account type"),
                                    ["Revenue", "Expense", "Asset", "Liability"],
                                    format_func=tr)
            amt = fc[3].number_input(L("金额（正数表示增加该科目）",
                                       "Amount (+ increases the account)"), value=0.0,
                                     step=10000.0)
            desc = st.text_input(L("摘要", "Description"), "AJE-")
            # The key on the button only: what was typed stays for the entry's other side.
            if once(st.form_submit_button(L("新增", "Add line"), key=once.key + "_add")):
                if not amt:
                    st.error(L("金额不能为零。", "Amount cannot be zero."))
                else:
                    db.add_adjustments(c, eid, [{
                        "entity_id": int(ent), "account_code": code.strip(),
                        "account_type": atype, "amount": amt, "description": desc,
                        "posted_by": ME}])
                    once.done("已新增审计调整行。", "Adjustment line added.")
    once.said()
    if len(adj) and not CAN_REVIEW:
        st.info(L("重新确定范围会改变重要性水平和审计范围，需要复核人或管理员角色。",
                  "Re-scoping changes materiality and scope - it needs the Reviewer "
                  "or Admin role."))
    r = st.session_state.setdefault("rescope", {})      # fetched before the work, see Once
    once = Once("adj.scope")
    if len(adj) and CAN_REVIEW and once(st.button(
            L("按审计调整重新确定范围", "Re-scope after adjustments"), type="primary",
            key=once.key + "_rescope")):
        res = pipeline.run_rescope(c, eid, by=ME)
        r.clear()
        r.update(res)
        once.done("已按审计调整重新确定范围。", "Re-scoped after the adjustments.")
    once.said()
    if r:
        o, n = r["old"], r["new"]
        mc = st.columns(4)
        mc[0].metric(L("基准变动", "Benchmark change"), f"{r['benchmark_delta']:+,.0f}")
        mc[1].metric("PM", f"{n['pm']:,.0f}", f"{n['pm'] - o['pm']:+,.0f}")
        mc[2].metric("TE", f"{n['te']:,.0f}", f"{n['te'] - o['te']:+,.0f}")
        mc[3].metric(L("判断发生变化", "Decisions changed"), len(r["changes"]))
        if r["changes"]:
            chg = pd.DataFrame(r["changes"])
            st.dataframe(chg.assign(level=chg["level"].map(tr)), width="stretch",
                         hide_index=True, column_config=col_labels(chg.columns))
        if r["resample_recommended"]:
            st.warning(L("重要性水平或审计范围已变化：请重新运行“10.1 审计抽样”，并在抽样历史中比较"
                         "各次结果。",
                         "Materiality or scope changed - re-run '10.1 审计抽样' and "
                         "compare the runs in the sampling history."))
    c.close()


# ============================================================ Page 4: Sampling
elif page == "10.1":
    st.title(page_label("10.1"))
    pages_p1.population_section(base_ctx())
    st.divider()
    st.subheader(L("选取样本", "Select the sample"))
    c = con()
    eid = first_engagement_id(c)
    if eid is None:
        st.warning(L("请先在“1 客户资料接收”导入审计项目。",
                     "Please import an engagement on '1 客户资料接收' first."))
        st.stop()
    act = db.active_materiality(c, eid)
    if not act:
        st.warning(L("请先在“5 重要性水平”设定现行重要性水平版本。",
                     "Please set an active materiality version on '5 重要性水平' first."))
        st.stop()
    txns = db.read_table(c, "transactions")
    if txns.empty:
        st.warning(L("尚未导入交易明细。请在第 1 页上传 transactions.csv（或使用示例模板重新导入）。",
                     "No transactions loaded. Upload transactions.csv on page 1 "
                     "(or re-import using the sample template)."))
        st.stop()
    accts = db.read_table(c, "accounts")
    if accts["testing_required"].isna().all():
        st.warning(L("请先运行“7 集团审计范围”，以确定需要抽样的科目。",
                     "Run '7 集团审计范围' first so we know which accounts to sample."))
        st.stop()

    te = act["te"]
    method = st.radio(L("剩余总体（选取特定项目以外）的抽样方法",
                        "Method for the non-target remainder"),
                      ["NSS", "MUS"], horizontal=True,
                      format_func=lambda m: {
                          "NSS": L("非统计抽样（NSS）", "Non-statistical (NSS)"),
                          "MUS": L("货币单元抽样（MUS）", "Monetary unit sampling (MUS)")}[m])
    cc = st.columns(3)
    rf_thr = cc[0].number_input(L("异常提示分数达到此值即作为特定项目选取",
                                  "Red-flag score that forces a target selection"),
                                value=70, min_value=0, max_value=100, step=5)
    nss_n, mus_conf, mus_em = 5, 95, 0.0
    if method == "NSS":
        nss_n = cc[1].number_input(L("每个科目的非统计抽样样本量", "NSS sample size per account"),
                                   value=5, min_value=1, step=1)
    else:
        mus_conf = cc[1].selectbox(L("置信水平", "Confidence"), sorted(RELIABILITY_FACTORS),
                                   index=2, format_func=lambda x: f"{x}%")
        mus_em = cc[2].number_input(L("预计错报", "Expected misstatement"), value=0.0,
                                    min_value=0.0, step=1000.0)
    rf_scores = transaction_risk_scores(alerts_for_sampling(
        db.read_alerts(c, eid), db.read_alert_reviews(c, eid)))
    st.caption(L(f"选取特定项目的规则：金额 ≥ TE {te:,.0f}、整数金额、月末 / 年末交易，"
                 f"或异常提示分数 ≥ {rf_thr}。",
                 f"Target rule: amount >= TE {te:,.0f}, round amounts, month/year-end, "
                 f"or red-flag score >= {rf_thr}. ")
               + (L(f"非统计抽样：从剩余总体中随机选取 {nss_n} 个项目。",
                    f"NSS: {nss_n} random items from the remainder.") if method == "NSS"
                  else L(f"剩余总体采用货币单元抽样：n = BV × RF / (TE − EM × EF)，"
                         f"置信水平 {mus_conf}%，按间隔 J = BV/n 系统选取。",
                         f"MUS on the remainder: n = BV x RF / (TE - EM x EF) at "
                         f"{mus_conf}% confidence, systematic selection every J = BV/n.")))
    if not rf_scores:
        st.info(L("尚无异常交易提示。请先运行“10.2 异常交易提示”，将高风险交易纳入选取的特定项目。",
                  "No red-flag alerts yet - run '10.2 异常交易提示' first to pull "
                  "high-risk transactions into the target sample."))
    else:
        n_hi = sum(v["score"] >= rf_thr for v in rf_scores.values())
        st.caption(L(f"被提示交易 {len(rf_scores)} 笔，其中 {n_hi} 笔达到或超过阈值。",
                     f"{len(rf_scores)} flagged transactions, {n_hi} at or above the "
                     f"threshold."))

    run_note = st.text_input(L("运行备注（保存在抽样历史中）",
                               "Run note (kept in the sampling history)"),
                             placeholder=L("例如：排除异常提示后重新运行",
                                           "e.g. Re-run after clearing red flags"))
    once = Once("sampling")
    if once(st.button(L("运行抽样", "Run sampling"), type="primary", key=once.key)):
        try:
            n, n_acc = pipeline.run_sampling(
                c, eid, te, int(nss_n), float(rf_thr), run_by=ME,
                note=run_note or None,
                method=method, mus_confidence=int(mus_conf),
                mus_expected_misstatement=float(mus_em))
        except ValueError as e:
            st.error(str(e))
            st.stop()
        once.done(f"已在 {n_acc} 个需测试科目中生成 {n} 个样本（已按已记录的审计证据评估复用状态）。",
                  f"Generated {n} samples across {n_acc} testable accounts "
                  f"(reuse status assessed against recorded evidence).")
    once.said()

    samples = db.read_table(c, "samples")
    if len(samples):
        t_cnt = (samples["sample_type"] == "Target").sum()
        n_cnt = (samples["sample_type"] == "NSS").sum()
        u_cnt = (samples["sample_type"] == "MUS").sum()
        uniq = samples["transaction_hash"].nunique()
        m1, m2, m3 = st.columns(3)
        m1.metric(L("选取特定项目（非抽样）", "Specific items (not sampling)"), int(t_cnt))
        m2.metric(L("统计抽样（MUS）", "Statistical (MUS)") if u_cnt
                  else L("非统计抽样", "Non-statistical"), int(u_cnt or n_cnt))
        m3.metric(L("涉及交易", "Unique transactions"), int(uniq))
        sv = samples.assign(selection_kind=samples["sample_type"].map(
            lambda t: L(SELECTION_KIND.get(t, t), SELECTION_KIND_EN.get(t, t))),
            testing_status=samples["testing_status"].map(tr),
            reuse_status=samples["reuse_status"].map(tr))
        scols = ["entity_id", "account_code", "population_id", "transaction_hash",
                 "selection_kind", "selection_reason", "testing_status", "reuse_status"]
        inv = pages_einvoice.sample_status(c, first_engagement_id(c), samples)
        if inv:                     # V4.3: the sample's output invoice (X-11)
            sv["invoice"] = sv["transaction_hash"].map(inv).fillna("")
            scols.append("invoice")
        bkl = pages_bank.sample_status(c, first_engagement_id(c), samples)
        if bkl:                     # V4.4: the sample's bank line (X-12)
            sv["bank_line"] = sv["transaction_hash"].map(bkl).fillna("")
            scols.append("bank_line")
        st.dataframe(sv[scols].rename(columns={
                         "selection_kind": L("选样方式", "Selection"),
                         "invoice": L("销项发票核对（X-11）", "Output invoice (X-11)"),
                         "bank_line": L("银行流水核对（X-12）", "Bank line (X-12)")}),
                     width="stretch", hide_index=True, column_config=col_labels(scols))
        if inv or bkl:
            st.caption(L("取自序时账总体的样本，按凭证显示收入与销项数电票、银行存款分录与银行流水的核对结果；"
                         "在“11 审计证据及复用”记录测试时可将发票、银行流水作为证据。",
                         "Samples drawn from a journal population show their voucher's "
                         "X-11 and X-12 outcomes; record the invoice or bank line as "
                         "evidence in module 11."))
        st.caption(L("选取特定项目逐项测试，不属于审计抽样，其结果不推断至总体；对剩余总体的统计或非统计抽样"
                     "结果需推断错报并与可容忍错报比较。",
                     "Specific items are tested in full and are not sampling - their "
                     "results are not projected; sampling results on the remainder are "
                     "projected and compared with tolerable misstatement."))

    # ---------------------------------------------------------- MUS evaluation
    plans = db.read_mus_plans(c, eid)
    plans = plans[plans["sample_size"] > 0] if len(plans) else plans
    if len(plans) and len(samples) and (samples["sample_type"] == "MUS").any():
        st.subheader(L("货币单元抽样计划及评价", "MUS plan & evaluation"))
        pcols = ["entity_id", "account_code", "book_value", "confidence",
                 "expected_misstatement", "sample_size", "interval", "random_start",
                 "items_selected"]
        st.dataframe(plans[pcols], width="stretch", hide_index=True,
                     column_config=col_labels(pcols))
        keys = [f"{r.entity_id} / {r.account_code}" for r in plans.itertuples()]
        pick = st.selectbox(L("评价科目", "Evaluate account"), keys)
        plan = plans.iloc[keys.index(pick)]
        ms = samples[(samples["sample_type"] == "MUS")
                     & (samples["entity_id"] == plan["entity_id"])
                     & (samples["account_code"] == plan["account_code"])].copy()
        ms["audited_amount"] = ms["audited_amount"].fillna(ms["book_amount"])
        st.caption(L("录入每个货币单元抽样样本的审定金额（默认等于账面金额，即无错报），然后进行评价。",
                     "Enter the audited amount for each MUS item (defaults to book, "
                     "i.e. no misstatement), then evaluate."))
        mcols = ["sample_id", "transaction_hash", "selection_reason", "book_amount",
                 "audited_amount"]
        edited = st.data_editor(
            ms[mcols],
            disabled=["sample_id", "transaction_hash", "selection_reason",
                      "book_amount"],
            hide_index=True, width="stretch", key=f"mus_{pick}",
            column_config=col_labels(mcols))
        once = Once("mus")
        if once(st.button(L("保存审定金额并评价", "Save audited amounts & evaluate"),
                          key=once.key)):
            db.set_audited_amounts(c, [(r.sample_id, float(r.audited_amount))
                                       for r in edited.itertuples()])
            once.done("已保存审定金额。", "Audited amounts saved.")
        once.said()
        res = evaluate_mus(edited.to_dict("records"), float(plan["interval"]),
                           float(plan["te"]), int(plan["confidence"]))
        em = st.columns(5)
        em[0].metric(L("错报项目数", "Errors"), res["errors"])
        em[1].metric(L("推断错报", "Projected"), f"{res['projected_misstatement']:,.0f}")
        em[2].metric(L("基本精确度", "Basic precision"), f"{res['basic_precision']:,.0f}")
        em[3].metric(L("错报上限（UML）", "Upper limit (UML)"),
                     f"{res['upper_misstatement_limit']:,.0f}")
        em[4].metric("TE", f"{res['te']:,.0f}")
        inc, top_m = res["incremental_allowance"], res["top_stratum_misstatement"]
        (st.success if res["conclusion"].startswith("Accept") else st.error)(
            tr(res["conclusion"]) + L(f"（增量准备 {inc:,.0f}；高价值层错报 {top_m:,.0f}）",
                                      f" (incremental allowance "
                                      f"{inc:,.0f}; top-stratum "
                                      f"misstatement {top_m:,.0f})"))

    # ---------------------------------------------------------- history
    runs = db.read_sampling_runs(c, eid)
    if len(runs):
        st.subheader(L(f"抽样历史（{len(runs)} 次）", f"Sampling history ({len(runs)} runs)"))
        rcols = ["run_id", "run_at", "run_by", "method", "te", "n_samples", "n_target",
                 "n_other", "params", "note"]
        st.dataframe(runs[rcols], width="stretch", hide_index=True,
                     column_config=col_labels(rcols))
        if len(runs) >= 2:
            ids = list(runs["run_id"])
            hc = st.columns(2)
            old_id = hc[0].selectbox(L("比较较早的运行", "Compare older run"), ids, index=1)
            new_id = hc[1].selectbox(L("与较新的运行", "with newer run"), ids, index=0)
            diff = compare_runs(db.read_run_samples(c, int(old_id)),
                                db.read_run_samples(c, int(new_id)))
            dm = st.columns(4)
            dm[0].metric(L("新增", "Added"), len(diff["added"]))
            dm[1].metric(L("移除", "Removed"), len(diff["removed"]))
            dm[2].metric(L("重新分类", "Re-classified"), len(diff["changed"]))
            dm[3].metric(L("未变化", "Unchanged"), diff["unchanged"])
            cols = ["entity_id", "account_code", "transaction_hash", "sample_type",
                    "selection_reason"]
            for label, rows in ((L("新增", "Added"), diff["added"]),
                                (L("移除", "Removed"), diff["removed"])):
                if rows:
                    st.markdown(f"**{label}**")
                    st.dataframe(pd.DataFrame(rows)[cols], width="stretch",
                                 hide_index=True, column_config=col_labels(cols))
            if diff["changed"]:
                st.markdown(L("**重新分类**", "**Re-classified**"))
                chg = pd.DataFrame(diff["changed"])
                st.dataframe(chg, width="stretch", hide_index=True,
                             column_config=col_labels(chg.columns))
    c.close()


# ============================================================ Page 11: Evidence
elif page == "11":
    st.title(page_label("11"))
    st.caption(L("已在其他科目下测试过的交易并不是直接跳过：将已覆盖的认定与本科目要求的认定进行比较，"
                 "得出 可复用 / 部分可复用 / 不可复用。",
                 "A transaction already tested under another account is not simply "
                 "skipped: the assertions already covered are compared with the "
                 "assertions this account requires -> Reusable / Partially reusable / "
                 "Not reusable."))
    c = con()
    samples = db.read_table(c, "samples")
    if samples.empty:
        st.warning(L("请先在“10.1 审计抽样”生成样本。",
                     "Generate samples on '10.1 审计抽样' first."))
        st.stop()
    atypes = account_type_map(c)
    reqs = current_requirements(c)

    tab_dash, tab_rec, tab_req = st.tabs(
        [L("复用概览", "Reuse dashboard"), L("记录测试", "Record a test"),
         L("认定要求", "Assertion requirements")], key="reuse_tabs")

    # ---------------------------------------------------------- record a test
    with tab_rec:
        labels = {int(r.sample_id): L(f"{r.account_code} / 公司 {r.entity_id} / "
                                      f"{r.transaction_hash}（{tr(r.sample_type)}，"
                                      f"{tr(r.reuse_status)}）",
                                      f"{r.account_code} / entity {r.entity_id} / "
                                      f"{r.transaction_hash} ({r.sample_type}, "
                                      f"{r.reuse_status})")
                  for r in samples.itertuples()}
        pick = st.selectbox(L("样本", "Sample"), list(labels), format_func=labels.get)
        srow = samples.set_index("sample_id").loc[pick]
        # V4.3: a sample drawn from a journal population, with its voucher's output invoice
        evr = einvoice.sample_invoices(c, first_engagement_id(c), samples).get(
            srow["transaction_hash"])
        if evr:
            msg = L(f"销项数电票核对（X-11）：凭证 {evr['voucher_key']}（{evr['voucher_date']}，收入 "
                    f"{evr['revenue']:,.2f}）— {evr['kind_name']}",
                    f"Output e-invoice (X-11): voucher {evr['voucher_key']} "
                    f"({evr['voucher_date']}, revenue {evr['revenue']:,.2f}) - "
                    f"{einvoice_match.KINDS_EN[evr['kind']]}")
            if evr["invoice_numbers"]:
                msg += L(f"；发票 {evr['invoice_numbers']}（{evr['invoice_date']}，购买方 {evr['buyer']}，"
                         f"不含税 {evr['invoice_ex_tax']:,.2f}）",
                         f"; invoice {evr['invoice_numbers']} ({evr['invoice_date']}, buyer "
                         f"{evr['buyer']}, net {evr['invoice_ex_tax']:,.2f})")
            if evr["cause"]:
                msg += L(f"。{evr['cause']}", f". {evr['cause']}")
            (st.success if evr["status"] == "Passed" else st.warning)(msg)
        # V4.4: the bank line(s) behind the sampled voucher (X-12)
        bkr = bank.sample_rows(c, first_engagement_id(c), samples).get(
            srow["transaction_hash"])
        if bkr:
            bad = any(x["status"] != "Passed" for x in bkr)
            (st.warning if bad else st.success)(
                L("银行流水核对（X-12）：", "Bank statement (X-12): ") + bank.evidence_text(bkr))
        atype = atypes.get((int(srow["entity_id"]), str(srow["account_code"])), "")
        req = required_assertions(atype, reqs)
        st.caption(L(f"科目类型：{tr(atype) or '未知'} - 要求的认定："
                     f"{'、'.join(tr(a) for a in req) or '未定义'}",
                     f"Account type: {atype or 'unknown'} - required assertions: "
                     f"{', '.join(req) or 'none defined'}"))
        todo = [a for a in str(srow.get("assertions_to_perform") or "").split(", ") if a]
        once = Once("ev")
        with st.form("ev"):
            chosen = st.multiselect(L("已测试的认定", "Assertions tested"), ASSERTIONS,
                                    default=todo or req, format_func=tr)
            cc = st.columns(3)
            kinds = [k for k, on in ((L("电子发票（数电票）", "E-invoice (数电票)"), evr),
                                     (L("银行流水", "Bank statement"), bkr)) if on]
            etype = cc[0].text_input(L("证据类型", "Evidence type"),
                                     "、".join(kinds) or L("发票", "Invoice"))
            refs = ([evr["invoice_numbers"]] if evr and evr["invoice_numbers"] else []) + \
                [x["serial"] for x in bkr or [] if x.get("serial")]
            eref = cc[1].text_input(L("底稿索引", "Working-paper reference"),
                                    "；".join(dict.fromkeys(refs)) or "WP-")
            exc = (evr and evr["status"] != "Passed") or \
                any(x["status"] != "Passed" for x in bkr or [])
            result = cc[2].selectbox(L("测试结果", "Result"), ["Pass", "Exception"],
                                     index=1 if exc else 0, format_func=tr)
            cc2 = st.columns(3)
            prep = cc2[0].text_input(L("编制人", "Prepared by"), ME)
            rev = cc2[1].text_input(L("复核人", "Reviewed by"), "")
            tdate = cc2[2].date_input(L("测试日期", "Test date"))
            # The key on the button only: reviewer and date stay for the next sample.
            ok = once(st.form_submit_button(L("记录测试", "Record test"), type="primary",
                                            key=once.key))
        if ok:
            if not chosen:
                st.error(L("请至少选择一项认定。", "Select at least one assertion."))
            else:
                db.record_evidence_tests(c, [{
                    "transaction_hash": srow["transaction_hash"],
                    "tested_account": str(srow["account_code"]), "assertion": a,
                    "evidence_type": etype, "evidence_reference": eref,
                    "test_result": result, "prepared_by": prep, "reviewed_by": rev,
                    "test_date": str(tdate)} for a in chosen])
                run_reuse_assessment(c)
                once.done(f"已记录 {len(chosen)} 项认定测试；已重新评估所有样本的复用状态。",
                          f"Recorded {len(chosen)} assertion test(s); reuse "
                          f"status re-assessed for every sample.")
        once.said()
        ev = db.read_table(c, "evidence_tests")
        if len(ev):
            st.markdown(L(f"**审计证据记录（{len(ev)} 行）**",
                          f"**Evidence log ({len(ev)} rows)**"))
            st.dataframe(ev.drop(columns=["test_id"]), width="stretch",
                         hide_index=True, column_config=col_labels(ev.columns))

    # ---------------------------------------------------------- requirements
    with tab_req:
        st.write(L("各科目类型需要覆盖的认定。编辑并保存后，将按新的要求评估复用。",
                   "Which assertions each account type must cover. Edit and save to "
                   "change how reuse is assessed."))
        rq = db.read_table(c, "assertion_requirements")
        edited = st.data_editor(rq[["account_type", "assertion", "is_required"]],
                                num_rows="dynamic", width="stretch",
                                hide_index=True, key="req_editor",
                                column_config=col_labels(["account_type", "assertion",
                                                          "is_required"]))
        if not CAN_REVIEW:
            st.caption(L("修改认定要求需要复核人角色。",
                         "Changing assertion requirements needs the Reviewer role."))
        once = Once("req")
        if CAN_REVIEW and once(st.button(L("保存认定要求", "Save requirements"), key=once.key)):
            c.execute("DELETE FROM assertion_requirements")
            c.executemany("INSERT INTO assertion_requirements (account_type, "
                          "assertion, is_required) VALUES (?,?,?)",
                          [(r["account_type"], r["assertion"], int(r["is_required"] or 0))
                           for r in intake._records(edited)
                           if r["account_type"] and r["assertion"]])
            c.commit()
            run_reuse_assessment(c)
            once.done("已保存；已重新评估样本。", "Saved; samples re-assessed.")
        once.said()

    # ---------------------------------------------------------- dashboard
    with tab_dash:
        minutes = st.number_input(L("每个新样本测试所需分钟数", "Minutes per fresh sample test"),
                                  value=15, min_value=1, step=5)
        once = Once("reuse")
        if once(st.button(L("重新评估复用", "Re-assess reuse"), key=once.key)):
            run_reuse_assessment(c)
            once.done("已重新评估所有样本的复用状态。", "Reuse re-assessed for all samples.")
        once.said()
        samples = db.read_table(c, "samples")
        summ = reuse_summary(samples.to_dict("records"), atypes, reqs,
                             minutes_per_sample=minutes)
        m = st.columns(5)
        m[0].metric(tr("Reusable"), summ["reusable"])
        m[1].metric(tr("Partially reusable"), summ["partially_reusable"])
        m[2].metric(tr("Not reusable"), summ["not_reusable"])
        m[3].metric(L("避免重复测试的样本", "Duplicate samples avoided"),
                    summ["duplicate_samples_avoided"])
        hrs = summ["estimated_hours_saved"]
        m[4].metric(L("预计节省时间", "Estimated time saved"),
                    L(f"{hrs:.2f} 小时", f"{hrs:.2f} h"))
        eq, mins = summ["equivalent_samples_saved"], summ["estimated_minutes_saved"]
        st.caption(L(f"{eq} 个等效样本 × {minutes} 分钟 = {mins:,.0f} 分钟。"
                     f"部分复用按已覆盖认定占要求认定的比例计算。",
                     f"{eq} equivalent samples x "
                     f"{minutes} min = {mins:,.0f} min. "
                     f"Partial reuse counts the share of required assertions covered."))

        tstat = samples["testing_status"].fillna("Not tested").value_counts()
        st.caption(L("测试状态：", "Testing status: ")
                   + " - ".join(f"{tr(k)} {v}" for k, v in tstat.items()))

        flagged = samples[samples["reuse_status"].isin(
            ["Reusable", "Partially reusable", "Not reusable"])]
        show = ["entity_id", "account_code", "transaction_hash", "sample_type",
                "testing_status", "reuse_status", "assertions_reused",
                "assertions_to_perform", "reuse_reason"]
        if len(flagged):
            st.subheader(L("已在其他科目下取得证据的样本",
                           "Samples with prior evidence under another account"))
            st.dataframe(flagged[show], width="stretch", hide_index=True,
                         column_config=col_labels(show))
        else:
            st.info(L("尚无样本在其他科目下取得过证据。请先记录测试，再在其他科目下选取同一笔交易。",
                      "No sample has prior evidence under another account yet. Record "
                      "a test, then select the same transaction under another account."))
        with st.expander(L(f"全部样本（{len(samples)}）", f"All samples ({len(samples)})")):
            st.dataframe(samples[show], width="stretch", hide_index=True,
                         column_config=col_labels(show))
    c.close()


# ============================================================ Page 6: Red-Flag Alerts
elif page == "10.2":
    st.title(page_label("10.2"))
    pages_p1.je_section(base_ctx())
    st.divider()
    st.subheader(L("抽样数据中的异常交易提示（V3 规则及机器学习排序）",
                   "Red flags on the sampling data (V3 rules and ML ranking)"))
    st.caption(L("基于审计线索（单据编号）和交易模式的规则分析，并可选用机器学习模型对每笔交易的异常程度排序。"
                 "异常提示分数高的交易会在“10.1 审计抽样”中作为特定项目选取。",
                 "Rule-based analytics over audit-trail references and transaction "
                 "patterns, plus an optional ML model that ranks how unusual each "
                 "transaction is. Transactions with a high red-flag score are pulled "
                 "into the target sample on '10.1 审计抽样'."))
    c = con()
    eid = first_engagement_id(c)
    txns = db.read_table(c, "transactions")
    if eid is None or txns.empty:
        st.warning(L("请先在“1 客户资料接收”导入包含交易明细的审计项目。",
                     "Import an engagement with transactions on '1 客户资料接收' first."))
        st.stop()

    with st.expander(L("规则阈值", "Rule thresholds"), expanded=False):
        cc = st.columns(3)
        rules = {
            "same_amount_min_count": cc[0].number_input(
                L("同一交易对方且金额相同：最少重复次数",
                  "Same counterparty + amount: min repeats"), 2, 20,
                DEFAULT_RULES["same_amount_min_count"]),
            "missing_contract_min_amount": cc[1].number_input(
                L("缺少合同编号：最低金额", "Missing contract: min amount"), 0, 10_000_000,
                DEFAULT_RULES["missing_contract_min_amount"], step=10000),
            "period_end_days": cc[2].number_input(
                L("期末窗口（天）", "Period-end window (days)"), 1, 31,
                DEFAULT_RULES["period_end_days"]),
        }
        cc2 = st.columns(3)
        rules["period_end_share"] = cc2[0].slider(
            L("期末收入占比", "Period-end revenue share"), 0.05, 1.0,
            DEFAULT_RULES["period_end_share"])
        rules["concentration_share"] = cc2[1].slider(
            L("交易对方集中度占比", "Counterparty concentration share"), 0.1, 1.0,
            DEFAULT_RULES["concentration_share"])
        rules["financial_year_end"] = cc2[2].text_input(
            L("会计年度截止日（MM-DD）", "Financial year end (MM-DD)"),
            DEFAULT_RULES["financial_year_end"])

    mlc = st.columns([3, 3, 2])
    use_ml = mlc[0].checkbox(L("增加机器学习异常检测（孤立森林）",
                               "Add ML anomaly detection (Isolation Forest)"), value=True,
                             help=L("基于金额、时间、整数金额、交易对方频率和缺失单据编号的无监督模型。"
                                    "最异常的交易生成 ML_ANOMALY 提示。",
                                    "Unsupervised model over amount, timing, round "
                                    "amounts, counterparty frequency and missing "
                                    "references. The most unusual transactions become "
                                    "ML_ANOMALY alerts."))
    top_share = mlc[1].slider(L("模型提示的交易比例", "Share of transactions the model flags"),
                              0.01, 0.20, DEFAULT_ANOMALY["top_share"], step=0.01,
                              disabled=not use_ml)
    once = Once("rf_run")
    if once(st.button(L("运行异常交易检测", "Run red-flag detection"), type="primary",
                      key=once.key)):
        n = pipeline.run_red_flags(c, eid, rules,
                                   ml={"top_share": top_share} if use_ml else None)
        n_ml = sum(a["alert_type"] == "ML_ANOMALY" for a in db.read_alerts(c, eid))
        once.done(f"已生成 {n} 条提示（其中机器学习模型 {n_ml} 条）。请重新运行“10.1 审计抽样”，"
                  f"将高分交易作为特定项目选取。",
                  f"{n} alerts generated ({n_ml} from the ML model). Re-run "
                  f"'10.1 审计抽样' to pull high-score transactions into the target "
                  f"sample.")
    once.said()

    alerts = db.read_alerts(c, eid)
    if not alerts:
        st.info(L("尚无提示。请点击“运行异常交易检测”。",
                  "No alerts yet - click 'Run red-flag detection'."))
        st.stop()

    reviews = db.read_alert_reviews(c, eid)
    alerts = merge_reviews(alerts, reviews)
    summ = alert_summary(alerts)
    rsum = review_summary(alerts, reviews)
    m = st.columns(6)
    m[0].metric(L("提示总数", "Alerts"), summ["total"])
    m[1].metric(tr("High"), summ["by_severity"]["High"])
    m[2].metric(tr("Medium"), summ["by_severity"]["Medium"])
    m[3].metric(L("未关闭", "Outstanding"), rsum["Outstanding"])
    m[4].metric(tr("Cleared"), rsum["Cleared"])
    m[5].metric(tr("Escalated"), rsum["Escalated"])

    adf = pd.DataFrame(alerts)
    by_type = (adf["alert_type"].str.replace("_", " ").str.capitalize()
               .value_counts().rename_axis("alert type").reset_index(name="alerts"))
    st.altair_chart(
        alt.Chart(by_type).mark_bar().encode(
            x=alt.X("alerts:Q", axis=alt.Axis(tickMinStep=1, title=L("提示数", "alerts"))),
            y=alt.Y("alert type:N", sort="-x", title=None,
                    axis=alt.Axis(labelLimit=260)),
            tooltip=[alt.Tooltip("alert type:N", title=L("提示类型", "alert type")),
                     alt.Tooltip("alerts:Q", title=L("提示数", "alerts"))]
        ).properties(height=240),
        width="stretch")

    f1, f2, f3 = st.columns(3)
    sev = f1.multiselect(L("严重程度", "Severity"), ["High", "Medium", "Low"],
                         default=["High", "Medium", "Low"], format_func=tr)
    types = f2.multiselect(L("提示类型", "Alert type"), sorted(set(RULE_META) | {"ML_ANOMALY"}),
                           default=[])
    stat = f3.multiselect(L("复核状态", "Review status"), REVIEW_STATUSES, default=[],
                          format_func=tr)
    view = adf[adf["severity"].isin(sev)]
    if types:
        view = view[view["alert_type"].isin(types)]
    if stat:
        view = view[view["review_status"].isin(stat)]
    vcols = ["review_status", "severity", "alert_score", "alert_type", "entity_id",
             "transaction_hash", "description", "recommended_action", "review_note",
             "reviewed_by"]
    st.dataframe(view[vcols].assign(review_status=view["review_status"].map(tr),
                                    severity=view["severity"].map(tr)),
                 width="stretch", hide_index=True, column_config=col_labels(vcols))

    # ---------------------------------------------------------- review workflow
    st.subheader(L("复核异常提示", "Review an alert"))
    st.caption(L("已排除的提示不再强制将交易选为特定项目（需重新运行“10.1 审计抽样”）；已升级的提示仍然强制选取。"
                 "排除或升级需要说明理由并由复核人执行；每一次变更都会留痕。",
                 "Cleared alerts stop forcing transactions into the target sample "
                 "(re-run '10.1 审计抽样'); Escalated ones keep doing so. Clearing or "
                 "escalating needs a rationale and a reviewer; every change is logged."))
    labels = distinct({a["alert_key"]: f"[{tr(a['review_status'])}] {tr(a['severity'])} "
                                       f"{a['alert_type']} - {a['description'][:90]}"
                       for a in alerts})
    # Outside the form: its text changes with the status, and the next click would then have
    # gone to the first alert of the list.
    key = pick_record(st, L("异常提示", "Alert"), labels, "rf_key")
    once = Once("review")
    with st.form(once.key):
        rc = st.columns([1, 1, 2])
        allowed = REVIEW_STATUSES if CAN_REVIEW else ["Open", "Under review"]
        new_status = rc[0].selectbox(L("新状态", "New status"), allowed,
                                     index=2 if CAN_REVIEW else 1, format_func=tr)
        rc[1].text_input(L("复核人", "Reviewer"), ME, disabled=True)
        reviewer = ME
        note = rc[2].text_input(L("理由", "Rationale"),
                                placeholder=L("例如：已核对至红字发票 CN-104，并非重复开票",
                                              "e.g. Vouched to credit note CN-104; "
                                              "not a duplicate billing"))
        submitted = st.form_submit_button(L("保存复核", "Save review"), type="primary")
    if not CAN_REVIEW:
        st.caption(L("你的角色（编制人）只能将提示改为“复核中”；排除和升级需要复核人。",
                     "Your role (Preparer) can move alerts to Under review; clearing "
                     "and escalating need a Reviewer."))
    if once(submitted):
        try:
            db.set_alert_review(c, eid, key, new_status, note, reviewer)
            once.done(f"提示状态已改为“{ZH.get(new_status, new_status)}”。",
                      f"Alert set to {new_status}.")
        except ValueError as e:
            st.error(str(e))
    once.said()
    log = db.read_review_log(c, eid)
    if len(log):
        with st.expander(L(f"复核日志（{len(log)} 次变更）", f"Review log ({len(log)} changes)")):
            st.dataframe(log, width="stretch", hide_index=True,
                         column_config=col_labels(log.columns))

    # ---------------------------------------------------------- sampling linkage
    st.subheader(L("异常提示与特定项目选取的关联", "Red flag -> target sample linkage"))
    scores = transaction_risk_scores(alerts_for_sampling(alerts, reviews))
    samples = db.read_table(c, "samples")
    in_sample = set(samples.loc[samples["sample_type"] == "Target",
                                "transaction_hash"]) if len(samples) else set()
    hashed = pd.DataFrame(add_hashes(txns.to_dict("records")))
    hash2doc = (hashed.groupby("transaction_hash")["document_number"]
                .apply(lambda s: ", ".join(sorted(set(map(str, s))))).to_dict())
    link = pd.DataFrame([{
        "transaction_hash": h, "documents": hash2doc.get(h, ""),
        "red_flag_score": v["score"], "alert_types": ", ".join(v["alert_types"]),
        "in_target_sample": h in in_sample} for h, v in scores.items()])
    if len(link):
        link = link.sort_values("red_flag_score", ascending=False)
    st.caption(L("已排除的提示不计入。“已选为特定项目”反映最近一次“10.1 审计抽样”的结果；不属于任何需测试科目的"
                 "交易，即使分数很高也不会被选取。",
                 "Cleared alerts are excluded. in_target_sample reflects the last "
                 "'10.1 审计抽样' run; a transaction outside every testable account "
                 "cannot enter a sample even with a high score."))
    if len(link):
        st.dataframe(link, width="stretch", hide_index=True,
                     column_config=col_labels(link.columns))

    # ---------------------------------------------------------- ML ranking
    ml = db.read_anomaly_scores(c, eid)
    if len(ml):
        st.subheader(L("机器学习异常排序", "ML anomaly ranking"))
        st.caption(L("孤立森林通过随机切分隔离每笔交易；所需切分次数越少，交易越异常（分数 100 = 本总体中最异常）。"
                     "只有高于通常水平的金额才计入。模型只排序、不判断：ML_ANOMALY 提示是需要复核人回答的问题，"
                     "与其他提示一样需要排除或升级。",
                     "An Isolation Forest isolates each transaction with random splits; "
                     "the fewer splits it takes, the more unusual the transaction "
                     "(score 100 = most unusual in this population). Only larger-than-"
                     "usual amounts count. The model ranks, it does not judge: an "
                     "ML_ANOMALY alert is a question for the reviewer, cleared or "
                     "escalated like any other alert."))
        rule_types = {}
        for a in alerts:
            if a["alert_type"] != "ML_ANOMALY" and isinstance(a.get("transaction_hash"), str):
                rule_types.setdefault(a["transaction_hash"], set()).add(a["alert_type"])
        ml["caught_by_rules"] = ml["transaction_hash"].map(
            lambda h: ", ".join(sorted(rule_types.get(h, []))) or "-")
        mm = st.columns(4)
        mm[0].metric(L("已评分交易", "Transactions scored"), len(ml))
        mm[1].metric(L("模型提示", "Flagged by the model"), int(ml["flagged"].sum()))
        mm[2].metric(L("模型提示但所有规则均未发现", "Flagged and missed by every rule"),
                     int(((ml["flagged"] == 1) & (ml["caught_by_rules"] == "-")).sum()))
        mm[3].metric(L("前 10 名中规则也发现的", "Top-10 also caught by rules"),
                     f"{int((ml.head(10)['caught_by_rules'] != '-').sum())} / "
                     f"{min(10, len(ml))}")
        top = ml.head(15).copy()
        flag_lbl = {1: L("已提示", "Flagged"), 0: L("未提示", "Not flagged")}
        top["status"] = top["flagged"].map(flag_lbl)
        st.altair_chart(
            alt.Chart(top).mark_bar().encode(
                x=alt.X("anomaly_score:Q", scale=alt.Scale(domain=[0, 100]),
                        title=L("异常分数", "anomaly score")),
                y=alt.Y("document_number:N", sort="-x", title=None,
                        axis=alt.Axis(labelOverlap=False)),
                color=alt.Color("status:N", title=None,
                                scale=alt.Scale(domain=[flag_lbl[1], flag_lbl[0]],
                                                range=["#1f4e79", "#b8c4d0"])),
                tooltip=[alt.Tooltip(k, title=L(COL_ZH[k], k))
                         for k in ("document_number", "anomaly_score", "factors",
                                   "caught_by_rules")]
            ).properties(height=24 * len(top)),
            width="stretch")
        tcols = ["rank", "anomaly_score", "status", "document_number", "entity_id",
                 "account_code", "amount", "factors", "caught_by_rules"]
        st.dataframe(top[tcols], width="stretch", hide_index=True,
                     column_config=col_labels(tcols))
        st.caption(L(f"模型：{ml.iloc[0]['model']}；评分时间 {ml.iloc[0]['scored_at']}。",
                     f"Model: {ml.iloc[0]['model']}; scored {ml.iloc[0]['scored_at']}."))
    c.close()


# ============================================================ Page 7: Fuzzy Matching
elif page == "10.3":
    st.title(page_label("10.3"))
    st.caption(L("同一笔交易的两次过账录入方式不同时（INV-1902 与 INV1902，相隔一天），精确哈希无法识别。"
                 "候选配对属于同一公司和交易对方，金额在容差范围内、日期在窗口期内，并按单据编号相似度和日期"
                 "接近程度评分。确认匹配后，审计证据复用会将两者视为同一笔交易。",
                 "Exact hashes miss the same transaction when one posting is keyed "
                 "differently (INV-1902 vs INV1902, a day apart). Candidates share the "
                 "entity and counterparty, have amounts within tolerance and dates in "
                 "a window, and are scored on reference similarity and date closeness. "
                 "Confirm a match to let evidence reuse treat the two as one."))
    c = con()
    eid = first_engagement_id(c)
    txns = db.read_table(c, "transactions")
    if eid is None or txns.empty:
        st.warning(L("请先在“1 客户资料接收”导入包含交易明细的审计项目。",
                     "Import an engagement with transactions on '1 客户资料接收' first."))
        st.stop()

    pc = st.columns(4)
    cfg = {"max_days": pc[0].number_input(L("日期窗口（天）", "Date window (days)"), 0, 30,
                                          DEFAULT_FUZZY["max_days"]),
           "amount_abs_tol": pc[1].number_input(L("金额容差（绝对值）", "Amount tolerance (abs)"),
                                                0.0, 1e6, DEFAULT_FUZZY["amount_abs_tol"]),
           "amount_rel_tol": pc[2].number_input(L("金额容差（%）", "Amount tolerance (%)"),
                                                0.0, 10.0,
                                                DEFAULT_FUZZY["amount_rel_tol"] * 100) / 100,
           "min_score": pc[3].slider(L("最低分数", "Minimum score"), 50, 100,
                                     DEFAULT_FUZZY["min_score"])}
    cands = find_candidates(txns.to_dict("records"), cfg)
    links = db.read_transaction_links(c, eid)
    decided = {(r.hash_a, r.hash_b): r.status for r in links.itertuples()}
    for x in cands:
        x["status"] = decided.get((x["hash_a"], x["hash_b"]), "Candidate")

    m = st.columns(3)
    m[0].metric(L("候选配对", "Candidates"), len(cands))
    m[1].metric(L("已确认关联", "Confirmed links"),
                int((links["status"] == "Confirmed").sum()) if len(links) else 0)
    m[2].metric(tr("Rejected"), int((links["status"] == "Rejected").sum()) if len(links) else 0)

    if not cands:
        st.info(L("按当前参数没有候选配对。", "No candidate pairs at these settings."))
    else:
        cdf = pd.DataFrame(cands)
        ccols = ["status", "score", "kind", "doc_a", "account_a", "doc_b", "account_b",
                 "reason", "hash_a", "hash_b"]
        st.dataframe(cdf[ccols].assign(status=cdf["status"].map(tr)),
                     width="stretch", hide_index=True, column_config=col_labels(ccols))
        labels = distinct({i: f"[{tr(x['status'])}] {x['score']:.0f} - {x['doc_a']} "
                              f"({x['account_a']}) ~ {x['doc_b']} ({x['account_b']})"
                           for i, x in enumerate(cands, 1)})
        pick = pick_record(st, L("候选配对", "Candidate"), labels, "link_key")
        once = Once("link")
        with st.form(once.key):
            lc = st.columns([1, 1, 2])
            decision = lc[0].selectbox(L("决定", "Decision"), ["Confirmed", "Rejected"],
                                       format_func=tr)
            lc[1].text_input(L("复核人", "Reviewer"), ME, disabled=True)
            who = ME
            why = lc[2].text_input(L("说明", "Note"),
                                   placeholder=L("例如：同一笔销售；应收发票号录入时缺少连字符",
                                                 "e.g. Same sale; AR invoice "
                                                 "number keyed without hyphen"))
            go = st.form_submit_button(L("保存决定", "Save decision"), type="primary",
                                       disabled=not CAN_REVIEW)
        if not CAN_REVIEW:
            st.caption(L("确认或拒绝匹配需要复核人角色。",
                         "Confirming or rejecting a match needs the Reviewer role."))
        if once(go) and CAN_REVIEW:
            try:
                db.set_transaction_link(c, eid, cands[pick - 1], decision, why, who)
                pipeline.run_reuse_assessment(c)
                once.done(f"关联{ZH.get(decision, decision)}；已重新评估审计证据复用。请重新运行"
                          f"“10.1 审计抽样”，以更新非统计抽样的排除项。",
                          f"Link {decision.lower()}; evidence reuse re-assessed. Re-run "
                          f"'10.1 审计抽样' to refresh NSS exclusions.")
            except ValueError as e:
                st.error(str(e))
        once.said()
    if len(links):
        with st.expander(L(f"已决定的关联（{len(links)}）", f"Decided links ({len(links)})")):
            ldf = links.drop(columns=["engagement_id"])
            st.dataframe(ldf.assign(status=ldf["status"].map(tr)), width="stretch",
                         hide_index=True, column_config=col_labels(ldf.columns))
    c.close()


# ============================================================ Page 8: Summary & Export
elif page == "13":
    from workpaper import build_workpaper, engagement_summary
    st.title(page_label("13"))
    c = con()
    eid = first_engagement_id(c)
    if eid is None:
        st.warning(L("请先在“1 客户资料接收”导入审计项目。",
                     "Import an engagement on '1 客户资料接收' first."))
        st.stop()
    s = engagement_summary(c, eid)
    act = db.active_materiality(c, eid)
    if act:
        st.caption(L(f"现行重要性水平：PM {act['pm']:,.0f} - TE {act['te']:,.0f} - "
                     f"SAD {act['sad']:,.0f}",
                     f"Active materiality: PM {act['pm']:,.0f} - TE {act['te']:,.0f} - "
                     f"SAD {act['sad']:,.0f}"))
    r1 = st.columns(4)
    r1[0].metric(L("全面审计的组成部分", "Full-scope components"),
                 f"{s['full_scope_components']} / {s['components']}")
    r1[1].metric(L("需要测试的科目", "Accounts requiring testing"),
                 f"{s['accounts_requiring_testing']} / {s['accounts']}")
    r1[2].metric(L("选取的特定项目", "Target samples"), s["target_samples"])
    r1[3].metric(L("非统计抽样样本", "NSS samples"), s["nss_samples"])
    r2 = st.columns(4)
    r2[0].metric(L("证据可复用 / 部分可复用", "Evidence reusable / partial"),
                 f"{s['reusable']} / {s['partially_reusable']}")
    r2[1].metric(L("高风险提示", "High-risk alerts"), s["high_alerts"])
    r2[2].metric(L("未关闭提示", "Alerts outstanding"), s["alerts_outstanding"])
    r2[3].metric(L("已排除 / 已升级提示", "Alerts cleared / escalated"),
                 f"{s['alerts_cleared']} / {s['alerts_escalated']}")

    st.subheader(L("Excel 审计底稿", "Excel working paper"))
    st.write(L("封面（项目、重要性、关键数据、签字栏）、状态及待办事项、科目余额表数据版本、"
               "科目余额表校验结果、科目映射、集团汇总（抵销前）、重要性版本、组成部分及账户范围、"
               "样本（含底稿索引）、证据、异常提示及处理状态、交易关联、审计调整、抽样记录和复核日志。"
               "底稿不自动生成审计结论。",
               "Cover (engagement, materiality, key figures, sign-off), status and open "
               "items, trial-balance data versions, TB checks, account mappings, the "
               "pre-elimination group aggregate, materiality versions, component and "
               "account scope, samples with WP references, evidence, red flags with review "
               "status, transaction links, audit adjustments, sampling runs and the "
               "review log. No audit conclusion is generated."))
    eng = db.read_table(c, "engagements")
    fname = (f"AuditScope_WP_{eng.iloc[0]['group_name'].replace(' ', '_')}_"
             f"FY{eng.iloc[0]['financial_year']}.xlsx")

    def _paper() -> tuple[bytes, int]:
        wp = build_workpaper(c, eid, ME)
        return wp, security.workbook_rows(wp)
    pages_exports.export_box(base_ctx(), "paper", L("审计底稿（.xlsx）", "Working paper (.xlsx)"),
                             "审计底稿", fname, _paper)
    _detail_export(c, eid)
    c.close()


# ============================================================ Page 14: Administration
elif page == "14":
    st.title(page_label("14"))
    tab_eng, tab_mem, tab_users, tab_ws, tab_std, tab_log = st.tabs(
        [L("审计项目", "Engagements"), L("项目成员", "Members"), L("用户", "Users"),
         L("工作区", "Workspace"), L("准则库", "Standards registry"),
         L("访问日志", "Access log")], key="admin_tabs")
    # V5.7: an administrator manages every engagement; others see the names of their own only.
    allx = [e for e in REG.list_engagements(include_archived=True)
            if CAN_ADMIN or e["eng_key"] in MINE]
    names = {e["eng_key"]: e["name"] for e in allx}

    with tab_mem:
        pages_access.members_tab(base_ctx(), allx)

    with tab_std:
        pages_cn.standards_registry()

    with tab_eng:
        st.caption(L("每个审计项目的数据保存在独立的 SQLite 文件中，不同客户的上传资料、样本和复核记录不会混在"
                     "一起。在侧边栏切换审计项目。",
                     "Each engagement keeps its data in its own SQLite file, so "
                     "uploads, samples and reviews never mix between clients. Switch "
                     "engagement in the sidebar."))
        if allx:
            edf = pd.DataFrame(allx).drop(columns=["db_file"])
            st.dataframe(edf.assign(status=edf["status"].map(lambda s: tr(s, ENG_STATUS_ZH))),
                         width="stretch", hide_index=True, column_config=col_labels(edf.columns))
        once = Once("eng.new")
        with st.form(once.key + "_new"):
            nm = st.text_input(L("新审计项目名称", "New engagement name"),
                               placeholder=L("例如：XYZ 集团有限公司 2026 年度",
                                             "e.g. XYZ Group Ltd FY2026"))
            if once(st.form_submit_button(L("创建审计项目", "Create engagement"),
                                          type="primary")):
                try:
                    k = REG.create_engagement(nm, USER["username"])
                    once.done(f"已创建审计项目 {k}。请在侧边栏选择该项目，然后在“1 客户资料接收”导入数据。",
                              f"Created engagement {k}. Select it in the sidebar, then "
                              f"import data on '1 客户资料接收'.")
                except ValueError as e:
                    st.error(str(e))
        once.said()
        # Chosen outside the form: the new name or status changes the text in the list, and
        # the next click would then have gone to the first engagement.
        may = access.manages(REG, USER["username"])
        once = Once("eng.name")
        with st.container(border=True):
            if may:
                k = pick_record(st, L("审计项目", "Engagement"),
                                {x: n for x, n in names.items() if x in may}, "ren_key")
                with st.form(once.key + "_name", border=False):
                    new_name = st.text_input(L("新名称", "Rename to"))
                    if once(st.form_submit_button(L("重命名", "Rename"))):
                        try:
                            REG.rename_engagement(int(k), new_name, USER["username"])
                            once.done(f"已将“{names[k]}”重命名为“{new_name.strip()}”。",
                                      f"{names[k]} renamed to {new_name.strip()}.")
                        except ValueError as e:
                            st.error(str(e))
            else:
                st.caption(L("重命名需要管理员或本项目的复核人。",
                             "An Admin or a reviewer of the engagement can rename it."))
        once.said()
        if CAN_ADMIN:
            ac = st.columns([2, 1, 1])
            status_of = {e["eng_key"]: e["status"] for e in allx}
            k2 = pick_record(ac[0], L("归档 / 恢复", "Archive / restore"),
                             {x: f"{n} ({tr(status_of[x], ENG_STATUS_ZH)})"
                              for x, n in distinct(names).items()}, "arch_key")
            once = Once("eng.state")
            if once(ac[1].button(L("归档", "Archive"), key=once.key + "_off")):
                if len([e for e in allx if e["status"] == "Active"]) <= 1:
                    st.error(L("至少保留一个进行中的审计项目。",
                               "Keep at least one active engagement."))
                else:
                    REG.set_engagement_status(int(k2), "Archived", USER["username"])
                    # Without the open one another opens, and the page starts at its top again.
                    once.say(f"已归档“{names[k2]}”。", f"{names[k2]} archived.",
                             "toast" if k2 == ENG_KEY else "success")
                    once.done()
            if once(ac[2].button(L("恢复", "Restore"), key=once.key + "_on")):
                REG.set_engagement_status(int(k2), "Active", USER["username"])
                once.done(f"已恢复“{names[k2]}”。", f"{names[k2]} restored.")
            once.said()
        else:
            st.caption(L("归档审计项目需要管理员角色。", "Archiving engagements needs the Admin role."))

    with tab_users:
        if CAN_ADMIN:
            pages_access.past_note(REG, USER["username"])
        udf = pd.DataFrame(REG.list_users())
        st.dataframe(udf.assign(role=udf["role"].map(tr)) if len(udf) else udf,
                     width="stretch", hide_index=True, column_config=col_labels(udf.columns))
        st.caption(L("编制人：执行工作流程，记录测试和审计调整，将提示改为“复核中”。复核人：另可排除 / 升级提示、"
                     "决定模糊匹配、重新确定范围、编辑认定要求。管理员：另可管理用户和归档审计项目。",
                     "Preparer: run the workflow, record tests and adjustments, move "
                     "alerts to Under review. Reviewer: + clear / escalate alerts, "
                     "decide fuzzy matches, re-scope, edit assertion requirements. "
                     "Admin: + users and archiving."))
        pages_sealing.my_password(base_ctx())
        pages_lock.settings(REG, USER["username"], CAN_ADMIN)
        if not CAN_ADMIN:
            st.info(L("用户管理需要管理员角色。", "User management needs the Admin role."))
        else:
            once = Once("new_user")
            with st.form(once.key):
                uc = st.columns(4)
                nu = uc[0].text_input(L("用户名", "Username"))
                nd = uc[1].text_input(L("显示名称", "Display name"))
                nr = uc[2].selectbox(L("角色", "Role"), ROLES, format_func=tr)
                npw = uc[3].text_input(L("初始密码", "Initial password"), type="password")
                if once(st.form_submit_button(L("添加用户", "Add user"), type="primary")):
                    try:
                        REG.create_user(nu, nd, nr, npw, by=USER["username"])
                        once.done(f"已添加用户 {nu}。", f"User {nu} added.")
                    except ValueError as e:
                        st.error(L(str(e), getattr(e, "en", str(e))))
            once.said()
            users = [x["username"] for x in REG.list_users()]
            # Empty again after each user: a password left in the field was given to the next
            # one as well, whose role was all that should change.
            once = Once("edit_user")
            with st.form(once.key):
                ec = st.columns(4)
                who = ec[0].selectbox(L("用户", "User"), users)
                role = ec[1].selectbox(L("设置角色", "Set role"), ["(no change)"] + ROLES,
                                       format_func=lambda r: tr(r, {**ZH, **USER_STATUS_ZH}))
                act = ec[2].selectbox(L("状态", "Status"), ["(no change)", "Active", "Inactive"],
                                      format_func=lambda s: tr(s, USER_STATUS_ZH))
                rpw = ec[3].text_input(L("重置密码", "Reset password"), type="password")
                if once(st.form_submit_button(L("应用", "Apply"))):
                    try:
                        if rpw:
                            REG.check_password(rpw, who)       # before anything is written
                        if role != "(no change)":
                            REG.set_role(who, role, USER["username"])
                        if act != "(no change)":
                            REG.set_active(who, act == "Active", USER["username"])
                        if rpw:
                            REG.reset_password(who, rpw, USER["username"])
                        if rpw or act == "Inactive":
                            _renew_mine()        # the key they had opens the files no longer
                        once.done(f"已更新 {who}。", f"Updated {who}.")
                    except ValueError as e:
                        st.error(L(str(e), getattr(e, "en", str(e))))
            once.said()
            if sealing.is_on(REG):
                st.caption(L("项目文件已加密：重置密码会使对方原来的钥匙作废。对方登录并设置自己的密码后，由各项目的成员在"
                             "“项目成员”中重新发放。",
                             "The engagement files are encrypted: a reset makes the person's key "
                             "void. Once they have signed in and set a password of their own, a "
                             "member of each engagement hands its key out again under 'Members'."))

    with tab_ws:
        publish = Once("publish")
        publish.said()
        st.markdown(f"**{tr(WS.kind)}** - {html.escape(WS.label)}")
        st.caption(L(f"文件夹：`{WS.home}`", f"Folder: `{WS.home}`"))
        if WS.team:
            st.caption(L(f"团队文件夹中的审计项目须先签出再编辑：编辑者在本地副本上工作，其他人看到只读副本；"
                         f"“保存 / 签入”一次性写回文件，OneDrive 不会同步写了一半的数据库。闲置超过 "
                         f"{teamfolder.STALE_HOURS} 小时的签出可以被接管。",
                         "Engagements in a team folder are checked out before they are "
                         "edited: the person editing works on a local copy, everyone else "
                         "sees a read-only copy, and Save / Check in writes the file back "
                         "in one step so OneDrive never syncs a half-written database. "
                         f"A check-out idle for {teamfolder.STALE_HOURS} hours can be "
                         f"taken over."))
            pages_sealing.workspace_keys(base_ctx(), names)
            locks = [x for x in teamfolder.list_locks(WS.home) if x["eng_key"] in names]
            once = Once("release")
            st.subheader(L(f"已签出（{len(locks)}）", f"Checked out ({len(locks)})"))
            if locks:
                lk_df = pd.DataFrame(locks)
                lk_df["engagement"] = [names[k] for k in lk_df["eng_key"]]
                lk_df["idle"] = [L("闲置", "stale") if teamfolder.is_stale(x)
                                 else L("活跃", "active") for x in locks]
                st.dataframe(lk_df[["engagement", "display_name", "machine",
                                    "checked_out_at", "saved_at", "idle"]]
                             .fillna({"saved_at": "-"}),
                             hide_index=True, width="stretch",
                             column_config={"engagement": L("审计项目", "engagement"),
                                            "display_name": L("签出人", "checked out by"),
                                            "machine": L("设备", "machine"),
                                            "checked_out_at": L("签出时间", "since"),
                                            "saved_at": L("最近保存", "last saved"),
                                            "idle": L("状态", "idle")})
                if CAN_ADMIN:
                    with st.form(once.key):
                        rk = st.selectbox(L("释放签出", "Release a check-out"),
                                          [x["eng_key"] for x in locks],
                                          format_func=distinct(names).get)
                        why = st.text_input(L("原因（留痕）", "Reason (logged)"),
                                            placeholder=L("例如：笔记本电脑遗失；上次保存后的工作将被"
                                                          "丢弃",
                                                          "e.g. Laptop lost; work since "
                                                          "the last save is discarded"))
                        if once(st.form_submit_button(L("释放", "Release"))):
                            if not why.strip():
                                st.error(L("请填写原因。", "Give a reason."))
                            else:
                                teamfolder.release(WS.home, None, rk, USER["username"],
                                                   force=True)
                                REG.log(USER["username"], "check-out released",
                                        f"{rk}: {why.strip()}", eng_key=rk)
                                once.done("已释放签出。", "Check-out released.")
            else:
                st.caption(L("没有已签出的审计项目。", "Nothing is checked out."))
            once.said()
            conflicts = teamfolder.conflict_copies(WS.home)
            if conflicts:
                st.warning(L("团队文件夹中有冲突副本：请打开并比较，然后在 OneDrive 中删除不需要的"
                             "副本：  \n",
                             "Conflict copies in the team folder - open and compare them, "
                             "then delete the one you do not need in OneDrive:  \n")
                           + "  \n".join(f"`{c}`" for c in conflicts))
                pages_sealing.conflicts(base_ctx(), conflicts)
        else:
            st.caption(L("审计项目仅保存在本机。", "Engagements are stored only on this computer."))
            if WS.source == "env":
                st.caption(L("工作区由 AUDITSCOPE_HOME 指定。",
                             "The workspace is set by AUDITSCOPE_HOME."))
            elif CAN_ADMIN:
                st.subheader(L("迁移到 OneDrive 团队文件夹", "Move to a OneDrive team folder"))
                st.caption(L("将用户、角色及所有审计项目复制到 OneDrive 文件夹，并将本机切换到该文件夹；"
                             "本机原文件保留作为备份。然后在 OneDrive 中将该文件夹共享给项目组，"
                             "每位成员在登录页的“更换工作区”中选择它。",
                             "Copies the users, roles and every engagement into a OneDrive "
                             "folder and switches this computer to it; the local files stay "
                             "as a backup. Then share the folder with your team in "
                             "OneDrive - each teammate picks it under 'Change workspace' "
                             "on the sign-in page."))
                roots = workspace.onedrive_roots()
                with st.form(publish.key):
                    if roots:
                        pc = st.columns([3, 2])
                        root = pc[0].selectbox(
                            L("OneDrive 账户", "OneDrive account"), [r["path"] for r in roots],
                            format_func=lambda p: next(r["label"] for r in roots
                                                       if r["path"] == p))
                        name = pc[1].text_input(L("文件夹", "Folder"),
                                                value=workspace.DEFAULT_TEAM_FOLDER)
                        dst = os.path.join(root, name.strip()
                                           or workspace.DEFAULT_TEAM_FOLDER)
                    else:
                        dst = st.text_input(L("已同步的文件夹", "Synced folder"),
                                            placeholder=L("OneDrive 文件夹路径",
                                                          "Path to a OneDrive folder"))
                    go_pub = st.form_submit_button(L("发布到 OneDrive", "Publish to OneDrive"),
                                                   type="primary")
                if publish(go_pub):
                    try:
                        if not dst.strip():
                            raise ValueError(L("请选择文件夹", "Choose a folder"))
                        n_pub = workspace.publish(WS.home, dst.strip(), USER["username"])
                        workspace.save(dst.strip(), team=True)
                        where = workspace.describe(dst.strip())
                        publish.done(
                            f"已将 {n_pub} 个审计项目发布到 {where}。"
                            f"本机现已使用该团队文件夹；请在 OneDrive 中将其共享给项目组。",
                            f"Published {n_pub} engagement(s) to {where}. This computer now "
                            f"uses the team folder; share it with your team in OneDrive.")
                    except (ValueError, OSError) as e:
                        st.error(str(e))

    with tab_log:
        lg = access.visible(REG.access_log(limit=None), USER["username"], USER["role"], MINE)[:200]
        pages_access.log_note(USER["role"], lg)
        lg = pd.DataFrame(lg)
        if len(lg):
            lg["event"] = lg["event"].map(pages_access.event_label)
        st.dataframe(lg, width="stretch", hide_index=True,
                     column_config=col_labels(lg.columns))


# ============================================================ Page 15: Data Security (V4.5)
elif page == "15":
    st.title(page_label("15"))
    pages_security.page_security(base_ctx())


# ============================================================ Page 16: Agent Team (V5.0)
elif page == "16":
    st.title(page_label("16"))
    pages_agents.page_agents(base_ctx())
