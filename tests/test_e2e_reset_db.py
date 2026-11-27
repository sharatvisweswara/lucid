"""Safety checks for the disposable end-to-end database reset helper."""

import pytest
from scripts.e2e.reset_db import _validate_database_name


def test_validate_database_name_accepts_only_disposable_e2e_database():
    assert (
        _validate_database_name(
            "postgresql+psycopg://lucid:lucid@127.0.0.1:19432/lucid_e2e"
        )
        == "lucid_e2e"
    )


@pytest.mark.parametrize(
    "database_name", ["lucid", "hermione", "hermione_e2e", "postgres", "lucid-e2e"]
)
def test_validate_database_name_rejects_any_non_e2e_database(database_name: str):
    with pytest.raises(RuntimeError):
        _validate_database_name(
            f"postgresql+psycopg://lucid:lucid@127.0.0.1:19432/{database_name}"
        )
