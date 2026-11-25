"""Teller acquisition/setup boundary; browser handoff adapted from Lucid."""

from datetime import UTC, date, datetime
from uuid import UUID

from fastapi import APIRouter
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from sqlalchemy.exc import IntegrityError

from hermione.api.errors import APIError
from hermione.api.routers.streams import _to_model
from hermione.api.schemas import StreamModel
from hermione.ingest.streams.teller_client import TellerError, tls_context
from hermione.streams.queue import SyncQueueError
from hermione.streams.teller_setup import public_status, setups

router = APIRouter(prefix="/streams/teller")


class StartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    history_start: date
    stream_id: UUID | None = None

    @field_validator("history_start")
    @classmethod
    def history(cls, value):
        if not date(2014, 1, 1) <= value <= datetime.now(UTC).date():
            raise ValueError("Choose a history start date from 2014 through today.")
        return value


class BrowserRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    capability: SecretStr = Field(min_length=32, max_length=128)


class CompleteRequest(BrowserRequest):
    access_token: SecretStr = Field(min_length=1, max_length=1024)


class SelectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    account_ids: list[str] = Field(min_length=1, max_length=20)


def error(exc):
    code = "teller_setup_failed"
    if exc.code in {"configuration_required", "certificate_unavailable"}:
        return APIError(
            code, "Teller needs setup on the backend before you can connect a bank.", 503
        )
    if exc.code == "setup_expired":
        return APIError(
            code, "This connection attempt expired or was already used. Start again.", 409
        )
    if exc.code == "authentication":
        return APIError(code, "Bank access was denied. Reconnect with Teller and retry.", 400)
    if exc.code == "invalid_selection":
        return APIError(code, "Choose eligible accounts from this connection attempt.", 400)
    return APIError(code, "Could not validate the bank connection. Check access and retry.", 400)


@router.get("/config")
async def configuration():
    try:
        tls_context()
        configured = True
    except TellerError:
        configured = False
    return {"configured": configured}


@router.post("/connect")
async def start(body: StartRequest):
    try:
        record, capability = await setups.create(body.history_start.isoformat(), body.stream_id)
    except TellerError as exc:
        raise error(exc) from None
    return {
        "id": record.id,
        "url": f"/api/streams/teller/browser/enroll#{capability}",
        "expires_in_seconds": 300,
    }


@router.get("/connect/{setup_id}")
async def status(setup_id: str):
    record = await setups.get(setup_id)
    if not record:
        raise APIError("not_found", "Connection attempt not found. Start again.", 404)
    return public_status(record)


@router.delete("/connect/{setup_id}")
async def cancel(setup_id: str):
    try:
        await setups.cancel(setup_id)
    except TellerError as exc:
        raise error(exc) from None
    return Response(status_code=204)


@router.post("/connect/{setup_id}/activate", response_model=StreamModel)
async def activate(setup_id: str, body: SelectRequest):
    try:
        stream = await setups.activate(setup_id, body.account_ids)
    except TellerError as exc:
        raise error(exc) from None
    except IntegrityError:
        raise APIError(
            "stream_exists", "This Teller enrollment is already connected.", 409
        ) from None
    except SyncQueueError as exc:
        raise APIError("sync_queue_unavailable", str(exc), 503) from None
    except TimeoutError:
        raise APIError(
            "source_validation_failed", "Bank validation timed out. Start again.", 400
        ) from None
    return _to_model(stream, sync_status="queued")


def headers():
    return {
        "Cache-Control": "no-store",
        "Referrer-Policy": "no-referrer",
        "Content-Security-Policy": "default-src 'none'; base-uri 'none'; form-action 'none'; "
        "frame-ancestors 'none'; connect-src 'self' https://teller.io https://*.teller.io; "
        "frame-src https://teller.io https://*.teller.io; "
        "script-src 'self' https://cdn.teller.io; style-src 'unsafe-inline'",
    }


@router.get("/browser/enroll", include_in_schema=False)
async def page():
    return HTMLResponse(
        "<!doctype html><meta charset=utf-8><title>Connect your bank — Hermione</title>"
        '<p id="status">Preparing bank connection…</p>'
        '<script src="/api/streams/teller/browser/app.js"></script>',
        headers=headers(),
    )


@router.get("/browser/app.js", include_in_schema=False)
async def script():
    return Response(BROWSER_SCRIPT, media_type="application/javascript", headers=headers())


@router.post("/browser/config", include_in_schema=False)
async def browser_config(body: BrowserRequest):
    record = await setups.by_capability(body.capability.get_secret_value())
    if not record or record.status != "pending":
        raise error(TellerError("setup_expired"))
    return {
        "application_id": record.application_id,
        "environment": record.environment,
        "products": ["transactions", "balance"],
        "enrollment_id": record.enrollment_id,
    }


@router.post("/browser/complete", include_in_schema=False)
async def complete(body: CompleteRequest):
    try:
        await setups.complete(
            body.capability.get_secret_value(), body.access_token.get_secret_value()
        )
    except TellerError as exc:
        raise error(exc) from None
    except TimeoutError:
        raise APIError(
            "source_validation_failed", "Bank validation timed out. Start again.", 400
        ) from None
    return {"status": "select_accounts"}


# Same fragment/capability pattern as Lucid's teller.py browser bridge. The
# third-party widget is isolated from Hermione's reader and desktop webview.
BROWSER_SCRIPT = """
const cap=location.hash.slice(1);history.replaceState(null,'',location.pathname);
const status=document.querySelector('#status');
async function api(path,body){const r=await fetch('/api/streams/teller/browser/'+path,
{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({...body,capability:cap})});
if(!r.ok)throw Error();return r.json();}
(async()=>{try{if(!cap)throw Error();const config=await api('config',{});
const s=document.createElement('script');s.src='https://cdn.teller.io/connect/connect.js';
s.onerror=()=>{status.textContent='Could not load Teller. Return to Hermione and try again.'};
s.onload=()=>{try{TellerConnect.setup({applicationId:config.application_id,
environment:config.environment,products:config.products,enrollmentId:config.enrollment_id||undefined,
onSuccess:async enrollment=>{
try{await api('complete',{access_token:enrollment.accessToken});
status.textContent='Bank connected. Return to Hermione to choose accounts and start sync.';}
catch(_){status.textContent='Could not validate access. Return to Hermione and try again.'}},
onExit:()=>{status.textContent='Return to Hermione to continue or cancel.'},
onFailure:()=>{status.textContent='Teller could not connect. Return to Hermione and try again.'}
}).open();}catch(_){status.textContent='Could not open Teller. Return to Hermione and retry.'}};
document.head.append(s);}catch(_){
status.textContent='This connection link is invalid or expired. Start again in Hermione.'}})();
"""
