import { useNavigate } from "@tanstack/react-router";

export function usePatchSearch() {
  const navigate = useNavigate();
  return (
    patch: Record<string, string | undefined>,
    options?: { replace?: boolean },
  ) => {
    void navigate({
      search: ((prev: Record<string, unknown>) => {
        const next = { ...prev };
        for (const [key, value] of Object.entries(patch)) {
          if (value === undefined) delete next[key];
          else next[key] = value;
        }
        return next;
      }) as never,
      replace: options?.replace,
    });
  };
}
