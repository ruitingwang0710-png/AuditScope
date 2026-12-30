"""
A small data set in the format of the CERT Insider Threat Test Dataset, release 4.2, for the tests
(V6.2). Nothing in it comes from that data set: people, days and answers are made here.

Thirty people over some months: most never connect a drive, some do so on many days, two of them at
night as well, for they work late. Six do harm, two of each kind:

  1  never had a drive, then connects one on two nights
  2  two drives or so on an ordinary day, then nine on each of three days
  3  never had a drive, then connects one in an afternoon
"""
from __future__ import annotations

import csv
import datetime as dt
import os
import random

START, DAYS = dt.date(2010, 1, 4), 130
EVIL = {"EVA0001": ("1", 90), "EVE0002": ("1", 97), "FAY0003": ("2", 95), "FLO0004": ("2", 88),
        "GUS0005": ("3", 100), "GIL0006": ("3", 81)}              # kind, and the first day of it
LATE = ["KAI0007", "LEA0008"]                                   # connect drives at night as well
REGULAR = ["FAY0003", "FLO0004", "KAI0007", "HAL0009", "IDA0010"]
PEOPLE = [*EVIL, *LATE, "HAL0009", "IDA0010", *[f"OTH{i:04d}" for i in range(11, 31)]]


def _write(path: str, rows: list[list]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows(rows)


def make(folder: str, seed: int = 7) -> str:
    rng = random.Random(seed)
    out: dict[str, list] = {"logon": [], "device": []}
    answers: dict[str, list] = {u: [] for u in EVIL}

    def add(kind: str, at: dt.datetime, user: str, what: str, evil: bool) -> None:
        ref = "{" + f"{kind[0].upper()}{len(out[kind]):06d}" + "}"
        row = [ref, f"{at:%m/%d/%Y %H:%M:%S}", user, f"PC-{user[-4:]}", what]
        out[kind].append((at, row))
        if evil:
            answers[user].append([kind, *row])

    def pair(kind: str, day: dt.date, hour: float, hours: float, user: str, evil: bool = False):
        at = dt.datetime.combine(day, dt.time()) + dt.timedelta(hours=hour,
                                                                seconds=rng.randint(0, 1500))
        first, second = ("Logon", "Logoff") if kind == "logon" else ("Connect", "Disconnect")
        add(kind, at, user, first, evil)
        add(kind, at + dt.timedelta(hours=hours), user, second, evil)

    for n in range(DAYS):
        day = START + dt.timedelta(days=n)
        for user in PEOPLE:
            kind, begins = EVIL.get(user, ("", DAYS))
            if day.weekday() < 5 and n <= begins + 3:
                pair("logon", day, 8, 9, user)
                if user in REGULAR and rng.random() < 0.7:
                    for _ in range(rng.randint(1, 3)):
                        pair("device", day, rng.uniform(9.5, 16), 0.1, user)
                if user in LATE and rng.random() < 0.6:
                    pair("device", day, 22.3, 0.1, user)
            if kind == "1" and n in (begins, begins + 1):
                pair("logon", day, 22.2, 1, user, evil=True)
                pair("device", day, 22.7, 0.1, user, evil=True)
            for _ in range(9 if kind == "2" and begins <= n < begins + 3 else 0):
                pair("device", day, rng.uniform(9.5, 16), 0.1, user, evil=True)
            if kind == "3" and n == begins:
                pair("device", day, 14.5, 0.1, user, evil=True)
    for kind, rows in out.items():
        rows.sort(key=lambda x: x[0])
        _write(os.path.join(folder, f"{kind}.csv"),
               [["id", "date", "user", "pc", "activity"], *[r for _, r in rows]])
    listed = [["dataset", "scenario", "details", "user", "start", "end"],
              ["2", "1", "r2.csv", "OLD0001", "x", "y"]]                  # of another release
    for user, (kind, _day) in EVIL.items():
        name, rows = f"r4.2-{kind}-{user}.csv", answers[user]
        web = ["http", "{H1}", "01/02/2010 07:00:00", user, "PC-1", "http://example.com"]
        _write(os.path.join(folder, "answers", f"r4.2-{kind}", name), [web, *rows])
        listed.append(["4.2", kind, name, user, rows[0][2], rows[-1][2]])
    _write(os.path.join(folder, "answers", "insiders.csv"), listed)
    return folder
