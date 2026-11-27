import { useStreams } from "@/data/hooks";
import { Icon } from "@/components/ui/icon";
import { type ConnectorKind, CONNECTORS } from "./connectors";

interface DataStreamsSectionProps {
  onSelectConnector: (kind: ConnectorKind) => void;
}

const SYNC_LABELS: Record<string, string> = {
  queued: "Sync queued",
  running: "Sync running",
  completed: "Sync completed",
  failed: "Sync failed — check source settings and retry",
  disabled: "Not active",
  idle: "Waiting for sync",
};

const plaidAccountStatus: Record<string, string> = {
  NOT_READY: "Waiting for bank data",
  TRANSACTIONS_UPDATE_STATUS_UNKNOWN: "Waiting for bank data",
  INITIAL_UPDATE_COMPLETE: "Recent transactions available",
  HISTORICAL_UPDATE_COMPLETE: "Transaction history available",
};

export function DataStreamsSection({ onSelectConnector }: DataStreamsSectionProps) {
  const streams = useStreams();
  return (
    <section>
      <div className="mb-3 flex items-center gap-2">
        <Icon name="cable" className="text-xl text-primary" />
        <h3 className="font-display text-title font-semibold text-on-surface">Data Streams</h3>
      </div>

      <div className="mb-3 space-y-2" aria-live="polite">
        {streams.data?.filter((stream) => stream.sync_status && stream.kind !== "teller").map((stream) => (
          <p key={stream.id} className="font-label text-caption text-on-surface-variant">
            {stream.title ?? stream.kind}: {SYNC_LABELS[stream.sync_status ?? "idle"]}
            {stream.sync_coverage && (stream.kind === "plaid" ? (
              <span className="block">{stream.sync_coverage.scan_in_progress
                ? "Bank transaction history is updating"
                : stream.last_success_at ? "Bank transactions checked" : "Waiting for first bank sync"}</span>
            ) : <span className="block">
              Transactions since {stream.sync_coverage.history_start}
              {stream.sync_coverage.scan_in_progress
                ? ` · Import continuing (page ${stream.sync_coverage.next_page})`
                : stream.sync_coverage.checked_before
                  ? ` · Checked before ${stream.sync_coverage.checked_before}`
                  : " · Waiting for first scan"}
            </span>)}
            {stream.sync_coverage?.accounts?.map((account) => <span key={account.id} className="block">
              {account.name}{account.error ? " · Needs attention"
                : account.update_status && plaidAccountStatus[account.update_status]
                  ? ` · ${plaidAccountStatus[account.update_status]}` : ""}
              {account.currency && account.ledger_balance !== null && account.ledger_balance !== undefined && ` · Balance ${account.currency} ${account.ledger_balance}`}
              {account.currency && account.available_balance !== null && account.available_balance !== undefined && ` · Available ${account.currency} ${account.available_balance}`}
              {account.balance_checked_at && ` · Balance checked ${new Date(account.balance_checked_at).toLocaleString()}`}
            </span>)}
          </p>
        ))}
      </div>
      <p className="mb-3 font-label text-micro font-bold uppercase tracking-widest text-outline">
        Available sources
      </p>
      <div className="grid grid-cols-2 gap-3">
        {CONNECTORS.map((connector) => (
          <button
            key={connector.kind}
            type="button"
            onClick={() => onSelectConnector(connector.kind)}
            className="flex flex-col items-center gap-2 rounded-xl border border-outline-variant/30 bg-surface-container-low p-3 text-center transition-colors hover:border-secondary/60 hover:bg-surface-container"
          >
            <span className="flex h-10 w-10 items-center justify-center rounded-lg bg-surface-container-high text-on-surface-variant">
              <Icon name={connector.icon} className="text-xl" />
            </span>
            <span className="font-label text-label-md font-bold text-on-surface">{connector.label}</span>
            <span className="font-label text-micro leading-tight text-on-surface-variant opacity-70">
              {connector.blurb}
            </span>
          </button>
        ))}
      </div>

    </section>
  );
}
