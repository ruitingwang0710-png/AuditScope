"""
behaviour.py - Prompts on how people use the system (V4.5)
==========================================================
Pure functions over a list of events. Each event is a dict:

    at       datetime, local time
    user     who did it (for a failed sign-in: the name typed; one that no account has is
             kept as a mark such as ?1a2b3c4d, for it may be a password in the wrong field)
    kind     login | login_failed | logout | view | export | reveal |
             role_change | deactivate | activate | archive | unarchive |
             emergency | own_access | admin | other (V5.7: an administrator's
             temporary access, access given to oneself, managing members) |
             recovery (V5.8: an engagement's key handed out with the recovery key) |
             leak (V5.9: an exported file was found outside)
    target   the user or engagement the event is about (role changes,
             deactivation, archiving; for a leak, who had exported the file)
    role     the new role (role_change)
    engagement  the engagement the event happened in, if any
    member   could the person open that engagement then? None if not known
    until    when the access given runs out (emergency)
    detail   the reason given (emergency, own_access, recovery)
    rows     rows exported (export)
    cap      the per-export row limit in force (export), if any
    object   what was exported or revealed (a file name, a token); for a leak,
             the number of the export, which its file name contains
    ref      the event's id in its source (log_id or file row)

Each rule returns prompts, not conclusions: someone other than the person a
prompt is about reviews it (security_cases.py).

  DS-01  repeated failed sign-ins for one name in a short window; High when a
         successful sign-in follows (the password may have been guessed)
  DS-02  exports or full-number reveals at night; not where such nights are
         usual for this person and this one is no bigger than they are (V6.2:
         on public data five of 500 people had nine in ten of the night prompts,
         for ordinary work). The first nights always prompt
  DS-03  a day's exported rows far above the person's own usual day; with
         too little history of their own the day is reported as not judged
         (comparing with colleagues, peer_fallback, flagged a heavy but
         normal exporter in the demo's first week). Exports whose row count
         the log does not give are judged by their number (V6.2)
  DS-04  exports repeatedly just under the per-export row limit
  DS-05  activity by a deactivated user; activity in an archived engagement;
         activity in an engagement by somebody who could not open it (V5.7)
  DS-06  a role raised (or changed by the person themself), followed soon by
         exports or reveals
  DS-07  many full-number reveals in a day
  DS-08  each emergency access, High when something was exported, each access
         somebody gave themself (V5.7) and each use of the recovery key to hand
         out an engagement's key (V5.8): not an anomaly but a control, somebody
         else looks at it every time
  DS-09  an exported file was found outside (V5.9, exports.py): a prompt for the
         person who had exported it, not a finding against them
  DS-10  the first export by somebody long active without any (V6.2): once for
         a person at most. DS-03 cannot judge them, they have no usual day. Only
         the days from the log's first export on count: before it nothing shows
         that exports were recorded at all

What a reviewer has confirmed as a problem is nobody's habit: such nights and days
do not count as usual (problems, V6.2). Else five nights of it would buy the sixth.

Thresholds are example parameters (DEFAULTS), not a standard. UNTIL_V61 are the
values with which the rules are those of V6.1, for comparisons (publicdata.py).
"""
from __future__ import annotations

import datetime as dt
import statistics
from bisect import bisect_left
from collections import defaultdict

RULES = {
    "DS-01": ("登录失败过多", "Repeated failed sign-ins", "Medium"),
    "DS-02": ("非工作时间导出或查看完整号码", "Export or reveal at night", "Medium"),
    "DS-03": ("导出量异常", "Unusual export volume", "High"),
    "DS-04": ("导出行数贴近上限", "Exports just under the row limit", "Medium"),
    "DS-05": ("停用账号、非成员或已归档项目仍有活动", "Activity by a deactivated user, by "
              "somebody who is no member, or in an archived engagement", "High"),
    "DS-06": ("权限提升后短时间内导出", "Export soon after a role was raised", "High"),
    "DS-07": ("频繁查看完整号码", "Frequent full-number reveals", "Medium"),
    "DS-08": ("临时进入项目、给自己授权或使用恢复密钥", "Emergency access, access given to oneself or "
              "use of the recovery key", "Medium"),
    "DS-09": ("导出的文件在外部被发现", "An exported file was found outside", "High"),
    "DS-10": ("一直没有导出的人首次导出", "First export by somebody long active without any",
              "Medium"),
}
DEFAULTS = {
    "fail_count": 5, "fail_window_min": 15, "success_after_min": 30,
    "night_start": 22, "night_end": 7, "night_rows_high": 1000,
    "export_multiple": 3.0, "export_min_rows": 5000, "baseline_days": 5,
    "baseline_lookback_days": 60, "peer_fallback": False,
    "near_cap_low": 0.9, "near_cap_count": 3, "near_cap_days": 7,
    "escalation_hours": 24, "reveal_per_day": 10,
    "night_habit": 5, "export_min_count": 5, "first_export_days": 20,
}
UNTIL_V61 = {"night_habit": 0, "export_min_count": 0, "first_export_days": 0}
ROLE_RANK = {"Preparer": 1, "Reviewer": 2, "Admin": 3}
SENSITIVE = ("export", "reveal")


def _flag(rule: str, user: str | None, at: dt.datetime, events: list[dict], msg: str,
          severity: str | None = None, msg_en: str = "") -> dict:
    name, name_en, sev = RULES[rule]
    return {"flag_key": f"{rule}|{user or ''}|{at:%Y-%m-%d %H:%M}", "rule": rule,
            "rule_name": name, "rule_name_en": name_en, "severity": severity or sev,
            "user": user, "at": at, "until": max((e["at"] for e in events), default=at),
            "refs": [e.get("ref") for e in events],
            "events": len(events), "message": msg, "message_en": msg_en or msg}


def _night(at: dt.datetime, p: dict) -> bool:
    return at.hour >= p["night_start"] or at.hour < p["night_end"]


def _work_day(at: dt.datetime, p: dict) -> dt.date:
    """A night's events belong to the day it started."""
    return (at - dt.timedelta(days=1)).date() if at.hour < p["night_end"] else at.date()


def _clusters(times: list[dt.datetime], window: dt.timedelta, need: int) -> list[tuple[int, int]]:
    """Index ranges [i, j] of at least `need` events within `window`, not overlapping."""
    out, i = [], 0
    while i < len(times):
        j = i
        while j + 1 < len(times) and times[j + 1] - times[i] <= window:
            j += 1
        if j - i + 1 >= need:
            while j + 1 < len(times) and times[j + 1] - times[j] <= window:
                j += 1                                  # the burst goes on
            out.append((i, j))
            i = j + 1
        else:
            i += 1
    return out


def _before(days: list[dt.date], day: dt.date, p: dict) -> list[dt.date]:
    """The days before one and within the look back, of a sorted list."""
    look = dt.timedelta(days=p["baseline_lookback_days"])
    return days[bisect_left(days, day - look):bisect_left(days, day)]


def _rows(events: list[dict]) -> int:
    return sum(e.get("rows") or 0 for e in events)


def _uncounted(events: list[dict]) -> int:
    """Exports of which the log does not say how many rows they had."""
    return sum(e["kind"] == "export" and e.get("rows") is None for e in events)


def _exported(events: list[dict]) -> tuple[str, str]:
    """How much, as far as the log says it: no row count is not none."""
    n, rows = sum(e["kind"] == "export" for e in events), _rows(events)
    if n and n == _uncounted(events):
        return f"导出 {n} 次（日志没有行数）", f"{n} export(s) without a row count in the log"
    return f"导出 {n} 次共 {rows:,} 行", f"{rows:,} rows exported"


# ----------------------------------------------------------------- rules
def ds01(events: list[dict], p: dict, known_users: set[str] | None = None) -> list[dict]:
    out = []
    by = defaultdict(list)
    for e in events:
        if e["kind"] in ("login_failed", "login"):
            by[e["user"]].append(e)
    for user, evs in by.items():
        fails = [e for e in evs if e["kind"] == "login_failed"]
        for i, j in _clusters([e["at"] for e in fails],
                              dt.timedelta(minutes=p["fail_window_min"]), p["fail_count"]):
            burst = fails[i:j + 1]
            end = burst[-1]["at"]
            ok = next((e for e in evs if e["kind"] == "login" and
                       end <= e["at"] <= end + dt.timedelta(minutes=p["success_after_min"])), None)
            unknown = known_users is not None and user not in known_users
            msg = (f"{burst[0]['at']:%m-%d %H:%M} 至 {end:%H:%M} 登录失败 {len(burst)} 次"
                   + (f"，{ok['at']:%H:%M} 登录成功：密码可能被猜中，请与本人核实" if ok else "")
                   + ("（系统中没有这个用户名）" if unknown else ""))
            msg_en = (f"{len(burst)} failed sign-ins {burst[0]['at']:%m-%d %H:%M}-{end:%H:%M}"
                      + (f", then a successful sign-in at {ok['at']:%H:%M}: the password "
                         f"may have been guessed" if ok else "")
                      + (" (no such user)" if unknown else ""))
            out.append(_flag("DS-01", user, burst[0]["at"], burst + ([ok] if ok else []), msg,
                             "High" if ok else "Medium", msg_en))
    return out


def _usual_night(evs: list[dict], before: list[list[dict]], p: dict) -> bool:
    """Such nights are usual for this person, in kind and in size."""
    need = p["night_habit"]
    kinds = {e["kind"] for e in evs}
    if not need or any(sum(any(e["kind"] == k for e in n) for n in before) < need for k in kinds):
        return False
    if "export" not in kinds:
        return True                                      # many reveals are for DS-07
    before = [n for n in before if any(e["kind"] == "export" for e in n)]
    return not any(least and size(evs) >= least and size(evs) >= p["export_multiple"]
                   * statistics.median(map(size, before))
                   for size, least in ((_rows, p["night_rows_high"]),
                                       (_uncounted, p["export_min_count"])))


def ds02(events: list[dict], p: dict, usual=lambda evs: True) -> tuple[list[dict], list[tuple]]:
    """Returns prompts and the (user, night) passed over as usual for them."""
    out, passed = [], []
    groups = defaultdict(list)
    for e in events:
        if e["kind"] in SENSITIVE and _night(e["at"], p):
            groups[(e["user"], _work_day(e["at"], p))].append(e)
    nights = defaultdict(list)
    for (user, day), evs in sorted(groups.items(), key=lambda x: x[0][1]):
        if usual(evs):
            nights[user].append(day)
    for (user, day), evs in sorted(groups.items(), key=lambda x: x[1][0]["at"]):
        before = [groups[(user, d)] for d in _before(nights[user], day, p)]
        if _usual_night(evs, before, p):
            passed.append((user, day))
            continue
        rows = _rows(evs)
        rev = sum(1 for e in evs if e["kind"] == "reveal")
        parts = []
        if rows or any(e["kind"] == "export" for e in evs):
            parts.append(_exported(evs)[0])
        if rev:
            parts.append(f"查看完整号码 {rev} 次")
        msg = (f"{evs[0]['at']:%m-%d %H:%M} 起（{p['night_start']}:00 至次日 "
               f"{p['night_end']}:00 之间）" + "，".join(parts))
        msg_en = (f"From {evs[0]['at']:%m-%d %H:%M} (between {p['night_start']}:00 and "
                  f"{p['night_end']}:00): {_exported(evs)[1]}, {rev} reveal(s)")
        sev = "High" if rows >= p["night_rows_high"] or rev else "Medium"
        out.append(_flag("DS-02", user, evs[0]["at"], evs, msg, sev, msg_en))
    return out, passed


def ds03(events: list[dict], p: dict,
         usual=lambda evs: True) -> tuple[list[dict], list[str]]:
    """Returns prompts and the user-days that could not be judged (too little history)."""
    out, unjudged = [], []
    said, silent = (defaultdict(lambda: defaultdict(list)) for _ in range(2))
    for e in events:
        if e["kind"] == "export":
            if (e.get("rows") or 0) > 0:
                said[e["user"]][e["at"].date()].append(e)
            elif e.get("rows") is None and p["export_min_count"]:
                silent[e["user"]][e["at"].date()].append(e)
    told = set()                                     # one prompt for a day, by rows if they say so
    for days, size, least in ((said, _rows, p["export_min_rows"]),
                              (silent, len, p["export_min_count"])):
        totals = {u: {d: size(evs) for d, evs in ds.items()} for u, ds in days.items()}
        ordinary = {u: sorted(d for d, evs in ds.items() if usual(evs)) for u, ds in days.items()}
        for user, ds in days.items():
            for d in sorted(ds):
                total, evs = totals[user][d], ds[d]
                if total < least or (user, d) in told:
                    continue
                own = [totals[user][k] for k in _before(ordinary[user], d, p)]
                if len(own) >= p["baseline_days"]:
                    base, whose = statistics.median(own), "本人"
                elif not p["peer_fallback"]:
                    unjudged.append(f"{user} {d}")       # too little history of their own
                    continue
                else:
                    peers = [totals[u][k] for u in totals if u != user
                             for k in _before(ordinary[u], d, p)]
                    if len(peers) < p["baseline_days"]:
                        unjudged.append(f"{user} {d}")
                        continue
                    base, whose = statistics.median(peers), "其他用户"
                if total >= p["export_multiple"] * base:
                    told.add((user, d))
                    out.append(_unusual_day(user, d, evs, total, base, whose, size is len))
    return out, unjudged


def _unusual_day(user: str, d: dt.date, evs: list[dict], total: int, base: float, whose: str,
                 counted: bool) -> dict:
    who = "user's" if whose == "本人" else "colleagues'"
    if counted:                               # how much it was is not known: less certain
        return _flag("DS-03", user, evs[0]["at"], evs,
                     f"{d} 导出 {total} 次（日志没有行数，按次数比较），是{whose}平时单日次数（中位数 "
                     f"{base:g} 次）的 {total / base:.1f} 倍", "Medium",
                     f"{d}: {total} exports (the log gives no rows, so their number is compared) "
                     f"- {total / base:.1f} times the {who} usual day (median {base:g})")
    return _flag("DS-03", user, evs[0]["at"], evs,
                 f"{d} 导出 {len(evs)} 次共 {total:,} 行，是{whose}平时单日导出量（中位数 "
                 f"{base:,.0f} 行）的 {total / base:.1f} 倍",
                 msg_en=f"{d}: {len(evs)} exports, {total:,} rows - {total / base:.1f} times "
                        f"the {who} usual day (median {base:,.0f})")


def ds04(events: list[dict], p: dict) -> list[dict]:
    out = []
    by = defaultdict(list)
    for e in events:
        cap = e.get("cap")
        if e["kind"] == "export" and cap and p["near_cap_low"] * cap <= (e.get("rows") or 0) <= cap:
            by[e["user"]].append(e)
    for user, evs in by.items():
        for i, j in _clusters([e["at"] for e in evs], dt.timedelta(days=p["near_cap_days"]),
                              p["near_cap_count"]):
            burst = evs[i:j + 1]
            cap = burst[0]["cap"]
            out.append(_flag(
                "DS-04", user, burst[0]["at"], burst,
                f"{burst[0]['at']:%m-%d} 至 {burst[-1]['at']:%m-%d} 共 {len(burst)} 次导出，行数都在单次"
                f"上限 {cap:,} 行的 {p['near_cap_low']:.0%} 以上（"
                + "、".join(f"{e['rows']:,}" for e in burst) + "）：可能在分批导出以避开上限",
                msg_en=f"{len(burst)} exports {burst[0]['at']:%m-%d}-{burst[-1]['at']:%m-%d} each "
                       f"within {1 - p['near_cap_low']:.0%} of the {cap:,}-row limit: possibly "
                       f"split to stay under it"))
    return out


def ds05(events: list[dict], p: dict) -> list[dict]:
    out = []
    off: dict[str, dt.datetime] = {}
    archived: dict[str, dt.datetime] = {}
    after_off = defaultdict(list)
    in_archived = defaultdict(list)
    outside = defaultdict(list)
    for e in sorted(events, key=lambda x: x["at"]):
        k = e["kind"]
        if k == "deactivate" and e.get("target"):
            off[e["target"]] = e["at"]
        elif k == "activate" and e.get("target"):
            off.pop(e["target"], None)
        elif k == "archive" and e.get("target"):
            archived.setdefault(str(e["target"]), e["at"])      # once more changes nothing
        elif k == "unarchive" and e.get("target"):
            archived.pop(str(e["target"]), None)
        elif k != "login_failed":
            if e["user"] in off:
                after_off[(e["user"], off[e["user"]])].append(e)
            elif k in ("admin", "own_access", "leak"):      # not work in the engagement
                continue
            elif e.get("member") is False and k in ("view", *SENSITIVE):
                outside[e["user"]].append(e)
            elif e.get("engagement") is not None and str(e["engagement"]) in archived:
                eng = str(e["engagement"])                # with the time: it may be restored later
                in_archived[(e["user"], eng, archived[eng])].append(e)
    for (user, since), evs in after_off.items():
        kinds = sorted({e["kind"] for e in evs})
        out.append(_flag("DS-05", user, evs[0]["at"], evs,
                         f"账号已于 {since:%m-%d %H:%M} 停用，之后仍有 {len(evs)} 条操作（"
                         + "、".join(kinds) + f"），首次 {evs[0]['at']:%m-%d %H:%M}",
                         "High", f"Deactivated {since:%m-%d %H:%M}; {len(evs)} later events "
                                 f"({', '.join(kinds)})"))
    for user, evs in outside.items():
        where = sorted({str(e["engagement"]) for e in evs})
        kinds = sorted({e["kind"] for e in evs})
        out.append(_flag("DS-05", user, evs[0]["at"], evs,
                         f"不是项目 {'、'.join(where)} 的成员，{evs[0]['at']:%m-%d %H:%M} 起却有 "
                         f"{len(evs)} 条操作（{'、'.join(kinds)}）：可能使用了不检查项目权限的旧版本",
                         "High", f"No member of engagement {', '.join(where)}, yet {len(evs)} "
                                 f"events from {evs[0]['at']:%m-%d %H:%M} ({', '.join(kinds)}): "
                                 f"perhaps a version that does not check access"))
    for (user, eng, since), evs in in_archived.items():
        out.append(_flag("DS-05", user, evs[0]["at"], evs,
                         f"项目 {eng} 已于 {since:%m-%d} 归档，之后仍被访问 {len(evs)} 次",
                         "Medium", f"Engagement {eng} archived {since:%m-%d}; accessed "
                                   f"{len(evs)} times since"))
    return out


def ds06(events: list[dict], p: dict) -> list[dict]:
    out = []
    evs = sorted(events, key=lambda x: x["at"])
    role: dict[str, str] = {}
    window = dt.timedelta(hours=p["escalation_hours"])
    for e in evs:
        if e["kind"] != "role_change" or not e.get("target"):
            continue
        who, new = e["target"], e.get("role")
        old = role.get(who)
        role[who] = new
        if old:
            raised = ROLE_RANK.get(new, 0) > ROLE_RANK.get(old, 0)
        else:                                   # first change seen: raised if above Preparer
            raised = ROLE_RANK.get(new, 0) >= ROLE_RANK["Reviewer"]
        self_change = e["user"] == who
        after = [x for x in evs if x["user"] == who and x["kind"] in SENSITIVE
                 and e["at"] < x["at"] <= e["at"] + window]
        if self_change or (raised and after):
            rev = sum(1 for x in after if x["kind"] == "reveal")
            msg = (f"{e['at']:%m-%d %H:%M} {e['user']} 将 {who} 的角色改为 {new}"
                   + ("（本人修改自己的权限）" if self_change else "")
                   + (f"；此后 {p['escalation_hours']} 小时内{_exported(after)[0]}、查看完整号码 {rev} 次"
                      if after else ""))
            out.append(_flag("DS-06", who, e["at"], [e] + after, msg,
                             msg_en=f"{e['at']:%m-%d %H:%M} {e['user']} set {who}'s role to {new}"
                                    + (" (own role)" if self_change else "")
                                    + (f"; within {p['escalation_hours']} h: "
                                       f"{_exported(after)[1]}, {rev} reveal(s)" if after else "")))
    return out


def ds07(events: list[dict], p: dict) -> list[dict]:
    out = []
    by = defaultdict(list)
    for e in events:
        if e["kind"] == "reveal":
            by[(e["user"], e["at"].date())].append(e)
    for (user, d), evs in sorted(by.items(), key=lambda x: x[1][0]["at"]):
        if len(evs) >= p["reveal_per_day"]:
            n = len({e.get("object") for e in evs if e.get("object")}) or len(evs)
            out.append(_flag("DS-07", user, evs[0]["at"], evs,
                             f"{d} 查看完整号码 {len(evs)} 次（{n} 个不同号码），超过每日 "
                             f"{p['reveal_per_day']} 次",
                             msg_en=f"{d}: {len(evs)} reveals ({n} different numbers), above "
                                    f"{p['reveal_per_day']} a day"))
    return out


def ds08(events: list[dict], p: dict) -> list[dict]:
    out = []
    evs = sorted(events, key=lambda x: x["at"])
    for e in evs:
        if e["kind"] not in ("emergency", "own_access", "recovery"):
            continue
        who, eng, why = e["user"], e.get("engagement"), e.get("detail") or ""
        if e["kind"] == "recovery":
            out.append(_flag("DS-08", who, e["at"], [e],
                             f"{e['at']:%m-%d %H:%M} 用恢复密钥发放项目 {eng} 的钥匙，理由：{why}", "High",
                             f"{e['at']:%m-%d %H:%M} handed out the key of engagement {eng} with "
                             f"the recovery key. Reason: {why}"))
            continue
        if e["kind"] == "own_access":
            out.append(_flag("DS-08", who, e["at"], [e],
                             f"{e['at']:%m-%d %H:%M} 给自己授予项目 {eng} 的权限，理由：{why}", "High",
                             f"{e['at']:%m-%d %H:%M} gave themself access to engagement {eng}. "
                             f"Reason: {why}"))
            continue
        end = e.get("until")
        did = [x for x in evs if x["user"] == who and x.get("engagement") == eng
               and x["kind"] in ("view", *SENSITIVE) and e["at"] <= x["at"]
               and (end is None or x["at"] <= end)]
        n = {k: sum(x["kind"] == k for x in did) for k in ("view", *SENSITIVE)}
        out.append(_flag(
            "DS-08", who, e["at"], [e] + did,
            f"{e['at']:%m-%d %H:%M} 临时进入项目 {eng}" + (f"（至 {end:%m-%d %H:%M}）" if end else "")
            + f"，理由：{why}。期间打开模块 {n['view']} 次，{_exported(did)[0]}",
            "High" if n["export"] or n["reveal"] else "Medium",
            f"{e['at']:%m-%d %H:%M} emergency access to engagement {eng}"
            + (f" (until {end:%m-%d %H:%M})" if end else "")
            + f". Reason: {why}. Meanwhile {n['view']} modules opened, {n['export']} time(s) "
              f"exported: {_exported(did)[1]}"))
    return out


def ds09(events: list[dict], p: dict) -> list[dict]:
    """One prompt per export: a second report on it is new activity in the same matter."""
    out, told = [], defaultdict(list)
    for e in sorted(events, key=lambda x: x["at"]):
        if e["kind"] == "leak" and e.get("object"):
            told[e["object"]].append(e)
    for number, evs in told.items():
        made = next((x for x in events if x["kind"] == "export"
                     and number in (x.get("object") or "")), None)
        who = made["user"] if made else evs[0].get("target")
        where = "；".join(dict.fromkeys(e.get("detail") or "" for e in evs))
        out.append(_flag(
            "DS-09", who, evs[0]["at"], evs,
            f"{evs[0]['at']:%m-%d %H:%M} 登记：导出 {number}"
            + (f"（{made['at']:%Y-%m-%d %H:%M}，{made.get('rows') or 0:,} 行）" if made else "")
            + f"在外部被发现：{where}。请核实文件是怎样流出的，经手的不一定是导出人",
            msg_en=f"{evs[0]['at']:%m-%d %H:%M} reported: export {number}"
                   + (f" ({made['at']:%Y-%m-%d %H:%M}, {made.get('rows') or 0:,} rows)"
                      if made else "")
                   + f" was found outside: {where}. Find out how it got there; it need not have "
                     f"been the person who exported it"))
    return out


def ds10(events: list[dict], p: dict) -> list[dict]:
    """events in the order of time."""
    out, need = [], p["first_export_days"]
    first: dict[str, list[dict]] = {}                        # the exports of the first day with any
    without: dict[str, set[dt.date]] = defaultdict(set)      # and the days of other work before it
    for e in events:
        user, day = e["user"], e["at"].date()
        if e["kind"] == "export" and user:
            if first.setdefault(user, [e])[0]["at"].date() == day and first[user][-1] is not e:
                first[user].append(e)
        elif first and user not in first and e["kind"] != "login_failed":
            without[user].add(day)
    for user, evs in first.items():
        d = evs[0]["at"].date()
        n = len(without[user] - {d})
        if need and n >= need:
            rows = _rows(evs)
            out.append(_flag(
                "DS-10", user, evs[0]["at"], evs,
                f"{d} 首次导出 {len(evs)} 次" + (f"共 {rows:,} 行" if rows else "")
                + f"：此前在 {n} 个日子里有操作（{min(without[user])} 起），从没有导出过",
                "High" if rows >= p["export_min_rows"] else "Medium",
                f"{d}: first {len(evs)} export(s)" + (f", {rows:,} rows" if rows else "")
                + f", after {n} days of other work since {min(without[user])} without any"))
    return out


# ----------------------------------------------------------------- all
def run(events: list[dict], params: dict | None = None, known_users: set[str] | None = None,
        problems: list[tuple] = ()) -> dict:
    """
    All rules. Returns {"flags": [...], "coverage": [...]}: coverage says for
    each rule whether the events allowed it to run and what it looked at.
    problems: (user, from, until) of what was confirmed as a problem; not usual for anybody.
    """
    p = {**DEFAULTS, **(params or {})}
    bad = defaultdict(list)
    for user, a, b in problems:
        bad[user].append((a, b))

    def usual(day: list[dict]) -> bool:
        return not any(a <= e["at"] <= b for a, b in bad.get(day[0]["user"], ()) for e in day)
    evs = sorted((e for e in events if e.get("at") is not None), key=lambda x: x["at"])
    kinds = defaultdict(int)
    for e in evs:
        kinds[e["kind"]] += 1
    flags: list[dict] = []
    cov = []

    def note(rule, ran, basis):
        cov.append({"rule": rule, "rule_name": RULES[rule][0], "rule_name_en": RULES[rule][1],
                    "ran": ran, "basis": basis})

    have_login = kinds["login_failed"] + kinds["login"]
    flags += ds01(evs, p, known_users)
    note("DS-01", bool(have_login), f"登录 {kinds['login']} 次，登录失败 {kinds['login_failed']} 次"
         if have_login else "日志中没有登录记录")
    sens = kinds["export"] + kinds["reveal"]
    f2, passed = ds02(evs, p, usual)
    flags += f2
    note("DS-02", bool(sens), f"导出 {kinds['export']} 次，查看完整号码 {kinds['reveal']} 次"
         + (f"；{len({u for u, _ in passed})} 人经常在夜间导出，其中 {len(passed)} 个夜晚与平时相当，未提示"
            if passed else "") if sens else "日志中没有导出或查看记录")
    with_rows = sum(1 for e in evs if e["kind"] == "export" and e.get("rows"))
    by_number = sum(1 for e in evs if e["kind"] == "export" and e.get("rows") is None
                    ) if p["export_min_count"] else 0
    f3, unjudged = ds03(evs, p, usual)
    flags += f3
    note("DS-03", bool(with_rows or by_number), "，".join(
        [f"{with_rows} 次导出有行数"] * bool(with_rows)
        + [f"{by_number} 次导出没有行数，按次数判断"] * bool(by_number))
        + (f"；{len(unjudged)} 个用户日历史不足未判断" if unjudged else "") or "导出记录没有行数")
    with_cap = sum(1 for e in evs if e["kind"] == "export" and e.get("cap"))
    flags += ds04(evs, p)
    note("DS-04", bool(with_cap), f"{with_cap} 次导出记录了单次上限" if with_cap
         else "导出记录没有单次上限，无法判断")
    admin = kinds["deactivate"] + kinds["archive"]
    asked = sum(e.get("member") is not None for e in evs)
    flags += ds05(evs, p)
    note("DS-05", bool(admin or asked), "，".join(
        [f"停用账号 {kinds['deactivate']} 次，归档项目 {kinds['archive']} 次"] * bool(admin)
        + [f"{asked} 条操作与项目成员核对"] * bool(asked)) or "日志中没有停用账号或归档项目的记录")
    flags += ds06(evs, p)
    note("DS-06", bool(kinds["role_change"]), f"角色变更 {kinds['role_change']} 次"
         if kinds["role_change"] else "日志中没有角色变更记录")
    flags += ds07(evs, p)
    note("DS-07", bool(kinds["reveal"]), f"查看完整号码 {kinds['reveal']} 次" if kinds["reveal"]
         else "日志中没有查看完整号码的记录")
    own = kinds["emergency"] + kinds["own_access"] + kinds["recovery"]
    flags += ds08(evs, p)
    note("DS-08", bool(own), f"临时进入项目 {kinds['emergency']} 次，给自己授权 {kinds['own_access']} 次"
         f"，使用恢复密钥 {kinds['recovery']} 次" if own else
         "日志中没有临时进入项目、给自己授权或使用恢复密钥的记录")
    flags += ds09(evs, p)
    note("DS-09", bool(kinds["leak"]), f"登记外流 {kinds['leak']} 次" if kinds["leak"]
         else "日志中没有外流登记")
    flags += ds10(evs, p)
    others = len(evs) - kinds["export"] - kinds["login_failed"]
    note("DS-10", bool(kinds["export"] and others and p["first_export_days"]),
         "没有启用" if not p["first_export_days"] else "日志中没有导出记录" if not kinds["export"]
         else f"{len({e['user'] for e in evs if e['kind'] == 'export'})} 人有导出" if others
         else "日志中只有导出，看不出谁一直没有导出")
    flags.sort(key=lambda f: ({"High": 0, "Medium": 1, "Low": 2}[f["severity"]], f["at"]))
    return {"flags": flags, "coverage": cov, "events": len(evs),
            "period": (evs[0]["at"], evs[-1]["at"]) if evs else None}
