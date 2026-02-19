import { useState } from "react";
import { api, ProofReport } from "../api";
import { useSettings } from "../context/SettingsContext";

export default function ProofCenter() {
  const { apiKey, projectId } = useSettings();
  const [target, setTarget] = useState(1_000_000);
  const [report, setReport] = useState<ProofReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const generate = async () => {
    setLoading(true);
    setError(null);
    try {
      const r = await api.generateProof(
        { project_id: projectId || undefined, target_tokens: target },
        apiKey || undefined
      );
      setReport(r);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  };

  const download = () => {
    if (!report) return;
    const blob = new Blob([JSON.stringify(report, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `cortexhub-proof-${Date.now()}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-gray-900">Proof Center</h1>
        <p className="text-sm text-gray-500 mt-1">
          Generate a signed proof report verifying total tokens stored.
        </p>
      </div>

      <div className="card space-y-4">
        <div>
          <label className="block text-sm font-medium text-gray-700 mb-1">
            Token Target
          </label>
          <input
            type="number"
            className="input w-40"
            min={1}
            value={target}
            onChange={(e) => setTarget(Number(e.target.value))}
          />
        </div>
        <button className="btn-primary" onClick={generate} disabled={loading}>
          {loading ? "Generating…" : "Generate Proof Report"}
        </button>
      </div>

      {error && (
        <div className="card border-red-200 bg-red-50">
          <p className="text-sm text-red-700">{error}</p>
        </div>
      )}

      {report && (
        <div className="card space-y-5">
          {/* Pass / Fail badge */}
          <div className="flex items-center gap-4">
            <div
              className={`inline-flex items-center gap-2 text-lg font-bold px-4 py-2 rounded-xl ${
                report.meets_target
                  ? "bg-green-100 text-green-800"
                  : "bg-red-100 text-red-700"
              }`}
            >
              {report.meets_target ? "✓ Target Met" : "✗ Target Not Met"}
            </div>
            <button className="btn-secondary" onClick={download}>
              Download JSON
            </button>
          </div>

          <dl className="grid grid-cols-2 md:grid-cols-3 gap-x-6 gap-y-3 text-sm">
            {[
              ["Total Tokens", report.total_tokens_exact.toLocaleString()],
              ["Target", report.target_tokens.toLocaleString()],
              ["Documents", report.document_count.toLocaleString()],
              ["Chunks", report.chunk_count.toLocaleString()],
              ["Bytes", `${(report.byte_count / 1e6).toFixed(1)} MB`],
              ["Generated", new Date(report.generated_at).toLocaleString()],
            ].map(([k, v]) => (
              <div key={k}>
                <dt className="text-gray-500 text-xs uppercase tracking-wide">{k}</dt>
                <dd className="font-bold text-gray-800 mt-0.5">{v}</dd>
              </div>
            ))}
          </dl>

          {/* Hash */}
          <div>
            <p className="text-xs text-gray-500 mb-1">Report SHA-256</p>
            <p className="font-mono text-xs text-gray-700 break-all bg-gray-50 rounded p-2">
              {report.report_hash_sha256}
            </p>
          </div>

          {/* Top documents */}
          {report.top_documents.length > 0 && (
            <div>
              <h3 className="text-sm font-medium text-gray-700 mb-2">
                Top Documents by Token Count
              </h3>
              <div className="overflow-hidden rounded-lg border border-gray-200">
                <table className="w-full text-xs">
                  <thead className="bg-gray-50">
                    <tr>
                      {["#", "Filename", "Tokens", "Chunks"].map((h) => (
                        <th key={h} className="px-3 py-2 text-left text-gray-500 font-medium">
                          {h}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {report.top_documents.map((d, i) => (
                      <tr key={d.document_id}>
                        <td className="px-3 py-2 text-gray-400">{i + 1}</td>
                        <td className="px-3 py-2 font-medium text-gray-700 truncate max-w-xs">
                          {d.filename}
                        </td>
                        <td className="px-3 py-2 text-gray-600">
                          {d.token_count.toLocaleString()}
                        </td>
                        <td className="px-3 py-2 text-gray-600">{d.chunk_count}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
