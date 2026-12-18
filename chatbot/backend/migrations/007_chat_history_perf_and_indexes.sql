-- ==============================================================================
-- Migration 007: Dedicated Fast Chat History (chat_thread, chat_message),
-- Checkpoint Pruning & RLS Policies
-- ==============================================================================

-- 1. Lightweight thread metadata table
CREATE TABLE IF NOT EXISTS chatbot.chat_thread (
    id VARCHAR(128) PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES public.users(user_id) ON DELETE CASCADE,
    active_role VARCHAR(20) NOT NULL CHECK (active_role IN ('ADMIN', 'COACH', 'TRAINER')),
    title VARCHAR(200) NULL,
    last_message_preview VARCHAR(240) NULL,
    message_count INTEGER NOT NULL DEFAULT 0,
    archived BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_chat_thread_user_updated_desc
    ON chatbot.chat_thread (user_id, updated_at DESC, id DESC);

-- 2. Sequence-ordered message table (decoupled from LangGraph checkpoints)
CREATE TABLE IF NOT EXISTS chatbot.chat_message (
    id BIGSERIAL PRIMARY KEY,
    thread_id VARCHAR(128) NOT NULL REFERENCES chatbot.chat_thread(id) ON DELETE CASCADE,
    user_id BIGINT NOT NULL REFERENCES public.users(user_id) ON DELETE CASCADE,
    role VARCHAR(20) NOT NULL CHECK (role IN ('user', 'assistant', 'system')),
    content TEXT NOT NULL,
    tool_events JSONB NOT NULL DEFAULT '[]'::jsonb,
    structured JSONB NOT NULL DEFAULT '[]'::jsonb,
    hitl_id UUID NULL REFERENCES chatbot.hitl_request(hitl_id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    sequence INTEGER NOT NULL,
    UNIQUE (thread_id, sequence)
);

CREATE INDEX IF NOT EXISTS idx_chat_message_thread_seq_desc
    ON chatbot.chat_message (thread_id, sequence DESC);
CREATE INDEX IF NOT EXISTS idx_chat_message_user_thread_seq
    ON chatbot.chat_message (user_id, thread_id, sequence DESC);

-- 3. Idempotent backfill from legacy conversation_thread & conversation_message
INSERT INTO chatbot.chat_thread (
    id, user_id, active_role, title, last_message_preview, message_count, archived, created_at, updated_at
)
SELECT
    t.thread_id,
    t.user_id,
    t.active_role,
    t.title,
    (
        SELECT LEFT(m.content, 240)
        FROM chatbot.conversation_message m
        WHERE m.thread_id = t.thread_id
        ORDER BY m.message_id DESC
        LIMIT 1
    ),
    (
        SELECT COUNT(*)::int
        FROM chatbot.conversation_message m
        WHERE m.thread_id = t.thread_id
    ),
    FALSE,
    t.created_at,
    t.updated_at
FROM chatbot.conversation_thread t
ON CONFLICT (id) DO NOTHING;

INSERT INTO chatbot.chat_message (
    thread_id, user_id, role, content, tool_events, structured, hitl_id, created_at, sequence
)
SELECT
    m.thread_id,
    m.user_id,
    m.role,
    m.content,
    m.tool_events,
    m.cards,
    m.hitl_id,
    m.created_at,
    ROW_NUMBER() OVER (PARTITION BY m.thread_id ORDER BY m.message_id ASC)::int AS sequence
FROM chatbot.conversation_message m
WHERE NOT EXISTS (
    SELECT 1 FROM chatbot.chat_message cm WHERE cm.thread_id = m.thread_id
)
ON CONFLICT (thread_id, sequence) DO NOTHING;

-- 4. Grants & owner-only RLS policies
GRANT SELECT ON chatbot.chat_thread, chatbot.chat_message TO chatbot_read;
GRANT SELECT, INSERT, UPDATE, DELETE ON chatbot.chat_thread, chatbot.chat_message TO chatbot_write, chatbot_service;
GRANT USAGE, SELECT ON SEQUENCE chatbot.chat_message_id_seq TO chatbot_write, chatbot_service;

ALTER TABLE chatbot.chat_thread ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS chat_thread_owner_all ON chatbot.chat_thread;
CREATE POLICY chat_thread_owner_all ON chatbot.chat_thread
    FOR ALL TO chatbot_service, chatbot_read, chatbot_write
    USING (user_id = chatbot.current_user_id())
    WITH CHECK (user_id = chatbot.current_user_id());

ALTER TABLE chatbot.chat_message ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS chat_message_owner_all ON chatbot.chat_message;
CREATE POLICY chat_message_owner_all ON chatbot.chat_message
    FOR ALL TO chatbot_service, chatbot_read, chatbot_write
    USING (user_id = chatbot.current_user_id())
    WITH CHECK (user_id = chatbot.current_user_id());

-- 5. Checkpoint hygiene function: keep only the latest N checkpoints per thread
CREATE OR REPLACE FUNCTION chatbot.prune_old_checkpoints(keep_per_thread INTEGER DEFAULT 3)
RETURNS INTEGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    deleted_count INTEGER := 0;
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.tables
        WHERE table_schema = 'chatbot' AND table_name = 'checkpoints'
    ) THEN
        WITH ranked AS (
            SELECT thread_id, checkpoint_ns, checkpoint_id,
                   ROW_NUMBER() OVER (
                       PARTITION BY thread_id, checkpoint_ns
                       ORDER BY checkpoint_id DESC
                   ) AS rn
            FROM chatbot.checkpoints
        ),
        deleted AS (
            DELETE FROM chatbot.checkpoints c
            USING ranked r
            WHERE c.thread_id = r.thread_id
              AND c.checkpoint_ns = r.checkpoint_ns
              AND c.checkpoint_id = r.checkpoint_id
              AND r.rn > GREATEST(1, keep_per_thread)
            RETURNING 1
        )
        SELECT COUNT(*)::int INTO deleted_count FROM deleted;
    END IF;
    RETURN deleted_count;
END;
$$;
