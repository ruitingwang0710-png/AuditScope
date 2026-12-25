"""
fieldwork.py - Fieldwork services (V4 P1)
=========================================
The steps behind module 9 (journal import and completeness), 10.1 (population
definition before sampling), 10.2 (journal-entry testing flags) and 12
(misstatements) as plain functions over a SQLite connection.

  journal       parse -> standardise (ingest.journal) -> confirm_journal (new
                version; each line keeps its file row, voucher and line no.)
                -> J-01..J-07 checks incl. X-02 against the trial balance
  populations   the auditor defines a population from the journal (statement
                line, side, sampling unit, exclusions); it is reconciled to the
                trial balance before any item is selected, then written to the
                transactions table the existing sampling engines read
  je flags      journal-entry rules (engines.journal_checks); a flag is a
                prompt, reviewed by the auditor
  leading digits  Benford's law per account and side (engines.benford, V4.3):
                the analysis behind JE-14, shown for any population
  misstatements entries with debit / credit lines; the client's trial balance
                is never changed - the adjusted TB is a separate view
"""
from __future__ import annotations

import json
import re
from collections import defaultdict

import pandas as pd

import db
import intake
import planning
from engines import benford, journal_checks, misstatements, sampling, tb_checks
from ingest import header as hdr
from ingest import journal as jn
from ingest import reader

_now = intake._now
_records = intake._records

DOC_KINDS = ["本期序时账", "期后序时账"]
DOC_KINDS_EN = {"本期序时账": "Journal for the period", "期后序时账": "Subsequent-period journal"}


# ----------------------------------------------------------------- journal import
def parse_journal(sheet: reader.Sheet, file_name: str = "") -> dict:
    h = hdr.detect_header(sheet.rows)
    fields = jn.recognise_fields(h["labels"])
    meta = hdr.detect_meta(sheet.rows, h["start"], file_name)
    return {"header": h, "fields": fields, "meta": meta,
            "missing": jn.required_missing({k: v["col"] for k, v in fields.items()})}


def standardise_journal(sheet: reader.Sheet, header: dict, mapping: dict[str, int],
                        unit: str, period: tuple[str, str] | None) -> dict:
    return jn.standardise(sheet.rows, header["end"], mapping, unit, period)


def confirm_journal(c, eid: int, entity_id: int, file_id: int, sheet: str, result: dict,
                    *, kind: str, period_start: str, period_end: str, unit: str, by: str,
                    mapping: dict | None = None, note: str | None = None) -> int:
    """Store a standardised journal as the next version for (entity, kind) and check it."""
    if kind not in DOC_KINDS:
        raise ValueError("序时账类别无效")
    if not result["lines"]:
        raise ValueError("没有可导入的分录行")
    v = c.execute("SELECT COALESCE(MAX(version_no), 0) FROM journal_datasets WHERE "
                  "engagement_id=? AND entity_id=? AND doc_kind=?",
                  (eid, entity_id, kind)).fetchone()[0] + 1
    c.execute("UPDATE journal_datasets SET is_current=0 WHERE engagement_id=? AND entity_id=? "
              "AND doc_kind=?", (eid, entity_id, kind))
    st = result["stats"]
    jds = c.execute(
        "INSERT INTO journal_datasets (engagement_id, entity_id, source_file_id, source_sheet, "
        "doc_kind, period_start, period_end, amount_unit, version_no, is_current, field_map, "
        "n_lines, n_vouchers, total_debit, total_credit, n_out_of_period, excluded_rows, "
        "parse_issues, confirmed_by, confirmed_at, note) VALUES "
        "(?,?,?,?,?,?,?,?,?,1,?,?,?,?,?,?,?,?,?,?,?)",
        (eid, entity_id, file_id, sheet, kind, period_start, period_end, unit, v,
         json.dumps(mapping or {}, ensure_ascii=False), st["lines"], st["vouchers"],
         st["debit"], st["credit"], st["out_of_period"],
         json.dumps(result["excluded"], ensure_ascii=False),
         json.dumps(result["issues"], ensure_ascii=False), by, _now(), note)).lastrowid
    lines = planning.annotate_journal(c, eid, entity_id, [dict(x) for x in result["lines"]])
    cols = ["source_row", "voucher_date", "period", "voucher_type", "voucher_no",
            "voucher_key", "line_no", "account_code", "account_name", "tb_account_code",
            "fs_line", "description", "debit", "credit", "net", "currency", "fc_amount", "rate",
            "counterparty", "department", "project", "preparer", "reviewer", "poster",
            "attachments", "source_doc", "in_period"]
    c.executemany(f"INSERT INTO journal_lines (jds_id, engagement_id, entity_id, "
                  f"{', '.join(cols)}) VALUES (?,?,?,{','.join('?' * len(cols))})",
                  [(jds, eid, entity_id, *[ln.get(k) for k in cols]) for ln in lines])
    c.execute("UPDATE source_files SET entity_id=?, period_start=?, period_end=?, "
              "amount_unit=?, data_version=?, status='已导入', parsing_config=? WHERE file_id=?",
              (entity_id, period_start, period_end, unit, v,
               json.dumps({"sheet": sheet, "mapping": mapping, "unit": unit, "kind": kind},
                          ensure_ascii=False), file_id))
    db.log_change(c, eid, "journal", f"{intake.entity_name(c, entity_id)}/{kind}",
                  f"v{v - 1}" if v > 1 else None, f"v{v}",
                  f"导入{kind}（{st['lines']} 行、{st['vouchers']} 张凭证，单位{unit}）", by)
    c.commit()
    if kind == DOC_KINDS[0]:
        run_journal_checks(c, eid, jds, by)
    import einvoice                     # late import: einvoice imports this module
    if entity_id in einvoice.entities_with_invoices(c, eid):
        einvoice.run_check(c, eid, by)  # X-11 follows the journal it reads
    import bank
    if entity_id in bank.entities_with_statements(c, eid):
        bank.run_check(c, eid, by)      # X-12 too (V4.4)
    return int(jds)


def journal_datasets(c, eid: int) -> pd.DataFrame:
    return db.read_sql("SELECT j.jds_id, e.entity_name, j.entity_id, j.doc_kind, j.version_no, "
                       "j.is_current, j.period_start, j.period_end, j.amount_unit, j.n_lines, "
                       "j.n_vouchers, j.total_debit, j.total_credit, j.n_out_of_period, "
                       "j.reconcile_basis, j.confirmed_by, j.confirmed_at, f.original_name, "
                       "j.source_sheet FROM journal_datasets j LEFT JOIN legal_entities e ON "
                       "e.entity_id=j.entity_id LEFT JOIN source_files f ON "
                       "f.file_id=j.source_file_id WHERE j.engagement_id=? "
                       "ORDER BY e.entity_name, j.doc_kind, j.version_no DESC", c,
                       params=(eid,))


def current_journal(c, eid: int, entity_id: int, kind: str = DOC_KINDS[0]) -> int | None:
    r = c.execute("SELECT jds_id FROM journal_datasets WHERE engagement_id=? AND entity_id=? "
                  "AND doc_kind=? AND is_current=1", (eid, entity_id, kind)).fetchone()
    return int(r[0]) if r else None


def journal_lines(c, jds_id: int) -> list[dict]:
    df = db.read_sql("SELECT * FROM journal_lines WHERE jds_id=? ORDER BY jline_id", c,
                     params=(jds_id,))
    out = _records(df)
    for ln in out:
        ln["debit"] = float(ln["debit"] or 0.0)
        ln["credit"] = float(ln["credit"] or 0.0)
    return out


def journal_issues(c, jds_id: int) -> dict:
    r = c.execute("SELECT excluded_rows, parse_issues FROM journal_datasets WHERE jds_id=?",
                  (jds_id,)).fetchone()
    return {"excluded": json.loads(r[0] or "[]"), "issues": json.loads(r[1] or "[]")}


def _tb_unit_tol(c, dataset_id: int) -> float:
    unit = c.execute("SELECT unit_in_file FROM tb_datasets WHERE dataset_id=?",
                     (dataset_id,)).fetchone()
    # a TB printed in 万元 with two decimals is exact to 100 yuan
    return {"万元": 100.0, "千元": 10.0, "亿元": 1_000_000.0}.get(unit[0] if unit else None, 0.01)


def reconciliation(c, eid: int, jds_id: int) -> dict:
    """X-02 on the stored journal against the entity's current TB (computed now)."""
    row = c.execute("SELECT entity_id FROM journal_datasets WHERE jds_id=?", (jds_id,)).fetchone()
    ds = intake.current_dataset_id(c, eid, row[0])
    if not ds:
        return {"results": [journal_checks._r("J-06", tb_checks.INSUFFICIENT,
                                              "序时账 vs 科目余额表",
                                              cause="缺少本期科目余额表")],
                "rows": [], "use": None, "tb_version": None}
    out = journal_checks.reconcile_to_tb(journal_lines(c, jds_id), intake.lines(c, ds),
                                         _tb_unit_tol(c, ds))
    out["tb_version"] = c.execute("SELECT version_no FROM tb_datasets WHERE dataset_id=?",
                                  (ds,)).fetchone()[0]
    return out


def run_journal_checks(c, eid: int, jds_id: int, by: str | None = None) -> list[dict]:
    row = c.execute("SELECT entity_id FROM journal_datasets WHERE jds_id=?", (jds_id,)).fetchone()
    entity_id = row[0]
    lines = journal_lines(c, jds_id)
    issues = journal_issues(c, jds_id)["issues"]
    res = journal_checks.voucher_checks(lines, issues)
    rec = reconciliation(c, eid, jds_id)
    for r in rec["results"]:
        if rec.get("tb_version"):
            r["method"] = f"{r['method']}（科目余额表 v{rec['tb_version']}）"
    res += rec["results"]
    c.execute("DELETE FROM cross_check_results WHERE engagement_id=? AND scope='journal' AND "
              "ref_id=?", (eid, jds_id))
    c.execute("UPDATE journal_datasets SET reconcile_basis=? WHERE jds_id=?",
              (rec.get("use"), jds_id))
    planning._save_results(c, eid, "journal", jds_id, entity_id,
                           intake.entity_name(c, entity_id), res, by, "序时账")
    c.commit()
    return res


def journal_results(c, eid: int) -> pd.DataFrame:
    df = planning.cross_results(c, eid, "journal")
    cur = {r[0] for r in c.execute("SELECT jds_id FROM journal_datasets WHERE engagement_id=? "
                                   "AND is_current=1", (eid,))}
    ids = db.read_sql("SELECT result_id, ref_id FROM cross_check_results WHERE "
                      "engagement_id=? AND scope='journal'", c, params=(eid,))
    keep = set(ids[ids["ref_id"].isin(cur)]["result_id"]) if len(ids) else set()
    return df[df["result_id"].isin(keep)] if len(df) else df


# ----------------------------------------------------------------- JE flags (10.2)
REVIEW_STATUSES = ["待处理", "已解释，无需追加程序", "需追加审计程序", "已执行追加程序", "已记录为错报"]
REVIEW_STATUSES_EN = {"待处理": "Open", "已解释，无需追加程序": "Explained - no further work",
                      "需追加审计程序": "Further procedures needed",
                      "已执行追加程序": "Further procedures done",
                      "已记录为错报": "Recorded as a misstatement"}


def je_params(c, eid: int) -> dict:
    saved = planning.get_setting(c, eid, "je_params", {}) or {}
    p = {**journal_checks.DEFAULT_JE, **saved}
    if "threshold" not in saved:
        mat = db.active_materiality(c, eid)
        if mat and mat.get("te"):
            p["threshold"] = round(float(mat["te"]), 2)
            p["threshold_basis"] = "实际执行的重要性（默认，可修改）"
    return p


def run_je_flags(c, eid: int, entity_id: int, by: str | None,
                 params: dict | None = None) -> dict:
    jds = current_journal(c, eid, entity_id)
    if not jds:
        raise ValueError("该公司尚未导入本期序时账")
    lines = journal_lines(c, jds)
    sub = current_journal(c, eid, entity_id, DOC_KINDS[1])
    subsequent = journal_lines(c, sub) if sub else None
    pe = c.execute("SELECT period_end FROM journal_datasets WHERE jds_id=?", (jds,)).fetchone()[0]
    names = set()
    for e in intake.entities(c, eid):
        if e["entity_id"] != entity_id:
            names.add(e["entity_name"])
            if e.get("short_name"):
                names.add(e["short_name"])
    p = params or je_params(c, eid)
    res = journal_checks.je_flags(lines, pe, p, subsequent, names)
    if not subsequent:
        res["not_run"].setdefault("JE-02", "未导入期后序时账")
    c.execute("DELETE FROM je_flags WHERE engagement_id=? AND entity_id=?", (eid, entity_id))
    c.executemany("INSERT INTO je_flags (engagement_id, jds_id, entity_id, flag_key, rule, "
                  "rule_name, severity, voucher_key, voucher_date, account_code, account_name, "
                  "counterparty, description, amount, source_row, message, run_by, run_at) "
                  "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  [(eid, jds, entity_id, f"{entity_id}|{f['flag_key']}", f["rule"],
                    f["rule_name"], f["severity"], f["voucher_key"], f["voucher_date"],
                    f["account_code"], f["account_name"], f["counterparty"], f["description"],
                    f["amount"], f["source_row"], f["message"], by, _now())
                   for f in res["flags"]])
    planning.set_setting(c, eid, f"je_not_run|{entity_id}", res["not_run"], by, log=False)
    db.log_change(c, eid, "je_flags", intake.entity_name(c, entity_id), None, _now(),
                  f"分录测试：{len(res['flags'])} 项提示，{len(res['not_run'])} 条规则未运行", by)
    c.commit()
    return res


def je_flags(c, eid: int) -> pd.DataFrame:
    return db.read_sql("SELECT f.*, e.entity_name, r.status AS review_status, r.note AS "
                       "review_note, r.further_procedure, r.reviewed_by, r.reviewed_at FROM "
                       "je_flags f LEFT JOIN legal_entities e ON e.entity_id=f.entity_id "
                       "LEFT JOIN je_flag_reviews r ON r.engagement_id=f.engagement_id AND "
                       "r.flag_key=f.flag_key WHERE f.engagement_id=? ORDER BY "
                       "CASE f.severity WHEN 'High' THEN 0 WHEN 'Medium' THEN 1 ELSE 2 END, "
                       "f.rule, f.amount DESC", c, params=(eid,))


ALL_LINES = "全部"


def benford_groups(c, eid: int, entity_id: int) -> list[dict]:
    """
    Populations for the leading-digit test, largest first: each account and
    side of the current journal (closing entries left out), then all debit
    lines and all credit lines.
    """
    jds = current_journal(c, eid, entity_id)
    if not jds:
        return []
    p = je_params(c, eid)
    closing = re.compile(p["skip_closing"]) if p.get("skip_closing") else None

    def skip(ln):
        return bool(closing and ln.get("description") and closing.search(ln["description"]))

    lines = journal_lines(c, jds)
    groups = benford.journal_groups(lines, skip)
    out = [{"key": f"{code}|{side}", "account_code": code,
            "account_name": ls[0].get("account_name") or "", "side": side, "lines": ls,
            "n": sum(1 for x in ls if benford.leading(benford.line_amount(x), 1))}
           for (code, side), ls in groups.items()]
    out.sort(key=lambda g: (-g["n"], g["account_code"], g["side"]))
    for side in ("借方", "贷方"):
        ls = [x for g in out if g["side"] == side for x in g["lines"]]
        out.append({"key": f"{ALL_LINES}|{side}", "account_code": ALL_LINES, "account_name": "",
                    "side": side, "lines": ls,
                    "n": sum(1 for x in ls if benford.leading(benford.line_amount(x), 1))})
    return out


def benford_analysis(group: dict, digits: int, params: dict | None = None) -> dict:
    """The leading-digit test on one population, with the lines behind each spike."""
    p = {**journal_checks.DEFAULT_JE, **(params or {})}
    bp = {**journal_checks.benford_params(p), "min_n_first": 500}
    amts = [benford.line_amount(x) for x in group["lines"]]
    res = benford.analyse(amts, digits, bp)
    for s in res["spikes"]:
        s["lines"] = [x for x in group["lines"]
                      if benford.leading(benford.line_amount(x), digits) == s["digit"]]
        s["bands"] = benford.spike_bands(amts, s["digit"], bp["min_excess"]) if digits == 2 \
            else []
    return res


def je_not_run(c, eid: int, entity_id: int) -> dict:
    return planning.get_setting(c, eid, f"je_not_run|{entity_id}", {}) or {}


def save_je_review(c, eid: int, flag_key: str, status: str, note: str | None, by: str) -> None:
    if status not in REVIEW_STATUSES:
        raise ValueError("处理状态无效")
    if status != "待处理" and not (note or "").strip():
        raise ValueError("请记录处理说明（例如已检查的凭证、取得的解释或追加的程序）")
    old = c.execute("SELECT status FROM je_flag_reviews WHERE engagement_id=? AND flag_key=?",
                    (eid, flag_key)).fetchone()
    further = 1 if status in ("需追加审计程序", "已执行追加程序") else 0
    c.execute("INSERT INTO je_flag_reviews (engagement_id, flag_key, status, note, "
              "further_procedure, reviewed_by, reviewed_at) VALUES (?,?,?,?,?,?,?) "
              "ON CONFLICT(engagement_id, flag_key) DO UPDATE SET status=excluded.status, "
              "note=excluded.note, further_procedure=excluded.further_procedure, "
              "reviewed_by=excluded.reviewed_by, reviewed_at=excluded.reviewed_at",
              (eid, flag_key, status, note, further, by, _now()))
    db.log_change(c, eid, "je_flag", flag_key, old[0] if old else None, status, note, by)
    c.commit()


# ----------------------------------------------------------------- populations (10.1)
SIDES = ["贷方发生额", "借方发生额"]
SIDES_EN = {"贷方发生额": "Credits", "借方发生额": "Debits"}
UNITS = ["分录行", "凭证（同一凭证同一方向合并）"]
UNITS_EN = {"分录行": "Journal line", "凭证（同一凭证同一方向合并）": "Voucher (lines on the "
                                                           "same side combined)"}
TEST_TYPES = ["细节测试", "控制测试"]
EXCLUSION_RULES = {"closing": "期末结转分录（摘要含“结转/结账”）",
                   "negative": "红字或负数分录（单独测试，不进入常规抽样）",
                   "out_of_period": "不属于本期的分录"}


def _component_of(c, eid: int, entity_id: int) -> int | None:
    r = c.execute("SELECT ce.component_id FROM component_entities ce JOIN audit_components a "
                  "ON a.component_id=ce.component_id WHERE a.engagement_id=? AND "
                  "ce.entity_id=?", (eid, entity_id)).fetchone()
    return int(r[0]) if r else None


def population_preview(c, eid: int, entity_id: int, fs_line: str, side: str, unit: str,
                       exclusions: list[str], manual_exclude: list[str] | None = None) -> dict:
    """
    Items of a population from the current journal before it is saved:
    included / excluded with reasons, totals, and the reconciliation of the
    whole side to the trial balance movement of the accounts on that line.
    """
    jds = current_journal(c, eid, entity_id)
    if not jds:
        raise ValueError("该公司尚未导入本期序时账")
    if side not in SIDES or unit not in UNITS:
        raise ValueError("请选择发生额方向和抽样单位")
    lines = [ln for ln in journal_lines(c, jds) if ln.get("fs_line") == fs_line]
    amt_key = "credit" if side == SIDES[0] else "debit"
    side_lines = [ln for ln in lines if abs(ln[amt_key]) >= 0.005]
    manual = {x.strip() for x in (manual_exclude or []) if x.strip()}
    inc, exc = [], []
    for ln in side_lines:
        why = None
        if "out_of_period" in exclusions and not ln.get("in_period", 1):
            why = EXCLUSION_RULES["out_of_period"]
        elif "closing" in exclusions and ln.get("description") and any(
                k in ln["description"] for k in ("结转", "结账")):
            why = EXCLUSION_RULES["closing"]
        elif "negative" in exclusions and ln[amt_key] < 0:
            why = EXCLUSION_RULES["negative"]
        elif ln["voucher_key"] in manual:
            why = "审计人员指定排除"
        (exc if why else inc).append(dict(ln, amount=ln[amt_key], exclusion=why))
    if unit == UNITS[1]:
        grp: dict[str, dict] = {}
        for ln in inc:
            g = grp.setdefault(ln["voucher_key"], dict(ln, amount=0.0, lines=0))
            g["amount"] += ln["amount"]
            g["lines"] += 1
        inc = list(grp.values())
    total_side = round(sum(ln[amt_key] for ln in side_lines if ln.get("in_period", 1)), 2)
    # trial balance movement of the accounts on this line, same side
    ds = intake.current_dataset_id(c, eid, entity_id)
    tb_amt, use, accts = None, None, []
    if ds:
        tb = intake.lines(c, ds)
        line_of = planning.fs_line_of_codes(c, eid, entity_id, tb)
        roots = [ln for ln in tb if not ln.get("parent_code") and not ln.get("auxiliary")
                 and line_of.get(ln["account_code"]) == fs_line]
        use = ("period" if any(ln.get("period_debit") is not None for ln in tb) else
               "ytd" if any(ln.get("ytd_debit") is not None for ln in tb) else None)
        if use and roots:
            tb_amt = round(sum(float(ln.get(f"{use}_{amt_key}") or 0.0) for ln in roots), 2)
            accts = [f"{ln['account_code']} {ln.get('account_name') or ''}" for ln in roots]
    tol = _tb_unit_tol(c, ds) if ds else 0.01
    if tb_amt is None:
        status, note = "无法验证", "科目余额表没有该项目的发生额，或项目未映射"
    elif abs(total_side - tb_amt) <= max(0.01, tol * max(1, len(accts))):
        status, note = "已与科目余额表核对一致", (f"序时账{side} {total_side:,.2f} = 余额表 "
                                           f"{tb_amt:,.2f}（{'、'.join(accts)}）")
    else:
        status, note = "存在差异", (f"序时账{side} {total_side:,.2f}，余额表 {tb_amt:,.2f}，"
                                f"差额 {total_side - tb_amt:,.2f}：总体可能不完整，抽样前需查明")
    return {"jds_id": jds, "included": inc, "excluded": exc,
            "n": len(inc), "amount": round(sum(x["amount"] for x in inc), 2),
            "n_excluded": len(exc), "excluded_amount": round(sum(x["amount"] for x in exc), 2),
            "journal_side_total": total_side, "tb_amount": tb_amt, "tb_accounts": accts,
            "completeness_status": status, "completeness_note": note, "basis": use}


def save_population(c, eid: int, entity_id: int, fs_line: str, side: str, unit: str,
                    exclusions: list[str], by: str, *, objective: str, test_type: str,
                    assertions: list[str], manual_exclude: list[str] | None = None,
                    mark_for_testing: bool = False) -> int:
    """
    Save a population definition and write its items to `transactions`
    (entity_id = audit component, account_code = statement line), replacing
    the previous population for the same component and line. mark_for_testing:
    the auditor decides to test this line, so the sampling run (10.1) selects
    from it even if the scoping data did not flag it.
    """
    if not (objective or "").strip():
        raise ValueError("请填写审计目标")
    if not assertions:
        raise ValueError("请选择相关认定")
    pv = population_preview(c, eid, entity_id, fs_line, side, unit, exclusions, manual_exclude)
    if not pv["included"]:
        raise ValueError("总体中没有项目")
    comp = _component_of(c, eid, entity_id)
    if comp is None:
        raise ValueError("该公司尚未归入审计组成部分（模块 3）")
    if mark_for_testing and not c.execute(
            "SELECT 1 FROM accounts WHERE entity_id=? AND account_code=? AND source='tb'",
            (comp, fs_line)).fetchone():
        raise ValueError("范围确定数据中没有该组成部分的此报表项目：请先在模块 3 生成范围确定数据")
    old = [r[0] for r in c.execute("SELECT population_id FROM populations WHERE "
                                   "engagement_id=? AND component_id=? AND fs_line=? AND "
                                   "is_current=1", (eid, comp, fs_line))]
    if old:
        q = ",".join("?" * len(old))
        c.execute(f"DELETE FROM transactions WHERE population_id IN ({q})", old)
        c.execute(f"UPDATE populations SET is_current=0 WHERE population_id IN ({q})", old)
    per = c.execute("SELECT period_start, period_end FROM journal_datasets WHERE jds_id=?",
                    (pv["jds_id"],)).fetchone()
    pid = c.execute(
        "INSERT INTO populations (engagement_id, entity_id, component_id, jds_id, fs_line, "
        "account_codes, objective, test_type, assertions, sampling_unit, side, period_start, "
        "period_end, n_items, amount, n_excluded, excluded_amount, exclusions, tb_amount, "
        "completeness_status, completeness_note, is_current, created_by, created_at) VALUES "
        "(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?,?)",
        (eid, entity_id, comp, pv["jds_id"], fs_line,
         json.dumps(pv["tb_accounts"], ensure_ascii=False), objective.strip(), test_type,
         json.dumps(assertions, ensure_ascii=False), unit, side, per[0], per[1], pv["n"],
         pv["amount"], pv["n_excluded"], pv["excluded_amount"],
         json.dumps([{"voucher_key": x["voucher_key"], "source_row": x["source_row"],
                      "amount": x["amount"], "reason": x["exclusion"]} for x in pv["excluded"]],
                    ensure_ascii=False), pv["tb_amount"], pv["completeness_status"],
         pv["completeness_note"], by, _now())).lastrowid
    ename = intake.entity_name(c, entity_id)
    rows = []
    for x in pv["included"]:
        rows.append((comp, fs_line, x["voucher_date"], x["voucher_key"], x.get("source_doc"),
                     x["voucher_key"], None, x.get("counterparty"), round(x["amount"], 2),
                     x.get("currency") or "CNY",
                     x["account_code"] if side == SIDES[1] else None,
                     x["account_code"] if side == SIDES[0] else None,
                     "journal", x.get("jline_id"), pid,
                     f"{ename} {x.get('description') or ''}".strip()))
    c.executemany("INSERT INTO transactions (entity_id, account_code, transaction_date, "
                  "document_number, invoice_number, contract_number, bank_reference_number, "
                  "counterparty_id, amount, currency, debit_account, credit_account, source, "
                  "journal_line_id, population_id, description) VALUES "
                  "(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    if mark_for_testing:
        c.execute("UPDATE accounts SET testing_required=1, testing_type=COALESCE("
                  "testing_type, 'Substantive'), testing_reason=? WHERE entity_id=? AND "
                  "account_code=? AND source='tb'",
                  (f"审计人员定义总体（{objective.strip()[:40]}）", comp, fs_line))
    db.log_change(c, eid, "population", f"{ename}/{fs_line}", None, pv["completeness_status"],
                  f"{side}，{unit}，{pv['n']} 项 {pv['amount']:,.2f}；排除 {pv['n_excluded']} 项",
                  by)
    c.commit()
    return int(pid)


def populations(c, eid: int, current_only: bool = True) -> pd.DataFrame:
    return db.read_sql("SELECT p.*, e.entity_name, a.component_name FROM populations p "
                       "LEFT JOIN legal_entities e ON e.entity_id=p.entity_id LEFT JOIN "
                       "audit_components a ON a.component_id=p.component_id WHERE "
                       "p.engagement_id=?" + (" AND p.is_current=1" if current_only else "")
                       + " ORDER BY p.population_id DESC", c, params=(eid,))


# ----------------------------------------------------------------- misstatements (12)
PREFIX = {"审计调整分录": "AJE", "审计重分类分录": "RJE", "列报及披露错报": "DIS"}
REVIEW = ["待复核", "已复核", "需修改"]


def category_of() -> dict[str, str]:
    _, _, fs = intake.reference()
    return {r["line"]: r["category"] for r in fs}


def tb_accounts(c, eid: int, entity_id: int) -> list[dict]:
    """Accounts (no auxiliary rows) of the current TB with their statement line."""
    ds = intake.current_dataset_id(c, eid, entity_id)
    if not ds:
        return []
    tb = intake.lines(c, ds)
    line_of = planning.fs_line_of_codes(c, eid, entity_id, tb)
    return [{"account_code": ln["account_code"], "account_name": ln.get("account_name"),
             "fs_line": line_of.get(ln["account_code"]), "parent_code": ln.get("parent_code")}
            for ln in tb if not ln.get("auxiliary")]


def save_misstatement(c, eid: int, m: dict, lines: list[dict], by: str,
                      mis_id: int | None = None) -> int:
    if m.get("type") not in misstatements.TYPES or m.get("kind") not in misstatements.KINDS:
        raise ValueError("请选择错报类型和性质")
    if m.get("status") not in misstatements.STATUSES:
        raise ValueError("请选择更正状态")
    accts = {a["account_code"]: a for a in tb_accounts(c, eid, m["entity_id"])} \
        if m.get("entity_id") else {}
    clean = []
    for x in lines:
        if not x.get("account_code") or (not x.get("debit") and not x.get("credit")):
            continue
        a = accts.get(str(x["account_code"])) or {}
        clean.append({"account_code": str(x["account_code"]),
                      "account_name": x.get("account_name") or a.get("account_name"),
                      "fs_line": x.get("fs_line") or a.get("fs_line"),
                      "debit": round(float(x.get("debit") or 0), 2),
                      "credit": round(float(x.get("credit") or 0), 2)})
    errs = misstatements.validate(m, clean)
    if m.get("qualitative") and not (m.get("qualitative_reason") or "").strip():
        errs.append("认为性质上可能重大时，请说明原因")
    if errs:
        raise ValueError("；".join(errs))
    comp = _component_of(c, eid, m["entity_id"]) if m.get("entity_id") else None
    cols = ["entity_id", "type", "kind", "description", "amount", "tax_effect",
            "disclosure_effect", "found_by", "evidence_ref", "mgmt_response", "status",
            "qualitative", "qualitative_reason", "prior_year", "auditor_evaluation", "risk_id",
            "source_key"]
    vals = [m.get(k) for k in cols]
    vals[cols.index("qualitative")] = 1 if m.get("qualitative") else 0
    vals[cols.index("prior_year")] = 1 if m.get("prior_year") else 0
    if mis_id:
        old = c.execute("SELECT status, mis_no FROM misstatements WHERE mis_id=? AND "
                        "engagement_id=?", (mis_id, eid)).fetchone()
        if not old:
            raise ValueError("错报不存在")
        c.execute(f"UPDATE misstatements SET {', '.join(k + '=?' for k in cols)}, "
                  "component_id=?, review_status='待复核', reviewed_by=NULL, updated_by=?, "
                  "updated_at=? WHERE mis_id=?", (*vals, comp, by, _now(), mis_id))
        c.execute("DELETE FROM misstatement_lines WHERE mis_id=?", (mis_id,))
        db.log_change(c, eid, "misstatement", old[1], old[0], m["status"], m.get("description"),
                      by)
    else:
        pre = PREFIX[m["kind"]]
        nos = [r[0] for r in c.execute("SELECT mis_no FROM misstatements WHERE engagement_id=? "
                                       "AND mis_no LIKE ?", (eid, f"{pre}-%"))]
        n = max((int(x.split("-")[1]) for x in nos if x.split("-")[1].isdigit()), default=0) + 1
        no = f"{pre}-{n:03d}"
        mis_id = c.execute(f"INSERT INTO misstatements (engagement_id, mis_no, component_id, "
                           f"{', '.join(cols)}, review_status, created_by, created_at, "
                           f"updated_by, updated_at) VALUES (?,?,?,{','.join('?' * len(cols))},"
                           f"'待复核',?,?,?,?)",
                           (eid, no, comp, *vals, by, _now(), by, _now())).lastrowid
        db.log_change(c, eid, "misstatement", no, None, m["status"], m.get("description"), by)
    c.executemany("INSERT INTO misstatement_lines (mis_id, line_no, account_code, account_name, "
                  "fs_line, debit, credit) VALUES (?,?,?,?,?,?,?)",
                  [(mis_id, i + 1, x["account_code"], x["account_name"], x["fs_line"],
                    x["debit"], x["credit"]) for i, x in enumerate(clean)])
    c.commit()
    return int(mis_id)


def review_misstatement(c, eid: int, mis_id: int, status: str, by: str) -> None:
    if status not in REVIEW:
        raise ValueError("复核状态无效")
    no = c.execute("SELECT mis_no, created_by, updated_by FROM misstatements WHERE mis_id=? "
                   "AND engagement_id=?", (mis_id, eid)).fetchone()
    if not no:
        raise ValueError("错报不存在")
    if status == "已复核" and by in (no[1], no[2]):
        raise ValueError("复核人不能是编制人")
    c.execute("UPDATE misstatements SET review_status=?, reviewed_by=? WHERE mis_id=?",
              (status, by, mis_id))
    db.log_change(c, eid, "misstatement_review", no[0], None, status, None, by)
    c.commit()


def misstatement_items(c, eid: int) -> list[dict]:
    df = db.read_sql("SELECT m.*, e.entity_name, a.component_name, r.risk_no FROM "
                     "misstatements m LEFT JOIN legal_entities e ON e.entity_id=m.entity_id "
                     "LEFT JOIN audit_components a ON a.component_id=m.component_id LEFT JOIN "
                     "risks r ON r.risk_id=m.risk_id WHERE m.engagement_id=? ORDER BY m.mis_no",
                     c, params=(eid,))
    lines = db.read_sql("SELECT l.* FROM misstatement_lines l JOIN misstatements m ON "
                        "m.mis_id=l.mis_id WHERE m.engagement_id=? ORDER BY l.mis_id, l.line_no",
                        c, params=(eid,))
    by_m: dict[int, list[dict]] = defaultdict(list)
    for x in _records(lines):
        by_m[int(x["mis_id"])].append(x)
    cat = category_of()
    out = []
    for m in _records(df):
        m["lines"] = by_m.get(int(m["mis_id"]), [])
        m["effects"] = misstatements.effects(m, m["lines"], cat)
        m["component"] = m.get("component_name")
        m["entity"] = m.get("entity_name")
        out.append(m)
    return out


def misstatement_summary(c, eid: int) -> dict:
    mat = db.active_materiality(c, eid) or {}
    return misstatements.summary(misstatement_items(c, eid), mat.get("pm"), mat.get("te"),
                                 mat.get("sad"))


def adjusted_tb(c, eid: int, entity_id: int) -> list[dict]:
    ds = intake.current_dataset_id(c, eid, entity_id)
    if not ds:
        return []
    items = [m for m in misstatement_items(c, eid) if m.get("entity_id") == entity_id
             and m["kind"] != "列报及披露错报"]
    return misstatements.adjusted_tb(intake.lines(c, ds), items)


def selection_kind(sample_type: str | None) -> str:
    return sampling.SELECTION_KIND.get(sample_type or "", sample_type or "")


# ----------------------------------------------------------------- dashboard (spec 6.2)
_AREA_EN = {"跨资料勾稽": "Cross-document checks", "合并勾稽": "Consolidation checks",
            "初步分析": "Preliminary analytics",
            "风险评估": "Risk assessment", "集团审计范围": "Group scoping",
            "客户资料": "Client requests", "抽样总体": "Populations",
            "分录测试": "Journal-entry testing", "错报": "Misstatements",
            "收入与发票核对": "Revenue vs e-invoices", "银行流水": "Bank statements"}


def p1_status(c, eid: int) -> dict:
    """
    Planning and fieldwork figures for the dashboard, with open items pointing
    to the module that resolves them. Counts only - no judgement is made here.
    """
    items: list[dict] = []

    def item(priority, area, text, page, en):
        # text is Chinese; en is the English screen text (service messages quoted
        # inside it, such as check causes, stay as the service wrote them)
        items.append({"priority": priority, "area": area, "area_en": _AREA_EN.get(area, area),
                      "item": text, "item_en": en, "page": page})

    # cross-document checks
    xs = intake.cross_document_checks(c, eid)
    x_bad = [x for x in xs if x["status"] in (tb_checks.FAILED, tb_checks.WARNING)]
    import bank                         # late imports: all three import this module
    import consol
    import einvoice
    for x in x_bad:
        cs = x["check_id"] in consol.CHECK_IDS
        ev = x["check_id"] == "X-11"
        bk = x["check_id"] == "X-12"
        item("High" if x["status"] == tb_checks.FAILED else "Medium",
             "合并勾稽" if cs else "收入与发票核对" if ev else "银行流水" if bk else "跨资料勾稽",
             f"{x['check_id']} {x['check_name']}：{x['cause'] or x['status']}",
             9 if x["check_id"] in ("X-02", "X-11", "X-12") else 3 if cs else 2,
             f"{x['check_id']} {'consolidation' if cs else 'cross-document'} check "
             f"{x['status']}: {x['cause'] or x['status']}")

    # e-invoices (V4.3)
    ev_st = einvoice.status(c, eid)
    if ev_st["files"] and not ev_st["invoices"]:
        item("Medium", "收入与发票核对", "已收到数电票，尚未导入", 9,
             "E-invoices received, not imported")
    ev_changed = einvoice.stale(c, eid)
    if ev_changed:
        item("Medium", "收入与发票核对", "发票核对之后序时账有变化，需重新运行：" + "；".join(ev_changed),
             9, "The journal changed after X-11 ran - re-run it: " + "; ".join(ev_changed))

    # bank statements (V4.4)
    bk_st = bank.status(c, eid)
    if bk_st["files"] and not bk_st["accounts"]:
        item("Medium", "银行流水", "已收到银行流水，尚未导入", 9,
             "Bank statements received, not imported")
    bk_changed = bank.stale(c, eid)
    if bk_changed:
        item("Medium", "银行流水", "银行流水核对之后数据有变化，需重新运行：" + "；".join(bk_changed),
             9, "Data changed after X-12 ran - re-run it: " + "; ".join(bk_changed))
    bf = bank.flags(c, eid)
    bf_open = int((bf["review_status"].isna() | (bf["review_status"] == "待处理")).sum()) \
        if len(bf) else 0
    if bf_open:
        item("High" if ((bf["severity"] == "High") & (bf["review_status"].isna() |
                        (bf["review_status"] == "待处理"))).any() else "Medium",
             "银行流水", f"{bf_open} 条资金流水提示尚未处理", 9,
             f"{bf_open} fund-flow flags open")

    # the client's consolidation (P2)
    cst = consol.status(c, eid)
    waiting = [k for k, v in cst.items() if v["received"] and not v["imported"]]
    if waiting:
        item("Medium", "合并勾稽", "已收到尚未导入：" + "、".join(consol.KINDS[k] for k in waiting),
             3, "Received, not imported: " + ", ".join(consol.KINDS_EN[k] for k in waiting))
    changed = consol.stale(c, eid)
    if changed:
        item("Medium", "合并勾稽", "合并勾稽之后数据有变化，需重新运行：" + "；".join(changed), 3,
             "Data changed after the consolidation checks ran - re-run them: "
             + "; ".join(changed))

    # analytics
    last = planning.get_setting(c, eid, "analytics_findings")
    fu = planning.analytics_followups(c, eid)
    done = set(fu[fu["status"] != "待跟进"]["item_key"]) if len(fu) else set()
    an_items = (last or {}).get("items") or []
    an_open = [f for f in an_items if f["item_key"] not in done]
    if not last:
        item("Medium", "初步分析", "尚未运行初步分析程序", 4,
             "Preliminary analytics not run yet")
    elif an_open:
        item("Medium", "初步分析", f"{len(an_open)} 项分析结果尚未记录跟进", 4,
             f"{len(an_open)} analytics findings without a follow-up")

    # risks
    rk = planning.risks(c, eid)
    to_assess = int((rk["status"] == "待评估").sum()) if len(rk) else 0
    sig = int(rk["is_significant"].sum()) if len(rk) else 0
    for msg in planning.presumption_status(c, eid):
        item("High", "风险评估", msg, 6, f"Presumed risk (CSA 1141): {msg}")
    if to_assess:
        item("Medium", "风险评估", f"{to_assess} 项风险待评估", 6,
             f"{to_assess} risks to assess")
    prompts = [p for p in planning.risk_prompts(c, eid) if p["state"] == "待判断"]
    if prompts:
        item("Low", "风险评估", f"{len(prompts)} 条风险识别提示尚未判断", 6,
             f"{len(prompts)} risk prompts not yet judged")

    # scope (CSA 1401)
    comps = intake.components(c, eid)
    decided = reassess = 0
    if comps:
        ov = planning.scoping_overview(c, eid)
        decided = sum(1 for r in ov["rows"] if r["decision"])
        reassess = sum(1 for r in ov["rows"] if r["decision"] and r["reassess"])
        if decided < len(ov["rows"]):
            item("High", "集团审计范围",
                 f"{len(ov['rows']) - decided} 个组成部分尚未记录重要性判断及工作类型", 7,
                 f"{len(ov['rows']) - decided} components without a significance "
                 f"decision and type of work")
        if reassess:
            item("Medium", "集团审计范围", f"{reassess} 个组成部分的范围判断需重新评估", 7,
                 f"{reassess} component scope decisions to reassess")

    # PBC
    pb = planning.pbc_requests(c, eid)
    outstanding = int((~pb["status"].isin(["已收到", "不适用"])).sum()) if len(pb) else 0
    overdue = int(pb["overdue"].sum()) if len(pb) else 0
    if overdue:
        item("High", "客户资料", f"{overdue} 项资料需求已逾期", 8,
             f"{overdue} client requests overdue")

    # journals and populations
    ents = intake.entities(c, eid)
    with_j = [e for e in ents if current_journal(c, eid, e["entity_id"])]
    pops = populations(c, eid)
    pop_diff = int((pops["completeness_status"] == "存在差异").sum()) if len(pops) else 0
    if pop_diff:
        item("High", "抽样总体", f"{pop_diff} 个抽样总体与科目余额表存在差异，抽样前需查明", 10.1,
             f"{pop_diff} populations differ from the trial balance - resolve before "
             f"sampling")

    # JE flags
    fl = je_flags(c, eid)
    je_open = int(fl["review_status"].isna().sum() + (fl["review_status"] == "待处理").sum()) \
        if len(fl) else 0
    je_high = int(((fl["severity"] == "High") & (fl["review_status"].isna() |
                                                 (fl["review_status"] == "待处理"))).sum()) \
        if len(fl) else 0
    if je_high:
        item("High", "分录测试", f"{je_high} 条高风险分录提示尚未处理", 10.2,
             f"{je_high} high-risk journal-entry flags open")
    elif je_open:
        item("Medium", "分录测试", f"{je_open} 条分录提示尚未处理", 10.2,
             f"{je_open} journal-entry flags open")

    # misstatements
    ms = misstatement_items(c, eid)
    summ = misstatement_summary(c, eid)
    unreviewed = sum(1 for m in ms if m.get("review_status") != "已复核")
    for w in summ["warnings"]:
        item("High", "错报", w, 12, f"Misstatement evaluation (CSA 1251): {w}")
    if unreviewed:
        item("Medium", "错报", f"{unreviewed} 项错报尚未复核", 12,
             f"{unreviewed} misstatements not reviewed")

    return {
        "metrics": {
            "cross_issues": len(x_bad), "analytics_items": len(an_items),
            "consol_imported": sum(v["imported"] for v in cst.values()),
            "consol_issues": sum(1 for x in x_bad if x["check_id"] in consol.CHECK_IDS),
            "consol_stale": bool(changed),
            "einvoices": ev_st["invoices"],
            "einvoice_issues": int(c.execute(
                "SELECT COUNT(*) FROM cross_check_results WHERE engagement_id=? AND "
                "scope='cross' AND check_id='X-11' AND status IN (?,?)",
                (eid, tb_checks.FAILED, tb_checks.WARNING)).fetchone()[0]),
            "bank_accounts": bk_st["accounts"], "bank_txns": bk_st["txns"],
            "bank_issues": int(c.execute(
                "SELECT COUNT(*) FROM cross_check_results WHERE engagement_id=? AND "
                "scope='cross' AND check_id IN ('X-12','B-01','B-02','B-03','B-04') AND "
                "status IN (?,?)", (eid, tb_checks.FAILED, tb_checks.WARNING)).fetchone()[0]),
            "bank_flags": len(bf), "bank_flags_open": bf_open,
            "analytics_open": len(an_open), "analytics_run": bool(last),
            "risks": len(rk), "risks_to_assess": to_assess, "significant_risks": sig,
            "components": len(comps), "components_decided": decided,
            "components_reassess": reassess,
            "pbc": len(pb), "pbc_outstanding": outstanding, "pbc_overdue": overdue,
            "entities": len(ents), "entities_with_journal": len(with_j),
            "populations": len(pops), "populations_with_difference": pop_diff,
            "je_flags": len(fl), "je_open": je_open,
            "misstatements": len(ms), "uncorrected": summ["uncorrected"],
            "uncorrected_net": summ["net_pl"], "misstatements_unreviewed": unreviewed},
        "open_items": items}
