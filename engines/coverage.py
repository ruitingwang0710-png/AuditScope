"""
coverage.py - What was prompted and no agent wrote about (V5.1)
===============================================================
A model given a page of 12 records writes about four of them and says nothing
of the rest. In V5.0 that is how a 380,000 break in a bank statement was lost:
the agent had been shown it. So the comparison is made in code: the pending
records of an area are put together into matters, and a matter counts as
mentioned when a finding

  * cites one of its records, or a record of the same event (the same voucher,
    or the same date and amount), and
  * names it: an amount, date, voucher or name of that record is in the text.
    "The balance is not continuous (CHK:131)" cites the 380,000 and hides it.

Mentioned is not the same as right: whether the finding reads the record
properly is for the reviewer and the auditor. Pure functions, no database.
"""
from __future__ import annotations

import json
import re

from engines import grounding

REPEATED = 3               # this many records of one shape are one pattern, not separate matters
_QUOTED = re.compile(r"“[^”]*”|（[^）]*）|\([^)]*\)|\[[^\]]*\]")


def _name(r: dict) -> str:
    return str(r.get("提示") or r.get("检查") or r.get("命中规则") or r.get("规则") or "")


def _shape(r: dict) -> tuple:
    """Rows that say the same thing about different items have the same shape."""
    if r.get("提示"):                                  # one prompt for several companies
        return (r["提示"],)
    text = re.sub(r"\d{4}-\d{2} \D{1,2}-\d+|[-\d,.]+", "", _QUOTED.sub("", str(r.get("说明") or "")))
    return _name(r), r.get("公司"), text


def _amount(r: dict) -> float:
    return abs(grounding.amount(r) or 0.0)


def _size(r: dict) -> float:
    """For ordering: the amount, or the largest figure in the text when there is none."""
    text = _QUOTED.sub("", str(r.get("说明") or ""))          # without tax and account numbers
    return _amount(r) or max((v for _, v, _ in grounding.figures(text)), default=0.0)


def events(r: dict) -> set:
    """What ties two records from different checks to one event."""
    text = json.dumps(r, ensure_ascii=False)
    days = grounding._dates(text)
    sums = {round(v, 2) for _, v, _ in grounding.figures(text) if v >= 1000}
    return grounding._vouchers(text) | {(d, v) for d in days for v in sums}


def _names(r: dict) -> set[str]:
    """Parties, account and line names by which a record can be recognised in a text."""
    out = {r[k] for k in ("往来单位", "对方", "报表项目") if r.get(k)}
    out |= set(re.findall(r"“([^”]{2,40})”", str(r.get("说明") or "")))
    item = str(r.get("项目") or "")
    out |= set(re.findall(r"\[([^\]]+)\]", item))
    out |= {w for w in re.split(r"[\s/\[\]]+", item)
            if re.fullmatch(r"[\u4e00-\u9fff]{3,}", w) and not w.endswith("公司")}
    return out


def named(r: dict, text: str) -> bool:
    """Does the text say which one? True when the record has nothing to be named by."""
    src = json.dumps({k: v for k, v in r.items() if k != "公司"}, ensure_ascii=False)
    sums = [v for _, v, _ in grounding.figures(src) if v >= 1000]
    marks = _names(r) | grounding._vouchers(src) | grounding._dates(src)
    if not sums and not marks:
        return True
    return (any(abs(v - x) <= tol for _, v, tol in grounding.figures(text) for x in sums)
            or bool((grounding._vouchers(text) | grounding._dates(text)) & marks)
            or any(n in text for n in _names(r)))


def _rank(r: dict) -> int:
    """Failed checks and what is rated high, then medium flags, then warnings."""
    if r.get("结果") == "未通过" or r.get("严重程度") == "高" or r.get("舞弊相关"):
        return 0
    return 2 if r.get("结果") == "警告" else 1


def matters(rows: list[dict]) -> list[list[dict]]:
    """Pending records grouped into matters, the most serious and largest first."""
    by: dict[tuple, list[dict]] = {}
    for r in rows:
        by.setdefault(_shape(r), []).append(r)
    out, single = [], {}
    for rs in by.values():
        if len(rs) >= REPEATED:
            out.append(rs)
            continue
        for r in rs:                       # both sides of one difference: same check, same amount
            a = _amount(r)
            single.setdefault((_name(r), r.get("公司"), a) if a else r["ref"], []).append(r)
    out += single.values()
    return sorted(out, key=lambda rs: (min(map(_rank, rs)), -max(map(_size, rs))))


def unmentioned(rows: list[dict], findings: list[dict]) -> list[tuple[list[dict], bool]]:
    """
    (matter, cited but not named) for each matter that no finding cites and names. For a
    pattern of many records (or one prompt for several companies) citing it is enough.
    """
    fs = [(f"{f['title']}\n{f['detail']}", {e["ref"] for e in f["evidence"]},
           set().union(*(events(e) for e in f["evidence"]))) for f in findings if f["evidence"]]
    out = []
    for m in matters(rows):
        pattern = len(m) >= REPEATED or bool(m[0].get("提示"))
        hits = [(r, text) for r in m for text, refs, seen in fs
                if r["ref"] in refs or events(r) & seen]
        if not any(pattern or named(r, text) for r, text in hits):
            out.append((m, bool(hits)))
    return out


def label(m: list[dict]) -> dict:
    """One matter as a line for a person."""
    top = max(m, key=_amount)
    return {"ref": top["ref"], "事项": _name(top), "公司": top.get("公司"),
            "项目": top.get("凭证") or top.get("项目") or top.get("对方") or top.get("报表项目"),
            "金额": grounding.amount(top), "说明": top.get("说明"), "条数": len(m)}
