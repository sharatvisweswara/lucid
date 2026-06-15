from unittest.mock import MagicMock, patch

from hermione.ingest.normalize import (
    NormalizedDocument,
    _clean_text,
    _disable_model_progress_bars,
    normalize,
    normalize_email_html,
)


def test_normalize_plain_text():
    raw = b"Hello, this is plain text content."
    result = normalize(raw, "text/plain")
    assert isinstance(result, NormalizedDocument)
    assert "Hello" in result.markdown


def test_normalize_markdown():
    raw = b"# Heading\n\nSome **bold** text."
    result = normalize(raw, "text/markdown")
    assert isinstance(result, NormalizedDocument)
    assert "Heading" in result.markdown
    assert "bold" in result.markdown


def test_normalize_note():
    result = normalize(b"", "text/x-note", note_text="My short note")
    assert isinstance(result, NormalizedDocument)
    assert result.markdown == "My short note"
    assert result.canonical_json is None


def test_normalize_note_without_text():
    result = normalize(b"", "text/x-note")
    assert isinstance(result, NormalizedDocument)
    assert result.markdown == ""
    assert result.canonical_json is None


def test_normalize_unknown_type_falls_back_to_text():
    raw = b"Some content as unknown type"
    result = normalize(raw, "application/octet-stream")
    assert isinstance(result, NormalizedDocument)
    assert "Some content" in result.markdown


def test_normalize_html_returns_no_canonical_json():
    raw = b"<html><body><p>Hello world</p></body></html>"
    result = normalize(raw, "text/html")
    assert isinstance(result, NormalizedDocument)
    assert result.canonical_json is None


def test_normalize_email_html_preserves_message_structure():
    raw = (
        b"<html><body><h1>Project Update</h1><p>Hello <strong>Ada</strong>,</p>"
        b"<p>The review is <em>Friday</em>.</p>"
        b"<ul><li>Bring the proposal</li><li>Confirm owners</li></ul>"
        b"<p><a href='https://example.com/path?utm_source=newsletter'>Read more</a></p>"
        b"</body></html>"
    )

    result = normalize_email_html(raw)

    assert result.markdown.startswith("# Project Update")
    assert "Hello **Ada**," in result.markdown
    assert "The review is _Friday_." in result.markdown
    assert "- Bring the proposal" in result.markdown
    assert "- Confirm owners" in result.markdown
    assert "[Read more](https://example.com/path?utm_source=newsletter)" in result.markdown
    assert result.canonical_json is None


def test_clean_text_strips_citation_markers():
    text = "Knowledge graphs [1] are used [22] widely [[2]](#cite_note-2)."
    result = _clean_text(text)
    assert "[1]" not in result
    assert "[22]" not in result
    assert "cite_note" not in result
    assert "Knowledge graphs" in result
    assert "widely" in result


def test_clean_text_strips_edit_links():
    text = "History [edit] of knowledge graphs"
    result = _clean_text(text)
    assert "[edit]" not in result
    assert "History" in result


def test_clean_text_collapses_excess_newlines():
    text = "Paragraph one.\n\n\n\n\nParagraph two."
    result = _clean_text(text)
    assert result == "Paragraph one.\n\nParagraph two."


def test_disable_model_progress_bars_sets_env_and_transformers_hook(monkeypatch):
    monkeypatch.delenv("TQDM_DISABLE", raising=False)
    monkeypatch.delenv("HF_HUB_DISABLE_PROGRESS_BARS", raising=False)
    disable = MagicMock()

    with patch("transformers.utils.logging.disable_progress_bar", disable):
        _disable_model_progress_bars()

    assert disable.call_count == 1
    assert __import__("os").environ["TQDM_DISABLE"] == "1"
    assert __import__("os").environ["HF_HUB_DISABLE_PROGRESS_BARS"] == "1"
