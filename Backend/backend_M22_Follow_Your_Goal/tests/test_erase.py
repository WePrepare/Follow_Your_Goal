"""Erasing a student (2026-12-10): Settings' "Delete everything" reaches M22.

It called only M04, and every goal stayed here with its plans and practice log. These pin what the
erase removes (every row keyed by the student or one of their goals), what it leaves (another
student's goals), and who may ask.
"""

from __future__ import annotations

from sqlmodel import Session, select

from backend_M22_Follow_Your_Goal import db
from backend_M22_Follow_Your_Goal.models import Goal

from .conftest import OTHER, STUDENT, student


def _goal(client, who: str) -> str:
    r = client.post("/v1/goals", json={"role_id": "full_stack_developer"}, headers=student(who))
    assert r.status_code == 201, r.text
    return r.json()["goal_id"]


def _goals(who: str) -> int:
    with Session(db.engine) as session:
        return len(session.exec(select(Goal).where(Goal.candidate_id == who)).all())


def test_a_student_erases_every_goal(client):
    _goal(client, STUDENT)
    _goal(client, OTHER)

    response = client.delete(f"/v1/goals/candidate/{STUDENT}", headers=student(STUDENT))

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["module"] == "M22"
    assert body["deleted"]["m22_goals"] == 1
    assert _goals(STUDENT) == 0
    assert _goals(OTHER) == 1, "another student's goal went too"


def test_nobody_else_may_erase_a_student(client):
    _goal(client, STUDENT)
    stranger = client.delete(f"/v1/goals/candidate/{STUDENT}", headers=student(OTHER))
    officer = client.delete(
        f"/v1/goals/candidate/{STUDENT}",
        headers={"X-Role": "placement_officer", "X-Candidate-Id": "po-1"},
    )
    assert stranger.status_code == 403
    assert officer.status_code == 403
    assert _goals(STUDENT) == 1
