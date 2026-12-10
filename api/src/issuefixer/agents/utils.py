"""Shared helper utilities for agent output parsing."""

from __future__ import annotations

import json
import re
from typing import Any


def extract_json_dict(text: str) -> dict[str, Any]:
    """Extract the first valid JSON object from an LLM response."""
    cleaned = re.sub(r"```(?:json)?\s*", "", text).replace("```", "").strip()
    try:
        parsed = json.loads(cleaned, strict=False)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass

    # Fall back to finding the outermost {...} block
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        parsed = json.loads(cleaned[start : end + 1], strict=False)
        if isinstance(parsed, dict):
            return parsed

    raise ValueError("No JSON object found in model output")
