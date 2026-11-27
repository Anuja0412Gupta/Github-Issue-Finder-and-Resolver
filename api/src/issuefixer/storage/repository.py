"""Run repository — CRUD operations for runs."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..schemas import RunRequest, RunState, RunStatus
from .database import RunRecord as DBRun


class RunRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(self, req: RunRequest) -> str:
        run_id = str(uuid.uuid4())
        record = DBRun(
            run_id=run_id,
            repo_url=req.repo_url,
            issue_number=req.issue_number,
            branch=req.branch,
            status=RunStatus.QUEUED.value,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        self.session.add(record)
        await self.session.commit()
        return run_id

    async def get(self, run_id: str) -> DBRun | None:
        result = await self.session.execute(select(DBRun).where(DBRun.run_id == run_id))
        return result.scalar_one_or_none()

    async def list_all(self, limit: int = 50) -> list[DBRun]:
        result = await self.session.execute(
            select(DBRun).order_by(DBRun.created_at.desc()).limit(limit)
        )
        return list(result.scalars().all())

    async def update_status(self, run_id: str, status: RunStatus, **kwargs: object) -> None:
        record = await self.get(run_id)
        if record:
            record.status = status.value
            record.updated_at = datetime.utcnow()
            for k, v in kwargs.items():
                setattr(record, k, v)
            await self.session.commit()

    async def save_state(self, state: RunState) -> None:
        record = await self.get(state.run_id)
        if record:
            record.state_json = state.model_dump_json()
            record.status = state.status.value
            record.pinned_commit = state.pinned_commit
            record.detected_language = state.detected_language
            record.support_level = state.support_level.value if state.support_level else None
            record.stop_reason = state.stop_reason
            record.runtime_seconds = state.runtime_seconds
            record.estimated_cost_usd = state.estimated_cost_usd
            if state.fixer_attempts:
                record.patch = state.fixer_attempts[-1].patch
            if state.reproducer:
                record.regression_test = state.reproducer.test_code
            if state.verifier_results:
                record.verifier_feedback = state.verifier_results[-1].feedback
            record.updated_at = datetime.utcnow()
            await self.session.commit()
