from hermione.ingest.chunk import ChunkWithMeta, chunk_text


def test_short_text_returns_single_chunk():
    chunks = chunk_text("Hello, world.", size=100, overlap=20)
    assert len(chunks) == 1
    assert chunks[0].text == "Hello, world."


def test_returns_chunk_with_meta_type():
    chunks = chunk_text("Hello, world.", size=100, overlap=20)
    assert isinstance(chunks[0], ChunkWithMeta)


def test_chunk_text_metadata_fields_are_none():
    chunks = chunk_text("Some text.", size=100, overlap=20)
    assert chunks[0].section_path is None
    assert chunks[0].chunk_type is None
    assert chunks[0].page is None
    assert chunks[0].meta is None


def test_empty_text_returns_empty():
    assert chunk_text("", size=100, overlap=20) == []
    assert chunk_text("   ", size=100, overlap=20) == []


def test_respects_size_limit():
    text = "First paragraph.\n\nSecond paragraph.\n\nThird paragraph that is quite a bit longer."
    chunks = chunk_text(text, size=40, overlap=10)
    assert len(chunks) >= 2
    for c in chunks:
        assert len(c.text) <= 60  # allow some flexibility for overlap


def test_multiple_paragraphs_split():
    paras = [f"Paragraph {i} with some content." for i in range(10)]
    text = "\n\n".join(paras)
    chunks = chunk_text(text, size=100, overlap=20)
    assert len(chunks) > 1
    for c in chunks:
        assert c.text.strip()


def test_single_long_paragraph():
    words = ["word"] * 500
    text = " ".join(words)
    chunks = chunk_text(text, size=200, overlap=30)
    assert len(chunks) > 1
    assert all(c.text.strip() for c in chunks)
