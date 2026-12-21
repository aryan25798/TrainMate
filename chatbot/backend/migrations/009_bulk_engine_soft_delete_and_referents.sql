-- ==============================================================================
-- Migration 009: Bulk Operations Engine, Soft Deletes, ON DELETE RESTRICT,
-- Record Snapshots (Pinned Referents), and Hard-Delete Role Separation
-- PostgreSQL 17 (Supabase compatible)
-- ==============================================================================

-- 1. Soft-delete columns on public.trainer and public.cohort
ALTER TABLE public.trainer
    ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ NULL;

ALTER TABLE public.cohort
    ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ NULL;

CREATE INDEX IF NOT EXISTS idx_trainer_active_id
    ON public.trainer (trainer_id)
    WHERE deleted_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_trainer_deleted_id
    ON public.trainer (trainer_id)
    WHERE deleted_at IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_cohort_active_id
    ON public.cohort (cohort_id)
    WHERE deleted_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_cohort_active_trainer_open
    ON public.cohort (assigned_trainer_id)
    WHERE deleted_at IS NULL AND status NOT IN ('COMPLETED', 'CANCELLED');

-- 2. Protect cohort history: ON DELETE RESTRICT on public.cohort.assigned_trainer_id
ALTER TABLE public.cohort
    DROP CONSTRAINT IF EXISTS fk_cohort_trainer;

ALTER TABLE public.cohort
    ADD CONSTRAINT fk_cohort_trainer
    FOREIGN KEY (assigned_trainer_id)
    REFERENCES public.trainer(trainer_id)
    ON DELETE RESTRICT;

-- 3. Record snapshots table (pinned referents & bulk selection reconciliation)
CREATE TABLE IF NOT EXISTS chatbot.record_snapshot (
    snapshot_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    thread_id VARCHAR(128) NOT NULL,
    user_id BIGINT NOT NULL REFERENCES public.users(user_id) ON DELETE CASCADE,
    actor_role VARCHAR(20) NOT NULL CHECK (actor_role IN ('ADMIN', 'COACH', 'TRAINER')),
    entity VARCHAR(20) NOT NULL CHECK (entity IN ('trainer', 'cohort', 'email')),
    filters JSONB NOT NULL DEFAULT '{}'::jsonb,
    filter_summary TEXT NOT NULL DEFAULT '',
    definition_used TEXT NOT NULL DEFAULT '',
    total_count INTEGER NOT NULL CHECK (total_count >= 0),
    content_hash VARCHAR(64) NOT NULL,
    record_ids BIGINT[] NOT NULL DEFAULT '{}',
    sample_rows JSONB NOT NULL DEFAULT '[]'::jsonb,
    data_quality JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_chatbot_snapshot_user_thread_time
    ON chatbot.record_snapshot (user_id, thread_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_chatbot_snapshot_expiry
    ON chatbot.record_snapshot (expires_at);

-- 4. Bulk jobs & per-row items (chunked, resumable, undoable)
CREATE TABLE IF NOT EXISTS chatbot.bulk_job (
    job_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    hitl_id UUID NULL REFERENCES chatbot.hitl_request(hitl_id) ON DELETE SET NULL,
    snapshot_id UUID NULL REFERENCES chatbot.record_snapshot(snapshot_id) ON DELETE SET NULL,
    thread_id VARCHAR(128) NOT NULL,
    user_id BIGINT NOT NULL REFERENCES public.users(user_id) ON DELETE CASCADE,
    actor_role VARCHAR(20) NOT NULL CHECK (actor_role IN ('ADMIN', 'COACH', 'TRAINER')),
    entity VARCHAR(20) NOT NULL CHECK (entity IN ('trainer', 'cohort', 'email')),
    operation VARCHAR(40) NOT NULL CHECK (
        operation IN (
            'create_trainers',
            'create_cohorts',
            'update_trainers',
            'update_cohorts',
            'change_cohort_status',
            'assign_trainer',
            'extend_dates',
            'soft_delete',
            'hard_delete',
            'restore',
            'email_sync'
        )
    ),
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    content_hash VARCHAR(64) NOT NULL,
    status VARCHAR(20) NOT NULL CHECK (
        status IN ('PENDING', 'RUNNING', 'COMPLETED', 'PARTIAL_FAILURE', 'FAILED', 'CANCELLED')
    ),
    chunk_size INTEGER NOT NULL DEFAULT 500 CHECK (chunk_size >= 1),
    total_rows INTEGER NOT NULL DEFAULT 0 CHECK (total_rows >= 0),
    processed_rows INTEGER NOT NULL DEFAULT 0 CHECK (processed_rows >= 0),
    succeeded_rows INTEGER NOT NULL DEFAULT 0 CHECK (succeeded_rows >= 0),
    failed_rows INTEGER NOT NULL DEFAULT 0 CHECK (failed_rows >= 0),
    skipped_rows INTEGER NOT NULL DEFAULT 0 CHECK (skipped_rows >= 0),
    last_committed_chunk INTEGER NOT NULL DEFAULT -1,
    stored_summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    started_at TIMESTAMPTZ NULL,
    completed_at TIMESTAMPTZ NULL
);

CREATE INDEX IF NOT EXISTS idx_chatbot_bulk_job_active
    ON chatbot.bulk_job (status)
    WHERE status IN ('PENDING', 'RUNNING');

CREATE INDEX IF NOT EXISTS idx_chatbot_bulk_job_user_thread_time
    ON chatbot.bulk_job (user_id, thread_id, created_at DESC);

CREATE TABLE IF NOT EXISTS chatbot.bulk_job_item (
    item_id BIGSERIAL PRIMARY KEY,
    job_id UUID NOT NULL REFERENCES chatbot.bulk_job(job_id) ON DELETE CASCADE,
    chunk_index INTEGER NOT NULL CHECK (chunk_index >= 0),
    row_index INTEGER NOT NULL CHECK (row_index >= 0),
    entity_id BIGINT NULL,
    idempotency_key VARCHAR(128) NOT NULL,
    status VARCHAR(20) NOT NULL CHECK (status IN ('PENDING', 'SUCCEEDED', 'FAILED', 'SKIPPED')),
    previous_state JSONB NULL,
    proposed_values JSONB NOT NULL DEFAULT '{}'::jsonb,
    result_state JSONB NULL,
    error_reason TEXT NULL,
    processed_at TIMESTAMPTZ NULL,
    UNIQUE (job_id, row_index)
);

CREATE INDEX IF NOT EXISTS idx_chatbot_bulk_item_job_chunk_status
    ON chatbot.bulk_job_item (job_id, chunk_index, status);

CREATE INDEX IF NOT EXISTS idx_chatbot_bulk_item_entity_pending
    ON chatbot.bulk_job_item (entity_id)
    WHERE status = 'PENDING';

-- 5. Extend chatbot.hitl_request with contract hash, preview, and bulk linkage
ALTER TABLE chatbot.hitl_request
    ADD COLUMN IF NOT EXISTS payload_hash VARCHAR(64) NULL,
    ADD COLUMN IF NOT EXISTS snapshot_id UUID NULL REFERENCES chatbot.record_snapshot(snapshot_id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS preview_rows JSONB NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS warnings JSONB NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS total_count INTEGER NULL,
    ADD COLUMN IF NOT EXISTS filter_summary TEXT NULL,
    ADD COLUMN IF NOT EXISTS bulk_job_id UUID NULL;

-- 6. Least-privilege separation: chatbot_write can soft-delete only; chatbot_hard_delete for Admin hard-delete
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'chatbot_hard_delete') THEN
        CREATE ROLE chatbot_hard_delete NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
    ELSE
        ALTER ROLE chatbot_hard_delete NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'postgres') THEN
        GRANT chatbot_hard_delete TO postgres;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'chatbot_service') THEN
        GRANT chatbot_hard_delete TO chatbot_service;
    END IF;
END
$$;

ALTER ROLE chatbot_hard_delete SET statement_timeout = '15s';
ALTER ROLE chatbot_hard_delete SET lock_timeout = '5s';
ALTER ROLE chatbot_hard_delete SET idle_in_transaction_session_timeout = '30s';

-- Revoke physical DELETE from chatbot_write on public.trainer and public.cohort (soft-delete only via UPDATE)
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'chatbot_write') THEN
        REVOKE DELETE ON public.trainer FROM chatbot_write;
        REVOKE DELETE ON public.cohort FROM chatbot_write;
    END IF;
END
$$;

GRANT USAGE ON SCHEMA public TO chatbot_hard_delete;
GRANT USAGE ON SCHEMA chatbot TO chatbot_hard_delete;

GRANT SELECT (user_id, name, email, role, created_date, updated_date, updated_by, version) ON public.users TO chatbot_hard_delete;
GRANT SELECT, DELETE ON public.trainer TO chatbot_hard_delete;
GRANT SELECT, DELETE ON public.cohort TO chatbot_hard_delete;
GRANT SELECT ON chatbot.record_snapshot TO chatbot_hard_delete;
GRANT SELECT, UPDATE ON chatbot.bulk_job TO chatbot_hard_delete;
GRANT SELECT, UPDATE ON chatbot.bulk_job_item TO chatbot_hard_delete;
GRANT SELECT, INSERT ON chatbot.agent_audit_log TO chatbot_hard_delete;
GRANT USAGE, SELECT ON SEQUENCE chatbot.agent_audit_log_audit_id_seq TO chatbot_hard_delete;

-- Grants for new tables on chatbot_read / chatbot_write / chatbot_service
GRANT SELECT ON chatbot.record_snapshot, chatbot.bulk_job, chatbot.bulk_job_item TO chatbot_read;
GRANT SELECT, INSERT, UPDATE ON chatbot.record_snapshot, chatbot.bulk_job, chatbot.bulk_job_item TO chatbot_write;
GRANT SELECT, INSERT, UPDATE ON chatbot.record_snapshot, chatbot.bulk_job, chatbot.bulk_job_item TO chatbot_service;
GRANT USAGE, SELECT ON SEQUENCE chatbot.bulk_job_item_item_id_seq TO chatbot_write, chatbot_service;

-- 7. Enable RLS and policies on new tables + chatbot_hard_delete policies
ALTER TABLE chatbot.record_snapshot ENABLE ROW LEVEL SECURITY;
ALTER TABLE chatbot.bulk_job ENABLE ROW LEVEL SECURITY;
ALTER TABLE chatbot.bulk_job_item ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS record_snapshot_owner_select ON chatbot.record_snapshot;
CREATE POLICY record_snapshot_owner_select ON chatbot.record_snapshot
    FOR SELECT TO chatbot_service, chatbot_read, chatbot_write, chatbot_hard_delete
    USING (
        chatbot.current_role() = 'ADMIN'
        OR user_id = chatbot.current_user_id()
    );

DROP POLICY IF EXISTS record_snapshot_owner_insert ON chatbot.record_snapshot;
CREATE POLICY record_snapshot_owner_insert ON chatbot.record_snapshot
    FOR INSERT TO chatbot_service, chatbot_write
    WITH CHECK (user_id = chatbot.current_user_id());

DROP POLICY IF EXISTS record_snapshot_owner_update ON chatbot.record_snapshot;
CREATE POLICY record_snapshot_owner_update ON chatbot.record_snapshot
    FOR UPDATE TO chatbot_service, chatbot_write
    USING (user_id = chatbot.current_user_id())
    WITH CHECK (user_id = chatbot.current_user_id());

DROP POLICY IF EXISTS bulk_job_owner_select ON chatbot.bulk_job;
CREATE POLICY bulk_job_owner_select ON chatbot.bulk_job
    FOR SELECT TO chatbot_service, chatbot_read, chatbot_write, chatbot_hard_delete
    USING (
        chatbot.current_role() = 'ADMIN'
        OR user_id = chatbot.current_user_id()
    );

DROP POLICY IF EXISTS bulk_job_owner_insert ON chatbot.bulk_job;
CREATE POLICY bulk_job_owner_insert ON chatbot.bulk_job
    FOR INSERT TO chatbot_service, chatbot_write
    WITH CHECK (user_id = chatbot.current_user_id());

DROP POLICY IF EXISTS bulk_job_owner_update ON chatbot.bulk_job;
CREATE POLICY bulk_job_owner_update ON chatbot.bulk_job
    FOR UPDATE TO chatbot_service, chatbot_write, chatbot_hard_delete
    USING (
        chatbot.current_role() = 'ADMIN'
        OR user_id = chatbot.current_user_id()
    )
    WITH CHECK (
        chatbot.current_role() = 'ADMIN'
        OR user_id = chatbot.current_user_id()
    );

DROP POLICY IF EXISTS bulk_job_item_owner_select ON chatbot.bulk_job_item;
CREATE POLICY bulk_job_item_owner_select ON chatbot.bulk_job_item
    FOR SELECT TO chatbot_service, chatbot_read, chatbot_write, chatbot_hard_delete
    USING (
        EXISTS (
            SELECT 1 FROM chatbot.bulk_job j
            WHERE j.job_id = bulk_job_item.job_id
              AND (chatbot.current_role() = 'ADMIN' OR j.user_id = chatbot.current_user_id())
        )
    );

DROP POLICY IF EXISTS bulk_job_item_owner_insert ON chatbot.bulk_job_item;
CREATE POLICY bulk_job_item_owner_insert ON chatbot.bulk_job_item
    FOR INSERT TO chatbot_service, chatbot_write
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM chatbot.bulk_job j
            WHERE j.job_id = bulk_job_item.job_id
              AND j.user_id = chatbot.current_user_id()
        )
    );

DROP POLICY IF EXISTS bulk_job_item_owner_update ON chatbot.bulk_job_item;
CREATE POLICY bulk_job_item_owner_update ON chatbot.bulk_job_item
    FOR UPDATE TO chatbot_service, chatbot_write, chatbot_hard_delete
    USING (
        EXISTS (
            SELECT 1 FROM chatbot.bulk_job j
            WHERE j.job_id = bulk_job_item.job_id
              AND (chatbot.current_role() = 'ADMIN' OR j.user_id = chatbot.current_user_id())
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM chatbot.bulk_job j
            WHERE j.job_id = bulk_job_item.job_id
              AND (chatbot.current_role() = 'ADMIN' OR j.user_id = chatbot.current_user_id())
        )
    );

-- ADMIN-only hard-delete RLS policies for chatbot_hard_delete
DROP POLICY IF EXISTS trainer_hard_delete_select ON public.trainer;
CREATE POLICY trainer_hard_delete_select ON public.trainer
    FOR SELECT TO chatbot_hard_delete
    USING (chatbot.current_role() = 'ADMIN');

DROP POLICY IF EXISTS trainer_hard_delete_delete ON public.trainer;
CREATE POLICY trainer_hard_delete_delete ON public.trainer
    FOR DELETE TO chatbot_hard_delete
    USING (chatbot.current_role() = 'ADMIN');

DROP POLICY IF EXISTS cohort_hard_delete_select ON public.cohort;
CREATE POLICY cohort_hard_delete_select ON public.cohort
    FOR SELECT TO chatbot_hard_delete
    USING (chatbot.current_role() = 'ADMIN');

DROP POLICY IF EXISTS cohort_hard_delete_delete ON public.cohort;
CREATE POLICY cohort_hard_delete_delete ON public.cohort
    FOR DELETE TO chatbot_hard_delete
    USING (chatbot.current_role() = 'ADMIN');

DROP POLICY IF EXISTS users_hard_delete_select ON public.users;
CREATE POLICY users_hard_delete_select ON public.users
    FOR SELECT TO chatbot_hard_delete
    USING (chatbot.current_role() = 'ADMIN');

DROP POLICY IF EXISTS audit_hard_delete_select ON chatbot.agent_audit_log;
CREATE POLICY audit_hard_delete_select ON chatbot.agent_audit_log
    FOR SELECT TO chatbot_hard_delete
    USING (chatbot.current_role() = 'ADMIN');

DROP POLICY IF EXISTS audit_hard_delete_insert ON chatbot.agent_audit_log;
CREATE POLICY audit_hard_delete_insert ON chatbot.agent_audit_log
    FOR INSERT TO chatbot_hard_delete
    WITH CHECK (chatbot.current_role() = 'ADMIN');
