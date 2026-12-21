-- ==============================================================================
-- Migration 010: State Persistence (thread version, run_step),
-- Nullable Cohort Owner (ON DELETE RESTRICT), User Lifecycle (active, deleted_at,
-- invite/reset tokens), and Safe Cascade Delete Protection
-- PostgreSQL 17 (Supabase compatible)
-- ==============================================================================

-- 1. Section 11: Thread version for multi-tab delta sync & run_step table
ALTER TABLE chatbot.chat_thread
    ADD COLUMN IF NOT EXISTS version BIGINT NOT NULL DEFAULT 1;

CREATE TABLE IF NOT EXISTS chatbot.run_step (
    step_id BIGSERIAL PRIMARY KEY,
    thread_id VARCHAR(128) NOT NULL,
    user_id BIGINT NOT NULL REFERENCES public.users(user_id) ON DELETE CASCADE,
    idempotency_key VARCHAR(128) NOT NULL,
    tool_name VARCHAR(100) NOT NULL,
    status VARCHAR(20) NOT NULL CHECK (status IN ('RUNNING', 'SUCCEEDED', 'FAILED')),
    result_summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_chatbot_run_step_thread_time
    ON chatbot.run_step (thread_id, created_at DESC);

CREATE UNIQUE INDEX IF NOT EXISTS uq_chatbot_run_step_idem
    ON chatbot.run_step (user_id, idempotency_key, tool_name, step_id);

-- 2. Section 12.1 & 12.3: Cohort owner nullable + ON DELETE RESTRICT on cohort/trainer user FKs
ALTER TABLE public.cohort
    ALTER COLUMN coach_user_id DROP NOT NULL;

ALTER TABLE public.cohort
    DROP CONSTRAINT IF EXISTS fk_cohort_coach;

ALTER TABLE public.cohort
    ADD CONSTRAINT fk_cohort_coach
    FOREIGN KEY (coach_user_id)
    REFERENCES public.users(user_id)
    ON DELETE RESTRICT;

DO $$
DECLARE
    fk_name TEXT;
BEGIN
    SELECT c.conname INTO fk_name
    FROM pg_constraint c
    WHERE c.conrelid = 'public.trainer'::regclass
      AND c.contype = 'f'
      AND c.confrelid = 'public.users'::regclass
    LIMIT 1;
    IF fk_name IS NOT NULL THEN
        EXECUTE format('ALTER TABLE public.trainer DROP CONSTRAINT %I', fk_name);
    END IF;
    ALTER TABLE public.trainer
        ADD CONSTRAINT fk_trainer_user
        FOREIGN KEY (user_id)
        REFERENCES public.users(user_id)
        ON DELETE RESTRICT;
END
$$;

-- 3. Section 12.2 & 12.3: User lifecycle columns & password reset/invite tokens
ALTER TABLE public.users
    ADD COLUMN IF NOT EXISTS active BOOLEAN NOT NULL DEFAULT TRUE,
    ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ NULL,
    ADD COLUMN IF NOT EXISTS invite_status VARCHAR(30) NULL,
    ADD COLUMN IF NOT EXISTS password_reset_sent_at TIMESTAMPTZ NULL,
    ADD COLUMN IF NOT EXISTS password_reset_expires_at TIMESTAMPTZ NULL;

CREATE INDEX IF NOT EXISTS idx_users_active_role
    ON public.users (role, user_id)
    WHERE deleted_at IS NULL AND active = TRUE;

CREATE TABLE IF NOT EXISTS chatbot.password_reset_token (
    token_id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES public.users(user_id) ON DELETE CASCADE,
    token_hash VARCHAR(64) NOT NULL UNIQUE,
    kind VARCHAR(20) NOT NULL CHECK (kind IN ('INVITE', 'RESET')),
    expires_at TIMESTAMPTZ NOT NULL,
    used_at TIMESTAMPTZ NULL,
    created_by BIGINT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_chatbot_pw_reset_user
    ON chatbot.password_reset_token (user_id, expires_at DESC);

-- 4. Keep actor email snapshot on append-only audit log so deleted users remain identifiable
ALTER TABLE chatbot.agent_audit_log
    ADD COLUMN IF NOT EXISTS actor_email VARCHAR(150) NULL;

-- 5. Update login lookup function to block deactivated or soft-deleted users
CREATE OR REPLACE FUNCTION chatbot.lookup_auth_user(p_identifier TEXT)
RETURNS TABLE (
    user_id BIGINT,
    name VARCHAR(100),
    email VARCHAR(150),
    password VARCHAR(255),
    role VARCHAR(20),
    version BIGINT
)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT u.user_id, u.name, u.email, u.password, u.role, u.version
    FROM public.users u
    WHERE u.deleted_at IS NULL
      AND u.active = TRUE
      AND (
          LOWER(u.email) = LOWER(BTRIM(p_identifier))
          OR LOWER(u.name) = LOWER(BTRIM(p_identifier))
          OR LOWER(u.email) LIKE LOWER(BTRIM(p_identifier) || '@%')
      )
    ORDER BY CASE
        WHEN LOWER(u.email) = LOWER(BTRIM(p_identifier)) THEN 1
        WHEN LOWER(u.name) = LOWER(BTRIM(p_identifier)) THEN 2
        ELSE 3
    END ASC, u.user_id ASC;
$$;

REVOKE ALL ON FUNCTION chatbot.lookup_auth_user(TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION chatbot.lookup_auth_user(TEXT) TO chatbot_auth, chatbot_service;

-- 6. Grants for new columns, tables, and safe personal-row deletion
GRANT SELECT (active, deleted_at, invite_status, password_reset_sent_at, password_reset_expires_at)
    ON public.users TO chatbot_auth, chatbot_read, chatbot_write, chatbot_service;

GRANT UPDATE (active, deleted_at, invite_status, password_reset_sent_at, password_reset_expires_at)
    ON public.users TO chatbot_write, chatbot_service;

-- Users are soft-deleted by default; physical DELETE revoked from chatbot_write
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'chatbot_write') THEN
        REVOKE DELETE ON public.users FROM chatbot_write;
    END IF;
END
$$;

GRANT SELECT ON chatbot.run_step, chatbot.password_reset_token TO chatbot_read;
GRANT SELECT, INSERT, UPDATE ON chatbot.run_step, chatbot.password_reset_token TO chatbot_write, chatbot_service;
GRANT DELETE ON chatbot.chat_thread, chatbot.chat_message, chatbot.simulated_email,
    chatbot.email_cohort_sync_log, chatbot.password_reset_token TO chatbot_write, chatbot_service;
GRANT USAGE, SELECT ON SEQUENCE chatbot.run_step_step_id_seq TO chatbot_write, chatbot_service;
GRANT USAGE, SELECT ON SEQUENCE chatbot.password_reset_token_token_id_seq TO chatbot_write, chatbot_service;

-- 7. Enable RLS and policies on new tables
ALTER TABLE chatbot.run_step ENABLE ROW LEVEL SECURITY;
ALTER TABLE chatbot.password_reset_token ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS run_step_owner_select ON chatbot.run_step;
CREATE POLICY run_step_owner_select ON chatbot.run_step
    FOR SELECT TO chatbot_service, chatbot_read, chatbot_write
    USING (chatbot.current_role() = 'ADMIN' OR user_id = chatbot.current_user_id());

DROP POLICY IF EXISTS run_step_owner_insert ON chatbot.run_step;
CREATE POLICY run_step_owner_insert ON chatbot.run_step
    FOR INSERT TO chatbot_service, chatbot_write
    WITH CHECK (user_id = chatbot.current_user_id());

DROP POLICY IF EXISTS run_step_owner_update ON chatbot.run_step;
CREATE POLICY run_step_owner_update ON chatbot.run_step
    FOR UPDATE TO chatbot_service, chatbot_write
    USING (chatbot.current_role() = 'ADMIN' OR user_id = chatbot.current_user_id())
    WITH CHECK (chatbot.current_role() = 'ADMIN' OR user_id = chatbot.current_user_id());

DROP POLICY IF EXISTS pw_reset_admin_all ON chatbot.password_reset_token;
CREATE POLICY pw_reset_admin_all ON chatbot.password_reset_token
    FOR ALL TO chatbot_service, chatbot_write
    USING (chatbot.current_role() = 'ADMIN')
    WITH CHECK (chatbot.current_role() = 'ADMIN');

DROP POLICY IF EXISTS pw_reset_read ON chatbot.password_reset_token;
CREATE POLICY pw_reset_read ON chatbot.password_reset_token
    FOR SELECT TO chatbot_read
    USING (chatbot.current_role() = 'ADMIN');

-- Allow ADMIN to delete personal chat/email rows during safe user deletion
DROP POLICY IF EXISTS chat_thread_admin_delete ON chatbot.chat_thread;
CREATE POLICY chat_thread_admin_delete ON chatbot.chat_thread
    FOR DELETE TO chatbot_service, chatbot_write
    USING (chatbot.current_role() = 'ADMIN' OR user_id = chatbot.current_user_id());

DROP POLICY IF EXISTS chat_message_admin_delete ON chatbot.chat_message;
CREATE POLICY chat_message_admin_delete ON chatbot.chat_message
    FOR DELETE TO chatbot_service, chatbot_write
    USING (chatbot.current_role() = 'ADMIN' OR user_id = chatbot.current_user_id());

DROP POLICY IF EXISTS simulated_email_admin_delete ON chatbot.simulated_email;
CREATE POLICY simulated_email_admin_delete ON chatbot.simulated_email
    FOR DELETE TO chatbot_service, chatbot_write
    USING (chatbot.current_role() = 'ADMIN');

DROP POLICY IF EXISTS email_sync_admin_delete ON chatbot.email_cohort_sync_log;
CREATE POLICY email_sync_admin_delete ON chatbot.email_cohort_sync_log
    FOR DELETE TO chatbot_service, chatbot_write
    USING (chatbot.current_role() = 'ADMIN');

DROP POLICY IF EXISTS cohort_chatbot_select ON public.cohort;
CREATE POLICY cohort_chatbot_select ON public.cohort
    FOR SELECT TO chatbot_service, chatbot_read, chatbot_write
    USING (
        chatbot.current_role() = 'ADMIN'
        OR (chatbot.current_role() = 'COACH' AND coach_user_id = chatbot.current_user_id())
        OR (chatbot.current_role() = 'TRAINER' AND assigned_trainer_id = chatbot.current_trainer_id())
    );
