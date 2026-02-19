# Rollback Runbook

## Application rollback

1. Identify previous stable image tag.
2. Update deployment to previous tag.
3. Restart API + workers.
4. Validate `/v1/health` and smoke endpoints.

## Schema rollback

1. Confirm target revision:

```bash
alembic history
alembic current
```

2. Roll back one revision (or explicit revision):

```bash
alembic downgrade -1
# or
alembic downgrade <revision>
```

3. Re-run smoke checks.

## Data restore rollback

1. Restore Postgres from latest verified dump.
2. Restore Qdrant snapshots.
3. Restore Neo4j dump.
4. Restart services and run consistency checks.

## Validation after rollback

- `curl /v1/health`
- Auth key validation
- Memory store/query smoke
- Celery worker ping
