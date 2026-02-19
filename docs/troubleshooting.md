# Troubleshooting

## 401 Unauthorized
- Verify header format: `Authorization: Bearer <api_key>`.
- Check if key is revoked or expired.
- Confirm namespace routing and `DEV_MODE` value.

## 429 Rate Limited
- Inspect `X-RateLimit-*` response headers.
- Increase `RATE_LIMIT_BURST`/`RATE_LIMIT_RPS` if expected traffic is higher.

## 422 Validation Error
- Inspect `error.details.errors` for field-level failures.
- Confirm memory text <= 32KB and required fields are present.

## Dependency health
- `GET /v1/health` for liveness.
- `GET /v1/ready` for dependency readiness and critical/degraded state.

## Migration mismatch
- Run `alembic current` and `alembic history`.
- Run `python scripts/migration_smoke.py`.
- Avoid `AUTO_CREATE_SCHEMA=true` in production.
