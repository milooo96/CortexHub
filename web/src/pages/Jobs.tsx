import { useEffect, useState } from "react";
import { api, IngestionJob } from "../api";
import { useSettings } from "../context/SettingsContext";

export default function Jobs() {
  const { apiKey } = useSettings();
  const [jobId, setJobId] = useState("");
  const [job, setJob] = useState<IngestionJob | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [polling, setPolling] = useState(false);

  const fetch = async (id: string) => {
    if (!id.trim()) return;
    setError(null);
    try {
      const j = await api.getJob(id.trim(), apiKey || undefined);
      setJob(j);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  useEffect(() => {
    if (!polling || !job) return;
    if (job.status === "completed" || job.status === "failed") {
      setPolling(false);
      return;
    }
    const t = setTimeout(() => fetch(job.job_id), 2000);
    return () => clearTimeout(t);
  }, [polling, job]);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-gray-900">Ingestion Jobs</h1>
        <p className="text-sm text-gray-500 mt-1">Look up a job by ID and track its progress.</p>
      </div>

      <div className="card">
        <label className="block text-sm font-medium text-gray-700 mb-1">Job ID</label>
        <div className="flex gap-2">
          <input
            className="input flex-1"
            placeholder="Paste job_id from upload response…"
            value={jobId}
            onChange={(e) => setJobId(e.target.value)}
          />
          <button className="btn-primary" onClick={() => { fetch(jobId); setPolling(true); }}>
            Track
          </button>
        </div>
      </div>

      {error && (
        <div className="card border-red-200 bg-red-50">
          <p className="text-sm text-red-700">{error}</p>
        </div>
      )}

      {job && (
        <div className="card space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="font-medium text-gray-800">Job {job.job_id.slice(0, 8)}…</h2>
            <StatusBadge status={job.status} />
          </div>

          {/* Progress bar */}
          <div>
            <div className="flex justify-between text-xs text-gray-500 mb-1">
              <span>{job.progress_percent.toFixed(1)}%</span>
              <span>
                {job.processed_chunks} / {job.total_chunks || "?"} chunks
              </span>
            </div>
            <div className="w-full bg-gray-200 rounded-full h-3 overflow-hidden">
              <div
                className={`h-3 rounded-full transition-all ${
                  job.status === "failed"
                    ? "bg-red-500"
                    : job.status === "completed"
                    ? "bg-green-500"
                    : "bg-brand-500"
                }`}
                style={{ width: `${job.progress_percent}%` }}
              />
            </div>
          </div>

          <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-sm">
            {[
              ["Document ID", job.document_id.slice(0, 12) + "…"],
              ["Tokens processed", job.processed_tokens.toLocaleString()],
              ["Pages", `${job.processed_pages} / ${job.total_pages || "?"}`],
              ["Started", job.started_at ? new Date(job.started_at).toLocaleTimeString() : "—"],
              ["Finished", job.finished_at ? new Date(job.finished_at).toLocaleTimeString() : "—"],
            ].map(([k, v]) => (
              <div key={k}>
                <dt className="text-gray-500">{k}</dt>
                <dd className="font-medium text-gray-800">{v}</dd>
              </div>
            ))}
          </dl>

          {job.error_message && (
            <div className="bg-red-50 border border-red-200 rounded-lg p-3">
              <p className="text-xs text-red-700 font-mono">{job.error_message}</p>
            </div>
          )}

          {polling && job.status !== "completed" && job.status !== "failed" && (
            <p className="text-xs text-gray-400 animate-pulse">Auto-refreshing…</p>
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
