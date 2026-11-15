import { useEffect, useRef, useState, type ReactNode } from "react";
import { mockDataClient, createHttpDataClient, setActiveDataClient } from "./index";
import {
  BACKEND_ORIGIN_KEY,
  BackendConnectionError,
  BackendRuntimeContext,
  normaliseBackendOrigin,
  probeBackendOrigin,
  validateBackendOrigin,
  type BackendConnectionState,
  type BackendRuntimeValue,
} from "./runtime-context";

function storedBackendOrigin(): string | null {
  const stored = window.localStorage.getItem(BACKEND_ORIGIN_KEY);
  return stored ? normaliseBackendOrigin(stored) : null;
}

export function BackendRuntimeProvider({ children }: { children: ReactNode }) {
  const mode = import.meta.env.VITE_DATA_CLIENT === "mock" ? "mock" : "http";
  const [backendOrigin, setBackendOriginState] = useState<string | null>(() => {
    if (mode === "mock") return null;
    return storedBackendOrigin();
  });
  const [connectionState, setConnectionState] = useState<BackendConnectionState>(() => {
    if (mode === "mock") return "connected";
    return storedBackendOrigin() ? "checking" : "needs_setup";
  });
  const [connectionError, setConnectionError] = useState<BackendConnectionError | null>(null);
  const startupChecked = useRef(false);

  const endpointKey = mode === "mock" ? "mock" : backendOrigin ?? "unset";
  const dataClient =
    mode === "mock" || !backendOrigin ? mockDataClient : createHttpDataClient(backendOrigin);
  setActiveDataClient(dataClient);

  useEffect(() => {
    if (mode === "mock" || startupChecked.current) return;
    const origin = backendOrigin;
    if (!origin) {
      startupChecked.current = true;
      return;
    }

    let cancelled = false;
    void probeBackendOrigin(origin)
      .then(() => {
        if (cancelled) return;
        // Cleanup can retire an attempt before it settles (including StrictMode
        // effect replay). Only a live result completes startup validation.
        startupChecked.current = true;
        setConnectionError(null);
        setConnectionState("connected");
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        startupChecked.current = true;
        const backendError =
          error instanceof BackendConnectionError
            ? error
            : new BackendConnectionError(
                "network_error",
                "unreachable",
                "Hermione could not reach that backend. Try again or choose another origin.",
              );
        setConnectionError(backendError);
        setConnectionState(backendError.state);
      });

    return () => {
      cancelled = true;
    };
  }, [backendOrigin, mode]);

  const setBackendOrigin = async (origin: string) => {
    const hadActiveOrigin = backendOrigin !== null && connectionState === "connected";
    let normalised: string;
    try {
      normalised = validateBackendOrigin(origin);
      if (!hadActiveOrigin) {
        setConnectionError(null);
        setConnectionState("checking");
      }
      const bootstrap = await probeBackendOrigin(normalised);

      try {
        window.localStorage.setItem(BACKEND_ORIGIN_KEY, normalised);
      } catch {
        const storageError = new BackendConnectionError(
          "storage_error",
          "storage_error",
          "Hermione reached the backend but could not save this origin locally. Check browser storage permissions and try again.",
        );
        if (!hadActiveOrigin) {
          setConnectionError(storageError);
          setConnectionState("storage_error");
        }
        throw storageError;
      }

      setBackendOriginState(normalised);
      setConnectionError(null);
      setConnectionState("connected");
      return bootstrap;
    } catch (error) {
      const backendError =
        error instanceof BackendConnectionError
          ? error
          : new BackendConnectionError(
              "network_error",
              "unreachable",
              "Hermione could not reach that backend. Try again or choose another origin.",
            );
      if (!hadActiveOrigin) {
        setConnectionError(backendError);
        setConnectionState(backendError.state);
      }
      throw backendError;
    }
  };

  const clearBackendOrigin = () => {
    if (mode === "mock") return;
    try {
      window.localStorage.removeItem(BACKEND_ORIGIN_KEY);
    } catch {
      throw new BackendConnectionError(
        "storage_error",
        "storage_error",
        "Hermione could not clear the saved backend origin. Check browser storage permissions and try again.",
      );
    }
    setBackendOriginState(null);
    setConnectionError(null);
    setConnectionState("needs_setup");
  };

  const testBackendOrigin = (origin: string) => probeBackendOrigin(origin);

  const retryBackendOrigin = async () => {
    if (!backendOrigin) {
      setConnectionState("needs_setup");
      throw new BackendConnectionError("invalid_origin", "invalid_input", "Enter a backend origin.");
    }

    setConnectionError(null);
    setConnectionState("checking");
    try {
      const bootstrap = await probeBackendOrigin(backendOrigin);
      setConnectionError(null);
      setConnectionState("connected");
      return bootstrap;
    } catch (error) {
      const backendError =
        error instanceof BackendConnectionError
          ? error
          : new BackendConnectionError(
              "network_error",
              "unreachable",
              "Hermione could not reach that backend. Try again or choose another origin.",
            );
      setConnectionError(backendError);
      setConnectionState(backendError.state);
      throw backendError;
    }
  };

  const value: BackendRuntimeValue = {
    mode,
    backendOrigin,
    endpointKey,
    connectionState,
    connectionError,
    dataClient,
    setBackendOrigin: mode === "mock"
      ? async () => {
          throw new BackendConnectionError(
            "invalid_origin",
            "invalid_input",
            "Backend connection settings are unavailable in mock mode.",
          );
        }
      : setBackendOrigin,
    clearBackendOrigin,
    testBackendOrigin: mode === "mock"
      ? async () => {
          throw new BackendConnectionError(
            "invalid_origin",
            "invalid_input",
            "Backend connection settings are unavailable in mock mode.",
          );
        }
      : testBackendOrigin,
    retryBackendOrigin: mode === "mock"
      ? async () => {
          throw new BackendConnectionError(
            "invalid_origin",
            "invalid_input",
            "Backend connection settings are unavailable in mock mode.",
          );
        }
      : retryBackendOrigin,
  };

  return (
    <BackendRuntimeContext.Provider value={value}>{children}</BackendRuntimeContext.Provider>
  );
}
