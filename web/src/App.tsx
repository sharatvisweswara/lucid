import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider } from "@tanstack/react-router";
import { useState } from "react";
import { useBackendRuntime } from "@/data/runtime-context";
import { router } from "./router";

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

/** App root: rebuilds the query client whenever the active backend endpoint changes. */
export function App() {
  const { endpointKey } = useBackendRuntime();
  const [queryClient, setQueryClient] = useState(() => buildQueryClient());

  // Rebuild the query client (dropping cached data from the old backend) when the
  // endpoint changes. Adjusting state during render rather than in an effect.
  const [syncedKey, setSyncedKey] = useState(endpointKey);
  if (syncedKey !== endpointKey) {
    setSyncedKey(endpointKey);
    setQueryClient(buildQueryClient());
  }

  return (
    <QueryClientProvider client={queryClient} key={endpointKey}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  );
}
