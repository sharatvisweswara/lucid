from hermione.ingest.normalize import _clean_text, normalize


def test_normalize_plain_text():
    raw = b"Hello, this is plain text content."
    result = normalize(raw, "text/plain")
    assert result == "Hello, this is plain text content."


def test_normalize_markdown():
    raw = b"# Heading\n\nSome **bold** text."
    result = normalize(raw, "text/markdown")
    assert "Heading" in result
    assert "bold" in result


def test_normalize_note():
    result = normalize(b"", "text/x-note", note_text="My short note")
    assert result == "My short note"


def test_normalize_note_without_text():
    result = normalize(b"", "text/x-note")
    assert result == ""


def test_normalize_unknown_type_falls_back_to_text():
    raw = b"Some content as unknown type"
    result = normalize(raw, "application/octet-stream")
    assert result == "Some content as unknown type"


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
