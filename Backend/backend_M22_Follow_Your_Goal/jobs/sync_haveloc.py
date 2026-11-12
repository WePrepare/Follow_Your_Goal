"""Read the placement cell's Haveloc postings and file each under its roles.

    python -m backend_M22_Follow_Your_Goal.jobs.sync_haveloc [DATA_DIR] [--report]

The DATA repo holds the postings as the portal printed them (80 for the 2027
batch). For each one this reads the role line, the title, the tags and the
"Skills Required" list, then:

* **files it under every catalogue role it names.** A role's `haveloc`
  phrases are matched as whole words in the role line and title; a match
  inside a longer match is dropped, so "Full Stack Software Engineer" is Full
  Stack and not also SDE. The role line is kept verbatim as one of that
  role's `names`: the catalogue's names are ours, these are the portal's.
* **resolves every skill to a concept** against M04's own aliases (read from
  the Memory repo beside this one, list aliases included), so "how often is
  Docker asked for this role" is a count, and an unresolved skill is listed
  rather than dropped.
* **counts each stack option** by the postings that name its technologies.

A posting that names no catalogue role is reported as `unmatched`, with its
role line, so a missing role is visible rather than silently ignored.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import yaml
from ai_core.concepts import normalise_alias

from .. import catalogue as catalogue_module
from .. import config
from .refresh_graph import sibling_ontology

_SECTION_ENDS = {
    "Job Tags",
    "Job Role",
    "Job & Internship Details",
    "Skills Required",
    "More Requirements",
    "Who Can Apply",
    "Bond Details",
    "Website",
    "Attachments",
    "Notices",
    "Hiring Process",
}
_LABELS = {"Dream", "Super Dream", "Core", "Mass", "Pan India", "On Campus", "Off Campus"}
_NOISE = re.compile(
    r"^(application submitted|you have|not eligible|download|job chat|title|use|find|share|"
    r"confirm|reach|follow up|b\.?tech|m\.?tech|mca|msc|cgpa|backlogs|stipend|ctc)\b",
    re.IGNORECASE,
)


def _after(lines: list[str], label: str) -> list[str]:
    if label not in lines:
        return []
    out = []
    for line in lines[lines.index(label) + 1 :]:
        if line in _SECTION_ENDS or line.startswith("About "):
            break
        if line and line not in _LABELS:
            out.append(line)
    return out


def parse_posting(path: Path) -> dict:
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = [ln.strip() for ln in text.splitlines()]
    first = next((ln for ln in lines if ln), "")
    company, _, title = first.partition("|")
    role_lines = [ln.lstrip(": ").strip() for ln in _after(lines, "Job Role")]
    role = " | ".join(ln for ln in role_lines if ln and not re.fullmatch(r"[\W_]*", ln))
    skills: list[str] = []
    for item in _after(lines, "Skills Required"):
        for piece in re.split(r"[,•;]|\s{2,}", item):
            piece = piece.strip(" .:-•")
            if 1 < len(piece) <= 60 and not _NOISE.match(piece):
                skills.append(piece)
    ctc = re.search(r"₹\s*([\d,]+)\s*\n?\s*CTC", text)
    return {
        "file": path.name,
        "company": company.strip(" '\""),
        "title": title.strip(),
        "role": role,
        "tags": _after(lines, "Job Tags"),
        "skills": skills,
        "ctc_lpa": round(int(ctc.group(1).replace(",", "")) / 100_000, 2) if ctc else None,
    }


def _phrase_spans(text: str, phrase: str) -> list[tuple[int, int]]:
    pattern = r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])"
    return [m.span() for m in re.finditer(pattern, text)]


def match_roles(posting: dict, roles: dict) -> list[tuple[str, str]]:
    """(role id, how) for every role the posting names. `how` is `role`,
    `title` or `skills`, in the order tried: the first source that names any
    role decides, because a title often repeats boilerplate the role line
    narrows ("Software Engineering Intern" under a QA role line)."""
    sources = [
        ("role", posting["role"].lower()),
        ("title", posting["title"].lower()),
        ("skills", " | ".join([*posting["tags"], *posting["skills"]]).lower()),
    ]
    for how, text in sources:
        if not text.strip():
            continue
        hits: list[tuple[int, int, str]] = []
        for role_id, role in roles.items():
            for phrase in role.haveloc:
                for start, end in _phrase_spans(text, phrase):
                    hits.append((start, end, role_id))
        if how == "skills":
            # A skill list only counts when an item IS a role phrase
            # ("Full Stack", "Embedded"), never a word inside a longer item.
            items = {i.strip().lower() for i in text.split("|")}
            hits = [h for h in hits if any(text[h[0] : h[1]] == item for item in items)]
        kept = [
            h
            for h in hits
            if not any(o is not h and o[0] <= h[0] and h[1] <= o[1] and (o[1] - o[0]) > (h[1] - h[0]) for o in hits)
        ]
        found = list(dict.fromkeys(rid for _, _, rid in sorted(kept)))
        if found:
            return [(rid, how) for rid in found]
    return []


#: A posting that names no role is filed by its skills only when at least this
#: many resolve, and this share of them sit in one role's graph.
PROFILE_MIN_CONCEPTS = 3
PROFILE_MIN_PRECISION = 0.6


def role_profiles(cat) -> dict[str, dict[str, float]]:  # noqa: ANN001
    """Each role's competency weights under its default stack."""
    out = {}
    for role in cat.roles.values():
        stack = catalogue_module.resolve_stack(cat, role, None)
        out[role.id] = {c.concept_id: c.weight for c in catalogue_module.competencies(cat, role, stack)}
    return out


def by_profile(concepts: set[str], profiles: dict[str, dict[str, float]]) -> list[tuple[str, str]]:
    """The one role whose graph best explains a posting's skills, or none.
    Precision first (the skills belong to the role), then how much of the
    role they touch; a weak or thin list files nowhere."""
    if len(concepts) < PROFILE_MIN_CONCEPTS:
        return []
    best: tuple[float, float, str] | None = None
    for role_id, weights in profiles.items():
        inside = [c for c in concepts if c in weights]
        precision = len(inside) / len(concepts)
        coverage = sum(weights[c] for c in inside)
        if precision >= PROFILE_MIN_PRECISION and (best is None or (precision, coverage) > best[:2]):
            best = (precision, coverage, role_id)
    return [(best[2], "skills profile")] if best else []


def alias_index(ontology_path: Path) -> dict[str, str]:
    document = yaml.safe_load(ontology_path.read_text(encoding="utf-8")) or {}
    index: dict[str, str] = {}
    for entry in document.get("concepts") or []:
        keys = [entry["name"], entry["id"].split(":")[-1], *(entry.get("aliases") or [])]
        keys += list(entry.get("list_aliases") or [])
        for key in keys:
            index.setdefault(normalise_alias(str(key)), entry["id"])
    # The one-word names of technologies, the only single words trusted inside
    # a longer phrase ("Coding proficiency in Python"). "stack" or "network"
    # inside "Full Stack" or "Network Security" is not a concept on its own.
    tech: dict[str, str] = {}
    for entry in document.get("concepts") or []:
        if entry.get("domain") != "tooling":
            continue
        for key in [entry["name"], *(entry.get("aliases") or []), *(entry.get("list_aliases") or [])]:
            word = normalise_alias(str(key))
            if word and " " not in word:
                tech.setdefault(word, entry["id"])
    index["__tech__"] = tech  # type: ignore[assignment]
    return index


def resolve(skill: str, index: dict) -> str | None:
    key = normalise_alias(skill)
    if key in index and key != "__tech__":
        return index[key]
    words = key.split()
    for size in (3, 2):
        for i in range(len(words) - size, -1, -1):
            hit = index.get(" ".join(words[i : i + size]))
            if isinstance(hit, str):
                return hit
    tech = index.get("__tech__") or {}
    return next((tech[w] for w in reversed(words) if w in tech), None)


def build(data_dir: Path, ontology_path: Path) -> dict:
    cat = catalogue_module.load()
    index = alias_index(ontology_path)
    postings = [parse_posting(p) for p in sorted(data_dir.glob("*.txt"))]
    roles: dict[str, dict] = {}
    unmatched = []
    option_counts: Counter[str] = Counter()
    profiles = role_profiles(cat)
    option_marker = {
        f"{sid}:{oid}": o.concepts[-1] for sid, s in cat.slots.items() for oid, o in s.options.items() if o.concepts
    }
    for posting in postings:
        concepts = {c for c in (resolve(s, index) for s in posting["skills"]) if c}
        unresolved = [s for s in posting["skills"] if resolve(s, index) is None]
        for key, marker in option_marker.items():
            # An option counts when the posting names its distinguishing
            # technology: an option lists it last (stacks.yaml).
            if marker in concepts:
                option_counts[key] += 1
        matches = match_roles(posting, cat.roles) or by_profile(concepts, profiles)
        if not matches:
            unmatched.append({k: posting[k] for k in ("file", "company", "title", "role")})
            continue
        for role_id, how in matches:
            entry = roles.setdefault(
                role_id,
                {
                    "count": 0,
                    "companies": [],
                    "names": [],
                    "postings": [],
                    "concepts": Counter(),
                    "unresolved": Counter(),
                },
            )
            entry["count"] += 1
            if posting["company"] and posting["company"] not in entry["companies"]:
                entry["companies"].append(posting["company"])
            # The portal's own words for the role — only when they named it.
            name = {"role": posting["role"], "title": posting["title"]}.get(how)
            if name and name not in entry["names"]:
                entry["names"].append(name)
            entry["postings"].append(
                {k: posting[k] for k in ("file", "company", "title", "role", "ctc_lpa")} | {"via": how}
            )
            entry["concepts"].update(concepts)
            entry["unresolved"].update(unresolved)
    for entry in roles.values():
        entry["concepts"] = dict(entry["concepts"].most_common())
        entry["unresolved"] = [s for s, _ in entry["unresolved"].most_common(12)]
    return {
        "synced_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "source": str(data_dir.name),
        "postings": len(postings),
        "catalogue_version": cat.version,
        "roles": dict(sorted(roles.items(), key=lambda kv: -kv[1]["count"])),
        "options": dict(option_counts.most_common()),
        "unmatched": unmatched,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("data_dir", nargs="?", type=Path, default=config.HAVELOC_DIR)
    parser.add_argument("--report", action="store_true", help="print, write nothing")
    args = parser.parse_args()
    if not args.data_dir.exists():
        raise SystemExit(f"no postings at {args.data_dir}; pass the DATA repo's path")
    index = build(args.data_dir, sibling_ontology())
    covered = len(index["roles"])
    print(
        f"{index['postings']} postings -> {covered} of {len(catalogue_module.load().roles)} roles; "
        f"{len(index['unmatched'])} unmatched"
    )
    for role_id, entry in list(index["roles"].items())[:12]:
        print(f"  {entry['count']:>2}  {role_id:32s} {', '.join(entry['companies'][:4])}")
    for row in index["unmatched"]:
        print(f"  unmatched: {row['company']} | {row['role'] or row['title']}")
    if not args.report:
        target = config.CATALOGUE_DIR / "haveloc_index.json"
        target.write_text(json.dumps(index, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"wrote {target}")


if __name__ == "__main__":
    main()
