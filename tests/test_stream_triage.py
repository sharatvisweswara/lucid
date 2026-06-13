from email.message import EmailMessage
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from hermione.ingest.streams.triage import TriageScores, _classify, _clean_classifier_json


def _make_message() -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = "Sender <sender@example.com>"
    msg["Subject"] = "Status update"
    msg.set_content("A short plain-text body.")
    return msg


def test_clean_classifier_json_extracts_wrapped_object():
    raw = 'Here is the result:\n```json\n{"promotional": 0.1}\n```\nThanks.'
    assert _clean_classifier_json(raw) == '{"promotional": 0.1}'


@pytest.mark.asyncio
async def test_classify_returns_neutral_scores_for_empty_content():
    response = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=""))]
    )
    client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=AsyncMock(return_value=response)))
    )

    with patch("openai.AsyncOpenAI", return_value=client):
        scores = await _classify(_make_message())

    assert scores == TriageScores()


@pytest.mark.asyncio
async def test_classify_parses_json_wrapped_in_prose():
    response = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content='Result:\n{"promotional": 0.2, "urgent": 0.7, '
                    '"needs_reply": 0.4, "informational": 0.6}\nDone.'
                )
            )
        ]
    )
    client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=AsyncMock(return_value=response)))
    )

    with patch("openai.AsyncOpenAI", return_value=client):
        scores = await _classify(_make_message())

    assert scores == TriageScores(
        promotional=0.2,
        urgent=0.7,
        needs_reply=0.4,
        informational=0.6,
    )
