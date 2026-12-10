"""Orchestrator — deterministic state machine controlling the full agent pipeline."""

from __future__ import annotations

import time
from pathlib import Path

import structlog

from ..adapters.profiler import profile_repo
from ..agents.explorer import ExplorerAgent
from ..agents.fixer import FixerAgent
from ..agents.reproducer import ReproducerAgent
from ..agents.triage import TriageAgent
from ..agents.verifier import VerifierAgent
from ..config import settings
from ..github.client import GitHubClient
from ..guards.input_guard import check_prompt_injection
from ..providers.gemini import get_provider
from ..runner.job_runner import JobRunner
from ..schemas import (
    AgentEvent,
    AgentName,
    ReproducerResult,
    RunState,
    RunStatus,
    SupportLevel,
)

log = structlog.get_logger()


class Orchestrator:
    """Controls the full issue-fixing pipeline with budgets, retries, and stop conditions."""

    def __init__(self, repo_path: str) -> None:
        self._repo_path = repo_path
        provider = get_provider()
        self._triage = TriageAgent(provider)
        self._explorer = ExplorerAgent(provider)
        self._reproducer = ReproducerAgent(provider)
        self._fixer = FixerAgent(provider)
        self._verifier = VerifierAgent(provider)
        self._runner = JobRunner(repo_path)

    async def run(self, state: RunState) -> RunState:
        start = time.monotonic()
        log.info("orchestrator.start", run_id=state.run_id)

        # --- Step 1: Fetch issue ---
        gh = GitHubClient()
        try:
            owner, repo = GitHubClient.parse_repo_url(state.repo_url)
            issue = await gh.get_issue(owner, repo, state.issue_number)
            meta = await gh.get_repo(owner, repo)
            # Pin to latest commit if not specified
            if not state.pinned_commit:
                state.pinned_commit = await gh.get_latest_commit(owner, repo, meta.default_branch)
        except Exception as e:
            return _fail(state, f"GitHub fetch failed: {e}", start)
        finally:
            await gh.close()

        # --- Step 2: Input guard ---
        try:
            check_prompt_injection(f"{issue.title}\n{issue.body}\n" + "\n".join(issue.comments))
        except Exception as e:
            return _fail(state, f"Input guard: {e}", start)

        # --- Step 3: Repo profile ---
        profile = profile_repo(self._repo_path)
        state.detected_language = profile.language
        state.support_level = profile.support_level

        if profile.support_level == SupportLevel.UNSUPPORTED:
            state.status = RunStatus.UNSUPPORTED
            state.stop_reason = profile.support_reason
            state.runtime_seconds = time.monotonic() - start
            return state

        # --- Step 4: Setup environment (baseline) ---
        setup_ok = await self._runner.setup(profile)
        if not setup_ok:
            state.status = RunStatus.UNSUPPORTED
            state.stop_reason = "Environment setup failed — could not install dependencies."
            state.runtime_seconds = time.monotonic() - start
            return state

        # --- Step 5: Triage ---
        try:
            _emit(state, AgentName.TRIAGE, "started", "Analyzing issue description")
            triage, usage = await self._triage.run(
                state, issue.title, issue.body, issue.comments
            )
            state.triage = triage
            _add_usage(state, usage)
            _emit(
                state,
                AgentName.TRIAGE,
                "completed",
                f"Extracted {len(triage.keywords)} keywords",
            )
        except Exception as e:
            return _fail(state, f"Triage failed: {e}", start)

        # --- Step 6: Explorer ---
        try:
            _emit(state, AgentName.EXPLORER, "started", "Searching repository for candidate files")
            explorer, usage = await self._explorer.run(state, triage, self._repo_path)
            state.explorer = explorer
            _add_usage(state, usage)
            _emit(
                state,
                AgentName.EXPLORER,
                "completed",
                f"Ranked {len(explorer.candidates)} candidate files",
            )
        except Exception as e:
            return _fail(state, f"Explorer failed: {e}", start)

        # --- Step 7: Reproducer ---
        try:
            _emit(state, AgentName.REPRODUCER, "started", "Writing focused regression test")
            reproducer, usage = await self._reproducer.run(
                state, triage, explorer, self._repo_path,
                profile.language or "unknown",
                profile.test_framework,
            )
            state.reproducer = reproducer
            _add_usage(state, usage)

            # Write test file and run it to confirm it fails
            test_path = Path(self._repo_path) / reproducer.test_file_path
            test_path.parent.mkdir(parents=True, exist_ok=True)
            test_path.write_text(reproducer.test_code, encoding="utf-8")

            run_result = await self._runner.run_command(reproducer.test_command)
            reproducer.failure_output = run_result.output
            # Regression test should FAIL on unfixed code
            reproducer.confirmed_failing = run_result.exit_code != 0
            reproducer.is_verified = True
            _emit(
                state,
                AgentName.REPRODUCER,
                "completed",
                f"Confirmed failing={reproducer.confirmed_failing}",
            )

            if not reproducer.confirmed_failing:
                log.warning("reproducer.not_failing", run_id=state.run_id)
                # Continue as unverified — don't block
        except Exception as e:
            log.warning("reproducer.error", run_id=state.run_id, error=str(e))
            # Non-fatal — continue

        # --- Step 8: Fixer + Verifier loop ---
        last_feedback: str | None = None
        last_patch: str | None = None

        for attempt in range(1, settings.max_fixer_retries + 1):
            if _budget_exceeded(state):
                state.status = RunStatus.UNRESOLVED
                state.stop_reason = "Budget exceeded"
                break

            # Fixer
            try:
                _emit(state, AgentName.FIXER, "started", f"Generating fix (attempt {attempt})")
                fixer_result, usage = await self._fixer.run(
                    state, triage, explorer, state.reproducer or _empty_reproducer(),
                    self._repo_path, attempt, last_feedback,
                )
                state.fixer_attempts.append(fixer_result)
                _add_usage(state, usage)

                # Detect repeated diff — stop if same patch
                if last_patch and last_patch == fixer_result.patch:
                    state.status = RunStatus.UNRESOLVED
                    state.stop_reason = "Repeated diff — fixer is stuck"
                    _emit(state, AgentName.FIXER, "completed", "Repeated diff detected")
                    break
                last_patch = fixer_result.patch

            except Exception as e:
                return _fail(state, f"Fixer attempt {attempt} failed: {e}", start)

            # Apply edits (preferred: exact snippet replacement -> real git diff)
            apply_ok = False
            apply_err = "Patch could not be applied cleanly."
            if fixer_result.edits:
                apply_ok, diff_or_err = await self._runner.apply_edits(fixer_result.edits)
                if apply_ok:
                    fixer_result.patch = diff_or_err
                else:
                    apply_err = diff_or_err

            if not apply_ok:
                apply_ok = await self._runner.apply_patch(fixer_result.patch)

            if not apply_ok:
                last_feedback = apply_err
                _emit(state, AgentName.FIXER, "error", f"Attempt {attempt}: {apply_err}")
                await self._runner.reset_to_baseline()
                continue

            _emit(
                state,
                AgentName.FIXER,
                "completed",
                f"Applied patch on attempt {attempt} ({len(fixer_result.changed_files)} files)",
            )

            # Run regression test
            if state.reproducer:
                reg_result = await self._runner.run_command(state.reproducer.test_command)
                regression_output = reg_result.output
            else:
                regression_output = "(no regression test)"

            # Run suite subset
            suite_result = await self._runner.run_command(profile.test_commands[:1])
            suite_output = suite_result.output if suite_result else None

            # Verifier
            try:
                _emit(state, AgentName.VERIFIER, "started", f"Reviewing attempt {attempt}")
                verifier_result, usage = await self._verifier.run(
                    state, fixer_result, state.reproducer or _empty_reproducer(),
                    regression_output, suite_output,
                )
                state.verifier_results.append(verifier_result)
                _add_usage(state, usage)
                last_feedback = verifier_result.feedback
                _emit(
                    state,
                    AgentName.VERIFIER,
                    "completed",
                    f"Attempt {attempt}: passed={verifier_result.passed}",
                )
            except Exception as e:
                log.warning("verifier.error", run_id=state.run_id, error=str(e))
                await self._runner.reset_to_baseline()
                continue

            if verifier_result.passed:
                state.status = RunStatus.RESOLVED
                state.stop_reason = f"Verified on attempt {attempt}"
                break

            # Reset repo for next attempt
            await self._runner.reset_to_baseline()

        else:
            # Exhausted retries
            if state.status == RunStatus.RUNNING:
                state.status = RunStatus.UNRESOLVED
                state.stop_reason = f"Exhausted {settings.max_fixer_retries} fixer retries"

        state.runtime_seconds = time.monotonic() - start
        log.info("orchestrator.done", run_id=state.run_id, status=state.status)
        return state


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _emit(state: RunState, agent: AgentName, event_type: str, message: str) -> None:
    state.agent_events.append(AgentEvent(agent=agent, event_type=event_type, message=message))


def _fail(state: RunState, reason: str, start: float) -> RunState:
    state.status = RunStatus.FAILED
    state.stop_reason = reason
    state.runtime_seconds = time.monotonic() - start
    log.error("orchestrator.failed", run_id=state.run_id, reason=reason)
    return state


def _add_usage(state: RunState, usage) -> None:  # type: ignore[no-untyped-def]
    state.total_tokens_used += usage.total_tokens
    state.estimated_cost_usd += usage.estimated_cost_usd


def _budget_exceeded(state: RunState) -> bool:
    return state.total_tokens_used > 500_000  # ~0.50 USD ceiling


def _empty_reproducer() -> ReproducerResult:
    return ReproducerResult(
        test_code="",
        test_file_path="",
        test_command=[],
        confirmed_failing=False,
    )
