import { useEffect, useState } from "react";
import { api, BrainStats } from "../api";
import { useSettings } from "../context/SettingsContext";

const TARGET = 1_000_000;

function fmt(n: number) {
  return n.toLocaleString();
}

function fmtBytes(b: number) {
  if (b >= 1e9) return `${(b / 1e9).toFixed(1)} GB`;
  if (b >= 1e6) return `${(b / 1e6).toFixed(1)} MB`;
  if (b >= 1e3) return `${(b / 1e3).toFixed(1)} KB`;
  return `${b} B`;
}

export default function Dashboard() {
  const { apiKey, projectId } = useSettings();
  const [stats, setStats] = useState<BrainStats | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setLoading(true);
    api
      .stats(projectId || undefined, apiKey || undefined)
      .then(setStats)
      .catch((e: Error) => setError(e.message))
      .finally(() => setLoading(false));
  }, [apiKey, projectId]);

  const tokens = stats?.total_tokens_exact ?? 0;
  const pct = Math.min(100, (tokens / TARGET) * 100);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-gray-900">Brain Dashboard</h1>
        <p className="text-sm text-gray-500 mt-1">
          Namespace-level storage overview
        </p>
      </div>

      {loading && (
        <div className="card animate-pulse h-24 bg-gray-100" />
      )}

      {error && (
        <div className="card border-red-200 bg-red-50">
          <p className="text-sm text-red-700">{error}</p>
        </div>
      )}

      {stats && (
        <>
          {/* Token gauge */}
          <div className="card">
            <div className="flex items-center justify-between mb-3">
              <div>
                <p className="text-sm font-medium text-gray-600">Total Tokens Stored</p>
                <p className="text-3xl font-bold text-gray-900 mt-1">
                  {fmt(tokens)}
                  <span className="text-base font-normal text-gray-400 ml-1">/ 1M target</span>
                </p>
              </div>
              {stats.meets_million_target ? (
                <span className="badge bg-green-100 text-green-800 text-sm px-3 py-1">
                  ✓ 1M Target Met
                </span>
              ) : (
                <span className="badge bg-amber-100 text-amber-800 text-sm px-3 py-1">
                  {fmt(TARGET - tokens)} tokens to go
                </span>
              )}
            </div>
            <div className="w-full bg-gray-200 rounded-full h-4 overflow-hidden">
              <div
                className={`h-4 rounded-full transition-all duration-700 ${
                  stats.meets_million_target
                    ? "bg-green-500"
                    : "bg-brand-500"
                }`}
                style={{ width: `${pct}%` }}
              />
            </div>
            <p className="text-xs text-gray-400 mt-1">{pct.toFixed(1)}% of 1,000,000</p>
          </div>

          {/* Stat cards */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            {[
              { label: "Documents", value: fmt(stats.total_documents) },
              { label: "Chunks", value: fmt(stats.total_chunks) },
              { label: "Storage", value: fmtBytes(stats.total_bytes) },
              {
                label: "Avg tokens/doc",
                value: stats.total_documents
                  ? fmt(Math.round(tokens / stats.total_documents))
                  : "—",
              },
            ].map(({ label, value }) => (
              <div key={label} className="card text-center">
                <p className="text-xs font-medium text-gray-500 uppercase tracking-wide">{label}</p>
                <p className="text-2xl font-bold text-gray-900 mt-1">{value}</p>
              </div>
            ))}
          </div>

          {/* Source breakdown */}
          <div className="card">
            <h2 className="text-sm font-medium text-gray-700 mb-4">Source Breakdown</h2>
            <div className="grid grid-cols-3 gap-4">
              {[
                { key: "text", label: "Plain Text", color: "bg-blue-400" },
                { key: "pdf_text", label: "PDF (text)", color: "bg-indigo-400" },
                { key: "pdf_ocr", label: "PDF (OCR)", color: "bg-purple-400" },
              ].map(({ key, label, color }) => (
                <div key={key} className="text-center">
                  <div className={`w-3 h-3 ${color} rounded-full mx-auto mb-1`} />
                  <p className="text-xs text-gray-500">{label}</p>
                  <p className="text-lg font-bold text-gray-800">
                    {fmt(stats.source_breakdown[key as keyof typeof stats.source_breakdown])}
                  </p>
                </div>
              ))}
            </div>
          </div>
        </>
      )}
    </div>
  );
}
