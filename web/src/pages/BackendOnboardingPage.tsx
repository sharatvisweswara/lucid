import { useEffect, useRef, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  DEFAULT_BACKEND_ORIGIN,
  useBackendRuntime,
} from "@/data/runtime-context";

export function BackendOnboardingPage() {
  const {
    setBackendOrigin,
    mode,
    backendOrigin,
    connectionState,
    connectionError,
  } = useBackendRuntime();
  const [origin, setOrigin] = useState(backendOrigin ?? DEFAULT_BACKEND_ORIGIN);
  const [error, setError] = useState<string | null>(null);
  const [testing, setTesting] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const errorRef = useRef<HTMLParagraphElement>(null);

  const isReconnect = backendOrigin !== null;
  const isChecking = testing || connectionState === "checking";
  const displayError = error ?? connectionError?.message ?? null;

  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  useEffect(() => {
    if (displayError) errorRef.current?.focus();
  }, [displayError]);

  if (mode === "mock") return null;

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setTesting(true);
    setError(null);
    try {
      await setBackendOrigin(origin);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Hermione could not connect to that backend.");
    } finally {
      setTesting(false);
    }
  };

  return (
    <div className="relative flex min-h-screen items-center justify-center overflow-hidden bg-[radial-gradient(circle_at_top_left,_rgba(199,162,92,0.22),_transparent_40%),linear-gradient(180deg,_var(--color-background),_var(--color-surface-container-low))] p-6">
      <div className="paper-texture paper-texture-shell fixed inset-0" aria-hidden />
      <section
        aria-labelledby="backend-onboarding-heading"
        className="relative w-full max-w-xl rounded-[28px] border border-outline-variant/40 bg-surface/90 p-8 shadow-[0_28px_80px_rgba(0,0,0,0.18)] backdrop-blur"
      >
        <p className="font-label text-micro font-bold uppercase tracking-[0.28em] text-outline">
          Backend Setup
        </p>
        <h1
          id="backend-onboarding-heading"
          className="mt-3 font-display text-display-sm font-semibold text-on-surface"
        >
          {isReconnect ? "Reconnect Hermione to its backend." : "Point Hermione at a backend."}
        </h1>
        <p className="mt-3 max-w-lg font-body text-body text-on-surface-variant">
          {isReconnect
            ? "Hermione could not reach the saved backend. Check that it is running, retry the connection, or choose another backend origin."
            : "The app is a pure client. Choose the backend origin once, verify it, and Hermione will reconnect there on the next launch."}
        </p>

        <form className="mt-8 space-y-3" onSubmit={(event) => void submit(event)} noValidate>
          <label
            htmlFor="backend-origin"
            className="block font-label text-caption uppercase tracking-wide text-outline"
          >
            Backend Origin
          </label>
          <Input
            ref={inputRef}
            id="backend-origin"
            type="url"
            value={origin}
            required
            aria-invalid={displayError ? true : undefined}
            aria-describedby="backend-origin-help backend-origin-error"
            onChange={(event) => setOrigin(event.target.value)}
            placeholder={DEFAULT_BACKEND_ORIGIN}
            className="h-12 w-full"
          />
          <p id="backend-origin-help" className="font-label text-micro text-outline">
            Use the backend origin, for example{" "}
            <code className="font-mono">{DEFAULT_BACKEND_ORIGIN}</code>. Do not include{" "}
            <code className="font-mono">/api</code>.
          </p>
          <p
            id="backend-origin-error"
            ref={errorRef}
            role="alert"
            tabIndex={-1}
            className={displayError ? "font-label text-caption text-status-failed" : "sr-only"}
          >
            {displayError ?? ""}
          </p>

          <div className="mt-6 flex items-center justify-between gap-4">
            <div className="min-w-0">
              <p className="font-label text-micro text-on-surface-variant" aria-live="polite">
                {isChecking ? (
                  "Checking backend…"
                ) : (
                  <>
                    Hermione verifies <code className="font-mono">/api/bootstrap</code> before
                    saving.
                  </>
                )}
              </p>
              <p className="sr-only" aria-live="polite">
                {connectionState === "connected" &&
                  `Connected to ${origin}.`}
              </p>
            </div>
            <Button type="submit" disabled={!origin.trim() || isChecking}>
              {isChecking ? "Checking…" : isReconnect ? "Retry Connection" : "Connect Backend"}
            </Button>
          </div>
        </form>
      </section>
    </div>
  );
}
