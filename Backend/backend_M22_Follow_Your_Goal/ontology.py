"""M04's concept graph, as M22 reads it.

M04 owns the ontology. M22 reads the whole graph from M04's
`GET /v1/concepts/graph` and keeps a snapshot (`ontology/graph.snapshot.json`,
written by `jobs/refresh_graph.py`) so it can clone and run alone — the same
arrangement M05 has for its bank. Which one is in use travels with the data
(`source`) and `/v1/deps` says so: a goal planned against a stale copy should
be able to tell.
"""

from __future__ import annotations

import json
import logging
import os
import time
import urllib.request
from collections import defaultdict, deque
from dataclasses import dataclass, field

from . import config

log = logging.getLogger("uvicorn.error")

PREREQ = "prerequisite_of"
RELATED = "co_occurs_with"
SPECIALISES = "specialises"


class GraphError(RuntimeError):
    """No graph could be read. There is no sensible empty default."""


@dataclass(frozen=True)
class Concept:
    id: str
    name: str
    domain: str
    level: str
    facets: tuple[str, ...] = ()
    aliases: tuple[str, ...] = ()
    typical_question_time_s: int = 300


@dataclass
class ConceptGraph:
    concepts: dict[str, Concept]
    edges: list[tuple[str, str, str, float]]
    version: str = "unknown"
    reviewed: bool = False
    source: str = "snapshot"
    _prereqs: dict[str, list[tuple[str, float]]] = field(default_factory=dict)
    _dependents: dict[str, list[tuple[str, float]]] = field(default_factory=dict)
    _related: dict[str, set[str]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        prereqs: dict[str, list[tuple[str, float]]] = defaultdict(list)
        dependents: dict[str, list[tuple[str, float]]] = defaultdict(list)
        related: dict[str, set[str]] = defaultdict(set)
        for src, dst, kind, strength in self.edges:
            if kind == PREREQ:
                prereqs[dst].append((src, strength))
                dependents[src].append((dst, strength))
            elif kind == RELATED:
                related[src].add(dst)
                related[dst].add(src)
        self._prereqs = dict(prereqs)
        self._dependents = dict(dependents)
        self._related = dict(related)

    def __contains__(self, concept_id: object) -> bool:
        return concept_id in self.concepts

    def get(self, concept_id: str) -> Concept | None:
        return self.concepts.get(concept_id)

    def name(self, concept_id: str) -> str:
        concept = self.concepts.get(concept_id)
        return concept.name if concept else concept_id.split(":")[-1].replace("_", " ")

    def prerequisites(self, concept_id: str) -> list[tuple[str, float]]:
        return list(self._prereqs.get(concept_id, ()))

    def dependents(self, concept_id: str) -> list[tuple[str, float]]:
        return list(self._dependents.get(concept_id, ()))

    def related(self, concept_id: str) -> set[str]:
        return set(self._related.get(concept_id, ()))

    def ancestors(
        self, concept_id: str, *, max_hops: int = 3, min_strength: float = 0.5
    ) -> dict[str, tuple[int, float]]:
        """Everything this concept is built on: id -> (hops, path strength).
        Weak edges are not followed: a 0.4 prerequisite is a correlation, and
        pulling it into a goal would make every roadmap start at variables."""
        found: dict[str, tuple[int, float]] = {}
        queue: deque[tuple[str, int, float]] = deque([(concept_id, 0, 1.0)])
        while queue:
            node, hops, strength = queue.popleft()
            if hops >= max_hops:
                continue
            for src, edge in self._prereqs.get(node, ()):
                carried = strength * edge
                if edge < min_strength:
                    continue
                if src not in found or carried > found[src][1]:
                    found[src] = (hops + 1, carried)
                    queue.append((src, hops + 1, carried))
        found.pop(concept_id, None)
        return found

    def depth_within(self, subset: set[str]) -> dict[str, int]:
        """Longest prerequisite chain ending at each concept, counting only
        edges inside `subset`: the difficulty layer a roadmap orders by."""
        depth: dict[str, int] = {}

        def visit(node: str, trail: frozenset[str]) -> int:
            if node in depth:
                return depth[node]
            best = 0
            for src, _ in self._prereqs.get(node, ()):
                if src in subset and src not in trail:
                    best = max(best, visit(src, trail | {src}) + 1)
            depth[node] = best
            return best

        for concept_id in subset:
            visit(concept_id, frozenset({concept_id}))
        return depth

    def topo_order(self, subset: set[str], key=None) -> list[str]:  # noqa: ANN001
        """Prerequisites first; among the free ones, `key` decides (Kahn)."""
        indegree = {c: 0 for c in subset}
        for c in subset:
            for src, _ in self._prereqs.get(c, ()):
                if src in subset:
                    indegree[c] += 1
        ready = sorted((c for c, d in indegree.items() if d == 0), key=key)
        out: list[str] = []
        while ready:
            node = ready.pop(0)
            out.append(node)
            for dst, _ in self._dependents.get(node, ()):
                if dst in indegree:
                    indegree[dst] -= 1
                    if indegree[dst] == 0:
                        ready.append(dst)
            ready.sort(key=key)
        # A cycle would leave nodes behind; M04's lint forbids one, but a
        # snapshot is not linted, so they are appended rather than lost.
        out.extend(sorted(c for c in subset if c not in out))
        return out


def parse(document: dict, *, source: str) -> ConceptGraph:
    concepts = {}
    for raw in document.get("concepts") or []:
        concepts[raw["id"]] = Concept(
            id=raw["id"],
            name=raw.get("name") or raw["id"],
            domain=str(raw.get("domain") or ""),
            level=str(raw.get("level") or "intermediate"),
            facets=tuple(raw.get("facets") or ()),
            aliases=tuple(raw.get("aliases") or ()),
            typical_question_time_s=int(raw.get("typical_question_time_s") or 300),
        )
    if not concepts:
        raise GraphError(f"the {source} graph has no concepts")
    edges = [
        (e["src"], e["dst"], str(e["kind"]), float(e.get("strength", 1.0)))
        for e in document.get("edges") or []
        if e.get("src") in concepts and e.get("dst") in concepts
    ]
    return ConceptGraph(
        concepts=concepts,
        edges=edges,
        version=str(document.get("ontology_version") or "unknown"),
        reviewed=bool(document.get("faculty_reviewed", False)),
        source=source,
    )


def _m04_base() -> str | None:
    override = os.getenv("M04_BASE_URL")
    if override:
        return override
    try:
        manifest = json.loads(config.MODULE_JSON.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    for dep in manifest.get("depends_on") or []:
        if dep.get("module") == "M04":
            return dep.get("base_url")
    return None


def _live() -> ConceptGraph | None:
    if os.getenv("M22_GRAPH_SOURCE") == "snapshot":
        return None
    base = _m04_base()
    if not base:
        return None
    try:
        with urllib.request.urlopen(
            f"{base.rstrip('/')}/v1/concepts/graph", timeout=config.UPSTREAM_TIMEOUT_S
        ) as response:
            return parse(json.loads(response.read()), source="m04")
    except Exception as exc:  # noqa: BLE001 - the snapshot is the answer
        log.info("M22: M04's graph unavailable (%s); using the snapshot", exc)
        return None


def _snapshot() -> ConceptGraph:
    if not config.GRAPH_SNAPSHOT.exists():
        raise GraphError(
            f"no graph snapshot at {config.GRAPH_SNAPSHOT} and M04 is not answering. "
            "Run jobs/refresh_graph.py once with the Memory repo beside this one."
        )
    return parse(json.loads(config.GRAPH_SNAPSHOT.read_text(encoding="utf-8")), source="snapshot")


_cached: ConceptGraph | None = None
_loaded_at = 0.0


def load(*, refresh: bool = False) -> ConceptGraph:
    global _cached, _loaded_at
    fresh = time.monotonic() - _loaded_at < config.GRAPH_TTL_S
    if _cached is not None and fresh and not refresh:
        return _cached
    graph = _live() or (_cached if _cached is not None and _cached.source == "m04" else None)
    _cached = graph or _snapshot()
    _loaded_at = time.monotonic()
    return _cached


def reset() -> None:
    global _cached, _loaded_at
    _cached, _loaded_at = None, 0.0
