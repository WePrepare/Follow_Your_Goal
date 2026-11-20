"""The curated problem list (catalogue/problems.yaml): its loader, its own consistency, and what ticking does."""

from __future__ import annotations

from backend_M22_Follow_Your_Goal import ontology, problems


def test_the_catalogue_loads_in_file_order():
    entries = problems.load()
    assert len(entries) >= 11
    assert entries[0].id == "two-sum"


def test_every_entry_is_well_formed():
    entries = problems.load()
    ids = [e.id for e in entries]
    assert len(ids) == len(set(ids)), "ids are unique"
    dsa = {c.id for c in ontology.load().concepts.values() if c.domain == "dsa"}
    for e in entries:
        assert e.url == f"https://leetcode.com/problems/{e.id}/"
        assert e.difficulty in {"easy", "medium", "hard"}
        assert e.pattern in dsa, f"{e.id}: {e.pattern} is not a DSA concept"
        assert e.title.strip()


def test_by_id_finds_an_entry():
    assert problems.by_id()["two-sum"].pattern == "concept:hashing"


# ── ticking a problem ────────────────────────────────────────────────────────

from .conftest import OTHER, student  # noqa: E402

TICK = "/v1/goals/practice/problems"


def test_ticking_an_unknown_problem_is_a_404(client):
    assert client.put(f"{TICK}/not-a-problem", headers=student()).status_code == 404


def test_ticking_twice_is_one_tick(client):
    assert client.put(f"{TICK}/two-sum", headers=student()).status_code == 200
    again = client.put(f"{TICK}/two-sum", headers=student())
    assert again.status_code == 200 and again.json() == {"problem_id": "two-sum", "done": True}
    assert client.delete(f"{TICK}/two-sum", headers=student()).status_code == 204
    assert client.delete(f"{TICK}/two-sum", headers=student()).status_code == 404


def test_one_students_tick_is_not_anothers(client):
    assert client.put(f"{TICK}/two-sum", headers=student()).status_code == 200
    assert client.delete(f"{TICK}/two-sum", headers=student(OTHER)).status_code == 404
    assert client.delete(f"{TICK}/two-sum", headers=student()).status_code == 204


def test_ticking_needs_a_signed_in_student(client):
    assert client.put(f"{TICK}/two-sum").status_code in (401, 403)


# ── suggestions and ticks in the problem-solving ladder ──────────────────────

from datetime import date  # noqa: E402

import pytest  # noqa: E402

from backend_M22_Follow_Your_Goal.agents import plan as plan_agent  # noqa: E402

from .test_plan import create, plan  # noqa: E402


def hashing(client, gid: str) -> dict:
    patterns = plan(client, gid)["problem_solving"]["patterns"]
    return next(p for p in patterns if p["concept_id"] == "concept:hashing")


def test_suggestions_are_the_next_level_unticked_and_linked(client):
    pick = hashing(client, create(client))
    assert len(pick["next_problems"]) == 3
    assert {p["difficulty"] for p in pick["next_problems"]} == {"easy"}
    assert all(p["url"].startswith("https://leetcode.com/problems/") for p in pick["next_problems"])


def test_a_tick_counts_once_and_leaves_the_suggestions(client):
    gid = create(client)
    before = hashing(client, gid)
    assert client.put(f"{TICK}/two-sum", headers=student()).status_code == 200
    after = hashing(client, gid)
    assert after["solved"]["easy"] == before["solved"]["easy"] + 1
    assert "two-sum" not in {p["id"] for p in after["next_problems"]}
    assert any(s.startswith("Your ticks") for s in after["sources"])
    solving = plan(client, gid)["problem_solving"]
    assert "two-sum" in {p["id"] for p in solving["ticked"]}

    assert client.put(f"{TICK}/two-sum", headers=student()).status_code == 200  # twice: still once
    assert hashing(client, gid)["solved"]["easy"] == before["solved"]["easy"] + 1

    assert client.delete(f"{TICK}/two-sum", headers=student()).status_code == 204
    restored = hashing(client, gid)
    assert restored["solved"]["easy"] == before["solved"]["easy"]
    assert "two-sum" in {p["id"] for p in restored["next_problems"]}


def test_three_easy_ticks_move_the_suggestions_to_medium(client):
    gid = create(client)
    for pid in ("two-sum", "valid-anagram", "contains-duplicate"):
        assert client.put(f"{TICK}/{pid}", headers=student()).status_code == 200
    pick = hashing(client, gid)
    assert pick["done"]["easy"] is True
    assert pick["next_problems"] and {p["difficulty"] for p in pick["next_problems"]} == {"medium"}


def test_a_pattern_with_no_problems_keeps_the_old_text(client):
    listed = {e.pattern for e in problems.load()}
    patterns = plan(client, create(client))["problem_solving"]["patterns"]
    bare = next(p for p in patterns if p["concept_id"] not in listed)
    assert bare["next_problems"] == [] and bare["next_step"].startswith("Solve ")


def test_another_students_ticks_do_not_move_my_plan(client):
    gid = create(client)
    before = hashing(client, gid)
    assert client.put(f"{TICK}/two-sum", headers=student(OTHER)).status_code == 200
    assert hashing(client, gid)["solved"] == before["solved"]


def test_a_catalogue_entry_for_a_pattern_outside_the_goal_is_ignored(client, monkeypatch):
    gid = create(client)
    before = plan(client, gid)["problem_solving"]["patterns"]
    stray = problems.ProblemEntry(
        id="x", title="X", url="https://leetcode.com/problems/x/", pattern="concept:not_in_the_graph", difficulty="easy"
    )
    monkeypatch.setattr(problems, "load", lambda: (stray,))
    assert client.put(f"{TICK}/x", headers=student()).status_code == 200
    after = plan(client, gid)["problem_solving"]["patterns"]
    assert [p["solved"] for p in after] == [p["solved"] for p in before]


@pytest.mark.parametrize("has_problem", [True, False])
def test_a_practise_session_names_the_first_suggested_problem(has_problem):
    ref = plan_agent.ProblemRef(
        id="two-sum", title="Two Sum", url="https://leetcode.com/problems/two-sum/", difficulty="easy", pattern="concept:hashing"
    )
    pattern = plan_agent.Pattern(
        concept_id="concept:hashing",
        name="Hashing",
        depth=1,
        solved={"easy": 0, "medium": 0, "hard": 0},
        unrated=0,
        sources=[],
        level="none",
        done={"easy": False, "medium": False, "hard": False},
        next_step="Solve 3 more Easy Hashing problems",
        interview="unassessed",
        next_problems=[ref] if has_problem else [],
    )
    solving = plan_agent.ProblemSolving(
        patterns=[pattern], reached={"easy": 0, "medium": 0, "hard": 0}, linked=False, focus="Hashing"
    )
    tt = plan_agent.timetable(
        goal_id="g",
        steps=[],
        problems=solving,
        days=[0, 1, 2, 3, 4, 5, 6],
        start="19:00",
        session_minutes=60,
        hours_per_week=14,
        dsa_share=1.0,
        pace_note="",
        today=date(2026, 11, 23),
    )
    details = [s.detail for d in tt.plan for s in d.sessions if s.kind == "practise"]
    assert details
    assert all(("Two Sum" in d) is has_problem for d in details)


# ── the re-check job ─────────────────────────────────────────────────────────

from backend_M22_Follow_Your_Goal.jobs import verify_problems  # noqa: E402


def _entry(pid: str, title: str, difficulty: str) -> problems.ProblemEntry:
    return problems.ProblemEntry(
        id=pid, title=title, url=f"https://leetcode.com/problems/{pid}/", pattern="concept:hashing", difficulty=difficulty
    )


def test_verify_reports_a_wrong_difficulty_and_a_missing_slug():
    found = verify_problems.verify(
        [_entry("two-sum", "Two Sum", "easy"), _entry("nope", "Nope", "easy")],
        {"two-sum": ("Two Sum", "medium")},
    )
    assert len(found) == 2
    assert any("two-sum" in m and "difficulty" in m for m in found)
    assert any("nope" in m and "not found" in m for m in found)


def test_verify_reports_a_wrong_title():
    found = verify_problems.verify([_entry("two-sum", "Sum of Two", "easy")], {"two-sum": ("Two Sum", "easy")})
    assert len(found) == 1 and "title" in found[0]


def test_verify_is_quiet_when_everything_matches():
    assert verify_problems.verify([_entry("two-sum", "Two Sum", "easy")], {"two-sum": ("Two Sum", "easy")}) == []
