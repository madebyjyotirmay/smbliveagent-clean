from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
import logging
from typing import Any

from .config import PlanningConfig
from .contracts import (
    CritiqueReport, GrowthPlanDraft, PlanDecision, PlanningBrief, PlanningRequest, PlanningRunResult,
)
from .critic import GeminiCritic
from .errors import PlannerDisabled, PlanningError
from .materializer import CampaignMaterializer
from .planner import GeminiPlanner
from .prompts import CRITIC_VERSION, PLANNER_VERSION
from .repositories import PlanningRepository
from .tools import PlanningToolRegistry
from .validator import PlanValidator


logger = logging.getLogger(__name__)


class PlanningOrchestrator:
    def __init__(
        self, repository: PlanningRepository, config: PlanningConfig | None = None,
        planner: Any | None = None, critic: Any | None = None,
        validator: PlanValidator | None = None, materializer: CampaignMaterializer | None = None,
    ):
        self.repository = repository
        self.config = config or PlanningConfig.from_env()
        self.planner = planner or GeminiPlanner(self.config)
        self.critic = critic or GeminiCritic(self.config)
        self.validator = validator or PlanValidator()
        self.materializer = materializer or CampaignMaterializer(repository.db_path)

    def run(self, request: PlanningRequest) -> PlanningRunResult:
        if not self.config.enabled:
            raise PlannerDisabled("Set PROACTIVE_PLANNER_ENABLED=1 to enable model-led planning")
        snapshot_id = request.snapshot_id or self.repository.latest_snapshot_id()
        if not self.repository.snapshot_exists(snapshot_id):
            raise ValueError("Planning requires a completed analytical snapshot")
        inputs = self.repository.brief_inputs(snapshot_id)
        policy_version = request.policy_version or inputs["policy_version"]
        if not request.force_review:
            recalled = self.repository.recall_for_snapshot(snapshot_id, policy_version)
            if recalled:
                return recalled
        plan_id = self.repository.create_run(
            snapshot_id, request.trigger_type.value, PLANNER_VERSION, CRITIC_VERSION,
            self.config.model, policy_version,
        )
        registry = PlanningToolRegistry(
            self.repository.db_path, snapshot_id, self.config.minimum_group_size,
        )
        brief = PlanningBrief(
            planning_run_id=plan_id,
            snapshot_id=snapshot_id,
            trigger={
                "type": request.trigger_type.value,
                "requested_at": request.requested_at or datetime.now(timezone.utc).isoformat(),
                "source_trigger": inputs["source_trigger"],
            },
            snapshot_summary={
                "summary": inputs["summary"], "cohorts": inputs["cohorts"],
                "service_mix": inputs["service_mix"],
            },
            change_summary=inputs["changes"],
            policy_summary={
                "policy_version": policy_version, "max_initiatives": self.config.max_initiatives,
                "customer_identity_access": False, "external_delivery": False,
                "marketing_consent": "assumed_for_all_demo_customers",
                "capacity_check_required": False,
                "service_economics_check_required": False,
            },
            prior_plan_summary=inputs["prior_plan"],
            owner_preference_summary=[],
            known_data_gaps=[],
            available_tools=registry.names,
            limits={
                "max_tool_rounds": self.config.max_tool_rounds,
                "max_initiatives": self.config.max_initiatives,
                "minimum_group_size": self.config.minimum_group_size,
                "max_repair_turns": 1,
            },
        )
        stage = "investigation"
        logger.info(
            "Planning run started plan_id=%s snapshot_id=%s trigger=%s model=%s",
            plan_id, snapshot_id, request.trigger_type.value, self.config.model,
        )
        try:
            plan = self.planner.investigate(brief, registry, self.repository)
            stage = "critique"
            evidence = self.repository.evidence(plan_id)
            critique = self.critic.review(plan, brief, evidence)
            stage = "validation"
            validation = self.validator.validate(
                plan, critique, evidence, policy_version, snapshot_id, self.config.max_initiatives,
            )
            if not validation.valid and validation.repairable:
                stage = "repair"
                plan = self.planner.repair(
                    plan,
                    critique.to_dict(),
                    [asdict(item) for item in validation.violations],
                    [item.model_payload() for item in evidence],
                    self.validator.allowed_ids(evidence),
                )
                critique = self.critic.review(plan, brief, evidence)
                stage = "revalidation"
                validation = self.validator.validate(
                    plan, critique, evidence, policy_version, snapshot_id, self.config.max_initiatives,
                )
            if not validation.valid:
                return self.repository.persist_plan(
                    plan_id, plan, critique, validation, [], "blocked",
                )
            campaign_ids = []
            if plan.decision == PlanDecision.ACT:
                stage = "materialization"
                campaign_ids = self.materializer.materialize(snapshot_id, plan)
            status = "awaiting_owner" if campaign_ids or plan.owner_questions else "monitoring"
            logger.info(
                "Planning run completed plan_id=%s status=%s campaign_count=%s",
                plan_id, status, len(campaign_ids),
            )
            return self.repository.persist_plan(
                plan_id, plan, critique, validation, campaign_ids, status,
            )
        except PlanningError as exc:
            logger.error(
                "Planning run failed plan_id=%s snapshot_id=%s stage=%s category=%s error=%s",
                plan_id, snapshot_id, stage, exc.category, exc,
            )
            return self.repository.record_failure(plan_id, exc.category, str(exc))
        except Exception as exc:
            logger.exception(
                "Planning run failed unexpectedly plan_id=%s snapshot_id=%s stage=%s error_type=%s",
                plan_id, snapshot_id, stage, type(exc).__name__,
            )
            return self.repository.record_failure(plan_id, "persistence_error", str(exc))
