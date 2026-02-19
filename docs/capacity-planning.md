# Capacity Planning

## Inputs
- Namespaces: <fill>
- Active agents: <fill>
- Store QPS: <fill>
- Query QPS: <fill>

## Targets
- p95 latency under expected peak.
- CPU < 70% sustained on API and worker pools.
- Queue lag < 30s for summarization/conflict tasks.

## Scaling Policy
- API: scale by CPU and p95 latency.
- Worker: scale by queue depth.
- Redis/Postgres: vertical first, then topology changes.
