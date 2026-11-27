const capability = location.hash.slice(1);
history.replaceState(null, "", location.pathname);
const get = (id) => document.getElementById(id);
let link = null;
let state = null;
async function api(path, body) {
  const response = await fetch(path, {
    method: body === undefined ? "GET" : "POST",
    headers: {"X-Spike-Key": capability, "Content-Type": "application/json"},
    ...(body === undefined ? {} : {body: JSON.stringify(body)}),
  });
  const data = await response.json();
  if (!response.ok) throw Error(data.error || "Request failed");
  return data;
}
function render(data) {
  state = data;
  get("mode").textContent = data.environment === "production"
    ? "REAL BANK DATA — use only with the free Trial enabled. One bank connection can consume one of its 10 lifetime slots."
    : "SANDBOX — simulated bank data; no real-bank connection slots used.";
  get("connect").disabled = data.connected || data.exchange_uncertain;
  get("accounts").hidden = !data.connected;
  get("selection").hidden = !data.connected || !!data.selected;
  get("sync").hidden = !data.selected;
  get("status").textContent = data.exchange_uncertain ? "Connection outcome is uncertain. Stop and inspect saved state before trying again." : data.connected ? "Connection saved securely; reuse it for all further reads." : "Ready to connect.";
  get("account").replaceChildren();
  for (const row of data.accounts.filter((r) => ["depository", "credit", "loan"].includes(r.type))) {
    const option = document.createElement("option");
    option.value = row.account_id;
    option.textContent = `${row.name}${row.mask ? " · " + row.mask : ""} (${row.type})`;
    get("account").append(option);
  }
  get("select").disabled = !get("account").options.length;
  get("result").textContent = JSON.stringify({
    transactions: data.transaction_count, observations: data.observation_count,
    last_sync: data.last_sync, preview: data.preview,
  }, null, 2);
}
async function perform(button, task) {
  get("error").textContent = "";
  button.disabled = true;
  try { render(await task()); }
  catch (error) {
    get("error").textContent = error.message;
    try { render(await api("/status")); } catch { /* Keep the original error. */ }
  }
  finally { button.disabled = button.id === "connect" && (state?.connected || state?.exchange_uncertain); }
}
get("connect").onclick = async () => {
  const button = get("connect");
  button.disabled = true;
  get("error").textContent = "";
  try {
    if (!window.Plaid) throw Error("Plaid’s sign-in script is unavailable. Check connectivity before retrying.");
    const token = await api("/link", {});
    link?.destroy();
    link = Plaid.create({token: token.link_token,
      onSuccess: async (publicToken) => {
        await perform(button, () => api("/exchange", {public_token: publicToken}));
      },
      onExit: () => { button.disabled = !!(state?.connected || state?.exchange_uncertain); },
    });
    link.open();
  } catch (error) { get("error").textContent = error.message; button.disabled = false; }
};
get("accounts").onclick = () => perform(get("accounts"), () => api("/accounts", {}));
get("select").onclick = () => perform(get("select"), () => api("/select", {account_id: get("account").value}));
get("sync").onclick = () => perform(get("sync"), () => api("/sync", {}));
(async () => {
  try {
    render(await api("/status"));
    const script = document.createElement("script");
    script.src = "https://cdn.plaid.com/link/v2/stable/link-initialize.js";
    script.onerror = () => { get("error").textContent = "Plaid’s sign-in script could not load. Bank sign-in has not started."; get("connect").disabled = true; };
    document.head.append(script);
  } catch (error) { get("error").textContent = error.message + ". Reopen the complete local URL printed by the spike."; }
})();
