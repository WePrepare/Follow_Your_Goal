# M22 — Follow Your Goal

The goal layer of the AI Interviewer platform. A student says what they want to
become — "a backend developer using FastAPI, by March" — and this module turns
it into:

- **a role and a stack**, from a catalogue built from the placement cell's real
  postings (63 roles in 18 categories, 42 interview areas, read from the Haveloc
  postings in `../DATA`);
- **a knowledge graph** of the competencies that role needs, with the
  prerequisites under them, taken from M04's concept graph (323 concepts);
- **a roadmap** ordered by prerequisites and by what the student's own evidence
  says, split into milestones that fit their deadline and weekly hours;
- **goal interviews**: fixed, versioned configurations that M06 plans from, so
  two attempts on the same configuration can be compared;
- **a Goal Context** every other module can read to be goal-aware.

A student can hold several goals at once. A competency two goals share is
learned once and counted for both, and the plan says how many hours that saves.

Ports (PORTS.txt): API **8122**, web **5222**. In the platform the shell mounts
the pages at `/goals` on :5173 and proxies `/v1/goals/…` here.

---

## What a student sees

| Page | What it is for |
|---|---|
| `/goals` | Every goal with its readiness, feasibility and next step; the competencies the goals share; this week's plan across all of them; "check a job against my goals". A student with no goal is asked one question in their own words. |
| `/goals/explore` | The role catalogue: search, categories, each role's interview split, its competencies by area, and the postings it was read from. |
| `/goals/new?role=…` | Configure before committing: stack per slot (with *why* and *watch for*, and how many postings named each option), target level, deadline, hours. A live preview shows competencies, readiness now, hours needed against hours available, the first milestones and the interview split. |
| `/goals/:id` | One goal, in six tabs: **Overview** (next action, why readiness is what it is, strongest/weakest, gaps with their likely root causes, open prerequisites, milestones, trend, time and alignment), **Roadmap**, **Knowledge graph**, **Interviews**, **Change goal**, **History**. |

### Readiness counts evidence, not activity

Readiness is the weighted share of the goal's competencies the student has
**shown** at the target level in marked answers (M04's mastery, M06's reports).
A resume claim counts 15% until an interview checks it; a "studied" mark counts
10% and asks for a recheck after three days; a topic never assessed counts
nothing — not zero skill, just no evidence. The breakdown bar and the
explanation lines under it always say which is which.

### Changes are shown before they happen

Changing the role, the stack or the target runs an impact analysis first:
what the change introduces, removes and keeps, which of the student's evidence
transfers, how readiness, hours and the interview split move. A role or stack
change — or any change that moves things a lot — waits for the student's
approval; a small one applies itself and says what it did. Every approved
change is a new version; old versions stay readable.

Version numbers carry their parts (`goal.stack.graph.roadmap.interview`), so a
version says which of them moved.

---

## How it works

```
 request ──► Understanding ──► Role intelligence ──► Knowledge graph ──► Profiling
                                                                           │
   History ◄── Commit ◄── Validation ◄── Interview config ◄── Roadmap ◄────┘
                              ▲
                     Impact analysis (changes only)
```

Eight agents in `backend_M22_Follow_Your_Goal/agents/`, run by a small
orchestrator (`orchestrator.py`) with typed inputs and outputs, a validation
step before anything is committed, `awaiting_approval` for significant changes,
and a `WorkflowRun` row per run — the audit trail the History tab shows.

| Agent | Does |
|---|---|
| `understanding` | Free text → role, stack, level, deadline, hours. Rules first; a model (Platform_Core's `generation` role, JSON-schema constrained to the catalogue's ids) only when one is configured. |
| `role_intel` | Role + stack → weighted competencies: the role's areas, the stack's framework concepts, boosted (up to +50%) by how often postings for this role named them. |
| `knowledge_graph` | Adds strong prerequisites (≥ 0.7, two hops) as foundations, computes depth, marks what other goals share. |
| `profiling` | Reads M04 mastery and trajectory, M01 resume claims, M03 coding-profile practice, M06 goal-interview reports. |
| `roadmap` | Status per competency, priority (gap × weight × root-cause boost), effort, milestones, feasibility against the deadline. |
| `interview` | Blueprint per configuration: per-area question counts by largest remainder, priced exactly as M06 prices a session. |
| `monitor` | Readiness, gaps (repeated misses, weak, slipping) with root causes, strongest/weakest, next action, alignment. |
| `impact` | Before/after comparison for a proposed change. |

Events (`events.py`) — `GOAL_CREATED`, `ASSESSMENT_COMPLETED`,
`COMPETENCY_GAP_DETECTED`, `ROADMAP_REVISED`, … — are stored, and handlers
re-assess on new evidence and tell the student through Rovix (M21). A re-plan is
committed only when a competency's status actually moves.

### Where the catalogue comes from

`catalogue/roles.yaml`, `areas.yaml` and `stacks.yaml` are authored;
`catalogue/haveloc_index.json` is generated from the postings:

```
cd Backend
.venv\Scripts\python -m backend_M22_Follow_Your_Goal.jobs.sync_haveloc     # postings → index
.venv\Scripts\python -m backend_M22_Follow_Your_Goal.jobs.refresh_graph    # M04 ontology → snapshot
```

`sync_haveloc` matches each posting to a role by its role field, then its
title, then — when neither names a known role — by the skills it lists. The
current index: 80 postings, 43 roles with at least one, 9 unmatched (listed in
the index so they can be added as roles).

---

## API (`/v1/goals`)

| Method | Path | |
|---|---|---|
| GET | `/catalogue` · `/catalogue/roles/{id}?stack=slot:option,…` | the catalogue, one role resolved with a stack |
| POST | `/understand` · `/preview` | read a goal from text; what a goal would be, without setting it |
| GET / POST | `` | overview of every goal · set a goal |
| GET / PUT | `/{goal_id}` | the dashboard · title, priority, status |
| GET | `/{goal_id}/graph` · `/roadmap` · `/history` · `/versions/{n}` | |
| PUT | `/{goal_id}/roadmap/{concept}/mark` | studying · studied · skip · clear |
| POST | `/{goal_id}/changes` · `/changes/{id}/approve` · `/reject` | propose, approve, reject |
| GET / POST / PUT / DELETE | `/{goal_id}/interviews[/{series}]` | configurations (every edit is a new version) |
| GET | `/{goal_id}/interviews/{config_id}/blueprint` · `/configs/{config_id}/blueprint` | what M06 plans from |
| POST | `/{goal_id}/attempts` · `/{goal_id}/sync` | record an attempt · read new evidence now |
| GET | `/context/{candidate_id}` | **the Goal Context** for other modules |
| POST | `/fit` | a job description against the student's goals |
| GET | `/question-gaps` | competencies with too few questions, for M05 |
| POST | `/events` | another module reports an event (service secret) |

Every route is the student's own: `candidate_guard` and owner checks on each
goal and configuration. A module calling for a student forwards that student's
identity, as everywhere on the platform.

---

## Run it

```
start_follow_your_goal.bat          API on 8122, web on 5222
start_all.bat                       plus every module checked out next door
```

By hand:

```
cd Backend
python -m venv .venv && .venv\Scripts\pip install -e .[dev]
.venv\Scripts\python -m uvicorn backend_M22_Follow_Your_Goal.app:app --port 8122

cd Frontend
npm install && npm run dev          # :5222, proxies /v1 to 8122 and /v1/interviews to M06
```

Nothing upstream is required to start. Without M04 the goal is planned on
`ontology/graph.snapshot.json`; without the others their evidence is
missing and the dashboard's "Where the evidence comes from" panel says so.

## Test it

```
cd Backend && .venv\Scripts\python -m pytest -q        # the brief's ten scenarios + catalogue and agents
cd Frontend && npm run typecheck && npm run build
```

`tests/test_scenarios.py` holds one test per acceptance scenario in the brief:
a full-stack goal with a layered graph and a roadmap; a second goal that stays
independent and shares competencies; another student refused; React → Angular
explained, then applied on approval; Frontend → Full Stack keeping frontend
progress; repeated failures becoming a gap that moves the plan; a fixed
interview configuration keeping its distribution; resume and coding profiles
feeding the profile; the Goal Context following a change; and History keeping
every version and agent run. The fake upstreams copy the producers' real
response shapes.

## Related changes in other repos

- **Memory (M04)** — the ontology grew to 323 concepts (the goal graph);
  concepts gained `facets`, `list_aliases` and `related` edges;
  `GET /v1/concepts/graph` serves the whole graph.
- **Question_Intelligence (M05)** — 19 new goal banks (841 items), 14 round
  types, `GET /v1/bank/coverage`; generated items stay practice-only until a
  reviewer approves them.
- **Mock_Interview_Engine (M06)** — `goal_config_id` on session create: the
  session is planned from M22's blueprint.
- **Evaluation_Engine (M13)** — rubrics for the new round types.
- **Platform_Shell** — `/goals` in the menu, `goals` → 8122 in the proxy.
- **Rovix (M21)** — tour words for `/goals`.
