"""Title regressions use synthetic content, no personal DB or inference."""

import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from lucid.docs.service import DocumentDetail, DocumentSummary, LibraryRow
from lucid.llm import derive_title, derive_titles
from lucid.query.service import ChunkResult, DocumentSource, SearchResult
from lucid.title_text import decode_title_entities

ENCODED = "We&#x27;re updating our website Terms of Service"
DECODED = "We're updating our website Terms of Service"


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        (ENCODED, DECODED),
        ("We&#39;re ready &amp; waiting", "We're ready & waiting"),
        ("A & B — C# notes", "A & B — C# notes"),
        ("R&D &noteworthy &#x27 &notanentity;", "R&D &noteworthy &#x27 &notanentity;"),
        ("&lt;script&gt;example&lt;/script&gt;", "<script>example</script>"),
        ("Explain &amp;#x27;", "Explain &#x27;"),
        ("", ""),
    ],
)
def test_decode_title_entities_is_plain_text_only(title, expected):
    assert decode_title_entities(title) == expected


def test_saved_title_read_models_decode_without_mutating_source_metadata():
    now = datetime.now(UTC)
    identifier = uuid.uuid4()
    source_meta = {"subject": ENCODED}
    common = dict(
        document_id=identifier,
        title=ENCODED,
        status="ready",
        content_type="text/html",
        source_kind="email",
        external_id=None,
        created_at=now,
        updated_at=now,
        source_meta=source_meta,
    )
    models = [
        LibraryRow(**common),
        DocumentDetail(
            **common, abstract=None, summary=None, normalized_content=ENCODED, error_message=None
        ),
        DocumentSummary(identifier, ENCODED, "ready"),
        SearchResult(identifier, ENCODED, 1.0, "Source passage"),
        ChunkResult(1, identifier, ENCODED, "Source passage", 1.0),
        DocumentSource(identifier, ENCODED, "Summary"),
    ]
    assert all(model.title == DECODED for model in models)
    assert source_meta == {"subject": ENCODED}
    assert models[1].normalized_content == ENCODED


@pytest.mark.parametrize("batch", [False, True])
async def test_generated_titles_decode_model_entities(batch):
    content = '{"0": "' + ENCODED + '"}' if batch else ENCODED
    response = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])
    with (
        patch("lucid.llm._get_client"),
        patch("lucid.llm._chat_completion", AsyncMock(return_value=response)),
    ):
        result = (
            await derive_titles([("summary", "hint")]) if batch else await derive_title("summary")
        )
    assert result == ([DECODED] if batch else DECODED)
