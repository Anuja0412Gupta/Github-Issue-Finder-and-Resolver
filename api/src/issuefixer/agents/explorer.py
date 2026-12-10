"""Explorer Agent — searches repo files and returns ranked candidate locations."""

from __future__ import annotations

import os
from pathlib import Path

import structlog

from ..config import settings
from ..providers.gemini import GeminiProvider, MockProvider, ProviderUsage
from ..schemas import ExplorerCandidate, ExplorerResult, RunState, TriageResult
from .utils import extract_json_dict

log = structlog.get_logger()

SYSTEM_PROMPT = """You are a code search specialist.
Given a triage summary and a list of repository files, identify the most likely files and functions
that contain the bug. Return ONLY valid JSON — no markdown, no explanation outside the JSON.

Schema:
{
  "candidates": [
    {
      "file_path": "relative/path.py",
      "relevance_score": 0.95,
      "evidence": "reason this file is relevant"
    }
  ],
  "summary": "one paragraph explaining the most likely root-cause location"
}

Rules:
- Include at most 10 candidates.
- relevance_score must be between 0.0 and 1.0.
- Only use file paths that exist in the provided file list.
- Do NOT suggest edits. Only locate suspects."""


class ExplorerAgent:
    def __init__(self, provider: GeminiProvider | MockProvider) -> None:
        self._provider = provider

    async def run(
        self,
        state: RunState,
        triage: TriageResult,
        repo_path: str,
    ) -> tuple[ExplorerResult, ProviderUsage]:
        log.info("explorer.start", run_id=state.run_id)

        # Collect source files (capped to avoid huge prompts)
        file_list = _collect_source_files(repo_path, max_files=300)

        prompt = f"""Repository: {state.repo_url}
Issue #{state.issue_number}

Triage Summary:
- Expected: {triage.expected_behavior}
- Actual: {triage.actual_behavior}
- Hints: {', '.join(triage.reproduction_hints)}
- Keywords: {', '.join(triage.keywords)}

Repository files ({len(file_list)} shown):
{chr(10).join(file_list[:300])}

Identify the top candidate files/functions containing the bug."""

        resp = await self._provider.complete(
            prompt,
            system=SYSTEM_PROMPT,
            model=settings.gemini_model_fast,
        )

        result = _parse_explorer(resp.text)
        if not result.candidates:
            result = _keyword_fallback(repo_path, file_list, triage.keywords)
        log.info("explorer.done", run_id=state.run_id, candidates=len(result.candidates))
        return result, resp.usage


def _collect_source_files(repo_path: str, max_files: int = 300) -> list[str]:
    root = Path(repo_path)
    skip_dirs = {".git", "node_modules", "__pycache__", ".tox", "dist", "build", ".venv", "venv"}
    skip_exts = {".pyc", ".pyo", ".class", ".o", ".so", ".dylib", ".dll", ".png", ".jpg", ".ico"}
    files: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in skip_dirs]
        for fname in filenames:
            if Path(fname).suffix not in skip_exts:
                rel = os.path.relpath(os.path.join(dirpath, fname), root)
                files.append(rel)
                if len(files) >= max_files:
                    return files
    return files


def _parse_explorer(text: str) -> ExplorerResult:
    try:
        data = extract_json_dict(text)
        candidates = [ExplorerCandidate(**c) for c in data.get("candidates", [])]
        return ExplorerResult(candidates=candidates, summary=data.get("summary", ""))
    except Exception:
        return ExplorerResult(candidates=[], summary=f"Explorer parsing failed. Raw: {text[:200]}")


def _keyword_fallback(
    repo_path: str, file_list: list[str], keywords: list[str]
) -> ExplorerResult:
    """Rank source files by keyword matches when LLM JSON parsing yields 0 candidates."""
    root = Path(repo_path)
    scored: list[tuple[int, str]] = []
    kw_lower = [k.lower() for k in keywords if len(k) >= 3]
    for rel in file_list:
        rel_norm = rel.replace("\\", "/")
        if "/test" in rel_norm.lower() or rel_norm.lower().startswith("test"):
            continue
        fp = root / rel
        if not fp.is_file():
            continue
        try:
            text = fp.read_text(encoding="utf-8", errors="ignore").lower()
        except Exception:
            continue
        score = sum(text.count(k) for k in kw_lower)
        if score > 0 or rel_norm.startswith("src/"):
            scored.append((score, rel))

    scored.sort(key=lambda x: x[0], reverse=True)
    candidates = [
        ExplorerCandidate(
            file_path=rel,
            relevance_score=min(0.9, 0.4 + 0.05 * sc),
            evidence=f"Keyword fallback match (hits={sc})",
        )
        for sc, rel in scored[:5]
    ]
    return ExplorerResult(candidates=candidates, summary="Ranked via keyword fallback.")
