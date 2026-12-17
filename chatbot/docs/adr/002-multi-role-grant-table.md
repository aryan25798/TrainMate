# ADR-002: Multi-Role Support via `chatbot.user_role_grant`

- **Status**: Accepted
- **Date**: 2026-12-17

## Context
The live `public.users` table stores a single `role` column (`COACH`, `TRAINER`, or `ADMIN`) with `UNIQUE(email)`. The chatbot specification requires `/api/auth/switch-role` to allow users who hold multiple roles to switch active roles, issuing a new JWT with one active role per token while keeping role switching strictly server-validated.

## Decision
Create `chatbot.user_role_grant (user_id, role)` referencing `public.users(user_id)`.
- Every user's primary `public.users.role` is seeded into `chatbot.user_role_grant` (and queried alongside `public.users.role` at login).
- Role switching validates that the requested role exists in the user's granted roles, resolves `trainer_id` (for `TRAINER`) or `coach_id` (for `COACH`), and mints a fresh access + refresh token pair for that single active role.

## Consequences
- `public.users` remains completely untouched for Spring Boot compatibility.
- Multi-role grants can be managed in PostgreSQL without client-side flags or spoofable role headers.
