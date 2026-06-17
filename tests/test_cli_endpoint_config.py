from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from hermione.cli.endpoint_config import (
    clear_backend_origin,
    load_backend_origin,
    normalise_backend_origin,
    resolve_cli_config_path,
    save_backend_origin,
)


def test_normalise_backend_origin_strips_api_suffix_and_trailing_slashes():
    assert normalise_backend_origin(" http://127.0.0.1:8000/api/ ") == "http://127.0.0.1:8000"


def test_backend_origin_round_trip(tmp_path: Path):
    with (
        patch("platform.system", return_value="Darwin"),
        patch("hermione.cli.endpoint_config.Path.home", return_value=tmp_path),
    ):
        assert load_backend_origin() is None

        path = save_backend_origin("http://127.0.0.1:8000/api")
        assert path == resolve_cli_config_path()
        assert path.exists()
        assert load_backend_origin() == "http://127.0.0.1:8000"

        cleared = clear_backend_origin()
        assert cleared == path
        assert load_backend_origin() is None
