from __future__ import annotations

import hashlib
import json
import sqlite3
import statistics
import uuid
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from ..contracts import ToolResult
from ..errors import ToolContractError
from .privacy import assert_model_safe


TOOL_DECLARATIONS = [
    {
        "name": "get_business_snapshot",
        "description": "Return aggregate revenue, visit, cohort, service, and data-quality facts for the planning snapshot.",
        "parameters_json_schema": {
            "type": "object", "additionalProperties": False,
            "properties": {
                "period": {"type": "string", "enum": ["latest_complete"]},
                "include": {
                    "type": "array",
                    "items": {"type": "string", "enum": ["revenue", "visits", "cohorts", "services"]},
                },
            },
            "required": ["period", "include"],
        },
    },
    {
        "name": "compare_business_periods",
        "description": "Compare the current completed snapshot with the previous completed snapshot using aggregate deltas.",
        "parameters_json_schema": {
            "type": "object", "additionalProperties": False,
            "properties": {
                "baseline": {"type": "string", "enum": ["previous_complete"]},
                "comparison": {"type": "string", "enum": ["latest_complete"]},
                "minimum_group_size": {"type": "integer", "minimum": 2},
            },
            "required": ["baseline", "comparison", "minimum_group_size"],
        },
    },
    {
        "name": "list_growth_opportunities",
        "description": "List aggregate policy-eligible cohort and service opportunities with eligible policy-owned offer IDs.",
        "parameters_json_schema": {
            "type": "object", "additionalProperties": False,
            "properties": {
                "status": {"type": "string", "enum": ["policy_eligible"]},
                "limit": {"type": "integer", "minimum": 1, "maximum": 12},
                "objectives": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["status", "limit", "objectives"],
        },
    },
    {
        "name": "run_opportunity_analysis",
        "description": (
            "Run the local deterministic Python opportunity-analysis engine for the current "
            "snapshot and return ranked aggregate opportunities with policy-owned offer IDs."
        ),
        "parameters_json_schema": {
            "type": "object", "additionalProperties": False,
            "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 12}},
            "required": ["limit"],
        },
    },
    {
        "name": "seasonal_policy_generator",
        "description": (
            "Run the local owner-configured seasonal policy for the current snapshot and register "
            "active, privacy-safe seasonal opportunities for inspection and proposal."
        ),
        "parameters_json_schema": {
            "type": "object", "additionalProperties": False,
            "properties": {
                "event_status": {"type": "string", "enum": ["active"]},
                "limit": {"type": "integer", "minimum": 1, "maximum": 6},
            },
            "required": ["event_status", "limit"],
        },
    },
    {
        "name": "inspect_opportunity",
        "description": "Inspect one existing opportunity using aggregate cadence, value, contact-pressure, and policy facts.",
        "parameters_json_schema": {
            "type": "object", "additionalProperties": False,
            "properties": {"opportunity_id": {"type": "integer"}},
            "required": ["opportunity_id"],
        },
    },
    {
        "name": "get_campaign_history",
        "description": "Return aggregate prior campaign decisions and outcomes, without recipients or raw customer messages.",
        "parameters_json_schema": {
            "type": "object", "additionalProperties": False,
            "properties": {
                "objective": {"type": "string"}, "service_family": {"type": "string"},
                "lookback_days": {"type": "integer", "minimum": 1, "maximum": 730},
                "limit": {"type": "integer", "minimum": 1, "maximum": 20},
            },
            "required": ["objective", "service_family", "lookback_days", "limit"],
        },
    },
    {
        "name": "sample_customer_behavior_profiles",
        "description": (
            "Return a bounded sample of pseudonymous customer-level behavioral features for one "
            "existing opportunity. Never returns identity, contact details, raw visits, or recipients."
        ),
        "parameters_json_schema": {
            "type": "object", "additionalProperties": False,
            "properties": {
                "opportunity_id": {"type": "integer"},
                "sample_strategy": {
                    "type": "string", "enum": ["representative", "stratified", "highest_need"]
                },
                "dimensions": {
                    "type": "array", "maxItems": 5,
                    "items": {
                        "type": "string",
                        "enum": [
                            "visit_frequency", "cycle_position", "value_band",
                            "average_order_value_band", "recent_contact_count",
                        ],
                    },
                },
                "limit": {"type": "integer", "minimum": 5, "maximum": 30},
            },
            "required": ["opportunity_id", "sample_strategy", "dimensions", "limit"],
        },
    },
]


class PlanningToolRegistry:
    def __init__(self, db_path: Path, snapshot_id: int, minimum_group_size: int = 10):
        self.db_path = Path(db_path)
        self.snapshot_id = snapshot_id
        self.minimum_group_size = max(2, minimum_group_size)
        self._profile_salt = secrets.token_hex(16)
        self._tools: dict[str, Callable[[dict[str, Any]], tuple[dict[str, Any], list[str]]]] = {
            "get_business_snapshot": self._get_business_snapshot,
            "compare_business_periods": self._compare_business_periods,
            "list_growth_opportunities": self._list_growth_opportunities,
            "run_opportunity_analysis": self._run_opportunity_analysis,
            "seasonal_policy_generator": self._seasonal_policy_generator,
            "inspect_opportunity": self._inspect_opportunity,
            "get_campaign_history": self._get_campaign_history,
            "sample_customer_behavior_profiles": self._sample_customer_behavior_profiles,
        }

    @property
    def declarations(self) -> list[dict[str, Any]]:
        return TOOL_DECLARATIONS

    @property
    def names(self) -> list[str]:
        return list(self._tools)

    def execute(self, name: str, arguments: dict[str, Any]) -> ToolResult:
        if name not in self._tools:
            raise ToolContractError(f"Tool is not allow-listed: {name}")
        if not isinstance(arguments, dict):
            raise ToolContractError("Tool arguments must be an object")
        data, warnings = self._tools[name](arguments)
        assert_model_safe(data)
        encoded = json.dumps(arguments, sort_keys=True, separators=(",", ":"))
        return ToolResult(
            result_id=f"tr_{uuid.uuid4().hex[:16]}",
            tool_name=name,
            arguments_fingerprint=hashlib.sha256(encoded.encode()).hexdigest(),
            data=data,
            warnings=warnings,
            generated_at=datetime.now(timezone.utc).isoformat(),
            source_snapshot_id=self.snapshot_id,
        )

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.db_path)
        con.row_factory = sqlite3.Row
        return con

    @staticmethod
    def _offer(offer_type: str) -> dict[str, Any]:
        from planning_files.server import OFFER_POLICY

        policy = OFFER_POLICY.get(offer_type)
        return dict(policy) if policy else {}

    def _get_business_snapshot(self, args: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
        if args.get("period") != "latest_complete":
            raise ToolContractError("Only latest_complete is supported")
        include = set(args.get("include", []))
        allowed = {"revenue", "visits", "cohorts", "services"}
        if not include or not include.issubset(allowed):
            raise ToolContractError("Snapshot include fields are invalid")
        with self._connect() as con:
            run = con.execute(
                "SELECT summary_json,completed_at FROM agent_runs WHERE id=? AND status='completed'",
                (self.snapshot_id,),
            ).fetchone()
            if not run:
                raise ToolContractError("Planning snapshot is not complete")
            summary = json.loads(run["summary_json"] or "{}").get("summary", {})
            cohorts = [
                {"cohort": row["cohort"], "count": row["count"]}
                for row in con.execute(
                    """SELECT cohort,COUNT(*) AS count FROM cohort_snapshots
                       WHERE run_id=? GROUP BY cohort ORDER BY count DESC""", (self.snapshot_id,)
                )
                if row["count"] >= self.minimum_group_size
            ]
            services = [
                {
                    "service_family": row["primary_service"], "customer_count": row["customer_count"],
                    "lifetime_revenue": round(row["revenue"] or 0),
                }
                for row in con.execute(
                    """SELECT primary_service,COUNT(*) AS customer_count,SUM(lifetime_revenue) AS revenue
                       FROM customer_features WHERE run_id=? GROUP BY primary_service
                       HAVING COUNT(*)>=? ORDER BY revenue DESC""",
                    (self.snapshot_id, self.minimum_group_size),
                )
            ]
        data: dict[str, Any] = {"snapshot_id": self.snapshot_id, "completed_at": run["completed_at"]}
        if "revenue" in include:
            data["revenue"] = {"total": summary.get("revenue", 0), "currency": "INR"}
        if "visits" in include:
            data["visits"] = {
                "completed": summary.get("appointments", 0), "customer_count": summary.get("customers", 0),
            }
        if "cohorts" in include:
            data["cohorts"] = cohorts
        if "services" in include:
            data["services"] = services
        data["data_quality"] = {
            "complete": True, "excluded_rows": summary.get("data_issues", 0),
            "minimum_group_size": self.minimum_group_size,
        }
        return data, []

    def _compare_business_periods(self, args: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
        requested_minimum = int(args.get("minimum_group_size", self.minimum_group_size))
        minimum = max(self.minimum_group_size, requested_minimum)
        with self._connect() as con:
            previous = con.execute(
                """SELECT id,summary_json FROM agent_runs
                   WHERE status='completed' AND id<? ORDER BY id DESC LIMIT 1""", (self.snapshot_id,)
            ).fetchone()
            current = con.execute(
                "SELECT summary_json FROM agent_runs WHERE id=? AND status='completed'", (self.snapshot_id,)
            ).fetchone()
            if not current:
                raise ToolContractError("Comparison snapshot is not complete")
            if not previous:
                return {"comparison_snapshot_id": self.snapshot_id, "baseline_available": False}, [
                    "No previous completed snapshot exists."
                ]
            current_summary = json.loads(current["summary_json"] or "{}").get("summary", {})
            previous_summary = json.loads(previous["summary_json"] or "{}").get("summary", {})
            def cohort_counts(run_id: int) -> dict[str, int]:
                return {
                    row["cohort"]: row["count"] for row in con.execute(
                        """SELECT cohort,COUNT(*) AS count FROM cohort_snapshots
                           WHERE run_id=? GROUP BY cohort HAVING COUNT(*)>=?""", (run_id, minimum)
                    )
                }
            current_cohorts, previous_cohorts = cohort_counts(self.snapshot_id), cohort_counts(previous["id"])
        metrics = {}
        for key in ("customers", "appointments", "revenue", "aov"):
            current_value, prior_value = current_summary.get(key, 0), previous_summary.get(key, 0)
            metrics[key] = {
                "baseline": prior_value, "comparison": current_value,
                "absolute_delta": current_value - prior_value,
                "percent_delta": round((current_value - prior_value) / prior_value * 100, 1) if prior_value else None,
            }
        names = sorted(set(current_cohorts) | set(previous_cohorts))
        return {
            "baseline_snapshot_id": int(previous["id"]), "comparison_snapshot_id": self.snapshot_id,
            "baseline_available": True, "metrics": metrics,
            "cohort_deltas": [
                {
                    "cohort": cohort, "baseline": previous_cohorts.get(cohort, 0),
                    "comparison": current_cohorts.get(cohort, 0),
                    "absolute_delta": current_cohorts.get(cohort, 0) - previous_cohorts.get(cohort, 0),
                }
                for cohort in names
            ],
            "minimum_group_size": minimum,
        }, []

    def _list_growth_opportunities(self, args: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
        if args.get("status") != "policy_eligible":
            raise ToolContractError("Only policy_eligible opportunities may be listed")
        limit = max(1, min(int(args.get("limit", 12)), 12))
        objectives = {str(item).strip().casefold().replace("-", "_") for item in args.get("objectives", [])}
        with self._connect() as con:
            rows = con.execute(
                """SELECT id,cohort,service_family,offer_type,objective,audience_count,expected_value,
                          confidence,principal_risk,priority_score
                   FROM opportunities WHERE run_id=? ORDER BY priority_score DESC LIMIT 100""",
                (self.snapshot_id,),
            ).fetchall()
        eligible, suppressed = [], 0
        rows_to_consider = list(rows)
        objective_fallback = False
        if objectives:
            filtered = []
            for row in rows:
                searchable = " ".join((
                    str(row["objective"]), str(row["offer_type"]), str(row["cohort"])
                )).casefold().replace("-", "_")
                if any(term.replace("_", " ") in searchable or term in searchable for term in objectives):
                    filtered.append(row)
            # Objective language is advisory. Never hide all policy-eligible
            # opportunities merely because the model used a strategic synonym.
            if filtered:
                rows_to_consider = filtered
            else:
                objective_fallback = True
        for row in rows_to_consider:
            if row["audience_count"] < self.minimum_group_size:
                suppressed += 1
                continue
            offer = self._offer(row["offer_type"])
            if not offer:
                continue
            eligible.append({
                "opportunity_id": row["id"], "cohort": row["cohort"],
                "service_family": row["service_family"], "objective": row["objective"],
                "audience_count": row["audience_count"], "expected_value": row["expected_value"],
                "priority_score": row["priority_score"], "confidence": row["confidence"],
                "eligible_offer_ids": [offer["offer_id"]],
                "principal_risks": [row["principal_risk"]],
            })
            if len(eligible) == limit:
                break
        warnings = [f"{suppressed} small opportunities were privacy-suppressed."] if suppressed else []
        if objective_fallback:
            warnings.append(
                "No exact objective label matched; returned the ranked policy-eligible portfolio instead."
            )
        return {"opportunities": eligible, "suppressed_opportunity_count": suppressed}, warnings

    def _run_opportunity_analysis(self, args: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
        """Invoke the existing local Python opportunity engine for this snapshot."""
        limit = max(1, min(int(args.get("limit", 12)), 12))
        data, warnings = self._list_growth_opportunities({
            "status": "policy_eligible", "limit": limit, "objectives": [],
        })
        return {
            "analysis_engine": "local_python_deterministic_v1",
            "snapshot_id": self.snapshot_id,
            **data,
        }, warnings

    def _seasonal_policy_generator(self, args: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
        if args.get("event_status") != "active":
            raise ToolContractError("Only active seasonal events may generate opportunities")
        limit = max(1, min(int(args.get("limit", 3)), 6))
        from growth_agent.seasonal import campaign_candidate_for_snapshot, load_events

        events = load_events(self.db_path.parent / "seasonal_calendar.json")
        opportunities: list[dict[str, Any]] = []
        evaluated: list[dict[str, Any]] = []
        with self._connect() as con:
            run = con.execute(
                "SELECT summary_json FROM agent_runs WHERE id=? AND status='completed'",
                (self.snapshot_id,),
            ).fetchone()
            if not run:
                raise ToolContractError("Planning snapshot is not complete")
            summary = json.loads(run["summary_json"] or "{}").get("summary", {})
            try:
                as_of_date = datetime.fromisoformat(str(summary["as_of_date"])).date()
            except (KeyError, TypeError, ValueError) as exc:
                raise ToolContractError("Planning snapshot has no valid analysis date") from exc

            for event in events:
                status = event.planning_status(as_of_date)
                evaluated.append({
                    "event_id": event.event_id, "event_label": event.name,
                    "event_date": event.event_date.isoformat(), "status": status,
                })
                if status != "active" or len(opportunities) >= limit:
                    continue
                candidate = campaign_candidate_for_snapshot(
                    con, self.snapshot_id, event, as_of_date, rank=len(opportunities) + 1,
                )
                if not candidate or candidate["audience_count"] < self.minimum_group_size:
                    continue
                con.execute(
                    """INSERT INTO opportunities(
                           run_id,rank,selected,cohort,service_family,offer_type,objective,
                           audience_count,expected_value,priority_score,urgency,confidence,
                           rationale,principal_risk
                       ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                       ON CONFLICT(run_id,cohort,service_family,offer_type) DO UPDATE SET
                           audience_count=excluded.audience_count,
                           expected_value=excluded.expected_value,
                           priority_score=excluded.priority_score,
                           rationale=excluded.rationale,
                           principal_risk=excluded.principal_risk""",
                    (
                        self.snapshot_id, None, 0, candidate["cohort"], candidate["service_family"],
                        candidate["offer_type"], candidate["objective"], candidate["audience_count"],
                        candidate["expected_value"], candidate["priority_score"], 0.8, "medium",
                        f"{candidate['audience_count']} eligible customers match the active "
                        f"{event.name} service policy.", candidate["principal_risk"],
                    ),
                )
                row = con.execute(
                    """SELECT id FROM opportunities
                        WHERE run_id=? AND cohort=? AND service_family=? AND offer_type='seasonal'""",
                    (self.snapshot_id, candidate["cohort"], candidate["service_family"]),
                ).fetchone()
                opportunities.append({
                    "opportunity_id": int(row["id"]),
                    "cohort": candidate["cohort"],
                    "service_family": candidate["service_family"],
                    "objective": candidate["objective"],
                    "audience_count": candidate["audience_count"],
                    "expected_value": candidate["expected_value"],
                    "priority_score": candidate["priority_score"],
                    "confidence": "medium",
                    "eligible_offer_ids": [self._offer("seasonal")["offer_id"]],
                    "principal_risks": [candidate["principal_risk"]],
                    "seasonal_event": {
                        **{key: value for key, value in candidate["seasonal_event"].items() if key != "name"},
                        "event_label": candidate["seasonal_event"]["name"],
                    },
                })
        warnings = []
        if not events:
            warnings.append("No owner-configured seasonal events were found.")
        elif not opportunities:
            warnings.append("No active seasonal event produced a privacy-eligible opportunity.")
        return {
            "generator": "local_seasonal_policy_v1",
            "snapshot_id": self.snapshot_id,
            "events_evaluated": evaluated,
            "opportunities": opportunities,
        }, warnings

    def _inspect_opportunity(self, args: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
        opportunity_id = int(args.get("opportunity_id", 0))
        with self._connect() as con:
            row = con.execute(
                """SELECT * FROM opportunities WHERE id=? AND run_id=?""", (opportunity_id, self.snapshot_id)
            ).fetchone()
            if not row:
                raise ToolContractError("Opportunity does not exist in this planning snapshot")
            if row["audience_count"] < self.minimum_group_size:
                return {
                    "opportunity_id": opportunity_id, "suppressed": True,
                    "minimum_group_size": self.minimum_group_size,
                }, ["Opportunity details were suppressed because the audience is too small."]
            seasonal_event = None
            if row["offer_type"] == "seasonal":
                from growth_agent.seasonal import campaign_candidate_for_snapshot, load_events

                summary_row = con.execute(
                    "SELECT summary_json FROM agent_runs WHERE id=?", (self.snapshot_id,)
                ).fetchone()
                summary = json.loads(summary_row["summary_json"] or "{}").get("summary", {})
                as_of_date = datetime.fromisoformat(str(summary["as_of_date"])).date()
                event = next(
                    (item for item in load_events(self.db_path.parent / "seasonal_calendar.json")
                     if item.name == row["service_family"]),
                    None,
                )
                candidate = (
                    campaign_candidate_for_snapshot(con, self.snapshot_id, event, as_of_date, rank=1)
                    if event else None
                )
                audience_keys = set(candidate.get("audience_keys", [])) if candidate else set()
                all_features = con.execute(
                    """SELECT customer_key,days_since_last_visit,service_cycle_days,
                              lifetime_revenue,average_order_value
                         FROM customer_features WHERE run_id=?""",
                    (self.snapshot_id,),
                ).fetchall()
                feature_rows = [item for item in all_features if item["customer_key"] in audience_keys]
                seasonal_event = (
                    {
                        **{key: value for key, value in candidate["seasonal_event"].items() if key != "name"},
                        "event_label": candidate["seasonal_event"]["name"],
                    }
                    if candidate else None
                )
            else:
                feature_rows = con.execute(
                    """SELECT f.days_since_last_visit,f.service_cycle_days,f.lifetime_revenue,f.average_order_value
                       FROM customer_features f JOIN cohort_snapshots c
                         ON c.run_id=f.run_id AND c.customer_key=f.customer_key
                       WHERE f.run_id=? AND c.cohort=? AND f.primary_service=?""",
                    (self.snapshot_id, row["cohort"], row["service_family"]),
                ).fetchall()
            prior_campaigns = con.execute(
                """SELECT COUNT(*) AS total,
                          SUM(CASE WHEN c.status IN ('suggested','awaiting_approval') THEN 1 ELSE 0 END) AS active
                   FROM campaigns c JOIN opportunities o ON o.id=c.opportunity_id
                   WHERE o.cohort=? AND o.service_family=?""",
                (row["cohort"], row["service_family"]),
            ).fetchone()
        values = [item["lifetime_revenue"] for item in feature_rows]
        overdue = [
            round(item["days_since_last_visit"] / max(item["service_cycle_days"], 1), 2)
            for item in feature_rows
        ]
        offer = self._offer(row["offer_type"])
        result = {
            "opportunity_id": opportunity_id, "suppressed": False,
            "cohort": row["cohort"], "service_family": row["service_family"],
            "objective": row["objective"], "audience_count": row["audience_count"],
            "expected_value": row["expected_value"], "confidence": row["confidence"],
            "median_lifetime_value": round(statistics.median(values)) if values else 0,
            "median_cycle_multiple": statistics.median(overdue) if overdue else None,
            "campaign_history": {
                "matching_campaigns": prior_campaigns["total"] or 0,
                "currently_pending": prior_campaigns["active"] or 0,
            },
            "economics": {"status": "not_required_for_demo", "cash_discount_allowed": False},
            "capacity": {"status": "not_required_for_demo", "available_slots": None},
            "consent": {"status": "assumed_for_all_demo_customers"},
            "eligible_offers": [{"offer_id": offer.get("offer_id"), "expiry_days": offer.get("expiry_days")}],
            "principal_risks": [row["principal_risk"]],
        }
        if seasonal_event:
            result["seasonal_event"] = seasonal_event
        return result, []

    def _get_campaign_history(self, args: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
        objective, service = str(args.get("objective", "")), str(args.get("service_family", ""))
        limit = max(1, min(int(args.get("limit", 10)), 20))
        lookback = max(1, min(int(args.get("lookback_days", 180)), 730))
        with self._connect() as con:
            rows = con.execute(
                """SELECT c.id,c.status,c.owner_decision,c.created_at,c.audience_count,c.expected_value,
                          c.success_metric,c.offer_id
                   FROM campaigns c
                   WHERE c.objective=? AND c.service_family=?
                     AND c.created_at>=datetime('now', ?)
                   ORDER BY c.id DESC LIMIT ?""",
                (objective, service, f"-{lookback} days", limit),
            ).fetchall()
            history_fallback = False
            if not rows and service:
                rows = con.execute(
                    """SELECT c.id,c.status,c.owner_decision,c.created_at,c.audience_count,c.expected_value,
                              c.success_metric,c.offer_id
                       FROM campaigns c
                       WHERE c.service_family=? AND c.created_at>=datetime('now', ?)
                       ORDER BY c.id DESC LIMIT ?""",
                    (service, f"-{lookback} days", limit),
                ).fetchall()
                history_fallback = bool(rows)
        return {
            "objective": objective, "service_family": service, "lookback_days": lookback,
            "campaigns": [
                {
                    "campaign_id": row["id"], "status": row["status"],
                    "owner_decision": row["owner_decision"], "created_at": row["created_at"],
                    "audience_count": row["audience_count"], "expected_value": row["expected_value"],
                    "success_metric": row["success_metric"], "offer_id": row["offer_id"],
                    "outcomes": {"status": "not_ingested"},
                }
                for row in rows
            ],
        }, [
            *(["No exact objective label matched; returned service-family history."] if history_fallback else []),
            "Campaign outcome ingestion is not implemented.",
        ]

    @staticmethod
    def _band(value: float, boundaries: list[tuple[float, str]], fallback: str) -> str:
        for ceiling, label in boundaries:
            if value <= ceiling:
                return label
        return fallback

    def _sample_customer_behavior_profiles(
        self, args: dict[str, Any]
    ) -> tuple[dict[str, Any], list[str]]:
        opportunity_id = int(args.get("opportunity_id", 0))
        strategy = str(args.get("sample_strategy", ""))
        if strategy not in {"representative", "stratified", "highest_need"}:
            raise ToolContractError("Customer behavior sample strategy is invalid")
        allowed_dimensions = {
            "visit_frequency", "cycle_position", "value_band",
            "average_order_value_band", "recent_contact_count",
        }
        dimensions = [str(item) for item in args.get("dimensions", [])]
        if not dimensions or not set(dimensions).issubset(allowed_dimensions):
            raise ToolContractError("Customer behavior dimensions are invalid")
        limit = max(5, min(int(args.get("limit", 20)), 30))
        with self._connect() as con:
            opportunity = con.execute(
                "SELECT * FROM opportunities WHERE id=? AND run_id=?",
                (opportunity_id, self.snapshot_id),
            ).fetchone()
            if not opportunity:
                raise ToolContractError("Opportunity does not exist in this planning snapshot")
            if opportunity["audience_count"] < self.minimum_group_size:
                return {
                    "opportunity_id": opportunity_id, "suppressed": True,
                    "minimum_group_size": self.minimum_group_size, "profiles": [],
                }, ["Customer-level behavior was suppressed because the opportunity is too small."]
            rows = con.execute(
                """SELECT f.customer_key,f.visits,f.lifetime_revenue,f.average_order_value,
                          f.days_since_last_visit,f.service_cycle_days,
                          (SELECT COUNT(*) FROM campaign_recipients cr
                           JOIN campaigns campaign ON campaign.id=cr.campaign_id
                           WHERE cr.customer_key=f.customer_key
                             AND campaign.created_at>=datetime('now','-30 days')) AS recent_contacts
                   FROM customer_features f JOIN cohort_snapshots c
                     ON c.run_id=f.run_id AND c.customer_key=f.customer_key
                   WHERE f.run_id=? AND c.cohort=? AND f.primary_service=?""",
                (self.snapshot_id, opportunity["cohort"], opportunity["service_family"]),
            ).fetchall()

        candidates = []
        for row in rows:
            cycle_multiple = row["days_since_last_visit"] / max(row["service_cycle_days"], 1)
            profile = {
                "profile_ref": "profile_" + hashlib.sha256(
                    f"{self._profile_salt}|{row['customer_key']}".encode()
                ).hexdigest()[:12],
                "cohort": opportunity["cohort"],
                "service_family": opportunity["service_family"],
                "visit_frequency_band": self._band(
                    row["visits"], [(1, "one_visit"), (3, "two_to_three"), (6, "four_to_six")],
                    "seven_plus",
                ),
                "days_since_visit_band": self._band(
                    row["days_since_last_visit"],
                    [(30, "0_30_days"), (60, "31_60_days"), (90, "61_90_days"), (180, "91_180_days")],
                    "over_180_days",
                ),
                "cycle_position_band": self._band(
                    cycle_multiple,
                    [(0.84, "before_due"), (1.0, "due"), (1.49, "overdue")],
                    "highly_overdue",
                ),
                "average_order_value_band": self._band(
                    row["average_order_value"],
                    [(499, "under_INR_500"), (999, "INR_500_999"), (1999, "INR_1000_1999"),
                     (4999, "INR_2000_4999")], "INR_5000_plus",
                ),
                "lifetime_value_band": self._band(
                    row["lifetime_revenue"],
                    [(999, "under_INR_1000"), (4999, "INR_1000_4999"),
                     (9999, "INR_5000_9999"), (24999, "INR_10000_24999")],
                    "INR_25000_plus",
                ),
                "recent_contact_count_30d": min(int(row["recent_contacts"] or 0), 3),
            }
            sampling_key = hashlib.sha256(
                f"{self._profile_salt}|sample|{row['customer_key']}".encode()
            ).hexdigest()
            candidates.append((profile, cycle_multiple, sampling_key))

        if strategy == "highest_need":
            candidates.sort(key=lambda item: (-item[1], item[2]))
        elif strategy == "stratified":
            candidates.sort(key=lambda item: (
                item[0]["cycle_position_band"], item[0]["lifetime_value_band"], item[2]
            ))
            strata: dict[tuple[str, str], list[tuple[dict[str, Any], float, str]]] = {}
            for item in candidates:
                key = (item[0]["cycle_position_band"], item[0]["lifetime_value_band"])
                strata.setdefault(key, []).append(item)
            candidates = []
            while strata and len(candidates) < limit:
                for key in sorted(list(strata)):
                    candidates.append(strata[key].pop(0))
                    if not strata[key]:
                        del strata[key]
                    if len(candidates) == limit:
                        break
        else:
            candidates.sort(key=lambda item: item[2])

        profiles = [item[0] for item in candidates[:limit]]
        return {
            "opportunity_id": opportunity_id, "suppressed": False,
            "sample_strategy": strategy, "requested_dimensions": dimensions,
            "population_count": opportunity["audience_count"], "sampled_count": len(profiles),
            "profile_reference_scope": "this_planning_run_only",
            "profiles": profiles,
        }, [
            "Profiles are pseudonymous behavioral features, not identities or delivery recipients.",
            "Monetary and timing values are banded to reduce re-identification risk.",
        ]
