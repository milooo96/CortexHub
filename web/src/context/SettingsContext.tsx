import React, { createContext, useContext, useState } from "react";

interface SettingsCtx {
  apiKey: string;
  setApiKey: (k: string) => void;
  projectId: string;
  setProjectId: (p: string) => void;
  agentId: string;
  setAgentId: (a: string) => void;
}

const Ctx = createContext<SettingsCtx>({
  apiKey: "",
  setApiKey: () => {},
  projectId: "",
  setProjectId: () => {},
  agentId: "brain-console",
  setAgentId: () => {},
});

export function SettingsProvider({ children }: { children: React.ReactNode }) {
  const [apiKey, setApiKey] = useState("");
  const [projectId, setProjectId] = useState("");
  const [agentId, setAgentId] = useState("brain-console");
  return (
    <Ctx.Provider value={{ apiKey, setApiKey, projectId, setProjectId, agentId, setAgentId }}>
      {children}
    </Ctx.Provider>
  );
}

export function useSettings() {
  return useContext(Ctx);
}
