/**
 * Opens an external URL only when Hermione is running in its Tauri desktop
 * shell. Browser deployments deliberately retain their native anchor behavior.
 */
export function isTauriRuntime(): boolean {
  return "__TAURI_INTERNALS__" in globalThis;
}

export async function openExternalUrl(url: string): Promise<boolean> {
  if (!isTauriRuntime()) {
    return false;
  }

  const { openUrl } = await import("@tauri-apps/plugin-opener");
  await openUrl(url);
  return true;
}
