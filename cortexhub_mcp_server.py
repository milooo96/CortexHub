#!/usr/bin/env python3
"""
CortexHub MCP Server

Exposes CortexHub brain operations as MCP tools consumable by Codex CLI
or any MCP-compatible client (VS Code, Claude Desktop, etc.).

Tools:
  brain_search      - semantic search over stored memories/documents
  brain_store       - store a new text memory
  brain_capture     - persist compact Q/A notes with sources
  brain_stats       - retrieve token / document counts
  brain_upload      - upload a file for ingestion
  brain_job_status  - poll an ingestion job

Configuration (environment variables):
  CORTEXHUB_API_URL   – default http://localhost:8000
  CORTEXHUB_API_KEY   – Bearer token (omit in DEV_MODE)
  CORTEXHUB_PROJECT_ID – default project_id for all tool calls
  CORTEXHUB_AGENT_ID  – default agent_id for store/upload

Usage:
  python cortexhub_mcp_server.py          # stdio transport (default)
  python cortexhub_mcp_server.py --port 5173  # SSE transport

Requires:
  pip install mcp requests
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import requests

logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
logger = logging.getLogger("cortexhub_mcp")

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

API_URL = os.environ.get("CORTEXHUB_API_URL", "http://localhost:8000").rstrip("/")
API_KEY = os.environ.get("CORTEXHUB_API_KEY", "")
DEFAULT_PROJECT_ID = os.environ.get("CORTEXHUB_PROJECT_ID", "")
DEFAULT_AGENT_ID = os.environ.get("CORTEXHUB_AGENT_ID", "codex")


def _headers() -> dict[str, str]:
    h = {"Content-Type": "application/json"}
    if API_KEY:
        h["Authorization"] = f"Bearer {API_KEY}"
    return h


def _get(path: str, params: Optional[dict] = None) -> Any:
    resp = requests.get(f"{API_URL}{path}", headers=_headers(), params=params, timeout=30)
    resp.raise_for_status()
    return resp.json()


def _post(path: str, body: dict) -> Any:
    resp = requests.post(f"{API_URL}{path}", headers=_headers(), json=body, timeout=60)
    resp.raise_for_status()
    return resp.json()


def _post_multipart(path: str, fields: dict, file_path: str) -> Any:
    headers = {}
    if API_KEY:
        headers["Authorization"] = f"Bearer {API_KEY}"
    with open(file_path, "rb") as fh:
        resp = requests.post(
            f"{API_URL}{path}",
            headers=headers,
            data=fields,
            files={"file": (Path(file_path).name, fh)},
            timeout=120,
        )
    resp.raise_for_status()
    return resp.json()


def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def _normalize_for_lexical(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", text.lower())).strip()


def _lexical_score(query: str, text: str) -> float:
    """Return [0..1] lexical overlap score with phrase-hit boost."""
    qn = _normalize_for_lexical(query)
    tn = _normalize_for_lexical(text)
    if not qn or not tn:
        return 0.0

    score = 0.0
    if len(qn) >= 20 and qn in tn:
        score = 1.0

    tokens = [t for t in qn.split(" ") if len(t) >= 4]
    if tokens:
        hit_count = sum(1 for tok in set(tokens) if tok in tn)
        coverage = hit_count / len(set(tokens))
        score = max(score, coverage)
        if coverage >= 0.8:
            score = max(score, min(1.0, coverage + 0.15))

    return min(score, 1.0)


# ---------------------------------------------------------------------------
# Tool implementations
# ---------------------------------------------------------------------------


def brain_search(
    query: str,
    project_id: Optional[str] = None,
    top_k: int = 8,
    max_tokens: int = 4000,
) -> str:
    """Search CortexHub memories and return relevant context."""
    requested_top_k = max(1, min(top_k, 50))
    fetch_top_k = requested_top_k
    # For long/specific prompts, fetch a wider candidate set and rerank
    # locally with lexical overlap. This reduces misses on exact phrasing.
    if len(query) >= 80 or '"' in query or "'" in query:
        fetch_top_k = max(fetch_top_k, 50)

    body: dict[str, Any] = {
        "query": query,
        "agent_id": DEFAULT_AGENT_ID or "codex",
        "top_k": min(fetch_top_k, 50),
        "max_tokens": max_tokens,
        "summarize": False,
    }
    pid = project_id or DEFAULT_PROJECT_ID
    if pid:
        body["project_id"] = pid

    try:
        result = _post("/v1/memory/query", body)
        chunks = result.get("results", [])
        if not chunks:
            return "No relevant memories found."

        reranked: list[dict[str, Any]] = []
        for chunk in chunks:
            base = float(chunk.get("composite_score", chunk.get("score", 0.0) or 0.0))
            lexical = _lexical_score(query, chunk.get("text", ""))
            # Keep backend ranking as primary, lexical as secondary disambiguator.
            final = base + (0.25 * lexical)
            c = dict(chunk)
            c["_score_final"] = final
            c["_score_lexical"] = lexical
            reranked.append(c)

        reranked.sort(
            key=lambda c: (float(c["_score_final"]), float(c.get("composite_score", 0.0))),
            reverse=True,
        )
        top_chunks = reranked[:requested_top_k]

        lines = [f"[CortexHub: {len(top_chunks)} results]\n"]
        for i, chunk in enumerate(top_chunks, 1):
            score = chunk.get("_score_final", chunk.get("composite_score", chunk.get("score", 0)))
            text = chunk.get("text", "")
            metadata = chunk.get("metadata", {}) or {}
            source = metadata.get("source", "")
            page_number = metadata.get("page_number")
            lexical = float(chunk.get("_score_lexical", 0.0))
            evidence = "semantic"
            if lexical >= 0.95:
                evidence = "exact_phrase"
            elif lexical >= 0.65:
                evidence = "strong_lexical"
            lines.append(
                f"--- Result {i} (score={score:.3f}"
                + (f", source={source}" if source else "")
                + (f", page={page_number}" if page_number else "")
                + f", evidence={evidence}"
                + f") ---\n{text}\n"
            )
        return "\n".join(lines)
    except Exception as exc:
        return f"brain_search error: {exc}"


def brain_store(
    text: str,
    project_id: Optional[str] = None,
    agent_id: Optional[str] = None,
    memory_type: str = "short_term",
    tags: Optional[list[str]] = None,
    metadata: Optional[dict[str, Any]] = None,
    source_url: Optional[str] = None,
    source_title: Optional[str] = None,
) -> str:
    """Store text as a memory in CortexHub."""
    pid = project_id or DEFAULT_PROJECT_ID
    aid = agent_id or DEFAULT_AGENT_ID or "codex"

    if not pid:
        return "brain_store error: project_id is required. Set CORTEXHUB_PROJECT_ID or pass project_id."

    merged_metadata: dict[str, Any] = dict(metadata or {})
    if source_url:
        merged_metadata["source_url"] = source_url
    if source_title:
        merged_metadata["source_title"] = source_title

    body: dict[str, Any] = {
        "text": text,
        "agent_id": aid,
        "project_id": pid,
        "memory_type": memory_type,
        "importance": 0.6,
        "tags": tags or ["codex"],
        "metadata": merged_metadata,
    }
    try:
        result = _post("/v1/memory/store", body)
        return json.dumps(
            {
                "memory_id": result.get("memory_id"),
                "status": result.get("status"),
            }
        )
    except Exception as exc:
        return f"brain_store error: {exc}"


def brain_capture(
    question: str,
    answer: str,
    sources: Optional[list[str]] = None,
    project_id: Optional[str] = None,
    agent_id: Optional[str] = None,
    tags: Optional[list[str]] = None,
    memory_type: str = "long_term",
) -> str:
    """Persist a compact Q/A research note into CortexHub."""
    srcs = [s.strip() for s in (sources or []) if isinstance(s, str) and s.strip()]
    payload_text = (
        f"Question: {question.strip()}\n"
        f"Answer: {answer.strip()}\n"
        f"Captured At (UTC): {_now_iso()}\n"
        f"Sources: {', '.join(srcs) if srcs else 'none'}"
    )
    metadata = {
        "origin": "codex_research_capture",
        "captured_at": _now_iso(),
        "sources": srcs,
    }
    merged_tags = list(dict.fromkeys((tags or []) + ["codex", "research_capture"]))
    return brain_store(
        text=payload_text,
        project_id=project_id,
        agent_id=agent_id,
        memory_type=memory_type,
        tags=merged_tags,
        metadata=metadata,
    )


def brain_stats(project_id: Optional[str] = None) -> str:
    """Retrieve token and document counts for the namespace (or a project)."""
    params: dict[str, str] = {}
    pid = project_id or DEFAULT_PROJECT_ID
    if pid:
        params["project_id"] = pid
    try:
        result = _get("/v1/brain/stats", params=params or None)
        return json.dumps(result, indent=2)
    except Exception as exc:
        return f"brain_stats error: {exc}"


def brain_upload(
    file_path: str,
    project_id: Optional[str] = None,
    agent_id: Optional[str] = None,
    ocr_languages: Optional[str] = None,
) -> str:
    """Upload a file for ingestion into CortexHub."""
    pid = project_id or DEFAULT_PROJECT_ID
    aid = agent_id or DEFAULT_AGENT_ID or "codex"

    if not Path(file_path).exists():
        return f"brain_upload error: file not found: {file_path}"

    fields: dict[str, str] = {}
    if pid:
        fields["project_id"] = pid
    if aid:
        fields["agent_id"] = aid
    if ocr_languages:
        fields["ocr_languages"] = ocr_languages

    try:
        result = _post_multipart("/v1/brain/upload", fields, file_path)
        return json.dumps(
            {
                "document_id": result.get("document_id"),
                "job_id": result.get("job_id"),
                "filename": result.get("filename"),
                "size_bytes": result.get("size_bytes"),
                "status": result.get("status"),
            }
        )
    except Exception as exc:
        return f"brain_upload error: {exc}"


def brain_job_status(job_id: str) -> str:
    """Poll the status of an ingestion job."""
    try:
        result = _get(f"/v1/brain/jobs/{job_id}")
        return json.dumps(result, indent=2, default=str)
    except Exception as exc:
        return f"brain_job_status error: {exc}"


# ---------------------------------------------------------------------------
# MCP server wiring
# ---------------------------------------------------------------------------

TOOLS = [
    {
        "name": "brain_search",
        "description": (
            "Semantic search over CortexHub stored memories and documents. "
            "Returns relevant text chunks with similarity scores. "
            "Use this before answering questions to retrieve relevant context from the user's brain."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "The search query"},
                "project_id": {
                    "type": "string",
                    "description": "Optional project filter (defaults to CORTEXHUB_PROJECT_ID)",
                },
                "top_k": {
                    "type": "integer",
                    "description": "Number of results to return (1-50, default 8)",
                    "default": 8,
                },
                "max_tokens": {
                    "type": "integer",
                    "description": "Maximum total tokens across all results (default 4000)",
                    "default": 4000,
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "brain_store",
        "description": (
            "Store a piece of text as a memory in CortexHub. "
            "Use this to persist important information, decisions, or context for future retrieval."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Text to store"},
                "project_id": {"type": "string", "description": "Project ID"},
                "agent_id": {"type": "string", "description": "Agent ID"},
                "memory_type": {
                    "type": "string",
                    "enum": ["short_term", "mid_term", "long_term", "episodic", "semantic"],
                    "default": "short_term",
                },
                "tags": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional tags",
                },
                "metadata": {
                    "type": "object",
                    "description": "Optional metadata object to store with the memory",
                },
                "source_url": {
                    "type": "string",
                    "description": "Optional source URL for provenance",
                },
                "source_title": {
                    "type": "string",
                    "description": "Optional source title for provenance",
                },
            },
            "required": ["text"],
        },
    },
    {
        "name": "brain_capture",
        "description": (
            "Capture a concise Q/A note (including optional sources) into CortexHub. "
            "Use this after web/local fallback research so findings persist in memory."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "question": {"type": "string", "description": "Question being answered"},
                "answer": {"type": "string", "description": "Concise final answer"},
                "sources": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional list of source URLs or citations",
                },
                "project_id": {"type": "string"},
                "agent_id": {"type": "string"},
                "tags": {"type": "array", "items": {"type": "string"}},
                "memory_type": {
                    "type": "string",
                    "enum": ["short_term", "mid_term", "long_term", "episodic", "semantic"],
                    "default": "long_term",
                },
            },
            "required": ["question", "answer"],
        },
    },
    {
        "name": "brain_stats",
        "description": (
            "Get storage statistics for the CortexHub brain: total documents, chunks, "
            "and exact token counts. Shows whether the 1M-token target has been reached."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {
                    "type": "string",
                    "description": "Optional project filter",
                },
            },
        },
    },
    {
        "name": "brain_upload",
        "description": (
            "Upload a local file (TXT, Markdown, PDF, code) for ingestion into CortexHub. "
            "Returns a document_id and job_id. Use brain_job_status to track progress."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "file_path": {
                    "type": "string",
                    "description": "Absolute or relative path to the file to upload",
                },
                "project_id": {"type": "string"},
                "agent_id": {"type": "string"},
                "ocr_languages": {
                    "type": "string",
                    "description": "Tesseract language codes e.g. 'eng+fra'",
                },
            },
            "required": ["file_path"],
        },
    },
    {
        "name": "brain_job_status",
        "description": "Poll the status and progress of an ingestion job.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "job_id": {"type": "string", "description": "Job ID returned by brain_upload"},
            },
            "required": ["job_id"],
        },
    },
]

TOOL_FN_MAP = {
    "brain_search": brain_search,
    "brain_store": brain_store,
    "brain_capture": brain_capture,
    "brain_stats": brain_stats,
    "brain_upload": brain_upload,
    "brain_job_status": brain_job_status,
}


def _call_tool(name: str, arguments: dict) -> str:
    fn = TOOL_FN_MAP.get(name)
    if fn is None:
        return f"Unknown tool: {name}"
    try:
        return fn(**arguments)
    except TypeError as exc:
        return f"Tool argument error: {exc}"


# ---------------------------------------------------------------------------
# stdio JSON-RPC transport
# ---------------------------------------------------------------------------


def _stdio_loop() -> None:
    """Simple line-based JSON-RPC 2.0 loop over stdin/stdout."""
    import sys

    for raw_line in sys.stdin:
        raw_line = raw_line.strip()
        if not raw_line:
            continue
        try:
            req = json.loads(raw_line)
        except json.JSONDecodeError:
            continue

        req_id = req.get("id")
        method = req.get("method", "")
        params = req.get("params", {})

        response: dict[str, Any] = {"jsonrpc": "2.0", "id": req_id}

        if method == "initialize":
            response["result"] = {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "cortexhub", "version": "0.1.2"},
            }
        elif method == "tools/list":
            response["result"] = {"tools": TOOLS}
        elif method == "tools/call":
            tool_name = params.get("name", "")
            arguments = params.get("arguments", {})
            content = _call_tool(tool_name, arguments)
            response["result"] = {
                "content": [{"type": "text", "text": content}],
                "isError": content.startswith(f"{tool_name} error:"),
            }
        elif method == "notifications/initialized":
            continue  # no response needed for notifications
        else:
            response["error"] = {"code": -32601, "message": f"Method not found: {method}"}

        sys.stdout.write(json.dumps(response) + "\n")
        sys.stdout.flush()


def main() -> None:
    parser = argparse.ArgumentParser(description="CortexHub MCP Server")
    parser.add_argument(
        "--transport",
        choices=["stdio", "sse"],
        default="stdio",
        help="Transport type (default: stdio)",
    )
    parser.add_argument("--port", type=int, default=5173, help="Port for SSE transport")
    args = parser.parse_args()

    if args.transport == "sse":
        try:
            import mcp.server.sse  # noqa: F401

            print("SSE transport not yet wired - use stdio transport.", file=sys.stderr)
            sys.exit(1)
        except ImportError:
            print("mcp package not installed. Use: pip install mcp", file=sys.stderr)
            sys.exit(1)
    else:
        _stdio_loop()


if __name__ == "__main__":
    main()


