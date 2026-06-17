import uuid
from email.mime.text import MIMEText
from pathlib import Path
from unittest.mock import AsyncMock, patch

from sqlalchemy import select
from typer.testing import CliRunner

from hermione.cli.app import app
from hermione.db import async_session
from hermione.ingest.normalize import NormalizedDocument
from hermione.ingest.service import (
    create_pending_file_document,
    ingest_eml_file,
    process_file_document,
)
from hermione.llm import SummaryResult
from hermione.models.knowledge import Document, DocumentStatus, Link, Source

runner = CliRunner()


class _FakeClient:
    def __init__(self, ingest_file_side_effect):
        self._ingest_file_side_effect = ingest_file_side_effect

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb) -> None:  # noqa: ANN001
        return None

    def ingest_file(self, path: str):
        return self._ingest_file_side_effect(path)


def _fake_embeddings(texts: list[str]) -> list[list[float]]:
    return [[0.1] * 768 for _ in texts]


def _write_eml(path, subject: str = "Project Update", body: str = "Email body") -> None:
    msg = MIMEText(body, "plain")
    msg["Subject"] = subject
    msg["From"] = "sender@example.com"
    msg["To"] = "recipient@example.com"
    msg["Message-ID"] = "<local-eml@example.com>"
    path.write_bytes(msg.as_bytes())


def _write_eml_with_pdf_attachment(path) -> None:
    from email import encoders
    from email.mime.base import MIMEBase
    from email.mime.multipart import MIMEMultipart

    msg = MIMEMultipart("mixed")
    msg["Subject"] = "Project Update"
    msg["From"] = "sender@example.com"
    msg["To"] = "recipient@example.com"
    msg["Message-ID"] = "<local-eml-with-attachment@example.com>"
    msg.attach(MIMEText("Email body", "plain"))

    part = MIMEBase("application", "pdf")
    part.set_payload(b"%PDF-1.4 fake attachment")
    encoders.encode_base64(part)
    part.add_header("Content-Disposition", "attachment", filename="proposal.pdf")
    msg.attach(part)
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
    runner_tmp = CliRunner()
    with runner_tmp.isolated_filesystem():
        for name in ("one.eml", "two.eml"):
            _write_eml(Path(name))

        side_effects = iter(
            [
                {"id": first_id, "status": "ready"},
                {"id": second_id, "status": "ready"},
            ]
        )
        with patch(
            "hermione.cli.app._require_api_client",
            return_value=_FakeClient(lambda _path: next(side_effects)),
        ):
            result = runner_tmp.invoke(app, ["ingest", "eml", "one.eml", "two.eml"])

    assert result.exit_code == 0, result.output
    assert "one.eml" in result.output
    assert "two.eml" in result.output
    assert str(first_id) in result.output
    assert str(second_id) in result.output


async def test_ingest_eml_file_ingests_pdf_attachment_as_linked_document(tmp_path):
    eml = tmp_path / "message-with-attachment.eml"
    _write_eml_with_pdf_attachment(eml)
    cleaned = "# Project Update\n\nClean local EML body."

    with (
        patch(
            "hermione.ingest.service.normalize",
            side_effect=[
                NormalizedDocument(markdown="Noisy local EML body", canonical_json=None),
                NormalizedDocument(markdown="Attachment proposal text", canonical_json=None),
            ],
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
        mock_title.return_value = "Derived Title"
        mock_entities.return_value = []

        result = await ingest_eml_file(str(eml))

    assert result.status == DocumentStatus.ready
    assert len(result.attachment_ids) == 1
    mock_clean.assert_awaited_once()

    attachment_id = result.attachment_ids[0]
    async with async_session() as session:
        parent = await session.get(Document, result.doc_id)
        attachment = await session.get(Document, attachment_id)
        assert parent is not None
        assert attachment is not None
        assert parent.normalized_content == cleaned
        assert attachment.normalized_content == "Attachment proposal text"
        assert attachment.source_meta["email_attachment"] is True
        assert attachment.source_meta["filename"] == "proposal.pdf"
        assert attachment.source_meta["parent_email_document_id"] == str(parent.id)

        link = (
            await session.execute(
                select(Link).where(
                    Link.from_document_id == parent.id,
                    Link.to_document_id == attachment.id,
                    Link.link_type == "attachment",
                )
            )
        ).scalar_one_or_none()
        assert link is not None
        assert link.score == 1.0


async def test_pending_eml_document_uses_email_pipeline_and_attachments(tmp_path):
    eml = tmp_path / "queued-message.eml"
    _write_eml_with_pdf_attachment(eml)
    cleaned = "# Project Update\n\nClean queued EML body."

    doc_id = await create_pending_file_document(eml.read_bytes(), eml.name)

    with (
        patch(
            "hermione.ingest.service.normalize",
            side_effect=[
                NormalizedDocument(markdown="Noisy queued EML body", canonical_json=None),
                NormalizedDocument(markdown="Attachment proposal text", canonical_json=None),
            ],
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
        mock_title.return_value = "Derived Title"
        mock_entities.return_value = []

        await process_file_document(doc_id)

    mock_clean.assert_awaited_once()
    async with async_session() as session:
        parent = await session.get(Document, doc_id)
        assert parent is not None
        assert parent.status == DocumentStatus.ready
        assert parent.normalized_content == cleaned
        assert parent.source_meta["filename"] == "queued-message.eml"
        assert parent.source_meta["eml_import"] is True
        assert parent.source_meta["email_body_source"] == "plain"

        source = await session.get(Source, parent.source_id)
        assert source is not None
        assert source.name == "email"

        link = (
            await session.execute(
                select(Link).where(
                    Link.from_document_id == parent.id,
                    Link.link_type == "attachment",
                )
            )
        ).scalar_one_or_none()
        assert link is not None

        attachment = await session.get(Document, link.to_document_id)
        assert attachment is not None
        assert attachment.normalized_content == "Attachment proposal text"
        assert attachment.source_meta["email_attachment"] is True
        assert attachment.source_meta["parent_email_document_id"] == str(parent.id)


def test_ingest_eml_cli_exits_nonzero_when_any_file_fails():
    ok_id = uuid.uuid4()
    runner_tmp = CliRunner()
    with runner_tmp.isolated_filesystem():
        _write_eml(Path("ok.eml"))
        side_effects = iter(
            [
                {"id": ok_id, "status": "ready"},
                FileNotFoundError("File not found: missing.eml"),
            ]
        )

        def _ingest(path: str):
            outcome = next(side_effects)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        with patch(
            "hermione.cli.app._require_api_client",
            return_value=_FakeClient(_ingest),
        ):
            result = runner_tmp.invoke(app, ["ingest", "eml", "ok.eml", "missing.eml"])

    assert result.exit_code == 1
    assert "missing.eml" in result.output
    assert "File not found" in result.output
