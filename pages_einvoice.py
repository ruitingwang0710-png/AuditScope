"""
pages_einvoice.py - Fully digital e-invoices on screen (V4.3)
============================================================
Module 9, tab 电子发票（数电票）: import a company's e-invoice XML (or a zip of
them), see what was read, and set the company's revenue in the journal
against its output invoices (X-11, every revenue voucher). Results and
follow-ups are the cross-document check results (module 2 shows them too).
Modules 10.1 and 11 show a sample's invoice through sample_status().
"""
from __future__ import annotations

import json

import pandas as pd
import streamlit as st

import einvoice
import intake
import planning
import protect
from engines import einvoice_match as M
from engines import tb_checks
from pages_cn import L, Once, distinct, status_label
from pages_p1 import _ent_names, _followup_form, _money


def einvoice_tab(c, eid: int, ctx: dict) -> None:
    st.caption(L("全面数字化的电子发票（数电票）以结构化数据开具，可从电子发票服务平台下载 XML。读取 XML 即取得开具时的"
                 "金额、购买方及税号，不需要识别 PDF。系统按公开资料中数电票 XML 的元素名读取（不是税务机关的官方"
                 "规范，无法识别的文件会列出原因）；PDF / OFD 版式文件不读取。导入后，序时账中的每一笔收入凭证都与销项"
                 "发票核对（X-11，全部收入，不是抽样），差异是向客户询问的事项，不是结论。",
                 "Fully digital e-invoices (数电票) are issued as data and can be "
                 "downloaded as XML. Reading the XML gives the amounts, buyer and tax ID as "
                 "issued, without OCR. Element names follow published 数电票 XML samples "
                 "(not the tax authority's schema; unreadable files are listed with the "
                 "reason); PDF / OFD layout files are not read. Every revenue voucher in "
                 "the journal is then set against the output invoices (X-11, the whole "
                 "population). A difference is a question for the client, not a conclusion."))
    have = einvoice.entities_with_invoices(c, eid)
    with st.expander(L("导入数电票（XML 或 ZIP）", "Import e-invoices (XML or ZIP)"),
                     expanded=not have):
        _import(c, eid, ctx)
    Once("ev_import").said(corner=True)          # not in the box: it shuts after the first import
    if not have:
        st.info(L("尚未导入数电票。", "No e-invoices imported yet."))
        return
    names = {e: intake.entity_name(c, e) for e in have}
    ent = st.selectbox(L("公司", "Company"), list(names), format_func=names.get, key="ev_ent")
    _reconcile(c, eid, ctx, ent)
    with st.expander(L("已导入的发票", "Imported invoices")):
        _invoice_list(c, eid, ent)


def _import(c, eid: int, ctx: dict) -> None:
    files = intake.list_files(c, eid)
    rf = files[files["doc_type"] == einvoice.DOC_TYPE] if len(files) else files
    src = "upload"
    if len(rf):
        src = st.radio(L("文件", "File"), ["upload", "received"], horizontal=True,
                       format_func=lambda k: {"upload": L("上传新文件", "Upload"),
                                              "received": L("选择已接收的数电票文件",
                                                            "Use received files")}[k],
                       key="ev_src")
    items = []
    if src == "upload":
        ups = st.file_uploader(L("数电票 XML 或其 ZIP 压缩包（可多选）",
                                 "E-invoice XML files or a ZIP of them"),
                               type=["xml", "zip"], accept_multiple_files=True, key="ev_up")
        items = [(u.name, u.getvalue(), None) for u in ups or []]
    else:
        opts = {int(r.file_id): r.original_name for r in rf.itertuples()}
        pick = st.multiselect(L("已接收的数电票文件", "Received e-invoice files"), list(opts),
                              format_func=distinct(opts).get, key="ev_fids")
        try:
            items = [(opts[f], intake.file_content(c, f), f) for f in pick]
        except ValueError as err:
            st.error(str(err))
            return
    if not items:
        return
    bundles = []
    for name, content, fid in items:
        try:
            bundles.append((name, content, fid, einvoice.read(content, name)))
        except ValueError as err:
            st.error(f"{name}：{err}")
    invs = [i for *_, b in bundles for i in b["invoices"]]
    skipped = [{"file": n, **s} for n, _, _, b in bundles for s in b["skipped"]]
    names = _ent_names(c, eid)
    guess = einvoice.guess_entity(c, eid, invs)
    cc = st.columns([2, 1, 1, 1])
    ent = cc[0].selectbox(L("公司（按销售方 / 购买方税号识别，可修改）",
                            "Company (from the seller / buyer tax ID; editable)"),
                          list(names), format_func=names.get,
                          index=list(names).index(guess) if guess in names else 0,
                          key="ev_imp_ent")
    e = intake.entity(c, ent) or {}
    sides = [einvoice.direction(e, i) for i in invs]
    cc[1].metric(L("可读取的发票", "Invoices read"), len(invs))
    cc[2].metric(L("其中销项", "Of which output"), sides.count("销项"))
    cc[3].metric(L("未读取的文件", "Files not read"), len(skipped))
    if not e.get("uscc"):
        st.caption(L("该公司在集团架构中没有统一社会信用代码，按公司名称判断销项 / 进项。",
                     "No USCC for this company in the group structure: output / input is "
                     "judged by name."))
    if invs:
        prev = pd.DataFrame([{
            "direction": L(s, einvoice.DIRECTIONS[s]) if s else L("非本公司", "Not this company"),
            "invoice_number": i["invoice_number"], "issue_date": i["issue_date"],
            "seller_name": i["seller_name"], "buyer_name": i["buyer_name"],
            "amount_ex_tax": i["amount_ex_tax"], "tax": i["tax"],
            "amount_inc_tax": i["amount_inc_tax"],
            "red": L("红字", "Red") if i["is_red"] else "", "remark": i["remark"],
            "issues": "；".join(i["issues"])} for i, s in zip(invs[:500], sides)])
        prev = prev.rename(columns=_LIST_COLS())
        st.dataframe(prev, hide_index=True, width="stretch", height=280,
                     column_config=_money(prev, [L("不含税金额", "Net"), L("税额", "Tax"),
                                                 L("价税合计", "Gross")]))
    if skipped:
        with st.expander(L(f"未读取的文件（{len(skipped)}）", f"Files not read ({len(skipped)})")):
            st.dataframe(pd.DataFrame(skipped).rename(columns={
                "file": L("上传文件", "Upload"), "member": L("文件", "File"),
                "reason": L("原因", "Reason")}), hide_index=True, width="stretch")
    if not invs:
        return
    once = Once("ev_import")
    if once(st.button(L("确认导入并核对收入（X-11）", "Import and check revenue (X-11)"),
                      type="primary", key=once.key)):
        added = dup = other = 0
        for name, content, fid, b in bundles:
            try:
                if fid is None:
                    fid, _ = intake.store_file(c, eid, content, name, einvoice.DOC_TYPE,
                                               ctx["me"], entity_id=ent)
                r = einvoice.import_invoices(c, eid, ent, fid, b, ctx["me"])
            except protect.KeyMismatchError as err:          # the same for every file
                st.error(str(err))
                return
            except ValueError as err:
                once.say(f"{name}：{err}", f"{name}: {err}", "error")
                continue
            added += r["added"]
            dup += len(r["duplicates"])
            other += len(r["skipped"]) - len(b["skipped"])
        once.done(f"已导入 {added} 张；已导入过的 {dup} 张未重复导入；非本公司的 {other} 张未导入。"
                  f"已重新运行 X-11。",
                  f"Imported {added}; {dup} already imported; {other} not this company's. "
                  f"X-11 re-run.")


def _LIST_COLS() -> dict:
    return {"direction": L("方向", "Direction"), "invoice_number": L("发票号码", "Number"),
            "issue_date": L("开票日期", "Issued"), "invoice_type": L("票种", "Type"),
            "seller_name": L("销售方", "Seller"), "buyer_name": L("购买方", "Buyer"),
            "buyer_tax_id": L("购买方税号", "Buyer tax ID"),
            "amount_ex_tax": L("不含税金额", "Net"), "tax": L("税额", "Tax"),
            "amount_inc_tax": L("价税合计", "Gross"), "red": L("红字", "Red"),
            "original_number": L("原蓝字发票", "Original invoice"),
            "remark": L("备注", "Remark"), "issues": L("读取问题", "Reading issues"),
            "member": L("文件", "File")}


def _invoice_list(c, eid: int, ent: int) -> None:
    df = einvoice.invoices(c, eid, ent)
    if not len(df):
        return
    df = df.assign(direction=df["direction"].map(
        lambda s: L(s, einvoice.DIRECTIONS.get(s, s)) if s else ""),
        red=df["is_red"].map(lambda x: L("红字", "Red") if x else ""),
        issues=df["issues"].map(lambda s: "；".join(json.loads(s)) if s else ""))
    cols = ["direction", "invoice_number", "issue_date", "invoice_type", "buyer_name",
            "buyer_tax_id", "amount_ex_tax", "tax", "amount_inc_tax", "red", "original_number",
            "remark", "issues", "member"]
    text = ["invoice_type", "buyer_name", "buyer_tax_id", "original_number", "remark"]
    out = df[cols].astype({k: object for k in text})
    out[text] = out[text].where(out[text].notna(), "")
    out = out.rename(columns=_LIST_COLS())
    st.dataframe(out, hide_index=True, width="stretch", height=320,
                 column_config=_money(out, [L("不含税金额", "Net"), L("税额", "Tax"),
                                            L("价税合计", "Gross")]))


def _reconcile(c, eid: int, ctx: dict, ent: int) -> None:
    st.markdown(L("**收入与销项发票核对（X-11）**", "**Revenue vs output invoices (X-11)**"))
    r = einvoice.reconcile(c, eid, ent)
    if r is None:
        st.warning(L("该公司尚未导入本期序时账，无法核对收入。", "No journal for the period yet: "
                                                     "revenue cannot be checked."))
        return
    s = r["summary"]
    rows = pd.DataFrame(r["rows"])
    bad = int((rows["status"] != tb_checks.PASSED).sum()) if len(rows) else 0
    m = st.columns(4)
    m[0].metric(L("本期收入凭证", "Revenue vouchers"), s["vouchers"])
    m[1].metric(L("本期销项发票", "Output invoices"), s["invoices"])
    m[2].metric(L("一致", "Agree"), s["match"] + s["split"])
    m[3].metric(L("差异及待查", "Differences"), bad)
    st.caption(L(f"期间 {r['period'][0]} 至 {r['period'][1]}；本期收入 {s['revenue']:,.2f}，本期发票不含税金额 "
                 f"{s['invoiced']:,.2f}。收入与发票的不含税金额比较；匹配依据逐行列示。",
                 f"Period {r['period'][0]} to {r['period'][1]}; revenue {s['revenue']:,.2f}, "
                 f"invoiced (net of VAT) {s['invoiced']:,.2f}. Revenue is compared with the "
                 f"amount net of VAT; how each pair was matched is shown."))
    if not r["subsequent"]:
        st.caption(L("尚未导入期后序时账：期末开具、期后入账的发票会显示为“发票无对应收入”。",
                     "No subsequent-period journal: invoices issued at year end and booked "
                     "afterwards show as invoices without revenue."))
    only = st.toggle(L("只显示差异及待查", "Only differences"), value=True, key="ev_only_bad")
    v = rows[rows["status"] != tb_checks.PASSED] if only and len(rows) else rows
    if len(v):
        out = v.assign(status=v["status"].map(status_label),
                       kind_name=v["kind"].map(lambda k: L(M.KINDS[k], M.KINDS_EN[k])),
                       journal=v["journal"].map(lambda j: L(j, {"本期": "Period",
                                                                "期后": "Subsequent"}.get(j, j))
                                                if isinstance(j, str) else ""))
        cols = ["status", "kind_name", "voucher_key", "voucher_date", "journal", "customer",
                "revenue", "invoice_numbers", "invoice_date", "buyer", "invoice_ex_tax",
                "difference", "basis", "cause", "source_row"]
        text = ["voucher_key", "voucher_date", "customer", "invoice_numbers", "invoice_date",
                "buyer", "basis", "cause"]
        out = out[cols].astype({k: object for k in text})
        out[text] = out[text].where(out[text].notna(), "")       # blank, not "None"
        out = out.rename(columns={
            "status": L("结果", "Result"), "kind_name": L("核对结果", "Outcome"),
            "voucher_key": L("凭证", "Voucher"), "voucher_date": L("入账日期", "Booked"),
            "journal": L("序时账", "Journal"), "customer": L("客户", "Customer"),
            "revenue": L("收入", "Revenue"), "invoice_numbers": L("发票号码", "Invoice"),
            "invoice_date": L("开票日期", "Issued"), "buyer": L("购买方", "Buyer"),
            "invoice_ex_tax": L("发票不含税金额", "Invoice net"),
            "difference": L("差额", "Difference"), "basis": L("匹配依据", "Matched on"),
            "cause": L("说明", "Detail"), "source_row": L("原始行号", "File row")})
        st.dataframe(out, hide_index=True, width="stretch", height=min(40 + 35 * len(out), 420),
                     column_config=_money(out, [L("收入", "Revenue"),
                                                L("发票不含税金额", "Invoice net"),
                                                L("差额", "Difference")]))
    else:
        st.success(L("全部收入凭证与发票一致。", "Every revenue voucher agrees with an invoice."))
    cc = st.columns([3, 1])
    last = einvoice.last_run(c, eid)
    changed = einvoice.stale(c, eid)
    cc[0].caption(L(f"X-11 上次保存：{last or '尚未运行'}", f"X-11 last saved: {last or 'never'}")
                  + (L("；之后序时账有变化，请重新运行。", "; the journal changed since - re-run.")
                     if changed else ""))
    once = Once("ev_rerun")
    if once(cc[1].button(L("重新运行 X-11", "Re-run X-11"), width="stretch", key=once.key)):
        einvoice.run_check(c, eid, ctx["me"])
        once.done("已重新运行 X-11。", "X-11 re-run.")
    once.said()
    det = planning.cross_results(c, eid)
    det = det[(det["check_id"] == M.CHECK_ID) & (det["entity_id"] == ent)
              & (det["status"] != tb_checks.PASSED)] if len(det) else det
    if len(det):
        st.caption(L("跟进记录与模块 2 的跨资料勾稽相同。", "Follow-ups are shared with the "
                                                 "cross-document checks (module 2)."))
        _followup_form(c, eid, det, "ev_follow", ctx)


def sample_status(c, eid: int, samples: pd.DataFrame) -> dict[str, str]:
    """transaction_hash -> short invoice status for the sample list (10.1)."""
    rows = einvoice.sample_invoices(c, eid, samples)
    return {h: f"{status_label(r['status'])} {L(r['kind_name'], M.KINDS_EN[r['kind']])}"
               + (f" {r['invoice_numbers']}" if r["invoice_numbers"] else "")
            for h, r in rows.items()}
