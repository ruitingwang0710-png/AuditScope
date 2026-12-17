"""
security.py - Data security service (V4.5)
==========================================
Reads the databases and logs and feeds the pure engines:

  inventory   every column of the engagement database (and the users table
              of the registry) sampled for personal and sensitive data
              (engines/sensitive_scan.py), with its level, legal basis and
              whether its protection meets the level (data/classification.json)
  events      the workspace's own access log, the simulated demo log
              (demo_security.py) or another system's log file (CSV / Excel)
              with its columns and event names mapped, as events for
              engines/behaviour.py (DS-01..DS-07)
  exports     detail data (journal lines, bank transactions) for export,
              masked, refused above the per-export row limit
"""
from __future__ import annotations

import io
import json
import os
import re
from functools import lru_cache
from zoneinfo import ZoneInfo

import pandas as pd

import protect
from engines import behaviour as B
from engines import sensitive_scan as S
from engines import tokens as T

HERE = os.path.dirname(os.path.abspath(__file__))
POLICY_PATH = os.path.join(HERE, "data", "classification.json")
SAMPLE = 5000
STATUS_ORDER = {"Failed": 0, "Warning": 1, "Passed": 2, "Not Applicable": 3}


@lru_cache(maxsize=1)
def policy() -> dict:
    with open(POLICY_PATH, encoding="utf-8") as f:
        return json.load(f)


# ----------------------------------------------------------------- inventory
def _example(t: str, v) -> str:
    s = str(v)
    if t == "person_name":
        return s[:1] + "*" * (len(s) - 1)
    if t == "email":
        user, _, dom = s.partition("@")
        return user[:1] + "***@" + dom
    if t == "uscc":
        return s
    return T.masked(s)


def _row(db_name, table, column, rows, sampled, t, level, status, protection, count,
         confidence, examples="", note="") -> dict:
    pol = policy()
    tp = pol["types"].get(t, {})
    lv = pol["levels"].get(level or "", {})
    return {"database": db_name, "table": table, "column": column, "rows": rows,
            "sampled": sampled, "type": t, "type_name": tp.get("name", t),
            "type_name_en": tp.get("name_en", t), "level": level,
            "level_name": lv.get("name", ""), "level_name_en": lv.get("name_en", ""),
            "confidence": confidence, "protection": protection, "status": status,
            "requirement": lv.get("requirement", ""), "requirement_en": lv.get("requirement_en", ""),
            "basis": tp.get("basis", ""), "matches": count, "examples": examples, "note": note}


def _known(c, db_name: str, table: str, column: str, spec: dict, n: int) -> dict:
    t = spec["type"]
    level = policy()["types"][t]["level"]
    if spec["check"] == "sealed" and table == "source_blobs":
        plain = c.execute(f"SELECT COUNT(*) FROM {table} WHERE substr({column}, 1, ?) <> ?",
                          (len(protect.MAGIC), protect.MAGIC)).fetchone()[0]
        prot = "encrypted" if not plain else ("plaintext" if plain == n else "partly encrypted")
        status = "Passed" if not plain else "Failed"
        note = f"{plain} 个文件未加密" if plain else "AES-256-GCM"
        return _row(db_name, table, column, n, n, t, level, status, prot, n, "high", note=note)
    if spec["check"] == "sealed":
        return _row(db_name, table, column, n, n, t, level, "Passed", "encrypted", n, "high",
                    note="AES-256-GCM，按令牌解密")
    return _row(db_name, table, column, n, n, t, level, "Passed", "hashed", n, "high",
                note="PBKDF2-SHA256 加盐哈希")


def scan_db(c, db_name: str = "engagement", tables: list[str] | None = None) -> list[dict]:
    known = policy()["known_columns"]
    out = []
    names = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND "
                                     "name NOT LIKE 'sqlite_%' ORDER BY name")]
    for table in names:
        if tables is not None and table not in tables:
            continue
        n = c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        if not n:
            continue
        for _cid, column, ctype, *_ in c.execute(f"PRAGMA table_info({table})").fetchall():
            key = f"{table}.{column}"
            if key in known:
                out.append(_known(c, db_name, table, column, known[key], n))
                continue
            if (ctype or "").upper() in ("INTEGER", "REAL", "BLOB"):
                continue
            vals = [r[0] for r in c.execute(
                f"SELECT DISTINCT {column} FROM {table} WHERE typeof({column})='text' AND "
                f"{column}<>'' LIMIT ?", (SAMPLE,))]
            if not vals:
                continue
            col = S.classify_column(column, vals, n)
            if not col["types"]:
                continue
            a = S.assess(col, policy())
            t = a["type"]
            info = col["types"][t]
            ex = ""
            if not col["free_text"]:
                hits = [v for v in vals if t in {x.removeprefix("token_") for x in
                                                 S.detect(v, col["hint"], False)}][:2]
                ex = "、".join(_example(t, v) for v in hits)
            others = [x for x in col["types"] if x != t]
            out.append(_row(db_name, table, column, n, col["sampled"], t, a["level"], a["status"],
                            col["protection"], info["count"], info["confidence"], ex,
                            ("另含：" + "、".join(policy()["types"].get(x, {}).get("name", x)
                                               for x in others)) if others else
                            ("摘要等自由文本中出现" if col["free_text"] else "")))
    return out


def inventory(c, registry_path: str | None = None) -> pd.DataFrame:
    rows = scan_db(c, "engagement")
    if registry_path and os.path.exists(registry_path):
        import sqlite3
        rc = sqlite3.connect(registry_path)
        try:
            rows += scan_db(rc, "registry", ["users"])
        finally:
            rc.close()
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    lv = {k: i for i, k in enumerate(policy()["levels"])}
    return df.sort_values(["status", "level", "table", "column"],
                          key=lambda s: s.map(STATUS_ORDER) if s.name == "status" else
                          (s.map(lv) if s.name == "level" else s)).reset_index(drop=True)


DECISIONS = {"keep": ("保留：审计需要", "Keep: needed for the audit"),
             "remediate": ("待整改：删除或脱敏", "To fix: delete or mask")}


def decisions(c) -> dict[str, dict]:
    rows = c.execute("SELECT item, decision, reason, decided_by, decided_at FROM "
                     "data_inventory_reviews").fetchall()
    return {r[0]: dict(zip(["item", "decision", "reason", "decided_by", "decided_at"], r))
            for r in rows}


def decide(c, item: str, decision: str, reason: str, by: str) -> None:
    """Keep personal data with the reason it is needed, or mark it to be fixed."""
    if decision not in DECISIONS:
        raise ValueError(f"Decision must be one of {list(DECISIONS)}")
    reason = (reason or "").strip()
    if len(reason) < 4:
        raise ValueError("请写明理由（至少 4 个字）")
    old = decisions(c).get(item)
    c.execute("INSERT OR REPLACE INTO data_inventory_reviews (item, decision, reason, decided_by, "
              "decided_at) VALUES (?,?,?,?,?)", (item, decision, reason, by, protect._now()))
    eid = c.execute("SELECT MIN(engagement_id) FROM engagements").fetchone()[0]
    c.execute("INSERT INTO review_logs (engagement_id, object_type, object_key, from_status, "
              "to_status, note, changed_by) VALUES (?,?,?,?,?,?,?)",
              (eid, "data_inventory", item, old["decision"] if old else None, decision,
               reason, by))
    c.commit()


def apply_decisions(df: pd.DataFrame, dec: dict[str, dict]) -> pd.DataFrame:
    """A kept L3 column passes with its reason; a column to fix stays open. L4 must be protected."""
    if df.empty:
        return df.assign(item=[], decision=[], reason=[])
    df = df.copy()
    df["item"] = df["table"] + "." + df["column"]
    df["decision"] = df["item"].map(lambda i: (dec.get(i) or {}).get("decision"))
    df["reason"] = df["item"].map(lambda i: (dec.get(i) or {}).get("reason"))
    keep = (df["status"] == "Warning") & (df["level"] != "L4") & (df["decision"] == "keep") \
        & (df["database"] == "engagement")
    df.loc[keep, "status"] = "Passed"
    return df


def inventory_summary(df: pd.DataFrame) -> dict:
    if df.empty:
        return {"columns": 0, "failed": 0, "warning": 0, "l4": 0, "l4_protected": 0}
    l4 = df[df["level"] == "L4"]
    return {"columns": len(df), "failed": int((df["status"] == "Failed").sum()),
            "warning": int((df["status"] == "Warning").sum()), "l4": len(l4),
            "l4_protected": int(l4["protection"].isin(["tokenised", "encrypted", "hashed"]).sum())}


# ----------------------------------------------------------------- events: live log
LIVE_KIND = {"sign-in": "login", "failed sign-in": "login_failed", "sign-out": "logout",
             "view": "view", "export": "export", "reveal": "reveal",
             "role changed": "role_change", "user deactivated": "deactivate",
             "user activated": "activate", "engagement archived": "archive",
             "engagement active": "unarchive"}


def live_events(log_rows: list[dict], tz: str = "Asia/Shanghai") -> list[dict]:
    """The registry's access log (UTC) as events in local time."""
    zone = ZoneInfo(tz)
    out = []
    for r in log_rows:
        at = pd.Timestamp(r["at"]).tz_localize("UTC").tz_convert(zone).tz_localize(None)
        kind = LIVE_KIND.get(r["event"], "other")
        e = {"at": at.to_pydatetime(), "user": r["username"], "kind": kind,
             "engagement": r.get("eng_key"), "rows": r.get("rows"), "cap": r.get("cap"),
             "object": r.get("object"), "ref": r.get("log_id"), "detail": r.get("detail"),
             "target": None, "role": None}
        d = r.get("detail") or ""
        if kind == "role_change":
            m = re.match(r"(\S+) -> (\S+)", d)
            if m:
                e["target"], e["role"] = m[1], m[2]
        elif kind in ("deactivate", "activate"):
            e["target"] = d.strip()
        elif kind in ("archive", "unarchive"):
            e["target"] = d.strip()
        out.append(e)
    return out


# ----------------------------------------------------------------- events: a log file
FIELDS = {   # field: (label, label_en, header pattern, required)
    "at": ("时间", "Time", r"^(时间|日期时间|操作时间|发生时间|time|timestamp|datetime|date ?time|at)$", True),
    "user": ("用户", "User", r"^(用户|用户名|账号|操作人|操作员|user|username|user ?name|account|operator)$", True),
    "kind": ("操作", "Event", r"^(操作|动作|事件|操作类型|event|action|activity|operation|type)$", True),
    "object": ("对象", "Object", r"^(对象|操作对象|文件|目标|object|target|file|resource)$", False),
    "engagement": ("项目", "Engagement", r"^(项目|项目编号|engagement|project)$", False),
    "rows": ("行数", "Rows", r"^(行数|条数|记录数|导出行数|rows|records|row ?count|count)$", False),
    "cap": ("单次上限", "Row limit", r"^(单次上限|上限|导出上限|cap|limit|row ?limit)$", False),
    "detail": ("说明", "Detail", r"^(说明|详情|备注|描述|detail|details|message|note|description)$", False),
}
EVENT_PATTERNS = [   # first match wins: the order matters
    ("login_failed", r"登录失败|认证失败|密码错误|fail|denied|invalid"),
    ("logout", r"退出|登出|注销|logout|log out|sign.?out"),
    ("login", r"登录|login|log in|sign.?in|logon"),
    ("export", r"导出|下载|export|download"),
    ("reveal", r"完整号码|明文|查看敏感|解密|reveal|unmask|decrypt"),
    ("role_change", r"角色|权限|role|privilege|grant"),
    ("deactivate", r"停用|禁用|离职|deactivat|disable|lock"),
    ("activate", r"启用|激活|activat|enable|unlock"),
    ("unarchive", r"取消归档|恢复项目|unarchiv|restore"),
    ("archive", r"归档|archiv"),
    ("view", r"查看|浏览|打开|访问|view|open|read|access"),
]
ROLE_WORDS = {"Admin": r"admin|管理员", "Reviewer": r"reviewer|复核", "Preparer": r"preparer|编制"}


def read_log_file(content: bytes, name: str) -> pd.DataFrame:
    ext = os.path.splitext(name)[1].lower()
    if ext in (".xlsx", ".xlsm", ".xls"):
        return pd.read_excel(io.BytesIO(content), dtype=str)
    for enc in ("utf-8-sig", "gb18030"):
        try:
            return pd.read_csv(io.BytesIO(content), dtype=str, encoding=enc)
        except UnicodeDecodeError:
            continue
    raise ValueError("无法识别文件编码（支持 UTF-8 和 GB18030）")


def suggest_columns(df: pd.DataFrame) -> dict[str, str | None]:
    out = {}
    for f, (_l, _e, pat, _req) in FIELDS.items():
        out[f] = next((col for col in df.columns
                       if re.match(pat, str(col).strip(), re.I)), None)
    return out


def event_kind(text) -> str:
    s = str(text or "")
    for kind, pat in EVENT_PATTERNS:
        if re.search(pat, s, re.I):
            return kind
    return "other"


def _num(v) -> int | None:
    try:
        x = float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None
    return int(x) if x == x else None


def file_events(df: pd.DataFrame, mapping: dict[str, str | None]) -> tuple[list[dict], dict]:
    """Rows as events; returns them with counts of rows skipped and of each event kind."""
    missing = [FIELDS[f][0] for f, v in FIELDS.items() if v[3] and not mapping.get(f)]
    if missing:
        raise ValueError("请指定以下列：" + "、".join(missing))
    col = {f: mapping.get(f) for f in FIELDS}
    at = pd.to_datetime(df[col["at"]], errors="coerce")
    out, bad = [], 0
    kinds: dict[str, int] = {}
    for i, r in df.reset_index(drop=True).iterrows():
        if pd.isna(at.iloc[i]) or not str(r[col["user"]] or "").strip():
            bad += 1
            continue

        def get(f):
            v = r[col[f]] if col[f] else None
            return None if v is None or (isinstance(v, float) and v != v) or str(v).strip() in (
                "", "nan") else str(v).strip()

        text = " ".join(x for x in (get("kind"), get("detail")) if x)
        kind = event_kind(get("kind")) if get("kind") else "other"
        if kind == "login" and re.search(EVENT_PATTERNS[0][1], text, re.I):
            kind = "login_failed"
        e = {"at": at.iloc[i].to_pydatetime(), "user": str(r[col["user"]]).strip(),
             "kind": kind, "object": get("object"), "engagement": get("engagement"),
             "rows": _num(get("rows")), "cap": _num(get("cap")), "detail": get("detail"),
             "ref": i + 2, "target": None, "role": None}
        if kind in ("role_change", "deactivate", "activate", "archive", "unarchive"):
            e["target"] = get("object")
        if kind == "role_change":
            e["role"] = next((r_ for r_, pat in ROLE_WORDS.items()
                              if re.search(pat, text, re.I)), None)
        kinds[kind] = kinds.get(kind, 0) + 1
        out.append(e)
    return out, {"skipped": bad, "kinds": kinds}


def demo_events() -> tuple[list[dict], dict]:
    import demo_security
    df = demo_security.frame()
    return file_events(df, suggest_columns(df))


# ----------------------------------------------------------------- rules
def run_rules(events: list[dict], source: str, settings: dict | None = None,
              known_users: set[str] | None = None) -> dict:
    """DS-01..DS-07; flag keys carry the source so reviews of the demo never mix with real ones."""
    params = dict((settings or {}).get("rule_params") or {})
    res = B.run(events, params, known_users)
    for f in res["flags"]:
        f["flag_key"] = f"{source}|{f['flag_key']}"
    return res


def flags_frame(res: dict, reviews: dict[str, dict]) -> pd.DataFrame:
    rows = []
    for f in res["flags"]:
        r = reviews.get(f["flag_key"], {})
        rows.append({**f, "status": r.get("status") or "Open", "rationale": r.get("rationale"),
                     "reviewed_by": r.get("reviewed_by"), "reviewed_at": r.get("reviewed_at")})
    return pd.DataFrame(rows)


# ----------------------------------------------------------------- controlled exports
DETAIL_SETS = {"journal": ("序时账明细", "Journal lines"),
               "bank": ("银行流水", "Bank transactions")}


def detail_frame(c, eid: int, dataset: str, entity_id: int | None = None,
                 start: str | None = None, end: str | None = None) -> pd.DataFrame:
    """Detail rows for export: current versions only; account and ID numbers masked."""
    if dataset == "journal":
        q = ("SELECT e.entity_name AS 公司, l.voucher_date AS 日期, l.voucher_no AS 凭证号, "
             "l.account_code AS 科目编码, l.account_name AS 科目名称, l.description AS 摘要, "
             "l.debit AS 借方, l.credit AS 贷方, l.counterparty AS 往来单位, "
             "l.preparer AS 制单人, l.reviewer AS 审核人 FROM journal_lines l "
             "JOIN journal_datasets d ON d.jds_id=l.jds_id AND d.is_current=1 "
             "LEFT JOIN legal_entities e ON e.entity_id=l.entity_id WHERE l.engagement_id=?")
        date = "l.voucher_date"
        ent = "l.entity_id"
        order = " ORDER BY l.entity_id, l.voucher_date, l.voucher_no, l.jline_id"
    elif dataset == "bank":
        q = ("SELECT e.entity_name AS 公司, t.txn_date AS 日期, t.account_number AS 本方账号, "
             "t.counterparty AS 对方名称, t.counterparty_account AS 对方账号, t.summary AS 摘要, "
             "t.inflow AS 收入, t.outflow AS 支出, t.balance AS 余额, t.serial AS 流水号 "
             "FROM bank_txns t JOIN bank_statements s ON s.statement_id=t.statement_id AND "
             "s.is_current=1 LEFT JOIN legal_entities e ON e.entity_id=t.entity_id "
             "WHERE t.engagement_id=?")
        date = "t.txn_date"
        ent = "t.entity_id"
        order = " ORDER BY t.entity_id, t.account_number, t.txn_date, t.seq"
    else:
        raise ValueError(f"Unknown dataset {dataset}")
    args: list = [eid]
    if entity_id:
        q += f" AND {ent}=?"
        args.append(int(entity_id))
    if start:
        q += f" AND {date}>=?"
        args.append(start)
    if end:
        q += f" AND {date}<=?"
        args.append(end)
    df = pd.read_sql(q + order, c, params=args)
    for colname in ("本方账号", "对方账号"):
        if colname in df:
            df[colname] = df[colname].map(lambda v: T.masked(v) if v else v)
    return df


def detail_export(df: pd.DataFrame, cap: int, sheet: str = "明细") -> bytes:
    if len(df) > cap:
        raise ValueError(f"共 {len(df):,} 行，超过单次导出上限 {cap:,} 行：请按公司或日期缩小范围")
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        df.to_excel(w, sheet_name=sheet[:31], index=False)
    return buf.getvalue()


def workbook_rows(content: bytes) -> int:
    """Data rows in an exported workbook (for the access log)."""
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(content), read_only=True)
    try:
        return sum(max((ws.max_row or 1) - 1, 0) for ws in wb.worksheets)
    finally:
        wb.close()


# ----------------------------------------------------------------- dashboard
def open_items(c, reg, settings: dict | None = None) -> list[dict]:
    """For reviewers: unprotected values, unexplained personal data, open prompts, a broken log."""
    items = []

    def item(priority, text, en):
        items.append({"priority": priority, "area": "数据安全", "area_en": "Data security",
                      "item": text, "item_en": en, "page": 15})

    plain = protect.plaintext_counts(c)
    if plain:
        n = sum(plain.values())
        item("High", f"{n} 个敏感值或原始文件未加密保护（{'、'.join(plain)}）",
             f"Sensitive values or files not protected: {n} ({', '.join(plain)})")
    v = reg.verify_log()
    if not v["ok"]:
        item("High", f"操作日志校验未通过：{len(v['problems'])} 处被改动或删除",
             f"Access log check failed: {len(v['problems'])} problem(s)")
    st_ = settings or reg.security_settings()
    res = run_rules(live_events(reg.access_log(limit=None), st_["timezone"]), "live", st_,
                    {u["username"] for u in reg.list_users()})
    rv = reg.security_reviews()
    open_ = [f for f in res["flags"] if (rv.get(f["flag_key"]) or {}).get("status", "Open")
             in ("Open", "Under review")]
    if open_:
        hi = sum(f["severity"] == "High" for f in open_)
        item("High" if hi else "Medium", f"{len(open_)} 条行为风险提示待复核（高 {hi} 条）",
             f"Behaviour prompts to review: {len(open_)} ({hi} high)")
    return items
