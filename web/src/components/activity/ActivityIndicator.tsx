import { Link } from "@tanstack/react-router";
import { Icon } from "@/components/ui/icon";
import { useActivity } from "@/data/hooks";
import { cn } from "@/lib/utils";

/** Persistent entry point; never equate a failed observation with idle work. */
export function ActivityIndicator() {
  const { data, isError, isPending } = useActivity();
  const activeCount = data?.active.filter((event) => event.status === "running" || event.status === "queued").length ?? 0;
  const interruptedCount = data?.active.filter((event) => event.status === "interrupted").length ?? 0;
  const unavailable = isError || (!isPending && !data);
  const offline = data?.worker_status === "offline";
  const unknown = data?.worker_status === "unknown";
  const label = unavailable ? "Activity unavailable" : isPending ? "Checking activity" : offline ? "Worker offline" : unknown ? "Worker status unknown" : interruptedCount > 0 ? `${interruptedCount} interrupted` : activeCount > 0 ? `${activeCount}${activeCount === 50 ? "+" : ""} active` : "Activity";

  return (
    <Link
      to="/activity"
      aria-label={`${label}. Open activity stream`}
      title={unavailable ? "Activity could not refresh. Open to retry." : "See source syncs, processing stages and outcomes"}
      className={cn(
        "inline-flex h-8 shrink-0 items-center gap-1.5 rounded-lg px-2 font-label text-caption hover:bg-surface-container-high",
        unavailable || offline || unknown || interruptedCount > 0 ? "text-status-failed" : activeCount > 0 ? "text-secondary" : "text-on-surface-variant",
      )}
    >
      <Icon name={unavailable || offline || unknown || interruptedCount > 0 ? "warning" : activeCount > 0 ? "progress_activity" : "monitoring"} className={cn("text-base", activeCount > 0 && !unavailable && !offline && !unknown && interruptedCount === 0 && "animate-spin motion-reduce:animate-none")} />
      <span className="hidden lg:inline">{label}</span>
    </Link>
  );
}
