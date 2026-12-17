-- ===================================================
-- V3: Add vertical column to cohort and additional indexes (PostgreSQL / Supabase)
-- ===================================================

ALTER TABLE cohort
ADD COLUMN IF NOT EXISTS vertical VARCHAR(100) DEFAULT 'General';

CREATE INDEX IF NOT EXISTS idx_cohort_vertical ON cohort (vertical);
CREATE INDEX IF NOT EXISTS idx_cohort_service_line_status ON cohort (service_line, status);
CREATE INDEX IF NOT EXISTS idx_trainer_skill_set_workload ON trainer (skill_set, current_workload, max_workload);

ALTER TABLE cohort ADD COLUMN IF NOT EXISTS updated_date TIMESTAMP NULL;
ALTER TABLE trainer ADD COLUMN IF NOT EXISTS updated_date TIMESTAMP NULL;
ALTER TABLE users ADD COLUMN IF NOT EXISTS updated_date TIMESTAMP NULL;

ALTER TABLE cohort ADD COLUMN IF NOT EXISTS updated_by BIGINT NULL;
ALTER TABLE trainer ADD COLUMN IF NOT EXISTS updated_by BIGINT NULL;
ALTER TABLE users ADD COLUMN IF NOT EXISTS updated_by BIGINT NULL;
