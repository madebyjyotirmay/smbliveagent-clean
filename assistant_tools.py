"""Privacy-bounded read tools for the Gemini owner assistant."""

from __future__ import annotations

from typing import Any, Callable

import agent_runtime
from growth_agent.errors import ToolContractError
from growth_agent.repositories import PlanningRepository
from growth_agent.tools.privacy import assert_model_safe


CAMPAIGN_FIELDS = (
    "id", "status", "cohort", "objective", "offer", "channel", "message",
    "service_family", "audience_count", "expected_value", "priority_score",
    "success_metric", "principal_risk", "eligible_count", "suppressed_count",
    "delivery_readiness", "expiry_days", "created_at", "draft_created_at",
)

OWNER_TOOL_DECLARATIONS = [
    {
        "name": "get_weekly_snapshot",
        "description": "Get the latest incremental weekly salon metrics and campaign-suggestion count.",
        "parameters_json_schema": {
            "type": "object", "additionalProperties": False, "properties": {},
        },
    },
    {
        "name": "list_review_campaigns",
        "description": "List campaign suggestions and drafts currently awaiting owner review.",
        "parameters_json_schema": {
            "type": "object", "additionalProperties": False, "properties": {},
        },
    },
    {
        "name": "get_campaign_details",
        "description": "Get durable aggregate facts for one campaign number.",
        "parameters_json_schema": {
            "type": "object", "additionalProperties": False,
            "properties": {"campaign_id": {"type": "integer", "minimum": 1}},
            "required": ["campaign_id"],
        },
    },
    {
        "name": "list_growth_opportunities",
        "description": "List the latest aggregate growth opportunities and their deterministic ranking facts.",
        "parameters_json_schema": {
            "type": "object", "additionalProperties": False, "properties": {},
        },
    },
    {
        "name": "get_latest_growth_plan",
        "description": "Get the latest successful Gemini growth plan, including initiatives and rejections.",
        "parameters_json_schema": {
            "type": "object", "additionalProperties": False, "properties": {},
        },
    },
    {
        "name": "get_campaign_planning_context",
        "description": "Resolve a campaign to the exact Gemini plan and initiative that created it.",
        "parameters_json_schema": {
            "type": "object", "additionalProperties": False,
            "properties": {"campaign_id": {"type": "integer", "minimum": 1}},
            "required": ["campaign_id"],
        },
    },
    {
        "name": "get_inspected_opportunity_evidence",
        "description": (
            "Get the persisted inspection and seasonal evidence used by one plan for one opportunity. "
            "This never reruns analysis."
        ),
        "parameters_json_schema": {
            "type": "object", "additionalProperties": False,
            "properties": {
                "plan_id": {"type": "integer", "minimum": 1},
                "opportunity_id": {"type": "integer", "minimum": 1},
            },
            "required": ["plan_id", "opportunity_id"],
        },
    },
    {
        "name": "get_plan_review_results",
        "description": "Get critic findings and deterministic validation results for one Gemini plan.",
        "parameters_json_schema": {
            "type": "object", "additionalProperties": False,
            "properties": {"plan_id": {"type": "integer", "minimum": 1}},
            "required": ["plan_id"],
        },
    },
]


def _campaign_summary(campaign: dict[str, Any]) -> dict[str, Any]:
    return {key: campaign.get(key) for key in CAMPAIGN_FIELDS}


def _initiative_summary(initiative: dict[str, Any]) -> dict[str, Any]:
    allowed = (
        "id", "rank", "opportunity_id", "offer_id", "objective", "rationale",
        "success_metric", "observation_days", "dependencies", "stop_conditions",
        "risks", "status", "campaign_id",
    )
    return {key: initiative.get(key) for key in allowed}


def _plan_summary(plan: dict[str, Any] | None) -> dict[str, Any]:
    if not plan:
        return {"available": False}
    body = plan.get("plan") or {}
    return {
        "available": True,
        "plan_id": plan["id"],
        "snapshot_id": plan["snapshot_run_id"],
        "trigger_type": plan["trigger_type"],
        "model_version": plan["model_version"],
        "policy_version": plan["policy_version"],
        "status": plan["status"],
        "decision": plan.get("decision"),
        "executive_summary": plan.get("executive_summary"),
        "observations": [
            {key: item.get(key) for key in ("claim", "confidence")}
            for item in body.get("observations", [])
        ],
        "hypotheses": [
            {key: item.get(key) for key in ("id", "statement", "test")}
            for item in body.get("hypotheses", [])
        ],
        "initiatives": [_initiative_summary(item) for item in plan.get("initiatives", [])],
        "rejected_opportunities": plan.get("rejected_opportunities", []),
        "next_review_trigger": body.get("next_review_trigger"),
        "completed_at": plan.get("completed_at"),
    }


class OwnerAnalysisTools:
    """Allow-listed read tools; no generic SQL or customer lookup is exposed."""

    def __init__(self) -> None:
        self.repository = PlanningRepository(agent_runtime.DB_PATH)
        self._tools: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
            "get_weekly_snapshot": self._weekly_snapshot,
            "list_review_campaigns": self._review_campaigns,
            "get_campaign_details": self._campaign_details,
            "list_growth_opportunities": self._growth_opportunities,
            "get_latest_growth_plan": self._latest_growth_plan,
            "get_campaign_planning_context": self._campaign_planning_context,
            "get_inspected_opportunity_evidence": self._inspected_opportunity_evidence,
            "get_plan_review_results": self._plan_review_results,
        }

    @property
    def declarations(self) -> list[dict[str, Any]]:
        return OWNER_TOOL_DECLARATIONS

    @property
    def names(self) -> list[str]:
        return list(self._tools)

    def execute(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if name not in self._tools:
            raise ToolContractError(f"Owner-assistant tool is not allow-listed: {name}")
        if not isinstance(arguments, dict):
            raise ToolContractError("Owner-assistant tool arguments must be an object")
        result = self._tools[name](arguments)
        assert_model_safe(result)
        return result

    def _weekly_snapshot(self, _args: dict[str, Any]) -> dict[str, Any]:
        snapshot = agent_runtime.latest_weekly_snapshot()
        if not snapshot:
            return {"available": False}
        allowed = (
            "run_id", "baseline", "period_start", "period_end", "appointment_count",
            "customers_visited", "new_customers", "relapsed_customers",
            "reactivated_customers", "revenue", "revenue_change_pct", "created_at",
        )
        reviewable = [
            item for item in agent_runtime.list_campaigns("reviewable")
            if item["status"] in {"suggested", "awaiting_approval"}
        ]
        return {
            "available": True,
            **{key: snapshot.get(key) for key in allowed},
            "campaign_suggestions_requiring_review": len(reviewable),
        }

    def _review_campaigns(self, _args: dict[str, Any]) -> dict[str, Any]:
        campaigns = [
            _campaign_summary(item) for item in agent_runtime.list_campaigns("reviewable")[:20]
        ]
        return {"campaigns": campaigns, "count": len(campaigns)}

    def _campaign_details(self, args: dict[str, Any]) -> dict[str, Any]:
        campaign_id = int(args.get("campaign_id", 0))
        if campaign_id < 1:
            raise ToolContractError("campaign_id must be positive")
        detail = agent_runtime.campaign_detail(campaign_id)
        if detail is None:
            return {"available": False, "campaign_id": campaign_id}
        allowed = set(CAMPAIGN_FIELDS) | {"eligibility_breakdown", "suppression_summary"}
        return {
            "available": True,
            "campaign": {key: value for key, value in detail.items() if key in allowed},
        }

    def _growth_opportunities(self, _args: dict[str, Any]) -> dict[str, Any]:
        dashboard = agent_runtime.latest_dashboard() or {}
        allowed = (
            "id", "rank", "selected", "cohort", "service_family", "offer_type", "objective",
            "audience_count", "expected_value", "priority_score", "confidence",
            "rationale", "principal_risk",
        )
        return {
            "snapshot_id": dashboard.get("run_id"),
            "opportunities": [
                {key: item.get(key) for key in allowed}
                for item in dashboard.get("opportunities", [])[:12]
            ],
        }

    def _latest_growth_plan(self, _args: dict[str, Any]) -> dict[str, Any]:
        return _plan_summary(self.repository.latest_successful_plan())

    def _campaign_planning_context(self, args: dict[str, Any]) -> dict[str, Any]:
        campaign_id = int(args.get("campaign_id", 0))
        if campaign_id < 1:
            raise ToolContractError("campaign_id must be positive")
        plan = self.repository.plan_for_campaign(campaign_id)
        if not plan:
            return {"available": False, "campaign_id": campaign_id}
        initiative = next(
            (item for item in plan.get("initiatives", []) if item.get("campaign_id") == campaign_id),
            None,
        )
        return {
            "available": initiative is not None,
            "campaign_id": campaign_id,
            "plan": _plan_summary(plan),
            "initiative": _initiative_summary(initiative) if initiative else None,
        }

    def _inspected_opportunity_evidence(self, args: dict[str, Any]) -> dict[str, Any]:
        plan_id = int(args.get("plan_id", 0))
        opportunity_id = int(args.get("opportunity_id", 0))
        plan = self.repository.get_plan(plan_id)
        if not plan:
            return {"available": False, "plan_id": plan_id, "opportunity_id": opportunity_id}
        permitted_ids = {
            int(item["opportunity_id"]) for item in (
                list(plan.get("initiatives", [])) + list(plan.get("rejected_opportunities", []))
            )
        }
        if opportunity_id not in permitted_ids:
            raise ToolContractError("Opportunity does not belong to the requested plan")
        evidence = []
        for call in plan.get("tool_calls", []):
            if call.get("tool_name") not in {
                "inspect_opportunity", "seasonal_policy_generator",
                "run_opportunity_analysis", "list_growth_opportunities",
            }:
                continue
            result = call.get("result") or {}
            direct_match = result.get("opportunity_id") == opportunity_id
            listed_match = any(
                item.get("opportunity_id") == opportunity_id
                for item in result.get("opportunities", [])
            )
            if direct_match or listed_match:
                evidence.append({
                    "tool_name": call.get("tool_name"),
                    "result": result,
                    "warnings": call.get("warnings", []),
                })
        return {
            "available": bool(evidence), "plan_id": plan_id,
            "opportunity_id": opportunity_id, "evidence": evidence,
        }

    def _plan_review_results(self, args: dict[str, Any]) -> dict[str, Any]:
        plan_id = int(args.get("plan_id", 0))
        plan = self.repository.get_plan(plan_id)
        if not plan:
            return {"available": False, "plan_id": plan_id}
        critique = plan.get("critique") or {}
        return {
            "available": True,
            "plan_id": plan_id,
            "status": plan.get("status"),
            "critic": {
                "recommendation": critique.get("recommendation"),
                "strengths": critique.get("strengths", []),
                "issues": [
                    {key: item.get(key) for key in (
                        "code", "severity", "path", "explanation", "suggested_resolution",
                    )}
                    for item in critique.get("issues", [])
                ],
            },
            "validation": plan.get("validation"),
        }
