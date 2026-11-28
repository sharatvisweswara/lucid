"""Operator-selected scope for Plaid work while the general worker is held."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class PlaidWorkerScope:
    environment: str
    poll_prefix: str
    analysis_prefix: str
    singleton: int


# Preserve the queue names and singleton of installed Sandbox workers.
SANDBOX = PlaidWorkerScope("sandbox", "psb-", "usb-", 73844510744919)
PRODUCTION = PlaidWorkerScope("production", "ppr-", "upr-", 73844510744920)


def selected_scope() -> PlaidWorkerScope | None:
    environment = os.getenv("LUCID_PLAID_WORKER_ENVIRONMENT", "")
    legacy_sandbox = os.getenv("LUCID_PLAID_SANDBOX_WORKER") == "1"
    if environment in ("", "sandbox"):
        return SANDBOX if environment or legacy_sandbox else None
    if environment == "production" and not legacy_sandbox:
        return PRODUCTION
    raise ValueError("Select exactly one valid Plaid worker environment")


def require_scope() -> PlaidWorkerScope:
    scope = selected_scope()
    if scope is None:
        raise ValueError("Select a Plaid worker environment before starting the service")
    return scope


def production_binding_matches(stream, environment: str) -> bool:
    """Production Items must have the identity assigned by Plaid setup."""
    if environment != "production":
        return True
    config = stream.config or {}
    return stream.url == f"plaid:production:{config.get('profile')}:{config.get('item_id')}"
