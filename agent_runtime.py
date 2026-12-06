"""The local autonomous loop for the Salon Growth Agent.

Run directly on a cadence, or invoke from the UI after new CSV exports arrive.
SQLite is the agent's durable memory. The opt-in growth_agent package adds a
Gemini-led, policy-bounded planning loop over completed analytical runs.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import sqlite3
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

APP_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("SMB_LIVE_DATA_DIR", APP_DIR / "data-live"))
DB_PATH = DATA_DIR / "salon_growth.sqlite3"
POLICY_VERSION = "2026-08-28.1"
CAMPAIGN_STALE_DAYS = 7
GROWTH_PULSE_EVENT_TYPES = (
    "baseline_observed",
    "cohort_movement",
    "cohort_stable",
    "portfolio_ranked",
    "campaign_prepared",
    "run_completed",
)
GROWTH_PULSE_STAGE_ORDER = {
    "baseline_observed": 10,
    "cohort_movement": 10,
    "cohort_stable": 10,
    "portfolio_ranked": 20,
    "campaign_prepared": 30,
    "run_completed": 40,
}

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS agent_runs (
  id INTEGER PRIMARY KEY, started_at TEXT NOT NULL, completed_at TEXT,
  status TEXT NOT NULL, customer_source_hash TEXT NOT NULL,
  appointment_source_hash TEXT NOT NULL, policy_version TEXT NOT NULL DEFAULT 'legacy',
  trigger TEXT NOT NULL DEFAULT 'manual', summary_json TEXT, error TEXT
);
CREATE TABLE IF NOT EXISTS customers (
  customer_key TEXT PRIMARY KEY, name TEXT, phone TEXT, email TEXT,
  last_seen_run_id INTEGER NOT NULL REFERENCES agent_runs(id)
);
CREATE TABLE IF NOT EXISTS appointments (
  source_hash TEXT PRIMARY KEY, customer_key TEXT NOT NULL,
  visit_date TEXT NOT NULL, service TEXT NOT NULL, amount REAL NOT NULL,
  first_seen_run_id INTEGER NOT NULL REFERENCES agent_runs(id)
);
CREATE TABLE IF NOT EXISTS customer_features (
  run_id INTEGER NOT NULL REFERENCES agent_runs(id), customer_key TEXT NOT NULL,
  visits INTEGER NOT NULL, lifetime_revenue REAL NOT NULL, average_order_value REAL NOT NULL,
  last_visit TEXT NOT NULL, days_since_last_visit INTEGER NOT NULL,
  service_cycle_days INTEGER NOT NULL, primary_service TEXT NOT NULL,
  PRIMARY KEY (run_id, customer_key)
);
CREATE TABLE IF NOT EXISTS cohort_snapshots (
  run_id INTEGER NOT NULL REFERENCES agent_runs(id), customer_key TEXT NOT NULL,
  cohort TEXT NOT NULL, action TEXT NOT NULL, offer_type TEXT NOT NULL,
  PRIMARY KEY (run_id, customer_key)
);
CREATE TABLE IF NOT EXISTS campaigns (
  id INTEGER PRIMARY KEY, run_id INTEGER NOT NULL REFERENCES agent_runs(id),
  status TEXT NOT NULL DEFAULT 'awaiting_approval', cohort TEXT NOT NULL,
  objective TEXT NOT NULL, offer TEXT NOT NULL, channel TEXT NOT NULL,
  message TEXT NOT NULL, source TEXT NOT NULL, created_at TEXT NOT NULL,
  fingerprint TEXT, service_family TEXT, audience_count INTEGER,
  original_message TEXT, owner_decision TEXT, owner_note TEXT,
  decided_at TEXT, updated_at TEXT, opportunity_id INTEGER,
  offer_id TEXT, expiry_days INTEGER, fixed_discount_pct REAL,
  expected_value REAL, priority_score REAL, success_metric TEXT,
  principal_risk TEXT, eligible_count INTEGER, suppressed_count INTEGER,
  delivery_readiness TEXT, suppression_summary_json TEXT, stale_after TEXT
);
CREATE TABLE IF NOT EXISTS weekly_snapshots (
  id INTEGER PRIMARY KEY, run_id INTEGER NOT NULL UNIQUE REFERENCES agent_runs(id),
  previous_run_id INTEGER REFERENCES agent_runs(id), baseline INTEGER NOT NULL DEFAULT 0,
  period_start TEXT, period_end TEXT, appointment_count INTEGER NOT NULL DEFAULT 0,
  customers_visited INTEGER NOT NULL DEFAULT 0, new_customers INTEGER NOT NULL DEFAULT 0,
  relapsed_customers INTEGER NOT NULL DEFAULT 0, reactivated_customers INTEGER NOT NULL DEFAULT 0,
  revenue REAL NOT NULL DEFAULT 0, revenue_change_pct REAL,
  metrics_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS opportunities (
  id INTEGER PRIMARY KEY, run_id INTEGER NOT NULL REFERENCES agent_runs(id),
  rank INTEGER, selected INTEGER NOT NULL DEFAULT 0, cohort TEXT NOT NULL,
  service_family TEXT NOT NULL, offer_type TEXT NOT NULL, objective TEXT NOT NULL,
  audience_count INTEGER NOT NULL, expected_value REAL NOT NULL,
  priority_score REAL NOT NULL, urgency REAL NOT NULL, confidence TEXT NOT NULL,
  rationale TEXT NOT NULL, principal_risk TEXT NOT NULL,
  UNIQUE(run_id, cohort, service_family, offer_type)
);
CREATE TABLE IF NOT EXISTS run_campaigns (
  run_id INTEGER NOT NULL REFERENCES agent_runs(id),
  campaign_id INTEGER NOT NULL REFERENCES campaigns(id), rank INTEGER NOT NULL,
  PRIMARY KEY (run_id, campaign_id), UNIQUE(run_id, rank)
);
CREATE TABLE IF NOT EXISTS campaign_recipients (
  campaign_id INTEGER NOT NULL REFERENCES campaigns(id), customer_key TEXT NOT NULL,
  eligibility_reason TEXT NOT NULL, delivery_state TEXT NOT NULL,
  suppression_reason TEXT, PRIMARY KEY (campaign_id, customer_key)
);
CREATE TABLE IF NOT EXISTS agent_events (
  id INTEGER PRIMARY KEY, run_id INTEGER REFERENCES agent_runs(id),
  campaign_id INTEGER REFERENCES campaigns(id), event_type TEXT NOT NULL,
  severity TEXT NOT NULL, title TEXT NOT NULL, detail TEXT NOT NULL,
  metadata_json TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS telegram_updates (
  update_id INTEGER PRIMARY KEY, processed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS owner_confirmations (
  token TEXT PRIMARY KEY, campaign_id INTEGER NOT NULL REFERENCES campaigns(id),
  action TEXT NOT NULL, campaign_updated_at TEXT, expires_at TEXT NOT NULL,
  used_at TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS owner_conversation_turns (
  id INTEGER PRIMARY KEY, chat_id INTEGER NOT NULL, role TEXT NOT NULL,
  text TEXT NOT NULL, campaign_id INTEGER REFERENCES campaigns(id), created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS campaign_change_proposals (
  token TEXT PRIMARY KEY, campaign_id INTEGER NOT NULL REFERENCES campaigns(id),
  instruction TEXT NOT NULL, before_json TEXT NOT NULL, after_json TEXT NOT NULL,
  campaign_updated_at TEXT, expires_at TEXT NOT NULL, applied_at TEXT, created_at TEXT NOT NULL
);
CREATE VIEW IF NOT EXISTS v_latest_features AS
SELECT f.* FROM customer_features f
WHERE f.run_id = (SELECT MAX(id) FROM agent_runs WHERE status = 'completed');
CREATE VIEW IF NOT EXISTS v_latest_cohorts AS
SELECT c.* FROM cohort_snapshots c
WHERE c.run_id = (SELECT MAX(id) FROM agent_runs WHERE status = 'completed');
CREATE VIEW IF NOT EXISTS v_approval_queue AS
SELECT id, run_id, cohort, objective, offer, channel, message, source, created_at
FROM campaigns WHERE status = 'awaiting_approval' ORDER BY id DESC;
"""

COHORT_SQL = """
WITH ranked_features AS (
  SELECT f.*,
         NTILE(5) OVER (ORDER BY lifetime_revenue DESC) AS spend_quintile
  FROM customer_features AS f
  WHERE f.run_id = :run_id
)
INSERT INTO cohort_snapshots (run_id, customer_key, cohort, action, offer_type)
SELECT
  :run_id,
  customer_key,
  CASE
    WHEN visits = 1 AND days_since_last_visit >= 14 THEN 'One-time customer'
    WHEN days_since_last_visit >= service_cycle_days * 1.35 THEN 'At risk'
    WHEN days_since_last_visit >= service_cycle_days * 0.85 THEN 'Service-cycle due'
    WHEN spend_quintile = 1 AND visits >= 3 THEN 'VIP regular'
    WHEN visits >= 4 THEN 'Loyal regular'
    ELSE 'Growing customer'
  END,
  CASE
    WHEN visits = 1 AND days_since_last_visit >= 14 THEN 'Invite a second visit'
    WHEN days_since_last_visit >= service_cycle_days * 1.35 THEN 'Win back a lapsed regular'
    WHEN days_since_last_visit >= service_cycle_days * 0.85 THEN 'Prompt a timely rebooking'
    WHEN spend_quintile = 1 AND visits >= 3 THEN 'Protect their routine with a premium pack'
    WHEN visits >= 4 THEN 'Offer a prepaid same-service pack'
    ELSE 'Suggest a complementary service'
  END,
  CASE
    WHEN visits = 1 AND days_since_last_visit >= 14 THEN 'second_visit'
    WHEN days_since_last_visit >= service_cycle_days * 1.35 THEN 'win_back'
    WHEN days_since_last_visit >= service_cycle_days * 0.85 THEN 'rebooking'
    WHEN spend_quintile = 1 AND visits >= 3 THEN 'membership'
    WHEN visits >= 4 THEN 'service_pack'
    ELSE 'cross_sell'
  END
FROM ranked_features;
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def digest(*parts: str) -> str:
    return hashlib.sha256("|".join(parts).encode()).hexdigest()


def connect() -> sqlite3.Connection:
    from growth_agent.repositories import PLANNING_SCHEMA

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    con.executescript(PLANNING_SCHEMA)
    migrate(con)
    from live_agent.events import install
    install(con)
    con.commit()
    return con


def migrate(con: sqlite3.Connection) -> None:
    """Apply small, backwards-compatible migrations to prototype databases."""
    run_columns = {row["name"] for row in con.execute("PRAGMA table_info(agent_runs)")}
    if "policy_version" not in run_columns:
        con.execute("ALTER TABLE agent_runs ADD COLUMN policy_version TEXT NOT NULL DEFAULT 'legacy'")
    if "trigger" not in run_columns:
        con.execute("ALTER TABLE agent_runs ADD COLUMN trigger TEXT NOT NULL DEFAULT 'manual'")
    columns = {row["name"] for row in con.execute("PRAGMA table_info(campaigns)")}
    additions = {
        "version": "INTEGER NOT NULL DEFAULT 1",
        "fingerprint": "TEXT",
        "service_family": "TEXT",
        "audience_count": "INTEGER",
        "original_message": "TEXT",
        "owner_decision": "TEXT",
        "owner_note": "TEXT",
        "decided_at": "TEXT",
        "updated_at": "TEXT",
        "opportunity_id": "INTEGER",
        "offer_id": "TEXT",
        "expiry_days": "INTEGER",
        "fixed_discount_pct": "REAL",
        "expected_value": "REAL",
        "priority_score": "REAL",
        "success_metric": "TEXT",
        "principal_risk": "TEXT",
        "eligible_count": "INTEGER",
        "suppressed_count": "INTEGER",
        "delivery_readiness": "TEXT",
        "suppression_summary_json": "TEXT",
        "stale_after": "TEXT",
        "draft_created_at": "TEXT",
        "send_authorized_at": "TEXT",
    }
    for name, definition in additions.items():
        if name not in columns:
            con.execute(f"ALTER TABLE campaigns ADD COLUMN {name} {definition}")
    # Reads must not take a schema write lock while analysis is in flight.
    index_sql = """CREATE UNIQUE INDEX ux_campaign_active_fingerprint
           ON campaigns(fingerprint)
           WHERE fingerprint IS NOT NULL AND status IN ('suggested','awaiting_approval')"""
    existing = con.execute("SELECT sql FROM sqlite_master WHERE type='index' AND name='ux_campaign_active_fingerprint'").fetchone()
    normalize = lambda sql: ''.join(sql.lower().split()).replace('ifnotexists', '')
    if not existing or normalize(existing[0]) != normalize(index_sql):
        con.execute("DROP INDEX IF EXISTS ux_campaign_active_fingerprint")
        con.execute(index_sql)



def persist_raw_data(con: sqlite3.Connection, run_id: int, customers_csv: str, appointments_csv: str) -> None:
    # Import helpers here to keep this runner usable as a standalone command.
    from planning_files.server import identity, parse_amount, parse_csv, parse_date, value

    for row in parse_csv(customers_csv, "customers"):
        key = identity(row)
        if not key:
            continue
        con.execute(
            """INSERT INTO customers(customer_key,name,phone,email,last_seen_run_id) VALUES(?,?,?,?,?)
               ON CONFLICT(customer_key) DO UPDATE SET name=excluded.name, phone=excluded.phone,
               email=excluded.email, last_seen_run_id=excluded.last_seen_run_id""",
            (key, value(row, "name"), value(row, "phone"), value(row, "email"), run_id),
        )
    for row in parse_csv(appointments_csv, "appointments"):
        key, date = identity(row), parse_date(value(row, "date"))
        if not key or not date:
            continue
        service, amount = value(row, "service") or "Uncategorised service", parse_amount(value(row, "amount"))
        transaction_id = value(row, "transaction_id")
        con.execute(
            "INSERT OR IGNORE INTO appointments(source_hash,customer_key,visit_date,service,amount,first_seen_run_id) VALUES(?,?,?,?,?,?)",
            (digest(transaction_id or key, key, date.isoformat(), service, str(amount)), key, date.isoformat(), service, amount, run_id),
        )


def persist_decisions(con: sqlite3.Connection, run_id: int, analysis: dict[str, Any]) -> None:
    # Keep the local-only profile set available until campaign eligibility has
    # been evaluated later in the same transaction.
    for profile in analysis.get("_all_candidates", []):
        con.execute(
            """INSERT INTO customer_features(run_id,customer_key,visits,lifetime_revenue,average_order_value,last_visit,days_since_last_visit,service_cycle_days,primary_service)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            (run_id, profile["key"], profile["visits"], profile["total"], profile["aov"], profile["last"], profile["days_since"], profile["cycle"], profile["favourite"]),
        )
    con.execute(COHORT_SQL, {"run_id": run_id})


def record_event(
    con: sqlite3.Connection,
    event_type: str,
    severity: str,
    title: str,
    detail: str,
    *,
    run_id: int | None = None,
    campaign_id: int | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    con.execute(
        """INSERT INTO agent_events(
               run_id,campaign_id,event_type,severity,title,detail,metadata_json,created_at
           ) VALUES(?,?,?,?,?,?,?,?)""",
        (run_id, campaign_id, event_type, severity, title, detail, json.dumps(metadata or {}), now()),
    )


def persist_opportunities(con: sqlite3.Connection, run_id: int, analysis: dict[str, Any]) -> dict[int, int]:
    selected_ids: dict[int, int] = {}
    for opportunity in analysis.get("opportunities", []):
        opportunity_id = con.execute(
            """INSERT INTO opportunities(
                   run_id,rank,selected,cohort,service_family,offer_type,objective,
                   audience_count,expected_value,priority_score,urgency,confidence,
                   rationale,principal_risk
               ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                run_id, opportunity.get("rank"), int(opportunity["selected"]),
                opportunity["cohort"], opportunity["service_family"], opportunity["offer_type"],
                opportunity["objective"], opportunity["audience_count"], opportunity["expected_value"],
                opportunity["priority_score"], opportunity["urgency"], opportunity["confidence"],
                opportunity["rationale"], opportunity["principal_risk"],
            ),
        ).lastrowid
        if opportunity["selected"]:
            selected_ids[int(opportunity["rank"])] = opportunity_id
    return selected_ids


def cohort_change_summary(con: sqlite3.Connection, run_id: int, previous_run_id: int | None) -> dict[str, Any]:
    current_counts = {
        row["cohort"]: row["count"]
        for row in con.execute(
            "SELECT cohort,COUNT(*) AS count FROM cohort_snapshots WHERE run_id=? GROUP BY cohort",
            (run_id,),
        )
    }
    if previous_run_id is None:
        return {
            "baseline": True,
            "previous_run_id": None,
            "entered": sum(current_counts.values()),
            "moved": 0,
            "cohort_deltas": current_counts,
            "transitions": [],
        }
    previous_counts = {
        row["cohort"]: row["count"]
        for row in con.execute(
            "SELECT cohort,COUNT(*) AS count FROM cohort_snapshots WHERE run_id=? GROUP BY cohort",
            (previous_run_id,),
        )
    }
    transitions = [
        dict(row)
        for row in con.execute(
            """SELECT previous.cohort AS from_cohort,current.cohort AS to_cohort,COUNT(*) AS count
               FROM cohort_snapshots current
               JOIN cohort_snapshots previous ON previous.customer_key=current.customer_key
               WHERE current.run_id=? AND previous.run_id=? AND current.cohort<>previous.cohort
               GROUP BY previous.cohort,current.cohort ORDER BY count DESC LIMIT 8""",
            (run_id, previous_run_id),
        )
    ]
    entered = con.execute(
        """SELECT COUNT(*) FROM cohort_snapshots current
           LEFT JOIN cohort_snapshots previous
             ON previous.run_id=? AND previous.customer_key=current.customer_key
           WHERE current.run_id=? AND previous.customer_key IS NULL""",
        (previous_run_id, run_id),
    ).fetchone()[0]
    cohort_names = set(current_counts) | set(previous_counts)
    return {
        "baseline": False,
        "previous_run_id": previous_run_id,
        "entered": entered,
        "moved": sum(item["count"] for item in transitions),
        "cohort_deltas": {
            cohort: current_counts.get(cohort, 0) - previous_counts.get(cohort, 0)
            for cohort in sorted(cohort_names)
        },
        "transitions": transitions,
    }


def persist_weekly_snapshot(
    con: sqlite3.Connection,
    run_id: int,
    previous_run_id: int | None,
    changes: dict[str, Any],
) -> dict[str, Any]:
    """Persist facts that appeared since the previous complete CRM snapshot.

    Appointments are incremental by first observation, while relapse/reactivation
    are cohort transitions between the two snapshots. The first import is marked
    as a baseline because it may contain historical appointments.
    """
    appointment_row = con.execute(
        """SELECT MIN(visit_date) AS period_start,MAX(visit_date) AS period_end,
                  COUNT(*) AS appointment_count,COUNT(DISTINCT customer_key) AS customers_visited,
                  COALESCE(SUM(amount),0) AS revenue
           FROM appointments WHERE first_seen_run_id=?""",
        (run_id,),
    ).fetchone()
    relapsed = 0
    reactivated = 0
    if previous_run_id is not None:
        relapsed = con.execute(
            """SELECT COUNT(*) FROM cohort_snapshots current
               JOIN cohort_snapshots previous ON previous.customer_key=current.customer_key
               WHERE current.run_id=? AND previous.run_id=?
                 AND previous.cohort<>'At risk' AND current.cohort='At risk'""",
            (run_id, previous_run_id),
        ).fetchone()[0]
        reactivated = con.execute(
            """SELECT COUNT(DISTINCT current.customer_key) FROM cohort_snapshots current
               JOIN cohort_snapshots previous ON previous.customer_key=current.customer_key
               JOIN appointments a ON a.customer_key=current.customer_key AND a.first_seen_run_id=?
               WHERE current.run_id=? AND previous.run_id=?
                 AND previous.cohort='At risk' AND current.cohort<>'At risk'""",
            (run_id, run_id, previous_run_id),
        ).fetchone()[0]
    previous_week = con.execute(
        "SELECT revenue FROM weekly_snapshots WHERE baseline=0 ORDER BY id DESC LIMIT 1"
    ).fetchone()
    revenue = float(appointment_row["revenue"] or 0)
    previous_revenue = float(previous_week["revenue"] or 0) if previous_week else 0
    revenue_change_pct = (
        round((revenue - previous_revenue) / previous_revenue * 100, 1)
        if previous_week and previous_revenue
        else None
    )
    suggestions = [
        dict(row)
        for row in con.execute(
            """SELECT id AS opportunity_id,rank,cohort,service_family,objective,audience_count,
                      expected_value,priority_score,principal_risk
               FROM opportunities WHERE run_id=? AND selected=1 ORDER BY rank""",
            (run_id,),
        )
    ]
    metrics = {
        "cohort_changes": changes,
        "suggested_campaigns": suggestions,
        "definition": {
            "relapsed_customers": "Moved from any non-At-risk cohort into At risk since the previous completed snapshot.",
            "reactivated_customers": "Previously At risk, visited in this increment, and is no longer At risk.",
            "customers_visited": "Distinct customers in appointments first observed in this run.",
        },
    }
    con.execute(
        """INSERT INTO weekly_snapshots(
               run_id,previous_run_id,baseline,period_start,period_end,appointment_count,
               customers_visited,new_customers,relapsed_customers,reactivated_customers,
               revenue,revenue_change_pct,metrics_json,created_at
           ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(run_id) DO UPDATE SET
               previous_run_id=excluded.previous_run_id,baseline=excluded.baseline,
               period_start=excluded.period_start,period_end=excluded.period_end,
               appointment_count=excluded.appointment_count,customers_visited=excluded.customers_visited,
               new_customers=excluded.new_customers,relapsed_customers=excluded.relapsed_customers,
               reactivated_customers=excluded.reactivated_customers,revenue=excluded.revenue,
               revenue_change_pct=excluded.revenue_change_pct,metrics_json=excluded.metrics_json""",
        (
            run_id, previous_run_id, int(previous_run_id is None), appointment_row["period_start"],
            appointment_row["period_end"], int(appointment_row["appointment_count"] or 0),
            int(appointment_row["customers_visited"] or 0), int(changes.get("entered", 0)),
            int(relapsed), int(reactivated), revenue, revenue_change_pct,
            json.dumps(metrics), now(),
        ),
    )
    return weekly_snapshot_for_run(con, run_id) or {}


def weekly_snapshot_for_run(con: sqlite3.Connection, run_id: int) -> dict[str, Any] | None:
    row = con.execute("SELECT * FROM weekly_snapshots WHERE run_id=?", (run_id,)).fetchone()
    if not row:
        return None
    snapshot = dict(row)
    snapshot["baseline"] = bool(snapshot["baseline"])
    snapshot["metrics"] = json.loads(snapshot.pop("metrics_json") or "{}")
    return snapshot


def campaign_audience(analysis: dict[str, Any], campaign: dict[str, Any]) -> tuple[str, int]:
    audience = campaign.get("audience_keys") or [
        profile["key"] for profile in analysis.get("_all_candidates", [])
        if profile["cohort"] == campaign["cohort"] and profile["favourite"] == campaign["service_family"]
    ]
    fingerprint = digest(
        campaign["cohort"],
        campaign["service_family"],
        campaign.get("offer_id", campaign["offer"]),
        str(campaign.get("expiry_days")),
        campaign["channel"],
        *sorted(audience),
    )
    return fingerprint, len(audience)


def delivery_readiness(
    con: sqlite3.Connection,
    audience_keys: list[str],
    *,
    campaign: dict[str, Any] | None = None,
    analysis: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return the demo's business-eligibility result for a campaign audience.

    The hackathon scenario assumes a usable delivery channel.  This function is
    retained under its original name to keep the existing API and dashboard
    contract stable while eligibility moves to a deterministic policy module.
    """
    from growth_agent.eligibility import EligibilityDecision, evaluate_customer, summarize

    profiles = {
        item["key"]: item
        for item in (analysis or {}).get("_all_candidates", [])
        if item.get("key") in set(audience_keys)
    }
    decisions: list[EligibilityDecision] = []
    if campaign and profiles:
        active_recipients = {
            row["customer_key"]
            for row in con.execute(
                """SELECT cr.customer_key FROM campaign_recipients cr
                   JOIN campaigns c ON c.id=cr.campaign_id
                   WHERE c.status IN ('suggested','awaiting_approval')"""
            )
        }
        for key in audience_keys:
            profile = profiles.get(key)
            if profile is None:
                continue
            decisions.append(evaluate_customer(
                profile,
                campaign=campaign,
                has_active_overlap=key in active_recipients,
            ))
    else:
        decisions = [EligibilityDecision(
            customer_key=key,
            analytical_eligible=True,
            campaign_eligible=True,
            delivery_eligible=True,
            included_reasons=["existing_campaign_audience"],
            exclusion_reasons=[],
        ) for key in audience_keys]

    readiness = summarize(decisions)
    readiness["channel_policy"] = "assumed_available_for_demo"
    readiness["_decisions"] = decisions
    return readiness


def persist_recipients(
    con: sqlite3.Connection, campaign_id: int, campaign: dict[str, Any], readiness: dict[str, Any]
) -> None:
    decisions = {item.customer_key: item for item in readiness.pop("_decisions", [])}
    fallback_reason = f"{campaign['cohort']} · preferred service {campaign['service_family']}"
    for customer_key in campaign.get("audience_keys", []):
        decision = decisions.get(customer_key)
        reason = ", ".join(decision.included_reasons) if decision else fallback_reason
        suppressed = ", ".join(decision.exclusion_reasons) if decision else None
        con.execute(
            """INSERT OR IGNORE INTO campaign_recipients(
                   campaign_id,customer_key,eligibility_reason,delivery_state,suppression_reason
               ) VALUES(?,?,?,?,?)""",
            (
                campaign_id,
                customer_key,
                reason,
                "eligible" if decision is None or decision.delivery_eligible else "blocked",
                suppressed or None,
            ),
        )


def mark_stale_campaigns(con: sqlite3.Connection) -> int:
    stale = con.execute(
        """SELECT id,run_id FROM campaigns
           WHERE status IN ('suggested','awaiting_approval') AND stale_after IS NOT NULL AND stale_after<=?""",
        (now(),),
    ).fetchall()
    for campaign in stale:
        con.execute(
            "UPDATE campaigns SET status='stale',owner_decision='expired',updated_at=? WHERE id=?",
            (now(), campaign["id"]),
        )
        record_event(
            con, "campaign_stale", "warning", "A campaign draft expired",
            "The audience or offer should be recalculated before approval.",
            run_id=campaign["run_id"], campaign_id=campaign["id"],
        )
    return len(stale)


def campaign_row(row: sqlite3.Row) -> dict[str, Any]:
    campaign = dict(row)
    campaign["suppression_summary"] = json.loads(campaign.pop("suppression_summary_json") or "{}")
    return campaign


CAMPAIGN_SELECT = """SELECT c.id,c.version,c.run_id,c.status,c.cohort,c.objective,c.offer,c.channel,c.message,
    c.source,c.service_family,c.audience_count,c.original_message,c.owner_decision,c.owner_note,c.created_at,
    c.updated_at,c.decided_at,c.offer_id,c.expiry_days,c.fixed_discount_pct,c.expected_value,
    c.priority_score,c.success_metric,c.principal_risk,c.eligible_count,c.suppressed_count,
    c.delivery_readiness,c.suppression_summary_json,c.stale_after,c.draft_created_at,c.send_authorized_at"""


def build_agent_inbox(
    campaigns: list[dict[str, Any]], changes: dict[str, Any], stale_count: int
) -> list[dict[str, Any]]:
    items = []
    suggested = [campaign for campaign in campaigns if campaign["status"] == "suggested"]
    pending = [campaign for campaign in campaigns if campaign["status"] == "awaiting_approval"]
    if suggested:
        total_audience = sum(campaign.get("audience_count") or 0 for campaign in suggested)
        items.append({
            "kind": "proposal", "severity": "action",
            "title": f"{len(suggested)} campaign suggestions need review",
            "detail": f"The proposed portfolio covers {total_audience} analytical recipients.",
            "action": "Approve creation of selected campaign drafts",
        })
    if pending:
        total_audience = sum(campaign.get("audience_count") or 0 for campaign in pending)
        items.append({
            "kind": "decision", "severity": "action", "title": f"{len(pending)} campaigns need a decision",
            "detail": f"The proposed portfolio covers {total_audience} analytical recipients.",
            "action": "Review the approval queue",
        })
    blocked = sum(
        1 for campaign in [*suggested, *pending]
        if campaign.get("delivery_readiness") != "ready"
    )
    if blocked:
        items.append({
            "kind": "safety", "severity": "warning", "title": "Delivery remains policy-blocked",
            "detail": "The CRM source does not include marketing-consent status; drafts can be reviewed but not sent.",
            "action": "Add consent and channel-preference fields",
        })
    if changes.get("baseline"):
        items.append({
            "kind": "movement", "severity": "info", "title": "Customer-rhythm baseline established",
            "detail": f"The agent classified {changes.get('entered', 0)} customer profiles for future comparison.",
            "action": "Import the next complete snapshot",
        })
    elif changes.get("moved") or changes.get("entered"):
        items.append({
            "kind": "movement", "severity": "info", "title": "Customer rhythm changed",
            "detail": f"{changes.get('moved', 0)} customers changed cohorts and {changes.get('entered', 0)} entered the dataset.",
            "action": "Review the growth pulse",
        })
    else:
        items.append({
            "kind": "monitoring", "severity": "quiet", "title": "No material cohort movement",
            "detail": "The agent retained the current portfolio and will check the next CRM snapshot.",
            "action": "No action required",
        })
    if stale_count:
        items.append({
            "kind": "stale", "severity": "warning", "title": f"{stale_count} drafts need recalculation",
            "detail": "Their seven-day approval window elapsed.", "action": "Run a fresh planning cycle",
        })
    return items


def dashboard_for_run(con: sqlite3.Connection, run_id: int) -> dict[str, Any] | None:
    row = con.execute(
        "SELECT id,summary_json,policy_version,trigger FROM agent_runs WHERE id=? AND status='completed'",
        (run_id,),
    ).fetchone()
    if not row:
        return None
    payload = json.loads(row["summary_json"])
    from growth_agent.seasonal import load_events
    as_of_date = datetime.fromisoformat(payload['summary']['as_of_date']).date()
    payload['seasonal_events'] = [
        {
            'event_id': event.event_id,
            'event_name': event.name,
            'event_date': event.event_date.isoformat(),
            'as_of_date': as_of_date.isoformat(),
            'days_until_event': (event.event_date - as_of_date).days,
            'planning_status': event.planning_status(as_of_date),
            'relevant_services': list(event.relevant_services),
        }
        for event in sorted(load_events(DATA_DIR / 'seasonal_calendar.json'), key=lambda event:event.event_date)
    ]
    campaign_rows = con.execute(
        CAMPAIGN_SELECT + """
           FROM campaigns c JOIN run_campaigns rc ON rc.campaign_id=c.id
           WHERE rc.run_id=? ORDER BY rc.rank""",
        (run_id,),
    ).fetchall()
    if not campaign_rows:
        campaign_rows = con.execute(
            CAMPAIGN_SELECT + " FROM campaigns c WHERE c.run_id=? ORDER BY c.id", (run_id,)
        ).fetchall()
    campaigns = [campaign_row(row) for row in campaign_rows]
    opportunities = [
        dict(row) for row in con.execute(
            """SELECT id,rank,selected,cohort,service_family,offer_type,objective,audience_count,
                      expected_value,priority_score,urgency,confidence,rationale,principal_risk
               FROM opportunities WHERE run_id=? ORDER BY selected DESC,rank,priority_score DESC LIMIT 12""",
            (run_id,),
        )
    ]
    pulse_placeholders = ",".join("?" for _ in GROWTH_PULSE_EVENT_TYPES)
    events = [
        {**dict(row), "metadata": json.loads(row["metadata_json"] or "{}")}
        for row in con.execute(
            f"""SELECT id,event_type,severity,title,detail,metadata_json,created_at
                FROM agent_events
                WHERE run_id=? AND event_type IN ({pulse_placeholders})""",
            (run_id, *GROWTH_PULSE_EVENT_TYPES),
        )
    ]
    for event in events:
        event.pop("metadata_json", None)
    events.sort(key=lambda event: (
        GROWTH_PULSE_STAGE_ORDER.get(event["event_type"], 99),
        int(event.get("metadata", {}).get("rank") or 0),
        event["id"],
    ))
    changes = payload.get("cohort_changes", {"baseline": True, "entered": payload.get("summary", {}).get("customers", 0), "moved": 0})
    stale_count = con.execute("SELECT COUNT(*) FROM campaigns WHERE status='stale'").fetchone()[0]
    payload["campaigns"] = campaigns
    payload["recommended_campaign"] = campaigns[0] if campaigns else None
    payload["opportunities"] = opportunities or payload.get("opportunities", [])
    payload["growth_pulse"] = events
    payload["agent_inbox"] = build_agent_inbox(campaigns, changes, stale_count)
    payload["agent_status"] = {
        "state": "waiting_for_owner" if any(
            item["status"] in {"suggested", "awaiting_approval"} for item in campaigns
        ) else "monitoring",
        "policy_version": row["policy_version"],
        "trigger": row["trigger"],
        "next_check": "Daily at 06:00 · weekly portfolio Monday at 09:00",
    }
    return {**payload, "run_id": row["id"], "run_status": "completed"}


def run_agent(
    customers_csv: str, appointments_csv: str, trigger: str = "manual", *, materialize_campaigns: bool = True,
) -> dict[str, Any]:
    """Observe, rank, draft a bounded portfolio, persist events, and wait for approval."""
    from planning_files.server import analyse, campaign_from_opportunity, gemini_draft

    con = connect()
    customer_hash, appointment_hash = digest(customers_csv), digest(appointments_csv)
    started_at = now()
    try:
        con.execute("BEGIN IMMEDIATE")
        mark_stale_campaigns(con)
        existing = con.execute(
            """SELECT id FROM agent_runs
               WHERE status='completed' AND customer_source_hash=? AND appointment_source_hash=?
                 AND policy_version=?
               ORDER BY id DESC LIMIT 1""",
            (customer_hash, appointment_hash, POLICY_VERSION),
        ).fetchone()
        if existing:
            result = dashboard_for_run(con, existing["id"])
            if result is None:
                raise RuntimeError("Completed run could not be loaded")
            if weekly_snapshot_for_run(con, existing["id"]) is not None:
                con.commit()
                return {**result, "idempotent_replay": True}

        con.commit()

        analysis = analyse(customers_csv, appointments_csv, include_all=True)
        portfolio = list(analysis.get("_portfolio", []))[:3]
        from growth_agent.seasonal import campaign_candidate, load_events

        as_of_date = datetime.fromisoformat(analysis["summary"]["as_of_date"]).date()
        seasonal = next(
            (
                candidate
                for event in load_events(DATA_DIR / "seasonal_calendar.json")
                if (candidate := campaign_candidate(analysis, event, as_of_date, rank=3)) is not None
            ),
            None,
        )
        if seasonal:
            # The demo deliberately shows one rebooking, one win-back, and one
            # seasonal campaign. Fall back to the next best opportunities when
            # one of those first two categories is absent in a real dataset.
            core: list[dict[str, Any]] = []
            ranked_opportunities = [
                {
                    **choice,
                    "audience_keys": [
                        profile["key"] for profile in analysis.get("_all_candidates", [])
                        if profile["cohort"] == choice["cohort"]
                        and profile["favourite"] == choice["service_family"]
                    ],
                }
                for choice in analysis.get("opportunities", [])
            ]
            for offer_type in ("rebooking", "win_back"):
                item = next((choice for choice in ranked_opportunities if choice["offer_type"] == offer_type), None)
                if item and item not in core:
                    core.append(item)
            core.extend(item for item in portfolio if item not in core)
            portfolio = core[:2] + [seasonal]
            # Persist the same selected portfolio that is materialized below.
            # Otherwise the seasonal campaign inherits the displaced third
            # opportunity's ID and the weekly/voice evidence names that old group.
            selected_ranks = {
                (item['cohort'], item['service_family'], item['offer_type']): rank
                for rank, item in enumerate(portfolio, 1)
            }
            for opportunity in analysis['opportunities']:
                key = (opportunity['cohort'], opportunity['service_family'], opportunity['offer_type'])
                opportunity['rank'] = selected_ranks.get(key)
                opportunity['selected'] = key in selected_ranks
            for rank, opportunity in enumerate(portfolio, 1):
                opportunity['rank'] = rank
            analysis['opportunities'].append({
                **{key:value for key,value in seasonal.items() if key != 'audience_keys'},
                'selected': True,
                'urgency': 0.9,
                'confidence': 'high',
                'rationale': (
                    f"{seasonal['audience_count']} customers have relevant service history for "
                    f"{seasonal['seasonal_event']['name']} on {seasonal['seasonal_event']['event_date']}; "
                    f"the planning window is active with {seasonal['seasonal_event']['days_until_event']} days remaining."
                ),
            })
            analysis['opportunities'].sort(key=lambda item: (not item['selected'], item['rank'] or 99))
            analysis['portfolio'] = [item for item in analysis['opportunities'] if item['selected']]
        # Cloud latency must not hold the SQLite writer lock. The finished
        # snapshot, campaigns and outbox still publish together atomically.
        prepared_campaigns = []
        campaign_candidates = portfolio if materialize_campaigns else []
        for opportunity in campaign_candidates:
            envelope = campaign_from_opportunity(opportunity)
            if not envelope:
                continue
            planning_context = {
                "cohorts": analysis["cohorts"],
                "service_mix": analysis["service_mix"],
                "recommended_campaign": envelope,
            }
            prepared_campaigns.append((envelope, gemini_draft(planning_context)))

        con.execute("BEGIN IMMEDIATE")
        mark_stale_campaigns(con)
        existing = con.execute(
            """SELECT id FROM agent_runs WHERE status='completed' AND customer_source_hash=?
               AND appointment_source_hash=? AND policy_version=? ORDER BY id DESC LIMIT 1""",
            (customer_hash, appointment_hash, POLICY_VERSION),
        ).fetchone()
        if existing and weekly_snapshot_for_run(con, existing['id']) is not None:
            result = dashboard_for_run(con, existing['id'])
            con.commit()
            return {**result, "idempotent_replay": True}
        previous = con.execute(
            "SELECT id FROM agent_runs WHERE status='completed' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        previous_run_id = previous["id"] if previous else None
        run_id = con.execute(
            """INSERT INTO agent_runs(
                   started_at,status,customer_source_hash,appointment_source_hash,policy_version,trigger
               ) VALUES(?,?,?,?,?,?)""",
            (started_at, "running", customer_hash, appointment_hash, POLICY_VERSION, trigger),
        ).lastrowid
        persist_raw_data(con, run_id, customers_csv, appointments_csv)
        persist_decisions(con, run_id, analysis)
        changes = cohort_change_summary(con, run_id, previous_run_id)
        analysis["cohort_changes"] = changes
        selected_opportunity_ids = persist_opportunities(con, run_id, analysis)

        campaigns: list[dict[str, Any]] = []
        for envelope, campaign in prepared_campaigns:
            fingerprint, audience_count = campaign_audience(analysis, campaign)
            readiness = delivery_readiness(
                con, campaign.get("audience_keys", []), campaign=campaign, analysis=analysis
            )
            created_at = now()
            con.execute(
                """INSERT INTO campaigns(
                       run_id,status,cohort,objective,offer,channel,message,source,
                       created_at,fingerprint,service_family,audience_count,original_message,updated_at,
                       opportunity_id,offer_id,expiry_days,fixed_discount_pct,expected_value,
                       priority_score,success_metric,principal_risk,eligible_count,suppressed_count,
                       delivery_readiness,suppression_summary_json,stale_after
                   ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(fingerprint) WHERE fingerprint IS NOT NULL AND status IN ('suggested','awaiting_approval')
                   DO NOTHING""",
                (
                    run_id, "suggested", campaign["cohort"], campaign["objective"],
                    campaign["offer"], campaign["channel"], campaign["message"], campaign["source"],
                    now(), fingerprint, campaign["service_family"], audience_count,
                    envelope["message"], now(), selected_opportunity_ids.get(int(campaign["rank"])),
                    campaign["offer_id"], campaign["expiry_days"], campaign["fixed_discount_pct"],
                    campaign["expected_value"], campaign["priority_score"], campaign["success_metric"],
                    campaign["principal_risk"], readiness["delivery_eligible"],
                    audience_count - readiness["delivery_eligible"], readiness["delivery_readiness"],
                    json.dumps({key: value for key, value in readiness.items() if not key.startswith("_")}),
                    (datetime.now(timezone.utc) + timedelta(days=CAMPAIGN_STALE_DAYS)).isoformat(),
                ),
            )
            saved = con.execute(
                "SELECT id,run_id FROM campaigns WHERE fingerprint=? AND status IN ('suggested','awaiting_approval')",
                (fingerprint,),
            ).fetchone()
            if not saved:
                continue
            con.execute(
                "INSERT OR IGNORE INTO run_campaigns(run_id,campaign_id,rank) VALUES(?,?,?)",
                (run_id, saved["id"], campaign["rank"]),
            )
            persist_recipients(con, saved["id"], campaign, readiness)
            record_event(
                con, "campaign_prepared", "action", f"Campaign #{campaign['rank']} prepared",
                f"{campaign['cohort']} · {campaign['service_family']} · {audience_count} analytical recipients.",
                run_id=run_id, campaign_id=saved["id"],
                metadata={"rank": campaign["rank"], "source": campaign["source"], "expected_value": campaign["expected_value"]},
            )
            campaigns.append({"id": saved["id"], **campaign})

        weekly_snapshot = persist_weekly_snapshot(con, run_id, previous_run_id, changes)
        analysis["weekly_snapshot"] = weekly_snapshot

        if changes["baseline"]:
            record_event(
                con, "baseline_observed", "info", "Customer-rhythm baseline established",
                f"Classified {analysis['summary']['customers']} customer profiles across {len(analysis['cohorts'])} cohorts.",
                run_id=run_id, metadata=changes,
            )
        elif changes["moved"] or changes["entered"]:
            record_event(
                con, "cohort_movement", "info", "Customer rhythm changed",
                f"{changes['moved']} customers changed cohorts; {changes['entered']} entered the snapshot.",
                run_id=run_id, metadata=changes,
            )
        else:
            record_event(
                con, "cohort_stable", "quiet", "No material cohort movement",
                "The agent compared the latest snapshot with the prior completed run and retained stable classifications.",
                run_id=run_id, metadata=changes,
            )
        if portfolio:
            record_event(
                con, "portfolio_ranked", "action", "Weekly growth portfolio ranked",
                f"Selected {len(portfolio)} distinct opportunities from {len(analysis['opportunities'])} ranked cohort-service groups.",
                run_id=run_id,
                metadata={"selected": [{"rank": item["rank"], "cohort": item["cohort"], "service_family": item["service_family"]} for item in portfolio]},
            )
        record_event(
            con, "policy_blocker", "warning", "External delivery remains blocked",
            "Marketing consent and channel preference are absent from the current CRM export.",
            run_id=run_id, metadata={"required_fields": ["marketing_consent", "channel_preference"]},
        )

        analysis.pop("_portfolio", None)
        analysis["campaigns"] = [{key: value for key, value in item.items() if key != "audience_keys"} for item in campaigns]
        analysis["recommended_campaign"] = analysis["campaigns"][0] if analysis["campaigns"] else None
        con.execute("UPDATE agent_runs SET status='completed', completed_at=?, summary_json=? WHERE id=?", (now(), json.dumps(analysis), run_id))
        record_event(
            con, "run_completed", "quiet", "Agent cycle completed",
            f"Run #{run_id} finished with {len(campaigns)} campaign suggestions awaiting owner review.",
            run_id=run_id, metadata={"trigger": trigger, "policy_version": POLICY_VERSION},
        )
        con.commit()
        return dashboard_for_run(con, run_id) or {**analysis, "run_id": run_id, "run_status": "completed"}
    except Exception as exc:
        con.rollback()
        con.execute(
            """INSERT INTO agent_runs(
                   started_at,completed_at,status,customer_source_hash,appointment_source_hash,
                   policy_version,trigger,error
               ) VALUES(?,?,?,?,?,?,?,?)""",
            (started_at, now(), "failed", customer_hash, appointment_hash, POLICY_VERSION, trigger, str(exc)),
        )
        con.commit()
        raise
    finally:
        con.close()


def latest_dashboard() -> dict[str, Any] | None:
    con = connect()
    try:
        row = con.execute("SELECT id FROM agent_runs WHERE status='completed' ORDER BY id DESC LIMIT 1").fetchone()
        if not row:
            return None
        return dashboard_for_run(con, row["id"])
    finally:
        con.close()


def list_campaigns(status: str = "reviewable") -> list[dict[str, Any]]:
    allowed = {"suggested", "awaiting_approval", "approved", "rejected", "stale", "reviewable", "all"}
    if status not in allowed:
        raise ValueError(
            "Campaign status must be suggested, awaiting_approval, approved, rejected, stale, reviewable, or all"
        )
    con = connect()
    try:
        if status == "all":
            where, params = "", ()
        elif status == "reviewable":
            where, params = "WHERE c.status IN ('suggested','awaiting_approval')", ()
        else:
            where, params = "WHERE c.status=?", (status,)
        rows = con.execute(
            CAMPAIGN_SELECT + f" FROM campaigns c {where} ORDER BY c.id DESC",
            params,
        ).fetchall()
        return [campaign_row(row) for row in rows]
    finally:
        con.close()


def record_owner_decision(
    campaign_id: int, action: str, message: str | None = None, note: str | None = None,
    expected_updated_at: str | None = None, *, transaction=None,
) -> dict[str, Any]:
    from planning_files.server import validate_message_against_offer

    if action not in {"create", "approve", "reject", "edit"}:
        raise ValueError("Action must be create, approve, reject, or edit")
    con = transaction or connect()
    try:
        if transaction is None:
            con.execute("BEGIN IMMEDIATE")
        campaign = con.execute("SELECT * FROM campaigns WHERE id=?", (campaign_id,)).fetchone()
        if not campaign:
            raise ValueError("Campaign was not found")
        if expected_updated_at is not None and campaign["updated_at"] != expected_updated_at:
            raise ValueError("Campaign changed after confirmation was requested; review it again")
        if (
            campaign["status"] in {"suggested", "awaiting_approval"}
            and campaign["stale_after"]
            and datetime.fromisoformat(campaign["stale_after"]) <= datetime.now(timezone.utc)
        ):
            raise ValueError("Campaign review window expired; run a fresh analysis")
        timestamp = now()
        current_status = campaign["status"]
        if action == "create":
            if current_status != "suggested":
                raise ValueError(f"Campaign proposal is already {current_status}")
            con.execute(
                """UPDATE campaigns SET status='awaiting_approval',owner_decision='creation_approved',
                          owner_note=?,draft_created_at=?,updated_at=? WHERE id=?""",
                ((note or "").strip() or None, timestamp, timestamp, campaign_id),
            )
        elif action == "edit":
            if current_status not in {"suggested", "awaiting_approval"}:
                raise ValueError("Campaign is no longer reviewable")
            validated = validate_message_against_offer(message, campaign["offer"])
            con.execute(
                """UPDATE campaigns SET message=?, source='Owner-edited draft',
                          owner_decision='edited', owner_note=?, updated_at=? WHERE id=?""",
                (validated, (note or "").strip() or None, timestamp, campaign_id),
            )
        elif action == "approve":
            if current_status != "awaiting_approval":
                raise ValueError("Campaign must be an owner-reviewed draft before send permission")
            status = "approved"
            con.execute(
                """UPDATE campaigns SET status=?,owner_decision=?,owner_note=?,
                          decided_at=?,send_authorized_at=?,updated_at=? WHERE id=?""",
                (status, action, (note or "").strip() or None, timestamp, timestamp, timestamp, campaign_id),
            )
        else:
            if current_status not in {"suggested", "awaiting_approval"}:
                raise ValueError(f"Campaign is already {current_status}")
            status = "approved" if action == "approve" else "rejected"
            con.execute(
                """UPDATE campaigns SET status=?, owner_decision=?, owner_note=?,
                          decided_at=?, updated_at=? WHERE id=?""",
                (status, action, (note or "").strip() or None, timestamp, timestamp, campaign_id),
            )
        record_event(
            con, f"campaign_{action}", "action" if action != "reject" else "warning",
            {
                "create": "Campaign draft created", "approve": "Campaign approved for sending",
                "reject": "Campaign rejected", "edit": "Campaign message edited",
            }[action],
            {
                "create": "Owner approved creation of", "approve": "Owner granted send permission for",
                "reject": "Owner rejected", "edit": "Owner edited",
            }[action] + f" campaign #{campaign_id}.",
            run_id=campaign["run_id"], campaign_id=campaign_id,
            metadata={"note": (note or "").strip() or None},
        )
        if transaction is None:
            con.commit()
        updated = con.execute(
            CAMPAIGN_SELECT + " FROM campaigns c WHERE c.id=?",
            (campaign_id,),
        ).fetchone()
        return campaign_row(updated)
    except Exception:
        if transaction is None:
            con.rollback()
        raise
    finally:
        if transaction is None:
            con.close()


def update_campaign_draft(campaign_id: int, campaign: dict[str, Any]) -> dict[str, Any]:
    """Persist a guardrail-validated Gemini refinement before owner approval."""
    con = connect()
    try:
        row = con.execute("SELECT status,run_id FROM campaigns WHERE id=?", (campaign_id,)).fetchone()
        if not row:
            raise ValueError("Campaign was not found")
        if row["status"] != "awaiting_approval":
            raise ValueError(f"Campaign is already {row['status']}")
        con.execute(
            "UPDATE campaigns SET message=?, source=?, updated_at=? WHERE id=?",
            (campaign["message"], campaign["source"], now(), campaign_id),
        )
        record_event(
            con, "campaign_refined", "info", "Gemini refined a campaign message",
            f"Campaign #{campaign_id} passed the deterministic message guardrails.",
            run_id=row["run_id"], campaign_id=campaign_id, metadata={"source": campaign["source"]},
        )
        con.commit()
        return next(item for item in list_campaigns("all") if item["id"] == campaign_id)
    finally:
        con.close()


def latest_inbox() -> dict[str, Any]:
    dashboard = latest_dashboard() or {}
    return {
        "run_id": dashboard.get("run_id"),
        "agent_status": dashboard.get("agent_status", {}),
        "items": dashboard.get("agent_inbox", []),
        "growth_pulse": dashboard.get("growth_pulse", []),
    }


def latest_weekly_snapshot() -> dict[str, Any] | None:
    con = connect()
    try:
        row = con.execute("SELECT run_id FROM weekly_snapshots ORDER BY id DESC LIMIT 1").fetchone()
        return weekly_snapshot_for_run(con, row["run_id"]) if row else None
    finally:
        con.close()


def telegram_update_processed(update_id: int) -> bool:
    con = connect()
    try:
        return bool(con.execute(
            "SELECT 1 FROM telegram_updates WHERE update_id=?", (update_id,)
        ).fetchone())
    finally:
        con.close()


def mark_telegram_update_processed(update_id: int) -> None:
    con = connect()
    try:
        con.execute(
            "INSERT OR IGNORE INTO telegram_updates(update_id,processed_at) VALUES(?,?)",
            (update_id, now()),
        )
        con.commit()
    finally:
        con.close()


def conversation_history(chat_id: int, limit: int = 8) -> list[dict[str, Any]]:
    """Return the most recent owner conversation turns for contextual follow-ups."""
    con = connect()
    try:
        rows = con.execute(
            """SELECT role,text,campaign_id FROM owner_conversation_turns WHERE chat_id=?
               ORDER BY id DESC LIMIT ?""",
            (chat_id, max(1, min(limit, 20))),
        ).fetchall()
        return [dict(row) for row in reversed(rows)]
    finally:
        con.close()


def record_conversation_turn(chat_id: int, role: str, text: str, campaign_id: int | None = None) -> None:
    if role not in {"owner", "assistant"}:
        raise ValueError("Conversation role is invalid")
    con = connect()
    try:
        con.execute(
            """INSERT INTO owner_conversation_turns(chat_id,role,text,campaign_id,created_at)
               VALUES(?,?,?,?,?)""",
            (chat_id, role, text.strip()[:700], campaign_id, now()),
        )
        con.commit()
    finally:
        con.close()


def campaign_detail(campaign_id: int) -> dict[str, Any] | None:
    """Return campaign facts plus aggregate eligibility explanations only."""
    con = connect()
    try:
        row = con.execute(CAMPAIGN_SELECT + " FROM campaigns c WHERE c.id=?", (campaign_id,)).fetchone()
        if not row:
            return None
        campaign = campaign_row(row)
        groups = con.execute(
            """SELECT eligibility_reason,delivery_state,suppression_reason,COUNT(*) AS customer_count
               FROM campaign_recipients WHERE campaign_id=?
               GROUP BY eligibility_reason,delivery_state,suppression_reason
               ORDER BY customer_count DESC""",
            (campaign_id,),
        ).fetchall()
        campaign["eligibility_breakdown"] = [
            {
                "basis": item["eligibility_reason"],
                "state": item["delivery_state"],
                "exclusion_reason": item["suppression_reason"],
                "customer_count": item["customer_count"],
            }
            for item in groups
        ]
        return campaign
    finally:
        con.close()


def create_owner_confirmation(campaign_id: int, action: str) -> str:
    allowed_states = {
        "create": {"suggested"},
        "approve": {"awaiting_approval"},
        "reject": {"suggested", "awaiting_approval"},
    }
    if action not in allowed_states:
        raise ValueError("Confirmation action is invalid")
    con = connect()
    try:
        campaign = con.execute(
            "SELECT status,updated_at,stale_after FROM campaigns WHERE id=?", (campaign_id,)
        ).fetchone()
        if not campaign:
            raise ValueError("Campaign was not found")
        if campaign["status"] not in allowed_states[action]:
            raise ValueError(f"Campaign is already {campaign['status']}")
        if campaign["stale_after"] and datetime.fromisoformat(campaign["stale_after"]) <= datetime.now(timezone.utc):
            raise ValueError("Campaign review window expired; run a fresh analysis")
        token = secrets.token_hex(12)
        timestamp = datetime.now(timezone.utc)
        con.execute(
            """INSERT INTO owner_confirmations(
                   token,campaign_id,action,campaign_updated_at,expires_at,created_at
               ) VALUES(?,?,?,?,?,?)""",
            (
                token, campaign_id, action, campaign["updated_at"],
                (timestamp + timedelta(minutes=10)).isoformat(), timestamp.isoformat(),
            ),
        )
        con.commit()
        return token
    finally:
        con.close()


def consume_owner_confirmation(token: str) -> tuple[str, dict[str, Any]]:
    con = connect()
    try:
        confirmation = con.execute(
            "SELECT * FROM owner_confirmations WHERE token=?", (token,)
        ).fetchone()
        if not confirmation or confirmation["used_at"]:
            raise ValueError("Confirmation is invalid or has already been used")
        if datetime.fromisoformat(confirmation["expires_at"]) <= datetime.now(timezone.utc):
            raise ValueError("Confirmation expired; request a new one")
        action = confirmation["action"]
        campaign_id = int(confirmation["campaign_id"])
        expected_updated_at = confirmation["campaign_updated_at"]
    finally:
        con.close()
    campaign = record_owner_decision(
        campaign_id, action, expected_updated_at=expected_updated_at
    )
    con = connect()
    try:
        con.execute(
            "UPDATE owner_confirmations SET used_at=? WHERE token=? AND used_at IS NULL",
            (now(), token),
        )
        con.commit()
    finally:
        con.close()
    return action, campaign


def cancel_owner_confirmation(token: str) -> None:
    con = connect()
    try:
        con.execute(
            "UPDATE owner_confirmations SET used_at=? WHERE token=? AND used_at IS NULL",
            (now(), token),
        )
        con.commit()
    finally:
        con.close()


def propose_campaign_change(campaign_id: int, instruction: str) -> dict[str, Any]:
    """Create a confirmable, deterministic revision proposal from owner chat."""
    lowered = instruction.casefold()
    if not any(term in lowered for term in ("premium", "no discount", "more conservative", "value add")):
        raise ValueError("I can currently apply a premium, no-discount campaign revision.")
    con = connect()
    try:
        row = con.execute("SELECT * FROM campaigns WHERE id=?", (campaign_id,)).fetchone()
        if not row:
            raise ValueError("Campaign was not found")
        if row["status"] not in {"suggested", "awaiting_approval"}:
            raise ValueError(f"Campaign is already {row['status']}")
        service = row["service_family"] or "this service"
        before = {"offer": row["offer"], "message": row["message"], "expiry_days": row["expiry_days"]}
        after = {
            "offer": f"Priority booking and a complimentary finishing touch for {service}",
            "message": (
                f"Hi {{{{first_name}}}}, plan your {service} visit with priority booking and a "
                "complimentary finishing touch. Reply to reserve a preferred time."
            ),
            "expiry_days": row["expiry_days"],
        }
        token = secrets.token_hex(12)
        created = datetime.now(timezone.utc)
        con.execute(
            """INSERT INTO campaign_change_proposals(
                   token,campaign_id,instruction,before_json,after_json,campaign_updated_at,expires_at,created_at
               ) VALUES(?,?,?,?,?,?,?,?)""",
            (
                token, campaign_id, instruction.strip()[:500], json.dumps(before), json.dumps(after), row["updated_at"],
                (created + timedelta(minutes=10)).isoformat(), created.isoformat(),
            ),
        )
        con.commit()
        return {"token": token, "campaign_id": campaign_id, "before": before, "after": after}
    finally:
        con.close()


def apply_campaign_change(token: str) -> dict[str, Any]:
    con = connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        proposal = con.execute("SELECT * FROM campaign_change_proposals WHERE token=?", (token,)).fetchone()
        if not proposal or proposal["applied_at"]:
            raise ValueError("Campaign change request is invalid or has already been used")
        if datetime.fromisoformat(proposal["expires_at"]) <= datetime.now(timezone.utc):
            raise ValueError("Campaign change request expired; ask again")
        campaign = con.execute("SELECT * FROM campaigns WHERE id=?", (proposal["campaign_id"],)).fetchone()
        if not campaign or campaign["updated_at"] != proposal["campaign_updated_at"]:
            raise ValueError("Campaign changed after this revision was proposed; review it again")
        if campaign["status"] not in {"suggested", "awaiting_approval"}:
            raise ValueError(f"Campaign is already {campaign['status']}")
        after = json.loads(proposal["after_json"])
        timestamp = now()
        con.execute(
            """UPDATE campaigns SET offer=?,message=?,expiry_days=?,source='Owner-approved assistant revision',
                   owner_decision='assistant_revision',owner_note=?,updated_at=? WHERE id=?""",
            (after["offer"], after["message"], after["expiry_days"], proposal["instruction"], timestamp, campaign["id"]),
        )
        con.execute("UPDATE campaign_change_proposals SET applied_at=? WHERE token=?", (timestamp, token))
        record_event(
            con, "campaign_revised", "action", "Campaign revised from owner feedback",
            f"Campaign #{campaign['id']} was updated to a premium, no-discount positioning.",
            run_id=campaign["run_id"], campaign_id=campaign["id"], metadata={"instruction": proposal["instruction"]},
        )
        con.commit()
        updated = con.execute(CAMPAIGN_SELECT + " FROM campaigns c WHERE c.id=?", (campaign["id"],)).fetchone()
        return campaign_row(updated)
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def cancel_campaign_change(token: str) -> None:
    con = connect()
    try:
        con.execute(
            "UPDATE campaign_change_proposals SET applied_at=? WHERE token=? AND applied_at IS NULL",
            (now(), token),
        )
        con.commit()
    finally:
        con.close()


def record_assistant_interaction(question: str, source: str, tools: list[str]) -> None:
    """Audit an assistant turn without persisting owner text or identifiers."""
    con = connect()
    try:
        row = con.execute(
            "SELECT id FROM agent_runs WHERE status='completed' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        record_event(
            con, "owner_question_answered", "info", "Owner question analysed",
            "The Telegram assistant answered an owner question using sanitized aggregate evidence.",
            run_id=row["id"] if row else None,
            metadata={
                "question_fingerprint": digest(question),
                "source": source,
                "tools": tools,
            },
        )
        con.commit()
    finally:
        con.close()


def notify_weekly_update(result: dict[str, Any]) -> bool:
    """Compatibility stub: notifications are disabled in this fork."""
    return False


def notify_planning_update(result: dict[str, Any]) -> bool:
    return False


def run_scheduled() -> dict[str, Any]:
    customers = DATA_DIR / "inbox" / "customers.csv"
    appointments = DATA_DIR / "inbox" / "appointments.csv"
    if not customers.is_file() or not appointments.is_file():
        raise ValueError("Place customers.csv and appointments.csv in data/inbox before running a proactive check")
    result = run_agent(customers.read_text(), appointments.read_text(), trigger="proactive_check")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run one scheduled Salon Growth Agent cycle.")
    parser.add_argument("--customers", type=Path, default=DATA_DIR / "inbox" / "customers.csv")
    parser.add_argument("--appointments", type=Path, default=DATA_DIR / "inbox" / "appointments.csv")
    parser.add_argument("--trigger", default="scheduled", choices=("scheduled", "manual", "proactive_check"))
    args = parser.parse_args()
    result = run_agent(args.customers.read_text(), args.appointments.read_text(), trigger=args.trigger)
    print(json.dumps({"run_id": result["run_id"], "status": result["run_status"], "campaigns": result.get("campaigns", [])}, indent=2))
