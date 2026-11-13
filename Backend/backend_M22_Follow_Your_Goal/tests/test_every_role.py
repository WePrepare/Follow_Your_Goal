"""Every role in the catalogue, at every budget a student can give, holds the
plan's invariants — not one hand-picked role per scenario.

For each role (and its default stack), each target level, a weekly budget
from 1 to 40 hours, with and without a deadline:

* the roadmap places every competency in exactly one milestone, and there
  are never more than MAX_MILESTONES of them;
* milestone hours add up to the roadmap's total, and none is due after the
  deadline;
* the interview mix is whole percentages summing to 100;
* every interview mode, at the shortest and longest length, gives a
  blueprint whose parts sum to its question count, ask on the role's own
  concepts in a real track, and never more than M05's eight per part.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from ai_core.identity import Principal, Role

from backend_M22_Follow_Your_Goal import catalogue as catalogue_module
from backend_M22_Follow_Your_Goal import db
from backend_M22_Follow_Your_Goal.agents import interview as interview_agent
from backend_M22_Follow_Your_Goal.agents.roadmap import MAX_MILESTONES
from backend_M22_Follow_Your_Goal.engine import Engine, Spec
from backend_M22_Follow_Your_Goal.schemas import LEVELS

from .conftest import STUDENT, FakeReader

TODAY = date(2026, 11, 13)
ROLES = sorted(catalogue_module.load().roles)
BUDGETS = [(1.0, None), (6.0, TODAY + timedelta(days=45)), (40.0, TODAY + timedelta(days=400))]


@pytest.fixture(scope="module")
def engine():
    from sqlmodel import Session

    db.init()
    who = Principal(subject=STUDENT, role=Role.student, candidate_id=STUDENT)
    with Session(db.engine) as session:
        yield Engine(session, FakeReader(), who, today=TODAY)


@pytest.mark.parametrize("role_id", ROLES)
def test_every_role_plans_within_its_invariants(engine, role_id):
    cat = engine.catalogue
    role = cat.role(role_id)
    stack = catalogue_module.resolve_stack(cat, role, None)
    for level in LEVELS:
        for hours, deadline in BUDGETS:
            a = engine.analyse(
                Spec(role_id=role_id, stack=stack, target_level=level, deadline=deadline, hours_per_week=hours)
            )
            where = f"{role_id} {level} {hours}h deadline={deadline}"
            rm = a.roadmap
            placed = [c for m in rm.milestones for c in m.concepts]
            assert len(rm.milestones) <= MAX_MILESTONES, where
            assert sorted(placed) == sorted(i.concept_id for i in rm.items), where
            assert len(placed) == len(set(placed)), where
            assert abs(sum(m.hours for m in rm.milestones) - rm.total_hours) < 0.5, where
            assert [m.index for m in rm.milestones] == list(range(1, len(rm.milestones) + 1)), where
            if deadline:
                assert all(m.due is None or m.due <= deadline for m in rm.milestones), where
            assert sum(a.mix.values()) == 100 and all(isinstance(v, int) and v > 0 for v in a.mix.values()), where

    # Interviews: every mode at both ends of the length range.
    a = engine.analyse(Spec(role_id=role_id, stack=stack))
    nodes = {n.concept_id for n in a.graph.nodes}
    tracks = {area.track for area in cat.areas.values()}
    first_area = max(a.mix, key=a.mix.get)
    for mode, focus in (
        ("role", {}),
        ("comprehensive", {}),
        ("difficulty", {}),
        ("domain", {"area": first_area}),
        ("weakness", {}),
    ):
        for minutes in (10, 90):
            bp = interview_agent.blueprint(
                cat,
                config={
                    "id": "c",
                    "series": "s",
                    "version": 1,
                    "mode": mode,
                    "mix": a.mix,
                    "minutes": minutes,
                    "focus": focus,
                    "difficulty": "standard",
                },
                graph=a.graph,
                roadmap=a.roadmap,
                tracks=None,
                attempt_index=0,
            )
            where = f"{role_id} {mode} {minutes}min"
            assert bp.questions == sum(s.question_budget for s in bp.segments), where
            if mode in ("role", "difficulty", "domain"):
                assert bp.questions == interview_agent.question_count(minutes), where
            for s in bp.segments:
                assert s.track in tracks, where
                assert s.question_budget > 0 and 0 < len(s.concept_ids) <= interview_agent.CONCEPTS_PER_SEGMENT, where
                assert set(s.concept_ids) <= nodes, where
            if mode != "weakness":  # weakness on a student with no evidence still finds open items
                assert bp.segments, where
