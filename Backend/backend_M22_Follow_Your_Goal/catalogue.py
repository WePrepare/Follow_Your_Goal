"""The role catalogue: roles, the areas they are made of, and stack choices.

Loaded from `catalogue/*.yaml` and checked against M04's graph at load time:
an area naming a concept M04 does not know, a role naming an area that does
not exist, or a stack default that is not an option all fail here, with a
sentence, rather than as a goal whose graph is silently one node short.

The Haveloc evidence (`catalogue/haveloc_index.json`, written by
`jobs/sync_haveloc.py` from the postings themselves) is optional: without it
every role still works, it just cannot say which companies asked for it.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

import yaml

from . import config
from .ontology import ConceptGraph

#: How much one concept counts inside its area: what the area MEANS, what
#: rounds it out, and what the student's chosen technology adds.
UNITS = {"core": 2.0, "stack": 2.0, "supporting": 1.0}


class CatalogueError(ValueError):
    pass


@dataclass(frozen=True)
class Area:
    id: str
    name: str
    short: str
    track: str
    core: tuple[str, ...]
    supporting: tuple[str, ...]
    slots: tuple[str, ...]


@dataclass(frozen=True)
class Option:
    id: str
    name: str
    concepts: tuple[str, ...]
    why: str = ""
    watch: str = ""


@dataclass(frozen=True)
class Slot:
    id: str
    name: str
    choose: str  # one | many
    max: int
    options: dict[str, Option]


@dataclass(frozen=True)
class Role:
    id: str
    name: str
    category: str
    summary: str
    haveloc: tuple[str, ...]
    m02: str | None
    areas: dict[str, float]
    stack: dict[str, Any]
    outside_scope: str | None = None


@dataclass
class Catalogue:
    version: str
    categories: list[dict]
    areas: dict[str, Area]
    slots: dict[str, Slot]
    roles: dict[str, Role]
    haveloc: dict = field(default_factory=dict)

    def role(self, role_id: str) -> Role:
        try:
            return self.roles[role_id]
        except KeyError:
            raise CatalogueError(f"There is no role called {role_id!r}.") from None

    def role_slots(self, role: Role) -> list[str]:
        """The stack slots this role can choose: its areas' slots, in order."""
        seen: list[str] = []
        for area_id in role.areas:
            for slot in self.areas[area_id].slots:
                if slot not in seen:
                    seen.append(slot)
        for slot in role.stack:
            if slot not in seen:
                seen.append(slot)
        return seen

    def evidence_for(self, role_id: str) -> dict:
        return (self.haveloc.get("roles") or {}).get(role_id) or {}


@dataclass(frozen=True)
class Competency:
    """One concept as a goal needs it."""

    concept_id: str
    #: The area it counts most in, and every area that holds it.
    area: str
    areas: tuple[str, ...]
    #: Its share of the goal, 0..1 over all competencies.
    weight: float
    #: core · stack · supporting · foundation
    tier: str
    #: Why it is in the goal, in words: "Backend · Spring Boot (your stack)".
    because: str
    #: The stack option that brought it in, when one did.
    option: str | None = None


def _concepts(raw: Any) -> tuple[str, ...]:
    return tuple(str(c) for c in (raw or []))


def _read(name: str) -> dict:
    return yaml.safe_load((config.CATALOGUE_DIR / name).read_text(encoding="utf-8")) or {}


@lru_cache(maxsize=1)
def load() -> Catalogue:
    areas_raw = _read("areas.yaml").get("areas") or {}
    slots_raw = _read("stacks.yaml").get("slots") or {}
    roles_doc = _read("roles.yaml")
    areas = {
        aid: Area(
            id=aid,
            name=a["name"],
            short=a.get("short") or a["name"],
            track=a["track"],
            core=_concepts(a.get("core")),
            supporting=_concepts(a.get("supporting")),
            slots=tuple(a.get("slots") or ()),
        )
        for aid, a in areas_raw.items()
    }
    slots = {
        sid: Slot(
            id=sid,
            name=s["name"],
            choose=s.get("choose", "one"),
            max=int(s.get("max", 1)),
            options={
                oid: Option(
                    id=oid,
                    name=o["name"],
                    concepts=_concepts(o.get("concepts")),
                    why=o.get("why", ""),
                    watch=o.get("watch", ""),
                )
                for oid, o in (s.get("options") or {}).items()
            },
        )
        for sid, s in slots_raw.items()
    }
    roles = {
        rid: Role(
            id=rid,
            name=r["name"],
            category=r["category"],
            summary=r.get("summary", ""),
            haveloc=tuple(str(p).lower() for p in r.get("haveloc") or ()),
            m02=r.get("m02"),
            areas={k: float(v) for k, v in (r.get("areas") or {}).items()},
            stack=dict(r.get("stack") or {}),
            outside_scope=r.get("outside_scope"),
        )
        for rid, r in (roles_doc.get("roles") or {}).items()
    }
    haveloc_path = config.CATALOGUE_DIR / "haveloc_index.json"
    haveloc = json.loads(haveloc_path.read_text(encoding="utf-8")) if haveloc_path.exists() else {}
    catalogue = Catalogue(
        version=str(roles_doc.get("version") or "dev"),
        categories=list(roles_doc.get("categories") or []),
        areas=areas,
        slots=slots,
        roles=roles,
        haveloc=haveloc,
    )
    problems = structural_issues(catalogue)
    if problems:
        raise CatalogueError("the role catalogue does not hold together: " + "; ".join(problems[:6]))
    return catalogue


def structural_issues(catalogue: Catalogue) -> list[str]:
    """What is wrong inside the catalogue itself (no graph needed)."""
    out: list[str] = []
    categories = {c["id"] for c in catalogue.categories}
    for role in catalogue.roles.values():
        if role.category not in categories:
            out.append(f"{role.id}: unknown category {role.category}")
        for area_id in role.areas:
            if area_id not in catalogue.areas:
                out.append(f"{role.id}: unknown area {area_id}")
        total = sum(role.areas.values())
        if not 0.98 <= total <= 1.02:
            out.append(f"{role.id}: area weights sum to {total:.2f}, not 1")
        for slot_id, choice in role.stack.items():
            slot = catalogue.slots.get(slot_id)
            if slot is None:
                out.append(f"{role.id}: unknown stack slot {slot_id}")
                continue
            picks = choice if isinstance(choice, list) else [choice]
            for pick in picks:
                if pick not in slot.options:
                    out.append(f"{role.id}: {slot_id} has no option {pick}")
    for area in catalogue.areas.values():
        for slot in area.slots:
            if slot not in catalogue.slots:
                out.append(f"area {area.id}: unknown slot {slot}")
    return out


def graph_issues(catalogue: Catalogue, graph: ConceptGraph) -> list[str]:
    """Concept ids the catalogue names that M04's graph does not hold."""
    out: list[str] = []
    for area in catalogue.areas.values():
        for cid in (*area.core, *area.supporting):
            if cid not in graph:
                out.append(f"area {area.id}: {cid} is not in M04's graph")
    for slot in catalogue.slots.values():
        for option in slot.options.values():
            for cid in option.concepts:
                if cid not in graph:
                    out.append(f"{slot.id}.{option.id}: {cid} is not in M04's graph")
    return out


# ─────────────────────────────────────────────────────────────────────────
#  Stacks
# ─────────────────────────────────────────────────────────────────────────


def resolve_stack(catalogue: Catalogue, role: Role, requested: dict | None) -> dict[str, Any]:
    """The role's default stack with the student's choices laid over it, and
    checked: an unknown option or too many picks is a sentence, not a guess."""
    stack: dict[str, Any] = {k: (list(v) if isinstance(v, list) else v) for k, v in role.stack.items()}
    for slot_id, choice in (requested or {}).items():
        slot = catalogue.slots.get(slot_id)
        if slot is None:
            raise CatalogueError(f"There is no stack choice called {slot_id!r}.")
        if choice in (None, "", []):
            stack.pop(slot_id, None)
            continue
        picks = choice if isinstance(choice, list) else [choice]
        for pick in picks:
            if pick not in slot.options:
                raise CatalogueError(f"{slot.name} has no option {pick!r}.")
        if slot.choose == "one":
            if len(picks) != 1:
                raise CatalogueError(f"{slot.name}: choose one.")
            stack[slot_id] = picks[0]
        else:
            if len(picks) > slot.max:
                raise CatalogueError(f"{slot.name}: choose at most {slot.max}.")
            stack[slot_id] = list(dict.fromkeys(picks))
    return stack


def stack_options(catalogue: Catalogue, stack: dict[str, Any]) -> list[tuple[str, Option]]:
    out: list[tuple[str, Option]] = []
    for slot_id, choice in stack.items():
        slot = catalogue.slots.get(slot_id)
        if slot is None:
            continue
        for pick in choice if isinstance(choice, list) else [choice]:
            if pick in slot.options:
                out.append((slot_id, slot.options[pick]))
    return out


def stack_label(catalogue: Catalogue, stack: dict[str, Any]) -> str:
    """The stack as one line. A choice another choice already names is left
    out: "Python + FastAPI · PostgreSQL", not "… · Python" again at the end."""
    names = [option.name for _, option in stack_options(catalogue, stack)]

    def parts(name: str) -> set[str]:
        return {p.strip().lower() for p in re.split(r"[+/·,]", name) if p.strip()}

    kept = [
        n for i, n in enumerate(names) if not any(n.lower() in parts(o) and o != n for o in names[:i] + names[i + 1 :])
    ]
    return " · ".join(dict.fromkeys(kept))


# ─────────────────────────────────────────────────────────────────────────
#  A role, as competencies
# ─────────────────────────────────────────────────────────────────────────


def competencies(catalogue: Catalogue, role: Role, stack: dict[str, Any]) -> list[Competency]:
    """Every concept the role needs under this stack, with its weight.

    An area's weight is shared among its concepts by `UNITS`; a concept in two
    areas collects from both. A stack option's concepts join the area that
    names the slot, or — for a slot no area of this role names (a language for
    a role with no language area) — the role's largest technical area.
    """
    units: dict[str, dict[str, tuple[str, float, str | None]]] = {}

    def put(area_id: str, cid: str, tier: str, option: str | None = None) -> None:
        bucket = units.setdefault(area_id, {})
        previous = bucket.get(cid)
        if previous is None or UNITS[tier] > previous[1]:
            bucket[cid] = (tier, UNITS[tier], option)

    for area_id in role.areas:
        area = catalogue.areas[area_id]
        for cid in area.core:
            put(area_id, cid, "core")
        for cid in area.supporting:
            put(area_id, cid, "supporting")

    homes = {slot: aid for aid in role.areas for slot in catalogue.areas[aid].slots}
    fallback = max(
        (a for a in role.areas if a not in ("behavioural", "aptitude")),
        key=lambda a: role.areas[a],
        default=next(iter(role.areas)),
    )
    for slot_id, option in stack_options(catalogue, stack):
        area_id = homes.get(slot_id, fallback)
        for cid in option.concepts:
            put(area_id, cid, "stack", f"{slot_id}:{option.id}")

    weight: dict[str, float] = {}
    places: dict[str, list[tuple[float, str]]] = {}
    tiers: dict[str, str] = {}
    options: dict[str, str | None] = {}
    for area_id, bucket in units.items():
        total = sum(u for _, u, _ in bucket.values()) or 1.0
        for cid, (tier, unit, option) in bucket.items():
            share = role.areas[area_id] * unit / total
            weight[cid] = weight.get(cid, 0.0) + share
            places.setdefault(cid, []).append((share, area_id))
            if tier == "stack" or tiers.get(cid) not in ("stack", "core"):
                tiers[cid] = tier
            if option:
                options[cid] = option
    total_weight = sum(weight.values()) or 1.0
    out: list[Competency] = []
    for cid, w in weight.items():
        ranked = sorted(places[cid], reverse=True)
        area_id = ranked[0][1]
        option = options.get(cid)
        if option:
            slot_id, option_id = option.split(":")
            because = (
                f"{catalogue.areas[area_id].short} · {catalogue.slots[slot_id].options[option_id].name} (your stack)"
            )
        else:
            because = f"{catalogue.areas[area_id].short} · {tiers[cid]}"
        out.append(
            Competency(
                concept_id=cid,
                area=area_id,
                areas=tuple(a for _, a in ranked),
                weight=w / total_weight,
                tier=tiers[cid],
                because=because,
                option=option,
            )
        )
    out.sort(key=lambda c: -c.weight)
    return out


def summary(catalogue: Catalogue) -> dict:
    """The catalogue as the explore screen lists it."""
    roles = []
    for role in catalogue.roles.values():
        evidence = catalogue.evidence_for(role.id)
        roles.append(
            {
                "id": role.id,
                "name": role.name,
                "category": role.category,
                "summary": role.summary,
                "areas": [
                    {"id": a, "name": catalogue.areas[a].name, "short": catalogue.areas[a].short, "weight": round(w, 3)}
                    for a, w in sorted(role.areas.items(), key=lambda kv: -kv[1])
                ],
                "stack": role.stack,
                "slots": catalogue.role_slots(role),
                "outside_scope": role.outside_scope,
                "postings": int(evidence.get("count") or 0),
                "companies": list(evidence.get("companies") or [])[:6],
                "names_in_postings": list(evidence.get("names") or [])[:6],
                # The phrases the goal reader matches postings with ("sde",
                # "software developer"): the first-goal box suggests by them too.
                "phrases": list(role.haveloc),
            }
        )
    return {
        "version": catalogue.version,
        "categories": catalogue.categories,
        "roles": roles,
        "haveloc": {
            "postings": int(catalogue.haveloc.get("postings") or 0),
            "synced_at": catalogue.haveloc.get("synced_at"),
            "unmatched": len(catalogue.haveloc.get("unmatched") or []),
        },
    }
