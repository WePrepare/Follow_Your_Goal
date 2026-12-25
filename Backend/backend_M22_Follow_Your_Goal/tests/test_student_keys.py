"""Reading a goal goes out on the student's own Groq key, and with STUDENT_KEYS=required on no other.

No socket: the request is caught where it would leave.
"""

from __future__ import annotations

import io
import json

import pytest
from ai_core import student_keys

from backend_M22_Follow_Your_Goal import config
from backend_M22_Follow_Your_Goal.agents import understanding
from backend_M22_Follow_Your_Goal.app import app

from .conftest import STUDENT, student

GOAL = "I want to build the servers behind big apps"


class _Answer(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


@pytest.fixture
def sent(monkeypatch):
    keys: list[str] = []

    def urlopen(request, timeout):
        keys.append(request.get_header("Authorization").removeprefix("Bearer "))
        content = json.dumps({"role_ids": [], "stack": [], "reason": "none"})
        return _Answer(json.dumps({"choices": [{"message": {"content": content}}]}).encode())

    monkeypatch.setattr(config, "USE_MODEL", True)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_platform")
    monkeypatch.delenv("GROQ_API_KEYS", raising=False)
    monkeypatch.delenv("STUDENT_KEYS", raising=False)
    monkeypatch.setattr(understanding.urllib.request, "urlopen", urlopen)
    student_keys.forget()
    yield keys
    student_keys.forget()


def saved(monkeypatch, key: str | None) -> None:
    found = student_keys.Lookup(key=key, reason="" if key else "none_saved")
    monkeypatch.setattr(student_keys, "_fetch", lambda who: found if who == STUDENT else None)
    student_keys.forget()


def read_goal(client) -> int:
    return client.post("/v1/goals/understand", json={"text": GOAL}, headers=student()).status_code


def test_a_students_goal_is_read_on_their_key(client, sent, monkeypatch):
    saved(monkeypatch, "gsk_theirs")
    read_goal(client)
    assert sent == ["gsk_theirs"]


def test_required_and_no_key_asks_no_model_and_the_rules_still_answer(client, sent, monkeypatch):
    saved(monkeypatch, None)
    read_goal(client)
    assert sent == ["gsk_platform"]
    monkeypatch.setenv("STUDENT_KEYS", "required")
    answer = client.post("/v1/goals/understand", json={"text": "backend developer at a product company"}, headers=student())
    assert answer.status_code == 200 and answer.json()["read_by"] == "rules"
    assert sent == ["gsk_platform"]


def test_the_app_knows_whose_request_it_is():
    assert any(m.cls is student_keys.ActingStudentMiddleware for m in app.user_middleware)
