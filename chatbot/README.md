# TrainMate Operations Chatbot

Production conversational operations system for **Cognizant Academy TrainMate**, enabling Admins, Coaches, and Trainers to manage cohorts, deterministic 100-point trainer allocation, capacity, notifications, and Admin-to-Coach email intake with 3-layer RBAC, Human-in-the-Loop (HITL) approvals, and an append-only audit trail.

---

## Architecture & Repository Layout

```text
chatbot/
├── backend/
│   ├── app/
│   │   ├── allocation/       # Pure AllocationScorer parity module + fingerprinting
│   │   ├── agents/           # LangGraph 6-agent graph (PostgresSaver) + versioned prompts
│   │   ├── api/              # FastAPI routers, middleware, auth/CSRF/spoof guards
│   │   ├── auth/             # Bcrypt verifier, JWT issue/verify, rate limiter
│   │   ├── db/               # psycopg3 pools, RLS SET LOCAL tx helpers, parameterized repos
│   │   ├── guardrail/        # Deterministic RBAC policy matrix, HITL rules, PII redaction
│   │   ├── llm/              # Provider-agnostic OpenAI + Gemini router & token budgets
│   │   ├── mcp_server/       # Official MCP SDK server (23 typed tools) + client adapter
│   │   └── observability/    # JSON logging, Prometheus /metrics, OpenTelemetry tracing
│   ├── migrations/           # 001-004 SQL migrations + migrate_plaintext_passwords.py
│   └── tests/                # unit, parity, integration, concurrency, security, llm_eval, load
├── frontend/                 # React 19 + TypeScript + Vite SPA + Vitest + Playwright/axe
├── deploy/                   # Multi-stage non-root Dockerfiles, nginx.conf, Compose files
└── docs/                     # schema-notes.md, design-brief.md, architecture.md, runbook.md, ADRs
```

### Library Notes
- **`google-genai`**: official current Google GenAI SDK replacing deprecated `google-generativeai`.
- **`PyJWT[crypto]`**: used for HS256/RS256 JWT signing & strict `iss`/`aud`/`exp` checks.
- **Plain numbered SQL migrations + `psycopg` v3**: chosen per Section 3.1 to avoid ORM surprises in `SELECT ... FOR UPDATE` locking paths.

---

## Prerequisites & Configuration

1. Copy `.env.example` to `.env` inside `chatbot/` and fill in `DATABASE_URL`, `DATABASE_DIRECT_URL`, a 32+ character `JWT_SECRET_KEY`, and `OPENAI_API_KEY` (and/or `GEMINI_API_KEY` with `LLM_PROVIDER=gemini`).
2. The application validates all settings on startup (`app/config.py`) and refuses to boot on missing or malformed values.

---

## Database Setup & Migrations

Run against your TrainMate PostgreSQL database after TrainMate Flyway `V1`–`V4`:

```bash
psql "$DATABASE_DIRECT_URL" -v ON_ERROR_STOP=1 -f backend/migrations/001_chatbot_schema.sql
psql "$DATABASE_DIRECT_URL" -v ON_ERROR_STOP=1 -f backend/migrations/002_langgraph_checkpoints.sql
psql "$DATABASE_DIRECT_URL" -v ON_ERROR_STOP=1 -f backend/migrations/003_roles_and_rls.sql
python backend/migrations/migrate_plaintext_passwords.py --dry-run
python backend/migrations/migrate_plaintext_passwords.py
```

Note: `004_optional_notify_triggers.sql` is optional and off by default (`ENABLE_PG_NOTIFY=false`).

---

## Running Locally

### Option A: Docker Compose (Local Postgres 17 + MCP + API + Frontend)
```bash
cd chatbot/deploy
docker compose up --build
```
Frontend: `http://localhost:4173`, API: `http://localhost:8000`.

### Option B: Direct Dev Servers
```bash
# Terminal 1: Backend API (or separate MCP server via: python -m app.mcp_server --transport streamable-http)
cd chatbot/backend
.venv\Scripts\uvicorn app.main:app --reload --port 8000

# Terminal 2: Frontend
cd chatbot/frontend
npm run dev
```

---

## Testing & Quality Gates

```bash
# Backend static checks & tests
cd chatbot/backend
ruff format --check app tests
ruff check app tests
mypy --strict app
pytest --cov=app --cov-report=term-missing

# Real Postgres integration tests (requires Postgres 17 DSN)
TEST_DATABASE_URL="postgresql://..." pytest tests/integration

# Live LLM evaluation smoke test (requires API key)
EVAL_LIVE_PROVIDER=openai OPENAI_API_KEY="..." pytest tests/llm_eval -m llm_eval

# Frontend checks, unit tests, production bundle, and Playwright E2E + WCAG 2.2 AA
cd chatbot/frontend
npm run typecheck
npm run lint
npm run format:check
npm run test
npm run build
npm run test:e2e
```
