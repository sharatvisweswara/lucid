export function selectAdjacentId<T>(
  items: readonly T[],
  currentId: string | null,
  getId: (item: T) => string,
): string | null {
  if (items.length === 0) return null;

  const idx = items.findIndex((item) => getId(item) === currentId);
  if (idx < 0) return null;

  if (idx < items.length - 1) return getId(items[idx + 1]!);
  if (idx > 0) return getId(items[idx - 1]!);
  return null;
}

export function toggleSelection(ids: ReadonlySet<string>, id: string): Set<string> {
  const next = new Set(ids);
  if (next.has(id)) next.delete(id);
  else next.add(id);
  return next;
}

export function selectVisibleRange<T>(
  items: readonly T[],
  anchorId: string,
  targetId: string,
  getId: (item: T) => string,
): string[] {
  const anchorIndex = items.findIndex((item) => getId(item) === anchorId);
  const targetIndex = items.findIndex((item) => getId(item) === targetId);
  if (anchorIndex < 0 || targetIndex < 0) return [];

  const start = Math.min(anchorIndex, targetIndex);
  const end = Math.max(anchorIndex, targetIndex);
  return items.slice(start, end + 1).map(getId);
}

export function reconcileSelection(
  ids: ReadonlySet<string>,
  anchorId: string | null,
  visibleIds: ReadonlySet<string>,
): { ids: Set<string>; anchorId: string | null } {
  const nextIds = new Set([...ids].filter((id) => visibleIds.has(id)));
  return { ids: nextIds, anchorId: anchorId && visibleIds.has(anchorId) ? anchorId : null };
}

export function selectNextVisibleIdAfterRemoval<T>(
  items: readonly T[],
  currentId: string | null,
  removedIds: ReadonlySet<string>,
  getId: (item: T) => string,
): string | null {
  if (!currentId || !removedIds.has(currentId)) return currentId;

  const index = items.findIndex((item) => getId(item) === currentId);
  if (index < 0) return null;
  for (let i = index + 1; i < items.length; i += 1) {
    const id = getId(items[i]!);
    if (!removedIds.has(id)) return id;
  }
  for (let i = index - 1; i >= 0; i -= 1) {
    const id = getId(items[i]!);
    if (!removedIds.has(id)) return id;
  }
  return null;
}
