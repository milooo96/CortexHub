# API Reference

Base path: `/v1`

## Health
- `GET /health` - process liveness.
- `GET /ready` - dependency readiness (critical + degraded reporting).

## Auth
- `POST /auth/keys` - create API key.
- `GET /auth/keys` - list API keys (paginated).
- `DELETE /auth/keys/{key_id}` - revoke key.

## Agents
- `POST /agents`
- `GET /agents?limit=&cursor=&project_id=` (paginated)
- `PATCH /agents/{agent_id}`
- `DELETE /agents/{agent_id}`

## Projects
- `POST /projects`
- `GET /projects?limit=&cursor=` (paginated)
- `PATCH /projects/{project_id}`
- `DELETE /projects/{project_id}`

## Memory
- `POST /memory/store`
- `POST /memory/bulk-store`
- `POST /memory/query`
- `PATCH /memory/{memory_id}`
- `DELETE /memory/{memory_id}`

## Graph
- `POST /graph/update`
- `GET /graph/traverse`

## Summarize
- `POST /summarize`

## Audit
- `GET /audit-log`

## Usage
- `GET /usage?start=&end=&event_type=&limit=&cursor=` (paginated)

## Error Envelope
All failures return:

```json
{
  "error": {
    "code": "...",
    "message": "...",
    "details": {},
    "request_id": "..."
  }
}
```

## Idempotency
For write POST requests, send `Idempotency-Key` header. Replays return `X-Idempotent-Replay: true`.
