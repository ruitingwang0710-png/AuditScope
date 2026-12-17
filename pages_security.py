"""
pages_security.py - Module 15 数据安全 Data Security (V4.5)
===========================================================
Five tabs for reviewers and administrators:

  概览        what is protected, the key, the log chain, prompts open
  敏感数据清单  columns holding personal or sensitive data, their level and
              legal basis, protection, and the decision to keep or fix
  加密与密钥    the key, unprotected values, revealing a full number
  操作日志      the access log, its chain check, export
  行为风险提示   DS-01..DS-07 on this workspace's log, the demo log or another
              system's log file; reviews; parameters

Also reveal_widget(), used by the bank-statement tab of module 9.
"""
from __future__ import annotations

import datetime as dt
import io

import pandas as pd
import streamlit as st

import demo_security
import protect
import security
from engines import behaviour as B
from engines import tokens as T
from pages_cn import L, status_label
from pages_p1 import SEV, SEV_ICON

STATUS_REVIEW = {"Open": ("待处理", "Open"), "Under review": ("复核中", "Under review"),
                 "Cleared": ("已排除", "Cleared"), "Escalated": ("已上报", "Escalated")}
PROTECTION = {"tokenised": ("已令牌化", "Tokenised"), "encrypted": ("已加密", "Encrypted"),
              "hashed": ("加盐哈希", "Salted hash"), "plaintext": ("明文", "Plaintext"),
              "partly tokenised": ("部分令牌化", "Partly tokenised"),
              "partly encrypted": ("部分加密", "Partly encrypted")}
SOURCES = {"live": ("本工作区操作日志", "This workspace's access log"),
           "demo": ("演示日志（模拟 60 天、8 个用户）", "Demo log (60 days, 8 users, simulated)"),
           "file": ("导入其他系统的日志文件", "Another system's log file")}
TIMEZONES = ["Asia/Shanghai", "Asia/Hong_Kong", "Asia/Singapore", "Europe/London", "UTC"]


def _t(pair) -> str:
    return L(*pair)


# ----------------------------------------------------------------- shared widget
def reveal_widget(c, ctx: dict, options: list[tuple[str, str]], key: str) -> None:
    """
    Choose a token, give a reason, see the full number once. The request is
    written to the access log before the number is decrypted.
    """
    if not ctx.get("can_review"):
        st.caption(L("查看完整号码需要复核人或管理员权限。",
                     "Revealing a full number needs the Reviewer or Admin role."))
        return
    if not options:
        st.caption(L("没有可查看的号码。", "Nothing to reveal."))
        return
    labels = dict(options)
    with st.form(f"reveal_{key}", clear_on_submit=True):
        tok = st.selectbox(L("号码", "Number"), list(labels), format_func=labels.get)
        reason = st.text_input(L("理由（将记录在操作日志中）", "Reason (written to the access log)"),
                               placeholder=L("例如：编制银行询证函", "e.g. preparing a bank "
                                                                  "confirmation"))
        go = st.form_submit_button(L("查看完整号码", "Reveal"))
    if go:
        try:
            full = protect.reveal(c, tok, by=ctx["username"], reason=reason,
                                  audit=lambda by, t, r: ctx["audit"]("reveal", r, obj=t))
        except (ValueError, protect.KeyMismatchError) as e:
            st.error(str(e))
            return
        st.success(L(f"{labels[tok]}：已记录查看理由。完整号码只显示这一次：",
                     f"{labels[tok]}: reason recorded. The full number is shown this once:"))
        st.code(full, language=None)


def bank_reveal_options(c, eid: int) -> list[tuple[str, str]]:
    rows = c.execute(
        "SELECT DISTINCT t.account_number, e.entity_name, t.bank_name FROM bank_txns t LEFT JOIN "
        "legal_entities e ON e.entity_id=t.entity_id WHERE t.engagement_id=? AND "
        "t.account_number IS NOT NULL ORDER BY e.entity_name", (eid,)).fetchall()
    out = [(r[0], f"{r[1] or ''} {r[2] or ''} {T.masked(r[0])}（{L('本方账户', 'own account')}）")
           for r in rows if T.is_token(r[0])]
    rows = c.execute(
        "SELECT DISTINCT counterparty_account, MAX(counterparty) FROM bank_txns WHERE "
        "engagement_id=? AND counterparty_account IS NOT NULL GROUP BY counterparty_account "
        "ORDER BY 2", (eid,)).fetchall()
    out += [(r[0], f"{r[1] or L('对方', 'counterparty')} {T.masked(r[0])}") for r in rows
            if T.is_token(r[0])]
    return out


# ----------------------------------------------------------------- page
def page_security(ctx: dict) -> None:
    if not ctx["can_review"]:
        st.info(L("数据安全模块含其他用户的操作记录，仅复核人及管理员可用。",
                  "The data security module shows other users' activity: Reviewers and "
                  "Admins only."))
        return
    tabs = st.tabs([L("概览", "Overview"), L("敏感数据清单", "Sensitive data"),
                    L("加密与密钥", "Encryption & key"), L("操作日志", "Access log"),
                    L("行为风险提示", "Behaviour prompts")])
    c = ctx["con"]()
    try:
        with tabs[0]:
            _overview(c, ctx)
        with tabs[1]:
            _inventory(c, ctx)
        with tabs[2]:
            _protection(c, ctx)
        with tabs[3]:
            _access_log(ctx)
        with tabs[4]:
            _behaviour(ctx)
    finally:
        c.close()


# ----------------------------------------------------------------- overview
def _overview(c, ctx: dict) -> None:
    reg = ctx["reg"]
    info = protect.key_info(ctx["home"])
    plain = protect.plaintext_counts(c)
    chain = reg.verify_log()
    st_ = reg.security_settings()
    res = security.run_rules(security.live_events(reg.access_log(limit=None), st_["timezone"]),
                             "live", st_, {u["username"] for u in reg.list_users()})
    rv = reg.security_reviews()
    open_ = [f for f in res["flags"] if (rv.get(f["flag_key"]) or {}).get("status", "Open")
             in ("Open", "Under review")]
    m = st.columns(4)
    m[0].metric(L("明文敏感数据", "In plaintext"), sum(plain.values()),
                help=L("银行账号、证件号及原始文件中仍为明文的数量",
                       "Account and ID numbers and original files still in plaintext"))
    fp = info["fingerprint"] or ""
    m[1].metric(L("密钥指纹", "Key fingerprint"), fp[:8] or "—",
                help=L(f"完整指纹 {fp}；同一工作区的所有电脑应显示相同指纹",
                       f"Full fingerprint {fp}; every computer of a workspace should show "
                       f"the same"))
    m[2].metric(L("操作日志", "Access log"),
                L("✅ 完整", "✅ Intact") if chain["ok"] else L("❌ 被改动", "❌ Altered"),
                help=L(f"已校验 {chain['checked']} 条，V4.5 之前的 {chain['legacy']} 条未签名",
                       f"{chain['checked']} rows checked, {chain['legacy']} from before V4.5 "
                       f"unsigned"))
    m[3].metric(L("行为风险提示待复核", "Behaviour prompts open"), len(open_))
    st.markdown(L(
        "**本模块按数据生命周期设置的控制：**\n"
        "- **采集**：只接收审计所需资料；原始文件保存 SHA-256，并以 AES-256-GCM 加密存储。\n"
        "- **存储**：银行账号、证件号入库即令牌化（同一号码同一令牌，核对和复核记录照常），"
        "完整号码加密保存在保管库；删除或改写的数据随即清零（secure_delete），迁移后整理数据库（VACUUM）。\n"
        "- **使用**：页面及底稿只显示后四位；查看完整号码须为复核人或管理员并写明理由，先记录后显示。\n"
        "- **导出**：明细数据导出时脱敏，并受单次行数上限控制；每次导出记录行数。\n"
        "- **审计**：登录、查看、导出、查看完整号码、权限变更均写入操作日志，每条用密钥签名并与上一条相连，"
        "任何改动可定位；DS-01 – DS-07 行为规则提示异常，由他人复核。",
        "**Controls along the data lifecycle:**\n"
        "- **Collect**: only what the audit needs; original files kept with SHA-256 and "
        "encrypted with AES-256-GCM.\n"
        "- **Store**: account and ID numbers become tokens on import (same number, same "
        "token, so matching and saved reviews keep working); the numbers are encrypted in a "
        "vault; overwritten data is zeroed (secure_delete) and the database VACUUMed after "
        "migration.\n"
        "- **Use**: screens and working papers show the last four digits; a full number "
        "needs the Reviewer or Admin role and a reason, recorded before it is shown.\n"
        "- **Export**: detail exports are masked and limited in rows per export; every "
        "export's rows are logged.\n"
        "- **Audit**: sign-ins, views, exports, reveals and role changes go to an access log "
        "whose rows are signed with the key and chained; DS-01 - DS-07 prompt unusual "
        "behaviour for someone else to review."))
    st.caption(L("原型的保护措施：团队文件夹中密钥文件与数据库放在一起，除非每台电脑设置 AUDITSCOPE_MASTER_KEY；"
                 "这能防止数据库文件单独外泄，不能防止能访问整个文件夹的人。",
                 "A prototype's protection: in a team folder the key file sits beside the "
                 "databases unless AUDITSCOPE_MASTER_KEY is set on each computer; it guards a "
                 "database file leaking on its own, not someone with the whole folder."))


# ----------------------------------------------------------------- inventory
def _inventory(c, ctx: dict) -> None:
    pol = security.policy()
    st.caption(L("逐列抽样（每列最多 5,000 个不同值）识别身份证号（校验位）、银行卡号（Luhn）、银行账号、"
                 "手机号、邮箱、个人姓名、统一社会信用代码。分级为示例：项目组参照 GB/T 43697-2024"
                 "《数据安全技术 数据分类分级规则》的思路自定义（data/classification.json），不是法律意见。",
                 "Each column is sampled (up to 5,000 distinct values) for ID numbers (check "
                 "digit), card numbers (Luhn), bank accounts, mobile numbers, e-mail, personal "
                 "names and unified social credit codes. The levels are examples set following "
                 "the approach of GB/T 43697-2024 (data/classification.json), not legal advice."))
    key = f"inv_{ctx['eng_key']}"
    if st.button(L("扫描本项目数据库", "Scan this engagement's database"), type="primary") \
            or key not in st.session_state:
        st.session_state[key] = security.inventory(c, ctx["reg"].path)
    df = security.apply_decisions(st.session_state[key], security.decisions(c))
    if df.empty:
        st.info(L("没有发现个人信息或敏感数据。", "No personal or sensitive data found."))
        return
    s = security.inventory_summary(df)
    m = st.columns(4)
    m[0].metric(L("含敏感或个人数据的列", "Columns with such data"), s["columns"])
    m[1].metric(L("L4 已保护", "L4 protected"), f"{s['l4_protected']} / {s['l4']}")
    m[2].metric(L("未通过", "Failed"), s["failed"])
    m[3].metric(L("待说明（个人信息明文保存）", "To explain (personal data in plaintext)"),
                s["warning"])
    view = pd.DataFrame({
        L("状态", "Status"): df["status"].map(status_label),
        L("级别", "Level"): df["level"] + " " + df[L("level_name", "level_name_en")],
        L("位置", "Where"): df["database"].map({"engagement": L("项目库", "engagement"),
                                                "registry": L("用户库", "registry")})
        + " · " + df["table"] + "." + df["column"],
        L("类型", "Type"): df[L("type_name", "type_name_en")]
        + df["confidence"].map({"high": "", "possible": L("（疑似）", " (possible)")}),
        L("保护", "Protection"): df["protection"].map(lambda p: _t(PROTECTION.get(p, (p, p)))),
        L("命中 / 抽样", "Matches / sampled"): df["matches"].astype(str) + " / "
        + df["sampled"].astype(str),
        L("示例（脱敏）", "Examples (masked)"): df["examples"],
        L("要求", "Requirement"): df[L("requirement", "requirement_en")],
        L("依据", "Basis"): df["basis"],
        L("决定", "Decision"): df["decision"].map(lambda d: _t(security.DECISIONS[d]) if d else ""),
        L("理由", "Reason"): df["reason"].fillna("") + df["note"].map(lambda n: f" {n}" if n else ""),
    })
    st.dataframe(view, hide_index=True, width="stretch")
    todo = df[(df["database"] == "engagement") & (df["level"] == "L3")]
    if len(todo):
        with st.expander(L("记录保留或整改决定（个人信息）", "Record a decision (personal data)"),
                         expanded=bool((todo["status"] == "Warning").any())):
            with st.form("inv_decide", clear_on_submit=True):
                item = st.selectbox(L("列", "Column"), list(todo["item"]))
                dec = st.radio(L("决定", "Decision"), list(security.DECISIONS),
                               format_func=lambda d: _t(security.DECISIONS[d]), horizontal=True)
                reason = st.text_input(L("理由", "Reason"), placeholder=L(
                    "例如：JE-07 需要比对制单人与审核人", "e.g. JE-07 compares preparer and "
                                                    "reviewer"))
                if st.form_submit_button(L("保存", "Save")):
                    try:
                        security.decide(c, item, dec, reason, ctx["me"])
                        st.rerun()
                    except ValueError as e:
                        st.error(str(e))
    st.caption(L("L4（敏感个人信息）只能通过令牌化或加密满足要求，不能以“保留理由”代替。",
                 "L4 (sensitive personal information) is met only by tokens or encryption, "
                 "not by a reason to keep it."))
    data = _xlsx({L("敏感数据清单", "Inventory"): view})
    st.download_button(L("导出清单（.xlsx）", "Export the inventory (.xlsx)"), data,
                       file_name="AuditScope_data_inventory.xlsx",
                       on_click=ctx["audit"], args=("export", "敏感数据清单"),
                       kwargs={"obj": "data_inventory.xlsx", "rows": len(view)})
    with st.expander(L("分级及依据", "Levels and basis")):
        st.dataframe(pd.DataFrame([{
            L("级别", "Level"): k, L("名称", "Name"): L(v["name"], v["name_en"]),
            L("要求", "Requirement"): L(v["requirement"], v["requirement_en"])}
            for k, v in pol["levels"].items()]), hide_index=True, width="stretch")
        st.dataframe(pd.DataFrame([{
            L("类型", "Type"): L(v["name"], v["name_en"]), L("级别", "Level"): v["level"],
            L("依据", "Basis"): v["basis"]} for v in pol["types"].values()]),
            hide_index=True, width="stretch")


def _xlsx(sheets: dict[str, pd.DataFrame]) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        for name, df in sheets.items():
            df.to_excel(w, sheet_name=name[:31], index=False)
    return buf.getvalue()


# ----------------------------------------------------------------- protection
def _protection(c, ctx: dict) -> None:
    info = protect.key_info(ctx["home"])
    st.subheader(L("主密钥", "Master key"))
    if info["source"] == "env":
        st.success(L("密钥来自环境变量 AUDITSCOPE_MASTER_KEY（不在工作区文件夹中）。",
                     "The key comes from AUDITSCOPE_MASTER_KEY (not in the workspace folder)."))
    elif info["exists"]:
        st.write(L(f"密钥文件：`{info['path']}`", f"Key file: `{info['path']}`"))
        if not info.get("owner_only"):
            st.warning(L("密钥文件可被其他用户读取：建议改为仅本人可读（chmod 600）。",
                         "Other users can read the key file: make it owner-only (chmod 600)."))
    st.write(L(f"指纹：`{info['fingerprint'] or '尚未生成'}`",
               f"Fingerprint: `{info['fingerprint'] or 'not created yet'}`"))
    st.warning(L("请把密钥文件备份到数据库以外的安全位置：丢失后完整号码和原始文件无法恢复。",
                 "Back the key file up somewhere other than beside the databases: without it "
                 "the full numbers and original files cannot be recovered."))
    st.subheader(L("本项目的保护状态", "This engagement"))
    plain = protect.plaintext_counts(c)
    n_vault = c.execute("SELECT COUNT(*) FROM vault").fetchone()[0]
    n_files = c.execute("SELECT COUNT(*) FROM source_blobs").fetchone()[0]
    st.write(L(f"保管库中加密保存的号码 {n_vault} 个；原始文件 {n_files} 个。",
               f"{n_vault} numbers encrypted in the vault; {n_files} original files."))
    if plain:
        st.error(L("仍为明文：", "Still in plaintext: ")
                 + "、".join(f"{k}（{v}）" for k, v in plain.items()))
        if ctx["can_admin"]:
            if st.button(L("立即保护", "Protect now"), type="primary"):
                r = protect.protect_db(c, ctx["me"], force=True)
                if r:
                    ctx["audit"]("data protected", f"{r['values']} values, {r['files']} files")
                st.rerun()
        else:
            st.caption(L("请管理员执行“立即保护”。", "An Admin can run 'Protect now'."))
    else:
        st.success(L("没有明文保存的账号、证件号或原始文件。",
                     "No account or ID numbers or original files in plaintext."))
    st.subheader(L("查看完整号码", "Reveal a full number"))
    eid = c.execute("SELECT MIN(engagement_id) FROM engagements").fetchone()[0]
    reveal_widget(c, ctx, bank_reveal_options(c, eid) if eid is not None else [], "p15")
    rev = [r for r in ctx["reg"].access_log(limit=500) if r["event"] == "reveal"]
    if rev:
        st.caption(L("最近的查看记录", "Recent reveals"))
        st.dataframe(pd.DataFrame([{
            L("时间（UTC）", "Time (UTC)"): r["at"], L("用户", "User"): r["username"],
            L("号码", "Number"): T.masked(r["object"]), L("理由", "Reason"): r["detail"]}
            for r in rev[:50]]), hide_index=True, width="stretch")


# ----------------------------------------------------------------- access log
def _access_log(ctx: dict) -> None:
    reg = ctx["reg"]
    rows = reg.access_log(limit=None)
    if st.button(L("校验日志完整性", "Check the log"), type="primary"):
        v = reg.verify_log()
        if v["ok"]:
            st.success(L(f"完整：{v['checked']} 条签名记录首尾相连、内容未改动"
                         + (f"；V4.5 之前的 {v['legacy']} 条没有签名" if v["legacy"] else "") + "。",
                         f"Intact: {v['checked']} signed rows linked and unchanged"
                         + (f"; {v['legacy']} rows from before V4.5 are unsigned"
                            if v["legacy"] else "") + "."))
            st.caption(L("最新一条的签名（可另行保存，用于发现末尾记录被删除）：",
                         "Signature of the latest row (keep it elsewhere to detect the newest "
                         "rows being deleted):"))
            st.code(v["head"] or "", language=None)
        else:
            st.error(L(f"发现 {len(v['problems'])} 处问题：", f"{len(v['problems'])} problems:"))
            st.dataframe(pd.DataFrame(v["problems"]), hide_index=True, width="stretch")
    df = pd.DataFrame(rows)
    if df.empty:
        st.info(L("还没有操作记录。", "No activity yet."))
        return
    f = st.columns(3)
    users = f[0].multiselect(L("用户", "User"), sorted(df["username"].dropna().unique()))
    events = f[1].multiselect(L("操作", "Event"), sorted(df["event"].dropna().unique()))
    days = f[2].number_input(L("最近天数", "Last days"), 1, 3650, 30)
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=int(days))).strftime(
        "%Y-%m-%d %H:%M:%S")
    v = df[df["at"] >= since]
    if users:
        v = v[v["username"].isin(users)]
    if events:
        v = v[v["event"].isin(events)]
    v = v.assign(object=v["object"].map(lambda o: T.masked(o) if T.is_token(o) else o))
    st.dataframe(v.rename(columns={
        "log_id": "#", "at": L("时间（UTC）", "Time (UTC)"), "username": L("用户", "User"),
        "event": L("操作", "Event"), "detail": L("说明", "Detail"),
        "eng_key": L("项目", "Engagement"), "object": L("对象", "Object"),
        "rows": L("行数", "Rows"), "cap": L("上限", "Limit")}),
        hide_index=True, width="stretch")
    st.download_button(L("导出所选记录（.csv）", "Export these rows (.csv)"),
                       v.to_csv(index=False).encode("utf-8-sig"),
                       file_name="AuditScope_access_log.csv",
                       on_click=ctx["audit"], args=("export", "操作日志"),
                       kwargs={"obj": "access_log.csv", "rows": len(v)})


# ----------------------------------------------------------------- behaviour
def _behaviour(ctx: dict) -> None:
    reg = ctx["reg"]
    st_ = reg.security_settings()
    src = st.radio(L("日志来源", "Log"), list(SOURCES), format_func=lambda s: _t(SOURCES[s]),
                   horizontal=True, key="ds_source")
    known = None
    if src == "live":
        events = security.live_events(reg.access_log(limit=None), st_["timezone"])
        known = {u["username"] for u in reg.list_users()}
        label = "live"
    elif src == "demo":
        events, info = security.demo_events()
        known = demo_security.KNOWN_USERS
        label = "demo"
        st.caption(L(f"模拟日志 {len(events):,} 条，埋设 {len(demo_security.EXPECTED)} 个案例；"
                     "列名和操作名称与本系统不同，用于演示导入时的列映射。",
                     f"{len(events):,} simulated events with {len(demo_security.EXPECTED)} "
                     f"planted cases; column and event names differ from this system's, as "
                     f"another system's log would."))
        st.download_button(L("下载演示日志（.csv）", "Download the demo log (.csv)"),
                           demo_security.csv_bytes(), file_name="activity_log_demo.csv")
    else:
        events, label = _file_source(), "file"
        if events is None:
            return
    with st.expander(L("规则参数（示例参数，不是标准）", "Rule parameters (examples, not a standard)")):
        _params(ctx, st_)
    params = {**(st_.get("rule_params") or {})}
    res = security.run_rules(events, label, {"rule_params": params}, known)
    if res["period"]:
        st.caption(L(f"{res['events']:,} 条记录，{res['period'][0]:%Y-%m-%d} 至 "
                     f"{res['period'][1]:%Y-%m-%d}（{st_['timezone']} 时间）",
                     f"{res['events']:,} events, {res['period'][0]:%Y-%m-%d} to "
                     f"{res['period'][1]:%Y-%m-%d} ({st_['timezone']} time)"))
    st.dataframe(pd.DataFrame([{
        L("规则", "Rule"): f"{x['rule']} {L(x['rule_name'], x['rule_name_en'])}",
        L("运行", "Ran"): "✅" if x["ran"] else L("🟡 数据不足", "🟡 Insufficient data"),
        L("依据", "Basis"): x["basis"]} for x in res["coverage"]]),
        hide_index=True, width="stretch")
    rv = reg.security_reviews()
    df = security.flags_frame(res, rv)
    if df.empty:
        st.success(L("没有行为风险提示。", "No behaviour prompts."))
        return
    n_open = int(df["status"].isin(["Open", "Under review"]).sum())
    st.subheader(L(f"提示 {len(df)} 条（待处理 {n_open} 条）",
                   f"{len(df)} prompts ({n_open} open)"))
    st.dataframe(pd.DataFrame({
        L("风险", "Severity"): df["severity"].map(lambda s: f"{SEV_ICON[s]} {_t(SEV[s])}"),
        L("规则", "Rule"): df["rule"] + " " + df[L("rule_name", "rule_name_en")],
        L("用户", "User"): df["user"],
        L("时间", "Time"): df["at"].map(lambda t: f"{t:%Y-%m-%d %H:%M}"),
        L("说明", "Detail"): df[L("message", "message_en")],
        L("状态", "Status"): df["status"].map(lambda s: _t(STATUS_REVIEW[s])),
        L("复核意见", "Rationale"): df["rationale"].fillna(""),
        L("复核人", "Reviewer"): df["reviewed_by"].fillna("")}),
        hide_index=True, width="stretch")
    with st.form("ds_review", clear_on_submit=True):
        st.markdown(L("**复核提示**（不能复核关于自己的提示；排除或上报须写理由）",
                      "**Review a prompt** (not one about yourself; clearing or escalating "
                      "needs a reason)"))
        opts = {r["flag_key"]: f"{r['rule']} {r['user']} {r['at']:%m-%d %H:%M}"
                for r in df.to_dict("records")}
        k = st.selectbox(L("提示", "Prompt"), list(opts), format_func=opts.get)
        status = st.radio(L("状态", "Status"), list(STATUS_REVIEW),
                          format_func=lambda s: _t(STATUS_REVIEW[s]), horizontal=True, index=1)
        why = st.text_input(L("复核意见", "Rationale"), placeholder=L(
            "例如：已与本人核实，为编制询证函加班导出", "e.g. confirmed with the person: "
                                              "overtime export for confirmations"))
        if st.form_submit_button(L("保存", "Save")):
            row = df[df["flag_key"] == k].iloc[0]
            try:
                reg.review_security_flag(k, row["user"], row["rule"], status, why,
                                         ctx["username"])
                st.rerun()
            except ValueError as e:
                st.error(str(e))


def _file_source():
    up = st.file_uploader(L("日志文件（CSV / Excel）", "Log file (CSV / Excel)"),
                          type=["csv", "xlsx", "xls"], key="ds_file")
    if not up:
        st.caption(L("需要至少三列：时间、用户、操作；有行数和单次上限时可运行导出相关规则。"
                     "可下载演示日志试用。",
                     "At least three columns: time, user, event; rows and the row limit "
                     "enable the export rules. Try the demo log."))
        return None
    try:
        df = security.read_log_file(up.getvalue(), up.name)
    except Exception as e:                       # noqa: BLE001 - shown to the user
        st.error(L(f"无法读取：{e}", f"Cannot read it: {e}"))
        return None
    sug = security.suggest_columns(df)
    cols = ["—"] + list(df.columns)
    mapping = {}
    grid = st.columns(4)
    for i, (f, (zh, en, _p, req)) in enumerate(security.FIELDS.items()):
        cur = sug.get(f)
        pick = grid[i % 4].selectbox(L(zh, en) + (" *" if req else ""), cols,
                                     index=cols.index(cur) if cur in cols else 0,
                                     key=f"ds_map_{f}")
        mapping[f] = None if pick == "—" else pick
    try:
        events, info = security.file_events(df, mapping)
    except ValueError as e:
        st.warning(str(e))
        return None
    st.caption(L(f"读取 {len(events):,} 条，跳过 {info['skipped']} 条（时间或用户为空）；操作类型：",
                 f"{len(events):,} events read, {info['skipped']} skipped (no time or user); "
                 f"event kinds: ") + "、".join(f"{k} {v}" for k, v in sorted(info["kinds"].items())))
    return events


def _params(ctx: dict, st_: dict) -> None:
    p = {**B.DEFAULTS, **(st_.get("rule_params") or {})}
    if not ctx["can_admin"]:
        st.json({**p, "export_cap": st_["export_cap"], "timezone": st_["timezone"]})
        st.caption(L("管理员可修改。", "An Admin can change them."))
        return
    with st.form("ds_params"):
        a = st.columns(3)
        cap = a[0].number_input(L("单次导出上限（行）", "Rows per export"), 100, 1_000_000,
                                int(st_["export_cap"]), step=1000)
        tz = a[1].selectbox(L("时区", "Time zone"), TIMEZONES,
                            index=TIMEZONES.index(st_["timezone"]) if st_["timezone"] in TIMEZONES
                            else 0)
        new = dict(p)
        new["fail_count"] = a[2].number_input("DS-01 " + L("失败次数", "failures"), 2, 50,
                                              int(p["fail_count"]))
        b = st.columns(3)
        new["night_start"] = b[0].number_input("DS-02 " + L("夜间开始（时）", "night from (h)"),
                                               0, 23, int(p["night_start"]))
        new["night_end"] = b[1].number_input("DS-02 " + L("夜间结束（时）", "night until (h)"),
                                             0, 23, int(p["night_end"]))
        new["export_multiple"] = b[2].number_input("DS-03 " + L("倍数", "multiple"), 1.5, 20.0,
                                                   float(p["export_multiple"]), step=0.5)
        d = st.columns(3)
        new["export_min_rows"] = d[0].number_input("DS-03 " + L("最少行数", "minimum rows"),
                                                   100, 1_000_000, int(p["export_min_rows"]),
                                                   step=500)
        new["near_cap_low"] = d[1].number_input("DS-04 " + L("贴近上限比例", "share of limit"),
                                                0.5, 0.99, float(p["near_cap_low"]), step=0.01)
        new["reveal_per_day"] = d[2].number_input("DS-07 " + L("每日查看次数", "reveals a day"),
                                                  1, 500, int(p["reveal_per_day"]))
        new["peer_fallback"] = st.checkbox(
            L("DS-03：本人历史不足时与其他用户比较（演示中会把正常的大量导出者误报）",
              "DS-03: compare with colleagues when a user has too little history (flags "
              "heavy but normal exporters in the demo)"), value=bool(p["peer_fallback"]))
        if st.form_submit_button(L("保存参数", "Save")):
            me = ctx["username"]
            if int(cap) != st_["export_cap"]:
                ctx["reg"].set_security_setting("export_cap", int(cap), me)
            if tz != st_["timezone"]:
                ctx["reg"].set_security_setting("timezone", tz, me)
            changed = {k: v for k, v in new.items() if v != B.DEFAULTS.get(k)}
            if changed != (st_.get("rule_params") or {}):
                ctx["reg"].set_security_setting("rule_params", changed, me)
            st.rerun()
