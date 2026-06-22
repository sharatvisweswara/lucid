import { useState, type ReactNode } from "react";
import { mockDataClient, createHttpDataClient, setActiveDataClient } from "./index";
import {
  BACKEND_ORIGIN_KEY,
  BackendRuntimeContext,
  normaliseBackendOrigin,
  probeBackendOrigin,
  type BackendRuntimeValue,
} from "./runtime-context";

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
    <BackendRuntimeContext.Provider value={value}>{children}</BackendRuntimeContext.Provider>
  );
}
