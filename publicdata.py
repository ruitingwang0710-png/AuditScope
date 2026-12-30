"""
publicdata.py - The rules and the model on data that others made (V6.2)
=======================================================================
The demo log was written by whoever wrote the rules, and its everyday noise is built not to trip
them: nine planted cases found and no false alarm say little. Here the same rules and the same
model run on a public data set that comes with its makers' answers:

  Insider Threat Test Dataset, release 4.2, by Brian Lindauer, Carnegie Mellon University (made by
  the CERT Division with ExactData, LLC), DOI 10.1184/R1/12841247, CC BY 4.0: 1,000 made-up
  employees over 17 months, 70 of whom do harm in one of three ways.

The data set is not part of this program. Its own license.txt lets anybody publish how a system
did on it, but not the data: what is kept here (data/public_check.json) are counts, without a
row, a name or an id of it. To do the check again, download r4.2.tar.bz2 and answers.tar.bz2
(https://www.sei.cmu.edu/library/insider-threat-test-dataset/ leads there), unpack logon.csv,
device.csv and answers/ into one folder, and

  python publicdata.py <folder> [--out result.json]

How it was used, so that the figures mean something:

  1. The people are dealt into two halves by a hash of their names, each kind of harm by itself.
  2. V6.1's rules were measured first. V6.2's changes were worked out on the open half only.
  3. The held half was opened once, when the rules were finished, for the old and the new ones.

What its files are here. This was fixed before any result was seen:

  logon.csv   Logon, Logoff   sign-in, sign-out
  device.csv  Connect         an export without a row count: a removable drive is connected, and
                              things can leave. Which files were copied (file.csv) is no use: of
                              the first two kinds of harm the answers name no copied file

Web pages and e-mail are not used, for this program has no such log.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import os
import statistics
import time
from collections import defaultdict

import pandas as pd

from engines import behaviour as B
from engines import detection as D
from engines import user_days as U

HERE = os.path.dirname(os.path.abspath(__file__))
RESULT = os.path.join(HERE, "data", "public_check.json")
RELEASE, STAMP = "4.2", "%m/%d/%Y %H:%M:%S"
VERSIONS = {"6.1": B.UNTIL_V61, "6.2": {}}
PER_WEEK = (6, 10, 20, 50)                  # user-days looked at in a week, for D.PEOPLE people


def _event(at, user: str, kind: str, obj: str, ref: str) -> dict:
    return {"at": at, "user": user, "kind": kind, "object": obj, "ref": ref}


def read(folder: str) -> dict[str, list[dict]]:
    """The events of every person, in the order of time."""
    parts = []
    for name, kinds in (("logon", {"Logon": "login", "Logoff": "logout"}),
                        ("device", {"Connect": "export"})):
        d = pd.read_csv(os.path.join(folder, name + ".csv"), dtype=str,
                        usecols=["id", "date", "user", "pc", "activity"])
        d = d.assign(kind=d["activity"].map(kinds), ref=name + ":" + d["id"],
                     time=pd.to_datetime(d["date"], format=STAMP))
        parts.append(d[d["kind"].notna()])
    d = pd.concat(parts).sort_values("time", kind="stable")
    out = defaultdict(list)
    for at, user, kind, pc, ref in zip(d["time"].dt.to_pydatetime(), d["user"], d["kind"],
                                       d["pc"], d["ref"]):
        out[user].append(_event(at, user, kind, pc, ref))
    return dict(out)


def answers(folder: str) -> list[dict]:
    """Who did harm, in which way, and which of the events read here were part of it."""
    out = []
    with open(os.path.join(folder, "answers", "insiders.csv"), encoding="utf-8", newline="") as f:
        listed = [r for r in csv.DictReader(f) if r["dataset"] == RELEASE]
    for r in listed:
        path = os.path.join(folder, "answers", f"r{RELEASE}-{r['scenario']}", r["details"])
        with open(path, encoding="utf-8", errors="replace", newline="") as f:
            rows = [x for x in csv.reader(f) if x]
        here = [x for x in rows if x[0] in ("logon", "device")]        # none: it cannot be found
        out.append({"user": r["user"], "scenario": r["scenario"],
                    "refs": {f"{x[0]}:{x[1]}" for x in here},
                    "first": min(dt.datetime.strptime(x[2], STAMP) for x in here or rows)})
    return out


def forest(data: list[dict]) -> list[dict]:
    """User-days as they were ranked until V6.1: how far each count is above the person's median
    of all their days, by an Isolation Forest. Kept for this comparison only."""
    from sklearn.ensemble import IsolationForest
    per = defaultdict(list)
    for r in data:
        per[r["user"]].append(r)
    usual = {u: {f: statistics.median(r[f] for r in rs) for f in U.FEATURES}
             for u, rs in per.items()}
    matrix = [[max(0.0, math.log1p(r[f]) - math.log1p(usual[r["user"]][f])) for f in U.FEATURES]
              for r in data]
    model = IsolationForest(n_estimators=300, random_state=2026, contamination="auto").fit(matrix)
    low = model.score_samples(matrix)                          # the lower, the more unusual
    order = sorted(range(len(data)), key=lambda i: (low[i], data[i]["user"], data[i]["day"]))
    return [data[i] for i in order]


def measure(events: list[dict], cases: list[dict], people: int, days: int) -> dict:
    """The rules and the ranking of user-days, as they were and as they are, on the same log."""
    rules = {v: D.score(B.run(events, p)["flags"], cases, people, days)
             for v, p in VERSIONS.items()}
    old, new = (set(rules[v].pop("who")) for v in VERSIONS)
    size = {n: max(1, round(n * people / D.PEOPLE)) for n in PER_WEEK}
    model = {}
    for v, ranked in (("6.1", forest(U.rows(events))), ("6.2", U.score(events)["days"])):
        got = D.budget(ranked, cases, list(size.values()))
        model[v] = {str(n): {**got[k], "beyond": len({*got[k]["who"]} - new)}
                    for n, k in size.items()}
        for x in model[v].values():
            del x["who"]                                       # counts only leave this function
    return {"people": people, "insiders": len(cases), "rules": rules, "model": model,
            "gained": len(new - old), "lost": len(old - new)}


def check(folder: str, say=lambda text: None) -> dict:
    say("reading ...")
    events, cases = read(folder), answers(folder)
    first = min(v[0]["at"] for v in events.values()).date()
    days = (max(v[-1]["at"] for v in events.values()).date() - first).days + 1
    half = D.halves({**dict.fromkeys(events, ""), **{c["user"]: c["scenario"] for c in cases}})
    out = {"release": RELEASE, "made": str(dt.date.today()), "days": days, "people": len(events),
           "events": sum(map(len, events.values())), "insiders": len(cases),
           "exports": sum(e["kind"] == "export" for v in events.values() for e in v),
           "exporters": sum(any(e["kind"] == "export" for e in v) for v in events.values()),
           "around": D.AROUND, "code": D.code(), "halves": {}}
    for name in (D.OPEN, D.HELD):
        say(f"measuring the {name} half ...")
        mine = [u for u in sorted(events) if half[u] == name]
        out["halves"][name] = measure([e for u in mine for e in events[u]],
                                      [c for c in cases if half[c["user"]] == name],
                                      len(mine), days)
    return out


def load(path: str = RESULT) -> dict | None:
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _table(res: dict) -> str:
    rows = [f"{res['people']:,} people, {res['days']} days, {res['events']:,} events, "
            f"{res['insiders']} insiders"]
    for name, h in res["halves"].items():
        for v, r in h["rules"].items():
            lo, hi = D.interval(r["found"], r["cases"]) or (0, 0)
            kinds = [s["found"] for s in r["scenarios"].values()]
            rows.append(f"{name:5s} rules {v}: found {r['found']}/{r['cases']} "
                        f"({lo:.0%}-{hi:.0%}), by kind {kinds}, {r['prompts']} prompts, "
                        f"{r['per_week']:.1f} a week for {D.PEOPLE:,} people, right "
                        f"{r['precision'] or 0:.1%}, around {r['around']}")
        for v, m in h["model"].items():
            rows.append(f"{name:5s} days {v}:  " + ", ".join(
                f"{n} a week: {x['found']} found, {x['beyond']} beyond the rules"
                for n, x in m.items()))
    return "\n".join(rows)


def main() -> None:
    ap = argparse.ArgumentParser(description="The rules on the CERT insider threat data set")
    ap.add_argument("folder", help="with logon.csv, device.csv and answers/ of release 4.2")
    ap.add_argument("--out", help="write the figures to this file as well")
    a = ap.parse_args()
    t = time.time()
    res = check(a.folder, lambda text: print(text, flush=True))
    print(_table(res))
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(res, f, indent=1)
            f.write("\n")
    print(f"{time.time() - t:.0f} s")


if __name__ == "__main__":
    main()
