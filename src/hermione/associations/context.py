"""Bounded confirmed-only context for a fresh answer, never proposal prose."""

from hermione.associations.reads import confirmed_for_documents


async def answer_context(session, document_ids):
    rows = await confirmed_for_documents(session, document_ids)
    if not rows:
        return None
    values = []
    for row in sorted(rows, key=lambda item: item["id"])[:3]:
        values.append(
            {
                "connection_id": row["id"],
                "predicate": row["predicate"],
                "meaning": row["label"],
                "confirmation": row["confirmation"],
                "sources": [
                    {
                        "document_id": item["document_id"],
                        "title": item["source_title"],
                        "object_revision_id": item["object_revision_id"],
                        "fields": {
                            key: value
                            for key, value in item["details"].items()
                            if not isinstance(value, list)
                        },
                        "passages": [
                            {
                                "field": passage["field"],
                                "text": passage["text"][:160],
                                "anchor": passage["anchor"],
                            }
                            for passage in item["passages"][:2]
                        ],
                    }
                    for item in row["participants"]
                ],
            }
        )
    return {
        "origin": "current_user_confirmed_connections",
        "connections": values,
        "coverage": {
            "included": len(values),
            "available": len(rows),
            "partial": len(values) < len(rows),
        },
    }
