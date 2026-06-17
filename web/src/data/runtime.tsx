import { createContext, useContext, useState, type ReactNode } from "react";
import type { DataClient } from "./client";
import type { Bootstrap } from "./types";
import { createHttpDataClient, mockDataClient, setActiveDataClient } from "./index";

const BACKEND_ORIGIN_KEY = "hermione-backend-origin";
const DEFAULT_BACKEND_ORIGIN = "http://127.0.0.1:8000";

function normaliseBackendOrigin(value: string): string {
  const trimmed = value.trim().replace(/\/+$/, "");
  return trimmed.endsWith("/api") ? trimmed.slice(0, -4) : trimmed;
}

export async function probeBackendOrigin(origin: string): Promise<Bootstrap> {
  const client = createHttpDataClient(normaliseBackendOrigin(origin));
  return client.bootstrap();
}

interface BackendRuntimeValue {
  mode: "http" | "mock";
  backendOrigin: string | null;
  endpointKey: string;
  dataClient: DataClient;
  setBackendOrigin: (origin: string) => Promise<Bootstrap>;
  clearBackendOrigin: () => void;
  testBackendOrigin: (origin: string) => Promise<Bootstrap>;
}

const BackendRuntimeContext = createContext<BackendRuntimeValue | null>(null);

export function BackendRuntimeProvider({ children }: { children: ReactNode }) {
  const mode = import.meta.env.VITE_DATA_CLIENT === "mock" ? "mock" : "http";
  const [backendOrigin, setBackendOriginState] = useState<string | null>(() => {
    if (mode === "mock") return null;
    const stored = window.localStorage.getItem(BACKEND_ORIGIN_KEY);
    return stored ? normaliseBackendOrigin(stored) : null;
  });

  const endpointKey = mode === "mock" ? "mock" : backendOrigin ?? "unset";
  const dataClient =
    mode === "mock" || !backendOrigin ? mockDataClient : createHttpDataClient(backendOrigin);
  setActiveDataClient(dataClient);

  const value: BackendRuntimeValue = {
    mode,
    backendOrigin,
    endpointKey,
    dataClient,
    async setBackendOrigin(origin: string) {
      const bootstrap = await probeBackendOrigin(origin);
      const normalised = normaliseBackendOrigin(origin);
      window.localStorage.setItem(BACKEND_ORIGIN_KEY, normalised);
      setBackendOriginState(normalised);
      return bootstrap;
    },
    clearBackendOrigin() {
      window.localStorage.removeItem(BACKEND_ORIGIN_KEY);
      setBackendOriginState(null);
    },
    testBackendOrigin(origin: string) {
      return probeBackendOrigin(origin);
    },
  };

  return (
    <BackendRuntimeContext.Provider value={value}>
      {children}
    </BackendRuntimeContext.Provider>
  );
}

export function useBackendRuntime() {
  const value = useContext(BackendRuntimeContext);
  if (!value) {
    throw new Error("useBackendRuntime must be used inside BackendRuntimeProvider");
  }
  return value;
}

export { DEFAULT_BACKEND_ORIGIN };
