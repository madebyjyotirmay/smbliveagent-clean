from __future__ import annotations

import os
from dataclasses import dataclass


def _enabled(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    return default if value is None else value.strip().casefold() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class PlanningConfig:
    enabled: bool = False
    model: str = "gemini-3.5-flash"
    location: str = "global"
    planner_thinking: str = "medium"
    critic_thinking: str = "medium"
    max_tool_rounds: int = 6
    max_initiatives: int = 3
    minimum_group_size: int = 10
    prompt_version: str = "planner-v1"
    critic_prompt_version: str = "critic-v1"

    @classmethod
    def from_env(cls) -> "PlanningConfig":
        return cls(
            enabled=_enabled("PROACTIVE_PLANNER_ENABLED"),
            model=os.environ.get("VERTEX_GEMINI_MODEL", "gemini-3.5-flash"),
            location=os.environ.get("GOOGLE_CLOUD_LOCATION", "global"),
            planner_thinking=os.environ.get("PLANNER_THINKING_LEVEL", "medium"),
            critic_thinking=os.environ.get("CRITIC_THINKING_LEVEL", "medium"),
            max_tool_rounds=int(os.environ.get("MAX_PLANNING_TOOL_ROUNDS", "6")),
            max_initiatives=int(os.environ.get("MAX_PLAN_INITIATIVES", "3")),
            minimum_group_size=int(os.environ.get("PLANNING_MINIMUM_GROUP_SIZE", "10")),
        )
