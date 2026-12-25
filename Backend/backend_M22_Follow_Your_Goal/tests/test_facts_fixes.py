"""Faults found while writing the module's 100 facts (25 Dec 2026), each held by a test."""

from __future__ import annotations

import datetime as dt
from datetime import date, timedelta

import pytest
from ai_core.identity import Principal, Role
from ai_core.timeutil import utcnow

from backend_M22_Follow_Your_Goal import catalogue, engine
from backend_M22_Follow_Your_Goal.agents import interview, monitor
from backend_M22_Follow_Your_Goal.agents.understanding import rules
from backend_M22_Follow_Your_Goal.models import Goal

from .conftest import STUDENT, mastery_row, student
from .test_scenarios import create, dashboard

WEAK = "concept:query_optimisation"


def sync(client, gid: str) -> dict:
    return client.post(f"/v1/goals/{gid}/sync", headers=student()).json()


def events(client, gid: str) -> list[str]:
    return [e["type"] for e in client.get(f"/v1/goals/{gid}/history", headers=student()).json()["events"]]


def version(client, gid: str) -> int:
    return dashboard(client, gid)["goal"]["version"]


def roadmap(client, gid: str) -> dict:
    return client.get(f"/v1/goals/{gid}/roadmap", headers=student()).json()


def item(client, gid: str, concept: str) -> dict:
    return next(i for i in roadmap(client, gid)["items"] if i["concept_id"] == concept)


def mark(client, gid: str, concept: str, status: str) -> None:
    r = client.put(f"/v1/goals/{gid}/roadmap/{concept}/mark", json={"status": status}, headers=student())
    assert r.status_code == 200, r.text


def test_a_skill_graph_that_does_not_answer_closes_no_gap(client, reader):
    reader.mastery = [mastery_row(WEAK, 0.3, n=3)]
    gid = create(client, "backend_engineer")
    assert sync(client, gid)["gaps"] == [WEAK]
    before, told = version(client, gid), len(reader.notified)
    reader.m04_up = False
    assert sync(client, gid)["gaps"] == [WEAK], "what is on file stands"
    reader.m04_up = True
    assert sync(client, gid)["gaps"] == [WEAK]
    assert "GAP_CLOSED" not in events(client, gid)
    assert version(client, gid) == before and len(reader.notified) == told


def test_a_resume_that_does_not_answer_moves_nothing(client, reader):
    reader.resumes = [
        {
            "id": "r1",
            "is_active": True,
            "created_at": "2026-10-01T00:00:00",
            "skill_mentions": [{"surface": "SQL", "concept_id": "concept:sql_queries", "context": "project_tech"}],
            "resolved_concepts": {},
            "unresolved_skills": [],
            "parsed_skills": ["SQL"],
        }
    ]
    gid = create(client, "backend_engineer")
    assert item(client, gid, "concept:sql_queries")["status"] == "claimed"
    reader.resumes = None
    assert sync(client, gid)["revision"] is None
    reader.resumes = []  # it answered, and the claim is gone
    assert sync(client, gid)["revision"] is not None


def test_a_gap_that_left_with_the_stack_is_not_called_closed(client, reader):
    reader.mastery = [mastery_row("concept:react", 0.3, n=3)]
    gid = create(client, "frontend_engineer")
    assert "concept:react" in sync(client, gid)["gaps"]
    p = client.post(
        f"/v1/goals/{gid}/changes",
        json={"kind": "stack", "stack": {"frontend_framework": "angular"}},
        headers=student(),
    ).json()
    assert client.post(f"/v1/goals/{gid}/changes/{p['id']}/approve", headers=student()).status_code == 200
    assert "concept:react" not in sync(client, gid)["gaps"]
    assert "GAP_CLOSED" not in events(client, gid)


def test_a_gap_the_answers_closed_is_still_told(client, reader):
    reader.mastery = [mastery_row(WEAK, 0.3, n=3)]
    gid = create(client, "backend_engineer")
    sync(client, gid)
    reader.mastery = [mastery_row(WEAK, 0.8, n=6)]
    sync(client, gid)
    assert "GAP_CLOSED" in events(client, gid)


def test_one_active_goal_per_role_also_when_one_changes_or_resumes(client):
    frontend, backend = create(client, "frontend_engineer"), create(client, "backend_engineer")
    r = client.post(
        f"/v1/goals/{frontend}/changes", json={"kind": "role", "role_id": "backend_engineer"}, headers=student()
    )
    assert r.status_code == 422 and "already have an active goal" in r.json()["detail"]
    assert client.patch(f"/v1/goals/{backend}", json={"status": "paused"}, headers=student()).status_code == 200
    second = create(client, "backend_engineer")
    r = client.patch(f"/v1/goals/{backend}", json={"status": "active"}, headers=student())
    assert r.status_code == 422 and "already have an active goal" in r.json()["detail"]
    assert client.patch(f"/v1/goals/{second}", json={"status": "paused"}, headers=student()).status_code == 200
    assert client.patch(f"/v1/goals/{backend}", json={"status": "active"}, headers=student()).status_code == 200


def test_approving_after_the_deadline_passed_says_so(client):
    from sqlmodel import Session

    from backend_M22_Follow_Your_Goal import db

    gid = create(client, "frontend_engineer", deadline=(utcnow().date() + timedelta(days=60)).isoformat())
    p = client.post(
        f"/v1/goals/{gid}/changes",
        json={"kind": "stack", "stack": {"frontend_framework": "angular"}},
        headers=student(),
    ).json()
    with Session(db.engine) as s:
        import uuid

        goal = s.get(Goal, uuid.UUID(gid))
        goal.deadline = utcnow().date() - timedelta(days=1)
        s.add(goal)
        s.commit()
    r = client.post(f"/v1/goals/{gid}/changes/{p['id']}/approve", headers=student())
    assert r.status_code == 422 and "deadline has already passed" in r.json()["detail"]


def test_a_day_that_does_not_exist_is_no_deadline():
    cat = catalogue.load()
    assert rules(cat, "backend engineer by 2027-02-31", today=date(2026, 12, 25)).deadline is None
    assert rules(cat, "backend engineer by 2027-02-28", today=date(2026, 12, 25)).deadline == date(2027, 2, 28)


@pytest.mark.parametrize(("hour", "day"), [(18, 25), (19, 26)])
def test_the_timetable_starts_on_the_students_day(monkeypatch, reader, hour, day):
    """19:00 in UTC is half past midnight in India: tomorrow already, whatever zone the server keeps."""
    monkeypatch.setattr(engine, "utcnow", lambda: dt.datetime(2026, 12, 25, hour, 0, tzinfo=dt.UTC))
    who = Principal(subject=STUDENT, role=Role.student, candidate_id=STUDENT)
    assert engine.Engine(None, reader, who).local_today == date(2026, 12, day)


def test_gaps_stay_in_front_on_every_attempt():
    concepts = [f"c{n}" for n in range(14)]
    for attempt in range(6):
        chosen = interview._pick(concepts, None, attempt, {"c0", "c9"})
        assert chosen[:2] == ["c0", "c9"] and len(chosen) == len(set(chosen)) == interview.CONCEPTS_PER_SEGMENT
    assert interview._pick(concepts, None, 0) != interview._pick(concepts, None, 1), "the rest still rotates"


def test_the_practise_link_keeps_the_whole_name():
    link = monitor.practise_link("concept:arrays_hashing", "Arrays & Hashing")
    assert link == "/mock?focus=concept:arrays_hashing&label=Arrays%20%26%20Hashing"


def test_skip_for_now_puts_a_topic_last_and_holds_nothing_up(client):
    gid = create(client, "frontend_engineer")
    assert "concept:javascript" in item(client, gid, "concept:react")["waiting_on"]
    mark(client, gid, "concept:javascript", "skip")
    body = roadmap(client, gid)
    js = next(i for i in body["items"] if i["concept_id"] == "concept:javascript")
    assert js["skipped"] and js["band"] == "low" and any("set it aside" in w for w in js["why"])
    assert "concept:javascript" not in item(client, gid, "concept:react")["waiting_on"]
    order = [c for m in body["milestones"] for c in m["concepts"]]
    assert order[-1] == "concept:javascript"
    plan = client.get(f"/v1/goals/{gid}/plan", headers=student()).json()
    assert "concept:javascript" not in [s["concept_id"] for s in plan["path"]]
    sessions = [s for d in plan["timetable"]["plan"] for s in d["sessions"]]
    assert sessions and all(s.get("concept_id") != "concept:javascript" for s in sessions if s["kind"] == "learn")
    # A change still passes validation with a topic set aside, and clearing the mark puts it back.
    r = client.post(f"/v1/goals/{gid}/changes", json={"kind": "target", "hours_per_week": 9}, headers=student())
    assert r.status_code == 201, r.text
    mark(client, gid, "concept:javascript", "clear")
    assert not item(client, gid, "concept:javascript")["skipped"]


def test_studied_holds_until_an_answer_checks_it(client, reader):
    gid = create(client, "backend_engineer")
    mark(client, gid, WEAK, "studied")
    assert item(client, gid, WEAK)["status"] == "studied"
    assert sync(client, gid)["revision"] is None, "the student's own mark is not evidence"
    old = mastery_row(WEAK, 0.55, n=2)
    reader.mastery = [old]
    assert item(client, gid, WEAK)["status"] == "studied", "an answer from before the mark does not check it"
    reader.mastery = [{**old, "last_evidence_at": (utcnow() + timedelta(minutes=5)).isoformat()}]
    checked = item(client, gid, WEAK)
    assert checked["status"] == "in_progress" and not checked["reassess"]


def test_the_goals_own_interview_is_renamed_with_the_role(client):
    def own(gid: str) -> dict:
        body = client.get(f"/v1/goals/{gid}/interviews", headers=student()).json()
        return next(c for c in body["configs"] if c["is_default"])

    def to_full_stack(gid: str) -> None:
        p = client.post(
            f"/v1/goals/{gid}/changes", json={"kind": "role", "role_id": "full_stack_developer"}, headers=student()
        ).json()
        assert client.post(f"/v1/goals/{gid}/changes/{p['id']}/approve", headers=student()).status_code == 200

    gid = create(client, "frontend_engineer")
    assert own(gid)["name"] == "Frontend Engineer interview"
    to_full_stack(gid)
    assert own(gid)["name"] == "Full Stack Developer interview"
    client.patch(f"/v1/goals/{gid}", json={"status": "paused"}, headers=student())
    mine = create(client, "frontend_engineer")
    c = own(mine)
    client.put(
        f"/v1/goals/{mine}/interviews/{c['series']}",
        json={"mode": "role", "name": "Saturday mock", "mix": c["mix"]},
        headers=student(),
    )
    to_full_stack(mine)
    assert own(mine)["name"] == "Saturday mock", "a name the student gave stays"


def test_an_unknown_interview_mode_is_refused_in_words(client):
    gid = create(client, "data_analyst")
    r = client.post(f"/v1/goals/{gid}/interviews", json={"mode": "surprise"}, headers=student())
    assert r.status_code == 422 and "Unknown interview mode" in r.json()["detail"]


def test_a_small_stack_change_waits_for_approval_too(client):
    gid = create(client, "backend_engineer")
    role = client.get("/v1/goals/catalogue", headers=student()).json()
    now = dashboard(client, gid)["goal"]["stack"]
    waited = 0
    for slot, body in role["slots"].items():
        for option in body["options"]:
            if slot not in now or isinstance(now[slot], list) or option["id"] == now[slot]:
                continue
            p = client.post(
                f"/v1/goals/{gid}/changes", json={"kind": "stack", "stack": {slot: option["id"]}}, headers=student()
            ).json()
            assert p["status"] == "pending", (slot, option["id"])
            waited += 1
    assert waited and dashboard(client, gid)["goal"]["stack"] == now
