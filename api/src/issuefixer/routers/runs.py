"""Runs router — create, list, get, cancel runs."""

from __future__ import annotations

import asyncio
from typing import Annotated

import structlog
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from ..guards.input_guard import InputGuardError, validate_run_request
from ..schemas import RunDetail, RunRequest, RunState, RunStatus, RunSummary, SupportLevel
from ..storage.database import get_session
from ..storage.repository import RunRepository

log = structlog.get_logger()
router = APIRouter()

# In-memory running set (for cancellation)
_active_runs: dict[str, asyncio.Task[None]] = {}


@router.post("/runs", response_model=RunSummary, status_code=202)
async def create_run(
    req: RunRequest,
    background_tasks: BackgroundTasks,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> RunSummary:
    # Validate
    try:
        await validate_run_request(req.repo_url, req.issue_number)
    except InputGuardError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e

    repo = RunRepository(session)
    run_id = await repo.create(req)

    # Dispatch background job
    background_tasks.add_task(_run_job, run_id, req)

    record = await repo.get(run_id)
    assert record is not None
    return RunSummary(
        run_id=run_id,
        status=RunStatus.QUEUED,
        repo_url=req.repo_url,
        issue_number=req.issue_number,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


@router.get("/runs", response_model=list[RunSummary])
async def list_runs(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[RunSummary]:
    repo = RunRepository(session)
    records = await repo.list_all()
    return [
        RunSummary(
            run_id=r.run_id,
            status=RunStatus(r.status),
            repo_url=r.repo_url,
            issue_number=r.issue_number,
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in records
    ]


@router.get("/runs/{run_id}", response_model=RunDetail)
async def get_run(
    run_id: str,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> RunDetail:
    repo = RunRepository(session)
    record = await repo.get(run_id)
    if not record:
        raise HTTPException(status_code=404, detail="Run not found")

    agent_events = []
    if record.state_json:
        try:
            saved_state = RunState.model_validate_json(record.state_json)
            agent_events = saved_state.agent_events
        except Exception:
            pass

    return RunDetail(
        run_id=record.run_id,
        status=RunStatus(record.status),
        repo_url=record.repo_url,
        issue_number=record.issue_number,
        created_at=record.created_at,
        updated_at=record.updated_at,
        pinned_commit=record.pinned_commit,
        detected_language=record.detected_language,
        support_level=SupportLevel(record.support_level) if record.support_level else None,
        patch=record.patch,
        regression_test=record.regression_test,
        verifier_feedback=record.verifier_feedback,
        stop_reason=record.stop_reason,
        runtime_seconds=record.runtime_seconds,
        estimated_cost_usd=record.estimated_cost_usd,
        agent_events=agent_events,
    )


@router.delete("/runs/{run_id}", status_code=204)
async def cancel_run(
    run_id: str,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> None:
    repo = RunRepository(session)
    record = await repo.get(run_id)
    if not record:
        raise HTTPException(status_code=404, detail="Run not found")
    if run_id in _active_runs:
        _active_runs[run_id].cancel()
    await repo.update_status(run_id, RunStatus.CANCELLED, stop_reason="Cancelled by user")


async def _run_job(run_id: str, req: RunRequest) -> None:
    """Background task: clone repo, run orchestrator, save results."""
    import tempfile

    from ..agents.orchestrator import Orchestrator
    from ..github.client import GitHubClient
    from ..schemas import RunState, RunStatus
    from ..storage.database import AsyncSessionLocal
    from ..storage.repository import RunRepository

    async with AsyncSessionLocal() as session:
        repo = RunRepository(session)
        await repo.update_status(run_id, RunStatus.RUNNING)

    try:
        # Clone repo to temp dir
        with tempfile.TemporaryDirectory(prefix=f"issuefixer_{run_id}_") as tmpdir:
            owner, repo_name = GitHubClient.parse_repo_url(req.repo_url)
            clone_url = f"https://github.com/{owner}/{repo_name}.git"

            import subprocess
            clone_result = subprocess.run(
                ["git", "clone", "--depth=50", clone_url, tmpdir],
                capture_output=True, timeout=120
            )
            if clone_result.returncode != 0:
                raise RuntimeError(f"Clone failed: {clone_result.stderr.decode()}")

            state = RunState(
                run_id=run_id,
                repo_url=req.repo_url,
                issue_number=req.issue_number,
                setup_hints=req.setup_hints,
                status=RunStatus.RUNNING,
            )

            orchestrator = Orchestrator(tmpdir)
            final_state = await orchestrator.run(state)

            async with AsyncSessionLocal() as session:
                run_repo = RunRepository(session)
                await run_repo.save_state(final_state)

    except Exception as e:
        log.error("job.failed", run_id=run_id, error=str(e))
        async with AsyncSessionLocal() as session:
            run_repo = RunRepository(session)
            await run_repo.update_status(
                run_id, RunStatus.FAILED, stop_reason=f"Job error: {e}"
            )
