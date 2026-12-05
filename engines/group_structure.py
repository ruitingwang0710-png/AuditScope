"""
engines/group_structure.py - Legal entities, consolidation scope, components
===========================================================================
Four things that are easy to conflate are kept apart:

  legal entity         a company in the client's list (法律实体)
  consolidation scope  whether the CLIENT consolidates it, and whether the
                       auditor agrees - evaluated by the auditor on control
                       (企业会计准则第33号), never from a 50% shareholding rule
  audit component      what the group engagement team decides to plan and
                       perform work on (第1401号) - one or several entities,
                       or a business activity
  business segment     a reporting attribute of an entity

This engine only checks the structure, offers prompts for the auditor and
aggregates statement lines; it decides nothing. Pure functions.
"""
from __future__ import annotations

import re
from collections import defaultdict

USCC_RE = re.compile(r"^[0-9A-HJ-NPQRTUWXY]{2}\d{6}[0-9A-HJ-NPQRTUWXY]{10}$")
REPORTING_CCY = "CNY"


def _pct(v):
    try:
        return None if v in (None, "") else float(v)
    except (TypeError, ValueError):
        return None


def validate_entities(entities: list[dict]) -> list[dict]:
    """Structural issues and prompts for the auditor (no scope decisions)."""
    out = []
    names = defaultdict(int)
    for e in entities:
        names[(e.get("entity_name") or "").strip()] += 1
    by_name = {(e.get("entity_name") or "").strip(): e for e in entities}
    for e in entities:
        n = (e.get("entity_name") or "").strip()
        if not n:
            out.append({"entity": "", "severity": "Error", "message": "公司名称为空"})
            continue
        if names[n] > 1:
            out.append({"entity": n, "severity": "Error", "message": "公司名称重复"})
        u = str(e.get("uscc") or "").strip().upper()
        if u and not USCC_RE.match(u):
            out.append({"entity": n, "severity": "Warning",
                        "message": f"统一社会信用代码“{u}”格式不符合 18 位编码规则（境外公司可忽略）"})
        for f, label in (("direct_pct", "直接持股比例"), ("indirect_pct", "间接持股比例"),
                         ("voting_pct", "表决权比例")):
            p = _pct(e.get(f))
            if p is not None and not 0 <= p <= 100:
                out.append({"entity": n, "severity": "Error",
                            "message": f"{label} {p} 不在 0-100 之间"})
        parent = (e.get("parent_name") or "").strip()
        if parent and parent not in by_name:
            out.append({"entity": n, "severity": "Warning",
                        "message": f"上级公司“{parent}”不在实体清单中"})
        client = (e.get("client_in_scope") or "").strip()
        view = (e.get("auditor_scope_view") or "").strip()
        if client and not view:
            out.append({"entity": n, "severity": "Info",
                        "message": "客户认定的合并范围尚待审计人员结合控制关系评价"})
        voting = _pct(e.get("voting_pct"))
        share = _pct(e.get("direct_pct")) or 0
        share += _pct(e.get("indirect_pct")) or 0
        basis = (e.get("control_basis") or "").strip()
        if client == "是" and (voting if voting is not None else share) <= 50 and not basis:
            out.append({"entity": n, "severity": "Info",
                        "message": "纳入合并范围但表决权/持股不超过 50%，请记录控制依据"})
        if client == "否" and (voting if voting is not None else share) > 50 and not basis:
            out.append({"entity": n, "severity": "Info",
                        "message": "未纳入合并范围但表决权/持股超过 50%，请记录判断依据"})
        if (e.get("scope_change") or "").strip() and not (e.get("scope_change_date") or ""):
            out.append({"entity": n, "severity": "Warning",
                        "message": "合并范围变动缺少变动日期"})
    # ownership cycles
    parent_of = {(e.get("entity_name") or "").strip(): (e.get("parent_name") or "").strip()
                 for e in entities}
    for n in parent_of:
        seen, cur = set(), n
        while cur and cur in parent_of and cur not in seen:
            seen.add(cur)
            cur = parent_of[cur]
        if cur == n and cur:
            out.append({"entity": n, "severity": "Error", "message": "股权关系存在循环"})
    return out


def effective_ownership(entities: list[dict]) -> dict[str, float | None]:
    """Group's effective interest along the parent chain (information only)."""
    by_name = {(e.get("entity_name") or "").strip(): e for e in entities}
    memo: dict[str, float | None] = {}

    def own(n, seen=()):
        if n in memo:
            return memo[n]
        e = by_name.get(n)
        if e is None or n in seen:
            return None
        if e.get("is_parent") in (1, "1", True):
            memo[n] = 100.0
            return 100.0
        p = (e.get("parent_name") or "").strip()
        d = _pct(e.get("direct_pct"))
        if d is None:
            memo[n] = None
            return None
        up = own(p, seen + (n,)) if p else 100.0
        memo[n] = None if up is None else round(up * d / 100, 4)
        return memo[n]

    return {n: own(n) for n in by_name}


def in_consolidation(e: dict) -> bool:
    """The auditor's view if recorded, else what the client says (default: included)."""
    view = (e.get("auditor_scope_view") or "").strip()
    if view in ("纳入", "不纳入"):
        return view == "纳入"
    return (e.get("client_in_scope") or "").strip() != "否"


def suggest_components(entities: list[dict]) -> list[dict]:
    """
    One suggested component per entity the client consolidates (or the
    auditor has agreed to include), status 'Suggested' - for the group
    engagement team to accept, merge or change.
    """
    out = []
    for e in entities:
        if not in_consolidation(e):
            continue
        out.append({"component_name": e.get("short_name") or e["entity_name"],
                    "basis": "法律实体", "entity_names": [e["entity_name"]],
                    "status": "建议", "significance": "待评价"})
    return out


def aggregate(entity_lines: dict[str, list[dict]], entity_meta: dict[str, dict],
              groups: dict[str, list[str]] | None = None) -> dict:
    """
    entity_lines: {entity: statement lines (fs_mapping output)}; groups:
    {group label: [entities]} (component / segment / region); None = per
    entity. Returns a long table plus completeness flags. This is a simple
    sum BEFORE eliminations and translation - never a consolidation.
    """
    out_of_scope = {e for e, m in entity_meta.items() if not in_consolidation(m)}
    groups = groups or {e: [e] for e in entity_lines if e not in out_of_scope}
    rows, flags = [], []
    for e, meta in entity_meta.items():
        ccy = (meta.get("functional_currency") or REPORTING_CCY).upper()
        if e in out_of_scope:
            if e in entity_lines:
                flags.append({"entity": e, "message": "不在合并范围内，未计入汇总"})
        elif e not in entity_lines:
            flags.append({"entity": e, "message": "尚未导入科目余额表，未包含在汇总中"})
        elif ccy not in ("CNY", "RMB", "人民币"):
            flags.append({"entity": e, "message": f"记账本位币 {ccy}，尚未折算为人民币，"
                                                  f"其金额未计入人民币汇总"})
    for g, members in groups.items():
        acc: dict[tuple, float] = defaultdict(float)
        meta_line = {}
        for e in members:
            ccy = (entity_meta.get(e, {}).get("functional_currency") or "CNY").upper()
            if e not in entity_lines or e in out_of_scope or \
                    ccy not in ("CNY", "RMB", "人民币"):
                continue
            for ln in entity_lines[e]:
                k = (ln["statement"], ln["line"])
                acc[k] += ln["amount"]
                meta_line[k] = ln
        for k, amt in acc.items():
            rows.append({"group": g, "statement": k[0], "line": k[1],
                         "order": meta_line[k]["order"], "amount": round(amt, 2)})
    rows.sort(key=lambda r: (r["group"], r["order"]))
    return {"rows": rows, "flags": flags, "basis": "抵销前汇总（未抵销内部往来及交易，未折算外币报表）",
            "complete": not [f for f in flags if "不在合并范围" not in f["message"]]}
