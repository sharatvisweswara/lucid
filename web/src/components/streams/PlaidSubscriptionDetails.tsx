import type { Stream } from "@/data/types";

export function PlaidSubscriptionDetails({ stream }: { stream: Pick<Stream, "title" | "selected_accounts"> }) {
  const accounts = stream.selected_accounts;
  return <>
    <h3 className="break-words text-body font-semibold text-on-surface">
      {stream.title?.trim() || "Plaid connection"}
    </h3>
    {accounts?.length ? (
      <ul aria-label="Selected accounts" role="list" className="mt-1.5 list-disc space-y-1 pl-4 text-body-dense text-on-surface-variant marker:text-outline">
        {accounts.map((account, index) => (
          <li key={index} className="break-words">
            {account.name.trim() || "Selected account"}
            {account.last_four && <span className="whitespace-nowrap text-caption text-muted-foreground">
              <span aria-hidden="true"> · •• </span>
              <span className="sr-only"> ending in </span>
              {account.last_four}
            </span>}
          </li>
        ))}
      </ul>
    ) : <p className="mt-1 text-small text-muted-foreground">
      {accounts ? "No accounts selected." : "Selected account details unavailable."}
    </p>}
  </>;
}

export function PlaidRetryTime({ stream }: { stream: Pick<Stream, "enabled" | "retry_at"> & Partial<Pick<Stream, "last_error">> }) {
  if (!stream.enabled || !stream.retry_at) return null;
  const at = new Date(stream.retry_at);
  if (!Number.isFinite(at.getTime())) return null;
  return <p className="mt-1 text-caption text-muted-foreground">
    {stream.last_error ? "Eligible for automatic retry after" : "Eligible for next automatic sync after"}{" "}
    <time dateTime={at.toISOString()}>{at.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "long" })}</time>.
  </p>;
}
