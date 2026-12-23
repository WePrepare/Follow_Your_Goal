"""Candidate Profiling Agent — what has this student shown, and how sure are we?

Three kinds of evidence, never added together, because they are not the same
kind of thing:

* **Demonstrated** — M04's mastery, moved only by marked answers (interviews,
  vivas, group discussions). The only evidence that counts as proficiency.
  "Not tested" stays `None`, never 0 (platform Rule 2).
* **Claimed** — what the resume says (M01). Re-resolved here against today's
  graph, so a resume read before React was a concept still counts as claiming
  React. A claim is something to verify, never a level.
* **Practice** — problems solved per topic on LeetCode or Codeforces (M03).
  Real work, but not an answer anyone marked.

Plus what this goal's own interviews showed (held / missed per concept),
which the service passes in from the attempts it recorded.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta

from ai_core.identity import Principal
from ai_core.timeutil import as_utc, utcnow

from ..schemas import CandidateProfile, Evidence, SourceStatus
from ..upstreams import Reader, q, resolve_labels, unwrap
from ..wording import count as count_of

SE_FLOOR, SE_PRIOR = 0.30, 1.5
RECENT_DAYS = 28
CONTEXT_WORDS = {
    "skills_list": "listed in your skills",
    "project_tech": "used in a project",
    "experience_body": "used in work experience",
    "education": "in your coursework",
}


def _confidence(se_effective: float | None) -> float:
    if se_effective is None:
        return 0.0
    return round(max(0.0, min(1.0, 1 - (se_effective - SE_FLOOR) / (SE_PRIOR - SE_FLOOR))), 3)


def _when(value) -> datetime | None:  # noqa: ANN001
    if not value:
        return None
    try:
        return as_utc(datetime.fromisoformat(str(value).replace("Z", "+00:00")))
    except ValueError:
        return None


def gather(
    reader: Reader,
    who: Principal,
    concept_ids: set[str],
    *,
    attempt_results: dict[str, tuple[int, int]] | None = None,
    now: datetime | None = None,
) -> CandidateProfile:
    now = now or utcnow()
    cid = q(who.candidate_id or who.subject)
    evidence: dict[str, Evidence] = {c: Evidence(concept_id=c) for c in concept_ids}
    sources: list[SourceStatus] = []
    recent: dict[str, int] = {}

    # ── demonstrated: M04 ────────────────────────────────────────────────
    mastery = reader.get("M04", f"/v1/candidates/{cid}/mastery", who)
    if isinstance(mastery, dict):
        for row in mastery.get("measured") or []:
            concept = row.get("concept_id")
            if concept not in evidence:
                continue
            e = evidence[concept]
            e.state = str(row.get("state") or "not_tested")
            e.mastery_p = row.get("mastery_p")
            e.n_direct = int(row.get("n_direct") or 0)
            e.confidence = _confidence(row.get("se_effective"))
            e.last_evidence_at = _when(row.get("last_evidence_at"))
            e.stale = bool(row.get("stale"))
            if e.mastery_p is None and e.n_direct > 0:
                theta = float(row.get("theta") or 0.0)
                e.provisional_p = round(1 / (1 + math.exp(-max(-4, min(4, theta)))), 3)
        sources.append(
            SourceStatus(
                module="M04", name="Skill graph", ok=True, note=f"{len(mastery.get('measured') or [])} topics measured"
            )
        )
        trajectory = reader.get("M04", f"/v1/candidates/{cid}/trajectory", who)
        cutoff = now - timedelta(days=RECENT_DAYS)
        for series in (trajectory or {}).get("series") or [] if isinstance(trajectory, dict) else []:
            concept = series.get("concept_id")
            points = series.get("points") or []
            n_recent = sum(1 for p in points if (_when(p.get("observed_at")) or now) >= cutoff)
            if concept and n_recent:
                recent[concept] = n_recent
            if concept in evidence and len(points) >= 3:
                evidence[concept].trend = round(
                    float(points[-1].get("theta") or 0) - float(points[0].get("theta") or 0), 3
                )
    else:
        sources.append(
            SourceStatus(
                module="M04",
                name="Skill graph",
                ok=False,
                note="Proficiency can't be read until the skill graph is back.",
            )
        )

    # ── claimed: M01 ─────────────────────────────────────────────────────
    resumes = reader.get("M01", f"/v1/resumes/candidate/{cid}", who)
    if isinstance(resumes, list):
        active = [r for r in resumes if r.get("is_active")] or sorted(
            resumes, key=lambda r: str(r.get("created_at") or ""), reverse=True
        )[:1]
        claims: dict[str, set[str]] = {}
        for resume in active[:1]:
            context_of: dict[str, str] = {}
            for m in resume.get("skill_mentions") or []:
                words = CONTEXT_WORDS.get(str(m.get("context")), "on your resume")
                if m.get("concept_id"):
                    claims.setdefault(m["concept_id"], set()).add(words)
                if m.get("surface"):
                    context_of[str(m["surface"]).lower()] = words
            # Resolved against today's graph: a resume read before a concept
            # existed still claims it.
            labels = [
                *(resume.get("unresolved_skills") or []),
                *(s for s in resume.get("parsed_skills") or [] if s not in (resume.get("resolved_concepts") or {})),
            ]
            for label, concept in resolve_labels(reader, labels).items():
                if concept:
                    claims.setdefault(concept, set()).add(context_of.get(label.lower(), "on your resume"))
            for label, concept in (resume.get("resolved_concepts") or {}).items():
                claims.setdefault(concept, set()).add(context_of.get(label.lower(), "on your resume"))
        for concept, contexts in claims.items():
            if concept in evidence:
                evidence[concept].claimed = sorted(contexts)
        sources.append(
            SourceStatus(
                module="M01",
                name="Resume",
                ok=True,
                note=f"{len(claims)} skills claimed" if active else "no resume yet",
            )
        )
    else:
        sources.append(
            SourceStatus(module="M01", name="Resume", ok=False, note="Resume claims can't be read right now.")
        )

    # ── practice: M03 coding profiles ────────────────────────────────────
    profiles = unwrap(reader.get("M03", "/v1/coding-profiles", who))
    if isinstance(profiles, dict):
        tag_counts: dict[str, list[tuple[str, int]]] = {}
        # 2026-11-19: per topic AND difficulty where the platform says it
        # (Codeforces, by problem rating — M03 `tag_levels`); LeetCode gives a
        # topic's count but not its difficulty, and is kept as a total only.
        tag_levels: dict[str, list[tuple[str, dict[str, int]]]] = {}
        for p in profiles.get("profiles") or []:
            stats = p.get("stats") or {}
            platform = str(p.get("platform"))
            for row in stats.get("tag_levels") or []:
                if isinstance(row, dict) and row.get("tag"):
                    levels = {k: int(row.get(k) or 0) for k in ("solved", "easy", "medium", "hard")}
                    tag_levels.setdefault(str(row["tag"]), []).append((platform, levels))
            for key in ("topic_counts", "tag_counts"):
                raw = stats.get(key) or {}
                pairs = (
                    raw.items()
                    if isinstance(raw, dict)
                    else ((i.get("tag") or i.get("name"), i.get("count") or i.get("solved")) for i in raw)
                )
                for tag, count in pairs:
                    if tag and count:
                        tag_counts.setdefault(str(tag), []).append((platform, int(count)))
        resolved = resolve_labels(reader, sorted(set(tag_counts) | set(tag_levels)))
        for tag, concept in resolved.items():
            if concept in evidence:
                for platform, count in tag_counts.get(tag, []):
                    evidence[concept].practice.append(
                        f"{count_of(count, 'problem')} tagged “{tag}” on {platform.title()}"
                    )
                solved = evidence[concept].solved
                levelled = {platform for platform, _ in tag_levels.get(tag, [])}
                for platform, levels in tag_levels.get(tag, []):
                    row = solved.setdefault(platform, {"solved": 0, "easy": 0, "medium": 0, "hard": 0})
                    for k, v in levels.items():
                        row[k] += v
                for platform, count in tag_counts.get(tag, []):
                    if platform not in levelled:
                        row = solved.setdefault(platform, {"solved": 0})
                        row["solved"] += count
        sources.append(
            SourceStatus(
                module="M03",
                name="Coding profiles",
                ok=True,
                note=f"{count_of(len(tag_counts), 'topic')} practised" if tag_counts else "not linked",
            )
        )
    else:
        sources.append(
            SourceStatus(
                module="M03", name="Coding profiles", ok=False, note="Coding-profile practice can't be read right now."
            )
        )

    # ── projects: M03 repository analysis (2026-11-19) ──────────────────
    # What each analysed repository SHOWS — languages, frameworks, tests, CI,
    # a Dockerfile — for the goal's project gaps. None when M03 did not
    # answer, so the plan can fall back to what it read last time.
    body = unwrap(reader.get("M03", "/v1/repos", who))
    repos = (
        [r for r in body.get("repos") or [] if isinstance(r, dict) and r.get("status") == "ready"]
        if isinstance(body, dict)
        else None
    )

    # ── assessments: M06 ─────────────────────────────────────────────────
    sessions = reader.get("M06", f"/v1/interviews/by-candidate/{cid}?limit=80", who)
    sources.append(
        SourceStatus(
            module="M06",
            name="Interviews",
            ok=isinstance(sessions, list),
            note=f"{len(sessions)} interviews"
            if isinstance(sessions, list)
            else "Interview history can't be read right now.",
        )
    )
    for concept, (held, missed) in (attempt_results or {}).items():
        if concept in evidence:
            evidence[concept].held, evidence[concept].missed = held, missed

    return CandidateProfile(
        candidate_id=who.candidate_id or who.subject,
        evidence=evidence,
        sources=sources,
        recent_answers=recent,
        sessions=sessions if isinstance(sessions, list) else [],
        repos=repos,
        gathered_at=now,
    )
