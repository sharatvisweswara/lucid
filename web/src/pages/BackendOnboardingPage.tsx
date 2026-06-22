import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { DEFAULT_BACKEND_ORIGIN, useBackendRuntime } from "@/data/runtime-context";

export function BackendOnboardingPage() {
  const { setBackendOrigin, mode } = useBackendRuntime();
  const [origin, setOrigin] = useState(DEFAULT_BACKEND_ORIGIN);
  const [error, setError] = useState<string | null>(null);
  const [testing, setTesting] = useState(false);

  if (mode === "mock") {
    return null;
  }

  const submit = async () => {
    setTesting(true);
    setError(null);
    try {
      await setBackendOrigin(origin);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setTesting(false);
    }
  };

  return (
    <div className="relative flex min-h-screen items-center justify-center overflow-hidden bg-[radial-gradient(circle_at_top_left,_rgba(199,162,92,0.22),_transparent_40%),linear-gradient(180deg,_var(--color-background),_var(--color-surface-container-low))] p-6">
      <div className="paper-texture paper-texture-shell fixed inset-0" aria-hidden />
      <section className="relative w-full max-w-xl rounded-[28px] border border-outline-variant/40 bg-surface/90 p-8 shadow-[0_28px_80px_rgba(0,0,0,0.18)] backdrop-blur">
        <p className="font-label text-micro font-bold uppercase tracking-[0.28em] text-outline">
          Backend Setup
        </p>
        <h1 className="mt-3 font-display text-display-sm font-semibold text-on-surface">
          Point Hermione at a backend.
        </h1>
        <p className="mt-3 max-w-lg font-body text-body text-on-surface-variant">
          The app is now a pure client. Choose the backend origin once, verify it, and Hermione will reconnect there on the next launch.
        </p>

        <div className="mt-8 space-y-3">
          <label className="block font-label text-caption uppercase tracking-wide text-outline">
            Backend Origin
          </label>
          <Input
            type="url"
            value={origin}
            onChange={(event) => setOrigin(event.target.value)}
            onKeyDown={(event) => event.key === "Enter" && void submit()}
            placeholder={DEFAULT_BACKEND_ORIGIN}
            className="h-12 w-full"
          />
          <p className="font-label text-micro text-outline">
            Use the backend origin, for example <code className="font-mono">{DEFAULT_BACKEND_ORIGIN}</code>. Do not include <code className="font-mono">/api</code>.
          </p>
          {error && <p className="font-label text-caption text-status-failed">{error}</p>}
        </div>

        <div className="mt-6 flex items-center justify-between gap-4">
          <p className="font-label text-micro text-on-surface-variant">
            Hermione verifies <code className="font-mono">/api/bootstrap</code> before saving.
          </p>
          <Button onClick={() => void submit()} disabled={!origin.trim() || testing}>
            {testing ? "Testing…" : "Connect Backend"}
          </Button>
        </div>
      </section>
    </div>
  );
}
