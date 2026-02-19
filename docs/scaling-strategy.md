# Scaling Strategy

## API
- Horizontal scale behind reverse proxy.
- Use readiness probes to gate traffic.

## Workers
- Scale Celery workers based on queue depth and processing latency.
- Keep beat singleton.

## Data Stores
- PostgreSQL: connection pooling + read replicas for analytics.
- Redis: persistence enabled; sentinel/cluster for HA if needed.
- Qdrant: move to clustered mode for larger datasets.
- Neo4j: evaluate enterprise clustering for HA workloads.
