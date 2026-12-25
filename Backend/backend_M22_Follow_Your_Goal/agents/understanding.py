"""Goal Understanding Agent — what does the student want to become?

Two readers, each covering the other's failure mode (the platform's rule:
match the technique to the failure):

* **Rules** read the catalogue's own words. A role is scored by the phrases
  its postings use and its name; a stack option by its name; a deadline and a
  weekly budget by patterns ("in 4 months", "by 2027-03-01", "10 hours a
  week", "2 hours a day"). Deterministic, instant, never invents a role.
* **A model** reads prose the rules cannot ("I like building things people
  see, and I'm decent at Python"). Its answer is constrained to the
  catalogue's ids by a JSON schema and checked again here: an id that does not
  exist is dropped, never trusted.

When the student picked a role on the explore screen, neither runs: a choice
is not something to interpret.
"""

from __future__ import annotations

import calendar
import json
import logging
import re
import urllib.error
import urllib.request
from datetime import date, timedelta

from ai_core import student_keys
from ai_core.concepts import normalise_alias

from .. import config
from ..catalogue import Catalogue, CatalogueError, resolve_stack
from ..schemas import LEVELS, GoalRequest, GoalUnderstanding, RoleGuess

log = logging.getLogger("uvicorn.error")

_MONTHS = {
    m: i
    for i, m in enumerate(
        "january february march april may june july august september october november december".split(), 1
    )
}
_IN = re.compile(r"\bin\s+(\d{1,2})\s*(day|week|month)s?\b")
_BY_DATE = re.compile(r"\bby\s+(20\d\d)-(\d\d)-(\d\d)\b")
#: "by March" is the first of March: a deadline read early is a plan that
#: finishes in time, one read late is a month short. "by the end of March"
#: (or "end of March") is its last day.
_BY_MONTH = re.compile(r"\b(by\s+(?:the\s+)?end\s+of|end\s+of|by)\s+(" + "|".join(_MONTHS) + r")\b(?:\s+(20\d\d))?")
_HOURS_WEEK = re.compile(r"(\d{1,2})\s*(?:hours?|hrs?|h)\s*(?:a|per|/|each)\s*week")
_HOURS_DAY = re.compile(r"(\d{1,2})\s*(?:hours?|hrs?|h)\s*(?:a|per|/|each)\s*day")
_LEVEL_WORDS = {
    "stand_out": ("stand out", "top company", "product company", "faang", "strong", "best"),
    "get_started": ("beginner", "just starting", "from scratch", "basics", "new to"),
}


def _words(text: str) -> str:
    return f" {normalise_alias(text)} "


def rules(catalogue: Catalogue, text: str, today: date) -> GoalUnderstanding:
    said = _words(text)
    guesses: list[RoleGuess] = []
    for role in catalogue.roles.values():
        score, why = 0.0, ""
        for phrase in role.haveloc:
            key = normalise_alias(phrase)
            if key and f" {key} " in said:
                bonus = 0.4 + 0.12 * len(key.split())
                if bonus > score:
                    score, why = bonus, f'you said "{phrase}"'
        name = normalise_alias(role.name)
        if f" {name} " in said:
            score, why = max(score, 0.9), f'you named the role ("{role.name}")'
        if score:
            guesses.append(RoleGuess(role_id=role.id, name=role.name, score=round(score, 2), why=why))
    guesses.sort(key=lambda g: -g.score)

    stack: dict = {}
    for slot in catalogue.slots.values():
        hits = [
            o.id
            for o in slot.options.values()
            if f" {normalise_alias(o.name)} " in said
            or any(f" {normalise_alias(part)} " in said for part in o.name.split(" + ") if len(part) > 3)
        ]
        if hits:
            stack[slot.id] = hits[0] if slot.choose == "one" else hits[: slot.max]

    lowered = text.lower()
    deadline = None
    if m := _IN.search(lowered):
        n, unit = int(m.group(1)), m.group(2)
        deadline = today + timedelta(days=n * {"day": 1, "week": 7, "month": 30}[unit])
    elif m := _BY_DATE.search(lowered):
        try:
            deadline = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:  # "by 2027-02-31": no such day, so no deadline was given
            deadline = None
    elif m := _BY_MONTH.search(lowered):
        month = _MONTHS[m.group(2)]
        year = int(m.group(3)) if m.group(3) else today.year + (1 if month <= today.month else 0)
        deadline = date(year, month, calendar.monthrange(year, month)[1] if "end" in m.group(1) else 1)

    hours = 6.0
    if m := _HOURS_WEEK.search(lowered):
        hours = float(m.group(1))
    elif m := _HOURS_DAY.search(lowered):
        hours = float(m.group(1)) * 7

    level = "interview_ready"
    for name, words in _LEVEL_WORDS.items():
        if any(w in lowered for w in words):
            level = name
            break

    return GoalUnderstanding(
        role_id=guesses[0].role_id if guesses else None,
        alternatives=guesses[:4],
        stack=stack,
        target_level=level,  # type: ignore[arg-type]
        deadline=deadline,
        hours_per_week=min(max(hours, 1.0), 60.0),
        read_by="rules",
    )


def _model(catalogue: Catalogue, text: str) -> dict | None:
    """Ask the generation tier to map prose to catalogue ids. None on any
    failure: the rules already have an answer."""
    if not config.USE_MODEL:
        return None
    try:
        from ai_core.models import resolve

        route = resolve("generation")
        if not route or route.provider is None:
            return None
    except Exception:  # noqa: BLE001 - no model is a normal state
        return None
    role_ids = sorted(catalogue.roles)
    options = sorted(f"{s.id}:{o}" for s in catalogue.slots.values() for o in s.options)
    schema = {
        "type": "object",
        "additionalProperties": False,
        "required": ["role_ids", "stack", "reason"],
        "properties": {
            "role_ids": {"type": "array", "items": {"type": "string", "enum": role_ids}, "maxItems": 3},
            "stack": {"type": "array", "items": {"type": "string", "enum": options}, "maxItems": 6},
            "reason": {"type": "string"},
        },
    }
    catalogue_lines = "\n".join(f"{r.id}: {r.name} — {r.summary}" for r in catalogue.roles.values())
    body = {
        "model": route.model,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You map an engineering student's career goal, written in their own words, to "
                    "roles in a fixed catalogue. Choose up to three role ids, best first, and any "
                    "stack options they named or clearly implied. Only ids from the lists. A short "
                    "reason in plain words.\n\nROLES:\n" + catalogue_lines
                ),
            },
            {"role": "user", "content": text},
        ],
        "response_format": {"type": "json_schema", "json_schema": {"name": "goal", "schema": schema, "strict": True}},
        "temperature": 0.2,
        "max_completion_tokens": 400,
    }
    for key in route.keys[:2]:
        request = urllib.request.Request(
            f"{route.provider.base_url}/chat/completions",
            data=json.dumps(body).encode(),
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
                "User-Agent": "ai-interviewer-m22/1",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=12) as response:
                content = json.loads(response.read())["choices"][0]["message"]["content"]
            return json.loads(content)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:300]
            log.info("M22: goal reading by model failed: HTTP %s", exc.code)
            if student_keys.note_refusal(exc.code, detail, key) is not None:
                return None  # their day is used up or their key is not valid: Settings tells them
        except (urllib.error.URLError, TimeoutError, KeyError, ValueError) as exc:
            log.info("M22: goal reading by model failed: %s", exc)
    return None


def understand(
    catalogue: Catalogue, request: GoalRequest, *, today: date, profile_role: str | None = None
) -> GoalUnderstanding:
    """The agent. Explicit choices win; words are read; the result is checked."""
    notes: list[str] = []
    if request.role_id:
        catalogue.role(request.role_id)  # raises with a sentence if unknown
        out = GoalUnderstanding(role_id=request.role_id, read_by="student")
    else:
        text = (request.text or profile_role or "").strip()
        if not text:
            raise CatalogueError("Pick a role, or tell me in a sentence what you want to become.")
        out = rules(catalogue, text, today)
        model = _model(catalogue, text) if len(text.split()) >= 4 or not out.role_id else None
        if model:
            picked = [r for r in model.get("role_ids") or [] if r in catalogue.roles]
            if picked:
                known = {g.role_id for g in out.alternatives}
                extra = [
                    RoleGuess(
                        role_id=r,
                        name=catalogue.roles[r].name,
                        score=0.6,
                        why=str(model.get("reason") or "read from what you wrote")[:160],
                    )
                    for r in picked
                    if r not in known
                ]
                out.alternatives = sorted([*out.alternatives, *extra], key=lambda g: -g.score)[:4]
                if out.role_id is None or out.alternatives[0].score < 0.6:
                    out.role_id = picked[0]
                out.read_by = "model+rules"
            for pair in model.get("stack") or []:
                slot, _, option = str(pair).partition(":")
                if slot in catalogue.slots and option in catalogue.slots[slot].options:
                    out.stack.setdefault(slot, option)
        if out.role_id is None:
            raise CatalogueError(
                "I couldn't match that to a role yet. Pick one from the list, or name it "
                '(for example "backend developer" or "data analyst").'
            )
        if profile_role and not request.text:
            notes.append(f'From the role you gave at sign-in: "{profile_role}".')
    role = catalogue.role(out.role_id)  # type: ignore[arg-type]
    requested_stack = {**out.stack, **(request.stack or {})}
    out.stack = resolve_stack(catalogue, role, requested_stack)
    if request.target_level:
        out.target_level = request.target_level
    if request.deadline:
        out.deadline = request.deadline
    if out.deadline and out.deadline <= today:
        notes.append("That deadline has passed, so the plan has no end date.")
        out.deadline = None
    if request.hours_per_week:
        out.hours_per_week = request.hours_per_week
    if request.priority:
        out.priority = request.priority
    if role.outside_scope:
        notes.append(role.outside_scope)
    notes.append(f"Target: {LEVELS[out.target_level]['label']} — {LEVELS[out.target_level]['blurb']}")
    out.notes = notes
    return out
