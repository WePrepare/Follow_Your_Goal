"""M22's tables.

What M22 stores is DECISIONS: which goals a student set, with which stack and
target, every version of them, the changes proposed and approved, the
interview configurations and which interviews were sat under them. It does not
store what a student KNOWS: proficiency is M04's (mastery), resume claims are
M01's, interview results are M06's and M13's. Those are read, every time, so
there is one source of truth for each fact and a goal can never disagree with
the skill graph about how good someone is at SQL.

Versions are never edited. A goal's current state is its newest `GoalVersion`;
a change writes a new one, so every earlier roadmap, stack and interview mix
stays readable (§11: never silently overwrite preparation history).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from ai_core.timeutil import utcnow
from sqlalchemy import JSON, Column
from sqlmodel import Field, SQLModel


class Goal(SQLModel, table=True):
    __tablename__ = "m22_goals"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    candidate_id: str = Field(index=True)
    role_id: str
    title: str = ""
    #: active · paused · achieved · archived. Only active goals steer the
    #: platform (the Goal Context); every status stays readable.
    status: str = Field(default="active", index=True)
    #: 1 high · 2 normal · 3 low. How a week's hours are shared between goals.
    priority: int = 2
    #: get_started · interview_ready · stand_out (`targets.LEVELS`).
    target_level: str = "interview_ready"
    deadline: date | None = None
    hours_per_week: float = 6.0
    #: slot -> option id, or a list of option ids for a "many" slot.
    stack: dict = Field(default_factory=dict, sa_column=Column(JSON))
    #: area id -> percent. The goal's own interview mix; empty = the role's.
    interview_mix: dict = Field(default_factory=dict, sa_column=Column(JSON))
    #: The newest GoalVersion's number, and the part counters it carries.
    version: int = 1
    counters: dict = Field(default_factory=dict, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)
    last_synced_at: datetime | None = None
    #: What the last sync saw: sessions already processed, the mastery seen.
    sync_state: dict = Field(default_factory=dict, sa_column=Column(JSON))


class GoalVersion(SQLModel, table=True):
    """One committed state of a goal. Immutable once written."""

    __tablename__ = "m22_goal_versions"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    goal_id: uuid.UUID = Field(index=True)
    number: int
    #: goal · stack · graph · roadmap · interview — each part's own version, so
    #: "roadmap v4 under stack v2" is answerable.
    counters: dict = Field(default_factory=dict, sa_column=Column(JSON))
    role_id: str
    stack: dict = Field(default_factory=dict, sa_column=Column(JSON))
    target_level: str = "interview_ready"
    deadline: date | None = None
    hours_per_week: float = 6.0
    priority: int = 2
    catalogue_version: str = ""
    ontology_version: str = ""
    graph_hash: str = ""
    #: area id -> concept ids, as the graph stood.
    graph: dict = Field(default_factory=dict, sa_column=Column(JSON))
    #: The roadmap as it stood: items (concept, priority, status, effort) and
    #: milestones. What "what changed since" is computed against.
    roadmap: dict = Field(default_factory=dict, sa_column=Column(JSON))
    #: area id -> percent.
    interview_mix: dict = Field(default_factory=dict, sa_column=Column(JSON))
    change_kind: str = "created"
    reason: str = ""
    #: The change summary shown in history: introduced / removed / preserved…
    summary: dict = Field(default_factory=dict, sa_column=Column(JSON))
    proposal_id: uuid.UUID | None = None
    created_at: datetime = Field(default_factory=utcnow)


class ChangeProposal(SQLModel, table=True):
    """A change worked out but not yet made: the impact, and the decision."""

    __tablename__ = "m22_change_proposals"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    goal_id: uuid.UUID = Field(index=True)
    candidate_id: str = Field(index=True)
    #: role · stack · target · adaptation
    kind: str
    #: pending · approved · rejected · superseded
    status: str = Field(default="pending", index=True)
    #: What was asked for, as asked.
    request: dict = Field(default_factory=dict, sa_column=Column(JSON))
    #: `impact.Impact` as JSON: introduced, removed, preserved, transferable…
    impact: dict = Field(default_factory=dict, sa_column=Column(JSON))
    #: The goal version this was worked out against. Approving it after the
    #: goal moved on is refused: the impact would describe another goal.
    base_version: int = 1
    significant: bool = True
    created_at: datetime = Field(default_factory=utcnow)
    decided_at: datetime | None = None
    decided_by: str | None = None


class GoalEvent(SQLModel, table=True):
    """The audit trail, and the event stream other modules may read."""

    __tablename__ = "m22_events"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    candidate_id: str = Field(index=True)
    goal_id: uuid.UUID | None = Field(default=None, index=True)
    type: str = Field(index=True)
    payload: dict = Field(default_factory=dict, sa_column=Column(JSON))
    #: Which module raised it: M22, or a module that pushed it (M06, M13…).
    source: str = "M22"
    created_at: datetime = Field(default_factory=utcnow, index=True)


class WorkflowRun(SQLModel, table=True):
    """One run of the orchestrator: every step, its agent, what it decided."""

    __tablename__ = "m22_workflow_runs"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    workflow: str = Field(index=True)
    candidate_id: str = Field(index=True)
    goal_id: uuid.UUID | None = Field(default=None, index=True)
    #: running · committed · awaiting_approval · refused · failed
    status: str = "running"
    steps: list = Field(default_factory=list, sa_column=Column(JSON))
    error: str | None = None
    started_at: datetime = Field(default_factory=utcnow)
    finished_at: datetime | None = None


class InterviewConfig(SQLModel, table=True):
    """One VERSION of a fixed interview configuration. A series is every
    version of one configuration; an attempt names the exact version it was
    sat under, so results stay comparable after the mix is edited."""

    __tablename__ = "m22_interview_configs"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    series: uuid.UUID = Field(default_factory=uuid.uuid4, index=True)
    goal_id: uuid.UUID = Field(index=True)
    version: int = 1
    name: str = ""
    #: role · domain · technology · weakness · comprehensive · difficulty
    mode: str = "role"
    #: area id -> percent; sums to 100.
    mix: dict = Field(default_factory=dict, sa_column=Column(JSON))
    #: easier · standard · harder
    difficulty: str = "standard"
    minutes: int = 30
    #: mode-specific: {"area": ...}, {"technologies": [...]}, {"concepts": [...]}
    focus: dict = Field(default_factory=dict, sa_column=Column(JSON))
    is_default: bool = False
    #: The stack version this was built under.
    stack_version: int = 1
    current: bool = Field(default=True, index=True)
    archived: bool = False
    note: str = ""
    created_at: datetime = Field(default_factory=utcnow)


class InterviewAttempt(SQLModel, table=True):
    """An M06 interview sat under one configuration version."""

    __tablename__ = "m22_interview_attempts"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    goal_id: uuid.UUID = Field(index=True)
    candidate_id: str = Field(index=True)
    config_id: uuid.UUID = Field(index=True)
    series: uuid.UUID = Field(index=True)
    config_version: int = 1
    session_id: str = Field(index=True, unique=True)
    #: started · scored (answers counted) · abandoned (left before any answer)
    status: str = "started"
    #: Per area: asked / held up / partly / missed, and per concept.
    result: dict = Field(default_factory=dict, sa_column=Column(JSON))
    started_at: datetime = Field(default_factory=utcnow)
    scored_at: datetime | None = None


class RoadmapMark(SQLModel, table=True):
    """What the STUDENT said about a roadmap item. Never proficiency: "done"
    means "I studied it, check me", and the item says so until evidence lands."""

    __tablename__ = "m22_roadmap_marks"

    goal_id: uuid.UUID = Field(primary_key=True)
    concept_id: str = Field(primary_key=True)
    #: studying · studied · skip
    status: str = "studying"
    note: str = ""
    updated_at: datetime = Field(default_factory=utcnow)
    reassess_due: date | None = None


# ── 2026-11-19: the plan beside the roadmap (`agents/plan.py`) ───────────────


class PracticeLog(SQLModel, table=True):
    """Problems the STUDENT says they solved on a topic, at a difficulty.

    Self-reported, and shown as such — "your log" — beside what a coding
    profile proves (M03). It moves the problem-solving ladder, never mastery:
    proficiency is still only what marked answers show (M04)."""

    __tablename__ = "m22_practice_log"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    candidate_id: str = Field(index=True)
    concept_id: str = Field(index=True)
    #: easy · medium · hard
    difficulty: str = "medium"
    count: int = 1
    note: str = ""
    logged_at: datetime = Field(default_factory=utcnow)


class PracticeDone(SQLModel, table=True):
    """A problem from the curated list (catalogue/problems.yaml) the student
    ticked as solved. One row per student and problem, so ticking twice counts
    once. Self-reported, like `PracticeLog`: it moves the problem-solving
    ladder, never mastery."""

    __tablename__ = "m22_practice_done"

    candidate_id: str = Field(primary_key=True)
    problem_id: str = Field(primary_key=True)
    done_at: datetime = Field(default_factory=utcnow)


class StudySchedule(SQLModel, table=True):
    """When the student can study for a goal: the timetable is built into it."""

    __tablename__ = "m22_study_schedules"

    goal_id: uuid.UUID = Field(primary_key=True)
    candidate_id: str = Field(index=True)
    #: Weekdays, 0 = Monday.
    days: list = Field(default_factory=lambda: [0, 1, 2, 3, 4, 5], sa_column=Column(JSON))
    #: "HH:MM", local time.
    start: str = "19:00"
    session_minutes: int = 60
    updated_at: datetime = Field(default_factory=utcnow)


class ProjectEvidence(SQLModel, table=True):
    """The student's analysed repositories as M03 last described them. M03
    keeps its analyses in memory; this is so a project gap does not reappear
    every time it restarts."""

    __tablename__ = "m22_project_evidence"

    candidate_id: str = Field(primary_key=True)
    repos: list = Field(default_factory=list, sa_column=Column(JSON))
    read_at: datetime = Field(default_factory=utcnow)
