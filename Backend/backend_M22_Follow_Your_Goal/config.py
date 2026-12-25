"""Where M22 keeps things. Every path, port and interval can be overridden from
the environment; nothing here is a secret."""

import os
from datetime import timedelta, timezone
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
BACKEND = PACKAGE.parent
ROOT = BACKEND.parent

#: PORTS.txt: M22 is API 8122, web 5222 (8100 + module number).
PORT = int(os.getenv("BACKEND_PORT", "8122"))
DATABASE_URL = os.getenv("M22_DATABASE_URL", f"sqlite:///{(BACKEND / 'dev.db').as_posix()}")
MODULE_JSON = ROOT / "module.json"

CATALOGUE_DIR = PACKAGE / "catalogue"
GRAPH_SNAPSHOT = PACKAGE / "ontology" / "graph.snapshot.json"
#: The placement cell's Haveloc postings (the DATA repo, beside this one).
HAVELOC_DIR = Path(os.getenv("M22_HAVELOC_DIR", str(ROOT.parent / "DATA")))

#: One upstream call may take this long before the answer is built without it.
UPSTREAM_TIMEOUT_S = float(os.getenv("M22_UPSTREAM_TIMEOUT", "4"))
#: Evidence (mastery, resume, interviews) is re-read at most this often per
#: student; reads in between use the last gathered profile.
PROFILE_TTL_S = float(os.getenv("M22_PROFILE_TTL", "45"))
#: How often a goal looks for finished interviews and moved mastery on read.
SYNC_EVERY_S = float(os.getenv("M22_SYNC_EVERY", "60"))
#: The live graph from M04 is re-read at most this often.
GRAPH_TTL_S = float(os.getenv("M22_GRAPH_TTL", "600"))
#: Use a model to read a goal written in words. Off, the deterministic reader
#: does the whole job (it always checks the model's answer anyway).
USE_MODEL = os.getenv("M22_USE_MODEL", "1") not in ("0", "false", "no")
#: Tell the student through Rovix (M21) when the plan changes.
NOTIFY_ROVIX = os.getenv("M22_NOTIFY_ROVIX", "1") not in ("0", "false", "no")
#: The students' clock, for the timetable. The server's own clock runs on UTC, five and a half hours behind.
STUDENT_TZ = timezone(timedelta(minutes=int(os.getenv("M22_UTC_OFFSET_MINUTES", "330"))))
