"""LLM provider abstraction — currently wraps Google Gemini with rate-limit retry & fallback."""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass

import google.generativeai as genai
import structlog

from ..config import settings

log = structlog.get_logger()

# Ordered fallback models when a model's daily free-tier quota is exhausted
_FALLBACK_MODELS = [
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemma-4-31b-it",
]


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
        primary = model or settings.gemini_model_heavy
        candidate_models = [primary] + [m for m in _FALLBACK_MODELS if m != primary]
        full_prompt = f"{system}\n\n{prompt}" if system else prompt

        last_exc: Exception | None = None
        response: genai.types.GenerateContentResponse | None = None

        for active_model in candidate_models:
            def _call(m_name: str = active_model) -> genai.types.GenerateContentResponse:
                m = genai.GenerativeModel(m_name)  # type: ignore[attr-defined]
                return m.generate_content(full_prompt)

            for attempt in range(1, 4):
                try:
                    response = await asyncio.get_running_loop().run_in_executor(None, _call)
                    break
                except Exception as exc:
                    last_exc = exc
                    msg = str(exc)

                    # Daily quota exhausted or model unavailable -> fall back to next model
                    if _is_daily_quota_or_unavailable(msg):
                        log.warning(
                            "gemini.model_fallback",
                            from_model=active_model,
                            reason=msg[:160],
                        )
                        break

                    # Per-minute rate limit or transient 503 -> wait and retry same model
                    if _is_transient_or_rpm(msg) and attempt < 3:
                        delay = _extract_retry_delay(msg, default=min(15.0 * attempt, 60.0))
                        log.warning(
                            "gemini.rate_limit_retry",
                            model=active_model,
                            attempt=attempt,
                            delay_seconds=delay,
                        )
                        await asyncio.sleep(delay)
                        continue
                    raise

            if response is not None:
                break

        if response is None:
            assert last_exc is not None
            raise last_exc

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


def _is_daily_quota_or_unavailable(msg: str) -> bool:
    return (
        "PerDay" in msg
        or "RequestsPerDay" in msg
        or "404" in msg
        or "not found" in msg.lower()
        or "no longer available" in msg.lower()
    )


def _is_transient_or_rpm(msg: str) -> bool:
    return (
        "429" in msg
        or "ResourceExhausted" in msg
        or "503" in msg
        or "ServiceUnavailable" in msg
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
