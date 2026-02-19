# Self-Hosting Security Checklist

## Baseline controls

- Set `DEV_MODE=false` in production.
- Set `AUTO_CREATE_SCHEMA=false` and run migrations explicitly.
- Use strong secrets for Postgres, Neo4j, Redis, and API keys.
- Do not expose internal services directly to the internet.
- Terminate TLS at Caddy and enforce HTTPS-only.

## Network policy

- Expose only ports 80/443 publicly.
- Restrict Postgres (5432), Redis (6379), Neo4j (7687/7474), Qdrant (6333) to private network.
- Use host firewall allowlists for operator access.

## API key hygiene

- Rotate keys on schedule and immediately after incident.
- Use per-namespace keys and least-privilege scopes.
- Revoke compromised keys via `DELETE /v1/auth/keys/{key_id}`.
- Monitor `last_used` timestamps for stale keys.

## Secrets management

- Store production secrets in a secret manager, not in git.
- Inject secrets at deploy time via environment variables.
- Avoid logging secret values in app and CI outputs.

## Image and dependency security

- CI runs Trivy scans and fails on critical/high findings.
- Pin dependency minimum versions in `pyproject.toml` and patch regularly.
- Rebuild images after dependency updates.

## Backups and disaster recovery

- Run `scripts/backup/backup_all.sh` on schedule.
- Verify restore quarterly from backups.
- Keep backups in encrypted object storage with access controls.

## Observability and incident detection

- Use structured JSON logs and centralize retention.
- Alert on:
  - elevated 5xx rates
  - repeated 401/429 spikes
  - Celery queue build-up
  - health endpoint degradation

## Hardening follow-ups

- Add SSO/OIDC for operator interfaces.
- Add WAF or edge rate limiting rules.
- Add dedicated `/metrics` auth or network isolation.
