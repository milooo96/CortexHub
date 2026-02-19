# Changelog

All notable changes to this project will be documented in this file.

## [0.1.2] - 2026-02-19

### Added
- MCP tool `brain_capture` to persist compact question/answer notes with sources after fallback research.
- CortexHub-priority Codex bootstrap prompt at `docs/codex_cortexhub_priority_prompt.md`.

### Changed
- Version surfaces were bumped to `0.1.2` across backend, SDK, MCP server, launcher probe metadata, web package metadata, and compose defaults.
- Brain ingestion worker concurrency is now driven by `INGESTION_CONCURRENCY` and defaults to `1` for deterministic sequential document processing.
- MCP `brain_search` now widens candidate fetch for long/specific prompts and applies lexical overlap reranking to reduce exact-phrase misses.
- `POST /v1/memory/query` now applies an internal lexical fallback scan when semantic hits are missing or weak for long/specific prompts, then merges and re-ranks results.
- Codex launcher now enables web search by default and injects the CortexHub-priority bootstrap prompt.
- `brain_store` now accepts optional `metadata`, `source_url`, and `source_title` fields for provenance-aware memory writes.

### Fixed
- `/v1/brain/jobs/{job_id}` now reports live page-by-page ingestion progress; `total_pages` is populated early so long PDF OCR jobs no longer appear stuck at `0%`.
- Windows launcher now injects the Codex binary directory into `PATH` for spawned sessions so `codex mcp list` works in that shell.
- MCP `brain_search` output now labels evidence strength (`exact_phrase`, `strong_lexical`, `semantic`) and surfaces source/page metadata when present.

## [0.1.1] - 2026-02-19

### Changed
- Vector query plumbing now supports both `AsyncQdrantClient.query_points()` and legacy `search()` response shapes.
- Validation coverage expanded with dedicated unit tests for `/v1/brain/*`, ingestion failure path handling, Celery task registration, and Qdrant query compatibility paths.

### Fixed
- Docker runtime now ensures writable upload/cache directories for non-root app processes through an entrypoint ownership handoff.
- Celery worker now explicitly registers `workers.tasks.document_ingest.run_document_ingest`.
- OpenAPI contract snapshot now includes `/v1/brain/*` routes.
- Brain Console build failures from unused TypeScript symbols were resolved.
- Runtime memory query failure on newer qdrant-client versions (`AsyncQdrantClient.search` missing) was fixed.

## [0.1.0] - 2026-02-19

### Added
- FastAPI `/v1` entrypoint with routers for health, memory, graph, summarize, auth, agents, projects, and audit.
- Structured key auth lifecycle endpoints: create/list/revoke API keys.
- Redis-backed query cache invalidation helpers and namespace/project cache key scoping.
- Alembic migration stack with baseline schema and `usage_events` table.
- Global error envelope handlers for HTTP, validation, and unexpected errors.
- Production operations artifacts:
  - `.github/workflows/ci.yml`
  - `.github/workflows/release.yml`
  - `docker-compose.prod.yml`
  - `ops/Caddyfile`
  - backup and staging validation scripts.
- Extended unit/integration test coverage for cache behavior, auth key format, CRUD and audit/summarize flows.

### Changed
- Startup DB bootstrap now controlled by `AUTO_CREATE_SCHEMA` (default false in config).
- Memory flow now invalidates query cache via vector-store service and updates project-scoped cache keys.
- Summarization worker now handles vector-store store return contract correctly and closes resources in `finally`.
- Graph router signatures aligned to graph-store contracts.

### Fixed
- `api.models` package exports for router imports.
- Health check Neo4j validation now uses graph-store ping.
- Bulk-store rollback avoids deleting pre-existing duplicate memories.
