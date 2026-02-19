"""Knowledge-graph endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status

from api.dependencies import get_graph_store, get_namespace_id
from api.models import GraphUpdateRequest, GraphUpdateResponse, TraverseResponse

router = APIRouter(tags=["graph"])


@router.post("/graph/update", response_model=GraphUpdateResponse, status_code=status.HTTP_200_OK)
async def update_graph(
    body: GraphUpdateRequest,
    namespace_id: str = Depends(get_namespace_id),
    graph_store=Depends(get_graph_store),
) -> GraphUpdateResponse:
    nodes_created = 0
    edges_created = 0

    if body.entities:
        try:
            nodes_created = await graph_store.create_entities(
                namespace_id=namespace_id,
                entities=body.entities,
            )
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Failed to create entities: {exc}",
            ) from exc

    for relation in body.relations:
        from_id = relation.get("from_id") or relation.get("from")
        to_id = relation.get("to_id") or relation.get("to")
        relation_type = relation.get("relation_type") or relation.get("type")
        metadata = relation.get("metadata") or {}

        if not from_id or not to_id or not relation_type:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Each relation requires from_id, to_id and relation_type.",
            )

        try:
            await graph_store.add_edge(
                namespace_id=namespace_id,
                from_id=from_id,
                to_id=to_id,
                relation_type=relation_type,
                metadata=metadata,
            )
            edges_created += 1
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Failed to create relation {relation_type}: {exc}",
            ) from exc

    return GraphUpdateResponse(
        status="updated",
        nodes_created=nodes_created,
        edges_created=edges_created,
    )


@router.get("/graph/traverse", response_model=TraverseResponse, status_code=status.HTTP_200_OK)
async def traverse_graph(
    node_id: str = Query(..., description="Starting node ID for traversal"),
    depth: int = Query(2, ge=1, le=4, description="Traversal depth"),
    relation_types: str | None = Query(
        None, description="Comma-separated relation type filters"
    ),
    namespace_id: str = Depends(get_namespace_id),
    graph_store=Depends(get_graph_store),
) -> TraverseResponse:
    relation_type_list = None
    if relation_types:
        relation_type_list = [item.strip() for item in relation_types.split(",") if item.strip()]

    try:
        graph = await graph_store.traverse(
            namespace_id=namespace_id,
            node_id=node_id,
            depth=depth,
            relation_types=relation_type_list,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Traversal failed for node '{node_id}': {exc}",
        ) from exc

    return TraverseResponse(nodes=graph.get("nodes", []), edges=graph.get("edges", []))
