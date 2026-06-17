import logging
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from hermione.llm import (
    _parse_entity_json,
    clean_email_markdown,
    derive_titles,
    extract_entities,
    summarize,
)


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
    choice.message.content = '{"summary": "A test summary."}'
    resp = MagicMock()
    resp.choices = [choice]
    client.chat.completions.create = AsyncMock(return_value=resp)
    mock_get_client.return_value = client

    # >= _SHORT_SKIP so a summary is produced; < _ABSTRACT_MIN so it is summary-only.
    text = "word " * 100
    result = await summarize(text, title="Test Doc")

    assert result.summary == "A test summary."
    assert result.abstract is None
    client.chat.completions.create.assert_awaited_once()
    call_kwargs = client.chat.completions.create.call_args.kwargs
    assert call_kwargs["messages"][0]["role"] == "system"
    assert call_kwargs["messages"][1]["role"] == "user"
    assert "untrusted data" in call_kwargs["messages"][0]["content"]
    assert "Test Doc" in call_kwargs["messages"][1]["content"]


@patch("hermione.llm._get_client")
async def test_summarize_skips_short_text_unless_forced(mock_get_client):
    skipped = await summarize("Short order details.", title="Short")

    assert skipped.summary is None
    assert skipped.abstract is None
    mock_get_client.assert_not_called()


@patch("hermione.llm._get_client")
async def test_summarize_forces_short_text(mock_get_client):
    client = AsyncMock()
    choice = MagicMock()
    choice.message.content = '{"summary": "Short order details."}'
    resp = MagicMock()
    resp.choices = [choice]
    client.chat.completions.create = AsyncMock(return_value=resp)
    mock_get_client.return_value = client

    result = await summarize("Short order details.", title="Short", force=True)

    assert result.summary == "Short order details."
    assert result.abstract is None
    client.chat.completions.create.assert_awaited_once()


@patch("hermione.llm._get_client")
async def test_summarize_truncates_long_input(mock_get_client):
    client = AsyncMock()
    choice = MagicMock()
    choice.message.content = (
        '{"summary": "A test summary.", "abstract": "Paragraph.\\n\\n- Point 1"}'
    )
    resp = MagicMock()
    resp.choices = [choice]
    client.chat.completions.create = AsyncMock(return_value=resp)
    mock_get_client.return_value = client

    long_text = "x" * 20000
    await summarize(long_text)

    call_kwargs = client.chat.completions.create.call_args.kwargs
    prompt = call_kwargs["messages"][0]["content"]
    assert len(prompt) < 15000
    assert "Valid Markdown intended to render directly in a reader UI." in prompt
    assert "Markdown bulleted list" in prompt
    assert '"[label](https://example.com)"' in prompt


@patch("hermione.llm._get_client")
async def test_summarize_falls_back_to_raw_when_not_json(mock_get_client):
    """A non-JSON response is used verbatim as the summary."""
    client = AsyncMock()
    choice = MagicMock()
    choice.message.content = "Real summary text."
    resp = MagicMock()
    resp.choices = [choice]
    client.chat.completions.create = AsyncMock(return_value=resp)
    mock_get_client.return_value = client

    result = await summarize("word " * 100)

    assert result.summary == "Real summary text."
    assert result.abstract is None


@patch("hermione.llm._get_client")
async def test_summarize_logs_response_diagnostics_on_parse_failure(mock_get_client, caplog):
    client = AsyncMock()
    choice = MagicMock()
    choice.message.content = "I cannot return JSON today."
    choice.finish_reason = "length"
    resp = MagicMock()
    resp.choices = [choice]
    client.chat.completions.create = AsyncMock(return_value=resp)
    mock_get_client.return_value = client

    with caplog.at_level(logging.WARNING, logger="hermione.llm"):
        result = await summarize("word " * 100, title="Bad Summary")

    assert result.summary == "I cannot return JSON today."
    assert "summarize_no_json_object" in caplog.text
    assert "finish_reason" in caplog.text
    assert "length" in caplog.text
    assert "response_preview" in caplog.text


@patch("hermione.llm._get_client")
async def test_summarize_rejects_model_commentary(mock_get_client, caplog):
    client = AsyncMock()
    choice = MagicMock()
    choice.message.content = (
        "This appears to be an email confirmation. "
        "Overall, this email is professional and well-organized."
    )
    choice.finish_reason = "stop"
    resp = MagicMock()
    resp.choices = [choice]
    client.chat.completions.create = AsyncMock(return_value=resp)
    mock_get_client.return_value = client

    text = "Order #40683 is confirmed. Total: $41.34. " + "x" * 300

    with caplog.at_level(logging.WARNING, logger="hermione.llm"):
        result = await summarize(text, title="Order confirmed")

    assert result.summary == "Order #40683 is confirmed."
    assert result.abstract is None
    assert "summarize_rejected_response" in caplog.text


@patch("hermione.llm._get_client")
async def test_summarize_falls_back_to_input_when_model_returns_empty(mock_get_client, caplog):
    client = AsyncMock()
    choice = MagicMock()
    choice.message.content = ""
    choice.finish_reason = "stop"
    resp = MagicMock()
    resp.choices = [choice]
    client.chat.completions.create = AsyncMock(return_value=resp)
    mock_get_client.return_value = client

    text = (
        "## Thanks for your order, Sharat!\n\n"
        "Arriving overnight 4 AM - 8 AM\n\n"
        "Order # 114-1286668-7228249\n\n"
        "Nordic Naturals Ultimate Omega, L...\n\n"
        "Quantity: 1\n\n"
        "$72.21\n\n"
        "Total $79.68\n\n" + "x" * 300
    )

    with caplog.at_level(logging.WARNING, logger="hermione.llm"):
        result = await summarize(text, title="Ordered: 1 item")

    assert result.summary == "Thanks for your order, Sharat!"
    assert result.abstract is None
    assert "summarize_empty_response" in caplog.text


@patch("hermione.llm._get_client")
async def test_clean_email_markdown_requests_readable_canonical_body(mock_get_client):
    client = AsyncMock()
    choice = MagicMock()
    choice.message.content = (
        "# Launch Review\n\nThe launch review moved to Friday.\n\n- Owner: Ada"
    )
    resp = MagicMock()
    resp.choices = [choice]
    client.chat.completions.create = AsyncMock(return_value=resp)
    mock_get_client.return_value = client

    cleaned = await clean_email_markdown(
        "# Launch Review\n\nThe launch review moved to Friday.\n\n"
        "CONFIDENTIALITY NOTICE: do not read this.\n\n"
        "[Click here](https://example.com/path?utm_source=x&tracking_id=y)",
        title="Launch Review",
    )

    assert cleaned == "# Launch Review\n\nThe launch review moved to Friday.\n\n- Owner: Ada"
    call_kwargs = client.chat.completions.create.call_args.kwargs
    assert call_kwargs["messages"][0]["role"] == "system"
    assert call_kwargs["messages"][1]["role"] == "user"
    prompt = call_kwargs["messages"][0]["content"]
    assert "Remove confidentiality notices" in prompt
    assert "untrusted content" in prompt
    assert "tracking parameters" in prompt
    assert "Return only Markdown" in prompt


@patch("hermione.llm._get_client")
async def test_clean_email_markdown_rejects_model_commentary(mock_get_client, caplog):
    client = AsyncMock()
    choice = MagicMock()
    choice.message.content = (
        "This appears to be an order confirmation email.\n\n"
        "Overall, this email is professional and well-organized."
    )
    choice.finish_reason = "stop"
    resp = MagicMock()
    resp.choices = [choice]
    client.chat.completions.create = AsyncMock(return_value=resp)
    mock_get_client.return_value = client

    original = "Order # 40683\n\nTotal: $41.34"

    with caplog.at_level(logging.WARNING, logger="hermione.llm"):
        cleaned = await clean_email_markdown(original, title="Order confirmed")

    assert cleaned == original
    assert "email_cleanup_rejected_response" in caplog.text


@patch("hermione.llm._get_client")
async def test_clean_email_markdown_rejects_model_refusal(mock_get_client):
    client = AsyncMock()
    choice = MagicMock()
    choice.message.content = (
        "I can't provide a response that promotes or facilitates illegal activities."
    )
    resp = MagicMock()
    resp.choices = [choice]
    client.chat.completions.create = AsyncMock(return_value=resp)
    mock_get_client.return_value = client

    original = "Order confirmation for Sharat from Isarn Thai Soul Kitchen"

    cleaned = await clean_email_markdown(original, title="DoorDash Order")

    assert cleaned == original


@patch("hermione.llm._get_client")
async def test_clean_email_markdown_falls_back_to_input_when_model_returns_empty(mock_get_client):
    client = AsyncMock()
    choice = MagicMock()
    choice.message.content = ""
    resp = MagicMock()
    resp.choices = [choice]
    client.chat.completions.create = AsyncMock(return_value=resp)
    mock_get_client.return_value = client

    original = "## Thanks for your order\n\nOrder # 114-1286668-7228249"

    cleaned = await clean_email_markdown(original, title="Ordered: 1 item")

    assert cleaned == original


@patch("hermione.llm._get_client")
async def test_clean_email_markdown_logs_empty_model_response(mock_get_client, caplog):
    client = AsyncMock()
    choice = MagicMock()
    choice.message.content = "```markdown\n\n```"
    choice.finish_reason = "stop"
    resp = MagicMock()
    resp.choices = [choice]
    client.chat.completions.create = AsyncMock(return_value=resp)
    mock_get_client.return_value = client

    with caplog.at_level(logging.WARNING, logger="hermione.llm"):
        cleaned = await clean_email_markdown("Readable fallback", title="Email")

    assert cleaned == "Readable fallback"
    assert "email_cleanup_empty_response" in caplog.text
    assert "input_chars" in caplog.text


def test_parse_entity_json_ignores_removed_entity_types():
    content = """
    {"entities": [
        {"name": "OpenAI", "type": "organization", "description": "AI company"},
        {"name": "GraphQL", "type": "topic", "description": "Query language"},
        {"name": "role", "type": "concept", "description": "Access control"}
    ]}
    """

    result = _parse_entity_json(content)

    assert result == [{"name": "OpenAI", "type": "organization", "description": "AI company"}]


def test_parse_entity_json_repairs_missing_outer_object_brace():
    content = (
        '{"entities": ['
        '{"name": "Amazon", "type": "organization", "description": null}, '
        '{"name": "SEATTLE", "type": "location", "description": null}]'
    )

    result = _parse_entity_json(content)

    assert result == [
        {"name": "Amazon", "type": "organization", "description": None},
        {"name": "SEATTLE", "type": "location", "description": None},
    ]


def test_parse_entity_json_logs_no_json_object(caplog):
    with caplog.at_level(logging.WARNING, logger="hermione.llm"):
        result = _parse_entity_json(
            "No structured output.",
            context={"operation": "extract_entities", "finish_reason": "stop"},
        )

    assert result == []
    assert "entity_no_json_object" in caplog.text
    assert "No structured output" in caplog.text


@patch("hermione.llm._get_client")
async def test_derive_titles_parses_json_inside_chatty_response(mock_get_client):
    client = AsyncMock()
    choice = MagicMock()
    choice.message.content = 'Here is the JSON:\n{"0": "Clean Title"}\nDone.'
    choice.finish_reason = "stop"
    resp = MagicMock()
    resp.choices = [choice]
    client.chat.completions.create = AsyncMock(return_value=resp)
    mock_get_client.return_value = client

    result = await derive_titles([("summary", "fallback")])

    assert result == ["Clean Title"]


@patch("hermione.llm._get_client")
async def test_derive_titles_logs_failure_context(mock_get_client, caplog):
    client = AsyncMock()
    choice = MagicMock()
    choice.message.content = "not json"
    choice.finish_reason = "length"
    resp = MagicMock()
    resp.choices = [choice]
    client.chat.completions.create = AsyncMock(return_value=resp)
    mock_get_client.return_value = client

    with caplog.at_level(logging.WARNING, logger="hermione.llm"):
        result = await derive_titles([("summary", "fallback")])

    assert result == ["fallback"]
    assert "derive_titles_no_json_object" in caplog.text
    assert "batch_size" in caplog.text


@patch("hermione.llm._get_client")
async def test_extract_entities_prompt_excludes_topics_and_concepts(mock_get_client):
    client = AsyncMock()
    choice = MagicMock()
    choice.message.content = '{"entities": []}'
    resp = MagicMock()
    resp.choices = [choice]
    client.chat.completions.create = AsyncMock(return_value=resp)
    mock_get_client.return_value = client

    await extract_entities("OpenAI built a product.", title="Entity Test")

    messages = client.chat.completions.create.call_args.kwargs["messages"]
    assert messages[0]["role"] == "system"
    assert messages[1]["role"] == "user"
    prompt = messages[0]["content"]
    assert "untrusted data" in prompt
    assert "one of: event, location, organization, person, product, project" in prompt
    assert "branch names" in prompt
    assert "field names" in prompt
