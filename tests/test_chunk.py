from hermione.ingest.chunk import chunk_text


def test_short_text_returns_single_chunk():
    text = "Hello, world."
    chunks = chunk_text(text, size=100, overlap=20)
    assert chunks == ["Hello, world."]


def test_empty_text_returns_empty():
    assert chunk_text("", size=100, overlap=20) == []
    assert chunk_text("   ", size=100, overlap=20) == []


def test_respects_size_limit():
    text = "First paragraph.\n\nSecond paragraph.\n\nThird paragraph that is quite a bit longer."
    chunks = chunk_text(text, size=40, overlap=10)
    assert len(chunks) >= 2
    for c in chunks:
        assert len(c) <= 60  # allow some flexibility for overlap


def test_multiple_paragraphs_split():
    paras = [f"Paragraph {i} with some content." for i in range(10)]
    text = "\n\n".join(paras)
    chunks = chunk_text(text, size=100, overlap=20)
    assert len(chunks) > 1
    for c in chunks:
        assert c.strip()


def test_single_long_paragraph():
    words = ["word"] * 500
    text = " ".join(words)
    chunks = chunk_text(text, size=200, overlap=30)
    assert len(chunks) > 1
    assert all(c.strip() for c in chunks)
