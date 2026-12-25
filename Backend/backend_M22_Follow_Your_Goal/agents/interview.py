"""Interview Intelligence Agent — goal-aware interviews, and fixed ones.

A configuration says what an interview on this goal covers: a mix of areas
(20% Frontend, 25% Backend…), a mode, a difficulty and a length. It is
VERSIONED: editing the mix writes version 2 and leaves version 1's attempts
comparable with each other.

A blueprint is what M06 plans from. It is deterministic in the part that
must be repeatable and adaptive in the part that should not be:

* **Repeatable**: how many questions each area gets. Fixed by the mix and the
  length (largest remainder), so every attempt under one configuration
  version has the same distribution — the comparison stays fair.
* **Adaptive**: which concepts inside an area are asked. Ordered by the
  roadmap's priority (gaps first), rotated between attempts so the same few
  questions are not asked every time, and limited to concepts the question
  bank actually holds in that track.
"""

from __future__ import annotations

from ..catalogue import Catalogue
from ..schemas import Blueprint, BlueprintSegment, GoalGraph, Roadmap

MODES = {
    "role": "The role's interview: every area at its share.",
    "domain": "One area in depth.",
    "technology": "Only the technologies you pick.",
    "weakness": "Your weakest competencies, and what they stand on.",
    "comprehensive": "Every area, at least one question each — a full assessment.",
    "difficulty": "The role's mix, pitched harder or easier.",
}
DIFFICULTY_TO_M06 = {"easier": "practice", "standard": "mock", "harder": "final_boss"}
#: M06's own pricing (planner.py): warm-up 10% (max 4), closing 10% (2..5),
#: two minutes a question. Kept equal so the blueprint's count is what M06 asks.
MINUTES_PER_QUESTION = 2.0
#: M05's `only_concepts` takes at most eight.
CONCEPTS_PER_SEGMENT = 8


def usable_minutes(minutes: int) -> float:
    warmup = min(4.0, round(minutes * 0.10, 1))
    closing = min(5.0, max(2.0, round(minutes * 0.10, 1)))
    return max(0.0, minutes - warmup - closing)


def question_count(minutes: int) -> int:
    return max(1, int(usable_minutes(minutes) // MINUTES_PER_QUESTION))


def largest_remainder(shares: dict[str, float], total: int, *, floor_one: bool = False) -> dict[str, int]:
    """Integer counts summing to `total`, as close to `shares` as integers allow."""
    if not shares or total <= 0:
        return {k: 0 for k in shares}
    norm = sum(shares.values()) or 1.0
    exact = {k: total * v / norm for k, v in shares.items()}
    counts = {k: int(v) for k, v in exact.items()}
    if floor_one:
        for k in counts:
            counts[k] = max(1, counts[k])
    left = total - sum(counts.values())
    for k in sorted(exact, key=lambda k: (-(exact[k] - int(exact[k])), k)):
        if left <= 0:
            break
        counts[k] += 1
        left -= 1
    while left < 0:  # floor_one over-allocated: take from the largest
        k = max(counts, key=lambda k: (counts[k], k))
        counts[k] -= 1
        left += 1
    return counts


def default_mix(catalogue: Catalogue, role_id: str, override: dict | None = None) -> dict[str, int]:
    weights = dict(override or catalogue.role(role_id).areas)
    return {k: v for k, v in largest_remainder(weights, 100).items() if v > 0}


def validate_mix(catalogue: Catalogue, mix: dict) -> dict[str, int]:
    clean = {str(k): int(v) for k, v in mix.items() if int(v) > 0}
    unknown = [k for k in clean if k not in catalogue.areas]
    if unknown:
        raise ValueError(f"Unknown area: {', '.join(unknown)}.")
    if not clean:
        raise ValueError("Give at least one area a share.")
    total = sum(clean.values())
    if total != 100:
        clean = largest_remainder({k: float(v) for k, v in clean.items()}, 100)
    return {k: v for k, v in clean.items() if v > 0}


def _area_concepts(graph: GoalGraph, roadmap: Roadmap | None, area: str) -> list[str]:
    priority = {i.concept_id: i for i in (roadmap.items if roadmap else [])}
    members = [
        n
        for n in graph.nodes
        if area in n.areas
        and (n.tier != "foundation" or (priority.get(n.concept_id) and priority[n.concept_id].status == "gap"))
    ]

    def rank(n) -> tuple:  # noqa: ANN001
        item = priority.get(n.concept_id)
        return (-(item.priority if item else n.weight * 100), n.name)

    return [n.concept_id for n in sorted(members, key=rank)]


def _pick(concepts: list[str], held: set[str] | None, rotation: int, gaps: set[str] | frozenset = frozenset()):
    """Up to eight, from the top of the priority order, rotated per attempt so
    a repeated configuration does not ask the same eight every time. The gaps
    stay in front on every attempt; only what follows them rotates."""
    usable = [c for c in concepts if held is None or c in held] or concepts
    lead = [c for c in usable if c in gaps][:CONCEPTS_PER_SEGMENT]
    room = CONCEPTS_PER_SEGMENT - len(lead)
    window = [c for c in usable if c not in gaps][: room + 4]
    if len(window) > room and rotation:
        shift = (rotation * 3) % len(window)
        window = window[shift:] + window[:shift]
    return [*lead, *window[:room]]


def _track_for(catalogue: Catalogue, area: str, concepts: list[str], tracks: dict[str, set[str]] | None) -> str:
    home = catalogue.areas[area].track
    if not tracks or set(concepts) & tracks.get(home, set()):
        return home
    best = max(tracks, key=lambda t: (len(set(concepts) & tracks[t]), t == home), default=home)
    return best if set(concepts) & tracks.get(best, set()) else home


def blueprint(
    catalogue: Catalogue,
    *,
    config: dict,
    graph: GoalGraph,
    roadmap: Roadmap | None,
    tracks: dict[str, set[str]] | None,
    attempt_index: int,
    gaps: dict[str, str] | None = None,
) -> Blueprint:
    mode = config.get("mode", "role")
    minutes = int(config.get("minutes") or 30)
    mix: dict[str, float] = {k: float(v) for k, v in (config.get("mix") or {}).items()}
    focus = config.get("focus") or {}
    gaps = gaps or {}
    total = question_count(minutes)
    segments: list[BlueprintSegment] = []
    note = ""

    def segment(area: str, budget: int, concepts: list[str], share: float, why: str) -> None:
        track = _track_for(catalogue, area, concepts, tracks)
        held = tracks.get(track) if tracks else None
        chosen = _pick(concepts, held, attempt_index, set(gaps))
        if not chosen or budget <= 0:
            return
        if mode not in ("weakness", "technology") and any(c in gaps for c in chosen):
            why += " Your gaps here are asked first."
        segments.append(
            BlueprintSegment(
                area=area,
                title=catalogue.areas[area].name,
                track=track,
                kind="behavioural" if track == "behavioural" else "technical",
                concept_ids=chosen,
                concepts_only=True,
                question_budget=budget,
                share=round(share, 3),
                rationale=why,
            )
        )

    if mode == "domain":
        area = str(focus.get("area") or max(mix, key=mix.get))
        segment(
            area,
            total,
            _area_concepts(graph, roadmap, area),
            1.0,
            f"All of this interview is {catalogue.areas[area].name}.",
        )
    elif mode in ("technology", "weakness"):
        if mode == "technology":
            wanted: list[str] = []
            for key in focus.get("technologies") or []:
                slot, _, option = str(key).partition(":")
                if slot in catalogue.slots and option in catalogue.slots[slot].options:
                    wanted.extend(catalogue.slots[slot].options[option].concepts)
                elif str(key) in graph.ids():
                    wanted.append(str(key))
            wanted = [c for c in dict.fromkeys(wanted) if c in graph.ids()]
            why = "On the technologies you picked."
        else:
            open_items = [i for i in (roadmap.items if roadmap else []) if i.status != "demonstrated" and not i.skipped]
            open_items.sort(
                key=lambda i: (
                    i.concept_id not in gaps,
                    i.status not in ("gap", "in_progress"),
                    i.current if i.current is not None else 1.0,
                    -i.priority,
                )
            )
            wanted = [i.concept_id for i in open_items[:16]]
            why = "On your weakest competencies first: the gaps, then what is below target."
        by_area: dict[str, list[str]] = {}
        for cid in wanted:
            node = graph.node(cid)
            if node:
                by_area.setdefault(node.area, []).append(cid)
        counts = largest_remainder(
            {a: float(len(c)) for a, c in by_area.items()}, total, floor_one=total >= len(by_area)
        )
        for area, concepts in by_area.items():
            segment(area, counts.get(area, 0), concepts, counts.get(area, 0) / total, why)
        if not by_area:
            note = "Nothing to focus on yet — take a role interview first."
    else:
        floor = mode == "comprehensive"
        if floor:
            total = max(total, len(mix))
        counts = largest_remainder(mix, total, floor_one=floor and total >= len(mix))
        for area, share in sorted(mix.items(), key=lambda kv: -kv[1]):
            concepts = _area_concepts(graph, roadmap, area)
            why = f"{int(round(share))}% of this interview: {catalogue.areas[area].name}."
            segment(area, counts.get(area, 0), concepts, share / 100, why)

    return Blueprint(
        config_id=str(config.get("id")),
        series=str(config.get("series")),
        version=int(config.get("version") or 1),
        name=str(config.get("name") or ""),
        mode=mode,
        m06_mode=DIFFICULTY_TO_M06.get(str(config.get("difficulty") or "standard"), "mock"),
        minutes=minutes,
        questions=sum(s.question_budget for s in segments),
        segments=segments,
        note=note,
    )
