"""
consol.py - Consolidation data service (V4.2, P2)
================================================
Imports the client's consolidation workpaper, consolidation adjustment and
elimination entries and intercompany detail as data versions, runs X-07 to
X-10 against the received trial balances, and builds the six layers of group
data (company as received / after corrected audit adjustments / pre-
elimination sum / consolidation adjustments / eliminations / consolidated).

The client's consolidation is checked, not prepared: every recomputed amount
is a reference for the auditor's questions to the client. Results are stored
with the other cross-document checks (module 2) and follow-ups reuse
validation_followups.
"""
from __future__ import annotations

import json
from collections import defaultdict

import pandas as pd

import db
import intake
import planning
from engines import consolidation as cons
from engines import cross_checks, group_structure, tb_checks
from engines.misstatements import CORRECTED
from ingest import consolidation as rd
from ingest import reader

_now = intake._now
KINDS = {"workpaper": "合并报表底稿", "entries": "合并调整及抵销分录",
         "ic_transaction": "集团内部交易明细", "ic_balance": "集团内部往来明细"}
KINDS_EN = {"workpaper": "Consolidation workpaper", "entries": "Adjustment and elimination entries",
            "ic_transaction": "Intercompany transactions", "ic_balance": "Intercompany balances"}
KIND_OF_DOC = {v: k for k, v in KINDS.items()}
CHECK_IDS = ("X-07", "X-08", "X-09", "X-10")


def _records(df: pd.DataFrame) -> list[dict]:
    return [{k: (None if isinstance(v, float) and v != v else v) for k, v in r.items()}
            for r in df.to_dict("records")]


def meta() -> dict[str, dict]:
    _ref, _idx, fs = intake.reference()
    return cons.line_meta(fs)


def parent_name(c, eid: int) -> str | None:
    ents = intake.entities(c, eid)
    p = next((e for e in ents if e.get("is_parent") in (1, "1", True)), None)
    return p["entity_name"] if p else None


def aliases(c, eid: int) -> dict[str, set[str]]:
    out = {}
    for e in intake.entities(c, eid):
        out[e["entity_name"]] = {cross_checks.norm(e["entity_name"])} | (
            {cross_checks.norm(e["short_name"])} if e.get("short_name") else set())
    return out


def resolve_entity(c, eid: int, text: str) -> str | None:
    names = planning._group_names(c, eid)
    n = cross_checks.norm(text)
    if n in names:
        return names[n]
    if n in ("母公司", "本部"):
        return parent_name(c, eid)
    hit = {v for k, v in names.items() if len(k) >= 2 and (k in n or n in k)}
    return hit.pop() if len(hit) == 1 else None


# ----------------------------------------------------------------- import
def files_for(c, eid: int, kind: str) -> list[dict]:
    df = intake.list_files(c, eid)
    return _records(df[df["doc_type"] == KINDS[kind]]) if len(df) else []


def parse_file(c, eid: int, file_id: int, kind: str) -> list[dict]:
    """Recognise every sheet of a received file: [{"sheet", "parsed"}] (found ones first)."""
    row = c.execute("SELECT original_name FROM source_files WHERE file_id=?",
                    (file_id,)).fetchone()
    wb = reader.read_workbook(intake.file_content(c, file_id), row[0])
    out = []
    names = planning._group_names(c, eid)
    for sh in wb.sheets:
        if kind == "workpaper":
            p = rd.read_workpaper(sh, names, parent_name(c, eid))
        elif kind == "entries":
            p = rd.read_entries(sh)
        else:
            p = rd.read_ic(sh)
        out.append({"sheet": sh.name, "parsed": p})
    out.sort(key=lambda x: not x["parsed"]["found"])
    return out


def _next_version(c, eid: int, kind: str) -> int:
    v = c.execute("SELECT MAX(version_no) FROM consol_datasets WHERE engagement_id=? AND "
                  "kind=?", (eid, kind)).fetchone()[0]
    return int(v or 0) + 1


def confirm(c, eid: int, kind: str, file_id: int, sheets: list[dict], by: str,
            note: str | None = None) -> int:
    """
    sheets: [{"sheet", "parsed", "columns" (workpaper) | "fields" (others)}],
    each with the auditor's corrections. Stores a new current version and
    re-runs X-07 to X-10 (and X-04 when intercompany balances arrive).
    """
    m = meta()
    rows, unit = [], None
    for s in sheets:
        p = s["parsed"]
        unit = unit or p.get("unit")
        if kind == "workpaper":
            got = rd.workpaper_rows(p, s["columns"])
        elif kind == "entries":
            got = rd.entry_rows(p, s["fields"])
        else:
            got = rd.ic_rows(p, s["fields"], "transaction" if kind == "ic_transaction"
                             else "balance")
        for g in got:
            g["sheet"] = s["sheet"]
        rows += got
    if not rows:
        raise ValueError("没有读取到数据行，请检查所选工作表及字段")
    if kind == "workpaper" and not any(r["entities"] for r in rows):
        raise ValueError("没有识别到公司列：请在列设置中把各公司的列设为“单体报表（公司）”并选择公司")
    v = _next_version(c, eid, kind)
    c.execute("UPDATE consol_datasets SET is_current=0 WHERE engagement_id=? AND kind=?",
              (eid, kind))
    cfg = {s["sheet"]: (s.get("columns") if kind == "workpaper" else s.get("fields"))
           for s in sheets}
    cur = c.execute("INSERT INTO consol_datasets (engagement_id, kind, file_id, sheets, "
                    "version_no, is_current, unit, config, row_count, imported_by, "
                    "imported_at, note) VALUES (?,?,?,?,?,1,?,?,?,?,?,?)",
                    (eid, kind, file_id, json.dumps([s["sheet"] for s in sheets],
                                                    ensure_ascii=False), v, unit or "元",
                     json.dumps(cfg, ensure_ascii=False, default=str), len(rows), by, _now(),
                     note))
    cds = cur.lastrowid
    if kind == "workpaper":
        rs = cons.resolve_rows(rows, m)
        c.executemany(
            "INSERT INTO consol_wp_lines (cds_id, row_id, sheet, source_row, label, line, "
            "is_total, entity_amounts, aggregate, adj_dr, adj_cr, elim_dr, elim_cr, "
            "consolidated) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [(cds, i, r["sheet"], r["source_row"], r["label"], r["line"], int(r["is_total"]),
              json.dumps(r["entities"], ensure_ascii=False), r["aggregate"], r["adj_dr"],
              r["adj_cr"], r["elim_dr"], r["elim_cr"], r["consolidated"])
             for i, r in enumerate(rs, 1)])
    elif kind == "entries":
        by_no: dict[str, list[dict]] = defaultdict(list)
        for r in rows:
            r["line"] = cons.match_line(r["label"], m)
            by_no[r["entry_no"]].append(r)
        for no, ls in by_no.items():
            kind_, cat = cons.classify_entry(ls[0]["entry_type"], ls[0]["description"],
                                             [x["line"] or "" for x in ls])
            for x in ls:
                x["kind"], x["category"] = kind_, cat
        c.executemany(
            "INSERT INTO consol_entries (cds_id, row_id, sheet, source_row, entry_no, "
            "entry_type, kind, category, description, label, line, debit, credit, entities) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [(cds, i, r["sheet"], r["source_row"], r["entry_no"], r["entry_type"], r["kind"],
              r["category"], r["description"], r["label"], r["line"], r["debit"], r["credit"],
              r["entities"]) for i, r in enumerate(rows, 1)])
    else:
        c.executemany(
            "INSERT INTO ic_details (cds_id, row_id, sheet, source_row, kind, company, "
            "counterparty, item, line, amount, cost, unsold, note) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [(cds, i, r["sheet"], r["source_row"], r["kind"], r["company"], r["counterparty"],
              r["item"], r["line"], r["amount"], r["cost"], r["unsold"], r["note"])
             for i, r in enumerate(rows, 1)])
    c.execute("UPDATE source_files SET amount_unit=?, data_version=?, status='已导入', "
              "parsing_config=? WHERE file_id=?",
              (unit or "元", v, json.dumps({"kind": kind, "sheets": cfg}, ensure_ascii=False,
                                         default=str), file_id))
    db.log_change(c, eid, "consolidation", KINDS[kind], None, f"v{v}（{len(rows)} 行）",
                  note or "导入客户合并资料", by)
    c.commit()
    if kind == "ic_balance":
        planning.run_cross_checks(c, eid, by)      # X-04 uses the detail; runs X-07..X-10
    else:
        run_checks(c, eid, by)
    return cds


def datasets(c, eid: int) -> pd.DataFrame:
    return pd.read_sql("SELECT d.cds_id, d.kind, d.version_no, d.is_current, d.row_count, "
                       "d.unit, d.sheets, d.imported_by, d.imported_at, f.original_name "
                       "FROM consol_datasets d LEFT JOIN source_files f ON f.file_id=d.file_id "
                       "WHERE d.engagement_id=? ORDER BY d.kind, d.version_no DESC", c,
                       params=(eid,))


def current(c, eid: int, kind: str) -> int | None:
    r = c.execute("SELECT cds_id FROM consol_datasets WHERE engagement_id=? AND kind=? AND "
                  "is_current=1", (eid, kind)).fetchone()
    return int(r[0]) if r else None


def wp_rows(c, cds_id: int) -> list[dict]:
    out = _records(pd.read_sql("SELECT * FROM consol_wp_lines WHERE cds_id=? ORDER BY row_id",
                               c, params=(cds_id,)))
    for r in out:
        r["entities"] = json.loads(r.pop("entity_amounts") or "{}")
        r["is_total"] = bool(r["is_total"])
        for k in ("adj_dr", "adj_cr", "elim_dr", "elim_cr"):
            r[k] = float(r[k] or 0.0)
    return out


def entries(c, cds_id: int) -> list[dict]:
    return _records(pd.read_sql("SELECT * FROM consol_entries WHERE cds_id=? ORDER BY row_id",
                                c, params=(cds_id,)))


def ic_details(c, cds_id: int) -> list[dict]:
    return _records(pd.read_sql("SELECT * FROM ic_details WHERE cds_id=? ORDER BY row_id", c,
                                params=(cds_id,)))


def _current_rows(c, eid: int, kind: str) -> list[dict] | None:
    cds = current(c, eid, kind)
    if cds is None:
        return None
    return {"workpaper": wp_rows, "entries": entries}.get(kind, ic_details)(c, cds)


# ----------------------------------------------------------------- company figures
def _nets(st: dict) -> dict[str, float]:
    return {ln["line"]: float(ln["net"]) for ln in st["lines"]}


def consolidated_entities(c, eid: int) -> list[dict]:
    return [e for e in intake.entities(c, eid) if group_structure.in_consolidation(e)]


def company_figures(c, eid: int) -> dict:
    """
    {entity: {"nets", "label", "basis"}} from each consolidated company's
    current 本期 TB (RMB; translated when rates are entered) and
    {entity: [(label, nets)]} for its earlier versions; untranslated foreign
    companies are listed apart.
    """
    cur, older, missing = {}, {}, []
    for e in consolidated_entities(c, eid):
        ds = intake.current_dataset_id(c, eid, e["entity_id"])
        if not ds:
            missing.append(f"{e['entity_name']}（未导入本期科目余额表）")
            continue
        st, basis = intake.statements_cny(c, eid, e, ds)
        if st is None or basis == "untranslated":
            missing.append(f"{e['entity_name']}（外币报表尚未录入折算汇率）")
            continue
        v = c.execute("SELECT version_no FROM tb_datasets WHERE dataset_id=?", (ds,)).fetchone()
        label = f"本期科目余额表 v{v[0]}" + ("（折算后）" if basis == "translated" else "")
        cur[e["entity_name"]] = {"nets": _nets(st), "label": label, "basis": basis,
                                 "entity_id": e["entity_id"]}
        olds = []
        for d, vn in c.execute("SELECT dataset_id, version_no FROM tb_datasets WHERE "
                               "engagement_id=? AND entity_id=? AND tb_kind='本期' AND "
                               "dataset_id!=? ORDER BY version_no", (eid, e["entity_id"], ds)):
            s2, b2 = intake.statements_cny(c, eid, e, d)
            if s2 is not None and b2 != "untranslated":
                olds.append((f"本期科目余额表 v{vn}", _nets(s2)))
        older[e["entity_name"]] = olds
    return {"current": cur, "older": older, "missing": missing}


def adjusted_nets(c, eid: int, figures: dict, m: dict | None = None) -> dict:
    """Layer 2: each company after the audit adjustments it has corrected (module 12)."""
    import fieldwork
    m = m or meta()
    out = {k: dict(v["nets"]) for k, v in figures["current"].items()}
    for item in fieldwork.misstatement_items(c, eid):
        ent = item.get("entity_name")
        if item.get("status") not in CORRECTED or ent not in out:
            continue
        line_of = None
        for x in item.get("lines") or []:
            line = x.get("fs_line")
            if not line:
                if line_of is None:
                    eid_ = figures["current"][ent]["entity_id"]
                    ds = intake.current_dataset_id(c, eid, eid_)
                    line_of = planning.fs_line_of_codes(c, eid, eid_, intake.lines(c, ds))
                line = line_of.get(str(x.get("account_code")))
            if not line:
                continue
            net = float(x.get("debit") or 0) - float(x.get("credit") or 0)
            out[ent][line] = out[ent].get(line, 0.0) + net
            if (m.get(line) or {}).get("statement") == "IS":
                out[ent][cons.RE_LINE] = out[ent].get(cons.RE_LINE, 0.0) + net
    return out


def investments(c, eid: int) -> dict[str, float]:
    """The parent's long-term equity investment in each group company (TB sub-accounts)."""
    p = parent_name(c, eid)
    if not p:
        return {}
    pe = next(e for e in intake.entities(c, eid) if e["entity_name"] == p)
    ds = intake.current_dataset_id(c, eid, pe["entity_id"])
    if not ds:
        return {}
    tb = intake.lines(c, ds)
    line_of = planning.fs_line_of_codes(c, eid, pe["entity_id"], tb)
    out: dict[str, float] = defaultdict(float)
    for ln in tb:
        if line_of.get(ln["account_code"]) != "长期股权投资" or not ln.get("parent_code"):
            continue
        if not (ln.get("is_leaf_account") or ln.get("auxiliary")):
            continue
        who = resolve_entity(c, eid, ln.get("auxiliary") or ln.get("account_name") or "")
        if who and who != p:
            out[who] += float(ln.get("closing_net") or 0.0)
    return {k: round(v, 2) for k, v in out.items()}


def subsidiaries(c, eid: int) -> list[dict]:
    ents = intake.entities(c, eid)
    own = group_structure.effective_ownership(ents)
    p = parent_name(c, eid)
    return [{"entity_name": e["entity_name"], "ownership": own.get(e["entity_name"])}
            for e in consolidated_entities(c, eid) if e["entity_name"] != p]


def ic_detail_balances(c, eid: int, have: set[tuple[str, str]]) -> list[dict]:
    """
    Balances from the intercompany balance detail for (company, counterparty)
    pairs the trial balances did not name (X-04 then compares both sides).
    """
    rows = _current_rows(c, eid, "ic_balance") or []
    m = meta()
    out = []
    for r in rows:
        a, b = resolve_entity(c, eid, r["company"]), resolve_entity(c, eid, r["counterparty"])
        if not a or not b or a == b or (a, b) in have:
            continue
        line = cons.match_line(r.get("line") or "", m) or r.get("line")
        cat = (m.get(line) or {}).get("category")
        net = float(r["amount"]) * (1 if cat == "Asset" else -1)
        out.append({"entity": a, "counterparty": b, "line": line,
                    "account": f"往来明细：{line}（第{r['source_row']}行）",
                    "net": round(net, 2)})
    return out


# ----------------------------------------------------------------- checks
def _received(c, eid: int, kind: str) -> bool:
    return bool(files_for(c, eid, kind))


def run_checks(c, eid: int, by: str | None = None) -> list[dict]:
    """Run X-07 to X-10 on the current consolidation data and store the results."""
    c.execute("DELETE FROM cross_check_results WHERE engagement_id=? AND scope='cross' AND "
              f"check_id IN ({','.join('?' * len(CHECK_IDS))})", (eid, *CHECK_IDS))
    m = meta()
    wp_id, en_id = current(c, eid, "workpaper"), current(c, eid, "entries")
    wp = wp_rows(c, wp_id) if wp_id else None
    en = entries(c, en_id) if en_id else None
    fig = company_figures(c, eid)

    def save(results, ref_id, ref):
        planning._save_results(c, eid, "cross", ref_id, None, "集团", results, by, ref)

    def ins(check, cause):
        return [{"check_id": check, "check_name": cons.CHECKS[check],
                 "status": tb_checks.INSUFFICIENT, "method": "", "cause": cause}]

    wp_ref = f"合并报表底稿 v{_ver(c, wp_id)}" if wp_id else ""
    if wp is not None:
        res = cons.check_entity_columns(wp, m, fig["current"], fig["older"])
        for x in fig["missing"]:
            res.append({**ins("X-07", f"{x}：无法与合并底稿比较")[0]})
        save(res, wp_id, wp_ref)
        save(cons.check_workpaper(wp, m), wp_id, wp_ref)
    elif _received(c, eid, "workpaper"):
        save(ins("X-07", "已收到合并报表底稿，尚未在“3 集团财务数据”导入"), None, "")
        save(ins("X-08", "已收到合并报表底稿，尚未在“3 集团财务数据”导入"), None, "")
    if en is not None:
        en_ref = f"合并调整及抵销分录 v{_ver(c, en_id)}"
        save(cons.check_entries(en, wp, m), en_id, en_ref)
        res = elimination_analysis(c, eid, en, fig, m)["results"]
        save(res, en_id, en_ref)
    elif _received(c, eid, "entries"):
        save(ins("X-09", "已收到合并调整及抵销分录，尚未在“3 集团财务数据”导入"), None, "")
        save(ins("X-10", "已收到合并调整及抵销分录，尚未在“3 集团财务数据”导入"), None, "")
    elif wp is not None:
        save(ins("X-10", "缺少资料：合并调整及抵销分录，无法检查抵销是否完整"), None, "")
    c.commit()
    df = planning.cross_results(c, eid)
    return df[df["check_id"].isin(CHECK_IDS)].to_dict("records")


def _ver(c, cds_id: int | None) -> int | None:
    if not cds_id:
        return None
    return c.execute("SELECT version_no FROM consol_datasets WHERE cds_id=?",
                     (cds_id,)).fetchone()[0]


def elimination_analysis(c, eid: int, en: list[dict] | None = None,
                         fig: dict | None = None, m: dict | None = None) -> dict:
    """X-10 expectation rows: what the received data says should be eliminated."""
    m = m or meta()
    if en is None:
        en = _current_rows(c, eid, "entries") or []
    fig = fig or company_figures(c, eid)
    adj = adjusted_nets(c, eid, fig, m)
    pairs = []
    for p in planning.get_setting(c, eid, "ic_rows") or []:
        pairs.append({**p, "a_lines": p.get("a_lines") or [], "b_lines": p.get("b_lines") or []})
    sales = []
    for t in _current_rows(c, eid, "ic_transaction") or []:
        s, b = resolve_entity(c, eid, t["company"]), resolve_entity(c, eid, t["counterparty"])
        if s and b:
            sales.append({"seller": s, "buyer": b, "amount": t["amount"], "cost": t["cost"],
                          "unsold": t["unsold"]})
    return cons.expected_eliminations(
        parent=parent_name(c, eid) or "", subsidiaries=subsidiaries(c, eid),
        investments=investments(c, eid), sub_nets=adj, ic_pairs=pairs, ic_sales=sales,
        entries=en, aliases=aliases(c, eid), meta=m)


def layers(c, eid: int) -> dict:
    """The six layers of group data, with the client's consolidated column beside."""
    m = meta()
    fig = company_figures(c, eid)
    raw = {k: v["nets"] for k, v in fig["current"].items()}
    adj = adjusted_nets(c, eid, fig, m)
    en = _current_rows(c, eid, "entries") or []
    wp = _current_rows(c, eid, "workpaper")
    client = cons.wp_column_nets(wp, m, "consolidated") if wp else None
    out = cons.layers(raw, adj, en, m, client)
    out["missing"] = fig["missing"]
    out["has_entries"] = bool(en)
    out["has_workpaper"] = wp is not None
    out["per_entity"] = {k: {"raw": raw[k], "adjusted": adj.get(k, {})} for k in raw}
    out["meta"] = m
    return out


def last_run(c, eid: int) -> str | None:
    """When X-07 to X-10 last ran."""
    return c.execute("SELECT MAX(run_at) FROM cross_check_results WHERE engagement_id=? AND "
                     f"scope='cross' AND check_id IN ({','.join('?' * len(CHECK_IDS))})",
                     (eid, *CHECK_IDS)).fetchone()[0]


def stale(c, eid: int) -> list[str]:
    """
    What changed after X-07 to X-10 last ran and may change their results: a
    newer trial balance version, translation rates, or audit adjustments.
    """
    last = last_run(c, eid)
    if not last:
        return []
    out = [f"{n} 本期科目余额表 v{v}（{at} 导入）" for n, v, at in c.execute(
        "SELECT e.entity_name, d.version_no, d.confirmed_at FROM tb_datasets d JOIN "
        "legal_entities e ON e.entity_id=d.entity_id WHERE d.engagement_id=? AND "
        "d.is_current=1 AND d.tb_kind='本期' AND d.confirmed_at > ? ORDER BY d.confirmed_at",
        (eid, last))]
    out += [f"{n} 折算汇率（{at} 更新）" for n, at in c.execute(
        "SELECT e.entity_name, f.updated_at FROM fx_rates f JOIN legal_entities e ON "
        "e.entity_id=f.entity_id WHERE f.engagement_id=? AND f.updated_at > ?", (eid, last))]
    n, at = c.execute("SELECT COUNT(*), MAX(COALESCE(updated_at, created_at)) FROM "
                      "misstatements WHERE engagement_id=? AND COALESCE(updated_at, created_at)"
                      " > ?", (eid, last)).fetchone()
    if n:
        out.append(f"{n} 项审计错报（最近 {at} 修改）")
    return out


def status(c, eid: int) -> dict:
    """What has been received and imported, for module 3 and the dashboard."""
    out = {}
    for k in KINDS:
        cds = current(c, eid, k)
        out[k] = {"received": _received(c, eid, k), "imported": cds is not None,
                  "version": _ver(c, cds)}
    return out
