from __future__ import annotations

import re
from typing import Any

from ..errors import PrivacyBoundaryError

FORBIDDEN_KEYS = {
    "customer_key", "customer_id", "name", "phone", "mobile", "email",
    "audience_keys", "recipient", "recipients", "appointment_row", "raw_message",
}
EMAIL_PATTERN = re.compile(r"\b[^\s@]+@[^\s@]+\.[^\s@]+\b")
PHONE_PATTERN = re.compile(r"(?<!\d)(?:\+?\d[\s-]?){10,13}(?!\d)")
PROFILE_REF_PATTERN = re.compile(r"^profile_[0-9a-f]{12}$")


def assert_model_safe(value: Any, path: str = "result") -> None:
    """Fail closed if an aggregate tool accidentally emits direct identifiers."""
    if isinstance(value, dict):
        for key, item in value.items():
            normalized = key.strip().casefold()
            if normalized in FORBIDDEN_KEYS:
                raise PrivacyBoundaryError(f"Forbidden customer field at {path}.{key}")
            assert_model_safe(item, f"{path}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            assert_model_safe(item, f"{path}[{index}]")
    elif isinstance(value, str):
        if path.endswith(".profile_ref") and PROFILE_REF_PATTERN.fullmatch(value):
            return
        if EMAIL_PATTERN.search(value) or PHONE_PATTERN.search(value):
            raise PrivacyBoundaryError(f"Possible direct identifier at {path}")
