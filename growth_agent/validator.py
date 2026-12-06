from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .contracts import (
    CritiqueReport, GrowthPlanDraft, PlanDecision, ToolResult,
    ValidationReport, ValidationViolation,
)


class PlanValidator:
    def validate(
        self, plan: GrowthPlanDraft, critique: CritiqueReport, evidence: list[ToolResult],
        policy_version: str, snapshot_id: int, max_initiatives: int = 3,
    ) -> ValidationReport:
        violations: list[ValidationViolation] = []

        def add(code: str, path: str, message: str, repairable: bool = True) -> None:
            violations.append(ValidationViolation(code, path, message, repairable))

        evidence_ids = {item.result_id for item in evidence}
        allowed: dict[int, set[str]] = {}
        inspections: dict[int, dict[str, Any]] = {}
        for result in evidence:
            for opportunity in result.data.get("opportunities", []):
                allowed.setdefault(int(opportunity["opportunity_id"]), set()).update(
                    opportunity.get("eligible_offer_ids", [])
                )
            if (
                result.tool_name == "inspect_opportunity"
                and "opportunity_id" in result.data
                and not result.data.get("suppressed")
            ):
                opportunity_id = int(result.data["opportunity_id"])
                inspections[opportunity_id] = result.data
                allowed.setdefault(opportunity_id, set()).update(
                    item.get("offer_id") for item in result.data.get("eligible_offers", []) if item.get("offer_id")
                )

        for index, observation in enumerate(plan.observations):
            if not observation.evidence_refs:
                add("missing_evidence", f"observations[{index}]", "Observation has no evidence reference")
            for ref in observation.evidence_refs:
                if ref not in evidence_ids:
                    add("unknown_evidence", f"observations[{index}].evidence_refs", f"Unknown evidence ID {ref}")
        for index, hypothesis in enumerate(plan.hypotheses):
            if not hypothesis.test.strip():
                add("missing_test", f"hypotheses[{index}].test", "Hypothesis test is required")
            for ref in hypothesis.evidence_for + hypothesis.evidence_against:
                if ref not in evidence_ids:
                    add("unknown_evidence", f"hypotheses[{index}]", f"Unknown evidence ID {ref}")

        if len(plan.initiatives) > max_initiatives:
            add("portfolio_limit", "initiatives", f"Maximum initiatives is {max_initiatives}")
        expected_ranks = list(range(1, len(plan.initiatives) + 1))
        if sorted(item.rank for item in plan.initiatives) != expected_ranks:
            add("invalid_ranks", "initiatives", "Initiative ranks must be unique and contiguous")
        if plan.decision == PlanDecision.ACT and not plan.initiatives:
            add("empty_action", "decision", "The act decision requires at least one initiative")
        if plan.decision != PlanDecision.ACT and plan.initiatives:
            add("decision_conflict", "initiatives", f"{plan.decision.value} cannot include initiatives")
        if plan.decision == PlanDecision.ASK_OWNER and not plan.owner_questions:
            add("missing_owner_question", "owner_questions", "ask_owner requires at least one question")

        from planning_files.server import validate_message_template

        for index, initiative in enumerate(plan.initiatives):
            path = f"initiatives[{index}]"
            if initiative.opportunity_id not in allowed:
                add("unknown_opportunity", f"{path}.opportunity_id", "Opportunity was not returned by a planning tool")
                continue
            if initiative.offer_id not in allowed[initiative.opportunity_id]:
                add("unknown_offer", f"{path}.offer_id", "Offer is not eligible for this opportunity")
            inspection = inspections.get(initiative.opportunity_id)
            if inspection is None:
                add("not_inspected", path, "Opportunity must be inspected before it can be selected")
            if not initiative.success_metric.strip() or initiative.observation_days < 1:
                add("invalid_measurement", path, "A success metric and observation window are required")
            if not initiative.stop_conditions:
                add("missing_stop_condition", f"{path}.stop_conditions", "At least one stop condition is required")
            try:
                validate_message_template(initiative.message_template)
            except ValueError as exc:
                add("invalid_message", f"{path}.message_template", str(exc))

        for issue in critique.issues:
            if issue.severity == "error":
                add(f"critic_{issue.code}", issue.path, issue.explanation)

        return ValidationReport(
            valid=not violations,
            repairable=bool(violations) and all(item.repairable for item in violations),
            violations=violations, validated_at=datetime.now(timezone.utc).isoformat(),
            policy_version=policy_version, snapshot_id=snapshot_id,
        )

    @staticmethod
    def allowed_ids(evidence: list[ToolResult]) -> dict[str, Any]:
        allowed: dict[int, set[str]] = {}
        for result in evidence:
            for opportunity in result.data.get("opportunities", []):
                allowed.setdefault(int(opportunity["opportunity_id"]), set()).update(
                    opportunity.get("eligible_offer_ids", [])
                )
            if (
                result.tool_name == "inspect_opportunity"
                and "opportunity_id" in result.data
                and not result.data.get("suppressed")
            ):
                allowed.setdefault(int(result.data["opportunity_id"]), set()).update(
                    item["offer_id"] for item in result.data.get("eligible_offers", []) if item.get("offer_id")
                )
        return {"opportunities": {str(key): sorted(value) for key, value in allowed.items()}}
