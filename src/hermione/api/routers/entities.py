"""Entity endpoints — wrap hermione.graph.service."""

from fastapi import APIRouter, Header, Query

from hermione.api.errors import APIError
from hermione.api.schemas import (
    ConnectedEntityGroup,
    ConnectedEntityModel,
    CreateEntityAliasRequest,
    EntityAliasModel,
    EntityCurationEventModel,
    EntityCurationResponse,
    EntityDetailResponse,
    EntityDocumentModel,
    EntityModel,
    EntityTypeGroup,
    MergeEntitiesRequest,
)
from hermione.graph.service import (
    EntityCurationError,
    add_entity_alias,
    get_entities,
    get_entity_detail,
    merge_entities,
    remove_entity_alias,
)

router = APIRouter()


def _curation_error(exc: EntityCurationError) -> APIError:
    """Translate graph policy errors into the stable HTTP error contract."""
    status_code = (
        404
        if exc.code in {"entity_not_found", "alias_not_found"}
        else 409
        if exc.code in {"alias_conflict", "merge_conflict", "idempotency_conflict"}
        else 400
    )
    return APIError(exc.code, str(exc), status_code)


async def _canonical_model(entity_id: int) -> EntityModel:
    """Load the canonical entity shape returned by every curation action."""
    detail = await get_entity_detail(entity_id)
    if detail is None:  # pragma: no cover - guarded by graph-service mutations
        raise APIError("not_found", f"entity {entity_id} not found", 404)
    return EntityModel.model_validate(detail.entity)


@router.get("/entities", response_model=list[EntityTypeGroup])
async def list_entities(
    query: str = "",
    type: str = "",
    limit: int = Query(default=50, ge=0),
) -> list[EntityTypeGroup]:
    """List at most ``limit`` canonical entities, grouped by type."""
    groups = await get_entities(query=query, entity_type=type, per_type_limit=limit)
    remaining = limit
    response: list[EntityTypeGroup] = []
    for group in groups:
        entities = group.entities[:remaining]
        remaining -= len(entities)
        if entities:
            response.append(
                EntityTypeGroup(
                    entity_type=group.entity_type,
                    entities=[EntityModel.model_validate(entity) for entity in entities],
                    total_count=group.total_count,
                )
            )
    return response


@router.get("/entities/{entity_id}", response_model=EntityDetailResponse)
async def get_entity(entity_id: int) -> EntityDetailResponse:
    """Return an entity with its documents and co-occurring entities."""
    detail = await get_entity_detail(entity_id)
    if detail is None:
        raise APIError("not_found", f"entity {entity_id} not found", 404)
    return EntityDetailResponse(
        entity=EntityModel.model_validate(detail.entity),
        documents=[EntityDocumentModel.model_validate(d) for d in detail.documents],
        connected_entities=[
            ConnectedEntityGroup(
                entity_type=g.entity_type,
                entities=[ConnectedEntityModel.model_validate(c) for c in g.entities],
                total_count=g.total_count,
            )
            for g in detail.connected_entities
        ],
        resolved_from_entity_id=detail.resolved_from_entity_id,
        aliases=[EntityAliasModel.model_validate(alias) for alias in detail.aliases],
        curation_events=[
            EntityCurationEventModel.model_validate(event) for event in detail.curation_events
        ],
    )


@router.post(
    "/entities/{entity_id}/aliases",
    response_model=EntityCurationResponse,
)
async def create_alias(
    entity_id: int,
    body: CreateEntityAliasRequest,
) -> EntityCurationResponse:
    """Add a manual spelling alias to an active canonical entity."""
    try:
        alias = await add_entity_alias(entity_id, body.name)
    except EntityCurationError as exc:
        raise _curation_error(exc) from exc
    return EntityCurationResponse(
        operation="alias_added",
        entity=await _canonical_model(alias.canonical_entity_id),
        alias=EntityAliasModel.model_validate(alias),
    )


@router.delete(
    "/entities/{entity_id}/aliases/{alias_id}",
    response_model=EntityCurationResponse,
)
async def delete_alias(entity_id: int, alias_id: int) -> EntityCurationResponse:
    """Remove one manual alias from an active canonical entity."""
    try:
        alias = await remove_entity_alias(entity_id, alias_id)
    except EntityCurationError as exc:
        raise _curation_error(exc) from exc
    return EntityCurationResponse(
        operation="alias_removed",
        entity=await _canonical_model(alias.canonical_entity_id),
        alias=EntityAliasModel.model_validate(alias),
    )


@router.post(
    "/entities/{source_id}/merge",
    response_model=EntityCurationResponse,
)
async def merge_entity(
    source_id: int,
    body: MergeEntitiesRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> EntityCurationResponse:
    """Explicitly merge a source entity into a selected canonical target."""
    try:
        result = await merge_entities(source_id, body.target_entity_id, idempotency_key)
    except EntityCurationError as exc:
        raise _curation_error(exc) from exc
    return EntityCurationResponse(
        operation=result.operation,
        entity=EntityModel.model_validate(result.canonical_entity),
        source_entity_id=result.source_entity_id,
        affected_document_count=result.affected_document_count,
        idempotent=result.idempotent,
    )
