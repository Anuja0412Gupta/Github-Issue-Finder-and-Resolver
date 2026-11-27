"""Input guards — validate and sanitize inputs before any processing."""

from __future__ import annotations

import re

from ..config import settings
from ..github.client import GitHubClient, RepoMeta

INJECTION_PATTERNS = [
    r"ignore\s+previous\s+instructions",
    r"system\s*prompt",
    r"you\s+are\s+now",
    r"<\s*script",
    r"eval\s*\(",
]

SECRET_PATTERNS = [
    r"(?i)(api[_-]?key|token|secret|password|bearer)\s*[:=]\s*\S+",
    r"ghp_[a-zA-Z0-9]{20,}",
    r"github_pat_[a-zA-Z0-9_]{20,}",
    r"AIza[0-9A-Za-z\-_]{35}",
]


class InputGuardError(Exception):
    pass


def check_prompt_injection(text: str) -> None:
    for pattern in INJECTION_PATTERNS:
        if re.search(pattern, text, re.IGNORECASE):
            raise InputGuardError("Potential prompt injection detected in input text.")


def redact_secrets(text: str) -> str:
    for pattern in SECRET_PATTERNS:
        text = re.sub(pattern, "[REDACTED]", text)
    return text


async def validate_run_request(repo_url: str, issue_number: int) -> RepoMeta:
    """Validate URL, fetch repo metadata, check size limits."""
    client = GitHubClient()
    try:
        owner, repo = GitHubClient.parse_repo_url(repo_url)
    except ValueError as e:
        raise InputGuardError(str(e)) from e

    try:
        meta = await client.get_repo(owner, repo)
    except Exception as e:
        raise InputGuardError(f"Cannot access repository: {e}") from e
    finally:
        await client.close()

    size_mb = meta.size_kb / 1024
    if size_mb > settings.max_repo_size_mb:
        raise InputGuardError(
            f"Repository is too large ({size_mb:.0f} MB > {settings.max_repo_size_mb} MB limit)."
        )

    if issue_number < 1:
        raise InputGuardError("Issue number must be a positive integer.")

    return meta
