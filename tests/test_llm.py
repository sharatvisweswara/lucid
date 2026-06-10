from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from hermione.llm import summarize


@pytest.fixture(autouse=True)
def _reset_client():
    import hermione.llm as mod

    mod._client = None
    yield
    mod._client = None


@patch("hermione.llm._get_client")
async def test_summarize(mock_get_client):
    client = AsyncMock()
    choice = MagicMock()
    choice.message.content = "## Summary\n\nA test summary.\n\n- Key point 1\n- Key point 2"
    resp = MagicMock()
    resp.choices = [choice]
    client.chat.completions.create = AsyncMock(return_value=resp)
    mock_get_client.return_value = client

    result = await summarize("Some document text.", title="Test Doc")

    assert "summary" in result.lower()
    client.chat.completions.create.assert_awaited_once()
    call_kwargs = client.chat.completions.create.call_args.kwargs
    assert call_kwargs["messages"][0]["content"].startswith("Summarize")
    assert "Test Doc" in call_kwargs["messages"][0]["content"]


@patch("hermione.llm._get_client")
async def test_summarize_truncates_long_input(mock_get_client):
    client = AsyncMock()
    choice = MagicMock()
    choice.message.content = "Summary"
    resp = MagicMock()
    resp.choices = [choice]
    client.chat.completions.create = AsyncMock(return_value=resp)
    mock_get_client.return_value = client

    long_text = "x" * 20000
    await summarize(long_text)

    call_kwargs = client.chat.completions.create.call_args.kwargs
    prompt = call_kwargs["messages"][0]["content"]
    assert len(prompt) < 15000


@patch("hermione.llm._get_client")
async def test_summarize_removes_known_preamble(mock_get_client):
    client = AsyncMock()
    choice = MagicMock()
    choice.message.content = "Here is a concise summary.\n\nReal summary text."
    resp = MagicMock()
    resp.choices = [choice]
    client.chat.completions.create = AsyncMock(return_value=resp)
    mock_get_client.return_value = client

    result = await summarize("Some document text.")

    assert result == "Real summary text."
