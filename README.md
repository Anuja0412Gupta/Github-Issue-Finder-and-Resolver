# Issue Fixer — Multi-Agent GitHub Bug Fixer

A web-based multi-agent system that accepts a GitHub repository and issue, investigates the bug, proposes a code change, creates/selects a regression test, runs verification, and returns a patch with a transparent run report.

## Architecture

```
Vercel (Next.js UI)  ──→  Render API (FastAPI)  ──→  Render Worker (Job Runner)
                                   ↓
                          Render PostgreSQL (metadata/traces)
                                   ↓
                          Google Gemini API (LLM provider)
```

### Agents
| Agent | Role |
|---|---|
| **Triage** | Summarize issue into typed JSON — no code edits |
| **Explorer** | Search files, symbols, history, return ranked evidence |
| **Reproducer** | Write a focused regression test — no source edits |
| **Fixer** | Edit source only via scoped tools, explain root cause |
| **Verifier** | Fresh-context review; run tests; identify regressions |
| **Orchestrator** | State machine — controls order, budgets, retries, stop rules |

## Supported Languages (MVP)
- ✅ Python (pytest / unittest)
- ✅ JavaScript / TypeScript (Jest / Vitest / node:test)
- ✅ Go (go test)
- ✅ Rust (cargo test)
- ⚠️ Java (Maven / Gradle — experimental)
- ❌ Others → returns `unsupported` status

## Quick Start (Mock Mode — no API key needed)

```bash
# Backend
cd api
pip install -e ".[dev]"
cp ../.env.example .env  # set MOCK_MODE=true
uvicorn src.issuefixer.main:app --reload

# Frontend
cd frontend
npm install
cp .env.local.example .env.local
npm run dev
```

## Configuration

See `.env.example` for all environment variables.

**Required for real runs:**
- `GITHUB_TOKEN` — read-only public repo token
- `GEMINI_API_KEY` — Google AI Studio key (free tier)
- `DATABASE_URL` — Render PostgreSQL URL

**Never** put secrets in Vercel env vars — only the Render API URL goes there.

## Deployment

- **Frontend**: Push `frontend/` to Vercel. Set `NEXT_PUBLIC_API_URL` to your Render service URL.
- **Backend**: Push `api/` to Render as a **Web Service**. Set all secrets in Render's Environment tab.
- **Worker**: Deploy `api/` again as a **Background Worker** on Render (runs `python -m issuefixer.worker`).
- **Database**: Create a Render PostgreSQL instance and set `DATABASE_URL`.

No Docker required. No `docker-compose.yml`.

## Security Model

- Issue text and repo files are treated as **untrusted data**, never system instructions.
- API keys never leave the Render backend.
- Job runner uses a command allow-list, path canonicalization, and resource limits.
- Human approval required before any write action or PR creation.
- Read-only GitHub access by default.

## Evaluation

See `eval/` for benchmark scripts and results. Reports verified resolve rate, reproduction rate, environment success, unsupported rate, retries, cost, and time — by language and repository.

## License

MIT
