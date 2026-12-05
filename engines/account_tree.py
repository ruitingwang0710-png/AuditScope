"""
engines/account_tree.py - Account hierarchy of a trial balance (P0)
===================================================================
Chinese trial balances list a first-level account (1122 应收账款) and its
sub-accounts (112201, 112202 …) on separate rows, all with balances. Adding
every row counts the same money two or three times. This engine

  build_tree      gives each line its parent, level, root (first-level) code
                  and whether it is a leaf
  rollup_check    compares every parent with the sum of its children
  top_level       the first-level lines - the only safe rows to total

Parent detection, strongest evidence first:
  1. the client's own parent-account column
  2. same account code with an auxiliary dimension (客户 / 部门 …) -> child
     of the row without one
  3. the longest OTHER code in the file that is a prefix of this code
     (after removing separators . - space /)
Code length alone is never used to decide a level. When the file has no
first-level rows at all, `segments` (e.g. "4-2-2", the client's coding
scheme, set by the user) gives the first-level code; it is reported as an
inference. A client level column is kept and compared, not trusted blindly.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any

SEPARATORS = ".-/ "
ROLLUP_FIELDS = ["opening_net", "period_debit", "period_credit", "ytd_debit",
                 "ytd_credit", "closing_net"]
TOL = 0.01


def code_key(code: str) -> str:
    s = str(code or "")
    for ch in SEPARATORS:
        s = s.replace(ch, "")
    return s


def _node(line: dict) -> tuple[str, str]:
    return (code_key(line["account_code"]), str(line.get("auxiliary") or ""))


def build_tree(lines: list[dict[str, Any]], segments: str | None = None
               ) -> tuple[list[dict], list[dict]]:
    """
    Returns (lines with parent_code / account_level / root_code / is_leaf /
    hierarchy_source added, issues). Input dicts are not modified.
    """
    out = [dict(ln) for ln in lines]
    issues: list[dict] = []
    by_node: dict[tuple, int] = {}
    for i, ln in enumerate(out):
        n = _node(ln)
        if n in by_node:
            issues.append({"source_row": ln.get("source_row"), "severity": "Warning",
                           "message": f"科目 {ln['account_code']} "
                                      f"{('/' + n[1]) if n[1] else ''} 重复出现"})
            continue
        by_node[n] = i
    plain = {k for k, a in by_node if not a}          # codes with a no-aux row
    display = {code_key(ln["account_code"]): ln["account_code"] for ln in out}

    parent: dict[int, int | None] = {}
    for i, ln in enumerate(out):
        key, aux = _node(ln)
        p, how = None, None
        explicit = code_key(ln.get("parent_code") or "")
        if explicit and (explicit, "") in by_node:
            p, how = by_node[(explicit, "")], "client parent column"
        elif aux and key in plain:
            p, how = by_node[(key, "")], "auxiliary row under its account"
        else:
            cands = [k for k in plain if k != key and key.startswith(k)]
            if cands:
                p, how = by_node[(max(cands, key=len), "")], "code prefix of another row"
        if explicit and p is None:
            issues.append({"source_row": ln.get("source_row"), "severity": "Warning",
                           "message": f"上级科目 {ln.get('parent_code')} 不在文件中"})
        parent[i] = p
        ln["hierarchy_source"] = how or "top of the file's hierarchy"

    children = defaultdict(list)
    for i, p in parent.items():
        if p is not None:
            children[p].append(i)

    def depth(i: int, seen: set) -> int:
        if parent[i] is None or i in seen:
            return 1
        return 1 + depth(parent[i], seen | {i})

    def root(i: int) -> int:
        seen = set()
        while parent[i] is not None and i not in seen:
            seen.add(i)
            i = parent[i]
        return i

    seg1 = None
    if segments:
        try:
            seg1 = int(str(segments).replace("-", " ").split()[0])
        except (ValueError, IndexError):
            seg1 = None
    for i, ln in enumerate(out):
        p = parent[i]
        ln["parent_code"] = out[p]["account_code"] if p is not None else None
        ln["account_level"] = depth(i, set())
        ln["is_leaf_account"] = 0 if children.get(i) else 1
        r = out[root(i)]
        rk = code_key(r["account_code"])
        if seg1 and len(rk) > seg1:
            ln["root_code"] = rk[:seg1]
            ln["root_inferred"] = 1           # first-level row absent: from coding scheme
        else:
            ln["root_code"] = display.get(rk, r["account_code"])
            ln["root_inferred"] = 0
        lvl = str(ln.get("client_level") or "").strip()
        if lvl.isdigit() and int(lvl) != ln["account_level"] and not ln["root_inferred"]:
            issues.append({"source_row": ln.get("source_row"), "severity": "Warning",
                           "message": f"科目 {ln['account_code']} 客户级次 {lvl} 与编码层级 "
                                      f"{ln['account_level']} 不一致"})
    return out, issues


def top_level(lines: list[dict]) -> list[dict]:
    """First-level lines (no parent): totals over these never double count."""
    return [ln for ln in lines if not ln.get("parent_code")]


def leaves(lines: list[dict]) -> list[dict]:
    return [ln for ln in lines if ln.get("is_leaf_account")]


def rollup_check(lines: list[dict], fields: list[str] | None = None,
                 tol: float = TOL) -> list[dict]:
    """
    Parent vs sum of direct children, per field present on the lines.
    Returns one dict per difference: account, field, parent, children, diff.
    """
    fields = fields or ROLLUP_FIELDS
    kids = defaultdict(list)
    for ln in lines:
        if ln.get("parent_code"):
            kids[(ln["parent_code"], )].append(ln)
    out = []
    for ln in lines:
        ch = kids.get((ln["account_code"], ))
        if not ch or ln.get("auxiliary"):
            continue
        for f in fields:
            if ln.get(f) is None or any(c.get(f) is None for c in ch):
                continue
            s = round(sum(float(c[f]) for c in ch), 2)
            d = round(float(ln[f]) - s, 2)
            if abs(d) > tol:
                out.append({"account_code": ln["account_code"],
                            "account_name": ln.get("account_name"), "field": f,
                            "parent": float(ln[f]), "children": s, "diff": d,
                            "source_row": ln.get("source_row"),
                            "n_children": len(ch)})
    return out
