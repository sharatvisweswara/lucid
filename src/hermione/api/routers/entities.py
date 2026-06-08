"""Entity endpoints — wrap hermione.graph.service."""

from fastapi import APIRouter

from hermione.api.errors import APIError
from hermione.api.schemas import (
    ConnectedEntityModel,
    EntityDetailResponse,
    EntityDocumentModel,
    EntityModel,
)
from hermione.graph.service import get_entities, get_entity_detail

router = APIRouter()


@router.get("/entities", response_model=list[EntityModel])
async def list_entities(
    query: str = "",
    type: str = "",
    limit: int = 50,
) -> list[EntityModel]:
    """List entities, optionally filtered by name query and/or type."""
    results = await get_entities(query=query, entity_type=type, limit=limit)
    return [EntityModel.model_validate(r) for r in results]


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
            ConnectedEntityModel.model_validate(c) for c in detail.connected_entities
        ],
    )
