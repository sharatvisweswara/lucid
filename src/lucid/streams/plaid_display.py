"""Institution title and selected-account labels for the existing Plaid Item."""

import argparse
import asyncio
import json
import logging
import re
import uuid

from lucid.db import async_session
from lucid.ingest.streams import plaid_client as plaid
from lucid.models.knowledge import Stream, StreamKind
from lucid.secrets import reveal_encrypted_secret
from lucid.streams.plaid_scope import production_binding_matches
from lucid.streams.service import stream_poll_lock

FALLBACK_TITLE = "Bank connection"


def selected_accounts(stream):
    config = stream.config or {}
    saved = (config.get("display") or {}).get("accounts") or {}
    history = (stream.cursor or {}).get("accounts") or {}
    return [
        {
            "name": (saved.get(key) or {}).get("name")
            or plaid.display_label((history.get(key) or {}).get("name"))
            or "Selected account",
            "last_four": (saved.get(key) or {}).get("last_four"),
        }
        for key in config.get("account_ids", [])
    ]


def apply_display(stream, snapshot, institution, selected, *, new=False):
    config = stream.config or {}
    previous = config.get("display") or {}
    history = (stream.cursor or {}).get("accounts") or {}
    old_accounts = previous.get("accounts") or {}
    accounts = {}
    for key in selected:
        account = snapshot.accounts.get(key) or old_accounts.get(key) or history.get(key) or {}
        name = plaid.display_label(account.get("name"))
        if name:
            mask = account.get("last_four")
            accounts[key] = {
                "name": name,
                "last_four": mask
                if isinstance(mask, str) and re.fullmatch(r"[A-Za-z0-9]{2,4}", mask)
                else None,
            }
    generated = institution or FALLBACK_TITLE
    # The old setup used the first selected account name as the title.
    previous_selection = config.get("account_ids") or []
    legacy_titles = set()
    if previous_selection and not previous:
        first = previous_selection[0]
        for account in (history.get(first), snapshot.accounts.get(first)):
            if account and account.get("name"):
                legacy_titles.add(f"Plaid — {account['name']}")
    if (
        new
        or not stream.title
        or stream.title == previous.get("default_title")
        or stream.title in legacy_titles
    ):
        stream.title = generated
    display = {
        "institution_id": snapshot.institution_id or previous.get("institution_id"),
        "institution_name": institution,
        "default_title": generated,
        "accounts": accounts,
    }
    if previous != display:
        stream.config = {**config, "display": display}


def connection_binding(stream):
    config = stream.config or {}
    return (
        stream.secret_id,
        config.get("profile"),
        config.get("item_id"),
        config.get("environment"),
        stream.url,
        tuple(config.get("account_ids") or []),
    )


async def persist_display(stream, snapshot):
    expected = connection_binding(stream)
    institution = await plaid.institution_name(
        snapshot, (stream.config or {}).get("display") or {}
    )
    async with async_session() as session, session.begin():
        current = await session.get(Stream, stream.id, with_for_update=True)
        plaid.require(current and connection_binding(current) == expected, "configuration_changed")
        apply_display(current, snapshot, institution, expected[-1])
        return receipt(current)


def receipt(stream):
    config = stream.config or {}
    display = config.get("display") or {}
    account_ids = config.get("account_ids") or []
    return {
        "institution_available": bool(display.get("institution_name")),
        "institution_title": bool(
            display.get("institution_name") and stream.title == display["institution_name"]
        ),
        "selected_count": len(account_ids),
        "labeled_count": sum(key in (display.get("accounts") or {}) for key in account_ids),
    }


async def backfill(stream_id):
    async with stream_poll_lock(stream_id) as acquired:
        plaid.require(acquired, "poll_running")
        async with async_session() as session:
            stream = await session.get(Stream, stream_id)
        plaid.require(stream and stream.kind == StreamKind.plaid, "invalid_selection")
        config = stream.config or {}
        plaid.require(
            stream.secret_id
            and config.get("item_id")
            and config.get("account_ids")
            and config.get("profile") == plaid.profile()
            and config.get("environment") == plaid.settings.plaid_environment
            and production_binding_matches(stream, plaid.settings.plaid_environment),
            "configuration_changed",
        )
        saved = receipt(stream)
        if saved["institution_available"] and saved["labeled_count"] == saved["selected_count"]:
            return saved
        token = await reveal_encrypted_secret(stream.secret_id)
        return await persist_display(stream, await plaid.get_accounts(token, config["item_id"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Refresh one linked Plaid subscription's display metadata."
    )
    parser.add_argument("stream_id", type=uuid.UUID)
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    try:
        print(json.dumps(asyncio.run(backfill(args.stream_id))))
    except plaid.PlaidError as exc:
        raise SystemExit(str(exc)) from None
    except Exception:
        raise SystemExit("Plaid display refresh failed") from None
