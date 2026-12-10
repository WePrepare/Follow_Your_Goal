"""Re-check catalogue/problems.yaml against LeetCode's public problem list.

    python -m backend_M22_Follow_Your_Goal.jobs.verify_problems

Compares every entry's slug, title and difficulty with what LeetCode lists, prints each mismatch, and exits 1 if there
are any. Exit 2 means LeetCode could not be read: that says nothing about the list, so it is never "all good".

It reads the same public GraphQL endpoint M03's LeetCode reader uses. LeetCode can rate-limit or block it; the
comparison itself (`verify`) is pure and tested without the network, the fetch is not.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Sequence

from .. import problems

ENDPOINT = "https://leetcode.com/graphql"
PAGE = 100
QUERY = (
    "query p($limit: Int, $skip: Int) { problemsetQuestionList: questionList(categorySlug: \"\", limit: $limit, "
    "skip: $skip, filters: {}) { total: totalNum questions: data { titleSlug title difficulty } } }"
)


def verify(entries: Sequence[problems.ProblemEntry], remote: dict[str, tuple[str, str]]) -> list[str]:
    """What is wrong with the catalogue, given `remote`: slug -> (title, difficulty in LeetCode's words)."""
    found: list[str] = []
    for e in entries:
        there = remote.get(e.id)
        if there is None:
            found.append(f"{e.id}: not found on LeetCode")
            continue
        title, difficulty = there
        if title.strip() != e.title.strip():
            found.append(f"{e.id}: title is {e.title!r} here but {title!r} on LeetCode")
        if difficulty.lower() != e.difficulty:
            found.append(f"{e.id}: difficulty is {e.difficulty} here but {difficulty.lower()} on LeetCode")
    return found


def fetch_remote(timeout_s: float = 20.0, pause_s: float = 0.5) -> dict[str, tuple[str, str]]:
    out: dict[str, tuple[str, str]] = {}
    skip, total = 0, None
    while total is None or skip < total:
        body = json.dumps({"query": QUERY, "variables": {"limit": PAGE, "skip": skip}}).encode()
        request = urllib.request.Request(
            ENDPOINT,
            data=body,
            headers={"Content-Type": "application/json", "Referer": "https://leetcode.com/problemset/"},
        )
        with urllib.request.urlopen(request, timeout=timeout_s) as response:
            page = json.loads(response.read())["data"]["problemsetQuestionList"]
        total = int(page["total"])
        for q in page["questions"]:
            out[q["titleSlug"]] = (q["title"], q["difficulty"])
        skip += PAGE
        time.sleep(pause_s)
    return out


def main() -> int:
    try:
        remote = fetch_remote()
    except (urllib.error.URLError, OSError, KeyError, ValueError, TypeError) as exc:
        print(f"Could not read LeetCode ({exc}); the list is unchecked.", file=sys.stderr)
        return 2
    found = verify(problems.load(), remote)
    for message in found:
        print(message)
    print(f"{len(problems.load())} problems checked, {len(found)} to fix.")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
