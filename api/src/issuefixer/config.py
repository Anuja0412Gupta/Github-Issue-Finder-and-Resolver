"""Application settings — loaded from environment variables or .env file."""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # GitHub
    github_token: str = Field(default="", description="Read-only GitHub PAT")

    # LLM
    gemini_api_key: str = Field(default="", description="Google AI Studio key")
    gemini_model_heavy: str = "gemini-3.5-flash"
    gemini_model_fast: str = "gemini-3.5-flash-lite"

    # Database
    database_url: str = Field(default="sqlite+aiosqlite:///./issuefixer.db")

    # Security
    secret_key: str = Field(default="dev-secret-change-me")

    # Runner limits
    job_timeout_seconds: int = 300
    max_concurrent_runs: int = 2
    max_repo_size_mb: int = 100
    max_diff_bytes: int = 50_000
    max_tool_calls: int = 50
    max_fixer_retries: int = 3

    # Mock mode
    mock_mode: bool = False

    # CORS
    allowed_origin: str = "http://localhost:3000"


settings = Settings()
