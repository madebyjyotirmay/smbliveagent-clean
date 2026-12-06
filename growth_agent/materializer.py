from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .contracts import GrowthPlanDraft


class CampaignMaterializer:
    """Resolve customer-level eligibility locally after a plan has passed validation."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)

    def materialize(self, snapshot_id: int, plan: GrowthPlanDraft) -> list[int]:
        from agent_runtime import (
            CAMPAIGN_STALE_DAYS, campaign_audience, delivery_readiness, now, persist_recipients,
        )
        from planning_files.server import campaign_from_opportunity, validate_message_against_offer

        con = sqlite3.connect(self.db_path)
        con.row_factory = sqlite3.Row
        campaign_ids: list[int] = []
        try:
            con.execute("BEGIN IMMEDIATE")
            for initiative in sorted(plan.initiatives, key=lambda item: item.rank):
                row = con.execute(
                    "SELECT * FROM opportunities WHERE id=? AND run_id=?",
                    (initiative.opportunity_id, snapshot_id),
                ).fetchone()
                if not row:
                    raise ValueError("Validated opportunity is no longer available")
                opportunity = dict(row)
                if row["offer_type"] == "seasonal":
                    from growth_agent.seasonal import campaign_candidate_for_snapshot, load_events

                    summary_row = con.execute(
                        "SELECT summary_json FROM agent_runs WHERE id=?", (snapshot_id,)
                    ).fetchone()
                    summary = json.loads(summary_row["summary_json"] or "{}").get("summary", {})
                    as_of_date = datetime.fromisoformat(str(summary["as_of_date"])).date()
                    event = next(
                        (item for item in load_events(self.db_path.parent / "seasonal_calendar.json")
                         if item.name == row["service_family"]),
                        None,
                    )
                    seasonal = (
                        campaign_candidate_for_snapshot(con, snapshot_id, event, as_of_date, rank=initiative.rank)
                        if event else None
                    )
                    if not seasonal:
                        raise ValueError("Validated seasonal opportunity is no longer active")
                    audience_keys = seasonal["audience_keys"]
                    opportunity.update({
                        "eligible_cohorts": seasonal["eligible_cohorts"],
                        "eligible_services": seasonal["eligible_services"],
                        "seasonal_event": seasonal["seasonal_event"],
                    })
                else:
                    audience_keys = [
                        item["customer_key"] for item in con.execute(
                            """SELECT f.customer_key FROM customer_features f JOIN cohort_snapshots c
                                 ON c.run_id=f.run_id AND c.customer_key=f.customer_key
                               WHERE f.run_id=? AND c.cohort=? AND f.primary_service=?
                               ORDER BY f.customer_key""",
                            (snapshot_id, row["cohort"], row["service_family"]),
                        )
                    ]
                opportunity.update({"rank": initiative.rank, "audience_keys": audience_keys})
                envelope = campaign_from_opportunity(opportunity)
                if not envelope or envelope["offer_id"] != initiative.offer_id:
                    raise ValueError("Validated offer no longer matches deterministic policy")
                message = validate_message_against_offer(initiative.message_template, envelope["offer"])
                campaign = {
                    **envelope, "message": message, "objective": initiative.objective,
                    "success_metric": initiative.success_metric,
                    "principal_risk": "; ".join(initiative.principal_risks),
                    "source": "Gemini proactive plan — deterministically validated",
                }
                analysis = {"_all_candidates": []}
                fingerprint, audience_count = campaign_audience(analysis, campaign)
                readiness = delivery_readiness(con, audience_keys)
                existing = con.execute(
                    """SELECT id,owner_decision FROM campaigns
                       WHERE fingerprint=? AND status IN ('suggested','awaiting_approval')""",
                    (fingerprint,),
                ).fetchone()
                if existing:
                    campaign_id = int(existing["id"])
                    if existing["owner_decision"] != "edited":
                        con.execute(
                            "UPDATE campaigns SET message=?,source=?,updated_at=? WHERE id=?",
                            (message, campaign["source"], now(), campaign_id),
                        )
                else:
                    campaign_id = int(con.execute(
                        """INSERT INTO campaigns(
                               run_id,status,cohort,objective,offer,channel,message,source,created_at,
                               fingerprint,service_family,audience_count,original_message,updated_at,
                               opportunity_id,offer_id,expiry_days,fixed_discount_pct,expected_value,
                               priority_score,success_metric,principal_risk,eligible_count,suppressed_count,
                               delivery_readiness,suppression_summary_json,stale_after
                           ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (
                            snapshot_id, "suggested", campaign["cohort"], campaign["objective"],
                            campaign["offer"], campaign["channel"], message, campaign["source"], now(),
                            fingerprint, campaign["service_family"], audience_count, envelope["message"], now(),
                            initiative.opportunity_id, initiative.offer_id, campaign["expiry_days"],
                            campaign["fixed_discount_pct"], campaign["expected_value"], campaign["priority_score"],
                            initiative.success_metric, campaign["principal_risk"], readiness["delivery_eligible"],
                            audience_count - readiness["delivery_eligible"], readiness["delivery_readiness"],
                            json.dumps({key: value for key, value in readiness.items() if not key.startswith("_")}),
                            (datetime.now(timezone.utc) + timedelta(days=CAMPAIGN_STALE_DAYS)).isoformat(),
                        ),
                    ).lastrowid)
                    persist_recipients(con, campaign_id, campaign, readiness)
                con.execute(
                    "INSERT OR IGNORE INTO run_campaigns(run_id,campaign_id,rank) VALUES(?,?,?)",
                    (snapshot_id, campaign_id, initiative.rank),
                )
                campaign_ids.append(campaign_id)
            con.commit()
            return campaign_ids
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()
