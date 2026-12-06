"""Safe helpers for reading mixed Gemini response parts."""

from __future__ import annotations

import json
import logging
from typing import Any


logger = logging.getLogger(__name__)


def response_shape(response: Any) -> dict[str, Any]:
    """Describe response structure without logging text, arguments, or reasoning."""
    candidates = getattr(response, "candidates", None) or []
    candidate = candidates[0] if candidates else None
    content = getattr(candidate, "content", None) if candidate else None
    parts = getattr(content, "parts", None) or []
    part_types = []
    for part in parts:
        if getattr(part, "function_call", None) is not None:
            part_types.append("function_call")
        elif getattr(part, "thought", False):
            part_types.append("thought")
        elif getattr(part, "text", None) is not None:
            part_types.append("text")
        else:
            part_types.append("other")
    return {
        "candidate_count": len(candidates),
        "finish_reason": str(getattr(candidate, "finish_reason", "unknown")),
        "part_types": part_types,
        "text_characters": sum(
            len(str(getattr(part, "text", "") or ""))
            for part in parts
            if not getattr(part, "thought", False)
        ),
    }


def response_text_parts(response: Any) -> str:
    """Return terminal text without invoking the SDK's mixed-part warning path."""
    candidates = getattr(response, "candidates", None) or []
    if not candidates:
        return ""
    content = getattr(candidates[0], "content", None)
    parts = getattr(content, "parts", None) or []
    return "".join(
        str(text)
        for part in parts
        if not getattr(part, "thought", False)
        if (text := getattr(part, "text", None))
    )


def response_function_calls(response: Any) -> list[Any]:
    """Return function-call parts without consulting SDK convenience properties."""
    candidates = getattr(response, "candidates", None) or []
    if not candidates:
        return []
    content = getattr(candidates[0], "content", None)
    parts = getattr(content, "parts", None) or []
    return [
        function_call for part in parts
        if (function_call := getattr(part, "function_call", None)) is not None
    ]


def response_json_object(response: Any) -> dict[str, Any]:
    """Read structured output while rejecting mixed tool responses.

    Vertex exposes schema-constrained JSON through ``parsed``. Prefer that
    canonical SDK value when it is available; text parts are the compatibility
    fallback for responses that do not expose a parsed object.
    """
    calls = response_function_calls(response)
    if calls:
        raise ValueError(f"Expected terminal JSON but Gemini requested {len(calls)} tool calls")
    parsed = getattr(response, "parsed", None)
    if isinstance(parsed, dict):
        logger.info(
            "Gemini terminal JSON source=parsed top_level_keys=%s response_shape=%s",
            sorted(parsed), response_shape(response),
        )
        return parsed
    text = response_text_parts(response).strip()
    if not text:
        raise ValueError("Gemini returned no terminal JSON text")
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError("Gemini terminal JSON must be an object")
    logger.info(
        "Gemini terminal JSON source=text top_level_keys=%s response_shape=%s",
        sorted(parsed), response_shape(response),
    )
    return parsed
