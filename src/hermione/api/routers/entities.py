"""Entity endpoints — wrap hermione.graph.service."""

from fastapi import APIRouter

from hermione.api.errors import APIError
from hermione.api.schemas import (
    ConnectedEntityGroup,
    ConnectedEntityModel,
    EntityDetailResponse,
    EntityDocumentModel,
    EntityModel,
    EntityTypeGroup,
)
from hermione.graph.service import get_entities, get_entity_detail

router = APIRouter()


@router.get("/entities", response_model=list[EntityTypeGroup])
async def list_entities(
    query: str = "",
    type: str = "",
) -> list[EntityTypeGroup]:
    """List entities grouped by type, up to 50 per type with total count."""
    groups = await get_entities(query=query, entity_type=type)
    return [
        EntityTypeGroup(
            entity_type=g.entity_type,
            entities=[EntityModel.model_validate(e) for e in g.entities],
            total_count=g.total_count,
        )
        for g in groups
    ]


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
    )
