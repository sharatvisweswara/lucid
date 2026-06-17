import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider } from "@tanstack/react-router";
import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { BackendRuntimeProvider, useBackendRuntime } from "@/data/runtime";
import { router } from "./router";
import { applyStoredThemeOnLoad } from "@/theme/theme.runtime";
import "./index.css";

function buildQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 30_000,
        retry: 1,
      },
    },
  });
}

function RuntimeApp() {
  const { endpointKey } = useBackendRuntime();
  const [queryClient, setQueryClient] = useState(() => buildQueryClient());

  useEffect(() => {
    setQueryClient(buildQueryClient());
  }, [endpointKey]);

  return (
    <QueryClientProvider client={queryClient} key={endpointKey}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  );
}

applyStoredThemeOnLoad();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BackendRuntimeProvider>
      <RuntimeApp />
    </BackendRuntimeProvider>
  </StrictMode>,
);
