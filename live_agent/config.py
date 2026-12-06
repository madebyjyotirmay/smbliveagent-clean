"""Local-only configuration. Credentials never enter the browser."""
import os
from dataclasses import dataclass

@dataclass(frozen=True)
class Config:
    enabled: bool = os.getenv("LIVE_ENABLED", "0").lower() in {"1", "true"}
    project: str = os.getenv("GOOGLE_CLOUD_PROJECT", "")
    model: str = os.getenv("LIVE_GEMINI_MODEL", "gemini-3.8-live")
    location: str = os.getenv("LIVE_GOOGLE_CLOUD_LOCATION", "asia-south1")
    api_version: str = "v1beta1"
    duration: int = 600
    idle_timeout: int = 90
    max_sessions: int = 2
    max_tool_calls: int = 12
