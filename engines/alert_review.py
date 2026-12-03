"""
engines/alert_review.py - Alert review & clearance workflow (V3)
================================================================
A red flag is the start of an audit conversation, not the end. Each alert
(identified by its stable alert_key) moves through:

    Open -> Under review -> Cleared      (explained; no further work)
                         -> Escalated    (needs follow-up / extended testing)
    any status -> Open                   (re-opened)

Rules:
  * Cleared and Escalated need a written rationale and a reviewer name;
  * every change is appended to a review log (who / when / from / to / note);
  * Cleared alerts no longer force items into the target sample; Escalated
    ones still do.
Reviews are keyed by alert_key, so they survive re-running detection.
Pure functions - no DB/UI dependencies.
"""
from __future__ import annotations

from typing import Any

OPEN, UNDER_REVIEW, CLEARED, ESCALATED = "Open", "Under review", "Cleared", "Escalated"
STATUSES = [OPEN, UNDER_REVIEW, CLEARED, ESCALATED]
NEEDS_RATIONALE = {CLEARED, ESCALATED}


def validate_review(current: str, new: str, note: str | None,
                    reviewer: str | None) -> None:
    """Raise ValueError if the status change is not allowed."""
    if new not in STATUSES:
        raise ValueError(f"Unknown status '{new}'")
    if new == current:
        raise ValueError(f"Alert is already '{current}'")
    if new in NEEDS_RATIONALE:
        if not (note or "").strip():
            raise ValueError(f"'{new}' needs a written rationale")
        if not (reviewer or "").strip():
            raise ValueError(f"'{new}' needs a reviewer name")


def merge_reviews(alerts: list[dict[str, Any]],
                  reviews: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Attach review_status / review_note / reviewed_by / reviewed_at to alerts."""
    out = []
    for a in alerts:
        r = reviews.get(a.get("alert_key"), {})
        row = dict(a)
        row["review_status"] = r.get("status") or OPEN
        row["review_note"] = r.get("note")
        row["reviewed_by"] = r.get("reviewed_by")
        row["reviewed_at"] = r.get("reviewed_at")
        out.append(row)
    return out


def alerts_for_sampling(alerts: list[dict[str, Any]],
                        reviews: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Alerts that should still drive sample selection (everything but Cleared)."""
    return [a for a in merge_reviews(alerts, reviews) if a["review_status"] != CLEARED]


def review_summary(alerts: list[dict[str, Any]],
                   reviews: dict[str, dict[str, Any]]) -> dict[str, int]:
    counts = {s: 0 for s in STATUSES}
    for a in merge_reviews(alerts, reviews):
        counts[a["review_status"]] += 1
    counts["Outstanding"] = counts[OPEN] + counts[UNDER_REVIEW]
    return counts
