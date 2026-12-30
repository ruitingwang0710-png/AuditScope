"""
intake.py - Client data intake service (P0)
===========================================
The steps behind pages 1-3 as plain functions over a SQLite connection, so the
UI, the demo builder and the tests run the same code:

  engagement profile    save_profile / get_profile
  client files          store_file (original bytes + SHA-256 kept)
  trial balances        parse -> standardise (ingest/) -> confirm_tb (new data
                        version; the old one is kept) -> run_validation
  account mapping       suggest_mappings (never confirms) / set_mapping
  statement lines       statements (engines.fs_mapping)
  group structure       save_entities / save_components / group_aggregate
  bridge                prepare_scoping writes the existing components /
                        accounts tables from the mapped trial balances, so
                        materiality, scoping and sampling keep working
  impact                version_impact: what a new trial balance changes

Engines stay pure; this module does the reading and writing.
"""
from __future__ import annotations

import csv
import json
import os
from datetime import datetime
from functools import lru_cache

import pandas as pd

import db
import protect
import standards
from engines import account_tree, coa_mapping, fs_mapping, group_structure, tb_checks
from engines import fx as fx_engine
from engines import tb_versions
from engines.unseen import UNSEEN
from ingest import header as hdr
from ingest import reader, trial_balance
from ingest.amounts import norm_text, parse_amount

HERE = os.path.dirname(os.path.abspath(__file__))
REF_DIR = os.path.join(HERE, "data", "reference")
FORMAT_VERSION = "GE2019"

TB_KINDS = ["本期", "上期", "期初"]
TB_STAGES = ["初步", "审定前", "客户调整后", "最终"]
DOC_TYPES = ["科目余额表", "集团架构及子公司清单", "财务报表", "科目组成及明细", "会计科目表",
             "上年度审计报告", "合并报表底稿", "合并调整及抵销分录", "关联方清单", "会计政策",
             "企业基本情况介绍", "营业执照", "公司章程", "组织架构", "业务流程说明",
             "内部控制制度", "重大合同清单", "董事会及股东会会议纪要", "序时账",
             "集团内部往来明细", "集团内部交易明细", "电子发票（数电票）", "银行流水", "其他客户资料"]
FS_STAGES = ["客户原始报表", "客户更新报表", "审计调整前报表", "审计调整后报表", "最终报表"]
CORE_DOCS = ["科目余额表", "集团架构及子公司清单", "科目组成及明细", "财务报表"]
OPTIONAL_DOCS = ["会计科目表", "上年度审计报告", "合并报表底稿", "关联方清单", "会计政策",
                 "企业基本情况介绍"]
ENTITY_TYPES = ["普通非上市企业", "A股上市公司", "境内外同时上市企业", "国有企业", "外商投资企业",
                "拟上市企业", "其他企业"]
ENGAGEMENT_TYPES = ["年度财务报表审计", "首次公开发行审计", "专项审计", "其他鉴证业务"]
COMPLETE = ["是", "否", "不确定"]

# DB column <-> engine field
_LINE_COLS = {"opening_debit_balance": "opening_debit", "opening_credit_balance":
              "opening_credit", "closing_debit_balance": "closing_debit",
              "closing_credit_balance": "closing_credit", "opening_net_balance": "opening_net",
              "closing_net_balance": "closing_net", "parent_account_code": "parent_code",
              "auxiliary_dimension": "auxiliary"}


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _records(df: pd.DataFrame) -> list[dict]:
    return df.astype(object).where(df.notna(), None).to_dict("records")


# ----------------------------------------------------------------- reference data
@lru_cache(maxsize=1)
def reference() -> tuple[list[dict], dict, list[dict]]:
    """(reference chart rows, lookup index, statement lines of FORMAT_VERSION)."""
    with open(os.path.join(REF_DIR, "cas_accounts.csv"), encoding="utf-8") as f:
        ref = [dict(r) for r in csv.DictReader(f)]
    for r in ref:
        r["contra"] = int(r["contra"] or 0)
        r["needs_detail"] = int(r["needs_detail"] or 0)
    with open(os.path.join(REF_DIR, "fs_lines.csv"), encoding="utf-8") as f:
        fs = [dict(r) for r in csv.DictReader(f) if r["format_version"] == FORMAT_VERSION]
    for r in fs:
        r["order"], r["sign"] = int(r["order"]), int(r["sign"])
    return ref, coa_mapping.build_index(ref), fs


# ----------------------------------------------------------------- engagement
PROFILE_FIELDS = ["client_name", "group_name", "project_name", "financial_year",
                  "period_start", "period_end", "currency", "presentation_currency",
                  "entity_type", "listing_status", "industry", "engagement_type",
                  "accounting_framework", "auditing_framework", "first_or_recurring",
                  "audit_scope_type", "partner", "team_members", "reviewed_by",
                  "prepared_by", "status", "acceptance_status", "independence_status",
                  "engagement_letter_ref", "risk_level"]


def get_profile(c) -> dict | None:
    df = db.read_sql("SELECT * FROM engagements ORDER BY engagement_id LIMIT 1", c)
    return _records(df)[0] if len(df) else None


def engagement_id(c) -> int | None:
    p = get_profile(c)
    return int(p["engagement_id"]) if p else None


def save_profile(c, data: dict, by: str) -> int:
    """Create or update the engagement (the auditor enters it - no CSV)."""
    if not (data.get("client_name") or "").strip():
        raise ValueError("请填写客户名称")
    ps, pe = data.get("period_start"), data.get("period_end")
    if ps and pe and str(ps) > str(pe):
        raise ValueError("财务报表期间开始日不能晚于结束日")
    row = {k: (str(v).strip() if isinstance(v, str) else v) for k, v in data.items()
           if k in PROFILE_FIELDS}
    row.setdefault("group_name", row.get("client_name"))
    if pe and not row.get("financial_year"):
        row["financial_year"] = int(str(pe)[:4])
    row["jurisdiction"] = "CN"
    old = get_profile(c)
    if old:
        sets = ", ".join(f"{k}=?" for k in row)
        c.execute(f"UPDATE engagements SET {sets} WHERE engagement_id=?",
                  (*row.values(), old["engagement_id"]))
        eid = int(old["engagement_id"])
        changed = [k for k in row if str(old.get(k) or "") != str(row[k] or "")]
        if changed:
            db.log_change(c, eid, "engagement", str(eid), None, None,
                          "更新项目信息：" + "、".join(changed), by)
    else:
        cols = ", ".join(row)
        cur = c.execute(f"INSERT INTO engagements ({cols}) VALUES "
                        f"({', '.join('?' * len(row))})", tuple(row.values()))
        eid = cur.lastrowid
        db.log_change(c, eid, "engagement", str(eid), None, "created", "创建审计项目", by)
    c.commit()
    return eid


# ----------------------------------------------------------------- files
def store_file(c, eid: int, content: bytes, name: str, doc_type: str, by: str,
               doc_stage: str | None = None, entity_id: int | None = None,
               note: str | None = None) -> tuple[int, str | None]:
    """Keep the original file and its hash. Returns (file_id, name of identical file)."""
    ext = os.path.splitext(name)[1].lower().lstrip(".")
    if ext not in ("xlsx", "xlsm", "xls", "csv", "txt", "pdf", "docx", "doc", "png", "jpg",
                   "jpeg", "zip", "xml"):
        raise ValueError(f"不支持的文件类型 .{ext}")
    sealed = protect.seal_blob(c, content)     # V4.5: encrypted at rest; refuses another key
    h = reader.file_hash(content)
    dup = c.execute("SELECT original_name FROM source_files WHERE engagement_id=? AND "
                    "file_hash=? ORDER BY file_id LIMIT 1", (eid, h)).fetchone()
    cur = c.execute("INSERT INTO source_files (engagement_id, original_name, file_hash, "
                    "file_type, doc_type, doc_stage, entity_id, uploaded_by, status, note, "
                    "size_bytes) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (eid, name, h, ext, doc_type, doc_stage, entity_id, by, "已接收", note,
                     len(content)))
    fid = cur.lastrowid
    c.execute("INSERT INTO source_blobs (file_id, content) VALUES (?,?)", (fid, sealed))
    c.commit()
    return fid, (dup[0] if dup else None)


def file_content(c, file_id: int) -> bytes:
    """The original file. A ValueError with the reason when it cannot be opened."""
    row = c.execute("SELECT content FROM source_blobs WHERE file_id=?", (file_id,)).fetchone()
    if not row:
        raise ValueError("原始文件不存在")
    protect.check_key(c)
    return protect.open_blob(row[0])


def list_files(c, eid: int) -> pd.DataFrame:
    return db.read_sql("SELECT f.file_id, f.original_name, f.doc_type, f.doc_stage, "
                       "e.entity_name, f.status, f.data_version, f.amount_unit, "
                       "f.validation_status, f.uploaded_by, f.uploaded_at, f.size_bytes, "
                       "f.file_hash FROM source_files f LEFT JOIN legal_entities e "
                       "ON e.entity_id = f.entity_id WHERE f.engagement_id=? "
                       "ORDER BY f.file_id DESC", c, params=(eid,))


# ----------------------------------------------------------------- parsing
def parse_sheet(sheet: reader.Sheet, file_name: str = "") -> dict:
    """Header, recognised fields and title metadata of one sheet."""
    h = hdr.detect_header(sheet.rows)
    fields = hdr.recognise_fields(h["labels"])
    meta = hdr.detect_meta(sheet.rows, h["start"], file_name)
    if meta.get("entity_name") is None and "entity_name" in fields:
        vals = {norm_text(r[fields["entity_name"]["col"]]) for r in
                sheet.rows[h["end"] + 1:h["end"] + 50]
                if fields["entity_name"]["col"] < len(r) and norm_text(r[fields[
                    "entity_name"]["col"]])}
        if len(vals) == 1:
            meta["entity_name"], meta["entity_evidence"] = vals.pop(), "entity column"
    return {"header": h, "fields": fields, "meta": meta,
            "missing": hdr.required_missing(fields)}


def standardise(sheet: reader.Sheet, header: dict, mapping: dict[str, int], unit: str,
                convention: str = trial_balance.DEBIT_POSITIVE,
                exclude_hidden: bool = False, segments: str | None = None) -> dict:
    res = trial_balance.standardise(sheet.rows, header["end"], mapping, header["labels"],
                                    unit, convention, sheet.hidden_rows, exclude_hidden)
    lines, tree_issues = account_tree.build_tree(res["lines"], segments)
    res["lines"], res["tree_issues"] = lines, tree_issues
    if sheet.formulas_without_value:
        res["issues"].append({"source_row": None, "field": "file", "severity": "Warning",
                              "message": f"工作表有 {sheet.formulas_without_value} 个公式单元格"
                                         f"没有计算结果（文件未经 Excel 重新计算保存）。"
                                         f"合计行不导入；如科目行金额是公式，请在 Excel 中"
                                         f"打开、保存后重新上传"})
    return res


# ----------------------------------------------------------------- datasets
def confirm_tb(c, eid: int, entity_id: int, file_id: int, sheet: str, result: dict,
               *, kind: str, stage: str, period_start: str | None, period_end: str | None,
               unit: str, by: str, currency: str | None = None,
               unit_in_file: str | None = None, entity_in_file: str | None = None,
               complete: str = "不确定", convention: str | None = None,
               segments: str | None = None, mapping: dict | None = None) -> int:
    """Write a standardised trial balance as the next data version of (entity, kind)."""
    if kind not in TB_KINDS:
        raise ValueError(f"kind must be one of {TB_KINDS}")
    if not result["lines"]:
        raise ValueError("没有可导入的科目行")
    v = c.execute("SELECT COALESCE(MAX(version_no), 0) FROM tb_datasets WHERE "
                  "engagement_id=? AND entity_id=? AND tb_kind=?",
                  (eid, entity_id, kind)).fetchone()[0] + 1
    c.execute("UPDATE tb_datasets SET is_current=0 WHERE engagement_id=? AND entity_id=? "
              "AND tb_kind=?", (eid, entity_id, kind))
    cur = c.execute(
        "INSERT INTO tb_datasets (engagement_id, entity_id, source_file_id, source_sheet, "
        "tb_kind, tb_stage, period_start, period_end, currency, amount_unit, unit_in_file, "
        "entity_in_file, version_no, is_current, is_complete_ledger, sign_convention, "
        "coa_segments, field_sources, parse_issues, confirmed_by, confirmed_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,1,?,?,?,?,?,?,?)",
        (eid, entity_id, file_id, sheet, kind, stage, period_start, period_end, currency,
         unit, unit_in_file, entity_in_file, v, complete, convention, segments,
         json.dumps(result["field_sources"], ensure_ascii=False),
         json.dumps(result["issues"] + result.get("tree_issues", []), ensure_ascii=False),
         by, _now()))
    ds = cur.lastrowid
    rows = []
    for ln in result["lines"]:
        rows.append((ds, eid, entity_id, file_id, sheet, ln.get("source_row"), period_start,
                     period_end, ln["account_code"], ln.get("account_name"),
                     ln.get("parent_code"), ln.get("account_level"), ln.get("client_level"),
                     ln.get("is_leaf_account"), ln.get("root_code"), ln.get("root_inferred"),
                     ln.get("hierarchy_source"), ln.get("opening_debit"),
                     ln.get("opening_credit"), ln.get("period_debit"), ln.get("period_credit"),
                     ln.get("ytd_debit"), ln.get("ytd_credit"), ln.get("closing_debit"),
                     ln.get("closing_credit"), ln.get("opening_net"), ln.get("closing_net"),
                     ln.get("currency") or currency, unit, ln.get("auxiliary"), v))
    c.executemany(
        "INSERT INTO tb_lines (dataset_id, engagement_id, entity_id, source_file_id, "
        "source_sheet, source_row, reporting_period_start, reporting_period_end, "
        "account_code, account_name, parent_account_code, account_level, client_level, "
        "is_leaf_account, root_code, root_inferred, hierarchy_source, "
        "opening_debit_balance, opening_credit_balance, period_debit, period_credit, "
        "ytd_debit, ytd_credit, closing_debit_balance, closing_credit_balance, "
        "opening_net_balance, closing_net_balance, currency, amount_unit, "
        "auxiliary_dimension, data_version) VALUES "
        "(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    c.execute("UPDATE source_files SET entity_id=?, period_start=?, period_end=?, "
              "currency=?, amount_unit=?, data_version=?, status='已导入', "
              "parsing_config=? WHERE file_id=?",
              (entity_id, period_start, period_end, currency, unit, v,
               json.dumps({"sheet": sheet, "mapping": mapping, "unit": unit,
                           "convention": convention, "segments": segments},
                          ensure_ascii=False), file_id))
    ename = entity_name(c, entity_id)
    db.log_change(c, eid, "trial_balance", f"{ename}/{kind}", f"v{v - 1}" if v > 1 else None,
                  f"v{v}", f"导入{kind}科目余额表（{stage}，{len(rows)} 行，单位{unit}）", by)
    c.commit()
    suggest_mappings(c, eid, entity_id)
    run_validation(c, eid, ds)
    return ds


def datasets(c, eid: int) -> pd.DataFrame:
    return db.read_sql("SELECT d.dataset_id, e.entity_name, d.entity_id, d.tb_kind, "
                       "d.tb_stage, d.version_no, d.is_current, d.period_start, d.period_end, "
                       "d.amount_unit, d.currency, d.is_complete_ledger, d.confirmed_by, "
                       "d.confirmed_at, f.original_name, d.source_sheet, "
                       "(SELECT COUNT(*) FROM tb_lines l WHERE l.dataset_id=d.dataset_id) "
                       "AS lines FROM tb_datasets d LEFT JOIN legal_entities e ON "
                       "e.entity_id=d.entity_id LEFT JOIN source_files f ON "
                       "f.file_id=d.source_file_id WHERE d.engagement_id=? "
                       "ORDER BY e.entity_name, d.tb_kind, d.version_no DESC", c,
                       params=(eid,))


def dataset(c, dataset_id: int) -> dict:
    df = db.read_sql("SELECT * FROM tb_datasets WHERE dataset_id=?", c, params=(dataset_id,))
    if not len(df):
        raise ValueError("数据版本不存在")
    d = _records(df)[0]
    d["field_sources"] = json.loads(d["field_sources"] or "{}")
    d["parse_issues"] = json.loads(d["parse_issues"] or "[]")
    return d


def current_dataset_id(c, eid: int, entity_id: int, kind: str = "本期",
                       version: int | None = None) -> int | None:
    if version is None:
        row = c.execute("SELECT dataset_id FROM tb_datasets WHERE engagement_id=? AND "
                        "entity_id=? AND tb_kind=? AND is_current=1", (eid, entity_id, kind)
                        ).fetchone()
    else:
        row = c.execute("SELECT dataset_id FROM tb_datasets WHERE engagement_id=? AND "
                        "entity_id=? AND tb_kind=? AND version_no=?",
                        (eid, entity_id, kind, version)).fetchone()
    return row[0] if row else None


def lines(c, dataset_id: int) -> list[dict]:
    df = db.read_sql("SELECT * FROM tb_lines WHERE dataset_id=? ORDER BY line_id", c,
                     params=(dataset_id,)).rename(columns=_LINE_COLS)
    return _records(df)


# ----------------------------------------------------------------- validation
def _pl_codes(c, eid: int, entity_id: int) -> set[str]:
    ref, idx, _ = reference()
    rows = c.execute("SELECT client_code, std_id FROM account_mappings WHERE engagement_id=? "
                     "AND entity_id=? AND status!='Unmapped'", (eid, entity_id)).fetchall()
    return {code for code, sid in rows if idx["by_id"].get(sid, {}).get("category") ==
            fs_mapping.PL}


def run_validation(c, eid: int, dataset_id: int, by: str | None = None) -> list[dict]:
    d = dataset(c, dataset_id)
    ln = lines(c, dataset_id)
    prior_id = current_dataset_id(c, eid, d["entity_id"], "上期") if d["tb_kind"] == "本期" \
        else None
    prior = lines(c, prior_id) if prior_id else None
    prof = get_profile(c) or {}
    ent = entity(c, d["entity_id"]) or {}
    f = c.execute("SELECT file_hash, file_id FROM source_files WHERE file_id=?",
                  (d["source_file_id"],)).fetchone()
    dup = None
    if f:
        r = c.execute("SELECT original_name FROM source_files WHERE engagement_id=? AND "
                      "file_hash=? AND file_id<? ORDER BY file_id LIMIT 1",
                      (eid, f[0], f[1])).fetchone()
        dup = r[0] if r else None
    tree_issues = [i for i in d["parse_issues"] if "severity" in i and "field" not in i]
    parse_issues = [i for i in d["parse_issues"] if "field" in i]
    facts = {"complete": d["is_complete_ledger"], "unit": d["amount_unit"],
             "unit_in_file": d["unit_in_file"], "period_start": d["period_start"],
             "period_end": d["period_end"], "engagement_period_start": prof.get("period_start"),
             "engagement_period_end": prof.get("period_end"), "kind": d["tb_kind"],
             "entity_name": ent.get("entity_name"), "entity_in_file": d["entity_in_file"],
             "currency": d["currency"], "functional_currency": ent.get("functional_currency"),
             "field_sources": d["field_sources"]}
    res = tb_checks.run_checks(facts, ln, prior, tree_issues, parse_issues, dup,
                               _pl_codes(c, eid, d["entity_id"]))
    c.execute("DELETE FROM validation_results WHERE dataset_id=?", (dataset_id,))
    fname = c.execute("SELECT original_name FROM source_files WHERE file_id=?",
                      (d["source_file_id"],)).fetchone()
    for r in res:
        key = "|".join(str(x or "") for x in (r["check_id"], d["entity_id"], d["tb_kind"],
                                               r["account_code"], r["field"]))
        src = (f"{fname[0] if fname else ''} / {d['source_sheet']}"
               + (f" / 第{r['source_row']}行" if r.get("source_row") else ""))
        c.execute("INSERT INTO validation_results (engagement_id, dataset_id, entity_id, "
                  "check_id, check_name, status, account_code, field, method, expected, "
                  "actual, difference, source_ref, cause, standard_refs, item_key) "
                  "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (eid, dataset_id, d["entity_id"], r["check_id"], r["check_name"],
                   r["status"], r["account_code"], r["field"], r["method"], r["expected"],
                   r["actual"], r["difference"], src, r["cause"],
                   standards.refs(r["check_id"]) or standards.refs("TB-CHK"), key))
    overall = tb_checks.summary(res)["overall"]
    c.execute("UPDATE source_files SET validation_status=? WHERE file_id=?",
              (overall, d["source_file_id"]))
    c.commit()
    return res


def validation_table(c, eid: int, current_only: bool = True) -> pd.DataFrame:
    q = ("SELECT r.result_id, e.entity_name, d.tb_kind, d.version_no, r.check_id, "
         "r.check_name, r.status, r.account_code, r.field, r.method, r.expected, r.actual, "
         "r.difference, r.source_ref, r.cause, r.standard_refs, r.item_key, "
         "f.mgmt_explanation, f.auditor_response, f.follow_up_status "
         "FROM validation_results r JOIN tb_datasets d ON d.dataset_id=r.dataset_id "
         "LEFT JOIN legal_entities e ON e.entity_id=r.entity_id "
         "LEFT JOIN validation_followups f ON f.engagement_id=r.engagement_id "
         "AND f.item_key=r.item_key WHERE r.engagement_id=?"
         + (" AND d.is_current=1" if current_only else "") +
         " ORDER BY e.entity_name, d.tb_kind, r.check_id, r.result_id")
    return db.read_sql(q, c, params=(eid,))


def save_followup(c, eid: int, item_key: str, mgmt: str | None, auditor: str | None,
                  status: str | None, by: str) -> None:
    c.execute("INSERT INTO validation_followups (engagement_id, item_key, mgmt_explanation, "
              "auditor_response, follow_up_status, updated_by, updated_at) "
              "VALUES (?,?,?,?,?,?,?) ON CONFLICT(engagement_id, item_key) DO UPDATE SET "
              "mgmt_explanation=excluded.mgmt_explanation, "
              "auditor_response=excluded.auditor_response, "
              "follow_up_status=excluded.follow_up_status, updated_by=excluded.updated_by, "
              "updated_at=excluded.updated_at",
              (eid, item_key, mgmt, auditor, status, by, _now()))
    c.commit()


def cross_document_checks(c, eid: int) -> list[dict]:
    """
    One line per check across documents: the worst stored result (module 2
    runs X-01/X-03..X-06, module 9 runs X-02 when a journal is confirmed), or
    which document is missing / that the check has not been run.
    """
    have = set(db.read_sql("SELECT DISTINCT doc_type FROM source_files WHERE "
                           "engagement_id=?", c, params=(eid,))["doc_type"])
    ents = entities(c, eid)
    if ents:
        have.add("集团架构及子公司清单")
    stored = db.read_sql(
        "SELECT r.check_id, r.status, r.cause FROM cross_check_results r WHERE "
        "r.engagement_id=? AND (r.scope='cross' OR (r.scope='journal' AND r.ref_id IN "
        "(SELECT jds_id FROM journal_datasets WHERE is_current=1 AND engagement_id=?)))",
        c, params=(eid, eid))
    stored["check_id"] = stored["check_id"].replace(
        {"J-06": "X-02", "B-01": "X-12", "B-02": "X-12", "B-03": "X-12", "B-04": "X-12"})
    order = [tb_checks.FAILED, tb_checks.WARNING, tb_checks.INSUFFICIENT, tb_checks.NA,
             tb_checks.PASSED]
    foreign = [e["entity_name"] for e in ents
               if (e.get("functional_currency") or "CNY").upper() not in CNY]
    need = [("X-01", "财务报表与科目余额表映射结果核对", "财务报表"),
            ("X-02", "序时账与科目余额表发生额勾稽", "序时账"),
            ("X-03", "科目组成明细与科目余额表核对", "科目组成及明细"),
            ("X-04", "集团内部往来余额核对", "集团架构及子公司清单"),
            ("X-05", "外币报表折算", None),
            ("X-06", "科目余额表公司与集团架构一致", "集团架构及子公司清单"),
            ("X-07", "单体数据与合并底稿勾稽", "合并报表底稿"),
            ("X-08", "合并底稿内部勾稽", "合并报表底稿"),
            ("X-09", "合并调整及抵销分录勾稽", "合并调整及抵销分录"),
            ("X-10", "内部往来、交易及权益抵销完整性", "合并调整及抵销分录"),
            ("X-11", "序时账收入与销项发票核对", "电子发票（数电票）"),
            ("X-12", "银行流水与账面核对", "银行流水")]
    out = []
    for cid, name, doc in need:
        got = stored[stored["check_id"] == cid]
        if cid == "X-05" and not foreign:
            out.append({"check_id": cid, "check_name": name, "status": tb_checks.NA,
                        "cause": "没有以外币为记账本位币的公司"})
        elif len(got):
            worst = min(got["status"], key=lambda s: order.index(s) if s in order else 9)
            bad = got[got["status"] == worst]
            cause = (bad["cause"].iloc[0] or "") + (f"（共 {len(bad)} 项）" if len(bad) > 1
                                                    else "")
            out.append({"check_id": cid, "check_name": name, "status": worst, "cause": cause})
        elif doc and doc not in have:
            out.append({"check_id": cid, "check_name": name, "status": tb_checks.INSUFFICIENT,
                        "cause": f"缺少资料：{doc}"})
        else:
            out.append({"check_id": cid, "check_name": name, "status": tb_checks.INSUFFICIENT,
                        "cause": "序时账已收到，尚未在模块 9 确认导入" if cid == "X-02" else
                        "资料已收到，尚未在“3 集团财务数据”导入" if cid in ("X-07", "X-08", "X-09",
                                                                    "X-10") else
                        "数电票已收到，尚未在模块 9 导入" if cid == "X-11" else
                        "银行流水已收到，尚未在模块 9 导入" if cid == "X-12" else
                        "资料已收到，尚未运行勾稽"})
    return out


# ----------------------------------------------------------------- entities
ENTITY_FIELDS = {
    "entity_name": ["公司名称", "单位名称", "子公司名称", "企业名称", "名称", "公司", "法人主体",
                    "company", "companyname", "entity", "entityname"],
    "short_name": ["简称", "公司简称", "shortname"],
    "uscc": ["统一社会信用代码", "社会信用代码", "信用代码", "uscc"],
    "registered_place": ["注册地", "注册地址", "注册地点", "注册国家/地区", "country"],
    "parent_name": ["母公司", "上级公司", "直接控股股东", "直接股东", "投资方", "股东", "parent"],
    "direct_pct": ["直接持股比例", "直接持股", "持股比例直接", "直接", "直接持股比例%"],
    "indirect_pct": ["间接持股比例", "间接持股", "间接", "间接持股比例%"],
    "voting_pct": ["表决权比例", "表决权", "表决权比例%", "votingrights"],
    "control_basis": ["控制依据", "控制关系", "控制判断"],
    "principal_business": ["主要业务", "业务性质", "主营业务", "经营范围"],
    "segment": ["业务板块", "板块", "分部", "segment"],
    "region": ["地区", "区域", "region"],
    "functional_currency": ["记账本位币", "本位币", "币种", "functionalcurrency"],
    "finance_system": ["财务系统", "erp", "核算系统", "财务软件"],
    "client_in_scope": ["是否纳入合并范围", "纳入合并范围", "合并范围", "是否合并", "纳入合并"],
    "scope_change": ["本期变动", "范围变动", "合并范围变动", "新增或处置"],
    "scope_change_date": ["变动日期", "合并范围变动日期"],
    "scope_change_reason": ["变动原因", "合并范围变动原因"],
}
ENTITY_COLS = list(ENTITY_FIELDS) + ["is_parent", "auditor_scope_view", "scope_basis",
                                     "coa_segments"]


def recognise_entity_fields(labels: list[str]) -> dict[str, int]:
    out, used = {}, set()
    for f, words in ENTITY_FIELDS.items():
        for j, lab in enumerate(labels):
            t = hdr.norm_label(lab).replace("%", "")
            if j not in used and t and (t in [w.replace("%", "") for w in words]):
                out[f] = j
                used.add(j)
                break
    return out


def _yes_no(v) -> str | None:
    s = norm_text(v).lower()
    if s in ("是", "y", "yes", "纳入", "√", "true", "1"):
        return "是"
    if s in ("否", "n", "no", "不纳入", "×", "false", "0"):
        return "否"
    return s or None


def _clean(v) -> str:
    """Trim and collapse spaces but keep the client's own characters (legal
    names keep full-width brackets; matching uses norm_text separately)."""
    return " ".join(str(v).split()) if v is not None else ""


def entities_from_sheet(sheet: reader.Sheet) -> tuple[list[dict], dict]:
    """Rows of a group-structure / entity list file, with the columns recognised."""
    rows = sheet.rows
    best, best_n = 0, 0
    for i, r in enumerate(rows[:30]):
        n = len(recognise_entity_fields([norm_text(v) for v in r]))
        if n > best_n:
            best, best_n = i, n
    labels = [norm_text(v) for v in rows[best]] if rows else []
    cols = recognise_entity_fields(labels)
    if "entity_name" not in cols:
        raise ValueError("未识别到“公司名称”列，请检查文件或手工录入")
    out = []
    for r in rows[best + 1:]:
        rec = {f: (r[j] if j < len(r) else None) for f, j in cols.items()}
        name = _clean(rec.get("entity_name"))
        if not name or norm_text(name) in ("合计", "总计"):
            continue
        rec["entity_name"] = name
        for f in ("direct_pct", "indirect_pct", "voting_pct"):
            v = rec.get(f)
            if v is None:
                continue
            s = norm_text(v)
            try:
                x = parse_amount(s.replace("%", ""))
                rec[f] = (x * 100 if x is not None and not s.endswith("%") and
                          isinstance(v, float) and x <= 1 else x)
            except ValueError:
                rec[f] = None
        rec["client_in_scope"] = _yes_no(rec.get("client_in_scope"))
        for f in rec:
            if isinstance(rec[f], str):
                rec[f] = _clean(rec[f]) or None
        out.append(rec)
    parents = {(x.get("parent_name") or "") for x in out}
    for x in out:
        x["is_parent"] = int(not x.get("parent_name") and x["entity_name"] in parents
                             or not x.get("parent_name") and len(out) > 1 and
                             x is out[0])
    return out, {"header_row": best + 1, "columns": {f: labels[j] for f, j in cols.items()}}


def entities(c, eid: int) -> list[dict]:
    return _records(db.read_sql("SELECT * FROM legal_entities WHERE engagement_id=? "
                                "ORDER BY is_parent DESC, entity_id", c, params=(eid,)))


def entity(c, entity_id: int) -> dict | None:
    df = db.read_sql("SELECT * FROM legal_entities WHERE entity_id=?", c, params=(entity_id,))
    return _records(df)[0] if len(df) else None


def entity_name(c, entity_id: int) -> str:
    e = entity(c, entity_id)
    return e["entity_name"] if e else str(entity_id)


def _name(v: str | None) -> str:
    """As somebody typed it, or pasted it from a web page with characters that nobody sees."""
    return UNSEEN.sub("", v or "").strip()


def add_entity(c, eid: int, name: str, by: str, **kw) -> int:
    name = _name(name)
    if not name:
        raise ValueError("请填写公司名称")
    if c.execute("SELECT 1 FROM legal_entities WHERE engagement_id=? AND entity_name=?",
                 (eid, name)).fetchone():
        raise ValueError(f"“{name}”已在实体清单中")
    cols = {k: v for k, v in kw.items() if k in ENTITY_COLS}
    cols.update(entity_name=name, engagement_id=eid, updated_by=by, source=kw.get(
        "source", "手工录入"))
    cur = c.execute(f"INSERT INTO legal_entities ({', '.join(cols)}) VALUES "
                    f"({', '.join('?' * len(cols))})", tuple(cols.values()))
    c.commit()
    return cur.lastrowid


def save_entities(c, eid: int, rows: list[dict], by: str, source: str = "手工录入") -> dict:
    """Upsert entities by entity_id (new rows inserted). Returns counts and issues."""
    issues = group_structure.validate_entities(rows)
    errors = [i for i in issues if i["severity"] == "Error"]
    if errors:
        raise ValueError("；".join(f"{i['entity']}: {i['message']}" for i in errors))
    keep = set()
    n_new = n_upd = 0
    for r in rows:
        vals = {k: r.get(k) for k in ENTITY_COLS if k in r}
        vals["entity_name"] = _name(r.get("entity_name"))
        if r.get("entity_id") not in (None, "") and not pd.isna(r.get("entity_id")):
            eid_ = int(r["entity_id"])
            sets = ", ".join(f"{k}=?" for k in vals)
            c.execute(f"UPDATE legal_entities SET {sets}, updated_by=?, updated_at=? WHERE "
                      f"entity_id=? AND engagement_id=?",
                      (*vals.values(), by, _now(), eid_, eid))
            keep.add(eid_)
            n_upd += 1
        else:
            vals.update(engagement_id=eid, updated_by=by, source=source)
            cur = c.execute(f"INSERT INTO legal_entities ({', '.join(vals)}) VALUES "
                            f"({', '.join('?' * len(vals))})", tuple(vals.values()))
            keep.add(cur.lastrowid)
            n_new += 1
    removed = 0
    for (x,) in c.execute("SELECT entity_id FROM legal_entities WHERE engagement_id=?",
                          (eid,)).fetchall():
        if x not in keep:
            used = c.execute("SELECT 1 FROM tb_datasets WHERE entity_id=? LIMIT 1",
                             (x,)).fetchone()
            if used:
                raise ValueError(f"{entity_name(c, x)} 已有导入的科目余额表，不能删除")
            c.execute("DELETE FROM legal_entities WHERE entity_id=?", (x,))
            c.execute("DELETE FROM component_entities WHERE entity_id=?", (x,))
            removed += 1
    db.log_change(c, eid, "group_structure", "entities", None, None,
                  f"实体清单：新增 {n_new}，更新 {n_upd}，删除 {removed}", by)
    c.commit()
    return {"new": n_new, "updated": n_upd, "removed": removed, "issues": issues}


# ----------------------------------------------------------------- components
def components(c, eid: int) -> list[dict]:
    comps = _records(db.read_sql("SELECT * FROM audit_components WHERE engagement_id=? "
                                 "ORDER BY component_id", c, params=(eid,)))
    links = c.execute("SELECT ce.component_id, e.entity_name FROM component_entities ce "
                      "JOIN legal_entities e ON e.entity_id=ce.entity_id").fetchall()
    for comp in comps:
        comp["entities"] = [n for cid, n in links if cid == comp["component_id"]]
    return comps


def save_component(c, eid: int, name: str, entity_names: list[str], by: str,
                   basis: str = "法律实体", significance: str = "待评价",
                   reason: str | None = None, status: str = "已确认",
                   component_id: int | None = None) -> int:
    name = _name(name)
    if not name:
        raise ValueError("请填写组成部分名称")
    ids = {e["entity_name"]: e["entity_id"] for e in entities(c, eid)}
    unknown = [n for n in entity_names if n not in ids]
    if unknown:
        raise ValueError("未知法律实体：" + "、".join(unknown))
    if component_id:
        c.execute("UPDATE audit_components SET component_name=?, basis=?, significance=?, "
                  "significance_reason=?, status=?, decided_by=?, decided_at=? WHERE "
                  "component_id=? AND engagement_id=?",
                  (name, basis, significance, reason, status, by, _now(), component_id, eid))
    else:
        component_id = c.execute(
            "INSERT INTO audit_components (engagement_id, component_name, basis, significance, "
            "significance_reason, status, decided_by, decided_at) VALUES (?,?,?,?,?,?,?,?)",
            (eid, name, basis, significance, reason, status, by, _now())).lastrowid
    c.execute("DELETE FROM component_entities WHERE component_id=?", (component_id,))
    c.executemany("INSERT INTO component_entities VALUES (?,?)",
                  [(component_id, ids[n]) for n in entity_names])
    db.log_change(c, eid, "component", name, None, status,
                  f"{basis}；实体：{'、'.join(entity_names) or '无'}；{significance}"
                  + (f"；{reason}" if reason else ""), by)
    c.commit()
    return component_id


def delete_component(c, eid: int, component_id: int, by: str) -> None:
    row = c.execute("SELECT component_name FROM audit_components WHERE component_id=? AND "
                    "engagement_id=?", (component_id, eid)).fetchone()
    c.execute("DELETE FROM component_entities WHERE component_id=?", (component_id,))
    c.execute("DELETE FROM audit_components WHERE component_id=?", (component_id,))
    if row:
        db.log_change(c, eid, "component", row[0], None, "deleted", "删除组成部分", by)
    c.commit()


def suggest_components(c, eid: int, by: str) -> int:
    """Add one suggested component per consolidated entity not yet in a component."""
    linked = {n for comp in components(c, eid) for n in comp["entities"]}
    n = 0
    for s in group_structure.suggest_components(entities(c, eid)):
        if not set(s["entity_names"]) & linked:
            save_component(c, eid, s["component_name"], s["entity_names"], by,
                           basis=s["basis"], status="建议",
                           reason="系统按法律实体建议，待集团项目组确认")
            n += 1
    return n


# ----------------------------------------------------------------- mapping
def _mapping_rows(c, eid: int, entity_id: int) -> dict[str, dict]:
    df = db.read_sql("SELECT * FROM account_mappings WHERE engagement_id=? AND entity_id=?",
                     c, params=(eid, entity_id))
    return {r["client_code"]: r for r in _records(df)}


def suggest_mappings(c, eid: int, entity_id: int) -> int:
    """
    Suggestions for first-level accounts (and sub-accounts whose own name points
    to a different statement line). Confirmed or manual mappings are kept.
    """
    ds = current_dataset_id(c, eid, entity_id) or current_dataset_id(c, eid, entity_id, "上期")
    if not ds:
        return 0
    ref, idx, _ = reference()
    ln = lines(c, ds)
    have = _mapping_rows(c, eid, entity_id)
    peers = {}
    for code, name, sid in c.execute(
            "SELECT client_code, client_name, std_id FROM account_mappings WHERE "
            "engagement_id=? AND entity_id!=? AND status='Confirmed'", (eid, entity_id)):
        peers[coa_mapping.norm_name(name)] = sid
    names = {x["account_code"]: x.get("account_name") for x in ln}
    tops = {x["account_code"]: x for x in ln if not x.get("parent_code")}
    parent_sugg = {}
    n = 0
    for x in ln:
        if x.get("auxiliary") and x["account_code"] in names and x["account_code"] in have:
            continue
        code = x["account_code"]
        is_top = code in tops
        if not is_top and x.get("auxiliary"):
            continue
        cands = coa_mapping.suggest({"account_code": code, "account_name": x.get(
            "account_name"), "parent_name": names.get(x.get("parent_code")),
            "root_code": x.get("root_code")}, idx, None, peers)
        best = cands[0] if cands else None
        if is_top:
            parent_sugg[code] = best
        else:
            root_best = parent_sugg.get(x.get("root_code")) or parent_sugg.get(
                x.get("parent_code"))
            if x.get("root_inferred") and code not in tops:
                # no first-level row in the file: map the account itself
                pass
            elif not best or best["score"] < coa_mapping.SCORES["normalised"] or (
                    root_best and best["fs_line"] == root_best["fs_line"]):
                continue                       # inherits its parent
        old = have.get(code)
        if old and old["status"] in ("Confirmed", "Unmapped") or (
                old and old.get("method") == "manual"):
            continue
        if not best:
            row = (eid, entity_id, code, x.get("account_name"), None, None, None, None,
                   None, 0, "Suggested", "无建议：请人工映射")
        else:
            row = (eid, entity_id, code, x.get("account_name"), best["std_id"],
                   best["std_code"], best["std_name"], None, best["method"], best["score"],
                   "Suggested", best["reason"])
        c.execute("INSERT INTO account_mappings (engagement_id, entity_id, client_code, "
                  "client_name, std_id, std_code, std_name, fs_line, method, score, status, "
                  "reason) VALUES (?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(engagement_id, "
                  "entity_id, client_code) DO UPDATE SET client_name=excluded.client_name, "
                  "std_id=excluded.std_id, std_code=excluded.std_code, "
                  "std_name=excluded.std_name, method=excluded.method, "
                  "score=excluded.score, reason=excluded.reason", row)
        n += 1
    c.commit()
    return n


def mapping_table(c, eid: int, entity_id: int) -> pd.DataFrame:
    """Accounts to map (first-level + separately mapped sub-accounts), with balances."""
    ds = current_dataset_id(c, eid, entity_id)
    if not ds:
        return pd.DataFrame()
    ref, idx, _ = reference()
    ln = {x["account_code"]: x for x in lines(c, ds) if not x.get("auxiliary")}
    m = _mapping_rows(c, eid, entity_id)
    rows = []
    for code, r in m.items():
        x = ln.get(code)
        if x is None:
            continue
        sid = r.get("std_id")
        refrow = idx["by_id"].get(sid, {})
        rows.append({"client_code": code, "client_name": r["client_name"],
                     "level": x.get("account_level"), "closing_net": x.get("closing_net"),
                     "std_id": sid, "std_name": refrow.get("name"),
                     "category": refrow.get("category"),
                     "fs_line": r.get("fs_line") or refrow.get("fs_line"),
                     "method": coa_mapping.METHOD_LABELS.get(r.get("method") or "",
                                                             r.get("method")),
                     "score": r.get("score"), "status": r["status"],
                     "reason": r.get("reason"), "version": r.get("mapping_version"),
                     "decided_by": r.get("decided_by")})
    df = db.empty_as_none(pd.DataFrame(rows))
    if len(df):
        df = df.sort_values("client_code").reset_index(drop=True)
    return df


def set_mapping(c, eid: int, entity_id: int, client_code: str, std_id: str | None,
                by: str, status: str = "Confirmed", reason: str | None = None,
                fs_line: str | None = None) -> None:
    """Record the auditor's decision (confirm / change / unmap) with a reason."""
    ref, idx, fs = reference()
    if std_id and std_id not in idx["by_id"]:
        raise ValueError(f"未知参考科目 {std_id}")
    if fs_line and fs_line not in {r["line"] for r in fs}:
        raise ValueError(f"未知报表项目 {fs_line}")
    old = _mapping_rows(c, eid, entity_id).get(client_code)
    if old is None:
        ds = current_dataset_id(c, eid, entity_id)
        nm = next((x.get("account_name") for x in lines(c, ds)
                   if x["account_code"] == client_code), None) if ds else None
        if nm is None:
            raise ValueError(f"科目 {client_code} 不在当前科目余额表中")
        old = {"client_name": nm, "std_id": None, "status": None, "mapping_version": 0,
               "method": None, "score": None}
    changed_std = (old.get("std_id") or None) != (std_id or None)
    ref_row = idx["by_id"].get(std_id, {})
    method = old.get("method") if not changed_std else "manual"
    if changed_std and not (reason or "").strip():
        raise ValueError("修改系统建议时请填写修改原因")
    version = int(old.get("mapping_version") or 0) + 1
    c.execute("INSERT INTO account_mappings (engagement_id, entity_id, client_code, "
              "client_name, std_id, std_code, std_name, fs_line, method, score, status, "
              "mapping_version, reason, decided_by, decided_at) VALUES "
              "(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(engagement_id, entity_id, "
              "client_code) DO UPDATE SET std_id=excluded.std_id, std_code=excluded.std_code, "
              "std_name=excluded.std_name, fs_line=excluded.fs_line, method=excluded.method, "
              "score=excluded.score, status=excluded.status, "
              "mapping_version=excluded.mapping_version, reason=excluded.reason, "
              "decided_by=excluded.decided_by, decided_at=excluded.decided_at",
              (eid, entity_id, client_code, old["client_name"], std_id,
               ref_row.get("code"), ref_row.get("name"), fs_line, method,
               old.get("score") if not changed_std else None, status, version,
               reason or old.get("reason"), by, _now()))
    db.log_change(c, eid, "mapping", f"{entity_name(c, entity_id)}/{client_code}",
                  f"{old.get('std_id') or '-'} ({old.get('status') or '-'})",
                  f"{std_id or '-'} ({status})", reason or "确认系统建议", by)
    c.commit()


def confirm_suggestions(c, eid: int, entity_id: int, codes: list[str], by: str) -> int:
    n = 0
    m = _mapping_rows(c, eid, entity_id)
    for code in codes:
        r = m.get(code)
        if r and r.get("std_id") and r["status"] == "Suggested":
            set_mapping(c, eid, entity_id, code, r["std_id"], by, "Confirmed",
                        fs_line=r.get("fs_line"))
            n += 1
    return n


def mapping_progress(c, eid: int, entity_id: int) -> dict:
    df = mapping_table(c, eid, entity_id)
    if not len(df):
        return {"total": 0, "confirmed": 0, "suggested": 0, "unmapped": 0}
    return {"total": len(df), "confirmed": int((df["status"] == "Confirmed").sum()),
            "suggested": int((df["status"] == "Suggested").sum()),
            "unmapped": int(((df["status"] == "Unmapped") | df["std_id"].isna()).sum())}


# ----------------------------------------------------------------- statements
def statements(c, eid: int, entity_id: int, dataset_id: int | None = None) -> dict | None:
    ds = dataset_id or current_dataset_id(c, eid, entity_id)
    if not ds:
        return None
    ref, idx, fs = reference()
    ln = lines(c, ds)
    eff = coa_mapping.effective_mappings(ln, _mapping_rows(c, eid, entity_id))
    out = fs_mapping.build_statements(ln, eff, idx["by_id"], fs)
    out["dataset_id"] = ds
    return out


CNY = ("CNY", "RMB", "人民币")


def fx_rate(c, eid: int, entity_id: int) -> dict | None:
    df = db.read_sql("SELECT * FROM fx_rates WHERE engagement_id=? AND entity_id=?", c,
                     params=(eid, entity_id))
    return _records(df)[0] if len(df) else None


def statements_cny(c, eid: int, e: dict, dataset_id: int | None = None
                   ) -> tuple[dict | None, str]:
    """
    Statements in RMB for group figures: RMB entities as they are; a foreign
    operation translated with the rates the auditor entered (CAS 19).
    Returns (statements or None, basis) where basis is 'CNY', 'translated' or
    'untranslated' (no rates yet: the statements stay in the functional currency).
    """
    st = statements(c, eid, e["entity_id"], dataset_id)
    if st is None:
        return None, "none"
    if (e.get("functional_currency") or "CNY").upper() in CNY:
        return st, "CNY"
    r = fx_rate(c, eid, e["entity_id"])
    if not r or not (r.get("closing_rate") and r.get("average_rate")
                     and r.get("historical_rate")):
        return st, "untranslated"
    out = fx_engine.translate(st, r["closing_rate"], r["average_rate"], r["historical_rate"],
                              r.get("opening_rate"), r.get("opening_re_cny"))
    out["dataset_id"] = st["dataset_id"]
    out["rate_source"] = r.get("rate_source")
    return out, "translated"


def group_aggregate(c, eid: int, by: str = "entity") -> dict:
    """Pre-elimination sum of statement lines by entity, component or segment."""
    ents = entities(c, eid)
    meta = {e["entity_name"]: dict(e) for e in ents}
    per, translated = {}, []
    for e in ents:
        st, basis = statements_cny(c, eid, e)
        if st:
            per[e["entity_name"]] = st["lines"]
            if basis == "translated":
                meta[e["entity_name"]]["functional_currency"] = "CNY"
                translated.append(f"{e['entity_name']}（{e.get('functional_currency')} → "
                                  f"人民币，折算差额 {st['fx']['translation_difference']:,.2f}）")
    if by == "component":
        groups = {comp["component_name"]: comp["entities"] for comp in components(c, eid)}
    elif by == "segment":
        groups = {}
        for e in ents:
            groups.setdefault(e.get("segment") or "（未填板块）", []).append(e["entity_name"])
    else:
        groups = None
    out = group_structure.aggregate(per, meta, groups)
    out["translated"] = translated
    if translated:
        out["basis"] = ("抵销前汇总（未抵销内部往来及交易；外币报表已按审计人员录入的汇率折算："
                        + "、".join(translated) + "）")
    return out


def benchmark_candidates(c, eid: int) -> list[dict]:
    """Materiality benchmarks from the mapped trial balances (group sum + each entity)."""
    out = []
    agg_tot: dict[str, float] = {}
    srcs, skipped = [], []
    for e in entities(c, eid):
        st = statements(c, eid, e["entity_id"])
        if not st:
            continue
        ccy = (e.get("functional_currency") or "CNY").upper()
        ver = c.execute("SELECT version_no, tb_stage FROM tb_datasets WHERE dataset_id=?",
                        (st["dataset_id"],)).fetchone()
        label = f"{e['entity_name']} 科目余额表 v{ver[0]}（{ver[1]}）"
        for cand in fs_mapping.benchmark_candidates(st["totals"], label):
            out.append(dict(cand, level="单体", entity=e["entity_name"], currency=ccy))
        st_cny, basis = statements_cny(c, eid, e, st["dataset_id"])
        if not group_structure.in_consolidation(e):
            skipped.append(f"{e['entity_name']}（不在合并范围）")
        elif basis in ("CNY", "translated"):
            for k, v in st_cny["totals"].items():
                agg_tot[k] = agg_tot.get(k, 0.0) + v
            srcs.append(f"{e['entity_name']} v{ver[0]}" + ("（已折算）" if basis == "translated"
                                                           else ""))
        else:
            skipped.append(f"{e['entity_name']}（{ccy} 未折算）")
    if srcs:
        note = "抵销前汇总：" + "、".join(srcs) + ("；未含 " + "、".join(skipped) if skipped
                                               else "")
        out[:0] = [dict(cand, level="集团（抵销前汇总）", entity=None, currency="CNY")
                   for cand in fs_mapping.benchmark_candidates(agg_tot, note)]
    return out


# ----------------------------------------------------------------- bridge
def prepare_scoping(c, eid: int, by: str, replace_legacy: bool = False) -> dict:
    """
    Write the existing scoping inputs (components / accounts tables) from the
    mapped trial balances: one row per audit component, one account row per
    component x statement line. Risk ratings already entered are kept.
    """
    legacy = c.execute("SELECT COUNT(*) FROM components WHERE source IS NULL OR "
                       "source!='tb'").fetchone()[0]
    if legacy and not replace_legacy:
        raise ValueError("该项目已有通过 CSV 模板导入的组成部分数据；确认替换后才能改用科目余额表数据")
    comps = components(c, eid)
    if not comps:
        raise ValueError("请先在“集团架构”中确定审计组成部分")
    ents = {e["entity_name"]: e for e in entities(c, eid)}
    risk_c = dict(c.execute("SELECT entity_id, risk_rating FROM components WHERE "
                            "source='tb'").fetchall())
    risk_a = {(r[0], r[1]): r[2] for r in c.execute(
        "SELECT entity_id, account_code, risk_rating FROM accounts WHERE source='tb'")}
    if replace_legacy:
        c.execute("DELETE FROM components WHERE source IS NULL OR source!='tb'")
        c.execute("DELETE FROM accounts WHERE source IS NULL OR source!='tb'")
    c.execute("DELETE FROM components WHERE source='tb'")
    c.execute("DELETE FROM accounts WHERE source='tb'")
    skipped, used, n_acc = [], [], 0
    next_acc = (c.execute("SELECT COALESCE(MAX(account_id), 0) FROM accounts").fetchone()[0]
                + 1)
    for comp in comps:
        if comp.get("status") == "建议":
            skipped.append(f"{comp['component_name']}（组成部分尚未确认）")
            continue
        tot: dict[str, float] = {}
        lines_by: dict[str, dict] = {}
        for n in comp["entities"]:
            e = ents.get(n)
            st, basis = statements_cny(c, eid, e) if e else (None, "none")
            if not st:
                skipped.append(f"{n}（无科目余额表）")
                continue
            if basis == "untranslated":
                skipped.append(f"{n}（{e['functional_currency']} 未折算）")
                continue
            ver = c.execute("SELECT version_no FROM tb_datasets WHERE dataset_id=?",
                            (st["dataset_id"],)).fetchone()[0]
            used.append(f"{n} v{ver}" + ("（已折算）" if basis == "translated" else ""))
            for k, v in st["totals"].items():
                tot[k] = tot.get(k, 0.0) + v
            for ln in st["lines"]:
                if ln["line"] == fs_mapping.UNMAPPED_LINE:
                    continue
                agg = lines_by.setdefault(ln["line"], {"amount": 0.0, "opening": 0.0,
                                                       "category": ln["category"],
                                                       "statement": ln["statement"]})
                agg["amount"] += ln["amount"]
                agg["opening"] += ln["opening_amount"]
        if not tot:
            continue
        cid = int(comp["component_id"])
        c.execute("INSERT INTO components (entity_id, engagement_id, entity_name, revenue, "
                  "pbt, assets, liabilities, risk_rating, source) VALUES (?,?,?,?,?,?,?,?,'tb')",
                  (cid, eid, comp["component_name"], tot.get("营业收入", 0.0),
                   tot.get("利润总额", 0.0), tot.get("资产总计", 0.0), tot.get("负债合计", 0.0),
                   risk_c.get(cid) or "Not assessed"))
        for line, agg in lines_by.items():
            if abs(agg["amount"]) < 0.01 and abs(agg["opening"]) < 0.01:
                continue
            mv = agg["amount"] if agg["statement"] == "IS" else agg["amount"] - agg["opening"]
            c.execute("INSERT INTO accounts (account_id, entity_id, account_code, account_name, "
                      "account_type, balance, movement, risk_rating, source) "
                      "VALUES (?,?,?,?,?,?,?,?,'tb')",
                      (next_acc, cid, line, line, agg["category"], round(agg["amount"], 2),
                       round(mv, 2), risk_a.get((cid, line)) or "Not assessed"))
            next_acc += 1
            n_acc += 1
    note = "范围确定数据来自：" + "、".join(used) + ("；未包含：" + "、".join(skipped)
                                                if skipped else "")
    db.log_change(c, eid, "scoping_data", "tb", None, _now(), note, by)
    c.commit()
    return {"components": len(comps) - sum(1 for s in skipped if "尚未确认" in s),
            "accounts": n_acc, "used": used, "skipped": skipped}


def last_prepared(c, eid: int) -> str | None:
    row = c.execute("SELECT MAX(changed_at) FROM review_logs WHERE engagement_id=? AND "
                    "object_type='scoping_data'", (eid,)).fetchone()
    return row[0] if row else None


# ----------------------------------------------------------------- versions
def version_diff(c, eid: int, entity_id: int, kind: str, old_v: int, new_v: int) -> dict:
    a = current_dataset_id(c, eid, entity_id, kind, old_v)
    b = current_dataset_id(c, eid, entity_id, kind, new_v)
    if not a or not b:
        raise ValueError("所选版本不存在")
    return tb_versions.diff(lines(c, a), lines(c, b))


def version_impact(c, eid: int, entity_id: int, kind: str = "本期") -> list[dict]:
    """What the latest trial balance version changes for work already done."""
    vs = [r[0] for r in c.execute("SELECT version_no FROM tb_datasets WHERE engagement_id=? "
                                  "AND entity_id=? AND tb_kind=? ORDER BY version_no",
                                  (eid, entity_id, kind))]
    if len(vs) < 2:
        return []
    old_v, new_v = vs[-2], vs[-1]
    d = version_diff(c, eid, entity_id, kind, old_v, new_v)
    items = []
    s = d["summary"]
    items.append({"area": "数据", "impact": f"v{old_v} → v{new_v}：新增 {s['added']}、删除 "
                                           f"{s['removed']}、改名 {s['renamed']}、金额变化 "
                                           f"{s['changed']} 个科目"})
    if kind != "本期":
        return items
    old = statements(c, eid, entity_id, current_dataset_id(c, eid, entity_id, kind, old_v))
    new = statements(c, eid, entity_id, current_dataset_id(c, eid, entity_id, kind, new_v))
    for k in ("利润总额", "营业收入", "资产总计", "所有者权益合计"):
        a, b = old["totals"].get(k, 0.0), new["totals"].get(k, 0.0)
        if abs(a - b) > 0.01:
            items.append({"area": "重要性水平", "impact": f"{k} {a:,.2f} → {b:,.2f}"
                                                         f"（{b - a:+,.2f}），如以此为基准需重新评估"})
    mat = db.active_materiality(c, eid)
    if mat and mat.get("benchmark_source") and entity_name(c, entity_id) in str(
            mat["benchmark_source"]):
        items.append({"area": "重要性水平", "impact": f"当前生效的重要性 v{mat.get('version_id')} "
                                                     f"的基准来源包含该公司旧版本数据"})
    when = c.execute("SELECT confirmed_at FROM tb_datasets WHERE engagement_id=? AND "
                     "entity_id=? AND tb_kind=? AND version_no=?",
                     (eid, entity_id, kind, new_v)).fetchone()[0]
    prep = last_prepared(c, eid)
    if prep and prep < when:
        items.append({"area": "集团审计范围", "impact": "范围确定数据在本次更新之前生成，需重新生成并"
                                                    "复核范围确定结果"})
    changed_lines = {ln["line"] for ln in new["lines"]} ^ {ln["line"] for ln in old["lines"]}
    o = {ln["line"]: ln["amount"] for ln in old["lines"]}
    changed_lines |= {ln["line"] for ln in new["lines"]
                      if abs(o.get(ln["line"], 0.0) - ln["amount"]) > 0.01}
    comp_ids = [r[0] for r in c.execute(
        "SELECT ce.component_id FROM component_entities ce WHERE ce.entity_id=?",
        (entity_id,))]
    if comp_ids and changed_lines:
        q = ("SELECT COUNT(*) FROM samples WHERE entity_id IN (%s) AND account_code IN (%s)"
             % (",".join("?" * len(comp_ids)), ",".join("?" * len(changed_lines))))
        n = c.execute(q, (*comp_ids, *changed_lines)).fetchone()[0]
        if n:
            items.append({"area": "审计抽样", "impact": f"{n} 个样本所在报表项目金额发生变化，"
                                                      f"抽样总体可能已变化"})
    if changed_lines:
        items.append({"area": "报表项目", "impact": "金额变化的报表项目：" + "、".join(
            sorted(changed_lines))})
    return items


# ----------------------------------------------------------------- status
def intake_status(c, eid: int | None) -> dict:
    """Documents received / missing, versions, mapping progress, open checks."""
    if eid is None:
        return {"profile": False}
    files = list_files(c, eid)
    ds = datasets(c, eid)
    ents = entities(c, eid)
    have = set(files["doc_type"]) if len(files) else set()
    if len(ents):
        have.add("集团架构及子公司清单")
    received = [d for d in CORE_DOCS + OPTIONAL_DOCS if d in have]
    missing_core = [d for d in CORE_DOCS if d not in have]
    cur = ds[ds["is_current"] == 1] if len(ds) else ds
    prog = {"total": 0, "confirmed": 0}
    for e in ents:
        p = mapping_progress(c, eid, e["entity_id"])
        prog["total"] += p["total"]
        prog["confirmed"] += p["confirmed"]
    vt = validation_table(c, eid)
    affected = []
    for e in ents:
        for it in version_impact(c, eid, e["entity_id"]):
            if it["area"] != "数据":
                affected.append(dict(it, entity=e["entity_name"]))
    return {"profile": True, "received": received, "missing_core": missing_core,
            "files": len(files), "entities": len(ents),
            "entities_with_tb": int(cur[cur["tb_kind"] == "本期"]["entity_id"].nunique())
            if len(cur) else 0,
            "versions": cur[["entity_name", "tb_kind", "version_no", "tb_stage"]].to_dict(
                "records") if len(cur) else [],
            "mapping": prog,
            "checks_failed": int((vt["status"] == tb_checks.FAILED).sum()) if len(vt) else 0,
            "checks_warning": int((vt["status"] == tb_checks.WARNING).sum()) if len(vt) else 0,
            "affected": affected}
