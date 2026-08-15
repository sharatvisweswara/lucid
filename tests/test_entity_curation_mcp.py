"""MCP adapter tests for explicit entity curation tools."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from hermione.db import async_session
from hermione.graph.service import list_entity_aliases
from hermione.mcp.server import mcp
from hermione.models.knowledge import Entity


def _get_tool(name: str):
    for tool in mcp._tool_manager._tools.values():
        if tool.name == name:
            return tool.fn
    raise KeyError(f"MCP tool {name!r} not found")


def test_entity_id_tool_schemas_require_positive_integers():
    for name, fields in {
        "entity_documents": ("entity_id",),
        "merge_entities": ("source_id", "target_id"),
        "add_entity_alias": ("entity_id",),
        "remove_entity_alias": ("entity_id", "alias_id"),
        "entity_aliases": ("entity_id",),
    }.items():
        properties = next(tool for tool in mcp._tool_manager._tools.values() if tool.name == name)
        for field in fields:
            assert properties.parameters["properties"][field]["exclusiveMinimum"] == 0


async def _entities() -> tuple[int, int]:
    async with async_session() as session:
        source = Entity(name="Open AI", entity_type="organization")
        target = Entity(name="OpenAI", entity_type="organization")
        session.add_all([source, target])
        await session.commit()
        return source.id, target.id


@pytest.mark.asyncio
async def test_mutation_tools_refuse_without_confirmation_before_service_call():
    merge = _get_tool("merge_entities")
    add = _get_tool("add_entity_alias")
    remove = _get_tool("remove_entity_alias")
    with (
        patch("hermione.graph.service.merge_entities", new_callable=AsyncMock) as merged,
        patch("hermione.graph.service.add_entity_alias", new_callable=AsyncMock) as added,
        patch("hermione.graph.service.remove_entity_alias", new_callable=AsyncMock) as removed,
    ):
        merge_result = await merge(7, 9)
        add_result = await add(9, "Open AI")
        remove_result = await remove(9, 11)

    assert "confirm=true" in merge_result
    assert "confirm=true" in add_result
    assert "confirm=true" in remove_result
    merged.assert_not_awaited()
    added.assert_not_awaited()
    removed.assert_not_awaited()


@pytest.mark.asyncio
async def test_merge_tool_reports_canonical_id_and_is_idempotent():
    source_id, target_id = await _entities()
    merge = _get_tool("merge_entities")
    documents = _get_tool("entity_documents")

    first = await merge(source_id, target_id, confirm=True)
    replay = await merge(source_id, target_id, confirm=True)

    for result in (first, replay):
        assert f"source entity {source_id}" in result
        assert f"canonical entity {target_id}" in result
        assert "OpenAI" in result
    assert "already" in replay.lower() or "idempotent" in replay.lower()
    resolved_documents = await documents(source_id)
    assert f"resolved to canonical entity {target_id}" in resolved_documents


@pytest.mark.asyncio
async def test_alias_tools_use_exact_ids_and_report_errors_and_resolution():
    source_id, target_id = await _entities()
    aliases = _get_tool("entity_aliases")
    add = _get_tool("add_entity_alias")
    remove = _get_tool("remove_entity_alias")
    merge = _get_tool("merge_entities")

    added = await add(target_id, "Open AI Labs", confirm=True)
    repeat = await add(target_id, "open ai labs", confirm=True)
    alias_id = (await list_entity_aliases(target_id))[0].alias_id
    assert alias_id is not None
    invalid = await merge(source_id, source_id, confirm=True)
    merged = await merge(source_id, target_id, confirm=True)
    listed = await aliases(source_id)
    removed = await remove(target_id, alias_id, confirm=True)

    assert f"canonical entity {target_id}" in added
    assert "already" in repeat.lower() or "alias" in repeat.lower()
    assert "invalid_merge" in invalid
    assert f"source entity {source_id}" in merged
    assert f"resolved from entity {source_id} to canonical entity {target_id}" in listed
    assert "Open AI Labs" in listed
    assert f"canonical entity {target_id}" in removed


@pytest.mark.asyncio
async def test_mutation_tools_reject_non_integer_ids():
    merge = _get_tool("merge_entities")
    result = await merge("7", 9, confirm=True)  # type: ignore[arg-type]
    assert "exact positive integer" in result


@pytest.mark.asyncio
async def test_merge_tool_passes_optional_idempotency_key():
    merge = _get_tool("merge_entities")
    service_result = SimpleNamespace(
        canonical_entity=SimpleNamespace(entity_id=9, name="OpenAI"),
        source_entity_id=7,
        affected_document_count=2,
        idempotent=False,
    )
    with patch(
        "hermione.graph.service.merge_entities",
        new_callable=AsyncMock,
        return_value=service_result,
    ) as merged:
        result = await merge(7, 9, confirm=True, idempotency_key="merge-open-ai")

    assert "canonical entity 9" in result
    merged.assert_awaited_once_with(7, 9, "merge-open-ai")


@pytest.mark.asyncio
async def test_entity_documents_validates_ids_and_reports_missing_entities():
    documents = _get_tool("entity_documents")

    assert "exact positive integer" in await documents(0)
    assert "entity_not_found" in await documents(999999)
