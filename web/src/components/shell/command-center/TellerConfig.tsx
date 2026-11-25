import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { dataClient } from "@/data";
import { queryKeys, useStreams } from "@/data/hooks";
import { isTauriRuntime, openExternalUrl } from "@/lib/external-navigation";

export function TellerConfig({ onIngested }: { onIngested: () => void }) {
  const qc = useQueryClient();
  const [historyStart, setHistoryStart] = useState(() => new Date(Date.now() - 30 * 86400000).toISOString().slice(0, 10));
  const [handoff, setHandoff] = useState<{ id: string; url: string } | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [openError, setOpenError] = useState(false);
  const [repairId, setRepairId] = useState("");
  const streams = useStreams();
  const busy = useRef(false);
  const starting = useRef(false);
  const config = useQuery({ queryKey: ["teller-config"], queryFn: () => dataClient.getTellerConfig(), retry: false });
  const status = useQuery({ queryKey: ["teller-setup", handoff?.id], enabled: !!handoff,
    queryFn: () => dataClient.getTellerSetup(handoff!.id), retry: false,
    refetchInterval: (q) => ["pending", "discovering", "saving"].includes(q.state.data?.status ?? "pending") ? 1000 : false,
  });
  const start = useMutation({ mutationFn: () => dataClient.startTellerSetup({ history_start: historyStart, ...(repairId ? { stream_id: repairId } : {}) }),
    onSuccess: (value) => { setHandoff(value); setSelected([]); },
    onSettled: () => { starting.current = false; },
  });
  const activate = useMutation({ mutationFn: () => dataClient.activateTellerSetup(handoff!.id, selected),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: queryKeys.streams }); void qc.invalidateQueries({ queryKey: ["inbox"] }); void qc.invalidateQueries({ queryKey: ["library"] }); onIngested(); },
    onSettled: () => { busy.current = false; },
  });
  const cancel = useMutation({ mutationFn: () => dataClient.cancelTellerSetup(handoff!.id),
    onSettled: () => { setHandoff(null); setSelected([]); start.reset(); activate.reset(); },
  });
  const error = start.error || activate.error || cancel.error || status.error || config.error;
  const state = status.data?.status;
  const terminal = ["failed", "cancelled", "expired"].includes(state ?? "");
  useEffect(() => {
    if (state === "completed") {
      void qc.invalidateQueries({ queryKey: queryKeys.streams });
      onIngested();
    }
  }, [state, qc, onIngested]);

  async function openBrowser() {
    if (!handoff) return;
    setOpenError(false);
    try {
      if (isTauriRuntime()) await openExternalUrl(handoff.url);
      else { window.open(handoff.url, "_blank", "noopener,noreferrer"); setOpenError(true); }
    } catch { setOpenError(true); }
  }
  return <div className="space-y-4">
    <p className="font-body text-body-sm text-on-surface-variant">
      Connect your bank through Teller, then choose the accounts to sync.
      Hermione reads transactions and balances; it cannot move money.
    </p>
    {config.isLoading && <p role="status">Checking bank connection setup…</p>}
    {config.data && !config.data.configured && <p role="status">
      Teller needs setup on your backend before you can connect a bank.
    </p>}
    {!handoff && <>
      {!!streams.data?.some((stream) => stream.kind === "teller") && <label className="block space-y-1 font-label text-caption">
        <span>Bank connection</span><select value={repairId} className="h-10 w-full rounded-md border border-outline-variant bg-surface px-3"
          disabled={start.isPending} onChange={(event) => {
            setRepairId(event.target.value);
            const source = streams.data?.find((stream) => stream.id === event.target.value);
            if (typeof source?.config?.history_start === "string") setHistoryStart(source.config.history_start);
          }}>
          <option value="">Connect another bank</option>
          {streams.data?.filter((stream) => stream.kind === "teller").map((stream) => <option key={stream.id} value={stream.id}>Reconnect {stream.title || "bank"}</option>)}
        </select>
      </label>}
      <label className="block space-y-1 font-label text-caption"><span>Import transactions since</span>
        <Input type="date" required value={historyStart} min="2014-01-01" max={new Date().toISOString().slice(0, 10)}
          onChange={(e) => setHistoryStart(e.target.value)} disabled={start.isPending} />
      </label>
      <Button disabled={!config.data?.configured || start.isPending || !historyStart}
        onClick={() => { if (!starting.current) { starting.current = true; start.mutate(); } }}>{start.isPending ? "Preparing connection…" : repairId ? "Reconnect bank" : "Connect a bank"}</Button>
    </>}
    {handoff && !terminal && state !== "select_accounts" && state !== "completed" && <>
      <Button onClick={() => void openBrowser()} disabled={state === "discovering" || state === "saving"}>Continue in browser</Button>
      <p role="status">{state === "discovering" ? "Checking bank access…" : "Complete the bank connection in your browser, then return here."}</p>
      {openError && <a className="underline" href={handoff.url} target="_blank" rel="noreferrer">Open bank connection again</a>}
    </>}
    {state === "select_accounts" && <fieldset className="space-y-3" disabled={activate.isPending}>
      <legend className="font-label text-body-sm">Choose accounts to sync</legend>
      {status.data?.accounts.map((account) => <label key={account.id} className="flex items-start gap-2 text-body-sm">
        <input type="checkbox" checked={selected.includes(account.id)} disabled={!account.capabilities.transactions || account.status === "closed"}
          onChange={(e) => setSelected((ids) => e.target.checked ? [...ids, account.id] : ids.filter((id) => id !== account.id))} />
        <span>{account.name || "Account"}{account.last_four ? ` · ${account.last_four}` : ""} · {account.currency}
          {account.status === "closed" ? " · Closed" : !account.capabilities.transactions && " · Transactions unavailable"}</span>
      </label>)}
      <Button disabled={!selected.length || selected.length > 20 || activate.isPending}
        onClick={() => { if (!busy.current) { busy.current = true; activate.mutate(); } }}>
        {activate.isPending ? "Validating and queueing sync…" : "Start sync"}
      </Button>
    </fieldset>}
    {terminal && <p role="status">This connection attempt ended. Start again to connect your bank.</p>}
    {handoff && state !== "completed" && <Button variant="outline" disabled={activate.isPending || cancel.isPending}
      onClick={() => cancel.mutate()}>{terminal ? "Start again" : "Cancel connection"}</Button>}
    {error && <p role="alert" className="text-body-sm text-status-failed">{error.message}</p>}
  </div>;
}
