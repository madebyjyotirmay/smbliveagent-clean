#!/usr/bin/env python3
"""Prepare historical Weeks 1-3 and stage Week 4 for the proactive demo."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import agent_runtime


SOURCE = APP_DIR / "demo-data" / "week-on-week-growth-story"
RUNTIME = SOURCE / "runtime"
HISTORICAL_SNAPSHOTS = (
    "week-01-normal",
    "week-02-risk",
    "week-03-pre-demo",
)
LIVE_SNAPSHOT = "week-04-demo-day"
SEASONAL_CALENDAR = {
    "events": [{
        "event_id": "new-year-2027",
        "name": "New Year",
        "event_date": "2027-01-01",
        "minimum_lead_days": 14,
        "maximum_lead_days": 28,
        "themes": [
            "priority_festive_slots",
            "festive_finishing_touch",
            "second_visit_activation",
        ],
        "relevant_services": [
            "Makeup",
            "Manicure",
            "Hair Spa",
            "Women's Haircut",
            "Pedicure",
        ],
    }],
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime', type=Path, default=RUNTIME,
                        help='New output directory; existing directories are never overwritten')
    runtime = parser.parse_args().runtime.resolve()
    if not SOURCE.exists():
        raise SystemExit("The committed Week 1-4 demo CSV fixtures are missing.")
    if runtime.exists():
        raise SystemExit(f"Refusing to overwrite prepared demo runtime: {runtime}")
    runtime.mkdir(parents=True)
    (runtime/'demo-runtime.json').write_text(json.dumps({'fixture':'week-on-week-growth-story','version':1})+'\n')
    (runtime / "seasonal_calendar.json").write_text(
        json.dumps(SEASONAL_CALENDAR, indent=2) + "\n", encoding="utf-8"
    )

    original_data, original_db = agent_runtime.DATA_DIR, agent_runtime.DB_PATH
    run_summaries: list[dict[str, object]] = []
    try:
        agent_runtime.DATA_DIR = runtime
        agent_runtime.DB_PATH = runtime / "salon_growth.sqlite3"
        for name in HISTORICAL_SNAPSHOTS:
            directory = SOURCE / name
            result = agent_runtime.run_agent(
                (directory / "customers.csv").read_text(encoding="utf-8"),
                (directory / "appointments.csv").read_text(encoding="utf-8"),
                trigger="scheduled-bootstrap",
                materialize_campaigns=False,
            )
            weekly = result["weekly_snapshot"]
            run_summaries.append({
                "snapshot": name,
                "run_id": result["run_id"],
                "new_customers": weekly["new_customers"],
                "became_at_risk": weekly["relapsed_customers"],
                "reactivated": weekly["reactivated_customers"],
                "campaigns": len(result["campaigns"]),
            })

        inbox = runtime / "inbox"
        inbox.mkdir()
        live = SOURCE / LIVE_SNAPSHOT
        shutil.copyfile(live / "customers.csv", inbox / "customers.csv")
        shutil.copyfile(live / "appointments.csv", inbox / "appointments.csv")
    finally:
        agent_runtime.DATA_DIR, agent_runtime.DB_PATH = original_data, original_db

    print(f"Prepared historical database: {runtime / 'salon_growth.sqlite3'}")
    print(f"Staged unprocessed live snapshot: {runtime / 'inbox'}")
    print(json.dumps(run_summaries, indent=2))


if __name__ == "__main__":
    main()
