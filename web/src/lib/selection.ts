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
