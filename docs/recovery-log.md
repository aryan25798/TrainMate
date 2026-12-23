# Recovery Log — Records Affected by Earlier Chatbot Tests

Date recorded: `2026-12-23`  
Database queried: Supabase project `greldskajfizicwgijdw` (`TrainMate`)  
Policy: No direct SQL restores were performed. Restorable soft-deleted records must be restored through a confirmation card (`restore_trainer` / Admin Console Restore).

## Summary of Named Records

| Name | `public.users` row | `public.trainer` row | Status & History | Action Required |
| --- | --- | --- | --- | --- |
| **Aryan** | `user_id=9`, `aryan@example.com`, `role=TRAINER`, `active=true`, `deleted_at=NULL` | Missing (`trainer_id=5` permanently hard-deleted) | Hard-deleted on `2026-12-20 18:29:43Z` via `hitl_id=e6cfd7db-d720-4f2a-9933-2892dc801104` (old `delete_trainer` chat tool before soft-delete rule) | Cannot be restored via `deleted_at`; recreate trainer profile linked to `user_id=9` only if needed |
| **Nihar** | `user_id=8`, `nihar@cognizant.com`, `role=TRAINER`, `active=true`, `deleted_at=NULL` | Missing (`trainer_id=4` permanently hard-deleted) | Hard-deleted on `2026-12-20 18:32:49Z` via `hitl_id=f79778fd-c084-465d-a282-22652cf6c5e4` | Cannot be restored via `deleted_at`; recreate trainer profile linked to `user_id=8` only if needed |
| **Aman** | `user_id=10`, `aman@example.com`, `role=TRAINER`, `active=true`, `deleted_at=NULL` | `trainer_id=6`, `deleted_at=NULL`, `current_workload=0` | Soft-delete card `617a44f2-55d9-443f-a675-6e956f91c2c4` was `REJECTED` on `2026-12-21 04:52:05Z`. Active row intact. | None |
| **Ayush** | Missing from `public.users` | Missing (`trainer_id=8` soft-deleted then user delete ran) | `trainer_id=8` soft-deleted on `2026-12-21 04:54:37Z` (`hitl_id=cf987781-0c6c-4b4d-9762-4c0c0db35300`). Subsequent `delete_user` card `fd5bea7f-cb10-4ee2-8ba1-ee63efe6de4d` (`ayush@example.com`) remained stuck in `APPROVED` with `{"approved_by": 7}` (Failure 15 root cause). | Keep record of stuck `hitl_id`; recreate account only if requested |

## Additional Records Found in Audit Trail

| Name | `public.users` row | `public.trainer` row | Status & History | Action Required |
| --- | --- | --- | --- | --- |
| **Aditya** | `user_id=11`, `aditya@example.com`, `role=TRAINER`, `active=true`, `deleted_at=NULL` | `trainer_id=7`, `deleted_at=2026-12-22 17:50:00Z` | Soft-deleted via `hitl_id=a8cf6cba-3541-44eb-b8ad-c5698435e911` | Restorable via confirmation card (`restore_trainer` / Admin Console Restore) |
| **Ravi** | `user_id=13`, `ravi@example.com`, `role=TRAINER`, `active=true`, `deleted_at=NULL` | Missing (`trainer_id=9` permanently hard-deleted) | Hard-deleted on `2026-12-20 18:28:06Z` via `hitl_id=be84b778-fa5c-4611-9304-5ff7a1840730` | Cannot be restored via `deleted_at`; recreate trainer profile linked to `user_id=13` only if needed |

## Root Cause Notes

1. Prior to Migration `009`, `delete_trainer` in chat executed physical `DELETE FROM public.trainer`, removing rows for Aryan (`#5`), Nihar (`#4`), and Ravi (`#9`).
2. `delete_user` on `ayush@example.com` transitioned the HITL card to `APPROVED`, then hit an unhandled error during execution, leaving the card stuck in `APPROVED` / appearing `PENDING` with no reason code or Retry button (fixed in Phase 4).
