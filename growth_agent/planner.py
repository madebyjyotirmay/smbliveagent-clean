from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict
from typing import Any

from .config import PlanningConfig
from .contracts import GrowthPlanDraft, PlanningBrief
from .errors import InvalidModelOutput, PlanningBudgetExceeded, VertexUnavailable
from .json_schemas import GROWTH_PLAN_SCHEMA
from .model_io import response_function_calls, response_json_object, response_shape
from .prompts import PLANNER_SYSTEM, REPAIR_SYSTEM
from .repositories import PlanningRepository
from .tools import PlanningToolRegistry


logger = logging.getLogger(__name__)


class GeminiPlanner:
    def __init__(self, config: PlanningConfig):
        self.config = config

    def _client(self):
        project = os.environ.get("GOOGLE_CLOUD_PROJECT")
        if not project:
            raise VertexUnavailable("GOOGLE_CLOUD_PROJECT is not configured")
        try:
            from google import genai
            from google.genai import types

            return genai.Client(
                vertexai=True, project=project, location=self.config.location,
                http_options=types.HttpOptions(api_version="v1"),
            )
        except Exception as exc:
            raise VertexUnavailable(f"Could not create the Vertex AI client: {exc}") from exc

    def investigate(
        self, brief: PlanningBrief, registry: PlanningToolRegistry, repository: PlanningRepository,
    ) -> GrowthPlanDraft:
        from google.genai import types

        client = self._client()
        declarations = [types.FunctionDeclaration(**item) for item in registry.declarations]
        contents: list[Any] = [
            types.Content(
                role="user",
                parts=[types.Part(text=json.dumps({
                    "planning_run": brief.planning_run_id,
                    "trigger": brief.trigger,
                    "sanitized_business_brief": asdict(brief),
                    "budgets": brief.limits,
                    "required_terminal_schema": GROWTH_PLAN_SCHEMA,
                    "instruction": (
                        "Investigation is unfinished until every required_terminal_schema field "
                        "can be populated from collected tool evidence. Continue calling tools while "
                        "required evidence is missing. When complete, return only that exact schema "
                        "with no wrapper or additional top-level fields."
                    ),
                }, default=str))],
            )
        ]
        try:
            tool_rounds = 0
            for turn_number in range(1, self.config.max_tool_rounds + 2):
                logger.info(
                    "Planner request plan_id=%s turn=%s completed_tool_rounds=%s max_tool_rounds=%s",
                    brief.planning_run_id, turn_number, tool_rounds, self.config.max_tool_rounds,
                )
                response = client.models.generate_content(
                    model=self.config.model,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        system_instruction=PLANNER_SYSTEM,
                        tools=[types.Tool(function_declarations=declarations)],
                        tool_config=types.ToolConfig(
                            function_calling_config=types.FunctionCallingConfig(mode="AUTO")
                        ),
                        thinking_config=types.ThinkingConfig(thinking_level=self.config.planner_thinking),
                        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
                    ),
                )
                candidate = response.candidates[0] if response.candidates else None
                if not candidate or not candidate.content:
                    raise InvalidModelOutput("Gemini returned no planning content")
                contents.append(candidate.content)
                calls = response_function_calls(response)
                logger.info(
                    "Planner response plan_id=%s turn=%s function_calls=%s call_names=%s shape=%s",
                    brief.planning_run_id, turn_number, len(calls),
                    sorted(str(call.name) for call in calls), response_shape(response),
                )
                if calls:
                    if tool_rounds >= self.config.max_tool_rounds:
                        raise PlanningBudgetExceeded(
                            f"Planner exceeded {self.config.max_tool_rounds} read-tool rounds"
                        )
                    tool_rounds += 1
                    response_parts = []
                    for call in calls:
                        arguments = dict(call.args or {})
                        result = registry.execute(str(call.name), arguments)
                        repository.record_tool_result(
                            brief.planning_run_id, tool_rounds, call.id, arguments, result,
                        )
                        response_parts.append(types.Part(
                            function_response=types.FunctionResponse(
                                id=call.id, name=call.name, response=result.model_payload()
                            )
                        ))
                    contents.append(types.Content(role="user", parts=response_parts))
                    if tool_rounds == self.config.max_tool_rounds:
                        logger.info(
                            "Planner entering schema-constrained terminal call plan_id=%s tool_rounds=%s",
                            brief.planning_run_id, tool_rounds,
                        )
                        terminal = client.models.generate_content(
                            model=self.config.model,
                            contents=contents,
                            config=types.GenerateContentConfig(
                                system_instruction=(
                                    PLANNER_SYSTEM
                                    + "\n\nThe read-tool budget is now exhausted. Do not request more tools. "
                                    "Return the terminal growth-plan-v1 using only evidence already collected."
                                ),
                                response_mime_type="application/json",
                                response_json_schema=GROWTH_PLAN_SCHEMA,
                                thinking_config=types.ThinkingConfig(
                                    thinking_level=self.config.planner_thinking
                                ),
                                automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
                            ),
                        )
                        terminal_calls = response_function_calls(terminal)
                        if terminal_calls:
                            raise PlanningBudgetExceeded(
                                "Planner requested more tools after the read-tool budget was exhausted"
                            )
                        parsed = response_json_object(terminal)
                        return GrowthPlanDraft.from_dict(parsed)
                    continue
                logger.info(
                    "Planner accepted early terminal response plan_id=%s tool_rounds=%s schema_constrained=false",
                    brief.planning_run_id, tool_rounds,
                )
                parsed = response_json_object(response)
                return GrowthPlanDraft.from_dict(parsed)
            raise PlanningBudgetExceeded("Planner did not return a terminal plan")
        except (InvalidModelOutput, PlanningBudgetExceeded):
            raise
        except Exception as exc:
            raise VertexUnavailable(f"Gemini planning failed: {exc}") from exc
        finally:
            client.close()

    def repair(
        self, plan: GrowthPlanDraft, critic: dict[str, Any], violations: list[dict[str, Any]],
        evidence: list[dict[str, Any]], allowed_ids: dict[str, Any],
    ) -> GrowthPlanDraft:
        from google.genai import types

        client = self._client()
        try:
            response = client.models.generate_content(
                model=self.config.model,
                contents=json.dumps({
                    "original_growth_plan": plan.to_dict(), "critic_errors": critic,
                    "validation_violations": violations, "allowed_evidence_catalog": evidence,
                    "allowed_opportunities_and_offers": allowed_ids,
                }),
                config=types.GenerateContentConfig(
                    system_instruction=REPAIR_SYSTEM,
                    response_mime_type="application/json", response_json_schema=GROWTH_PLAN_SCHEMA,
                    thinking_config=types.ThinkingConfig(thinking_level=self.config.planner_thinking),
                    automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
                ),
            )
            parsed = response_json_object(response)
            return GrowthPlanDraft.from_dict(parsed)
        except InvalidModelOutput:
            raise
        except Exception as exc:
            raise VertexUnavailable(f"Gemini repair failed: {exc}") from exc
        finally:
            client.close()
