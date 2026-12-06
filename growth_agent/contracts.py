from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
import logging
from typing import Any, Literal

from .errors import InvalidModelOutput


logger = logging.getLogger(__name__)


class TriggerType(StrEnum):
    MONDAY_REVIEW = "monday_review"
    MATERIAL_SNAPSHOT = "material_snapshot"
    OWNER_FEEDBACK = "owner_feedback"
    POLICY_COMPLETED = "policy_completed"
    OUTCOME_WINDOW_CLOSED = "outcome_window_closed"


class PlanDecision(StrEnum):
    ACT = "act"
    MONITOR = "monitor"
    ASK_OWNER = "ask_owner"
    NO_ACTION = "no_action"


@dataclass(frozen=True)
class PlanningRequest:
    trigger_type: TriggerType
    snapshot_id: int | None = None
    requested_at: str | None = None
    policy_version: str | None = None
    force_review: bool = False
    feedback_event_id: int | None = None


@dataclass(frozen=True)
class PlanningBrief:
    planning_run_id: int
    snapshot_id: int
    trigger: dict[str, Any]
    snapshot_summary: dict[str, Any]
    change_summary: dict[str, Any]
    policy_summary: dict[str, Any]
    prior_plan_summary: dict[str, Any] | None
    owner_preference_summary: list[dict[str, Any]]
    known_data_gaps: list[str]
    available_tools: list[str]
    limits: dict[str, int]


@dataclass(frozen=True)
class ToolResult:
    result_id: str
    tool_name: str
    arguments_fingerprint: str
    data: dict[str, Any]
    generated_at: str
    source_snapshot_id: int
    warnings: list[str] = field(default_factory=list)

    def model_payload(self) -> dict[str, Any]:
        return {
            "result_id": self.result_id,
            "tool_name": self.tool_name,
            "data": self.data,
            "warnings": self.warnings,
        }


@dataclass(frozen=True)
class Observation:
    claim: str
    evidence_refs: list[str]
    confidence: Literal["low", "medium", "high"]


@dataclass(frozen=True)
class Hypothesis:
    id: str
    statement: str
    evidence_for: list[str]
    evidence_against: list[str]
    test: str


@dataclass(frozen=True)
class InitiativeDraft:
    rank: int
    opportunity_id: int
    objective: str
    offer_id: str
    dependencies: list[str]
    rationale: str
    success_metric: str
    observation_days: int
    stop_conditions: list[str]
    principal_risks: list[str]
    message_template: str


@dataclass(frozen=True)
class GrowthPlanDraft:
    plan_version: Literal["growth-plan-v1"]
    executive_summary: str
    observations: list[Observation]
    hypotheses: list[Hypothesis]
    decision: PlanDecision
    initiatives: list[InitiativeDraft]
    rejected_opportunities: list[dict[str, Any]]
    owner_questions: list[dict[str, Any]]
    next_review_trigger: dict[str, str]

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["decision"] = self.decision.value
        return result

    @classmethod
    def from_dict(cls, value: Any) -> "GrowthPlanDraft":
        required = {
            "plan_version", "executive_summary", "observations", "hypotheses", "decision",
            "initiatives", "rejected_opportunities", "owner_questions", "next_review_trigger",
        }
        if not isinstance(value, dict):
            logger.error(
                "GrowthPlan contract mismatch: expected object, received type=%s",
                type(value).__name__,
            )
            raise InvalidModelOutput(
                f"GrowthPlan must be an object; received {type(value).__name__}"
            )
        actual = set(value)
        if actual != required:
            missing = sorted(required - actual)
            unexpected = sorted(actual - required)
            logger.error(
                "GrowthPlan top-level contract mismatch missing=%s unexpected=%s actual_keys=%s",
                missing, unexpected, sorted(actual),
            )
            details = []
            if missing:
                details.append(f"missing fields: {', '.join(missing)}")
            if unexpected:
                details.append(f"unexpected fields: {', '.join(unexpected)}")
            raise InvalidModelOutput("GrowthPlan contract mismatch (" + "; ".join(details) + ")")
        try:
            if value["plan_version"] != "growth-plan-v1":
                raise ValueError("unsupported plan version")
            observations = [Observation(**item) for item in value["observations"]]
            hypotheses = [Hypothesis(**item) for item in value["hypotheses"]]
            initiatives = [InitiativeDraft(**item) for item in value["initiatives"]]
            return cls(
                plan_version="growth-plan-v1",
                executive_summary=str(value["executive_summary"]),
                observations=observations,
                hypotheses=hypotheses,
                decision=PlanDecision(value["decision"]),
                initiatives=initiatives,
                rejected_opportunities=list(value["rejected_opportunities"]),
                owner_questions=list(value["owner_questions"]),
                next_review_trigger=dict(value["next_review_trigger"]),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise InvalidModelOutput(f"Invalid GrowthPlan: {exc}") from exc


@dataclass(frozen=True)
class CritiqueIssue:
    code: str
    severity: Literal["warning", "error"]
    path: str
    explanation: str
    evidence_refs: list[str]
    suggested_resolution: str


@dataclass(frozen=True)
class CritiqueReport:
    recommendation: Literal["proceed_to_validation", "repair_before_validation"]
    strengths: list[str]
    issues: list[CritiqueIssue]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: Any) -> "CritiqueReport":
        if not isinstance(value, dict):
            raise InvalidModelOutput("CritiqueReport must be an object")
        try:
            return cls(
                recommendation=value["recommendation"],
                strengths=list(value["strengths"]),
                issues=[CritiqueIssue(**item) for item in value["issues"]],
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise InvalidModelOutput(f"Invalid CritiqueReport: {exc}") from exc


@dataclass(frozen=True)
class ValidationViolation:
    code: str
    path: str
    message: str
    repairable: bool


@dataclass(frozen=True)
class ValidationReport:
    valid: bool
    repairable: bool
    violations: list[ValidationViolation]
    validated_at: str
    policy_version: str
    snapshot_id: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PlanningRunResult:
    run_id: int
    status: Literal["recalled", "monitoring", "awaiting_owner", "materialized", "blocked", "failed"]
    plan_id: int | None
    campaign_ids: list[int]
    owner_question_ids: list[int]
    summary: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
