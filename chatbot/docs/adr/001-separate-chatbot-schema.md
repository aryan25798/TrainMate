# ADR-001: Separate `chatbot` PostgreSQL Schema and Self-Contained Project

- **Status**: Accepted
- **Date**: 2026-12-17

## Context
TrainMate runs an existing Angular 19 frontend and Spring Boot 3 backend sharing the Supabase PostgreSQL database (`public` schema: `users`, `trainer`, `cohort`, `notification`, `flyway_schema_history`). The Operations Chatbot must share only the core PostgreSQL database without modifying TrainMate's application code or Flyway-managed `public` tables.

## Decision
1. House the entire chatbot system (FastAPI backend, LangGraph multi-agent orchestration, MCP server, React/Vite frontend, migrations, tests, and deploy config) in a self-contained monorepo directory `e:\TrainerMate\chatbot\`.
2. Create all chatbot-specific tables (`simulated_email`, `email_cohort_sync_log`, `agent_audit_log`, `idempotency_key`, `hitl_request`, `conversation_thread`, `conversation_message`, `user_role_grant`, `refresh_token`, `sync_run_lock`, and LangGraph checkpoint tables) inside a dedicated `chatbot` schema via numbered SQL migrations.

## Consequences
- Zero interference with TrainMate's Flyway migrations in `public`.
- Independent deployment, testing, backup/restore boundaries, and clean removal if needed.
