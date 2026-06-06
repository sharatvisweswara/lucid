from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from hermione.embed import embed_query, embed_texts


def _mock_embedding(dims: int = 768) -> list[float]:
    return [0.1] * dims


def _mock_response(texts: list[str]) -> MagicMock:
    resp = MagicMock()
    resp.data = [MagicMock(embedding=_mock_embedding()) for _ in texts]
    return resp


@pytest.fixture(autouse=True)
def _reset_client():
    import hermione.embed as mod

    mod._client = None
    yield
    mod._client = None


@patch("hermione.embed._get_client")
async def test_embed_texts(mock_get_client):
    client = AsyncMock()
    client.embeddings.create = AsyncMock(return_value=_mock_response(["hello", "world"]))
    mock_get_client.return_value = client

    result = await embed_texts(["hello", "world"])

    assert len(result) == 2
    assert len(result[0]) == 768
    client.embeddings.create.assert_awaited_once()


@patch("hermione.embed._get_client")
async def test_embed_texts_empty(mock_get_client):
    result = await embed_texts([])
    assert result == []
    mock_get_client.assert_not_called()


@patch("hermione.embed._get_client")
async def test_embed_query(mock_get_client):
    client = AsyncMock()
    client.embeddings.create = AsyncMock(return_value=_mock_response(["query"]))
    mock_get_client.return_value = client

    result = await embed_query("test query")

    assert len(result) == 768
