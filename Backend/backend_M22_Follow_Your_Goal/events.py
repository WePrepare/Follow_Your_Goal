"""Events: what happened to a goal, recorded and acted on.

    GOAL_CREATED · GOAL_UPDATED · GOAL_STATUS_CHANGED · ROLE_CHANGED ·
    STACK_CHANGED · TARGET_CHANGED · CHANGE_PROPOSED · CHANGE_APPROVED ·
    CHANGE_REJECTED · ASSESSMENT_COMPLETED · COMPETENCY_GAP_DETECTED ·
    GAP_CLOSED · ROADMAP_REVISED · INTERVIEW_CONFIG_CHANGED

Every event is a row (the audit trail and the stream other modules can read
at `GET /v1/goals/events`), and then each handler registered for its type
runs. Handlers are how adaptation is triggered rather than hand-wired into
every route: an assessment arriving re-profiles and re-plans; a gap or a
revised roadmap tells the student through Rovix. A handler that fails is
logged and never undoes the event.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable

from sqlmodel import Session

from .models import GoalEvent

log = logging.getLogger("uvicorn.error")

TYPES = {
    "GOAL_CREATED",
    "GOAL_UPDATED",
    "GOAL_STATUS_CHANGED",
    "ROLE_CHANGED",
    "STACK_CHANGED",
    "TARGET_CHANGED",
    "CHANGE_PROPOSED",
    "CHANGE_APPROVED",
    "CHANGE_REJECTED",
    "ASSESSMENT_COMPLETED",
    "COMPETENCY_GAP_DETECTED",
    "GAP_CLOSED",
    "ROADMAP_REVISED",
    "INTERVIEW_CONFIG_CHANGED",
}
#: Events another module may push (service secret + the student's identity).
PUSHABLE = {"ASSESSMENT_COMPLETED"}

Handler = Callable[[Session, GoalEvent], None]
_handlers: dict[str, list[Handler]] = {}


def on(*types: str) -> Callable[[Handler], Handler]:
    def register(fn: Handler) -> Handler:
        for t in types:
            _handlers.setdefault(t, []).append(fn)
        return fn

    return register


def emit(
    db: Session,
    type_: str,
    candidate_id: str,
    goal_id: uuid.UUID | None = None,
    payload: dict | None = None,
    *,
    source: str = "M22",
    dispatch: bool = True,
) -> GoalEvent:
    if type_ not in TYPES:
        raise ValueError(f"unknown event type {type_}")
    event = GoalEvent(candidate_id=candidate_id, goal_id=goal_id, type=type_, payload=payload or {}, source=source)
    db.add(event)
    db.commit()
    db.refresh(event)
    if dispatch:
        for handler in _handlers.get(type_, []):
            try:
                handler(db, event)
            except Exception:  # noqa: BLE001 - the event stands; the handler is logged
                log.exception("M22: handler %s failed on %s", getattr(handler, "__name__", handler), type_)
    return event
