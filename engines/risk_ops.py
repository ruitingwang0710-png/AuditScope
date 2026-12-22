"""
risk_ops.py - Running the behaviour prompts as an operation (V4.6)
==================================================================
Pure functions over prompts (engines/behaviour.py) and their case records
(security_cases.py): no database, no clock - the caller passes "today".

  pair       which prompts of two runs are the same one: the same key, else
             the same rule and user with overlapping times (a changed
             threshold can move where a burst starts)
  view       a prompt with its case: status, overdue, activity after the
             decision
  metrics    per rule: decided, false-alarm rate, confirmed, time to decide.
             A rate is given only from MIN_DECIDED decided cases up; below
             that the counts are shown and the rate is not
  compare    prompts gained and lost if the parameters changed, with what
             reviewers had decided about the ones that would be lost
  sweep      prompts for a range of values of one parameter

Outcomes of a decision
  false_alarm  ordinary work: the rule should not have prompted
  explained    unusual and rightly prompted, but authorised or accounted for
  confirmed    a real problem: needs remediation
"""
from __future__ import annotations

import datetime as dt
import statistics

OUTCOMES = {"false_alarm": ("误报", "False alarm"),
            "explained": ("异常但已解释", "Unusual, explained"),
            "confirmed": ("确认问题", "Confirmed problem")}
ACTIVE = ("Open", "Under review")
MIN_DECIDED = 5
HIGH_FALSE_RATE = 0.5


def add_working_days(day: dt.date, n: int) -> dt.date:
    """n working days later, Monday to Friday (public holidays are not modelled)."""
    while n > 0:
        day += dt.timedelta(days=1)
        if day.weekday() < 5:
            n -= 1
    return day


# ----------------------------------------------------------------- matching
def _bare(key: str) -> str:
    """A flag key without its source prefix."""
    head, _, rest = key.partition("|")
    return rest if head in ("live", "demo", "file") else key


def pair(a: list[dict], b: list[dict]) -> list[tuple[int, int]]:
    """Index pairs (i in a, j in b), one to one. Items need flag_key, rule, user, at, until."""
    out, used_a, used_b = [], set(), set()
    by_key = {_bare(x["flag_key"]): j for j, x in enumerate(b)}
    for i, x in enumerate(a):
        j = by_key.get(_bare(x["flag_key"]))
        if j is not None and j not in used_b:
            out.append((i, j))
            used_a.add(i)
            used_b.add(j)
    for i, x in enumerate(a):
        if i in used_a or x.get("at") is None:
            continue
        for j, y in enumerate(b):
            if (j in used_b or y.get("at") is None or x["rule"] != y["rule"]
                    or x["user"] != y["user"]):
                continue
            if x["at"] <= (y.get("until") or y["at"]) and y["at"] <= (x.get("until") or x["at"]):
                out.append((i, j))
                used_a.add(i)
                used_b.add(j)
                break
    return out


# ----------------------------------------------------------------- cases
def view(flag: dict, rec: dict | None, today: dt.date) -> dict:
    """
    One case as shown: the current prompt with its record. grown says the
    prompt has more events than when it was decided, so a cleared prompt
    does not hide what happened afterwards.
    """
    r = rec or {}
    status = r.get("status") or "Open"
    due, action_due = r.get("due"), r.get("action_due")
    decided = r.get("decided_events")
    grown = (status not in ACTIVE and decided is not None
             and (flag.get("events") or 0) > decided)
    overdue = bool(status in ACTIVE and due and due < today)
    action_overdue = bool(status == "Escalated" and r.get("action") and not
                          r.get("action_done_at") and action_due and action_due < today)
    return {**{k: r.get(k) for k in (
                "rationale", "reviewed_by", "reviewed_at", "opened_at", "owner", "assigned_by",
                "outcome", "action", "action_owner", "action_note", "action_done_by",
                "action_done_at", "verified_by", "verified_at", "verify_note")},
            **flag, "status": status, "due": due, "action_due": action_due, "grown": grown,
            "overdue": overdue, "action_overdue": action_overdue,
            "needs_work": status in ACTIVE or status == "Escalated" or grown}


def _hours(a, b) -> float | None:
    return (b - a).total_seconds() / 3600 if a and b else None


def _summary(cases: list[dict]) -> dict:
    n = {o: sum(1 for x in cases if x.get("outcome") == o) for o in OUTCOMES}
    decided = sum(n.values())
    enough = decided >= MIN_DECIDED
    hours = [h for h in (_hours(x.get("opened_at"), x.get("reviewed_at")) for x in cases
                         if x["status"] not in ACTIVE) if h is not None and h >= 0]
    timed = [x for x in cases if x["status"] not in ACTIVE and x.get("due")
             and x.get("reviewed_at")]
    return {"prompts": len(cases), "open": sum(x["status"] in ACTIVE for x in cases),
            "overdue": sum(x["overdue"] for x in cases), "decided": decided, **n,
            "unclassified": sum(1 for x in cases if x["status"] not in ACTIVE
                                and not x.get("outcome")),
            "false_rate": n["false_alarm"] / decided if enough else None,
            "confirmed_rate": n["confirmed"] / decided if enough else None,
            "median_hours": statistics.median(hours) if hours else None,
            "on_time": sum(x["reviewed_at"].date() <= x["due"] for x in timed), "timed": len(timed),
            "noisy": enough and n["false_alarm"] / decided >= HIGH_FALSE_RATE}


def metrics(cases: list[dict], rules: list[str]) -> dict:
    """{"total": {...}, "rules": {rule: {...}}} over cases from view()."""
    return {"total": _summary(cases),
            "rules": {r: _summary([x for x in cases if x["rule"] == r]) for r in rules}}


# ----------------------------------------------------------------- trying parameters
def compare(now: list[dict], then: list[dict], cases: list[dict]) -> dict:
    """
    Prompts under today's parameters (now) against other parameters (then).
    lost carries each prompt's decided outcome: losing false alarms is the
    aim, losing a confirmed problem is the price.
    """
    outcome = {_bare(x["flag_key"]): x.get("outcome") for x in cases}
    same = pair(now, then)
    kept, still = {i for i, _ in same}, {j for _, j in same}
    lost = [{**f, "outcome": outcome.get(_bare(f["flag_key"]))}
            for i, f in enumerate(now) if i not in kept]
    gained = [f for j, f in enumerate(then) if j not in still]
    return {"now": len(now), "then": len(then), "kept": len(same), "lost": lost,
            "gained": gained,
            "lost_confirmed": sum(f["outcome"] == "confirmed" for f in lost),
            "lost_false": sum(f["outcome"] == "false_alarm" for f in lost)}


def sweep(run, now: list[dict], cases: list[dict], values: list) -> list[dict]:
    """run(value) -> prompts; one row per value against today's prompts."""
    out = []
    for v in values:
        r = compare(now, run(v), cases)
        out.append({"value": v, "prompts": r["then"], "gained": len(r["gained"]),
                    "lost": len(r["lost"]), "lost_confirmed": r["lost_confirmed"],
                    "lost_false": r["lost_false"]})
    return out
