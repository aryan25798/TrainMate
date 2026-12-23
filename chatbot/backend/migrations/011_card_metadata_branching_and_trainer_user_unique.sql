-- Migration 011: Card metadata & SUPERSEDED status, chat message branching, and unique active trainer.user_id

BEGIN;

-- 1. Allow SUPERSEDED status on HITL confirmation cards and store structured card metadata
ALTER TABLE chatbot.hitl_request DROP CONSTRAINT IF EXISTS hitl_request_status_check;
ALTER TABLE chatbot.hitl_request
    ADD CONSTRAINT hitl_request_status_check
    CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED', 'EXPIRED', 'EXECUTED', 'FAILED', 'SUPERSEDED'));

ALTER TABLE chatbot.hitl_request
    ADD COLUMN IF NOT EXISTS metadata JSONB NOT NULL DEFAULT '{}'::jsonb;

-- 2. Support non-destructive message editing / branching (Section 9.3)
ALTER TABLE chatbot.chat_message
    ADD COLUMN IF NOT EXISTS parent_message_id BIGINT REFERENCES chatbot.chat_message(id) ON DELETE SET NULL;

ALTER TABLE chatbot.chat_message
    ADD COLUMN IF NOT EXISTS branch_id VARCHAR(64) NOT NULL DEFAULT 'main';

ALTER TABLE chatbot.chat_message
    ADD COLUMN IF NOT EXISTS superseded BOOLEAN NOT NULL DEFAULT FALSE;

CREATE INDEX IF NOT EXISTS idx_chat_message_branch
    ON chatbot.chat_message (thread_id, branch_id, sequence);

-- 3. Enforce unique active trainer-to-user link (Failure 16 / Section 7.4)
CREATE UNIQUE INDEX IF NOT EXISTS uq_trainer_user_id_active
    ON public.trainer (user_id)
    WHERE user_id IS NOT NULL AND deleted_at IS NULL;

COMMIT;
