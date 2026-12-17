-- ==============================================================================
-- Migration 001: Chatbot Schema & Operations Tables
-- PostgreSQL 17 (Supabase compatible)
-- ==============================================================================

CREATE SCHEMA IF NOT EXISTS chatbot;

-- 1. Multi-role grant table (preserves public.users without modifying TrainMate schema)
CREATE TABLE IF NOT EXISTS chatbot.user_role_grant (
    grant_id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES public.users(user_id) ON DELETE CASCADE,
    role VARCHAR(20) NOT NULL CHECK (role IN ('ADMIN', 'COACH', 'TRAINER')),
    granted_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (user_id, role)
);

CREATE INDEX IF NOT EXISTS idx_chatbot_role_grant_user ON chatbot.user_role_grant (user_id);

-- Backfill each existing user's primary role idempotently
INSERT INTO chatbot.user_role_grant (user_id, role)
SELECT user_id, role FROM public.users
ON CONFLICT (user_id, role) DO NOTHING;

-- 2. Refresh tokens (hashed, rotated on every refresh)
CREATE TABLE IF NOT EXISTS chatbot.refresh_token (
    token_id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES public.users(user_id) ON DELETE CASCADE,
    token_hash VARCHAR(64) NOT NULL UNIQUE,
    active_role VARCHAR(20) NOT NULL CHECK (active_role IN ('ADMIN', 'COACH', 'TRAINER')),
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_chatbot_refresh_token_user ON chatbot.refresh_token (user_id, expires_at);

-- 3. Simulated Admin-to-Coach emails
CREATE TABLE IF NOT EXISTS chatbot.simulated_email (
    email_id BIGSERIAL PRIMARY KEY,
    sender_user_id BIGINT NULL REFERENCES public.users(user_id) ON DELETE SET NULL,
    sender_email VARCHAR(150) NOT NULL,
    recipient_coach_user_id BIGINT NOT NULL REFERENCES public.users(user_id) ON DELETE CASCADE,
    subject VARCHAR(255) NOT NULL,
    body TEXT NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_chatbot_simulated_email_recipient_time
    ON chatbot.simulated_email (recipient_coach_user_id, received_at DESC);

-- 4. Email-to-Cohort sync outcomes & anti-duplicate constraints
CREATE TABLE IF NOT EXISTS chatbot.email_cohort_sync_log (
    sync_log_id BIGSERIAL PRIMARY KEY,
    email_id BIGINT NOT NULL UNIQUE REFERENCES chatbot.simulated_email(email_id) ON DELETE CASCADE,
    coach_user_id BIGINT NOT NULL REFERENCES public.users(user_id) ON DELETE CASCADE,
    cohort_id BIGINT NULL REFERENCES public.cohort(cohort_id) ON DELETE SET NULL,
    cohort_code VARCHAR(30) NULL,
    fingerprint VARCHAR(64) NULL,
    outcome VARCHAR(30) NOT NULL CHECK (
        outcome IN ('CREATED', 'SKIPPED_DUPLICATE', 'REJECTED_INCOMPLETE', 'REJECTED_SENDER', 'FAILED')
    ),
    details JSONB NOT NULL DEFAULT '{}'::jsonb,
    processed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_chatbot_email_sync_coach_time
    ON chatbot.email_cohort_sync_log (coach_user_id, processed_at DESC);

CREATE UNIQUE INDEX IF NOT EXISTS uq_email_sync_created_cohort_code
    ON chatbot.email_cohort_sync_log (LOWER(cohort_code))
    WHERE outcome = 'CREATED' AND cohort_code IS NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_email_sync_created_fingerprint
    ON chatbot.email_cohort_sync_log (fingerprint)
    WHERE outcome = 'CREATED' AND fingerprint IS NOT NULL;

-- 5. Append-only audit log for mutating tools and HITL decisions
CREATE TABLE IF NOT EXISTS chatbot.agent_audit_log (
    audit_id BIGSERIAL PRIMARY KEY,
    actor_user_id BIGINT NOT NULL,
    actor_role VARCHAR(20) NOT NULL CHECK (actor_role IN ('ADMIN', 'COACH', 'TRAINER', 'SYSTEM')),
    action_type VARCHAR(40) NOT NULL,
    tool_name VARCHAR(100) NOT NULL,
    redacted_args JSONB NOT NULL DEFAULT '{}'::jsonb,
    result_status VARCHAR(30) NOT NULL,
    result_summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    thread_id VARCHAR(128) NULL,
    idempotency_key VARCHAR(128) NULL,
    request_id VARCHAR(64) NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_chatbot_audit_actor_time
    ON chatbot.agent_audit_log (actor_user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_chatbot_audit_thread_time
    ON chatbot.agent_audit_log (thread_id, created_at DESC);

-- 6. Idempotency keys
CREATE TABLE IF NOT EXISTS chatbot.idempotency_key (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES public.users(user_id) ON DELETE CASCADE,
    endpoint VARCHAR(120) NOT NULL,
    key VARCHAR(128) NOT NULL,
    request_hash VARCHAR(64) NOT NULL,
    status VARCHAR(20) NOT NULL CHECK (status IN ('IN_PROGRESS', 'COMPLETED', 'FAILED')),
    response_status INTEGER NULL,
    stored_response JSONB NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (user_id, endpoint, key)
);

CREATE INDEX IF NOT EXISTS idx_chatbot_idempotency_expiry
    ON chatbot.idempotency_key (expires_at);

-- 7. Human-in-the-Loop confirmation requests
CREATE TABLE IF NOT EXISTS chatbot.hitl_request (
    hitl_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    thread_id VARCHAR(128) NOT NULL,
    user_id BIGINT NOT NULL REFERENCES public.users(user_id) ON DELETE CASCADE,
    actor_role VARCHAR(20) NOT NULL CHECK (actor_role IN ('ADMIN', 'COACH', 'TRAINER')),
    action_name VARCHAR(80) NOT NULL,
    tool_name VARCHAR(100) NOT NULL,
    tool_args JSONB NOT NULL DEFAULT '{}'::jsonb,
    target_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
    consequence_summary TEXT NOT NULL,
    status VARCHAR(20) NOT NULL CHECK (
        status IN ('PENDING', 'APPROVED', 'REJECTED', 'EXPIRED', 'EXECUTED', 'FAILED')
    ),
    decision_result JSONB NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    decided_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_chatbot_hitl_user_thread_status
    ON chatbot.hitl_request (user_id, thread_id, status);

-- 8. Conversation threads & messages (persisted; never in-memory)
CREATE TABLE IF NOT EXISTS chatbot.conversation_thread (
    thread_id VARCHAR(128) PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES public.users(user_id) ON DELETE CASCADE,
    active_role VARCHAR(20) NOT NULL CHECK (active_role IN ('ADMIN', 'COACH', 'TRAINER')),
    title VARCHAR(200) NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_chatbot_thread_user_updated
    ON chatbot.conversation_thread (user_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS chatbot.conversation_message (
    message_id BIGSERIAL PRIMARY KEY,
    thread_id VARCHAR(128) NOT NULL REFERENCES chatbot.conversation_thread(thread_id) ON DELETE CASCADE,
    user_id BIGINT NOT NULL REFERENCES public.users(user_id) ON DELETE CASCADE,
    role VARCHAR(20) NOT NULL CHECK (role IN ('user', 'assistant', 'system')),
    content TEXT NOT NULL,
    tool_events JSONB NOT NULL DEFAULT '[]'::jsonb,
    cards JSONB NOT NULL DEFAULT '[]'::jsonb,
    hitl_id UUID NULL REFERENCES chatbot.hitl_request(hitl_id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_chatbot_message_thread_time
    ON chatbot.conversation_message (thread_id, created_at ASC);
CREATE INDEX IF NOT EXISTS idx_chatbot_message_hitl_id ON chatbot.conversation_message (hitl_id);
CREATE INDEX IF NOT EXISTS idx_chatbot_message_user_id ON chatbot.conversation_message (user_id);
CREATE INDEX IF NOT EXISTS idx_chatbot_email_sync_cohort_id ON chatbot.email_cohort_sync_log (cohort_id);
CREATE INDEX IF NOT EXISTS idx_chatbot_simulated_email_sender ON chatbot.simulated_email (sender_user_id);

-- 9. Per-coach email sync concurrency lock table
CREATE TABLE IF NOT EXISTS chatbot.sync_run_lock (
    coach_user_id BIGINT PRIMARY KEY REFERENCES public.users(user_id) ON DELETE CASCADE,
    locked_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    locked_by_request_id VARCHAR(64) NOT NULL
);

-- 10. Additional read performance indexes on public tables (safe IF NOT EXISTS)
CREATE INDEX IF NOT EXISTS idx_cohort_code_lower ON public.cohort (LOWER(cohort_code));
CREATE INDEX IF NOT EXISTS idx_cohort_required_skill ON public.cohort (required_skill);
