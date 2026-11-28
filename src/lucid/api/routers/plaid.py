"""External browser Plaid Link handoff; operator credentials stay on the backend."""

import secrets
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy.exc import IntegrityError

from lucid.api.errors import APIError
from lucid.api.routers.streams import _to_model
from lucid.api.schemas import StreamModel
from lucid.config import settings
from lucid.ingest.streams.plaid_client import PlaidError, profile
from lucid.streams import plaid_setup as setups
from lucid.streams.queue import SyncQueueError

router = APIRouter(prefix="/streams/plaid")


class StartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stream_id: UUID | None = None


class BrowserRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    capability: SecretStr = Field(min_length=32, max_length=128)


class CompleteRequest(BrowserRequest):
    public_token: SecretStr | None = Field(default=None, max_length=2048)


class SelectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    account_ids: list[str] = Field(min_length=1, max_length=20)


def error(exc):
    errors = {
        "configuration_required": (
            503,
            "Configure Plaid credentials and the OAuth return URL on the backend.",
        ),
        "configuration_changed": (
            409,
            "Restore the Plaid client and environment for this connection.",
        ),
        "setup_expired": (409, "This connection attempt expired. Start again in Lucid."),
        "exchange_uncertain": (
            409,
            "Check the unconfirmed exchange in Plaid before starting another connection.",
        ),
        "invalid_selection": (400, "Choose eligible accounts from this Plaid connection."),
        "item_removed": (409, "Plaid no longer has this connection. Connect it as a new bank."),
        "poll_running": (409, "A sync is running. Retry after it finishes."),
        "authentication": (400, "Bank access needs attention. Reconnect through Plaid Link."),
    }
    code = str(exc)
    status, message = errors.get(
        code, (400, "Could not validate bank access. Retry the connection.")
    )
    return APIError("plaid_" + code, message, status)


@router.get("/config")
async def configuration():
    try:
        profile()
        configured = True
    except PlaidError:
        configured = False
    return {"configured": configured, "environment": settings.plaid_environment}


@router.post("/connect")
async def start(body: StartRequest, response: Response):
    try:
        record, capability = await setups.create(body.stream_id)
    except PlaidError as exc:
        raise error(exc) from None
    response.headers["Cache-Control"] = "no-store"
    return {
        "id": record.id,
        "url": f"/api/streams/plaid/browser/enroll#{capability}",
        "expires_in_seconds": max(1, int((record.expires_at - datetime.now(UTC)).total_seconds())),
    }


@router.get("/connect/{setup_id}")
async def status(setup_id: str):
    try:
        record = await setups.get(setup_id)
    except PlaidError as exc:
        raise error(exc) from None
    if record is None:
        raise APIError("not_found", "Connection attempt not found.", 404)
    return record


@router.delete("/connect/{setup_id}")
async def cancel(setup_id: str):
    try:
        await setups.cancel(setup_id)
    except PlaidError as exc:
        raise error(exc) from None
    return Response(status_code=204)


@router.post("/connect/{setup_id}/activate", response_model=StreamModel)
async def activate(setup_id: str, body: SelectRequest):
    try:
        stream = await setups.activate(setup_id, body.account_ids)
    except PlaidError as exc:
        raise error(exc) from None
    except SyncQueueError as exc:
        raise APIError("sync_queue_unavailable", str(exc), 503) from None
    except IntegrityError:
        raise APIError("stream_exists", "This Plaid Item is already connected.", 409) from None
    return _to_model(stream, sync_status="queued")


def browser_headers(nonce):
    host = {"sandbox": "sandbox.plaid.com", "production": "production.plaid.com"}[
        settings.plaid_environment
    ]
    return {
        "Cache-Control": "no-store",
        "Referrer-Policy": "no-referrer",
        "Content-Security-Policy": "default-src 'none'; base-uri 'none'; form-action 'none'; "
        f"frame-ancestors 'none'; connect-src 'self' https://{host}; "
        f"frame-src https://cdn.plaid.com; script-src 'nonce-{nonce}' https://cdn.plaid.com; "
        f"style-src 'nonce-{nonce}'; style-src-attr 'unsafe-inline'; "
        "img-src data: https://cdn.plaid.com",
    }


@router.get("/browser/enroll", include_in_schema=False)
async def page():
    nonce = secrets.token_urlsafe(24)
    return HTMLResponse(
        "<!doctype html><html lang=en><meta charset=utf-8>"
        "<meta name=viewport content='width=device-width,initial-scale=1'>"
        "<title>Connect your bank — Lucid</title>"
        "<p id=status aria-live=polite>Preparing Plaid Link…</p>"
        "<button id=open hidden>Open Plaid Link</button>"
        f"<script nonce='{nonce}' src='/api/streams/plaid/browser/app.js'></script></html>",
        headers=browser_headers(nonce),
    )


@router.get("/browser/app.js", include_in_schema=False)
async def script():
    return Response(
        BROWSER_SCRIPT, media_type="application/javascript", headers={"Cache-Control": "no-store"}
    )


@router.post("/browser/config", include_in_schema=False)
async def browser_config(body: BrowserRequest, request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    try:
        profile()
    except PlaidError as exc:
        raise error(exc) from None
    redirect = settings.plaid_redirect_uri
    if redirect:
        # Compare with the actual serving origin; never put a callback capability
        # on another origin. The browser will need its sessionStorage on return.
        from urllib.parse import urlsplit

        uri = urlsplit(redirect)
        if request.url.scheme != uri.scheme or request.url.netloc != uri.netloc:
            raise error(PlaidError("configuration_required"))
    try:
        return await setups.browser_config(body.capability.get_secret_value())
    except PlaidError as exc:
        raise error(exc) from None


@router.post("/browser/complete", include_in_schema=False)
async def complete(body: CompleteRequest):
    try:
        await setups.complete(
            body.capability.get_secret_value(),
            body.public_token.get_secret_value() if body.public_token else None,
        )
    except PlaidError as exc:
        raise error(exc) from None
    return {"status": "select_accounts"}


BROWSER_SCRIPT = """
(async function () {
  const nonce = document.currentScript.nonce;
  const status = document.querySelector("#status");
  const button = document.querySelector("#open");
  const key = "lucid.plaid.setup";
  const callback = new URL(location.href).searchParams.has("oauth_state_id");
  const redirectUrl = callback ? location.href : null;
  const cap = location.hash.slice(1) || (callback && sessionStorage.getItem(key));
  history.replaceState(null, "", location.pathname);
  async function post(path, fields) {
    const response = await fetch("/api/streams/plaid/browser/" + path, {
      method: "POST", cache: "no-store", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({...fields, capability: cap})
    });
    if (!response.ok) throw Error();
    return response.json();
  }
  function finished() {
    sessionStorage.removeItem(key);
    button.hidden = true;
    status.textContent = "Bank connected. Return to Lucid to choose accounts and start sync.";
  }
  try {
    if (!cap) throw Error();
    sessionStorage.setItem(key, cap);
    const config = await post("config", {});
    if (config.status === "select_accounts") { finished(); return; }
    const sdk = document.createElement("script");
    sdk.nonce = nonce;
    sdk.src = "https://cdn.plaid.com/link/v2/stable/link-initialize.js";
    await new Promise((ok, fail) => {
      sdk.onload = ok; sdk.onerror = fail; document.head.append(sdk);
    });
    const link = Plaid.create({
      token: config.link_token,
      ...(redirectUrl ? {receivedRedirectUri: redirectUrl} : {}),
      onSuccess: async publicToken => {
        button.hidden = true;
        try { await post("complete", {public_token: publicToken || null}); finished(); }
        catch { status.textContent = "Return to Lucid to retry this connection."; }
      },
      onExit: () => { status.textContent = "Return to Lucid to continue or cancel."; }
    });
    status.textContent = "Continue in Plaid Link.";
    button.hidden = false;
    button.onclick = () => link.open();
    link.open();
  } catch {
    status.textContent = "Could not open this connection. Return to Lucid and retry.";
  }
})();
"""
