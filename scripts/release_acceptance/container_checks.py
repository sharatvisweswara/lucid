"""Read-only corpus/credential checks executed on stdin in exact backend images."""

import asyncio
import hashlib
import json
import sys

from sqlalchemy import select, text

from hermione.db import async_session
from hermione.models.knowledge import Stream, StreamKind
from hermione.secrets import new_encrypted_secret
from hermione.streams.service import resolve_stream_secret


async def main(mode):
    if mode == "query-vector":
        from hermione.embed import embed_query

        vector = await embed_query("copper kestrel violet cabinet")
        assert len(vector) == 768
        print(json.dumps(vector))
        return
    if mode == "restore-retrieval":
        import base64

        from hermione.chat.service import _load_citations
        from hermione.query import service as query

        vector = json.loads(base64.b64decode(sys.argv[2]))
        assert len(vector) == 768

        async def replay_recorded_inference(_query):
            return vector

        # Restore isolation deliberately has no host model access. Replay the
        # source model's real query vector, explicitly reporting that distinction.
        query.embed_query = replay_recorded_inference
        broad = await query.search("copper kestrel violet cabinet", limit=10)
        hits_by_id = {}
        for source_type in ("note", "url", "file"):
            for hit in await query.search(
                "copper kestrel violet cabinet", limit=10, source_type=source_type
            ):
                hits_by_id[hit.document_id] = hit
        hits = list(hits_by_id.values())
        citations = await _load_citations([str(hit.document_id) for hit in hits])
        assert citations and all(c["summary"] for c in citations)
        print(
            json.dumps(
                {
                    "ids": [str(hit.document_id) for hit in hits],
                    "broad_ids": [str(hit.document_id) for hit in broad],
                    "citations": citations,
                    "fresh_model_inference": False,
                    "query_vector": "replayed source Ollama inference",
                }
            )
        )
        return
    async with async_session() as session:
        if mode == "credential-create":
            # Random fixture token exists only in this disposable database. Its hash
            # is safe evidence; neither its plaintext nor ciphertext is printed.
            import secrets

            secret = new_encrypted_secret(secrets.token_urlsafe(32))
            session.add(secret)
            await session.flush()
            session.add(
                Stream(
                    kind=StreamKind.github,
                    url="https://invalid.local/m4-fixture",
                    title="M4 disabled credential fixture",
                    enabled=False,
                    secret_id=secret.id,
                )
            )
            await session.commit()
        if mode.startswith("credential"):
            stream = await session.scalar(
                select(Stream).where(Stream.title == "M4 disabled credential fixture")
            )
            assert stream and not stream.enabled
            value = await resolve_stream_secret(stream, legacy_account="token")
            print(
                json.dumps(
                    {
                        "credential_sha256": hashlib.sha256(value.encode()).hexdigest(),
                        "stream_id": str(stream.id),
                    }
                )
            )
            return
        rows = (
            (
                await session.execute(
                    text("""
            SELECT d.id::text, d.content_type, d.status::text,
              octet_length(d.raw_content) AS raw_bytes,
              md5(coalesce(d.raw_content, ''::bytea)) AS raw_md5,
              length(d.normalized_content) AS normalized_chars,
              md5(d.normalized_content) AS normalized_md5,
              coalesce(jsonb_typeof(d.canonical_json)='object',false) AS canonical,
              md5(d.canonical_json::text) AS canonical_md5,
              (SELECT count(*) FROM chunks c WHERE c.document_id=d.id) AS chunks,
              (SELECT array_agg(c.id ORDER BY c.position) FROM chunks c
                WHERE c.document_id=d.id) AS chunk_ids,
              (SELECT md5(string_agg(c.content || c.embedding::text,',' ORDER BY c.position))
                FROM chunks c WHERE c.document_id=d.id) AS chunks_vectors_md5,
              (SELECT count(*) FROM chunks c WHERE c.document_id=d.id
                AND c.embedding IS NOT NULL AND vector_dims(c.embedding)=768) AS vectors_768,
              (SELECT length(coalesce(s.summary,s.abstract,'')) FROM summaries s
                WHERE s.document_id=d.id) AS summary_chars,
              (SELECT md5(coalesce(s.summary,'') || coalesce(s.abstract,''))
                FROM summaries s WHERE s.document_id=d.id) AS summary_md5,
              position('violet cabinet' in lower(d.normalized_content)) > 0 AS marker,
              d.error_message
            FROM documents d ORDER BY d.id
        """)
                )
            )
            .mappings()
            .all()
        )
        print(json.dumps([dict(row) for row in rows]))


asyncio.run(main(sys.argv[1]))
