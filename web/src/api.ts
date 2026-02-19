/**
 * CortexHub API client for the Brain Console SPA.
 * All requests go through the Vite dev proxy (/v1 → localhost:8000).
 */

const BASE = "/v1";

function headers(apiKey?: string): HeadersInit {
  const h: Record<string, string> = { "Content-Type": "application/json" };
  if (apiKey) h["Authorization"] = `Bearer ${apiKey}`;
  return h;
}

async function get<T>(path: string, apiKey?: string): Promise<T> {
  const resp = await fetch(`${BASE}${path}`, { headers: headers(apiKey) });
  if (!resp.ok) {
    const body = await resp.json().catch(() => ({}));
    throw new Error(body?.error?.message ?? `HTTP ${resp.status}`);
  }
  return resp.json();
}

async function post<T>(path: string, body: unknown, apiKey?: string): Promise<T> {
  const resp = await fetch(`${BASE}${path}`, {
    method: "POST",
    headers: headers(apiKey),
    body: JSON.stringify(body),
  });
  if (!resp.ok) {
    const b = await resp.json().catch(() => ({}));
    throw new Error(b?.error?.message ?? `HTTP ${resp.status}`);
  }
  return resp.json();
}

async function del<T>(path: string, apiKey?: string): Promise<T> {
  const resp = await fetch(`${BASE}${path}`, {
    method: "DELETE",
    headers: headers(apiKey),
  });
  if (!resp.ok) {
    const b = await resp.json().catch(() => ({}));
    throw new Error(b?.error?.message ?? `HTTP ${resp.status}`);
  }
  return resp.json();
}

// ---- Types ----

export interface BrainStats {
  namespace_id: string;
  project_id?: string;
  total_documents: number;
  total_chunks: number;
  total_tokens_exact: number;
  total_bytes: number;
  source_breakdown: { text: number; pdf_text: number; pdf_ocr: number };
  meets_million_target: boolean;
}

export interface Document {
  document_id: string;
  namespace_id: string;
  project_id?: string;
  filename: string;
  mime_type: string;
  size_bytes: number;
  sha256: string;
  status: string;
  total_chunks: number;
  total_tokens: number;
  ocr_used: boolean;
  ocr_languages?: string;
  error_message?: string;
  created_at: string;
  updated_at: string;
}

export interface DocumentListResponse {
  documents: Document[];
  total: number;
  offset: number;
  limit: number;
}

export interface IngestionJob {
  job_id: string;
  document_id: string;
  namespace_id: string;
  status: string;
  progress_percent: number;
  processed_pages: number;
  total_pages: number;
  processed_chunks: number;
  total_chunks: number;
  processed_tokens: number;
  started_at?: string;
  finished_at?: string;
  error_message?: string;
  created_at: string;
}

export interface UploadResponse {
  document_id: string;
  job_id: string;
  filename: string;
  size_bytes: number;
  status: string;
}

export interface ProofReport {
  generated_at: string;
  namespace_id: string;
  project_id?: string;
  total_tokens_exact: number;
  document_count: number;
  chunk_count: number;
  byte_count: number;
  top_documents: { document_id: string; filename: string; token_count: number; chunk_count: number }[];
  meets_target: boolean;
  target_tokens: number;
  report_hash_sha256: string;
}

export interface QueryResult {
  memory_id: string;
  text: string;
  score: number;
  memory_type: string;
  importance: number;
  decay_score: number;
  created_at: string;
  tags: string[];
}

export interface QueryResponse {
  results: QueryResult[];
  summary?: string;
  total_tokens: number;
}

// ---- API methods ----

export const api = {
  stats: (projectId?: string, apiKey?: string) => {
    const qs = projectId ? `?project_id=${encodeURIComponent(projectId)}` : "";
    return get<BrainStats>(`/brain/stats${qs}`, apiKey);
  },

  listDocuments: (params: { project_id?: string; status?: string; offset?: number; limit?: number }, apiKey?: string) => {
    const qs = new URLSearchParams();
    if (params.project_id) qs.set("project_id", params.project_id);
    if (params.status) qs.set("status", params.status);
    if (params.offset !== undefined) qs.set("offset", String(params.offset));
    if (params.limit !== undefined) qs.set("limit", String(params.limit));
    return get<DocumentListResponse>(`/brain/documents?${qs}`, apiKey);
  },

  deleteDocument: (documentId: string, apiKey?: string) =>
    del<{ status: string; document_id: string }>(`/brain/documents/${documentId}`, apiKey),

  getJob: (jobId: string, apiKey?: string) =>
    get<IngestionJob>(`/brain/jobs/${jobId}`, apiKey),

  generateProof: (body: { project_id?: string; target_tokens?: number }, apiKey?: string) =>
    post<ProofReport>("/brain/proof/generate", body, apiKey),

  query: (body: { query: string; agent_id: string; project_id?: string; top_k?: number; max_tokens?: number; summarize?: boolean }, apiKey?: string) =>
    post<QueryResponse>("/memory/query", body, apiKey),

  upload: async (file: File, fields: { project_id?: string; agent_id?: string; ocr_languages?: string }, apiKey?: string): Promise<UploadResponse> => {
    const form = new FormData();
    form.append("file", file);
    if (fields.project_id) form.append("project_id", fields.project_id);
    if (fields.agent_id) form.append("agent_id", fields.agent_id);
    if (fields.ocr_languages) form.append("ocr_languages", fields.ocr_languages);

    const hdrs: Record<string, string> = {};
    if (apiKey) hdrs["Authorization"] = `Bearer ${apiKey}`;

    const resp = await fetch(`${BASE}/brain/upload`, {
      method: "POST",
      headers: hdrs,
      body: form,
    });
    if (!resp.ok) {
      const b = await resp.json().catch(() => ({}));
      throw new Error(b?.error?.message ?? `HTTP ${resp.status}`);
    }
    return resp.json();
  },
};
