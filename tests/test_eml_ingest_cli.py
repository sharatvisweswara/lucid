import uuid
from email.mime.text import MIMEText
from unittest.mock import AsyncMock, patch

from typer.testing import CliRunner

from hermione.cli.app import app
from hermione.db import async_session
from hermione.ingest.normalize import NormalizedDocument
from hermione.ingest.service import IngestResult, ingest_eml_file
from hermione.llm import SummaryResult
from hermione.models.knowledge import Document, DocumentStatus

runner = CliRunner()


def _fake_embeddings(texts: list[str]) -> list[list[float]]:
    return [[0.1] * 768 for _ in texts]


def _write_eml(path, subject: str = "Project Update", body: str = "Email body") -> None:
    msg = MIMEText(body, "plain")
    msg["Subject"] = subject
    msg["From"] = "sender@example.com"
    msg["To"] = "recipient@example.com"
    msg["Message-ID"] = "<local-eml@example.com>"
    path.write_bytes(msg.as_bytes())


async def test_ingest_eml_file_uses_email_pipeline(tmp_path):
    eml = tmp_path / "message.eml"
    _write_eml(eml)
    cleaned = "# Project Update\n\nClean local EML body."

    with (
        patch(
            "hermione.ingest.service.normalize",
            return_value=NormalizedDocument(markdown="Noisy local EML body", canonical_json=None),
        ),
        patch(
            "hermione.ingest.service.clean_email_markdown",
            new_callable=AsyncMock,
            return_value=cleaned,
        ) as mock_clean,
        patch("hermione.ingest.service.embed_texts", new_callable=AsyncMock) as mock_embed,
        patch("hermione.ingest.service.summarize", new_callable=AsyncMock) as mock_summarize,
        patch("hermione.ingest.service.derive_title", new_callable=AsyncMock) as mock_title,
        patch("hermione.ingest.service.extract_entities", new_callable=AsyncMock) as mock_entities,
    ):
        mock_embed.side_effect = _fake_embeddings
        mock_summarize.return_value = SummaryResult(summary="Test summary.", abstract=None)
        mock_title.return_value = "Project Update"
        mock_entities.return_value = []

        result = await ingest_eml_file(str(eml))

    assert result.status == DocumentStatus.ready
    mock_clean.assert_awaited_once()

    async with async_session() as session:
        doc = await session.get(Document, result.doc_id)
        assert doc is not None
        assert doc.normalized_content == cleaned
        assert doc.source_meta["filename"] == "message.eml"
        assert doc.source_meta["path"] == str(eml.resolve())
        assert doc.source_meta["eml_import"] is True
        assert doc.source_meta["email_body_source"] == "plain"


def test_ingest_eml_cli_accepts_multiple_files():
    first_id = uuid.uuid4()
    second_id = uuid.uuid4()

    with patch(
        "hermione.ingest.service.ingest_eml_file",
        new_callable=AsyncMock,
        side_effect=[
            IngestResult(first_id, DocumentStatus.ready),
            IngestResult(second_id, DocumentStatus.ready),
        ],
    ) as mock_ingest:
        result = runner.invoke(app, ["ingest", "eml", "one.eml", "two.eml"])

    assert result.exit_code == 0, result.output
    assert "one.eml" in result.output
    assert "two.eml" in result.output
    assert str(first_id) in result.output
    assert str(second_id) in result.output
    assert [call.args[0] for call in mock_ingest.await_args_list] == ["one.eml", "two.eml"]


def test_ingest_eml_cli_exits_nonzero_when_any_file_fails():
    with patch(
        "hermione.ingest.service.ingest_eml_file",
        new_callable=AsyncMock,
        side_effect=[
            IngestResult(uuid.uuid4(), DocumentStatus.ready),
            FileNotFoundError("File not found: missing.eml"),
        ],
    ):
        result = runner.invoke(app, ["ingest", "eml", "ok.eml", "missing.eml"])

    assert result.exit_code == 1
    assert "missing.eml" in result.output
    assert "failed" in result.output.lower()
