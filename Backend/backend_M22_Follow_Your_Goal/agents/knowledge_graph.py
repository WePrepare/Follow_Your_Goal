"""Knowledge Graph Agent — the goal as a graph, not a list.

Starts from the role's competencies (Role Intelligence) and adds what they
stand on: a core or stack concept's strong prerequisites (edge strength ≥ 0.7,
two hops) join the goal as `foundation` nodes, so "React depends on
JavaScript" and "query optimisation depends on indexing" are edges the
roadmap orders by rather than facts a student is expected to know.

Every edge comes from M04's graph; nothing is invented here. What this adds
is the goal's view of it: which area a concept serves, its weight, its depth
(the longest prerequisite chain inside the goal — the difficulty layer), and
which other active goals need it too (shared competencies, counted once).
"""

from __future__ import annotations

import hashlib
from collections import Counter

from ..catalogue import Catalogue
from ..ontology import PREREQ, RELATED, ConceptGraph
from ..schemas import Edge, GoalGraph, Node
from .role_intel import RoleProfile

FOUNDATION_HOPS = 2
FOUNDATION_MIN_STRENGTH = 0.7
FOUNDATION_LIMIT = 24
#: A foundation counts this much of an average competency toward readiness:
#: enough that it is planned, not so much that it outweighs the role.
FOUNDATION_SHARE = 0.25


def build(
    catalogue: Catalogue,
    graph: ConceptGraph,
    role: RoleProfile,
    *,
    shared: dict[str, list[str]] | None = None,
) -> GoalGraph:
    shared = shared or {}
    present = {c.concept_id: c for c in role.competencies}

    # Foundations: strong prerequisites of what the role needs, ranked by how
    # much of the goal stands on them.
    pull: Counter[str] = Counter()
    serves: dict[str, list[str]] = {}
    for c in role.competencies:
        if c.tier not in ("core", "stack"):
            continue
        for anc, (_, strength) in graph.ancestors(
            c.concept_id, max_hops=FOUNDATION_HOPS, min_strength=FOUNDATION_MIN_STRENGTH
        ).items():
            if anc in present:
                continue
            pull[anc] += strength * c.weight
            serves.setdefault(anc, []).append(c.concept_id)
    foundations = [cid for cid, _ in pull.most_common(FOUNDATION_LIMIT)]

    mean = sum(c.weight for c in role.competencies) / max(len(role.competencies), 1)
    raw: dict[str, float] = {c.concept_id: c.weight for c in role.competencies}
    for cid in foundations:
        raw[cid] = mean * FOUNDATION_SHARE
    total = sum(raw.values()) or 1.0

    ids = set(raw)
    depth = graph.depth_within(ids)
    nodes: list[Node] = []
    for cid in ids:
        concept = graph.get(cid)
        if concept is None:
            continue
        comp = present.get(cid)
        if comp is not None:
            area, areas, tier, because, option = comp.area, list(comp.areas), comp.tier, comp.because, comp.option
        else:
            # A foundation belongs to the area of what it serves most.
            servers = sorted(serves[cid], key=lambda s: -present[s].weight)
            area = present[servers[0]].area
            areas, tier, option = [area], "foundation", None
            names = ", ".join(graph.name(s) for s in servers[:2])
            because = f"Comes before {names}"
        prereqs = [src for src, _ in graph.prerequisites(cid) if src in ids]
        dependents = [dst for dst, _ in graph.dependents(cid) if dst in ids]
        nodes.append(
            Node(
                concept_id=cid,
                name=concept.name,
                domain=concept.domain,
                level=concept.level,
                area=area,
                areas=areas,
                tier=tier,
                weight=round(raw[cid] / total, 5),
                because=because,
                depth=depth.get(cid, 0),
                prerequisites=sorted(prereqs),
                dependents=sorted(dependents),
                related=sorted(r for r in graph.related(cid) if r in ids),
                facets=list(concept.facets),
                asked_in=role.asked_in.get(cid, 0),
                option=option,
                shared_with=sorted(shared.get(cid, [])),
            )
        )
    nodes.sort(key=lambda n: (-n.weight, n.name))

    edges: list[Edge] = []
    for src, dst, kind, strength in graph.edges:
        if src in ids and dst in ids and kind in (PREREQ, RELATED, "specialises"):
            edges.append(Edge(src=src, dst=dst, kind=kind, strength=strength))

    role_def = catalogue.role(role.role_id)
    areas: dict[str, dict] = {}
    for area_id, weight in sorted(role_def.areas.items(), key=lambda kv: -kv[1]):
        area = catalogue.areas[area_id]
        members = [n.concept_id for n in nodes if n.area == area_id]
        areas[area_id] = {
            "name": area.name,
            "short": area.short,
            "track": area.track,
            "weight": weight,
            "concepts": members,
            "count": len(members),
        }

    digest = hashlib.sha1(
        "|".join([graph.version, *sorted(ids), repr(sorted(role.stack.items()))]).encode()
    ).hexdigest()[:12]
    return GoalGraph(
        role_id=role.role_id,
        stack=role.stack,
        nodes=nodes,
        edges=edges,
        areas=areas,
        ontology_version=graph.version,
        ontology_source=graph.source,
        hash=digest,
        postings=role.postings,
        companies=role.companies,
    )


def shared_map(graphs: dict[str, GoalGraph], titles: dict[str, str]) -> dict[str, dict[str, list[str]]]:
    """goal id -> concept id -> the OTHER goals (by title) that need it."""
    owners: dict[str, list[str]] = {}
    for goal_id, g in graphs.items():
        for n in g.nodes:
            if n.tier != "foundation":
                owners.setdefault(n.concept_id, []).append(goal_id)
    out: dict[str, dict[str, list[str]]] = {gid: {} for gid in graphs}
    for cid, goal_ids in owners.items():
        if len(goal_ids) < 2:
            continue
        for gid in goal_ids:
            out[gid][cid] = [titles[o] for o in goal_ids if o != gid]
    return out
