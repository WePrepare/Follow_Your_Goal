"""A fresh database per test, the graph from the snapshot, and a fake of
every module M22 reads.

The fake's answers copy the producers' shapes, field for field: M04's
`MasteryOut` rows and trajectory series, M01's `ResumeOut` (skill_mentions,
resolved_concepts, unresolved_skills), M06's `SessionReport` (questions with
`concept_id` and `status`), M05's `/v1/bank/tracks`. A stub that invents its
producer's shape passes here and fails live.
"""

from __future__ import annotations

import os
import pathlib
import tempfile
from typing import Any

_TMP = tempfile.mkdtemp(prefix="m22-tests-")
os.environ["M22_DATABASE_URL"] = f"sqlite:///{pathlib.Path(_TMP, 'test.db').as_posix()}"
os.environ["AI_SERVICE_SECRET_FILE"] = str(pathlib.Path(_TMP, "service-secret"))
os.environ["M22_GRAPH_SOURCE"] = "snapshot"
os.environ["M22_USE_MODEL"] = "0"
os.environ["M22_NOTIFY_ROVIX"] = "1"

import pytest  # noqa: E402
from ai_core.identity import Principal  # noqa: E402

from backend_M22_Follow_Your_Goal import config, db, engine  # noqa: E402

STUDENT = "5e0aa1c0-0000-4000-8000-000000000022"
OTHER = "5e0aa1c0-0000-4000-8000-000000000099"
config.SYNC_EVERY_S = 0
config.PROFILE_TTL_S = 0


def student(candidate_id: str = STUDENT) -> dict[str, str]:
    return {"X-Role": "student", "X-Candidate-Id": candidate_id}


def mastery_row(
    concept_id: str, p: float | None, *, n: int = 3, theta: float = 0.0, se: float = 0.45, state: str | None = None
) -> dict:
    """M04 `MasteryOut`, as `/v1/candidates/{id}/mastery` serves it."""
    if state is None:
        state = (
            "not_tested"
            if n == 0
            else "emerging"
            if n < 2
            else ("weak" if (p or 0) < 0.45 else "adequate" if (p or 0) < 0.70 else "strong")
        )
    return {
        "concept_id": concept_id,
        "name": concept_id,
        "domain": "x",
        "state": state,
        "label": state,
        "mastery_p": p,
        "theta": theta,
        "se": se,
        "se_effective": se,
        "n_direct": n,
        "n_propagated": 0,
        "last_evidence_at": "2026-11-01T10:00:00",
        "stale": False,
    }


def report(session_id: str, answers: list[tuple[str, str]], status: str = "ended", scoring: str = "scored") -> dict:
    """M06 `SessionReport`, trimmed to the fields M22 reads. `status` per
    question is M06's `report.STATUSES`; `scoring_status` is M13's queue
    (`not_scored` · `queued` · `scored`), which M22 does not wait for."""
    return {
        "session_id": session_id,
        "kind": "mock",
        "mode": "mock",
        "status": status,
        "end_reason": "complete" if status == "ended" else "left",
        "started_at": "2026-11-10T10:00:00",
        "ended_at": "2026-11-10T10:30:00",
        "minutes_used": 28.0,
        "minutes_planned": 30,
        "framing": "",
        "notes": [],
        "questions": [
            {
                "question": f"q on {cid}",
                "source": "m05_bank",
                "scored": True,
                "concept_id": cid,
                "status": st,
                "scoring_status": scoring,
            }
            for cid, st in answers
        ],
    }


def session_summary(session_id: str, *, goal_config_id: str | None = None, status: str = "ended") -> dict:
    """M06 `SessionSummary`, as `/v1/interviews/by-candidate/{id}` lists it."""
    return {
        "id": session_id,
        "kind": "mock",
        "mode": "mock",
        "status": status,
        "requested_minutes": 30,
        "created_at": "2026-11-10T10:00:00",
        "started_at": "2026-11-10T10:00:05",
        "ended_at": "2026-11-10T10:30:00" if status in ("ended", "aborted") else None,
        "end_reason": "complete" if status == "ended" else None,
        "goal_config_id": goal_config_id,
    }


#: Rovix's `NotifyIn` (M21 router.py), field for field: what it refuses with 422.
ROVIX_REACTIONS = ("happy", "wave", "wink", "surprised", "thinking", "sad", "celebrate", "encourage")


def rovix_refuses(body: dict) -> str | None:
    limits = {"subject": 80, "title": 120, "body": 400, "link": 300, "key": 120, "source": 40}
    for field in ("subject", "title"):
        if not body.get(field):
            return f"{field} is required"
    for field, limit in limits.items():
        if body.get(field) is not None and len(str(body[field])) > limit:
            return f"{field} longer than {limit}"
    if body.get("link") is not None and not str(body["link"]).startswith("/"):
        return "link must start with /"
    if body.get("level", "info") not in ("info", "success", "warning", "error"):
        return "unknown level"
    if body.get("reaction") is not None and body["reaction"] not in ROVIX_REACTIONS:
        return f"unknown reaction {body['reaction']}"
    return None


class FakeReader:
    """Every module as a test needs it. A key set to None is a module that is down."""

    def __init__(self) -> None:
        self.mastery: list[dict] = []
        self.trajectory: list[dict] = []
        self.resumes: list[dict] | None = []
        self.coding: dict | None = {"profiles": []}
        #: M03 `GET /v1/repos` (2026-11-19): `{"repos": [...]}`, unwrapped as M03 sends it.
        self.repos: list[dict] | None = []
        #: M04 `GET /v1/candidates/{id}/coursework`: `curricula.coursework`'s shape.
        self.coursework: dict | None = None
        self.sessions: list[dict] = []
        self.reports: dict[str, dict] = {}
        self.tracks: dict[str, list[str]] | None = None
        self.coverage: dict[str, dict] | None = None
        self.jds: dict[str, dict] = {}
        self.notified: list[dict] = []
        self.refused: list[tuple[str, dict]] = []
        self.m04_up = True

    def get(self, module: str, path: str, who: Principal | None) -> Any | None:
        if module == "M04":
            if not self.m04_up:
                return None
            if path.endswith("/mastery"):
                return {
                    "ontology_version": "1.0",
                    "measured": self.mastery,
                    "not_yet_tested": {"count": 0, "names": []},
                    "totals": {},
                }
            if path.endswith("/trajectory"):
                return {"candidate_id": STUDENT, "ontology_version": "1.0", "series": self.trajectory}
            if path.endswith("/profile"):
                return {"target_role": "backend developer"}
            if path.endswith("/coursework"):
                return self.coursework
        if module == "M01" and path.startswith("/v1/resumes/candidate/"):
            return self.resumes
        if module == "M03" and path == "/v1/coding-profiles":
            return None if self.coding is None else {"ok": True, "data": self.coding}
        if module == "M03" and path == "/v1/repos":
            return None if self.repos is None else {"repos": self.repos}
        if module == "M06":
            if "/by-candidate/" in path:
                return self.sessions
            if path.endswith("/report"):
                return self.reports.get(path.split("/")[-2])
        if module == "M05":
            if path == "/v1/bank/tracks" and self.tracks is not None:
                return {"groups": [], "tracks": [{"round_type": t, "concept_ids": c} for t, c in self.tracks.items()]}
            if path == "/v1/bank/coverage" and self.coverage is not None:
                return {"concepts": self.coverage}
        if module == "M02" and path.startswith("/v1/jds/"):
            return self.jds.get(path.split("/")[-1])
        return None

    def post(self, module: str, path: str, body: dict, who: Principal | None) -> Any | None:
        if module == "M04" and not self.m04_up:
            return None
        if module == "M04" and path == "/v1/concepts/resolve":
            from ai_core.concepts import normalise_alias

            from backend_M22_Follow_Your_Goal import ontology

            graph = ontology.load()
            index: dict[str, str] = {}
            for c in graph.concepts.values():
                for key in (c.name, c.id.split(":")[-1], *c.aliases):
                    index.setdefault(normalise_alias(key), c.id)
            index.update({"react": "concept:react", "dynamic programming": "concept:dynamic_programming"})
            return {"resolved": {label: index.get(normalise_alias(label)) for label in body["labels"]}}
        if module == "M21" and path == "/v1/rovix/notify":
            refused = rovix_refuses(body)
            if refused:  # what the real Rovix answers: a 422, so the student hears nothing
                self.refused.append((refused, body))
                return None
            self.notified.append(body)
            return {"ok": True}
        return None


@pytest.fixture(autouse=True)
def fresh_db():
    db.init()
    engine.reset_caches()
    yield
    from sqlmodel import SQLModel

    SQLModel.metadata.drop_all(db.engine)
    # The version table is not on the metadata: drop it too, so the next
    # db.init() builds the tables again from migrations/.
    with db.engine.begin() as connection:
        connection.exec_driver_sql("DROP TABLE IF EXISTS alembic_version_m22")


@pytest.fixture
def reader() -> FakeReader:
    return FakeReader()


@pytest.fixture
def client(reader: FakeReader):
    from fastapi.testclient import TestClient

    from backend_M22_Follow_Your_Goal import router
    from backend_M22_Follow_Your_Goal.app import app

    app.dependency_overrides[router.get_reader] = lambda: reader
    original = router.get_reader
    router.get_reader = lambda: reader  # the event handlers call it directly
    with TestClient(app) as c:
        yield c
    router.get_reader = original
    app.dependency_overrides.clear()
    # Every notification M22 sent must be one Rovix would take.
    assert not reader.refused, reader.refused
