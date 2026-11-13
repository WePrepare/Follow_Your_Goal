"""The seams with other modules, as the producers really behave.

Each test here is a way a live run differed from a fake: Rovix refusing a
reaction it does not know, M13's queue still busy when the interview ended,
a session left before its first answer, a goal interview M22 was never told
about, and M06 asking for a blueprint shorter than M22's own configurations.
"""

from __future__ import annotations

from .conftest import OTHER, STUDENT, report, session_summary, student


def _goal_and_config(client) -> tuple[str, dict]:
    r = client.post("/v1/goals", json={"role_id": "backend_engineer"}, headers=student())
    assert r.status_code == 201, r.text
    gid = r.json()["goal_id"]
    configs = client.get(f"/v1/goals/{gid}/interviews", headers=student()).json()["configs"]
    return gid, next(c for c in configs if c["is_default"])


def _attempt(client, gid: str, sid: str) -> dict:
    configs = client.get(f"/v1/goals/{gid}/interviews", headers=student()).json()["configs"]
    return next(a for c in configs for a in c["attempts"] if a["session_id"] == sid)


def test_an_interview_counts_while_m13_is_still_scoring(client, reader):
    gid, config = _goal_and_config(client)
    sid = "33333333-cccc-4000-8000-000000000001"
    client.post(f"/v1/goals/{gid}/attempts", json={"session_id": sid, "config_id": config["id"]}, headers=student())
    reader.reports[sid] = report(sid, [("concept:api_design", "correct")], scoring="queued")
    synced = client.post(f"/v1/goals/{gid}/sync", headers=student()).json()
    assert synced["scored"] == 1
    assert _attempt(client, gid, sid)["status"] == "scored"


def test_a_session_left_before_any_answer_moves_nothing(client, reader):
    gid, config = _goal_and_config(client)
    empty, partial = "33333333-cccc-4000-8000-000000000002", "33333333-cccc-4000-8000-000000000003"
    for sid in (empty, partial):
        client.post(f"/v1/goals/{gid}/attempts", json={"session_id": sid, "config_id": config["id"]}, headers=student())
    reader.reports[empty] = report(empty, [("concept:api_design", "not_reached")], status="aborted")
    reader.reports[partial] = report(partial, [("concept:api_design", "incorrect")], status="aborted")
    synced = client.post(f"/v1/goals/{gid}/sync", headers=student()).json()
    assert synced["scored"] == 1
    assert _attempt(client, gid, empty)["status"] == "abandoned"
    assert _attempt(client, gid, partial)["status"] == "scored"


def test_a_goal_interview_started_elsewhere_is_adopted(client, reader):
    gid, config = _goal_and_config(client)
    sid = "33333333-cccc-4000-8000-000000000004"
    reader.sessions = [
        session_summary(sid, goal_config_id=config["id"]),
        session_summary("33333333-cccc-4000-8000-000000000005"),  # an ordinary interview: not this goal's
        session_summary("33333333-cccc-4000-8000-000000000006", goal_config_id=config["id"], status="planned"),
    ]
    reader.reports[sid] = report(sid, [("concept:api_design", "correct"), ("concept:indexing", "partial")])
    synced = client.post(f"/v1/goals/{gid}/sync", headers=student()).json()
    assert synced["scored"] == 1
    configs = client.get(f"/v1/goals/{gid}/interviews", headers=student()).json()["configs"]
    attempts = [a["session_id"] for c in configs for a in c["attempts"]]
    assert attempts == [sid]


def test_m06_reads_a_short_blueprint_as_the_student_only(client):
    gid, config = _goal_and_config(client)
    short = client.get(f"/v1/goals/configs/{config['id']}/blueprint?minutes=5", headers=student())
    assert short.status_code == 200, short.text
    body = short.json()
    assert body["minutes"] == 5 and body["questions"] >= 1 and body["goal_id"] == gid
    assert all(s["track"] and s["concept_ids"] for s in body["segments"])
    other = client.get(f"/v1/goals/configs/{config['id']}/blueprint", headers=student(OTHER))
    assert other.status_code == 403
    anonymous = client.get(f"/v1/goals/configs/{config['id']}/blueprint")
    assert anonymous.status_code in (401, 403)
    missing = client.get("/v1/goals/configs/00000000-0000-4000-8000-000000000000/blueprint", headers=student())
    assert missing.status_code == 404


def test_every_notification_is_one_rovix_takes(client, reader):
    """A role change notifies with no reaction; a gap with `encourage`. The
    client fixture fails the test if Rovix would have refused any of them."""
    gid, config = _goal_and_config(client)
    proposed = client.post(
        f"/v1/goals/{gid}/changes", json={"kind": "role", "role_id": "full_stack_developer"}, headers=student()
    )
    assert proposed.status_code == 201, proposed.text
    approved = client.post(f"/v1/goals/{gid}/changes/{proposed.json()['id']}/approve", headers=student())
    assert approved.status_code == 200, approved.text
    assert any(n["title"] == "Your goal changed" and n["reaction"] is None for n in reader.notified)
    assert all(len(n["title"]) <= 120 and len(n["body"]) <= 400 for n in reader.notified)


def test_a_student_with_no_goal_starts_from_their_welcome_answer(client, reader):
    """M04's profile holds the role the student named at the welcome step; the
    first question on /goals starts from it instead of asking it again."""
    first = client.get("/v1/goals", headers=student()).json()
    assert first["profile_role"] == "backend developer"  # FakeReader's M04 profile
    _goal_and_config(client)
    assert client.get("/v1/goals", headers=student()).json()["profile_role"] is None


def test_the_goal_context_speaks_in_tracks_for_m06(client):
    """M06 plans a mixed mock interview by track and does not know M22's
    areas: the context gives each track's share of the goal's interview and
    the open competencies in it, gaps first, at most eight."""
    _goal_and_config(client)
    goal = client.get(f"/v1/goals/context/{STUDENT}", headers=student()).json()["goals"][0]
    shares = goal["track_shares"]
    assert sum(shares.values()) == 100
    assert list(shares) == sorted(shares, key=lambda t: -shares[t])
    assert set(shares) == set(goal["tracks"])
    assert shares["backend_verbal"] == max(shares.values())  # a backend goal is mostly backend
    for track, concepts in goal["track_concepts"].items():
        assert track in shares and 0 < len(concepts) <= 8
