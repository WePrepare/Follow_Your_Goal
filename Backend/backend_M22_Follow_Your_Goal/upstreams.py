"""What M22 reads from other modules, always as the person asking.

    M04  mastery, trajectory, profile; concept resolution        (proficiency)
    M01  resumes and their skill mentions                         (claims)
    M03  coding-profile stats: problems solved per topic          (practice)
    M06  interviews and their reports                             (assessments)
    M05  which question tracks hold which concepts; coverage      (questions)
    M02  a job description's requirements                         (job fit)
    M21  Rovix: tell the student the plan changed                 (notifications)

Every call forwards the caller's identity, so each module applies its own
rule about what may be read. Every failure is `None`, never a raise: a module
that is down narrows what M22 can say, and the answer says which.
"""

from __future__ import annotations

import json
import logging
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from functools import lru_cache
from typing import Any, Protocol

from ai_core import service
from ai_core.dependencies import DependencyRegistry
from ai_core.identity import Principal

from . import config

log = logging.getLogger("uvicorn.error")


class Reader(Protocol):
    """What the agents read through. `Upstreams` over HTTP; a fake in tests."""

    def get(self, module: str, path: str, who: Principal | None) -> Any | None: ...

    def post(self, module: str, path: str, body: dict, who: Principal | None) -> Any | None: ...


@lru_cache(maxsize=1)
def registry() -> DependencyRegistry:
    return DependencyRegistry.from_manifest(config.MODULE_JSON)


def identity(who: Principal | None) -> dict[str, str]:
    if who is None:
        return {}
    headers = {"X-Role": who.role.value, "X-Candidate-Id": who.subject}
    if who.candidate_id and who.candidate_id != who.subject:
        headers["X-Candidate-Scope"] = who.candidate_id
    return headers


#: How long a reachability answer stands. A module that is down stays "down"
#: a little longer than one that is up stays "up", so a page that reads five
#: absent modules pays for finding out once, not on every request.
UP_FOR_S, DOWN_FOR_S = 10.0, 20.0
#: Connecting to a closed port on Windows is refused only after the OS retries
#: for about two seconds; a local module that is up accepts in microseconds.
CONNECT_PROBE_S = 0.25
_reachable: dict[str, tuple[bool, float]] = {}


def reachable(base_url: str) -> bool:
    """Is anything listening at `base_url`? Cached, and bounded to a quarter second."""
    parts = urllib.parse.urlsplit(base_url)
    key = parts.netloc
    now = time.monotonic()
    known = _reachable.get(key)
    if known and known[1] > now:
        return known[0]
    try:
        with socket.create_connection((parts.hostname or "127.0.0.1", parts.port or 80), timeout=CONNECT_PROBE_S):
            ok = True
    except OSError:
        ok = False
    _reachable[key] = (ok, now + (UP_FOR_S if ok else DOWN_FOR_S))
    return ok


class Upstreams:
    def __init__(self, timeout_s: float = config.UPSTREAM_TIMEOUT_S) -> None:
        self.timeout_s = timeout_s

    def _call(self, module: str, path: str, who: Principal | None, body: dict | None) -> Any | None:
        dep = registry().get(module)
        if dep is None or not dep.base_url:
            return None
        if not reachable(dep.base_url):
            return None
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = urllib.request.Request(
            f"{dep.base_url.rstrip('/')}{path}",
            data=data,
            method="POST" if body is not None else "GET",
            headers={
                **identity(who),
                **service.headers(),
                "Accept": "application/json",
                **({"Content-Type": "application/json"} if body is not None else {}),
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_s) as response:
                raw = response.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            log.info("M22: %s %s answered %s", module, path, exc.code)
        except Exception as exc:  # noqa: BLE001 - an absent module narrows the answer
            log.info("M22: %s %s unreachable: %s", module, path, exc)
            _reachable.pop(urllib.parse.urlsplit(dep.base_url).netloc, None)
        return None

    def get(self, module: str, path: str, who: Principal | None) -> Any | None:
        return self._call(module, path, who, None)

    def post(self, module: str, path: str, body: dict, who: Principal | None) -> Any | None:
        return self._call(module, path, who, body)


def q(value: str) -> str:
    return urllib.parse.quote(str(value), safe="")


def unwrap(body: Any) -> Any:
    """M03 wraps answers as {"ok": true, "data": ...}; everyone else does not."""
    if isinstance(body, dict) and "data" in body and ("ok" in body or len(body) <= 3):
        return body["data"]
    return body


def resolve_labels(reader: Reader, labels: list[str]) -> dict[str, str | None]:
    labels = [label for label in dict.fromkeys(labels) if label and len(label) <= 80]
    if not labels:
        return {}
    body = reader.post("M04", "/v1/concepts/resolve", {"labels": labels[:200]}, None)
    resolved = (body or {}).get("resolved") if isinstance(body, dict) else None
    return dict(resolved) if isinstance(resolved, dict) else {}


#: Rovix's `NotifyIn` (M21 router.py): its reactions, and its field limits.
#: Anything else is a 422 and the student never hears about the change.
ROVIX_REACTIONS = ("happy", "wave", "wink", "surprised", "thinking", "sad", "celebrate", "encourage")
ROVIX_LIMITS = {"title": 120, "body": 400, "link": 300, "key": 120}


def _clip(text: str, limit: int) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def notify(
    reader: Reader,
    who_id: str,
    *,
    title: str,
    body: str,
    link: str,
    key: str,
    reaction: str | None = None,
    level: str = "info",
) -> None:
    """Tell the student through Rovix. Best effort: the plan does not wait."""
    if not config.NOTIFY_ROVIX:
        return
    reader.post(
        "M21",
        "/v1/rovix/notify",
        {
            "subject": who_id,
            "title": _clip(title, ROVIX_LIMITS["title"]),
            "body": _clip(body, ROVIX_LIMITS["body"]),
            "link": link[: ROVIX_LIMITS["link"]] if link.startswith("/") else None,
            "reaction": reaction if reaction in ROVIX_REACTIONS else None,
            "key": key[: ROVIX_LIMITS["key"]],
            "level": level,
            "source": "M22",
        },
        None,
    )
