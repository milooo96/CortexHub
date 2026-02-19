# Decision Log

Track non-obvious defaults and implementation choices.

## 2026-02-19
- Pagination cursor format uses ISO timestamp for simplicity and inspectability.
- `Idempotency-Key` cache key includes namespace + method + path + body hash.
- `/v1/ready` marks Postgres and Qdrant as critical dependencies.
- Worker locks use Redis `SET NX EX` with TTLs:
  - conflict: 300s
  - summarize: 600s
  - decay: 3600s
- Legacy auth fallback disabled by default (`LEGACY_AUTH_ENABLED=false`).
- Secrets backend defaults to env (`SECRETS_BACKEND=env`).
