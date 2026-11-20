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
