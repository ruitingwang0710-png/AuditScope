"""
detection.py - What prompts are worth, against known answers (V6.2)
===================================================================
Pure functions: prompts (engines/behaviour.py, engines/user_days.py) beside a list of who did
something wrong and which events were part of it.

A case is one such person:

    user, scenario
    refs    ids of the events that were part of it
    first   when the first of them happened

  halves    deals people into one half to work with and one that stays closed until the rules are
            finished. A hash of the names decides, group by group: nobody picks who is held back
  score     who was found, how long it took, how many prompts are right, and how many of them a
            reviewer gets in a week
  interval  Wilson's 95% interval of a share: 33 of 35 is not "94%", it is 81% to 98%
  budget    the same for a ranking, when a reviewer looks at the first so many of each week
  code      a mark of the rules' source, kept beside figures: do they still speak of these rules?

A prompt is right when at least one of the events it rests on belongs to the case of the person
it is about. Prompting the right person for something else is wrong, for a reviewer who looks at
ordinary work finds ordinary work. But answers can be narrow: the maker of a data set may mark
the upload and not the three nights before it. So the wrong prompts about somebody with a case,
from AROUND days before its first event on, are counted by themselves, still as wrong, and so are
the people not found about whom there was such a prompt no more than AROUND days off (near).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import math
import os
import statistics
from collections import defaultdict

OPEN, HELD = "open", "held"
SALT = "AuditScope V6.2"
PEOPLE = 1000                       # the workload is given for a company of this size
AROUND = 30


def halves(groups: dict[str, str]) -> dict[str, str]:
    """{person: OPEN or HELD} for {person: group}, each group dealt out by itself."""
    by = defaultdict(list)
    for who, group in groups.items():
        by[group].append(who)
    out = {}
    for names in by.values():
        names.sort(key=lambda u: hashlib.sha256(f"{SALT}|{u}".encode()).hexdigest())
        out.update({u: (OPEN, HELD)[i % 2] for i, u in enumerate(names)})
    return out


def interval(k: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    if not n:
        return None
    p, d = k / n, 1 + z * z / n
    mid = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, mid - half), min(1.0, mid + half)


def code() -> str:
    """Changes with any change of the rules or the scores, a comment included."""
    h = hashlib.sha256()
    for name in ("behaviour.py", "user_days.py"):
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), name),
                  encoding="utf-8") as f:                # as text: line ends are git's business
            h.update(f.read().encode())
    return h.hexdigest()[:8]


def _seen(f: dict) -> dt.date:
    """The day on which a prompt stands there: that of the last event it rests on."""
    return (f.get("until") or f["at"]).date()


def _right(f: dict, refs: dict[str, set]) -> bool:
    return not refs.get(f["user"], set()).isdisjoint(f["refs"])


def score(flags: list[dict], cases: list[dict], people: int, days: int) -> dict:
    """
    {"prompts", "right", "around", "precision", "per_week", "cases", "found", "near", "delay",
     "scenarios": {scenario: {"cases", "found"}}, "rules": {rule: {"prompts", "right", "found"}},
     "who": the people found}

    per_week is for PEOPLE people. The delay is the median, over the cases found, of the days from
    the first event of a case to the day on which the first right prompt stands there.
    """
    refs = {c["user"]: c["refs"] for c in cases}
    begins = {c["user"]: c["first"].date() for c in cases}
    first: dict[str, dt.date] = {}
    rules: dict[str, dict] = {}
    n_right = around = 0
    near = set()
    for f in flags:
        r = rules.setdefault(f["rule"], {"prompts": 0, "right": 0, "found": set()})
        r["prompts"] += 1
        if _right(f, refs):
            n_right += 1
            r["right"] += 1
            r["found"].add(f["user"])
            first[f["user"]] = min(first.get(f["user"], dt.date.max), _seen(f))
        elif f["user"] in begins:
            after = (_seen(f) - begins[f["user"]]).days
            around += after >= -AROUND
            if abs(after) <= AROUND:
                near.add(f["user"])
    by_scenario: dict[str, dict] = {}
    for c in cases:
        s = by_scenario.setdefault(c["scenario"], {"cases": 0, "found": 0})
        s["cases"] += 1
        s["found"] += c["user"] in first
    late = [(day - begins[u]).days for u, day in first.items()]
    weeks = days / 7
    return {"prompts": len(flags), "right": n_right, "around": around,
            "precision": n_right / len(flags) if flags else None,
            "per_week": len(flags) / weeks * PEOPLE / people if weeks and people else None,
            "cases": len(cases), "found": len(first), "near": len(near - set(first)),
            "delay": statistics.median(late) if late else None,
            "scenarios": dict(sorted(by_scenario.items())),
            "rules": {k: {**v, "found": len(v["found"])} for k, v in sorted(rules.items())},
            "who": sorted(first)}


def budget(ranked: list[dict], cases: list[dict], per_week: list[int]) -> dict[int, dict]:
    """
    For days ranked by a score, the highest first: who is found when only the first n of every
    calendar week are looked at. {n: {"looked", "right", "found", "who"}}
    """
    refs = {c["user"]: c["refs"] for c in cases}
    weeks = defaultdict(list)
    for d in ranked:
        weeks[d["day"].isocalendar()[:2]].append(d)
    out = {}
    for n in per_week:
        looked = [d for ds in weeks.values() for d in ds[:n]]
        right = [d for d in looked if _right(d, refs)]
        who = sorted({d["user"] for d in right})
        out[n] = {"looked": len(looked), "right": len(right), "found": len(who), "who": who}
    return out
