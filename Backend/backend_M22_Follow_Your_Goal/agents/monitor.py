"""Progress Monitoring Agent — how close is the goal, and what is stuck?

Readiness is NOT tasks ticked. Each competency earns credit for what was
demonstrated against its target, discounted by how sure the measurement is;
a resume claim earns a little (it is a lead, not a level), a "studied" mark a
little less, and nothing earns nothing. The score is the goal-weighted sum,
and every part of it is reported beside it: how much is demonstrated, in
progress, only claimed, and not assessed at all — so 40% "with half the role
never assessed" reads differently from 40% "assessed, and below target".

Gaps are detected from evidence, three ways:
    repeated_misses   two or more answers on it fell short in goal interviews
    weak              M04 holds it at "needs work" after two or more answers
    slipping          its estimate has fallen across three or more answers
and each gap names its likely root causes: prerequisites inside the goal that
are themselves not demonstrated.
"""

from __future__ import annotations

from datetime import datetime
from urllib.parse import quote

from ..schemas import CandidateProfile, Evidence, Gap, GoalGraph, Readiness, Roadmap

CREDIT_CLAIMED = 0.15
CREDIT_STUDIED = 0.10
CREDIT_EMERGING = 0.5
SLIPPING_THETA = -0.35


def readiness(graph: GoalGraph, profile: CandidateProfile, roadmap: Roadmap) -> Readiness:
    items = {i.concept_id: i for i in roadmap.items}
    weighted = [(n, items[n.concept_id]) for n in graph.nodes if n.concept_id in items and n.tier != "foundation"]
    total = sum(n.weight for n, _ in weighted) or 1.0
    score = shown = moving = claimed = unassessed = conf = 0.0
    by_area: dict[str, dict] = {}
    for n, item in weighted:
        e = profile.evidence.get(n.concept_id) or Evidence(concept_id=n.concept_id)
        if item.status == "demonstrated":
            credit = 0.7 + 0.3 * e.confidence
            shown += n.weight
        elif item.current is not None:
            ratio = min(1.0, item.current / item.target)
            credit = ratio * (CREDIT_EMERGING if e.mastery_p is None else 0.7 + 0.3 * e.confidence)
            moving += n.weight
        elif item.status == "claimed":
            credit = CREDIT_CLAIMED
            claimed += n.weight
        elif item.status == "studied":
            credit = CREDIT_STUDIED
            unassessed += n.weight
        else:
            credit = 0.0
            unassessed += n.weight
        score += n.weight * credit
        conf += n.weight * e.confidence
        area = by_area.setdefault(n.area, {"weight": 0.0, "score": 0.0, "demonstrated": 0, "total": 0})
        area["weight"] += n.weight
        area["score"] += n.weight * credit
        area["total"] += 1
        area["demonstrated"] += item.status == "demonstrated"
    for area_id, a in by_area.items():
        a["readiness"] = round(100 * a["score"] / (a["weight"] or 1), 1)
        a["name"] = graph.areas.get(area_id, {}).get("short", area_id)
        del a["score"]
        a["weight"] = round(a["weight"] / total, 3)

    foundations = [
        i
        for i in roadmap.items
        if i.tier == "foundation" or i.concept_id in {p for i2 in roadmap.items for p in i2.prerequisites}
    ]
    in_place = sum(1 for i in foundations if i.status == "demonstrated")
    prereq_share = in_place / len(foundations) if foundations else 1.0

    pct = lambda x: round(100 * x / total, 1)  # noqa: E731
    explanation = [
        f"{pct(shown):.0f}% of the role's weight is demonstrated at your target in marked answers.",
    ]
    if moving:
        explanation.append(f"{pct(moving):.0f}% is measured but below target, and counts in proportion.")
    if claimed:
        explanation.append(
            f"{pct(claimed):.0f}% is only claimed (resume or practice):"
            " it counts a little until an interview checks it."
        )
    if unassessed:
        explanation.append(
            f"{pct(unassessed):.0f}% has not been assessed yet and counts nothing — not zero skill, just no evidence."
        )
    weakest_area = min(by_area.items(), key=lambda kv: (kv[1]["readiness"], -kv[1]["weight"]), default=None)
    if weakest_area and weakest_area[1]["weight"] > 0.05:
        explanation.append(f"Furthest behind: {weakest_area[1]['name']} at {weakest_area[1]['readiness']:.0f}%.")
    return Readiness(
        score=round(100 * score / total, 1),
        demonstrated=pct(shown),
        in_progress=pct(moving),
        claimed=pct(claimed),
        unassessed=pct(unassessed),
        confidence=round(conf / total, 3),
        prerequisites_in_place=round(100 * prereq_share, 1),
        by_area=by_area,
        explanation=explanation,
    )


def detect_gaps(graph: GoalGraph, profile: CandidateProfile, statuses: dict[str, str]) -> list[Gap]:
    gaps: list[Gap] = []
    for n in graph.nodes:
        e = profile.evidence.get(n.concept_id)
        if e is None:
            continue
        kind = detail = None
        if e.missed >= 2 and e.missed > e.held:
            kind, detail = "repeated_misses", f"Fell short in {e.missed} goal-interview answers (held up in {e.held})"
        elif e.mastery_p is not None and e.mastery_p < 0.45 and e.n_direct >= 2:
            kind, detail = "weak", f"Needs work after {e.n_direct} marked answers"
        elif e.trend is not None and e.trend <= SLIPPING_THETA and e.n_direct >= 3:
            kind, detail = "slipping", "Your answers on it have got weaker lately"
        if kind is None:
            continue
        roots = [
            graph.node(p).name
            for p in n.prerequisites  # type: ignore[union-attr]
            if statuses.get(p) != "demonstrated" and graph.node(p)
        ]
        gaps.append(
            Gap(
                concept_id=n.concept_id,
                name=n.name,
                kind=kind,
                detail=detail,
                root_causes=roots[:3],
                since=e.last_evidence_at,
            )
        )
    gaps.sort(key=lambda g: (-graph.node(g.concept_id).weight, g.name))  # type: ignore[union-attr]
    return gaps


def strongest(graph: GoalGraph, roadmap: Roadmap, n: int = 5) -> list[dict]:
    shown = [i for i in roadmap.items if i.current is not None and i.tier != "foundation"]
    shown.sort(key=lambda i: (-(i.current or 0), -i.confidence))
    return [
        {"concept_id": i.concept_id, "name": i.name, "current": i.current, "target": i.target, "area": i.area}
        for i in shown[:n]
        if (i.current or 0) >= 0.5
    ]


def weakest(graph: GoalGraph, roadmap: Roadmap, n: int = 5) -> list[dict]:
    weights = {x.concept_id: x.weight for x in graph.nodes}
    measured = [i for i in roadmap.items if i.current is not None and i.status != "demonstrated"]
    measured.sort(key=lambda i: (i.current or 0) - 0.3 * weights.get(i.concept_id, 0) * 10)
    return [
        {
            "concept_id": i.concept_id,
            "name": i.name,
            "current": i.current,
            "target": i.target,
            "area": i.area,
            "status": i.status,
        }
        for i in measured[:n]
    ]


def pending_prerequisites(roadmap: Roadmap, n: int = 6) -> list[dict]:
    blocking: dict[str, list[str]] = {}
    names = {i.concept_id: i.name for i in roadmap.items}
    for i in roadmap.items:
        if i.band != "low" and i.status != "demonstrated":
            for p in i.waiting_on:
                blocking.setdefault(p, []).append(i.name)
    ranked = sorted(blocking.items(), key=lambda kv: -len(kv[1]))
    return [
        {"concept_id": c, "name": names.get(c, c), "blocks": blocked[:4], "count": len(blocked)}
        for c, blocked in ranked[:n]
    ]


def alignment(graph: GoalGraph, profile: CandidateProfile) -> dict:
    """How much of the last four weeks' practice landed on this goal."""
    total = sum(profile.recent_answers.values())
    if not total:
        return {"score": None, "answers": 0, "on_goal": 0, "note": "No marked answers in the last four weeks yet."}
    ids = graph.ids()
    on_goal = sum(v for c, v in profile.recent_answers.items() if c in ids)
    score = round(100 * on_goal / total, 1)
    note = f"{on_goal} of your {total} marked answers in the last four weeks were on this goal's topics." + (
        " Most of your practice is going elsewhere." if score < 40 else ""
    )
    return {"score": score, "answers": total, "on_goal": on_goal, "note": note}


def practise_link(concept_id: str, name: str) -> str:
    """The mock interview on one topic. Encoded: "Arrays & Hashing" was cut at the "&"."""
    return f"/mock?focus={quote(concept_id, safe=':')}&label={quote(name, safe='')}"


def next_action(graph: GoalGraph, roadmap: Roadmap, gaps: list[Gap], attempts: int, goal_id: str) -> dict:
    # What the student set aside is never the thing to do next, unless nothing else is left.
    aside = {i.concept_id for i in roadmap.items if i.skipped}
    gaps = [g for g in gaps if g.concept_id not in aside]
    if roadmap.feasibility == "done":
        return {
            "kind": "maintain",
            "title": "Keep it fresh",
            "body": "Everything is at target. Sit a goal interview every week or two to keep it that way.",
            "link": f"/goals/{goal_id}?tab=interviews",
        }
    if attempts == 0:
        return {
            "kind": "baseline",
            "title": "Take your first goal interview",
            "body": "A baseline across the role's areas tells the plan where you really stand.",
            "link": f"/goals/{goal_id}?tab=interviews&start=default",
        }
    if gaps:
        g = gaps[0]
        first = f" Start with {g.root_causes[0]}, which it builds on." if g.root_causes else ""
        return {
            "kind": "gap",
            "title": f"Close the gap in {g.name}",
            "body": f"{g.detail}.{first}",
            "concept_id": g.concept_id,
            "link": practise_link(g.concept_id, g.name),
        }
    if roadmap.feasibility == "over":
        return {
            "kind": "plan",
            "title": "Your plan doesn't fit the time",
            "body": roadmap.feasibility_note,
            "link": f"/goals/{goal_id}?tab=settings",
        }
    open_items = [i for i in roadmap.items if i.status != "demonstrated" and not i.waiting_on]
    if not open_items:
        open_items = [i for i in roadmap.items if i.status != "demonstrated"]
    top = max(open_items, key=lambda i: i.priority)
    verb = {"claimed": "Prove", "studied": "Check", "in_progress": "Push", "gap": "Fix"}.get(top.status, "Start")
    return {
        "kind": "practise",
        "title": f"{verb} {top.name}",
        "body": "; ".join(top.why[:2]) + ".",
        "concept_id": top.concept_id,
        "link": practise_link(top.concept_id, top.name),
    }


def time_invested(profile: CandidateProfile, attempt_sessions: set[str], graph: GoalGraph) -> dict:
    minutes = 0.0
    for s in profile.sessions:
        if str(s.get("id")) not in attempt_sessions:
            continue
        start, end = s.get("started_at"), s.get("ended_at")
        try:
            if start and end:
                minutes += (datetime.fromisoformat(str(end)) - datetime.fromisoformat(str(start))).total_seconds() / 60
        except ValueError:
            continue
    ids = graph.ids()
    answers = sum(v for c, v in profile.recent_answers.items() if c in ids)
    return {
        "goal_interviews": len(attempt_sessions),
        "interview_minutes": round(minutes),
        "answers_last_4_weeks": answers,
    }
