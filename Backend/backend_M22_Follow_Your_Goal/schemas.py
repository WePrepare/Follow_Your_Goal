"""The typed contracts between M22's agents.

Every agent takes one of these and returns one of these, so a step can be
logged, replayed and tested on its own, and the orchestrator can check a
step's output before the next step reads it. Nothing here is a table.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

TargetLevel = Literal["get_started", "interview_ready", "stand_out"]

#: What each level asks of a concept, on M04's mastery scale (0..1, where
#: M04 calls <0.45 "needs work", <0.70 "solid", above that "strong").
LEVELS: dict[str, dict] = {
    "get_started": {"label": "Get started", "p": 0.50, "blurb": "Past the basics on every topic the role needs."},
    "interview_ready": {
        "label": "Interview-ready",
        "p": 0.62,
        "blurb": "Solid on the core: you could sit the interview this week.",
    },
    "stand_out": {"label": "Stand out", "p": 0.74, "blurb": "Strong on the core and solid on the rest."},
}


# ── Goal Understanding ───────────────────────────────────────────────────


class GoalRequest(BaseModel):
    """What a student asked for, in whichever form they gave it."""

    text: str | None = Field(default=None, max_length=600)
    role_id: str | None = None
    stack: dict = Field(default_factory=dict)
    target_level: TargetLevel | None = None
    deadline: date | None = None
    hours_per_week: float | None = Field(default=None, ge=1, le=60)
    priority: int | None = Field(default=None, ge=1, le=3)


class RoleGuess(BaseModel):
    role_id: str
    name: str
    score: float
    why: str


class GoalUnderstanding(BaseModel):
    role_id: str | None
    alternatives: list[RoleGuess] = Field(default_factory=list)
    stack: dict = Field(default_factory=dict)
    target_level: TargetLevel = "interview_ready"
    deadline: date | None = None
    hours_per_week: float = 6.0
    priority: int = 2
    #: student · rules · model+rules
    read_by: str = "student"
    notes: list[str] = Field(default_factory=list)


# ── Role Intelligence and the Knowledge Graph ────────────────────────────


class Node(BaseModel):
    concept_id: str
    name: str
    domain: str
    level: str
    area: str
    areas: list[str]
    #: core · stack · supporting · foundation
    tier: str
    weight: float
    because: str
    #: Longest prerequisite chain inside this goal: the difficulty layer.
    depth: int = 0
    prerequisites: list[str] = Field(default_factory=list)
    dependents: list[str] = Field(default_factory=list)
    related: list[str] = Field(default_factory=list)
    facets: list[str] = Field(default_factory=list)
    #: How many of the role's postings asked for it.
    asked_in: int = 0
    option: str | None = None
    #: Other active goals that need it too.
    shared_with: list[str] = Field(default_factory=list)


class Edge(BaseModel):
    src: str
    dst: str
    kind: str
    strength: float = 1.0


class GoalGraph(BaseModel):
    role_id: str
    stack: dict
    nodes: list[Node]
    edges: list[Edge]
    areas: dict[str, dict]
    ontology_version: str
    ontology_source: str
    hash: str
    postings: int = 0
    companies: list[str] = Field(default_factory=list)

    def node(self, concept_id: str) -> Node | None:
        return next((n for n in self.nodes if n.concept_id == concept_id), None)

    def ids(self) -> set[str]:
        return {n.concept_id for n in self.nodes}


# ── Candidate Profiling ──────────────────────────────────────────────────


class Evidence(BaseModel):
    concept_id: str
    #: M04's five states: not_tested · emerging · weak · adequate · strong
    state: str = "not_tested"
    mastery_p: float | None = None
    #: Provisional p for an `emerging` concept (one answer): shown, discounted.
    provisional_p: float | None = None
    #: 0..1, from M04's effective standard error. 0 = no measurement.
    confidence: float = 0.0
    n_direct: int = 0
    last_evidence_at: datetime | None = None
    stale: bool = False
    #: Unverified: what the resume says ("project", "skills list"…).
    claimed: list[str] = Field(default_factory=list)
    #: Practical: coding-profile solves, repository analysis.
    practice: list[str] = Field(default_factory=list)
    #: From this goal's interviews: answers that held up / fell short.
    held: int = 0
    missed: int = 0
    #: Problems solved on this topic, per platform: `{"codeforces": {"solved",
    #: "easy", "medium", "hard"}, "leetcode": {"solved"}}` — difficulty only
    #: where the platform gives it per topic (2026-11-19).
    solved: dict[str, dict[str, int]] = Field(default_factory=dict)
    #: theta, oldest and newest, when M04's trajectory has 3+ points.
    trend: float | None = None


class SourceStatus(BaseModel):
    module: str
    name: str
    ok: bool
    note: str = ""


class CandidateProfile(BaseModel):
    candidate_id: str
    evidence: dict[str, Evidence]
    sources: list[SourceStatus]
    #: Answers recorded in the last 28 days, per concept (alignment, time).
    recent_answers: dict[str, int] = Field(default_factory=dict)
    sessions: list[dict] = Field(default_factory=list)
    #: The student's analysed repositories and what each shows (M03), or None
    #: when M03 did not answer — not "no repositories" (2026-11-19).
    repos: list[dict] | None = None
    gathered_at: datetime | None = None


# ── Roadmap ──────────────────────────────────────────────────────────────


class RoadmapItem(BaseModel):
    concept_id: str
    name: str
    area: str
    tier: str
    #: demonstrated · in_progress · gap · claimed · studied · not_started
    status: str
    current: float | None
    target: float
    gap: float
    priority: float
    band: Literal["high", "medium", "low"]
    effort_hours: float
    confidence: float
    last_evaluated: datetime | None = None
    prerequisites: list[str] = Field(default_factory=list)
    #: Prerequisites inside the goal that are not in place yet.
    waiting_on: list[str] = Field(default_factory=list)
    shared_with: list[str] = Field(default_factory=list)
    milestone: int | None = None
    why: list[str] = Field(default_factory=list)
    reassess: bool = False
    #: The student marked it "Skip for now": last in the plan, and nothing waits for it.
    skipped: bool = False


class Milestone(BaseModel):
    index: int
    title: str
    areas: list[str]
    concepts: list[str]
    hours: float
    starts_week: int
    ends_week: int
    due: date | None = None
    done: int = 0


class Roadmap(BaseModel):
    items: list[RoadmapItem]
    milestones: list[Milestone]
    total_hours: float
    available_hours: float | None
    weeks_left: float | None
    #: on_track · tight · over · open (no deadline) · done
    feasibility: str
    feasibility_note: str
    generated_at: datetime


# ── Interviews ───────────────────────────────────────────────────────────


class BlueprintSegment(BaseModel):
    area: str
    title: str
    track: str
    kind: Literal["technical", "behavioural"]
    concept_ids: list[str]
    concepts_only: bool
    question_budget: int
    share: float
    rationale: str


class Blueprint(BaseModel):
    config_id: str
    series: str
    version: int
    name: str
    mode: str
    m06_mode: str
    minutes: int
    questions: int
    segments: list[BlueprintSegment]
    note: str = ""


# ── Monitoring ───────────────────────────────────────────────────────────


class Gap(BaseModel):
    concept_id: str
    name: str
    #: repeated_misses · weak · slipping
    kind: str
    detail: str
    root_causes: list[str] = Field(default_factory=list)
    since: datetime | None = None


class Readiness(BaseModel):
    score: float
    demonstrated: float
    in_progress: float
    claimed: float
    unassessed: float
    confidence: float
    prerequisites_in_place: float
    by_area: dict[str, dict]
    explanation: list[str]


# ── Change impact ────────────────────────────────────────────────────────


class Impact(BaseModel):
    kind: str
    headline: str
    introduced: list[dict] = Field(default_factory=list)
    removed: list[dict] = Field(default_factory=list)
    preserved: list[dict] = Field(default_factory=list)
    transferable: list[dict] = Field(default_factory=list)
    reweighted: list[dict] = Field(default_factory=list)
    evidence_kept: int = 0
    milestones_before: list[dict] = Field(default_factory=list)
    milestones_after: list[dict] = Field(default_factory=list)
    interview_before: dict = Field(default_factory=dict)
    interview_after: dict = Field(default_factory=dict)
    questions_before: dict = Field(default_factory=dict)
    questions_after: dict = Field(default_factory=dict)
    readiness_before: float | None = None
    readiness_after: float | None = None
    hours_before: float | None = None
    hours_after: float | None = None
    explanation: list[str] = Field(default_factory=list)
    significant: bool = True
