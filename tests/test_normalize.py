from hermione.ingest.normalize import normalize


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
