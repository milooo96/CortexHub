import { useCallback, useState } from "react";
import { api, UploadResponse } from "../api";
import { useSettings } from "../context/SettingsContext";

type QueuedFile = {
  file: File;
  id: string;
  status: "pending" | "uploading" | "done" | "error";
  result?: UploadResponse;
  error?: string;
};

const OCR_DEFAULTS =
  "eng+deu+fra+spa+ita+por+nld+pol+tur+rus+ukr+ara+jpn+kor+chi_sim+chi_tra";

export default function UploadCenter() {
  const { apiKey, projectId, agentId } = useSettings();
  const [queue, setQueue] = useState<QueuedFile[]>([]);
  const [ocrLangs, setOcrLangs] = useState(OCR_DEFAULTS);
  const [dragging, setDragging] = useState(false);

  const enqueue = (files: FileList | File[]) => {
    const items: QueuedFile[] = Array.from(files).map((f) => ({
      file: f,
      id: crypto.randomUUID(),
      status: "pending",
    }));
    setQueue((q) => [...q, ...items]);
  };

  const onDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault();
      setDragging(false);
      enqueue(e.dataTransfer.files);
    },
    []
  );

  const uploadAll = async () => {
    for (const item of queue) {
      if (item.status !== "pending") continue;
      setQueue((q) =>
        q.map((x) => (x.id === item.id ? { ...x, status: "uploading" } : x))
      );
      try {
        const result = await api.upload(
          item.file,
          {
            project_id: projectId || undefined,
            agent_id: agentId || undefined,
            ocr_languages: ocrLangs || undefined,
          },
          apiKey || undefined
        );
        setQueue((q) =>
          q.map((x) => (x.id === item.id ? { ...x, status: "done", result } : x))
        );
      } catch (err: unknown) {
        const msg = err instanceof Error ? err.message : String(err);
        setQueue((q) =>
          q.map((x) => (x.id === item.id ? { ...x, status: "error", error: msg } : x))
        );
      }
    }
  };

  const pending = queue.filter((q) => q.status === "pending").length;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-gray-900">Upload Center</h1>
        <p className="text-sm text-gray-500 mt-1">
          Drag and drop files or click to select. Supported: TXT, MD, code, PDF.
        </p>
      </div>

      {/* Drop zone */}
      <div
        onDrop={onDrop}
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onClick={() => document.getElementById("file-input")?.click()}
        className={`card border-2 border-dashed cursor-pointer text-center py-12 transition-colors ${
          dragging
            ? "border-brand-500 bg-brand-50"
            : "border-gray-300 hover:border-brand-400 hover:bg-gray-50"
        }`}
      >
        <p className="text-4xl mb-2">↑</p>
        <p className="text-sm font-medium text-gray-700">
          Drop files here or click to browse
        </p>
        <p className="text-xs text-gray-400 mt-1">Max {200} MB per file</p>
        <input
          id="file-input"
          type="file"
          multiple
          className="hidden"
          onChange={(e) => e.target.files && enqueue(e.target.files)}
        />
      </div>

      {/* OCR languages */}
      <div className="card">
        <label className="block text-sm font-medium text-gray-700 mb-1">
          OCR Languages (Tesseract codes, + separated)
        </label>
        <input
          className="input"
          value={ocrLangs}
          onChange={(e) => setOcrLangs(e.target.value)}
          placeholder="eng+fra+deu..."
        />
      </div>

      {/* Queue */}
      {queue.length > 0 && (
        <div className="card space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-medium text-gray-700">
              Queue ({queue.length} files)
            </h2>
            <div className="flex gap-2">
              <button
                onClick={() => setQueue([])}
                className="btn-secondary text-xs"
              >
                Clear
              </button>
              <button
                onClick={uploadAll}
                disabled={pending === 0}
                className="btn-primary text-xs"
              >
                Upload {pending} pending
              </button>
            </div>
          </div>

          <div className="divide-y divide-gray-100">
            {queue.map((item) => (
              <div key={item.id} className="flex items-center gap-3 py-2">
                <div className="flex-1 min-w-0">
                  <p className="text-sm font-medium text-gray-800 truncate">
                    {item.file.name}
                  </p>
                  <p className="text-xs text-gray-400">
                    {(item.file.size / 1024).toFixed(0)} KB
                  </p>
                </div>
                <StatusBadge status={item.status} />
                {item.result && (
                  <p className="text-xs text-gray-400 font-mono truncate max-w-xs">
                    job: {item.result.job_id.slice(0, 8)}…
                  </p>
                )}
                {item.error && (
                  <p className="text-xs text-red-500 truncate max-w-xs">{item.error}</p>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function StatusBadge({ status }: { status: QueuedFile["status"] }) {
  const map = {
    pending: "bg-gray-100 text-gray-600",
    uploading: "bg-blue-100 text-blue-700",
    done: "bg-green-100 text-green-700",
    error: "bg-red-100 text-red-700",
  };
  return (
    <span className={`badge ${map[status]}`}>
      {status === "uploading" ? "uploading…" : status}
    </span>
  );
}
