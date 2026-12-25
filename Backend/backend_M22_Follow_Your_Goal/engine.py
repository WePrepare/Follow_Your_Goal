"""The Goal Intelligence Engine: the agents, composed into workflows.

    create        understand → role → graph → profile → roadmap → interviews
                  → validate → commit
    change        understand → role → graph → profile → roadmap → interviews
                  → impact → validate → propose (or commit, if minor)
    approve       re-check the base version → commit the proposal
    sync          read finished goal interviews → profile → detect gaps
                  → re-plan → commit a roadmap revision when it moved

Everything a student sees is computed here from three things: the goal's
decisions (M22's tables), the concept graph (M04), and the evidence (M04,
M01, M03, M06). The roadmap shown is always recalculated from the current
evidence; the versions record what it was at each commit, so "what changed
and why" is a diff between two stored states, never a guess.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field, replace
from datetime import date

from ai_core.identity import Principal
from ai_core.timeutil import as_utc, utcnow
from fastapi import HTTPException
from sqlmodel import Session, col, select

from . import catalogue as catalogue_module
from . import config as settings
from . import ontology, problems
from .agents import impact as impact_agent
from .agents import interview as interview_agent
from .agents import knowledge_graph as kg_agent
from .agents import monitor, profiling
from .agents import plan as plan_agent
from .agents import roadmap as roadmap_agent
from .agents.role_intel import RoleProfile, profile_role
from .agents.understanding import understand
from .events import emit
from .models import (
    ChangeProposal,
    Goal,
    GoalEvent,
    GoalVersion,
    InterviewAttempt,
    InterviewConfig,
    PracticeDone,
    PracticeLog,
    ProjectEvidence,
    RoadmapMark,
    StudySchedule,
    WorkflowRun,
)
from .orchestrator import Refused, Step, Workflow, run
from .schemas import (
    LEVELS,
    CandidateProfile,
    Gap,
    GoalGraph,
    GoalRequest,
    GoalUnderstanding,
    Readiness,
    Roadmap,
)
from .upstreams import Reader, notify, q, resolve_labels
from .wording import count

PRIORITY_WEIGHT = {1: 3.0, 2: 2.0, 3: 1.0}
HELD = {"correct"}
PARTLY = {"partial"}
MISSED = {"incorrect", "unanswered", "vague", "unsupported", "contradiction"}

_profiles: dict[str, tuple[float, frozenset, dict, CandidateProfile]] = {}
_bank: dict[str, tuple[float, object]] = {}
BANK_TTL_S = 300.0


@dataclass
class Spec:
    role_id: str
    stack: dict
    target_level: str = "interview_ready"
    deadline: date | None = None
    hours_per_week: float = 6.0
    priority: int = 2
    interview_mix: dict = field(default_factory=dict)
    title: str = ""


@dataclass
class Analysis:
    spec: Spec
    role: RoleProfile
    graph: GoalGraph
    profile: CandidateProfile
    gaps: list[Gap]
    roadmap: Roadmap
    readiness: Readiness
    mix: dict


#: Statuses nothing marked stands behind.
NO_ANSWER = ("not_started", "claimed")


def _stack_key(stack: dict) -> tuple:
    return tuple(sorted((k, tuple(v) if isinstance(v, list) else v) for k, v in stack.items()))


class Engine:
    def __init__(self, db: Session, reader: Reader, who: Principal, *, today: date | None = None) -> None:
        self.db = db
        self.reader = reader
        self.who = who
        self.candidate = who.candidate_id or who.subject
        self.today = today or utcnow().date()
        #: The student's calendar day, for the timetable: at 01:00 in India
        #: it is still yesterday in UTC, and tonight's sessions would be
        #: drawn as past (2026-11-19). Never the server's own zone: that is UTC.
        self.local_today = today or utcnow().astimezone(settings.STUDENT_TZ).date()
        self.catalogue = catalogue_module.load()
        self.graph = ontology.load()

    # ── reads ────────────────────────────────────────────────────────────

    def goals(self, *, active_only: bool = False) -> list[Goal]:
        stmt = select(Goal).where(Goal.candidate_id == self.candidate)
        if active_only:
            stmt = stmt.where(Goal.status == "active")
        return list(self.db.exec(stmt.order_by(col(Goal.priority), col(Goal.created_at))).all())

    def goal(self, goal_id: uuid.UUID) -> Goal:
        goal = self.db.get(Goal, goal_id)
        if goal is None or goal.candidate_id != self.candidate:
            raise HTTPException(status_code=404, detail="That goal isn't one of yours.")
        return goal

    @staticmethod
    def spec_of(goal: Goal) -> Spec:
        return Spec(
            role_id=goal.role_id,
            stack=dict(goal.stack),
            target_level=goal.target_level,
            deadline=goal.deadline,
            hours_per_week=goal.hours_per_week,
            priority=goal.priority,
            interview_mix=dict(goal.interview_mix),
            title=goal.title,
        )

    def _open_marks(self, goal_id: uuid.UUID | None, profile: CandidateProfile) -> dict[str, str]:
        """The marks that still say something. "Studied" waits for a check: once an answer after it has been
        marked, that answer says where the student stands, and the mark no longer hides it."""
        if goal_id is None:
            return {}
        out = {}
        for r in self.db.exec(select(RoadmapMark).where(RoadmapMark.goal_id == goal_id)).all():
            e = profile.evidence.get(r.concept_id)
            checked = e is not None and e.last_evidence_at and as_utc(e.last_evidence_at) > as_utc(r.updated_at)
            if r.status == "studied" and checked and roadmap_agent.current_of(e) is not None:
                continue
            out[r.concept_id] = r.status
        return out

    def attempts(self, goal_id: uuid.UUID) -> list[InterviewAttempt]:
        return list(
            self.db.exec(
                select(InterviewAttempt)
                .where(InterviewAttempt.goal_id == goal_id)
                .order_by(col(InterviewAttempt.started_at))
            ).all()
        )

    def attempt_results(self, goal_id: uuid.UUID | None) -> dict[str, tuple[int, int]]:
        if goal_id is None:
            return {}
        out: dict[str, list[int]] = {}
        for a in self.attempts(goal_id):
            for cid, r in (a.result.get("concepts") or {}).items():
                acc = out.setdefault(cid, [0, 0])
                acc[0] += int(r.get("held", 0))
                acc[1] += int(r.get("missed", 0))
        return {k: (v[0], v[1]) for k, v in out.items()}

    # ── bank (M05) ───────────────────────────────────────────────────────

    def _cached(self, key: str, fetch):  # noqa: ANN001
        hit = _bank.get(key)
        if hit and time.monotonic() - hit[0] < BANK_TTL_S:
            return hit[1]
        value = fetch()
        if value is not None:
            _bank[key] = (time.monotonic(), value)
        return value

    def bank_tracks(self) -> dict[str, set[str]] | None:
        body = self._cached("tracks", lambda: self.reader.get("M05", "/v1/bank/tracks", None))
        if not isinstance(body, dict):
            return None
        return {str(t["round_type"]): set(t.get("concept_ids") or []) for t in body.get("tracks") or []}

    def bank_coverage(self) -> dict[str, dict]:
        body = self._cached("coverage", lambda: self.reader.get("M05", "/v1/bank/coverage", None))
        return (body or {}).get("concepts") or {} if isinstance(body, dict) else {}

    def question_summary(self, graph: GoalGraph) -> dict:
        coverage = self.bank_coverage()
        if not coverage:
            return {"available": False}
        ids = [n.concept_id for n in graph.nodes if n.tier != "foundation"]
        counts = {cid: int((coverage.get(cid) or {}).get("total", 0)) for cid in ids}
        by_area: dict[str, int] = {}
        for n in graph.nodes:
            if n.tier != "foundation":
                by_area[n.area] = by_area.get(n.area, 0) + counts.get(n.concept_id, 0)
        thin = sorted((c for c, k in counts.items() if k < 3), key=lambda c: counts[c])
        return {
            "available": True,
            "total": sum(counts.values()),
            "concepts_covered": sum(1 for k in counts.values() if k > 0),
            "concepts": len(ids),
            "by_area": by_area,
            "thin": [{"concept_id": c, "name": self.graph.name(c), "questions": counts[c]} for c in thin[:12]],
        }

    # ── the pipeline ─────────────────────────────────────────────────────

    def _profile(self, ids: set[str], results: dict[str, tuple[int, int]], *, fresh: bool = False) -> CandidateProfile:
        key = self.candidate
        hit = _profiles.get(key)
        if hit and not fresh and time.monotonic() - hit[0] < profiling_ttl() and ids <= hit[1] and hit[2] == results:
            return hit[3]
        wanted = set(ids) | (set(hit[1]) if hit else set())
        profile = profiling.gather(self.reader, self.who, wanted, attempt_results=results)
        _profiles[key] = (time.monotonic(), frozenset(wanted), dict(results), profile)
        return profile

    def _other_graphs(self, except_goal: uuid.UUID | None) -> dict[str, tuple[str, GoalGraph]]:
        out = {}
        for g in self.goals(active_only=True):
            if g.id == except_goal:
                continue
            role = profile_role(self.catalogue, g.role_id, g.stack)
            out[str(g.id)] = (g.title, kg_agent.build(self.catalogue, self.graph, role))
        return out

    def analyse(self, spec: Spec, *, goal_id: uuid.UUID | None = None, fresh: bool = False) -> Analysis:
        role = profile_role(self.catalogue, spec.role_id, spec.stack)
        others = self._other_graphs(goal_id)
        this_key = str(goal_id or "new")
        first = kg_agent.build(self.catalogue, self.graph, role)
        graphs = {this_key: first, **{k: v[1] for k, v in others.items()}}
        titles = {this_key: spec.title or role.name, **{k: v[0] for k, v in others.items()}}
        shared = kg_agent.shared_map(graphs, titles)[this_key]
        graph = kg_agent.build(self.catalogue, self.graph, role, shared=shared) if shared else first
        all_ids = graph.ids().union(*(g.ids() for _, g in others.values())) if others else graph.ids()
        profile = self._profile(all_ids, self.attempt_results(goal_id), fresh=fresh)
        marks = self._open_marks(goal_id, profile)
        first_pass = roadmap_agent.plan(
            graph,
            profile,
            level=spec.target_level,
            deadline=spec.deadline,
            hours_per_week=spec.hours_per_week,
            marks=marks,
            today=self.today,
        )
        statuses = {i.concept_id: i.status for i in first_pass.items}
        gaps = monitor.detect_gaps(graph, profile, statuses)
        roadmap = roadmap_agent.plan(
            graph,
            profile,
            level=spec.target_level,
            deadline=spec.deadline,
            hours_per_week=spec.hours_per_week,
            marks=marks,
            gaps={g.concept_id: f"Gap: {g.detail}" for g in gaps},
            today=self.today,
        )
        readiness = monitor.readiness(graph, profile, roadmap)
        mix = interview_agent.default_mix(self.catalogue, spec.role_id, spec.interview_mix or None)
        return Analysis(
            spec=spec, role=role, graph=graph, profile=profile, gaps=gaps, roadmap=roadmap, readiness=readiness, mix=mix
        )

    # ── validation ───────────────────────────────────────────────────────

    def validate(self, a: Analysis) -> dict:
        problems: list[str] = []
        if not a.graph.nodes:
            problems.append("The goal's graph came out empty.")
        unknown = [n.concept_id for n in a.graph.nodes if n.concept_id not in self.graph]
        if unknown:
            verb = "is" if len(unknown) == 1 else "are"
            problems.append(f"{count(len(unknown), 'competency', 'competencies')} {verb} not in the skill graph.")
        if sum(a.mix.values()) != 100:
            problems.append("The interview mix does not add up to 100%.")
        planned = {c for m in a.roadmap.milestones for c in m.concepts}
        open_ids = {i.concept_id for i in a.roadmap.items if i.status != "demonstrated"}
        if open_ids - planned:
            problems.append("Some open competencies are missing from the milestones.")
        position = {c: i for i, c in enumerate(c for m in a.roadmap.milestones for c in m.concepts)}
        aside = {i.concept_id for i in a.roadmap.items if i.skipped}
        for item in a.roadmap.items:
            for p in item.prerequisites:
                if p in aside:  # set aside by the student: nothing waits for it
                    continue
                if p in position and item.concept_id in position and position[p] > position[item.concept_id]:
                    problems.append(f"{item.name} is planned before {self.graph.name(p)}, which it needs.")
        if a.spec.deadline and a.spec.deadline <= self.today:
            problems.append("The deadline has already passed.")
        if problems:
            raise Refused(" ".join(problems[:3]))
        return {"checks": 6, "nodes": len(a.graph.nodes), "milestones": len(a.roadmap.milestones)}

    # ── versions ─────────────────────────────────────────────────────────

    def _snapshot_roadmap(self, roadmap: Roadmap, readiness: Readiness) -> dict:
        return {
            "items": [
                {
                    "concept_id": i.concept_id,
                    "name": i.name,
                    "area": i.area,
                    "status": i.status,
                    "priority": i.priority,
                    "band": i.band,
                    "effort_hours": i.effort_hours,
                    "milestone": i.milestone,
                    "current": i.current,
                    "target": i.target,
                }
                for i in roadmap.items
            ],
            "milestones": [m.model_dump(mode="json") for m in roadmap.milestones],
            "total_hours": roadmap.total_hours,
            "feasibility": roadmap.feasibility,
            "readiness": readiness.score,
        }

    def commit(
        self,
        goal: Goal,
        a: Analysis,
        *,
        kind: str,
        reason: str,
        summary: dict | None = None,
        proposal_id: uuid.UUID | None = None,
        parts: set[str] | None = None,
    ) -> GoalVersion:
        previous = self.latest_version(goal.id)
        counters = (
            dict(previous.counters) if previous else {"goal": 0, "stack": 0, "graph": 0, "roadmap": 0, "interview": 0}
        )
        parts = set(parts or ())
        if previous is None:
            parts |= {"goal", "stack", "graph", "roadmap", "interview"}
        else:
            if previous.graph_hash != a.graph.hash:
                parts.add("graph")
            if _stack_key(previous.stack) != _stack_key(a.spec.stack):
                parts.add("stack")
            if previous.interview_mix != a.mix:
                parts.add("interview")
            parts.add("roadmap")
        for p in parts:
            counters[p] = counters.get(p, 0) + 1
        number = (previous.number + 1) if previous else 1
        version = GoalVersion(
            goal_id=goal.id,
            number=number,
            counters=counters,
            role_id=a.spec.role_id,
            stack=a.spec.stack,
            target_level=a.spec.target_level,
            deadline=a.spec.deadline,
            hours_per_week=a.spec.hours_per_week,
            priority=a.spec.priority,
            catalogue_version=self.catalogue.version,
            ontology_version=self.graph.version,
            graph_hash=a.graph.hash,
            graph={area: info["concepts"] for area, info in a.graph.areas.items()},
            roadmap=self._snapshot_roadmap(a.roadmap, a.readiness),
            interview_mix=a.mix,
            change_kind=kind,
            reason=reason,
            summary=summary or {},
            proposal_id=proposal_id,
        )
        goal.role_id, goal.stack = a.spec.role_id, a.spec.stack
        goal.target_level, goal.deadline = a.spec.target_level, a.spec.deadline
        goal.hours_per_week, goal.priority = a.spec.hours_per_week, a.spec.priority
        goal.interview_mix = a.spec.interview_mix
        goal.title = a.spec.title or goal.title
        goal.version, goal.counters, goal.updated_at = number, counters, utcnow()
        self.db.add(version)
        self.db.add(goal)
        self.db.commit()
        self.db.refresh(version)
        if "interview" in parts or "stack" in parts or previous is None:
            self._sync_default_config(goal, a, counters, reason)
        return version

    def latest_version(self, goal_id: uuid.UUID) -> GoalVersion | None:
        return self.db.exec(
            select(GoalVersion).where(GoalVersion.goal_id == goal_id).order_by(col(GoalVersion.number).desc())
        ).first()

    def versions(self, goal_id: uuid.UUID) -> list[GoalVersion]:
        return list(
            self.db.exec(
                select(GoalVersion).where(GoalVersion.goal_id == goal_id).order_by(col(GoalVersion.number).desc())
            ).all()
        )

    # ── interview configurations ─────────────────────────────────────────

    def configs(self, goal_id: uuid.UUID, *, current_only: bool = True) -> list[InterviewConfig]:
        stmt = select(InterviewConfig).where(InterviewConfig.goal_id == goal_id)
        if current_only:
            stmt = stmt.where(InterviewConfig.current == True)  # noqa: E712
        return list(self.db.exec(stmt.order_by(col(InterviewConfig.created_at))).all())

    def _sync_default_config(self, goal: Goal, a: Analysis, counters: dict, reason: str) -> None:
        default = next((c for c in self.configs(goal.id) if c.is_default), None)
        if default and default.mix == a.mix and default.stack_version == counters.get("stack", 1):
            return
        # Named after the role until the student names it: a changed role renames it, their own name stays.
        ours = {f"{r.name} interview" for r in self.catalogue.roles.values()}
        self.new_config_version(
            goal,
            default,
            name=default.name if default and default.name not in ours else f"{a.role.name} interview",
            mode="role",
            mix=a.mix,
            difficulty=default.difficulty if default else "standard",
            minutes=default.minutes if default else 30,
            focus={},
            is_default=True,
            note=reason if default else "The role's own mix.",
            stack_version=counters.get("stack", 1),
        )

    def new_config_version(
        self,
        goal: Goal,
        previous: InterviewConfig | None,
        *,
        name: str,
        mode: str,
        mix: dict,
        difficulty: str,
        minutes: int,
        focus: dict,
        is_default: bool,
        note: str,
        stack_version: int | None = None,
    ) -> InterviewConfig:
        if mode not in interview_agent.MODES:
            raise HTTPException(status_code=422, detail=f"Unknown interview mode {mode!r}.")
        if difficulty not in interview_agent.DIFFICULTY_TO_M06:
            raise HTTPException(status_code=422, detail="Difficulty is easier, standard or harder.")
        try:
            clean = interview_agent.validate_mix(self.catalogue, mix)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if previous is not None:
            previous.current = False
            self.db.add(previous)
        config = InterviewConfig(
            series=previous.series if previous else uuid.uuid4(),
            goal_id=goal.id,
            version=(previous.version + 1) if previous else 1,
            name=name[:80],
            mode=mode,
            mix=clean,
            difficulty=difficulty,
            minutes=max(10, min(90, int(minutes))),
            focus=focus,
            is_default=is_default,
            stack_version=stack_version or goal.counters.get("stack", 1),
            note=note[:240],
        )
        self.db.add(config)
        self.db.commit()
        self.db.refresh(config)
        emit(
            self.db,
            "INTERVIEW_CONFIG_CHANGED",
            self.candidate,
            goal.id,
            {
                "config_id": str(config.id),
                "series": str(config.series),
                "version": config.version,
                "mix": clean,
                "mode": mode,
            },
        )
        return config

    def blueprint(self, config: InterviewConfig, a: Analysis):  # noqa: ANN201
        attempts = self.db.exec(select(InterviewAttempt).where(InterviewAttempt.series == config.series)).all()
        return interview_agent.blueprint(
            self.catalogue,
            config=config.model_dump(mode="json"),
            graph=a.graph,
            roadmap=a.roadmap,
            tracks=self.bank_tracks(),
            attempt_index=len(attempts),
            gaps={g.concept_id: g.detail for g in a.gaps if not self._skipped(a, g.concept_id)},
        )

    @staticmethod
    def _skipped(a: Analysis, concept_id: str) -> bool:
        return any(i.concept_id == concept_id and i.skipped for i in a.roadmap.items)

    # ── workflows ────────────────────────────────────────────────────────

    def create(self, request: GoalRequest, *, profile_role_text: str | None = None) -> dict:
        ctx: dict = {"request": request}
        steps = [
            Step(
                "understand",
                "Goal Understanding",
                lambda c: understand(self.catalogue, c["request"], today=self.today, profile_role=profile_role_text),
                summarise=lambda u: f"{u.role_id} ({u.read_by})",
            ),
            Step(
                "analysis",
                "Role Intelligence + Knowledge Graph + Candidate Profiling + Roadmap Planning",
                lambda c: self._analysis_from(c["understand"]),
                needs=("understand",),
                summarise=lambda a: (
                    f"{count(len(a.graph.nodes), 'competency', 'competencies')}, "
                    f"{count(len(a.roadmap.milestones), 'milestone')}, "
                    f"readiness {a.readiness.score:.0f}%"
                ),
            ),
            Step(
                "duplicate_check",
                "Goal Understanding",
                lambda c: self._refuse_duplicate(c["analysis"].spec.role_id),
                needs=("analysis",),
            ),
            Step(
                "validate",
                "Validation",
                lambda c: self.validate(c["analysis"]),
                needs=("analysis",),
                summarise=lambda v: f"{v['checks']} checks passed",
            ),
            Step(
                "commit",
                "Commit",
                self._commit_new,
                needs=("validate", "duplicate_check"),
                summarise=lambda g: f"goal {g.id} v1",
            ),
        ]
        result = run(self.db, Workflow("create_goal", steps), ctx, candidate_id=self.candidate)
        if result.status == "refused":
            raise HTTPException(status_code=422, detail=result.error)
        goal: Goal = ctx["commit"]
        return {
            "goal_id": str(goal.id),
            "workflow": result.run_id,
            "understanding": ctx["understand"].model_dump(mode="json"),
        }

    def _analysis_from(self, u: GoalUnderstanding) -> Analysis:
        role = self.catalogue.role(u.role_id)  # type: ignore[arg-type]
        title = role.name
        spec = Spec(
            role_id=role.id,
            stack=u.stack,
            target_level=u.target_level,
            deadline=u.deadline,
            hours_per_week=u.hours_per_week,
            priority=u.priority,
            title=title,
        )
        return self.analyse(spec)

    def _refuse_duplicate(self, role_id: str, *, besides: Goal | None = None) -> None:
        """One active goal per role: when a goal is set, when one changes role, and when a paused one resumes."""
        for g in self.goals(active_only=True):
            if g.role_id == role_id and (besides is None or g.id != besides.id):
                raise Refused(f"You already have an active goal for {g.title}. Change its stack instead.")

    def _check_change(self, goal: Goal, kind: str, a: Analysis) -> dict:
        if kind == "role" and goal.status == "active":
            self._refuse_duplicate(a.spec.role_id, besides=goal)
        return self.validate(a)

    def _commit_new(self, ctx: dict) -> Goal:
        a: Analysis = ctx["analysis"]
        goal = Goal(
            candidate_id=self.candidate,
            role_id=a.spec.role_id,
            title=a.spec.title,
            priority=a.spec.priority,
            target_level=a.spec.target_level,
            deadline=a.spec.deadline,
            hours_per_week=a.spec.hours_per_week,
            stack=a.spec.stack,
        )
        self.db.add(goal)
        self.db.commit()
        self.db.refresh(goal)
        ctx["goal_id"] = goal.id
        self.commit(
            goal,
            a,
            kind="created",
            reason="Goal set",
            summary={
                "competencies": len(a.graph.nodes),
                "readiness": a.readiness.score,
                "notes": ctx["understand"].notes,
            },
        )
        emit(
            self.db,
            "GOAL_CREATED",
            self.candidate,
            goal.id,
            {"role_id": goal.role_id, "stack": goal.stack, "target_level": goal.target_level},
        )
        return goal

    def propose(self, goal: Goal, kind: str, change: dict) -> ChangeProposal:
        """Work out a change's impact. Role and stack changes wait for the
        student's approval; a minor change (target, dates) is applied at once."""
        before = self.analyse(self.spec_of(goal), goal_id=goal.id)
        spec = self._changed_spec(goal, kind, change)
        ctx: dict = {"goal_id": goal.id}
        steps = [
            Step(
                "analysis",
                "Role Intelligence + Knowledge Graph + Candidate Profiling + Roadmap Planning",
                lambda c: self.analyse(spec, goal_id=goal.id),
                summarise=lambda a: (
                    f"{count(len(a.graph.nodes), 'competency', 'competencies')}, readiness {a.readiness.score:.0f}%"
                ),
            ),
            Step(
                "impact",
                "Goal Change Impact",
                lambda c: self._impact(kind, goal, before, c["analysis"]),
                needs=("analysis",),
                summarise=lambda i: i.headline,
            ),
            Step(
                "validate",
                "Validation",
                lambda c: self._check_change(goal, kind, c["analysis"]),
                needs=("analysis",),
                summarise=lambda v: f"{v['checks']} checks passed",
            ),
            Step(
                "propose",
                "Commit",
                lambda c: self._record_proposal(goal, kind, change, c["impact"], c),
                needs=("impact", "validate"),
                summarise=lambda p: f"proposal {p.status}",
            ),
        ]
        result = run(self.db, Workflow(f"change_{kind}", steps), ctx, candidate_id=self.candidate, goal_id=goal.id)
        if result.status == "refused":
            raise HTTPException(status_code=422, detail=result.error)
        proposal: ChangeProposal = ctx["propose"]
        if not proposal.significant:
            self.approve(goal, proposal, by="auto")
        return proposal

    def _changed_spec(self, goal: Goal, kind: str, change: dict) -> Spec:
        spec = self.spec_of(goal)
        try:
            if kind == "role":
                role = self.catalogue.role(str(change.get("role_id")))
                keep = {k: v for k, v in spec.stack.items() if k in self.catalogue.role_slots(role)}
                stack = catalogue_module.resolve_stack(self.catalogue, role, {**keep, **(change.get("stack") or {})})
                return replace(spec, role_id=role.id, stack=stack, interview_mix={}, title=role.name)
            if kind == "stack":
                role = self.catalogue.role(spec.role_id)
                stack = catalogue_module.resolve_stack(
                    self.catalogue, role, {**spec.stack, **(change.get("stack") or {})}
                )
                return replace(spec, stack=stack)
            if kind == "target":
                level = str(change.get("target_level") or spec.target_level)
                if level not in LEVELS:
                    raise HTTPException(status_code=422, detail="Unknown target level.")
                deadline = change["deadline"] if "deadline" in change else spec.deadline
                if isinstance(deadline, str):
                    deadline = date.fromisoformat(deadline) if deadline else None
                hours = float(change.get("hours_per_week") or spec.hours_per_week)
                return replace(spec, target_level=level, deadline=deadline, hours_per_week=hours)
        except catalogue_module.CatalogueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        raise HTTPException(status_code=422, detail="A change is a role, a stack or a target.")

    def _label(self, kind: str, spec: Spec, *, other: Spec | None = None) -> str:
        if kind == "role":
            return self.catalogue.role(spec.role_id).name
        if kind == "stack":
            # Only what differs: "React → Angular", not both whole stacks.
            mine = catalogue_module.stack_options(self.catalogue, spec.stack)
            theirs = {o.id for _, o in catalogue_module.stack_options(self.catalogue, other.stack)} if other else set()
            changed = [o.name for _, o in mine if o.id not in theirs]
            if other is not None and not changed:
                return "none"
            return (
                " · ".join(changed)
                if other is not None
                else (catalogue_module.stack_label(self.catalogue, spec.stack) or "no stack")
            )
        when = f", by {spec.deadline.isoformat()}" if spec.deadline else ""
        return f"{LEVELS[spec.target_level]['label']}{when}, {spec.hours_per_week:g} h/week"

    def _impact(self, kind: str, goal: Goal, before: Analysis, after: Analysis):  # noqa: ANN202
        return impact_agent.compare(
            kind,
            before=before.graph,
            after=after.graph,
            profile=after.profile,
            roadmap_before=before.roadmap,
            roadmap_after=after.roadmap,
            readiness_before=before.readiness,
            readiness_after=after.readiness,
            mix_before=before.mix,
            mix_after=after.mix,
            questions_before=self.question_summary(before.graph),
            questions_after=self.question_summary(after.graph),
            label_before=self._label(kind, before.spec, other=after.spec),
            label_after=self._label(kind, after.spec, other=before.spec),
        )

    def _record_proposal(self, goal: Goal, kind: str, change: dict, impact, ctx: dict) -> ChangeProposal:  # noqa: ANN001
        for old in self.db.exec(
            select(ChangeProposal).where(ChangeProposal.goal_id == goal.id, ChangeProposal.status == "pending")
        ).all():
            old.status = "superseded"
            self.db.add(old)
        significant = kind in ("role", "stack") or impact.significant
        proposal = ChangeProposal(
            goal_id=goal.id,
            candidate_id=self.candidate,
            kind=kind,
            request={k: (v.isoformat() if isinstance(v, date) else v) for k, v in change.items()},
            impact=impact.model_dump(mode="json"),
            base_version=goal.version,
            significant=significant,
        )
        self.db.add(proposal)
        self.db.commit()
        self.db.refresh(proposal)
        emit(
            self.db,
            "CHANGE_PROPOSED",
            self.candidate,
            goal.id,
            {"proposal_id": str(proposal.id), "kind": kind, "headline": impact.headline, "significant": significant},
        )
        if significant:
            ctx["_awaiting_approval"] = True
        return proposal

    def approve(self, goal: Goal, proposal: ChangeProposal, *, by: str) -> GoalVersion:
        if proposal.status != "pending":
            raise HTTPException(status_code=409, detail=f"This change is already {proposal.status}.")
        if proposal.base_version != goal.version:
            proposal.status = "superseded"
            self.db.add(proposal)
            self.db.commit()
            raise HTTPException(status_code=409, detail="The goal changed since this was worked out. Look again.")
        spec = self._changed_spec(goal, proposal.kind, proposal.request)
        a = self.analyse(spec, goal_id=goal.id)
        try:
            self._check_change(goal, proposal.kind, a)
        except Refused as exc:  # what was fine when it was proposed may not be now: the deadline has passed since
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        proposal.status, proposal.decided_at, proposal.decided_by = "approved", utcnow(), by
        self.db.add(proposal)
        impact = proposal.impact
        version = self.commit(
            goal,
            a,
            kind=proposal.kind,
            reason=impact.get("headline", ""),
            summary={
                k: impact.get(k)
                for k in (
                    "introduced",
                    "removed",
                    "preserved",
                    "transferable",
                    "explanation",
                    "readiness_before",
                    "readiness_after",
                    "hours_before",
                    "hours_after",
                )
            },
            proposal_id=proposal.id,
            parts={"goal"} if proposal.kind in ("role", "target") else {"stack"},
        )
        event = {"role": "ROLE_CHANGED", "stack": "STACK_CHANGED", "target": "TARGET_CHANGED"}[proposal.kind]
        emit(self.db, "CHANGE_APPROVED", self.candidate, goal.id, {"proposal_id": str(proposal.id), "by": by})
        emit(
            self.db,
            event,
            self.candidate,
            goal.id,
            {
                "version": version.number,
                "headline": impact.get("headline"),
                "introduced": len(impact.get("introduced") or []),
                "removed": len(impact.get("removed") or []),
            },
        )
        emit(
            self.db,
            "ROADMAP_REVISED",
            self.candidate,
            goal.id,
            {
                "version": version.number,
                "what": impact.get("headline"),
                "why": "You changed the goal.",
                "how": (impact.get("explanation") or [""])[-1],
            },
        )
        return version

    def reject(self, goal: Goal, proposal: ChangeProposal) -> None:
        if proposal.status != "pending":
            raise HTTPException(status_code=409, detail=f"This change is already {proposal.status}.")
        proposal.status, proposal.decided_at, proposal.decided_by = "rejected", utcnow(), self.candidate
        self.db.add(proposal)
        self.db.commit()
        emit(self.db, "CHANGE_REJECTED", self.candidate, goal.id, {"proposal_id": str(proposal.id)})

    def update(self, goal: Goal, patch: dict) -> Goal:
        """Priority, title, status and the interview mix: decisions that do not
        change what the goal IS, recorded as a goal version all the same."""
        status = patch.get("status")
        if status and status != goal.status:
            if status not in ("active", "paused", "achieved", "archived"):
                raise HTTPException(status_code=422, detail="Unknown status.")
            if status == "active":
                try:
                    self._refuse_duplicate(goal.role_id, besides=goal)
                except Refused as exc:
                    raise HTTPException(status_code=422, detail=str(exc)) from exc
            goal.status = status
            emit(self.db, "GOAL_STATUS_CHANGED", self.candidate, goal.id, {"status": status})
        spec = self.spec_of(goal)
        if "priority" in patch and patch["priority"] in (1, 2, 3):
            spec.priority = int(patch["priority"])
        if patch.get("title"):
            spec.title = str(patch["title"])[:80]
        if "interview_mix" in patch:
            try:
                spec.interview_mix = (
                    interview_agent.validate_mix(self.catalogue, patch["interview_mix"] or {})
                    if patch["interview_mix"]
                    else {}
                )
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
        a = self.analyse(spec, goal_id=goal.id)
        self.commit(goal, a, kind="settings", reason="Settings changed", parts={"goal"})
        emit(self.db, "GOAL_UPDATED", self.candidate, goal.id, {k: patch[k] for k in patch if k != "interview_mix"})
        return goal

    # ── sync: assessments in, adaptation out ─────────────────────────────

    def record_attempt(self, goal: Goal, config: InterviewConfig, session_id: str) -> InterviewAttempt:
        existing = self.db.exec(select(InterviewAttempt).where(InterviewAttempt.session_id == session_id)).first()
        if existing:
            return existing
        attempt = InterviewAttempt(
            goal_id=goal.id,
            candidate_id=self.candidate,
            config_id=config.id,
            series=config.series,
            config_version=config.version,
            session_id=session_id,
        )
        self.db.add(attempt)
        self.db.commit()
        self.db.refresh(attempt)
        return attempt

    def _score_attempt(self, attempt: InterviewAttempt, graph: GoalGraph) -> bool:
        """Read the attempt's M06 report into per-area and per-concept counts.
        True when it newly became scored.

        Counted from each question's `status` — the interview's own judgement,
        which M06 fixes the moment the session ends. M13's queued scoring is
        not waited for: M22 never reads its numbers, and a day M13 runs out of
        model quota must not leave every goal interview uncounted.

        A session that was left (`aborted` — the student closed the tab, or
        started another before this one began) counts what was answered; one
        with no answer at all is `abandoned` and moves nothing."""
        report = self.reader.get("M06", f"/v1/interviews/{q(attempt.session_id)}/report", self.who)
        if not isinstance(report, dict) or report.get("status") not in ("ended", "aborted"):
            return False
        areas: dict[str, dict] = {}
        concepts: dict[str, dict] = {}
        for question in report.get("questions") or []:
            status = question.get("status")
            cid = question.get("concept_id")
            node = graph.node(cid) if cid else None
            if node is None or status is None:
                continue
            bucket = (
                "held" if status in HELD else "partly" if status in PARTLY else "missed" if status in MISSED else None
            )
            if bucket is None:
                continue
            for target, key in ((areas, node.area), (concepts, cid)):
                row = target.setdefault(key, {"asked": 0, "held": 0, "partly": 0, "missed": 0})
                row["asked"] += 1
                row[bucket] += 1
        answered = sum(r["asked"] for r in areas.values())
        left = report.get("status") == "aborted"
        status = "abandoned" if left and not answered else "scored"
        newly = attempt.status != status and status == "scored"
        attempt.result = {
            "areas": areas,
            "concepts": concepts,
            "minutes_used": report.get("minutes_used"),
            "ended_early": left,
            "end_reason": report.get("end_reason"),
        }
        attempt.status = status
        if newly:
            attempt.scored_at = utcnow()
        self.db.add(attempt)
        self.db.commit()
        return newly

    def _adopt_sessions(self, goal: Goal) -> int:
        """Record goal interviews M22 was not told about.

        The goal page records an attempt right after M06 creates the session;
        a session started any other way, or one whose record was lost to a
        failed second call, would otherwise never count. M06 lists each
        session's `goal_config_id`, so the list is the source of truth."""
        configs = {str(c.id): c for c in self.configs(goal.id, current_only=False)}
        if not configs:
            return 0
        sessions = self.reader.get("M06", f"/v1/interviews/by-candidate/{q(self.candidate)}?limit=30", self.who)
        if not isinstance(sessions, list):
            return 0
        known = {a.session_id for a in self.attempts(goal.id)}
        adopted = 0
        for s in sessions:
            config = configs.get(str((s or {}).get("goal_config_id") or ""))
            if config is None or str(s.get("id")) in known or s.get("status") == "planned":
                continue
            self.record_attempt(goal, config, str(s["id"]))
            adopted += 1
        return adopted

    def sync(self, goal: Goal, *, force: bool = False) -> dict:
        if (
            not force
            and goal.last_synced_at
            and (utcnow() - as_utc(goal.last_synced_at)).total_seconds() < sync_every()
        ):
            return {"synced": False}
        spec = self.spec_of(goal)
        graph = kg_agent.build(self.catalogue, self.graph, profile_role(self.catalogue, spec.role_id, spec.stack))
        self._adopt_sessions(goal)
        scored = [a for a in self.attempts(goal.id) if a.status == "started" and self._score_attempt(a, graph)]
        for a in scored:
            emit(
                self.db,
                "ASSESSMENT_COMPLETED",
                self.candidate,
                goal.id,
                {"session_id": a.session_id, "config_version": a.config_version, "areas": a.result.get("areas")},
                dispatch=False,
            )
        analysis = self.analyse(spec, goal_id=goal.id, fresh=bool(scored) or force)
        if not _readable(analysis.profile, "M04"):
            # The skill graph did not answer: "nothing measured" is then not a finding. Compared with what is on
            # file it would close every gap and re-plan, then find them all again a minute later.
            goal.last_synced_at = utcnow()
            self.db.add(goal)
            self.db.commit()
            return {"synced": False, "scored": len(scored), "gaps": sorted((goal.sync_state or {}).get("gaps") or [])}
        state = dict(goal.sync_state or {})
        known_gaps = set(state.get("gaps") or [])
        now_gaps = {g.concept_id: g for g in analysis.gaps}
        for cid in now_gaps.keys() - known_gaps:
            g = now_gaps[cid]
            emit(
                self.db,
                "COMPETENCY_GAP_DETECTED",
                self.candidate,
                goal.id,
                {"concept_id": cid, "name": g.name, "kind": g.kind, "detail": g.detail, "root_causes": g.root_causes},
            )
        # A gap in a topic a change took out of the goal has left with it; only one still asked for was closed.
        for cid in (known_gaps - now_gaps.keys()) & analysis.graph.ids():
            emit(self.db, "GAP_CLOSED", self.candidate, goal.id, {"concept_id": cid, "name": self.graph.name(cid)})
        revision = self._revise_if_moved(goal, analysis)
        state["gaps"] = sorted(now_gaps)
        goal.sync_state, goal.last_synced_at = state, utcnow()
        self.db.add(goal)
        self.db.commit()
        return {"synced": True, "scored": len(scored), "gaps": sorted(now_gaps), "revision": revision}

    def _revise_if_moved(self, goal: Goal, a: Analysis) -> int | None:
        previous = self.latest_version(goal.id)
        if previous is None:
            return None
        before = {i["concept_id"]: i for i in previous.roadmap.get("items") or []}
        claims_read = _readable(a.profile, "M01") and _readable(a.profile, "M03")
        moved = []
        for item in a.roadmap.items:
            old = before.get(item.concept_id)
            if old and old["status"] == "claimed" and item.status == "not_started" and not claims_read:
                continue  # the resume or the coding profiles did not answer: the claim is still theirs
            if item.status == "studied" or (old and old["status"] == "studied" and item.status in NO_ANSWER):
                continue  # the student's own mark, put on or taken off: it moves the plan, but it is not evidence
            if old and old["status"] != item.status:
                moved.append(
                    {"concept_id": item.concept_id, "name": item.name, "from": old["status"], "to": item.status}
                )
        # Only EVIDENCE re-plans: a status that moved. Priorities shift for
        # other reasons too (a second goal sharing a concept), and those are
        # shown live, never committed as if the plan had been revised.
        if not moved:
            return None
        top_before = {c for c, i in before.items() if i.get("band") == "high"}
        raised = sorted({i.concept_id for i in a.roadmap.items if i.band == "high"} - top_before)
        why = []
        if moved:
            why.append(f"{count(len(moved), 'competency', 'competencies')} changed status from new evidence")
        if any(m["to"] == "gap" for m in moved):
            why.append("gaps were found, so they and what they build on move up")
        how = (
            f"Readiness {previous.roadmap.get('readiness', 0):.0f}% → {a.readiness.score:.0f}%; "
            f"{len(raised)} items newly high priority."
        )
        version = self.commit(
            goal,
            a,
            kind="adaptation",
            reason="Re-planned from new evidence",
            summary={
                "moved": moved,
                "raised": [{"concept_id": c, "name": self.graph.name(c)} for c in raised],
                "why": why,
                "how": how,
            },
            parts={"roadmap"},
        )
        emit(
            self.db,
            "ROADMAP_REVISED",
            self.candidate,
            goal.id,
            {
                "version": version.number,
                "what": f"{len(moved)} status changes, {len(raised)} new priorities",
                "why": "; ".join(why),
                "how": how,
                "moved": moved[:10],
            },
        )
        return version.number

    # ── what the screens show ────────────────────────────────────────────

    def dashboard(self, goal: Goal) -> dict:
        self.sync(goal)
        a = self.analyse(self.spec_of(goal), goal_id=goal.id)
        attempts = self.attempts(goal.id)
        configs = self.configs(goal.id)
        version = self.latest_version(goal.id)
        return {
            "goal": goal_out(goal, self.catalogue),
            "readiness": a.readiness.model_dump(mode="json"),
            "strongest": monitor.strongest(a.graph, a.roadmap),
            "weakest": monitor.weakest(a.graph, a.roadmap),
            "gaps": [g.model_dump(mode="json") for g in a.gaps],
            "pending_prerequisites": monitor.pending_prerequisites(a.roadmap),
            "milestones": [m.model_dump(mode="json") for m in a.roadmap.milestones[:6]],
            "milestone_progress": _milestone_progress(a.roadmap),
            "feasibility": {
                "status": a.roadmap.feasibility,
                "note": a.roadmap.feasibility_note,
                "total_hours": a.roadmap.total_hours,
                "available_hours": a.roadmap.available_hours,
            },
            "alignment": monitor.alignment(a.graph, a.profile),
            "time": monitor.time_invested(a.profile, {x.session_id for x in attempts}, a.graph),
            "next_action": monitor.next_action(a.graph, a.roadmap, a.gaps, len(attempts), str(goal.id)),
            "trends": _trends(attempts, configs, a.graph),
            "sources": [s.model_dump(mode="json") for s in a.profile.sources],
            "questions": self.question_summary(a.graph),
            "graph_summary": {
                "nodes": len(a.graph.nodes),
                "areas": a.graph.areas,
                "shared": sum(1 for n in a.graph.nodes if n.shared_with),
                "postings": a.graph.postings,
                "companies": a.graph.companies[:8],
                "ontology": {"version": a.graph.ontology_version, "source": a.graph.ontology_source},
            },
            "interview_mix": a.mix,
            "version": {
                "number": goal.version,
                "counters": goal.counters,
                "changed_at": version.created_at.isoformat() if version else None,
            },
            "pending_change": _pending(self.db, goal.id),
        }

    # ── the plan beside the roadmap (2026-11-19, `agents/plan.py`) ──────

    def schedule_of(self, goal: Goal) -> StudySchedule:
        return self.db.get(StudySchedule, goal.id) or StudySchedule(goal_id=goal.id, candidate_id=self.candidate)

    def set_schedule(self, goal: Goal, *, days: list[int], start: str, session_minutes: int) -> StudySchedule:
        row = self.schedule_of(goal)
        row.days, row.start, row.session_minutes = sorted(set(days)), start, session_minutes
        row.updated_at = utcnow()
        self.db.add(row)
        self.db.commit()
        return row

    def tick_problem(self, problem_id: str) -> PracticeDone:
        """Mark a problem from the curated list as solved. Idempotent."""
        if problem_id not in problems.by_id():
            raise HTTPException(status_code=404, detail="No such problem.")
        row = self.db.get(PracticeDone, (self.candidate, problem_id))
        if row is None:
            row = PracticeDone(candidate_id=self.candidate, problem_id=problem_id)
            self.db.add(row)
            self.db.commit()
            self.db.refresh(row)
        return row

    def untick_problem(self, problem_id: str) -> bool:
        row = self.db.get(PracticeDone, (self.candidate, problem_id))
        if row is None:
            return False
        self.db.delete(row)
        self.db.commit()
        return True

    def ticked_problems(self) -> set[str]:
        return {
            r.problem_id for r in self.db.exec(select(PracticeDone).where(PracticeDone.candidate_id == self.candidate))
        }

    def practice_log(self) -> list[PracticeLog]:
        return list(
            self.db.exec(
                select(PracticeLog)
                .where(PracticeLog.candidate_id == self.candidate)
                .order_by(col(PracticeLog.logged_at).desc())
            ).all()
        )

    def log_practice(self, concept_id: str, difficulty: str, count: int, note: str = "") -> PracticeLog:
        if self.graph.get(concept_id) is None:
            raise HTTPException(status_code=404, detail="No such topic.")
        row = PracticeLog(
            candidate_id=self.candidate, concept_id=concept_id, difficulty=difficulty, count=count, note=note[:200]
        )
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)  # a committed row is expired: model_dump would be {}
        return row

    def remove_practice(self, entry_id: uuid.UUID) -> bool:
        row = self.db.get(PracticeLog, entry_id)
        if row is None or row.candidate_id != self.candidate:
            return False
        self.db.delete(row)
        self.db.commit()
        return True

    def _repo_concepts(self, profile: CandidateProfile) -> tuple[list[tuple[str, set[str]]] | None, bool]:
        """What each analysed repository shows, as concepts, and whether the
        skill graph could read them at all. M03 keeps its analyses in memory,
        so what it said last is kept here: a restart of M03 must not make a
        student's React project vanish."""
        stored = self.db.get(ProjectEvidence, self.candidate)
        repos = profile.repos
        if repos:
            stored = stored or ProjectEvidence(candidate_id=self.candidate)
            stored.repos, stored.read_at = repos, utcnow()
            self.db.add(stored)
            self.db.commit()
        elif stored is not None and stored.repos:
            repos = stored.repos
        if repos is None:
            return None, True
        labels = {r.get("repo") or r.get("id"): plan_agent.repo_labels(r) for r in repos}
        resolved = resolve_labels(self.reader, sorted({lab for ls in labels.values() for lab in ls}))
        concepts = [
            (str(repo), {c for c in (resolved.get(lab) for lab in ls) if c})
            for repo, ls in labels.items()
        ]
        # Nothing resolved at all means M04 could not be read, not that the repositories show nothing.
        return concepts, not concepts or any(resolved.values())

    def _first_effort(self, goal: Goal) -> dict[str, float]:
        first = self.db.exec(
            select(GoalVersion).where(GoalVersion.goal_id == goal.id).order_by(col(GoalVersion.number))
        ).first()
        items = (first.roadmap or {}).get("items") or [] if first else []
        return {i["concept_id"]: float(i.get("effort_hours") or 0) for i in items}

    def plan(self, goal: Goal) -> dict:
        """Pace, what first and next, topics, problem solving, projects and a
        timetable — every part from the same analysis as the roadmap."""
        self.sync(goal)
        a = self.analyse(self.spec_of(goal), goal_id=goal.id)
        p = plan_agent.pace(
            a.roadmap,
            created=goal.created_at,
            first_effort=self._first_effort(goal),
            hours_per_week=goal.hours_per_week,
            deadline=goal.deadline,
            today=self.local_today,
        )
        coursework = self.reader.get("M04", f"/v1/candidates/{q(self.candidate)}/coursework", self.who)
        log = [r.model_dump(mode="json") for r in self.practice_log()]
        solving = plan_agent.problem_solving(
            a.graph,
            a.roadmap,
            a.profile,
            log,
            bank=problems.load(),
            ticked=frozenset(self.ticked_problems()),
            # "Just getting started" at the welcome (M04, 2026-12-22): Easy everywhere first.
            starting_out=isinstance(coursework, dict) and bool(coursework.get("just_getting_started")),
        )
        repo_concepts, readable = self._repo_concepts(a.profile)
        projects = plan_agent.projects(
            a.graph, a.roadmap, a.profile, repo_concepts, role_name=a.role.name, readable=readable
        )
        sched = self.schedule_of(goal)
        timetable = plan_agent.timetable(
            goal_id=str(goal.id),
            steps=[i for i in plan_agent.order(a.graph, a.roadmap) if not i.skipped],
            problems=solving,
            days=list(sched.days or []),
            start=sched.start,
            session_minutes=sched.session_minutes,
            hours_per_week=goal.hours_per_week,
            dsa_share=plan_agent.dsa_share(a.mix),
            pace_note=p.note,
            today=self.local_today,
        )
        names = {n.concept_id: n.name for n in a.graph.nodes}
        return {
            "goal_id": str(goal.id),
            "role": a.role.name,
            "pace": p.model_dump(mode="json"),
            "path": [
                s.model_dump(mode="json") for s in plan_agent.path(a.graph, a.roadmap, p, today=self.local_today)
            ],
            "path_total": sum(1 for i in a.roadmap.items if i.status != "demonstrated" and i.effort_hours > 0),
            "topics": [t.model_dump(mode="json") for t in plan_agent.topics(a.graph, a.roadmap, a.profile, coursework)],
            "courses_read": isinstance(coursework, dict) and bool(coursework.get("courses")),
            "problem_solving": solving.model_dump(mode="json"),
            "practice_log": [{**row, "name": names.get(row["concept_id"], row["concept_id"])} for row in log[:30]],
            "projects": projects.model_dump(mode="json"),
            "timetable": timetable.model_dump(mode="json"),
            "sources": [s.model_dump(mode="json") for s in a.profile.sources],
        }

    def plan_ics(self, goal: Goal) -> str:
        view = self.plan(goal)
        timetable = plan_agent.Timetable.model_validate(view["timetable"])
        return plan_agent.ics(timetable, title=goal.title, stamp=utcnow())

    def overview(self) -> dict:
        goals = self.goals()
        active = [g for g in goals if g.status == "active"]
        analyses = {g.id: self.analyse(self.spec_of(g), goal_id=g.id) for g in active}
        owners: dict[str, list[str]] = {}
        for g in active:
            for n in analyses[g.id].graph.nodes:
                if n.tier != "foundation":
                    owners.setdefault(n.concept_id, []).append(str(g.id))
        shared = [
            {
                "concept_id": c,
                "name": self.graph.name(c),
                "goals": ids,
                "status": next(
                    (i.status for i in analyses[uuid.UUID(ids[0])].roadmap.items if i.concept_id == c), "not_started"
                ),
            }
            for c, ids in owners.items()
            if len(ids) > 1
        ]
        shared.sort(key=lambda s: (s["status"] == "demonstrated", s["name"]))
        # The week: hours shared by goal priority; a shared item is planned once.
        weekly = sum(g.hours_per_week for g in active)
        weights = {g.id: PRIORITY_WEIGHT.get(g.priority, 2.0) for g in active}
        total_w = sum(weights.values()) or 1.0
        planned: dict[str, dict] = {}
        for g in active:
            budget = weekly * weights[g.id] / total_w
            for item in sorted(analyses[g.id].roadmap.items, key=lambda i: -i.priority):
                if budget <= 0:
                    break
                if item.status == "demonstrated" or item.waiting_on or item.skipped:
                    continue
                if item.concept_id in planned:
                    planned[item.concept_id]["goals"].append(g.title)
                    continue
                hours = min(item.effort_hours, budget, 4.0)
                planned[item.concept_id] = {
                    "concept_id": item.concept_id,
                    "name": item.name,
                    "hours": round(hours, 1),
                    "goals": [g.title],
                    "status": item.status,
                    "band": item.band,
                }
                budget -= hours
        saved = sum(
            i.effort_hours
            for g in active
            for i in analyses[g.id].roadmap.items
            if i.concept_id in owners and len(owners[i.concept_id]) > 1 and i.status != "demonstrated"
        ) - sum(
            min(
                (
                    i.effort_hours
                    for g in active
                    for i in analyses[g.id].roadmap.items
                    if i.concept_id == s["concept_id"]
                ),
                default=0,
            )
            for s in shared
            if s["status"] != "demonstrated"
        )
        return {
            "goals": [
                {
                    **goal_out(g, self.catalogue),
                    **(
                        {
                            "readiness": analyses[g.id].readiness.score,
                            # 24 Dec audit, A40: a readiness built only from claims (the resume) is not a measure
                            # yet; the goal list says "Not measured yet" until an answer shows something.
                            "readiness_measured": (
                                analyses[g.id].readiness.demonstrated + analyses[g.id].readiness.in_progress
                            )
                            > 0,
                            "next_action": monitor.next_action(
                                analyses[g.id].graph,
                                analyses[g.id].roadmap,
                                analyses[g.id].gaps,
                                len(self.attempts(g.id)),
                                str(g.id),
                            ),
                            "feasibility": analyses[g.id].roadmap.feasibility,
                            "gaps": len(analyses[g.id].gaps),
                            "hours_left": analyses[g.id].roadmap.total_hours,
                        }
                        if g.id in analyses
                        else {}
                    ),
                }
                for g in goals
            ],
            "shared": shared[:40],
            "shared_hours_saved": round(max(0.0, saved), 1),
            "week": {"hours": weekly, "plan": sorted(planned.values(), key=lambda p: -len(p["goals"]))[:12]},
            # The role the student named at the welcome step (M04's profile),
            # so the first question here starts from their own answer rather
            # than asking it again. Read only while there is no active goal.
            "profile_role": None if active else self._profile_role(),
        }

    def _profile_role(self) -> str | None:
        body = self.reader.get("M04", f"/v1/candidates/{q(self.candidate)}/profile", self.who)
        role = (body or {}).get("target_role") if isinstance(body, dict) else None
        return str(role).strip() or None if role else None

    def context(self) -> dict:
        """The Goal Context: what every other module reads to be goal-aware."""
        out_goals = []
        focus: list[str] = []
        for g in self.goals(active_only=True):
            a = self.analyse(self.spec_of(g), goal_id=g.id)
            open_items = sorted((i for i in a.roadmap.items if i.status != "demonstrated"), key=lambda i: -i.priority)
            top = [i.concept_id for i in open_items[:8]]
            default = next((c for c in self.configs(g.id) if c.is_default), None)
            out_goals.append(
                {
                    "goal_id": str(g.id),
                    "title": g.title,
                    "role_id": g.role_id,
                    "role": self.catalogue.role(g.role_id).name,
                    "m02_archetype": self.catalogue.role(g.role_id).m02,
                    "priority": g.priority,
                    "stack": g.stack,
                    "stack_label": catalogue_module.stack_label(self.catalogue, g.stack),
                    "target_level": g.target_level,
                    "deadline": g.deadline.isoformat() if g.deadline else None,
                    "readiness": a.readiness.score,
                    "version": g.version,
                    "counters": g.counters,
                    "focus_concepts": top,
                    "gaps": [x.concept_id for x in a.gaps],
                    "competencies": [
                        {
                            "concept_id": i.concept_id,
                            "name": i.name,
                            "area": i.area,
                            "tier": i.tier,
                            "status": i.status,
                            "priority": i.priority,
                            "weight": next((n.weight for n in a.graph.nodes if n.concept_id == i.concept_id), 0.0),
                        }
                        for i in sorted(a.roadmap.items, key=lambda i: -i.priority)[:80]
                    ],
                    "interview_mix": a.mix,
                    "tracks": sorted({a.graph.areas[k]["track"] for k in a.mix if k in a.graph.areas}),
                    **self._track_view(a, open_items),
                    "default_config_id": str(default.id) if default else None,
                }
            )
            for cid in top:
                if cid not in focus:
                    focus.append(cid)
        primary = out_goals[0]["goal_id"] if out_goals else None
        return {
            "candidate_id": self.candidate,
            "generated_at": utcnow().isoformat(),
            "ontology_version": self.graph.version,
            "catalogue_version": self.catalogue.version,
            "primary_goal_id": primary,
            "goals": out_goals,
            "focus_concepts": focus[:12],
        }

    @staticmethod
    def _track_view(a: Analysis, open_items: list) -> dict:
        """The goal in M05's terms (2026-11-13), for a module that plans by
        track and does not know M22's areas — M06's mixed mock interview:

        * `track_shares` — each track's share of the goal's interview (the
          areas' shares, summed per track), largest first;
        * `track_concepts` — per track, the goal's open competencies in it,
          highest priority (gaps first) first, at most eight (M05's limit)."""
        shares: dict[str, float] = {}
        for area, share in a.mix.items():
            track = (a.graph.areas.get(area) or {}).get("track")
            if track:
                shares[track] = shares.get(track, 0) + share
        concepts: dict[str, list[str]] = {}
        for item in open_items:
            track = (a.graph.areas.get(item.area) or {}).get("track")
            if track in shares and len(concepts.setdefault(track, [])) < 8:
                concepts[track].append(item.concept_id)
        return {
            "track_shares": dict(sorted(shares.items(), key=lambda kv: (-kv[1], kv[0]))),
            "track_concepts": concepts,
        }

    def fit(self, concept_ids: list[str], *, archetype: str | None = None, title: str = "") -> dict:
        """How a job (or any list of competencies) fits the goals — and which
        role in the catalogue it looks like."""
        wanted = [c for c in dict.fromkeys(concept_ids) if c in self.graph]
        goals = []
        for g in self.goals(active_only=True):
            a = self.analyse(self.spec_of(g), goal_id=g.id)
            ids = a.graph.ids()
            status = {i.concept_id: i.status for i in a.roadmap.items}
            inside = [c for c in wanted if c in ids]
            ready = [c for c in inside if status.get(c) == "demonstrated"]
            missing = [c for c in wanted if c not in ids]
            goals.append(
                {
                    "goal_id": str(g.id),
                    "title": g.title,
                    "coverage": round(100 * len(inside) / len(wanted), 1) if wanted else None,
                    "ready": round(100 * len(ready) / len(wanted), 1) if wanted else None,
                    "same_role": bool(archetype) and self.catalogue.role(g.role_id).m02 == archetype,
                    "to_work_on": [
                        {"concept_id": c, "name": self.graph.name(c), "status": status.get(c)}
                        for c in inside
                        if status.get(c) != "demonstrated"
                    ][:10],
                    "outside_goal": [{"concept_id": c, "name": self.graph.name(c)} for c in missing][:10],
                }
            )
        scores = []
        for role in self.catalogue.roles.values():
            comps = {
                c.concept_id: c.weight
                for c in catalogue_module.competencies(
                    self.catalogue, role, catalogue_module.resolve_stack(self.catalogue, role, None)
                )
            }
            hit = [c for c in wanted if c in comps]
            if not hit:
                continue
            score = len(hit) / max(len(wanted), 1) + (0.25 if archetype and role.m02 == archetype else 0)
            scores.append((score, role.id, role.name, len(hit)))
        scores.sort(reverse=True)
        return {
            "title": title,
            "concepts": [{"concept_id": c, "name": self.graph.name(c)} for c in wanted],
            "goals": goals,
            "looks_like": [{"role_id": r, "name": n, "matched": k, "score": round(s, 2)} for s, r, n, k in scores[:3]],
        }


def _readable(profile: CandidateProfile, module: str) -> bool:
    return all(s.ok for s in profile.sources if s.module == module)


def profiling_ttl() -> float:
    from . import config

    return config.PROFILE_TTL_S


def sync_every() -> float:
    from . import config

    return config.SYNC_EVERY_S


def reset_caches() -> None:
    _profiles.clear()
    _bank.clear()


def goal_out(goal: Goal, cat) -> dict:  # noqa: ANN001
    role = cat.role(goal.role_id)
    return {
        "id": str(goal.id),
        "title": goal.title or role.name,
        "role_id": goal.role_id,
        "role": role.name,
        "category": role.category,
        "status": goal.status,
        "priority": goal.priority,
        "target_level": goal.target_level,
        "target_label": LEVELS[goal.target_level]["label"],
        "deadline": goal.deadline.isoformat() if goal.deadline else None,
        "hours_per_week": goal.hours_per_week,
        "stack": goal.stack,
        "stack_label": catalogue_module.stack_label(cat, goal.stack),
        "slots": cat.role_slots(role),
        "version": goal.version,
        "counters": goal.counters,
        "created_at": goal.created_at.isoformat(),
        "updated_at": goal.updated_at.isoformat(),
        "outside_scope": role.outside_scope,
    }


def _pending(db: Session, goal_id: uuid.UUID) -> dict | None:
    p = db.exec(
        select(ChangeProposal).where(ChangeProposal.goal_id == goal_id, ChangeProposal.status == "pending")
    ).first()
    return {"id": str(p.id), "kind": p.kind, "headline": p.impact.get("headline")} if p else None


def _milestone_progress(roadmap: Roadmap) -> dict:
    done_items = {i.concept_id for i in roadmap.items if i.status == "demonstrated"}
    total = len(roadmap.items)
    return {
        "demonstrated": len(done_items),
        "total": total,
        "open": total - len(done_items),
        "milestones": len(roadmap.milestones),
    }


def _trends(attempts: list[InterviewAttempt], configs: list[InterviewConfig], graph: GoalGraph) -> list[dict]:
    names = {c.series: c.name for c in configs}
    series: dict[str, dict] = {}
    for a in attempts:
        if a.status != "scored":
            continue
        entry = series.setdefault(
            str(a.series), {"series": str(a.series), "name": names.get(a.series, "Interview"), "points": []}
        )
        areas = {}
        for area, r in (a.result.get("areas") or {}).items():
            asked = r.get("asked") or 0
            areas[area] = round(100 * (r.get("held", 0) + 0.5 * r.get("partly", 0)) / asked, 1) if asked else None
        asked = sum(r.get("asked", 0) for r in (a.result.get("areas") or {}).values())
        held = sum(r.get("held", 0) + 0.5 * r.get("partly", 0) for r in (a.result.get("areas") or {}).values())
        entry["points"].append(
            {
                "session_id": a.session_id,
                "version": a.config_version,
                "at": (a.scored_at or a.started_at).isoformat(),
                "overall": round(100 * held / asked, 1) if asked else None,
                "areas": areas,
            }
        )
    return list(series.values())


def recent_events(db: Session, candidate: str, goal_id: uuid.UUID | None, limit: int = 60) -> list[GoalEvent]:
    stmt = select(GoalEvent).where(GoalEvent.candidate_id == candidate)
    if goal_id:
        stmt = stmt.where(GoalEvent.goal_id == goal_id)
    return list(db.exec(stmt.order_by(col(GoalEvent.created_at).desc()).limit(limit)).all())


def workflow_runs(db: Session, goal_id: uuid.UUID, limit: int = 20) -> list[WorkflowRun]:
    return list(
        db.exec(
            select(WorkflowRun)
            .where(WorkflowRun.goal_id == goal_id)
            .order_by(col(WorkflowRun.started_at).desc())
            .limit(limit)
        ).all()
    )


def notify_student(
    reader: Reader,
    candidate: str,
    event: GoalEvent,
    title: str,
    body: str,
    link: str,
    reaction: str | None = None,
    level: str = "info",
) -> None:
    notify(reader, candidate, title=title, body=body, link=link, key=f"m22:{event.id}", reaction=reaction, level=level)
