# CortexHub

Open-source shared memory backend for autonomous AI agents.
Current release: `0.1.2`.

## What is included

- FastAPI backend with `/v1` API surface
- PostgreSQL metadata store (namespaces, keys, agents, projects, audit, usage)
- Qdrant vector storage + Neo4j graph storage adapters
- Redis-backed query cache and per-namespace rate limiting
- Celery workers for conflict scan, summarization, and decay updates
- Brain ingestion pipeline for document upload, async processing, stats, and proof reports
- Alembic migrations and production-ready Docker Compose stack

## Quickstart (local)

1. Copy environment file:

```bash
cp .env.example .env
```

2. Start the stack:

```bash
docker compose up --build
```

3. Create an API key (DEV_MODE=false only):

```bash
curl -X POST http://localhost:8000/v1/auth/keys \
  -H "Content-Type: application/json" \
  -d '{"name":"local","namespace_id":"dev-namespace"}'
```

4. Health check:

```bash
curl http://localhost:8000/v1/health
```

## Production bootstrap

```bash
docker compose -f docker-compose.prod.yml up -d --build
```

- API runs behind Caddy (`ops/Caddyfile`)
- Startup runs `alembic upgrade head`
- Containers run as UID 1000 with restart policies and resource limits

## API highlights

- `POST /v1/memory/store`
- `POST /v1/memory/query`
- `POST /v1/memory/bulk-store`
- `POST /v1/brain/upload`
- `GET /v1/brain/jobs/{job_id}`
- `GET /v1/brain/documents`
- `GET /v1/brain/documents/{document_id}`
- `DELETE /v1/brain/documents/{document_id}`
- `GET /v1/brain/stats`
- `POST /v1/brain/proof/generate`
- `POST /v1/graph/update`
- `GET /v1/graph/traverse`
- `POST /v1/summarize`
- `POST /v1/auth/keys`, `GET /v1/auth/keys`, `DELETE /v1/auth/keys/{key_id}`
- `GET /v1/agents`, `POST /v1/agents`, `PATCH /v1/agents/{agent_id}`
- `GET /v1/projects`, `POST /v1/projects`, `PATCH /v1/projects/{project_id}`
- `GET /v1/audit-log`

## Testing

```bash
python -m pytest -q tests/unit
python -m pytest -q tests/contract
python -m pytest -q tests/integration
```

See `docs/testing.md` for coverage strategy.

## Brain Pipeline Verification

Run a local smoke flow after `docker compose up --build`:

```bash
curl http://localhost:8000/v1/health

curl -X POST http://localhost:8000/v1/brain/upload \
  -F "file=@./README.md"

# poll returned job_id
curl http://localhost:8000/v1/brain/jobs/<job_id>

curl http://localhost:8000/v1/brain/stats

curl -X POST http://localhost:8000/v1/brain/proof/generate \
  -H "Content-Type: application/json" \
  -d '{"target_tokens":1000}'
```

MCP stdio smoke:

```bash
printf '%s\n' \
'{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}' \
'{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}' \
'{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"brain_stats","arguments":{}}}' \
| python cortexhub_mcp_server.py --transport stdio
```

## Ingestion Behavior (v0.1.2)

- Document ingestion runs sequentially by default (`INGESTION_CONCURRENCY=1`) so heavy OCR jobs process one after another.
- `GET /v1/brain/jobs/{job_id}` now updates progress live during PDF processing (`total_pages`, `processed_pages`, `progress_percent`).
- You can increase parallelism by raising `INGESTION_CONCURRENCY`, but OCR-heavy PDFs typically perform better with `1`.

## Retrieval Notes

- MCP `brain_search` combines semantic ranking with lexical overlap reranking for long/specific prompts.
- API `POST /v1/memory/query` now performs lexical fallback retrieval automatically when semantic-only matches are weak for long/specific questions.
- MCP search output now includes `evidence=` labels (`exact_phrase`, `strong_lexical`, `semantic`) and prints source/page metadata when available.
- For exact wording checks (for example instrument names), include the key phrase in the query and request a higher `top_k`.

## Codex Priority Mode

- Launcher now starts Codex with web search enabled by default and injects a CortexHub-first bootstrap prompt from `docs/codex_cortexhub_priority_prompt.md`.
- Retrieval order in this mode:
  - CortexHub (`brain_search`) first
  - web fallback second
  - local context last
- When fallback is used, persist findings with `brain_capture` so future sessions can retrieve them from CortexHub.

Example launch:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\launch_cortexhub_codex.ps1 `
  -ApiUrl "http://localhost:8000" `
  -ApiKey "<your_api_key>" `
  -ProjectId "<your_project_id>" `
  -AgentId "<your_agent_id>" `
  -SkipBuild
```

## Operations docs

- `docs/production-readiness.md`
- `docs/self-hosting-security.md`
- `docs/runbooks/incident-response.md`
- `docs/runbooks/rollback.md`

## License

Apache-2.0 (`LICENSE`)
