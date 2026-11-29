/** A transport retry reuses the same key for its logical submission. */
export function idempotencyKey() {
  return globalThis.crypto?.randomUUID?.() ?? `lucid-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}
