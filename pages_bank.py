"""
pages_bank.py - Bank statements on screen (V4.4)
================================================
Module 9, tab 银行流水: import a company's bank statements (online-banking
Excel / CSV, or the CICPA bank-data XML), say which ledger account each bank
account is booked to, and see the statement checks (B-01..B-04), the bank
against the books (X-12, every transaction), the bank reconciliation and
the fund-flow prompts (BF-01..BF-03, reviewed like journal-entry flags).
Results and follow-ups are the cross-document check results (module 2
shows them too). Modules 10.1 and 11 show a sample's bank line through
sample_status() and bank.sample_rows().

Account numbers of people and every ID number are masked on screen.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

import bank
import fieldwork
import intake
import planning
from engines import bank_checks as K
from engines import tb_checks, tokens
from ingest import bank as rd
from ingest import reader
from pages_cn import L, Once, pick_record, status_label, unseen_note
from pages_p1 import SEV, SEV_ICON, _ent_names, _followup_form, _money

NONE = "—"


def bank_tab(c, eid: int, ctx: dict) -> None:
    st.caption(L("导入被审计单位的银行流水：网银导出的 Excel / CSV（按表头识别字段），或中注协《注册会计师审计数据规范 "
                 "银行流水》（T/CICPA 0104—2023）的 XML 数据。系统检查流水本身（余额是否连续、期间是否完整、"
                 "流水号是否重复），并把每一笔流水与序时账的银行存款分录核对（X-12，全部流水，不是抽样）：期末余额、"
                 "未达账项、账面漏记、记错银行账户、第三方回款，并编制银行存款余额调节表草稿。资金流水提示（与个人往来、"
                 "快进快出、对方不是账面往来单位）是需要询问的事项，不是结论。流水应由审计人员亲自获取或监督导出。",
                 "Import the client's bank statements: an online-banking export (Excel / "
                 "CSV, fields recognised from the headers) or the CICPA bank-data XML "
                 "(T/CICPA 0104—2023). The statement is checked on its own (balance "
                 "continuity, period, duplicate serial numbers) and every transaction is "
                 "set against the bank entries in the journal (X-12, the whole population): "
                 "closing balance, reconciling items, unrecorded items, entries booked to "
                 "the wrong account and third-party receipts, with a draft bank "
                 "reconciliation. Fund-flow prompts are questions, not conclusions. The "
                 "auditor should obtain the statements directly or watch them exported."))
    have = bank.entities_with_statements(c, eid)
    with st.expander(L("导入银行流水", "Import bank statements"), expanded=not have):
        _import(c, eid, ctx)
    Once("bk_import").said(corner=True)          # not in the box: it shuts after the first import
    if not have:
        st.info(L("尚未导入银行流水。", "No bank statements imported yet."))
        return
    names = {e: intake.entity_name(c, e) for e in have}
    ent = st.selectbox(L("公司", "Company"), list(names), format_func=names.get, key="bk_ent")
    r = bank.reconcile(c, eid, ent)
    _accounts(c, eid, ctx, ent)
    if r["period"] is None:
        st.warning(L("缺少审计期间：请在项目信息中填写期间，或导入本期序时账。",
                     "No audit period: enter it in the engagement profile or import the "
                     "journal."))
        return
    t = st.tabs([L("余额与逐笔核对（X-12）", "Balances and matching (X-12)"),
                 L("银行存款余额调节表", "Bank reconciliation"),
                 L("流水检查（B-01～B-04）", "Statement checks (B-01..B-04)"),
                 L("资金流水提示", "Fund-flow prompts")], key="bk_tabs")
    with t[0]:
        _matching(c, eid, ctx, ent, r)
    with t[1]:
        _recon(r)
    with t[2]:
        _statement(r)
    with t[3]:
        _flags(c, eid, ctx, ent)


# ----------------------------------------------------------------- import
def _import(c, eid: int, ctx: dict) -> None:
    files = intake.list_files(c, eid)
    rf = files[files["doc_type"] == bank.DOC_TYPE] if len(files) else files
    src = "upload"
    if len(rf):
        src = st.radio(L("文件", "File"), ["upload", "received"], horizontal=True,
                       format_func=lambda k: {"upload": L("上传新文件", "Upload"),
                                              "received": L("选择已接收的银行流水",
                                                            "Use a received statement")}[k],
                       key="bk_src")
    if src == "upload":
        up = st.file_uploader(L("银行流水（Excel / CSV，或中注协 XML）",
                                "Bank statement (Excel / CSV, or CICPA XML)"),
                              type=["xlsx", "xls", "csv", "xml"], key="bk_up")
        if up is None:
            return
        name, content, fid = up.name, up.getvalue(), None
    else:
        opts = {int(r.file_id): r.original_name for r in rf.itertuples()}
        fid = pick_record(st, L("已接收的银行流水", "Received statement"), opts, "bk_fid")
        try:
            name, content = opts[fid], intake.file_content(c, fid)
        except ValueError as err:
            st.error(str(err))
            return
    sheet, mapping, meta = None, None, {}
    try:
        if name.lower().endswith(".xml"):
            fmt = "xml"
            res = bank.read_xml(content)
            st.caption(L("按中注协银行流水数据规范（XML）读取，不需要识别表头。",
                         "Read as CICPA bank data (XML): no header recognition needed."))
        else:
            fmt = "excel"
            wb = reader.read_workbook(content, name)
            sheet = st.selectbox(L("工作表", "Sheet"), [s.name for s in wb.sheets],
                                 key=f"bk_sheet_{name}")
            sh = wb.sheet(sheet)
            unseen_note(sh)
            p = bank.parse_sheet(sh)
            meta = p["meta"]
            mapping = _field_editor(p, sheet)
            miss = rd.required_missing(mapping)
            if miss:
                st.error(L("缺少必需字段：", "Required fields missing: ") + "、".join(miss))
                return
            d = st.columns(3)
            defaults = {
                "account_number": d[0].text_input(
                    L("本方账号（文件中无此列时填写）", "Account number (if not a column)"),
                    meta.get("account_number", ""), key=f"bk_acct_{sheet}"),
                "account_name": d[1].text_input(L("户名", "Account name"),
                                                meta.get("account_name", ""),
                                                key=f"bk_aname_{sheet}"),
                "bank_name": d[2].text_input(L("开户行", "Bank"), meta.get("bank_name", ""),
                                             key=f"bk_bname_{sheet}")}
            res = bank.standardise(sh, p["header"]["end"], mapping, defaults)
    except ValueError as err:
        st.error(f"{name}：{err}")
        return
    s = res["stats"]
    names = _ent_names(c, eid)
    guess = bank.guess_entity(c, eid, res["txns"])
    cc = st.columns([2, 1, 1, 1, 1])
    ent = cc[0].selectbox(L("公司（按户名识别，可修改）", "Company (from the account name; "
                                                 "editable)"), list(names), format_func=names.get,
                          index=list(names).index(guess) if guess in names else 0,
                          key="bk_imp_ent")
    cc[1].metric(L("流水笔数", "Transactions"), s["txns"])
    cc[2].metric(L("银行账户", "Accounts"), len(s["accounts"]))
    cc[3].metric(L("流入合计", "Received"), f"{s['inflow']:,.0f}")
    cc[4].metric(L("流出合计", "Paid"), f"{s['outflow']:,.0f}")
    if s["txns"]:
        st.caption(L(f"流水日期 {s['first']} 至 {s['last']}", f"Dates {s['first']} to {s['last']}")
                   + (L(f"；表头上方注明的期间 {meta['period_start']} 至 {meta['period_end']}",
                        f"; period printed above the header {meta['period_start']} to "
                        f"{meta['period_end']}") if meta.get("period_start") else ""))
        view = _txn_view(res["txns"][:500])
        st.dataframe(view, hide_index=True, width="stretch", height=280,
                     column_config=_money(view, _MONEY_COLS()))
    probs = res["excluded"] + res["issues"]
    if probs:
        with st.expander(L(f"未导入的行（{len(probs)}）", f"Rows not imported ({len(probs)})")):
            st.dataframe(pd.DataFrame(probs).rename(columns={
                "source_row": L("原始行号", "File row"), "reason": L("原因", "Reason"),
                "text": L("内容", "Content"), "severity": L("级别", "Level"),
                "field": L("字段", "Field"), "message": L("说明", "Detail")}),
                hide_index=True, width="stretch")
    if not res["txns"]:
        return
    once = Once("bk_import")
    if once(st.button(L("确认导入并核对（X-12）", "Import and check (X-12)"), type="primary",
                      key=once.key)):
        try:
            if fid is None:
                fid, _ = intake.store_file(c, eid, content, name, bank.DOC_TYPE, ctx["me"],
                                           entity_id=ent)
            out = bank.import_statement(c, eid, ent, fid, res, fmt, ctx["me"], sheet, meta,
                                        mapping)
        except ValueError as err:
            st.error(str(err))
            return
        rep = sum(x["replaced"] for x in out["statements"])
        n = sum(x["txns"] for x in out["statements"])
        once.done(f"已导入 {len(out['statements'])} 个账户、{n} 笔流水"
                  + (f"；替换了期间重叠的旧流水 {rep} 份" if rep else "") + "。已运行 X-12。",
                  f"Imported {len(out['statements'])} account(s), {n} transactions"
                  + (f"; replaced {rep} overlapping statement(s)" if rep else "")
                  + ". X-12 run.")


def _field_editor(p: dict, sheet: str) -> dict[str, int]:
    labels = p["header"]["labels"]
    col_opts = [NONE] + [f"{j + 1}: {lab}" for j, lab in enumerate(labels) if lab]
    found = {k: v["col"] for k, v in p["fields"].items()}
    mapping = {}
    with st.expander(L("字段识别（可修改）", "Field recognition (editable)"),
                     expanded=bool(p["missing"])):
        st.caption(L(f"表头在第 {p['header']['end'] + 1} 行。银行流水的“借方”是付出、“贷方”是收到，与企业记账方向相反；"
                     "只有一个金额列时，用“收支方向 / 借贷标志”列或金额正负区分。",
                     f"Header on row {p['header']['end'] + 1}. In a bank statement 借方 is "
                     f"money paid and 贷方 money received - the opposite of the books; with "
                     f"one amount column, the in / out flag or the sign decides."))
        cols = st.columns(4)
        for i, (f, (zh, _el, req)) in enumerate(rd.ALL_FIELDS.items()):
            cur = found.get(f)
            idx = next((k for k, o in enumerate(col_opts) if cur is not None
                        and o.startswith(f"{cur + 1}: ")), 0)
            pick = cols[i % 4].selectbox(L(zh, rd.FIELDS_EN[f]) + (" *" if req else ""),
                                         col_opts, index=idx, key=f"bk_f_{sheet}_{f}")
            if pick != NONE:
                mapping[f] = int(pick.split(":")[0]) - 1
    return mapping


def _MONEY_COLS() -> list[str]:
    return [L("收到", "Received"), L("付出", "Paid"), L("余额", "Balance")]


def _txn_view(txns: list[dict]) -> pd.DataFrame:
    rows = []
    for t in txns:
        person = K.is_individual(t.get("counterparty"), t.get("counterparty_cert"))
        rows.append({
            L("原始行号", "File row"): t.get("source_row"), L("日期", "Date"): t["date"],
            L("本方账号", "Account"): bank.mask_account(t.get("account_number")),
            L("对方名称", "Counterparty"): t.get("counterparty") or "",
            L("对方账号", "Counterparty account"):
                (K.mask(t.get("counterparty_account"))      # V4.5: tokens always masked
                 if person or tokens.is_token(t.get("counterparty_account"))
                 else t.get("counterparty_account")) or "",
            L("摘要", "Summary"): t.get("summary") or "",
            L("收到", "Received"): t["inflow"] or None, L("付出", "Paid"): t["outflow"] or None,
            L("余额", "Balance"): t.get("balance"),
            L("流水号", "Serial"): t.get("serial") or ""})
    return pd.DataFrame(rows)


# ----------------------------------------------------------------- accounts
def _accounts(c, eid: int, ctx: dict, ent: int) -> None:
    accts = bank.accounts(c, eid, ent)
    led = bank.bank_ledger(c, eid, ent)
    st.markdown(L("**银行账户与银行存款明细科目**", "**Bank accounts and ledger accounts**"))
    df = pd.DataFrame([{
        L("开户行", "Bank"): a["bank_name"] or "", L("账号", "Account"):
            bank.mask_account(a["account_number"]),
        L("户名", "Name"): a["account_name"] or "",
        L("流水期间", "Period"): f"{a['period_start']} 至 {a['period_end']}",
        L("流水笔数", "Transactions"): a["txns"],
        L("明细科目", "Ledger account"): f"{a['ledger_code']} {a['ledger_name'] or ''}"
            if a["ledger_code"] else L("未指定", "Not set"),
        L("依据", "Basis"): a["basis"] or ""} for a in accts])
    st.dataframe(df, hide_index=True, width="stretch")
    if not led:
        st.caption(L("该公司的科目余额表中没有银行存款明细科目（1002 或名称含“银行存款”），无法与账面核对。",
                     "No bank ledger accounts (1002 or named 银行存款) in this company's trial "
                     "balance: the statements cannot be set against the books."))
        return
    with st.expander(L("修改对应的明细科目", "Change the ledger account")):
        opts = {a["account_number"]: f"{a['bank_name'] or ''} {bank.mask_account(a['account_number'])}"
                for a in accts}
        cc = st.columns([2, 2, 1])
        acct = pick_record(cc[0], L("银行账户", "Bank account"), opts, "bk_map_acct")
        codes = [x["code"] for x in led]
        names = {x["code"]: f"{x['code']} {x['name']}（{x['closing']:,.2f}）" for x in led}
        cur = next((a["ledger_code"] for a in accts if a["account_number"] == acct), None)
        code = cc[1].selectbox(L("银行存款明细科目", "Ledger account"), codes,
                               index=codes.index(cur) if cur in codes else 0,
                               format_func=names.get, key="bk_map_code")
        once = Once("bk_map")
        if once(cc[2].button(L("保存并重新核对", "Save and re-run"), width="stretch",
                             key=once.key)):
            bank.set_ledger(c, eid, ent, acct, code, ctx["me"])
            once.done("已保存并重新核对。", "Saved and checked again.")
    once.said()
    if ctx.get("audit"):                                  # V4.5
        with st.expander(L("查看完整账号（须写明理由，记入操作日志）",
                           "Reveal a full account number (reason required, logged)")):
            import pages_security
            pages_security.reveal_widget(
                c, ctx, [o for o in pages_security.bank_reveal_options(c, eid)
                         if o[0] in {a["account_number"] for a in accts}], f"bk_{ent}")


# ----------------------------------------------------------------- X-12
def _matching(c, eid: int, ctx: dict, ent: int, r: dict) -> None:
    if not r["journal"]:
        st.warning(L("该公司尚未导入本期序时账，只能检查流水本身。", "No journal for the period yet: "
                                                       "only the statements are checked."))
    for x in r["missing"]:
        st.error(L(f"{x['code']} {x['name']} 期末余额 {x['closing']:,.2f}，未取得该账户的银行流水。",
                   f"{x['code']} {x['name']} closes at {x['closing']:,.2f}: no statement for "
                   f"this account."))
    for a in r.get("foreign", []):
        cur = bank.foreign(a)
        st.info(L(f"{bank.mask_account(a['account_number'])}（{a['bank_name'] or ''}）为外币账户（{cur}）："
                  f"流水为原币金额，账面为人民币，未逐笔核对；流水检查及资金流水提示已运行，期末余额请按原币余额及期末汇率核对。",
                  f"{bank.mask_account(a['account_number'])} ({a['bank_name'] or ''}) is in {cur}: "
                  f"the statement is in that currency and the books in RMB, so it is not matched; "
                  f"the statement checks and prompts are run. Check the closing balance at the "
                  f"closing rate."))
    if not r["groups"]:
        return
    summ = pd.DataFrame([{
        L("明细科目", "Ledger account"): g["label"],
        L("银行余额", "Bank balance"): g["bank_closing"],
        L("账面余额", "Book balance"): g["book_closing"],
        L("差额", "Difference"): None if g["bank_closing"] is None or g["book_closing"] is None
        else round(g["bank_closing"] - g["book_closing"], 2),
        L("调节后差额", "Unexplained"): g["recon"]["difference"],
        L("一致", "Agree"): g["summary"].get("match", 0),
        L("差异及待查", "Exceptions"): sum(1 for x in g["rows"] if x["status"] != tb_checks.PASSED)}
        for g in r["groups"]])
    st.caption(L(f"期末日 {r['period'][1]}：银行余额取流水中当日或之前最后一笔的交易后余额；账面余额取科目余额表期末余额。",
                 f"At {r['period'][1]}: the bank balance is the last balance printed on or "
                 f"before that date; the book balance is the trial balance."))
    st.dataframe(summ, hide_index=True, width="stretch",
                 column_config=_money(summ, [L("银行余额", "Bank balance"),
                                             L("账面余额", "Book balance"), L("差额", "Difference"),
                                             L("调节后差额", "Unexplained")]))
    rows = [{**x, "label": g["label"]} for g in r["groups"] for x in g["rows"]]
    if not rows:
        return
    df = pd.DataFrame(rows)
    only = st.toggle(L("只显示差异及待查", "Only exceptions"), value=True, key="bk_only_bad")
    v = df[df["status"] != tb_checks.PASSED] if only else df
    if len(v):
        out = pd.DataFrame({
            L("结果", "Result"): v["status"].map(status_label),
            L("核对结果", "Outcome"): v["kind"].map(lambda k: L(K.KINDS[k], K.KINDS_EN[k])),
            L("明细科目", "Ledger account"): v["label"],
            L("金额", "Amount"): v["amount"],
            L("银行日期", "Bank date"): v["bank_date"].fillna(""),
            L("流水对方", "Bank counterparty"): v["bank_counterparty"].fillna(""),
            L("流水号", "Serial"): v["serial"].fillna(""),
            L("凭证", "Voucher"): v["voucher_key"].fillna(""),
            L("入账日期", "Booked"): v["book_date"].fillna(""),
            L("账面往来单位", "Book counterparty"): v["book_counterparty"].fillna(""),
            L("说明", "Detail"): v["cause"]})
        st.dataframe(out, hide_index=True, width="stretch",
                     height=min(40 + 35 * len(out), 420),
                     column_config=_money(out, [L("金额", "Amount")]))
    else:
        st.success(L("全部流水与账面一致。", "Every transaction agrees with the books."))
    cc = st.columns([3, 1])
    last = bank.last_run(c, eid)
    changed = bank.stale(c, eid)
    cc[0].caption(L(f"X-12 上次保存：{last or '尚未运行'}", f"X-12 last saved: {last or 'never'}")
                  + (L("；之后序时账或科目余额表有变化，请重新运行。",
                       "; the journal or trial balance changed since - re-run.")
                     if changed else ""))
    once = Once("bk_rerun")
    if once(cc[1].button(L("重新运行 X-12", "Re-run X-12"), width="stretch", key=once.key)):
        bank.run_check(c, eid, ctx["me"])
        once.done("已重新运行 X-12。", "X-12 re-run.")
    once.said()
    det = planning.cross_results(c, eid)
    det = det[(det["check_id"].isin(bank.CHECK_IDS)) & (det["entity_id"] == ent)
              & (det["status"] != tb_checks.PASSED)] if len(det) else det
    if len(det):
        st.caption(L("跟进记录与模块 2 的跨资料勾稽相同。", "Follow-ups are shared with the "
                                                 "cross-document checks (module 2)."))
        _followup_form(c, eid, det, "bk_follow", ctx)


# ----------------------------------------------------------------- reconciliation
def _recon(r: dict) -> None:
    if not r["groups"]:
        st.info(L("没有已指定明细科目的银行账户。", "No bank account mapped to a ledger account."))
        return
    if not r["journal"]:
        st.info(L("导入本期序时账后编制。", "Prepared once the journal is imported."))
        return
    labels = {g["code"]: g["label"] for g in r["groups"]}
    code = st.selectbox(L("明细科目", "Ledger account"), list(labels), format_func=labels.get,
                        key="bk_recon_code")
    g = next(x for x in r["groups"] if x["code"] == code)
    rc = g["recon"]
    st.markdown(L(f"**银行存款余额调节表（草稿）** {g['label']}，{r['period'][1]}",
                  f"**Bank reconciliation (draft)** {g['label']}, {r['period'][1]}"))

    def side(title, start_label, start, adds):
        st.markdown(f"**{title}**")
        item, amt = L("项目", "Item"), L("金额", "Amount")
        rows = [{amt: start, item: start_label}]
        for k in adds:
            for x in rc["items"][k]:
                when = x["book_date"] if k in ("add_bank", "less_bank", "misposted") and \
                    x["kind"] != "misposted_bank" else x["bank_date"]
                who = x["bank_counterparty"] or x["book_counterparty"] or ""
                rows.append({amt: K.recon_amount(x),
                             item: f"{L(K.RECON_LABELS[k], K.RECON_LABELS_EN[k])}："
                                   f"{when} {who} {x['voucher_key'] or ''}".strip()})
        end = rc["adjusted_bank"] if "bank" in adds[0] else rc["adjusted_book"]
        rows.append({amt: end, item: L("调节后余额", "Adjusted balance")})
        df = pd.DataFrame(rows)
        st.dataframe(df, hide_index=True, width="stretch",
                     height=min(40 + 35 * len(df), 460),
                     column_config={**_money(df, [amt]),
                                    item: st.column_config.TextColumn(item, width="large")})

    cc = st.columns(2)
    with cc[0]:
        side(L("银行对账单", "Bank statement"), L("银行余额", "Balance per bank"),
             rc["bank_closing"], ["add_bank", "less_bank"])
    with cc[1]:
        side(L("企业账面", "Books"), L("账面余额", "Balance per books"), rc["book_closing"],
             ["add_book", "less_book", "misposted"])
    if rc["difference"] is not None:
        if abs(rc["difference"]) <= K.TOL:
            st.success(L("调节后余额一致。", "The adjusted balances agree."))
        else:
            st.error(L(f"调节后仍差 {rc['difference']:,.2f}：流水可能不完整，或有未识别的差异。",
                       f"Still {rc['difference']:,.2f} apart after adjustment: the statement "
                       f"may be incomplete or a difference is unexplained."))
    if rc["items"]["memo"]:
        st.caption(L(K.RECON_LABELS["memo"], K.RECON_LABELS_EN["memo"]) + "：" + "；".join(
            f"{x['book_date']} {x['voucher_key']} {abs(x['amount']):,.2f}"
            for x in rc["items"]["memo"]))
    st.caption(L("调节表由逐笔核对结果生成：账面漏记、记错账户等差错不是未达账项，需提出调整建议；"
                 "已调节的未达账项应检查期后流水是否已到账或付出。",
                 "Built from the matching: unrecorded items and entries booked to the wrong "
                 "account are errors, not timing differences, and need an adjustment; "
                 "reconciling items should clear in the subsequent statement."))


# ----------------------------------------------------------------- B-01..B-04
def _statement(r: dict) -> None:
    rows = r["statement"]
    if not rows:
        return
    df = pd.DataFrame(rows)
    out = pd.DataFrame({
        L("结果", "Result"): df["status"].map(status_label),
        L("检查", "Check"): df["check_id"] + " " + df["check_id"].map(
            lambda k: L(K.STATEMENT_CHECKS[k], K.STATEMENT_CHECKS_EN[k])),
        L("银行账户", "Account"): df["account_code"],
        L("说明", "Detail"): df["cause"]})
    st.dataframe(out, hide_index=True, width="stretch")
    st.caption(L("余额不连续说明导出的流水缺行或被修改：按上一笔余额加收到、减付出，应等于本笔交易后余额。",
                 "A balance break means a row is missing or was changed: the previous balance "
                 "plus receipts less payments should equal this row's balance."))


# ----------------------------------------------------------------- BF flags
def _flags(c, eid: int, ctx: dict, ent: int) -> None:
    fl = bank.flags(c, eid)
    fl = fl[fl["entity_id"] == ent] if len(fl) else fl
    p = bank.params(c, eid)
    st.caption(L(f"与个人往来：{p['individual_min']:,.0f} 元以上，工资、报销等除外；快进快出：{p['quick_days']} 天内同额"
                 f"进出、{p['quick_min']:,.0f} 元以上；对方不是账面往来单位：{p['unknown_min']:,.0f} 元以上，"
                 f"序时账及集团公司中没有该名称（银行、税务等机构除外）。阈值为示例参数。",
                 f"Individuals: {p['individual_min']:,.0f} and above, payroll and claims "
                 f"excepted; in and out: the same amount within {p['quick_days']} days, "
                 f"{p['quick_min']:,.0f} and above; unknown counterparty: "
                 f"{p['unknown_min']:,.0f} and above, a name in neither the journal nor "
                 f"the group (banks and tax excepted). Thresholds are examples."))
    if not len(fl):
        st.info(L("没有资金流水提示。", "No fund-flow prompts."))
        return
    fl = fl.assign(review_status=fl["review_status"].fillna("待处理"))
    out = fl.assign(severity=fl["severity"].map(lambda s: f"{SEV_ICON[s]} {L(*SEV[s])}"),
                    account_number=fl["account_number"].map(bank.mask_account),
                    booked=fl["booked"].map(lambda b: L("已入账", "Booked") if b
                                            else L("未入账", "Not booked")),
                    rule_name=fl["rule"].map(lambda k: L(K.FLAG_RULES[k][0], K.FLAG_RULES_EN[k])),
                    counterparty=fl["counterparty"].fillna(""),
                    summary=fl["summary"].fillna(""),
                    review_note=fl["review_note"].fillna(""))[[
        "severity", "rule", "rule_name", "txn_date", "account_number", "counterparty",
        "summary", "amount", "booked", "message", "review_status", "review_note"]].rename(
        columns={"severity": L("等级", "Severity"), "rule": L("规则", "Rule"),
                 "rule_name": L("提示类型", "Type"), "txn_date": L("日期", "Date"),
                 "account_number": L("账号", "Account"),
                 "counterparty": L("对方名称", "Counterparty"), "summary": L("摘要", "Summary"),
                 "amount": L("金额", "Amount"), "booked": L("账面", "Books"),
                 "message": L("触发原因", "Why"), "review_status": L("处理结果", "Outcome"),
                 "review_note": L("处理说明", "Note")})
    st.dataframe(out, hide_index=True, width="stretch", height=min(40 + 35 * len(out), 360),
                 column_config=_money(out, [L("金额", "Amount")]))
    keys = {x.flag_key: f"{x.rule} {x.txn_date} {x.counterparty or ''} {x.amount:,.0f}"
            for x in fl.itertuples()}
    k = pick_record(st, L("处理提示", "Review a prompt"), keys, "bk_flag_key")
    row = fl[fl["flag_key"] == k].iloc[0]
    once = Once("bk_rev")
    with st.form(f"{once.key}_{k}"):
        stt = st.selectbox(L("处理结果", "Outcome"), fieldwork.REVIEW_STATUSES,
                           index=fieldwork.REVIEW_STATUSES.index(row["review_status"])
                           if row["review_status"] in fieldwork.REVIEW_STATUSES else 0,
                           format_func=lambda s: L(s, fieldwork.REVIEW_STATUSES_EN[s]))
        note = st.text_area(L("处理说明（取得的解释、合同或协议、追加的程序）",
                              "Note (explanation, contract or agreement, procedures)"),
                            row["review_note"] or "")
        if once(st.form_submit_button(L("保存", "Save"))):
            try:
                bank.save_review(c, eid, k, stt, note, ctx["me"])
                once.done("已保存处理结果。", "Outcome saved.")
            except ValueError as err:
                st.error(str(err))
    once.said()


# ----------------------------------------------------------------- samples
def sample_status(c, eid: int, samples: pd.DataFrame) -> dict[str, str]:
    """transaction_hash -> short bank status for the sample list (10.1)."""
    out = {}
    for h, rows in bank.sample_rows(c, eid, samples).items():
        worst = min(rows, key=lambda x: 0 if x["status"] == tb_checks.FAILED else
                    1 if x["status"] == tb_checks.WARNING else 2)
        out[h] = (f"{status_label(worst['status'])} {L(worst['kind_name'], K.KINDS_EN[worst['kind']])}"
                  + (f" {worst['bank_date']}" if worst.get("bank_date") else ""))
    return out
