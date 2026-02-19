# Staging Checklist

Run after deploying candidate build:

1. `alembic upgrade head`
2. `curl $BASE_URL/v1/health`
3. `./scripts/staging/validate.sh`
4. Confirm Celery beat scheduled tasks are visible
5. Execute backup script and verify artifacts
6. Run rollback dry-run in a disposable environment
