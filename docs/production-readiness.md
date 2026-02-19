# Production Readiness

## Scope completed in-repo

- Backend runtime wiring (`api/main.py`) with middleware, routers, service initialization, shutdown cleanup.
- Memory flow hardening:
  - deterministic IDs and dedup-aware store handling
  - cache key format `cortex:{namespace}:query:{project_scope}:{hash}`
  - cache invalidation helpers in vector service
  - conflict and summarization dispatch hooks
  - bulk rollback path with partial cleanup
- Auth lifecycle:
  - create/list/revoke API keys
  - structured key format `chtx_<key_id>_<secret>`
  - fast key lookup by `key_id` plus legacy fallback check
- Migration baseline:
  - Alembic scaffold and baseline revision
  - `usage_events` included
  - migration smoke script
- Production ops assets:
  - CI/release workflows
  - hardened prod compose
  - Caddy reverse proxy config
  - backup scripts
  - staging validation script

## Locked defaults used

- Compose-first production path (not Kubernetes-first).
- `DEV_MODE=false` and `AUTO_CREATE_SCHEMA=false` for production.
- API-wide standard error envelope.
- Query cache TTL 60 seconds and namespace/project cache scoping.
- LLM-dependent behavior remains optional when API keys are absent.

## External blockers (manual input still required)

1. Production secrets (DB, Neo4j, OpenAI/Anthropic, S3, registry credentials).
2. Domain and DNS ownership for TLS (`CADDY_DOMAIN`, certificate validation).
3. Final target environment access (VM/host/K8s) to run deploy commands.

## Pre-release command checklist

```bash
ruff check .
mypy api workers
pytest -q tests/unit
pytest -q tests/integration
python scripts/migration_smoke.py
```

## Staging qualification

```bash
./scripts/staging/validate.sh
```

Requires a valid `API_KEY` environment variable and reachable staging stack.

## Rollback strategy

- Application rollback: deploy previous image tag.
- Schema rollback: `alembic downgrade -1` (or pinned revision) after impact review.
- Data rollback: restore Postgres/Qdrant/Neo4j from most recent verified backup.

See `docs/runbooks/rollback.md` for detailed steps.
