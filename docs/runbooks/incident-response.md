# Incident Response Runbook

## 1) Triage

- Confirm blast radius: which endpoints/namespaces are impacted.
- Check `/v1/health` and service container health.
- Inspect latest API and worker logs for request IDs and exceptions.

## 2) Stabilize

- Revoke compromised keys immediately.
- Scale worker replicas down if task storm is causing outage.
- Apply temporary traffic controls (edge rate limiting, maintenance mode).

## 3) Diagnose

- Validate DB connectivity and migration revision (`alembic current`).
- Check Redis saturation and queue depth.
- Check Qdrant/Neo4j availability and latency.

## 4) Recover

- Roll forward with hotfix image if clear root cause exists.
- Otherwise roll back to last known-good image/revision.
- Re-run staging validation checklist against production read-only probes.

## 5) Post-incident

- Capture timeline and root cause.
- Add regression test before closing incident.
- Rotate affected credentials.
