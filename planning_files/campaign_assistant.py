"""Gemini tool-calling assistant over sanitized local owner evidence."""

from __future__ import annotations

import json
import os
import re
from typing import Any

import agent_runtime
from planning_files.assistant_tools import OwnerAnalysisTools
from growth_agent.model_io import response_text_parts


DIRECT_IDENTIFIER = re.compile(r"\b[^\s@]+@[^\s@]+\.[^\s@]+\b|(?<!\d)(?:\+?\d[\s-]?){10,13}(?!\d)")
UNAVAILABLE_MESSAGE = (
    "I can’t access the Gemini analysis agent right now. Please try again after its "
    "Google Cloud configuration is available."
)

SYSTEM_INSTRUCTION = """You are the salon owner's campaign analysis agent.

Decide which supplied read-only tools are needed for each owner question. Use tool evidence before making any business claim; do not expect the application to pre-route analytical questions. For follow-ups, use recent conversation and active_campaign_id as context, then call the tool that verifies the intended campaign or plan.

Use get_weekly_snapshot for incremental change, list_review_campaigns for the queue, get_campaign_details for durable campaign facts, get_latest_growth_plan for the latest planning conclusion, get_campaign_planning_context to connect a campaign to its initiative, get_inspected_opportunity_evidence for the original inspection or seasonal evidence, and get_plan_review_results for critic or validator findings. You may make multiple tool calls when the question requires them.

Answer only from returned sanitized evidence. Distinguish verified facts from recommendations. Cite campaign, plan, and opportunity numbers in plain language when available. Never invent customers, outcomes, prices, consent, capacity, evidence, or campaign status. Never request or reveal customer identities, contact details, raw appointment rows, profile references, or recipient lists. You cannot create, approve, send, rerun planning, or claim to have changed a campaign. Keep the answer concise enough for Telegram."""


def _audited(question: str, result: dict[str, Any]) -> dict[str, Any]:
    agent_runtime.record_assistant_interaction(
        question, result.get("source", "unknown"), list(result.get("tools", []))
    )
    return result


def _unavailable(question: str, warning: str | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {
        "answer": UNAVAILABLE_MESSAGE,
        "source": "gemini_unavailable",
        "tools": [],
    }
    if warning:
        result["warning"] = warning[:240]
    return _audited(question, result)


def answer_owner_question(
    question: str,
    history: list[dict[str, Any]] | None = None,
    active_campaign_id: int | None = None,
) -> dict[str, Any]:
    question = (question or "").strip()
    if not question:
        return _audited(question, {
            "answer": "Ask me a question about the weekly analysis, a campaign, or the Gemini plan.",
            "source": "input_guard", "tools": [],
        })
    if DIRECT_IDENTIFIER.search(question):
        return _audited(question, {
            "answer": "Please remove phone numbers or email addresses before asking the analysis agent.",
            "source": "privacy_guard", "tools": [],
        })
    project = os.environ.get("GOOGLE_CLOUD_PROJECT")
    if not project:
        return _unavailable(question)

    client = None
    used_tools: list[str] = []
    try:
        from google import genai
        from google.genai import types

        tools = OwnerAnalysisTools()
        declarations = [types.FunctionDeclaration(**item) for item in tools.declarations]
        safe_history = [
            {
                "role": str(item.get("role", "owner")),
                "text": str(item.get("text", ""))[:500],
                "campaign_id": item.get("campaign_id"),
            }
            for item in (history or [])[-6:]
            if not DIRECT_IDENTIFIER.search(str(item.get("text", "")))
        ]
        client = genai.Client(
            vertexai=True,
            project=project,
            location=os.environ.get("GOOGLE_CLOUD_LOCATION", "global"),
            http_options=types.HttpOptions(api_version="v1"),
        )
        contents: list[Any] = [types.Content(
            role="user",
            parts=[types.Part(text=json.dumps({
                "owner_question": question,
                "recent_conversation": safe_history,
                "active_campaign_id": active_campaign_id,
                "instruction": "Choose and call the evidence tools needed to answer.",
            }))],
        )]

        max_tool_rounds = 4
        for round_number in range(max_tool_rounds + 1):
            response = client.models.generate_content(
                model=os.environ.get("VERTEX_GEMINI_MODEL", "gemini-3.5-flash"),
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_INSTRUCTION,
                    tools=[types.Tool(function_declarations=declarations)],
                    tool_config=types.ToolConfig(
                        function_calling_config=types.FunctionCallingConfig(mode="AUTO")
                    ),
                    max_output_tokens=700,
                    thinking_config=types.ThinkingConfig(
                        thinking_level=os.environ.get("ASSISTANT_THINKING_LEVEL", "medium")
                    ),
                    automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
                ),
            )
            candidate = response.candidates[0] if response.candidates else None
            if not candidate or not candidate.content:
                return _unavailable(question, "Gemini returned no response content")
            contents.append(candidate.content)
            calls = [
                function_call for part in (candidate.content.parts or [])
                if (function_call := getattr(part, "function_call", None)) is not None
            ]
            if not calls:
                answer = response_text_parts(response).strip()
                if not answer:
                    return _unavailable(question, "Gemini returned an empty answer")
                return _audited(question, {
                    "answer": answer,
                    "source": f"Vertex AI Gemini ({os.environ.get('VERTEX_GEMINI_MODEL', 'gemini-3.5-flash')})",
                    "tools": used_tools,
                })
            if round_number >= max_tool_rounds:
                return _unavailable(question, "Gemini exceeded the owner-assistant tool budget")

            response_parts = []
            for call in calls:
                tool_name = str(call.name)
                arguments = dict(call.args or {})
                try:
                    tool_result = tools.execute(tool_name, arguments)
                except Exception:
                    tool_result = {"error": "Tool request could not be completed"}
                used_tools.append(tool_name)
                response_parts.append(types.Part(
                    function_response=types.FunctionResponse(
                        id=call.id, name=tool_name, response=tool_result,
                    )
                ))
            contents.append(types.Content(role="user", parts=response_parts))
        return _unavailable(question, "Gemini did not finish the evidence lookup")
    except Exception as exc:
        return _unavailable(question, str(exc))
    finally:
        if client is not None:
            client.close()
