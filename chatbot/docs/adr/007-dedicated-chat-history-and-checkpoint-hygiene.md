# ADR-007: Dedicated Chat History Tables (`chat_thread`, `chat_message`) and Checkpoint Hygiene

- **Status:** Accepted
- **Date:** 2026-12-19

## Context
LangGraph checkpoints are designed for resuming agent execution state, not for fast paginated chat UI rendering. Storing full thread metadata, sequence-ordered messages, previews, and structured cards in dedicated lightweight tables ensures thread list and history endpoints stay fast (`< 400ms` / `< 600ms`) and bounded (`< 100 KB`), independent of graph checkpoint size.

## Decision
1. Add `chatbot.chat_thread` (`id`, `user_id`, `active_role`, `title`, `created_at`, `updated_at`, `last_message_preview`, `message_count`, `archived`) and `chatbot.chat_message` (`id`, `thread_id`, `user_id`, `role`, `content`, `tool_events`, `structured`, `hitl_id`, `created_at`, `sequence` with `UNIQUE (thread_id, sequence)` and index `(thread_id, sequence DESC)`).
2. Backfill existing rows idempotently from `chatbot.conversation_thread` and `chatbot.conversation_message` in migration `007_chat_history_perf_and_indexes.sql`.
3. Enforce strict owner-only RLS policies on both tables for `chatbot_read`, `chatbot_write`, and `chatbot_service`.
4. Add `chatbot.prune_old_checkpoints(keep_per_thread INT DEFAULT 3)` to keep only the latest checkpoints per thread, run periodically in the background.

## Consequences
- `GET /api/agent/threads` and `GET /api/agent/history` never touch LangGraph checkpoint tables.
- Concurrent first-message requests on a new client-generated UUID upsert cleanly (`ON CONFLICT (id) DO NOTHING`).
- Checkpoint table bloat is bounded over time.
