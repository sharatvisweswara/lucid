import { Outlet } from "@tanstack/react-router";
import { useBackendRuntime } from "@/data/runtime-context";
import { BackendOnboardingPage } from "@/pages/BackendOnboardingPage";

/** Root route shell: gates the app behind backend onboarding when no origin is set. */
export function RootRoute() {
  const { mode, backendOrigin } = useBackendRuntime();
  if (mode === "http" && !backendOrigin) {
    return <BackendOnboardingPage />;
  }
  return <Outlet />;
}
