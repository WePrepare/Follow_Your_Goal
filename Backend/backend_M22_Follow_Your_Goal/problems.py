"""The curated list of practice problems: title and link only, by pattern and difficulty.

`catalogue/problems.yaml` is authored. An entry's link is built from its LeetCode slug (`id`), so the two cannot
disagree. File order is suggestion order: within a pattern, easiest first.
Re-check the list against LeetCode with `python -m backend_M22_Follow_Your_Goal.jobs.verify_problems`.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import yaml

from . import config

DIFFICULTIES = ("easy", "medium", "hard")


@dataclass(frozen=True)
class ProblemEntry:
    id: str
    title: str
    url: str
    pattern: str
    difficulty: str


@lru_cache(maxsize=1)
def load() -> tuple[ProblemEntry, ...]:
    raw = yaml.safe_load((config.CATALOGUE_DIR / "problems.yaml").read_text(encoding="utf-8")) or {}
    out: list[ProblemEntry] = []
    seen: set[str] = set()
    for row in raw.get("problems") or []:
        pid = str(row["id"])
        if pid in seen:
            raise ValueError(f"problems.yaml: duplicate id {pid!r}")
        difficulty = str(row["difficulty"])
        if difficulty not in DIFFICULTIES:
            raise ValueError(f"problems.yaml: {pid!r} has difficulty {difficulty!r}")
        seen.add(pid)
        out.append(
            ProblemEntry(
                id=pid,
                title=str(row["title"]),
                url=f"https://leetcode.com/problems/{pid}/",
                pattern=str(row["pattern"]),
                difficulty=difficulty,
            )
        )
    return tuple(out)


def by_id() -> dict[str, ProblemEntry]:
    return {e.id: e for e in load()}
