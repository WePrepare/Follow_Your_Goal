"""Roadmap Planning Agent — a plan recalculated from evidence, not a checklist.

For every competency in the goal's graph it keeps: current and target
proficiency, the gap, a priority with its reasons, prerequisites (and which
are not in place yet), estimated effort, status, assessment confidence and
when it was last evaluated. Then it orders the work — prerequisites first,
highest priority first among what is free to start — and cuts it into
milestones sized to the student's weekly hours, dated, and checked against
the deadline.

Every number is arithmetic over evidence another module holds, so the same
evidence always gives the same plan, and a change in the plan can always be
traced to a change in the evidence or in the goal.

Status, in the student's words:
    demonstrated   shown in marked answers at or above the target
    in_progress    shown, below the target
    gap            shown below "needs work", or missed repeatedly
    claimed        on the resume or practised, never marked — verify it
    studied        the student marked it studied — waiting for a re-check
    not_started    no evidence of any kind
"""

from __future__ import annotations

import math
from datetime import date, timedelta

from ai_core.timeutil import utcnow

from ..schemas import LEVELS, CandidateProfile, Evidence, GoalGraph, Milestone, Roadmap, RoadmapItem

#: Hours to learn a concept from nothing, by its level in M04's graph.
LEVEL_HOURS = {"foundational": 3.0, "intermediate": 5.0, "advanced": 8.0}
#: What is left of that when there is already something to build on.
REMAINING = {"not_started": 1.0, "claimed": 0.55, "studied": 0.3, "gap": 0.85}
TIER_EFFORT = {"core": 1.0, "stack": 1.0, "supporting": 0.6, "foundation": 0.6}
#: Below this many hours a milestone is not worth naming.
MIN_MILESTONE_HOURS = 6.0
#: More than this and a milestone stops being a checkpoint and becomes a list:
#: a 500-hour goal is ten phases, not forty fortnights.
MAX_MILESTONES = 10
WEAK_P = 0.45


def target_for(tier: str, level: str) -> float:
    p = LEVELS[level]["p"]
    if tier in ("supporting",):
        return round(min(p, 0.56), 2)
    if tier == "foundation":
        return round(min(p, 0.52), 2)
    return p


def current_of(e: Evidence) -> float | None:
    if e.mastery_p is not None:
        return float(e.mastery_p)
    if e.provisional_p is not None:
        return float(e.provisional_p)
    return None


def status_of(e: Evidence, target: float, mark: str | None, gap: bool) -> str:
    current = current_of(e)
    if current is not None and e.mastery_p is not None and current >= target and not gap:
        return "demonstrated"
    if gap or (e.mastery_p is not None and e.mastery_p < WEAK_P and e.n_direct >= 2):
        return "gap"
    if mark == "studied":
        return "studied"
    if current is not None:
        return "in_progress"
    if e.claimed or e.practice:
        return "claimed"
    return "not_started"


def plan(
    graph: GoalGraph,
    profile: CandidateProfile,
    *,
    level: str,
    deadline: date | None,
    hours_per_week: float,
    marks: dict[str, str] | None = None,
    gaps: dict[str, str] | None = None,
    today: date | None = None,
) -> Roadmap:
    marks = marks or {}
    gaps = gaps or {}
    today = today or utcnow().date()
    by_id = {n.concept_id: n for n in graph.nodes}
    top_weight = max((n.weight for n in graph.nodes), default=1.0) or 1.0

    statuses: dict[str, str] = {}
    targets: dict[str, float] = {}
    for n in graph.nodes:
        e = profile.evidence.get(n.concept_id) or Evidence(concept_id=n.concept_id)
        targets[n.concept_id] = target_for(n.tier, level)
        statuses[n.concept_id] = status_of(e, targets[n.concept_id], marks.get(n.concept_id), n.concept_id in gaps)

    # "Skip for now": still open, but last in the plan, and nothing that builds on it waits for it.
    skipped = {c for c, mark in marks.items() if mark == "skip" and statuses.get(c) not in (None, "demonstrated")}

    # A gap's prerequisites that are not in place are its likely root causes:
    # they rise with it, because re-learning on a missing foundation fails again.
    roots: dict[str, str] = {}
    for cid in gaps:
        node = by_id.get(cid)
        for p in node.prerequisites if node else ():
            if statuses.get(p) != "demonstrated":
                roots.setdefault(p, node.name)

    items: list[RoadmapItem] = []
    for n in graph.nodes:
        cid = n.concept_id
        e = profile.evidence.get(cid) or Evidence(concept_id=cid)
        status, target = statuses[cid], targets[cid]
        current = current_of(e)
        waiting = [
            p
            for p in n.prerequisites
            if statuses.get(p) not in ("demonstrated",)
            and p not in skipped
            and by_id[p].tier in ("core", "stack", "foundation")
        ]
        why: list[str] = [n.because]
        if status == "demonstrated":
            gap = 0.0
        elif status == "in_progress":
            gap = max(0.0, (target - (current or 0)) / target)
        else:
            gap = {"gap": 1.0, "not_started": 1.0, "claimed": 0.6, "studied": 0.35}[status]

        open_dependents = [d for d in n.dependents if statuses.get(d) != "demonstrated"]
        unlock = min(2.0, 1.0 + 0.15 * len(open_dependents))
        boost = 1.0
        if cid in gaps:
            boost *= 1.5
            why.append(gaps[cid])
        if cid in roots:
            boost *= 1.4
            why.append(f"Likely root cause of your gap in {roots[cid]}")
        if n.asked_in:
            why.append(f"Asked for in {n.asked_in} of {graph.postings} postings for this role")
        if open_dependents:
            why.append(
                "Unlocks "
                + ", ".join(by_id[d].name for d in open_dependents[:3])
                + (f" and {len(open_dependents) - 3} more" if len(open_dependents) > 3 else "")
            )
        if deadline and (deadline - today).days <= 28 and n.tier in ("core", "stack"):
            boost *= 1.2
            why.append("Core to the role, and the deadline is close")
        if waiting:
            boost *= 0.75
        if n.shared_with:
            boost *= 1.1
            why.append("Also counts for " + ", ".join(n.shared_with))
        priority = (n.weight / top_weight) * gap * unlock * boost
        if cid in skipped:
            priority = 0.0
            why.insert(1, "You set it aside for now, so it comes last")

        if status == "demonstrated":
            effort = 0.0
            why.append("Already shown at your target")
        else:
            base = LEVEL_HOURS.get(n.level, 5.0) * TIER_EFFORT.get(n.tier, 1.0)
            if status == "in_progress":
                left = max(0.25, gap)
            else:
                left = REMAINING[status]
            prereqs_ready = n.prerequisites and not waiting and not skipped.intersection(n.prerequisites)
            effort = base * left * (0.75 if prereqs_ready else 1.0)
            if prereqs_ready:
                why.append("What it builds on is already in place, so it should come faster")
            if status == "claimed":
                why.append(
                    "Your " + ("resume " if e.claimed else "practice ") + "says you know it — prove it in an interview"
                )
            if status == "studied":
                why.append("You marked it studied — the next interview will check it")
        items.append(
            RoadmapItem(
                concept_id=cid,
                name=n.name,
                area=n.area,
                tier=n.tier,
                status=status,
                current=round(current, 3) if current is not None else None,
                target=target,
                gap=round(gap, 3),
                priority=priority,
                band="low",
                effort_hours=round(effort, 1),
                confidence=e.confidence,
                last_evaluated=e.last_evidence_at,
                prerequisites=n.prerequisites,
                waiting_on=waiting,
                shared_with=n.shared_with,
                why=why,
                reassess=status == "studied" or (cid in gaps and marks.get(cid) == "studied"),
                skipped=cid in skipped,
            )
        )

    top = max((i.priority for i in items), default=1.0) or 1.0
    for i in items:
        i.priority = round(100 * i.priority / top, 1)
        i.band = "high" if i.priority >= 55 else "medium" if i.priority >= 25 else "low"
        if i.concept_id in gaps and not i.skipped:
            # A gap you keep missing is never left in the middle of the list.
            i.band = "high"
            i.priority = max(i.priority, 55.0)

    # Order: prerequisites first, then priority among what is free to start.
    open_ids = {i.concept_id for i in items if i.status != "demonstrated"}
    by_item = {i.concept_id: i for i in items}
    order = _topo(graph, open_ids, key=lambda c: -by_item[c].priority, aside=skipped)
    milestones, total = _milestones(order, by_item, graph, hours_per_week, deadline, today)
    items.sort(key=lambda i: (i.status == "demonstrated", i.milestone or 99, -i.priority))

    weeks_left = available = None
    if deadline:
        weeks_left = max(0.0, (deadline - today).days / 7)
        available = round(weeks_left * hours_per_week, 1)
    if not open_ids:
        feasibility, note = (
            "done",
            "Every competency is at your target. Keep it fresh with a goal interview now and then.",
        )
    elif available is None:
        weeks = math.ceil(total / max(hours_per_week, 1))
        feasibility = "open"
        note = f"About {total:.0f} hours of work: roughly {weeks} weeks at {hours_per_week:g} hours a week."
    elif total <= available:
        feasibility = "on_track"
        note = f"{total:.0f} hours of work, {available:.0f} available before your deadline."
    elif total <= available * 1.25:
        feasibility = "tight"
        note = (
            f"{total:.0f} hours of work and {available:.0f} available — tight. Start with the "
            "high-priority items; the low ones can wait."
        )
    else:
        feasibility = "over"
        # 24 Dec audit, A40: lead with what fits, never "about 112 hours a week would fit it".
        note = (
            f"About {available:.0f} hours fit before your deadline, so the plan starts with what matters most "
            "for it. The rest comes after, or you can move the date."
        )
    return Roadmap(
        items=items,
        milestones=milestones,
        total_hours=round(total, 1),
        available_hours=available,
        weeks_left=round(weeks_left, 1) if weeks_left is not None else None,
        feasibility=feasibility,
        feasibility_note=note,
        generated_at=utcnow(),
    )


def _topo(graph: GoalGraph, subset: set[str], key, aside: set[str] | frozenset = frozenset()) -> list[str]:  # noqa: ANN001
    """Prerequisites first, then by `key`. Nothing waits for what is set `aside`."""
    prereqs = {n.concept_id: [p for p in n.prerequisites if p in subset and p not in aside] for n in graph.nodes}
    indegree = {c: len(prereqs.get(c, [])) for c in subset}
    dependents: dict[str, list[str]] = {}
    for c in subset:
        for p in prereqs.get(c, []):
            dependents.setdefault(p, []).append(c)
    ready = sorted((c for c, d in indegree.items() if d == 0), key=key)
    out: list[str] = []
    while ready:
        node = ready.pop(0)
        out.append(node)
        for d in dependents.get(node, []):
            indegree[d] -= 1
            if indegree[d] == 0:
                ready.append(d)
        ready.sort(key=key)
    out.extend(c for c in sorted(subset, key=key) if c not in out)
    return out


def _milestones(order, by_item, graph, hours_per_week, deadline, today):  # noqa: ANN001
    planned = sum(by_item[c].effort_hours for c in order)
    chunk = max(MIN_MILESTONE_HOURS, hours_per_week * 2, planned / MAX_MILESTONES)
    milestones: list[Milestone] = []
    current: list[str] = []
    hours = 0.0
    elapsed = 0.0
    total = 0.0

    def close() -> None:
        nonlocal current, hours, elapsed
        if not current:
            return
        areas: dict[str, float] = {}
        for c in current:
            areas[by_item[c].area] = areas.get(by_item[c].area, 0) + by_item[c].effort_hours + 0.1
        ranked = sorted(areas, key=lambda a: -areas[a])
        names = [graph.areas.get(a, {}).get("short", a) for a in ranked[:2]]
        index = len(milestones) + 1
        start = elapsed / max(hours_per_week, 1)
        elapsed += hours
        end = elapsed / max(hours_per_week, 1)
        due = today + timedelta(days=round(end * 7)) if hours_per_week else None
        if deadline and due and due > deadline:
            due = deadline
        first = by_item[current[0]].name
        milestones.append(
            Milestone(
                index=index,
                title=f"{' and '.join(names)}: {first}" + (f" and {len(current) - 1} more" if len(current) > 1 else ""),
                areas=ranked,
                concepts=list(current),
                hours=round(hours, 1),
                starts_week=int(start) + 1,
                ends_week=max(int(math.ceil(end)), int(start) + 1),
                due=due,
            )
        )
        for c in current:
            by_item[c].milestone = index
        current, hours = [], 0.0

    # A milestone closes once it holds a chunk's worth, never before: every
    # closed one is at least `chunk`, so there are at most planned / chunk
    # of them — MAX_MILESTONES. Closing BEFORE an item that would overflow
    # left milestones short and made 11 out of a 10-chunk plan (live run,
    # 2026-11-13).
    for cid in order:
        item = by_item[cid]
        current.append(cid)
        hours += item.effort_hours
        total += item.effort_hours
        if hours >= chunk:
            close()
    close()
    return milestones, total
