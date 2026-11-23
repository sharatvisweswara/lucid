import tempfile

import pytest

from hermione.ingest.acquire import acquire_file, acquire_note


def test_acquire_note():
    result = acquire_note("My test note")
    assert result.content_type == "text/x-note"
    assert result.raw_bytes == b"My test note"
    assert result.title == "My test note"


def test_acquire_note_with_title():
    result = acquire_note("Body text", title="Custom Title")
    assert result.title == "Custom Title"


def test_acquire_note_truncates_long_title():
    long_text = "a" * 200
    result = acquire_note(long_text)
    assert len(result.title) <= 80


def test_acquire_file_text():
    with tempfile.NamedTemporaryFile(suffix=".txt", mode="w", delete=False) as f:
        f.write("Hello from a text file.")
        f.flush()
        result = acquire_file(f.name)
    assert result.content_type == "text/plain"
    assert result.raw_bytes == b"Hello from a text file."
    assert result.meta["filename"].endswith(".txt")


def test_acquire_file_markdown():
    with tempfile.NamedTemporaryFile(suffix=".md", mode="w", delete=False) as f:
        f.write("# Title\n\nContent")
        f.flush()
        result = acquire_file(f.name)
    assert result.content_type == "text/markdown"


def test_acquire_file_not_found():
    with pytest.raises(FileNotFoundError):
        acquire_file("/nonexistent/path/file.txt")
