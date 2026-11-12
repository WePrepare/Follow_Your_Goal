"""Write M22's graph snapshot from M04's ontology file.

    python -m backend_M22_Follow_Your_Goal.jobs.refresh_graph [PATH]

PATH defaults to the Memory repo checked out beside this one. The snapshot is
the same shape M04's `GET /v1/concepts/graph` serves, so the live read and
the fallback can never mean different things by an edge.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

from .. import config


def sibling_ontology() -> Path:
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "Memory" / "packages" / "knowledge" / "ontology" / "concepts.yaml"
        if candidate.exists():
            return candidate
    raise SystemExit("M04's ontology was not found beside this repo; pass its path.")


def build(source: Path) -> dict:
    document = yaml.safe_load(source.read_text(encoding="utf-8")) or {}
    concepts, edges = [], []
    for entry in document.get("concepts") or []:
        cid = entry["id"]
        concepts.append(
            {
                "id": cid,
                "name": entry["name"],
                "domain": entry["domain"],
                "level": entry["level"],
                "aliases": list(entry.get("aliases") or []),
                "facets": list(entry.get("facets") or []),
                "typical_question_time_s": int(entry.get("typical_question_time_s", 300)),
            }
        )
        for prereq in entry.get("prerequisites") or []:
            edges.append(
                {
                    "src": prereq["id"],
                    "dst": cid,
                    "kind": "prerequisite_of",
                    "strength": float(prereq.get("strength", 1.0)),
                }
            )
        for narrower in entry.get("specialises") or []:
            edges.append({"src": narrower, "dst": cid, "kind": "specialises", "strength": 1.0})
        for other in entry.get("related") or []:
            edges.append({"src": cid, "dst": other, "kind": "co_occurs_with", "strength": 0.5})
    return {
        "ontology_version": str(document.get("version") or "1.0"),
        "faculty_reviewed": bool(document.get("reviewed", False)),
        "concepts": concepts,
        "edges": edges,
    }


def main() -> None:
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else sibling_ontology()
    snapshot = build(source)
    config.GRAPH_SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
    config.GRAPH_SNAPSHOT.write_text(json.dumps(snapshot, indent=1), encoding="utf-8")
    print(f"graph snapshot from {source}: {len(snapshot['concepts'])} concepts, {len(snapshot['edges'])} edges")


if __name__ == "__main__":
    main()
