import { createContext, useContext } from "react";
import type { DataClient } from "./client";
import type { Bootstrap } from "./types";
import { createHttpDataClient } from "./index";

export const BACKEND_ORIGIN_KEY = "hermione-backend-origin";
export const SUPPORTED_API_VERSIONS = ["2026-06-16"] as const;
const BOOTSTRAP_TIMEOUT_MS = 10_000;

export type BackendConnectionState =
  | "needs_setup"
  | "checking"
  | "connected"
  | "invalid_input"
  | "unreachable"
  | "http_error"
  | "incompatible"
  | "storage_error";

export type BackendConnectionErrorCode =
  | "invalid_origin"
  | "network_error"
  | "bootstrap_http_error"
  | "incompatible_backend"
  | "storage_error";

export class BackendConnectionError extends Error {
  readonly code: BackendConnectionErrorCode;
  readonly state: Exclude<BackendConnectionState, "needs_setup" | "checking" | "connected">;

  constructor(
    code: BackendConnectionErrorCode,
    state: Exclude<BackendConnectionState, "needs_setup" | "checking" | "connected">,
    message: string,
  ) {
    super(message);
    this.name = "BackendConnectionError";
    this.code = code;
    this.state = state;
  }
}

/** Strip whitespace, trailing slashes, and an optional trailing ``/api``. */
export function normaliseBackendOrigin(value: string): string {
  const trimmed = value.trim().replace(/\/+$/, "");
  return trimmed.endsWith("/api") ? trimmed.slice(0, -4) : trimmed;
}

function invalidOrigin(message: string): BackendConnectionError {
  return new BackendConnectionError("invalid_origin", "invalid_input", message);
}

/** Validate and canonicalize a user-supplied backend origin. */
export function validateBackendOrigin(value: string): string {
  const normalised = normaliseBackendOrigin(value);
  if (!normalised) throw invalidOrigin("Enter a backend origin.");

  let url: URL;
  try {
    url = new URL(normalised);
  } catch {
    throw invalidOrigin("Enter a complete backend URL, such as http://127.0.0.1:8000.");
  }

  if (url.protocol !== "http:" && url.protocol !== "https:") {
    throw invalidOrigin("Backend URLs must use http:// or https://.");
  }
  if (!url.hostname) throw invalidOrigin("The backend URL must include a hostname.");
  if (url.username || url.password) {
    throw invalidOrigin("Do not include credentials in the backend URL.");
  }
  if (url.search || url.hash) {
    throw invalidOrigin("Do not include a query or fragment in the backend URL.");
  }
  if (url.pathname !== "" && url.pathname !== "/" && url.pathname !== "/api") {
    throw invalidOrigin("Use the backend origin only; do not include an API route path.");
  }

  return `${url.protocol}//${url.host}`;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function incompatibleBootstrap(message: string): BackendConnectionError {
  return new BackendConnectionError("incompatible_backend", "incompatible", message);
}

/** Validate the exact bootstrap contract supported by this frontend. */
export function validateBootstrap(value: unknown): Bootstrap {
  if (!isRecord(value)) throw incompatibleBootstrap("The backend returned an invalid bootstrap response.");
  if (value.product_name !== "Hermione") {
    throw incompatibleBootstrap("This URL did not return a Hermione backend.");
  }
  if (typeof value.backend_version !== "string" || !value.backend_version.trim()) {
    throw incompatibleBootstrap("The backend response is missing its version.");
  }
  if (
    typeof value.api_version !== "string" ||
    !SUPPORTED_API_VERSIONS.includes(value.api_version as (typeof SUPPORTED_API_VERSIONS)[number])
  ) {
    throw incompatibleBootstrap("This backend uses an unsupported API version.");
  }

  const capabilities = value.capabilities;
  if (
    !isRecord(capabilities) ||
    typeof capabilities.triage !== "boolean" ||
    typeof capabilities.handled_state !== "boolean" ||
    typeof capabilities.dev_streams !== "boolean" ||
    typeof capabilities.graph_viz !== "boolean" ||
    (capabilities.associations !== undefined && typeof capabilities.associations !== "boolean")
  ) {
    throw incompatibleBootstrap("The backend response is missing capability flags.");
  }

  const supportedStreamKinds = value.supported_stream_kinds;
  if (
    !Array.isArray(supportedStreamKinds) ||
    !supportedStreamKinds.every((kind) => typeof kind === "string")
  ) {
    throw incompatibleBootstrap("The backend response is missing supported stream kinds.");
  }

  return {
    product_name: value.product_name,
    backend_version: value.backend_version,
    api_version: value.api_version,
    capabilities: {
      triage: capabilities.triage,
      handled_state: capabilities.handled_state,
      dev_streams: capabilities.dev_streams,
      graph_viz: capabilities.graph_viz,
    },
    supported_stream_kinds: supportedStreamKinds,
  };
}

function errorFromProbe(error: unknown): BackendConnectionError {
  if (error instanceof BackendConnectionError) return error;

  const candidate = error as { code?: unknown; message?: unknown; status?: unknown };
  if (
    candidate.code === "parse_error" &&
    typeof candidate.status === "number" &&
    candidate.status >= 200 &&
    candidate.status < 300
  ) {
    return incompatibleBootstrap("The backend returned a non-JSON bootstrap response.");
  }
  if (typeof candidate.status === "number") {
    return new BackendConnectionError(
      "bootstrap_http_error",
      "http_error",
      typeof candidate.message === "string" && candidate.message
        ? candidate.message
        : `The backend returned HTTP ${candidate.status}.`,
    );
  }

  return new BackendConnectionError(
    "network_error",
    "unreachable",
    "Hermione could not reach that backend. Check the URL, backend status, and CORS configuration, then try again.",
  );
}

export const DEFAULT_BACKEND_ORIGIN = normaliseBackendOrigin(
  import.meta.env.VITE_DEFAULT_BACKEND_ORIGIN ?? "http://127.0.0.1:8000",
);

/** Probe a candidate backend origin and return its validated bootstrap payload. */
export async function probeBackendOrigin(origin: string): Promise<Bootstrap> {
  const normalised = validateBackendOrigin(origin);
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), BOOTSTRAP_TIMEOUT_MS);

  try {
    const client = createHttpDataClient(normalised);
    return validateBootstrap(await client.bootstrap(controller.signal));
  } catch (error) {
    throw errorFromProbe(error);
  } finally {
    window.clearTimeout(timeout);
  }
}

export interface BackendRuntimeValue {
  mode: "http" | "mock";
  backendOrigin: string | null;
  endpointKey: string;
  connectionState: BackendConnectionState;
  connectionError: BackendConnectionError | null;
  dataClient: DataClient;
  setBackendOrigin: (origin: string) => Promise<Bootstrap>;
  clearBackendOrigin: () => void;
  testBackendOrigin: (origin: string) => Promise<Bootstrap>;
  retryBackendOrigin: () => Promise<Bootstrap>;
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
