"""GitHub API client — public read-only access with optional token."""

from __future__ import annotations

import re
from dataclasses import dataclass

import httpx

from ..config import settings


@dataclass
class IssueData:
    number: int
    title: str
    body: str
    comments: list[str]
    labels: list[str]
    state: str


@dataclass
class RepoMeta:
    full_name: str
    default_branch: str
    size_kb: int
    language: str | None
    topics: list[str]


class GitHubClient:
    BASE = "https://api.github.com"

    def __init__(self) -> None:
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        if settings.github_token:
            headers["Authorization"] = f"Bearer {settings.github_token}"
        self._client = httpx.AsyncClient(headers=headers, timeout=30.0)

    @staticmethod
    def parse_repo_url(url: str) -> tuple[str, str]:
        """Return (owner, repo) from a GitHub URL."""
        m = re.match(r"https?://github\.com/([^/]+)/([^/?.]+?)(?:\.git)?/?$", url)
        if not m:
            raise ValueError(f"Cannot parse GitHub URL: {url}")
        return m.group(1), m.group(2)

    async def get_repo(self, owner: str, repo: str) -> RepoMeta:
        r = await self._client.get(f"{self.BASE}/repos/{owner}/{repo}")
        r.raise_for_status()
        d = r.json()
        return RepoMeta(
            full_name=d["full_name"],
            default_branch=d["default_branch"],
            size_kb=d.get("size", 0),
            language=d.get("language"),
            topics=d.get("topics", []),
        )

    async def get_issue(self, owner: str, repo: str, number: int) -> IssueData:
        r = await self._client.get(f"{self.BASE}/repos/{owner}/{repo}/issues/{number}")
        r.raise_for_status()
        d = r.json()
        # Fetch comments
        comments: list[str] = []
        if d.get("comments", 0) > 0:
            cr = await self._client.get(
                f"{self.BASE}/repos/{owner}/{repo}/issues/{number}/comments"
            )
            if cr.status_code == 200:
                comments = [c["body"] for c in cr.json() if c.get("body")]
        return IssueData(
            number=number,
            title=d["title"],
            body=d.get("body") or "",
            comments=comments,
            labels=[lbl["name"] for lbl in d.get("labels", [])],
            state=d["state"],
        )

    async def get_latest_commit(self, owner: str, repo: str, branch: str) -> str:
        r = await self._client.get(f"{self.BASE}/repos/{owner}/{repo}/commits/{branch}")
        r.raise_for_status()
        return str(r.json()["sha"])

    async def close(self) -> None:
        await self._client.aclose()
