# TrainMate Live Schema Notes

Inspected on: 2026-12-17  
Target database: Supabase project `TrainMate` (`greldskajfizicwgijdw`, PostgreSQL 17.12, `ap-southeast-1`)

---

## 1. Existing `public` Schema Tables

All four core TrainMate tables exist from Flyway migrations `V1`–`V4` (`flyway_schema_history` is also present in `public`).

### 1.1 `public.users`
| Column | Type | Nullable | Default | Notes |
|---|---|---|---|---|
| `user_id` | `bigint` (`int8`) | NO | Identity | Primary key (`users_pkey`) |
| `name` | `varchar(100)` | NO | — | Display name / login alias |
| `email` | `varchar(150)` | NO | — | Unique (`users_email_key`) |
| `password` | `varchar(255)` | NO | — | **Conflict resolved**: all 6 seeded rows were plaintext (`coach123`, `trainer123`, `admin123`) at initial inspection; migrated to bcrypt (`$2a$`/`$2b$`) |
| `role` | `varchar(20)` | NO | — | `CHECK (role IN ('COACH', 'TRAINER', 'ADMIN'))`, indexed (`idx_users_role`) |
| `created_date` | `timestamp` | YES | `CURRENT_TIMESTAMP` | — |
| `updated_date` | `timestamp` | YES | — | Present from V3 |
| `updated_by` | `bigint` | YES | — | Present from V3 |
| `version` | `bigint` | NO | `0` | Present from V4 |

### 1.2 `public.trainer`
| Column | Type | Nullable | Default | Notes |
|---|---|---|---|---|
| `trainer_id` | `bigint` (`int8`) | NO | Identity | Primary key (`trainer_pkey`) |
| `user_id` | `bigint` (`int8`) | NO | — | FK -> `public.users(user_id) ON DELETE CASCADE`, indexed (`idx_trainer_user_id`) |
| `skill_set` | `varchar(500)` | NO | — | Comma/semicolon/slash-delimited skill list |
| `experience_years` | `double precision` (`float8`) | NO | `0.0` | Truncated to `int` in `AllocationScorer` |
| `available_from` | `date` | NO | — | — |
| `available_till` | `date` | NO | — | — |
| `current_workload` | `integer` (`int4`) | NO | `0` | — |
| `max_workload` | `integer` (`int4`) | NO | `5` | — |
| `updated_date` | `timestamp` | YES | — | Present from V3 |
| `updated_by` | `bigint` | YES | — | Present from V3 |
| `version` | `bigint` | NO | `0` | Present from V4 |

Indexes: `trainer_pkey`, `idx_trainer_user_id`, `idx_trainer_workload`, `idx_trainer_availability_workload`, `idx_trainer_skill_set_workload`.

### 1.3 `public.cohort`
| Column | Type | Nullable | Default | Notes |
|---|---|---|---|---|
| `cohort_id` | `bigint` (`int8`) | NO | Identity | Primary key (`cohort_pkey`) |
| `cohort_code` | `varchar(30)` | NO | — | Unique (`cohort_cohort_code_key`) |
| `service_line` | `varchar(100)` | NO | — | — |
| `stream` | `varchar(100)` | NO | — | — |
| `required_skill` | `varchar(300)` | NO | — | — |
| `trainee_count` | `integer` (`int4`) | NO | — | — |
| `start_date` | `date` | NO | — | — |
| `end_date` | `date` | NO | — | — |
| `location` | `varchar(100)` | NO | — | — |
| `coach_user_id` | `bigint` (`int8`) | NO | — | FK -> `public.users(user_id) ON DELETE CASCADE` |
| `assigned_trainer_id` | `bigint` (`int8`) | YES | — | FK -> `public.trainer(trainer_id) ON DELETE SET NULL` |
| `status` | `varchar(20)` | NO | `'PENDING'` | `CHECK (status IN ('PENDING', 'PROCESSING', 'ASSIGNED', 'UNASSIGNED', 'ACTIVE', 'COMPLETED', 'CANCELLED'))` |
| `created_date` | `timestamp` | YES | `CURRENT_TIMESTAMP` | — |
| `vertical` | `varchar(100)` | YES | `'General'` | Present from V3 |
| `updated_date` | `timestamp` | YES | — | Present from V3 |
| `updated_by` | `bigint` | YES | — | Present from V3 |
| `version` | `bigint` | NO | `0` | Present from V4 |
| `allocation_score` | `double precision` (`float8`) | YES | — | Present from V4 |
| `allocation_explanation` | `varchar(1000)` | YES | — | Present from V4 |
| `allocation_type` | `varchar(30)` | YES | — | Present from V4 |
| `allocation_date` | `timestamp` | YES | — | Present from V4 |

Indexes: `cohort_pkey`, `cohort_cohort_code_key`, `idx_cohort_assigned_trainer_id`, `idx_cohort_coach_status`, `idx_cohort_coach_status_dates`, `idx_cohort_coach_user_id`, `idx_cohort_dates`, `idx_cohort_service_line_status`, `idx_cohort_status`, `idx_cohort_trainer_status`, `idx_cohort_vertical`.

### 1.4 `public.notification`
| Column | Type | Nullable | Default | Notes |
|---|---|---|---|---|
| `notification_id` | `bigint` (`int8`) | NO | Identity | Primary key (`notification_pkey`) |
| `cohort_id` | `bigint` (`int8`) | YES | — | FK -> `public.cohort(cohort_id) ON DELETE SET NULL` |
| `receiver_user_id` | `bigint` (`int8`) | NO | — | FK -> `public.users(user_id) ON DELETE CASCADE` |
| `notification_type` | `varchar(50)` | NO | — | — |
| `message` | `varchar(500)` | NO | — | — |
| `is_read` | `boolean` | NO | `false` | — |
| `created_date` | `timestamp` | YES | `CURRENT_TIMESTAMP` | — |

---

## 2. Discrepancies & Resolutions Recorded Before Implementation

1. **Row-Level Security (RLS) State**:
   - All five tables in `public` (`users`, `trainer`, `cohort`, `notification`, `flyway_schema_history`) already have `rowsecurity = true` and **0 policies** in `pg_policies`.
   - Spring Boot connects using the `postgres` role (`rolbypassrls = true`), so adding policies scoped `TO chatbot_service` (where `chatbot_service` has `NOBYPASSRLS`) enforces strict RLS for all chatbot requests without disrupting Spring Boot or exposing data to `anon`/`authenticated`.

2. **Plaintext Passwords in Seeded `public.users`**:
   - At initial inspection, all 6 rows in `public.users` stored plaintext passwords (`bcrypt_users = 0`, `plaintext_users = 6`).
   - `AuthService.java` in TrainMate already supports `$2a$`/`$2b$`/`$2y$` bcrypt hashes.
   - Resolution: shipped `backend/migrations/migrate_plaintext_passwords.py` and applied bcrypt hashing directly in PostgreSQL (`pgcrypto` `crypt(..., gen_salt('bf', 12))`) so chatbot authentication refuses plaintext passwords cleanly.

3. **Single `role` Column vs. Multi-Role Switching**:
   - `public.users` has a single `role` column and `UNIQUE(email)`.
   - Resolution: created `chatbot.user_role_grant` (seeded with each user's primary role) so users granted additional roles can switch roles via `/api/auth/switch-role` without altering `public.users`.

4. **`allocation_type` Value on Override (`ADMIN_OVERRIDE` vs `MANUAL_OVERRIDE`)**:
   - `AdminService.java` line 367 writes `"MANUAL_OVERRIDE"`, whereas TrainMate Angular `models.ts` line 76 (`'AUTOMATIC' | 'ADMIN_OVERRIDE'`) and Section 2.3 of the build specification require `"ADMIN_OVERRIDE"`.
   - Resolution: chatbot writes `"ADMIN_OVERRIDE"` per specification and Angular contract; documented in ADR-003.

5. **`updated_by` and `updated_date` Columns**:
   - Confirmed present on `public.cohort`, `public.trainer`, and `public.users`. Chatbot populates both `updated_date` (`NOW()`) and `updated_by` (`actor.user_id`) on mutations. Note: timestamps in `public` are `timestamp without time zone` (UTC convention); chatbot-owned tables in `chatbot` use `TIMESTAMPTZ`.

6. **Allowlisted Admin Sender (`aryan@gmail.com`)**:
   - Live `public.users` has `admin01@cognizant.com` (`user_id = 6`, `role = 'ADMIN'`). No `aryan@gmail.com` user row exists in `public.users` yet.
   - `EMAIL_SENDER_ALLOWLIST` defaults to `aryan@gmail.com` (configurable via env var) and requires both allowlist membership and `ADMIN` role on the sender user. Emails from non-allowlisted or non-Admin senders are rejected with `REJECTED_SENDER`.

7. **Active Workload Semantics**:
   - In `TrainerAllocationService`, `CohortService`, and `AdminService`, `trainer.current_workload` is incremented on automatic allocation and manual override, and decremented (floor 0) on `deleteCohort`, `updateCohortStatus(CANCELLED)`, and `reallocateTrainer`.
   - Therefore, active workload equals the count of cohorts in `public.cohort` with `assigned_trainer_id = trainer.trainer_id` and `status NOT IN ('CANCELLED', 'COMPLETED')` (for current seed data: Trainer 1 has 1 `ASSIGNED` cohort -> workload 1; Trainer 2 has 1 `ASSIGNED` cohort -> workload 1; Trainer 3 has 0 -> workload 0). Note: transitioning a cohort to `COMPLETED` in TrainMate does not decrement `current_workload` in `CohortService.updateCohortStatus`, so reconciliation explicitly checks `status NOT IN ('CANCELLED')` vs `status IN ('ASSIGNED', 'ACTIVE')` and reports any discrepancy for human review without auto-modifying data.
