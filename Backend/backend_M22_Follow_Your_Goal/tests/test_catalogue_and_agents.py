"""The catalogue, the Haveloc index, and each agent on its own."""

from __future__ import annotations

from datetime import date

import pytest

from backend_M22_Follow_Your_Goal import catalogue as catalogue_module
from backend_M22_Follow_Your_Goal import ontology
from backend_M22_Follow_Your_Goal.agents import interview, understanding
from backend_M22_Follow_Your_Goal.schemas import GoalRequest

from .conftest import student


@pytest.fixture(scope="module")
def cat():
    return catalogue_module.load()


@pytest.fixture(scope="module")
def graph():
    return ontology.load()


def test_every_concept_the_catalogue_names_is_in_m04s_graph(cat, graph):
    assert catalogue_module.graph_issues(cat, graph) == []
    assert catalogue_module.structural_issues(cat) == []


def test_the_catalogue_is_sourced_from_the_postings(cat):
    """Roles exist because a posting named them (or M02's archetypes hold
    them); the portal's own names are preserved verbatim per role."""
    assert len(cat.roles) >= 60
    index = cat.haveloc
    assert index["postings"] == 80
    assert len(index["roles"]) >= 40
    full_stack = index["roles"]["full_stack_developer"]
    assert "Full Stack Developer" in full_stack["names"]
    assert {p["via"] for r in index["roles"].values() for p in r["postings"]} <= {
        "role",
        "title",
        "skills",
        "skills profile",
    }
    assert all(r.get("company") for r in index["unmatched"])


def test_every_role_has_a_mapped_question_track(cat):
    for role in cat.roles.values():
        tracks = {cat.areas[a].track for a in role.areas}
        assert tracks, role.id


def test_language_independent_concepts_survive_a_backend_swap(cat):
    role = cat.role("backend_engineer")
    spring = {
        c.concept_id
        for c in catalogue_module.competencies(
            cat, role, catalogue_module.resolve_stack(cat, role, {"backend_stack": "java_spring"})
        )
    }
    fastapi = {
        c.concept_id
        for c in catalogue_module.competencies(
            cat, role, catalogue_module.resolve_stack(cat, role, {"backend_stack": "python_fastapi"})
        )
    }
    assert {"concept:api_design", "concept:authentication", "concept:authorization"} <= spring & fastapi
    assert spring - fastapi == {"concept:java_language", "concept:spring_boot"}
    assert fastapi - spring == {"concept:python_language", "concept:fastapi"}


def test_a_stack_choice_is_checked_not_guessed(cat):
    role = cat.role("full_stack_developer")
    with pytest.raises(catalogue_module.CatalogueError, match="no option"):
        catalogue_module.resolve_stack(cat, role, {"frontend_framework": "svelte"})
    with pytest.raises(catalogue_module.CatalogueError, match="at most"):
        catalogue_module.resolve_stack(cat, role, {"database": ["postgresql", "mysql", "mongodb", "redis"]})


def test_words_become_a_goal_by_rules(cat):
    out = understanding.understand(
        cat,
        GoalRequest(text="I want to be a backend developer using FastAPI in 3 months, 10 hours a week"),
        today=date(2026, 11, 12),
    )
    assert out.role_id == "backend_engineer"
    assert out.stack["backend_stack"] == "python_fastapi"
    assert out.deadline == date(2027, 2, 10) and out.hours_per_week == 10
    assert out.read_by == "rules"


@pytest.mark.parametrize(
    ("words", "deadline"),
    [
        ("a backend developer by March", date(2027, 3, 1)),
        ("a backend developer by the end of March", date(2027, 3, 31)),
        ("a backend developer, end of February 2028", date(2028, 2, 29)),
        ("a backend developer by December", date(2026, 12, 1)),
        ("a backend developer by November", date(2027, 11, 1)),
    ],
)
def test_a_month_deadline_is_read_early_unless_it_says_end(cat, words, deadline):
    out = understanding.understand(cat, GoalRequest(text=words), today=date(2026, 11, 12))
    assert out.deadline == deadline


def test_an_unreadable_goal_says_so(cat):
    with pytest.raises(catalogue_module.CatalogueError, match="couldn't match"):
        understanding.understand(cat, GoalRequest(text="something with computers"), today=date(2026, 11, 12))


def test_largest_remainder_is_exact_and_stable():
    counts = interview.largest_remainder({"a": 20, "b": 25, "c": 15, "d": 20, "e": 10, "f": 10}, 16)
    assert sum(counts.values()) == 16
    assert counts == interview.largest_remainder({"a": 20, "b": 25, "c": 15, "d": 20, "e": 10, "f": 10}, 16)


def test_the_catalogue_route_counts_stack_demand(client):
    body = client.get("/v1/goals/catalogue", headers=student()).json()
    assert len(body["roles"]) >= 60 and body["haveloc"]["postings"] == 80
    python = next(o for o in body["slots"]["language"]["options"] if o["id"] == "python")
    assert python["postings"] > 10
    # The first-goal box suggests by the same phrases the goal reader matches.
    sde = next(r for r in body["roles"] if r["id"] == "software_engineer")
    assert "sde" in sde["phrases"]
    role = client.get(
        "/v1/goals/catalogue/roles/full_stack_developer?stack=frontend_framework:angular", headers=student()
    ).json()
    assert role["stack"]["frontend_framework"] == "angular"
    frontend = next(a for a in role["areas"] if a["id"] == "frontend")
    assert "concept:angular" in {c["concept_id"] for c in frontend["competencies"]}


def test_a_duplicate_goal_is_refused_with_a_reason(client):
    assert client.post("/v1/goals", json={"role_id": "qa_engineer"}, headers=student()).status_code == 201
    again = client.post("/v1/goals", json={"role_id": "qa_engineer"}, headers=student())
    assert again.status_code == 422 and "already have an active goal" in again.json()["detail"]


def test_job_fit_against_goals(client, reader):
    client.post("/v1/goals", json={"role_id": "backend_engineer"}, headers=student())
    reader.jds["jd1"] = {
        "id": "jd1",
        "company_name": "SLB",
        "role_title": "Backend",
        "role_archetype": "backend_engineer",
        "requirements": [{"concept_ids": ["concept:api_design", "concept:docker", "concept:kafka"]}],
        "resolved_concepts": {},
    }
    fit = client.post("/v1/goals/fit", json={"jd_id": "jd1"}, headers=student()).json()
    goal = fit["goals"][0]
    assert goal["same_role"] and goal["coverage"] > 50
    assert fit["looks_like"][0]["role_id"] in (
        "backend_engineer",
        "platform_engineer",
        "big_data_engineer",
        "full_stack_developer",
        "devops_engineer",
    )


def test_question_gaps_are_staff_only(client, reader):
    reader.coverage = {
        "concept:react": {
            "total": 5,
            "by_difficulty": {"intro": 1, "core": 3, "hard": 1},
            "by_type": {"conceptual": 3, "debugging": 2},
        }
    }
    assert client.get("/v1/goals/question-gaps", headers=student()).status_code == 403
    body = client.get("/v1/goals/question-gaps", headers={"X-Role": "admin", "X-Candidate-Id": "ops"}).json()
    names = {g["concept_id"] for g in body["gaps"]}
    assert "concept:react" not in names and "concept:angular" in names
