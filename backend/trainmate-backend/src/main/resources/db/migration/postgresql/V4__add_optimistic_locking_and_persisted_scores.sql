-- ===================================================
-- V4: Add Optimistic Locking and Persisted Allocation Scores (PostgreSQL / Supabase)
-- ===================================================

-- 1. Add version column for optimistic locking
ALTER TABLE users ADD COLUMN IF NOT EXISTS version BIGINT NOT NULL DEFAULT 0;
ALTER TABLE trainer ADD COLUMN IF NOT EXISTS version BIGINT NOT NULL DEFAULT 0;
ALTER TABLE cohort ADD COLUMN IF NOT EXISTS version BIGINT NOT NULL DEFAULT 0;

-- 2. Add persisted allocation score fields to cohort
ALTER TABLE cohort ADD COLUMN IF NOT EXISTS allocation_score DOUBLE PRECISION NULL;
ALTER TABLE cohort ADD COLUMN IF NOT EXISTS allocation_explanation VARCHAR(1000) NULL;
ALTER TABLE cohort ADD COLUMN IF NOT EXISTS allocation_type VARCHAR(30) NULL;
ALTER TABLE cohort ADD COLUMN IF NOT EXISTS allocation_date TIMESTAMP NULL;

-- 3. Populate existing assigned cohorts with default allocation score values
UPDATE cohort
SET allocation_score = 90.0,
    allocation_explanation = 'Initial historical allocation',
    allocation_type = 'AUTOMATIC',
    allocation_date = created_date
WHERE assigned_trainer_id IS NOT NULL;

-- 4. Clean up redundant indexes
DROP INDEX IF EXISTS idx_users_email;
DROP INDEX IF EXISTS idx_trainer_available_dates;
