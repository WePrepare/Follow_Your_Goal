"""Role Intelligence Agent — what does this role actually ask for?

The catalogue says what a role is made of; the placement cell's postings say
what the companies that visit actually ask for. This agent joins the two:
each competency's weight is raised by how often the role's own postings name
it (up to +50% for a concept every posting asks for), and the result says so,
per concept, so a weight is never a number without a reason.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..catalogue import Catalogue, Competency, competencies

#: The most a concept's weight grows when every posting for the role names it.
POSTING_BOOST = 0.5


@dataclass
class RoleProfile:
    role_id: str
    name: str
    category: str
    summary: str
    stack: dict
    competencies: list[Competency]
    #: concept id -> how many of the role's postings asked for it
    asked_in: dict[str, int] = field(default_factory=dict)
    postings: int = 0
    companies: list[str] = field(default_factory=list)
    names: list[str] = field(default_factory=list)
    outside_scope: str | None = None


def profile_role(catalogue: Catalogue, role_id: str, stack: dict) -> RoleProfile:
    role = catalogue.role(role_id)
    comps = competencies(catalogue, role, stack)
    evidence = catalogue.evidence_for(role_id)
    postings = int(evidence.get("count") or 0)
    asked: dict[str, int] = {k: int(v) for k, v in (evidence.get("concepts") or {}).items()}
    if postings:
        boosted = []
        for c in comps:
            share = min(1.0, asked.get(c.concept_id, 0) / postings)
            boosted.append((c, c.weight * (1 + POSTING_BOOST * share)))
        total = sum(w for _, w in boosted) or 1.0
        comps = [
            Competency(**{**c.__dict__, "weight": w / total})  # type: ignore[arg-type]
            for c, w in boosted
        ]
        comps.sort(key=lambda c: -c.weight)
    return RoleProfile(
        role_id=role.id,
        name=role.name,
        category=role.category,
        summary=role.summary,
        stack=stack,
        competencies=comps,
        asked_in={c.concept_id: asked.get(c.concept_id, 0) for c in comps if asked.get(c.concept_id)},
        postings=postings,
        companies=list(evidence.get("companies") or []),
        names=list(evidence.get("names") or []),
        outside_scope=role.outside_scope,
    )
