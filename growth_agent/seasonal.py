"""Local seasonal policy for proactive campaign planning."""

from __future__ import annotations

from dataclasses import dataclass
import json
from datetime import date
from pathlib import Path
import sqlite3
from typing import Any


@dataclass(frozen=True)
class SeasonalEvent:
    event_id: str
    name: str
    event_date: date
    minimum_lead_days: int
    maximum_lead_days: int
    relevant_services: tuple[str, ...]
    themes: tuple[str, ...]

    def planning_status(self, as_of_date: date) -> str:
        days = (self.event_date - as_of_date).days
        if days < 0:
            return "passed"
        if self.minimum_lead_days <= days <= self.maximum_lead_days:
            return "active"
        if days < self.minimum_lead_days:
            return "late"
        return "upcoming"


def new_year_demo(event_date: date) -> SeasonalEvent:
    """A deterministic demo event. Replace with a configured calendar in production."""
    return SeasonalEvent(
        event_id="new-year-demo",
        name="New Year",
        event_date=event_date,
        minimum_lead_days=14,
        maximum_lead_days=28,
        relevant_services=("Women's Haircut", "Hair Spa", "Makeup", "Manicure", "Pedicure"),
        themes=("priority_festive_slots", "festive_finishing_touch", "second_visit_activation"),
    )


def load_events(path: Path) -> list[SeasonalEvent]:
    """Read a local, owner-configured seasonal calendar; invalid entries are ignored."""
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return []
    events: list[SeasonalEvent] = []
    for item in payload.get("events", []):
        try:
            events.append(SeasonalEvent(
                event_id=str(item["event_id"]),
                name=str(item["name"]),
                event_date=date.fromisoformat(str(item["event_date"])),
                minimum_lead_days=int(item.get("minimum_lead_days", 14)),
                maximum_lead_days=int(item.get("maximum_lead_days", 28)),
                relevant_services=tuple(str(value) for value in item["relevant_services"]),
                themes=tuple(str(value) for value in item.get("themes", [])),
            ))
        except (KeyError, TypeError, ValueError):
            continue
    return events


def campaign_candidate(
    analysis: dict[str, Any], event: SeasonalEvent, as_of_date: date, *, rank: int
) -> dict[str, Any] | None:
    """Build a deterministic seasonal candidate from local behavioural profiles."""
    if event.planning_status(as_of_date) != "active":
        return None
    eligible_cohorts = ("Service-cycle due", "VIP regular", "Loyal regular", "One-time customer")
    profiles = [
        profile for profile in analysis.get("_all_candidates", [])
        if profile.get("favourite") in event.relevant_services
        and profile.get("cohort") in eligible_cohorts
    ]
    if not profiles:
        return None
    audience_keys = [str(profile["key"]) for profile in profiles]
    expected_value = round(sum(float(profile.get("aov") or 0) for profile in profiles) * 0.15)
    return {
        "cohort": f"Seasonal: {event.name}",
        "eligible_cohorts": list(eligible_cohorts),
        "service_family": event.name,
        "eligible_services": list(event.relevant_services),
        "offer_type": "seasonal",
        "objective": f"Capture {event.name} seasonal bookings",
        "audience_count": len(audience_keys),
        "expected_value": expected_value,
        "priority_score": expected_value + len(audience_keys) * 300,
        "principal_risk": "Protect premium appointment capacity in the final event week.",
        "audience_keys": audience_keys,
        "rank": rank,
        "seasonal_event": {
            "event_id": event.event_id,
            "name": event.name,
            "event_date": event.event_date.isoformat(),
            "days_until_event": (event.event_date - as_of_date).days,
            "themes": list(event.themes),
        },
    }


def campaign_candidate_for_snapshot(
    con: sqlite3.Connection,
    snapshot_id: int,
    event: SeasonalEvent,
    as_of_date: date,
    *,
    rank: int,
) -> dict[str, Any] | None:
    """Run the seasonal policy against local snapshot features.

    Customer keys remain local and are used only by the deterministic
    materializer. Callers must remove ``audience_keys`` before returning a
    candidate to a model.
    """
    profiles = [
        {
            "key": row["customer_key"],
            "aov": row["average_order_value"],
            "favourite": row["primary_service"],
            "cohort": row["cohort"],
        }
        for row in con.execute(
            """SELECT f.customer_key,f.average_order_value,f.primary_service,c.cohort
                 FROM customer_features f JOIN cohort_snapshots c
                   ON c.run_id=f.run_id AND c.customer_key=f.customer_key
                WHERE f.run_id=?""",
            (snapshot_id,),
        )
    ]
    return campaign_candidate({"_all_candidates": profiles}, event, as_of_date, rank=rank)
