"""M22's routes, all under its own noun `/v1/goals` (the shell routes by the
first path segment, so a noun shared with another module would answer from
the wrong backend).

    the catalogue        GET  /catalogue · /catalogue/roles/{role}
    reading a goal       POST /understand · /preview
    the student's goals  GET  /            POST /         (overview, create)
    one goal             GET  /{goal}      PATCH /{goal}  (dashboard, settings)
                         GET  /{goal}/graph · /{goal}/roadmap · /{goal}/history
                         PUT  /{goal}/roadmap/{concept}/mark
    changes              POST /{goal}/changes (impact → proposal)
                         POST /{goal}/changes/{id}/approve · /reject
    interviews           GET/POST /{goal}/interviews · PUT/DELETE /{goal}/interviews/{series}
                         GET  /{goal}/interviews/{config}/blueprint
                         POST /{goal}/attempts · /{goal}/sync
    for other modules    GET  /context/{candidate}       the Goal Context
                         GET  /configs/{config}/blueprint (M06 plans from it)
                         POST /fit                        (a job against the goals)
                         POST /events (service) · GET /events
                         GET  /question-gaps              (M05's gap-filling job)

Access: `candidate_guard` on the router. A goal id and a configuration id
resolve to the student they belong to, so nobody reads or changes anybody
else's goal; the routes about "my goals" take the caller as the student.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from functools import lru_cache
from typing import Annotated, Any

from ai_core.guard import candidate_guard, require_candidate
from ai_core.identity import Principal, Role, principal_from_headers
from ai_core.service import is_service, require_service
from ai_core.timeutil import utcnow
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlmodel import Session, col, select

from . import catalogue as catalogue_module
from . import db as db_module
from . import ontology
from .agents import interview as interview_agent
from .agents.role_intel import profile_role
from .agents.understanding import understand
from .engine import Engine, Spec, goal_out, notify_student, recent_events, workflow_runs
from .events import PUSHABLE, emit, on
from .models import ChangeProposal, Goal, GoalEvent, GoalVersion, InterviewAttempt, InterviewConfig, RoadmapMark
from .schemas import LEVELS, GoalRequest
from .upstreams import Reader, Upstreams, q, resolve_labels


def _goal_owner(goal_id: str) -> str | None:
    try:
        with Session(db_module.engine) as s:
            goal = s.get(Goal, uuid.UUID(goal_id))
            return goal.candidate_id if goal else None
    except ValueError:
        return None


def _config_owner(config_id: str) -> str | None:
    try:
        with Session(db_module.engine) as s:
            config = s.get(InterviewConfig, uuid.UUID(config_id))
            goal = s.get(Goal, config.goal_id) if config else None
            return goal.candidate_id if goal else None
    except ValueError:
        return None


guard = candidate_guard({"goal_id": _goal_owner, "config_id": _config_owner})
router = APIRouter(prefix="/v1/goals", tags=["goals"], dependencies=[Depends(guard)])
SessionDep = Annotated[Session, Depends(db_module.get_session)]


@lru_cache(maxsize=1)
def _reader() -> Reader:
    return Upstreams()


def get_reader() -> Reader:
    """A dependency, so the tests can hand in a fake."""
    return _reader()


ReaderDep = Annotated[Reader, Depends(get_reader)]


def caller(request: Request) -> Principal:
    who = principal_from_headers(dict(request.headers))
    if who is None:
        raise HTTPException(status_code=401, detail="Not signed in.")
    return who


def student(who: Annotated[Principal, Depends(caller)]) -> Principal:
    if who.role is not Role.student and not who.candidate_id:
        raise HTTPException(status_code=403, detail="Goals belong to a student; staff see the cohort.")
    return who


Student = Annotated[Principal, Depends(student)]


def get_engine(db: SessionDep, reader: ReaderDep, who: Student) -> Engine:
    return Engine(db, reader, who)


EngineDep = Annotated[Engine, Depends(get_engine)]


# ── the catalogue (public) ─────────────────────────────────────────────────


@router.get("/catalogue")
def read_catalogue() -> dict:
    cat = catalogue_module.load()
    body = catalogue_module.summary(cat)
    body["levels"] = LEVELS
    body["slots"] = {
        sid: {
            "name": s.name,
            "choose": s.choose,
            "max": s.max,
            "options": [
                {
                    "id": o.id,
                    "name": o.name,
                    "why": o.why,
                    "watch": o.watch,
                    "postings": int((cat.haveloc.get("options") or {}).get(f"{sid}:{o.id}", 0)),
                }
                for o in s.options.values()
            ],
        }
        for sid, s in cat.slots.items()
    }
    return body


@router.get("/catalogue/roles/{role_id}")
def read_role(role_id: str, stack: str | None = Query(default=None, description="slot:option,...")) -> dict:
    cat = catalogue_module.load()
    graph = ontology.load()
    try:
        role = cat.role(role_id)
        requested: dict[str, Any] = {}
        for pair in (stack or "").split(","):
            slot, _, option = pair.partition(":")
            if slot and option:
                if cat.slots.get(slot) and cat.slots[slot].choose == "many":
                    requested.setdefault(slot, []).append(option)
                else:
                    requested[slot] = option
        resolved = catalogue_module.resolve_stack(cat, role, requested)
    except catalogue_module.CatalogueError as exc:
        raise HTTPException(status_code=404 if "no role" in str(exc) else 422, detail=str(exc)) from exc
    profile = profile_role(cat, role.id, resolved)
    by_area: dict[str, list[dict]] = {}
    for c in profile.competencies:
        by_area.setdefault(c.area, []).append(
            {
                "concept_id": c.concept_id,
                "name": graph.name(c.concept_id),
                "tier": c.tier,
                "weight": round(c.weight, 4),
                "asked_in": profile.asked_in.get(c.concept_id, 0),
                "facets": list(graph.get(c.concept_id).facets) if graph.get(c.concept_id) else [],
            }
        )
    evidence = cat.evidence_for(role.id)
    return {
        "id": role.id,
        "name": role.name,
        "category": role.category,
        "summary": role.summary,
        "outside_scope": role.outside_scope,
        "m02": role.m02,
        "stack": resolved,
        "stack_label": catalogue_module.stack_label(cat, resolved),
        "areas": [
            {
                "id": a,
                "name": cat.areas[a].name,
                "short": cat.areas[a].short,
                "track": cat.areas[a].track,
                "weight": w,
                "competencies": by_area.get(a, []),
            }
            for a, w in sorted(role.areas.items(), key=lambda kv: -kv[1])
        ],
        "slots": [
            {
                "id": s,
                "name": cat.slots[s].name,
                "choose": cat.slots[s].choose,
                "max": cat.slots[s].max,
                "options": [
                    {
                        "id": o.id,
                        "name": o.name,
                        "why": o.why,
                        "watch": o.watch,
                        "postings": int((cat.haveloc.get("options") or {}).get(f"{s}:{o.id}", 0)),
                    }
                    for o in cat.slots[s].options.values()
                ],
            }
            for s in cat.role_slots(role)
        ],
        "postings": {
            "count": int(evidence.get("count") or 0),
            "companies": evidence.get("companies") or [],
            "names": evidence.get("names") or [],
            "list": (evidence.get("postings") or [])[:20],
            "top_skills": [
                {"concept_id": c, "name": graph.name(c), "count": n}
                for c, n in list((evidence.get("concepts") or {}).items())[:12]
            ],
        },
        "interview_mix": interview_agent.default_mix(cat, role.id),
    }


# ── reading a goal before it exists ───────────────────────────────────────


@router.post("/understand")
def read_goal(body: GoalRequest, who: Student, reader: ReaderDep) -> dict:
    cat = catalogue_module.load()
    profile_role_text = None
    if not body.text and not body.role_id:
        profile = reader.get("M04", f"/v1/candidates/{q(who.candidate_id or who.subject)}/profile", who)
        profile_role_text = (profile or {}).get("target_role") if isinstance(profile, dict) else None
    try:
        out = understand(cat, body, today=utcnow().date(), profile_role=profile_role_text)
    except catalogue_module.CatalogueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return out.model_dump(mode="json")


@router.post("/preview")
def preview(body: GoalRequest, engine: EngineDep) -> dict:
    """What a goal would be, without setting it: the configure screen's live preview."""
    if not body.role_id:
        raise HTTPException(status_code=422, detail="Pick a role first.")
    try:
        role = engine.catalogue.role(body.role_id)
        stack = catalogue_module.resolve_stack(engine.catalogue, role, body.stack)
    except catalogue_module.CatalogueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    a = engine.analyse(
        Spec(
            role_id=role.id,
            stack=stack,
            target_level=body.target_level or "interview_ready",
            deadline=body.deadline,
            hours_per_week=body.hours_per_week or 6.0,
            priority=body.priority or 2,
            title=role.name,
        )
    )
    return {
        "role": role.name,
        "stack": stack,
        "stack_label": catalogue_module.stack_label(engine.catalogue, stack),
        "competencies": len(a.graph.nodes),
        "by_tier": {
            t: sum(1 for n in a.graph.nodes if n.tier == t) for t in ("core", "stack", "supporting", "foundation")
        },
        "shared": [
            {"concept_id": n.concept_id, "name": n.name, "with": n.shared_with} for n in a.graph.nodes if n.shared_with
        ][:20],
        "readiness": a.readiness.model_dump(mode="json"),
        "roadmap": {
            "total_hours": a.roadmap.total_hours,
            "feasibility": a.roadmap.feasibility,
            "note": a.roadmap.feasibility_note,
            "milestones": [m.model_dump(mode="json") for m in a.roadmap.milestones[:8]],
        },
        "interview_mix": a.mix,
        "questions": engine.question_summary(a.graph),
        "areas": a.graph.areas,
    }


# ── the student's goals ────────────────────────────────────────────────────


@router.get("")
def overview(engine: EngineDep) -> dict:
    return engine.overview()


@router.post("", status_code=201)
def create_goal(body: GoalRequest, engine: EngineDep, reader: ReaderDep, who: Student) -> dict:
    profile_role_text = None
    if not body.text and not body.role_id:
        profile = reader.get("M04", f"/v1/candidates/{q(who.candidate_id or who.subject)}/profile", who)
        profile_role_text = (profile or {}).get("target_role") if isinstance(profile, dict) else None
    try:
        return engine.create(body, profile_role_text=profile_role_text)
    except catalogue_module.CatalogueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ── for other modules (declared before /{goal_id}) ─────────────────────────


@router.delete("/candidate/{candidate_id}", tags=["rights"])
def erase_candidate(candidate_id: str, db: SessionDep, request: Request) -> dict:
    """Settings' "Delete everything", M22's part (2026-12-10): every goal, its versions, plans,
    practice log and interview attempts held on this student. The student or an admin only."""
    from .erase import erase

    require_candidate(principal_from_headers(dict(request.headers)), candidate_id)
    return {"module": "M22", "candidate_id": candidate_id, "deleted": erase(db, candidate_id)}


@router.get("/context/{candidate_id}")
def goal_context(candidate_id: str, db: SessionDep, reader: ReaderDep, request: Request) -> dict:
    """The Goal Context every module reads to be goal-aware. A module calling
    on a student's behalf forwards that student's identity, as everywhere."""
    who = principal_from_headers(dict(request.headers))
    require_candidate(who, candidate_id)
    subject = Principal(subject=candidate_id, role=Role.student, candidate_id=candidate_id)
    return Engine(db, reader, subject).context()


@router.get("/configs/{config_id}/blueprint")
def config_blueprint(
    config_id: uuid.UUID,
    db: SessionDep,
    reader: ReaderDep,
    request: Request,
    # M06's own bounds for a session's length (router.py MIN/MAX_MINUTES): a
    # stricter rule here would turn a short goal interview into a 422, and
    # M06 into planning an ordinary mixed interview instead.
    minutes: int | None = Query(default=None, ge=2, le=90),
) -> dict:
    config = db.get(InterviewConfig, config_id)
    goal = db.get(Goal, config.goal_id) if config else None
    if config is None or goal is None:
        raise HTTPException(status_code=404, detail="No such interview configuration.")
    who = Principal(subject=goal.candidate_id, role=Role.student, candidate_id=goal.candidate_id)
    engine = Engine(db, reader, who)
    analysis = engine.analyse(engine.spec_of(goal), goal_id=goal.id)
    if minutes:
        config = config.model_copy(update={"minutes": minutes})
    return {
        **engine.blueprint(config, analysis).model_dump(mode="json"),
        "goal_id": str(goal.id),
        "goal_title": goal.title,
    }


class FitIn(BaseModel):
    jd_id: str | None = None
    text: str | None = Field(default=None, max_length=20000)
    labels: list[str] = Field(default_factory=list, max_length=200)
    concept_ids: list[str] = Field(default_factory=list, max_length=200)


@router.post("/fit")
def job_fit(body: FitIn, engine: EngineDep, reader: ReaderDep, who: Student) -> dict:
    concepts = list(body.concept_ids)
    archetype, title = None, ""
    jd = None
    if body.jd_id:
        jd = reader.get("M02", f"/v1/jds/{q(body.jd_id)}", who)
    elif body.text:
        jd = reader.post(
            "M02", "/v1/jds/parse", {"company_name": "A company", "role_title": "The role", "raw_text": body.text}, who
        )
        if jd is None:
            raise HTTPException(
                status_code=503, detail="The job-description reader isn't answering right now. Try again in a minute."
            )
    if isinstance(jd, dict):
        for req in jd.get("requirements") or []:
            concepts.extend(req.get("concept_ids") or [])
        concepts.extend((jd.get("resolved_concepts") or {}).values())
        archetype, title = jd.get("role_archetype"), f"{jd.get('company_name', '')} · {jd.get('role_title', '')}"
    if body.labels:
        concepts.extend(c for c in resolve_labels(reader, body.labels).values() if c)
    if not concepts:
        raise HTTPException(status_code=422, detail="Nothing in that maps to a competency yet.")
    out = engine.fit(concepts, archetype=archetype, title=title.strip(" ·"))
    if isinstance(jd, dict):
        out["jd_id"] = str(jd.get("id"))
    return out


class EventIn(BaseModel):
    type: str
    candidate_id: str
    payload: dict = Field(default_factory=dict)
    source: str = Field(default="unknown", max_length=12)


@router.post("/events", status_code=202, dependencies=[Depends(require_service)])
def push_event(body: EventIn, db: SessionDep) -> dict:
    """Another module tells M22 something happened (an assessment finished)."""
    if body.type not in PUSHABLE:
        raise HTTPException(status_code=422, detail=f"Modules may push: {', '.join(sorted(PUSHABLE))}.")
    event = emit(db, body.type, body.candidate_id, None, body.payload, source=body.source)
    return {"id": str(event.id)}


@router.get("/events")
def my_events(db: SessionDep, who: Student, since: str | None = None, limit: int = Query(default=50, le=200)) -> list:
    stmt = select(GoalEvent).where(GoalEvent.candidate_id == (who.candidate_id or who.subject))
    if since:
        try:
            from datetime import datetime

            stmt = stmt.where(GoalEvent.created_at > datetime.fromisoformat(since))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="since is an ISO time") from exc
    rows = db.exec(stmt.order_by(col(GoalEvent.created_at).desc()).limit(limit)).all()
    return [event_out(e) for e in rows]


@router.get("/question-gaps")
def question_gaps(request: Request, reader: ReaderDep, min_per_concept: int = Query(default=4, ge=1, le=20)) -> dict:
    """Concepts any role in the catalogue needs that the bank holds too few
    questions for — by count, difficulty and question type. M05's
    `jobs/fill_gaps.py` drafts from this list; staff read it as coverage."""
    who = principal_from_headers(dict(request.headers))
    if not is_service(request) and (who is None or who.role not in (Role.admin, Role.placement_officer, Role.reviewer)):
        raise HTTPException(status_code=403, detail="Staff only: this needs admin, placement_officer or reviewer.")
    cat = catalogue_module.load()
    graph = ontology.load()
    body = reader.get("M05", "/v1/bank/coverage", None)
    coverage = (body or {}).get("concepts") or {} if isinstance(body, dict) else {}
    needed: dict[str, dict] = {}
    for role in cat.roles.values():
        stack = catalogue_module.resolve_stack(cat, role, None)
        for c in catalogue_module.competencies(cat, role, stack):
            entry = needed.setdefault(c.concept_id, {"roles": [], "track": cat.areas[c.area].track})
            entry["roles"].append(role.id)
    for slot in cat.slots.values():
        for option in slot.options.values():
            for cid in option.concepts:
                needed.setdefault(cid, {"roles": [], "track": "languages_verbal"})
    gaps = []
    for cid, info in needed.items():
        cov = coverage.get(cid) or {}
        total = int(cov.get("total") or 0)
        difficulties = cov.get("by_difficulty") or {}
        types = cov.get("by_type") or {}
        missing_bands = [b for b in ("intro", "core", "hard") if not difficulties.get(b)]
        if total < min_per_concept or missing_bands or len(types) < 2:
            gaps.append(
                {
                    "concept_id": cid,
                    "name": graph.name(cid),
                    "track": info["track"],
                    "roles": len(set(info["roles"])),
                    "questions": total,
                    "missing_difficulties": missing_bands,
                    "types": sorted(types),
                }
            )
    gaps.sort(key=lambda g: (g["questions"], -g["roles"]))
    return {"bank_available": bool(coverage), "concepts_needed": len(needed), "gaps": gaps}


# ── one goal ───────────────────────────────────────────────────────────────


# ── 2026-11-19: the student's practice log (problem solving) ─────────────────
# Declared before `/{goal_id}`, which would take "practice" for a goal id. A
# log is the student's, not a goal's: one Two Pointers problem counts for
# every goal that needs it.


class PracticeIn(BaseModel):
    concept_id: str = Field(min_length=3, max_length=120)
    difficulty: str = Field(pattern="^(easy|medium|hard)$")
    count: int = Field(default=1, ge=1, le=50)
    note: str = Field(default="", max_length=200)


@router.post("/practice", status_code=201)
def log_practice(body: PracticeIn, engine: EngineDep) -> dict:
    """Problems solved on a topic, at a difficulty — self-reported, and
    shown as "your log" beside what a coding profile proves."""
    row = engine.log_practice(body.concept_id, body.difficulty, body.count, body.note)
    return row.model_dump(mode="json")


@router.delete("/practice/{entry_id}", status_code=204)
def remove_practice(entry_id: uuid.UUID, engine: EngineDep) -> Response:
    if not engine.remove_practice(entry_id):
        raise HTTPException(status_code=404, detail="No such entry in your log.")
    return Response(status_code=204)


@router.put("/practice/problems/{problem_id}")
def tick_problem(problem_id: str, engine: EngineDep) -> dict:
    """The student solved a problem from the curated list. Ticking twice counts once."""
    row = engine.tick_problem(problem_id)
    return {"problem_id": row.problem_id, "done": True}


@router.delete("/practice/problems/{problem_id}", status_code=204)
def untick_problem(problem_id: str, engine: EngineDep) -> Response:
    if not engine.untick_problem(problem_id):
        raise HTTPException(status_code=404, detail="Not ticked.")
    return Response(status_code=204)


def _goal(engine: Engine, goal_id: uuid.UUID) -> Goal:
    return engine.goal(goal_id)


@router.get("/{goal_id}")
def dashboard(goal_id: uuid.UUID, engine: EngineDep) -> dict:
    return engine.dashboard(_goal(engine, goal_id))


class GoalPatch(BaseModel):
    title: str | None = Field(default=None, max_length=80)
    priority: int | None = Field(default=None, ge=1, le=3)
    status: str | None = None
    interview_mix: dict | None = None


@router.patch("/{goal_id}")
@router.put("/{goal_id}")
def update_goal(goal_id: uuid.UUID, body: GoalPatch, engine: EngineDep) -> dict:
    goal = engine.update(_goal(engine, goal_id), body.model_dump(exclude_unset=True))
    return goal_out(goal, engine.catalogue)


@router.get("/{goal_id}/graph")
def goal_graph(goal_id: uuid.UUID, engine: EngineDep) -> dict:
    goal = _goal(engine, goal_id)
    a = engine.analyse(engine.spec_of(goal), goal_id=goal.id)
    items = {i.concept_id: i for i in a.roadmap.items}
    coverage = engine.bank_coverage()
    gaps = {g.concept_id for g in a.gaps}
    nodes = []
    for n in a.graph.nodes:
        e = a.profile.evidence.get(n.concept_id)
        item = items.get(n.concept_id)
        nodes.append(
            {
                **n.model_dump(mode="json"),
                "status": item.status if item else "not_started",
                "current": item.current if item else None,
                "target": item.target if item else None,
                "priority": item.priority if item else 0,
                "gap": n.concept_id in gaps,
                "questions": int((coverage.get(n.concept_id) or {}).get("total", 0)),
                "evidence": e.model_dump(mode="json") if e else None,
            }
        )
    return {
        "nodes": nodes,
        "edges": [e.model_dump() for e in a.graph.edges],
        "areas": a.graph.areas,
        "hash": a.graph.hash,
        "ontology": {"version": a.graph.ontology_version, "source": a.graph.ontology_source},
        "version": goal.counters.get("graph", 1),
    }


@router.get("/{goal_id}/roadmap")
def goal_roadmap(goal_id: uuid.UUID, engine: EngineDep) -> dict:
    goal = _goal(engine, goal_id)
    engine.sync(goal)
    a = engine.analyse(engine.spec_of(goal), goal_id=goal.id)
    version = engine.latest_version(goal.id)
    previous = {i["concept_id"]: i for i in (version.roadmap.get("items") or [])} if version else {}
    changes = []
    for item in a.roadmap.items:
        old = previous.get(item.concept_id)
        if old is None and previous:
            changes.append({"concept_id": item.concept_id, "name": item.name, "change": "new"})
        elif old and old["status"] != item.status:
            changes.append(
                {
                    "concept_id": item.concept_id,
                    "name": item.name,
                    "change": "status",
                    "from": old["status"],
                    "to": item.status,
                }
            )
        elif old and old.get("band") != item.band:
            changes.append(
                {
                    "concept_id": item.concept_id,
                    "name": item.name,
                    "change": "priority",
                    "from": old.get("band"),
                    "to": item.band,
                }
            )
    marks = {
        m.concept_id: {"status": m.status, "note": m.note, "reassess_due": m.reassess_due}
        for m in engine.db.exec(select(RoadmapMark).where(RoadmapMark.goal_id == goal.id)).all()
    }
    return {
        **a.roadmap.model_dump(mode="json"),
        "gaps": [g.model_dump(mode="json") for g in a.gaps],
        "areas": a.graph.areas,
        "marks": marks,
        "since_version": {
            "number": version.number if version else None,
            "at": version.created_at.isoformat() if version else None,
            "changes": changes[:40],
        },
        "version": goal.counters.get("roadmap", 1),
    }


class MarkIn(BaseModel):
    status: str
    note: str = Field(default="", max_length=240)


@router.put("/{goal_id}/roadmap/{concept_id}/mark")
def mark_item(goal_id: uuid.UUID, concept_id: str, body: MarkIn, engine: EngineDep) -> dict:
    goal = _goal(engine, goal_id)
    if body.status not in ("studying", "studied", "skip", "clear"):
        raise HTTPException(status_code=422, detail="A mark is studying, studied, skip or clear.")
    row = engine.db.get(RoadmapMark, (goal.id, concept_id))
    if body.status == "clear":
        if row:
            engine.db.delete(row)
            engine.db.commit()
        return {"concept_id": concept_id, "status": None}
    row = row or RoadmapMark(goal_id=goal.id, concept_id=concept_id)
    row.status, row.note, row.updated_at = body.status, body.note, utcnow()
    row.reassess_due = (utcnow().date() + timedelta(days=3)) if body.status == "studied" else None
    engine.db.add(row)
    engine.db.commit()
    return {"concept_id": concept_id, "status": row.status, "reassess_due": row.reassess_due}


# ── 2026-11-19: the plan beside the roadmap, and its timetable ───────────────


@router.get("/{goal_id}/plan")
def goal_plan(goal_id: uuid.UUID, engine: EngineDep) -> dict:
    """Pace, what first and next, topics by strength, problem solving,
    projects and a two-week timetable (`agents/plan.py`)."""
    return engine.plan(_goal(engine, goal_id))


class ScheduleIn(BaseModel):
    #: Weekdays, 0 = Monday.
    days: list[int] = Field(min_length=1, max_length=7)
    start: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    session_minutes: int = Field(ge=20, le=180)


@router.put("/{goal_id}/schedule")
def set_schedule(goal_id: uuid.UUID, body: ScheduleIn, engine: EngineDep) -> dict:
    if any(d < 0 or d > 6 for d in body.days):
        raise HTTPException(status_code=422, detail="Days are 0 (Monday) to 6 (Sunday).")
    row = engine.set_schedule(
        _goal(engine, goal_id), days=body.days, start=body.start, session_minutes=body.session_minutes
    )
    return {"days": row.days, "start": row.start, "session_minutes": row.session_minutes}


@router.get("/{goal_id}/schedule.ics", response_class=Response)
def schedule_ics(goal_id: uuid.UUID, engine: EngineDep) -> Response:
    """The next two weeks of the timetable, for any calendar app. Importing
    it again updates the events rather than doubling them."""
    goal = _goal(engine, goal_id)
    return Response(
        content=engine.plan_ics(goal),
        media_type="text/calendar",
        headers={"Content-Disposition": 'attachment; filename="study-timetable.ics"', "Cache-Control": "no-store"},
    )


class ChangeIn(BaseModel):
    kind: str
    role_id: str | None = None
    stack: dict = Field(default_factory=dict)
    target_level: str | None = None
    deadline: date | None = None
    hours_per_week: float | None = Field(default=None, ge=1, le=60)


@router.post("/{goal_id}/changes", status_code=201)
def propose_change(goal_id: uuid.UUID, body: ChangeIn, engine: EngineDep) -> dict:
    goal = _goal(engine, goal_id)
    change = body.model_dump(exclude_unset=True, exclude={"kind"})
    proposal = engine.propose(goal, body.kind, change)
    engine.db.refresh(proposal)
    return proposal_out(proposal)


@router.get("/{goal_id}/changes")
def list_changes(goal_id: uuid.UUID, engine: EngineDep) -> list:
    goal = _goal(engine, goal_id)
    rows = engine.db.exec(
        select(ChangeProposal).where(ChangeProposal.goal_id == goal.id).order_by(col(ChangeProposal.created_at).desc())
    ).all()
    return [proposal_out(p) for p in rows]


def _proposal(engine: Engine, goal: Goal, proposal_id: uuid.UUID) -> ChangeProposal:
    p = engine.db.get(ChangeProposal, proposal_id)
    if p is None or p.goal_id != goal.id:
        raise HTTPException(status_code=404, detail="No such change for this goal.")
    return p


@router.post("/{goal_id}/changes/{proposal_id}/approve")
def approve_change(goal_id: uuid.UUID, proposal_id: uuid.UUID, engine: EngineDep, who: Student) -> dict:
    goal = _goal(engine, goal_id)
    version = engine.approve(goal, _proposal(engine, goal, proposal_id), by=who.subject)
    return {"version": version.number, "counters": version.counters, "goal": goal_out(goal, engine.catalogue)}


@router.post("/{goal_id}/changes/{proposal_id}/reject")
def reject_change(goal_id: uuid.UUID, proposal_id: uuid.UUID, engine: EngineDep) -> dict:
    goal = _goal(engine, goal_id)
    engine.reject(goal, _proposal(engine, goal, proposal_id))
    return {"rejected": True}


@router.get("/{goal_id}/history")
def history(goal_id: uuid.UUID, engine: EngineDep) -> dict:
    goal = _goal(engine, goal_id)
    return {
        "versions": [version_out(v, engine) for v in engine.versions(goal.id)],
        "events": [event_out(e) for e in recent_events(engine.db, engine.candidate, goal.id)],
        "workflows": [
            {
                "id": str(r.id),
                "workflow": r.workflow,
                "status": r.status,
                "steps": r.steps,
                "started_at": r.started_at.isoformat(),
                "error": (r.error or "")[:300] or None,
            }
            for r in workflow_runs(engine.db, goal.id)
        ],
    }


@router.get("/{goal_id}/versions/{number}")
def read_version(goal_id: uuid.UUID, number: int, engine: EngineDep) -> dict:
    goal = _goal(engine, goal_id)
    v = engine.db.exec(select(GoalVersion).where(GoalVersion.goal_id == goal.id, GoalVersion.number == number)).first()
    if v is None:
        raise HTTPException(status_code=404, detail="No such version.")
    return {**version_out(v, engine), "roadmap": v.roadmap, "graph": v.graph, "interview_mix": v.interview_mix}


# ── interviews ─────────────────────────────────────────────────────────────


class ConfigIn(BaseModel):
    name: str = Field(default="", max_length=80)
    mode: str = "role"
    mix: dict = Field(default_factory=dict)
    difficulty: str = "standard"
    minutes: int = Field(default=30, ge=10, le=90)
    focus: dict = Field(default_factory=dict)


@router.get("/{goal_id}/interviews")
def interviews(goal_id: uuid.UUID, engine: EngineDep) -> dict:
    goal = _goal(engine, goal_id)
    engine.sync(goal)
    all_configs = engine.configs(goal.id, current_only=False)
    attempts = engine.attempts(goal.id)
    current = [c for c in all_configs if c.current and not c.archived]
    from .engine import _trends

    return {
        "modes": interview_agent.MODES,
        "configs": [
            {
                **config_out(c, engine),
                "versions": [config_out(v, engine) for v in all_configs if v.series == c.series],
                "attempts": [attempt_out(a) for a in attempts if a.series == c.series],
            }
            for c in current
        ],
        "trends": _trends(attempts, current, engine.analyse(engine.spec_of(goal), goal_id=goal.id).graph),
        "areas": {a: engine.catalogue.areas[a].name for a in engine.catalogue.areas},
    }


@router.post("/{goal_id}/interviews", status_code=201)
def create_config(goal_id: uuid.UUID, body: ConfigIn, engine: EngineDep) -> dict:
    goal = _goal(engine, goal_id)
    mix = body.mix or interview_agent.default_mix(engine.catalogue, goal.role_id, goal.interview_mix or None)
    if body.mode == "domain":
        area = body.focus.get("area")
        if area not in engine.catalogue.areas:
            raise HTTPException(status_code=422, detail="A domain interview needs an area.")
        mix = {area: 100}
    config = engine.new_config_version(
        goal,
        None,
        name=body.name or interview_agent.MODES.get(body.mode, "").split(":")[0],
        mode=body.mode,
        mix=mix,
        difficulty=body.difficulty,
        minutes=body.minutes,
        focus=body.focus,
        is_default=False,
        note="Created",
    )
    return config_out(config, engine)


@router.put("/{goal_id}/interviews/{series}")
def edit_config(goal_id: uuid.UUID, series: uuid.UUID, body: ConfigIn, engine: EngineDep) -> dict:
    goal = _goal(engine, goal_id)
    current = next((c for c in engine.configs(goal.id) if c.series == series), None)
    if current is None:
        raise HTTPException(status_code=404, detail="No such interview configuration.")
    config = engine.new_config_version(
        goal,
        current,
        name=body.name or current.name,
        mode=body.mode,
        mix=body.mix or current.mix,
        difficulty=body.difficulty,
        minutes=body.minutes,
        focus=body.focus or current.focus,
        is_default=current.is_default,
        note="Edited",
    )
    return config_out(config, engine)


@router.delete("/{goal_id}/interviews/{series}", status_code=204)
def archive_config(goal_id: uuid.UUID, series: uuid.UUID, engine: EngineDep) -> None:
    goal = _goal(engine, goal_id)
    current = next((c for c in engine.configs(goal.id) if c.series == series), None)
    if current is None or current.is_default:
        raise HTTPException(status_code=409, detail="The goal's own interview stays.")
    current.archived = True
    engine.db.add(current)
    engine.db.commit()


@router.get("/{goal_id}/interviews/{config_id}/blueprint")
def preview_blueprint(
    goal_id: uuid.UUID, config_id: uuid.UUID, engine: EngineDep, minutes: int | None = Query(default=None, ge=10, le=90)
) -> dict:
    goal = _goal(engine, goal_id)
    config = engine.db.get(InterviewConfig, config_id)
    if config is None or config.goal_id != goal.id:
        raise HTTPException(status_code=404, detail="No such interview configuration.")
    if minutes:
        config = config.model_copy(update={"minutes": minutes})
    return engine.blueprint(config, engine.analyse(engine.spec_of(goal), goal_id=goal.id)).model_dump(mode="json")


class AttemptIn(BaseModel):
    session_id: str = Field(min_length=8, max_length=64)
    config_id: uuid.UUID


@router.post("/{goal_id}/attempts", status_code=201)
def record_attempt(goal_id: uuid.UUID, body: AttemptIn, engine: EngineDep) -> dict:
    goal = _goal(engine, goal_id)
    config = engine.db.get(InterviewConfig, body.config_id)
    if config is None or config.goal_id != goal.id:
        raise HTTPException(status_code=404, detail="No such interview configuration.")
    return attempt_out(engine.record_attempt(goal, config, body.session_id))


@router.post("/{goal_id}/sync")
def sync_goal(goal_id: uuid.UUID, engine: EngineDep) -> dict:
    return engine.sync(_goal(engine, goal_id), force=True)


# ── shapes ─────────────────────────────────────────────────────────────────


def proposal_out(p: ChangeProposal) -> dict:
    return {
        "id": str(p.id),
        "goal_id": str(p.goal_id),
        "kind": p.kind,
        "status": p.status,
        "request": p.request,
        "impact": p.impact,
        "significant": p.significant,
        "base_version": p.base_version,
        "created_at": p.created_at.isoformat(),
        "decided_at": p.decided_at.isoformat() if p.decided_at else None,
        "decided_by": p.decided_by,
    }


def version_out(v: GoalVersion, engine: Engine) -> dict:
    role = engine.catalogue.roles.get(v.role_id)
    return {
        "number": v.number,
        "counters": v.counters,
        "change_kind": v.change_kind,
        "reason": v.reason,
        "summary": v.summary,
        "role": role.name if role else v.role_id,
        "stack_label": catalogue_module.stack_label(engine.catalogue, v.stack),
        "target_level": v.target_level,
        "deadline": v.deadline.isoformat() if v.deadline else None,
        "readiness": v.roadmap.get("readiness"),
        "total_hours": v.roadmap.get("total_hours"),
        "ontology_version": v.ontology_version,
        "catalogue_version": v.catalogue_version,
        "created_at": v.created_at.isoformat(),
    }


def event_out(e: GoalEvent) -> dict:
    return {
        "id": str(e.id),
        "type": e.type,
        "goal_id": str(e.goal_id) if e.goal_id else None,
        "payload": e.payload,
        "source": e.source,
        "at": e.created_at.isoformat(),
    }


def config_out(c: InterviewConfig, engine: Engine) -> dict:
    return {
        "id": str(c.id),
        "series": str(c.series),
        "version": c.version,
        "name": c.name,
        "mode": c.mode,
        "mix": c.mix,
        "difficulty": c.difficulty,
        "minutes": c.minutes,
        "focus": c.focus,
        "is_default": c.is_default,
        "current": c.current,
        "archived": c.archived,
        "note": c.note,
        "stack_version": c.stack_version,
        "created_at": c.created_at.isoformat(),
        "mix_named": [
            {"area": a, "name": engine.catalogue.areas[a].name if a in engine.catalogue.areas else a, "share": s}
            for a, s in sorted(c.mix.items(), key=lambda kv: -kv[1])
        ],
    }


def attempt_out(a: InterviewAttempt) -> dict:
    return {
        "id": str(a.id),
        "session_id": a.session_id,
        "config_id": str(a.config_id),
        "series": str(a.series),
        "version": a.config_version,
        "status": a.status,
        "result": a.result,
        "started_at": a.started_at.isoformat(),
        "scored_at": a.scored_at.isoformat() if a.scored_at else None,
    }


# ── event handlers: adaptation and notification ────────────────────────────


@on("ASSESSMENT_COMPLETED")
def _reassess(db: Session, event: GoalEvent) -> None:
    """A module pushed a finished assessment: re-sync the student's goals."""
    if event.source == "M22":
        return
    who = Principal(subject=event.candidate_id, role=Role.student, candidate_id=event.candidate_id)
    engine = Engine(db, get_reader(), who)
    for goal in engine.goals(active_only=True):
        engine.sync(goal, force=True)


@on("COMPETENCY_GAP_DETECTED", "ROADMAP_REVISED", "GAP_CLOSED", "STACK_CHANGED", "ROLE_CHANGED")
def _tell_student(db: Session, event: GoalEvent) -> None:
    goal = db.get(Goal, event.goal_id) if event.goal_id else None
    if goal is None:
        return
    p = event.payload
    link = f"/goals/{goal.id}"
    if event.type == "COMPETENCY_GAP_DETECTED":
        roots = p.get("root_causes") or []
        body = f"{p.get('detail', '')}." + (f" It builds on {roots[0]} — start there." if roots else "")
        notify_student(
            get_reader(),
            goal.candidate_id,
            event,
            f"A gap in {p.get('name')} — {goal.title}",
            body,
            link + "?tab=roadmap",
            reaction="encourage",
        )
    elif event.type == "GAP_CLOSED":
        notify_student(
            get_reader(),
            goal.candidate_id,
            event,
            f"{p.get('name')} is no longer a gap",
            f"Your goal “{goal.title}” moved forward.",
            link,
            reaction="celebrate",
        )
    elif event.type == "ROADMAP_REVISED" and p.get("why") != "You changed the goal.":
        notify_student(
            get_reader(),
            goal.candidate_id,
            event,
            f"Your {goal.title} plan was updated",
            f"{p.get('why', '')}. {p.get('how', '')}".strip(". "),
            link + "?tab=roadmap",
        )
    elif event.type in ("STACK_CHANGED", "ROLE_CHANGED"):
        notify_student(get_reader(), goal.candidate_id, event, "Your goal changed", str(p.get("headline") or ""), link)
