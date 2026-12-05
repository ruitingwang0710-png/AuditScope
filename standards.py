"""
standards.py - Standards Registry (default Jurisdiction Profile: CN)
====================================================================
Loads data/standards/cn_standards.json: every auditing / accounting standard
the system refers to, with its revision, effective date, status and the
system rules that relate to it, plus the rule catalogue (what each rule does
and which tests cover it). A rule may only cite a standard in this registry,
and an exposure draft or a standard not yet effective is never treated as
a current requirement. No Streamlit here.
"""
from __future__ import annotations

import json
import os
from functools import lru_cache

HERE = os.path.dirname(os.path.abspath(__file__))
REGISTRY_PATH = os.path.join(HERE, "data", "standards", "cn_standards.json")
EFFECTIVE, NOT_YET, EXPOSURE, SUPERSEDED = ("Effective", "Issued but Not Yet Effective",
                                           "Exposure Draft", "Superseded")
STATUS_ZH = {EFFECTIVE: "现行有效", NOT_YET: "已发布未生效", EXPOSURE: "征求意见稿",
             SUPERSEDED: "已被取代"}


@lru_cache(maxsize=1)
def load(path: str = REGISTRY_PATH) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def standards() -> list[dict]:
    return load()["standards"]


def rules() -> list[dict]:
    return load()["rules"]


def get(std_id: str) -> dict | None:
    return next((s for s in standards() if s["id"] == std_id), None)


def status_for(entry: dict, period_start: str | None = None,
               entity_type: str | None = None) -> str:
    """
    Status of a standard for a reporting period starting `period_start`
    (YYYY-MM-DD): an exposure draft stays a draft; a standard whose effective
    date (for this entity type, if phased) is after the period start is not
    yet effective for it, even if early adoption is allowed.
    """
    if entry["status"] in (EXPOSURE, SUPERSEDED):
        return entry["status"]
    eff = entry.get("effective_date")
    phased = entry.get("effective_by_entity") or {}
    if entity_type and phased:
        eff = next((d for k, d in phased.items() if entity_type in k or k in entity_type),
                   phased.get("其他执行企业会计准则的企业", eff))
    if not period_start:
        return entry["status"]
    return NOT_YET if eff and period_start < eff else EFFECTIVE


def rules_for(std_id: str) -> list[dict]:
    ids = set((get(std_id) or {}).get("rules") or [])
    return [r for r in rules() if r["id"] in ids]


def standards_for_rule(rule_id: str) -> list[dict]:
    return [s for s in standards() if rule_id in (s.get("rules") or [])]


def refs(rule_id: str) -> str:
    """'CSA-1301, CSA-1131' - effective standards a rule relates to."""
    return ", ".join(s["id"] for s in standards_for_rule(rule_id)
                     if s["status"] != EXPOSURE)
