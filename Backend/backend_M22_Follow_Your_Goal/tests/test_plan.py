"""The plan beside the roadmap (2026-11-19) — the AIE Head's five asks, each
held to the evidence it claims to rest on:

1. problem solving by pattern and difficulty — Codeforces' per-topic levels,
   LeetCode's totals kept apart, the student's own log labelled as theirs;
2. weak / average / strong per topic — only marked answers make a label, and
   "not yet assessed" is never "weak"; the student's own courses named;
3. project gaps — the goal's technologies against what analysed repositories
   use, and the last answer kept when M03 forgets (it keeps analyses in memory);
4. a personalised timetable on the days and at the time the student chose;
5. what first, what next, with dates drawn at the pace the student actually
   keeps — measured from the plan's own history, never invented in week one.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from backend_M22_Follow_Your_Goal.agents import plan as plan_agent
from backend_M22_Follow_Your_Goal.schemas import Roadmap, RoadmapItem

from .conftest import OTHER, mastery_row, student


def create(client, role_id: str = "backend_engineer", **extra) -> str:
    body = {"role_id": role_id, "deadline": "2027-03-01", "hours_per_week": 6, **extra}
    r = client.post("/v1/goals", json=body, headers=student())
    assert r.status_code == 201, r.text
    return r.json()["goal_id"]


def plan(client, goal_id: str) -> dict:
    r = client.get(f"/v1/goals/{goal_id}/plan", headers=student())
    assert r.status_code == 200, r.text
    return r.json()


# ── 5. what first, what next ─────────────────────────────────────────────────


def test_the_path_is_prerequisites_first_with_dates_at_the_planned_pace_in_week_one(client):
    gid = create(client)
    view = plan(client, gid)
    steps = view["path"]
    assert steps and view["path_total"] >= len(steps)
    seen: set[str] = set()
    for step in steps:
        assert set(step["after"]) <= seen, "a step lists only what came before it"
        assert step["starts"] <= step["ends"]
        seen.add(step["name"])
    pace = view["pace"]
    assert pace["status"] == "measuring" and pace["measured_hours_per_week"] is None
    assert pace["hours_per_week"] == 6.0, "week one: the plan's own hours, nothing invented"


def item(cid: str, hours: float, status: str = "not_started") -> RoadmapItem:
    return RoadmapItem(
        concept_id=cid,
        name=cid,
        area="dsa",
        tier="core",
        status=status,
        current=None,
        target=0.7,
        gap=1.0,
        priority=50.0,
        band="medium",
        effort_hours=hours,
        confidence=0.0,
    )


def roadmap(*items: RoadmapItem) -> Roadmap:
    return Roadmap(
        items=list(items),
        milestones=[],
        total_hours=sum(i.effort_hours for i in items),
        available_hours=None,
        weeks_left=None,
        feasibility="open",
        feasibility_note="",
        generated_at=datetime(2026, 11, 19),
    )


def test_pace_is_the_drop_in_work_left_and_moves_the_finish():
    today = date(2026, 12, 10)
    created = datetime(2026, 11, 19)  # three weeks ago
    first = {"a": 5.0, "b": 5.0, "c": 8.0}
    # a is demonstrated now (5 h done), b half-way (2.5 h done), c untouched.
    now = roadmap(item("a", 0.0, "demonstrated"), item("b", 2.5, "in_progress"), item("c", 8.0))
    slow = plan_agent.pace(
        now, created=created, first_effort=first, hours_per_week=10, deadline=date(2026, 12, 14), today=today
    )
    assert slow.done_hours == 7.5 and slow.measured_hours_per_week == 2.5
    assert slow.status == "behind" and slow.weeks_late > 0
    # 24 Dec audit, A40: the note says what the plan does, never a far date or an hours-a-week demand.
    assert "more than fits before your deadline" in slow.note
    assert "hours a week" not in slow.note and str(slow.projected_finish.year) not in slow.note
    fast = plan_agent.pace(
        now,
        created=created,
        first_effort={**first, "c": 30.0},
        hours_per_week=10,
        deadline=date(2027, 6, 1),
        today=today,
    )
    assert fast.measured_hours_per_week > slow.measured_hours_per_week
    assert fast.projected_finish < slow.projected_finish + timedelta(days=365)


# ── 2. weak, average, strong — and not yet assessed ──────────────────────────


def test_topic_labels_come_from_marked_answers_and_name_the_course(client, reader):
    reader.mastery = [
        mastery_row("concept:sql_queries", 0.85, n=4),
        mastery_row("concept:transactions_acid", 0.55, n=3),
        mastery_row("concept:indexing", 0.2, n=3),
    ]
    reader.resumes = [
        {
            "id": "r1",
            "is_active": True,
            "created_at": "2026-10-01T00:00:00",
            "skill_mentions": [{"surface": "Redis", "concept_id": "concept:redis", "context": "project_tech"}],
            "resolved_concepts": {"Redis": "concept:redis"},
            "unresolved_skills": [],
            "parsed_skills": ["Redis"],
        }
    ]
    reader.coursework = {
        "curriculum_id": "cse-2023",
        "semester": 5,
        "courses": [
            {
                "code": "23CSE301",
                "title": "Database Management Systems",
                "semester": 4,
                "current": False,
                "concepts": ["concept:sql_queries", "concept:indexing"],
            }
        ],
        "studied_concepts": ["concept:sql_queries", "concept:indexing"],
    }
    gid = create(client)
    view = plan(client, gid)
    topics = {t["concept_id"]: t for area in view["topics"] for t in area["topics"]}
    assert topics["concept:sql_queries"]["strength"] == "strong"
    assert topics["concept:transactions_acid"]["strength"] == "average"
    assert topics["concept:indexing"]["strength"] == "weak"
    assert topics["concept:indexing"]["courses"] == ["Database Management Systems (semester 4)"]
    redis = topics["concept:redis"]
    assert redis["strength"] == "unassessed", "a resume line is never a level"
    assert "On your resume" in redis["basis"]
    assert view["courses_read"] is True
    databases = next(a for a in view["topics"] if a["area"] == "databases")
    assert databases["counts"]["weak"] >= 1 and databases["topics"][0]["strength"] == "weak", "weakest first"


# ── 1. problem solving by pattern and difficulty ─────────────────────────────


def test_patterns_count_by_difficulty_and_say_the_next_step(client, reader):
    reader.coding = {
        "profiles": [
            {
                "platform": "codeforces",
                "stats": {
                    "tag_counts": [{"tag": "Two Pointers", "solved": 7}],
                    "tag_levels": [{"tag": "Two Pointers", "solved": 7, "easy": 3, "medium": 3, "hard": 1}],
                },
            },
            {"platform": "leetcode", "stats": {"tag_counts": [{"tag": "Two Pointers", "solved": 12}]}},
        ]
    }
    gid = create(client)
    view = plan(client, gid)
    ps = view["problem_solving"]
    assert ps["linked"] is True
    tp = next(p for p in ps["patterns"] if p["concept_id"] == "concept:two_pointers")
    assert tp["solved"] == {"easy": 3, "medium": 3, "hard": 1}
    assert tp["unrated"] == 12, "LeetCode's topic total is kept, not guessed into a difficulty"
    assert tp["level"] == "medium" and tp["next_step"] == "Solve 1 more Hard Two Pointers problem"
    assert any("Codeforces" in s for s in tp["sources"]) and any("Leetcode" in s for s in tp["sources"])
    assert not any(p["name"] in ("Control Flow", "Functions and Scope") for p in ps["patterns"]), "foundations"

    logged = client.post(
        "/v1/goals/practice",
        json={"concept_id": "concept:two_pointers", "difficulty": "hard", "count": 1},
        headers=student(),
    )
    assert logged.status_code == 201
    tp = next(p for p in plan(client, gid)["problem_solving"]["patterns"] if p["concept_id"] == "concept:two_pointers")
    assert tp["level"] == "hard" and any(s.startswith("Your log") for s in tp["sources"])
    entry = logged.json()["id"]
    assert client.delete(f"/v1/goals/practice/{entry}", headers=student(OTHER)).status_code == 404
    assert client.delete(f"/v1/goals/practice/{entry}", headers=student()).status_code == 204


def test_just_getting_started_puts_easy_in_every_pattern_first(client, reader):
    """The welcome's "Just getting started" (M04 /coursework, 2026-12-22): no Medium anywhere until every
    pattern has its Easy problems, and the focus is the first pattern still without them."""
    reader.coding = {
        "profiles": [
            {
                "platform": "codeforces",
                "stats": {"tag_levels": [{"tag": "Two Pointers", "solved": 3, "easy": 3, "medium": 0, "hard": 0}]},
            }
        ]
    }
    gid = create(client)
    usual = next(p for p in plan(client, gid)["problem_solving"]["patterns"] if p["concept_id"] == "concept:two_pointers")
    assert usual["next_step"] == "Solve 3 more Medium Two Pointers problems"

    reader.coursework = {"courses": [], "studied_concepts": [], "just_getting_started": True, "coding_concepts": []}
    ps = plan(client, gid)["problem_solving"]
    assert ps["starting_out"] is True
    tp = next(p for p in ps["patterns"] if p["concept_id"] == "concept:two_pointers")
    assert tp["next_step"] == plan_agent.EASY_FIRST and tp["next_problems"] == []
    first_without_easy = next(p["name"] for p in ps["patterns"] if not p["done"]["easy"])
    assert ps["focus"] == first_without_easy != "Two Pointers"


def test_once_every_pattern_has_its_easy_the_usual_ladder_returns():
    patterns = [
        plan_agent.Pattern(
            concept_id=f"concept:p{i}", name=f"P{i}", depth=i, solved={"easy": 3, "medium": 0, "hard": 0}, unrated=0,
            sources=[], level="easy", done={"easy": True, "medium": False, "hard": False}, next_step="usual",
            interview="unassessed",
        )
        for i in range(3)
    ]
    assert plan_agent._easy_first(patterns) is False
    assert all(p.next_step == "usual" for p in patterns)


# ── 3. project gaps from the GitHub analyser ─────────────────────────────────

REPO = {
    "id": "r1",
    "repo": "varun/todo-api",
    "status": "ready",
    "analysed_at": 1.0,
    "languages": {"Python": 1800},
    "frameworks": ["fastapi"],
    "has_tests": True,
    "has_ci": False,
    "has_dockerfile": False,
    "has_readme": True,
    "loc_total": 1800,
}


def test_project_gaps_are_the_goals_technologies_no_repository_uses(client, reader):
    reader.repos = [REPO]
    gid = create(client, stack={"language": "python", "backend_stack": "python_fastapi"})
    projects = plan(client, gid)["projects"]
    shown = {t["name"]: t["repos"] for t in projects["shown"]}
    assert projects["state"] == "ok" and shown.get("FastAPI") == ["varun/todo-api"]
    missing = [t["name"] for t in projects["missing"]]
    assert "Docker" in missing and "FastAPI" not in missing
    assert "ideas" not in projects
    docker = next(t for t in projects["missing"] if t["name"] == "Docker")
    assert docker["status"] in {"gap", "not_started", "claimed", "studied", "in_progress"} and docker["hours"] >= 0
    summary = projects["summary"]
    assert summary["shown"] == len(projects["shown"])
    assert summary["total"] == len(projects["shown"]) + len(projects["missing"])
    assert summary["missing"] == [t["name"] for t in projects["missing"]]

    reader.repos = []  # M03 restarted and forgot its analyses
    again = plan(client, gid)["projects"]
    assert "FastAPI" in {t["name"] for t in again["shown"]}, "what M03 said last is kept"


def test_an_ml_repository_shows_the_ml_technologies(client, reader):
    reader.repos = [{**REPO, "frameworks": ["scikit-learn", "pandas"], "languages": {"Python": 900}}]
    gid = create(client, role_id="ml_engineer")
    projects = plan(client, gid)["projects"]
    shown = {t["name"] for t in projects["shown"]}
    missing = {t["name"] for t in projects["missing"]}
    assert "scikit-learn" in shown and "scikit-learn" not in missing

    reader.repos = [REPO]
    other = plan(client, gid)["projects"]
    assert "scikit-learn" in {t["name"] for t in other["missing"]}


def test_repositories_we_cannot_see_give_no_gap(client, reader):
    gid = create(client)
    for repos, state in ((None, "unavailable"), ([], "none_analysed")):
        reader.repos = repos
        projects = plan(client, gid)["projects"]
        assert projects["state"] == state
        assert projects["shown"] == [] and projects["missing"] == []
        assert projects["summary"]["missing"] == [] and projects["summary"]["total"] > 0


def test_repositories_the_graph_cannot_read_give_no_gap(client, reader):
    reader.repos = [REPO]
    reader.m04_up = False  # nothing can be resolved to a concept: that is not the student's gap
    projects = plan(client, create(client))["projects"]
    assert projects["state"] == "unresolved"
    assert projects["shown"] == [] and projects["missing"] == [] and projects["summary"]["missing"] == []


def test_no_analysed_repository_is_said_plainly(client, reader):
    reader.repos = None
    gid = create(client)
    assert plan(client, gid)["projects"]["state"] == "unavailable"


# ── 4. the timetable ─────────────────────────────────────────────────────────


def test_the_timetable_uses_the_students_days_time_and_length(client):
    gid = create(client, hours_per_week=6)
    r = client.put(
        f"/v1/goals/{gid}/schedule",
        json={"days": [0, 2, 4], "start": "18:30", "session_minutes": 90},
        headers=student(),
    )
    assert r.status_code == 200
    tt = plan(client, gid)["timetable"]
    assert tt["days"] == [0, 2, 4] and tt["sessions_per_week"] == 4
    for day in tt["plan"]:
        assert date.fromisoformat(day["day"]).weekday() in (0, 2, 4)
        assert day["sessions"][0]["start"] == "18:30" and day["sessions"][0]["end"] == "20:00"
    kinds = {s["kind"] for day in tt["plan"] for s in day["sessions"]}
    assert "learn" in kinds
    bad = client.put(
        f"/v1/goals/{gid}/schedule", json={"days": [9], "start": "18:30", "session_minutes": 60}, headers=student()
    )
    assert bad.status_code == 422
    assert client.get(f"/v1/goals/{gid}/plan", headers=student(OTHER)).status_code in (403, 404)


def test_the_week_is_interleaved_with_a_goal_interview_last():
    kinds = plan_agent._week_kinds(10, problems=0.3, practise=True)
    assert len(kinds) == 10 and kinds[-1] == "interview"
    assert "project" not in kinds and kinds.count("review") == 1
    assert "practise" in kinds
    assert all(not (a == b == "practise") for a, b in zip(kinds, kinds[1:], strict=False)), "spread, not bunched"


def test_the_week_has_no_slot_reserved_for_projects():
    assert plan_agent._week_kinds(4, problems=0.0, practise=False) == ["learn", "learn", "learn", "interview"]


def test_the_timetable_never_schedules_a_project_session(client):
    gid = create(client, hours_per_week=8)
    tt = plan(client, gid)["timetable"]
    assert "project" not in {s["kind"] for d in tt["plan"] for s in d["sessions"]}


def test_the_calendar_file_is_stable_so_a_second_import_updates(client):
    gid = create(client)
    first = client.get(f"/v1/goals/{gid}/schedule.ics", headers=student())
    assert first.status_code == 200 and first.headers["content-type"].startswith("text/calendar")
    second = client.get(f"/v1/goals/{gid}/schedule.ics", headers=student()).text
    uids = [line for line in first.text.splitlines() if line.startswith("UID:")]
    assert uids and uids == [line for line in second.splitlines() if line.startswith("UID:")]
    assert first.text.count("BEGIN:VEVENT") == len(uids)


def test_learning_alternates_two_free_topics_and_never_jumps_a_prerequisite():
    """Live run, 2026-11-19: three hours of one topic in one evening. Two free
    topics now take turns, and a topic waits for what it builds on."""
    base = item("relational", 3.0)
    sql = item("sql", 3.0).model_copy(update={"prerequisites": ["relational"]})
    team = item("teamwork", 3.0)
    seq = [(i.concept_id, part) for i, part, _ in plan_agent.learn_sequence([base, sql, team], 1.0, limit=20)]
    assert seq[:2] == [("relational", 1), ("teamwork", 1)], "two free topics, in turn"
    pairs = list(zip(seq, seq[1:], strict=False))
    assert not any(a[0] == b[0] for a, b in pairs[:4]), "no topic twice in a row while another is free"
    first_sql = next(n for n, (c, _) in enumerate(seq) if c == "sql")
    last_base = max(n for n, (c, _) in enumerate(seq) if c == "relational")
    assert first_sql > last_base, "SQL waits until the relational model is finished"
    assert len(seq) == 9 and seq.count(("sql", 3)) == 1
