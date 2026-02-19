# Testing Strategy

## Layers

- Unit (`tests/unit`): isolate service/middleware/router helpers with fakes/mocks.
- Integration (`tests/integration`): API flows with dependency overrides and sqlite-backed metadata.
- Worker registration tests: verify Celery tasks are registered (skipped when Celery is unavailable).

## Required pre-merge checks

```bash
ruff check .
mypy api workers
pytest -q tests/unit --cov=api/services --cov-fail-under=80
pytest -q tests/integration
```

## Migration checks

```bash
python scripts/migration_smoke.py
```

## Optional suites

- Full docker-compose integration with live Postgres/Redis/Qdrant/Neo4j.
- Load test scripts under `tests/load` (to be expanded).

## Current test notes

- Some tests are conditionally skipped when optional runtime dependencies
  (`fastapi`, `aiosqlite`, `celery`) are not installed.
- CI installs full project dependencies and executes all non-skipped suites.
