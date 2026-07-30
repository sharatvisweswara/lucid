import { useCallback, useMemo, useState } from "react";
import {
  reconcileSelection,
  selectVisibleRange,
  toggleSelection,
} from "@/lib/selection";

export function useInboxMultiSelection(visibleIds: readonly string[]) {
  const [ids, setIds] = useState<Set<string>>(() => new Set());
  const [anchorId, setAnchorId] = useState<string | null>(null);
  const visibleKey = visibleIds.join("\u0000");
  const [previousVisibleKey, setPreviousVisibleKey] = useState(visibleKey);
  const visibleIdSet = useMemo(() => new Set(visibleIds), [visibleIds]);

  if (visibleKey !== previousVisibleKey) {
    const next = reconcileSelection(ids, anchorId, visibleIdSet);
    setPreviousVisibleKey(visibleKey);
    setIds(next.ids);
    setAnchorId(next.anchorId);
  }

  const selection = reconcileSelection(ids, anchorId, visibleIdSet);

  const toggle = useCallback((id: string) => {
    setIds((current) => toggleSelection(reconcileSelection(current, anchorId, visibleIdSet).ids, id));
    setAnchorId(id);
  }, [anchorId, visibleIdSet]);

  const selectRange = useCallback(
    (id: string) => {
      const rangeAnchorId = selection.anchorId;
      if (!rangeAnchorId) {
        toggle(id);
        return;
      }
      setIds((current) => new Set([
        ...reconcileSelection(current, anchorId, visibleIdSet).ids,
        ...selectVisibleRange(visibleIds, rangeAnchorId, id, (value) => value),
      ]));
    },
    [anchorId, selection.anchorId, toggle, visibleIdSet, visibleIds],
  );

  const clear = useCallback(() => {
    setIds(new Set());
    setAnchorId(null);
  }, []);

  return { ...selection, toggle, selectRange, clear };
}
