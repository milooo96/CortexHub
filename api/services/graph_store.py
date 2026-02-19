"""
GraphStoreService: Neo4j-backed knowledge graph for CortexHub.

Design decisions:
- Namespace isolation via an additional label on every node:
    :NS_{sanitized_namespace_id}
  where sanitized means hyphens replaced with underscores and the string
  is prefixed with "NS_" (e.g. namespace "abc-123" -> label "NS_abc_123").
- All Cypher queries use parameterised values.  Labels are the only place
  where string interpolation is used (Neo4j does not support parameterised
  labels/relationship types), and those values are always derived from
  controlled inputs, never raw user data.
- Node types: Memory, Entity, Agent, Project, Task, Concept
- Relationship types: CREATED, BELONGS_TO, CONTRADICTS, SUPERSEDES,
    REFERENCES, INFORMED_BY, COLLABORATED_WITH
"""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Any, Optional

if TYPE_CHECKING:
    from neo4j import AsyncDriver

from api.config import Settings

# Allowed relationship types -- guard against injection via relation_type.
_ALLOWED_REL_TYPES: frozenset[str] = frozenset(
    {
        "CREATED",
        "BELONGS_TO",
        "CONTRADICTS",
        "SUPERSEDES",
        "REFERENCES",
        "INFORMED_BY",
        "COLLABORATED_WITH",
    }
)

# Allowed node labels -- guard add_edge / traverse callers.
_ALLOWED_NODE_TYPES: frozenset[str] = frozenset(
    {
        "Memory",
        "Entity",
        "Agent",
        "Project",
        "Task",
        "Concept",
    }
)


def _ns_label(namespace_id: str) -> str:
    """Return the Cypher-safe namespace label for *namespace_id*.

    Replaces hyphens with underscores and prepends "NS_".
    """
    sanitized = re.sub(r"[^A-Za-z0-9_]", "_", namespace_id)
    return f"NS_{sanitized}"


def _validate_rel_type(rel_type: str) -> str:
    if rel_type not in _ALLOWED_REL_TYPES:
        raise ValueError(
            f"Unsupported relation type: {rel_type!r}. "
            f"Allowed: {sorted(_ALLOWED_REL_TYPES)}"
        )
    return rel_type


class GraphStoreService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._driver: Optional["AsyncDriver"] = None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def initialize(self) -> None:
        """Create the Neo4j driver and ensure baseline indexes exist."""
        # Import lazily so test environments without full Neo4j optional
        # dependency compatibility can still import this module.
        from neo4j import AsyncGraphDatabase

        self._driver = AsyncGraphDatabase.driver(
            self._settings.NEO4J_URI,
            auth=(self._settings.NEO4J_USER, self._settings.resolved_neo4j_password),
        )
        await self._create_indexes()

    @property
    def driver(self) -> Optional["AsyncDriver"]:
        return self._driver

    async def _create_indexes(self) -> None:
        """Create indexes that are not namespace-specific."""
        if self._driver is None:
            raise RuntimeError("GraphStoreService is not initialized.")
        index_statements = [
            # Uniqueness + lookup on memory_id across all Memory nodes.
            "CREATE INDEX memory_id_index IF NOT EXISTS FOR (m:Memory) ON (m.memory_id)",
            # Lookup on entity_id across all Entity nodes.
            "CREATE INDEX entity_id_index IF NOT EXISTS FOR (e:Entity) ON (e.entity_id)",
            # Lookup on node_id for generic graph traversal.
            "CREATE INDEX node_id_index IF NOT EXISTS FOR (n:Node) ON (n.node_id)",
        ]
        async with self._driver.session() as session:
            for stmt in index_statements:
                await session.run(stmt)

    async def close(self) -> None:
        """Close the Neo4j driver and release resources."""
        if self._driver is not None:
            await self._driver.close()
            self._driver = None

    async def ping(self) -> bool:
        if self._driver is None:
            return False
        async with self._driver.session() as session:
            result = await session.run("RETURN 1 AS ok")
            row = await result.single()
        return bool(row and row.get("ok") == 1)

    # ------------------------------------------------------------------
    # Node creation
    # ------------------------------------------------------------------

    async def create_memory_node(
        self, namespace_id: str, memory_id: str, summary: str
    ) -> None:
        """Merge a Memory node into the graph for the given namespace.

        Uses MERGE so the operation is idempotent -- calling it twice with
        the same *memory_id* will not create a duplicate node.
        """
        if self._driver is None:
            raise RuntimeError("GraphStoreService is not initialized.")
        ns = _ns_label(namespace_id)
        # Labels cannot be parameterised in Cypher, so we use safe string
        # interpolation for the label only.
        query = (
            f"MERGE (m:Memory:{ns} {{memory_id: $memory_id}}) "
            "SET m.summary = $summary, "
            "    m.namespace_id = $namespace_id "
            "RETURN m"
        )
        async with self._driver.session() as session:
            await session.run(
                query,
                memory_id=memory_id,
                summary=summary,
                namespace_id=namespace_id,
            )

    async def create_entities(
        self, namespace_id: str, entities: list[dict[str, Any]]
    ) -> int:
        """Merge Entity nodes for each item in *entities*.

        Each dict in *entities* must have at least:
            - "entity_id": str   -- unique identifier
            - "name": str        -- human-readable label
        Optional keys: "entity_type" (defaults to "Entity"), "metadata".

        Returns the count of nodes actually created (not merged).
        """
        if not entities:
            return 0
        if self._driver is None:
            raise RuntimeError("GraphStoreService is not initialized.")

        ns = _ns_label(namespace_id)
        created = 0

        async with self._driver.session() as session:
            for entity in entities:
                entity_id = entity["entity_id"]
                name = entity.get("name", entity_id)
                entity_type = entity.get("entity_type", "Entity")
                metadata = entity.get("metadata", {})
                metadata_json = json.dumps(metadata or {})

                # Validate entity_type to prevent label injection.
                if entity_type not in _ALLOWED_NODE_TYPES:
                    entity_type = "Entity"

                query = (
                    f"MERGE (e:{entity_type}:{ns} {{entity_id: $entity_id}}) "
                    "ON CREATE SET "
                    "  e.name = $name, "
                    "  e.namespace_id = $namespace_id, "
                    "  e.metadata_json = $metadata_json, "
                    "  e._created = true "
                    "ON MATCH SET e._created = false "
                    "RETURN e._created AS was_created"
                )
                result = await session.run(
                    query,
                    entity_id=entity_id,
                    name=name,
                    namespace_id=namespace_id,
                    metadata_json=metadata_json,
                )
                record = await result.single()
                if record and record["was_created"]:
                    created += 1

        return created

    # ------------------------------------------------------------------
    # Edge management
    # ------------------------------------------------------------------

    async def add_edge(
        self,
        namespace_id: str,
        from_id: str,
        to_id: str,
        relation_type: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Create or merge a directed relationship between two nodes.

        The nodes are matched by their *node_id* or *memory_id* or
        *entity_id* (whichever is present) within the namespace.  The
        relationship carries the supplied *metadata* as properties.

        Raises ValueError if *relation_type* is not in _ALLOWED_REL_TYPES.
        """
        if self._driver is None:
            raise RuntimeError("GraphStoreService is not initialized.")
        rel = _validate_rel_type(relation_type)
        ns = _ns_label(namespace_id)
        meta = metadata or {}

        # Attempt to match on any of the canonical ID properties.
        query = (
            f"MATCH (a:{ns}) "
            "WHERE a.memory_id = $from_id OR a.entity_id = $from_id OR a.node_id = $from_id "
            f"MATCH (b:{ns}) "
            "WHERE b.memory_id = $to_id OR b.entity_id = $to_id OR b.node_id = $to_id "
            f"MERGE (a)-[r:{rel}]->(b) "
            "SET r += $metadata "
            "RETURN r"
        )
        async with self._driver.session() as session:
            await session.run(
                query,
                from_id=from_id,
                to_id=to_id,
                metadata=meta,
            )

    # ------------------------------------------------------------------
    # Graph traversal
    # ------------------------------------------------------------------

    async def traverse(
        self,
        namespace_id: str,
        node_id: str,
        depth: int = 2,
        relation_types: Optional[list[str]] = None,
    ) -> dict[str, Any]:
        """Traverse the graph from *node_id* up to *depth* hops.

        Returns:
            {
                "nodes": [{"id": ..., "labels": [...], "properties": {...}}, ...],
                "edges": [{"from": ..., "to": ..., "type": ..., "properties": {...}}, ...],
            }
        """
        if self._driver is None:
            raise RuntimeError("GraphStoreService is not initialized.")
        ns = _ns_label(namespace_id)

        # Build the relationship type filter for Cypher.
        if relation_types:
            validated = [_validate_rel_type(r) for r in relation_types]
            rel_pattern = "|".join(validated)
            rel_clause = f"[r:{rel_pattern}*1..{int(depth)}]"
        else:
            rel_clause = f"[r*1..{int(depth)}]"

        # Fallback query without APOC for environments that don't have it.
        fallback_query = (
            f"MATCH path = (start:{ns})-{rel_clause}-(end:{ns}) "
            "WHERE start.memory_id = $node_id OR start.entity_id = $node_id OR start.node_id = $node_id "
            "UNWIND nodes(path) AS n "
            "UNWIND relationships(path) AS r "
            "RETURN collect(DISTINCT n) AS nodes, collect(DISTINCT r) AS relationships"
        )

        nodes_out: list[dict[str, Any]] = []
        edges_out: list[dict[str, Any]] = []

        async with self._driver.session() as session:
            # Try the simple variable-length path query (no APOC dependency).
            result = await session.run(
                fallback_query,
                node_id=node_id,
            )
            records = await result.data()

        seen_node_ids: set[Any] = set()
        seen_edge_ids: set[Any] = set()

        for record in records:
            for node in record.get("nodes", []) or []:
                nid = node.element_id if hasattr(node, "element_id") else id(node)
                if nid not in seen_node_ids:
                    seen_node_ids.add(nid)
                    nodes_out.append(
                        {
                            "id": nid,
                            "labels": list(node.labels),
                            "properties": dict(node),
                        }
                    )
            for rel in record.get("relationships", []) or []:
                rid = rel.element_id if hasattr(rel, "element_id") else id(rel)
                if rid not in seen_edge_ids:
                    seen_edge_ids.add(rid)
                    edges_out.append(
                        {
                            "from": rel.start_node.element_id
                            if hasattr(rel.start_node, "element_id")
                            else str(rel.start_node),
                            "to": rel.end_node.element_id
                            if hasattr(rel.end_node, "element_id")
                            else str(rel.end_node),
                            "type": rel.type,
                            "properties": dict(rel),
                        }
                    )

        return {"nodes": nodes_out, "edges": edges_out}

    async def get_related(
        self, namespace_id: str, memory_ids: list[str]
    ) -> dict[str, dict[str, Any]]:
        """Return related entities and relations for each memory ID.

        Returns:
            {
                "<memory_id>": {
                    "entities": [{"entity_id": ..., "name": ..., ...}, ...],
                    "relations": [{"from": ..., "to": ..., "type": ..., ...}, ...],
                },
                ...
            }
        """
        if not memory_ids:
            return {}
        if self._driver is None:
            raise RuntimeError("GraphStoreService is not initialized.")

        ns = _ns_label(namespace_id)
        result_map: dict[str, dict[str, Any]] = {
            mid: {"entities": [], "relations": []} for mid in memory_ids
        }

        query = (
            f"MATCH (m:Memory:{ns}) "
            "WHERE m.memory_id IN $memory_ids "
            "OPTIONAL MATCH (m)-[r]-(related) "
            "RETURN m.memory_id AS memory_id, "
            "       collect(DISTINCT related) AS entities, "
            "       collect(DISTINCT r) AS relations"
        )

        async with self._driver.session() as session:
            result = await session.run(query, memory_ids=memory_ids)
            records = await result.data()

        for record in records:
            mid = record.get("memory_id")
            if mid not in result_map:
                continue

            entities: list[dict[str, Any]] = []
            for node in record.get("entities") or []:
                if node is not None:
                    entities.append(dict(node))

            relations: list[dict[str, Any]] = []
            for rel in record.get("relations") or []:
                if rel is not None:
                    relations.append(
                        {
                            "from": rel.start_node.get("memory_id")
                            or rel.start_node.get("entity_id")
                            or str(rel.start_node.element_id),
                            "to": rel.end_node.get("memory_id")
                            or rel.end_node.get("entity_id")
                            or str(rel.end_node.element_id),
                            "type": rel.type,
                            "properties": dict(rel),
                        }
                    )

            result_map[mid]["entities"] = entities
            result_map[mid]["relations"] = relations

        return result_map
