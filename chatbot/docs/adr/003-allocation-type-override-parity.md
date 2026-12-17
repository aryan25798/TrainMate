# ADR-003: Override `allocation_type` Parity (`ADMIN_OVERRIDE`)

- **Status**: Accepted
- **Date**: 2026-12-17

## Context
Code inspection revealed a mismatch in TrainMate:
- `AdminService.java` line 367 writes `allocation_type = "MANUAL_OVERRIDE"`.
- Angular `models.ts` line 76 defines `allocationType?: 'AUTOMATIC' | 'ADMIN_OVERRIDE'`.
- Section 2.3 of the chatbot build specification requires `ADMIN_OVERRIDE`.

## Decision
The chatbot writes `allocation_type = 'ADMIN_OVERRIDE'` during Admin trainer override, matching the specification and the Angular TypeScript model. Read queries treat `ADMIN_OVERRIDE` and historical `MANUAL_OVERRIDE` values uniformly when rendering allocation details.

## Consequences
- Full compliance with the chatbot specification and Angular frontend expectations without altering Spring Boot code.
