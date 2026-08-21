import { Outlet } from "@tanstack/react-router";
import { useBackendRuntime } from "@/data/runtime-context";
import { BackendOnboardingPage } from "@/pages/BackendOnboardingPage";

/** Root route shell: gates the app behind backend onboarding when no origin is set. */
export function RootRoute() {
  const { mode, connectionState } = useBackendRuntime();
  if (mode === "http" && connectionState !== "connected") {
    return <BackendOnboardingPage />;
  }
  return <Outlet />;
}
