import type { ActivityStatus } from "@/data/types";

export const activityStatuses: Record<ActivityStatus, { label: string; icon: string; color: string }> = {
  queued: { label: "Queued", icon: "schedule", color: "text-on-surface-variant" },
  running: { label: "Running", icon: "progress_activity", color: "text-secondary" },
  succeeded: { label: "Completed", icon: "check_circle", color: "text-secondary" },
  failed: { label: "Failed", icon: "error", color: "text-status-failed" },
  skipped: { label: "Skipped", icon: "skip_next", color: "text-on-surface-variant" },
  cancelled: { label: "Cancelled", icon: "cancel", color: "text-on-surface-variant" },
  interrupted: { label: "Interrupted", icon: "pause_circle", color: "text-status-failed" },
};

export function activityDuration(milliseconds: number | null) {
  if (milliseconds === null) return null;
  if (milliseconds < 1000) return "<1s";
  const seconds = Math.round(milliseconds / 1000);
  if (seconds < 60) return `${seconds}s`;
  return `${Math.floor(seconds / 60)}m ${seconds % 60}s`;
}

export function activityTime(value: string) {
  return new Date(value).toLocaleString(undefined, {
    month: "short", day: "numeric", hour: "numeric", minute: "2-digit", second: "2-digit",
  });
}

export function activityCountLabel(key: string) {
  return key.replaceAll("_", " ");
}
