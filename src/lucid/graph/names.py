"""Shared entity spelling normalization."""

import re
import unicodedata

_WHITESPACE = re.compile(r"\s+")


def entity_name_key(name: str) -> str:
    """Return the exact-spelling key used by entity resolution and storage."""
    normalized = unicodedata.normalize("NFKC", name)
    return _WHITESPACE.sub(" ", normalized.strip()).casefold()


def entity_name_key_default(context) -> str:
    """SQLAlchemy insert default derived from the row's display name."""
    return entity_name_key(context.get_current_parameters()["name"])
