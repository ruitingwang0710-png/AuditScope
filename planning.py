"""
planning.py - Planning services (V4 P1)
=======================================
The steps behind modules 2 (cross-document checks), 3 (FX translation), 4
(preliminary analytics), 6 (risk assessment), 7 (group scope under current
CSA 1401) and 8 (client request list) as plain functions over a SQLite
connection. Engines stay pure (engines/analytics, cross_checks, fx, risk,
group_scoping, pbc); this module reads and writes.

Nothing here decides for the auditor: analytics flag differences, risk
prompts are prompts, scope figures are indicators, and request suggestions
carry the reason they were made. Every judgement is saved with who made it,
when and why.
"""
from __future__ import annotations

import io
import json
import os
import re
from datetime import date

import pandas as pd

import db
import intake
import protect
from engines import analytics, cross_checks, fs_mapping, group_scoping, group_structure
from engines import journal_checks, pbc, risk, tb_checks
from engines.safe_export import text_only
from ingest import reader
from ingest.amounts import UNIT_FACTORS, AmountError, norm_text, parse_amount

_now = intake._now
_records = intake._records


# ----------------------------------------------------------------- settings
def get_setting(c, eid: int, key: str, default=None):
    row = c.execute("SELECT value FROM engagement_settings WHERE engagement_id=? AND key=?",
                    (eid, key)).fetchone()
    return json.loads(row[0]) if row and row[0] else default


def set_setting(c, eid: int, key: str, value, by: str | None, log: bool = True) -> None:
    old = get_setting(c, eid, key)
    c.execute("INSERT INTO engagement_settings (engagement_id, key, value, updated_by, "
              "updated_at) VALUES (?,?,?,?,?) ON CONFLICT(engagement_id, key) DO UPDATE SET "
              "value=excluded.value, updated_by=excluded.updated_by, "
              "updated_at=excluded.updated_at",
              (eid, key, json.dumps(value, ensure_ascii=False), by, _now()))
    if log and old != value:
        db.log_change(c, eid, "setting", key, json.dumps(old, ensure_ascii=False)[:200]
                      if old is not None else None,
                      json.dumps(value, ensure_ascii=False)[:200], "参数修改", by)
    c.commit()


def _entity_ids(c, eid: int) -> dict[str, int]:
    return {e["entity_name"]: e["entity_id"] for e in intake.entities(c, eid)}


def _group_names(c, eid: int) -> dict[str, str]:
    out = {}
    for e in intake.entities(c, eid):
        out[cross_checks.norm(e["entity_name"])] = e["entity_name"]
        if e.get("short_name"):
            out[cross_checks.norm(e["short_name"])] = e["entity_name"]
    return out


def fs_line_of_codes(c, eid: int, entity_id: int, tb_lines: list[dict]) -> dict[str, str]:
    """{TB account code: statement line} from the effective mappings."""
    _, idx, _ = intake.reference()
    eff = intake.coa_mapping.effective_mappings(tb_lines, intake._mapping_rows(c, eid,
                                                                             entity_id))
    out = {}
    for code, m in eff.items():
        ref = idx["by_id"].get(m.get("std_id")) or {}
        line = m.get("fs_line") or ref.get("fs_line")
        if line:
            out[code] = line
    return out


# ----------------------------------------------------------------- FX (X-05)
def save_fx(c, eid: int, entity_id: int, *, closing: float, average: float,
            historical: float, opening_rate: float | None, opening_re_cny: float | None,
            source: str, by: str) -> None:
    if not (source or "").strip():
        raise ValueError("请记录汇率来源（例如中国人民银行公布的人民币汇率中间价及取数日期）")
    for name, r in (("期末汇率", closing), ("平均汇率", average), ("历史汇率", historical)):
        if not r or float(r) <= 0:
            raise ValueError(f"请填写{name}（大于 0）")
    e = intake.entity(c, entity_id)
    old = intake.fx_rate(c, eid, entity_id)
    c.execute("INSERT INTO fx_rates (engagement_id, entity_id, currency, closing_rate, "
              "average_rate, historical_rate, opening_rate, opening_re_cny, rate_source, "
              "updated_by, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?) "
              "ON CONFLICT(engagement_id, entity_id) DO UPDATE SET currency=excluded.currency, "
              "closing_rate=excluded.closing_rate, average_rate=excluded.average_rate, "
              "historical_rate=excluded.historical_rate, opening_rate=excluded.opening_rate, "
              "opening_re_cny=excluded.opening_re_cny, rate_source=excluded.rate_source, "
              "updated_by=excluded.updated_by, updated_at=excluded.updated_at",
              (eid, entity_id, e.get("functional_currency"), float(closing), float(average),
               float(historical), float(opening_rate) if opening_rate else None,
               float(opening_re_cny) if opening_re_cny not in (None, "") else None,
               source.strip(), by, _now()))
    db.log_change(c, eid, "fx_rates", e["entity_name"],
                  f"{old['closing_rate']}/{old['average_rate']}" if old else None,
                  f"{closing}/{average}", f"外币报表折算汇率（来源：{source.strip()}）", by)
    c.commit()


def foreign_entities(c, eid: int) -> list[dict]:
    """Foreign-currency entities with their rates and translated totals (if any)."""
    out = []
    for e in intake.entities(c, eid):
        if (e.get("functional_currency") or "CNY").upper() in intake.CNY:
            continue
        st, basis = intake.statements_cny(c, eid, e)
        out.append({"entity": e, "rates": intake.fx_rate(c, eid, e["entity_id"]),
                    "basis": basis, "statements": st})
    return out


# ----------------------------------------------------------------- client files (X-01, X-03)
_YEAR = re.compile(r"(20\d{2})\s*年")


def _find_header(rows: list[list], words: tuple[str, ...], scan: int = 30
                 ) -> tuple[int | None, int | None]:
    for i, r in enumerate(rows[:scan]):
        for j, v in enumerate(r):
            if norm_text(v).replace(" ", "") in words:
                return i, j
    return None, None


def _unit_factor(rows: list[list], upto: int) -> float:
    text = " ".join(norm_text(v) for r in rows[:upto + 1] for v in r if norm_text(v))
    m = re.search(r"单位[:：]\s*(亿元|万元|千元|元)", text)
    return UNIT_FACTORS.get(m.group(1), 1.0) if m else 1.0


def read_statement(sheet: reader.Sheet) -> dict:
    """Client statement lines: label + closing amount (first amount column)."""
    rows = sheet.rows
    hi, lc = _find_header(rows, ("项目", "报表项目", "资产", "项目名称"))
    if hi is None:
        return {"rows": [], "unit": 1.0, "years": [], "entity": None}
    head = rows[hi]
    ac = next((j for j in range(lc + 1, len(head))
               if re.search(r"期末|本期|本年|余额|金额|\d{4}", norm_text(head[j]))), lc + 1)
    f = _unit_factor(rows, hi)
    out = []
    for i in range(hi + 1, len(rows)):
        r = rows[i]
        label = norm_text(r[lc]) if lc < len(r) else ""
        if not label:
            continue
        try:
            amt = parse_amount(r[ac]) if ac < len(r) else None
        except (AmountError, ValueError):
            amt = None
        if amt is None:
            continue
        out.append({"label": label, "amount": round(amt * f, 2), "source_row": i + 1})
    top = " ".join(norm_text(v) for r in rows[:hi + 1] for v in r if norm_text(v))
    ent = re.search(r"编制单位[:：]\s*(\S+)", top)
    return {"rows": out, "unit": f, "years": [int(y) for y in _YEAR.findall(top)],
            "entity": ent.group(1) if ent else None}


def read_schedule(sheet: reader.Sheet) -> dict:
    """Account schedule: one row per customer / supplier / item with its closing balance."""
    rows = sheet.rows
    hi, nc = _find_header(rows, ("客户名称", "供应商名称", "单位名称", "往来单位", "名称", "项目",
                                 "客户", "供应商"))
    if hi is None:
        return {"rows": [], "title": sheet.name, "entity": None}
    head = rows[hi]
    ac = next((j for j, v in enumerate(head) if re.search(r"期末余额|余额|金额",
                                                          norm_text(v))), None)
    if ac is None:
        return {"rows": [], "title": sheet.name, "entity": None}
    f = _unit_factor(rows, hi)
    out = []
    for i in range(hi + 1, len(rows)):
        r = rows[i]
        name = norm_text(r[nc]) if nc < len(r) else ""
        if not name or re.search(r"合计|总计|小计", name):
            continue
        try:
            amt = parse_amount(r[ac]) if ac < len(r) else None
        except (AmountError, ValueError):
            amt = None
        if amt is None:
            continue
        out.append({"name": name, "amount": round(amt * f, 2), "source_row": i + 1})
    top = " ".join(norm_text(v) for r in rows[:hi] for v in r if norm_text(v))
    ent = re.search(r"编制单位[:：]\s*(\S+)", top)
    return {"rows": out, "title": f"{sheet.name} {top}", "entity": ent.group(1) if ent else None}


def _file_entity(c, eid: int, file_row: dict, found: str | None) -> dict | None:
    if file_row.get("entity_id"):
        return intake.entity(c, int(file_row["entity_id"]))
    if found:
        names = _group_names(c, eid)
        n = names.get(cross_checks.norm(found))
        if n:
            return intake.entity(c, _entity_ids(c, eid)[n])
    return None


# ----------------------------------------------------------------- cross-document checks
def _save_results(c, eid: int, scope: str, ref_id: int | None, entity_id: int | None,
                  ename: str, results: list[dict], by: str | None, source_ref: str) -> None:
    for r in results:
        key = f"{r['check_id']}|{ename}|{r.get('account_code') or ''}|{r.get('field') or ''}"
        c.execute("INSERT INTO cross_check_results (engagement_id, scope, ref_id, entity_id, "
                  "check_id, check_name, status, account_code, field, method, expected, "
                  "actual, difference, source_ref, cause, item_key, run_by, run_at) "
                  "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (eid, scope, ref_id, entity_id, r["check_id"], r["check_name"], r["status"],
                   r.get("account_code"), r.get("field"), r.get("method"), r.get("expected"),
                   r.get("actual"), r.get("difference"),
                   source_ref + (f" 第{r['source_row']}行" if r.get("source_row") else ""),
                   r.get("cause"), key, by, _now()))


def _ins(check_id: str, name: str, cause: str) -> dict:
    return {"check_id": check_id, "check_name": name, "status": tb_checks.INSUFFICIENT,
            "method": "", "cause": cause}


def _workbook(c, f: dict) -> tuple["reader.Workbook | None", str]:
    """A received file, or why it cannot be read: clients also send statements as PDF."""
    if os.path.splitext(f["original_name"])[1].lower() not in reader.SUPPORTED:
        return None, f"{f['original_name']}：不是 Excel 或 CSV 文件，不能自动勾稽"
    try:
        return reader.read_workbook(intake.file_content(c, f["file_id"]), f["original_name"]), ""
    except ValueError as e:
        return None, f"{f['original_name']}：{e}"


def run_cross_checks(c, eid: int, by: str | None = None) -> list[dict]:
    """
    Run X-01, X-03 to X-12 on what has been received and save the results
    (X-02 runs when a journal is confirmed, module 9; X-07 to X-10 are in
    consol.py, X-11 in einvoice.py, X-12 and B-01..B-04 in bank.py). Each
    check that cannot run says which document is missing.
    """
    protect.check_key(c)                   # before the old results go: it reads original files
    c.execute("DELETE FROM cross_check_results WHERE engagement_id=? AND scope='cross'", (eid,))
    files = _records(db.read_sql("SELECT file_id, original_name, doc_type, doc_stage, "
                                 "entity_id, parsing_config FROM source_files WHERE "
                                 "engagement_id=? ORDER BY file_id", c, params=(eid,)))
    prof = intake.get_profile(c) or {}
    fy = int(prof.get("financial_year") or str(prof.get("period_end") or "0000")[:4] or 0)
    ents = intake.entities(c, eid)

    # X-01 client statements vs mapped TB
    fs_files = [f for f in files if f["doc_type"] == "财务报表"]
    if not fs_files:
        _save_results(c, eid, "cross", None, None, "", [_ins(
            "X-01", cross_checks.CHECKS["X-01"], "缺少资料：财务报表")], by, "")
    for f in fs_files:
        wb, why = _workbook(c, f)
        if wb is None:
            _save_results(c, eid, "cross", f["file_id"], None, "", [_ins(
                "X-01", cross_checks.CHECKS["X-01"], why)], by, f["original_name"])
            continue
        cfg = json.loads(f.get("parsing_config") or "{}")
        for sh in wb.sheets:
            got = read_statement(sh)
            e = _file_entity(c, eid, f, got["entity"])
            ref = f"{f['original_name']} / {sh.name}"
            if not got["rows"]:
                continue
            if e is None:
                _save_results(c, eid, "cross", f["file_id"], None, "", [_ins(
                    "X-01", cross_checks.CHECKS["X-01"],
                    f"{ref}：未能确定所属公司，请在“文件”中指定")], by, ref)
                continue
            years = got["years"] + [int(y) for y in _YEAR.findall(f["original_name"])]
            kind = cfg.get("tb_kind") or ("上期" if years and fy and max(years) < fy else "本期")
            ds = intake.current_dataset_id(c, eid, e["entity_id"], kind)
            if not ds:
                res = [_ins("X-01", cross_checks.CHECKS["X-01"],
                            f"{ref}：缺少{e['entity_name']}的{kind}科目余额表")]
            else:
                st = intake.statements(c, eid, e["entity_id"], ds)
                v = c.execute("SELECT version_no FROM tb_datasets WHERE dataset_id=?",
                              (ds,)).fetchone()[0]
                res = cross_checks.fs_vs_mapped(got["rows"], st["lines"], st["totals"])
                for r in res:
                    r["method"] = f"{r['method']}（{kind}科目余额表 v{v}）"
            _save_results(c, eid, "cross", f["file_id"], e["entity_id"], e["entity_name"], res,
                          by, ref)

    # X-03 account schedules vs TB
    sch_files = [f for f in files if f["doc_type"] == "科目组成及明细"]
    if not sch_files:
        _save_results(c, eid, "cross", None, None, "", [_ins(
            "X-03", cross_checks.CHECKS["X-03"], "缺少资料：科目组成及明细")], by, "")
    for f in sch_files:
        wb, why = _workbook(c, f)
        if wb is None:
            _save_results(c, eid, "cross", f["file_id"], None, "", [_ins(
                "X-03", cross_checks.CHECKS["X-03"], why)], by, f["original_name"])
            continue
        for sh in wb.sheets:
            got = read_schedule(sh)
            ref = f"{f['original_name']} / {sh.name}"
            if not got["rows"]:
                continue
            e = _file_entity(c, eid, f, got["entity"])
            ds = intake.current_dataset_id(c, eid, e["entity_id"]) if e else None
            if not ds:
                _save_results(c, eid, "cross", f["file_id"], e["entity_id"] if e else None,
                              e["entity_name"] if e else "", [_ins(
                                  "X-03", cross_checks.CHECKS["X-03"],
                                  f"{ref}：未能确定所属公司或缺少本期科目余额表")], by, ref)
                continue
            tb = intake.lines(c, ds)
            roots = [ln for ln in tb if not ln.get("parent_code") and not ln.get("auxiliary")]
            title = cross_checks.norm(got["title"])
            hit = sorted((ln for ln in roots if ln.get("account_name") and
                          cross_checks.norm(ln["account_name"]) in title),
                         key=lambda ln: -len(ln["account_name"]))
            if not hit:
                res = [_ins("X-03", cross_checks.CHECKS["X-03"],
                            f"{ref}：无法从表名判断对应的科目")]
            else:
                res = cross_checks.schedule_vs_tb(got["rows"], tb, hit[0]["account_code"])
            _save_results(c, eid, "cross", f["file_id"], e["entity_id"], e["entity_name"], res,
                          by, ref)

    # X-04 intercompany balances
    names = _group_names(c, eid)
    bal = []
    for e in ents:
        if not group_structure.in_consolidation(e):
            continue
        ds = intake.current_dataset_id(c, eid, e["entity_id"])
        if not ds:
            continue
        tb = intake.lines(c, ds)
        bal += cross_checks.ic_balances(e["entity_name"], tb,
                                        fs_line_of_codes(c, eid, e["entity_id"], tb), names)
    import consol                       # late import: consol imports this module
    bal += consol.ic_detail_balances(c, eid, {(b["entity"], b["counterparty"]) for b in bal})
    ic = cross_checks.intercompany(bal)
    set_setting(c, eid, "ic_rows", ic["rows"], by, log=False)
    _save_results(c, eid, "cross", None, None, "集团", ic["results"], by, "各公司科目余额表")

    # X-05 translation of foreign operations
    for fe in foreign_entities(c, eid):
        e = fe["entity"]
        if fe["basis"] == "none":
            continue
        if fe["basis"] == "untranslated":
            r = _ins("X-05", "外币报表折算", f"{e['entity_name']}（{e.get('functional_currency')}）"
                                         "缺少折算汇率，集团汇总不完整")
        else:
            fx = fe["statements"]["fx"]
            r = {"check_id": "X-05", "check_name": "外币报表折算", "status": tb_checks.PASSED,
                 "method": "资产负债按期末汇率、损益按平均汇率、权益按历史汇率（第19号）",
                 "account_code": e.get("functional_currency"),
                 "actual": fx["translation_difference"],
                 "cause": f"折算差额 {fx['translation_difference']:,.2f} 计入其他综合收益；"
                          f"汇率来源：{fe['rates'].get('rate_source')}"
                          + ("；" + "；".join(fe["statements"]["flags"])
                             if fe["statements"]["flags"] else "")}
            if fe["statements"]["flags"]:
                r["status"] = tb_checks.WARNING
        _save_results(c, eid, "cross", None, e["entity_id"], e["entity_name"], [r], by,
                      "汇率表")

    # X-06 trial balances vs group structure
    if not ents:
        _save_results(c, eid, "cross", None, None, "", [_ins(
            "X-06", "科目余额表公司与集团架构一致", "缺少资料：集团架构及子公司清单")], by, "")
    else:
        res = []
        for e in ents:
            has = intake.current_dataset_id(c, eid, e["entity_id"])
            inside = group_structure.in_consolidation(e)
            if inside and not has:
                res.append({"check_id": "X-06", "check_name": "科目余额表公司与集团架构一致",
                            "status": tb_checks.WARNING, "method": "合并范围内公司均有科目余额表",
                            "account_code": e["entity_name"],
                            "cause": f"{e['entity_name']} 在合并范围内，尚未收到本期科目余额表"})
            elif has and not inside:
                res.append({"check_id": "X-06", "check_name": "科目余额表公司与集团架构一致",
                            "status": tb_checks.WARNING, "method": "合并范围内公司均有科目余额表",
                            "account_code": e["entity_name"],
                            "cause": f"{e['entity_name']} 不在合并范围，但导入了科目余额表"})
        if not res:
            res.append({"check_id": "X-06", "check_name": "科目余额表公司与集团架构一致",
                        "status": tb_checks.PASSED, "method": "合并范围内公司均有科目余额表",
                        "cause": f"{len(ents)} 家公司"})
        _save_results(c, eid, "cross", None, None, "集团", res, by, "集团架构及子公司清单")

    db.log_change(c, eid, "cross_checks", "run", None, _now(), "运行跨文件勾稽", by)
    consol.run_checks(c, eid, by)       # X-07 .. X-10 (V4.2)
    import einvoice                     # X-11 (V4.3); late import: it imports this module
    einvoice.run_check(c, eid, by)
    import bank                         # X-12, B-01..B-04 (V4.4)
    bank.run_check(c, eid, by)
    c.commit()
    return cross_results(c, eid).to_dict("records")


def cross_results(c, eid: int, scope: str = "cross") -> pd.DataFrame:
    return db.read_sql(
        "SELECT r.result_id, r.ref_id, r.entity_id, e.entity_name, r.check_id, r.check_name, "
        "r.status, "
        "r.account_code, r.field, r.method, r.expected, r.actual, r.difference, r.source_ref, "
        "r.cause, r.item_key, r.run_by, r.run_at, f.mgmt_explanation, f.auditor_response, "
        "f.follow_up_status FROM cross_check_results r LEFT JOIN legal_entities e "
        "ON e.entity_id=r.entity_id LEFT JOIN validation_followups f ON "
        "f.engagement_id=r.engagement_id AND f.item_key=r.item_key "
        "WHERE r.engagement_id=? AND r.scope=? ORDER BY r.check_id, r.result_id", c,
        params=(eid, scope))


def ic_rows(c, eid: int) -> list[dict]:
    return get_setting(c, eid, "ic_rows", []) or []


# ----------------------------------------------------------------- analytics (module 4)
FOLLOW_STATUSES = ["待跟进", "已获取解释", "已关联风险", "无需进一步程序", "已关闭"]
FOLLOW_STATUSES_EN = {"待跟进": "Open", "已获取解释": "Explanation obtained",
                      "已关联风险": "Linked to a risk", "无需进一步程序": "No further work",
                      "已关闭": "Closed"}
COMPARE_BASES = ["上期科目余额表", "本期期初余额"]


def analytics_params(c, eid: int) -> dict:
    return {**analytics.DEFAULT, **(get_setting(c, eid, "analytics", {}) or {})}


def _prior(c, eid: int, entity_id: int, basis: str) -> tuple[dict | None, list | None]:
    if basis != COMPARE_BASES[0]:
        return None, None
    ds = intake.current_dataset_id(c, eid, entity_id, "上期")
    if not ds:
        return None, None
    return intake.statements(c, eid, entity_id, ds), intake.lines(c, ds)


def entity_analysis(c, eid: int, entity_id: int, basis: str = COMPARE_BASES[0],
                    params: dict | None = None) -> dict | None:
    e = intake.entity(c, entity_id)
    cur, _ = intake.statements_cny(c, eid, e)
    if not cur:
        return None
    prior, prior_tb = _prior(c, eid, entity_id, basis)
    p = params or analytics_params(c, eid)
    out = analytics.analyse(cur, prior, p, intake.lines(c, cur["dataset_id"]), prior_tb)
    out["basis"] = basis if prior else (COMPARE_BASES[1] if basis == COMPARE_BASES[1] else
                                        "无上期科目余额表，资产负债表项目与期初余额比较")
    out["statements"] = cur
    return out


def group_analysis(c, eid: int, params: dict | None = None) -> dict:
    """Group level: contributions, structure and ratios of the pre-elimination sum."""
    p = params or analytics_params(c, eid)
    per, missing_prior, used = {}, [], []
    lines_sum: dict[tuple, dict] = {}
    prior_sum: dict[tuple, dict] = {}
    for e in intake.entities(c, eid):
        if not group_structure.in_consolidation(e):
            continue
        st, basis = intake.statements_cny(c, eid, e)
        if not st or basis == "untranslated":
            continue
        used.append(e["entity_name"])
        per[e["entity_name"]] = st["totals"]
        for ln in st["lines"]:
            k = (ln["statement"], ln["line"])
            agg = lines_sum.setdefault(k, {**ln, "amount": 0.0, "opening_amount": 0.0,
                                           "net": 0.0, "accounts": []})
            agg["amount"] += ln["amount"]
            agg["opening_amount"] += ln.get("opening_amount") or 0.0
        pr, _ = _prior(c, eid, e["entity_id"], COMPARE_BASES[0])
        if pr is None or not analytics.has_pl(pr["lines"]):
            missing_prior.append(e["entity_name"])
        else:
            for ln in pr["lines"]:
                k = (ln["statement"], ln["line"])
                agg = prior_sum.setdefault(k, {**ln, "amount": 0.0, "opening_amount": 0.0})
                agg["amount"] += ln["amount"]
    cur_lines = sorted(lines_sum.values(), key=lambda x: (x["statement"] != "BS",
                                                          x.get("order", 0)))
    cur = {"lines": cur_lines, "totals": fs_mapping.totals(cur_lines), "reclass": []}
    prior = None
    if used and not missing_prior and prior_sum:
        pl = list(prior_sum.values())
        prior = {"lines": pl, "totals": fs_mapping.totals(pl)}
    out = analytics.analyse(cur, prior, p)
    out["contributions"] = analytics.contributions(per)
    out["used"] = used
    if missing_prior:
        out["insufficient"].append({
            "item": "集团层面同比", "detail": "以下公司没有包含损益的上期科目余额表，集团汇总不作同比："
                                       + "、".join(missing_prior)})
    out["basis"] = "抵销前汇总（不是合并报表）"
    return out


def findings(analysis: dict, scope: str) -> list[dict]:
    """Items worth following up, each with a stable key."""
    out = []
    for r in analysis["comparisons"]:
        if r.get("significant"):
            pct = f"{r['change_pct']:+.1f}%" if r.get("change_pct") is not None else (
                r.get("note") or "")
            out.append({"item_key": f"{scope}|CMP|{r['line']}", "scope": scope,
                        "kind": "重大变动", "item": r["line"],
                        "detail": f"{r.get('comparative') or 0:,.0f} → {r['current']:,.0f}"
                                  f"（{r['change']:+,.0f}，{pct}；比较基础：{r['basis']}）"})
    for r in analysis["relationships"]:
        out.append({"item_key": f"{scope}|REL|{r['key']}", "scope": scope,
                    "kind": "异常财务关系", "item": r["item"], "detail": r["detail"]})
    for r in analysis["opposite"]:
        out.append({"item_key": f"{scope}|OPP|{r['line']}|{r['detail'][:40]}",
                    "scope": scope, "kind": "余额方向异常", "item": r["line"],
                    "detail": r["detail"]})
    for r in analysis["account_changes"]:
        out.append({"item_key": f"{scope}|ACC|{r['account_code']}", "scope": scope,
                    "kind": "新增或消失科目",
                    "item": f"{r['account_code']} {r['account_name'] or ''}",
                    "detail": r["change"]})
    return out


def run_analytics(c, eid: int, by: str | None, basis: str = COMPARE_BASES[0]) -> dict:
    """Recompute every entity and the group; save the list of findings (for the dashboard)."""
    p = analytics_params(c, eid)
    allf, per = [], {}
    for e in intake.entities(c, eid):
        a = entity_analysis(c, eid, e["entity_id"], basis, p)
        if a:
            per[e["entity_name"]] = a
            allf += findings(a, e["entity_name"])
    g = group_analysis(c, eid, p)
    allf += findings(g, "集团")
    set_setting(c, eid, "analytics_findings", {"run_at": _now(), "by": by, "basis": basis,
                                               "items": allf}, by, log=False)
    db.log_change(c, eid, "analytics", "run", None, _now(),
                  f"初步分析程序：{len(allf)} 项需关注（比较基础：{basis}）", by)
    c.commit()
    return {"entities": per, "group": g, "findings": allf}


def analytics_followups(c, eid: int) -> pd.DataFrame:
    return db.read_sql("SELECT * FROM analytics_followups WHERE engagement_id=?", c,
                       params=(eid,))


def check_analytics_followup(status: str, analysis: str | None) -> None:
    if status not in FOLLOW_STATUSES:
        raise ValueError("跟进状态无效")
    if status in ("无需进一步程序", "已关闭") and not (analysis or "").strip():
        raise ValueError("关闭或认为无需进一步程序时，请记录审计人员分析")


def save_analytics_followup(c, eid: int, f: dict, mgmt: str | None, analysis: str | None,
                            status: str, risk_id: int | None, procedure: str | None,
                            by: str) -> None:
    check_analytics_followup(status, analysis)
    old = c.execute("SELECT status FROM analytics_followups WHERE engagement_id=? AND "
                    "item_key=?", (eid, f["item_key"])).fetchone()
    c.execute("INSERT INTO analytics_followups (engagement_id, item_key, scope, item, stage, "
              "mgmt_explanation, auditor_analysis, status, risk_id, further_procedure, "
              "updated_by, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?) "
              "ON CONFLICT(engagement_id, item_key) DO UPDATE SET "
              "mgmt_explanation=excluded.mgmt_explanation, "
              "auditor_analysis=excluded.auditor_analysis, status=excluded.status, "
              "risk_id=excluded.risk_id, further_procedure=excluded.further_procedure, "
              "updated_by=excluded.updated_by, updated_at=excluded.updated_at",
              (eid, f["item_key"], f["scope"], f["item"], analytics.STAGES[0], mgmt, analysis,
               status, risk_id, procedure, by, _now()))
    db.log_change(c, eid, "analytics_followup", f["item_key"], old[0] if old else None, status,
                  analysis, by)
    c.commit()


# ----------------------------------------------------------------- risk (module 6)
GROUP_ID = 0           # entity_understanding rows for the group as a whole
RISK_STATUSES = ["待评估", "已评估", "已应对", "已关闭"]
RISK_STATUSES_EN = {"待评估": "To assess", "已评估": "Assessed", "已应对": "Responded",
                    "已关闭": "Closed"}


def understanding(c, eid: int) -> pd.DataFrame:
    return db.read_sql("SELECT * FROM entity_understanding WHERE engagement_id=?", c,
                       params=(eid,))


def save_understanding(c, eid: int, entity_id: int, topic: str, content: str,
                       source: str | None, by: str) -> None:
    if topic not in risk.UNDERSTANDING_TOPICS:
        raise ValueError("主题无效")
    c.execute("INSERT INTO entity_understanding (engagement_id, entity_id, topic, content, "
              "source, updated_by, updated_at) VALUES (?,?,?,?,?,?,?) "
              "ON CONFLICT(engagement_id, entity_id, topic) DO UPDATE SET "
              "content=excluded.content, source=excluded.source, "
              "updated_by=excluded.updated_by, updated_at=excluded.updated_at",
              (eid, entity_id, topic, content, source, by, _now()))
    db.log_change(c, eid, "understanding", f"{entity_id}/{topic}", None, "已记录", source, by)
    c.commit()


def risks(c, eid: int) -> pd.DataFrame:
    df = db.read_sql("SELECT r.*, e.entity_name, a.component_name FROM risks r "
                     "LEFT JOIN legal_entities e ON e.entity_id=r.entity_id "
                     "LEFT JOIN audit_components a ON a.component_id=r.component_id "
                     "WHERE r.engagement_id=? ORDER BY r.risk_no", c, params=(eid,))
    return df


def _risk_dicts(c, eid: int) -> list[dict]:
    out = _records(risks(c, eid))
    for r in out:
        r["assertions"] = json.loads(r["assertions"] or "[]")
        r["entity"] = r.get("entity_name")
    return out


def save_risk(c, eid: int, r: dict, by: str, risk_id: int | None = None) -> int:
    errs = risk.validate_risk(r)
    if r.get("rebutted") and not (r.get("rebuttal_reason") or "").strip():
        errs.append("认为收入确认舞弊风险假定不适用时，必须记录判断依据（第1141号）")
    if r.get("kind") == risk.OVERRIDE and r.get("status") == "已关闭":
        errs.append("管理层凌驾于控制之上的风险在每项审计业务中均存在，不能关闭，只能记录应对")
    if errs:
        raise ValueError("；".join(errs))
    cols = ["level", "kind", "title", "description", "entity_id", "component_id", "fs_line",
            "account_code", "inherent_risk", "control_risk", "is_significant",
            "significance_reason", "is_fraud", "rebutted", "rebuttal_reason", "source",
            "prompt_key", "response", "procedures", "test_results", "findings", "status"]
    vals = [r.get(k) for k in cols]
    vals[cols.index("is_significant")] = 1 if r.get("is_significant") else 0
    vals[cols.index("is_fraud")] = 1 if r.get("is_fraud") else 0
    vals[cols.index("rebutted")] = 1 if r.get("rebutted") else 0
    vals[cols.index("status")] = r.get("status") or "待评估"
    assertions = json.dumps(r.get("assertions") or [], ensure_ascii=False)
    if risk_id:
        old = c.execute("SELECT status, inherent_risk, is_significant FROM risks WHERE "
                        "risk_id=? AND engagement_id=?", (risk_id, eid)).fetchone()
        if not old:
            raise ValueError("风险不存在")
        c.execute(f"UPDATE risks SET {', '.join(k + '=?' for k in cols)}, assertions=?, "
                  "updated_by=?, updated_at=? WHERE risk_id=?",
                  (*vals, assertions, by, _now(), risk_id))
        db.log_change(c, eid, "risk", str(risk_id), f"{old[0]}/{old[1]}/{old[2]}",
                      f"{vals[-1]}/{r.get('inherent_risk')}/{vals[cols.index('is_significant')]}",
                      r.get("title"), by)
    else:
        nos = [x[0] for x in c.execute("SELECT risk_no FROM risks WHERE engagement_id=?",
                                       (eid,))]
        n = max((int(x.split("-")[1]) for x in nos if x and x.split("-")[-1].isdigit()),
                default=0) + 1
        cur = c.execute(f"INSERT INTO risks (engagement_id, risk_no, {', '.join(cols)}, "
                        "assertions, created_by, created_at, updated_by, updated_at) VALUES "
                        f"(?,?,{','.join('?' * len(cols))},?,?,?,?,?)",
                        (eid, f"R-{n:03d}", *vals, assertions, by, _now(), by, _now()))
        risk_id = cur.lastrowid
        db.log_change(c, eid, "risk", str(risk_id), None, vals[-1], r.get("title"), by)
    c.commit()
    sync_scoping_risk(c, eid)
    return int(risk_id)


def add_presumed_risks(c, eid: int, by: str) -> list[int]:
    """Record the two CSA 1141 matters if they are not yet in the register (unassessed)."""
    have = {r["kind"] for r in _risk_dicts(c, eid)}
    out = []
    if risk.OVERRIDE not in have:
        out.append(save_risk(c, eid, {
            "level": "财务报表层次", "kind": risk.OVERRIDE, "title": risk.OVERRIDE,
            "description": "管理层处于能够凌驾于控制之上的独特地位，该风险在所有被审计单位均存在",
            "is_significant": 1, "is_fraud": 1,
            "significance_reason": "第1141号：舞弊导致的重大错报风险按特别风险处理",
            "source": "第1141号", "status": "待评估"}, by))
    if risk.REVENUE_FRAUD not in have:
        out.append(save_risk(c, eid, {
            "level": "认定层次", "kind": risk.REVENUE_FRAUD, "title": risk.REVENUE_FRAUD,
            "description": "第1141号假定收入确认存在舞弊风险；需评价哪些收入类型、交易或认定导致该风险，"
                           "如认为不适用应记录理由",
            "fs_line": "营业收入", "assertions": ["发生", "截止"], "is_significant": 1,
            "is_fraud": 1, "significance_reason": "第1141号：舞弊导致的重大错报风险按特别风险处理",
            "source": "第1141号", "status": "待评估"}, by))
    return out


def risk_prompts(c, eid: int) -> list[dict]:
    """Prompts per entity, marked when already in the register or dismissed."""
    mat = db.active_materiality(c, eid)
    pm = mat["pm"] if mat else None
    params = {**risk.DEFAULT, **(get_setting(c, eid, "risk_params", {}) or {})}
    dismissed = get_setting(c, eid, "risk_prompts_dismissed", {}) or {}
    used = {r["prompt_key"] for r in _risk_dicts(c, eid) if r.get("prompt_key")}
    je = db.read_sql("SELECT entity_id, rule, COUNT(*) AS n FROM je_flags WHERE "
                     "engagement_id=? GROUP BY entity_id, rule", c, params=(eid,))
    ic = ic_rows(c, eid)
    out = []
    for e in intake.entities(c, eid):
        a = entity_analysis(c, eid, e["entity_id"])
        if not a:
            continue
        jc = {r["rule"]: int(r["n"]) for r in _records(je[je["entity_id"] == e["entity_id"]])}
        n_ic = sum(1 for r in ic if e["entity_name"] in (r["company_a"], r["company_b"]))
        for p in risk.prompts(e["entity_name"], a, a["statements"], pm, params, jc, None, n_ic):
            p["entity_id"] = e["entity_id"]
            p["state"] = ("已转为风险" if p["key"] in used else
                          "已忽略" if p["key"] in dismissed else "待判断")
            p["dismiss_reason"] = dismissed.get(p["key"])
            out.append(p)
    return out


def dismiss_prompt(c, eid: int, key: str, reason: str, by: str) -> None:
    if not (reason or "").strip():
        raise ValueError("请说明不作为风险的理由")
    d = get_setting(c, eid, "risk_prompts_dismissed", {}) or {}
    d[key] = reason.strip()
    set_setting(c, eid, "risk_prompts_dismissed", d, by)


def presumption_status(c, eid: int) -> list[str]:
    return risk.presumption_issues(_risk_dicts(c, eid))


_RATING = {"高": "High", "中": "Medium", "低": "Low"}


def sync_scoping_risk(c, eid: int) -> int:
    """
    Copy the assessed risks to the scoping data (components / accounts rows
    generated from the TBs), so the scoping and sampling modules see them.
    Only assessed risks count; nothing is rated by the system.
    """
    rs = [r for r in _risk_dicts(c, eid) if r.get("status") != "已关闭"
          and (r.get("inherent_risk") or r.get("is_significant"))]
    comps = intake.components(c, eid)
    n = 0
    for comp in comps:
        cid = int(comp["component_id"])
        mine = [r for r in rs if r.get("component_id") == cid or
                (r.get("entity_name") and r["entity_name"] in comp["entities"])]
        rating = risk.component_risk(mine)
        if rating:
            n += c.execute("UPDATE components SET risk_rating=? WHERE entity_id=? AND "
                           "source='tb'", (rating, cid)).rowcount
        for r in mine:
            if not r.get("fs_line"):
                continue
            ar = "High" if r.get("is_significant") else _RATING.get(r.get("inherent_risk"))
            if ar:
                c.execute("UPDATE accounts SET risk_rating=? WHERE entity_id=? AND "
                          "account_code=? AND source='tb' AND (risk_rating IS NULL OR "
                          "risk_rating IN ('Not assessed','Low') OR ?='High')",
                          (ar, cid, r["fs_line"], ar))
    c.commit()
    return n


# ----------------------------------------------------------------- scope (module 7)
def scoping_params(c, eid: int) -> dict:
    return {**group_scoping.DEFAULT, **(get_setting(c, eid, "scoping", {}) or {})}


def _component_totals(c, eid: int) -> tuple[dict[str, dict], dict[str, dict], list[str]]:
    """{component: totals}, {component: {line: amount}} in RMB, notes."""
    ents = {e["entity_name"]: e for e in intake.entities(c, eid)}
    tots, lines, notes = {}, {}, []
    for comp in intake.components(c, eid):
        t: dict[str, float] = {}
        la: dict[str, float] = {}
        for n in comp["entities"]:
            e = ents.get(n)
            st, basis = intake.statements_cny(c, eid, e) if e else (None, "none")
            if not st:
                notes.append(f"{n}：无科目余额表")
                continue
            if basis == "untranslated":
                notes.append(f"{n}：外币报表尚未折算，未计入")
                continue
            for k, v in st["totals"].items():
                t[k] = t.get(k, 0.0) + v
            for ln in st["lines"]:
                if ln["line"] != fs_mapping.UNMAPPED_LINE:
                    la[ln["line"]] = la.get(ln["line"], 0.0) + ln["amount"]
        tots[comp["component_name"]] = t
        lines[comp["component_name"]] = la
    return tots, lines, notes


def current_decisions(c, eid: int) -> dict[int, dict]:
    df = db.read_sql("SELECT * FROM scoping_decisions WHERE engagement_id=? AND is_current=1",
                     c, params=(eid,))
    out = {}
    for r in _records(df):
        r["shares"] = json.loads(r["shares"] or "{}")
        r["significant_risks"] = json.loads(r["significant_risks"] or "[]")
        out[int(r["component_id"])] = r
    return out


def scoping_overview(c, eid: int) -> dict:
    """Per component: shares, pointer, significant risks and the current decision."""
    p = scoping_params(c, eid)
    tots, line_amts, notes = _component_totals(c, eid)
    group_tot: dict[str, float] = {}
    for t in tots.values():
        for k, v in t.items():
            group_tot[k] = group_tot.get(k, 0.0) + v
    all_t = list(tots.values())
    dec = current_decisions(c, eid)
    rs = [r for r in _risk_dicts(c, eid) if r.get("is_significant") and r.get("status") != "已关闭"]
    ic = ic_rows(c, eid)
    events = _scope_events(c, eid)
    rows = []
    for comp in intake.components(c, eid):
        name = comp["component_name"]
        cid = int(comp["component_id"])
        t = tots.get(name, {})
        sh = group_scoping.shares(t, group_tot, all_t) if t else {}
        hit, why = group_scoping.financial_pointer(sh, p) if t else (False, "无财务数据")
        sig = [f"{r['risk_no']} {r['title']}" for r in rs if r.get("component_id") == cid or
               (r.get("entity_name") and r["entity_name"] in comp["entities"])]
        d = dec.get(cid)
        rows.append({
            "component_id": cid, "component": name, "entities": comp["entities"],
            "status": comp.get("status"), "totals": t, "shares": sh, "pointer": hit,
            "pointer_text": why, "significant_risks": sig,
            "intercompany": sum(1 for r in ic if set(comp["entities"]) &
                                {r["company_a"], r["company_b"]}),
            "decision": d,
            "reassess": group_scoping.reassessment(d["decided_at"] if d else None,
                                                   [(ts, desc) for ts, desc, who in events
                                                    if who is None or who & set(
                                                        comp["entities"])])})
    return {"rows": rows, "group_totals": group_tot, "notes": notes, "params": p,
            "line_amounts": line_amts}


def _scope_events(c, eid: int) -> list[tuple[str, str, set | None]]:
    """(timestamp, description, entities affected or None for all) since decisions."""
    ev = []
    for r in c.execute("SELECT d.confirmed_at, e.entity_name, d.version_no FROM tb_datasets d "
                       "JOIN legal_entities e ON e.entity_id=d.entity_id WHERE "
                       "d.engagement_id=? AND d.tb_kind='本期' AND d.version_no>1", (eid,)):
        ev.append((r[0], f"{r[1]} 科目余额表更新为 v{r[2]}", {r[1]}))
    for r in c.execute("SELECT created_at, version_id FROM materiality_versions WHERE "
                       "engagement_id=?", (eid,)):
        ev.append((r[0], f"重要性水平新版本（v{r[1]}）", None))
    for r in c.execute("SELECT r.created_at, r.risk_no, r.title, e.entity_name FROM risks r "
                       "LEFT JOIN legal_entities e ON e.entity_id=r.entity_id WHERE "
                       "r.engagement_id=? AND r.is_significant=1", (eid,)):
        ev.append((r[0], f"新识别的特别风险 {r[1]} {r[2]}", {r[3]} if r[3] else None))
    for r in c.execute("SELECT a.updated_at, e.entity_name FROM component_auditors a JOIN "
                       "component_entities ce ON ce.component_id=a.component_id JOIN "
                       "legal_entities e ON e.entity_id=ce.entity_id WHERE a.engagement_id=?",
                       (eid,)):
        ev.append((r[0], "组成部分注册会计师工作情况变化", {r[1]}))
    for r in c.execute("SELECT changed_at, object_key, note FROM review_logs WHERE "
                       "engagement_id=? AND object_type IN ('entity_scope','entities')",
                       (eid,)):
        ev.append((r[0], f"合并范围变化：{r[1]}", None))
    return ev


def save_decision(c, eid: int, component_id: int, d: dict, by: str) -> int:
    mat = db.active_materiality(c, eid)
    errs = group_scoping.validate(d, mat["pm"] if mat else None)
    cur = current_decisions(c, eid).get(component_id)
    if cur and not (d.get("change_reason") or "").strip():
        errs.append("修改已有范围判断时，请记录修改依据")
    if d.get("component_te") and d.get("component_materiality") and \
            float(d["component_te"]) > float(d["component_materiality"]):
        errs.append("组成部分实际执行的重要性不应高于组成部分重要性")
    if errs:
        raise ValueError("；".join(errs))
    ov = {r["component_id"]: r for r in scoping_overview(c, eid)["rows"]}.get(component_id, {})
    v = (c.execute("SELECT COALESCE(MAX(version_no),0) FROM scoping_decisions WHERE "
                   "engagement_id=? AND component_id=?", (eid, component_id)).fetchone()[0] + 1)
    c.execute("UPDATE scoping_decisions SET is_current=0 WHERE engagement_id=? AND "
              "component_id=?", (eid, component_id))
    sig = group_scoping.classify(bool(d["financial_significance"]),
                                 bool(d["risk_significance"]))
    cur_id = c.execute(
        "INSERT INTO scoping_decisions (engagement_id, component_id, version_no, is_current, "
        "shares, financial_pointer, financial_significance, risk_significance, significance, "
        "significant_risks, other_factors, work_type, specific_scope, component_materiality, "
        "component_te, reporting_threshold, rationale, change_reason, materiality_version_id, "
        "decided_by, decided_at) VALUES (?,?,?,1,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (eid, component_id, v, json.dumps(ov.get("shares") or {}, ensure_ascii=False),
         ov.get("pointer_text"), 1 if d["financial_significance"] else 0,
         1 if d["risk_significance"] else 0, sig,
         json.dumps(ov.get("significant_risks") or [], ensure_ascii=False),
         d.get("other_factors"), d["work_type"], d.get("specific_scope"),
         d.get("component_materiality") or None, d.get("component_te") or None,
         d.get("reporting_threshold") or None, d["rationale"], d.get("change_reason"),
         mat.get("version_id") if mat else None, by, _now())).lastrowid
    # keep the P0 component significance in step with the decision
    c.execute("UPDATE audit_components SET significance=?, significance_reason=? WHERE "
              "component_id=?", (sig, d["rationale"], component_id))
    db.log_change(c, eid, "scope_decision", ov.get("component") or str(component_id),
                  f"v{v - 1} {cur['work_type']}" if cur else None, f"v{v} {d['work_type']}",
                  d.get("change_reason") or d["rationale"], by)
    c.commit()
    return int(cur_id)


def decision_history(c, eid: int) -> pd.DataFrame:
    return db.read_sql("SELECT a.component_name, d.version_no, d.is_current, d.significance, "
                       "d.work_type, d.specific_scope, d.component_materiality, "
                       "d.component_te, d.reporting_threshold, d.rationale, d.change_reason, "
                       "d.decided_by, d.decided_at FROM scoping_decisions d LEFT JOIN "
                       "audit_components a ON a.component_id=d.component_id WHERE "
                       "d.engagement_id=? ORDER BY a.component_name, d.version_no DESC", c,
                       params=(eid,))


def scope_coverage(c, eid: int) -> dict:
    ov = scoping_overview(c, eid)
    rows = [{"component": r["component"],
             "work_type": r["decision"]["work_type"] if r["decision"] else None,
             "totals": r["totals"]} for r in ov["rows"]]
    mat = db.active_materiality(c, eid)
    return {"coverage": group_scoping.coverage(rows, ov["group_totals"]),
            "uncovered": group_scoping.uncovered_lines(rows, ov["line_amounts"],
                                                       mat["pm"] if mat else None),
            "undecided": [r["component"] for r in rows if not r["work_type"]]}


AUDITOR_FIELDS = ["firm", "partner", "competence", "independence", "communications",
                  "work_assigned", "component_materiality", "reporting_threshold", "status",
                  "involvement", "findings", "open_matters"]
AUDITOR_STATUSES = ["未开始", "已发出集团审计指令", "执行中", "已提交报告", "集团项目组已复核"]


def component_auditors(c, eid: int) -> pd.DataFrame:
    return db.read_sql("SELECT a.component_name, x.* FROM component_auditors x JOIN "
                       "audit_components a ON a.component_id=x.component_id WHERE "
                       "x.engagement_id=?", c, params=(eid,))


def save_component_auditor(c, eid: int, component_id: int, data: dict, by: str) -> None:
    if not (data.get("firm") or "").strip():
        raise ValueError("请填写组成部分审计机构")
    vals = [data.get(k) for k in AUDITOR_FIELDS]
    c.execute(f"INSERT INTO component_auditors (component_id, engagement_id, "
              f"{', '.join(AUDITOR_FIELDS)}, updated_by, updated_at) VALUES "
              f"(?,?,{','.join('?' * len(AUDITOR_FIELDS))},?,?) ON CONFLICT(engagement_id, "
              f"component_id) DO UPDATE SET "
              + ", ".join(f"{k}=excluded.{k}" for k in AUDITOR_FIELDS)
              + ", updated_by=excluded.updated_by, updated_at=excluded.updated_at",
              (component_id, eid, *vals, by, _now()))
    db.log_change(c, eid, "component_auditor", str(component_id), None, data.get("status"),
                  data.get("firm"), by)
    c.commit()


# ----------------------------------------------------------------- PBC (module 8)
PBC_COLS = ["request_id", "entity_name", "component_name", "cycle", "fs_line", "risk_no",
            "procedure", "item", "purpose", "reason", "requested_on", "due_on", "owner",
            "file_names", "status", "follow_up"]
PBC_HEAD = {"request_id": ("编号", "Request ID"), "entity_name": ("公司", "Entity"),
            "component_name": ("审计组成部分", "Component"), "cycle": ("业务循环", "Cycle"),
            "fs_line": ("报表项目", "FS line"), "risk_no": ("关联风险", "Risk"),
            "procedure": ("关联审计程序", "Procedure"), "item": ("资料名称", "Document"),
            "purpose": ("资料用途", "Purpose"), "reason": ("提出原因", "Why requested"),
            "requested_on": ("需求日期", "Requested on"), "due_on": ("截止日期", "Due"),
            "owner": ("负责人", "Owner"), "file_names": ("收到的文件", "Files received"),
            "status": ("当前状态", "Status"), "follow_up": ("跟进记录", "Follow-up")}


def pbc_requests(c, eid: int) -> pd.DataFrame:
    df = db.read_sql("SELECT p.*, e.entity_name, a.component_name, r.risk_no FROM pbc_requests p "
                     "LEFT JOIN legal_entities e ON e.entity_id=p.entity_id LEFT JOIN "
                     "audit_components a ON a.component_id=p.component_id LEFT JOIN risks r "
                     "ON r.risk_id=p.risk_id WHERE p.engagement_id=? ORDER BY p.request_id",
                     c, params=(eid,))
    if len(df):
        names = dict(c.execute("SELECT file_id, original_name FROM source_files WHERE "
                               "engagement_id=?", (eid,)).fetchall())
        df["file_names"] = df["file_ids"].map(
            lambda s: "、".join(names.get(int(i), f"#{i}") for i in json.loads(s or "[]")))
        today = date.today().isoformat()
        df["overdue"] = df.apply(lambda r: bool(r["due_on"] and r["due_on"] < today and
                                                r["status"] in ("待发送", "已发送", "部分收到")),
                                 axis=1)
    else:
        df["file_names"] = []
        df["overdue"] = []
    return df


def pbc_suggestions(c, eid: int) -> list[dict]:
    ents = intake.entities(c, eid)
    names = {e["entity_id"]: e["entity_name"] for e in ents}
    mat = db.active_materiality(c, eid)
    te = mat["te"] if mat else None
    dec = current_decisions(c, eid)
    detailed = {cid for cid, d in dec.items() if d["work_type"] != group_scoping.ANALYTICAL}
    comp_of = {}
    for comp in intake.components(c, eid):
        for n in comp["entities"]:
            comp_of[n] = int(comp["component_id"])
    in_scope = []
    for e in ents:
        if dec and comp_of.get(e["entity_name"]) not in detailed:
            continue
        st, basis = intake.statements_cny(c, eid, e)
        if not st or basis == "untranslated":
            continue
        for ln in st["lines"]:
            if ln["line"] == fs_mapping.UNMAPPED_LINE:
                continue
            if abs(ln["amount"]) >= (te or 0.01):
                in_scope.append({"entity": e["entity_name"], "line": ln["line"],
                                 "amount": ln["amount"],
                                 "basis": "实际执行的重要性" if te else None})
    rs = [dict(r, kind=r.get("kind") or "") for r in _risk_dicts(c, eid)
          if r.get("status") != "已关闭"]
    status = intake.intake_status(c, eid)
    failed = []
    vt = intake.validation_table(c, eid)
    for r in _records(vt[vt["status"] == tb_checks.FAILED]) if len(vt) else []:
        failed.append({"check_id": r["check_id"], "entity": r["entity_name"]})
    for scope in ("cross", "journal"):
        xt = cross_results(c, eid, scope)
        for r in _records(xt[xt["status"] == tb_checks.FAILED]) if len(xt) else []:
            failed.append({"check_id": r["check_id"], "entity": r["entity_name"]})
    existing = {(names.get(r["entity_id"]), r["item"]) for r in _records(pbc_requests(c, eid))}
    sug = pbc.suggest(in_scope, rs, status.get("missing_core", []), failed, len(ents) > 1,
                      bool(ic_rows(c, eid)), existing)
    ids = _entity_ids(c, eid)
    for s in sug:
        s["entity_id"] = ids.get(s["entity"]) if s.get("entity") else None
        s["component_id"] = comp_of.get(s["entity"]) if s.get("entity") else None
    return sug


def add_pbc(c, eid: int, items: list[dict], by: str, due_on: str | None = None,
            owner: str | None = None) -> list[str]:
    ids = [x[0] for x in c.execute("SELECT request_id FROM pbc_requests WHERE engagement_id=?",
                                   (eid,))]
    out = []
    for it in items:
        if not (it.get("item") or "").strip():
            raise ValueError("请填写资料名称")
        rid = pbc.next_id(ids)
        ids.append(rid)
        c.execute("INSERT INTO pbc_requests (engagement_id, request_id, entity_id, "
                  "component_id, cycle, fs_line, risk_id, procedure, item, purpose, reason, "
                  "requested_on, due_on, owner, file_ids, status, follow_up, created_by, "
                  "created_at, updated_by, updated_at) VALUES "
                  "(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (eid, rid, it.get("entity_id"), it.get("component_id"), it.get("cycle"),
                   it.get("fs_line"), it.get("risk_id"), it.get("procedure"), it["item"].strip(),
                   it.get("purpose") or pbc.purpose_of(it.get("cycle") or "", it["item"]),
                   it.get("reason"), date.today().isoformat(), it.get("due_on") or due_on,
                   it.get("owner") or owner, "[]", "待发送", "", by, _now(), by, _now()))
        db.log_change(c, eid, "pbc", rid, None, "待发送", it["item"], by)
        out.append(rid)
    c.commit()
    return out


def update_pbc(c, eid: int, request_id: str, by: str, status: str | None = None,
               note: str | None = None, file_ids: list[int] | None = None,
               due_on: str | None = None, owner: str | None = None) -> None:
    row = c.execute("SELECT status, follow_up, file_ids FROM pbc_requests WHERE "
                    "engagement_id=? AND request_id=?", (eid, request_id)).fetchone()
    if not row:
        raise ValueError("资料需求不存在")
    if status and status not in pbc.STATUSES:
        raise ValueError("状态无效")
    if status == "不适用" and not (note or "").strip():
        raise ValueError("标记为不适用时请说明原因")
    log = row[1] or ""
    if note or (status and status != row[0]):
        log = (log + "\n" if log else "") + f"{_now()} {by}：" + (
            f"[{row[0]} → {status}] " if status and status != row[0] else "") + (note or "")
    fids = file_ids if file_ids is not None else json.loads(row[2] or "[]")
    c.execute("UPDATE pbc_requests SET status=COALESCE(?, status), follow_up=?, file_ids=?, "
              "due_on=COALESCE(?, due_on), owner=COALESCE(?, owner), updated_by=?, "
              "updated_at=? WHERE engagement_id=? AND request_id=?",
              (status, log, json.dumps(fids), due_on, owner, by, _now(), eid, request_id))
    if status and status != row[0]:
        db.log_change(c, eid, "pbc", request_id, row[0], status, note, by)
    c.commit()


def pbc_excel(c, eid: int, bilingual: bool = False) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    df = pbc_requests(c, eid)
    prof = intake.get_profile(c) or {}
    wb = Workbook()
    ws = wb.active
    ws.title = "客户资料清单" if not bilingual else "PBC 客户资料清单"
    ws.append([f"{prof.get('client_name') or ''} 客户资料清单" +
               (" / Client request list (PBC)" if bilingual else "")])
    ws.append([f"审计期间：{prof.get('period_start') or ''} 至 {prof.get('period_end') or ''}"
               + (f"   Period: {prof.get('period_start') or ''} – {prof.get('period_end') or ''}"
                  if bilingual else ""),
               None, None, None, f"导出时间：{_now()}"])
    head = [PBC_HEAD[k][0] + (f"\n{PBC_HEAD[k][1]}" if bilingual else "") for k in PBC_COLS]
    ws.append(head)
    for cell in ws[3]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F3A5F")
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    ws["A1"].font = Font(bold=True, size=13)
    for r in _records(df) if len(df) else []:
        status = r["status"] + ("（逾期）" if r.get("overdue") else "")
        if bilingual:
            status += f" / {pbc.STATUSES_EN.get(r['status'], r['status'])}" + (
                " (overdue)" if r.get("overdue") else "")
        ws.append([status if k == "status" else r.get(k) for k in PBC_COLS])
    widths = [10, 22, 14, 16, 14, 10, 18, 24, 26, 26, 12, 12, 10, 24, 14, 40]
    for i, w in enumerate(widths):
        ws.column_dimensions[chr(65 + i)].width = w
    for row in ws.iter_rows(min_row=4):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A4"
    buf = io.BytesIO()
    text_only(wb)
    wb.save(buf)
    return buf.getvalue()


# ----------------------------------------------------------------- journal fs-line helper
def annotate_journal(c, eid: int, entity_id: int, jlines: list[dict]) -> list[dict]:
    """Add tb_account_code and fs_line (from the current TB's mappings) to journal lines."""
    ds = intake.current_dataset_id(c, eid, entity_id)
    if not ds:
        return jlines
    tb = intake.lines(c, ds)
    idx = journal_checks._root_index(tb)
    line_of = fs_line_of_codes(c, eid, entity_id, tb)
    for ln in jlines:
        t = journal_checks.tb_root_of(ln["account_code"], idx)
        ln["tb_account_code"] = t["account_code"] if t else None
        ln["fs_line"] = line_of.get(t["account_code"]) if t else None
    return jlines
