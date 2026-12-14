"""
einvoice.py - Fully digital e-invoices (数电票) service, V4.3
===========================================================
Imports a company's e-invoice XML (one file or a zip, read by
ingest/einvoice.py), keeps each invoice as read, and sets the company's
revenue in the journal against its output invoices: X-11, the whole
population of revenue vouchers rather than a sample (engines/einvoice_match).

X-11 runs on import, when a journal is confirmed and with the other cross-
document checks; its results are stored with them (module 2, dashboard,
follow-ups in validation_followups). The live comparison (module 9) and a
sample's invoice (modules 10.1 and 11) are recomputed from the stored data,
so they always reflect the current journal and invoices.
"""
from __future__ import annotations

import json

import pandas as pd

import db
import fieldwork
import intake
import planning
from engines import einvoice_match as M
from engines import tb_checks
from ingest import einvoice as rd

_now = intake._now
_records = intake._records
DOC_TYPE = "电子发票（数电票）"
DIRECTIONS = {"销项": "Output (sales)", "进项": "Input (purchases)"}


def direction(ent: dict, inv: dict) -> str | None:
    """销项 when the company issued the invoice, 进项 when it received it."""
    tid = (ent.get("uscc") or "").strip().upper()
    for side, key in (("销项", "seller"), ("进项", "buyer")):
        if tid and (inv.get(f"{key}_tax_id") or "").strip().upper() == tid:
            return side
    for side, key in (("销项", "seller"), ("进项", "buyer")):
        if any(M.same_party(n, inv.get(f"{key}_name"))
               for n in (ent.get("entity_name"), ent.get("short_name")) if n):
            return side
    return None


def guess_entity(c, eid: int, invoices: list[dict]) -> int | None:
    """The company most of the invoices were issued or received by."""
    best, top = None, 0
    for e in intake.entities(c, eid):
        n = sum(1 for i in invoices if direction(e, i))
        if n > top:
            best, top = e["entity_id"], n
    return best


def read(content: bytes, name: str) -> dict:
    return rd.read_bundle(content, name)


def import_invoices(c, eid: int, entity_id: int, file_id: int, bundle: dict,
                    by: str) -> dict:
    """
    Store the invoices of one upload for one company. An invoice the company
    neither issued nor received is left out; one already imported for the
    company is not imported twice. Re-runs X-11.
    """
    ent = intake.entity(c, entity_id)
    if not ent:
        raise ValueError("公司不存在")
    have = {r[0] for r in c.execute("SELECT invoice_number FROM einvoices WHERE "
                                    "engagement_id=? AND entity_id=?", (eid, entity_id))}
    added, dups, other = [], [], []
    for inv in bundle["invoices"]:
        d = direction(ent, inv)
        if d is None:
            other.append({"member": inv["member"], "reason":
                          f"销售方“{inv.get('seller_name')}”、购买方“{inv.get('buyer_name')}”"
                          f"均不是{ent['entity_name']}"})
            continue
        if inv["invoice_number"] in have:
            dups.append(inv["invoice_number"])
            continue
        have.add(inv["invoice_number"])
        c.execute("INSERT INTO einvoices (engagement_id, entity_id, file_id, member, direction, "
                  "invoice_number, invoice_type, issue_date, seller_name, seller_tax_id, "
                  "buyer_name, buyer_tax_id, amount_ex_tax, tax, amount_inc_tax, is_red, "
                  "original_number, remark, items, issues, imported_by, imported_at) VALUES "
                  "(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (eid, entity_id, file_id, inv["member"], d, inv["invoice_number"],
                   inv["invoice_type"], inv["issue_date"], inv["seller_name"],
                   inv["seller_tax_id"], inv["buyer_name"], inv["buyer_tax_id"],
                   inv["amount_ex_tax"], inv["tax"], inv["amount_inc_tax"], inv["is_red"],
                   inv["original_number"], inv["remark"], rd.items_json(inv["items"]),
                   json.dumps(inv["issues"], ensure_ascii=False), by, _now()))
        added.append(inv)
    c.execute("UPDATE source_files SET entity_id=?, status='已导入' WHERE file_id=?",
              (entity_id, file_id))
    out = {"added": len(added), "output": sum(1 for i in added if direction(ent, i) == "销项"),
           "duplicates": dups, "skipped": bundle["skipped"] + other,
           "with_issues": sum(1 for i in added if i["issues"])}
    db.log_change(c, eid, "einvoices", ent["entity_name"], None, f"+{len(added)}",
                  f"导入数电票 {len(added)} 张（销项 {out['output']} 张）；重复 {len(dups)} 张、"
                  f"未读取 {len(out['skipped'])} 个文件", by)
    c.commit()
    run_check(c, eid, by)
    return out


def invoices(c, eid: int, entity_id: int | None = None,
             side: str | None = None) -> pd.DataFrame:
    q = ("SELECT i.*, e.entity_name FROM einvoices i LEFT JOIN legal_entities e ON "
         "e.entity_id=i.entity_id WHERE i.engagement_id=?")
    args: list = [eid]
    if entity_id is not None:
        q += " AND i.entity_id=?"
        args.append(entity_id)
    if side:
        q += " AND i.direction=?"
        args.append(side)
    return pd.read_sql(q + " ORDER BY i.entity_id, i.issue_date, i.invoice_number", c,
                       params=args)


def entities_with_invoices(c, eid: int) -> list[int]:
    return [r[0] for r in c.execute("SELECT DISTINCT entity_id FROM einvoices WHERE "
                                    "engagement_id=? ORDER BY entity_id", (eid,))]


def reconcile(c, eid: int, entity_id: int) -> dict | None:
    """
    X-11 for one company on the current data: {"rows", "summary", "period",
    "jds_id", "subsequent"}; None when the company has no journal for the
    period.
    """
    jds = fieldwork.current_journal(c, eid, entity_id)
    if not jds:
        return None
    ps, pe = c.execute("SELECT period_start, period_end FROM journal_datasets WHERE jds_id=?",
                       (jds,)).fetchone()
    rev = fieldwork.je_params(c, eid)["revenue_lines"]
    lines = fieldwork.journal_lines(c, jds)
    vs = M.revenue_vouchers(lines, rev, "本期")
    sub = fieldwork.current_journal(c, eid, entity_id, fieldwork.DOC_KINDS[1])
    if sub:
        sl = [{**x, "in_period": 0} for x in fieldwork.journal_lines(c, sub)]
        vs += M.revenue_vouchers(sl, rev, "期后")
    invs = _records(invoices(c, eid, entity_id, "销项"))
    other = [x for x in lines if x.get("in_period", 1) and x.get("counterparty")
             and x.get("fs_line") not in rev]
    res = M.match(vs, invs, ps, pe, other)
    return {**res, "period": (ps, pe), "jds_id": jds, "subsequent": bool(sub)}


def run_check(c, eid: int, by: str | None = None) -> list[dict]:
    """X-11 for every company with output invoices; stored with the cross-document checks."""
    c.execute("DELETE FROM cross_check_results WHERE engagement_id=? AND scope='cross' AND "
              "check_id=?", (eid, M.CHECK_ID))
    for ent in entities_with_invoices(c, eid):
        name = intake.entity_name(c, ent)
        if not len(invoices(c, eid, ent, "销项")):
            continue
        r = reconcile(c, eid, ent)
        if r is None:
            res = [{"check_id": M.CHECK_ID, "check_name": M.CHECK_NAME,
                    "status": tb_checks.INSUFFICIENT, "method": "",
                    "cause": f"已导入{name}的销项发票，缺少本期序时账（模块 9 导入）"}]
        else:
            res = M.results(r["rows"], r["summary"])
        planning._save_results(c, eid, "cross", None, ent, name, res, by,
                               f"{name} 序时账及销项数电票")
    c.commit()
    df = planning.cross_results(c, eid)
    return df[df["check_id"] == M.CHECK_ID].to_dict("records")


def last_run(c, eid: int) -> str | None:
    return c.execute("SELECT MAX(run_at) FROM cross_check_results WHERE engagement_id=? AND "
                     "scope='cross' AND check_id=?", (eid, M.CHECK_ID)).fetchone()[0]


def stale(c, eid: int) -> list[str]:
    """Journals confirmed after X-11 last ran (X-11 re-runs on confirmation; this is a guard)."""
    last = last_run(c, eid)
    if not last or not entities_with_invoices(c, eid):
        return []
    return [f"{n} {k} v{v}（{at} 导入）" for n, k, v, at in c.execute(
        "SELECT e.entity_name, d.doc_kind, d.version_no, d.confirmed_at FROM journal_datasets d "
        "JOIN legal_entities e ON e.entity_id=d.entity_id WHERE d.engagement_id=? AND "
        "d.is_current=1 AND d.confirmed_at > ? AND d.entity_id IN (SELECT entity_id FROM "
        "einvoices WHERE engagement_id=?)", (eid, last, eid))]


def status(c, eid: int) -> dict:
    received = c.execute("SELECT COUNT(*) FROM source_files WHERE engagement_id=? AND "
                         "doc_type=?", (eid, DOC_TYPE)).fetchone()[0]
    n, out_n = c.execute("SELECT COUNT(*), SUM(direction='销项') FROM einvoices WHERE "
                         "engagement_id=?", (eid,)).fetchone()
    return {"files": received, "invoices": n, "output": out_n or 0,
            "entities": len(entities_with_invoices(c, eid))}


def voucher_status(c, eid: int, entity_id: int) -> dict[str, dict]:
    """voucher_key -> its X-11 row (for a sample drawn from the company's journal)."""
    if not len(invoices(c, eid, entity_id, "销项")):
        return {}
    r = reconcile(c, eid, entity_id)
    return {x["voucher_key"]: x for x in (r["rows"] if r else []) if x["voucher_key"]}


def sample_invoices(c, eid: int, samples: pd.DataFrame) -> dict[str, dict]:
    """
    transaction_hash -> X-11 row, for samples drawn from a journal population
    (the voucher is the transaction's document number).
    """
    if not len(samples) or not entities_with_invoices(c, eid):
        return {}
    tx = pd.read_sql("SELECT t.transaction_hash, t.document_number, p.entity_id FROM "
                     "transactions t JOIN populations p ON p.population_id=t.population_id "
                     "WHERE t.source='journal' AND p.engagement_id=?", c, params=(eid,))
    tx = tx[tx["transaction_hash"].isin(set(samples["transaction_hash"]))]
    out, cache = {}, {}
    for r in tx.itertuples():
        ent = int(r.entity_id)
        if ent not in cache:
            cache[ent] = voucher_status(c, eid, ent)
        row = cache[ent].get(r.document_number)
        if row:
            out[r.transaction_hash] = row
    return out
