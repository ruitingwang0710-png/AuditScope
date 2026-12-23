"""
agent_tools.py - What each agent may look at (V5.0)
===================================================
Every tool reads results the engines have already computed; none calculates
anything new and none writes. Two things keep it that way: `read_only()`
opens the engagement file in SQLite's read-only mode, so a write fails in the
database whatever a tool or a model asks for; and an agent is offered, and
allowed, only the tools of its own area (agents.py).

A tool returns rows, each with a `ref` (JE:12, BF:3 ...) that a finding has to
cite. Long lists are paged and say how many rows were left out - never cut in
the middle. Account and certificate numbers are shown by their last four.
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
from dataclasses import dataclass
from functools import lru_cache
from typing import Callable
from urllib.parse import quote

import bank
import consol
import db
import fieldwork
import intake
import planning
from engines import bank_checks, grounding

PAGE = 12                  # rows per call
MAX_CHARS = 5_000          # per result
_TOKEN = re.compile(r"\b(?:AC|ID|CD)-[0-9a-f]{12}-([0-9A-Z]{1,4})\b")
BAD = ("Failed", "Warning")
STATUS = {"Passed": "通过", "Failed": "未通过", "Warning": "警告",
          "Not Applicable": "不适用", "Insufficient Data": "数据不足"}
SEVERITY = {"High": "高", "Medium": "中", "Low": "低"}
INTAKE_X = ("X-01", "X-02", "X-03", "X-04", "X-05", "X-06")
CASH_X = ("B-", "X-11", "X-12")
CONSOL_X = ("X-07", "X-08", "X-09", "X-10")


def read_only(path: str) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{quote(path)}?mode=ro", uri=True)


# ----------------------------------------------------------------- helpers
def clean(v):
    """A value as the model sees it: no NaN, no full identifiers, short floats."""
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    if isinstance(v, str):
        return _TOKEN.sub(r"尾号\1", v)
    if isinstance(v, float):
        return round(v, 2)
    if hasattr(v, "item"):
        return clean(v.item())
    return v


def row(ref: str, **kw) -> dict:
    return {"ref": ref, **{k: x for k, x in ((k, clean(v)) for k, v in kw.items())
                           if x not in (None, "")}}


def _records(df) -> list[dict]:
    return df.astype(object).where(df.notna(), None).to_dict("records")


def _like(want, *have) -> bool:
    w = str(want or "").strip()
    return not w or any(w in str(h) or str(h) in w for h in have if h)


def entity_names(c, eid: int) -> list[str]:
    return [e["entity_name"] for e in intake.entities(c, eid)]


@lru_cache(maxsize=1)
def line_names() -> dict[str, str]:
    """Every account and statement line of the reference chart, with its statement line."""
    accounts, _, lines = intake.reference()
    return ({r["name"]: r["fs_line"] or r["name"] for r in accounts}
            | {r["line"]: r["line"] for r in lines}
            | {x: x for x in ("资产总计", "负债合计", "所有者权益合计", "利润总额", "净利润")})


def _short(c, eid: int) -> dict[str, str]:
    return {e["entity_name"]: e.get("short_name") or "" for e in intake.entities(c, eid)}


def _of(rows: list[dict], c, eid: int, company: str | None, key: str = "公司") -> list[dict]:
    if not company:
        return rows
    sh = _short(c, eid)
    return [r for r in rows if _like(company, r.get(key), sh.get(r.get(key) or ""))]


def _figure(check: str, status: str, value, cause: str | None) -> dict:
    """
    A check's figure under the name of what it is. Called just 金额, a difference of 18,000
    was reported by the agents as a balance of 18,000 (V5.3).
    """
    if check.startswith("X-10") and "差额" not in str(cause):
        return {"参考金额": value}                     # the size of what is missing
    if check.startswith("X-11") and status != "Failed":
        return {"金额": value}                         # of the entry without an invoice
    return {"差额": value}


def _checks(c, eid: int, keep: Callable[[str], bool], only_issues: bool) -> list[dict]:
    out = []
    for scope in ("cross", "journal"):
        df = (planning.cross_results(c, eid) if scope == "cross"
              else fieldwork.journal_results(c, eid))
        for r in _records(df) if len(df) else []:
            if keep(r["check_id"]) and (not only_issues or r["status"] in BAD):
                out.append(row(f"CHK:{r['result_id']}", 检查=f"{r['check_id']} {r['check_name']}",
                               结果=STATUS.get(r["status"], r["status"]), 公司=r["entity_name"],
                               项目=r["account_code"], 说明=r["cause"],
                               **_figure(r["check_id"], r["status"], r["difference"], r["cause"]),
                               客户解释=r["mgmt_explanation"], 跟进=r["follow_up_status"]))
    return _worst_first(out)


def _worst_first(rows: list[dict]) -> list[dict]:
    return sorted(rows, key=lambda r: (r["结果"] != "未通过", r["结果"] != "警告",
                                       -abs(grounding.amount(r) or 0)))


# ----------------------------------------------------------------- tools
def data_received(c, eid, **_):
    s = intake.intake_status(c, eid)
    m = s["mapping"]
    out = [row("INT:1", 内容="资料接收", 已收到="、".join(s["received"]),
               缺少的核心资料="、".join(s["missing_core"]) or "无", 公司数=s["entities"],
               有余额表的公司数=s["entities_with_tb"], 科目映射=f"{m['confirmed']}/{m['total']} 已确认")]
    out += [row(f"INT:{i}", 内容="数据版本变化的影响", 领域=x["area"], 公司=x.get("entity"),
                说明=x["impact"]) for i, x in enumerate(s["affected"], 2)]
    return out


def data_checks(c, eid, company=None, only_issues=True, **_):
    out = []
    df = intake.validation_table(c, eid)
    for r in _records(df) if len(df) else []:
        if not only_issues or r["status"] in BAD:
            out.append(row(f"VAL:{r['result_id']}", 检查=f"{r['check_id']} {r['check_name']}",
                           结果=STATUS.get(r["status"], r["status"]), 公司=r["entity_name"],
                           余额表=f"{r['tb_kind']} v{r['version_no']}", 项目=r["account_code"],
                           差额=r["difference"], 说明=r["cause"], 客户解释=r["mgmt_explanation"],
                           跟进=r["follow_up_status"]))
    out += _checks(c, eid, lambda k: k in INTAKE_X, only_issues)
    return _of(_worst_first(out), c, eid, company)


def analytics_items(c, eid, company=None, **_):
    saved = planning.get_setting(c, eid, "analytics_findings", {}) or {}
    done = {r["item_key"]: r for r in _records(planning.analytics_followups(c, eid))}
    out = [row(f"AN:{i}", 范围=x["scope"], 公司=x["scope"], 类型=x["kind"], 项目=x["item"],
               说明=x["detail"], 跟进=(done.get(x["item_key"]) or {}).get("status"))
           for i, x in enumerate(saved.get("items") or [], 1)]
    return _of(out, c, eid, company)


def risk_prompts(c, eid, company=None, **_):
    out = [row(f"RP:{i}", 公司=p["entity"], 提示=p["title"], 报表项目=p["fs_line"],
               认定="、".join(p["assertions"]), 说明=p["detail"], 依据=p["source"],
               舞弊相关="是" if p["fraud"] else None, 状态=p["state"])
           for i, p in enumerate(planning.risk_prompts(c, eid), 1)]
    return _of(out, c, eid, company)


def risk_register(c, eid, **_):
    return [row(f"RISK:{r['risk_no']}", 层次=r["level"], 风险=r["title"], 公司=r["entity_name"],
                报表项目=r["fs_line"], 固有风险=r["inherent_risk"],
                特别风险="是" if r["is_significant"] else "否", 应对=r["response"], 状态=r["status"])
            for r in _records(planning.risks(c, eid))]


def materiality(c, eid, **_):
    m = db.active_materiality(c, eid)
    if not m:
        return []
    return [row(f"MAT:{m['version_id']}", 集团整体重要性=m["pm"], 实际执行的重要性=m["te"],
                明显微小错报临界值=m["sad"], 基准=m.get("benchmark_type") or m.get("benchmark"))]


def group_scope(c, eid, **_):
    s = planning.scoping_overview(c, eid)
    return [row(f"SC:{r['component_id']}", 组成部分=r["component"], 说明=r["pointer_text"],
                决定=(r["decision"] or {}).get("work_type") or "尚未确定",
                需重新评估="；".join(map(str, r["reassess"])) or None) for r in s["rows"]]


def _raises_profit(c, eid: int) -> set[tuple]:
    """Vouchers of the period that credit income or expense lines more than they debit them."""
    lines = [r["line"] for r in intake.reference()[2] if r["statement"] == "IS"]
    return {tuple(r) for r in c.execute(
        "SELECT l.entity_id, l.voucher_key FROM journal_lines l JOIN journal_datasets d ON "
        "d.jds_id=l.jds_id AND d.is_current=1 WHERE l.engagement_id=? AND l.fs_line IN "
        f"({','.join('?' * len(lines))}) GROUP BY l.jds_id, l.entity_id, l.voucher_key "
        "HAVING SUM(COALESCE(l.credit, 0) - COALESCE(l.debit, 0)) > 0.01", (eid, *lines))}


def journal_summary(c, eid, company=None, **_):
    """Vouchers hit by several rules first: the engines list a voucher once per rule."""
    df = fieldwork.je_flags(c, eid)
    recs = _of([{**r, "公司": r["entity_name"]} for r in _records(df)] if len(df) else [],
               c, eid, company)
    by_v: dict[tuple, list[dict]] = {}
    for r in recs:
        by_v.setdefault((r["entity_id"], r["voucher_key"]), []).append(r)
    rank = {"High": 0, "Medium": 1, "Low": 2}
    revenue = {tuple(r) for r in c.execute(
        "SELECT DISTINCT l.entity_id, l.voucher_key FROM journal_lines l JOIN journal_datasets d "
        "ON d.jds_id=l.jds_id AND d.is_current=1 WHERE l.engagement_id=? AND "
        "l.fs_line='营业收入'", (eid,))}
    better = _raises_profit(c, eid)
    out = []
    for (ent, v), rs in by_v.items():
        rules = list(dict.fromkeys(f"{r['rule']} {r['rule_name']}" for r in rs))
        top = min(rs, key=lambda r: rank.get(r["severity"], 3))
        out.append((rank.get(top["severity"], 3), -len(rules), -abs(top["amount"] or 0),
                    row(f"JE:{top['flag_id']}", 凭证=v, 公司=top["entity_name"],
                        日期=top["voucher_date"], 命中规则="；".join(rules),
                        严重程度=SEVERITY.get(top["severity"]), 金额=top["amount"],
                        往来单位=top["counterparty"], 摘要=top["description"],
                        涉及收入="是" if (ent, v) in revenue else None,
                        增加利润="是" if (ent, v) in better else None,
                        说明="；".join(dict.fromkeys(r["message"] for r in rs))[:400],
                        处理状态=top["review_status"] or "待处理")))
    return [x[-1] for x in sorted(out, key=lambda x: x[:3])]


def voucher(c, eid, voucher_no=None, company=None, **_):
    m = re.match(r"\s*(\d{4}-\d{2})\s*(\D+?)\s*-?\s*(\d+)\s*$", str(voucher_no or ""))
    if not m:
        raise ValueError("请提供凭证号，例如 2026-12 记-6")
    key = f"{m[1]} {m[2]}-{int(m[3])}"
    import pandas as pd
    df = pd.read_sql("SELECT l.*, e.entity_name FROM journal_lines l JOIN journal_datasets d ON "
                     "d.jds_id=l.jds_id AND d.is_current=1 LEFT JOIN legal_entities e ON "
                     "e.entity_id=l.entity_id WHERE l.engagement_id=? AND l.voucher_key=? "
                     "ORDER BY l.entity_id, l.source_row", c, params=(eid, key))
    out = [row(f"JL:{r['jline_id']}", 凭证=r["voucher_key"], 公司=r["entity_name"],
               日期=r["voucher_date"], 科目=f"{r['account_code']} {r['account_name']}",
               摘要=r["description"], 借方=r["debit"] or None, 贷方=r["credit"] or None,
               往来单位=r["counterparty"], 制单=r["preparer"], 审核=r["reviewer"])
           for r in _records(df)]
    return _of(out, c, eid, company)


def journal_checks(c, eid, **_):
    return _checks(c, eid, lambda k: k.startswith("J-"), True)


def misstatements(c, eid, **_):
    return [row(f"MIS:{m['mis_no']}", 类型=m["type"], 公司=m["entity_name"], 说明=m["description"],
                对税前利润影响=(m["effects"] or {}).get("pl_before_tax"), 客户回应=m["mgmt_response"],
                更正情况=m["status"], 复核=m["review_status"])
            for m in fieldwork.misstatement_items(c, eid)]


def bank_flags(c, eid, company=None, **_):
    df = bank.flags(c, eid)
    out = [row(f"BF:{r['flag_id']}", 规则=f"{r['rule']} {r['rule_name']}", 公司=r["entity_name"],
               严重程度=SEVERITY.get(r["severity"]), 日期=r["txn_date"], 对方=r["counterparty"],
               银行摘要=r["summary"], 金额=r["amount"], 账面已记录="是" if r["booked"] else "否",
               说明=r["message"], 处理状态=r["review_status"] or "待处理")
           for r in (_records(df) if len(df) else [])]
    return _of(out, c, eid, company)


def cash_checks(c, eid, only_issues=True, **_):
    return _checks(c, eid, lambda k: k.startswith(CASH_X), only_issues)


def bank_transactions(c, eid, counterparty=None, date_from=None, date_to=None, **_):
    if not any((counterparty, date_from, date_to)):
        raise ValueError("请至少提供对方名称或日期范围")
    out = []
    for ent in bank.entities_with_statements(c, eid):
        name = intake.entity_name(c, ent)
        for t in bank.txns(c, eid, ent):
            d, party = t["date"] or "", t["counterparty"] or ""
            if (not counterparty or counterparty in party) and \
                    (not date_from or d >= date_from) and (not date_to or d <= date_to):
                out.append(row(f"BT:{t['txn_id']}", 公司=name, 日期=d, 账户=t["account_number"],
                               对方=party, 摘要=t["summary"], 流入=t["inflow"] or None,
                               流出=t["outflow"] or None))
    return out


def consolidation_checks(c, eid, only_issues=True, **_):
    return _checks(c, eid, lambda k: k in CONSOL_X, only_issues)


def intercompany_balances(c, eid, **_):
    return [row(f"IC:{i}", 公司甲=r.get("company_a"), 公司乙=r.get("company_b"),
                甲方记录=r.get("a_accounts"), 乙方记录=r.get("b_accounts"),
                差额=r.get("difference"))
            for i, r in enumerate(planning.ic_rows(c, eid), 1)]


@dataclass(frozen=True)
class Tool:
    name: str
    text: str
    fn: Callable
    params: tuple[tuple[str, str, str], ...] = ()      # (name, type, description)
    required: tuple[str, ...] = ()

    def schema(self) -> dict:
        props = {n: {"type": t, "description": d} for n, t, d in self.params}
        props["offset"] = {"type": "integer", "description": "从第几条开始（翻页用，默认 0）"}
        return {"type": "function", "function": {
            "name": self.name, "description": self.text,
            "parameters": {"type": "object", "properties": props,
                           "required": list(self.required)}}}


_CO = ("company", "string", "公司名称或简称；不填为全部公司")
_ISS = ("only_issues", "boolean", "true 只看未通过和警告（默认）")
TOOLS = {t.name: t for t in [
    Tool("data_received", "资料接收情况、科目映射进度，以及余额表版本变化影响了什么", data_received),
    Tool("data_checks", "余额表校验（TB-）和跨资料勾稽（X-01 至 X-06）的结果", data_checks, (_CO, _ISS)),
    Tool("journal_checks", "序时账完整性检查（J-）中未通过和警告的项目", journal_checks),
    Tool("analytics_items", "初步分析程序中需关注的变动", analytics_items, (_CO,)),
    Tool("risk_prompts", "系统根据数据给出的风险提示", risk_prompts, (_CO,)),
    Tool("risk_register", "已登记的重大错报风险", risk_register),
    Tool("materiality", "现行重要性水平", materiality),
    Tool("group_scope", "集团各组成部分的占比和审计范围决定", group_scope),
    Tool("journal_summary", "异常分录提示，按凭证合并，命中规则多、严重的在前", journal_summary, (_CO,)),
    Tool("voucher", "一张凭证的全部分录行", voucher,
         (("voucher_no", "string", "凭证号，例如 2026-12 记-6"), _CO), ("voucher_no",)),
    Tool("misstatements", "已记录的错报", misstatements),
    Tool("bank_flags", "资金流水提示（快进快出、个人往来、陌生对方）", bank_flags, (_CO,)),
    Tool("cash_checks", "流水完整性（B-）、发票核对（X-11）、银行与账面核对（X-12）的结果", cash_checks,
         (_ISS,)),
    Tool("bank_transactions", "按对方名称或日期查银行流水", bank_transactions,
         (("counterparty", "string", "对方名称（可只写一部分）"),
          ("date_from", "string", "开始日期 YYYY-MM-DD"), ("date_to", "string", "结束日期 YYYY-MM-DD"))),
    Tool("consolidation_checks", "合并底稿和抵销分录检查（X-07 至 X-10）的结果", consolidation_checks,
         (_ISS,)),
    Tool("intercompany_balances", "集团内部往来余额的双方记录", intercompany_balances),
]}


def arguments(tool: Tool, args: dict | None) -> dict:
    """The arguments of a call, checked against the tool's own list."""
    if args is None:
        raise ValueError("参数无法读取")
    types = {n: t for n, t, _ in tool.params}
    types["offset"] = "integer"
    out = {}
    for k, v in args.items():
        if k not in types:
            raise ValueError(f"没有参数 {k}；可用参数：{'、'.join(types)}")
        if v is None or v == "":
            continue
        if types[k] == "integer":
            try:
                v = max(0, int(v))
            except (TypeError, ValueError):
                raise ValueError(f"参数 {k} 应为整数") from None
        elif types[k] == "boolean":
            v = v if isinstance(v, bool) else str(v).strip().lower() not in ("false", "0", "否")
        else:
            v = str(v).strip()[:100]
        out[k] = v
    for k in tool.required:
        if k not in out:
            raise ValueError(f"缺少参数 {k}")
    return out


def call(c, eid: int, name: str, args: dict | None) -> tuple[str, list[dict]]:
    """(text for the model, the rows it was shown)."""
    tool = TOOLS[name]
    a = arguments(tool, args)
    offset = a.pop("offset", 0)
    rows = tool.fn(c, eid, **a)
    page, size = [], 0
    for r in rows[offset:offset + PAGE]:
        n = len(json.dumps(r, ensure_ascii=False))
        if page and size + n > MAX_CHARS:
            break
        page.append(r)
        size += n
    left = len(rows) - offset - len(page)
    head = {"总条数": len(rows), "本次显示": len(page)}
    if left > 0:
        head["未显示"] = f"还有 {left} 条，用 offset={offset + len(page)} 继续查看"
    return json.dumps({**head, "记录": page}, ensure_ascii=False), page


# ----------------------------------------------------------------- what is open, per area
DONE = ("已解决", "不需处理（附理由）")
# warnings about one voucher, invoice or payment. The others are about the file (units,
# formulas) or its translation. A payment that only reached the bank later is ordinary.
ONE_EVENT = ("J-02", "J-03", "X-11", "X-12")
TIMING = {bank_checks.KINDS[k] for k in ("outstanding_in", "outstanding_out", "unbooked_in",
                                         "unbooked_out", "balance")}


def pending(c, eid: int, area: str) -> list[dict]:
    """
    What a specialist should have an opinion on (V5.1): failed checks, flags of high and
    medium severity and risk prompts nobody has dealt with; since V5.5 also the warnings that
    name one voucher, invoice or payment: a sale without an invoice is only a warning, and
    was lost. Other warnings and movements in the analytics are many and mostly ordinary.
    """
    def failed(rows):
        return [r for r in rows if r.get("跟进") not in DONE and (r["结果"] == "未通过" or (
            r["结果"] == "警告" and r["检查"].startswith(ONE_EVENT) and r["ref"] not in timing))]

    def flagged(rows):
        return [r for r in rows if r.get("严重程度") in ("高", "中") and r["处理状态"] == "待处理"]
    cross = planning.cross_results(c, eid)
    timing = {f"CHK:{r['result_id']}" for r in (_records(cross) if len(cross) else [])
              if r["method"] in TIMING}
    return {"data": lambda: failed(data_checks(c, eid) + journal_checks(c, eid)),
            "risk": lambda: [r for r in risk_prompts(c, eid) if r.get("状态") == "待判断"],
            "journal": lambda: flagged(journal_summary(c, eid)),
            "cash": lambda: flagged(bank_flags(c, eid)) + failed(cash_checks(c, eid)),
            "consol": lambda: failed(consolidation_checks(c, eid))}[area]()


def open_counts(c, eid: int) -> dict[str, dict]:
    """Per specialist: how much there is to look at (the coordinator's input)."""
    def n(rows, key="跟进", done=DONE):
        return sum(1 for r in rows if r.get(key) not in done)
    je, bf = journal_summary(c, eid), bank_flags(c, eid)
    pending = ("待处理", None)
    cash = cash_checks(c, eid)
    got = consol.status(c, eid)
    return {
        "data": {"有数据": intake.intake_status(c, eid)["entities_with_tb"] > 0,
                 "待处理": n(data_checks(c, eid)) + n(journal_checks(c, eid))},
        "risk": {"有数据": bool(analytics_items(c, eid) or risk_prompts(c, eid)),
                 "待处理": sum(1 for r in risk_prompts(c, eid) if r.get("状态") == "待判断")
                 + n(analytics_items(c, eid), done=("无需进一步程序", "已关联风险", "已关闭"))},
        "journal": {"有数据": len(fieldwork.journal_datasets(c, eid)) > 0,
                    "待处理": sum(1 for r in je if r["处理状态"] in pending)},
        "cash": {"有数据": bool(bf or cash or bank.status(c, eid)["txns"]),
                 "待处理": sum(1 for r in bf if r["处理状态"] in pending) + n(cash)},
        "consol": {"有数据": any(v["imported"] for v in got.values()),
                   "待处理": n(consolidation_checks(c, eid))
                   + sum(1 for r in misstatements(c, eid) if r.get("复核") == "待复核")},
    }
