"""
ingest/consolidation.py - Read the client's consolidation files (P2)
====================================================================
A PRC group sends what its consolidation team prepared:

  合并报表底稿 (consolidation workpaper)  one row per statement line; one
      column per company (母公司 / 子公司, foreign ones already translated),
      the simple sum (汇总数), consolidation adjustments and eliminations as
      debit / credit columns, and the consolidated amount (合并数). The header
      is often two rows: "合并抵销" above "借方 | 贷方".
  合并调整及抵销分录 (entries)  entry number, type, 摘要, statement line or
      account, debit, credit and the companies involved; the number, type
      and 摘要 are printed on the entry's first row only.
  集团内部交易明细 / 集团内部往来明细  intercompany sales (seller, buyer,
      amount, the seller's cost, what the buyer still holds at year end) and
      intercompany balances (company, counterparty, line, closing balance).

  read_workpaper / read_entries / read_ic   grid -> recognised columns + rows

Recognition only: every column role is shown to the auditor, who can change
it before the data is confirmed. Nothing here knows about auditing standards.
"""
from __future__ import annotations

import re
from typing import Any

from .amounts import UNIT_FACTORS, AmountError, detect_unit, looks_numeric, norm_text, \
    parse_amount
from .header import norm_label

# ----------------------------------------------------------------- shared
_TOTAL_WORDS = re.compile(r"^(合计|总计|小计)$|^本(页|表)合计")


def _amount(v: Any) -> float | None:
    try:
        return parse_amount(v)
    except (AmountError, ValueError):
        return None


def _unit(rows: list[list], upto: int) -> str:
    text = " ".join(norm_text(v) for r in rows[:upto + 1] for v in r if norm_text(v))
    return detect_unit(text) or "元"


def _header_labels(rows: list[list], top: int, two_rows: bool) -> list[str]:
    """One label per column; a group label ('合并抵销') is carried right over the
    columns its lower row splits ('借方 | 贷方')."""
    if not two_rows:
        return [norm_text(v) for v in rows[top]]
    up, low = list(rows[top]), list(rows[top + 1])
    width = max(len(up), len(low))
    up += [None] * (width - len(up))
    low += [None] * (width - len(low))
    out, last = [], None
    for j in range(width):
        u, d = norm_text(up[j]), norm_text(low[j])
        if u:
            last = u
        elif not d:
            last = None
        if d:
            out.append(f"{last}|{d}" if last and last != d else d)
        else:
            out.append(u)
    return out


def _is_side(label: str) -> bool:
    return bool(re.fullmatch(r"(借方?|贷方?)(金额)?", label))


def _find(rows: list[list], test, scan: int = 30) -> int | None:
    for i, r in enumerate(rows[:scan]):
        if test([norm_text(v) for v in r]):
            return i
    return None


# ----------------------------------------------------------------- workpaper
WP_ROLES = {"label": "报表项目", "entity": "单体报表（公司）", "aggregate": "汇总数",
            "adj_dr": "合并调整 借方", "adj_cr": "合并调整 贷方",
            "elim_dr": "合并抵销 借方", "elim_cr": "合并抵销 贷方",
            "consolidated": "合并数", "ignore": "不使用"}
WP_ROLES_EN = {"label": "Statement line", "entity": "Company column", "aggregate": "Sum",
               "adj_dr": "Adjustments Dr", "adj_cr": "Adjustments Cr",
               "elim_dr": "Eliminations Dr", "elim_cr": "Eliminations Cr",
               "consolidated": "Consolidated", "ignore": "Not used"}
_LABEL_WORDS = {"项目", "报表项目", "项目名称", "资产", "负债和所有者权益", "利润表项目"}


def _wp_role(label: str) -> str | None:
    t = norm_label(label)
    if not t:
        return None
    if re.search(r"合并数|合并金额|合并报表数|合并后", t):
        return "consolidated"
    if re.search(r"汇总数|简单汇总|汇总金额|单体合计|加总", t) or t in ("合计", "合计数"):
        return "aggregate"
    dr, cr = "借" in t, "贷" in t
    if re.search(r"抵销|抵消", t):
        return "elim_dr" if dr else "elim_cr" if cr else None
    if "调整" in t:
        return "adj_dr" if dr else "adj_cr" if cr else None
    return None


def _entity_of(label: str, names: dict[str, str], parent: str | None) -> str | None:
    t = norm_label(re.sub(r"[（(](折算后|人民币|单体|报表|调整后)[)）]|单体报表|报表数", "", label))
    if not t:
        return None
    if t in names:
        return names[t]
    if t in ("母公司", "母公司报表", "本部") and parent:
        return parent
    hit = [n for k, n in names.items() if len(k) >= 2 and (k in t or t in k)]
    return hit[0] if len(set(hit)) == 1 else None


def read_workpaper(sheet, names: dict[str, str], parent: str | None = None) -> dict:
    """
    names: {normalised name or short name: entity name}; parent: the parent's
    name (for a column headed 母公司). Returns {"columns": [{"index", "label",
    "role", "entity"}], "rows": [{"source_row", "label", "values": {index: amount}}],
    "unit", "header_row", "found"}.
    """
    rows = sheet.rows
    hi = _find(rows, lambda r: any(norm_label(v) in _LABEL_WORDS for v in r)
               and sum(1 for v in r if _wp_role(v) or _is_side(v)) >= 1)
    if hi is None:
        hi = _find(rows, lambda r: any(norm_label(v) in _LABEL_WORDS for v in r))
    if hi is None:
        return {"columns": [], "rows": [], "unit": "元", "header_row": None, "found": False}
    nxt = [norm_text(v) for v in rows[hi + 1]] if hi + 1 < len(rows) else []
    two = any(_is_side(v) for v in nxt) and not any(looks_numeric(v) for v in nxt)
    labels = _header_labels(rows, hi, two)
    cols = []
    for j, lab in enumerate(labels):
        if not lab:
            continue
        role = "label" if norm_label(lab) in _LABEL_WORDS else _wp_role(lab)
        ent = None
        if role is None:
            ent = _entity_of(lab, names, parent)
            role = "entity" if ent else "ignore"
        cols.append({"index": j, "label": lab, "role": role, "entity": ent})
    lab_col = next((x["index"] for x in cols if x["role"] == "label"), 0)
    body = hi + (2 if two else 1)
    out = []
    for i in range(body, len(rows)):
        r = rows[i]
        label = norm_text(r[lab_col]) if lab_col < len(r) else ""
        if not label or re.search(r"编制人|复核人|审核人|制表", label):
            continue
        vals = {}
        for x in cols:
            if x["role"] in ("label", "ignore") or x["index"] >= len(r):
                continue
            a = _amount(r[x["index"]])
            if a is not None:
                vals[x["index"]] = a
        if vals or label:
            out.append({"source_row": i + 1, "label": label, "values": vals})
    return {"columns": cols, "rows": out, "unit": _unit(rows, hi), "header_row": hi + 1,
            "found": True}


def workpaper_rows(parsed: dict, columns: list[dict]) -> list[dict]:
    """Apply the (possibly corrected) column roles: amounts in yuan per row."""
    f = UNIT_FACTORS.get(parsed.get("unit") or "元", 1)
    out = []
    for r in parsed["rows"]:
        row = {"source_row": r["source_row"], "label": r["label"], "entities": {},
               "aggregate": None, "adj_dr": 0.0, "adj_cr": 0.0, "elim_dr": 0.0,
               "elim_cr": 0.0, "consolidated": None}
        for x in columns:
            v = r["values"].get(x["index"])
            if v is None:
                continue
            v = round(v * f, 2)
            if x["role"] == "entity" and x.get("entity"):
                row["entities"][x["entity"]] = round(row["entities"].get(x["entity"], 0.0)
                                                     + v, 2)
            elif x["role"] in ("aggregate", "consolidated"):
                row[x["role"]] = v
            elif x["role"] in ("adj_dr", "adj_cr", "elim_dr", "elim_cr"):
                row[x["role"]] = round(row[x["role"]] + v, 2)
        if row["entities"] or row["aggregate"] is not None or row["consolidated"] is not None:
            out.append(row)
    return out


# ----------------------------------------------------------------- entries
ENTRY_FIELDS = {"entry_no": "分录编号", "entry_type": "分录类型", "description": "摘要",
                "label": "报表项目 / 科目", "debit": "借方金额", "credit": "贷方金额",
                "entities": "涉及公司"}
ENTRY_FIELDS_EN = {"entry_no": "Entry no.", "entry_type": "Type", "description": "Description",
                   "label": "Line / account", "debit": "Debit", "credit": "Credit",
                   "entities": "Companies"}
_ENTRY_PAT = [("entry_no", r"^(分录)?(编号|序号|号)$|^分录号|凭证号|^编号"),
              ("entry_type", r"类型|类别|性质"),
              ("description", r"摘要|说明|内容|事项"),
              ("label", r"报表项目|^项目$|科目名称|^科目$|会计科目|项目名称"),
              ("debit", r"^借方|借方金额|^借$"), ("credit", r"^贷方|贷方金额|^贷$"),
              ("entities", r"涉及公司|相关公司|涉及单位|^公司$|关联方|交易双方")]


def _recognise(labels: list[str], pats: list[tuple[str, str]]) -> dict[str, int]:
    out, used = {}, set()
    for field, pat in pats:
        for j, lab in enumerate(labels):
            if j in used:
                continue
            if lab and re.search(pat, norm_label(lab)):
                out[field] = j
                used.add(j)
                break
    return out


def read_entries(sheet) -> dict:
    """Recognised fields {field: column} and rows with entry no. / type / 摘要 carried."""
    rows = sheet.rows
    hi = _find(rows, lambda r: len(_recognise(r, _ENTRY_PAT)) >= 3)
    if hi is None:
        return {"fields": {}, "rows": [], "unit": "元", "header_row": None, "found": False}
    labels = [norm_text(v) for v in rows[hi]]
    fields = _recognise(labels, _ENTRY_PAT)
    return {"fields": fields, "labels": labels, "rows": rows[hi + 1:], "first_row": hi + 2,
            "unit": _unit(rows, hi), "header_row": hi + 1, "found": True}


def entry_rows(parsed: dict, fields: dict[str, int]) -> list[dict]:
    f = UNIT_FACTORS.get(parsed.get("unit") or "元", 1)
    out, carry = [], {"entry_no": None, "entry_type": None, "description": None,
                      "entities": None}

    def cell(r, k):
        j = fields.get(k)
        return norm_text(r[j]) if j is not None and j < len(r) else ""

    for n, r in enumerate(parsed["rows"]):
        label = cell(r, "label")
        dr = _amount(r[fields["debit"]]) if "debit" in fields and fields["debit"] < len(r) \
            else None
        cr = _amount(r[fields["credit"]]) if "credit" in fields and fields["credit"] < len(r) \
            else None
        no = cell(r, "entry_no")
        if no and no != carry["entry_no"]:
            carry = {"entry_no": no, "entry_type": None, "description": None,
                     "entities": None}
        for k in ("entry_type", "description", "entities"):
            v = cell(r, k)
            if v:
                carry[k] = v
        if not label or _TOTAL_WORDS.search(label) or (not dr and not cr):
            continue
        out.append({"source_row": parsed["first_row"] + n, "entry_no": carry["entry_no"] or "",
                    "entry_type": carry["entry_type"] or "",
                    "description": carry["description"] or "", "label": label,
                    "debit": round((dr or 0.0) * f, 2), "credit": round((cr or 0.0) * f, 2),
                    "entities": carry["entities"] or ""})
    return out


# ----------------------------------------------------------------- intercompany detail
IC_FIELDS = {"seller": "销售方 / 提供方", "buyer": "购买方 / 接受方", "company": "本公司",
             "counterparty": "往来单位", "item": "交易内容", "line": "报表项目 / 科目",
             "amount": "金额", "cost": "销售方成本", "unsold": "期末购买方结存（未对外销售）",
             "note": "备注"}
IC_FIELDS_EN = {"seller": "Seller", "buyer": "Buyer", "company": "Company",
                "counterparty": "Counterparty", "item": "Transaction", "line": "Line",
                "amount": "Amount", "cost": "Seller's cost",
                "unsold": "Held by the buyer at year end", "note": "Note"}
_IC_PAT = [("seller", r"^(销售方|提供方|卖方|出售方)(公司|名称)?$"),
           ("buyer", r"^(购买方|采购方|买方|接受方)(公司|名称)?$"),
           ("unsold", r"结存|未对外|未实现|期末存货|仍持有"),
           ("cost", r"成本"),
           ("counterparty", r"往来单位|对方单位|对方公司|往来方|交易对方"),
           ("company", r"^公司$|本公司|^单位$|公司名称|记账单位"),
           ("item", r"交易内容|交易类型|内容|事项"),
           ("line", r"报表项目|科目|项目"),
           ("amount", r"交易金额|期末余额|余额|金额"), ("note", r"备注|说明")]


def read_ic(sheet) -> dict:
    """Intercompany transactions (seller / buyer) or balances (company / counterparty)."""
    rows = sheet.rows
    hi = _find(rows, lambda r: len(_recognise(r, _IC_PAT)) >= 3)
    if hi is None:
        return {"fields": {}, "rows": [], "kind": None, "unit": "元", "header_row": None,
                "found": False}
    labels = [norm_text(v) for v in rows[hi]]
    fields = _recognise(labels, _IC_PAT)
    kind = ("transaction" if "seller" in fields and "buyer" in fields else
            "balance" if "counterparty" in fields else None)
    return {"fields": fields, "labels": labels, "rows": rows[hi + 1:], "first_row": hi + 2,
            "kind": kind, "unit": _unit(rows, hi), "header_row": hi + 1, "found": True}


def ic_rows(parsed: dict, fields: dict[str, int], kind: str) -> list[dict]:
    f = UNIT_FACTORS.get(parsed.get("unit") or "元", 1)
    out = []

    def cell(r, k):
        j = fields.get(k)
        return norm_text(r[j]) if j is not None and j < len(r) else ""

    def num(r, k):
        j = fields.get(k)
        a = _amount(r[j]) if j is not None and j < len(r) else None
        return None if a is None else round(a * f, 2)

    for n, r in enumerate(parsed["rows"]):
        a, b = ((cell(r, "seller"), cell(r, "buyer")) if kind == "transaction" else
                (cell(r, "company"), cell(r, "counterparty")))
        amt = num(r, "amount")
        if not a or not b or amt is None or _TOTAL_WORDS.search(a):
            continue
        out.append({"source_row": parsed["first_row"] + n, "kind": kind, "company": a,
                    "counterparty": b, "item": cell(r, "item"), "line": cell(r, "line"),
                    "amount": amt, "cost": num(r, "cost"), "unsold": num(r, "unsold"),
                    "note": cell(r, "note")})
    return out
