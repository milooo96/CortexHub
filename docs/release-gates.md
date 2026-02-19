# Release Gates

This document defines pass/fail gates for each hardening phase.

## Phase 0 Gate
- `docs/release-gates.md` and `docs/decision-log.md` exist.
- Scope and defaults are recorded.

## Phase 1 Gate (Testing)
- `pytest tests/ -v --tb=short` passes in CI.
- No unexpected skips.
- Contract + migration suites pass.
- OpenAPI snapshot check passes.

## Phase 2 Gate (SDK + DX)
- `sdk/python` tests pass.
- Examples run against a local stack.
- Smoke script succeeds.

## Phase 3 Gate (Reliability)
- Worker lock tests pass.
- Restore scripts complete + verify endpoint checks pass.
- `/v1/health` vs `/v1/ready` behavior validated.

## Phase 4 Gate (API Completeness)
- `GET /v1/usage` is live and tested.
- Pagination envelope used across list endpoints.
- Idempotent replay semantics tested.

## Phase 5 Gate (Security + Architecture)
- Alembic `20260219_0002` migration passes upgrade/downgrade tests.
- Legacy auth path controlled by `LEGACY_AUTH_ENABLED` and default is false.
- Secrets backend abstraction documented.

## Final GA Gate
- Lint/type/test suite all green.
- Backup and restore drill successful.
- E2E/contract/migration suites green.
- Remaining external blockers tracked in `docs/production-readiness.md`.
