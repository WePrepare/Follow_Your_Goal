"""Goal Change Impact Agent — what a change does before it is made.

Given the goal as it is and the goal as it would be (a different role, a
different stack, a different target), it reports:

    introduced     competencies the change adds
    removed        competencies no longer needed (their evidence is KEPT in
                   M04: removing a concept from a goal never deletes a mark)
    preserved      competencies in both, with how much evidence they carry
    transferable   new competencies whose prerequisites are already shown —
                   the part of the new work that will come faster
    reweighted     competencies in both whose share moved noticeably
and the knock-on: readiness before and after, hours of work before and
after, milestones, the interview mix, and how many questions the bank holds
for the new graph. Every list item says why; the explanation says it in
sentences, which is what the student approves or rejects.
"""

from __future__ import annotations

from ..schemas import CandidateProfile, GoalGraph, Impact, Readiness, Roadmap

REWEIGHT_SHARE = 0.25
#: A role or stack change always waits for the student's approval. A target
#: change waits from this many introduced or removed core competencies; below
#: it, it is applied at once.
SIGNIFICANT_CHANGES = 3


def _has_evidence(profile: CandidateProfile, cid: str) -> bool:
    e = profile.evidence.get(cid)
    return bool(e and (e.n_direct or e.claimed or e.practice))


def compare(
    kind: str,
    *,
    before: GoalGraph,
    after: GoalGraph,
    profile: CandidateProfile,
    roadmap_before: Roadmap,
    roadmap_after: Roadmap,
    readiness_before: Readiness,
    readiness_after: Readiness,
    mix_before: dict,
    mix_after: dict,
    questions_before: dict,
    questions_after: dict,
    label_before: str,
    label_after: str,
) -> Impact:
    b = {n.concept_id: n for n in before.nodes}
    a = {n.concept_id: n for n in after.nodes}
    statuses = {i.concept_id: i.status for i in roadmap_after.items}

    def row(n, why: str) -> dict:  # noqa: ANN001
        return {
            "concept_id": n.concept_id,
            "name": n.name,
            "area": n.area,
            "tier": n.tier,
            "why": why,
            "evidence": _has_evidence(profile, n.concept_id),
        }

    introduced = [row(n, n.because) for cid, n in a.items() if cid not in b]
    removed = [row(n, "Not needed for " + label_after) for cid, n in b.items() if cid not in a]
    preserved = [row(n, "Needed either way") for cid, n in a.items() if cid in b]
    transferable = []
    for cid, n in a.items():
        if cid in b or not n.prerequisites:
            continue
        ready = [p for p in n.prerequisites if statuses.get(p) == "demonstrated"]
        kept = [p for p in n.prerequisites if p in b]
        if ready or (kept and len(kept) == len(n.prerequisites)):
            names = ", ".join(a[p].name for p in (ready or kept)[:3] if p in a)
            transferable.append(row(n, f"Builds on {names}, which you keep"))
    reweighted = []
    for cid, n in a.items():
        if cid in b and b[cid].weight and abs(n.weight - b[cid].weight) / b[cid].weight >= REWEIGHT_SHARE:
            direction = "more" if n.weight > b[cid].weight else "less"
            reweighted.append(row(n, f"Counts {direction} in the new goal"))
    evidence_kept = sum(1 for r in preserved if r["evidence"])
    evidence_removed = sum(1 for r in removed if r["evidence"])

    core_changes = sum(1 for r in introduced + removed if r["tier"] in ("core", "stack"))
    explanation = [
        f"{_n(len(preserved), 'competency stays', 'competencies stay')}, "
        f"{evidence_kept} of them with evidence you have already earned.",
    ]
    if introduced:
        if not transferable:
            builds = ""
        elif len(introduced) == 1:
            builds = ", and it builds on what you already have, so it should come faster"
        else:
            builds = (
                f"; {_n(len(transferable), 'of those builds', 'of those build')} on what you already have,"
                " so they should come faster"
            )
        explanation.append(f"{_n(len(introduced), 'is new', 'are new')}{builds}.")
    if removed:
        explanation.append(
            f"{_n(len(removed), 'drops', 'drop')} out of this goal. Nothing you have shown is deleted"
            + (f" — {evidence_removed} of them keep their marks in your skill graph" if evidence_removed else "")
            + "."
        )
    explanation.append(
        f"Readiness {readiness_before.score:.0f}% → {readiness_after.score:.0f}%; "
        f"work left {roadmap_before.total_hours:.0f} h → {roadmap_after.total_hours:.0f} h."
    )
    if mix_before != mix_after:
        explanation.append("The goal's interviews change their mix to match (old attempts keep their own version).")
    headline = {
        "role": f"Changing the goal from {label_before} to {label_after}",
        "stack": f"Changing the stack: {label_before} → {label_after}",
        "target": f"Changing the target: {label_before} → {label_after}",
    }.get(kind, f"{label_before} → {label_after}")
    return Impact(
        kind=kind,
        headline=headline,
        introduced=introduced,
        removed=removed,
        preserved=preserved,
        transferable=transferable,
        reweighted=reweighted,
        evidence_kept=evidence_kept,
        milestones_before=[m.model_dump(mode="json") for m in roadmap_before.milestones],
        milestones_after=[m.model_dump(mode="json") for m in roadmap_after.milestones],
        interview_before=mix_before,
        interview_after=mix_after,
        questions_before=questions_before,
        questions_after=questions_after,
        readiness_before=readiness_before.score,
        readiness_after=readiness_after.score,
        hours_before=roadmap_before.total_hours,
        hours_after=roadmap_after.total_hours,
        explanation=explanation,
        # The page shows a role or stack change "before anything moves", so both always wait, however small.
        significant=kind in ("role", "stack") or core_changes >= SIGNIFICANT_CHANGES,
    )


def _n(count: int, one: str, many: str) -> str:
    """ "1 is new", "3 are new": the count with its verb agreeing."""
    return f"{count} {one if count == 1 else many}"
