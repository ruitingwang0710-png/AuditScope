"""
user_days.py - Unusual user-days (V4.6; how a day is scored: V6.2)
==================================================================
The rules DS-01..DS-10 look for patterns someone thought of. This asks which
days look unlike the same person's earlier days on all counts together, so a
day that stays under every single threshold can still stand out.

One row per user and day, with a count for each of these:

  export_rows   rows exported          exports      number of exports
  reveals       full numbers revealed  views        modules opened
  objects       different files, pages and numbers touched
  off_hours     events at night or at a weekend
  failed        failed sign-ins

For each count: on how many of the person's earlier days was it as high? On k
of n is a chance of (k+1)/(n+1), and its surprise is -ln of that: never in 100
days gives 4.6, on every other day 0.7. Above the highest so far, ln of how many
times the highest is added: ten times as much gives 2.3 more. A day's score is
the sum. So a heavy user is compared with themself, not with colleagues, a quiet
day scores nothing, and what happens later changes no score. Role and account
changes are not a count: they are rare for everyone, so an Admin's ordinary work
topped the demo's list, and DS-06 looks at them.

Until V6.1 a day was compared with the person's median and an Isolation Forest
ranked the days. publicdata.py keeps that way and measures both on public data with
known answers (data/public_check.json). Here the reasons given are the score itself.

The first min_days days of a person cannot be scored; people without more are
listed. There is always a top of the list, whether or not anything is wrong: it
is suggested to look at the top_share of all days, and at no more than per_week
of one week, for a share of a large company is more than anybody can look at.
They become cases only when a reviewer files one.
"""
from __future__ import annotations

import datetime as dt
import math
from bisect import bisect_left, insort
from collections import defaultdict

from . import behaviour as B

RULE = "DS-ML"
RULE_NAME = ("异常用户日（模型）", "Unusual user-day (model)", "Medium")
DEFAULTS = {"min_days": 5, "min_rows": 30, "top_share": 0.03, "per_week": 5}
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
    {"days": ranked rows with score, top and reasons, "early": days without enough earlier ones,
     "unjudged": users with too little history, "enough": False when there are too few user-days}
    """
    cfg = {**DEFAULTS, **(config or {})}
    data = rows(events, params, known_users)
    per = defaultdict(list)
    for r in data:                                       # in the order of the days
        per[r["user"]].append(r)
    least = int(cfg["min_days"])
    unjudged = sorted(u for u, rs in per.items() if len(rs) <= least)
    out = {"days": [], "unjudged": unjudged, "early": sum(min(len(rs), least)
                                                          for rs in per.values())}
    if len(data) < cfg["min_rows"]:
        return {**out, "enough": False}
    judged = []
    for rs in per.values():
        seen: dict[str, list] = {f: [] for f in FEATURES}
        for n, r in enumerate(rs):
            if n >= least:
                r["days"] = n                            # and for each count: on how many of them
                r["was"] = {f: (n - bisect_left(seen[f], r[f]), seen[f][-1])        # as high, and
                            for f in FEATURES if r[f] > 0}                          # the highest
                r["raw"] = sum(_surprise(r[f], *was, n) for f, was in r["was"].items())
                judged.append(r)
            for f in FEATURES:
                insort(seen[f], r[f])
    judged.sort(key=lambda r: (-r["raw"], r["user"], r["day"]))
    looked: dict[tuple, int] = defaultdict(int)
    n_top = max(1, round(cfg["top_share"] * len(judged)))
    for rank, r in enumerate(judged, 1):
        week = r["day"].isocalendar()[:2]
        looked[week] += 1
        far = sorted((f for f, (k, _top) in r["was"].items() if k < r["days"]),
                     key=lambda f: -_surprise(r[f], *r["was"][f], r["days"]))[:3]
        out["days"].append({
            **r, "rank": rank, "score": round(r["raw"], 1),
            "top": bool(far) and rank <= n_top and looked[week] <= cfg["per_week"],
            "reasons": "；".join(f"{FEATURES[f][0]} {r[f]:,}（以往 {r['days']} 个活动日"
                                f"{_before(*r['was'][f])[0]}）" for f in far),
            "reasons_en": "; ".join(f"{FEATURES[f][1]} {r[f]:,} ({_before(*r['was'][f])[1]} "
                                    f"{r['days']} earlier active days)" for f in far)})
    return {**out, "enough": True}


def _before(k: int, top: int) -> tuple[str, str]:
    if k:
        return f"中有 {k} 天达到", f"as many on {k} of"
    return (f"中最高 {top:,}", f"at most {top:,} on") if top else ("都没有", "none on")


def _surprise(value: int, k: int, top: int, n: int) -> float:
    """A count that k of n earlier days reached, the highest of which had top."""
    return math.log((n + 1) / (k + 1)) + (math.log(value / top) if top and not k else 0.0)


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
