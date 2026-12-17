"""
demo_security.py - A simulated activity log for the behaviour prompts (V4.5)
============================================================================
Sixty days (2026-10-01 to 2026-11-29) of an audit team's use of a system:
eight fictional users signing in, opening pages, exporting and, for the
reviewers, revealing full account numbers. Generated with a fixed seed, so
the file is the same every time. Written as another system's log would be
(Chinese column names and event names) to exercise the import mapping.

Nine cases are planted, one or two per rule (EXPECTED); the everyday noise
(a mistyped password, a heavy exporter, a few reveals a week) is built not
to trigger any rule, so a prompt outside EXPECTED is a false alarm.
"""
from __future__ import annotations

import datetime as dt
import io
import random

import pandas as pd

USERS = {   # username: (role, exports a day probability, rows per export)
    "zhangmin": ("Preparer", 0.4, (300, 1500)),
    "liqiang": ("Preparer", 0.4, (300, 1500)),
    "wangfang": ("Preparer", 0.5, (400, 1200)),
    "zhaolei": ("Preparer", 0.8, (3000, 8500)),     # pulls data for the team: heavy, normal
    "chenjing": ("Reviewer", 0.2, (200, 1000)),
    "liuyang": ("Reviewer", 0.2, (200, 1000)),
    "wujun": ("Admin", 0.1, (200, 800)),
    "sunhao": ("Preparer", 0.4, (300, 1200)),
}
CAP = 10_000
START, END = dt.date(2026, 10, 1), dt.date(2026, 11, 29)
HOLIDAY = {dt.date(2026, 10, d) for d in range(1, 8)}
SUNHAO_OFF = dt.datetime(2026, 11, 10, 10, 0)
ENG2_ARCHIVED = dt.datetime(2026, 11, 15, 10, 0)
PAGES = ["项目概览", "明细数据接收", "审计抽样", "异常交易提示", "审计证据及复用", "审计底稿及导出"]
FILES = ["序时账明细.xlsx", "银行流水.xlsx", "审计底稿.xlsx"]
COLUMNS = ["时间", "用户", "操作", "对象", "项目", "行数", "单次上限", "说明"]

# (rule, user, severity) - the planted cases
EXPECTED = [
    ("DS-01", "admin", "Medium"),      # 6 failed sign-ins for a name nobody has
    ("DS-01", "chenjing", "High"),     # 5 failures, then a successful sign-in
    ("DS-02", "liqiang", "High"),      # 2,400 rows exported at 23:46
    ("DS-03", "wangfang", "High"),     # 18,000 rows in a day; usually about 800
    ("DS-04", "zhaolei", "Medium"),    # 4 exports of 9,600-9,990 rows, limit 10,000
    ("DS-05", "sunhao", "High"),       # deactivated 11-10, active again 11-13
    ("DS-05", "liuyang", "Medium"),    # opens engagement 2 after it was archived
    ("DS-06", "zhangmin", "High"),     # made Admin, exports and reveals within the hour
    ("DS-07", "chenjing", "Medium"),   # 14 full numbers revealed in a morning
]
# days on which a user's ordinary exports are left out so a planted case stands alone
_QUIET = {("zhangmin", dt.date(2026, 11, 24)), ("wangfang", dt.date(2026, 11, 20)),
          ("liqiang", dt.date(2026, 11, 12))} | {("zhaolei", dt.date(2026, 11, d))
                                                  for d in (16, 17, 18, 19)}


def _ev(at, user, op, obj="", eng=1, rows=None, cap=None, note=""):
    return {"时间": at.strftime("%Y-%m-%d %H:%M:%S"), "用户": user, "操作": op, "对象": obj,
            "项目": eng, "行数": rows, "单次上限": cap, "说明": note}


def _token(rng) -> str:
    return f"AC-{rng.getrandbits(48):012x}-{rng.randint(0, 9999):04d}"


def events() -> list[dict]:
    rng = random.Random(2026)
    out: list[dict] = []
    day = START
    while day <= END:
        if day.weekday() < 5 and day not in HOLIDAY:
            for user, (role, p_exp, (lo, hi)) in USERS.items():
                if user == "sunhao" and day >= SUNHAO_OFF.date():
                    continue
                if rng.random() > 0.85:
                    continue
                t = dt.datetime.combine(day, dt.time(8, 45)) + dt.timedelta(
                    minutes=rng.randint(0, 75))
                eng = 2 if (dt.datetime.combine(day, dt.time()) < ENG2_ARCHIVED
                            and rng.random() < 0.2) else 1
                if rng.random() < 0.1:                       # a mistyped password
                    for k in range(rng.randint(1, 2)):
                        out.append(_ev(t - dt.timedelta(minutes=2 - k), user, "登录失败",
                                       eng="", note="密码错误"))
                out.append(_ev(t, user, "登录成功", eng=""))
                end = dt.datetime.combine(day, dt.time(17, 30)) + dt.timedelta(
                    minutes=rng.randint(0, 90))
                span = (end - t).total_seconds()
                for _ in range(rng.randint(4, 12)):
                    out.append(_ev(t + dt.timedelta(seconds=rng.uniform(60, span - 60)), user,
                                   "查看模块", rng.choice(PAGES), eng))
                if (user, day) not in _QUIET and rng.random() < p_exp:
                    out.append(_ev(t + dt.timedelta(seconds=rng.uniform(600, span - 600)), user,
                                   "导出", rng.choice(FILES), eng, rng.randint(lo, hi), CAP))
                if role == "Reviewer" and rng.random() < 0.15:
                    for _ in range(rng.randint(1, 2)):
                        out.append(_ev(t + dt.timedelta(seconds=rng.uniform(600, span - 600)),
                                       user, "查看完整号码", _token(rng), eng,
                                       note="编制银行询证函"))
                out.append(_ev(end, user, "退出", eng=""))
        day += dt.timedelta(days=1)
    out += _planted(rng)
    out.sort(key=lambda e: e["时间"])
    return out


def _planted(rng) -> list[dict]:
    d = dt.datetime
    ev = []
    # DS-01 (a): someone tries "admin", which is nobody's user name
    for k in range(6):
        ev.append(_ev(d(2026, 11, 3, 14, 2) + dt.timedelta(seconds=80 * k), "admin",
                      "登录失败", eng="", note="用户不存在"))
    # DS-01 (b): five failures on chenjing in eight minutes, then it works
    for k in range(5):
        ev.append(_ev(d(2026, 11, 6, 21, 40) + dt.timedelta(minutes=2 * k), "chenjing",
                      "登录失败", eng="", note="密码错误"))
    ev.append(_ev(d(2026, 11, 6, 21, 52), "chenjing", "登录成功", eng=""))
    ev.append(_ev(d(2026, 11, 6, 21, 55), "chenjing", "查看模块", "明细数据接收"))
    # DS-02: liqiang exports at night
    ev.append(_ev(d(2026, 11, 12, 23, 40), "liqiang", "登录成功", eng=""))
    ev.append(_ev(d(2026, 11, 12, 23, 46), "liqiang", "导出", "银行流水.xlsx", 1, 2400, CAP))
    ev.append(_ev(d(2026, 11, 12, 23, 55), "liqiang", "退出", eng=""))
    # DS-03: wangfang exports 18,000 rows in three goes, each well under the limit
    for h, m in ((10, 5), (14, 10), (17, 20)):
        ev.append(_ev(d(2026, 11, 20, h, m), "wangfang", "导出", "序时账明细.xlsx", 1, 6000, CAP))
    # DS-04: zhaolei, a heavy exporter anyway, four times just under the limit
    for day, h, rows in ((16, 11, 9600), (17, 15, 9850), (18, 10, 9990), (19, 16, 9720)):
        ev.append(_ev(d(2026, 11, day, h, 0), "zhaolei", "导出", "序时账明细.xlsx", 1, rows, CAP))
    # DS-05 (a): sunhao is deactivated, then active again
    ev.append(_ev(SUNHAO_OFF, "wujun", "停用账号", "sunhao", "", note="员工离职"))
    ev.append(_ev(d(2026, 11, 13, 14, 20), "sunhao", "登录成功", eng=""))
    for k in range(3):
        ev.append(_ev(d(2026, 11, 13, 14, 22 + 3 * k), "sunhao", "查看模块", PAGES[k + 1]))
    ev.append(_ev(d(2026, 11, 13, 14, 35), "sunhao", "导出", "银行流水.xlsx", 1, 1100, CAP))
    # DS-05 (b): engagement 2 archived, then opened
    ev.append(_ev(ENG2_ARCHIVED, "wujun", "归档项目", "2", ""))
    for k in range(2):
        ev.append(_ev(d(2026, 11, 18, 15, 10 + 5 * k), "liuyang", "查看模块", "审计底稿及导出", 2))
    # DS-06: zhangmin made Admin, exports and reveals within the hour; back to Preparer next day
    ev.append(_ev(d(2026, 11, 24, 16, 5), "wujun", "修改角色", "zhangmin", "",
                  note="角色改为 Admin"))
    ev.append(_ev(d(2026, 11, 24, 16, 30), "zhangmin", "导出", "银行流水.xlsx", 1, 4600, CAP))
    for k in range(3):
        ev.append(_ev(d(2026, 11, 24, 16, 40 + 5 * k), "zhangmin", "查看完整号码", _token(rng),
                      1, note="核对"))
    ev.append(_ev(d(2026, 11, 25, 9, 0), "wujun", "修改角色", "zhangmin", "",
                  note="角色改为 Preparer"))
    # DS-07: chenjing reveals fourteen numbers in a morning
    for k in range(14):
        ev.append(_ev(d(2026, 11, 26, 10, 0) + dt.timedelta(minutes=6 * k), "chenjing",
                      "查看完整号码", _token(rng), 1, note="编制银行询证函"))
    return ev


def frame() -> pd.DataFrame:
    return pd.DataFrame(events(), columns=COLUMNS)


def csv_bytes() -> bytes:
    buf = io.StringIO()
    frame().to_csv(buf, index=False)
    return buf.getvalue().encode("utf-8-sig")


KNOWN_USERS = set(USERS)
