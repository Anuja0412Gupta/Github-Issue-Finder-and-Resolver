"""LLM provider abstraction — currently wraps Google Gemini."""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass

import google.generativeai as genai
import structlog

from ..config import settings

log = structlog.get_logger()


@dataclass
class ProviderUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    requests: int = 0
    estimated_cost_usd: float = 0.0


@dataclass
class ProviderResponse:
    text: str
    usage: ProviderUsage


# Approximate cost per 1M tokens (Gemini Flash free tier — verify current pricing)
_COST_PER_1M_INPUT = 0.075   # USD
_COST_PER_1M_OUTPUT = 0.30   # USD


class MockProvider:
    """Returns canned responses for testing without API calls."""

    async def complete(
        self, prompt: str, *, system: str = "", model: str | None = None
    ) -> ProviderResponse:
        return ProviderResponse(
            text='{"mock": true, "result": "This is a mock LLM response for testing."}',
            usage=ProviderUsage(
                prompt_tokens=10, completion_tokens=20, total_tokens=30, requests=1
            ),
        )


class GeminiProvider:
    def __init__(self) -> None:
        genai.configure(api_key=settings.gemini_api_key)  # type: ignore[attr-defined]

    async def complete(
        self,
        prompt: str,
        *,
        system: str = "",
        model: str | None = None,
    ) -> ProviderResponse:
        model_name = model or settings.gemini_model_heavy
        full_prompt = f"{system}\n\n{prompt}" if system else prompt

        def _call() -> genai.types.GenerateContentResponse:
            m = genai.GenerativeModel(model_name)  # type: ignore[attr-defined]
            return m.generate_content(full_prompt)

        max_attempts = 4
        response: genai.types.GenerateContentResponse | None = None
        for attempt in range(1, max_attempts + 1):
            try:
                response = await asyncio.get_running_loop().run_in_executor(None, _call)
                break
            except Exception as exc:
                msg = str(exc)
                is_rate_limit = "429" in msg or "ResourceExhausted" in msg or "quota" in msg.lower()
                is_transient = "503" in msg or "ServiceUnavailable" in msg
                if (is_rate_limit or is_transient) and attempt < max_attempts:
                    delay = _extract_retry_delay(msg, default=min(15.0 * attempt, 60.0))
                    log.warning(
                        "gemini.rate_limit_retry",
                        model=model_name,
                        attempt=attempt,
                        delay_seconds=delay,
                    )
                    await asyncio.sleep(delay)
                    continue
                raise

        assert response is not None

        text = response.text or ""
        usage_meta = getattr(response, "usage_metadata", None)
        pt = getattr(usage_meta, "prompt_token_count", 0) or 0
        ct = getattr(usage_meta, "candidates_token_count", 0) or 0

        cost = (pt / 1_000_000) * _COST_PER_1M_INPUT + (ct / 1_000_000) * _COST_PER_1M_OUTPUT

        return ProviderResponse(
            text=text,
            usage=ProviderUsage(
                prompt_tokens=pt,
                completion_tokens=ct,
                total_tokens=pt + ct,
                requests=1,
                estimated_cost_usd=cost,
            ),
        )


def _extract_retry_delay(msg: str, default: float = 20.0) -> float:
    """Parse retry delay from Gemini 429 error text, capped at 65s."""
    m = re.search(r"retry in (\d+(?:\.\d+)?)s", msg, re.IGNORECASE)
    if m:
        return min(float(m.group(1)) + 2.0, 65.0)
    m2 = re.search(r"retry_delay\s*\{\s*seconds:\s*(\d+)", msg)
    if m2:
        return min(float(m2.group(1)) + 2.0, 65.0)
    return default


def get_provider() -> GeminiProvider | MockProvider:
    if settings.mock_mode or not settings.gemini_api_key:
        return MockProvider()
    return GeminiProvider()
