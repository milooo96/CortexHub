import { useState } from "react";
import { api, QueryResult } from "../api";
import { useSettings } from "../context/SettingsContext";

export default function QueryPlayground() {
  const { apiKey, projectId, agentId } = useSettings();
  const [query, setQuery] = useState("");
  const [topK, setTopK] = useState(8);
  const [maxTokens, setMaxTokens] = useState(4000);
  const [summarize, setSummarize] = useState(false);
  const [results, setResults] = useState<QueryResult[]>([]);
  const [summary, setSummary] = useState<string | null>(null);
  const [totalTokens, setTotalTokens] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const run = async () => {
    if (!query.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const resp = await api.query(
        {
          query: query.trim(),
          agent_id: agentId || "brain-console",
          project_id: projectId || undefined,
          top_k: topK,
          max_tokens: maxTokens,
          summarize,
        },
        apiKey || undefined
      );
      setResults(resp.results);
      setSummary(resp.summary ?? null);
      setTotalTokens(resp.total_tokens);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  };

  const contextText = results
    .map((r, i) => `[${i + 1}] ${r.text}`)
    .join("\n\n---\n\n");

  const copyContext = () => {
    navigator.clipboard.writeText(contextText).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    });
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-gray-900">Query Playground</h1>
        <p className="text-sm text-gray-500 mt-1">
          Search your brain and preview retrieved context.
        </p>
      </div>

      {/* Query input */}
      <div className="card space-y-4">
        <div>
          <label className="block text-sm font-medium text-gray-700 mb-1">Query</label>
          <textarea
            className="input w-full h-20 resize-none"
            placeholder="Ask a question or describe what context you need…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) run();
            }}
          />
        </div>

        <div className="flex flex-wrap gap-4 items-end">
          <div>
            <label className="block text-xs text-gray-500 mb-1">Top K</label>
            <input
              type="number"
              className="input w-20"
              min={1} max={50}
              value={topK}
              onChange={(e) => setTopK(Number(e.target.value))}
            />
          </div>
          <div>
            <label className="block text-xs text-gray-500 mb-1">Max Tokens</label>
            <input
              type="number"
              className="input w-28"
              min={100}
              value={maxTokens}
              onChange={(e) => setMaxTokens(Number(e.target.value))}
            />
          </div>
          <label className="flex items-center gap-2 text-sm text-gray-600 cursor-pointer">
            <input
              type="checkbox"
              checked={summarize}
              onChange={(e) => setSummarize(e.target.checked)}
            />
            Summarize results
          </label>
          <button
            className="btn-primary"
            onClick={run}
            disabled={loading || !query.trim()}
          >
            {loading ? "Searching…" : "Search (⌘↵)"}
          </button>
        </div>
      </div>

      {error && (
        <div className="card border-red-200 bg-red-50">
          <p className="text-sm text-red-700">{error}</p>
        </div>
      )}

      {summary && (
        <div className="card border-brand-100 bg-brand-50">
          <h3 className="text-sm font-semibold text-brand-800 mb-2">Summary</h3>
          <p className="text-sm text-gray-700">{summary}</p>
        </div>
      )}

      {results.length > 0 && (
        <>
          <div className="flex items-center justify-between">
            <p className="text-sm text-gray-500">
              {results.length} results · {totalTokens.toLocaleString()} tokens
            </p>
            <button className="btn-secondary text-xs" onClick={copyContext}>
              {copied ? "Copied!" : "Copy all to clipboard"}
            </button>
          </div>

          <div className="space-y-3">
            {results.map((r, i) => (
              <div key={r.memory_id} className="card space-y-2">
                <div className="flex items-center gap-3">
                  <span className="text-xs font-mono bg-gray-100 text-gray-500 px-2 py-0.5 rounded">
                    #{i + 1}
                  </span>
                  <span className="text-xs text-gray-500">
                    score {r.score.toFixed(3)}
                  </span>
                  <span className="badge bg-gray-100 text-gray-600">
                    {r.memory_type}
                  </span>
                  {r.tags?.length > 0 && (
                    <span className="text-xs text-gray-400">{r.tags.join(", ")}</span>
                  )}
                </div>
                <p className="text-sm text-gray-800 whitespace-pre-wrap leading-relaxed">
                  {r.text}
                </p>
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
