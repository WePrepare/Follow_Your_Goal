# M22 · Follow Your Goal

The goal layer of the AI Interviewer platform. A student says what they want to become ("a backend developer using FastAPI, by March") and this module turns it into:

- **A role and a stack**, from a catalogue built from the placement cell's real postings (63 roles in 18 categories, 42 interview areas, read from the postings in `../DATA`).
- **A knowledge graph** of the competencies the role needs, with their prerequisites, taken from M04's concept graph (323 concepts).
- **A roadmap** ordered by prerequisites and by the student's own evidence, split into milestones that fit their deadline and weekly hours.
- **Goal interviews**: fixed, versioned configurations that M06 plans from, so two attempts on the same configuration can be compared.
- **A Goal Context** that every other module can read to be goal-aware.

A student can hold several goals. A competency that two goals share is learned once and counted for both, and the plan says how many hours that saves.

| | |
|---|---|
| Ports | API 8122 · web 5222 |
| In the shell | Pages at `/goals`; `/v1/goals/...` is proxied here |

## Run

```bat
start_follow_your_goal.bat
cd Backend && python -m pytest -q
```

`start_all.bat` also starts every module checked out next door. Nothing upstream is required to start. Without M04 the goal is planned on `ontology/graph.snapshot.json`, and without the others their evidence is missing, which the dashboard's "Where the evidence comes from" panel says.

## What a student sees

| Page | Purpose |
|---|---|
| `/goals` | Every goal with readiness, feasibility and next step, the competencies goals share, this week's plan, and "check a job against my goals". A student with no goal is asked one question in their own words |
| `/goals/explore` | The role catalogue: search, categories, each role's interview split and competencies, and the postings it came from |
| `/goals/new?role=...` | Configure before committing: stack per slot, target level, deadline and hours, with a live preview of competencies, readiness, hours needed against available, and the interview split |
| `/goals/:id` | One goal in six tabs: Overview, Roadmap, Knowledge graph, Interviews, Change goal, History |

### Readiness counts evidence, not activity

Readiness is the weighted share of the goal's competencies the student has shown at the target level in marked answers (M04 mastery, M06 reports). A resume claim counts 15% until an interview checks it. A "studied" mark counts 10% and asks for a recheck after three days. A topic never assessed counts nothing, which means no evidence rather than zero skill.

### Roadmap views

The Roadmap tab opens on a pace banner over six views (`GET /v1/goals/{id}/plan`, `agents/plan.py`):

| View | Shows | From |
|---|---|---|
| What first, what next | Open competencies in prerequisite order, with hours and dates at the student's measured pace | The roadmap and the drop in remaining hours since the goal was set |
| Topics | Each competency as strong, average, weak or "not yet assessed" (never shown as weak), with what it rests on | M04 mastery, goal-interview results, M04 coursework |
| Problem solving | The goal's DSA patterns in prerequisite order, with Easy, Medium and Hard done, and up to three problems to do next | M03 Codeforces solved per topic and difficulty (`tag_levels`). LeetCode gives only a topic total, so it is never guessed into a level. The student's own log never moves readiness |
| Projects | The goal's stack against what the student's analysed repos use, and what to learn for each gap | M03 `GET /v1/repos`, kept in `m22_project_evidence` |
| Timetable | The next two weeks on the student's days, time and session length, exportable as `.ics` | The path, patterns, project ideas and the DSA interview share |
| All competencies | The milestone list | The roadmap |

To re-check the curated problem links, run `python -m backend_M22_Follow_Your_Goal.jobs.verify_problems`.

### Changes are shown before they happen

Changing the role, stack or target runs an impact analysis first: what the change adds, removes and keeps, which evidence transfers, and how readiness, hours and the interview split move. A role or stack change, or any big move, waits for approval. A small change applies itself and says what it did. Every approved change is a new version, and old versions stay readable. Version numbers read `goal.stack.graph.roadmap.interview`, so they show which part moved.

## How it works

```
request → Understanding → Role intelligence → Knowledge graph → Profiling
                                                                    │
History ← Commit ← Validation ← Interview config ← Roadmap ←────────┘
                       ▲
              Impact analysis (changes only)
```

Eight agents in `backend_M22_Follow_Your_Goal/agents/`, run by `orchestrator.py` with typed inputs and outputs, a validation step before anything is committed, `awaiting_approval` for significant changes, and a `WorkflowRun` row per run (the History tab's audit trail).

| Agent | Does |
|---|---|
| `understanding` | Free text to role, stack, level, deadline, hours. Rules first, then a model only if one is configured |
| `role_intel` | Role and stack to weighted competencies, boosted up to 50% by how often postings named them |
| `knowledge_graph` | Adds strong prerequisites (0.7 or more, two hops) as foundations and marks what other goals share |
| `profiling` | Reads M04 mastery, M01 resume claims, M03 coding profiles and M06 goal-interview reports |
| `roadmap` | Status, priority, effort, milestones and feasibility against the deadline |
| `interview` | A blueprint per configuration, priced as M06 prices a session |
| `monitor` | Readiness, gaps with root causes, strongest and weakest, next action, alignment |
| `impact` | Before and after comparison for a proposed change |

Events (`events.py`) such as `GOAL_CREATED`, `ASSESSMENT_COMPLETED` and `ROADMAP_REVISED` are stored. Handlers re-assess on new evidence, and a re-plan is committed only when a competency's status actually moves.

### Catalogue

`catalogue/roles.yaml`, `areas.yaml` and `stacks.yaml` are authored. `catalogue/haveloc_index.json` is generated from the postings (80 postings, 43 roles with at least one, 9 unmatched and listed so they can be added as roles):

```bat
python -m backend_M22_Follow_Your_Goal.jobs.sync_haveloc
python -m backend_M22_Follow_Your_Goal.jobs.refresh_graph
```

## API (`/v1/goals`)

| Method | Path | Purpose |
|---|---|---|
| GET | `/catalogue`, `/catalogue/roles/{id}?stack=slot:option,...` | The catalogue, or one role resolved with a stack |
| POST | `/understand`, `/preview` | Read a goal from text, or preview one without setting it |
| GET, POST | `` | Overview of every goal, or set a goal |
| GET, PUT | `/{goal_id}` | The dashboard, or title, priority and status |
| GET | `/{goal_id}/graph`, `/roadmap`, `/history`, `/versions/{n}` | |
| PUT | `/{goal_id}/roadmap/{concept}/mark` | studying, studied, skip or clear |
| POST | `/{goal_id}/changes`, `/changes/{id}/approve`, `/reject` | Propose, approve, reject |
| GET, POST, PUT, DELETE | `/{goal_id}/interviews[/{series}]` | Configurations (every edit is a new version) |
| GET | `/{goal_id}/interviews/{config_id}/blueprint` | What M06 plans from |
| POST | `/{goal_id}/attempts`, `/{goal_id}/sync` | Record an attempt, or read new evidence now |
| GET | `/{goal_id}/plan` | Pace, what first and next, topics, problem solving, projects, timetable |
| PUT, GET | `/{goal_id}/schedule`, `/{goal_id}/schedule.ics` | Study days and session length, and the calendar export |
| POST, DELETE | `/practice`, `/practice/{id}` | The student's own problem log |
| GET | `/context/{candidate_id}` | The Goal Context for other modules |
| POST | `/fit` | A job description against the student's goals |
| GET | `/question-gaps` | Competencies with too few questions, for M05 |
| POST | `/events` | Another module reports an event (service secret) |

Every route is the student's own, with `candidate_guard` and owner checks on each goal and configuration.

## Tests

`tests/test_scenarios.py` has one test per acceptance scenario in the brief: a full-stack goal with a layered graph and roadmap, a second independent goal sharing competencies, another student refused, React to Angular explained then applied on approval, Frontend to Full Stack keeping progress, repeated failures becoming a gap, a fixed interview configuration keeping its distribution, resume and coding profiles feeding the profile, the Goal Context following a change, and History keeping every version and run. The fake upstreams copy the producers' real response shapes.

## Changes made in other repos

- **GitHub_Analyzer (M03):** Codeforces stats carry `tag_levels`, and `GET /v1/repos` lists a student's analysed repositories.
- **Memory (M04):** the ontology grew to 323 concepts, with `facets`, `list_aliases` and `related` edges, and `GET /v1/concepts/graph`.
- **Question_Intelligence (M05):** 19 new goal banks (841 items), 14 round types and `GET /v1/bank/coverage`. Generated items stay practice-only until a reviewer approves them.
- **Mock_Interview_Engine (M06):** `goal_config_id` on session create plans from M22's blueprint.
- **Evaluation_Engine (M13):** rubrics for the new round types.
- **Platform_Shell:** `/goals` in the menu and `goals` mapped to 8122 in the proxy.
