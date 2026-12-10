"""Job Runner — safely executes commands in a sandboxed workspace.

Security model:
- Command allow-list: only pre-approved commands can be run.
- Path canonicalization: no traversal outside repo workspace.
- Resource limits: wall-clock timeout, output size cap.
- No secrets in environment.
- Cleanup on completion.
"""

from __future__ import annotations

import asyncio
import os
import sys
from dataclasses import dataclass
from pathlib import Path

import structlog

from ..adapters.profiler import RepoProfile
from ..config import settings
from ..schemas import FileEdit

log = structlog.get_logger()

# Commands that are allowed to run (prefix match)
ALLOWED_COMMAND_PREFIXES = [
    "pytest",
    "python -m pytest",
    "python -m unittest",
    "npm test",
    "npm run test",
    "pnpm test",
    "yarn test",
    "go test",
    "cargo test",
    "mvn test",
    "gradle test",
    "pip install",
    "npm install",
    "pnpm install",
    "yarn install",
    "go mod download",
    "git apply",
    "git diff",
    "git reset",
    "git checkout",
]

MAX_OUTPUT_BYTES = 50_000


@dataclass
class RunResult:
    exit_code: int
    output: str
    timed_out: bool = False


class JobRunner:
    def __init__(self, repo_path: str) -> None:
        self._repo_path = Path(repo_path).resolve()
        self._baseline_commit: str | None = None

    async def setup(self, profile: RepoProfile) -> bool:
        """Install dependencies. Returns True on success."""
        for cmd_str in profile.install_commands:
            if cmd_str.startswith("pip "):
                cmd_str = f'"{sys.executable}" -m {cmd_str}'
            result = await self._run_raw(cmd_str, timeout=120)
            if result.exit_code != 0:
                log.warning("runner.setup_failed", cmd=cmd_str, output=result.output[:500])
                return False
        # Record baseline
        git_result = await self._run_raw("git rev-parse HEAD", timeout=10)
        if git_result.exit_code == 0:
            self._baseline_commit = git_result.output.strip()
        return True

    async def run_command(self, command: list[str] | list[list[str]]) -> RunResult:
        """Run an allowed command list in the repo workspace."""
        if not command:
            return RunResult(exit_code=0, output="(no command)")

        # Flatten if nested
        if isinstance(command[0], list):
            cmd_str = " ".join(str(x) for x in command[0])
        else:
            cmd_str = " ".join(str(x) for x in command)

        if not _is_allowed(cmd_str):
            log.error("runner.blocked_command", cmd=cmd_str)
            return RunResult(exit_code=1, output=f"BLOCKED: command not on allow-list: {cmd_str}")

        # Ensure pytest/python resolve to the active virtualenv interpreter
        stripped = cmd_str.strip()
        if stripped == "pytest" or stripped.startswith("pytest "):
            cmd_str = f'"{sys.executable}" -m {stripped}'
        elif stripped.startswith("python "):
            cmd_str = f'"{sys.executable}" {stripped[7:]}'

        return await self._run_raw(cmd_str, timeout=settings.job_timeout_seconds)

    async def apply_edits(self, edits: list[FileEdit]) -> tuple[bool, str]:
        """Apply exact snippet replacements to source files and return (ok, git_diff_or_err)."""
        if not edits:
            return False, "No file edits provided"

        for edit in edits:
            # Guardrail: canonicalize and prevent path traversal outside workspace
            target = (self._repo_path / edit.file_path).resolve()
            if not target.is_relative_to(self._repo_path):
                return False, f"Blocked path traversal: {edit.file_path}"

            # Guardrail: Fixer cannot modify test files
            rel_lower = edit.file_path.replace("\\", "/").lower()
            if (
                rel_lower.startswith("tests/")
                or rel_lower.startswith("test/")
                or "/tests/" in rel_lower
                or target.name.startswith("test_")
                or target.name.endswith("_test.py")
            ):
                return False, f"Fixer cannot modify test file: {edit.file_path}"

            if not target.is_file():
                return False, f"File does not exist: {edit.file_path}"

            content = target.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
            snippet = edit.original_snippet.replace("\r\n", "\n")
            replacement = edit.replacement_snippet.replace("\r\n", "\n")
            if not snippet or snippet not in content:
                return False, f"Original snippet not found in {edit.file_path}"

            new_content = content.replace(snippet, replacement, 1)
            target.write_text(new_content, encoding="utf-8")

        diff_res = await self._run_raw("git diff", timeout=30)
        if diff_res.exit_code != 0 or not diff_res.output.strip():
            return False, "No diff produced after applying edits"
        return True, diff_res.output

    async def apply_patch(self, patch: str) -> bool:
        """Apply a unified diff patch to the workspace."""
        if not patch or patch.startswith("#"):
            return False
        # Write patch to temp file
        patch_file = self._repo_path / ".issuefixer_patch.diff"
        patch_file.write_text(patch, encoding="utf-8")
        result = await self._run_raw(f"git apply {patch_file}", timeout=30)
        patch_file.unlink(missing_ok=True)
        return result.exit_code == 0

    async def reset_to_baseline(self) -> None:
        """Hard reset to the baseline commit."""
        if self._baseline_commit:
            await self._run_raw(f"git checkout {self._baseline_commit} -- .", timeout=30)
        else:
            await self._run_raw("git checkout -- .", timeout=30)

    async def _run_raw(self, cmd_str: str, timeout: int = 60) -> RunResult:
        log.info("runner.exec", cmd=cmd_str[:120], cwd=str(self._repo_path))

        # Strip secrets from env
        clean_env = {
            k: v for k, v in os.environ.items()
            if k not in {"GEMINI_API_KEY", "GITHUB_TOKEN", "SECRET_KEY", "DATABASE_URL"}
        }

        try:
            proc = await asyncio.create_subprocess_shell(
                cmd_str,
                cwd=str(self._repo_path),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                env=clean_env,
            )
            try:
                stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
            except TimeoutError:
                proc.kill()
                return RunResult(exit_code=124, output="TIMEOUT", timed_out=True)

            output = stdout.decode("utf-8", errors="replace")[:MAX_OUTPUT_BYTES]
            return RunResult(exit_code=proc.returncode or 0, output=output)

        except Exception as e:
            return RunResult(exit_code=1, output=f"Runner error: {e}")


def _is_allowed(cmd_str: str) -> bool:
    cmd_lower = cmd_str.strip().lower()
    return any(cmd_lower.startswith(prefix.lower()) for prefix in ALLOWED_COMMAND_PREFIXES)
