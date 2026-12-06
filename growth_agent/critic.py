from __future__ import annotations

import json
import os
from dataclasses import asdict

from .config import PlanningConfig
from .contracts import CritiqueReport, GrowthPlanDraft, PlanningBrief, ToolResult
from .errors import InvalidModelOutput, VertexUnavailable
from .json_schemas import CRITIQUE_SCHEMA
from .model_io import response_json_object
from .prompts import CRITIC_SYSTEM


class GeminiCritic:
    def __init__(self, config: PlanningConfig):
        self.config = config

    def review(
        self, plan: GrowthPlanDraft, brief: PlanningBrief, evidence: list[ToolResult],
    ) -> CritiqueReport:
        project = os.environ.get("GOOGLE_CLOUD_PROJECT")
        if not project:
            raise VertexUnavailable("GOOGLE_CLOUD_PROJECT is not configured")
        from google import genai
        from google.genai import types

        client = genai.Client(
            vertexai=True, project=project, location=self.config.location,
            http_options=types.HttpOptions(api_version="v1"),
        )
        try:
            response = client.models.generate_content(
                model=self.config.model,
                contents=json.dumps({
                    "draft_growth_plan": plan.to_dict(),
                    "evidence_catalog": [item.model_payload() for item in evidence],
                    "policy_summary": brief.policy_summary,
                    "owner_preferences": brief.owner_preference_summary,
                    "prior_plan_summary": brief.prior_plan_summary,
                }),
                config=types.GenerateContentConfig(
                    system_instruction=CRITIC_SYSTEM,
                    response_mime_type="application/json", response_json_schema=CRITIQUE_SCHEMA,
                    thinking_config=types.ThinkingConfig(thinking_level=self.config.critic_thinking),
                    automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
                ),
            )
            parsed = response_json_object(response)
            return CritiqueReport.from_dict(parsed)
        except InvalidModelOutput:
            raise
        except Exception as exc:
            raise VertexUnavailable(f"Gemini critique failed: {exc}") from exc
        finally:
            client.close()
