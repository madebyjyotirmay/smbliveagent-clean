from __future__ import annotations

from pathlib import Path
from typing import Any

from .config import PlanningConfig
from .contracts import PlanningRequest, TriggerType
from .orchestrator import PlanningOrchestrator
from .repositories import PlanningRepository


def run_proactive_planning(
    db_path: Path, payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload = payload or {}
    try:
        trigger = TriggerType(payload.get("trigger_type", "monday_review"))
    except ValueError as exc:
        raise ValueError("Unsupported planning trigger type") from exc
    request = PlanningRequest(
        trigger_type=trigger,
        snapshot_id=int(payload["snapshot_id"]) if payload.get("snapshot_id") is not None else None,
        policy_version=payload.get("policy_version"),
        force_review=bool(payload.get("force_review", False)),
        feedback_event_id=payload.get("feedback_event_id"),
    )
    repository = PlanningRepository(db_path)
    return PlanningOrchestrator(repository, PlanningConfig.from_env()).run(request).to_dict()


def list_plans(db_path: Path, limit: int = 20) -> dict[str, Any]:
    return {"plans": PlanningRepository(db_path).list_plans(limit)}


def get_plan(db_path: Path, plan_id: int) -> dict[str, Any]:
    plan = PlanningRepository(db_path).get_plan(plan_id)
    if plan is None:
        raise ValueError("Planning run was not found")
    return plan


def latest_plan(db_path: Path, snapshot_id: int | None = None) -> dict[str, Any]:
    return PlanningRepository(db_path).latest_plan(snapshot_id) or {}
