import { createContext, useContext } from "react";
import type { DataClient } from "./client";
import type { Bootstrap } from "./types";
import { createHttpDataClient } from "./index";

export const BACKEND_ORIGIN_KEY = "hermione-backend-origin";

/** Strip a trailing slash and an optional ``/api`` suffix from a backend origin. */
export function normaliseBackendOrigin(value: string): string {
  const trimmed = value.trim().replace(/\/+$/, "");
  return trimmed.endsWith("/api") ? trimmed.slice(0, -4) : trimmed;
}

export const DEFAULT_BACKEND_ORIGIN = normaliseBackendOrigin(
  import.meta.env.VITE_DEFAULT_BACKEND_ORIGIN ?? "http://127.0.0.1:8000",
);

/** Probe a candidate backend origin and return its bootstrap payload. */
export async function probeBackendOrigin(origin: string): Promise<Bootstrap> {
  const client = createHttpDataClient(normaliseBackendOrigin(origin));
  return client.bootstrap();
}

export interface BackendRuntimeValue {
  mode: "http" | "mock";
  backendOrigin: string | null;
  endpointKey: string;
  dataClient: DataClient;
  setBackendOrigin: (origin: string) => Promise<Bootstrap>;
  clearBackendOrigin: () => void;
  testBackendOrigin: (origin: string) => Promise<Bootstrap>;
}

export const BackendRuntimeContext = createContext<BackendRuntimeValue | null>(null);

/** Access the active backend runtime; throws if used outside the provider. */
export function useBackendRuntime() {
  const value = useContext(BackendRuntimeContext);
  if (!value) {
    throw new Error("useBackendRuntime must be used inside BackendRuntimeProvider");
  }
  return value;
}
