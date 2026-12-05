"""
app.py - AuditScope Streamlit front end
=======================================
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
Run with:  streamlit run app.py      (deep link a page with ?page=ID, e.g. 10.1)
"""
from __future__ import annotations

import html
import os

import altair as alt
import pandas as pd
import streamlit as st

import db
import pages_cn
import pipeline
from pages_cn import L
from engines import (compute_materiality, add_hashes, ASSERTIONS,
                     required_assertions, reuse_summary, transaction_risk_scores,
                     alert_summary, DEFAULT_RULES, REVIEW_STATUSES, merge_reviews,
                     alerts_for_sampling, review_summary,
                     DEFAULT_FUZZY, find_candidates, compare_runs,
                     evaluate_mus, RELIABILITY_FACTORS, DEFAULT_ANOMALY)
from engines.dashboard import scoping_staleness
from engines.red_flags import RULE_META
import teamfolder
import workspace
from registry import ROLES, Registry, can
from pipeline import (account_type_map, current_requirements, first_engagement_id,
                      run_reuse_assessment)

HERE = os.path.dirname(os.path.abspath(__file__))
TPL = os.path.join(HERE, "data", "templates")

st.set_page_config(page_title="AuditScope", page_icon=":material/fact_check:",
                   layout="wide")
APP_VERSION = "4.0"

# ============================================================ Workspace + sign-in
WS = workspace.load(HERE)
REG = Registry(WS.home, team=WS.team)
if not WS.team:
    REG.migrate_legacy(os.path.join(REG.home, "auditscope.db"))   # pre-V3.7 database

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

LOGO_SVG = """<svg width="38" height="38" viewBox="0 0 38 38" aria-hidden="true">
<rect width="38" height="38" rx="9" fill="#ffffff" fill-opacity=".12"/>
<rect x=".5" y=".5" width="37" height="37" rx="8.5" fill="none" stroke="#ffffff"
 stroke-opacity=".25"/>
<path d="M11 13h11M11 18h8M11 23h6" stroke="#9cc8f5" stroke-width="2.2"
 stroke-linecap="round"/>
<path d="M19.5 24.5l3.2 3.2 6.3-7.7" fill="none" stroke="#ffffff" stroke-width="2.6"
 stroke-linecap="round" stroke-linejoin="round"/></svg>"""

BRAND_HTML = f"""
<div class="as-brand">
  <div class="as-logo">{LOGO_SVG}<span>AuditScope</span></div>
  <div class="as-hero">
    <div class="as-eyebrow">Group audit · planning to testing</div>
    <h1>Every scope, sample and alert decision - with its reason.</h1>
    <p>From materiality to evidence: component and account scoping, target and
       statistical sampling, evidence reuse across accounts and red-flag review,
       in one traceable workflow.</p>
    <div class="as-feat"><b>✓</b><span>Materiality versions and what each revision
      does to scope and sample size</span></div>
    <div class="as-feat"><b>✓</b><span>Target, NSS and MUS sampling with
      assertion-level evidence reuse</span></div>
    <div class="as-feat"><b>✓</b><span>Rule-based and ML red flags, reviewed and
      logged</span></div>
    <div class="as-feat"><b>✓</b><span>Engagement teams share a OneDrive folder,
      with check-out so no one's work is overwritten</span></div>
  </div>
  <div class="as-legal"><span>Educational prototype · simulated data only</span>
    <span>v{APP_VERSION}</span></div>
</div>
"""


def _auth_shell() -> None:
    st.markdown(AUTH_CSS + BRAND_HTML, unsafe_allow_html=True)


def _heading(kicker: str, title: str, sub: str) -> None:
    st.markdown(f"<div class='as-kicker'>{kicker}</div><div class='as-title'>{title}"
                f"</div><div class='as-sub'>{sub}</div>", unsafe_allow_html=True)


def _workspace_card(ws: workspace.Workspace) -> None:
    icon = "☁️" if ws.team else "💻"
    where = ("set by AUDITSCOPE_HOME" if ws.source == "env"
             else html.escape(ws.label))
    st.markdown(f"<div class='as-ws'><div class='as-ws-icon'>{icon}</div><div>"
                f"<div class='as-ws-k'>Workspace</div><div class='as-ws-v'>{ws.kind}"
                f"<small>{where}</small></div></div></div>", unsafe_allow_html=True)


def _workspace_picker(prefix: str) -> tuple[str, bool]:
    """Choose This computer or a OneDrive team folder. Returns (folder, team)."""
    roots = workspace.onedrive_roots()
    kinds = ["This computer", "OneDrive team folder"]
    kind = st.radio("Where should AuditScope keep its data?", kinds,
                    index=int(WS.team), key=f"{prefix}_kind",
                    captions=[f"Only on this computer - {workspace.describe(HERE, roots)}",
                              "Shared with your engagement team through OneDrive"])
    if kind == kinds[0]:
        return HERE, False
    if roots:
        rc = st.columns([3, 2])
        root = rc[0].selectbox("OneDrive account", [r["path"] for r in roots],
                               format_func=lambda p: next(r["label"] for r in roots
                                                          if r["path"] == p),
                               key=f"{prefix}_root")
        name = rc[1].text_input("Folder", value=workspace.DEFAULT_TEAM_FOLDER,
                                key=f"{prefix}_folder")
        path = os.path.join(root, name.strip() or workspace.DEFAULT_TEAM_FOLDER)
        st.caption(f"{workspace.describe(path, roots)} - created if it does not exist. "
                   f"Share this folder with your team in OneDrive.")
    else:
        path = st.text_input("Synced folder", key=f"{prefix}_path",
                             placeholder="Path to a OneDrive folder").strip()
        st.caption("No OneDrive folder found on this computer: sign in to the OneDrive "
                   "app, or enter the path of a synced folder.")
    return path, True


def _footer() -> None:
    st.markdown(f"<div class='as-foot'>AuditScope {APP_VERSION} · salted PBKDF2-SHA256 "
                f"password hashes · educational prototype</div>",
                unsafe_allow_html=True)


if not REG.has_users():
    _auth_shell()
    with st.container(key="auth_card"):
        _heading("First-time setup", "Create your workspace",
                 "Choose where the engagement data lives, then create the "
                 "administrator account. There is no default password.")
        choice = (WS.home, WS.team)
        if WS.source != "env":
            st.markdown("<div class='as-step'><span>1</span>Workspace</div>",
                        unsafe_allow_html=True)
            choice = _workspace_picker("setup")
            if choice[1] and choice[0] and workspace.has_users(choice[0]):
                st.info("Your team already uses this folder. Sign in with the account "
                        "your administrator created for you.")
                if st.button("Join this team folder", type="primary", width="stretch",
                             key="join_team"):
                    workspace.save(*choice)
                    st.rerun()
                st.stop()
            st.markdown("<div class='as-step'><span>2</span>Administrator</div>",
                        unsafe_allow_html=True)
        with st.form("setup", border=False):
            u = st.text_input("Username", placeholder="e.g. r.wang")
            dn = st.text_input("Display name", placeholder="e.g. R. Wang")
            pc = st.columns(2)
            p1 = pc[0].text_input("Password", type="password",
                                  placeholder="8+ characters")
            p2 = pc[1].text_input("Confirm password", type="password")
            go = st.form_submit_button("Create workspace", type="primary",
                                       width="stretch")
        if go:
            home, team = choice
            if p1 != p2:
                st.error("Passwords do not match.")
            elif not home:
                st.error("Choose the team folder.")
            else:
                try:
                    os.makedirs(home, exist_ok=True)
                    reg = (REG if (home, team) == (WS.home, WS.team)
                           else Registry(home, team=team))
                    reg.create_user(u, dn, "Admin", p1)
                    if WS.source != "env":
                        workspace.save(home, team)
                    st.session_state["user"] = reg.authenticate(u, p1)
                    st.rerun()
                except (ValueError, OSError, TimeoutError) as e:
                    st.error(str(e))
    _footer()
    st.stop()

if not st.session_state.get("user"):
    _auth_shell()
    with st.container(key="auth_card"):
        _heading("AuditScope", "Sign in", "Welcome back. Sign in with your AuditScope "
                                          "account.")
        with st.form("login", border=False):
            u = st.text_input("Username", placeholder="e.g. r.wang")
            pw = st.text_input("Password", type="password",
                               placeholder="Your password")
            go = st.form_submit_button("Sign in", type="primary", width="stretch")
        if go:
            user = REG.authenticate(u, pw)
            if user:
                st.session_state["user"] = user
                st.rerun()
            st.error("Unknown user, wrong password or inactive account.")
        _workspace_card(WS)
        if WS.source != "env":
            with st.expander("Change workspace"):
                home, team = _workspace_picker("signin")
                if team and home and not workspace.has_users(home):
                    st.caption("No AuditScope workspace in this folder yet: you will "
                               "create its administrator next. To move this computer's "
                               "engagements there, sign in here and use "
                               "'14 系统管理' instead.")
                if st.button("Use this workspace", disabled=not home or (
                        os.path.realpath(home) == os.path.realpath(WS.home)
                        and team == WS.team)):
                    os.makedirs(home, exist_ok=True)
                    workspace.save(home, team)
                    st.rerun()
        st.markdown("<div class='as-help'>Forgot your password? Ask an administrator to "
                    "reset it on '14 系统管理 Administration'.</div>",
                    unsafe_allow_html=True)
    _footer()
    st.stop()

USER = st.session_state["user"]
ME = USER["display_name"]
CAN_REVIEW = can(USER["role"], "review")
CAN_ADMIN = can(USER["role"], "admin")


def con():
    return db.connect(DB_PATH)


# ============================================================ Sidebar
st.sidebar.markdown(
    "<div style='display:flex;align-items:center;gap:10px;margin:0 0 4px'>"
    + LOGO_SVG.replace('fill="#ffffff" fill-opacity=".12"', 'fill="#1f4e79"')
    .replace('stroke="#ffffff"\n stroke-opacity=".25"', 'stroke="none"')
    + "<span style='font-size:1.45rem;font-weight:700;color:#0a2140'>AuditScope</span>"
    "</div>", unsafe_allow_html=True)
if "lang" not in st.session_state:
    st.session_state["lang"] = "zh"
st.sidebar.segmented_control("语言 / Language", ["zh", "en"], key="lang",
                             format_func={"zh": "中文", "en": "English"}.get,
                             label_visibility="collapsed")
st.sidebar.caption(L("集团审计辅助系统（中国注册会计师审计准则）",
                     "Group audit support under the PRC auditing standards"))


def _check_in(key: int, release: bool = True, quiet: bool = False) -> None:
    """Team folder: save a checked-out engagement back (and release it)."""
    try:
        r = teamfolder.save(WS.home, WS.cache, key, REG.engagement_path(key),
                            USER["username"], release=release)
    except teamfolder.ConflictError as e:
        st.session_state["flash_team"] = ("error", str(e))
        return
    except ValueError:
        return                                   # not checked out here
    if release:
        st.session_state.setdefault("team_view", set()).add(key)
    st.session_state["team_rerun"] = True
    if not quiet:
        what = "Saved to the team folder" if r["saved"] else "No changes to save"
        st.session_state["flash_team"] = (
            "success", what + ("; checked in - others can edit it now." if release
                               else "; still checked out to you."))


def _check_out(key: int, take_over: bool = False) -> None:
    st.session_state.setdefault("team_view", set()).discard(key)
    st.session_state["take_over"] = take_over
    st.session_state["team_rerun"] = True


def _sign_out() -> None:
    if WS.team and st.session_state.get("_last_eng") is not None:
        _check_in(st.session_state["_last_eng"], quiet=True)
    REG.log(USER["username"], "sign-out")
    for k in list(st.session_state):
        del st.session_state[k]


sc = st.sidebar.columns([3, 2])
sc[0].markdown(f"**{ME}**  \n{USER['role']}")
sc[1].button(L("退出", "Sign out"), on_click=_sign_out)

ENGS = REG.list_engagements()
if not ENGS:
    REG.create_engagement("New engagement", USER["username"])
    ENGS = REG.list_engagements()
_keys = [e["eng_key"] for e in ENGS]
_names = {e["eng_key"]: e["name"] for e in ENGS}
if st.session_state.get("eng_key") not in _keys:
    st.session_state["eng_key"] = _keys[0]
ENG_KEY = st.sidebar.selectbox(L("审计项目", "Engagement"), _keys, format_func=_names.get,
                               key="eng_key")
if st.session_state.get("_last_eng") != ENG_KEY:
    for k in ("rescope", "flash", "flash_link", "flash_scope", "flash_mat",
              "cmp_a", "cmp_b"):
        st.session_state.pop(k, None)          # results belong to one engagement
    prev = st.session_state.get("_last_eng")
    if WS.team and prev is not None and prev in _keys:
        _check_in(prev, quiet=True)            # leaving it: save and release
    st.session_state["_last_eng"] = ENG_KEY
SHARED_DB = REG.engagement_path(ENG_KEY)
TEAM = None
if WS.team:
    if ENG_KEY in st.session_state.get("team_view", set()):
        lk = teamfolder.read_lock(WS.home, ENG_KEY)
        TEAM = {"mode": "readonly", "lock": lk, "resumed": False,
                "path": teamfolder.snapshot(WS.cache, ENG_KEY, SHARED_DB)}
    else:
        TEAM = teamfolder.open_engagement(
            WS.home, WS.cache, ENG_KEY, SHARED_DB, USER["username"], ME,
            take_over=st.session_state.pop("take_over", False))
    DB_PATH = TEAM["path"]
else:
    DB_PATH = SHARED_DB
db.init_db(DB_PATH)



@st.fragment(run_every="4s")
def _team_status() -> None:
    """Sidebar check-out status; refreshes on its own so it never lags an action."""
    if st.session_state.pop("team_rerun", False):
        st.rerun()                               # mode changed: rerun the whole page
    lk = teamfolder.read_lock(WS.home, ENG_KEY)
    if TEAM["mode"] == "edit" and teamfolder.is_mine(lk, USER["username"]):
        dirty = teamfolder.has_unsaved_changes(WS.cache, ENG_KEY, lk)
        st.markdown(f"✏️ **Checked out to you**  \n:gray[since "
                    f"{lk['checked_out_at'][5:16]} - "
                    f"{'unsaved changes' if dirty else 'all changes saved'}]")
        tc = st.columns(2)
        tc[0].button("Save", on_click=_check_in, args=(ENG_KEY, False), width="stretch",
                     help="Write your changes to the team folder and keep editing")
        tc[1].button("Check in", on_click=_check_in, args=(ENG_KEY,), width="stretch",
                     help="Save to the team folder and release the engagement")
    elif lk and not teamfolder.is_mine(lk, USER["username"]):
        st.markdown(f"🔒 **Read-only** - {html.escape(lk['display_name'])} is editing"
                    f"  \n:gray[on {lk['machine']} since {lk['checked_out_at'][5:16]}]")
        if teamfolder.is_stale(lk):
            st.button(f"Take over (idle > {teamfolder.STALE_HOURS} h)",
                      on_click=_check_out, args=(ENG_KEY, True), width="stretch")
    else:
        st.markdown("📖 **Viewing the team copy**  \n:gray[checked in - nobody is "
                    "editing it]")
        st.button("Check out to edit", on_click=_check_out, args=(ENG_KEY,),
                  type="primary", width="stretch")
    st.caption(f"☁️ {html.escape(WS.label)}")


if WS.team:
    with st.sidebar:
        _team_status()

PAGE_NAMES = {   # id: (中文, English) - modules not built yet are not listed
    "0": ("项目概览", "Dashboard"), "1": ("客户资料接收", "Client Data Intake"),
    "2": ("数据校验及科目映射", "Data Validation & Mapping"),
    "3": ("集团财务数据", "Group Financial Data"), "5": ("重要性水平", "Materiality"),
    "7": ("集团审计范围", "Group Scoping"), "9": ("明细数据接收", "Detailed Data Intake"),
    "10.1": ("审计抽样", "Sampling"), "10.2": ("异常交易提示", "Red-Flag Alerts"),
    "10.3": ("模糊匹配", "Fuzzy Matching"), "11": ("审计证据及复用", "Evidence & Reuse"),
    "13": ("审计底稿及导出", "Working Papers & Export"), "14": ("系统管理", "Administration")}
PAGES = list(PAGE_NAMES)
PLANNED = {"4": ("初步分析程序", "Preliminary analytics"),
           "6": ("重大错报风险评估", "Risk assessment"),
           "8": ("客户资料清单", "PBC requests"), "12": ("审计错报管理", "Misstatements")}


def page_label(pid: str) -> str:
    return f"{pid} {L(*PAGE_NAMES[pid])}"


if st.session_state.get("nav") not in PAGES:          # first run: honour ?page=ID
    st.session_state["nav"] = str(st.query_params.get("page", "0"))
    if st.session_state["nav"] not in PAGES:
        st.session_state["nav"] = "0"
page = st.sidebar.radio(L("功能模块", "Modules"), PAGES, key="nav", format_func=page_label)


def go_to(pid: str) -> None:
    """Button callback: switch the sidebar navigation to another module."""
    st.session_state["nav"] = pid


st.sidebar.caption(L("规划中（尚未提供）：", "Planned, not built yet: ")
                   + "、".join(f"{k} {L(*v)}" for k, v in PLANNED.items()))
st.sidebar.divider()
st.sidebar.caption(L("教学原型 · 模拟数据 · 不含客户保密信息或事务所专有方法",
                     "Educational prototype - simulated data - no client-confidential "
                     "information or proprietary firm methodology"))

if st.session_state.get("flash_team"):
    kind, msg = st.session_state.pop("flash_team")
    (st.success if kind == "success" else st.error)(msg)
if WS.team and TEAM["mode"] == "readonly":
    lk = TEAM["lock"]
    st.info(f"📖 Read-only copy of the team folder - "
            + (f"{lk['display_name']} has this engagement checked out on "
               f"{lk['machine']}. " if lk else "it is checked in. ")
            + "Changes made here are not saved; "
            + ("check it out in the sidebar to edit." if not lk else
               "ask them to check it in, then reopen it."))


# ============================================================ Page 0: Dashboard
RAMP = ["#0e3d7e", "#257de0", "#84b9f3"]        # done -> in progress -> not started
STATUS_ICON = {"Done": "🟢", "In progress": "🟡", "Not started": "⚪",
               "Needs attention": "🔴"}
PRIORITY_BADGE = {"High": ":red-badge[High]", "Medium": ":orange-badge[Medium]",
                  "Low": ":gray-badge[Low]"}


@st.cache_data(show_spinner=False)
def _portfolio(entries: tuple) -> list[dict]:
    """entries: ((registry row items, db path, file mtime), ...) - mtime keys the cache."""
    return pipeline.portfolio([(dict(e), path) for e, path, _ in entries])


def _open_engagement(key: int) -> None:
    st.session_state["eng_key"] = key


if page == "0":
    st.title(page_label("0"))
    tab_eng, tab_all = st.tabs([L("本项目", "This engagement"),
                                L("全部项目", "All engagements")])

    with tab_eng:
        c = con()
        dash = pipeline.dashboard(c)
        pages_cn.intake_panel(c)
        c.close()
        e, act, cnt, pos = (dash["engagement"], dash["materiality"], dash["counts"],
                            dash["position"])
        if e:
            st.caption(f"**{e['group_name']}** - FY{e['financial_year']} - "
                       f"{e['currency']}" + (f" - active materiality: PM {act['pm']:,.0f}, "
                                             f"TE {act['te']:,.0f}, SAD {act['sad']:,.0f}"
                                             if act else ""))
        else:
            st.info(L("该项目尚无数据。请从“1 客户资料接收”开始：录入项目信息、上传客户资料，"
                      "或在“资料接收”中一键导入华辰科技集团演示数据。",
                      "This engagement has no data yet. Start on '1 Client Data Intake': "
                      "enter the engagement, upload client files, or import the 华辰 demo "
                      "in one click under 'Files received'."))
        items = dash["open_items"]
        n_high = sum(i["priority"] == "High" for i in items)
        m = st.columns(5)
        m[0].metric("Overall progress", f"{dash['progress']:.0%}")
        m[1].metric("Samples covered", f"{cnt['covered']} / {cnt['samples']}",
                    help="Tested, or fully covered by reusable evidence")
        m[2].metric("Red flags closed", f"{cnt['alerts_closed']} / {cnt['alerts']}",
                    help="Cleared or escalated by a reviewer")
        m[3].metric("High-priority open items", n_high)
        m[4].metric("Misstatements vs PM",
                    f"{pos['share_of_pm']:.0%}" if pos["share_of_pm"] is not None else "-",
                    help="Net P&L effect of audit adjustments plus MUS projected "
                         "misstatement, as a share of planning materiality")
        st.progress(dash["progress"])

        st.subheader("Workflow")
        sdf = pd.DataFrame(dash["stages"])
        sdf["status"] = [f"{STATUS_ICON[s]} {s}" for s in sdf["status"]]
        sdf["progress"] = sdf["progress"] * 100
        st.dataframe(
            sdf[["stage", "status", "progress", "detail", "page"]],
            hide_index=True, width="stretch",
            column_config={
                "progress": st.column_config.ProgressColumn(
                    "progress", min_value=0, max_value=100, format="%.0f%%"),
                "detail": st.column_config.TextColumn("detail", width="large"),
                "page": st.column_config.TextColumn("module", width="small")})

        st.subheader(f"Open items ({len(items)})")
        if not items:
            st.success("No open items - every stage is complete.")
        for i, it in enumerate(items):
            row = st.columns([8, 1], vertical_alignment="center")
            row[0].markdown(f"{PRIORITY_BADGE[it['priority']]} **{it['area']}** - "
                            f"{it['item']}")
            row[1].button(page_label(str(it["page"])), key=f"open_item_{i}",
                          on_click=go_to, args=(str(it["page"]),), width="stretch")

        st.subheader("Coverage")
        g1, g2 = st.columns(2, gap="large")
        with g1:
            st.markdown("**Group revenue by component and scope**")
            sc = pd.DataFrame(dash["scope_coverage"])
            if sc.empty or (sc["scope_decision"] == "Not scoped").all():
                st.info("Run '7 集团审计范围' to see scope coverage.")
            else:
                order = {"Full Scope": 0, "Specific Scope": 1, "Analytical Review": 2}
                dom = sorted(sc["scope_decision"].unique(),
                             key=lambda d: (order.get(d, 9), d))
                rng = (RAMP + ["#c8ced6"] * len(dom))[:len(dom)]
                st.altair_chart(
                    alt.Chart(sc).mark_bar(cornerRadiusEnd=4).encode(
                        x=alt.X("share:Q", title="share of group revenue",
                                axis=alt.Axis(format="%", grid=True)),
                        y=alt.Y("entity_name:N", sort="-x", title=None,
                                axis=alt.Axis(labelLimit=220)),
                        color=alt.Color("scope_decision:N", title=None,
                                        scale=alt.Scale(domain=dom, range=rng),
                                        legend=alt.Legend(orient="top", columns=2)),
                        tooltip=[alt.Tooltip("entity_name:N", title="component"),
                                 alt.Tooltip("scope_decision:N", title="scope"),
                                 alt.Tooltip("revenue:Q", format=",.0f"),
                                 alt.Tooltip("share:Q", format=".1%")],
                    ).properties(height=alt.Step(30)),
                    width="stretch")
                tested = sc[sc["scope_decision"].isin(["Full Scope", "Specific Scope"])]
                st.caption(f"Full and specific scope cover {tested['share'].sum():.0%} "
                           f"of group revenue.")
        with g2:
            st.markdown("**Testing progress by account**")
            cov = pd.DataFrame(dash["account_coverage"])
            cov = cov[cov["samples"] > 0] if len(cov) else cov
            if cov.empty:
                st.info("Run '10.1 审计抽样' to see testing progress.")
            else:
                cats = ["Covered", "In progress", "Not started"]
                long = cov.melt(id_vars=["label", "account_name", "coverage", "samples"],
                                value_vars=cats, var_name="status", value_name="n")
                long["stack"] = long["status"].map(cats.index)
                st.altair_chart(
                    alt.Chart(long[long["n"] > 0]).mark_bar(stroke="white",
                                                            strokeWidth=2).encode(
                        x=alt.X("n:Q", stack="zero", title="samples",
                                axis=alt.Axis(tickMinStep=1)),
                        y=alt.Y("label:N", sort=list(cov["label"]), title=None),
                        color=alt.Color("status:N", title=None,
                                        scale=alt.Scale(domain=cats, range=RAMP),
                                        legend=alt.Legend(orient="top")),
                        order=alt.Order("stack:Q"),
                        tooltip=[alt.Tooltip("label:N", title="account"),
                                 alt.Tooltip("account_name:N", title="name"),
                                 alt.Tooltip("status:N"),
                                 alt.Tooltip("n:Q", title="samples"),
                                 alt.Tooltip("coverage:Q", format=".0%",
                                             title="value sampled")],
                    ).properties(height=alt.Step(24)),
                    width="stretch")
                pop_amt = cov["population_amount"].sum()
                st.caption(f"Samples cover {cov['sampled_amount'].sum() / pop_amt:.0%} of "
                           f"the value of the sampled populations."
                           if pop_amt else "")

        st.subheader("Red flags and misstatements")
        g3, g4 = st.columns(2, gap="large")
        with g3:
            st.markdown("**Red-flag review by alert type**")
            am = pd.DataFrame(dash["alert_matrix"])
            if am.empty:
                st.info("No red-flag alerts yet ('10.2 异常交易提示').")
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
                type_order = list(groups.sum(axis=1).sort_values(ascending=False).index)
                st.altair_chart(
                    alt.Chart(long[long["n"] > 0]).mark_bar(stroke="white",
                                                            strokeWidth=2).encode(
                        x=alt.X("n:Q", stack="zero", title="alerts",
                                axis=alt.Axis(tickMinStep=1)),
                        y=alt.Y("alert_type:N", sort=type_order, title=None,
                                axis=alt.Axis(labelLimit=260, labelOverlap=False)),
                        color=alt.Color("status:N", title=None,
                                        scale=alt.Scale(domain=states, range=RAMP),
                                        legend=alt.Legend(orient="top")),
                        order=alt.Order("stack:Q"),
                        tooltip=[alt.Tooltip("alert_type:N", title="alert type"),
                                 alt.Tooltip("status:N"),
                                 alt.Tooltip("n:Q", title="alerts"),
                                 alt.Tooltip("Cleared:Q"), alt.Tooltip("Escalated:Q")],
                    ).properties(height=alt.Step(24)),
                    width="stretch")
                st.caption("Closed = cleared with a rationale or escalated by a reviewer.")
        with g4:
            st.markdown("**Misstatements against materiality**")
            if not act:
                st.info("Set materiality on '5 重要性水平' first.")
            else:
                bars = pd.DataFrame([
                    {"measure": "Audit adjustments (net P&L)",
                     "amount": abs(pos["adjustments_pbt"])},
                    {"measure": "MUS projected misstatement",
                     "amount": pos["mus_projected"]},
                    {"measure": "Accumulated total", "amount": pos["total"]}])
                levels = pd.DataFrame([{"level": f"{k.upper()} {pos[k]:,.0f}",
                                        "amount": pos[k]} for k in ("sad", "te", "pm")])
                top = max(pos["pm"], pos["total"]) * 1.3      # room for the PM label
                x = alt.X("amount:Q", title=f"amount ({e['currency'] if e else ''})",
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
                        tooltip=[alt.Tooltip("measure:N"),
                                 alt.Tooltip("amount:Q", format=",.0f")]),
                    base.mark_text(align="left", dx=4, color="#555555").encode(
                        text=alt.Text("amount:Q", format=",.0f"),
                        opacity=alt.condition("datum.amount > 0", alt.value(1),
                                              alt.value(0))),
                    alt.Chart(levels).mark_rule(color="#666666", strokeDash=[4, 3],
                                                strokeWidth=1.5).encode(
                        x=x, tooltip=[alt.Tooltip("level:N", title="threshold")]),
                    *labels,
                ).properties(height=alt.Step(44))
                st.altair_chart(chart, width="stretch")
                st.caption(f"{pos['adjustment_lines']} adjustment line(s) recorded; MUS "
                           f"projections count once an account's audited amounts are "
                           f"entered. Dashed lines: SAD, TE and PM.")

        st.subheader("Recent activity")
        if dash["activity"]:
            st.dataframe(pd.DataFrame(dash["activity"]).rename(
                columns={"at": "when (UTC)"}), hide_index=True, width="stretch")
        else:
            st.caption("Nothing recorded yet.")

    with tab_all:
        show_arch = st.checkbox("Include archived engagements")
        engs = REG.list_engagements(include_archived=show_arch)
        entries = []
        for eng in engs:
            path = REG.engagement_path(eng["eng_key"])
            if WS.team:                        # read local copies, never the team file
                path = (DB_PATH if eng["eng_key"] == ENG_KEY else
                        teamfolder.snapshot(WS.cache, eng["eng_key"], path))
            mtime = os.path.getmtime(path) if os.path.exists(path) else None
            entries.append((tuple(eng.items()), path, mtime))
        pf = pd.DataFrame(_portfolio(tuple(entries)))
        st.caption(f"{len(pf)} engagement(s). Each engagement keeps its own database; "
                   f"figures refresh when it changes.")
        if len(pf):
            pf["progress"] = pf["progress"].fillna(0) * 100
            if "last_activity" in pf:
                pf["last_activity"] = pf["last_activity"].fillna("-")
            pf["testing"] = pf.get("testing", pd.Series(0, index=pf.index)).fillna(0) * 100
            pf["stage"] = [f"{STATUS_ICON.get(s, '⚪')} {cur}" for s, cur in
                           zip(pf.get("stage_status", pd.Series(index=pf.index)),
                               pf["current_stage"])]
            cols = (["engagement"] + (["status"] if show_arch else [])
                    + ["progress", "stage", "high_items", "open_items", "testing",
                       "alerts_open", "last_activity"])
            st.dataframe(
                pf[[k for k in cols if k in pf.columns]], hide_index=True, width="stretch",
                column_config={
                    "progress": st.column_config.ProgressColumn(
                        "progress", min_value=0, max_value=100, format="%.0f%%"),
                    "testing": st.column_config.ProgressColumn(
                        "samples covered", min_value=0, max_value=100, format="%.0f%%"),
                    "stage": "current stage", "high_items": "high items",
                    "open_items": "open items", "alerts_open": "alerts open",
                    "last_activity": "last activity (UTC)"})
            active = [r for r in _portfolio(tuple(entries)) if r.get("status") == "Active"]
            if len(active) > 1:
                oc = st.columns([3, 1], vertical_alignment="bottom")
                pick = oc[0].selectbox("Engagement", [r["eng_key"] for r in active],
                                       format_func=lambda k: next(
                                           r["engagement"] for r in active
                                           if r["eng_key"] == k),
                                       key="portfolio_pick")
                oc[1].button("Open on the dashboard", on_click=_open_engagement,
                             args=(pick,), disabled=pick == ENG_KEY, width="stretch")

# ============================================================ Pages 1-3 (pages_cn.py)
elif page in ("1", "2", "3"):
    ctx = {"con": con, "me": ME, "can_review": CAN_REVIEW, "go_to": go_to}
    {"1": pages_cn.page_intake, "2": pages_cn.page_validation,
     "3": pages_cn.page_group}[page](ctx)


# ============================================================ Page 9: Detailed data
elif page == "9":
    st.title(page_label("9"))
    st.write(L("明细数据（序时账 / 交易明细）供审计抽样、异常交易提示和模糊匹配使用。客户的科目余额表、"
               "集团架构等请在“1 客户资料接收”导入，不再需要上传 engagements.csv、"
               "materiality_inputs.csv 或 evidence_tests.csv。",
               "Transaction detail feeds sampling, red flags and fuzzy matching. Trial "
               "balances and the group structure are received on page 1; the "
               "engagements / materiality / evidence CSV templates are no longer needed."))
    st.info(L("尚未完成（P1）：按客户原始序时账导入、映射到科目余额表的科目及报表项目，并与发生额勾稽（X-02）。"
              "目前交易明细仍通过下方旧版模板导入，只适用于旧版模板数据。",
              "Not built yet (P1): importing the client's own journal, mapping it to the "
              "trial balance and reconciling it to movements (X-02). Transactions still "
              "come through the legacy templates below."))
    st.markdown(L("**旧版 CSV 模板导入（兼容）**", "**Legacy CSV template import**"))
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
        f_mat = st.file_uploader("materiality_inputs.csv (optional)", type="csv", key="mat")
    f_txn = st.file_uploader("transactions.csv (optional, needed for sampling)",
                             type="csv", key="txn")
    f_ev = st.file_uploader("evidence_tests.csv (optional, prior test evidence)",
                            type="csv", key="ev")

    use_tpl = st.checkbox("Use the built-in sample template (ABC Holdings FY2026)", value=False)

    if st.button("Build the full demo in one click (sample data, every step)",
                 width="stretch"):
        s = pipeline.build_demo(DB_PATH)
        st.success(f"Demo ready: {s['transactions']} transactions, {s['alerts']} "
                   f"red-flag alerts, {s['samples']} samples across "
                   f"{s['testable_accounts']} testable accounts. Open '0 项目概览' "
                   f"for the open items, or browse pages 2-8.")

    if st.button("Import / Re-import", type="primary", width="stretch"):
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
            st.error("engagements / components / accounts are required "
                     "(or tick the sample template).")
        else:
            n = pipeline.import_data(DB_PATH, {
                "engagements": eng, "components": comp, "accounts": acc,
                "materiality": mat, "transactions": txn, "evidence": ev})
            st.success("Imported: " + " - ".join(f"{k.replace('_', ' ')} {v}"
                                                  for k, v in n.items()))
            st.info("Next, open '5 重要性水平' to confirm PM/TE/SAD, then '7 集团审计范围'.")

    st.divider()
    c = con()
    for t, label in [("engagements", "Engagements"), ("components", "Components"),
                     ("accounts", "Accounts")]:
        df = db.read_table(c, t)
        if len(df):
            st.markdown(f"**Loaded - {label} ({len(df)})**")
            st.dataframe(df, width="stretch", hide_index=True)
    c.close()


# ============================================================ Page 5: Materiality
elif page == "5":
    st.title(page_label("5"))
    st.caption(L("财务报表整体重要性、实际执行的重要性、明显微小错报临界值（第1221号）",
                 "Overall materiality (PM), performance materiality (TE), clearly trivial (SAD)"))
    c = con()
    eid = first_engagement_id(c)
    if eid is None:
        st.warning("Please import an engagement on '1 客户资料接收' first.")
        st.stop()

    def _fmt(kind: str, v) -> str:
        if v is None:
            return "-"
        fmt = {"amount": ",.0f", "pct": ".1%", "factor": ".2f"}.get(kind)
        return format(v, fmt) if fmt else str(v)

    def _fmt_change(kind: str, v) -> str:
        if v is None or kind == "text":
            return ""
        if abs(v) < 1e-9:
            return "-"
        if kind == "pct":
            return f"{v * 100:+.1f} pts"
        return format(v, {"amount": "+,.0f", "factor": "+.2f"}[kind])

    def render_compare(a: dict, b: dict, la: str, lb: str) -> None:
        """Side-by-side comparison and the impact on scope and samples."""
        try:
            imp = pipeline.materiality_impact(c, eid, a, b)
        except ValueError as err:
            st.error(f"Cannot estimate the impact: {err}")
            return
        rows = [{"": r["label"], la: _fmt(r["kind"], r["a"]), lb: _fmt(r["kind"], r["b"]),
                 "change": (("changed" if r["a"] != r["b"] else "-") if r["kind"] == "text"
                            else _fmt_change(r["kind"], r["change"])),
                 "change %": (f"{r['change_pct']:+.1%}" if r["change_pct"] else "")}
                for r in imp["comparison"]]
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        pm = next(r for r in imp["comparison"] if r["field"] == "pm")
        moved = [d for d in imp["drivers"] if abs(d["effect"]) >= 0.5]
        if a.get("benchmark_type") != b.get("benchmark_type"):
            st.caption(f"Benchmark changed from {a.get('benchmark_type')} to "
                       f"{b.get('benchmark_type')}.")
        if moved:
            st.caption(f"PM {pm['change']:+,.0f}"
                       + (f" ({pm['change_pct']:+.1%})" if pm["change_pct"] else "")
                       + " - driven by " + ", ".join(f"{d['driver'].lower()} "
                                                     f"{d['effect']:+,.0f}" for d in moved)
                       + ".")
        ta, tb = imp["totals"]["a"], imp["totals"]["b"]
        method = imp["sampling"].get("method", "NSS")
        mc = st.columns(4)
        for col, label, k in ((mc[0], "Accounts to test", "accounts_to_test"),
                              (mc[1], "Target items", "target"),
                              (mc[2], f"{method} items", "other"),
                              (mc[3], "Total samples", "samples")):
            col.metric(label, tb.get(k, 0), delta=tb.get(k, 0) - ta.get(k, 0),
                       delta_color="off", help=f"{lb}; the change is against {la}")
        desc = (f"NSS {imp['sampling'].get('nss_sample_size', 5)} per account"
                if method == "NSS" else
                f"MUS at {imp['sampling'].get('mus_confidence', 95)}% confidence")
        st.caption(f"Recomputed on today's population, red flags and evidence with the "
                   f"last sampling run's settings ({desc}); nothing is saved.")
        if imp["scope_changes"]:
            st.markdown(f"**Account scope changes ({len(imp['scope_changes'])})**")
            st.dataframe(pd.DataFrame(imp["scope_changes"]).rename(
                columns={"a": la, "b": lb, "reason_b": f"reason under {lb}"}),
                hide_index=True, width="stretch")
        else:
            st.caption("No account-scope decision changes between the two.")
        if imp["accounts"]:
            with st.expander("Samples by account"):
                adf = pd.DataFrame(imp["accounts"])
                adf["change"] = (adf["target_b"] + adf["other_b"]
                                 - adf["target_a"] - adf["other_a"])
                st.dataframe(adf[["entity_id", "account_code", "account_name",
                                  "target_a", "other_a", "target_b", "other_b", "change"]]
                             .rename(columns={"target_a": f"target {la}",
                                              "other_a": f"{method} {la}",
                                              "target_b": f"target {lb}",
                                              "other_b": f"{method} {lb}"}),
                             hide_index=True, width="stretch")

    flash = st.session_state.pop("flash_mat", None)
    if flash:
        st.success(flash["msg"])
        if flash["changes"]:
            st.dataframe(pd.DataFrame(flash["changes"])[["level", "item", "before",
                                                         "after", "reason"]],
                         hide_index=True, width="stretch")
        if flash["resample"]:
            fc = st.columns([4, 1], vertical_alignment="center")
            fc[0].warning("TE or scope changed: re-run sampling so the samples follow "
                          "the active version.")
            fc[1].button(L("前往 10.1 审计抽样", "Go to 10.1 Sampling"), on_click=go_to,
                         args=("10.1",),
                         width="stretch")

    act = db.active_materiality(c, eid)
    vers = db.read_materiality_versions(c, eid)
    vno = dict(zip(vers["version_id"], vers["version_no"]))
    if act:
        st.subheader(f"Active materiality - v{vno.get(act['version_id'], '?')}")
        m1, m2, m3 = st.columns(3)
        m1.metric("PM", f"{act['pm']:,.0f}")
        m2.metric("TE (performance)", f"{act['te']:,.0f}")
        m3.metric("SAD (clearly trivial)", f"{act['sad']:,.0f}")
        st.caption(f"Benchmark {act['benchmark_type']} {act['benchmark_amount']:,.0f} x "
                   f"{act['percentage']:.1%} x adjustment {act['adjustment_factor']} - "
                   f"revision: {act['reason_for_revision']}"
                   + (f" - {L('基准来源', 'source')}: {act['benchmark_source']}"
                      if act.get("benchmark_source") else ""))

    pick = pages_cn.benchmark_box(c, eid)
    st.subheader(L("新增 / 修订版本", "Add / revise a version"))
    base = act or {"benchmark_type": "PBT", "benchmark_amount": 4000000.0,
                   "percentage": 0.05, "adjustment_factor": 1.0, "te_percentage": 0.65,
                   "sad_percentage": 0.05}
    if pick:
        base = dict(base, benchmark_type=pick["benchmark_type"],
                    benchmark_amount=pick["benchmark_amount"])
        st.caption(L("已填入候选基准：", "Benchmark filled from: ") + pick["benchmark_source"])
    benchmarks = ["PBT", "Revenue", "Assets", "Equity", "Expenses", "Other"]
    with st.form("mat"):
        if act:
            st.caption(f"Starts from the active version v{vno.get(act['version_id'])}; "
                       f"change what you are revising.")
        cc = st.columns(3)
        btype = cc[0].selectbox("Benchmark", benchmarks,
                                index=benchmarks.index(base["benchmark_type"])
                                if base["benchmark_type"] in benchmarks else 0)
        amount = cc[1].number_input("Benchmark amount",
                                    value=float(base["benchmark_amount"]), step=100000.0)
        pct = cc[2].number_input("Percentage %", value=float(base["percentage"]) * 100,
                                 step=0.5) / 100
        cc2 = st.columns(3)
        adj = cc2[0].number_input("Adjustment factor",
                                  value=float(base["adjustment_factor"]), step=0.05)
        te_pct = cc2[1].number_input("TE % (of PM)",
                                     value=float(base["te_percentage"]) * 100,
                                     step=5.0) / 100
        sad_pct = cc2[2].number_input("SAD % (of PM)",
                                      value=float(base["sad_percentage"]) * 100,
                                      step=1.0) / 100
        st.caption(L("百分比、实际执行的重要性比例、明显微小错报比例均为可修改的示例参数，由审计人员根据职业判断"
                     "确定，不是审计准则规定的数值。",
                     "Percentages are editable example parameters set by the auditor's "
                     "judgement, not values prescribed by the standards."))
        reason = st.text_input("Reason for revision",
                               "" if act else "V1 Initial planning",
                               placeholder="e.g. Forecast PBT updated to management "
                                           "accounts at 30 Sep")
        do_rescope = st.checkbox("Re-run scoping on the new version (logged)", value=True)
        fb = st.columns([1, 1, 3])
        preview = fb[0].form_submit_button("Preview impact", width="stretch")
        ok = fb[1].form_submit_button("Save as active version", type="primary",
                                      width="stretch")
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
                raise ValueError("give a reason for the revision")
        except ValueError as e:
            st.error(f"Invalid input: {e}")
            st.stop()
        if preview:
            if act:
                n_act = vno.get(act["version_id"])
                st.markdown(f"**Preview: proposal vs active v{n_act}**")
                render_compare(act, proposal, f"v{vno.get(act['version_id'])}", "proposal")
            else:
                st.info(f"First version: PM {proposal['pm']:,.0f}, "
                        f"TE {proposal['te']:,.0f}, SAD {proposal['sad']:,.0f}. "
                        f"Nothing to compare yet.")
        if ok:
            res = pipeline.save_materiality(c, eid, inputs, by=ME, rescope=do_rescope)
            n_new = len(vers) + 1
            st.session_state["flash_mat"] = {
                "msg": f"Saved v{n_new} (PM {res['new']['pm']:,.0f}) as the active version"
                       + (f"; scoping re-run - {len(res['changes'])} decision(s) changed."
                          if res["rescoped"] else "."),
                "changes": res["changes"], "resample": res["resample_recommended"]}
            for k in ("cmp_a", "cmp_b", "cn_bench"):  # defaults follow the new active
                st.session_state.pop(k, None)
            st.rerun()

    if len(vers):
        st.subheader(f"Version history ({len(vers)})")
        hv = vers.copy()
        hv["version"] = [f"v{n}" for n in hv["version_no"]]
        hv["status"] = ["● Active" if x == 1 else "" for x in hv["is_active"]]
        hv["created_by"] = hv["created_by"].fillna("-")
        for col in ("percentage", "te_percentage", "sad_percentage"):
            hv[col] = hv[col] * 100
        pct_col = lambda t: st.column_config.NumberColumn(t, format="%.1f%%")  # noqa: E731
        st.dataframe(
            hv[["version", "status", "created_at", "created_by", "benchmark_type",
                "benchmark_amount", "percentage", "adjustment_factor", "te_percentage",
                "sad_percentage", "pm", "te", "sad", "reason_for_revision"]],
            hide_index=True, width="stretch",
            column_config={"percentage": pct_col("%"), "te_percentage": pct_col("TE %"),
                           "sad_percentage": pct_col("SAD %"),
                           "benchmark_amount": st.column_config.NumberColumn(
                               "benchmark amount", format="localized"),
                           "pm": st.column_config.NumberColumn("PM", format="localized"),
                           "te": st.column_config.NumberColumn("TE", format="localized"),
                           "sad": st.column_config.NumberColumn("SAD", format="localized"),
                           "adjustment_factor": st.column_config.NumberColumn(
                               "adj.", format="%.2f"),
                           "benchmark_type": "basis", "created_at": "created",
                           "created_by": "by", "reason_for_revision": "reason"})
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
                tooltip=[alt.Tooltip("version:N"), alt.Tooltip("measure:N"),
                         alt.Tooltip("amount:Q", format=",.0f")])
            ends = alt.Chart(long[long["version"] == order[-1]]).mark_text(
                align="left", dx=8, color="#555555").encode(
                x=enc_x, y="amount:Q", text="measure:N")
            st.altair_chart((lines + ends).properties(height=230), width="stretch")

    if len(vers) >= 2:
        st.subheader("Compare versions")
        ids = list(vers["version_id"])
        rows_by_id = {int(r["version_id"]): r for r in vers.to_dict("records")}
        def _short(text, n=60):
            text = str(text or "")
            return text if len(text) <= n else text[:n - 1].rstrip() + "…"

        label = {int(r["version_id"]): f"v{r['version_no']} - "
                 f"{_short(r['reason_for_revision'])}"
                 + (" (active)" if r["is_active"] == 1 else "")
                 for r in vers.to_dict("records")}
        act_i = ids.index(act["version_id"]) if act else len(ids) - 1
        cc = st.columns(2)
        va = cc[0].selectbox("Version A", ids, index=max(act_i - 1, 0) if act_i else 1,
                             format_func=lambda v: label[int(v)], key="cmp_a")
        vb = cc[1].selectbox("Version B", ids, index=act_i,
                             format_func=lambda v: label[int(v)], key="cmp_b")
        if va == vb:
            st.info("Pick two different versions.")
        else:
            render_compare(rows_by_id[int(va)], rows_by_id[int(vb)],
                           f"v{vno[va]}", f"v{vno[vb]}")

        st.subheader("Change the active version")
        if not CAN_REVIEW:
            st.caption("Changing the active version needs the Reviewer role.")
        else:
            others = [v for v in ids if not act or v != act["version_id"]]
            with st.form("activate"):
                ac = st.columns([1, 2])
                pick = ac[0].selectbox("Version to activate", others,
                                       format_func=lambda v: label[int(v)])
                why = ac[1].text_input("Reason (required, logged)",
                                       placeholder="e.g. Revised forecast withdrawn; "
                                                   "back to the planning benchmark")
                re_scope = st.checkbox("Re-run scoping on this version (logged)",
                                       value=True)
                go_act = st.form_submit_button("Activate version", type="primary")
            if go_act:
                try:
                    res = pipeline.activate_materiality(c, eid, int(pick), ME, why,
                                                        re_scope)
                except ValueError as e:
                    st.error(str(e))
                else:
                    st.session_state["flash_mat"] = {
                        "msg": f"v{vno[pick]} is now active (PM {res['new']['pm']:,.0f})"
                               + (f"; scoping re-run - {len(res['changes'])} decision(s) "
                                  f"changed." if res["rescoped"] else "."),
                        "changes": res["changes"],
                        "resample": res["resample_recommended"]}
                    for k in ("cmp_a", "cmp_b"):
                        st.session_state.pop(k, None)
                    st.rerun()
    c.close()


# ============================================================ Page 7: Group scoping
elif page == "7":
    st.title(page_label("7"))
    st.info(L("现有组成部分范围建议按收入/利润占比 15% / 5% 划分完全范围、特定范围和分析性程序，这些阈值是"
              "示例参数，不是第1401号准则的规定。重要组成部分的认定（财务重大性或可能存在特别风险）由集团项目组"
              "在“1 客户资料接收 → 集团架构”中记录；按第1401号重构范围确定逻辑列入 P1。",
              "The 15% / 5% thresholds are example parameters, not CSA 1401 requirements. "
              "Significant components are recorded by the group team on page 1; "
              "rebuilding scoping around CSA 1401 is planned for P1."))
    c = con()
    eid = first_engagement_id(c)
    if eid is None:
        st.warning("Please import an engagement on '1 客户资料接收' first.")
        st.stop()
    act = db.active_materiality(c, eid)
    if not act:
        st.warning("Please compute and save an active version on '5 重要性水平' first.")
        st.stop()

    te, sad = act["te"], act["sad"]
    vers = db.read_materiality_versions(c, eid)
    vno = dict(zip(vers["version_id"], vers["version_no"]))
    st.caption(f"Using active materiality v{vno.get(act['version_id'], '?')}: "
               f"TE {te:,.0f} - SAD {sad:,.0f}")

    if st.button("Run scoping engines", type="primary"):
        pipeline.run_scoping(c, te, sad, by=ME)
        st.success("Scoping complete and written back to the database.")
    runs = db.read_scoping_runs(c, eid)
    stale = scoping_staleness({"scoping_runs": runs.to_dict("records"), "materiality": act,
                               "materiality_versions": vers.to_dict("records")})
    if stale:
        st.warning(f"{stale}. Run the scoping engines again, or change the active "
                   f"version on '5 重要性水平'.")
    if len(runs):
        with st.expander(f"Scoping run history ({len(runs)})"):
            hist = runs.copy()
            hist["materiality"] = [f"v{vno[v]}" if v in vno else "TE entered by hand"
                                   for v in hist["materiality_version_id"]]
            st.dataframe(hist[["run_id", "run_at", "run_by", "materiality", "te", "sad",
                               "full_scope_components", "accounts_to_test", "note"]]
                         .fillna({"run_by": "-", "note": ""}),
                         hide_index=True, width="stretch",
                         column_config={
                             "te": st.column_config.NumberColumn("TE", format="localized"),
                             "sad": st.column_config.NumberColumn("SAD",
                                                                  format="localized"),
                             "full_scope_components": "full-scope components",
                             "accounts_to_test": "accounts to test"})

    if st.session_state.get("flash_scope"):
        st.success(st.session_state.pop("flash_scope"))
    adj_comp, adj_acc = pipeline.adjusted_figures(c, eid)
    has_adj = any(r["adjustment_total"] for r in adj_acc) or \
        any(r["pbt_adjustment"] or r["revenue_adjustment"] for r in adj_comp)

    comp = db.read_table(c, "components")
    if len(comp) and comp["scope_decision"].notna().any():
        st.subheader("Component scope")
        n_full = (comp["scope_decision"] == "Full Scope").sum()
        st.caption(f"Full-scope components: {n_full} / {len(comp)}"
                   + (" - figures after audit adjustments" if has_adj else ""))
        view = pd.DataFrame(adj_comp)[["entity_id", "revenue", "pbt",
                                       "pbt_adjustment"]].merge(
            comp.drop(columns=["revenue", "pbt"]), on="entity_id")
        cols = ["entity_name", "revenue", "pbt"] + (["pbt_adjustment"] if has_adj else []) \
            + ["risk_rating", "contribution_pct", "scope_decision", "scope_reason"]
        st.dataframe(view[cols], width="stretch", hide_index=True)

    acc = db.read_table(c, "accounts")
    if len(acc) and acc["testing_type"].notna().any():
        st.subheader("Account scope")
        n_test = (acc["testing_required"] == 1).sum()
        st.caption(f"Accounts requiring testing: {n_test} / {len(acc)}")
        view = pd.DataFrame(adj_acc)[["account_id", "balance", "adjustment_total"]].merge(
            acc.drop(columns=["balance"]), on="account_id")
        cols = ["entity_id", "account_name", "account_type", "balance"] + \
            (["adjustment_total"] if has_adj else []) + \
            ["risk_rating", "testing_required", "testing_type", "testing_reason"]
        st.dataframe(view[cols], width="stretch", hide_index=True)

    # ---------------------------------------------------------- audit adjustments
    st.subheader("Audit adjustments & re-scope")
    st.caption("Record adjustments (both sides of a journal as two lines), then "
               "re-scope: the materiality benchmark moves by the P&L effect, a new "
               "active materiality version is saved, scoping re-runs on adjusted "
               "figures, and every changed decision is listed and logged.")
    adj = db.read_adjustments(c, eid)
    if len(adj):
        st.dataframe(adj[["adjustment_id", "entity_id", "account_code", "account_type",
                          "amount", "description", "posted_by", "posted_at",
                          "applied_in_version"]], width="stretch", hide_index=True)
    ac = st.columns(3)
    if ac[0].button("Load sample adjustments (AJE-01, AJE-02)"):
        rows = pd.read_csv(os.path.join(TPL, "audit_adjustments.csv")).to_dict("records")
        for r in rows:
            r["posted_by"] = ME
        db.add_adjustments(c, eid, rows)
        st.session_state["flash_scope"] = f"Loaded {len(rows)} sample adjustment lines."
        st.rerun()
    pending = adj[adj["applied_in_version"].isna()] if len(adj) else adj
    if len(pending):
        del_id = ac[1].selectbox("Pending line", list(pending["adjustment_id"]),
                                 label_visibility="collapsed")
        if ac[1].button("Delete pending line"):
            db.delete_adjustment(c, eid, int(del_id))
            st.rerun()
    with st.expander("Add an adjustment line"):
        with st.form("adj"):
            fc = st.columns(4)
            ent = fc[0].selectbox("Entity", list(comp["entity_id"]),
                                  format_func=lambda e: f"{e} - "
                                  f"{comp.set_index('entity_id').loc[e, 'entity_name']}")
            code = fc[1].text_input("Account code", "REV4000")
            atype = fc[2].selectbox("Account type", ["Revenue", "Expense", "Asset",
                                                      "Liability"])
            amt = fc[3].number_input("Amount (+ increases the account)", value=0.0,
                                     step=10000.0)
            desc = st.text_input("Description", "AJE-")
            if st.form_submit_button("Add line"):
                if not amt:
                    st.error("Amount cannot be zero.")
                else:
                    db.add_adjustments(c, eid, [{
                        "entity_id": int(ent), "account_code": code.strip(),
                        "account_type": atype, "amount": amt, "description": desc,
                        "posted_by": ME}])
                    st.session_state["flash_scope"] = "Adjustment line added."
                    st.rerun()
    if len(adj) and not CAN_REVIEW:
        st.info("Re-scoping changes materiality and scope - it needs the Reviewer "
                "or Admin role.")
    if len(adj) and CAN_REVIEW and st.button("Re-scope after adjustments",
                                             type="primary"):
        r = pipeline.run_rescope(c, eid, by=ME)
        st.session_state["rescope"] = r
        st.rerun()
    r = st.session_state.get("rescope")
    if r:
        o, n = r["old"], r["new"]
        mc = st.columns(4)
        mc[0].metric("Benchmark change", f"{r['benchmark_delta']:+,.0f}")
        mc[1].metric("PM", f"{n['pm']:,.0f}", f"{n['pm'] - o['pm']:+,.0f}")
        mc[2].metric("TE", f"{n['te']:,.0f}", f"{n['te'] - o['te']:+,.0f}")
        mc[3].metric("Decisions changed", len(r["changes"]))
        if r["changes"]:
            st.dataframe(pd.DataFrame(r["changes"]), width="stretch", hide_index=True)
        if r["resample_recommended"]:
            st.warning("Materiality or scope changed - re-run '10.1 审计抽样' and "
                       "compare the runs in the sampling history.")
    c.close()


# ============================================================ Page 4: Sampling
elif page == "10.1":
    st.title(page_label("10.1"))
    c = con()
    eid = first_engagement_id(c)
    if eid is None:
        st.warning("Please import an engagement on '1 客户资料接收' first.")
        st.stop()
    act = db.active_materiality(c, eid)
    if not act:
        st.warning("Please set an active materiality version on '5 重要性水平' first.")
        st.stop()
    txns = db.read_table(c, "transactions")
    if txns.empty:
        st.warning("No transactions loaded. Upload transactions.csv on page 1 "
                   "(or re-import using the sample template).")
        st.stop()
    accts = db.read_table(c, "accounts")
    if accts["testing_required"].isna().all():
        st.warning("Run '7 集团审计范围' first so we know which accounts to sample.")
        st.stop()

    te = act["te"]
    method = st.radio("Method for the non-target remainder",
                      ["NSS", "MUS"], horizontal=True,
                      format_func=lambda m: {"NSS": "Non-statistical (NSS)",
                                             "MUS": "Monetary unit sampling (MUS)"}[m])
    cc = st.columns(3)
    rf_thr = cc[0].number_input("Red-flag score that forces a target selection",
                                value=70, min_value=0, max_value=100, step=5)
    nss_n, mus_conf, mus_em = 5, 95, 0.0
    if method == "NSS":
        nss_n = cc[1].number_input("NSS sample size per account", value=5,
                                   min_value=1, step=1)
    else:
        mus_conf = cc[1].selectbox("Confidence", sorted(RELIABILITY_FACTORS), index=2,
                                   format_func=lambda x: f"{x}%")
        mus_em = cc[2].number_input("Expected misstatement", value=0.0, min_value=0.0,
                                    step=1000.0)
    rf_scores = transaction_risk_scores(alerts_for_sampling(
        db.read_alerts(c, eid), db.read_alert_reviews(c, eid)))
    st.caption(f"Target rule: amount >= TE {te:,.0f}, round amounts, month/year-end, "
               f"or red-flag score >= {rf_thr}. "
               + (f"NSS: {nss_n} random items from the remainder." if method == "NSS"
                  else f"MUS on the remainder: n = BV x RF / (TE - EM x EF) at "
                       f"{mus_conf}% confidence, systematic selection every J = BV/n."))
    if not rf_scores:
        st.info("No red-flag alerts yet - run '10.2 异常交易提示' first to pull "
                "high-risk transactions into the target sample.")
    else:
        n_hi = sum(v["score"] >= rf_thr for v in rf_scores.values())
        st.caption(f"{len(rf_scores)} flagged transactions, {n_hi} at or above the "
                   f"threshold.")

    run_note = st.text_input("Run note (kept in the sampling history)",
                             placeholder="e.g. Re-run after clearing red flags")
    if st.button("Run sampling", type="primary"):
        try:
            n, n_acc = pipeline.run_sampling(
                c, eid, te, int(nss_n), float(rf_thr), run_by=ME,
                note=run_note or None,
                method=method, mus_confidence=int(mus_conf),
                mus_expected_misstatement=float(mus_em))
        except ValueError as e:
            st.error(str(e))
            st.stop()
        st.success(f"Generated {n} samples across {n_acc} testable accounts "
                   f"(reuse status assessed against recorded evidence).")

    samples = db.read_table(c, "samples")
    if len(samples):
        t_cnt = (samples["sample_type"] == "Target").sum()
        n_cnt = (samples["sample_type"] == "NSS").sum()
        u_cnt = (samples["sample_type"] == "MUS").sum()
        uniq = samples["transaction_hash"].nunique()
        m1, m2, m3 = st.columns(3)
        m1.metric("Target samples", int(t_cnt))
        m2.metric("MUS samples" if u_cnt else "NSS samples", int(u_cnt or n_cnt))
        m3.metric("Unique transactions", int(uniq))
        st.dataframe(samples[["entity_id", "account_code", "transaction_hash",
                              "sample_type", "selection_reason", "testing_status",
                              "reuse_status"]],
                     width="stretch", hide_index=True)

    # ---------------------------------------------------------- MUS evaluation
    plans = db.read_mus_plans(c, eid)
    plans = plans[plans["sample_size"] > 0] if len(plans) else plans
    if len(plans) and len(samples) and (samples["sample_type"] == "MUS").any():
        st.subheader("MUS plan & evaluation")
        st.dataframe(plans[["entity_id", "account_code", "book_value", "confidence",
                            "expected_misstatement", "sample_size", "interval",
                            "random_start", "items_selected"]],
                     width="stretch", hide_index=True)
        keys = [f"{r.entity_id} / {r.account_code}" for r in plans.itertuples()]
        pick = st.selectbox("Evaluate account", keys)
        plan = plans.iloc[keys.index(pick)]
        ms = samples[(samples["sample_type"] == "MUS")
                     & (samples["entity_id"] == plan["entity_id"])
                     & (samples["account_code"] == plan["account_code"])].copy()
        ms["audited_amount"] = ms["audited_amount"].fillna(ms["book_amount"])
        st.caption("Enter the audited amount for each MUS item (defaults to book, "
                   "i.e. no misstatement), then evaluate.")
        edited = st.data_editor(
            ms[["sample_id", "transaction_hash", "selection_reason", "book_amount",
                "audited_amount"]],
            disabled=["sample_id", "transaction_hash", "selection_reason",
                      "book_amount"],
            hide_index=True, width="stretch", key=f"mus_{pick}")
        if st.button("Save audited amounts & evaluate"):
            db.set_audited_amounts(c, [(r.sample_id, float(r.audited_amount))
                                       for r in edited.itertuples()])
        res = evaluate_mus(edited.to_dict("records"), float(plan["interval"]),
                           float(plan["te"]), int(plan["confidence"]))
        em = st.columns(5)
        em[0].metric("Errors", res["errors"])
        em[1].metric("Projected", f"{res['projected_misstatement']:,.0f}")
        em[2].metric("Basic precision", f"{res['basic_precision']:,.0f}")
        em[3].metric("Upper limit (UML)", f"{res['upper_misstatement_limit']:,.0f}")
        em[4].metric("TE", f"{res['te']:,.0f}")
        (st.success if res["conclusion"].startswith("Accept") else st.error)(
            res["conclusion"] + (f" (incremental allowance "
                                 f"{res['incremental_allowance']:,.0f}; top-stratum "
                                 f"misstatement {res['top_stratum_misstatement']:,.0f})"))

    # ---------------------------------------------------------- history
    runs = db.read_sampling_runs(c, eid)
    if len(runs):
        st.subheader(f"Sampling history ({len(runs)} runs)")
        st.dataframe(runs[["run_id", "run_at", "run_by", "method", "te", "n_samples",
                           "n_target", "n_other", "params", "note"]],
                     width="stretch", hide_index=True)
        if len(runs) >= 2:
            ids = list(runs["run_id"])
            hc = st.columns(2)
            old_id = hc[0].selectbox("Compare older run", ids, index=1)
            new_id = hc[1].selectbox("with newer run", ids, index=0)
            diff = compare_runs(db.read_run_samples(c, int(old_id)),
                                db.read_run_samples(c, int(new_id)))
            dm = st.columns(4)
            dm[0].metric("Added", len(diff["added"]))
            dm[1].metric("Removed", len(diff["removed"]))
            dm[2].metric("Re-classified", len(diff["changed"]))
            dm[3].metric("Unchanged", diff["unchanged"])
            cols = ["entity_id", "account_code", "transaction_hash", "sample_type",
                    "selection_reason"]
            for label, rows in (("Added", diff["added"]), ("Removed", diff["removed"])):
                if rows:
                    st.markdown(f"**{label}**")
                    st.dataframe(pd.DataFrame(rows)[cols], width="stretch",
                                 hide_index=True)
            if diff["changed"]:
                st.markdown("**Re-classified**")
                st.dataframe(pd.DataFrame(diff["changed"]), width="stretch",
                             hide_index=True)
    c.close()


# ============================================================ Page 11: Evidence
elif page == "11":
    st.title(page_label("11"))
    st.caption("A transaction already tested under another account is not simply "
               "skipped: the assertions already covered are compared with the "
               "assertions this account requires -> Reusable / Partially reusable / "
               "Not reusable.")
    c = con()
    samples = db.read_table(c, "samples")
    if samples.empty:
        st.warning("Generate samples on '10.1 审计抽样' first.")
        st.stop()
    atypes = account_type_map(c)
    reqs = current_requirements(c)

    tab_dash, tab_rec, tab_req = st.tabs(
        ["Reuse dashboard", "Record a test", "Assertion requirements"])

    # ---------------------------------------------------------- record a test
    with tab_rec:
        labels = {int(r.sample_id): f"{r.account_code} / entity {r.entity_id} / "
                  f"{r.transaction_hash} ({r.sample_type}, {r.reuse_status})"
                  for r in samples.itertuples()}
        pick = st.selectbox("Sample", list(labels), format_func=labels.get)
        srow = samples.set_index("sample_id").loc[pick]
        atype = atypes.get((int(srow["entity_id"]), str(srow["account_code"])), "")
        req = required_assertions(atype, reqs)
        st.caption(f"Account type: {atype or 'unknown'} - required assertions: "
                   f"{', '.join(req) or 'none defined'}")
        todo = [a for a in str(srow.get("assertions_to_perform") or "").split(", ") if a]
        with st.form("ev"):
            chosen = st.multiselect("Assertions tested", ASSERTIONS,
                                    default=todo or req)
            cc = st.columns(3)
            etype = cc[0].text_input("Evidence type", "Invoice")
            eref = cc[1].text_input("Working-paper reference", "WP-")
            result = cc[2].selectbox("Result", ["Pass", "Exception"])
            cc2 = st.columns(3)
            prep = cc2[0].text_input("Prepared by", ME)
            rev = cc2[1].text_input("Reviewed by", "")
            tdate = cc2[2].date_input("Test date")
            ok = st.form_submit_button("Record test", type="primary")
        if ok:
            if not chosen:
                st.error("Select at least one assertion.")
            else:
                db.record_evidence_tests(c, [{
                    "transaction_hash": srow["transaction_hash"],
                    "tested_account": str(srow["account_code"]), "assertion": a,
                    "evidence_type": etype, "evidence_reference": eref,
                    "test_result": result, "prepared_by": prep, "reviewed_by": rev,
                    "test_date": str(tdate)} for a in chosen])
                run_reuse_assessment(c)
                st.success(f"Recorded {len(chosen)} assertion test(s); reuse "
                           f"status re-assessed for every sample.")
        ev = db.read_table(c, "evidence_tests")
        if len(ev):
            st.markdown(f"**Evidence log ({len(ev)} rows)**")
            st.dataframe(ev.drop(columns=["test_id"]), width="stretch",
                         hide_index=True)

    # ---------------------------------------------------------- requirements
    with tab_req:
        st.write("Which assertions each account type must cover. Edit and save to "
                 "change how reuse is assessed.")
        rq = db.read_table(c, "assertion_requirements")
        edited = st.data_editor(rq[["account_type", "assertion", "is_required"]],
                                num_rows="dynamic", width="stretch",
                                hide_index=True, key="req_editor")
        if not CAN_REVIEW:
            st.caption("Changing assertion requirements needs the Reviewer role.")
        if CAN_REVIEW and st.button("Save requirements"):
            c.execute("DELETE FROM assertion_requirements")
            c.executemany("INSERT INTO assertion_requirements (account_type, "
                          "assertion, is_required) VALUES (?,?,?)",
                          [(r["account_type"], r["assertion"], int(r["is_required"] or 0))
                           for r in edited.dropna(subset=["account_type", "assertion"])
                           .to_dict("records")])
            c.commit()
            run_reuse_assessment(c)
            st.success("Saved; samples re-assessed.")

    # ---------------------------------------------------------- dashboard
    with tab_dash:
        minutes = st.number_input("Minutes per fresh sample test", value=15,
                                  min_value=1, step=5)
        if st.button("Re-assess reuse"):
            run_reuse_assessment(c)
        samples = db.read_table(c, "samples")
        summ = reuse_summary(samples.to_dict("records"), atypes, reqs,
                             minutes_per_sample=minutes)
        m = st.columns(5)
        m[0].metric("Reusable", summ["reusable"])
        m[1].metric("Partially reusable", summ["partially_reusable"])
        m[2].metric("Not reusable", summ["not_reusable"])
        m[3].metric("Duplicate samples avoided", summ["duplicate_samples_avoided"])
        m[4].metric("Estimated time saved", f"{summ['estimated_hours_saved']:.2f} h")
        st.caption(f"{summ['equivalent_samples_saved']} equivalent samples x "
                   f"{minutes} min = {summ['estimated_minutes_saved']:,.0f} min. "
                   f"Partial reuse counts the share of required assertions covered.")

        tstat = samples["testing_status"].fillna("Not tested").value_counts()
        st.caption("Testing status: " + " - ".join(f"{k} {v}" for k, v in tstat.items()))

        flagged = samples[samples["reuse_status"].isin(
            ["Reusable", "Partially reusable", "Not reusable"])]
        show = ["entity_id", "account_code", "transaction_hash", "sample_type",
                "testing_status", "reuse_status", "assertions_reused",
                "assertions_to_perform", "reuse_reason"]
        if len(flagged):
            st.subheader("Samples with prior evidence under another account")
            st.dataframe(flagged[show], width="stretch", hide_index=True)
        else:
            st.info("No sample has prior evidence under another account yet. Record "
                    "a test, then select the same transaction under another account.")
        with st.expander(f"All samples ({len(samples)})"):
            st.dataframe(samples[show], width="stretch", hide_index=True)
    c.close()


# ============================================================ Page 6: Red-Flag Alerts
elif page == "10.2":
    st.title(page_label("10.2"))
    st.caption("Rule-based analytics over audit-trail references and transaction "
               "patterns, plus an optional ML model that ranks how unusual each "
               "transaction is. Transactions with a high red-flag score are pulled "
               "into the target sample on '10.1 审计抽样'.")
    c = con()
    eid = first_engagement_id(c)
    txns = db.read_table(c, "transactions")
    if eid is None or txns.empty:
        st.warning("Import an engagement with transactions on '1 客户资料接收' first.")
        st.stop()

    with st.expander("Rule thresholds", expanded=False):
        cc = st.columns(3)
        rules = {
            "same_amount_min_count": cc[0].number_input(
                "Same counterparty + amount: min repeats", 2, 20,
                DEFAULT_RULES["same_amount_min_count"]),
            "missing_contract_min_amount": cc[1].number_input(
                "Missing contract: min amount", 0, 10_000_000,
                DEFAULT_RULES["missing_contract_min_amount"], step=10000),
            "period_end_days": cc[2].number_input(
                "Period-end window (days)", 1, 31, DEFAULT_RULES["period_end_days"]),
        }
        cc2 = st.columns(3)
        rules["period_end_share"] = cc2[0].slider(
            "Period-end revenue share", 0.05, 1.0, DEFAULT_RULES["period_end_share"])
        rules["concentration_share"] = cc2[1].slider(
            "Counterparty concentration share", 0.1, 1.0,
            DEFAULT_RULES["concentration_share"])
        rules["financial_year_end"] = cc2[2].text_input(
            "Financial year end (MM-DD)", DEFAULT_RULES["financial_year_end"])

    mlc = st.columns([3, 3, 2])
    use_ml = mlc[0].checkbox("Add ML anomaly detection (Isolation Forest)", value=True,
                             help="Unsupervised model over amount, timing, round "
                                  "amounts, counterparty frequency and missing "
                                  "references. The most unusual transactions become "
                                  "ML_ANOMALY alerts.")
    top_share = mlc[1].slider("Share of transactions the model flags", 0.01, 0.20,
                              DEFAULT_ANOMALY["top_share"], step=0.01,
                              disabled=not use_ml)
    if st.button("Run red-flag detection", type="primary"):
        n = pipeline.run_red_flags(c, eid, rules,
                                   ml={"top_share": top_share} if use_ml else None)
        n_ml = sum(a["alert_type"] == "ML_ANOMALY" for a in db.read_alerts(c, eid))
        st.success(f"{n} alerts generated ({n_ml} from the ML model). Re-run "
                   f"'10.1 审计抽样' to pull high-score transactions into the target "
                   f"sample.")

    alerts = db.read_alerts(c, eid)
    if not alerts:
        st.info("No alerts yet - click 'Run red-flag detection'.")
        st.stop()

    if st.session_state.get("flash"):
        st.success(st.session_state.pop("flash"))
    reviews = db.read_alert_reviews(c, eid)
    alerts = merge_reviews(alerts, reviews)
    summ = alert_summary(alerts)
    rsum = review_summary(alerts, reviews)
    m = st.columns(6)
    m[0].metric("Alerts", summ["total"])
    m[1].metric("High", summ["by_severity"]["High"])
    m[2].metric("Medium", summ["by_severity"]["Medium"])
    m[3].metric("Outstanding", rsum["Outstanding"])
    m[4].metric("Cleared", rsum["Cleared"])
    m[5].metric("Escalated", rsum["Escalated"])

    adf = pd.DataFrame(alerts)
    by_type = (adf["alert_type"].str.replace("_", " ").str.capitalize()
               .value_counts().rename_axis("alert type").reset_index(name="alerts"))
    st.altair_chart(
        alt.Chart(by_type).mark_bar().encode(
            x=alt.X("alerts:Q", axis=alt.Axis(tickMinStep=1, title="alerts")),
            y=alt.Y("alert type:N", sort="-x", title=None,
                    axis=alt.Axis(labelLimit=260)),
            tooltip=["alert type", "alerts"]).properties(height=240),
        width="stretch")

    f1, f2, f3 = st.columns(3)
    sev = f1.multiselect("Severity", ["High", "Medium", "Low"],
                         default=["High", "Medium", "Low"])
    types = f2.multiselect("Alert type", sorted(set(RULE_META) | {"ML_ANOMALY"}),
                           default=[])
    stat = f3.multiselect("Review status", REVIEW_STATUSES, default=[])
    view = adf[adf["severity"].isin(sev)]
    if types:
        view = view[view["alert_type"].isin(types)]
    if stat:
        view = view[view["review_status"].isin(stat)]
    st.dataframe(view[["review_status", "severity", "alert_score", "alert_type",
                       "entity_id", "transaction_hash", "description",
                       "recommended_action", "review_note", "reviewed_by"]],
                 width="stretch", hide_index=True)

    # ---------------------------------------------------------- review workflow
    st.subheader("Review an alert")
    st.caption("Cleared alerts stop forcing transactions into the target sample "
               "(re-run '10.1 审计抽样'); Escalated ones keep doing so. Clearing or "
               "escalating needs a rationale and a reviewer; every change is logged.")
    labels = {a["alert_key"]: f"[{a['review_status']}] {a['severity']} "
                               f"{a['alert_type']} - {a['description'][:90]}"
              for a in alerts}
    with st.form("review"):
        key = st.selectbox("Alert", list(labels), format_func=labels.get)
        rc = st.columns([1, 1, 2])
        allowed = REVIEW_STATUSES if CAN_REVIEW else ["Open", "Under review"]
        new_status = rc[0].selectbox("New status", allowed,
                                     index=2 if CAN_REVIEW else 1)
        rc[1].text_input("Reviewer", ME, disabled=True)
        reviewer = ME
        note = rc[2].text_input("Rationale",
                                placeholder="e.g. Vouched to credit note CN-104; "
                                            "not a duplicate billing")
        submitted = st.form_submit_button("Save review", type="primary")
    if not CAN_REVIEW:
        st.caption("Your role (Preparer) can move alerts to Under review; clearing "
                   "and escalating need a Reviewer.")
    if submitted:
        try:
            db.set_alert_review(c, eid, key, new_status, note, reviewer)
            st.session_state["flash"] = f"Alert set to {new_status}."
            st.rerun()
        except ValueError as e:
            st.error(str(e))
    log = db.read_review_log(c, eid)
    if len(log):
        with st.expander(f"Review log ({len(log)} changes)"):
            st.dataframe(log, width="stretch", hide_index=True)

    # ---------------------------------------------------------- sampling linkage
    st.subheader("Red flag -> target sample linkage")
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
    st.caption("Cleared alerts are excluded. in_target_sample reflects the last "
               "'10.1 审计抽样' run; a transaction outside every testable account "
               "cannot enter a sample even with a high score.")
    if len(link):
        st.dataframe(link, width="stretch", hide_index=True)

    # ---------------------------------------------------------- ML ranking
    ml = db.read_anomaly_scores(c, eid)
    if len(ml):
        st.subheader("ML anomaly ranking")
        st.caption("An Isolation Forest isolates each transaction with random splits; "
                   "the fewer splits it takes, the more unusual the transaction "
                   "(score 100 = most unusual in this population). Only larger-than-"
                   "usual amounts count. The model ranks, it does not judge: an "
                   "ML_ANOMALY alert is a question for the reviewer, cleared or "
                   "escalated like any other alert.")
        rule_types = {}
        for a in alerts:
            if a["alert_type"] != "ML_ANOMALY" and isinstance(a.get("transaction_hash"), str):
                rule_types.setdefault(a["transaction_hash"], set()).add(a["alert_type"])
        ml["caught_by_rules"] = ml["transaction_hash"].map(
            lambda h: ", ".join(sorted(rule_types.get(h, []))) or "-")
        mm = st.columns(4)
        mm[0].metric("Transactions scored", len(ml))
        mm[1].metric("Flagged by the model", int(ml["flagged"].sum()))
        mm[2].metric("Flagged and missed by every rule",
                     int(((ml["flagged"] == 1) & (ml["caught_by_rules"] == "-")).sum()))
        mm[3].metric("Top-10 also caught by rules",
                     f"{int((ml.head(10)['caught_by_rules'] != '-').sum())} / "
                     f"{min(10, len(ml))}")
        top = ml.head(15).copy()
        top["status"] = top["flagged"].map({1: "Flagged", 0: "Not flagged"})
        st.altair_chart(
            alt.Chart(top).mark_bar().encode(
                x=alt.X("anomaly_score:Q", scale=alt.Scale(domain=[0, 100]),
                        title="anomaly score"),
                y=alt.Y("document_number:N", sort="-x", title=None,
                        axis=alt.Axis(labelOverlap=False)),
                color=alt.Color("status:N", title=None,
                                scale=alt.Scale(domain=["Flagged", "Not flagged"],
                                                range=["#1f4e79", "#b8c4d0"])),
                tooltip=["document_number", "anomaly_score", "factors",
                         "caught_by_rules"]).properties(height=24 * len(top)),
            width="stretch")
        st.dataframe(top[["rank", "anomaly_score", "status", "document_number",
                          "entity_id", "account_code", "amount", "factors",
                          "caught_by_rules"]], width="stretch", hide_index=True)
        st.caption(f"Model: {ml.iloc[0]['model']}; scored {ml.iloc[0]['scored_at']}.")
    c.close()


# ============================================================ Page 7: Fuzzy Matching
elif page == "10.3":
    st.title(page_label("10.3"))
    st.caption("Exact hashes miss the same transaction when one posting is keyed "
               "differently (INV-1902 vs INV1902, a day apart). Candidates share the "
               "entity and counterparty, have amounts within tolerance and dates in "
               "a window, and are scored on reference similarity and date closeness. "
               "Confirm a match to let evidence reuse treat the two as one.")
    c = con()
    eid = first_engagement_id(c)
    txns = db.read_table(c, "transactions")
    if eid is None or txns.empty:
        st.warning("Import an engagement with transactions on '1 客户资料接收' first.")
        st.stop()
    if st.session_state.get("flash_link"):
        st.success(st.session_state.pop("flash_link"))

    pc = st.columns(4)
    cfg = {"max_days": pc[0].number_input("Date window (days)", 0, 30,
                                          DEFAULT_FUZZY["max_days"]),
           "amount_abs_tol": pc[1].number_input("Amount tolerance (abs)", 0.0, 1e6,
                                                DEFAULT_FUZZY["amount_abs_tol"]),
           "amount_rel_tol": pc[2].number_input("Amount tolerance (%)", 0.0, 10.0,
                                                DEFAULT_FUZZY["amount_rel_tol"] * 100) / 100,
           "min_score": pc[3].slider("Minimum score", 50, 100, DEFAULT_FUZZY["min_score"])}
    cands = find_candidates(txns.to_dict("records"), cfg)
    links = db.read_transaction_links(c, eid)
    decided = {(r.hash_a, r.hash_b): r.status for r in links.itertuples()}
    for x in cands:
        x["status"] = decided.get((x["hash_a"], x["hash_b"]), "Candidate")

    m = st.columns(3)
    m[0].metric("Candidates", len(cands))
    m[1].metric("Confirmed links", int((links["status"] == "Confirmed").sum()) if len(links) else 0)
    m[2].metric("Rejected", int((links["status"] == "Rejected").sum()) if len(links) else 0)

    if not cands:
        st.info("No candidate pairs at these settings.")
    else:
        cdf = pd.DataFrame(cands)
        st.dataframe(cdf[["status", "score", "kind", "doc_a", "account_a", "doc_b",
                          "account_b", "reason", "hash_a", "hash_b"]],
                     width="stretch", hide_index=True)
        labels = {i: f"[{x['status']}] {x['score']:.0f} - {x['doc_a']} ({x['account_a']}) "
                     f"~ {x['doc_b']} ({x['account_b']})" for i, x in enumerate(cands)}
        with st.form("link"):
            pick = st.selectbox("Candidate", list(labels), format_func=labels.get)
            lc = st.columns([1, 1, 2])
            decision = lc[0].selectbox("Decision", ["Confirmed", "Rejected"])
            lc[1].text_input("Reviewer", ME, disabled=True)
            who = ME
            why = lc[2].text_input("Note", placeholder="e.g. Same sale; AR invoice "
                                                         "number keyed without hyphen")
            go = st.form_submit_button("Save decision", type="primary",
                                       disabled=not CAN_REVIEW)
        if not CAN_REVIEW:
            st.caption("Confirming or rejecting a match needs the Reviewer role.")
        if go and CAN_REVIEW:
            try:
                db.set_transaction_link(c, eid, cands[pick], decision, why, who)
                pipeline.run_reuse_assessment(c)
                st.session_state["flash_link"] = (
                    f"Link {decision.lower()}; evidence reuse re-assessed. Re-run "
                    f"'10.1 审计抽样' to refresh NSS exclusions.")
                st.rerun()
            except ValueError as e:
                st.error(str(e))
    if len(links):
        with st.expander(f"Decided links ({len(links)})"):
            st.dataframe(links.drop(columns=["engagement_id"]), width="stretch",
                         hide_index=True)
    c.close()


# ============================================================ Page 8: Summary & Export
elif page == "13":
    from workpaper import build_workpaper, engagement_summary
    st.title(page_label("13"))
    c = con()
    eid = first_engagement_id(c)
    if eid is None:
        st.warning("Import an engagement on '1 客户资料接收' first.")
        st.stop()
    s = engagement_summary(c, eid)
    act = db.active_materiality(c, eid)
    if act:
        st.caption(f"Active materiality: PM {act['pm']:,.0f} - TE {act['te']:,.0f} - "
                   f"SAD {act['sad']:,.0f}")
    r1 = st.columns(4)
    r1[0].metric("Full-scope components", f"{s['full_scope_components']} / {s['components']}")
    r1[1].metric("Accounts requiring testing",
                 f"{s['accounts_requiring_testing']} / {s['accounts']}")
    r1[2].metric("Target samples", s["target_samples"])
    r1[3].metric("NSS samples", s["nss_samples"])
    r2 = st.columns(4)
    r2[0].metric("Evidence reusable / partial",
                 f"{s['reusable']} / {s['partially_reusable']}")
    r2[1].metric("High-risk alerts", s["high_alerts"])
    r2[2].metric("Alerts outstanding", s["alerts_outstanding"])
    r2[3].metric("Alerts cleared / escalated",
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
    st.download_button("Download working paper (.xlsx)", build_workpaper(c, eid, ME),
                       file_name=fname, type="primary",
                       mime="application/vnd.openxmlformats-officedocument."
                            "spreadsheetml.sheet")
    c.close()


# ============================================================ Page 14: Administration
elif page == "14":
    st.title(page_label("14"))
    if st.session_state.get("flash_admin"):
        st.success(st.session_state.pop("flash_admin"))
    tab_eng, tab_users, tab_ws, tab_std, tab_log = st.tabs(
        [L("审计项目", "Engagements"), L("用户", "Users"), L("工作区", "Workspace"),
         L("准则库", "Standards registry"), L("访问日志", "Access log")])

    with tab_std:
        pages_cn.standards_registry()

    with tab_eng:
        st.caption("Each engagement keeps its data in its own SQLite file, so "
                   "uploads, samples and reviews never mix between clients. Switch "
                   "engagement in the sidebar.")
        allx = REG.list_engagements(include_archived=True)
        st.dataframe(pd.DataFrame(allx).drop(columns=["db_file"]), width="stretch",
                     hide_index=True)
        with st.form("new_eng"):
            nm = st.text_input("New engagement name",
                               placeholder="e.g. XYZ Group Ltd FY2026")
            if st.form_submit_button("Create engagement", type="primary"):
                try:
                    k = REG.create_engagement(nm, USER["username"])
                    st.session_state["flash_admin"] = (
                        f"Created engagement {k}. Select it in the sidebar, then "
                        f"import data on '1 客户资料接收'.")
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))
        with st.form("ren_eng"):
            ec = st.columns([2, 3])
            names = {e["eng_key"]: e["name"] for e in allx}
            k = ec[0].selectbox("Engagement", list(names), format_func=names.get)
            new_name = ec[1].text_input("Rename to")
            if st.form_submit_button("Rename"):
                try:
                    REG.rename_engagement(int(k), new_name, USER["username"])
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))
        if CAN_ADMIN:
            ac = st.columns([2, 1, 1])
            k2 = ac[0].selectbox("Archive / restore", list(names),
                                 format_func=lambda x: f"{names[x]} "
                                 f"({next(e['status'] for e in allx if e['eng_key'] == x)})")
            if ac[1].button("Archive"):
                if len([e for e in allx if e["status"] == "Active"]) <= 1:
                    st.error("Keep at least one active engagement.")
                else:
                    REG.set_engagement_status(int(k2), "Archived", USER["username"])
                    st.rerun()
            if ac[2].button("Restore"):
                REG.set_engagement_status(int(k2), "Active", USER["username"])
                st.rerun()
        else:
            st.caption("Archiving engagements needs the Admin role.")

    with tab_users:
        st.dataframe(pd.DataFrame(REG.list_users()), width="stretch", hide_index=True)
        st.caption("Preparer: run the workflow, record tests and adjustments, move "
                   "alerts to Under review. Reviewer: + clear / escalate alerts, "
                   "decide fuzzy matches, re-scope, edit assertion requirements. "
                   "Admin: + users and archiving.")
        if not CAN_ADMIN:
            st.info("User management needs the Admin role.")
        else:
            with st.form("new_user"):
                uc = st.columns(4)
                nu = uc[0].text_input("Username")
                nd = uc[1].text_input("Display name")
                nr = uc[2].selectbox("Role", ROLES)
                npw = uc[3].text_input("Initial password", type="password")
                if st.form_submit_button("Add user", type="primary"):
                    try:
                        REG.create_user(nu, nd, nr, npw, by=USER["username"])
                        st.session_state["flash_admin"] = f"User {nu} added."
                        st.rerun()
                    except ValueError as e:
                        st.error(str(e))
            users = [x["username"] for x in REG.list_users()]
            with st.form("edit_user"):
                ec = st.columns(4)
                who = ec[0].selectbox("User", users)
                role = ec[1].selectbox("Set role", ["(no change)"] + ROLES)
                act = ec[2].selectbox("Status", ["(no change)", "Active", "Inactive"])
                rpw = ec[3].text_input("Reset password", type="password")
                if st.form_submit_button("Apply"):
                    try:
                        if role != "(no change)":
                            REG.set_role(who, role, USER["username"])
                        if act != "(no change)":
                            REG.set_active(who, act == "Active", USER["username"])
                        if rpw:
                            REG.reset_password(who, rpw, USER["username"])
                        st.session_state["flash_admin"] = f"Updated {who}."
                        st.rerun()
                    except ValueError as e:
                        st.error(str(e))

    with tab_ws:
        st.markdown(f"**{WS.kind}** - {html.escape(WS.label)}")
        st.caption(f"Folder: `{WS.home}`")
        if WS.team:
            st.caption("Engagements in a team folder are checked out before they are "
                       "edited: the person editing works on a local copy, everyone else "
                       "sees a read-only copy, and Save / Check in writes the file back "
                       "in one step so OneDrive never syncs a half-written database. "
                       f"A check-out idle for {teamfolder.STALE_HOURS} hours can be "
                       f"taken over.")
            locks = teamfolder.list_locks(WS.home)
            st.subheader(f"Checked out ({len(locks)})")
            if locks:
                lk_df = pd.DataFrame(locks)
                lk_df["engagement"] = [_names.get(k, f"#{k}") for k in lk_df["eng_key"]]
                lk_df["idle"] = ["stale" if teamfolder.is_stale(x) else "active"
                                 for x in locks]
                st.dataframe(lk_df[["engagement", "display_name", "machine",
                                    "checked_out_at", "saved_at", "idle"]]
                             .fillna({"saved_at": "-"}),
                             hide_index=True, width="stretch",
                             column_config={"display_name": "checked out by",
                                            "checked_out_at": "since",
                                            "saved_at": "last saved"})
                if CAN_ADMIN:
                    with st.form("release_lock"):
                        rk = st.selectbox("Release a check-out", [x["eng_key"] for x in locks],
                                          format_func=lambda k: _names.get(k, f"#{k}"))
                        why = st.text_input("Reason (logged)",
                                            placeholder="e.g. Laptop lost; work since "
                                                        "the last save is discarded")
                        if st.form_submit_button("Release"):
                            if not why.strip():
                                st.error("Give a reason.")
                            else:
                                teamfolder.release(WS.home, None, rk, USER["username"],
                                                   force=True)
                                REG.log(USER["username"], "check-out released",
                                        f"{rk}: {why.strip()}")
                                st.session_state["flash_admin"] = "Check-out released."
                                st.rerun()
            else:
                st.caption("Nothing is checked out.")
            conflicts = teamfolder.conflict_copies(WS.home)
            if conflicts:
                st.warning("Conflict copies in the team folder - open and compare them, "
                           "then delete the one you do not need in OneDrive:  \n"
                           + "  \n".join(f"`{c}`" for c in conflicts))
        else:
            st.caption("Engagements are stored only on this computer.")
            if WS.source == "env":
                st.caption("The workspace is set by AUDITSCOPE_HOME.")
            elif CAN_ADMIN:
                st.subheader("Move to a OneDrive team folder")
                st.caption("Copies the users, roles and every engagement into a OneDrive "
                           "folder and switches this computer to it; the local files stay "
                           "as a backup. Then share the folder with your team in "
                           "OneDrive - each teammate picks it under 'Change workspace' "
                           "on the sign-in page.")
                roots = workspace.onedrive_roots()
                with st.form("publish"):
                    if roots:
                        pc = st.columns([3, 2])
                        root = pc[0].selectbox(
                            "OneDrive account", [r["path"] for r in roots],
                            format_func=lambda p: next(r["label"] for r in roots
                                                       if r["path"] == p))
                        name = pc[1].text_input("Folder",
                                                value=workspace.DEFAULT_TEAM_FOLDER)
                        dst = os.path.join(root, name.strip()
                                           or workspace.DEFAULT_TEAM_FOLDER)
                    else:
                        dst = st.text_input("Synced folder",
                                            placeholder="Path to a OneDrive folder")
                    go_pub = st.form_submit_button("Publish to OneDrive", type="primary")
                if go_pub:
                    try:
                        if not dst.strip():
                            raise ValueError("Choose a folder")
                        n_pub = workspace.publish(WS.home, dst.strip(), USER["username"])
                        workspace.save(dst.strip(), team=True)
                        st.session_state["flash_admin"] = (
                            f"Published {n_pub} engagement(s) to "
                            f"{workspace.describe(dst.strip())}. This computer now uses "
                            f"the team folder; share it with your team in OneDrive.")
                        st.rerun()
                    except (ValueError, OSError) as e:
                        st.error(str(e))

    with tab_log:
        st.dataframe(pd.DataFrame(REG.access_log()), width="stretch", hide_index=True)
