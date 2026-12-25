"""The plan beside the roadmap — the AIE Head's review (2026-11-18). Pure.

The roadmap says what the goal needs, in prerequisite order. This answers what
a student asks next, five ways, each from evidence another module holds:

    pace             how fast the student is actually going — the drop in the
                     plan's remaining hours since the goal was set, against
                     the hours they planned — and when that finishes the plan
    path             what first, what next: the open competencies in
                     prerequisite order, each with its hours and its dates at
                     that pace, so the dates move when the pace does
    topics           every competency the goal needs, by area: strong,
                     average, weak — or not yet assessed, never counted as
                     weak — with what each label rests on and the course of
                     the student's own that teaches it
    problem_solving  the goal's DSA patterns in prerequisite order, Easy /
                     Medium / Hard reached in each, and the next step
    projects         the goal's technologies against what the student's
                     analysed repositories use (M03), and what to learn for
                     each one they do not show
    timetable        the next two weeks on the days and at the time the
                     student chose: learning, practice, a goal interview
                     and a review, interleaved

Labels follow the products that taught people to read them: Khan Academy's
mastery levels move both ways and count only what was shown; NeetCode's
roadmap orders patterns by what they build on and tracks each by difficulty;
Coursera re-plans the work left, never the work done. Sources: `README.md`.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Sequence
from datetime import date, datetime, timedelta
from typing import Any

from pydantic import BaseModel, Field

from ..problems import ProblemEntry
from ..schemas import CandidateProfile, Evidence, GoalGraph, Roadmap, RoadmapItem
from .roadmap import WEAK_P, _topo

# ── pace ─────────────────────────────────────────────────────────────────────

#: Before a week has passed there is no pace to measure, only a plan.
MIN_WEEKS_TO_MEASURE = 1.0
#: How long until the measured pace is trusted over the planned one, fully.
TRUST_AFTER_WEEKS = 4.0
#: A pace slower than this is shown, but the dates are drawn at this, so a
#: student who paused for a fortnight is not told the plan ends in 2031.
FLOOR_HOURS_PER_WEEK = 1.0
#: Within this many days of the deadline is "on pace".
SLACK_DAYS = 7


class Pace(BaseModel):
    planned_hours_per_week: float
    measured_hours_per_week: float | None
    #: What the dates are drawn at: the measured pace, trusted more each week.
    hours_per_week: float
    weeks_measured: float
    done_hours: float
    remaining_hours: float
    projected_finish: date | None
    deadline: date | None
    #: Weeks after the deadline the plan ends at this pace (negative: early).
    weeks_late: float | None
    #: measuring · ahead · on_pace · behind · open
    status: str
    note: str
    #: What would make the deadline: hours a week for the work left.
    needed_hours_per_week: float | None = None


def _remaining(snapshot: dict[str, float], items: list[RoadmapItem]) -> float:
    now = {i.concept_id: i.effort_hours for i in items}
    return sum(max(0.0, before - now[c]) for c, before in snapshot.items() if c in now)


def pace(
    roadmap: Roadmap,
    *,
    created: datetime,
    first_effort: dict[str, float],
    hours_per_week: float,
    deadline: date | None,
    today: date,
) -> Pace:
    weeks = max(0.0, (today - created.date()).days / 7)
    done = round(_remaining(first_effort, roadmap.items), 1)
    measured = round(done / weeks, 1) if weeks >= MIN_WEEKS_TO_MEASURE else None
    planned = float(hours_per_week)
    if measured is None:
        effective = planned
    else:
        trust = min(1.0, weeks / TRUST_AFTER_WEEKS)
        effective = trust * measured + (1 - trust) * planned
    effective = round(max(FLOOR_HOURS_PER_WEEK, effective), 1)
    remaining = round(roadmap.total_hours, 1)
    finish = today + timedelta(days=math.ceil(remaining / effective * 7)) if remaining else today
    late = round((finish - deadline).days / 7, 1) if deadline else None
    weeks_left = (deadline - today).days / 7 if deadline else None
    needed = round(remaining / weeks_left, 1) if weeks_left and weeks_left > 0 else None

    when = finish.strftime("%d %b %Y").lstrip("0")
    if measured is None:
        status = "measuring"
        note = (
            f"Your pace is measured from your first week. Until then the dates use the "
            # The goal's pace, not the student's plan: they set interviews a week, never hours (21 Dec
            # live run, #102).
            f"{planned:g} hours a week this goal is set for: the plan ends around {when}."
        )
    elif deadline is None:
        status = "open"
        note = f"At {effective:g} hours a week the plan ends around {when}."
    elif (finish - deadline).days > SLACK_DAYS:
        status = "behind"
        # 24 Dec audit, A40: no far end date and no hours-a-week demand in the sentence the student reads
        # ("the plan ends 29 May 2028", "needs about 111.9 hours a week"). Say what the plan does instead;
        # the numbers stay in the fields (projected_finish, weeks_late, needed_hours_per_week).
        note = (
            f"At your pace ({measured:g} h of plan a week) more than fits before your deadline, so the plan "
            "starts with what matters most for it and the rest comes after."
        )
    elif (deadline - finish).days > 4 * SLACK_DAYS:
        status = "ahead"
        note = f"At your pace ({measured:g} h of plan a week) you finish around {when}, ahead of your deadline."
    else:
        status = "on_pace"
        note = f"At your pace ({measured:g} h of plan a week) you finish around {when}, on time."
    if status == "measuring" and late is not None and late > 0:
        # A40: the measuring note named the far finish date; past the deadline it says what fits instead.
        note = (
            "Your pace is measured from your first week. More than fits before your deadline, so the plan "
            "starts with what matters most for it and the rest comes after."
        )
    return Pace(
        planned_hours_per_week=planned,
        measured_hours_per_week=measured,
        hours_per_week=effective,
        weeks_measured=round(weeks, 1),
        done_hours=done,
        remaining_hours=remaining,
        projected_finish=finish if remaining else None,
        deadline=deadline,
        weeks_late=late,
        status=status,
        note=note,
        needed_hours_per_week=needed,
    )


# ── path: what first, what next ──────────────────────────────────────────────

#: How many steps "what first, what next" lists; the rest are in the roadmap.
PATH_STEPS = 12


class Step(BaseModel):
    concept_id: str
    name: str
    area: str
    area_name: str
    status: str
    hours: float
    starts: date
    ends: date
    #: Open prerequisites earlier in the path: why this one waits for them.
    after: list[str] = Field(default_factory=list)
    why: str = ""


def order(graph: GoalGraph, roadmap: Roadmap) -> list[RoadmapItem]:
    """The open competencies, prerequisites first, then by priority."""
    by_id = {i.concept_id: i for i in roadmap.items}
    open_ids = {i.concept_id for i in roadmap.items if i.status != "demonstrated" and i.effort_hours > 0}
    aside = {i.concept_id for i in roadmap.items if i.skipped}
    return [by_id[c] for c in _topo(graph, open_ids, key=lambda c: -by_id[c].priority, aside=aside)]


def path(graph: GoalGraph, roadmap: Roadmap, p: Pace, *, today: date, limit: int = PATH_STEPS) -> list[Step]:
    by_node = {n.concept_id: n for n in graph.nodes}
    steps: list[Step] = []
    hours_done = 0.0
    seen: set[str] = set()
    per_day = p.hours_per_week / 7
    for item in order(graph, roadmap):
        start = today + timedelta(days=math.floor(hours_done / per_day))
        hours_done += item.effort_hours
        end = today + timedelta(days=max(math.ceil(hours_done / per_day) - 1, (start - today).days))
        node = by_node.get(item.concept_id)
        after = [by_node[q].name for q in (node.prerequisites if node else []) if q in seen]
        seen.add(item.concept_id)
        reason = next((w for w in item.why[1:] if w), item.why[0] if item.why else "")
        steps.append(
            Step(
                concept_id=item.concept_id,
                name=item.name,
                area=item.area,
                area_name=graph.areas.get(item.area, {}).get("name", item.area),
                status=item.status,
                hours=item.effort_hours,
                starts=start,
                ends=end,
                after=after,
                why=reason,
            )
        )
        if len(steps) >= limit:
            break
    return steps


# ── topics: weak, average, strong ────────────────────────────────────────────


class Topic(BaseModel):
    concept_id: str
    name: str
    #: strong · average · weak · unassessed
    strength: str
    #: What the label rests on, in words.
    basis: str
    #: Courses of the student's own that teach it (M04 coursework).
    courses: list[str] = Field(default_factory=list)
    current: float | None = None
    target: float = 0.0


class TopicArea(BaseModel):
    area: str
    name: str
    weight: float
    counts: dict[str, int]
    topics: list[Topic]


STRENGTH_ORDER = ("weak", "average", "strong", "unassessed")


def strength_of(item: RoadmapItem, e: Evidence) -> tuple[str, str]:
    """A label and what it rests on. Only marked answers make a topic strong,
    average or weak; a resume line or practice never does (they say so)."""
    shown = e.mastery_p is not None or e.provisional_p is not None
    answers = f"{e.n_direct} marked answer{'' if e.n_direct == 1 else 's'}" if e.n_direct else ""
    goal = f"held {e.held}, missed {e.missed} in goal interviews" if (e.held or e.missed) else ""
    rests = "; ".join(x for x in (answers, goal) if x) or "your answers"
    if item.status == "demonstrated":
        return "strong", f"At your target, from {rests}"
    if item.status == "gap" or (shown and (item.current or 0) < WEAK_P):
        return "weak", f"Below “needs work”, from {rests}"
    if item.status == "in_progress":
        return "average", f"Shown, not yet at your target, from {rests}"
    if item.status == "studied":
        return "unassessed", "You marked it studied: the next goal interview checks it"
    if e.claimed:
        return "unassessed", f"On your resume ({', '.join(e.claimed)}), not yet asked in an interview"
    if e.practice:
        return "unassessed", "Practised (" + e.practice[0] + "), not yet asked in an interview"
    return "unassessed", "Not asked yet: a goal interview will show where you stand"


def topics(
    graph: GoalGraph,
    roadmap: Roadmap,
    profile: CandidateProfile,
    coursework: dict | None = None,
) -> list[TopicArea]:
    taught: dict[str, list[str]] = {}
    for course in (coursework or {}).get("courses") or []:
        title = str(course.get("title") or course.get("code") or "")
        sem = course.get("semester")
        label = f"{title} (semester {sem})" if sem else title
        for cid in course.get("concepts") or []:
            taught.setdefault(cid, []).append(label)
    by_item = {i.concept_id: i for i in roadmap.items}
    areas: dict[str, TopicArea] = {}
    for n in graph.nodes:
        item = by_item.get(n.concept_id)
        if item is None or n.tier == "foundation":
            continue
        e = profile.evidence.get(n.concept_id) or Evidence(concept_id=n.concept_id)
        label, basis = strength_of(item, e)
        meta = graph.areas.get(n.area, {})
        area = areas.setdefault(
            n.area,
            TopicArea(
                area=n.area,
                name=str(meta.get("name") or n.area),
                weight=float(meta.get("weight") or 0),
                counts={k: 0 for k in STRENGTH_ORDER},
                topics=[],
            ),
        )
        area.counts[label] += 1
        area.topics.append(
            Topic(
                concept_id=n.concept_id,
                name=n.name,
                strength=label,
                basis=basis,
                courses=taught.get(n.concept_id, [])[:2],
                current=item.current,
                target=item.target,
            )
        )
    for area in areas.values():
        area.topics.sort(key=lambda t: (STRENGTH_ORDER.index(t.strength), t.name))
    return sorted(areas.values(), key=lambda a: (-a.weight, a.name))


# ── problem solving: patterns by difficulty ──────────────────────────────────

LEVELS = ("easy", "medium", "hard")
#: Problems at a difficulty that count it as done for a pattern — a product
#: choice, stated on the page: three to show it was not luck, two at Hard.
LEVEL_NEEDS = {"easy": 3, "medium": 3, "hard": 2}


class ProblemRef(BaseModel):
    """A problem from the curated list (catalogue/problems.yaml): title and link."""

    id: str
    title: str
    url: str
    difficulty: str
    pattern: str


class Pattern(BaseModel):
    concept_id: str
    name: str
    depth: int
    #: Solved, by difficulty, from every source that gives difficulty.
    solved: dict[str, int]
    #: Solved where the source gives no difficulty (LeetCode's topic counts).
    unrated: int
    #: Where the counts came from, in words.
    sources: list[str]
    #: The highest difficulty done (none · easy · medium · hard).
    level: str
    #: easy/medium/hard → done?
    done: dict[str, bool]
    next_step: str
    #: The interview label for the same topic (strong · average · weak · unassessed).
    interview: str
    after: list[str] = Field(default_factory=list)
    #: Up to three unticked problems at the first level not yet done; empty when
    #: the list has none left, and `next_step` then says what to do in words.
    next_problems: list[ProblemRef] = Field(default_factory=list)


class ProblemSolving(BaseModel):
    patterns: list[Pattern]
    #: How many patterns have reached each level.
    reached: dict[str, int]
    linked: bool
    #: The first pattern not yet done, in prerequisite order.
    focus: str | None
    needs: dict[str, int] = Field(default_factory=lambda: dict(LEVEL_NEEDS))
    #: Every problem from the curated list the student ticked, in list order.
    ticked: list[ProblemRef] = Field(default_factory=list)
    #: The student said "just getting started" at the welcome (no coding
    #: profile yet, 2026-12-22): Easy in every pattern comes before Medium in
    #: any, until every pattern has its Easy.
    starting_out: bool = False


#: How many problems to name at a time.
NEXT_PROBLEMS = 3
#: What an Easy-done pattern says while a student just getting started still
#: has patterns without their Easy problems.
EASY_FIRST = "Easy done — Medium comes once every pattern has its Easy problems"


def _easy_first(patterns: list[Pattern]) -> bool:
    """Hold Medium back everywhere while any pattern lacks its Easy problems,
    for a student just getting started: fundamentals first, across the board,
    before depth in any one place. True while the hold is on."""
    if all(p.done["easy"] for p in patterns):
        return False
    for p in patterns:
        if p.done["easy"] and not all(p.done.values()):
            p.next_step = EASY_FIRST
            p.next_problems = []
    return True


def _ref(entry: ProblemEntry) -> ProblemRef:
    return ProblemRef(
        id=entry.id, title=entry.title, url=entry.url, difficulty=entry.difficulty, pattern=entry.pattern
    )


def problem_solving(
    graph: GoalGraph,
    roadmap: Roadmap,
    profile: CandidateProfile,
    log: list[dict] | None = None,
    *,
    bank: Sequence[ProblemEntry] = (),
    ticked: frozenset[str] = frozenset(),
    starting_out: bool = False,
) -> ProblemSolving:
    # Foundations (control flow, functions) are what patterns build on, not
    # patterns: "solve three Easy Control Flow problems" asks nothing.
    nodes = [n for n in graph.nodes if n.domain == "dsa" and n.tier != "foundation"]
    ids = {n.concept_id for n in nodes}
    by_id = {n.concept_id: n for n in nodes}
    by_item = {i.concept_id: i for i in roadmap.items}
    logged: dict[str, dict[str, int]] = {}
    for row in log or []:
        if row.get("concept_id") in ids and row.get("difficulty") in LEVELS:
            bucket = logged.setdefault(row["concept_id"], dict.fromkeys(LEVELS, 0))
            bucket[row["difficulty"]] += int(row.get("count") or 0)
    by_pattern: dict[str, list[ProblemEntry]] = {}
    for entry in bank:
        if entry.pattern in ids:  # a problem for a pattern this goal does not have is ignored
            by_pattern.setdefault(entry.pattern, []).append(entry)
    sequence = _topo(graph, ids, key=lambda c: (by_id[c].depth, by_id[c].name))
    patterns: list[Pattern] = []
    linked = False
    seen: set[str] = set()
    for cid in sequence:
        n = by_id[cid]
        e = profile.evidence.get(cid) or Evidence(concept_id=cid)
        solved = dict.fromkeys(LEVELS, 0)
        unrated = 0
        sources: list[str] = []
        for platform, row in sorted(e.solved.items()):
            linked = True
            rated = sum(int(row.get(k) or 0) for k in LEVELS)
            for k in LEVELS:
                solved[k] += int(row.get(k) or 0)
            loose = max(0, int(row.get("solved") or 0) - rated)
            unrated += loose
            if rated or loose:
                kind = "by difficulty" if rated else "topic total"
                sources.append(f"{platform.title()}: {int(row.get('solved') or rated)} solved ({kind})")
        if cid in logged:
            for k in LEVELS:
                solved[k] += logged[cid][k]
            sources.append(f"Your log: {sum(logged[cid].values())}")
        listed = by_pattern.get(cid, [])
        mine = [entry for entry in listed if entry.id in ticked]
        for entry in mine:
            solved[entry.difficulty] += 1
        if mine:
            sources.append(f"Your ticks: {len(mine)}")
        done = {k: solved[k] >= LEVEL_NEEDS[k] for k in LEVELS}
        level = next((k for k in reversed(LEVELS) if done[k]), "none")
        missing = next((k for k in LEVELS if not done[k]), None)
        if missing is None:
            step = "Hard done — keep it warm with one hard problem a week"
        else:
            left = LEVEL_NEEDS[missing] - solved[missing]
            step = f"Solve {left} more {missing.title()} {n.name} problem{'' if left == 1 else 's'}"
        suggest = (
            []
            if missing is None
            else [_ref(x) for x in listed if x.difficulty == missing and x.id not in ticked][:NEXT_PROBLEMS]
        )
        item = by_item.get(cid)
        label = strength_of(item, e)[0] if item is not None else "unassessed"
        patterns.append(
            Pattern(
                concept_id=cid,
                name=n.name,
                depth=n.depth,
                solved=solved,
                unrated=unrated,
                sources=sources,
                level=level,
                done=done,
                next_step=step,
                interview=label,
                after=[by_id[q].name for q in n.prerequisites if q in seen],
                next_problems=suggest,
            )
        )
        seen.add(cid)
    reached = {k: sum(1 for p in patterns if p.done[k]) for k in LEVELS}
    if starting_out and _easy_first(patterns):
        focus = next((p.name for p in patterns if not p.done["easy"]), None)
    else:
        focus = next((p.name for p in patterns if not all(p.done.values())), None)
    return ProblemSolving(
        patterns=patterns,
        reached=reached,
        linked=linked,
        focus=focus,
        ticked=[_ref(x) for x in bank if x.id in ticked],
        starting_out=starting_out,
    )


# ── projects: technologies against repositories ──────────────────────────────

#: The goal's technologies a project shows: its stack choices and its tools.
PROJECT_TIERS = ("stack",)
PROJECT_DOMAINS = ("tooling",)


class Technology(BaseModel):
    concept_id: str
    name: str
    area: str
    #: Repositories that use it.
    repos: list[str] = Field(default_factory=list)
    on_resume: bool = False
    #: The roadmap item's status (what to learn): demonstrated · in_progress · gap · claimed · studied · not_started.
    status: str = "not_started"
    #: The roadmap item's effort in hours; 0 when the technology has no roadmap item.
    hours: float = 0.0


class GapSummary(BaseModel):
    shown: int
    total: int
    #: Names of the technologies not shown, in roadmap priority order.
    missing: list[str]
    #: Hours of learning the missing technologies need.
    hours: float


class Projects(BaseModel):
    #: ok · none_analysed · unavailable · unresolved
    state: str
    repos: list[str]
    shown: list[Technology]
    missing: list[Technology]
    summary: GapSummary


def project_technologies(graph: GoalGraph) -> list:
    return [n for n in graph.nodes if n.tier in PROJECT_TIERS or n.domain in PROJECT_DOMAINS]


def projects(
    graph: GoalGraph,
    roadmap: Roadmap,
    profile: CandidateProfile,
    repo_concepts: list[tuple[str, set[str]]] | None,
    *,
    role_name: str,
    readable: bool = True,
) -> Projects:
    """`repo_concepts`: each analysed repository and the concepts it shows,
    resolved by the caller; None when M03 has never been read. `readable` is
    False when the skill graph could not resolve any of them, which says
    nothing about the student."""
    techs = project_technologies(graph)
    by_item = {i.concept_id: i for i in roadmap.items}
    shown: list[Technology] = []
    missing: list[Technology] = []
    for n in techs:
        repos = [repo for repo, concepts in repo_concepts or [] if n.concept_id in concepts]
        e = profile.evidence.get(n.concept_id) or Evidence(concept_id=n.concept_id)
        item = by_item.get(n.concept_id)
        t = Technology(
            concept_id=n.concept_id,
            name=n.name,
            area=n.area,
            repos=repos,
            on_resume=bool(e.claimed),
            status=item.status if item else "not_started",
            hours=item.effort_hours if item else 0.0,
        )
        (shown if repos else missing).append(t)
    missing.sort(key=lambda t: -(by_item[t.concept_id].priority if t.concept_id in by_item else 0))
    if repo_concepts is None:
        state = "unavailable"
    elif not repo_concepts:
        state = "none_analysed"
    elif not readable:
        state = "unresolved"
    else:
        state = "ok"
    if state != "ok":
        # Repositories we cannot see are not a gap: say so, never list it.
        total, shown, missing = len(shown) + len(missing), [], []
    else:
        total = len(shown) + len(missing)
    return Projects(
        state=state,
        repos=[repo for repo, _ in repo_concepts or []],
        shown=shown,
        missing=missing,
        summary=GapSummary(
            shown=len(shown),
            total=total,
            missing=[t.name for t in missing],
            hours=round(sum(t.hours for t in missing), 1),
        ),
    )


def repo_labels(repo: dict) -> list[str]:
    """What an analysed repository shows, as labels M04 can resolve: its
    frameworks and languages, and the tools its files prove."""
    labels = [str(f) for f in repo.get("frameworks") or []]
    labels += [str(lang) for lang in (repo.get("languages") or {})]
    if repo.get("has_dockerfile"):
        labels.append("Docker")
    if repo.get("has_ci"):
        labels.append("Continuous Integration")
    if repo.get("has_tests"):
        labels.append("Unit Testing")
    labels.append("Git")
    return labels


# ── timetable ────────────────────────────────────────────────────────────────

WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
#: The days drawn: this week and the next.
DAYS_AHEAD = 14
#: Between two sessions on one day.
BREAK_MINUTES = 15


class Session(BaseModel):
    day: date
    start: str
    end: str
    #: learn · practise · interview · review
    kind: str
    title: str
    detail: str = ""
    concept_id: str | None = None
    link: str | None = None


class TimetableDay(BaseModel):
    day: date
    weekday: str
    sessions: list[Session]


class Timetable(BaseModel):
    days: list[int]
    start: str
    session_minutes: int
    sessions_per_week: int
    hours_per_week: float
    plan: list[TimetableDay]
    mix: dict[str, int]
    note: str = ""


def _clock(start: str, minutes: int) -> str:
    h, m = (int(x) for x in start.split(":"))
    total = (h * 60 + m + minutes) % (24 * 60)
    return f"{total // 60:02d}:{total % 60:02d}"


def _week_kinds(n: int, *, problems: float, practise: bool) -> list[str]:
    """The week's sessions by kind, interleaved: a goal interview last, after
    the week's learning; problem practice in proportion
    to the goal's DSA share; one review; learning for the rest. Spaced and
    mixed, never five of one kind in a row (interleaving, spacing)."""
    interview = n >= 3
    review = n >= 5
    rest = n - interview - review
    n_practice = 0
    if practise and rest >= 2:
        n_practice = min(rest - 1, max(1, round(problems * n)))
    # Practice spread evenly through the learning, not bunched at one end.
    body: list[str] = []
    for k in range(rest):
        due = math.floor((k + 1) * n_practice / rest) - math.floor(k * n_practice / rest)
        body.append("practise" if due else "learn")
    if review:
        body.insert(len(body) // 2, "review")
    return body + (["interview"] if interview else [])


#: Topics learnt side by side: two, so each is spaced across days without
#: the week becoming a sampler.
LEARN_LANES = 2


def learn_sequence(steps: list[RoadmapItem], hours: float, *, limit: int) -> list[tuple[RoadmapItem, int, int]]:
    """Learning sessions in order: each topic cut into session-sized parts,
    and the parts of the first two topics that are FREE to start (everything
    they build on already finished) taken in turn — so a 5-hour topic is
    spread over several evenings, interleaved with another, and never placed
    before what it builds on. Three hours of one topic in one evening is the
    massed practice spacing research advises against (2026-11-19, live run)."""
    open_ids = {i.concept_id for i in steps}
    parts = {i.concept_id: max(1, math.ceil(i.effort_hours / hours)) for i in steps}
    done = dict.fromkeys(parts, 0)
    out: list[tuple[RoadmapItem, int, int]] = []
    last: str | None = None
    while len(out) < limit:
        finished = {c for c, n in done.items() if n >= parts[c]}
        free = [
            i
            for i in steps
            if i.concept_id not in finished and all(p not in open_ids or p in finished for p in i.prerequisites)
        ]
        if not free:
            break
        lanes = free[:LEARN_LANES]
        pick = next((i for i in lanes if i.concept_id != last), lanes[0])
        done[pick.concept_id] += 1
        out.append((pick, done[pick.concept_id], parts[pick.concept_id]))
        last = pick.concept_id
    return out


def timetable(
    *,
    goal_id: str,
    steps: list[RoadmapItem],
    problems: ProblemSolving,
    days: list[int],
    start: str,
    session_minutes: int,
    hours_per_week: float,
    dsa_share: float,
    pace_note: str,
    today: date,
) -> Timetable:
    days = sorted({int(d) for d in days if 0 <= int(d) <= 6}) or [0, 1, 2, 3, 4, 5]
    per_week = max(1, round(hours_per_week * 60 / session_minutes))
    hours = session_minutes / 60
    # The work, as queues each session takes from in turn.
    learn_queue = learn_sequence(steps, hours, limit=per_week * (math.ceil(DAYS_AHEAD / 7) + 1))
    practice = [p for p in problems.patterns if not all(p.done.values())] or problems.patterns
    if problems.starting_out:
        # Just getting started: practice the patterns still without their Easy problems first.
        practice = [p for p in practice if not p.done["easy"]] or practice
    sessions: list[Session] = []
    plan: list[TimetableDay] = []
    mix: dict[str, int] = {}
    learn_i = practice_i = 0
    first_monday = today - timedelta(days=today.weekday())
    for week in range(math.ceil(DAYS_AHEAD / 7) + 1):
        monday = first_monday + timedelta(days=7 * week)
        week_days = [monday + timedelta(days=d) for d in days]
        kinds = _week_kinds(per_week, problems=dsa_share, practise=bool(problems.patterns))
        slots: list[tuple[date, int]] = []
        per_day = math.ceil(per_week / len(week_days))
        for k in range(per_day):
            slots += [(d, k) for d in week_days]
        slots = sorted(slots[:per_week], key=lambda s: (s[0], s[1]))
        for (day, k), kind in zip(slots, kinds, strict=False):
            if day < today or day >= today + timedelta(days=DAYS_AHEAD):
                continue
            begin = _clock(start, k * (session_minutes + BREAK_MINUTES))
            end = _clock(begin, session_minutes)
            if kind == "learn" and learn_i < len(learn_queue):
                item, part, parts = learn_queue[learn_i]
                learn_i += 1
                s = Session(
                    day=day,
                    start=begin,
                    end=end,
                    kind=kind,
                    concept_id=item.concept_id,
                    title=f"Learn: {item.name}",
                    detail=(f"Part {part} of {parts} · " if parts > 1 else "")
                    + f"about {item.effort_hours:g} h in all",
                    link=f"/goals/{goal_id}?tab=roadmap&view=path",
                )
            elif kind == "practise" and practice:
                pattern = practice[practice_i % len(practice)]
                practice_i += 1
                s = Session(
                    day=day,
                    start=begin,
                    end=end,
                    kind=kind,
                    concept_id=pattern.concept_id,
                    title=f"Practise: {pattern.name}",
                    detail=pattern.next_step
                    + (f" — start with {pattern.next_problems[0].title}" if pattern.next_problems else ""),
                    link=f"/goals/{goal_id}?tab=roadmap&view=problems",
                )
            elif kind == "interview":
                s = Session(
                    day=day,
                    start=begin,
                    end=end,
                    kind=kind,
                    title="Goal interview",
                    detail="Checks what you studied this week; the plan moves with what it shows",
                    link=f"/goals/{goal_id}?tab=interviews",
                )
            elif kind == "review":
                s = Session(
                    day=day,
                    start=begin,
                    end=end,
                    kind=kind,
                    title="Review",
                    detail="Say last week's answers out loud again — your question bank on Today",
                    link="/",
                )
            else:
                continue
            sessions.append(s)
            mix[kind] = mix.get(kind, 0) + 1
    for offset in range(DAYS_AHEAD):
        day = today + timedelta(days=offset)
        todays = [s for s in sessions if s.day == day]
        if todays:
            plan.append(TimetableDay(day=day, weekday=WEEKDAYS[day.weekday()], sessions=todays))
    return Timetable(
        days=days,
        start=start,
        session_minutes=session_minutes,
        sessions_per_week=per_week,
        hours_per_week=hours_per_week,
        plan=plan,
        mix=mix,
        note=pace_note,
    )


def ics(timetable: Timetable, *, title: str, stamp: datetime) -> str:
    """The timetable as a calendar file, in the student's local time."""

    def esc(text: str) -> str:
        return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")

    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//WePrepare//Follow Your Goal//EN", "CALSCALE:GREGORIAN"]
    for day in timetable.plan:
        for n, s in enumerate(day.sessions):
            begin = f"{s.day:%Y%m%d}T{s.start.replace(':', '')}00"
            end_day = s.day + timedelta(days=1) if s.end < s.start else s.day
            end = f"{end_day:%Y%m%d}T{s.end.replace(':', '')}00"
            lines += [
                "BEGIN:VEVENT",
                # Stable across downloads, so importing again updates, not duplicates.
                f"UID:{hashlib.sha1(f'{title}|{s.day}|{s.start}|{n}'.encode()).hexdigest()[:16]}@follow-your-goal",
                f"DTSTAMP:{stamp:%Y%m%dT%H%M%SZ}",
                f"DTSTART:{begin}",
                f"DTEND:{end}",
                f"SUMMARY:{esc(s.title)}",
                f"DESCRIPTION:{esc(s.detail + ' — ' + title)}",
                "END:VEVENT",
            ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


def dsa_share(mix: dict[str, Any]) -> float:
    """The goal's interview share for DSA: how much of the week is problems."""
    total = sum(float(v) for v in mix.values() if isinstance(v, int | float)) or 1.0
    return round(float(mix.get("dsa") or 0) / total, 2)


__all__ = [
    "LEVEL_NEEDS",
    "Pace",
    "Pattern",
    "ProblemSolving",
    "GapSummary",
    "ProblemRef",
    "Projects",
    "Session",
    "Step",
    "Timetable",
    "Topic",
    "TopicArea",
    "dsa_share",
    "learn_sequence",
    "ics",
    "order",
    "pace",
    "path",
    "problem_solving",
    "projects",
    "repo_labels",
    "strength_of",
    "timetable",
    "topics",
]
