"""
bank.py - Bank statements (银行流水) service, V4.4
=================================================
Imports a company's bank statements (online-banking Excel / CSV, or the
CICPA bank-data XML of T/CICPA 0104—2023; read by ingest/bank.py), keeps
every transaction as read, and sets them against the books:

  B-01..B-04  each statement on its own: balance continuity, the period
              covered, duplicate serial numbers, missing counterparty details
  X-12        each bank account against its ledger account (银行存款明细科目):
              closing balance vs the trial balance, every transaction vs the
              journal, the bank reconciliation, entries booked to the wrong
              account; ledger accounts with a balance but no statement
  BF-01..03   fund-flow prompts reviewed like journal-entry flags (10.2)

Several bank accounts may be booked to one ledger account: they are matched
together against it. The checks run on import, when the account mapping
changes, when a journal is confirmed and with the other cross-document
checks; results are stored with them (module 2, dashboard, follow-ups).

V4.5: account and certificate numbers are stored as tokens (protect.py), the
numbers themselves encrypted in the vault. Functions that take an account
accept the number or its token.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict

import pandas as pd

import db
import fieldwork
import intake
import planning
import protect
from engines import bank_checks as K
from engines import tb_checks
from ingest import bank as rd
from ingest import reader

_now = intake._now
_records = intake._records
DOC_TYPE = "银行流水"
CHECK_IDS = ("X-12", "B-01", "B-02", "B-03", "B-04")
FORMATS = {"excel": "网银导出（Excel / CSV）", "xml": "中注协银行流水数据（XML）"}
FORMATS_EN = {"excel": "Online-banking export (Excel / CSV)", "xml": "CICPA bank data (XML)"}
TXN_COLS = ["txn_date", "txn_time", "account_name", "account_number", "bank_name",
            "certificate", "counterparty", "counterparty_account", "counterparty_bank",
            "counterparty_cert", "txn_type", "summary", "currency", "inflow", "outflow",
            "balance", "serial", "reference", "remark"]


# ----------------------------------------------------------------- reading
def read_xml(content: bytes) -> dict:
    return rd.parse_xml(content)


def parse_sheet(sheet: reader.Sheet) -> dict:
    """Header, suggested field columns and the account printed above the header."""
    h = rd.detect_header(sheet.rows)
    rec = rd.recognise_fields(h["labels"])
    return {"header": h, "fields": rec, "meta": rd.detect_meta(sheet.rows, h["end"]),
            "missing": rd.required_missing({k: v["col"] for k, v in rec.items()})}


def standardise(sheet: reader.Sheet, header_end: int, mapping: dict[str, int],
                defaults: dict | None = None) -> dict:
    return rd.standardise(sheet.rows, header_end, mapping, defaults)


def guess_entity(c, eid: int, txns: list[dict]) -> int | None:
    """The company whose name the statement carries as account holder."""
    names = {t.get("account_name") for t in txns if t.get("account_name")}
    for e in intake.entities(c, eid):
        for n in names:
            if any(K.same_party(n, x, 95) for x in (e["entity_name"], e.get("short_name")) if x):
                return e["entity_id"]
    return None


# ----------------------------------------------------------------- import
def _span(txns: list[dict], meta: dict | None) -> tuple[str, str]:
    meta = meta or {}
    first = min(t["date"] for t in txns)
    last = max(t["date"] for t in txns)
    return (min(meta.get("period_start") or first, first),
            max(meta.get("period_end") or last, last))


def import_statement(c, eid: int, entity_id: int, file_id: int, result: dict, fmt: str,
                     by: str, sheet: str | None = None, meta: dict | None = None,
                     mapping: dict | None = None) -> dict:
    """
    Store the transactions of one file for one company: one statement per
    bank account in it. An earlier statement of the same account whose period
    overlaps is replaced (kept, no longer current). Re-runs the checks.
    """
    if not result["txns"]:
        raise ValueError("没有可导入的流水")
    ent = intake.entity(c, entity_id)
    if not ent:
        raise ValueError("公司不存在")
    by_acct = defaultdict(list)
    k = protect.keys()
    for t in result["txns"]:
        t = protect.protect_txn(c, t, k)            # V4.5: numbers become tokens
        by_acct[t["account_number"]].append(t)
    out = []
    for acct, ts in by_acct.items():
        ts = sorted(ts, key=lambda t: t["source_row"])
        if len(ts) > 1 and ts[0]["date"] > ts[-1]["date"]:
            ts.reverse()                            # printed newest first
        ps, pe = _span(ts, meta if len(by_acct) == 1 else None)
        replaced = c.execute(
            "UPDATE bank_statements SET is_current=0 WHERE engagement_id=? AND entity_id=? AND "
            "account_number=? AND is_current=1 AND period_start<=? AND period_end>=?",
            (eid, entity_id, acct, pe, ps)).rowcount
        first = ts[0]
        cur = c.execute(
            "INSERT INTO bank_statements (engagement_id, entity_id, file_id, source_sheet, "
            "file_format, account_number, account_name, bank_name, currency, period_start, "
            "period_end, txn_count, inflow, outflow, field_map, issues, is_current, "
            "imported_by, imported_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?,?)",
            (eid, entity_id, file_id, sheet, fmt, acct, first.get("account_name"),
             first.get("bank_name"), first.get("currency"), ps, pe, len(ts),
             round(sum(t["inflow"] for t in ts), 2), round(sum(t["outflow"] for t in ts), 2),
             json.dumps(mapping or {}, ensure_ascii=False),
             json.dumps(result.get("issues") or [], ensure_ascii=False), by, _now()))
        sid = cur.lastrowid
        c.executemany(
            "INSERT INTO bank_txns (statement_id, engagement_id, entity_id, seq, source_row, "
            + ", ".join(TXN_COLS) + ") VALUES (" + ",".join("?" * (5 + len(TXN_COLS))) + ")",
            [(sid, eid, entity_id, i, t["source_row"], t["date"], t["time"],
              *[t.get(k) for k in TXN_COLS[2:]]) for i, t in enumerate(ts)])
        out.append({"statement_id": sid, "account_number": acct, "txns": len(ts),
                    "period": (ps, pe), "replaced": replaced})
    c.execute("UPDATE source_files SET entity_id=?, status='已导入', parsing_config=? WHERE "
              "file_id=?", (entity_id, json.dumps({"sheet": sheet, "format": fmt,
                                                   "mapping": mapping or {}},
                                                  ensure_ascii=False), file_id))
    suggest_ledger(c, eid, entity_id, by)
    db.log_change(c, eid, "bank_statements", ent["entity_name"], None,
                  f"+{sum(s['txns'] for s in out)}",
                  "导入银行流水：" + "；".join(f"{mask_account(s['account_number'])} "
                                         f"{s['txns']} 笔（{s['period'][0]} 至 {s['period'][1]}）"
                                         for s in out), by)
    c.commit()
    run_check(c, eid, by)
    return {"statements": out}


def mask_account(acct: str | None) -> str:
    """Account numbers on screen and in messages: last four digits."""
    s = str(acct or "")
    return f"…{s[-4:]}" if len(s) > 4 else s


# ----------------------------------------------------------------- reading back
def statements(c, eid: int, current_only: bool = True) -> pd.DataFrame:
    q = ("SELECT s.*, e.entity_name, f.original_name FROM bank_statements s LEFT JOIN "
         "legal_entities e ON e.entity_id=s.entity_id LEFT JOIN source_files f ON "
         "f.file_id=s.file_id WHERE s.engagement_id=?")
    if current_only:
        q += " AND s.is_current=1"
    return db.read_sql(q + " ORDER BY s.entity_id, s.account_number, s.period_start", c,
                       params=(eid,))


def txns(c, eid: int, entity_id: int, account: str | None = None) -> list[dict]:
    """Current transactions, in statement order (statements by period, then file order)."""
    q = ("SELECT t.* FROM bank_txns t JOIN bank_statements s ON s.statement_id=t.statement_id "
         "WHERE s.engagement_id=? AND s.entity_id=? AND s.is_current=1")
    args: list = [eid, entity_id]
    if account:
        q += " AND t.account_number=?"
        args.append(protect.as_token(account))
    df = db.read_sql(q + " ORDER BY t.account_number, s.period_start, s.statement_id, t.seq", c,
                     params=args)
    out = []
    for i, r in enumerate(_records(df)):
        r["date"], r["time"], r["seq"] = r.pop("txn_date"), r.pop("txn_time"), i
        r["inflow"], r["outflow"] = float(r["inflow"] or 0), float(r["outflow"] or 0)
        out.append(r)
    return out


def entities_with_statements(c, eid: int) -> list[int]:
    return [r[0] for r in c.execute("SELECT DISTINCT entity_id FROM bank_statements WHERE "
                                    "engagement_id=? AND is_current=1 ORDER BY entity_id",
                                    (eid,))]


# ----------------------------------------------------------------- ledger accounts
def bank_ledger(c, eid: int, entity_id: int) -> list[dict]:
    """
    Leaf accounts under 银行存款 (code 1002 or a parent so named) in the
    current trial balance: [{code, name, opening, closing}].
    """
    ds = intake.current_dataset_id(c, eid, entity_id)
    if not ds:
        return []
    lines = intake.lines(c, ds)
    by_code = {ln["account_code"]: ln for ln in lines}

    def under_bank(ln):
        seen = 0
        while ln and seen < 10:
            if str(ln["account_code"]).startswith("1002") or "银行存款" in (ln["account_name"] or ""):
                return True
            ln, seen = by_code.get(ln.get("parent_code")), seen + 1
        return False

    return [{"code": ln["account_code"], "name": ln["account_name"] or "",
             "opening": float(ln["opening_net"] or 0.0),
             "closing": float(ln["closing_net"] or 0.0)}
            for ln in lines if ln.get("is_leaf_account") and under_bank(ln)
            and not str(ln["account_code"]).startswith("1001")]


def _brand(s: str) -> str:
    s = re.sub(r"(股份有限公司|有限责任公司|有限公司|银行存款[-—－_]?)", "", s or "")
    s = re.split(r"(?<=银行)", s)[0] if "银行" in s else s
    return s[2:] if s.startswith("中国") and len(s) >= 6 else s


def suggest_ledger(c, eid: int, entity_id: int, by: str) -> int:
    """Map each unmapped bank account: last four digits in the ledger name, then the bank."""
    led = bank_ledger(c, eid, entity_id)
    have = {r[0] for r in c.execute("SELECT account_number FROM bank_accounts WHERE "
                                    "engagement_id=? AND entity_id=?", (eid, entity_id))}
    n = 0
    for acct, bname in c.execute("SELECT account_number, MAX(bank_name) FROM bank_statements "
                                 "WHERE engagement_id=? AND entity_id=? AND is_current=1 "
                                 "GROUP BY account_number", (eid, entity_id)).fetchall():
        if acct in have:
            continue
        hit = [x for x in led if len(acct) >= 4 and acct[-4:] in x["name"]]
        basis = "账号尾号与明细科目名称一致"
        if len(hit) != 1:
            b = _brand(bname or "")
            hit = [x for x in led if b and len(b) >= 2 and (_brand(x["name"]) in b
                                                            or b in x["name"])]
            basis = "开户行与明细科目名称一致"
        if len(hit) != 1 and len(led) == 1:
            hit, basis = led, "只有一个银行存款明细科目"
        if len(hit) == 1:
            c.execute("INSERT INTO bank_accounts (engagement_id, entity_id, account_number, "
                      "ledger_code, basis, set_by, set_at) VALUES (?,?,?,?,?,?,?)",
                      (eid, entity_id, acct, hit[0]["code"], f"系统建议：{basis}", by, _now()))
            n += 1
    c.commit()
    return n


def set_ledger(c, eid: int, entity_id: int, account: str, code: str | None, by: str) -> None:
    account = protect.as_token(account)
    old = c.execute("SELECT ledger_code FROM bank_accounts WHERE engagement_id=? AND "
                    "entity_id=? AND account_number=?", (eid, entity_id, account)).fetchone()
    c.execute("INSERT INTO bank_accounts (engagement_id, entity_id, account_number, ledger_code, "
              "basis, set_by, set_at) VALUES (?,?,?,?,?,?,?) ON CONFLICT(engagement_id, "
              "entity_id, account_number) DO UPDATE SET ledger_code=excluded.ledger_code, "
              "basis=excluded.basis, set_by=excluded.set_by, set_at=excluded.set_at",
              (eid, entity_id, account, code, "审计人员指定", by, _now()))
    db.log_change(c, eid, "bank_accounts", f"{intake.entity_name(c, entity_id)}/"
                  f"{mask_account(account)}", old[0] if old else None, code, "指定银行存款明细科目", by)
    c.commit()
    run_check(c, eid, by)


def accounts(c, eid: int, entity_id: int) -> list[dict]:
    """The company's bank accounts with their ledger account and statement coverage."""
    led = {x["code"]: x for x in bank_ledger(c, eid, entity_id)}
    maps = {r[0]: (r[1], r[2]) for r in c.execute(
        "SELECT account_number, ledger_code, basis FROM bank_accounts WHERE engagement_id=? AND "
        "entity_id=?", (eid, entity_id))}
    out = []
    for r in c.execute("SELECT account_number, MAX(account_name), MAX(bank_name), MAX(currency), "
                       "MIN(period_start), MAX(period_end), SUM(txn_count), COUNT(*) FROM "
                       "bank_statements WHERE engagement_id=? AND entity_id=? AND is_current=1 "
                       "GROUP BY account_number ORDER BY account_number",
                       (eid, entity_id)).fetchall():
        code, basis = maps.get(r[0], (None, None))
        out.append({"account_number": r[0], "account_name": r[1], "bank_name": r[2],
                    "currency": r[3], "period_start": r[4], "period_end": r[5], "txns": r[6],
                    "statements": r[7], "ledger_code": code,
                    "ledger_name": led[code]["name"] if code in led else None,
                    "basis": basis})
    return sorted(out, key=lambda a: (a["ledger_code"] or "~", a["account_number"]))


# ----------------------------------------------------------------- the checks
def params(c, eid: int) -> dict:
    return {**K.DEFAULTS, **(planning.get_setting(c, eid, "bank_params", {}) or {})}


def _period(c, eid: int, jds: int | None) -> tuple[str, str] | None:
    if jds:
        r = c.execute("SELECT period_start, period_end FROM journal_datasets WHERE jds_id=?",
                      (jds,)).fetchone()
        if r and r[0] and r[1]:
            return r[0], r[1]
    prof = intake.get_profile(c) or {}
    if prof.get("period_start") and prof.get("period_end"):
        return str(prof["period_start"])[:10], str(prof["period_end"])[:10]
    return None


def _spans(c, eid: int, entity_id: int, acct: str) -> list[tuple[str, str]]:
    return [(a, b) for a, b in c.execute(
        "SELECT period_start, period_end FROM bank_statements WHERE engagement_id=? AND "
        "entity_id=? AND account_number=? AND is_current=1", (eid, entity_id, acct))]


def _label(code: str | None, accts: list[dict]) -> str:
    banks = "、".join(f"{a.get('bank_name') or ''}{mask_account(a['account_number'])}"
                     for a in accts)
    return f"{code}（{banks}）" if code else banks


_RMB = {"", "人民币", "CNY", "RMB", "156", "本币", "人民币元"}


def foreign(a: dict) -> str | None:
    """The account's currency when it is not RMB (the journal is in RMB)."""
    cur = str(a.get("currency") or "").strip()
    return None if cur.upper() in _RMB else cur


def reconcile(c, eid: int, entity_id: int) -> dict | None:
    """
    Everything for one company on the current data: {"period", "groups",
    "statement", "flags", "missing", "unmapped"}; each group is one ledger
    account with its bank accounts, rows, reconciliation and results.
    None when the company has no statement.
    """
    accts = accounts(c, eid, entity_id)
    if not accts:
        return None
    jds = fieldwork.current_journal(c, eid, entity_id)
    period = _period(c, eid, jds)
    p = params(c, eid)
    led = {x["code"]: x for x in bank_ledger(c, eid, entity_id)}
    tx_by = {a["account_number"]: txns(c, eid, entity_id, a["account_number"]) for a in accts}
    out = {"period": period, "groups": [], "statement": [], "flags": [], "missing": [],
           "unmapped": [a for a in accts if not a["ledger_code"]], "journal": bool(jds),
           "foreign": [a for a in accts if a["ledger_code"] and foreign(a)]}
    if period is None:
        return out
    shared = defaultdict(int)
    for a in accts:
        shared[a["ledger_code"]] += 1
    for a in accts:
        code = a["ledger_code"]
        opening = led[code]["opening"] if code in led and shared[code] == 1 else None
        out["statement"] += [{**r, "account_number": a["account_number"]} for r in
                             K.statement_checks(tx_by[a["account_number"]],
                                                _label(code, [a]), period,
                                                _spans(c, eid, entity_id, a["account_number"]),
                                                opening)]
    lines, sub_lines = [], []
    if jds:
        lines = fieldwork.journal_lines(c, jds)
        sub = fieldwork.current_journal(c, eid, entity_id, fieldwork.DOC_KINDS[1])
        if sub:
            sub_lines = [{**x, "in_period": 0} for x in fieldwork.journal_lines(c, sub)]
    groups = defaultdict(list)
    for a in accts:
        if a["ledger_code"] and not foreign(a):  # original currency vs RMB books: not matched
            groups[a["ledger_code"]].append(a)
    rows_by = {}
    for code, accs in groups.items():
        bank = [t for a in accs for t in tx_by[a["account_number"]]]
        book = (K.book_entries(lines, {code}, "本期") + K.book_entries(sub_lines, {code}, "期后")
                if jds else [])
        ends = [a["period_end"] for a in accs if a["period_end"]]
        m = K.match(bank, book, period, min(ends) if ends else None, p) if jds else \
            {"rows": [], "summary": {k: 0 for k in K.STATUS} | {"bank": 0, "book": 0},
             "matched": set()}
        breaks = [b for a in accs for b in K.continuity(tx_by[a["account_number"]])]
        g = {"code": code, "name": led[code]["name"] if code in led else "",
             "label": _label(code, accs), "accounts": accs, "rows": m["rows"],
             "summary": m["summary"], "breaks": breaks, "bank": bank, "matched": m["matched"],
             "bank_closing": None, "book_closing": led[code]["closing"] if code in led else None}
        closes = [K.balance_at(tx_by[a["account_number"]], period[1]) for a in accs]
        if all(x is not None for x in closes):
            g["bank_closing"] = round(sum(closes), 2)
        rows_by[code] = m["rows"]
        out["groups"].append(g)
    K.cross_account(rows_by, {g["code"]: g["label"] for g in out["groups"]}, p["window_days"])
    for g in out["groups"]:
        K.link_breaks(g["rows"], g["breaks"])
        g["summary"].update({k: sum(1 for r in g["rows"] if r["kind"] == k)
                             for k in K.STATUS})
        g["recon"] = K.reconciliation(g["rows"], g["bank_closing"], g["book_closing"])
        g["results"] = (K.results(g["label"], g["rows"], g["summary"], g["recon"], g["breaks"])
                        if jds else [])
    mapped = {a["ledger_code"] for a in accts if a["ledger_code"]}
    out["missing"] = [x for x in led.values() if x["code"] not in mapped
                      and abs(x["closing"]) > K.TOL]
    # fund-flow prompts
    known = [x.get("counterparty") for x in lines + sub_lines if x.get("counterparty")]
    for e in intake.entities(c, eid):
        known += [n for n in (e["entity_name"], e.get("short_name")) if n]
    booked, skip = set(), set()
    for g in out["groups"]:
        booked |= g["matched"]
        for r in g["rows"]:
            k = (r["account_number"], r["txn_id"])
            if r["kind"] == "misposted_bank":
                booked.add(k)                       # booked, to another account
            if r["kind"] in ("third_party", "payee"):
                skip.add(k)
    for a in accts:
        out["flags"] += K.fund_flags(tx_by[a["account_number"]], booked, known, p, skip)
    return out


def run_check(c, eid: int, by: str | None = None) -> list[dict]:
    """B-01..B-04, X-12 and BF flags for every company with statements."""
    c.execute("DELETE FROM cross_check_results WHERE engagement_id=? AND scope='cross' AND "
              "check_id IN (" + ",".join("?" * len(CHECK_IDS)) + ")", (eid, *CHECK_IDS))
    c.execute("DELETE FROM bank_flags WHERE engagement_id=?", (eid,))
    for ent in entities_with_statements(c, eid):
        name = intake.entity_name(c, ent)
        r = reconcile(c, eid, ent)
        res: list[dict] = []
        if r["period"] is None:
            res.append({"check_id": "X-12", "check_name": K.CHECK_NAME,
                        "status": tb_checks.INSUFFICIENT, "method": "",
                        "cause": "缺少审计期间：请在项目信息中填写期间，或导入本期序时账"})
        else:
            res += r["statement"]
            if not r["journal"]:
                res.append({"check_id": "X-12", "check_name": K.CHECK_NAME,
                            "status": tb_checks.INSUFFICIENT, "method": "",
                            "cause": f"已导入{name}的银行流水，缺少本期序时账（模块 9 导入）"})
            for g in r["groups"]:
                res += g["results"]
            for a in r["foreign"]:
                res.append({"check_id": "X-12", "check_name": K.CHECK_NAME,
                            "status": tb_checks.INSUFFICIENT, "method": "外币银行账户",
                            "account_code": _label(a["ledger_code"], [a]), "field": "币种",
                            "cause": f"外币账户（{foreign(a)}）：流水为原币金额，序时账及余额表为人民币，"
                                     f"系统未逐笔核对；流水检查 B-01 – B-04 及资金流水提示（按原币金额）"
                                     f"已运行，期末余额请按原币余额及期末汇率核对"})
            for a in r["unmapped"]:
                res.append({"check_id": "X-12", "check_name": K.CHECK_NAME,
                            "status": tb_checks.INSUFFICIENT, "method": "银行账户与明细科目对应",
                            "account_code": _label(None, [a]), "field": "明细科目",
                            "cause": "未指定该银行账户对应的银行存款明细科目（模块 9 银行流水页签）"})
            for x in r["missing"]:
                res.append({"check_id": "X-12", "check_name": K.CHECK_NAME,
                            "status": tb_checks.FAILED, "method": "银行流水完整性",
                            "account_code": x["code"], "field": "银行流水",
                            "expected": x["closing"],
                            "cause": f"{x['code']} {x['name']} 期末余额 {x['closing']:,.2f}，未取得该账户"
                                     f"的银行流水：向被审计单位索取，或确认账户已销户"})
        planning._save_results(c, eid, "cross", None, ent, name, res, by, f"{name} 银行流水")
        c.executemany(
            "INSERT INTO bank_flags (engagement_id, entity_id, flag_key, rule, rule_name, "
            "severity, account_number, txn_id, txn_date, counterparty, summary, amount, "
            "source_row, booked, message, run_by, run_at) VALUES "
            "(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [(eid, ent, f"{ent}|{f['flag_key']}", f["rule"], f["rule_name"], f["severity"],
              f["account_number"], f["txn_id"], f["txn_date"], f["counterparty"],
              f["summary"], f["amount"], f["source_row"], f["booked"], f["message"], by, _now())
             for f in r["flags"]])
    c.commit()
    df = planning.cross_results(c, eid)
    return df[df["check_id"].isin(CHECK_IDS)].to_dict("records")


def flags(c, eid: int) -> pd.DataFrame:
    return db.read_sql("SELECT f.*, e.entity_name, r.status AS review_status, r.note AS "
                       "review_note, r.further_procedure, r.reviewed_by, r.reviewed_at FROM "
                       "bank_flags f LEFT JOIN legal_entities e ON e.entity_id=f.entity_id "
                       "LEFT JOIN je_flag_reviews r ON r.engagement_id=f.engagement_id AND "
                       "r.flag_key=f.flag_key WHERE f.engagement_id=? ORDER BY "
                       "CASE f.severity WHEN 'High' THEN 0 WHEN 'Medium' THEN 1 ELSE 2 END, "
                       "f.rule, ABS(f.amount) DESC", c, params=(eid,))


def save_review(c, eid: int, flag_key: str, status: str, note: str | None, by: str) -> None:
    fieldwork.save_je_review(c, eid, flag_key, status, note, by)


def last_run(c, eid: int) -> str | None:
    return c.execute("SELECT MAX(run_at) FROM cross_check_results WHERE engagement_id=? AND "
                     "scope='cross' AND check_id='X-12'", (eid,)).fetchone()[0]


def stale(c, eid: int) -> list[str]:
    """Journals or trial balances confirmed after X-12 last ran."""
    last = last_run(c, eid)
    ents = entities_with_statements(c, eid)
    if not last or not ents:
        return []
    q = ",".join("?" * len(ents))
    out = [f"{n} {k} v{v}（{at} 导入）" for n, k, v, at in c.execute(
        "SELECT e.entity_name, d.doc_kind, d.version_no, d.confirmed_at FROM journal_datasets d "
        "JOIN legal_entities e ON e.entity_id=d.entity_id WHERE d.engagement_id=? AND "
        f"d.is_current=1 AND d.confirmed_at > ? AND d.entity_id IN ({q})", (eid, last, *ents))]
    out += [f"{n} 科目余额表 v{v}（{at} 导入）" for n, v, at in c.execute(
        "SELECT e.entity_name, d.version_no, d.confirmed_at FROM tb_datasets d JOIN "
        "legal_entities e ON e.entity_id=d.entity_id WHERE d.engagement_id=? AND d.is_current=1 "
        f"AND d.confirmed_at > ? AND d.entity_id IN ({q})", (eid, last, *ents))]
    return out


def status(c, eid: int) -> dict:
    received = c.execute("SELECT COUNT(*) FROM source_files WHERE engagement_id=? AND "
                         "doc_type=?", (eid, DOC_TYPE)).fetchone()[0]
    n_acct, n_tx = c.execute("SELECT COUNT(DISTINCT entity_id || '|' || account_number), "
                             "SUM(txn_count) FROM bank_statements WHERE engagement_id=? AND "
                             "is_current=1", (eid,)).fetchone()
    return {"files": received, "accounts": n_acct or 0, "txns": int(n_tx or 0),
            "entities": len(entities_with_statements(c, eid))}


# ----------------------------------------------------------------- samples (10.1, 11)
def voucher_rows(c, eid: int, entity_id: int) -> dict[str, list[dict]]:
    """voucher_key -> its X-12 rows: the bank line(s) behind it, or that none was found."""
    r = reconcile(c, eid, entity_id)
    out = defaultdict(list)
    labels = {g["code"]: g["label"] for g in (r or {}).get("groups", [])}
    for g in (r or {}).get("groups", []):
        for x in g["rows"]:
            if x["voucher_key"]:
                out[x["voucher_key"]].append({**x, "label": g["label"],
                                              "other_label": labels.get(x.get("other_account"))})
    for vk, rows in out.items():        # booked to the wrong account: keep the real bank line
        if any(x["kind"] == "misposted_bank" for x in rows):
            out[vk] = [x for x in rows if x["kind"] != "misposted_book"]
    return dict(out)


def sample_rows(c, eid: int, samples: pd.DataFrame) -> dict[str, list[dict]]:
    """transaction_hash -> bank lines, for samples drawn from a journal population."""
    if not len(samples) or not entities_with_statements(c, eid):
        return {}
    tx = db.read_sql("SELECT t.transaction_hash, t.document_number, p.entity_id FROM "
                     "transactions t JOIN populations p ON p.population_id=t.population_id "
                     "WHERE t.source='journal' AND p.engagement_id=?", c, params=(eid,))
    tx = tx[tx["transaction_hash"].isin(set(samples["transaction_hash"]))]
    out, cache = {}, {}
    for r in tx.itertuples():
        ent = int(r.entity_id)
        if ent not in cache:
            cache[ent] = voucher_rows(c, eid, ent) if ent in entities_with_statements(c, eid) \
                else {}
        rows = cache[ent].get(r.document_number)
        if rows:
            out[r.transaction_hash] = rows
    return out


def evidence_text(rows: list[dict]) -> str:
    """Module 11: the bank line(s) behind a sampled voucher, as evidence wording."""
    parts = []
    for x in rows:
        if not x.get("bank_date"):
            parts.append(f"银行流水 {x['label']}：{x['kind_name']}（{x['cause']}）")
            continue
        note = (f"（凭证记入 {x.get('other_label') or x.get('other_account')}，银行账户记错，需重分类）"
                if x["kind"] == "misposted_bank" else
                f"（{x['kind_name']}）" if x["kind"] != "match" else "")
        parts.append(f"银行流水 {x['label']} {x['bank_date']}"
                     + (f" 流水号 {x['serial']}" if x.get("serial") else "")
                     + f" {'收到' if x['amount'] > 0 else '付给'}"
                     + f"{x.get('bank_counterparty') or ''} {abs(x['amount']):,.2f}" + note)
    return "；".join(parts)
