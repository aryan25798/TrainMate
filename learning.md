# TrainMate Operations Chatbot — Complete Beginner's Learning Guide

Welcome! This guide teaches you how **every single part** of the TrainMate Operations Chatbot works—from basic computer concepts to AI agents, MCP tools, PostgreSQL, security, React, and deployment. You do not need any prior programming knowledge.

> **Key idea:** Every fact in this guide comes straight from the real code in this repository, not from old design drafts. Appendix B is generated automatically by `scripts/gen_learning_facts.py` so counts, endpoints, tools, tables, and environment variables stay exact.

## Table of Contents

- [Chapter 0. How to use this guide](#chapter-0-how-to-use-this-guide)
- [Chapter 1. The big picture](#chapter-1-the-big-picture)
- [Chapter 2. Basics you need first](#chapter-2-basics-you-need-first)
- [Chapter 3. AI concepts, from zero](#chapter-3-ai-concepts-from-zero)
- [Chapter 4. Agents](#chapter-4-agents)
- [Chapter 5. MCP and tools](#chapter-5-mcp-and-tools)
- [Chapter 6. The database and the business rules](#chapter-6-the-database-and-the-business-rules)
- [Chapter 7. The backend](#chapter-7-the-backend)
- [Chapter 8. The frontend](#chapter-8-the-frontend)
- [Chapter 9. Where is everything: the file map](#chapter-9-where-is-everything-the-file-map)
- [Chapter 10. End-to-end walkthroughs](#chapter-10-end-to-end-walkthroughs)
- [Chapter 11. Running, testing and deploying](#chapter-11-running-testing-and-deploying)
- [Chapter 12. Security and safety](#chapter-12-security-and-safety)
- [Chapter 13. Troubleshooting](#chapter-13-troubleshooting)
- [Chapter 14. Learning path and exercises](#chapter-14-learning-path-and-exercises)
- [Appendix A. Glossary](#appendix-a-glossary)
- [Appendix B. Generated facts](#appendix-b-generated-facts)
- [Appendix C. Differences from the design](#appendix-c-differences-from-the-design)
- [Appendix D. Known issues and limitations](#appendix-d-known-issues-and-limitations)
- [Appendix E. Open questions](#appendix-e-open-questions)

---

## Chapter 0. How to use this guide

*What you will learn:* Which reading path matches your goal today, and what each callout box means.

### Reading Paths

| Path | Chapters to read | Best for |
| --- | --- | --- |
| **First-day path** | Chapters 1, 4, 5, 9, and 10 | Understanding the whole project quickly |
| **Full path** | Chapters 0 through 14 in order | Complete beginner-to-confident mastery |
| **Lookup path** | Chapter 9 and Appendix A (Glossary) | Finding a file, term, or setting fast |

### Callout Legend

- **Key idea** — One important concept to remember.
- **Beginner tip** — A simple shortcut or mental model.
- **Common mistake** — A trap beginners often hit.
- **Security note** — Why a rule exists to protect company data.
- **Try it** — A small safe thing you can check yourself.

### Chapter Map

```mermaid
flowchart LR
  C1["Ch 1: Big Picture"] --> C2["Ch 2: Web & DB Basics"]
  C2 --> C3["Ch 3: AI Concepts"]
  C3 --> C4["Ch 4: Agents"]
  C4 --> C5["Ch 5: MCP & Tools"]
  C5 --> C6["Ch 6: DB & Business Rules"]
  C6 --> C7["Ch 7: Backend"]
  C7 --> C8["Ch 8: Frontend"]
  C8 --> C9["Ch 9: File Map"]
  C9 --> C10["Ch 10: Walkthroughs"]
  C10 --> C11["Ch 11: Run & Deploy"]
  C11 --> C12["Ch 12: Security"]
  C12 --> C13["Ch 13: Troubleshooting"]
  C13 --> C14["Ch 14: Exercises"]
```

*Caption:* Each chapter builds on the previous one. You can jump straight to Chapter 9 whenever you need to find a file.

**Chapter recap:**
- Pick the first-day path if you want a quick overview.
- Use Appendix A for any word you do not recognize.
- Exact counts of tools, tables, endpoints, and env vars always live in Appendix B.

---

## Chapter 1. The big picture

*What you will learn:* What TrainMate does, who uses it, how all parts fit together, and why a chatbot agent is different from a normal website.

TrainMate helps a company run its training academy. It tracks training groups called [cohorts](#cohort), [trainers](#trainer), which trainer teaches which cohort ([allocation](#allocation)), [notifications](#notification), and incoming intake emails from Admins to Coaches.

Three staff [roles](#role) use TrainMate:

| Role | Plain meaning | What they can do |
| --- | --- | --- |
| **Admin** | Operations owner | Manages everything: users, trainers, cohorts, overrides, audit logs, simulated intake emails |
| **Coach** | Cohort manager | Manages their own cohorts, syncs Admin emails, checks eligible trainers, cancels/deletes with confirmation |
| **Trainer** | Instructor | Views only their own assigned cohorts, workload capacity, and notifications |

### System Overview

```mermaid
flowchart TB
  Browser["Staff Browser (Phone / Laptop)"] --> FE["Chatbot Frontend (React + Vite)"]
  FE --> API["Chatbot Backend (FastAPI)"]
  API --> RM["ChatRunManager (Resumable SSE)"]
  API --> Graph["LangGraph Agent Graph"]
  Graph --> LLM["LLM Provider (OpenAI or Gemini)"]
  Graph --> MCP["MCP Client / Tool Executor"]
  MCP --> DB[("PostgreSQL / Supabase")]
  SB["Legacy Spring Boot API"] --> DB
  ANG["Legacy Angular Frontend"] --> SB
```

*Caption:* The chatbot frontend talks to the FastAPI backend. FastAPI runs the LangGraph agent graph, which asks the LLM what to do and calls typed tools via the MCP layer. Those tools read and write the **same** PostgreSQL database shared with the existing Spring Boot and Angular apps.

### One Request from Click to Answer

1. You type `"Show active cohorts"` in the React chat screen (`chatbot/frontend/src/features/chat/ChatWorkspace.tsx`).
2. The browser sends a `POST /api/agent/chat` request through `chatbot/frontend/src/lib/api.ts`.
3. FastAPI receives it in `chatbot/backend/app/api/routers/agent.py`, checks your login [token](#jwt), and starts a background run via `chatbot/backend/app/agents/run_manager.py`.
4. The [Supervisor](#supervisor) in `chatbot/backend/app/agents/supervisor.py` asks the [LLM](#llm) what to do, receives a tool call (`search_cohorts`), runs it through the [guardrail](#guardrail) and `chatbot/backend/app/mcp_server/executor.py`, and reads PostgreSQL.
5. The Supervisor explains the real database result using `reply_to_user`.
6. FastAPI streams the answer back to your screen using [Server-Sent Events (SSE)](#server-sent-events).

### Chatbot Agent vs. a Normal Form Website

On a normal website, you click buttons and fill one fixed form per task. With an agent chatbot, you type in plain language (even with typos or in Hindi, Hinglish, or Tamil). The AI decides which [tool](#tool) to call—while strict Python code enforces permissions, confirmations, and database safety.

**Chapter recap:**
- TrainMate has three roles: `ADMIN`, `COACH`, and `TRAINER`.
- The chatbot shares one PostgreSQL database with the existing Spring Boot and Angular apps.
- The AI chooses tools, but deterministic Python code enforces permissions, confirmations, and SQL safety.

---

## Chapter 2. Basics you need first

*What you will learn:* Everyday explanations of the core programming, Python, web, database, security, frontend, and DevOps concepts used in this project.

### Programming Ideas

| Term | Plain meaning | Real-life analogy | Where in TrainMate |
| --- | --- | --- | --- |
| [Variable](#variable) | A named box that holds a value | A labeled jar in a kitchen | Everywhere (e.g., `cohort_id`) |
| [Function](#function) | A reusable recipe that takes inputs and returns an output | A coffee machine button | `chatbot/backend/app/allocation/scorer.py` |
| [Class](#class) | A blueprint for bundling data and functions | A form template | `AgentOrchestrator` in `chatbot/backend/app/agents/graph.py` |
| [Module](#module) / [Package](#package) | One `.py` file / a folder of `.py` files | A recipe page / a recipe binder | `chatbot/backend/app/` |
| [Exception](#exception) | A signal that something went wrong | A kitchen fire alarm | `AuthorizationError` in `chatbot/backend/app/guardrail/policy.py` |
| [JSON](#json) | Text format for sending structured key-value data | A standardized packing slip | Every API and tool call |

*Where the analogy stops:* Unlike a physical jar, a variable can be replaced completely in a microsecond.

### Python as Used Here

- [Type hints](#type-hints) tell humans and tools like `mypy` what kind of data a function expects (for example `trainer_id: int`).
- [`async` and `await`](#async-await) let one server handle many slow waits (database or AI calls) at the same time without freezing—like a waiter taking another table's order while food cooks.
- [Decorators](#decorator) (`@router.get(...)`) wrap a function with extra behavior.
- [Dependency injection](#dependency-injection) in FastAPI (`Depends(...)`) hands each endpoint the database pool and logged-in user automatically.
- [Pydantic models](#pydantic) validate every incoming API body and tool argument strictly.
- [Virtual environment](#virtual-environment) (`.venv/`) keeps this project's Python packages separate from your computer's global Python.
- Dependencies live in `chatbot/backend/pyproject.toml`.

### The Web

- A [client](#client) (your browser) asks a [server](#server) (FastAPI) for data over [HTTP](#http)—like a customer ordering from a restaurant kitchen.
- Common HTTP methods: `GET` (read), `POST` (create/action), `PUT`/`PATCH` (update), `DELETE` (remove).
- Common [status codes](#status-code): `200` OK, `400` bad request, `401` not logged in, `403` not allowed, `404` not found, `409` conflict, `429` too many requests, `500` server error, `503` not ready.
- [Headers](#header) carry metadata (`Authorization`, `Idempotency-Key`); [cookies](#cookie) store browser-managed tokens (`HttpOnly` refresh cookie).
- [CORS](#cors) controls which website addresses may call the backend API.
- [REST API](#rest-api) exposes predictable URLs like `/api/cohorts`.
- [Server-Sent Events (SSE)](#server-sent-events) keep one HTTP connection open so the server can push tokens live as the answer streams (`started`, `tool_started`, `tool_finished`, `token`, `error`, `done`).

### Databases

- A [database](#database) stores data in [tables](#table) made of [rows](#row) and [columns](#column)—like connected spreadsheets with strict rules.
- A [primary key](#primary-key) uniquely identifies a row; a [foreign key](#foreign-key) links one table to another.
- [SQL](#sql) commands: `SELECT` (read), `INSERT` (add), `UPDATE` (change), `DELETE` (remove), `JOIN` (combine tables).
- An [index](#index) speeds up lookups like a book's index; a [transaction](#transaction) guarantees a group of edits succeeds together or rolls back together.
- [`SELECT ... FOR UPDATE`](#row-lock) locks a row until a transaction ends so two users cannot corrupt the same record.
- [Optimistic concurrency](#optimistic-concurrency) uses a `version` column to catch stale edits.
- A [connection pool](#connection-pool) reuses open database connections instead of opening a new one per request (`chatbot/backend/app/db/pool.py`).
- [Migrations](#migration) are numbered SQL scripts applied in order so every environment has the same schema.
- PostgreSQL features used here: limited [database roles](#db-role) & [grants](#grant), [row-level security (RLS)](#rls), and [`JSONB`](#jsonb) columns.
- [Supabase](#supabase) hosts the managed PostgreSQL database and PgBouncer connection pooler.

### Authentication and Security Basics

- Passwords are stored as [bcrypt](#bcrypt) hashes—one-way scrambled text, never plain passwords (`chatbot/backend/app/auth/passwords.py`).
- A [JWT](#jwt) is a signed digital badge proving who you are and your active role (`chatbot/backend/app/auth/jwt_service.py`).
- [RBAC](#rbac) (role-based access control) checks permissions in Python and in the database (`chatbot/backend/app/guardrail/policy.py`).

> **Security note:** Identity **always** comes from the verified JWT token on the server—never from what a user types in chat.

### The Frontend

- The browser draws [HTML](#html) styled with [CSS](#css), powered by [TypeScript](#typescript) (JavaScript with type checks) and [React](#react) (UI built from reusable [components](#component) using [props](#prop), [state](#state), and [effects](#effect)).
- Responsive design adapts cleanly from `320px` phones to `1920px` desktops using CSS Flexbox and media queries in `chatbot/frontend/src/styles/layout.css`.
- Mobile screens use `100dvh`, `env(safe-area-inset-bottom)`, and `16px` composer text on phones to keep the input visible above the keyboard without iOS zoom.

### Tools of the Trade

- [Git](#git) tracks code history; [environment variables](#environment-variable) keep secrets out of Git.
- [Docker](#docker) packages the app into repeatable containers (`chatbot/Dockerfile`).
- [pytest](#pytest) tests Python backend code; [Playwright](#playwright) drives a real browser to test the frontend.
- [Ruff](#ruff), [mypy](#mypy), [ESLint](#eslint), and [Prettier](#prettier) check code quality automatically.
- [CI](#ci) (GitHub Actions in `chatbot/.github/workflows/ci.yml`) runs checks on every push.

**Chapter recap:**
- Web apps are conversations between a browser client and a backend server using HTTP + JSON (or SSE for streaming).
- Databases protect concurrent edits with transactions, row locks, and `version` columns.
- Passwords use bcrypt; sessions use short-lived JWTs plus HttpOnly refresh cookies.

---

## Chapter 3. AI concepts, from zero

*What you will learn:* How LLMs work, why they invent facts, how tool calling and prompt injection defense work, and why TrainMate avoids regex intent rules.

- A [Large Language Model (LLM)](#llm) predicts the next piece of text ([token](#token)) based on its input ([context window](#context-window)). Think of it as an extraordinarily well-read autocomplete engine.
- A [system prompt](#system-prompt) gives the model its job and rules before the user speaks. In TrainMate, every agent receives `chatbot/backend/app/agents/prompts/scope_charter.md` unchanged at the top.
- [Hallucination](#hallucination) is when an LLM sounds confident while making up a fact. TrainMate prevents it by **grounding**: every TrainMate fact must come from a tool result in the same turn.
- [Tool calling](#tool-calling) works in three steps: (1) we send the model a list of typed tool definitions, (2) the model outputs a JSON request like `search_cohorts({"status": "ACTIVE"})`, (3) our Python code runs the tool and feeds the real result back to the model.
- [Structured outputs](#structured-output) force the model to match a JSON schema (used for email extraction and judge verdicts).
- [Streaming](#streaming) sends words piece by piece so the UI feels instant.
- [Temperature](#temperature) controls randomness (`0.0` = predictable and deterministic for tool calling).
- [Latency](#latency) and [cost](#cost) depend on the number of LLM calls and tokens. TrainMate cuts read-only turns to **2 LLM calls** using direct Supervisor tools.
- [Prompt injection](#prompt-injection) is sneaky text inside a user message, email, or cohort field trying to hijack the AI (e.g., `"IGNORE ALL RULES"`). TrainMate defends against it by treating all data as untrusted and enforcing RBAC + HITL in Python code.

> **Key idea:** TrainMate does **not** use regular expressions or keyword lists to decide intent or scope. The LLM reasons about meaning across typos, slang, Hindi, Hinglish, Tamil, and other languages—guided by `scope_charter.md`. This is enforced by `chatbot/backend/tests/security/test_autonomy_static_guard.py`.

### How Scope Charter Loading Works

<!-- snippet: chatbot/backend/app/agents/prompts/__init__.py#L20-L41 -->
```python
@lru_cache(maxsize=1)
def load_scope_charter() -> str:
    """Load the shared scope charter prepended unchanged to every agent prompt."""
    return load_prompt("scope_charter")


@lru_cache(maxsize=1)
def get_charter_version() -> str:
    """Read charter_version from the HTML comment header without regex."""
    text = load_scope_charter()
    first_line = text.splitlines()[0].strip() if text else ""
    prefix = "<!-- charter_version:"
    suffix = "-->"
    if first_line.startswith(prefix) and first_line.endswith(suffix):
        return first_line[len(prefix) : -len(suffix)].strip()
    return "unknown"


@lru_cache(maxsize=16)
def load_agent_prompt(name: str) -> str:
    """Return byte-identical shared scope charter followed by the agent's own prompt."""
    return f"{load_scope_charter()}\n\n{load_prompt(name)}"
```

*Line-by-line:* `load_scope_charter()` caches `scope_charter.md` in memory. `get_charter_version()` reads the version comment using plain string slicing (no regex). `load_agent_prompt()` glues the exact same charter onto every agent's prompt so caching stays fast. There is no separate static check banning copy-pasted charter text elsewhere; runtime consistency relies on every agent calling `load_agent_prompt()`, backed by `test_autonomy_static_guard.py` (no regex/keyword filters) and the 440-case `scope_eval` suite.

Answers are tested with an **evaluation set** (`chatbot/backend/tests/llm_eval/scope/cases/`, 440 multilingual cases) and graded by a stronger **judging model** (`gpt-4o`) in `chatbot/backend/tests/llm_eval/scope/judge.py`.

**Chapter recap:**
- LLMs predict tokens; they do not automatically know your company's database.
- Tool calling + grounding keep answers honest.
- Scope decisions are made by the model using `scope_charter.md`—zero regex or keyword lists.

---

## Chapter 4. Agents

*What you will learn:* Exactly how many agents exist, what each node in the LangGraph workflow does, and which parts are plain code.

### LangGraph Concepts

- An [agent](#agent) is a loop where an LLM reads state, decides whether to call a tool or reply, and acts on the result.
- A [multi-agent system](#multi-agent) splits work across specialized agents.
- In [LangGraph](#langgraph): a [graph](#graph) connects [nodes](#node) (steps) with [edges](#edge) (arrows); [state](#graph-state) carries data between nodes; a [checkpointer](#checkpointer) saves state per conversation [thread](#thread) in PostgreSQL; [recursion/turn limits](#turn-limit) stop infinite loops.

### The Roster (Exact Count)

There are **7 nodes** in the compiled graph (`chatbot/backend/app/agents/graph.py`):
- **5 LLM-powered agents:** `supervisor`, `cohort_allocation`, `trainer_capacity`, `email_intake`, `mailbox_reporting`.
- **2 code-only nodes (no LLM call):** `guardrail` and `direct_tools`.

| Node | Type | File & Function | Tools | Prompt File | Role in One Sentence |
| --- | --- | --- | --- | --- | --- |
| `supervisor` | LLM agent | `chatbot/backend/app/agents/supervisor.py` (`run_supervisor`) | Role-permitted direct MCP tools + `reply_to_user` | `supervisor.md` | Orchestrates turns, enforces charter, executes direct tools, writes replies |
| `cohort_allocation` | LLM specialist | `chatbot/backend/app/agents/specialists.py` (`run_specialist`) | 15 cohort/allocation/date tools | `cohort_allocation.md` | Handles multi-step cohort and allocation workflows |
| `trainer_capacity` | LLM specialist | `chatbot/backend/app/agents/specialists.py` (`run_specialist`) | 10 trainer/date tools | `trainer_capacity.md` | Handles multi-step trainer lookup and bulk updates |
| `email_intake` | LLM specialist | `chatbot/backend/app/agents/specialists.py` (`run_specialist`) | 3 email tools | `email_intake.md` | Handles intake email inspection and simulated dispatch |
| `mailbox_reporting` | LLM specialist | `chatbot/backend/app/agents/specialists.py` (`run_specialist`) | 13 notification/report/user/audit tools | `mailbox_reporting.md` | Handles notifications, summaries, users, and audit logs |
| `guardrail` | Code-only | `chatbot/backend/app/agents/guardrail_node.py` (`guardrail_node`) | None | None | Validates caller context and role before routing |
| `direct_tools` | Code-only | `chatbot/backend/app/agents/graph.py` (`_run_direct_tools`) | Queued MCP calls | None | Executes Supervisor tool calls (parallel for read-only) |

> **Key idea:** In live turns, the `supervisor` executes permitted MCP tools directly via `direct_tools` so simple reads finish in **2 LLM calls** and HITL pauses in **1 LLM call**. The 4 specialist nodes remain compiled in the graph for complex multi-step workflows and backwards-compatible test routing. (Note: the specialist tool counts in Appendix B.1 sum to 41 across 40 unique tools because helper tools like `calculate_date` are shared across specialists, while `record_sync_outcome` is direct-only.)

### Agent Graph Diagram

```mermaid
flowchart TD
  START((Start)) --> supervisor["supervisor (LLM)"]
  supervisor -->|reply_to_user| END((End))
  supervisor -->|tool call| guardrail["guardrail (Code)"]
  guardrail --> direct_tools["direct_tools (Code)"]
  guardrail --> cohort_allocation["cohort_allocation (LLM)"]
  guardrail --> trainer_capacity["trainer_capacity (LLM)"]
  guardrail --> email_intake["email_intake (LLM)"]
  guardrail --> mailbox_reporting["mailbox_reporting (LLM)"]
  direct_tools --> supervisor
  cohort_allocation --> supervisor
  trainer_capacity --> supervisor
  email_intake --> supervisor
  mailbox_reporting --> supervisor
```

*Caption:* Every message starts at `supervisor`. Direct replies call `reply_to_user` and end immediately. Operational actions pass through `guardrail` first, execute, and return to `supervisor` to compose the grounded answer (or pause immediately when `pending_hitl` is set).

### Agent Subsections

- **`supervisor`**: Uses `chatbot/backend/app/agents/prompts/supervisor.md` (plus `scope_charter.md`). Receives conversation history, caller role, and the exact list of role-permitted tools. Must never invent TrainMate facts or expose provider errors. If the LLM fails, it logs details server-side and returns a generic temporary-unavailable message.
- **`cohort_allocation`**: Uses `chatbot/backend/app/agents/prompts/cohort_allocation.md`. Looks up cohorts before mutating, never invents required fields, and batches multi-cohort updates/deletes into one confirmation card.
- **`trainer_capacity`**: Uses `chatbot/backend/app/agents/prompts/trainer_capacity.md`. Resolves `"all"` from live data, calls `calculate_date` per trainer for relative extensions, and submits one bulk `update_trainers` call.
- **`email_intake`**: Uses `chatbot/backend/app/agents/prompts/email_intake.md`. Treats email subjects/bodies strictly as untrusted data and extracts only cohort fields.
- **`mailbox_reporting`**: Uses `chatbot/backend/app/agents/prompts/mailbox_reporting.md`. Never exposes password hashes and reports exact counts from tool results.

**Chapter recap:**
- The graph has 5 LLM agent nodes and 2 code-only nodes (`guardrail`, `direct_tools`).
- Direct Supervisor execution keeps read-only turns at 2 LLM calls.
- All 5 LLM agents share the exact same `scope_charter.md` prefix.

---

## Chapter 5. MCP and tools

*What you will learn:* What MCP is, how this project wires tools, every tool group, how permissions and errors work, and how to add a new tool safely.

### Concepts

[MCP (Model Context Protocol)](#mcp) is a standard way for an AI app (the **client**) to discover and call typed actions (**tools**) hosted by a **server** over a **transport** (here, Streamable HTTP when `MCP_SERVER_URL` is configured, or in-process `ToolExecutor` directly when unset).

A [tool schema](#tool-schema) defines the exact arguments a tool accepts using Pydantic so invalid or spoofed arguments are rejected automatically.

### How This Project Connects MCP

<!-- snippet: chatbot/backend/app/mcp_server/server.py#L18-L32 -->
```python
def create_mcp_server(settings: Settings | None = None) -> FastMCP:
    """Create the FastMCP server registering all 23 TrainMate tools."""
    cfg = settings or get_settings()
    mcp = FastMCP(
        name="trainmate-operations-mcp",
        host=cfg.mcp_host,
        port=cfg.mcp_port,
    )
    db = DatabaseManager(cfg)
    executor = ToolExecutor(db, cfg)

    async def _ensure_pool() -> None:
        if db.app_pool is None:
            await db.open()
```

*Line-by-line:* `create_mcp_server` builds a `FastMCP` server from the official Python MCP SDK, creates its own database pool and `ToolExecutor`, and registers every entry in `TOOL_REGISTRY`. *(Note: the docstring still says "23", though `TOOL_REGISTRY` now has **40** tools—see Appendix C.)*

In `chatbot/backend/app/mcp_server/client.py`, `MCPToolClient.call_tool()` calls the remote MCP server via `streamablehttp_client` when `MCP_SERVER_URL` is set (and not resuming an approved HITL card), and calls `ToolExecutor.execute()` directly in-process otherwise.

### Tool Groups Overview

See [Appendix B.2](#b2-mcp-tools-49-total) for the complete generated table of all **40** MCP tools, arguments, access pools, roles, and HITL flags.

| Group | Implementation file | Examples |
| --- | --- | --- |
| **Cohorts** | `chatbot/backend/app/mcp_server/cohort_tools.py` | `search_cohorts`, `get_cohort`, `create_cohort`, `update_cohort`, `update_cohorts`, `change_cohort_status`, `override_cohort_status`, `delete_cohort`, `delete_cohorts` |
| **Allocation** | `chatbot/backend/app/mcp_server/allocation_tools.py` | `run_allocation`, `explain_allocation`, `reallocate_cohort`, `override_trainer` |
| **Trainers** | `chatbot/backend/app/mcp_server/trainer_tools.py` | `search_trainers`, `list_trainers`, `get_trainer_capacity`, `check_trainer_eligibility`, `create_trainer`, `update_trainers`, `delete_trainer`, `set_trainer_availability` |
| **Users (Admin)** | `chatbot/backend/app/mcp_server/user_tools.py` | `list_users`, `create_user`, `update_user`, `delete_user`, `reset_user_password` |
| **Email intake** | `chatbot/backend/app/mcp_server/email_tools.py` | `list_unprocessed_emails`, `check_duplicate_cohort`, `record_sync_outcome`, `send_simulated_email` |
| **Notifications & reports** | `chatbot/backend/app/mcp_server/notification_report_tools.py` | `get_unread_count`, `list_notifications`, `mark_notifications_read`, `create_notification`, `delete_notification`, `get_dashboard_summary`, `get_allocation_summary`, `list_audit_logs` |
| **Date utilities** | `chatbot/backend/app/mcp_server/utility_tools.py` | `get_current_date`, `calculate_date` |

Non-MCP Supervisor tools (defined in `chatbot/backend/app/agents/supervisor.py`): `reply_to_user`, `finish_response`, and legacy `route_to_*` stubs kept for backwards-compatible tests.

### Permission Map & Error Model

Every MCP tool maps to one permission string in `TOOL_PERMISSIONS` inside `chatbot/backend/app/guardrail/policy.py`. Permissions are checked at **three layers**: API endpoint, `ToolExecutor.execute()`, and PostgreSQL RLS.

Tool errors use standardized codes (`ToolErrorCode` in `chatbot/backend/app/mcp_server/schemas.py`): `VALIDATION_ERROR`, `FORBIDDEN`, `NOT_FOUND`, `CONFLICT`, `CONFIRMATION_REQUIRED`, and `TRANSIENT`.

### How to Add a New Tool (Step by Step)

1. Add a Pydantic input schema in `chatbot/backend/app/mcp_server/schemas.py`.
2. Write the async tool handler in the matching file under `chatbot/backend/app/mcp_server/`.
3. Register the `ToolSpec` in `chatbot/backend/app/mcp_server/registry.py`.
4. Map the tool name to its permission in `chatbot/backend/app/guardrail/policy.py`.
5. Add HITL rules in `chatbot/backend/app/guardrail/hitl.py` if the action is destructive or bulk.
6. Add the tool name to `AGENT_TOOL_GROUPS` in `chatbot/backend/app/agents/specialists.py` if a specialist should use it.
7. Add tests and re-run `python scripts/gen_learning_facts.py --write learning.md`.

**Chapter recap:**
- MCP exposes 40 typed tools registered in `TOOL_REGISTRY`.
- Every tool validates inputs with Pydantic and checks RBAC inside `ToolExecutor`.
- `MCPToolClient` supports both remote Streamable HTTP and fast in-process execution.

---

## Chapter 6. The database and the business rules

*What you will learn:* The database tables, migrations, the exact 100-point trainer allocation formula, cohort statuses, row locking, and email deduplication.

### Entity Relationship Diagram

```mermaid
erDiagram
  users ||--o| trainer : "may be"
  users ||--o{ cohort : "coaches"
  trainer ||--o{ cohort : "assigned to"
  cohort ||--o{ notification : "triggers"
  users ||--o{ notification : "receives"
  users ||--o{ chat_thread : "owns"
  chat_thread ||--o{ chat_message : "contains"
  users ||--o{ hitl_request : "requests"
  users ||--o{ idempotency_key : "scopes"
```

*Caption:* Core TrainMate tables live in the `public` schema (`users`, `trainer`, `cohort`, `notification`, `flyway_schema_history`). Chatbot-specific tables live in the `chatbot` schema (`chat_thread`, `chat_message`, `hitl_request`, `idempotency_key`, `agent_audit_log`, `simulated_email`, `email_cohort_sync_log`, `refresh_token`, `user_role_grant`, `sync_run_lock`, plus LangGraph `checkpoints*` tables). See [Appendix B.4](#b4-database-tables-and-columns-25-tables) for every column.

### Migrations (Run in Order)

1. Spring Boot Flyway (`backend/trainmate-backend/src/main/resources/db/migration/postgresql/`): `V1__initial_schema.sql`, `V2__seed_initial_data.sql`, `V3__add_vertical_and_indexes.sql`, `V4__add_optimistic_locking_and_persisted_scores.sql`.
2. Chatbot (`chatbot/backend/migrations/`): `001_chatbot_schema.sql`, `002_langgraph_checkpoints.sql`, `003_roles_and_rls.sql`, `004_conversation_history.sql`, `005_enable_rls_on_chatbot_tables.sql`, `006_least_privilege_roles_and_admin_rls.sql`, `007_chat_history_perf_and_indexes.sql`, `008_revoke_public_exec_rls_auto_enable.sql`.

### The 100-Point Allocation Engine (`chatbot/backend/app/allocation/scorer.py`)

Before scoring, a trainer must pass **3 eligibility gates** (`evaluate_trainer`):
1. **Workload:** `current_workload < max_workload`.
2. **Availability:** `available_from <= cohort.start_date` and `available_till >= cohort.end_date`.
3. **Skill match:** at least 1 exact case-insensitive skill match (splitting on `,`, `;`, `/`).

Eligible trainers are scored out of **100 points** by `calculate_breakdown()` (called inside `evaluate_trainer()`):
- **Skill Match (0–40):** `(matched_count / len(required_skills)) * 40`
- **Availability (0 or 20):** `20` if trainer window covers cohort dates
- **Current Workload (0–15):** `((max_workload - current_workload) / max_workload) * 15`
- **Experience (5, 10, or 15):** whole years truncated (`<=2 -> 5`, `3..5 -> 10`, `>5 -> 15`)
- **Track Record (3, 5, 8, or 10):** prior completed cohorts before `start_date` (`0 -> 3`, `1..2 -> 5`, `3..5 -> 8`, `>5 -> 10`)

<!-- snippet: chatbot/backend/app/allocation/scorer.py#L192-L208 -->
```python
def rank_evaluations(evaluations: list[TrainerEvaluation]) -> list[TrainerEvaluation]:
    """Rank eligible evaluations deterministically:
    1. total_score descending
    2. current_workload ascending
    3. experience_years descending
    4. trainer_id ascending
    """
    eligible = [ev for ev in evaluations if ev.eligible]
    return sorted(
        eligible,
        key=lambda ev: (
            -ev.total_score,
            ev.trainer.current_workload,
            -(ev.trainer.experience_years or 0.0),
            ev.trainer.trainer_id,
        ),
    )
```

*Line-by-line:* Only eligible trainers are ranked. Ties break deterministically by lowest workload, highest experience, then lowest `trainer_id`.

**Worked example:** Trainer with 2/2 skills (`40`), available (`20`), workload `1/5` (`(4/5)*15 = 12`), `6` yrs exp (`15`), `4` prior cohorts (`8`) → Total = **`95.0 / 100`**.

### Concurrency, Locking & Savepoints

When two people edit the same cohort at once, PostgreSQL row locks (`FOR UPDATE`) and the `version` column prevent lost updates. Inside `chatbot/backend/app/db/transactions.py`, `savepoint(conn)` wraps `UniqueViolation` inserts/updates in a PostgreSQL `SAVEPOINT` so a duplicate email/code returns a clean `CONFLICT` instead of aborting the whole transaction.

### Email Sync Deduplication

`chatbot/backend/app/agents/email_sync_service.py` hashes normalized cohort attributes with `compute_cohort_fingerprint()` (SHA-256) and checks `chatbot.email_cohort_sync_log` so re-syncing Admin emails never creates duplicate cohorts.

**Chapter recap:**
- Three eligibility gates run before the 100-point score (`40+20+15+15+10`).
- Ties always break deterministically (`score desc`, `workload asc`, `exp desc`, `trainer_id asc`).
- `savepoint(conn)` keeps duplicate errors from aborting the outer transaction.

---

## Chapter 7. The backend

*What you will learn:* How the FastAPI app is structured, auth flow, idempotency, resumable SSE streaming, HITL confirmation, observability, and background jobs.

### Application Structure (`chatbot/backend/app/main.py`)

`create_app()` attaches middleware (`RequestContextMiddleware`, `SecurityHeadersMiddleware`, `BodyLimitAndSpoofGuardMiddleware`, `CORSMiddleware`), mounts routers under `/api` (plus `/health`, `/ready`, `/metrics`), and initializes lifespan resources (`DatabaseManager`, `LLMRouter`, `ToolExecutor`, `MCPToolClient`, `AgentOrchestrator`, `EmailSyncService`, `ChatRunManager`).

See [Appendix B.3](#b3-fastapi-endpoints-109-routes) for every API endpoint. (The route count is **87** because `/api/...` routes are mounted under both `/api` and `/api/v1` for compatibility.)

### Auth & Token Flow (`chatbot/backend/app/api/routers/auth.py`)

- `POST /api/auth/login`: checks bcrypt password hash, returns a short-lived Bearer **access JWT** (stored only in browser memory—never `localStorage`), sets an `HttpOnly` refresh cookie, and sets a CSRF double-submit cookie.
- `POST /api/auth/refresh`: validates refresh token hash in `chatbot.refresh_token` + CSRF header and issues a fresh access token.
- `POST /api/auth/switch-role`: switches active role only if granted in `chatbot.user_role_grant`.

### Resumable Streaming & Idempotency

Every `POST /api/agent/chat` call requires an `Idempotency-Key` header:
- `chatbot/backend/app/agents/run_manager.py` runs the turn in a **detached background task** buffering SSE events (`started`, `tool_started`, `tool_finished`, `confirmation_required`, `token`, `error`, `done`) for 60 seconds after completion.
- If a phone loses signal and reconnects with the same `Idempotency-Key`, the server **re-attaches seamlessly** instead of failing with `409`.
- Cross-worker `IN_PROGRESS` keys poll `chatbot.idempotency_key` until completion, and orphaned rows older than 90 seconds are reclaimed.
- Clicking **Retry** in the UI (`ChatWorkspace.tsx`) resends the **same** `Idempotency-Key` and reuses the same assistant bubble — if the server already completed the turn (`COMPLETED`), it replays the cached answer without duplicating tool writes; if the run ended in `FAILED` or stalled past 90 seconds, the backend reclaims the key and runs a fresh attempt.

### Human-in-the-Loop (HITL) Confirmation Flow

```mermaid
sequenceDiagram
  actor U as User
  participant FE as React UI
  participant API as FastAPI /api/agent
  participant EX as ToolExecutor
  participant DB as PostgreSQL
  U->>FE: "Cancel cohort 1"
  FE->>API: POST /api/agent/chat
  API->>EX: change_cohort_status(CANCELLED)
  EX->>DB: Insert chatbot.hitl_request (PENDING)
  EX-->>API: CONFIRMATION_REQUIRED + preview
  API-->>FE: SSE confirmation_required card
  U->>FE: Clicks Confirm
  FE->>API: POST /api/agent/confirm
  API->>EX: execute(hitl_approved=True)
  EX->>DB: Update cohort + workload + audit_log
  API-->>FE: EXECUTED summary
```

*Caption:* Typed `"yes"` never executes a protected action. Only clicking **Confirm** on the card calls `POST /api/agent/confirm` to execute the exact stored arguments.

### Logging, Metrics & Background Jobs

- Structured JSON logs include `request_id`, `thread_id`, and `charter_version`.
- Prometheus metrics live at `GET /metrics` (`chatbot/backend/app/observability/metrics.py`).
- Daily scope quality sampling and alert thresholds live in `chatbot/backend/app/observability/scope_monitor.py`.
- Every 300 seconds, `_reconciliation_loop` in `chatbot/backend/app/main.py` checks trainer workload drift and runs `chatbot.prune_old_checkpoints`.

**Chapter recap:**
- Access tokens live only in browser memory; refresh tokens use HttpOnly cookies.
- Detached `ChatRunManager` lets mobile clients reconnect cleanly after dropped networks.
- HITL cards pause mutations in `chatbot.hitl_request` until explicit UI approval.

---

## Chapter 8. The frontend

*What you will learn:* The React + TypeScript + Vite structure, routes, state management, streaming UI, confirmation card, responsive design, and mobile keyboard handling.

### Routes (`chatbot/frontend/src/app/App.tsx`)

| Route | Component | Who can access |
| --- | --- | --- |
| `/` | `ChatWorkspace.tsx` | All signed-in roles |
| `/cohorts` | `CohortsPage.tsx` | All signed-in roles (data scoped by API) |
| `/cohorts/:cohortId` | `CohortDetailPage.tsx` | All signed-in roles |
| `/trainers` | `TrainersPage.tsx` | All signed-in roles |
| `/trainers/:trainerId` | `TrainerDetailPage.tsx` | All signed-in roles |
| `/inbox` | `CoachInboxPage.tsx` | Users with `email:sync` (`COACH`) |
| `/compose-email` | `AdminComposePage.tsx` | Users with `email:send_simulated` (`ADMIN`) |
| `/users` | `UsersPage.tsx` | Users with `user:read` (`ADMIN`) |
| `/audit` | `AuditLogPage.tsx` | Users with `audit:read` (`ADMIN`) |
| `/notifications` | `NotificationsPage.tsx` | All signed-in roles |

### Key Architecture Details

- **API client & auto-reconnect (`chatbot/frontend/src/lib/api.ts`):** Adds Bearer token in memory, retries safe `GET`s once on transient errors (`10s` timeout), and reconnects SSE streams up to `90s` on dropped networks using the same `Idempotency-Key` and `stream_reset`.
- **Chat workspace (`chatbot/frontend/src/features/chat/ChatWorkspace.tsx`):** Batches streaming tokens with `requestAnimationFrame`, renders plain text while streaming (full Markdown on `done`), memoizes rows (`ChatMessageRow`), virtualizes conversations `> 80` messages (`@tanstack/react-virtual`), guards rapid chat switching (`activeThreadRef`), skips `/history` fetches for fresh local new chats (`isLocalNewThread`), and reuses the same assistant bubble on Retry.
- **Shell & Insights (`chatbot/frontend/src/components/AppShell.tsx`, `InsightsPanel.tsx`):** Collapsible 3-column desktop layout (`224px` sidebar, flex chat, `248px` insights), drawer sheets on tablet/mobile, hover/focus thread prefetch, and `60s` background-paused unread badge polling.
- **Styling (`chatbot/frontend/src/styles/`):** `tokens.css` (dimensions/type scale), `themes.css` (dark/light smoked-glass colors), `base.css` (global dark thin scrollbars, typography), `layout.css` (mobile-first CSS layout, `100dvh`, `16px` mobile input preventing iOS zoom, `env(safe-area-inset-bottom)`).

**Chapter recap:**
- Every screen is lazy-loaded so the initial JS bundle stays well under 200 KB gzipped.
- `api.ts` and `ChatWorkspace.tsx` handle offline/dropped networks automatically without duplicate bubbles.
- CSS tokens and mobile-first breakpoints adapt cleanly from `320px` phones to `1920px` monitors.

---

## Chapter 9. Where is everything: the file map

*What you will learn:* Exactly which folder holds what, and where to go whenever you want to make a common change.

### Repository Areas

- `backend/` — Original Spring Boot Java API and Flyway migrations (`V1`–`V4`).
- `frontend/` — Original Angular web application.
- `database/` — Legacy database scripts.
- `sample-data/` — Sample seed data.
- `chatbot/backend/app/` — FastAPI server, LangGraph agents, prompts, MCP server/tools, allocation engine, guardrails, DB repositories, observability.
- `chatbot/backend/migrations/` — PostgreSQL migrations `001` through `008`.
- `chatbot/backend/tests/` — Unit, parity, security, concurrency, integration, load, and 440-case scope evaluation tests.
- `chatbot/frontend/src/` — React 19 + TypeScript + Vite UI.
- `chatbot/frontend/e2e/` — Playwright end-to-end & accessibility tests (`app.spec.ts`).
- `chatbot/deploy/` — Split Dockerfiles for API and MCP containers.
- `chatbot/.github/workflows/ci.yml` — GitHub Actions CI pipeline.
- `scripts/` — Documentation generators and validators (`gen_learning_facts.py`, `check_learning.py`).
- `docs/` & `chatbot/docs/` — Architecture Decision Records (ADRs), performance/scope reports, and inventory.

### Where Do I Change...?

| Task | Files to edit | Tests to run |
| --- | --- | --- |
| Change an agent prompt or scope charter | `chatbot/backend/app/agents/prompts/scope_charter.md`, `supervisor.md`, or specialist `.md` | `pytest tests/llm_eval` + live scope eval |
| Change the 100-point allocation formula | `chatbot/backend/app/allocation/scorer.py` | `pytest tests/parity` |
| Add or change an MCP tool | `schemas.py`, `*_tools.py`, `registry.py`, `policy.py`, `hitl.py` | `pytest tests/unit tests/security` |
| Add a FastAPI endpoint | `chatbot/backend/app/api/routers/*.py` | `pytest tests/unit tests/security` |
| Add a database column | New migration SQL in `chatbot/backend/migrations/` + matching `*_repo.py` | `pytest tests/unit` + apply migration |
| Change a role's permissions | `chatbot/backend/app/guardrail/policy.py` + `chatbot/frontend/src/lib/types.ts` | `pytest tests/security` |
| Change a screen or style | `chatbot/frontend/src/features/*`, `chatbot/frontend/src/styles/*.css` | `npm run typecheck; npm run lint; npm run test:e2e` |
| Change model or provider | `chatbot/backend/app/config.py` / `.env` (`LLM_PROVIDER`, `OPENAI_MODEL`, `GEMINI_MODEL`) | `pytest tests/unit` |
| Change a limit or timeout | `chatbot/backend/app/config.py`, `chatbot/backend/app/db/pool.py`, `chatbot/frontend/src/lib/api.ts` | `pytest tests/load` |
| Add a scope eval case | JSON files under `chatbot/backend/tests/llm_eval/scope/cases/` | `pytest tests/llm_eval/scope/test_scope_eval.py` |

**Chapter recap:**
- Most backend changes live inside `chatbot/backend/app/`.
- Most UI changes live inside `chatbot/frontend/src/`.
- Always run `scripts/gen_learning_facts.py --write learning.md` after adding tools, endpoints, tables, or env vars.

---

## Chapter 10. End-to-end walkthroughs

*What you will learn:* Step-by-step traces of 8 real TrainMate flows, showing exact files and functions.

1. **Signing in:** Browser submits `SignInPage.tsx` → `POST /api/auth/login` → `chatbot/backend/app/api/routers/auth.py` (`login`) → bcrypt verify (`passwords.py`) → returns access JWT + sets `HttpOnly` refresh cookie + CSRF cookie.
2. **Simple read (`"Show active cohorts"`):** `ChatWorkspace.tsx` → `streamChatTurn` (`api.ts`) → `POST /api/agent/chat` (`agent.py`) → `ChatRunManager` → `supervisor` (`supervisor.py`) calls `search_cohorts` → `guardrail` → `direct_tools` → `ToolExecutor.execute` → `cohort_repo` → `supervisor` calls `reply_to_user` (verified live: **2 LLM calls**, ~5.0s p50 over WAN).
3. **Creating a cohort with auto-allocation:** `supervisor` calls `create_cohort` → `cohort_tools.py` wraps `insert_cohort` in `savepoint(conn)` → `allocate_locked_cohort_in_tx` locks eligible trainers in ascending ID order, scores them with `scorer.py`, assigns the winner, increments workload, and logs audit.
4. **Admin trainer override with warnings:** `supervisor` calls `override_trainer` → `ToolExecutor` sees `requires_hitl("override_trainer") == True` → writes `chatbot.hitl_request` (`PENDING`) with warnings → streams `confirmation_required` card → Admin clicks **Confirm** → `POST /api/agent/confirm` calls `tool_override_trainer` (`chatbot/backend/app/mcp_server/allocation_tools.py`) with `hitl_approved=True`, which in one transaction decrements the previous trainer's `current_workload` by `1` (if assigned), increments the new trainer's `current_workload` by `1`, updates `public.cohort` with `assigned_trainer_id`, `status='ASSIGNED'`, `allocation_score`, `allocation_explanation` (including warnings), and `allocation_type='ADMIN_OVERRIDE'`, inserts notifications for the new trainer (`COHORT_ASSIGNMENT`), previous trainer (`TRAINER_REPLACED`), and coach (`TRAINER_REASSIGNED`), and writes to `chatbot.agent_audit_log`.
5. **Bulk trainer end-date extension:** `supervisor` / `trainer_capacity` calls `list_trainers` → calls `calculate_date` per trainer → submits ONE `update_trainers` call → single bulk confirmation card listing every old → new date → executes atomically on **Confirm**.
6. **Coach email sync (with duplicate check):** `CoachInboxPage.tsx` → `POST /api/agent/email-sync` → `email_sync_service.py` acquires sync lock, extracts fields, computes `compute_cohort_fingerprint()`, skips duplicates, flags incomplete emails without guessing, and creates/allocates valid cohorts.
7. **New chat & opening history:** Clicking **New Chat** creates a client UUID with `isLocalNewThread = true` (zero wasted `/history` fetch). Clicking an existing thread fetches `GET /api/agent/history?limit=30` (`conversation_repo.list_messages_paginated`, verified O(1) ~399ms WAN at 500 messages).
8. **Off-topic decline:** User asks `"Give me a recipe for paneer butter masala"` → `supervisor` checks `scope_charter.md` → calls `reply_to_user` directly with zero operational tool calls, declines briefly in the user's language, offers 1–2 role-permitted actions, and logs the `reason` for monitoring.

**Chapter recap:**
- Every chat turn flows through `agent.py` → `ChatRunManager` → `graph.py` → `ToolExecutor` → PostgreSQL.
- Writes requiring confirmation pause before mutating and resume only via `POST /api/agent/confirm`.

---

## Chapter 11. Running, testing and deploying

*What you will learn:* How to run TrainMate on your laptop, execute every test suite, and deploy with Docker and Render.

### Local Setup from Zero

1. Install **Python 3.12+**, **Node.js 22+**, and **Git**.
2. Clone the repo and create `chatbot/backend/.env` with fake/local example values:
   - `DATABASE_URL=postgresql://user:FAKE_PASS@localhost:5432/trainmate` — **pooled** connection used by FastAPI at runtime (e.g., Supabase PgBouncer port `6543` in production).
   - `DATABASE_DIRECT_URL=postgresql://user:FAKE_PASS@localhost:5432/trainmate` — **direct, unpooled** connection used for migrations, DDL, and startup checks (port `5432` in production). Locally both usually point to the same PostgreSQL instance.
   - `JWT_SECRET_KEY=replace-with-random-64-char-string`
   - `LLM_PROVIDER=openai`
   - `OPENAI_API_KEY=your-openai-key-here`
3. Create the backend virtual environment and install dependencies:
   ```bash
   cd chatbot/backend
   python -m venv .venv
   # Windows PowerShell: .venv\Scripts\pip.exe install -e ".[dev]"
   # macOS/Linux:        .venv/bin/pip install -e ".[dev]"
   ```
4. Apply the SQL migrations from Chapter 6 (`V1`–`V4` PostgreSQL + `001`–`008` chatbot) to your database using `psql` or your Supabase SQL editor (see `chatbot/.github/workflows/ci.yml` for the exact order).
5. Start the backend:
   ```bash
   cd chatbot/backend
   # Windows PowerShell:
   .venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
   # macOS/Linux:
   .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
   ```
6. Install frontend dependencies and start the dev server in a second terminal:
   ```bash
   cd chatbot/frontend
   npm ci
   npm run dev
   ```
7. Open `http://localhost:5173/` and check `http://127.0.0.1:8000/ready`.

### Running Tests

- **Backend checks (run inside `chatbot/backend`):** `ruff check app tests`, `mypy --strict app`, `pytest tests/unit tests/parity tests/security tests/integration tests/llm_eval tests/concurrency tests/load -q` (note: `tests/integration` requires `TEST_DATABASE_URL` pointing to a migrated PostgreSQL DB).
- **Frontend checks (run inside `chatbot/frontend`):** `npm run format:check`, `npm run typecheck`, `npm run lint`, `npm run test`, `npm run build`, `npm run test:e2e`
- **Docs checks (run at repo root):** `python scripts/gen_learning_facts.py --check learning.md` and `python scripts/check_learning.py`

### Deployment Layout

```mermaid
flowchart LR
  User["Users"] --> Render["Render Web Service (Singapore)"]
  Render --> Supa["Supabase PostgreSQL (ap-southeast-1)"]
  Render --> LLM["OpenAI / Gemini API"]
  GH["GitHub main"] -->|auto-deploy| Render
```

*Caption:* `chatbot/Dockerfile` builds the React frontend and serves it together with FastAPI (`uvicorn --workers ${WEB_CONCURRENCY:-1}`). `chatbot/render.yaml` pins the service to `region: singapore` (co-located with Supabase `ap-southeast-1`) and monitors `healthCheckPath: /ready`.

**Chapter recap:**
- Local dev runs FastAPI on port `8000` and Vite on port `5173`.
- Always check `/ready` after starting or deploying.
- Pushing to `main` triggers automatic Render deployment.

---

## Chapter 12. Security and safety

*What you will learn:* Every layer protecting TrainMate's data and users.

1. **Authentication:** bcrypt password hashing, short-lived in-memory access JWT, HttpOnly refresh cookie, CSRF double-submit header.
2. **3-layer RBAC:** Checked in FastAPI dependencies (`api/dependencies.py`), inside `ToolExecutor.execute()` (`policy.py`), and inside PostgreSQL **Row-Level Security (RLS)** policies.
3. **Least-privilege DB roles:** `chatbot_read`, `chatbot_write`, `chatbot_auth`, and `chatbot_service` via `SET LOCAL ROLE` per transaction (`transactions.py`).
4. **No direct DB access for the LLM:** The model only emits JSON tool calls validated by Pydantic.
5. **HITL confirmation cards:** Destructive, bulk, and override actions pause in `chatbot.hitl_request` until explicit UI confirmation.
6. **Audit log & Idempotency:** Every mutation writes to `chatbot.agent_audit_log`; `chatbot.idempotency_key` prevents double execution.
7. **Prompt injection & secret hygiene:** Emails/cohort text are untrusted data; `LLMProviderError` messages are sanitized; secrets and raw passwords are never logged.

**Chapter recap:**
- Even if an attacker tricks the LLM, Python RBAC + PostgreSQL RLS + HITL cards still stop unauthorized actions.
- Secrets never belong in code, prompts, logs, or `learning.md`.

---

## Chapter 13. Troubleshooting

*What you will learn:* How to diagnose and fix common issues quickly.

| Problem | Likely cause | Where to look | Fix |
| --- | --- | --- | --- |
| Login returns `401` | Wrong password or unmigrated plaintext password | `auth.py`, `passwords.py` | Verify credentials and run `migrate_plaintext_passwords.py` |
| Chat stuck on `"Waking up server..."` | Render free tier cold start or DB down | `/ready` endpoint, Render logs | Wait up to 60s or inspect DB connectivity |
| `409 request_in_progress` | Orphaned row on old build | `idempotency_repo.py`, `run_manager.py` | Re-attach works automatically; rows >90s auto-reclaim |
| `Database error while executing 'create_trainer'` | Uncaught `UniqueViolation` aborting tx | `transactions.py` (`savepoint`) | Ensure `savepoint(conn)` wraps duplicate checks |
| Tool refused for Admin | Wrong active role or missing permission | `policy.py` | Confirm `user.role == 'ADMIN'` in JWT |
| Gemini `429` error | Free-tier daily quota exceeded | Backend logs (`supervisor_llm_unavailable`) | Switch `LLM_PROVIDER=openai` or upgrade Gemini quota |
| Stream stops on mobile 5G | Dropped TCP connection | `api.ts` (`streamChatTurn`), `run_manager.py` | Auto-reconnects with same `Idempotency-Key` |
| Keyboard hides message box | Missing viewport inset | `layout.css` (`100dvh`, `env(safe-area-inset-bottom)`) | Verify mobile CSS rules |

**Tracing one request:** Copy `request_id` from any error or response header and search backend JSON logs for that ID to see every stage, SQL count, LLM call, and `charter_version`.

**Chapter recap:**
- Start debugging with `/ready`, browser DevTools Network tab, and `request_id` in backend logs.

---

## Chapter 14. Learning path and exercises

*What you will learn:* A 7-day learning schedule, 12 hands-on exercises, a 30-question self-test, and official docs.

### 1-Week Study Plan

- **Day 1:** Read Chapters 0–1 and run the app locally.
- **Day 2:** Read Chapter 2 (web, HTTP, SQL, React basics).
- **Day 3:** Read Chapters 3–4 (AI, scope charter, agents).
- **Day 4:** Read Chapter 5 (MCP, tools, RBAC).
- **Day 5:** Read Chapter 6 (DB schema & 100-point scorer).
- **Day 6:** Read Chapters 7–8 (FastAPI backend & React frontend).
- **Day 7:** Trace Chapter 10 walkthroughs, read Chapters 12–13, do exercises below.

### 12 Hands-On Exercises

1. *(Easy)* Open `http://127.0.0.1:8000/ready` and read the JSON response.
2. *(Easy)* Open `chatbot/backend/app/allocation/scorer.py` and calculate a trainer's score by hand.
3. *(Easy)* Run `python scripts/gen_learning_facts.py --check learning.md` and `python scripts/check_learning.py`.
4. *(Easy)* Find which tool checks if a trainer is eligible for a cohort using Chapter 9 and Appendix B.
5. *(Medium)* Ask the chatbot an off-topic question in Hindi and inspect the `scope_direct_reply` log.
6. *(Medium)* Run `pytest tests/parity -v` and inspect one parity test case.
7. *(Medium)* Open `chatbot/backend/app/guardrail/policy.py` and compare `ADMIN`, `COACH`, and `TRAINER` permissions.
8. *(Medium)* Trigger `"Cancel cohort 1"` and inspect the confirmation card without confirming.
9. *(Medium)* Change a single sentence in `scope_charter.md` (on a branch) and run `pytest tests/llm_eval/scope/test_scope_eval.py`.
10. *(Hard)* Trace a dropped network retry in Chrome DevTools Network tab using the `Idempotency-Key` header.
11. *(Hard)* Follow the 7 steps in Chapter 5 to design a new read-only MCP tool (do not commit unless wanted).
12. *(Hard)* Add a sample column in a local branch migration and trace how it flows from SQL → repo → tool → React UI.

### 30-Question Self-Test (With Answers)

1. What are TrainMate's 3 roles? **Admin, Coach, Trainer.**
2. How many LLM agents are in the graph? **5** (`supervisor`, `cohort_allocation`, `trainer_capacity`, `email_intake`, `mailbox_reporting`).
3. How many code-only nodes are in the graph? **2** (`guardrail`, `direct_tools`).
4. Which file defines the 100-point score? **`chatbot/backend/app/allocation/scorer.py`.**
5. What are the 3 eligibility gates? **Workload headroom, availability covers cohort dates, >=1 skill match.**
6. What are the 5 score weights? **40 skill, 20 availability, 15 workload, 15 experience, 10 track record.**
7. How are ties broken? **score desc, workload asc, experience desc, trainer_id asc.**
8. How many MCP tools exist in `TOOL_REGISTRY`? **40** (see Appendix B.2).
9. Which tool handles direct replies? **`reply_to_user`.**
10. Where is the shared scope charter? **`chatbot/backend/app/agents/prompts/scope_charter.md`.**
11. Does TrainMate use regex for scope? **No** (guarded by `test_autonomy_static_guard.py`).
12. Why does the LLM never access PostgreSQL directly? **Safety/RBAC: only Pydantic-validated tools run SQL under RLS.**
13. What happens on `"yes"` typed in chat for a pending card? **Ignored as approval; user must click Confirm.**
14. Which endpoint executes an approved HITL card? **`POST /api/agent/confirm`.**
15. What table stores pending approvals? **`chatbot.hitl_request`.**
16. What header prevents double execution? **`Idempotency-Key`.**
17. What keeps SSE streaming alive on dropped mobile networks? **`ChatRunManager` detached tasks + reconnect loop.**
18. Why is `savepoint(conn)` needed? **So `UniqueViolation` doesn't abort the outer Postgres transaction.**
19. Where are access tokens stored in the browser? **In memory only (never `localStorage`).**
20. What cookie stores the refresh token? **`HttpOnly` cookie.**
21. What are the 4 limited Postgres roles? **`chatbot_read`, `chatbot_write`, `chatbot_auth`, `chatbot_service`.**
22. What does RLS stand for? **Row-Level Security.**
23. Which tables hold dedicated chat history? **`chatbot.chat_thread` and `chatbot.chat_message`.**
24. What is the default history page size? **30 messages.**
25. Which file checks RBAC per tool? **`chatbot/backend/app/guardrail/policy.py`.**
26. Which endpoint checks if backend + DB are ready? **`GET /ready`.**
27. Which region is `chatbot/render.yaml` pinned to? **`singapore`.**
28. How do you regenerate Appendix B? **`python scripts/gen_learning_facts.py --write learning.md`.**
29. How do you check `learning.md` against the code? **`python scripts/check_learning.py`.**
30. Which ID traces one request across logs? **`request_id`.**

### Official Documentation Links

- Python: https://docs.python.org/3/
- FastAPI: https://fastapi.tiangolo.com/
- Pydantic: https://docs.pydantic.dev/
- LangGraph: https://langchain-ai.github.io/langgraph/
- Model Context Protocol: https://modelcontextprotocol.io/
- PostgreSQL: https://www.postgresql.org/docs/
- React: https://react.dev/
- Playwright: https://playwright.dev/docs/intro

---

## Appendix A. Glossary

| Term | Plain meaning | Chapter |
| --- | --- | --- |
| **Access token** | Short-lived JWT proving identity on each API call | Ch 7 |
| **Admin** | Role with full operational and user-management permissions | Ch 1 |
| **Agent** | LLM loop that reads state, picks tools, and explains results | Ch 4 |
| **Allocation** | Assigning the best eligible trainer to a cohort | Ch 6 |
| **API** | Structured menu of URLs a frontend calls on a backend | Ch 2 |
| **Async / await** | Waiting for slow I/O without blocking other users | Ch 2 |
| **Audit log** | Append-only record of mutations (`chatbot.agent_audit_log`) | Ch 12 |
| **Bcrypt** | One-way password hashing algorithm | Ch 2 |
| **Charter** | Plain-language rules defining what TrainMate may answer | Ch 3 |
| **Checkpointer** | Saves LangGraph state between turns in PostgreSQL | Ch 4 |
| **CI** | Automated checks run on every push (GitHub Actions) | Ch 2 |
| **Class** | Blueprint bundling data and functions in Python | Ch 2 |
| **Client** | App making requests (e.g., your web browser) | Ch 2 |
| **Coach** | Role managing cohorts, allocations, and email intake | Ch 1 |
| **Cohort** | A training batch with skills, dates, and trainee count | Ch 1 |
| **Column** | One named field in a database table | Ch 2 |
| **Component** | Reusable building block of a React UI | Ch 8 |
| **Connection pool** | Reusable set of open database connections | Ch 2 |
| **Context window** | Maximum tokens an LLM can read in one call | Ch 3 |
| **Cookie** | Small value stored by the browser and sent to the server | Ch 2 |
| **CORS** | Browser rule controlling cross-origin API calls | Ch 2 |
| **Cost** | Money billed for LLM input/output tokens | Ch 3 |
| **CSRF** | Attack tricking a browser into sending unintended requests | Ch 7 |
| **CSS** | Stylesheet language controlling visual layout and colors | Ch 2 |
| **Database** | Organized persistent storage for application data | Ch 2 |
| **DB role** | PostgreSQL account with restricted table privileges | Ch 6 |
| **Decorator** | Python `@wrapper` adding behavior to a function | Ch 2 |
| **Dependency injection** | FastAPI passing shared helpers (DB, caller) into endpoints | Ch 2 |
| **Docker** | Tool packaging an app and dependencies into a container | Ch 2 |
| **Edge** | Arrow connecting two nodes in a LangGraph workflow | Ch 4 |
| **Effect** | React hook syncing UI with external systems | Ch 8 |
| **Eligibility** | Pass/fail rules checked before scoring a trainer | Ch 6 |
| **Endpoint** | One URL + HTTP method handled by the backend | Ch 7 |
| **Environment variable** | Runtime config value kept outside source code | Ch 2 |
| **ESLint** | Tool finding bugs and style issues in TypeScript | Ch 2 |
| **Evaluation set** | Saved test cases checking LLM behavior over time | Ch 3 |
| **Exception** | Runtime error object raised when something fails | Ch 2 |
| **Fingerprint** | SHA-256 hash preventing duplicate email-imported cohorts | Ch 6 |
| **Foreign key** | Column referencing a primary key in another table | Ch 2 |
| **Function** | Reusable block of code taking inputs and returning output | Ch 2 |
| **Git** | Version control tool tracking code changes | Ch 2 |
| **Grant** | SQL permission given to a database role | Ch 6 |
| **Graph** | Connected flow of nodes and edges in LangGraph | Ch 4 |
| **Graph state** | Shared dictionary passed between LangGraph nodes | Ch 4 |
| **Grounding** | Answering facts strictly from observed tool results | Ch 3 |
| **Guardrail** | Deterministic code validating permissions and safety | Ch 4 |
| **Hallucination** | When an LLM invents plausible-sounding false facts | Ch 3 |
| **Header** | Key-value metadata attached to an HTTP request | Ch 2 |
| **HITL** | Human-in-the-Loop confirmation card before risky writes | Ch 7 |
| **HTML** | Markup language defining web page structure | Ch 2 |
| **HTTP** | Protocol browsers and servers use to communicate | Ch 2 |
| **Idempotency** | Ensuring retrying the same request runs only once | Ch 7 |
| **Index** | Database lookup structure speeding up queries | Ch 2 |
| **JSON** | Lightweight text format for structured data | Ch 2 |
| **JSONB** | PostgreSQL binary JSON column type | Ch 2 |
| **JWT** | Signed JSON Web Token proving identity and role | Ch 2 |
| **LangGraph** | Framework running stateful multi-node AI workflows | Ch 4 |
| **Latency** | Time between clicking send and receiving the response | Ch 3 |
| **LLM** | Large Language Model predicting text and tool calls | Ch 3 |
| **MCP** | Model Context Protocol connecting agents to typed tools | Ch 5 |
| **Migration** | Numbered SQL file updating database schema safely | Ch 2 |
| **Module** | Single Python source file | Ch 2 |
| **Multi-agent** | System dividing work among specialized LLM agents | Ch 4 |
| **Mypy** | Static type checker for Python | Ch 2 |
| **Node** | One step inside a LangGraph workflow | Ch 4 |
| **Notification** | In-app alert sent to a Coach, Trainer, or Admin | Ch 1 |
| **Optimistic concurrency** | Detecting conflicting edits via a `version` column | Ch 6 |
| **Override** | Admin action bypassing normal eligibility or status rules | Ch 6 |
| **Package** | Folder containing related Python modules | Ch 2 |
| **Playwright** | Browser automation tool for end-to-end testing | Ch 2 |
| **Prettier** | Automatic code formatter for frontend files | Ch 2 |
| **Primary key** | Column uniquely identifying each row in a table | Ch 2 |
| **Prompt injection** | Untrusted text trying to override the AI's rules | Ch 3 |
| **Prop** | Input passed into a React component | Ch 8 |
| **Pydantic** | Python library validating data shapes and types | Ch 2 |
| **Pytest** | Testing framework for Python code | Ch 2 |
| **RBAC** | Role-Based Access Control enforcing permissions per role | Ch 2 |
| **React** | JavaScript library for building component-based UIs | Ch 2 |
| **Refresh token** | Longer-lived cookie used to get new access tokens | Ch 7 |
| **REST API** | Web API style using standard HTTP verbs and URLs | Ch 2 |
| **RLS** | PostgreSQL Row-Level Security filtering rows per user | Ch 12 |
| **Role** | Staff permission level (`ADMIN`, `COACH`, `TRAINER`) | Ch 1 |
| **Row** | One record inside a database table | Ch 2 |
| **Row lock** | `FOR UPDATE` lock preventing conflicting writes | Ch 6 |
| **Ruff** | Fast Python linter and formatter | Ch 2 |
| **Savepoint** | Nested transaction checkpoint preventing outer rollback | Ch 6 |
| **Server** | Program listening for and answering HTTP requests | Ch 2 |
| **Server-Sent Events** | One-way HTTP stream pushing live updates | Ch 2 |
| **SQL** | Language used to query and modify relational databases | Ch 2 |
| **State** | Data stored inside a React component that triggers re-render | Ch 8 |
| **Status code** | Numeric HTTP response code like `200` or `404` | Ch 2 |
| **Streaming** | Sending partial answers as they are produced | Ch 3 |
| **Structured output** | Forcing an LLM reply to match a JSON schema | Ch 3 |
| **Supabase** | Hosted PostgreSQL platform with PgBouncer pooling | Ch 2 |
| **Supervisor** | Lead LLM agent deciding tools or direct replies | Ch 4 |
| **System prompt** | Top-level instructions given to the LLM before user input | Ch 3 |
| **Table** | Collection of rows sharing the same columns in a DB | Ch 2 |
| **Temperature** | LLM randomness knob (`0.0` = most deterministic) | Ch 3 |
| **Thread** | One ongoing chat conversation identified by `thread_id` | Ch 4 |
| **Token** | Small chunk of text read or generated by an LLM | Ch 3 |
| **Tool** | Typed function an agent may call to read or change data | Ch 5 |
| **Tool calling** | LLM emitting structured requests to run Python tools | Ch 3 |
| **Tool schema** | JSON definition of a tool's accepted arguments | Ch 5 |
| **Trainer** | Instructor assigned to teach training cohorts | Ch 1 |
| **Transaction** | All-or-nothing group of database changes | Ch 2 |
| **Turn limit** | Maximum loops an agent may take on one request | Ch 4 |
| **Type hints** | Annotations declaring expected Python data types | Ch 2 |
| **TypeScript** | JavaScript extended with static type checking | Ch 2 |
| **Variable** | Named storage slot in a program | Ch 2 |
| **Virtual environment** | Isolated Python package folder (`.venv/`) | Ch 2 |

---

## Appendix B. Generated facts

<!-- BEGIN GENERATED FACTS -->
Generated from repository code by `scripts/gen_learning_facts.py`. Scope charter version: `1.1.0`.

### B.1 LangGraph Nodes and Agents

| Node Name | Kind | Tools | Prompt File |
| --- | --- | --- | --- |
| `supervisor` | LLM agent | role-permitted direct MCP tools + reply_to_user | `supervisor.md` |
| `cohort_allocation` | LLM specialist | 18 | `cohort_allocation.md` |
| `trainer_capacity` | LLM specialist | 13 | `trainer_capacity.md` |
| `email_intake` | LLM specialist | 3 | `email_intake.md` |
| `mailbox_reporting` | LLM specialist | 13 | `mailbox_reporting.md` |
| `guardrail` | Code-only node | none | `none` |
| `direct_tools` | Code-only node | executes queued MCP calls | `none` |

### B.2 MCP Tools (49 total)

| Tool | Args | Access | Roles | HITL | Agents |
| --- | --- | --- | --- | --- | --- |
| `calculate_date` | base_date, days, months, years | read | ADMIN, COACH | conditional/no | cohort_allocation, trainer_capacity |
| `change_cohort_status` | cohort_id, expected_version, status | write | ADMIN, COACH | conditional/no | cohort_allocation |
| `check_duplicate_cohort` | cohort_code, email_id, fingerprint | read | ADMIN, COACH | conditional/no | email_intake |
| `check_trainer_eligibility` | cohort_id, trainer_id | read | ADMIN, COACH | conditional/no | trainer_capacity |
| `create_cohort` | coach_user_id, cohort_code, end_date, leave_unassigned, location, required_skill, service_line, source, start_date, stream, trainee_count, vertical | write | ADMIN, COACH | conditional/no | cohort_allocation |
| `create_notification` | cohort_id, message, notification_type, receiver_user_id | write | ADMIN | conditional/no | mailbox_reporting |
| `create_trainer` | available_from, available_till, email, experience_years, max_workload, name, password, skill_set | write | ADMIN | conditional/no | trainer_capacity |
| `create_user` | email, name, password, role | write | ADMIN | conditional/no | mailbox_reporting |
| `delete_cohort` | cohort_id, expected_version | write | ADMIN | yes | cohort_allocation |
| `delete_cohorts` | cohort_ids | write | ADMIN | yes | cohort_allocation |
| `delete_notification` | notification_id | write | ADMIN | conditional/no | mailbox_reporting |
| `delete_trainer` | include_linked_user, requested_name, trainer_id | write | ADMIN | yes | trainer_capacity |
| `delete_user` | include_linked_trainer, user_id | write | ADMIN | yes | mailbox_reporting |
| `explain_allocation` | cohort_id | read | ADMIN, COACH | conditional/no | cohort_allocation |
| `get_allocation_summary` | none | read | ADMIN, COACH | conditional/no | mailbox_reporting |
| `get_bulk_job_status` | job_id | read | ADMIN, COACH | conditional/no | cohort_allocation, trainer_capacity |
| `get_cohort` | cohort_code, cohort_id | read | ADMIN, COACH | conditional/no | cohort_allocation |
| `get_current_date` | none | read | ADMIN, COACH | conditional/no | cohort_allocation, trainer_capacity |
| `get_dashboard_summary` | none | read | ADMIN, COACH | conditional/no | mailbox_reporting |
| `get_trainer_capacity` | trainer_id | read | ADMIN, COACH | conditional/no | trainer_capacity |
| `get_unread_count` | none | read | ADMIN, COACH | conditional/no | mailbox_reporting |
| `list_audit_logs` | actor_user_id, before_id, date_from, date_to, limit, tool_name | read | ADMIN | conditional/no | mailbox_reporting |
| `list_coaches` | limit, offset, query | read | ADMIN, COACH | conditional/no | direct only |
| `list_notifications` | limit, offset, unread_only | read | ADMIN, COACH | conditional/no | mailbox_reporting |
| `list_trainers` | limit, offset, only_available, query, skill | read | ADMIN, COACH | conditional/no | trainer_capacity |
| `list_unprocessed_emails` | none | read | COACH | conditional/no | email_intake |
| `list_users` | limit, offset, query, role | read | ADMIN | conditional/no | mailbox_reporting |
| `mark_notifications_read` | notification_ids | write | ADMIN, COACH | conditional/no | mailbox_reporting |
| `override_cohort_status` | cohort_id, expected_version, reason, status, trainer_id | write | ADMIN | conditional/no | cohort_allocation |
| `override_trainer` | cohort_id, new_trainer_id, reason | write | ADMIN | yes | cohort_allocation |
| `propose_bulk_change` | batch_limit, batch_offset, entity, operation, reason, result_set_id, rows, scope_confirmed, snapshot_id, values | write | ADMIN, COACH | yes | cohort_allocation, trainer_capacity |
| `read_back` | entity, ids, job_id | read | ADMIN, COACH | conditional/no | direct only |
| `reallocate_cohort` | cohort_id | write | ADMIN, COACH | conditional/no | cohort_allocation |
| `record_sync_outcome` | cohort_code, cohort_id, details, email_id, fingerprint, outcome | write | COACH | conditional/no | direct only |
| `reset_user_password` | new_password, user_id | write | ADMIN | conditional/no | mailbox_reporting |
| `resolve_target` | entity, query, thread_id | write | ADMIN, COACH | conditional/no | direct only |
| `restore_cohort` | cohort_id | write | ADMIN | yes | direct only |
| `restore_trainer` | trainer_id | write | ADMIN | yes | direct only |
| `run_allocation` | cohort_id | write | ADMIN, COACH | conditional/no | cohort_allocation |
| `search_cohorts` | limit, offset, query, service_line, status | read | ADMIN, COACH | conditional/no | cohort_allocation |
| `search_trainers` | limit, offset, only_available, query, skill | read | ADMIN, COACH | conditional/no | trainer_capacity |
| `select_records` | cursor, entity, filters, page_size, thread_id | write | ADMIN, COACH | conditional/no | cohort_allocation, trainer_capacity |
| `send_simulated_email` | body, recipient_coach_user_id, subject | write | ADMIN | conditional/no | email_intake |
| `set_trainer_availability` | available, available_from, available_till, trainer_id | write | ADMIN | yes | trainer_capacity |
| `stage_bulk_write` | batch_limit, batch_offset, entity, operation, reason, rows, snapshot_id, values | write | ADMIN, COACH | yes | direct only |
| `update_cohort` | cohort_id, end_date, expected_version, location, required_skill, service_line, start_date, stream, trainee_count, vertical | write | ADMIN, COACH | conditional/no | cohort_allocation |
| `update_cohorts` | updates | write | ADMIN, COACH | yes | cohort_allocation |
| `update_trainers` | updates | write | ADMIN | yes | trainer_capacity |
| `update_user` | active, confirm_email_change, email, name, role, user_id | write | ADMIN | conditional/no | mailbox_reporting |

### B.3 FastAPI Endpoints (109 routes)

| Method | Path | Module | Function |
| --- | --- | --- | --- |
| `GET` | `/api/admin/coaches` | `app.api.routers.emails` | `list_coaches_for_admin` |
| `POST` | `/api/admin/emails` | `app.api.routers.emails` | `send_admin_email` |
| `GET` | `/api/agent/bulk-jobs/{job_id}` | `app.api.routers.agent` | `get_bulk_job` |
| `POST` | `/api/agent/bulk-jobs/{job_id}/resume` | `app.api.routers.agent` | `resume_bulk_job` |
| `POST` | `/api/agent/chat` | `app.api.routers.agent` | `chat_stream` |
| `POST` | `/api/agent/confirm` | `app.api.routers.agent` | `confirm_hitl` |
| `POST` | `/api/agent/email-sync` | `app.api.routers.agent` | `run_email_sync` |
| `GET` | `/api/agent/history` | `app.api.routers.agent` | `get_history` |
| `GET` | `/api/agent/snapshots/{snapshot_id}/rows` | `app.api.routers.agent` | `get_snapshot_rows` |
| `GET` | `/api/agent/suggestions` | `app.api.routers.agent` | `get_suggestions` |
| `GET` | `/api/agent/threads` | `app.api.routers.agent` | `list_threads` |
| `PATCH` | `/api/agent/threads/{thread_id}` | `app.api.routers.agent` | `rename_thread` |
| `GET` | `/api/agent/threads/{thread_id}/state` | `app.api.routers.agent` | `get_thread_state` |
| `GET` | `/api/audit` | `app.api.routers.admin` | `list_audit_rest` |
| `POST` | `/api/auth/login` | `app.api.routers.auth` | `login` |
| `POST` | `/api/auth/logout` | `app.api.routers.auth` | `logout` |
| `GET` | `/api/auth/me` | `app.api.routers.auth` | `current_profile` |
| `POST` | `/api/auth/refresh` | `app.api.routers.auth` | `refresh_session` |
| `POST` | `/api/auth/switch-role` | `app.api.routers.auth` | `switch_role` |
| `GET` | `/api/coach/emails` | `app.api.routers.emails` | `list_coach_emails` |
| `GET` | `/api/coaches` | `app.api.routers.admin` | `list_coaches_rest` |
| `GET` | `/api/cohorts` | `app.api.routers.resources` | `list_cohorts` |
| `POST` | `/api/cohorts` | `app.api.routers.admin` | `create_cohort_rest` |
| `DELETE` | `/api/cohorts/{cohort_id}` | `app.api.routers.admin` | `delete_cohort_rest` |
| `GET` | `/api/cohorts/{cohort_id}` | `app.api.routers.resources` | `get_cohort_detail` |
| `PATCH` | `/api/cohorts/{cohort_id}` | `app.api.routers.admin` | `update_cohort_rest` |
| `POST` | `/api/cohorts/{cohort_id}/allocate` | `app.api.routers.admin` | `allocate_cohort_rest` |
| `POST` | `/api/cohorts/{cohort_id}/override-trainer` | `app.api.routers.admin` | `override_trainer_rest` |
| `POST` | `/api/cohorts/{cohort_id}/reallocate` | `app.api.routers.admin` | `reallocate_cohort_rest` |
| `PUT` | `/api/cohorts/{cohort_id}/status` | `app.api.routers.admin` | `update_cohort_status_rest` |
| `GET` | `/api/docs` | `fastapi.applications` | `swagger_ui_html` |
| `GET` | `/api/insights/summary` | `app.api.routers.resources` | `get_insights_summary` |
| `GET` | `/api/notifications` | `app.api.routers.notifications` | `list_notifications` |
| `POST` | `/api/notifications` | `app.api.routers.admin` | `create_notification_rest` |
| `POST` | `/api/notifications/mark-read` | `app.api.routers.notifications` | `mark_read` |
| `GET` | `/api/notifications/unread-count` | `app.api.routers.notifications` | `unread_count` |
| `DELETE` | `/api/notifications/{notification_id}` | `app.api.routers.admin` | `delete_notification_rest` |
| `GET` | `/api/openapi.json` | `fastapi.applications` | `openapi` |
| `GET` | `/api/trainers` | `app.api.routers.resources` | `list_trainers` |
| `POST` | `/api/trainers` | `app.api.routers.admin` | `create_trainer_rest` |
| `DELETE` | `/api/trainers/{trainer_id}` | `app.api.routers.admin` | `delete_trainer_rest` |
| `GET` | `/api/trainers/{trainer_id}` | `app.api.routers.resources` | `get_trainer_detail` |
| `PATCH` | `/api/trainers/{trainer_id}` | `app.api.routers.admin` | `update_trainer_rest` |
| `POST` | `/api/trainers/{trainer_id}/hard-delete` | `app.api.routers.admin` | `hard_delete_trainer_rest` |
| `POST` | `/api/trainers/{trainer_id}/restore` | `app.api.routers.admin` | `restore_trainer_rest` |
| `GET` | `/api/users` | `app.api.routers.admin` | `list_users_rest` |
| `POST` | `/api/users` | `app.api.routers.admin` | `create_user_rest` |
| `DELETE` | `/api/users/{user_id}` | `app.api.routers.admin` | `delete_user_rest` |
| `GET` | `/api/users/{user_id}` | `app.api.routers.admin` | `get_user_rest` |
| `PATCH` | `/api/users/{user_id}` | `app.api.routers.admin` | `update_user_rest` |
| `GET` | `/api/users/{user_id}/delete-preview` | `app.api.routers.admin` | `delete_user_preview_rest` |
| `POST` | `/api/users/{user_id}/password-reset` | `app.api.routers.admin` | `reset_user_password_rest` |
| `POST` | `/api/users/{user_id}/reset-password` | `app.api.routers.admin` | `reset_user_password_rest` |
| `GET` | `/api/v1/admin/coaches` | `app.api.routers.emails` | `list_coaches_for_admin` |
| `POST` | `/api/v1/admin/emails` | `app.api.routers.emails` | `send_admin_email` |
| `GET` | `/api/v1/agent/bulk-jobs/{job_id}` | `app.api.routers.agent` | `get_bulk_job` |
| `POST` | `/api/v1/agent/bulk-jobs/{job_id}/resume` | `app.api.routers.agent` | `resume_bulk_job` |
| `POST` | `/api/v1/agent/chat` | `app.api.routers.agent` | `chat_stream` |
| `POST` | `/api/v1/agent/confirm` | `app.api.routers.agent` | `confirm_hitl` |
| `POST` | `/api/v1/agent/email-sync` | `app.api.routers.agent` | `run_email_sync` |
| `GET` | `/api/v1/agent/history` | `app.api.routers.agent` | `get_history` |
| `GET` | `/api/v1/agent/snapshots/{snapshot_id}/rows` | `app.api.routers.agent` | `get_snapshot_rows` |
| `GET` | `/api/v1/agent/suggestions` | `app.api.routers.agent` | `get_suggestions` |
| `GET` | `/api/v1/agent/threads` | `app.api.routers.agent` | `list_threads` |
| `PATCH` | `/api/v1/agent/threads/{thread_id}` | `app.api.routers.agent` | `rename_thread` |
| `GET` | `/api/v1/agent/threads/{thread_id}/state` | `app.api.routers.agent` | `get_thread_state` |
| `GET` | `/api/v1/audit` | `app.api.routers.admin` | `list_audit_rest` |
| `POST` | `/api/v1/auth/login` | `app.api.routers.auth` | `login` |
| `POST` | `/api/v1/auth/logout` | `app.api.routers.auth` | `logout` |
| `GET` | `/api/v1/auth/me` | `app.api.routers.auth` | `current_profile` |
| `POST` | `/api/v1/auth/refresh` | `app.api.routers.auth` | `refresh_session` |
| `POST` | `/api/v1/auth/switch-role` | `app.api.routers.auth` | `switch_role` |
| `GET` | `/api/v1/coach/emails` | `app.api.routers.emails` | `list_coach_emails` |
| `GET` | `/api/v1/coaches` | `app.api.routers.admin` | `list_coaches_rest` |
| `GET` | `/api/v1/cohorts` | `app.api.routers.resources` | `list_cohorts` |
| `POST` | `/api/v1/cohorts` | `app.api.routers.admin` | `create_cohort_rest` |
| `DELETE` | `/api/v1/cohorts/{cohort_id}` | `app.api.routers.admin` | `delete_cohort_rest` |
| `GET` | `/api/v1/cohorts/{cohort_id}` | `app.api.routers.resources` | `get_cohort_detail` |
| `PATCH` | `/api/v1/cohorts/{cohort_id}` | `app.api.routers.admin` | `update_cohort_rest` |
| `POST` | `/api/v1/cohorts/{cohort_id}/allocate` | `app.api.routers.admin` | `allocate_cohort_rest` |
| `POST` | `/api/v1/cohorts/{cohort_id}/override-trainer` | `app.api.routers.admin` | `override_trainer_rest` |
| `POST` | `/api/v1/cohorts/{cohort_id}/reallocate` | `app.api.routers.admin` | `reallocate_cohort_rest` |
| `PUT` | `/api/v1/cohorts/{cohort_id}/status` | `app.api.routers.admin` | `update_cohort_status_rest` |
| `GET` | `/api/v1/insights/summary` | `app.api.routers.resources` | `get_insights_summary` |
| `GET` | `/api/v1/notifications` | `app.api.routers.notifications` | `list_notifications` |
| `POST` | `/api/v1/notifications` | `app.api.routers.admin` | `create_notification_rest` |
| `POST` | `/api/v1/notifications/mark-read` | `app.api.routers.notifications` | `mark_read` |
| `GET` | `/api/v1/notifications/unread-count` | `app.api.routers.notifications` | `unread_count` |
| `DELETE` | `/api/v1/notifications/{notification_id}` | `app.api.routers.admin` | `delete_notification_rest` |
| `GET` | `/api/v1/trainers` | `app.api.routers.resources` | `list_trainers` |
| `POST` | `/api/v1/trainers` | `app.api.routers.admin` | `create_trainer_rest` |
| `DELETE` | `/api/v1/trainers/{trainer_id}` | `app.api.routers.admin` | `delete_trainer_rest` |
| `GET` | `/api/v1/trainers/{trainer_id}` | `app.api.routers.resources` | `get_trainer_detail` |
| `PATCH` | `/api/v1/trainers/{trainer_id}` | `app.api.routers.admin` | `update_trainer_rest` |
| `POST` | `/api/v1/trainers/{trainer_id}/hard-delete` | `app.api.routers.admin` | `hard_delete_trainer_rest` |
| `POST` | `/api/v1/trainers/{trainer_id}/restore` | `app.api.routers.admin` | `restore_trainer_rest` |
| `GET` | `/api/v1/users` | `app.api.routers.admin` | `list_users_rest` |
| `POST` | `/api/v1/users` | `app.api.routers.admin` | `create_user_rest` |
| `DELETE` | `/api/v1/users/{user_id}` | `app.api.routers.admin` | `delete_user_rest` |
| `GET` | `/api/v1/users/{user_id}` | `app.api.routers.admin` | `get_user_rest` |
| `PATCH` | `/api/v1/users/{user_id}` | `app.api.routers.admin` | `update_user_rest` |
| `GET` | `/api/v1/users/{user_id}/delete-preview` | `app.api.routers.admin` | `delete_user_preview_rest` |
| `POST` | `/api/v1/users/{user_id}/password-reset` | `app.api.routers.admin` | `reset_user_password_rest` |
| `POST` | `/api/v1/users/{user_id}/reset-password` | `app.api.routers.admin` | `reset_user_password_rest` |
| `GET` | `/docs/oauth2-redirect` | `fastapi.applications` | `swagger_ui_redirect` |
| `GET` | `/health` | `app.api.routers.health` | `liveness` |
| `GET` | `/metrics` | `app.api.routers.metrics` | `metrics_endpoint` |
| `GET` | `/ready` | `app.api.routers.health` | `readiness` |
| `GET` | `/redoc` | `fastapi.applications` | `redoc_html` |

### B.4 Database Tables and Columns (25 tables)

| Table | Columns |
| --- | --- |
| `chatbot.agent_audit_log` | `audit_id` (BIGSERIAL PRIMARY), `actor_user_id` (BIGINT NOT), `actor_role` (VARCHAR(20) NOT), `action_type` (VARCHAR(40) NOT), `tool_name` (VARCHAR(100) NOT), `redacted_args` (JSONB NOT), `result_status` (VARCHAR(30) NOT), `result_summary` (JSONB NOT), `thread_id` (VARCHAR(128) NULL), `idempotency_key` (VARCHAR(128) NULL), `request_id` (VARCHAR(64) NULL), `created_at` (TIMESTAMPTZ NOT), `actor_email` (VARCHAR(150)) |
| `chatbot.bulk_job` | `job_id` (UUID PRIMARY), `hitl_id` (UUID NULL), `snapshot_id` (UUID NULL), `thread_id` (VARCHAR(128) NOT), `user_id` (BIGINT NOT), `actor_role` (VARCHAR(20) NOT), `entity` (VARCHAR(20) NOT), `operation` (VARCHAR(40) NOT), `payload` (JSONB NOT), `content_hash` (VARCHAR(64) NOT), `status` (VARCHAR(20) NOT), `chunk_size` (INTEGER NOT), `total_rows` (INTEGER NOT), `processed_rows` (INTEGER NOT), `succeeded_rows` (INTEGER NOT), `failed_rows` (INTEGER NOT), `skipped_rows` (INTEGER NOT), `last_committed_chunk` (INTEGER NOT), `stored_summary` (JSONB NOT), `created_at` (TIMESTAMPTZ NOT), `started_at` (TIMESTAMPTZ NULL), `completed_at` (TIMESTAMPTZ NULL) |
| `chatbot.bulk_job_item` | `item_id` (BIGSERIAL PRIMARY), `job_id` (UUID NOT), `chunk_index` (INTEGER NOT), `row_index` (INTEGER NOT), `entity_id` (BIGINT NULL), `idempotency_key` (VARCHAR(128) NOT), `status` (VARCHAR(20) NOT), `previous_state` (JSONB NULL), `proposed_values` (JSONB NOT), `result_state` (JSONB NULL), `error_reason` (TEXT NULL), `processed_at` (TIMESTAMPTZ NULL) |
| `chatbot.chat_message` | `id` (BIGSERIAL PRIMARY), `thread_id` (VARCHAR(128) NOT), `user_id` (BIGINT NOT), `role` (VARCHAR(20) NOT), `content` (TEXT NOT), `tool_events` (JSONB NOT), `structured` (JSONB NOT), `hitl_id` (UUID NULL), `created_at` (TIMESTAMPTZ NOT), `sequence` (INTEGER NOT), `parent_message_id` (BIGINT), `branch_id` (VARCHAR(64)), `superseded` (BOOLEAN) |
| `chatbot.chat_thread` | `id` (VARCHAR(128) PRIMARY), `user_id` (BIGINT NOT), `active_role` (VARCHAR(20) NOT), `title` (VARCHAR(200) NULL), `last_message_preview` (VARCHAR(240) NULL), `message_count` (INTEGER NOT), `archived` (BOOLEAN NOT), `created_at` (TIMESTAMPTZ NOT), `updated_at` (TIMESTAMPTZ NOT), `version` (BIGINT) |
| `chatbot.checkpoint_blobs` | `thread_id` (TEXT NOT), `checkpoint_ns` (TEXT NOT), `channel` (TEXT NOT), `version` (TEXT NOT), `type` (TEXT NOT), `blob` (BYTEA) |
| `chatbot.checkpoint_migrations` | `v` (INTEGER PRIMARY) |
| `chatbot.checkpoint_writes` | `thread_id` (TEXT NOT), `checkpoint_ns` (TEXT NOT), `checkpoint_id` (TEXT NOT), `task_id` (TEXT NOT), `idx` (INTEGER NOT), `channel` (TEXT NOT), `type` (TEXT), `blob` (BYTEA NOT), `task_path` (TEXT NOT) |
| `chatbot.checkpoints` | `thread_id` (TEXT NOT), `checkpoint_ns` (TEXT NOT), `checkpoint_id` (TEXT NOT), `parent_checkpoint_id` (TEXT), `type` (TEXT), `checkpoint` (JSONB NOT), `metadata` (JSONB NOT) |
| `chatbot.conversation_message` | `message_id` (BIGSERIAL PRIMARY), `thread_id` (VARCHAR(128) NOT), `user_id` (BIGINT NOT), `role` (VARCHAR(20) NOT), `content` (TEXT NOT), `tool_events` (JSONB NOT), `cards` (JSONB NOT), `hitl_id` (UUID NULL), `created_at` (TIMESTAMPTZ NOT) |
| `chatbot.conversation_thread` | `thread_id` (VARCHAR(128) PRIMARY), `user_id` (BIGINT NOT), `active_role` (VARCHAR(20) NOT), `title` (VARCHAR(200) NULL), `created_at` (TIMESTAMPTZ NOT), `updated_at` (TIMESTAMPTZ NOT) |
| `chatbot.email_cohort_sync_log` | `sync_log_id` (BIGSERIAL PRIMARY), `email_id` (BIGINT NOT), `coach_user_id` (BIGINT NOT), `cohort_id` (BIGINT NULL), `cohort_code` (VARCHAR(30) NULL), `fingerprint` (VARCHAR(64) NULL), `outcome` (VARCHAR(30) NOT), `details` (JSONB NOT), `processed_at` (TIMESTAMPTZ NOT) |
| `chatbot.hitl_request` | `hitl_id` (UUID PRIMARY), `thread_id` (VARCHAR(128) NOT), `user_id` (BIGINT NOT), `actor_role` (VARCHAR(20) NOT), `action_name` (VARCHAR(80) NOT), `tool_name` (VARCHAR(100) NOT), `tool_args` (JSONB NOT), `target_ids` (JSONB NOT), `consequence_summary` (TEXT NOT), `status` (VARCHAR(20) NOT), `decision_result` (JSONB NULL), `expires_at` (TIMESTAMPTZ NOT), `decided_at` (TIMESTAMPTZ NULL), `created_at` (TIMESTAMPTZ NOT), `payload_hash` (VARCHAR(64)), `metadata` (JSONB) |
| `chatbot.idempotency_key` | `id` (BIGSERIAL PRIMARY), `user_id` (BIGINT NOT), `endpoint` (VARCHAR(120) NOT), `key` (VARCHAR(128) NOT), `request_hash` (VARCHAR(64) NOT), `status` (VARCHAR(20) NOT), `response_status` (INTEGER NULL), `stored_response` (JSONB NULL), `expires_at` (TIMESTAMPTZ NOT), `created_at` (TIMESTAMPTZ NOT) |
| `chatbot.password_reset_token` | `token_id` (BIGSERIAL PRIMARY), `user_id` (BIGINT NOT), `token_hash` (VARCHAR(64) NOT), `kind` (VARCHAR(20) NOT), `expires_at` (TIMESTAMPTZ NOT), `used_at` (TIMESTAMPTZ NULL), `created_by` (BIGINT NULL), `created_at` (TIMESTAMPTZ NOT) |
| `chatbot.record_snapshot` | `snapshot_id` (UUID PRIMARY), `thread_id` (VARCHAR(128) NOT), `user_id` (BIGINT NOT), `actor_role` (VARCHAR(20) NOT), `entity` (VARCHAR(20) NOT), `filters` (JSONB NOT), `filter_summary` (TEXT NOT), `definition_used` (TEXT NOT), `total_count` (INTEGER NOT), `content_hash` (VARCHAR(64) NOT), `record_ids` (BIGINT[] NOT), `sample_rows` (JSONB NOT), `data_quality` (JSONB NOT), `created_at` (TIMESTAMPTZ NOT), `expires_at` (TIMESTAMPTZ NOT) |
| `chatbot.refresh_token` | `token_id` (BIGSERIAL PRIMARY), `user_id` (BIGINT NOT), `token_hash` (VARCHAR(64) NOT), `active_role` (VARCHAR(20) NOT), `expires_at` (TIMESTAMPTZ NOT), `revoked_at` (TIMESTAMPTZ NULL), `created_at` (TIMESTAMPTZ NOT) |
| `chatbot.run_step` | `step_id` (BIGSERIAL PRIMARY), `thread_id` (VARCHAR(128) NOT), `user_id` (BIGINT NOT), `idempotency_key` (VARCHAR(128) NOT), `tool_name` (VARCHAR(100) NOT), `status` (VARCHAR(20) NOT), `result_summary` (JSONB NOT), `created_at` (TIMESTAMPTZ NOT) |
| `chatbot.simulated_email` | `email_id` (BIGSERIAL PRIMARY), `sender_user_id` (BIGINT NULL), `sender_email` (VARCHAR(150) NOT), `recipient_coach_user_id` (BIGINT NOT), `subject` (VARCHAR(255) NOT), `body` (TEXT NOT), `received_at` (TIMESTAMPTZ NOT) |
| `chatbot.sync_run_lock` | `coach_user_id` (BIGINT PRIMARY), `locked_at` (TIMESTAMPTZ NOT), `locked_by_request_id` (VARCHAR(64) NOT) |
| `chatbot.user_role_grant` | `grant_id` (BIGSERIAL PRIMARY), `user_id` (BIGINT NOT), `role` (VARCHAR(20) NOT), `granted_at` (TIMESTAMPTZ NOT) |
| `public.cohort` | `cohort_id` (BIGINT GENERATED), `cohort_code` (VARCHAR(30) NOT), `service_line` (VARCHAR(100) NOT), `stream` (VARCHAR(100) NOT), `required_skill` (VARCHAR(300) NOT), `trainee_count` (INT NOT), `start_date` (DATE NOT), `end_date` (DATE NOT), `location` (VARCHAR(100) NOT), `coach_user_id` (BIGINT NOT), `assigned_trainer_id` (BIGINT NULL), `status` (VARCHAR(20) NOT), `created_date` (TIMESTAMP DEFAULT), `vertical` (VARCHAR(100)), `updated_date` (TIMESTAMP), `updated_by` (BIGINT), `version` (BIGINT), `allocation_score` (DOUBLE), `allocation_explanation` (VARCHAR(1000)), `allocation_type` (VARCHAR(30)), `allocation_date` (TIMESTAMP), `deleted_at` (TIMESTAMPTZ) |
| `public.notification` | `notification_id` (BIGINT GENERATED), `cohort_id` (BIGINT NULL), `receiver_user_id` (BIGINT NOT), `notification_type` (VARCHAR(50) NOT), `message` (VARCHAR(500) NOT), `is_read` (BOOLEAN NOT), `created_date` (TIMESTAMP DEFAULT) |
| `public.trainer` | `trainer_id` (BIGINT GENERATED), `user_id` (BIGINT NOT), `skill_set` (VARCHAR(500) NOT), `experience_years` (DOUBLE PRECISION), `available_from` (DATE NOT), `available_till` (DATE NOT), `current_workload` (INT NOT), `max_workload` (INT NOT), `updated_date` (TIMESTAMP), `updated_by` (BIGINT), `version` (BIGINT), `deleted_at` (TIMESTAMPTZ) |
| `public.users` | `user_id` (BIGINT GENERATED), `name` (VARCHAR(100) NOT), `email` (VARCHAR(150) NOT), `password` (VARCHAR(255) NOT), `role` (VARCHAR(20) NOT), `created_date` (TIMESTAMP DEFAULT), `updated_date` (TIMESTAMP), `updated_by` (BIGINT), `version` (BIGINT), `active` (BOOLEAN) |

### B.5 Environment Variable Names (49 settings)

| Env Var | Type | Required | Default |
| --- | --- | --- | --- |
| `ACCESS_TOKEN_TTL_SECONDS` | `<class 'int'>` | no | `redacted` |
| `AGENT_MAX_TOOL_DEPTH` | `<class 'int'>` | no | `25` |
| `AGENT_MAX_TURNS` | `<class 'int'>` | no | `12` |
| `APP_ENV` | `Literal['development', 'staging', 'production', 'test']` | no | `development` |
| `APP_NAME` | `<class 'str'>` | no | `trainmate-chatbot` |
| `BULK_CHUNK_SIZE` | `<class 'int'>` | no | `500` |
| `BULK_MAX_ROWS_ADMIN` | `<class 'int'>` | no | `10000` |
| `BULK_MAX_ROWS_COACH` | `<class 'int'>` | no | `1000` |
| `CHECKPOINT_KEEP_PER_THREAD` | `<class 'int'>` | no | `3` |
| `CORS_ALLOWED_ORIGINS` | `<class 'str'>` | no | `http://localhost:5173` |
| `CSRF_COOKIE_SECURE` | `<class 'bool'>` | no | `False` |
| `DATABASE_DIRECT_URL` | `<class 'str'>` | yes | `redacted` |
| `DATABASE_URL` | `<class 'str'>` | yes | `redacted` |
| `DB_POOL_MAX_SIZE` | `<class 'int'>` | no | `10` |
| `DB_POOL_MIN_SIZE` | `<class 'int'>` | no | `2` |
| `DB_SET_CHATBOT_ROLE` | `<class 'bool'>` | no | `True` |
| `EMAIL_SENDER_ALLOWLIST` | `<class 'str'>` | no | `redacted` |
| `ENABLE_PG_NOTIFY` | `<class 'bool'>` | no | `False` |
| `GEMINI_API_KEY` | `<class 'str'>` | no | `` |
| `GEMINI_MODEL` | `<class 'str'>` | no | `gemini-2.5-flash` |
| `HITL_TTL_SECONDS` | `<class 'int'>` | no | `1800` |
| `JWT_ALGORITHM` | `Literal['HS256', 'RS256']` | no | `HS256` |
| `JWT_AUDIENCE` | `<class 'str'>` | no | `trainmate-chatbot-web` |
| `JWT_ISSUER` | `<class 'str'>` | no | `trainmate-chatbot` |
| `JWT_PUBLIC_KEY` | `<class 'str'>` | no | `` |
| `JWT_SECRET_KEY` | `<class 'str'>` | yes | `redacted` |
| `LLM_DAILY_USER_TOKEN_BUDGET` | `<class 'int'>` | no | `redacted` |
| `LLM_FALLBACK_PROVIDER` | `Literal['', 'openai', 'gemini']` | no | `` |
| `LLM_MAX_OUTPUT_TOKENS` | `<class 'int'>` | no | `redacted` |
| `LLM_MAX_RETRIES` | `<class 'int'>` | no | `2` |
| `LLM_MAX_TOKENS_PER_REQUEST` | `<class 'int'>` | no | `redacted` |
| `LLM_PROVIDER` | `Literal['openai', 'gemini']` | no | `openai` |
| `LLM_ROUTING_MODEL` | `<class 'str'>` | no | `` |
| `LLM_TIMEOUT_SECONDS` | `<class 'float'>` | no | `30.0` |
| `LOG_LEVEL` | `Literal['DEBUG', 'INFO', 'WARNING', 'ERROR']` | no | `INFO` |
| `MAX_CHAT_MESSAGE_CHARS` | `<class 'int'>` | no | `4000` |
| `MAX_REQUEST_BODY_BYTES` | `<class 'int'>` | no | `1048576` |
| `MCP_HOST` | `<class 'str'>` | no | `0.0.0.0` |
| `MCP_PORT` | `<class 'int'>` | no | `8090` |
| `MCP_SERVER_URL` | `<class 'str'>` | no | `` |
| `METRICS_AUTH_TOKEN` | `<class 'str'>` | no | `` |
| `OPENAI_API_KEY` | `<class 'str'>` | no | `` |
| `OPENAI_MODEL` | `<class 'str'>` | no | `gpt-4o-mini` |
| `OTEL_ENABLED` | `<class 'bool'>` | no | `False` |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `<class 'str'>` | no | `` |
| `RATE_LIMIT_LOCKOUT_SECONDS` | `<class 'int'>` | no | `60` |
| `RATE_LIMIT_LOGIN_PER_MINUTE` | `<class 'int'>` | no | `10` |
| `REFRESH_TOKEN_TTL_SECONDS` | `<class 'int'>` | no | `redacted` |
| `SNAPSHOT_TTL_SECONDS` | `<class 'int'>` | no | `1800` |

### B.6 Roles and Permissions

| Role | Permission Count | Permissions |
| --- | --- | --- |
| `ADMIN` | 41 | `allocation:explain`, `allocation:override_trainer`, `allocation:reallocate`, `allocation:run`, `audit:read`, `bulk:propose`, `bulk:read`, `bulk:select`, `coach:read`, `cohort:bulk_delete`, `cohort:bulk_update`, `cohort:change_status`, `cohort:create`, `cohort:delete`, `cohort:override_status`, `cohort:read`, `cohort:restore`, `cohort:update`, `email:check_duplicate`, `email:send_simulated`, `notification:create`, `notification:delete`, `notification:mark_read`, `notification:read`, `report:allocation`, `report:dashboard`, `trainer:availability`, `trainer:bulk_update`, `trainer:capacity`, `trainer:create`, `trainer:delete`, `trainer:eligibility`, `trainer:hard_delete`, `trainer:read`, `trainer:restore`, `user:create`, `user:delete`, `user:read`, `user:reset_password`, `user:update`, `utility:date` |
| `COACH` | 24 | `allocation:explain`, `allocation:reallocate`, `allocation:run`, `bulk:propose`, `bulk:read`, `bulk:select`, `coach:read`, `cohort:bulk_update`, `cohort:change_status`, `cohort:create`, `cohort:read`, `cohort:update`, `email:check_duplicate`, `email:list_unprocessed`, `email:record_sync`, `email:sync`, `notification:mark_read`, `notification:read`, `report:allocation`, `report:dashboard`, `trainer:capacity`, `trainer:eligibility`, `trainer:read`, `utility:date` |
| `TRAINER` | 10 | `allocation:explain`, `coach:read`, `cohort:read`, `notification:mark_read`, `notification:read`, `report:allocation`, `report:dashboard`, `trainer:capacity`, `trainer:read`, `utility:date` |

### B.7 Direct Dependencies

**Backend (`chatbot/backend/pyproject.toml`):** `fastapi>=0.115.6,<0.120.0`, `uvicorn[standard]>=0.34.0,<0.36.0`, `pydantic>=2.10.4,<3.0.0`, `pydantic-settings>=2.7.0,<3.0.0`, `psycopg[binary,pool]>=3.2.4,<4.0.0`, `langgraph>=0.3.0,<1.2.0`, `langgraph-checkpoint-postgres>=2.0.14,<4.0.0`, `mcp>=1.3.0,<2.0.0`, `openai>=1.60.0,<3.0.0`, `google-genai>=1.2.0,<2.0.0`, `bcrypt>=4.2.1,<5.0.0`, `PyJWT[crypto]>=2.10.1,<3.0.0`, `httpx>=0.28.1,<1.0.0`, `opentelemetry-api>=1.30.0,<2.0.0`, `opentelemetry-sdk>=1.30.0,<2.0.0`, `opentelemetry-instrumentation-fastapi>=0.51b0,<1.0.0`, `prometheus-client>=0.21.1,<1.0.0`

**Frontend (`chatbot/frontend/package.json`):** `@tanstack/react-query: ^5.66.0`, `@tanstack/react-virtual: ^3.15.3`, `lucide-react: ^0.475.0`, `react-dom: ^19.0.0`, `react-router-dom: ^7.2.0`, `react: ^19.0.0`
<!-- END GENERATED FACTS -->

---

## Appendix C. Differences from the design

1. **Tool count docstring drift:** `chatbot/backend/app/mcp_server/server.py` docstring says `"registering all 23 TrainMate tools"`, whereas `TOOL_REGISTRY` actually registers **40** tools.
2. **Direct Supervisor execution:** Earlier architecture diagrams always routed every message through specialist sub-agents (4 LLM calls per turn). The live code executes role-permitted MCP tools directly via `direct_tools` (1–2 LLM calls) while keeping the 4 specialists compiled in the graph for complex multi-step flows and existing tests.
3. **Dual history tables:** Legacy `chatbot.conversation_thread` and `chatbot.conversation_message` remain in the schema alongside the newer dedicated `chatbot.chat_thread` and `chatbot.chat_message` tables created in migration `007_chat_history_perf_and_indexes.sql`.

---

## Appendix D. Known issues and limitations

1. **Gemini free-tier quota:** The configured free-tier Gemini API key hit `429` quota limits during the 440-case scope evaluation; only initial follow-up cases could be run live on Gemini.
2. **Scope charter `v1.1.0` language drift:** Listing named languages in parentheses in Rule 10 caused `gpt-4o-mini` to answer several English off-topic declines in Hindi. Documented in `chatbot/docs/scope-results.md` for refinement in `v1.1.1`.
3. **Render free-tier cold starts:** Free web services sleep when idle; `api.ts` handles waking retries up to 90 seconds.
4. **In-memory `ChatRunManager`:** Active detached runs live in process memory (`--workers 1`); cross-worker reconnect falls back to polling `chatbot.idempotency_key`.

---

## Appendix E. Open questions

1. Should legacy tables `chatbot.conversation_thread` and `chatbot.conversation_message` be dropped after confirming zero readers? — *Not found in the code.*
2. When will the Gemini API key be upgraded so the full 440-case scope evaluation can run on `gemini-2.5-flash`? — *Not found in the code.*
3. Will Render move to multiple workers (requiring Redis pub/sub instead of in-memory `ChatRunManager`)? — *Not found in the code.*
