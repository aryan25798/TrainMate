-- ==============================================================================
-- Migration 006: Least-Privilege DB Roles (chatbot_auth, chatbot_read, chatbot_write)
-- & Complete Admin Super-User RLS Policies
-- ==============================================================================

-- 1. Create dedicated non-superuser, NOBYPASSRLS roles
DO $$
DECLARE
    r TEXT;
BEGIN
    FOREACH r IN ARRAY ARRAY['chatbot_auth', 'chatbot_read', 'chatbot_write'] LOOP
        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('CREATE ROLE %I NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS', r);
        ELSE
            EXECUTE format('ALTER ROLE %I NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS', r);
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'postgres') THEN
            EXECUTE format('GRANT %I TO postgres', r);
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'chatbot_service') THEN
            EXECUTE format('GRANT %I TO chatbot_service', r);
        END IF;
    END LOOP;
END
$$;

-- 2. Blast-radius timeouts per role
ALTER ROLE chatbot_auth SET statement_timeout = '15s';
ALTER ROLE chatbot_auth SET lock_timeout = '5s';
ALTER ROLE chatbot_auth SET idle_in_transaction_session_timeout = '30s';

ALTER ROLE chatbot_read SET statement_timeout = '15s';
ALTER ROLE chatbot_read SET lock_timeout = '5s';
ALTER ROLE chatbot_read SET idle_in_transaction_session_timeout = '30s';

ALTER ROLE chatbot_write SET statement_timeout = '15s';
ALTER ROLE chatbot_write SET lock_timeout = '5s';
ALTER ROLE chatbot_write SET idle_in_transaction_session_timeout = '30s';

ALTER ROLE chatbot_service SET statement_timeout = '15s';
ALTER ROLE chatbot_service SET lock_timeout = '5s';
ALTER ROLE chatbot_service SET idle_in_transaction_session_timeout = '30s';

-- 3. Schema usage
GRANT USAGE ON SCHEMA public TO chatbot_auth, chatbot_read, chatbot_write;
GRANT USAGE ON SCHEMA chatbot TO chatbot_auth, chatbot_read, chatbot_write;

-- 4. SECURITY DEFINER auth lookup & password-hash setter (only path touching users.password)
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
    WHERE LOWER(u.email) = LOWER(BTRIM(p_identifier))
       OR LOWER(u.name) = LOWER(BTRIM(p_identifier))
       OR LOWER(u.email) LIKE LOWER(BTRIM(p_identifier) || '@%')
    ORDER BY CASE
        WHEN LOWER(u.email) = LOWER(BTRIM(p_identifier)) THEN 1
        WHEN LOWER(u.name) = LOWER(BTRIM(p_identifier)) THEN 2
        ELSE 3
    END ASC, u.user_id ASC;
$$;

REVOKE ALL ON FUNCTION chatbot.lookup_auth_user(TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION chatbot.lookup_auth_user(TEXT) TO chatbot_auth, chatbot_service;

CREATE OR REPLACE FUNCTION chatbot.set_user_password_hash(
    p_user_id BIGINT,
    p_bcrypt_hash TEXT,
    p_updated_by BIGINT
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
    IF p_bcrypt_hash IS NULL OR p_bcrypt_hash !~ '^\$2[aby]\$' THEN
        RAISE EXCEPTION 'Password hash must be a valid bcrypt hash';
    END IF;
    UPDATE public.users
    SET password = p_bcrypt_hash,
        updated_date = NOW(),
        updated_by = p_updated_by,
        version = version + 1
    WHERE user_id = p_user_id;
    RETURN FOUND;
END;
$$;

REVOKE ALL ON FUNCTION chatbot.set_user_password_hash(BIGINT, TEXT, BIGINT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION chatbot.set_user_password_hash(BIGINT, TEXT, BIGINT) TO chatbot_write, chatbot_service;

-- 5. Grants for chatbot_auth (login + refresh token lifecycle only; no cohort/notification access)
GRANT SELECT (trainer_id, user_id) ON public.trainer TO chatbot_auth;
GRANT SELECT (user_id, name, email, role, version) ON public.users TO chatbot_auth;
GRANT SELECT ON chatbot.user_role_grant TO chatbot_auth;
GRANT SELECT, INSERT, UPDATE ON chatbot.refresh_token TO chatbot_auth;
GRANT USAGE, SELECT ON SEQUENCE chatbot.refresh_token_token_id_seq TO chatbot_auth;

-- 6. Grants for chatbot_read (SELECT only, never users.password, never checkpoint tables)
GRANT SELECT (user_id, name, email, role, created_date, updated_date, updated_by, version) ON public.users TO chatbot_read;
GRANT SELECT ON public.trainer TO chatbot_read;
GRANT SELECT ON public.cohort TO chatbot_read;
GRANT SELECT ON public.notification TO chatbot_read;

GRANT SELECT ON chatbot.user_role_grant TO chatbot_read;
GRANT SELECT ON chatbot.simulated_email TO chatbot_read;
GRANT SELECT ON chatbot.email_cohort_sync_log TO chatbot_read;
GRANT SELECT ON chatbot.agent_audit_log TO chatbot_read;
GRANT SELECT ON chatbot.idempotency_key TO chatbot_read;
GRANT SELECT ON chatbot.hitl_request TO chatbot_read;
GRANT SELECT ON chatbot.conversation_thread TO chatbot_read;
GRANT SELECT ON chatbot.conversation_message TO chatbot_read;
GRANT SELECT ON chatbot.sync_run_lock TO chatbot_read;

-- 7. Grants for chatbot_write (read + write on business tables, never SELECT users.password, append-only audit log)
GRANT SELECT (user_id, name, email, role, created_date, updated_date, updated_by, version) ON public.users TO chatbot_write;
GRANT INSERT (name, email, password, role, updated_by) ON public.users TO chatbot_write;
GRANT UPDATE (name, email, role, updated_date, updated_by, version) ON public.users TO chatbot_write;
GRANT DELETE ON public.users TO chatbot_write;

GRANT SELECT, INSERT, UPDATE, DELETE ON public.trainer TO chatbot_write;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.cohort TO chatbot_write;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.notification TO chatbot_write;

GRANT USAGE, SELECT ON SEQUENCE public.users_user_id_seq TO chatbot_write;
GRANT USAGE, SELECT ON SEQUENCE public.trainer_trainer_id_seq TO chatbot_write;
GRANT USAGE, SELECT ON SEQUENCE public.cohort_cohort_id_seq TO chatbot_write;
GRANT USAGE, SELECT ON SEQUENCE public.notification_notification_id_seq TO chatbot_write;

GRANT SELECT, INSERT, UPDATE, DELETE ON chatbot.user_role_grant TO chatbot_write;
GRANT SELECT, INSERT, UPDATE, DELETE ON chatbot.refresh_token TO chatbot_write;
GRANT SELECT, INSERT ON chatbot.simulated_email TO chatbot_write;
GRANT SELECT, INSERT ON chatbot.email_cohort_sync_log TO chatbot_write;
GRANT SELECT, INSERT ON chatbot.agent_audit_log TO chatbot_write;
REVOKE UPDATE, DELETE, TRUNCATE ON chatbot.agent_audit_log FROM chatbot_write;
GRANT SELECT, INSERT, UPDATE ON chatbot.idempotency_key TO chatbot_write;
GRANT SELECT, INSERT, UPDATE ON chatbot.hitl_request TO chatbot_write;
GRANT SELECT, INSERT, UPDATE ON chatbot.conversation_thread TO chatbot_write;
GRANT SELECT, INSERT ON chatbot.conversation_message TO chatbot_write;
GRANT SELECT, INSERT, DELETE ON chatbot.sync_run_lock TO chatbot_write;

GRANT USAGE, SELECT ON SEQUENCE chatbot.user_role_grant_grant_id_seq TO chatbot_write;
GRANT USAGE, SELECT ON SEQUENCE chatbot.refresh_token_token_id_seq TO chatbot_write;
GRANT USAGE, SELECT ON SEQUENCE chatbot.simulated_email_email_id_seq TO chatbot_write;
GRANT USAGE, SELECT ON SEQUENCE chatbot.email_cohort_sync_log_sync_log_id_seq TO chatbot_write;
GRANT USAGE, SELECT ON SEQUENCE chatbot.agent_audit_log_audit_id_seq TO chatbot_write;
GRANT USAGE, SELECT ON SEQUENCE chatbot.idempotency_key_id_seq TO chatbot_write;
GRANT USAGE, SELECT ON SEQUENCE chatbot.conversation_message_message_id_seq TO chatbot_write;

-- 8. Update RLS policies to cover chatbot_service, chatbot_read, chatbot_write (and chatbot_auth where needed)
-- public.cohort
DROP POLICY IF EXISTS cohort_chatbot_select ON public.cohort;
CREATE POLICY cohort_chatbot_select ON public.cohort
    FOR SELECT TO chatbot_service, chatbot_read, chatbot_write
    USING (
        chatbot.current_role() = 'ADMIN'
        OR (chatbot.current_role() = 'COACH' AND coach_user_id = chatbot.current_user_id())
        OR (chatbot.current_role() = 'TRAINER' AND assigned_trainer_id = chatbot.current_trainer_id())
    );

DROP POLICY IF EXISTS cohort_chatbot_insert ON public.cohort;
CREATE POLICY cohort_chatbot_insert ON public.cohort
    FOR INSERT TO chatbot_service, chatbot_write
    WITH CHECK (
        chatbot.current_role() = 'ADMIN'
        OR (chatbot.current_role() = 'COACH' AND coach_user_id = chatbot.current_user_id())
    );

DROP POLICY IF EXISTS cohort_chatbot_update ON public.cohort;
CREATE POLICY cohort_chatbot_update ON public.cohort
    FOR UPDATE TO chatbot_service, chatbot_write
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
    FOR DELETE TO chatbot_service, chatbot_write
    USING (chatbot.current_role() = 'ADMIN');

-- public.trainer (now includes ADMIN INSERT & DELETE)
DROP POLICY IF EXISTS trainer_chatbot_select ON public.trainer;
CREATE POLICY trainer_chatbot_select ON public.trainer
    FOR SELECT TO chatbot_service, chatbot_read, chatbot_write, chatbot_auth
    USING (
        chatbot.current_role() IN ('ADMIN', 'COACH')
        OR (chatbot.current_role() = 'TRAINER' AND trainer_id = chatbot.current_trainer_id())
        OR chatbot.current_role() IS NULL
    );

DROP POLICY IF EXISTS trainer_chatbot_insert ON public.trainer;
CREATE POLICY trainer_chatbot_insert ON public.trainer
    FOR INSERT TO chatbot_service, chatbot_write
    WITH CHECK (chatbot.current_role() = 'ADMIN');

DROP POLICY IF EXISTS trainer_chatbot_update ON public.trainer;
CREATE POLICY trainer_chatbot_update ON public.trainer
    FOR UPDATE TO chatbot_service, chatbot_write
    USING (chatbot.current_role() IN ('ADMIN', 'COACH'))
    WITH CHECK (chatbot.current_role() IN ('ADMIN', 'COACH'));

DROP POLICY IF EXISTS trainer_chatbot_delete ON public.trainer;
CREATE POLICY trainer_chatbot_delete ON public.trainer
    FOR DELETE TO chatbot_service, chatbot_write
    USING (chatbot.current_role() = 'ADMIN');

-- public.notification (ADMIN can read/update/delete all; others own)
DROP POLICY IF EXISTS notification_chatbot_select ON public.notification;
CREATE POLICY notification_chatbot_select ON public.notification
    FOR SELECT TO chatbot_service, chatbot_read, chatbot_write
    USING (
        chatbot.current_role() = 'ADMIN'
        OR receiver_user_id = chatbot.current_user_id()
    );

DROP POLICY IF EXISTS notification_chatbot_insert ON public.notification;
CREATE POLICY notification_chatbot_insert ON public.notification
    FOR INSERT TO chatbot_service, chatbot_write
    WITH CHECK (chatbot.current_role() IN ('ADMIN', 'COACH'));

DROP POLICY IF EXISTS notification_chatbot_update ON public.notification;
CREATE POLICY notification_chatbot_update ON public.notification
    FOR UPDATE TO chatbot_service, chatbot_write
    USING (
        chatbot.current_role() = 'ADMIN'
        OR receiver_user_id = chatbot.current_user_id()
    )
    WITH CHECK (
        chatbot.current_role() = 'ADMIN'
        OR receiver_user_id = chatbot.current_user_id()
    );

DROP POLICY IF EXISTS notification_chatbot_delete ON public.notification;
CREATE POLICY notification_chatbot_delete ON public.notification
    FOR DELETE TO chatbot_service, chatbot_write
    USING (chatbot.current_role() = 'ADMIN');

-- public.users (SELECT for joins/auth, INSERT/UPDATE/DELETE for ADMIN only)
DROP POLICY IF EXISTS users_chatbot_select ON public.users;
CREATE POLICY users_chatbot_select ON public.users
    FOR SELECT TO chatbot_service, chatbot_read, chatbot_write, chatbot_auth
    USING (true);

DROP POLICY IF EXISTS users_chatbot_insert ON public.users;
CREATE POLICY users_chatbot_insert ON public.users
    FOR INSERT TO chatbot_service, chatbot_write
    WITH CHECK (chatbot.current_role() = 'ADMIN');

DROP POLICY IF EXISTS users_chatbot_update ON public.users;
CREATE POLICY users_chatbot_update ON public.users
    FOR UPDATE TO chatbot_service, chatbot_write
    USING (chatbot.current_role() = 'ADMIN')
    WITH CHECK (chatbot.current_role() = 'ADMIN');

DROP POLICY IF EXISTS users_chatbot_delete ON public.users;
CREATE POLICY users_chatbot_delete ON public.users
    FOR DELETE TO chatbot_service, chatbot_write
    USING (chatbot.current_role() = 'ADMIN');

-- chatbot.simulated_email
DROP POLICY IF EXISTS sim_email_chatbot_select ON chatbot.simulated_email;
CREATE POLICY sim_email_chatbot_select ON chatbot.simulated_email
    FOR SELECT TO chatbot_service, chatbot_read, chatbot_write
    USING (
        chatbot.current_role() = 'ADMIN'
        OR (chatbot.current_role() = 'COACH' AND recipient_coach_user_id = chatbot.current_user_id())
    );

DROP POLICY IF EXISTS sim_email_chatbot_insert ON chatbot.simulated_email;
CREATE POLICY sim_email_chatbot_insert ON chatbot.simulated_email
    FOR INSERT TO chatbot_service, chatbot_write
    WITH CHECK (chatbot.current_role() = 'ADMIN');

-- chatbot.email_cohort_sync_log
DROP POLICY IF EXISTS sync_log_chatbot_select ON chatbot.email_cohort_sync_log;
CREATE POLICY sync_log_chatbot_select ON chatbot.email_cohort_sync_log
    FOR SELECT TO chatbot_service, chatbot_read, chatbot_write
    USING (
        chatbot.current_role() = 'ADMIN'
        OR (chatbot.current_role() = 'COACH' AND coach_user_id = chatbot.current_user_id())
    );

DROP POLICY IF EXISTS sync_log_chatbot_insert ON chatbot.email_cohort_sync_log;
CREATE POLICY sync_log_chatbot_insert ON chatbot.email_cohort_sync_log
    FOR INSERT TO chatbot_service, chatbot_write
    WITH CHECK (chatbot.current_role() = 'COACH' AND coach_user_id = chatbot.current_user_id());

-- chatbot.hitl_request
DROP POLICY IF EXISTS hitl_chatbot_select ON chatbot.hitl_request;
CREATE POLICY hitl_chatbot_select ON chatbot.hitl_request
    FOR SELECT TO chatbot_service, chatbot_read, chatbot_write
    USING (user_id = chatbot.current_user_id());

DROP POLICY IF EXISTS hitl_chatbot_insert ON chatbot.hitl_request;
CREATE POLICY hitl_chatbot_insert ON chatbot.hitl_request
    FOR INSERT TO chatbot_service, chatbot_write
    WITH CHECK (user_id = chatbot.current_user_id());

DROP POLICY IF EXISTS hitl_chatbot_update ON chatbot.hitl_request;
CREATE POLICY hitl_chatbot_update ON chatbot.hitl_request
    FOR UPDATE TO chatbot_service, chatbot_write
    USING (user_id = chatbot.current_user_id())
    WITH CHECK (user_id = chatbot.current_user_id());

-- chatbot.conversation_thread
DROP POLICY IF EXISTS thread_chatbot_all ON chatbot.conversation_thread;
CREATE POLICY thread_chatbot_all ON chatbot.conversation_thread
    FOR ALL TO chatbot_service, chatbot_read, chatbot_write
    USING (user_id = chatbot.current_user_id())
    WITH CHECK (user_id = chatbot.current_user_id());

-- chatbot.conversation_message
DROP POLICY IF EXISTS msg_chatbot_all ON chatbot.conversation_message;
CREATE POLICY msg_chatbot_all ON chatbot.conversation_message
    FOR ALL TO chatbot_service, chatbot_read, chatbot_write
    USING (user_id = chatbot.current_user_id())
    WITH CHECK (user_id = chatbot.current_user_id());

-- chatbot.idempotency_key
DROP POLICY IF EXISTS idemp_chatbot_all ON chatbot.idempotency_key;
CREATE POLICY idemp_chatbot_all ON chatbot.idempotency_key
    FOR ALL TO chatbot_service, chatbot_read, chatbot_write
    USING (user_id = chatbot.current_user_id())
    WITH CHECK (user_id = chatbot.current_user_id());
