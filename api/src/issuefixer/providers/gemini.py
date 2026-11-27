"""LLM provider abstraction — currently wraps Google Gemini."""

from __future__ import annotations

from dataclasses import dataclass

import google.generativeai as genai

from ..config import settings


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
        import asyncio

        model_name = model or settings.gemini_model_heavy
        full_prompt = f"{system}\n\n{prompt}" if system else prompt

        def _call() -> genai.types.GenerateContentResponse:
            m = genai.GenerativeModel(model_name)  # type: ignore[attr-defined]
            return m.generate_content(full_prompt)

        response = await asyncio.get_event_loop().run_in_executor(None, _call)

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


def get_provider() -> GeminiProvider | MockProvider:
    if settings.mock_mode or not settings.gemini_api_key:
        return MockProvider()
    return GeminiProvider()
