import { Routes, Route, NavLink } from "react-router-dom";
import Dashboard from "./pages/Dashboard";
import UploadCenter from "./pages/UploadCenter";
import Jobs from "./pages/Jobs";
import Documents from "./pages/Documents";
import QueryPlayground from "./pages/QueryPlayground";
import ProofCenter from "./pages/ProofCenter";
import { SettingsProvider, useSettings } from "./context/SettingsContext";

const NAV = [
  { to: "/", label: "Dashboard", icon: "⬡" },
  { to: "/upload", label: "Upload", icon: "↑" },
  { to: "/jobs", label: "Jobs", icon: "⟳" },
  { to: "/documents", label: "Documents", icon: "◻" },
  { to: "/query", label: "Query", icon: "⌕" },
  { to: "/proof", label: "Proof", icon: "✓" },
];

function Shell() {
  const { apiKey, setApiKey } = useSettings();

  return (
    <div className="min-h-screen flex">
      {/* Sidebar */}
      <aside className="w-56 bg-gray-900 text-white flex flex-col shrink-0">
        <div className="px-5 py-5 border-b border-gray-700">
          <span className="text-lg font-bold tracking-tight text-brand-400">
            CortexHub
          </span>
          <p className="text-xs text-gray-400 mt-0.5">Brain Console</p>
        </div>

        <nav className="flex-1 px-3 py-4 space-y-1">
          {NAV.map(({ to, label, icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === "/"}
              className={({ isActive }) =>
                `flex items-center gap-3 px-3 py-2 rounded-lg text-sm font-medium transition-colors ${
                  isActive
                    ? "bg-brand-600 text-white"
                    : "text-gray-300 hover:bg-gray-800 hover:text-white"
                }`
              }
            >
              <span className="text-base">{icon}</span>
              {label}
            </NavLink>
          ))}
        </nav>

        {/* API key input */}
        <div className="px-4 py-4 border-t border-gray-700">
          <label className="text-xs text-gray-400 block mb-1">API Key</label>
          <input
            type="password"
            placeholder="chtx_… (blank = dev mode)"
            value={apiKey}
            onChange={(e) => setApiKey(e.target.value)}
            className="w-full text-xs bg-gray-800 border border-gray-600 rounded px-2 py-1.5
                       text-gray-200 placeholder-gray-500 focus:outline-none focus:ring-1
                       focus:ring-brand-500"
          />
        </div>
      </aside>

      {/* Main */}
      <main className="flex-1 overflow-auto p-8">
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/upload" element={<UploadCenter />} />
          <Route path="/jobs" element={<Jobs />} />
          <Route path="/documents" element={<Documents />} />
          <Route path="/query" element={<QueryPlayground />} />
          <Route path="/proof" element={<ProofCenter />} />
        </Routes>
      </main>
    </div>
  );
}

export default function App() {
  return (
    <SettingsProvider>
      <Shell />
    </SettingsProvider>
  );
}
