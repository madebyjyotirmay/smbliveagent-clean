from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .contracts import CritiqueReport, GrowthPlanDraft, PlanningRunResult, ToolResult, ValidationReport


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


PLANNING_SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS growth_plans (
  id INTEGER PRIMARY KEY,
  snapshot_run_id INTEGER NOT NULL REFERENCES agent_runs(id),
  trigger_type TEXT NOT NULL,
  prompt_version TEXT NOT NULL,
  critic_prompt_version TEXT NOT NULL,
  model_version TEXT NOT NULL,
  policy_version TEXT NOT NULL,
  status TEXT NOT NULL,
  decision TEXT,
  executive_summary TEXT,
  plan_json TEXT,
  critique_json TEXT,
  validation_json TEXT,
  error_category TEXT,
  error TEXT,
  next_review_type TEXT,
  next_review_value TEXT,
  started_at TEXT NOT NULL,
  completed_at TEXT
);
CREATE TABLE IF NOT EXISTS planning_tool_calls (
  id INTEGER PRIMARY KEY,
  plan_id INTEGER NOT NULL REFERENCES growth_plans(id),
  round_number INTEGER NOT NULL,
  call_id TEXT,
  tool_name TEXT NOT NULL,
  arguments_json TEXT NOT NULL,
  arguments_fingerprint TEXT NOT NULL,
  result_id TEXT NOT NULL UNIQUE,
  result_json TEXT NOT NULL,
  warnings_json TEXT NOT NULL,
  status TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS plan_observations (
  id INTEGER PRIMARY KEY, plan_id INTEGER NOT NULL REFERENCES growth_plans(id),
  claim TEXT NOT NULL, confidence TEXT NOT NULL, evidence_refs_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS plan_hypotheses (
  id INTEGER PRIMARY KEY, plan_id INTEGER NOT NULL REFERENCES growth_plans(id),
  hypothesis_key TEXT NOT NULL, statement TEXT NOT NULL, test TEXT NOT NULL,
  evidence_for_json TEXT NOT NULL, evidence_against_json TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'untested'
);
CREATE TABLE IF NOT EXISTS plan_initiatives (
  id INTEGER PRIMARY KEY, plan_id INTEGER NOT NULL REFERENCES growth_plans(id),
  rank INTEGER NOT NULL, opportunity_id INTEGER NOT NULL, offer_id TEXT NOT NULL,
  objective TEXT NOT NULL, rationale TEXT NOT NULL, success_metric TEXT NOT NULL,
  observation_days INTEGER NOT NULL, dependencies_json TEXT NOT NULL,
  stop_conditions_json TEXT NOT NULL, risks_json TEXT NOT NULL,
  message_template TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'awaiting_owner',
  campaign_id INTEGER REFERENCES campaigns(id), UNIQUE(plan_id, rank)
);
CREATE TABLE IF NOT EXISTS plan_rejections (
  id INTEGER PRIMARY KEY, plan_id INTEGER NOT NULL REFERENCES growth_plans(id),
  opportunity_id INTEGER NOT NULL, reason TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS owner_questions (
  id INTEGER PRIMARY KEY, plan_id INTEGER NOT NULL REFERENCES growth_plans(id),
  question TEXT NOT NULL, required_field TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open', answer TEXT, created_at TEXT NOT NULL, answered_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_growth_plans_snapshot ON growth_plans(snapshot_run_id, id DESC);
"""


class PlanningRepository:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)

    def connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.db_path)
        con.row_factory = sqlite3.Row
        con.executescript(PLANNING_SCHEMA)
        return con

    def latest_snapshot_id(self) -> int:
        with self.connect() as con:
            row = con.execute(
                "SELECT id FROM agent_runs WHERE status='completed' ORDER BY id DESC LIMIT 1"
            ).fetchone()
        if not row:
            raise ValueError("No completed analytical run is available for planning")
        return int(row["id"])

    def snapshot_exists(self, snapshot_id: int) -> bool:
        with self.connect() as con:
            row = con.execute(
                "SELECT 1 FROM agent_runs WHERE id=? AND status='completed'", (snapshot_id,)
            ).fetchone()
        return bool(row)

    def create_run(
        self, snapshot_id: int, trigger_type: str, prompt_version: str,
        critic_prompt_version: str, model: str, policy_version: str,
    ) -> int:
        with self.connect() as con:
            plan_id = con.execute(
                """INSERT INTO growth_plans(
                       snapshot_run_id,trigger_type,prompt_version,critic_prompt_version,
                       model_version,policy_version,status,started_at
                   ) VALUES(?,?,?,?,?,?,?,?)""",
                (
                    snapshot_id, trigger_type, prompt_version, critic_prompt_version,
                    model, policy_version, "running", utc_now(),
                ),
            ).lastrowid
        return int(plan_id)

    def recall_for_snapshot(self, snapshot_id: int, policy_version: str) -> PlanningRunResult | None:
        with self.connect() as con:
            row = con.execute(
                """SELECT id,status,executive_summary FROM growth_plans
                   WHERE snapshot_run_id=? AND policy_version=?
                     AND status IN ('awaiting_owner','materialized','monitoring')
                   ORDER BY id DESC LIMIT 1""",
                (snapshot_id, policy_version),
            ).fetchone()
            if not row:
                return None
            campaigns = [
                item["campaign_id"] for item in con.execute(
                    "SELECT campaign_id FROM plan_initiatives WHERE plan_id=? AND campaign_id IS NOT NULL",
                    (row["id"],),
                )
            ]
            questions = [
                item["id"] for item in con.execute(
                    "SELECT id FROM owner_questions WHERE plan_id=? AND status='open'", (row["id"],)
                )
            ]
        return PlanningRunResult(
            run_id=row["id"], status="recalled", plan_id=row["id"], campaign_ids=campaigns,
            owner_question_ids=questions, summary=row["executive_summary"] or "Existing plan recalled.",
        )

    def brief_inputs(self, snapshot_id: int) -> dict[str, Any]:
        with self.connect() as con:
            row = con.execute(
                "SELECT summary_json,policy_version,trigger FROM agent_runs WHERE id=?", (snapshot_id,)
            ).fetchone()
            if not row:
                raise ValueError("Analytical snapshot was not found")
            summary = json.loads(row["summary_json"] or "{}")
            previous = con.execute(
                """SELECT decision,executive_summary,next_review_type,next_review_value
                   FROM growth_plans WHERE status IN ('awaiting_owner','materialized')
                   ORDER BY id DESC LIMIT 1"""
            ).fetchone()
        return {
            "summary": summary.get("summary", {}),
            "cohorts": summary.get("cohorts", []),
            "service_mix": summary.get("service_mix", []),
            "changes": summary.get("cohort_changes", {}),
            "policy_version": row["policy_version"],
            "source_trigger": row["trigger"],
            "prior_plan": dict(previous) if previous else None,
        }

    def record_tool_result(
        self, plan_id: int, round_number: int, call_id: str | None,
        arguments: dict[str, Any], result: ToolResult,
    ) -> None:
        with self.connect() as con:
            con.execute(
                """INSERT INTO planning_tool_calls(
                       plan_id,round_number,call_id,tool_name,arguments_json,arguments_fingerprint,
                       result_id,result_json,warnings_json,status,created_at
                   ) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    plan_id, round_number, call_id, result.tool_name,
                    json.dumps(arguments, sort_keys=True), result.arguments_fingerprint,
                    result.result_id, json.dumps(result.data, sort_keys=True),
                    json.dumps(result.warnings), "completed", utc_now(),
                ),
            )

    def evidence(self, plan_id: int) -> list[ToolResult]:
        with self.connect() as con:
            rows = con.execute(
                """SELECT result_id,tool_name,arguments_fingerprint,result_json,warnings_json,
                          gp.snapshot_run_id,ptc.created_at
                   FROM planning_tool_calls ptc JOIN growth_plans gp ON gp.id=ptc.plan_id
                   WHERE plan_id=? ORDER BY ptc.id""",
                (plan_id,),
            ).fetchall()
        return [
            ToolResult(
                result_id=row["result_id"], tool_name=row["tool_name"],
                arguments_fingerprint=row["arguments_fingerprint"], data=json.loads(row["result_json"]),
                warnings=json.loads(row["warnings_json"]), generated_at=row["created_at"],
                source_snapshot_id=row["snapshot_run_id"],
            )
            for row in rows
        ]

    def persist_plan(
        self, plan_id: int, plan: GrowthPlanDraft, critique: CritiqueReport,
        validation: ValidationReport, campaign_ids: list[int], status: str,
    ) -> PlanningRunResult:
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            con.execute("DELETE FROM plan_observations WHERE plan_id=?", (plan_id,))
            con.execute("DELETE FROM plan_hypotheses WHERE plan_id=?", (plan_id,))
            con.execute("DELETE FROM plan_initiatives WHERE plan_id=?", (plan_id,))
            con.execute("DELETE FROM plan_rejections WHERE plan_id=?", (plan_id,))
            con.execute("DELETE FROM owner_questions WHERE plan_id=?", (plan_id,))
            for item in plan.observations:
                con.execute(
                    "INSERT INTO plan_observations(plan_id,claim,confidence,evidence_refs_json) VALUES(?,?,?,?)",
                    (plan_id, item.claim, item.confidence, json.dumps(item.evidence_refs)),
                )
            for item in plan.hypotheses:
                con.execute(
                    """INSERT INTO plan_hypotheses(
                           plan_id,hypothesis_key,statement,test,evidence_for_json,evidence_against_json
                       ) VALUES(?,?,?,?,?,?)""",
                    (
                        plan_id, item.id, item.statement, item.test,
                        json.dumps(item.evidence_for), json.dumps(item.evidence_against),
                    ),
                )
            for index, item in enumerate(plan.initiatives):
                con.execute(
                    """INSERT INTO plan_initiatives(
                           plan_id,rank,opportunity_id,offer_id,objective,rationale,success_metric,
                           observation_days,dependencies_json,stop_conditions_json,risks_json,
                           message_template,campaign_id
                       ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        plan_id, item.rank, item.opportunity_id, item.offer_id, item.objective,
                        item.rationale, item.success_metric, item.observation_days,
                        json.dumps(item.dependencies), json.dumps(item.stop_conditions),
                        json.dumps(item.principal_risks), item.message_template,
                        campaign_ids[index] if index < len(campaign_ids) else None,
                    ),
                )
            for item in plan.rejected_opportunities:
                con.execute(
                    "INSERT INTO plan_rejections(plan_id,opportunity_id,reason) VALUES(?,?,?)",
                    (plan_id, item["opportunity_id"], item["reason"]),
                )
            owner_question_ids = []
            for item in plan.owner_questions:
                question_id = con.execute(
                    """INSERT INTO owner_questions(plan_id,question,required_field,created_at)
                       VALUES(?,?,?,?)""",
                    (plan_id, item["question"], item["required_field"], utc_now()),
                ).lastrowid
                owner_question_ids.append(int(question_id))
            con.execute(
                """UPDATE growth_plans SET status=?,decision=?,executive_summary=?,plan_json=?,
                          critique_json=?,validation_json=?,next_review_type=?,next_review_value=?,completed_at=?
                   WHERE id=?""",
                (
                    status, plan.decision.value, plan.executive_summary,
                    json.dumps(plan.to_dict()), json.dumps(critique.to_dict()),
                    json.dumps(validation.to_dict()), plan.next_review_trigger.get("type"),
                    plan.next_review_trigger.get("value"), utc_now(), plan_id,
                ),
            )
        return PlanningRunResult(
            run_id=plan_id, status=status, plan_id=plan_id, campaign_ids=campaign_ids,
            owner_question_ids=owner_question_ids, summary=plan.executive_summary,
        )

    def record_failure(self, plan_id: int, category: str, error: str) -> PlanningRunResult:
        safe_error = error[:1000]
        with self.connect() as con:
            con.execute(
                """UPDATE growth_plans SET status='failed',error_category=?,error=?,completed_at=?
                   WHERE id=?""",
                (category, safe_error, utc_now(), plan_id),
            )
        return PlanningRunResult(
            run_id=plan_id, status="failed", plan_id=plan_id, campaign_ids=[],
            owner_question_ids=[], summary=f"Planning failed safely: {safe_error}",
        )

    def get_plan(self, plan_id: int) -> dict[str, Any] | None:
        with self.connect() as con:
            row = con.execute("SELECT * FROM growth_plans WHERE id=?", (plan_id,)).fetchone()
            if not row:
                return None
            tool_rows = con.execute(
                """SELECT round_number,call_id,tool_name,arguments_json,result_id,result_json,
                          warnings_json,status,created_at
                   FROM planning_tool_calls WHERE plan_id=? ORDER BY round_number,id""",
                (plan_id,),
            ).fetchall()
            initiatives = con.execute(
                """SELECT id,rank,opportunity_id,offer_id,objective,rationale,success_metric,
                          observation_days,dependencies_json,stop_conditions_json,risks_json,
                          message_template,status,campaign_id
                   FROM plan_initiatives WHERE plan_id=? ORDER BY rank""",
                (plan_id,),
            ).fetchall()
            questions = con.execute(
                """SELECT id,question,required_field,status,answer,created_at,answered_at
                   FROM owner_questions WHERE plan_id=? ORDER BY id""",
                (plan_id,),
            ).fetchall()
            rejections = con.execute(
                """SELECT opportunity_id,reason FROM plan_rejections
                   WHERE plan_id=? ORDER BY id""",
                (plan_id,),
            ).fetchall()
        payload = dict(row)
        for field in ("plan_json", "critique_json", "validation_json"):
            payload[field.removesuffix("_json")] = json.loads(payload.pop(field) or "null")
        payload["tool_calls"] = [
            {
                **{key: item[key] for key in (
                    "round_number", "call_id", "tool_name", "result_id", "status", "created_at"
                )},
                "arguments": json.loads(item["arguments_json"]),
                "result": json.loads(item["result_json"]),
                "warnings": json.loads(item["warnings_json"]),
            }
            for item in tool_rows
        ]
        payload["initiatives"] = [
            {
                **{key: item[key] for key in (
                    "id", "rank", "opportunity_id", "offer_id", "objective", "rationale",
                    "success_metric", "observation_days", "message_template", "status", "campaign_id",
                )},
                "dependencies": json.loads(item["dependencies_json"]),
                "stop_conditions": json.loads(item["stop_conditions_json"]),
                "risks": json.loads(item["risks_json"]),
            }
            for item in initiatives
        ]
        payload["owner_questions"] = [dict(item) for item in questions]
        payload["rejected_opportunities"] = [dict(item) for item in rejections]
        return payload

    def latest_successful_plan(self) -> dict[str, Any] | None:
        """Return the newest persisted plan with a model-produced plan body."""
        with self.connect() as con:
            row = con.execute(
                """SELECT id FROM growth_plans
                   WHERE completed_at IS NOT NULL AND plan_json IS NOT NULL
                   ORDER BY id DESC LIMIT 1"""
            ).fetchone()
        return self.get_plan(int(row["id"])) if row else None

    def plan_for_campaign(self, campaign_id: int) -> dict[str, Any] | None:
        """Resolve the exact persisted plan that materialized a campaign."""
        with self.connect() as con:
            row = con.execute(
                """SELECT plan_id FROM plan_initiatives
                   WHERE campaign_id=? ORDER BY id DESC LIMIT 1""",
                (campaign_id,),
            ).fetchone()
        return self.get_plan(int(row["plan_id"])) if row else None

    def latest_plan(self, snapshot_id: int | None = None) -> dict[str, Any] | None:
        with self.connect() as con:
            if snapshot_id is None:
                row = con.execute("SELECT id FROM growth_plans ORDER BY id DESC LIMIT 1").fetchone()
            else:
                row = con.execute(
                    "SELECT id FROM growth_plans WHERE snapshot_run_id=? ORDER BY id DESC LIMIT 1",
                    (snapshot_id,),
                ).fetchone()
        return self.get_plan(int(row["id"])) if row else None

    def list_plans(self, limit: int = 20) -> list[dict[str, Any]]:
        with self.connect() as con:
            rows = con.execute(
                """SELECT id,snapshot_run_id,trigger_type,model_version,policy_version,status,decision,
                          executive_summary,error_category,error,next_review_type,next_review_value,
                          started_at,completed_at
                   FROM growth_plans ORDER BY id DESC LIMIT ?""",
                (max(1, min(limit, 100)),),
            ).fetchall()
        return [dict(row) for row in rows]
