r"""M22 - Follow Your Goal, on its reserved port 8122 (PORTS.txt).

.venv\Scripts\python -m uvicorn backend_M22_Follow_Your_Goal.app:app --port 8122
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from ai_core import capacity
from ai_core.dependencies import DependencyRegistry
from ai_core.signed_identity import install_from_env
from ai_core.student_keys import ActingStudentMiddleware
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func
from sqlmodel import Session, select

from . import __version__, catalogue, config, db, ontology
from .models import Goal
from .router import router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # With IDENTITY_SECRET set (the shell's), only the shell's signed X-Identity names
    # a caller; X-Role and X-Candidate-Id no longer do (FINDINGS B2). A deployment sets
    # AI_REQUIRE_SIGNED_IDENTITY=1 so a missing secret stops the boot, here, loudly.
    install_from_env()
    capacity.install()  # how many requests can wait at once
    db.init()
    catalogue.load()
    yield


app = FastAPI(title="M22 - Follow Your Goal", version=__version__, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5222", "http://127.0.0.1:5222", "http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)
#: A student's request is their work: its model calls use their own Groq key when they
#: saved one (`ai_core.student_keys`), and only theirs with STUDENT_KEYS=required.
app.add_middleware(ActingStudentMiddleware)
app.include_router(router)


@app.get("/health", tags=["ops"])
def health() -> dict:
    graph = ontology.load()
    cat = catalogue.load()
    with Session(db.engine) as session:
        goals = session.exec(select(func.count()).select_from(Goal)).one()
    return {
        "status": "ok",
        "module": "M22",
        "goals": goals,
        "roles": len(cat.roles),
        "catalogue_version": cat.version,
        "haveloc_postings": int(cat.haveloc.get("postings") or 0),
        "ontology": {"version": graph.version, "source": graph.source, "concepts": len(graph.concepts)},
        "catalogue_issues": catalogue.graph_issues(cat, graph),
    }


@app.get("/v1/deps", tags=["ops"])
def deps() -> list:
    if not config.MODULE_JSON.exists():
        return []
    return DependencyRegistry.from_manifest(config.MODULE_JSON).statuses()
