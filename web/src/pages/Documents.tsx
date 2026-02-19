import { useEffect, useState } from "react";
import { api, DocumentListResponse } from "../api";
import { useSettings } from "../context/SettingsContext";

const PAGE = 20;

function fmtBytes(b: number) {
  if (b >= 1e6) return `${(b / 1e6).toFixed(1)} MB`;
  if (b >= 1e3) return `${(b / 1e3).toFixed(0)} KB`;
  return `${b} B`;
}

export default function Documents() {
  const { apiKey, projectId } = useSettings();
  const [data, setData] = useState<DocumentListResponse | null>(null);
  const [offset, setOffset] = useState(0);
  const [statusFilter, setStatusFilter] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [deleting, setDeleting] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const resp = await api.listDocuments(
        {
          project_id: projectId || undefined,
          status: statusFilter || undefined,
          offset,
          limit: PAGE,
        },
        apiKey || undefined
      );
      setData(resp);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, [offset, statusFilter, projectId, apiKey]);

  const handleDelete = async (docId: string) => {
    if (!confirm("Delete this document and all its chunks from the brain?")) return;
    setDeleting(docId);
    try {
      await api.deleteDocument(docId, apiKey || undefined);
      load();
    } catch (e: unknown) {
      alert(e instanceof Error ? e.message : String(e));
    } finally {
      setDeleting(null);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Documents</h1>
          <p className="text-sm text-gray-500 mt-1">
            {data ? `${data.total.toLocaleString()} total` : "Loading…"}
          </p>
        </div>
        <div className="flex gap-2">
          <select
            className="input w-36"
            value={statusFilter}
            onChange={(e) => { setStatusFilter(e.target.value); setOffset(0); }}
          >
            <option value="">All statuses</option>
            <option value="queued">Queued</option>
            <option value="processing">Processing</option>
            <option value="completed">Completed</option>
            <option value="failed">Failed</option>
          </select>
          <button className="btn-secondary" onClick={load}>Refresh</button>
        </div>
      </div>

      {error && (
        <div className="card border-red-200 bg-red-50">
          <p className="text-sm text-red-700">{error}</p>
        </div>
      )}

      {loading && <div className="card animate-pulse h-24 bg-gray-100" />}

      {data && (
        <div className="card overflow-hidden p-0">
          <table className="w-full text-sm">
            <thead className="bg-gray-50 border-b border-gray-200">
              <tr>
                {["Filename", "Status", "Tokens", "Chunks", "Size", "OCR", "Uploaded", ""].map((h) => (
                  <th key={h} className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {data.documents.map((doc) => (
                <tr key={doc.document_id} className="hover:bg-gray-50">
                  <td className="px-4 py-3 font-medium text-gray-800 max-w-xs truncate">
                    {doc.filename}
                  </td>
                  <td className="px-4 py-3">
                    <StatusBadge status={doc.status} />
                  </td>
                  <td className="px-4 py-3 text-gray-600">
                    {doc.total_tokens.toLocaleString()}
                  </td>
                  <td className="px-4 py-3 text-gray-600">{doc.total_chunks}</td>
                  <td className="px-4 py-3 text-gray-600">{fmtBytes(doc.size_bytes)}</td>
                  <td className="px-4 py-3 text-gray-600">
                    {doc.ocr_used ? "✓" : "—"}
                  </td>
                  <td className="px-4 py-3 text-gray-400 text-xs">
                    {new Date(doc.created_at).toLocaleDateString()}
                  </td>
                  <td className="px-4 py-3">
                    <button
                      onClick={() => handleDelete(doc.document_id)}
                      disabled={deleting === doc.document_id}
                      className="text-xs text-red-500 hover:text-red-700 disabled:opacity-50"
                    >
                      {deleting === doc.document_id ? "…" : "Delete"}
                    </button>
                  </td>
                </tr>
              ))}
              {data.documents.length === 0 && (
                <tr>
                  <td colSpan={8} className="px-4 py-8 text-center text-gray-400 text-sm">
                    No documents found.
                  </td>
                </tr>
              )}
            </tbody>
          </table>

          {/* Pagination */}
          {data.total > PAGE && (
            <div className="px-4 py-3 border-t border-gray-100 flex justify-between items-center text-sm">
              <button
                className="btn-secondary"
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - PAGE))}
              >
                ← Prev
              </button>
              <span className="text-gray-500">
                {offset + 1}–{Math.min(offset + PAGE, data.total)} of {data.total}
              </span>
              <button
                className="btn-secondary"
                disabled={offset + PAGE >= data.total}
                onClick={() => setOffset(offset + PAGE)}
              >
                Next →
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function StatusBadge({ status }: { status: string }) {
  const map: Record<string, string> = {
    queued: "bg-gray-100 text-gray-600",
    processing: "bg-blue-100 text-blue-700",
    completed: "bg-green-100 text-green-700",
    failed: "bg-red-100 text-red-700",
  };
  return (
    <span className={`badge ${map[status] ?? "bg-gray-100 text-gray-600"}`}>
      {status}
    </span>
  );
}
