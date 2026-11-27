"""Evaluation script — benchmark multi-agent vs single-agent baseline."""

from __future__ import annotations

import asyncio
import csv
import json
import os
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

# ---------------------------------------------------------------------------
# A small fixed benchmark set — freeze before tuning prompts!
# Format: (repo_url, issue_number, expected_resolution)
# ---------------------------------------------------------------------------
BENCHMARK: list[tuple[str, int, str]] = [
    # Python examples
    ("https://github.com/pallets/click", 2451, "unknown"),
    ("https://github.com/psf/requests", 6525, "unknown"),
    # Add more as you evaluate them
]


@dataclass
class BenchmarkResult:
    repo_url: str
    issue_number: int
    run_id: str
    status: str
    language: str | None
    support_level: str | None
    runtime_seconds: float | None
    tokens_used: int
    estimated_cost_usd: float
    fixer_retries: int
    stop_reason: str | None
    verified: bool
    error: str | None = None


async def run_benchmark(api_url: str, limit: int = len(BENCHMARK)) -> list[BenchmarkResult]:
    import httpx

    results: list[BenchmarkResult] = []
    client = httpx.AsyncClient(base_url=api_url, timeout=600)

    for repo_url, issue_number, _ in BENCHMARK[:limit]:
        print(f"  Submitting: {repo_url} #{issue_number}")
        # Create run
        resp = await client.post("/api/v1/runs", json={"repo_url": repo_url, "issue_number": issue_number})
        if resp.status_code not in (200, 202):
            results.append(BenchmarkResult(
                repo_url=repo_url, issue_number=issue_number, run_id="",
                status="submit_error", language=None, support_level=None,
                runtime_seconds=None, tokens_used=0, estimated_cost_usd=0.0,
                fixer_retries=0, stop_reason=resp.text, verified=False, error=resp.text,
            ))
            continue

        run_id = resp.json()["run_id"]

        # Poll for completion
        for _ in range(300):  # up to 15 minutes
            await asyncio.sleep(3)
            detail_resp = await client.get(f"/api/v1/runs/{run_id}")
            if detail_resp.status_code == 200:
                d = detail_resp.json()
                if d["status"] not in ("queued", "running"):
                    results.append(BenchmarkResult(
                        repo_url=repo_url,
                        issue_number=issue_number,
                        run_id=run_id,
                        status=d["status"],
                        language=d.get("detected_language"),
                        support_level=d.get("support_level"),
                        runtime_seconds=d.get("runtime_seconds"),
                        tokens_used=0,
                        estimated_cost_usd=d.get("estimated_cost_usd") or 0.0,
                        fixer_retries=0,
                        stop_reason=d.get("stop_reason"),
                        verified=d["status"] == "resolved",
                    ))
                    break

    await client.aclose()
    return results


def save_results(results: list[BenchmarkResult], out_dir: str = "eval/results") -> None:
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S")
    jsonl_path = Path(out_dir) / f"benchmark_{ts}.jsonl"
    csv_path = Path(out_dir) / f"benchmark_{ts}.csv"

    with open(jsonl_path, "w") as f:
        for r in results:
            f.write(json.dumps(asdict(r)) + "\n")

    with open(csv_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=asdict(results[0]).keys())
        writer.writeheader()
        writer.writerows(asdict(r) for r in results)

    print(f"\nResults saved to {jsonl_path} and {csv_path}")

    # Summary
    total = len(results)
    verified = sum(1 for r in results if r.verified)
    unsupported = sum(1 for r in results if r.status == "unsupported")
    failed = sum(1 for r in results if r.status == "failed")
    print(f"\n=== Benchmark Summary ===")
    print(f"Total:       {total}")
    print(f"Resolved:    {verified} ({verified/total*100:.0f}%)")
    print(f"Unsupported: {unsupported}")
    print(f"Failed:      {failed}")


if __name__ == "__main__":
    api_url = os.environ.get("API_URL", "http://localhost:8000")
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else len(BENCHMARK)
    print(f"Running benchmark against {api_url} (limit={limit})")
    results = asyncio.run(run_benchmark(api_url, limit))
    save_results(results)
