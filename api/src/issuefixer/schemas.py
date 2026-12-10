"""Shared Pydantic schemas for the entire system."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    RESOLVED = "resolved"
    UNRESOLVED = "unresolved"
    UNVERIFIED = "unverified"
    UNSUPPORTED = "unsupported"
    FAILED = "failed"
    CANCELLED = "cancelled"


class AgentName(StrEnum):
    TRIAGE = "triage"
    EXPLORER = "explorer"
    REPRODUCER = "reproducer"
    FIXER = "fixer"
    VERIFIER = "verifier"
    ORCHESTRATOR = "orchestrator"


class SupportLevel(StrEnum):
    SUPPORTED = "supported"
    PARTIAL = "partially_supported"
    UNSUPPORTED = "unsupported"


# ---------------------------------------------------------------------------
# Input/output models
# ---------------------------------------------------------------------------


class RunRequest(BaseModel):
    repo_url: str = Field(..., description="GitHub repository URL")
    issue_number: int = Field(..., ge=1)
    branch: str | None = Field(None, description="Branch or commit SHA (optional)")
    setup_hints: str | None = Field(None, description="User-provided setup hints")


class RunSummary(BaseModel):
    run_id: str
    status: RunStatus
    repo_url: str
    issue_number: int
    created_at: datetime
    updated_at: datetime


class RunDetail(RunSummary):
    pinned_commit: str | None = None
    detected_language: str | None = None
    support_level: SupportLevel | None = None
    patch: str | None = None
    regression_test: str | None = None
    verifier_feedback: str | None = None
    stop_reason: str | None = None
    runtime_seconds: float | None = None
    estimated_cost_usd: float | None = None
    token_usage: dict[str, int] | None = None
    agent_events: list[AgentEvent] = []


# ---------------------------------------------------------------------------
# Agent handoff / state models
# ---------------------------------------------------------------------------


class TriageResult(BaseModel):
    expected_behavior: str
    actual_behavior: str
    reproduction_hints: list[str]
    keywords: list[str]
    uncertainty: str | None = None


class ExplorerCandidate(BaseModel):
    file_path: str
    relevance_score: float = Field(ge=0.0, le=1.0)
    evidence: str


class ExplorerResult(BaseModel):
    candidates: list[ExplorerCandidate]
    summary: str


class ReproducerResult(BaseModel):
    test_code: str
    test_file_path: str
    test_command: list[str]
    confirmed_failing: bool
    failure_output: str | None = None
    is_verified: bool = False


class FileEdit(BaseModel):
    file_path: str
    original_snippet: str
    replacement_snippet: str


class FixerResult(BaseModel):
    patch: str
    root_cause: str
    changed_files: list[str]
    edits: list[FileEdit] = []
    attempt_number: int


class VerifierResult(BaseModel):
    passed: bool
    regression_test_output: str
    suite_output: str | None = None
    regressions_found: list[str] = []
    suspicious_shortcuts: list[str] = []
    feedback: str


class RunState(BaseModel):
    run_id: str
    repo_url: str
    issue_number: int
    pinned_commit: str | None = None
    setup_hints: str | None = None

    # Detection
    detected_language: str | None = None
    support_level: SupportLevel | None = None
    support_reason: str | None = None

    # Agent outputs
    triage: TriageResult | None = None
    explorer: ExplorerResult | None = None
    reproducer: ReproducerResult | None = None
    fixer_attempts: list[FixerResult] = []
    verifier_results: list[VerifierResult] = []

    # Budgets
    total_tokens_used: int = 0
    estimated_cost_usd: float = 0.0
    tool_calls_used: int = 0
    fixer_retries: int = 0

    # Final
    status: RunStatus = RunStatus.QUEUED
    stop_reason: str | None = None
    runtime_seconds: float | None = None
    agent_events: list[AgentEvent] = []


class AgentEvent(BaseModel):
    agent: AgentName
    event_type: str  # started | completed | error | tool_call
    message: str
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    metadata: dict[str, Any] = {}
