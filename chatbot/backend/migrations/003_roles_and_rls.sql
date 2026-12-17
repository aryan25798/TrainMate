-- ==============================================================================
-- Migration 003: Least-Privilege Role, RLS Session Helpers & Policies
-- ==============================================================================

-- 1. Create dedicated non-superuser, NOBYPASSRLS role (password provisioned via secrets/deployment)
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'chatbot_service') THEN
        CREATE ROLE chatbot_service NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
    ELSE
        ALTER ROLE chatbot_service NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'postgres') THEN
        GRANT chatbot_service TO postgres;
    END IF;
END
$$;

-- 2. Minimal schema & table grants
GRANT USAGE ON SCHEMA public TO chatbot_service;
GRANT USAGE ON SCHEMA chatbot TO chatbot_service;

-- Core TrainMate tables
GRANT SELECT ON public.users TO chatbot_service;
GRANT SELECT, UPDATE ON public.trainer TO chatbot_service;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.cohort TO chatbot_service;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.notification TO chatbot_service;

-- Identity sequences on public tables
GRANT USAGE, SELECT ON SEQUENCE public.cohort_cohort_id_seq TO chatbot_service;
GRANT USAGE, SELECT ON SEQUENCE public.notification_notification_id_seq TO chatbot_service;

-- Chatbot schema tables (append-only on agent_audit_log: INSERT & SELECT ONLY!)
GRANT SELECT, INSERT ON chatbot.agent_audit_log TO chatbot_service;
GRANT USAGE, SELECT ON SEQUENCE chatbot.agent_audit_log_audit_id_seq TO chatbot_service;

GRANT SELECT ON chatbot.user_role_grant TO chatbot_service;
GRANT SELECT, INSERT, UPDATE, DELETE ON chatbot.refresh_token TO chatbot_service;
GRANT SELECT, INSERT ON chatbot.simulated_email TO chatbot_service;
GRANT SELECT, INSERT ON chatbot.email_cohort_sync_log TO chatbot_service;
GRANT SELECT, INSERT, UPDATE ON chatbot.idempotency_key TO chatbot_service;
GRANT SELECT, INSERT, UPDATE ON chatbot.hitl_request TO chatbot_service;
GRANT SELECT, INSERT, UPDATE ON chatbot.conversation_thread TO chatbot_service;
GRANT SELECT, INSERT ON chatbot.conversation_message TO chatbot_service;
GRANT SELECT, INSERT, DELETE ON chatbot.sync_run_lock TO chatbot_service;

-- Sequences for chatbot schema
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA chatbot TO chatbot_service;

-- Checkpoint tables in chatbot schema (if already created by 002)
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA chatbot TO chatbot_service;
-- Explicitly revoke UPDATE/DELETE/TRUNCATE on append-only audit log
REVOKE UPDATE, DELETE, TRUNCATE ON chatbot.agent_audit_log FROM chatbot_service;

-- 3. Transaction-scoped session helper functions (SECURITY INVOKER, immutable search_path)
CREATE OR REPLACE FUNCTION chatbot.current_user_id()
RETURNS BIGINT
LANGUAGE sql
STABLE
SECURITY INVOKER
SET search_path = ''
AS $$
    SELECT NULLIF(pg_catalog.current_setting('app.current_user_id', true), '')::BIGINT;
$$;

CREATE OR REPLACE FUNCTION chatbot.current_role()
RETURNS TEXT
LANGUAGE sql
STABLE
SECURITY INVOKER
SET search_path = ''
AS $$
    SELECT NULLIF(pg_catalog.current_setting('app.current_role', true), '')::TEXT;
$$;

CREATE OR REPLACE FUNCTION chatbot.current_trainer_id()
RETURNS BIGINT
LANGUAGE sql
STABLE
SECURITY INVOKER
SET search_path = ''
AS $$
    SELECT NULLIF(pg_catalog.current_setting('app.current_trainer_id', true), '')::BIGINT;
$$;

-- 4. Row-Level Security Policies on public.cohort
ALTER TABLE public.cohort ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS cohort_chatbot_select ON public.cohort;
CREATE POLICY cohort_chatbot_select ON public.cohort
    FOR SELECT
    TO chatbot_service
    USING (
        chatbot.current_role() = 'ADMIN'
        OR (chatbot.current_role() = 'COACH' AND coach_user_id = chatbot.current_user_id())
        OR (chatbot.current_role() = 'TRAINER' AND assigned_trainer_id = chatbot.current_trainer_id())
    );

DROP POLICY IF EXISTS cohort_chatbot_insert ON public.cohort;
CREATE POLICY cohort_chatbot_insert ON public.cohort
    FOR INSERT
    TO chatbot_service
    WITH CHECK (
        chatbot.current_role() = 'ADMIN'
        OR (chatbot.current_role() = 'COACH' AND coach_user_id = chatbot.current_user_id())
    );

DROP POLICY IF EXISTS cohort_chatbot_update ON public.cohort;
CREATE POLICY cohort_chatbot_update ON public.cohort
    FOR UPDATE
    TO chatbot_service
    USING (
        chatbot.current_role() = 'ADMIN'
        OR (chatbot.current_role() = 'COACH' AND coach_user_id = chatbot.current_user_id())
    )
    WITH CHECK (
        chatbot.current_role() = 'ADMIN'
        OR (chatbot.current_role() = 'COACH' AND coach_user_id = chatbot.current_user_id())
    );

DROP POLICY IF EXISTS cohort_chatbot_delete ON public.cohort;
CREATE POLICY cohort_chatbot_delete ON public.cohort
    FOR DELETE
    TO chatbot_service
    USING (chatbot.current_role() = 'ADMIN');

-- 5. Row-Level Security Policies on public.trainer
ALTER TABLE public.trainer ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS trainer_chatbot_select ON public.trainer;
CREATE POLICY trainer_chatbot_select ON public.trainer
    FOR SELECT
    TO chatbot_service
    USING (
        chatbot.current_role() IN ('ADMIN', 'COACH')
        OR (chatbot.current_role() = 'TRAINER' AND trainer_id = chatbot.current_trainer_id())
    );

DROP POLICY IF EXISTS trainer_chatbot_update ON public.trainer;
CREATE POLICY trainer_chatbot_update ON public.trainer
    FOR UPDATE
    TO chatbot_service
    USING (chatbot.current_role() IN ('ADMIN', 'COACH'))
    WITH CHECK (chatbot.current_role() IN ('ADMIN', 'COACH'));

-- 6. Row-Level Security Policies on public.notification
ALTER TABLE public.notification ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS notification_chatbot_select ON public.notification;
CREATE POLICY notification_chatbot_select ON public.notification
    FOR SELECT
    TO chatbot_service
    USING (receiver_user_id = chatbot.current_user_id());

DROP POLICY IF EXISTS notification_chatbot_insert ON public.notification;
CREATE POLICY notification_chatbot_insert ON public.notification
    FOR INSERT
    TO chatbot_service
    WITH CHECK (chatbot.current_role() IN ('ADMIN', 'COACH'));

DROP POLICY IF EXISTS notification_chatbot_update ON public.notification;
CREATE POLICY notification_chatbot_update ON public.notification
    FOR UPDATE
    TO chatbot_service
    USING (receiver_user_id = chatbot.current_user_id())
    WITH CHECK (receiver_user_id = chatbot.current_user_id());

DROP POLICY IF EXISTS notification_chatbot_delete ON public.notification;
CREATE POLICY notification_chatbot_delete ON public.notification
    FOR DELETE
    TO chatbot_service
    USING (chatbot.current_role() = 'ADMIN');

-- 7. Row-Level Security on public.users (needed for login lookup & display name joins)
DROP POLICY IF EXISTS users_chatbot_select ON public.users;
CREATE POLICY users_chatbot_select ON public.users
    FOR SELECT
    TO chatbot_service
    USING (true);

-- 8. Row-Level Security on chatbot-owned tables
ALTER TABLE chatbot.simulated_email ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sim_email_chatbot_select ON chatbot.simulated_email;
CREATE POLICY sim_email_chatbot_select ON chatbot.simulated_email
    FOR SELECT TO chatbot_service
    USING (
        chatbot.current_role() = 'ADMIN'
        OR (chatbot.current_role() = 'COACH' AND recipient_coach_user_id = chatbot.current_user_id())
    );
DROP POLICY IF EXISTS sim_email_chatbot_insert ON chatbot.simulated_email;
CREATE POLICY sim_email_chatbot_insert ON chatbot.simulated_email
    FOR INSERT TO chatbot_service
    WITH CHECK (chatbot.current_role() = 'ADMIN');

ALTER TABLE chatbot.email_cohort_sync_log ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sync_log_chatbot_select ON chatbot.email_cohort_sync_log;
CREATE POLICY sync_log_chatbot_select ON chatbot.email_cohort_sync_log
    FOR SELECT TO chatbot_service
    USING (
        chatbot.current_role() = 'ADMIN'
        OR (chatbot.current_role() = 'COACH' AND coach_user_id = chatbot.current_user_id())
    );
DROP POLICY IF EXISTS sync_log_chatbot_insert ON chatbot.email_cohort_sync_log;
CREATE POLICY sync_log_chatbot_insert ON chatbot.email_cohort_sync_log
    FOR INSERT TO chatbot_service
    WITH CHECK (chatbot.current_role() = 'COACH' AND coach_user_id = chatbot.current_user_id());

ALTER TABLE chatbot.hitl_request ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS hitl_chatbot_select ON chatbot.hitl_request;
CREATE POLICY hitl_chatbot_select ON chatbot.hitl_request
    FOR SELECT TO chatbot_service
    USING (user_id = chatbot.current_user_id());
DROP POLICY IF EXISTS hitl_chatbot_insert ON chatbot.hitl_request;
CREATE POLICY hitl_chatbot_insert ON chatbot.hitl_request
    FOR INSERT TO chatbot_service
    WITH CHECK (user_id = chatbot.current_user_id());
DROP POLICY IF EXISTS hitl_chatbot_update ON chatbot.hitl_request;
CREATE POLICY hitl_chatbot_update ON chatbot.hitl_request
    FOR UPDATE TO chatbot_service
    USING (user_id = chatbot.current_user_id())
    WITH CHECK (user_id = chatbot.current_user_id());

ALTER TABLE chatbot.conversation_thread ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS thread_chatbot_all ON chatbot.conversation_thread;
CREATE POLICY thread_chatbot_all ON chatbot.conversation_thread
    FOR ALL TO chatbot_service
    USING (user_id = chatbot.current_user_id())
    WITH CHECK (user_id = chatbot.current_user_id());

ALTER TABLE chatbot.conversation_message ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS msg_chatbot_all ON chatbot.conversation_message;
CREATE POLICY msg_chatbot_all ON chatbot.conversation_message
    FOR ALL TO chatbot_service
    USING (user_id = chatbot.current_user_id())
    WITH CHECK (user_id = chatbot.current_user_id());

ALTER TABLE chatbot.idempotency_key ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS idemp_chatbot_all ON chatbot.idempotency_key;
CREATE POLICY idemp_chatbot_all ON chatbot.idempotency_key
    FOR ALL TO chatbot_service
    USING (user_id = chatbot.current_user_id())
    WITH CHECK (user_id = chatbot.current_user_id());
