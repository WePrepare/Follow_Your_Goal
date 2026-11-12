"""The orchestrator: workflows of agents, run in dependency order and recorded.

A workflow is a list of steps. Each step names the agent that runs it, the
steps whose output it reads (`needs`), and a function from the run's context
to its output. The runner orders steps by `needs` (a step never runs before
what it reads), times each one, records what it decided, and stops at the
first failure — a half-built goal is never committed.

The run's state moves through explicit states:

    running ──▶ committed            the change was applied
            ├─▶ awaiting_approval    a significant change waits for the student
            ├─▶ refused              validation found the result unusable
            └─▶ failed               a step raised

Validation is a step like any other, and the commit step comes after it, so
nothing reaches the database unless every check passed. Every run is a row
(`WorkflowRun`) with every step's agent, duration and summary: the audit
trail of how each version of a goal came to be.
"""

from __future__ import annotations

import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ai_core.timeutil import utcnow
from sqlmodel import Session

from .models import WorkflowRun


class Refused(Exception):
    """Validation refused the result. The message is the student's sentence."""


@dataclass
class Step:
    name: str
    agent: str
    run: Callable[[dict], Any]
    needs: tuple[str, ...] = ()
    #: One line for the audit trail, from the step's output.
    summarise: Callable[[Any], str] = field(default=lambda out: "")


@dataclass
class Workflow:
    name: str
    steps: list[Step]

    def ordered(self) -> list[Step]:
        by_name = {s.name: s for s in self.steps}
        done: list[Step] = []
        seen: set[str] = set()

        def visit(step: Step, trail: tuple[str, ...]) -> None:
            if step.name in seen:
                return
            for need in step.needs:
                if need in trail:
                    raise ValueError(f"{self.name}: steps {need} and {step.name} need each other")
                if need not in by_name:
                    raise ValueError(f"{self.name}: {step.name} needs unknown step {need}")
                visit(by_name[need], (*trail, step.name))
            seen.add(step.name)
            done.append(step)

        for step in self.steps:
            visit(step, ())
        return done


@dataclass
class RunResult:
    status: str
    context: dict
    run_id: str
    error: str | None = None


def run(db: Session, workflow: Workflow, context: dict, *, candidate_id: str, goal_id: Any = None) -> RunResult:
    record = WorkflowRun(workflow=workflow.name, candidate_id=candidate_id, goal_id=goal_id)
    db.add(record)
    db.commit()
    db.refresh(record)
    steps: list[dict] = []
    status, error = "committed", None
    for step in workflow.ordered():
        started = time.perf_counter()
        try:
            output = step.run(context)
            context[step.name] = output
            summary = step.summarise(output) if output is not None else ""
            steps.append(
                {
                    "step": step.name,
                    "agent": step.agent,
                    "status": "ok",
                    "ms": round(1000 * (time.perf_counter() - started)),
                    "summary": summary,
                }
            )
            if context.get("_awaiting_approval"):
                status = "awaiting_approval"
                break
        except Refused as exc:
            steps.append(
                {
                    "step": step.name,
                    "agent": step.agent,
                    "status": "refused",
                    "ms": round(1000 * (time.perf_counter() - started)),
                    "summary": str(exc),
                }
            )
            status, error = "refused", str(exc)
            break
        except Exception as exc:  # noqa: BLE001 - recorded, then re-raised to the caller
            steps.append(
                {
                    "step": step.name,
                    "agent": step.agent,
                    "status": "failed",
                    "ms": round(1000 * (time.perf_counter() - started)),
                    "summary": f"{type(exc).__name__}: {exc}",
                }
            )
            status, error = "failed", traceback.format_exc(limit=3)
            record.status, record.steps, record.error = status, steps, error
            record.finished_at = utcnow()
            if context.get("goal_id"):
                record.goal_id = context["goal_id"]
            db.add(record)
            db.commit()
            raise
    record.status, record.steps, record.error = status, steps, error
    record.finished_at = utcnow()
    if context.get("goal_id"):
        record.goal_id = context["goal_id"]
    db.add(record)
    db.commit()
    return RunResult(status=status, context=context, run_id=str(record.id), error=error)
