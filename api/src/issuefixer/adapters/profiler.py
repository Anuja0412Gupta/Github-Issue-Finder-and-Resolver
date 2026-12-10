"""Repository profiler — detects language, test framework, build tools."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ..schemas import SupportLevel


@dataclass
class RepoProfile:
    language: str | None
    test_framework: str | None
    build_tool: str | None
    support_level: SupportLevel
    support_reason: str
    install_commands: list[str] = field(default_factory=list)
    test_commands: list[str] = field(default_factory=list)
    detected_files: list[str] = field(default_factory=list)


def profile_repo(repo_path: str) -> RepoProfile:
    """Inspect a checked-out repository and return its profile."""
    root = Path(repo_path)
    files = {f.name for f in root.iterdir() if f.is_file()}

    # Python
    if any(f in files for f in ("pyproject.toml", "setup.py", "setup.cfg", "requirements.txt")):
        framework = _detect_python_test_framework(root)
        test_cmd = (
            "python -m pytest -x" if framework == "pytest" else "python -m unittest discover"
        )
        return RepoProfile(
            language="python",
            test_framework=framework,
            build_tool="pip" if "requirements.txt" in files else "pip+pyproject",
            support_level=SupportLevel.SUPPORTED,
            support_reason="Python project detected with known test framework.",
            install_commands=_python_install_cmds(root, files),
            test_commands=[test_cmd],
            detected_files=list(files & {"pyproject.toml", "setup.py", "requirements.txt"}),
        )

    # JavaScript / TypeScript
    if "package.json" in files:
        pm = "pnpm" if "pnpm-lock.yaml" in files else ("yarn" if "yarn.lock" in files else "npm")
        return RepoProfile(
            language="javascript",
            test_framework="jest/vitest",
            build_tool=pm,
            support_level=SupportLevel.SUPPORTED,
            support_reason="Node.js project detected.",
            install_commands=[f"{pm} install --frozen-lockfile"],
            test_commands=[f"{pm} test -- --passWithNoTests"],
            detected_files=["package.json"],
        )

    # Go
    if "go.mod" in files:
        return RepoProfile(
            language="go",
            test_framework="go test",
            build_tool="go",
            support_level=SupportLevel.SUPPORTED,
            support_reason="Go module detected.",
            install_commands=["go mod download"],
            test_commands=["go test ./..."],
            detected_files=["go.mod"],
        )

    # Rust
    if "Cargo.toml" in files:
        return RepoProfile(
            language="rust",
            test_framework="cargo test",
            build_tool="cargo",
            support_level=SupportLevel.SUPPORTED,
            support_reason="Rust project detected.",
            install_commands=[],
            test_commands=["cargo test"],
            detected_files=["Cargo.toml"],
        )

    # Java — partial
    if "pom.xml" in files:
        return RepoProfile(
            language="java",
            test_framework="junit",
            build_tool="maven",
            support_level=SupportLevel.PARTIAL,
            support_reason="Java/Maven detected. Limited runner support.",
            install_commands=["mvn dependency:resolve -q"],
            test_commands=["mvn test -q"],
            detected_files=["pom.xml"],
        )

    return RepoProfile(
        language=None,
        test_framework=None,
        build_tool=None,
        support_level=SupportLevel.UNSUPPORTED,
        support_reason="No recognizable project manifest found.",
    )


def _detect_python_test_framework(root: Path) -> str:
    for cfg in (root / "pyproject.toml", root / "setup.cfg", root / "pytest.ini", root / "tox.ini"):
        if cfg.exists() and "pytest" in cfg.read_text(encoding="utf-8", errors="ignore"):
            return "pytest"
    return "pytest"  # default


def _python_install_cmds(root: Path, files: set[str]) -> list[str]:
    if "pyproject.toml" in files:
        return ["pip install -e '.[test,dev]' --quiet || pip install -e '.' --quiet"]
    if "requirements.txt" in files:
        cmds = ["pip install -r requirements.txt --quiet"]
        for extra in ("requirements-dev.txt", "requirements-test.txt"):
            if (root / extra).exists():
                cmds.append(f"pip install -r {extra} --quiet")
        return cmds
    return ["pip install -e . --quiet"]
