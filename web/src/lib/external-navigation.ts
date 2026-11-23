/**
 * Opens an external URL only when Hermione is running in its Tauri desktop
 * shell. Browser deployments deliberately retain their native anchor behavior.
 */
export function isTauriRuntime(): boolean {
  return "__TAURI_INTERNALS__" in globalThis;
}

/** The desktop opener must never receive arbitrary source-provided schemes. */
export function isExternalUrl(url: string): boolean {
  try {
    return ["http:", "https:", "mailto:"].includes(new URL(url).protocol);
  } catch {
    return false;
  }
}

export async function openExternalUrl(url: string): Promise<boolean> {
  if (!isExternalUrl(url) || !isTauriRuntime()) {
    return false;
  }

  const { openUrl } = await import("@tauri-apps/plugin-opener");
  await openUrl(url);
  return true;
}
