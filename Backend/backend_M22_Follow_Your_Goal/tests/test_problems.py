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
