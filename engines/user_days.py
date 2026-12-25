"""
user_days.py - Unusual user-days, by a model (V4.6)
===================================================
The rules DS-01..DS-08 look for patterns someone thought of. This asks which
days look unlike the same person's other days on all counts together, so a
day that stays under every single threshold can still stand out.

One row per user and day. Each feature is how far the day is above the
person's own usual day (log of the count, less the log of their median), so
a heavy user is compared with themself, not with colleagues:

  export_rows   rows exported          exports      number of exports
  reveals       full numbers revealed  views        modules opened
  objects       different files, pages and numbers touched
  off_hours     events at night or at a weekend
  failed        failed sign-ins

Role and account changes are not a feature: they are rare for everyone, so an
Admin's ordinary work topped the demo's list, and DS-06 looks at them.

Only more than usual counts: a quiet day is no risk. An Isolation Forest
(scikit-learn, seeded, rows in a fixed order) ranks the days; the reasons are
the features furthest above the person's own usual day. People with fewer
than min_days active days have no usual day yet and are listed, not ranked.

The model always has a top of the list, whether or not anything is wrong:
its days are suggestions to look at and become cases only when a reviewer
files one.
"""
from __future__ import annotations

import datetime as dt
import math
import statistics
from collections import defaultdict

from . import behaviour as B

RULE = "DS-ML"
RULE_NAME = ("异常用户日（模型）", "Unusual user-day (model)", "Medium")
DEFAULTS = {"min_days": 5, "min_rows": 30, "top_share": 0.03, "n_estimators": 300, "seed": 2026}
FEATURES = {   # feature: (label, label_en)
    "export_rows": ("导出行数", "rows exported"), "exports": ("导出次数", "exports"),
    "reveals": ("查看完整号码次数", "reveals"), "views": ("打开模块次数", "module views"),
    "objects": ("涉及的不同对象数", "different objects"),
    "off_hours": ("夜间或周末操作数", "events at night or weekend"),
    "failed": ("登录失败次数", "failed sign-ins"),
}


def rows(events: list[dict], params: dict | None = None,
         known_users: set[str] | None = None) -> list[dict]:
    """Counts per user-day; names that are not users and the system itself are left out."""
    p = {**B.DEFAULTS, **(params or {})}
    days = defaultdict(list)
    for e in events:
        u = e.get("user")
        if e.get("at") is None or not u or u == "system":
            continue
        if known_users is not None and u not in known_users:
            continue
        days[(u, e["at"].date())].append(e)
    out = []
    for (u, d), evs in sorted(days.items()):
        evs.sort(key=lambda e: e["at"])
        out.append({
            "user": u, "day": d, "at": evs[0]["at"], "until": evs[-1]["at"],
            "events": len(evs), "refs": [e.get("ref") for e in evs],
            "export_rows": sum(e.get("rows") or 0 for e in evs if e["kind"] == "export"),
            "exports": sum(e["kind"] == "export" for e in evs),
            "reveals": sum(e["kind"] == "reveal" for e in evs),
            "views": sum(e["kind"] == "view" for e in evs),
            "objects": len({e.get("object") for e in evs
                            if e.get("object") and e["kind"] != "admin"}),
            "off_hours": sum(B._night(e["at"], p) or d.weekday() >= 5 for e in evs),
            "failed": sum(e["kind"] == "login_failed" for e in evs)})
    return out


def score(events: list[dict], params: dict | None = None, known_users: set[str] | None = None,
          config: dict | None = None) -> dict:
    """
    {"days": ranked rows with score 0-100, top and reasons, "unjudged": users with
    too little history, "enough": False when there are too few user-days}
    """
    cfg = {**DEFAULTS, **(config or {})}
    data = rows(events, params, known_users)
    per = defaultdict(list)
    for r in data:
        per[r["user"]].append(r)
    unjudged = sorted(u for u, rs in per.items() if len(rs) < cfg["min_days"])
    data = [r for r in data if r["user"] not in unjudged]
    if len(data) < cfg["min_rows"]:
        return {"days": [], "unjudged": unjudged, "enough": False}
    usual = {u: {f: statistics.median(r[f] for r in rs) for f in FEATURES}
             for u, rs in per.items()}
    for r in data:
        r["up"] = {f: max(0.0, math.log1p(r[f]) - math.log1p(usual[r["user"]][f]))
                   for f in FEATURES}
    from sklearn.ensemble import IsolationForest          # optional heavy import
    matrix = [[r["up"][f] for f in FEATURES] for r in data]
    model = IsolationForest(n_estimators=int(cfg["n_estimators"]), random_state=int(cfg["seed"]),
                            contamination="auto").fit(matrix)
    raw = [-float(s) for s in model.score_samples(matrix)]
    lo, hi = min(raw), max(raw)
    spread = {f: max(statistics.pstdev(r["up"][f] for r in data), 1e-9) for f in FEATURES}
    n_top = max(1, round(cfg["top_share"] * len(data)))
    out = []
    order = sorted(range(len(data)), key=lambda i: (-raw[i], data[i]["user"], data[i]["day"]))
    for rank, i in enumerate(order, 1):
        r = data[i]
        far = sorted((f for f in FEATURES if r["up"][f] > 0),
                     key=lambda f: -r["up"][f] / spread[f])[:3]
        u = usual[r["user"]]
        out.append({**r, "rank": rank, "top": rank <= n_top,
                    "score": round(100 * (raw[i] - lo) / (hi - lo), 1) if hi > lo else 0.0,
                    "reasons": "；".join(f"{FEATURES[f][0]} {r[f]:,}（本人中位数 {u[f]:,.0f}）" for f in far),
                    "reasons_en": "; ".join(f"{FEATURES[f][1]} {r[f]:,} (own median {u[f]:,.0f})"
                                            for f in far)})
    return {"days": out, "unjudged": unjudged, "enough": True}


def ruled(day: dict, flags: list[dict]) -> list[str]:
    """The rules that already prompted this person on this day."""
    start = dt.datetime.combine(day["day"], dt.time())
    end = start + dt.timedelta(days=1)
    return sorted({f["rule"] for f in flags if f["user"] == day["user"] and f["at"] < end
                   and (f.get("until") or f["at"]) >= start})


def as_flag(day: dict, source: str) -> dict:
    """A user-day in the shape of a rule's prompt, for a reviewer to file as a case."""
    return {"flag_key": f"{source}|{RULE}|{day['user']}|{day['day']}", "rule": RULE,
            "rule_name": RULE_NAME[0], "rule_name_en": RULE_NAME[1], "severity": RULE_NAME[2],
            "user": day["user"], "at": day["at"], "until": day["until"], "refs": day["refs"],
            "events": day["events"],
            "message": f"{day['day']} 与本人平时相比异常（第 {day['rank']} 位）：{day['reasons']}",
            "message_en": f"{day['day']} unlike the person's usual day (rank {day['rank']}): "
                          f"{day['reasons_en']}"}
