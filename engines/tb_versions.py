"""
engines/tb_versions.py - Differences between two trial-balance versions (P0)
===========================================================================
Clients send a preliminary trial balance, then updates, then the version
after their own adjustments. Each import is kept; this engine compares two
of them account by account (code + auxiliary dimension):

  added / removed     accounts that appear in only one version
  renamed             same code, different name
  changed             any amount field differs by more than the tolerance
  structure           fields present in one file but not the other

Impact on the audit (materiality, scope, samples) is worked out by the
service layer from these differences. Pure functions.
"""
from __future__ import annotations

FIELDS = ["opening_net", "period_debit", "period_credit", "ytd_debit", "ytd_credit",
          "closing_net"]
TOL = 0.01


def _key(ln: dict) -> tuple[str, str]:
    return (str(ln["account_code"]), str(ln.get("auxiliary") or ""))


def _f(v):
    return None if v is None else float(v)


def diff(old: list[dict], new: list[dict], fields: list[str] | None = None,
         tol: float = TOL) -> dict:
    fields = fields or FIELDS
    a = {_key(x): x for x in old}
    b = {_key(x): x for x in new}
    added = [b[k] for k in b if k not in a]
    removed = [a[k] for k in a if k not in b]
    renamed, changed = [], []
    for k in sorted(set(a) & set(b)):
        x, y = a[k], b[k]
        if (x.get("account_name") or "") != (y.get("account_name") or ""):
            renamed.append({"account_code": k[0], "auxiliary": k[1],
                            "old_name": x.get("account_name"),
                            "new_name": y.get("account_name")})
        deltas = {}
        for f in fields:
            u, v = _f(x.get(f)), _f(y.get(f))
            if u is None and v is None:
                continue
            if u is None or v is None or abs(v - u) > tol:
                deltas[f] = {"old": u, "new": v,
                             "change": None if u is None or v is None else round(v - u, 2)}
        if deltas:
            changed.append({"account_code": k[0], "auxiliary": k[1],
                            "account_name": y.get("account_name"),
                            "is_top": not y.get("parent_code"), "deltas": deltas})
    present = lambda rows, f: any(r.get(f) is not None for r in rows)  # noqa: E731
    structure = [{"field": f, "old": present(old, f), "new": present(new, f)}
                 for f in fields if present(old, f) != present(new, f)]
    return {"added": added, "removed": removed, "renamed": renamed, "changed": changed,
            "structure": structure,
            "summary": {"added": len(added), "removed": len(removed),
                        "renamed": len(renamed), "changed": len(changed),
                        "unchanged": len(set(a) & set(b)) - len(changed)}}


def changed_rows(d: dict) -> list[dict]:
    """Flat table of the differences, for display and export."""
    rows = []
    for x in d["added"]:
        rows.append({"change": "新增科目", "account_code": x["account_code"],
                     "account_name": x.get("account_name"), "field": "closing_net",
                     "old": None, "new": x.get("closing_net"), "delta": x.get("closing_net")})
    for x in d["removed"]:
        rows.append({"change": "删除科目", "account_code": x["account_code"],
                     "account_name": x.get("account_name"), "field": "closing_net",
                     "old": x.get("closing_net"), "new": None,
                     "delta": None if x.get("closing_net") is None else -x["closing_net"]})
    for x in d["renamed"]:
        rows.append({"change": "名称变化", "account_code": x["account_code"],
                     "account_name": f"{x['old_name']} → {x['new_name']}", "field": None,
                     "old": None, "new": None, "delta": None})
    for x in d["changed"]:
        for f, v in x["deltas"].items():
            rows.append({"change": "金额变化", "account_code": x["account_code"]
                         + (f" [{x['auxiliary']}]" if x["auxiliary"] else ""),
                         "account_name": x.get("account_name"), "field": f,
                         "old": v["old"], "new": v["new"], "delta": v["change"]})
    return rows
