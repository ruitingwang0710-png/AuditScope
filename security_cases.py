"""
security_cases.py - From a prompt to a closed case (V4.6)
=========================================================
A behaviour prompt (DS-01..DS-08, or a user-day the model found) is a
question; a case is the work of answering it:

  Open -> Under review      assigned to an owner with a deadline (working days
                            by severity, security_settings.case_sla_days)
       -> Cleared           false alarm, or unusual but explained
       -> Escalated         a confirmed problem with an action, who does it
                            and by when
       -> Closed            the action done, and checked by someone else

Separation of duties: the person a prompt is about can do none of these
steps, and whoever did the action cannot be the one who checks it.

Records live in the registry (security_reviews) with a snapshot of the
prompt, so a case outlives a change of the rule parameters. Every step is a
row in the signed access log with the case's key as its object: that is the
case's history. Times are UTC, as in the log; deadlines are local dates.
"""
from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

import registry
from engines import risk_ops as R
from engines import user_days as U

STATUSES = ["Open", "Under review", "Cleared", "Escalated", "Closed"]
MIN_REASON = 4
_FMT = "%Y-%m-%d %H:%M:%S"
_COLS = ["flag_key", "subject", "rule", "status", "rationale", "reviewed_by", "reviewed_at",
         *[n for n, _ in registry.CASE_COLUMNS]]
_TIMES = ("at", "until", "opened_at", "reviewed_at", "action_done_at", "verified_at")
_DATES = ("due", "action_due")


def _parse(row) -> dict:
    r = dict(zip(_COLS, row))
    for k in _TIMES:
        r[k] = dt.datetime.strptime(r[k], _FMT) if r[k] else None
    for k in _DATES:
        r[k] = dt.date.fromisoformat(r[k]) if r[k] else None
    r["user"] = r["subject"]
    return r


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None, microsecond=0)


def today(tz: str) -> dt.date:
    return dt.datetime.now(ZoneInfo(tz)).date()


def to_local(at: dt.datetime | None, tz: str) -> dt.datetime | None:
    if at is None:
        return None
    return at.replace(tzinfo=dt.timezone.utc).astimezone(ZoneInfo(tz)).replace(tzinfo=None)


# ----------------------------------------------------------------- reading
def records(reg, source: str | None = None) -> list[dict]:
    q = f"SELECT {', '.join(_COLS)} FROM security_reviews"
    with reg._con() as c:
        rows = [_parse(r) for r in c.execute(q + " ORDER BY flag_key").fetchall()]
    return [r for r in rows if source is None or r["flag_key"].startswith(source + "|")]


def _as_flag(r: dict) -> dict:
    """A record whose prompt no longer comes up (parameters changed) from its snapshot."""
    from engines import behaviour as B
    name = {**B.RULES, U.RULE: U.RULE_NAME}.get(r["rule"], (r["rule"], r["rule"], "Medium"))
    return {"flag_key": r["flag_key"], "rule": r["rule"], "rule_name": name[0],
            "rule_name_en": name[1], "severity": r["severity"] or "Medium", "user": r["user"],
            "at": r["at"], "until": r["until"], "events": r["events"], "refs": [],
            "message": r["message"] or "", "message_en": r["message_en"] or r["message"] or ""}


def localise(recs: list[dict], tz: str) -> list[dict]:
    """Records with the times of their steps in local time (the prompt's own already are)."""
    return [{**r, **{k: to_local(r[k], tz) for k in ("opened_at", "reviewed_at",
                                                    "action_done_at", "verified_at")}}
            for r in recs]


def views(flags: list[dict], recs: list[dict], today_: dt.date) -> list[dict]:
    """
    Every prompt with its case, and the cases whose prompt no longer comes up
    (current=False). recs: from localise(), so that all times are local.
    """
    match = dict(R.pair(flags, recs))
    out = []
    for i, f in enumerate(flags):
        r = recs[match[i]] if i in match else None
        shown = {**f, "flag_key": r["flag_key"]} if r else f      # keep the case's own key
        out.append({**R.view(shown, r, today_), "current": True, "filed": r is not None})
    used = set(match.values())
    out += [{**R.view(_as_flag(r), r, today_), "current": r["rule"] == U.RULE, "filed": True}
            for j, r in enumerate(recs) if j not in used]
    return out


def history(reg, flag_key: str) -> list[dict]:
    return list(reversed(reg.access_log(limit=None, obj=flag_key)))


# ----------------------------------------------------------------- opening
def _get(c, key: str) -> dict | None:
    row = c.execute(f"SELECT {', '.join(_COLS)} FROM security_reviews WHERE flag_key=?",
                    (key,)).fetchone()
    return _parse(row) if row else None


def _open(c, flag: dict, sla: dict, tz: str) -> None:
    """File a prompt as a case, or fill in the snapshot of a V4.5 review."""
    now = _now()
    due = R.add_working_days(to_local(now, tz).date(), int(sla[flag["severity"]]))
    snap = (flag["severity"], flag["message"], flag.get("message_en") or flag["message"],
            flag["at"].strftime(_FMT), (flag.get("until") or flag["at"]).strftime(_FMT),
            flag["events"])
    c.execute("INSERT INTO security_reviews (flag_key, subject, rule, status, severity, message, "
              "message_en, at, until, events, opened_at, due) VALUES (?,?,?,'Open',?,?,?,?,?,?,?,?) "
              "ON CONFLICT(flag_key) DO UPDATE SET severity=excluded.severity, "
              "message=excluded.message, message_en=excluded.message_en, at=excluded.at, "
              "until=excluded.until, events=excluded.events, "
              "opened_at=CASE WHEN status IN ('Open','Under review') THEN "
              "COALESCE(opened_at, excluded.opened_at) ELSE opened_at END, "
              "due=CASE WHEN status IN ('Open','Under review') THEN "
              "COALESCE(due, excluded.due) ELSE due END, "
              "decided_events=CASE WHEN status IN ('Open','Under review') THEN decided_events "
              "ELSE COALESCE(decided_events, excluded.events) END",
              (flag["flag_key"], flag["user"], flag["rule"], *snap, now.strftime(_FMT),
               due.isoformat()))


def sync(reg, flags: list[dict], source: str, settings: dict) -> int:
    """
    File the prompts not yet filed (the deadline runs from now) and refresh
    the snapshot of those that changed. Writes only when there is something
    to write. Returns the number of new cases.
    """
    recs = records(reg, source)
    match = dict(R.pair(flags, recs))
    new, changed = [], []
    for i, f in enumerate(flags):
        if i not in match:
            new.append(f)
            continue
        r = recs[match[i]]
        if r["events"] != f["events"] or r["message"] != f["message"]:
            changed.append({**f, "flag_key": r["flag_key"]})
    if not new and not changed:
        return 0
    tz, sla = settings["timezone"], settings["case_sla_days"]
    with reg.write() as c:
        fresh = [f for f in new if not _get(c, f["flag_key"])]    # another session may have filed it
        for f in fresh + changed:
            _open(c, f, sla, tz)
        for f in fresh:
            registry.append_log(c, "system", "case opened", f"{f['rule']} {f['user'] or ''} "
                                f"({f['severity']})", obj=f["flag_key"])
    return len(fresh)


# ----------------------------------------------------------------- steps
def _reason(text: str, what: str) -> str:
    text = (text or "").strip()
    if len(text) < MIN_REASON:
        raise ValueError(f"请写明{what}（至少 {MIN_REASON} 个字）")
    return text


def _reviewer(c, username: str, what: str) -> None:
    row = c.execute("SELECT role, active FROM users WHERE username=?", (username,)).fetchone()
    if not row or not row[1] or not registry.can(row[0], "review"):
        raise ValueError(f"{what}须为在用的复核人或管理员")


def _begin(c, flag: dict, by: str, settings: dict, allowed: tuple[str, ...]) -> dict:
    """The case as it stands now, filed if it was not; refuses the subject and wrong states."""
    if flag["user"] and by == flag["user"]:
        raise ValueError("不能处理关于自己的提示（职责分离）")
    r = _get(c, flag["flag_key"])
    if r is None:
        _open(c, flag, settings["case_sla_days"], settings["timezone"])
        r = _get(c, flag["flag_key"])
    if r["status"] not in allowed:
        raise ValueError(f"案件当前状态为 {r['status']}，不能执行这一步，请刷新页面")
    return r


def _set(c, key: str, **cols) -> None:
    sets = ", ".join(f"{k}=?" for k in cols)
    vals = [v.strftime(_FMT) if isinstance(v, dt.datetime) else
            v.isoformat() if isinstance(v, dt.date) else v for v in cols.values()]
    c.execute(f"UPDATE security_reviews SET {sets} WHERE flag_key=?", (*vals, key))


def _log(c, by: str, event: str, flag: dict, text: str) -> None:
    registry.append_log(c, by, event, f"{flag['rule']} {flag['user'] or ''}: {text}",
                        obj=flag["flag_key"])


def file(reg, flag: dict, by: str, settings: dict) -> None:
    """File one prompt by hand (a user-day the model found)."""
    with reg.write() as c:
        if _get(c, flag["flag_key"]):
            raise ValueError("这一天已经建案")
        _begin(c, flag, by, settings, R.ACTIVE)
        _log(c, by, "case opened", flag, flag["severity"])


def assign(reg, flag: dict, owner: str, due: dt.date, by: str, settings: dict) -> None:
    with reg.write() as c:
        _begin(c, flag, by, settings, R.ACTIVE)
        if flag["user"] and owner == flag["user"]:
            raise ValueError("不能分派给提示所涉及的本人（职责分离）")
        _reviewer(c, owner, "负责人")
        _set(c, flag["flag_key"], status="Under review", owner=owner, due=due, assigned_by=by)
        _log(c, by, "case assigned", flag, f"{owner}, due {due}")


def decide(reg, flag: dict, outcome: str, rationale: str, by: str, settings: dict,
           action: str = "", action_owner: str | None = None,
           action_due: dt.date | None = None) -> None:
    """Close as a false alarm or explained, or confirm the problem with an action to take."""
    if outcome not in R.OUTCOMES:
        raise ValueError(f"Outcome must be one of {list(R.OUTCOMES)}")
    rationale = _reason(rationale, "处置理由")
    with reg.write() as c:
        _begin(c, flag, by, settings, R.ACTIVE)
        cols = {"action": None, "action_owner": None, "action_due": None}
        if outcome == "confirmed":
            action = _reason(action, "整改措施")
            if not action_owner or not action_due:
                raise ValueError("确认问题时须指定整改负责人和期限")
            if flag["user"] and action_owner == flag["user"]:
                raise ValueError("整改负责人不能是提示所涉及的本人（职责分离）")
            _reviewer(c, action_owner, "整改负责人")
            cols = {"action": action, "action_owner": action_owner, "action_due": action_due}
        _set(c, flag["flag_key"], status="Escalated" if outcome == "confirmed" else "Cleared",
             outcome=outcome, rationale=rationale, reviewed_by=by, reviewed_at=_now(),
             decided_events=flag["events"], action_note=None, action_done_by=None,
             action_done_at=None, verified_by=None, verified_at=None, verify_note=None, **cols)
        _log(c, by, "case decided", flag, outcome + " - " + rationale
             + (f"; action: {action} ({action_owner}, due {action_due})" if cols["action"] else ""))


def complete_action(reg, flag: dict, note: str, by: str, settings: dict) -> None:
    note = _reason(note, "整改完成情况")
    with reg.write() as c:
        r = _begin(c, flag, by, settings, ("Escalated",))
        if not r["action"]:
            raise ValueError("这个案件没有登记整改措施，请重新打开后处置")
        _set(c, flag["flag_key"], action_note=note, action_done_by=by, action_done_at=_now())
        _log(c, by, "case action done", flag, note)


def verify_action(reg, flag: dict, accepted: bool, note: str, by: str, settings: dict) -> None:
    note = _reason(note, "验证情况")
    with reg.write() as c:
        r = _begin(c, flag, by, settings, ("Escalated",))
        if not r["action_done_at"]:
            raise ValueError("整改尚未完成，不能验证")
        if by == r["action_done_by"]:
            raise ValueError("整改完成人不能自己验证（职责分离）")
        if accepted:
            _set(c, flag["flag_key"], status="Closed", verified_by=by, verified_at=_now(),
                 verify_note=note)
        else:                                        # back to the action's owner
            _set(c, flag["flag_key"], verify_note=note, action_done_by=None, action_done_at=None)
        _log(c, by, "case closed" if accepted else "case action rejected", flag, note)


def reopen(reg, flag: dict, reason: str, by: str, settings: dict) -> None:
    """A wrong decision, or new activity after it; the deadline starts again."""
    reason = _reason(reason, "重新打开的理由")
    with reg.write() as c:
        _begin(c, flag, by, settings, ("Cleared", "Escalated", "Closed"))
        due = R.add_working_days(today(settings["timezone"]),
                                 int(settings["case_sla_days"][flag["severity"]]))
        _set(c, flag["flag_key"], status="Open", outcome=None, rationale=None, reviewed_by=None,
             reviewed_at=None, decided_events=None, opened_at=_now(), due=due, owner=None,
             assigned_by=None, action=None, action_owner=None, action_due=None, action_note=None,
             action_done_by=None, action_done_at=None, verified_by=None, verified_at=None,
             verify_note=None)
        _log(c, by, "case reopened", flag, reason)
