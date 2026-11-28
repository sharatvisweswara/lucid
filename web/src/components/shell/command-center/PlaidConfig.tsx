import { useCallback, useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, CircleDollarSign, CreditCard, Landmark, PiggyBank, Plus, Wallet } from "lucide-react";
import { Button } from "@/components/ui/button";
import { dataClient } from "@/data";
import { queryKeys, useStreams } from "@/data/hooks";
import { isTauriRuntime, openExternalUrl } from "@/lib/external-navigation";

import "./plaid-account-picker.css";

const eligibleTypes = new Set(["depository", "credit", "loan"]);
const maxAccounts = 20;

function accountIcon(type: string, subtype: string | null) {
  if (type === "credit") return CreditCard;
  if (type === "loan") return CircleDollarSign;
  if (subtype === "savings") return PiggyBank;
  return type === "depository" ? Landmark : Wallet;
}

export function PlaidConfig({ onIngested }: { onIngested: () => void }) {
  const qc = useQueryClient();
  const streams = useStreams();
  const connections = streams.data?.filter((stream) => stream.kind === "plaid") ?? [];
  const [repairId, setRepairId] = useState("");
  const [handoff, setHandoff] = useState<{ id: string; url: string } | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [openError, setOpenError] = useState(false);
  const submitting = useRef(false);
  const notified = useRef(false);
  const config = useQuery({
    queryKey: ["plaid-config"], queryFn: () => dataClient.getPlaidConfig(), retry: false,
  });
  const status = useQuery({
    queryKey: ["plaid-setup", handoff?.id], enabled: !!handoff,
    queryFn: () => dataClient.getPlaidSetup(handoff!.id), retry: false,
    refetchInterval: (query) => !query.state.error
      && ["pending", "discovering", "saving"].includes(query.state.data?.status ?? "pending") ? 1000 : false,
  });
  const state = status.data?.status;
  const choosingAccounts = state === "select_accounts" && !status.isError;
  const accounts = status.data?.accounts ?? [];
  const eligible = accounts.filter((account) => eligibleTypes.has(account.type));
  const chosen = eligible.filter((account) => selected.includes(account.id)).map((account) => account.id);
  const ended = state === "cancelled" || state === "failed" || state === "expired";
  const missing = status.error && "status" in status.error && status.error.status === 404;

  const start = useMutation({
    mutationFn: () => dataClient.startPlaidSetup(repairId ? { stream_id: repairId } : {}),
    onSuccess: (value) => {
      const previous = connections.find((connection) => connection.id === repairId)?.config?.account_ids;
      setSelected(Array.isArray(previous) ? previous.filter((id): id is string => typeof id === "string") : []);
      setOpenError(false);
      setHandoff(value);
      void qc.invalidateQueries({ queryKey: ["plaid-setup", value.id] });
      notified.current = false;
    },
    onSettled: () => { submitting.current = false; },
  });
  const activate = useMutation({
    mutationFn: () => dataClient.activatePlaidSetup(handoff!.id, chosen),
    onSuccess: () => finish(),
    onSettled: () => { submitting.current = false; },
  });
  const cancel = useMutation({
    mutationFn: () => dataClient.cancelPlaidSetup(handoff!.id),
    onSuccess: reset,
    onSettled: () => { submitting.current = false; },
  });

  const finish = useCallback(() => {
    if (notified.current) return;
    notified.current = true;
    void qc.invalidateQueries({ queryKey: queryKeys.streams });
    void qc.invalidateQueries({ queryKey: ["inbox"] });
    void qc.invalidateQueries({ queryKey: ["library"] });
    onIngested();
  }, [qc, onIngested]);

  useEffect(() => {
    if (state === "completed") finish();
  }, [state, finish]);

  function reset() {
    setHandoff(null);
    setSelected([]);
    start.reset();
    activate.reset();
    cancel.reset();
  }

  function submit(action: () => void) {
    if (submitting.current) return;
    submitting.current = true;
    action();
  }

  async function openBrowser() {
    if (!handoff) return;
    setOpenError(false);
    try {
      if (!await openExternalUrl(handoff.url)) setOpenError(true);
    } catch { setOpenError(true); }
  }

  return <div className={choosingAccounts ? "plaid-picker space-y-2" : "space-y-4"}>
    {!choosingAccounts && <p className="font-body text-body-sm text-on-surface-variant">
      Sign in to your bank through Plaid in your browser, then choose which accounts to sync in Lucid.
    </p>}
    {config.isLoading && <p role="status">Checking Plaid setup…</p>}
    {config.isError && <p role="alert">Could not check the backend’s Plaid configuration. <button className="underline" onClick={() => void config.refetch()}>Retry</button></p>}
    {config.data && !config.data.configured && <p role="status">Configure Plaid on your backend before connecting a bank.</p>}
    {config.data?.configured && <p className={choosingAccounts ? "plaid-picker-environment" : "text-body-sm text-on-surface-variant"}>
      {config.data.environment === "sandbox" ? "Sandbox · Simulated bank data" : "Production · Real bank data"}
    </p>}
    {!handoff && <>
      {connections.length > 0 && <label className="block space-y-1 font-label text-caption">
        <span>Bank connection</span>
        <select value={repairId} className="h-10 w-full rounded-md border border-outline-variant bg-surface px-3"
          disabled={start.isPending} onChange={(event) => setRepairId(event.target.value)}>
          <option value="">Connect another bank</option>
          {connections.map((stream) => <option key={stream.id} value={stream.id}>Reconnect {stream.title || "bank"}</option>)}
        </select>
      </label>}
      <Button disabled={!config.data?.configured || start.isPending} onClick={() => submit(() => start.mutate())}>
        {start.isPending ? "Preparing connection…" : repairId ? "Reconnect bank" : "Connect a bank"}
      </Button>
    </>}
    {start.isError && <p role="alert">Could not start Plaid Link. Check the backend connection and try again.</p>}
    {handoff && !status.isError && !ended && <>
      {(state === undefined || state === "pending" || state === "discovering") && <>
        {isTauriRuntime()
          ? <Button onClick={() => void openBrowser()}>{state === "discovering" ? "Reopen bank connection" : "Continue in browser"}</Button>
          : <Button asChild><a href={handoff.url} target="_blank" rel="noopener noreferrer">{state === "discovering" ? "Reopen bank connection" : "Continue in browser"}</a></Button>}
        <p role="status">{state === "discovering" ? "Checking shared accounts. If the browser reported a connection error, reopen it to retry."
          : "After bank sign-in, return here to finish setup."}</p>
        {openError && <p role="alert">Could not open your default browser. Check your browser settings and try again.</p>}
      </>}
      {state === "saving" && <p role="status">Saving your bank connection…</p>}
      {choosingAccounts && <fieldset className="plaid-picker-fieldset" disabled={activate.isPending || cancel.isPending}>
        <legend className="plaid-picker-title">Choose accounts to sync</legend>
        <p className="plaid-picker-intro">Select the accounts you want Lucid to sync.</p>
        <div className="plaid-picker-grid">
          {accounts.map((account) => {
            const supported = eligibleTypes.has(account.type);
            const checked = chosen.includes(account.id);
            const Illustration = accountIcon(account.type, account.subtype);
            const Marker = checked ? Check : Plus;
            return <label key={account.id} className="plaid-account-tile">
              <input className="sr-only" type="checkbox" checked={checked}
                disabled={!supported || (!checked && chosen.length >= maxAccounts)}
                onChange={(event) => {
                  const include = event.currentTarget.checked;
                  setSelected((ids) => include ? [...ids, account.id] : ids.filter((id) => id !== account.id));
                }} />
              <Illustration className="plaid-account-art" preserveAspectRatio="none" strokeWidth={0.9} aria-hidden="true" />
              <span className="plaid-account-marker" aria-hidden="true"><Marker size={16} strokeWidth={2.4} /></span>
              <span className="plaid-account-name">{account.name || "Account"}</span>
              <span className="plaid-account-detail">
                {[account.last_four, account.currency, supported ? null : "Transactions unavailable"].filter(Boolean).join(" · ")}
              </span>
            </label>;
          })}
        </div>
        {!eligible.length && <p role="status">No eligible accounts were shared. Cancel this connection to choose a different account.</p>}
        {eligible.length > maxAccounts && <p className="text-caption" role="status">{chosen.length} selected · Choose up to {maxAccounts} accounts.</p>}
        <Button className="plaid-picker-start" disabled={!chosen.length || chosen.length > maxAccounts || activate.isPending}
          onClick={() => submit(() => activate.mutate())}>
          {activate.isPending ? "Starting sync…" : "Start sync"}
        </Button>
        {activate.isError && <p role="alert">Could not start sync. Check your selection and retry.</p>}
      </fieldset>}
    </>}
    {status.isError && !missing && <p role="alert">Could not check this connection. <button className="underline" onClick={() => void status.refetch()}>Retry status</button></p>}
    {state === "failed" && <p role="alert">Plaid may already have created this bank connection.
      Check Plaid Portal or your bank before abandoning this attempt.</p>}
    {state === "expired" && <>
      <p role="status">Your setup link expired. Resume to get a fresh link.</p>
      <Button disabled={start.isPending || cancel.isPending} onClick={() => submit(() => start.mutate())}>Resume connection</Button>
    </>}
    {(state === "cancelled" || missing) && <p role="status">This connection attempt ended. Start again to connect your bank.</p>}
    {handoff && !repairId && config.data?.environment === "production"
      && ["discovering", "select_accounts", "expired", "failed"].includes(state ?? "") && <p className="text-caption">
        If you cancel after bank authorization, revoke access in Plaid Portal or with your bank.
        Paid Transactions billing can continue until access is revoked.
      </p>}
    {handoff && state !== "completed" && <Button variant="outline" className={choosingAccounts ? "plaid-picker-cancel" : undefined}
      disabled={start.isPending || activate.isPending || cancel.isPending || state === "saving"}
      onClick={() => state === "cancelled" || missing ? reset() : submit(() => cancel.mutate())}>
      {state === "cancelled" || missing ? "Start again" : state === "failed" ? "Abandon this attempt" : "Cancel connection"}
    </Button>}
    {cancel.isError && <p role="alert">Could not cancel this connection. Check the backend and try again.</p>}
  </div>;
}
