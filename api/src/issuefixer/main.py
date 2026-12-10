"""FastAPI application entry point."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .routers import health, runs
from .storage.database import init_db

log = structlog.get_logger()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    log.info("startup", mock_mode=settings.mock_mode)
    try:
        await asyncio.wait_for(init_db(), timeout=15.0)
    except Exception as exc:
        # Don't block uvicorn port binding if managed DB is slow to wake up
        log.warning("startup.init_db_deferred", error=str(exc))
    yield
    log.info("shutdown")


app = FastAPI(
    title="Issue Fixer API",
    version="0.1.0",
    description="Multi-agent GitHub issue fixing system",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.allowed_origin, "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["*"],
)

app.include_router(health.router, tags=["health"])
app.include_router(runs.router, prefix="/api/v1", tags=["runs"])
