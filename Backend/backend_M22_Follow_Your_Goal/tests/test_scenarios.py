"""The brief's ten end-to-end scenarios (§13), each against the real API with
every other module faked from its own shapes."""

from __future__ import annotations

from .conftest import OTHER, STUDENT, mastery_row, report, student


def create(client, role_id: str, **extra) -> str:
    r = client.post("/v1/goals", json={"role_id": role_id, **extra}, headers=student())
    assert r.status_code == 201, r.text
    return r.json()["goal_id"]


def dashboard(client, goal_id: str) -> dict:
    r = client.get(f"/v1/goals/{goal_id}", headers=student())
    assert r.status_code == 200, r.text
    return r.json()


# ── 1. A Full Stack goal gets a detailed graph and roadmap ─────────────────


def test_full_stack_goal_has_a_layered_graph_and_a_roadmap(client):
    gid = create(client, "full_stack_developer", deadline="2027-06-30", hours_per_week=8)
    graph = client.get(f"/v1/goals/{gid}/graph", headers=student()).json()
    areas = set(graph["areas"])
    assert {"frontend", "backend", "databases", "system_design", "dsa", "devops", "behavioural"} <= areas
    nodes = {n["concept_id"]: n for n in graph["nodes"]}
    # Not a flat list: React stands on JavaScript, and the edge is in the graph.
    assert "concept:javascript" in nodes["concept:react"]["prerequisites"]
    assert any(e["src"] == "concept:javascript" and e["dst"] == "concept:react" for e in graph["edges"])
    assert (
        nodes["concept:react"]["tier"] == "stack"
        and nodes["concept:react"]["depth"] > nodes["concept:javascript"]["depth"]
    )
    assert any(n["tier"] == "foundation" for n in graph["nodes"]), "prerequisites outside the role join as foundations"
    roadmap = client.get(f"/v1/goals/{gid}/roadmap", headers=student()).json()
    assert roadmap["milestones"] and roadmap["total_hours"] > 0
    order = [c for m in roadmap["milestones"] for c in m["concepts"]]
    assert order.index("concept:javascript") < order.index("concept:react"), "prerequisites first"
    item = next(i for i in roadmap["items"] if i["concept_id"] == "concept:react")
    for key in (
        "current",
        "target",
        "priority",
        "prerequisites",
        "effort_hours",
        "status",
        "confidence",
        "last_evaluated",
        "why",
    ):
        assert key in item


# ── 2 & 3. A second goal leaves the first alone; shared competencies ───────


def test_a_second_goal_is_independent_and_shares_competencies(client, reader):
    first = create(client, "full_stack_developer", stack={"backend_stack": "python_fastapi"})
    before = dashboard(client, first)
    second = create(client, "ml_engineer")
    after = dashboard(client, first)
    assert before["goal"]["version"] == after["goal"]["version"] == 1
    assert before["graph_summary"]["nodes"] == after["graph_summary"]["nodes"]
    overview = client.get("/v1/goals", headers=student()).json()
    assert len(overview["goals"]) == 2
    shared = {s["concept_id"] for s in overview["shared"]}
    assert "concept:python_language" in shared and "concept:dynamic_programming" in shared
    ml_graph = client.get(f"/v1/goals/{second}/graph", headers=student()).json()
    py = next(n for n in ml_graph["nodes"] if n["concept_id"] == "concept:python_language")
    assert py["shared_with"] == ["Full Stack Developer"]
    # Evidence on a shared competency counts for both goals at once.
    reader.mastery = [mastery_row("concept:python_language", 0.8, n=4)]
    for gid in (first, second):
        items = client.get(f"/v1/goals/{gid}/roadmap", headers=student()).json()["items"]
        assert next(i for i in items if i["concept_id"] == "concept:python_language")["status"] == "demonstrated"
    plan = overview["week"]["plan"]
    assert len({p["concept_id"] for p in plan}) == len(plan), "a shared item is planned once"


def test_another_student_cannot_read_a_goal(client):
    gid = create(client, "data_analyst")
    assert client.get(f"/v1/goals/{gid}", headers=student(OTHER)).status_code == 403


# ── 4. React → Angular: graph, roadmap and interview change ────────────────


def test_changing_react_to_angular_is_explained_then_applied(client, reader):
    reader.mastery = [
        mastery_row("concept:javascript", 0.8, n=5),
        mastery_row("concept:react", 0.75, n=4),
        mastery_row("concept:component_architecture", 0.72, n=3),
    ]
    gid = create(client, "frontend_engineer")
    r = client.post(
        f"/v1/goals/{gid}/changes",
        json={"kind": "stack", "stack": {"frontend_framework": "angular"}},
        headers=student(),
    )
    assert r.status_code == 201, r.text
    proposal = r.json()
    assert proposal["status"] == "pending" and proposal["significant"]
    impact = proposal["impact"]
    introduced = {x["concept_id"] for x in impact["introduced"]}
    removed = {x["concept_id"] for x in impact["removed"]}
    preserved = {x["concept_id"] for x in impact["preserved"]}
    assert "concept:angular" in introduced and "concept:react" in removed
    assert {"concept:javascript", "concept:component_architecture"} <= preserved
    assert "concept:angular" in {x["concept_id"] for x in impact["transferable"]}, "builds on shown component work"
    assert impact["explanation"] and "Nothing you have shown is deleted" in " ".join(impact["explanation"])
    # Nothing changes until it is approved.
    assert dashboard(client, gid)["goal"]["stack"]["frontend_framework"] == "react"
    ok = client.post(f"/v1/goals/{gid}/changes/{proposal['id']}/approve", headers=student())
    assert ok.status_code == 200, ok.text
    assert ok.json()["counters"]["stack"] == 2
    graph = client.get(f"/v1/goals/{gid}/graph", headers=student()).json()
    ids = {n["concept_id"] for n in graph["nodes"]}
    assert "concept:angular" in ids and "concept:react" not in ids
    js = next(n for n in graph["nodes"] if n["concept_id"] == "concept:javascript")
    assert js["status"] == "demonstrated", "transferable JavaScript progress is kept"
    interviews = client.get(f"/v1/goals/{gid}/interviews", headers=student()).json()
    default = next(c for c in interviews["configs"] if c["is_default"])
    assert default["version"] == 2 and default["note"].startswith("Changing the stack")
    bp = client.get(f"/v1/goals/{gid}/interviews/{default['id']}/blueprint", headers=student()).json()
    frontend = next(s for s in bp["segments"] if s["area"] == "frontend")
    assert "concept:react" not in frontend["concept_ids"]
    history = client.get(f"/v1/goals/{gid}/history", headers=student()).json()
    assert [v["number"] for v in history["versions"]] == [2, 1]
    assert history["versions"][1]["stack_label"].startswith("React")
    types = [e["type"] for e in history["events"]]
    assert {"CHANGE_PROPOSED", "CHANGE_APPROVED", "STACK_CHANGED", "ROADMAP_REVISED"} <= set(types)
    assert any(n["title"] == "Your goal changed" for n in reader.notified)


# ── 5. Frontend → Full Stack keeps frontend progress ───────────────────────


def test_frontend_to_full_stack_keeps_frontend_progress(client, reader):
    reader.mastery = [
        mastery_row(c, 0.78, n=4)
        for c in ("concept:html_semantics", "concept:css_layout", "concept:javascript", "concept:react")
    ]
    gid = create(client, "frontend_engineer")
    before = client.get(f"/v1/goals/{gid}/roadmap", headers=student()).json()
    shown_before = {i["concept_id"] for i in before["items"] if i["status"] == "demonstrated"}
    proposal = client.post(
        f"/v1/goals/{gid}/changes", json={"kind": "role", "role_id": "full_stack_developer"}, headers=student()
    ).json()
    impact = proposal["impact"]
    assert {x["area"] for x in impact["introduced"]} >= {"backend", "databases"}
    # Frontend Engineer already has a little system design; Full Stack has more.
    assert "system_design" in {x["area"] for x in impact["reweighted"] + impact["introduced"]}
    assert impact["evidence_kept"] >= 4
    client.post(f"/v1/goals/{gid}/changes/{proposal['id']}/approve", headers=student())
    after = client.get(f"/v1/goals/{gid}/roadmap", headers=student()).json()
    shown_after = {i["concept_id"] for i in after["items"] if i["status"] == "demonstrated"}
    assert shown_before <= shown_after
    assert dashboard(client, gid)["goal"]["role_id"] == "full_stack_developer"


# ── 6. Repeated failures update the estimate and the roadmap ───────────────


def test_repeated_failures_become_a_gap_that_moves_the_plan(client, reader):
    reader.mastery = [mastery_row("concept:indexing", 0.35, n=2, state="weak")]
    gid = create(client, "backend_engineer")
    config = next(
        c for c in client.get(f"/v1/goals/{gid}/interviews", headers=student()).json()["configs"] if c["is_default"]
    )
    for sid in ("11111111-aaaa-4000-8000-000000000001", "11111111-aaaa-4000-8000-000000000002"):
        client.post(f"/v1/goals/{gid}/attempts", json={"session_id": sid, "config_id": config["id"]}, headers=student())
        reader.reports[sid] = report(
            sid, [("concept:query_optimisation", "incorrect"), ("concept:api_design", "correct")]
        )
    synced = client.post(f"/v1/goals/{gid}/sync", headers=student()).json()
    assert synced["scored"] == 2 and "concept:query_optimisation" in synced["gaps"]
    roadmap = client.get(f"/v1/goals/{gid}/roadmap", headers=student()).json()
    gap = next(g for g in roadmap["gaps"] if g["concept_id"] == "concept:query_optimisation")
    assert gap["kind"] == "repeated_misses" and "Database Indexing" in gap["root_causes"]
    item = next(i for i in roadmap["items"] if i["concept_id"] == "concept:query_optimisation")
    assert item["status"] == "gap" and item["band"] == "high"
    events = [e["type"] for e in client.get(f"/v1/goals/{gid}/history", headers=student()).json()["events"]]
    assert "COMPETENCY_GAP_DETECTED" in events and "ASSESSMENT_COMPLETED" in events and "ROADMAP_REVISED" in events
    assert any("query" in n["title"].lower() or "Query" in n["title"] for n in reader.notified)
    weak = client.post(
        f"/v1/goals/{gid}/interviews", json={"mode": "weakness", "name": "Fix my gaps"}, headers=student()
    ).json()
    bp = client.get(f"/v1/goals/{gid}/interviews/{weak['id']}/blueprint", headers=student()).json()
    assert "concept:query_optimisation" in [c for s in bp["segments"] for c in s["concept_ids"]]
    dash = dashboard(client, gid)
    assert dash["next_action"]["kind"] == "gap"
    assert dash["trends"][0]["points"][0]["areas"]


# ── 7. A fixed configuration gives the same distribution every time ────────


def test_a_fixed_configuration_keeps_its_distribution(client, reader):
    gid = create(client, "full_stack_developer")
    mix = {"frontend": 20, "backend": 25, "databases": 15, "system_design": 20, "dsa": 10, "behavioural": 10}
    cfg = client.post(
        f"/v1/goals/{gid}/interviews",
        json={"mode": "role", "name": "Full stack, fixed", "mix": mix, "minutes": 45},
        headers=student(),
    ).json()
    first = client.get(f"/v1/goals/{gid}/interviews/{cfg['id']}/blueprint", headers=student()).json()
    client.post(
        f"/v1/goals/{gid}/attempts",
        json={"session_id": "22222222-bbbb-4000-8000-000000000001", "config_id": cfg["id"]},
        headers=student(),
    )
    second = client.get(f"/v1/goals/{gid}/interviews/{cfg['id']}/blueprint", headers=student()).json()
    per_area = lambda bp: {s["area"]: s["question_budget"] for s in bp["segments"]}  # noqa: E731
    assert per_area(first) == per_area(second)
    # 45 minutes is 18 questions at M06's own pricing (warm-up, closing, 2 min each).
    assert per_area(first) == {
        "frontend": 4,
        "backend": 4,
        "databases": 3,
        "system_design": 3,
        "dsa": 2,
        "behavioural": 2,
    }
    assert first["questions"] == 18
    # Editing the mix is a new version; the old one stays for its attempts.
    edited = client.put(
        f"/v1/goals/{gid}/interviews/{cfg['series']}",
        json={"mode": "role", "mix": {**mix, "dsa": 20, "behavioural": 0}, "minutes": 45},
        headers=student(),
    ).json()
    assert edited["version"] == 2 and edited["series"] == cfg["series"]
    listed = next(
        c
        for c in client.get(f"/v1/goals/{gid}/interviews", headers=student()).json()["configs"]
        if c["series"] == cfg["series"]
    )
    assert [v["version"] for v in listed["versions"]] == [1, 2]
    assert listed["attempts"][0]["version"] == 1


# ── 8. Resume and GitHub contribute evidence ───────────────────────────────


def test_resume_and_coding_profiles_feed_the_profile(client, reader):
    reader.resumes = [
        {
            "id": "r1",
            "is_active": True,
            "created_at": "2026-10-01T00:00:00",
            "skill_mentions": [{"surface": "SQL", "concept_id": "concept:sql_queries", "context": "project_tech"}],
            "resolved_concepts": {"SQL": "concept:sql_queries"},
            "unresolved_skills": ["React"],
            "parsed_skills": ["SQL", "React"],
        }
    ]
    reader.coding = {"profiles": [{"platform": "leetcode", "stats": {"topic_counts": {"Dynamic Programming": 41}}}]}
    gid = create(client, "full_stack_developer")
    graph = client.get(f"/v1/goals/{gid}/graph", headers=student()).json()
    nodes = {n["concept_id"]: n for n in graph["nodes"]}
    assert nodes["concept:react"]["status"] == "claimed", "a resume read before React existed still claims it"
    assert nodes["concept:sql_queries"]["evidence"]["claimed"] == ["used in a project"]
    assert "41 problems" in nodes["concept:dynamic_programming"]["evidence"]["practice"][0]
    assert nodes["concept:dynamic_programming"]["status"] == "claimed"
    readiness = dashboard(client, gid)["readiness"]
    assert readiness["claimed"] > 0 and readiness["demonstrated"] == 0
    assert any("only claimed" in line for line in readiness["explanation"])


# ── 9. Goal context propagates to the platform ─────────────────────────────


def test_the_goal_context_follows_a_change(client, reader):
    gid = create(client, "backend_engineer", stack={"backend_stack": "java_spring"})
    ctx = client.get(f"/v1/goals/context/{STUDENT}", headers=student()).json()
    goal = ctx["goals"][0]
    assert goal["stack"]["backend_stack"] == "java_spring" and ctx["focus_concepts"]
    assert goal["default_config_id"] and "backend_verbal" in goal["tracks"]
    assert client.get(f"/v1/goals/context/{STUDENT}", headers=student(OTHER)).status_code == 403
    p = client.post(
        f"/v1/goals/{gid}/changes",
        json={"kind": "stack", "stack": {"backend_stack": "python_fastapi"}},
        headers=student(),
    ).json()
    client.post(f"/v1/goals/{gid}/changes/{p['id']}/approve", headers=student())
    ctx = client.get(f"/v1/goals/context/{STUDENT}", headers=student()).json()
    goal = ctx["goals"][0]
    ids = {c["concept_id"] for c in goal["competencies"]}
    assert goal["stack"]["backend_stack"] == "python_fastapi" and goal["counters"]["stack"] == 2
    assert "concept:fastapi" in ids and "concept:spring_boot" not in ids
    bp = client.get(f"/v1/goals/configs/{goal['default_config_id']}/blueprint", headers=student()).json()
    backend = next(s for s in bp["segments"] if s["area"] == "backend")
    assert bp["version"] == 2 and "concept:spring_boot" not in backend["concept_ids"]


# ── 10. History stays readable ─────────────────────────────────────────────


def test_history_keeps_every_version_and_run(client):
    gid = create(client, "data_engineer")
    client.post(f"/v1/goals/{gid}/changes", json={"kind": "target", "target_level": "stand_out"}, headers=student())
    history = client.get(f"/v1/goals/{gid}/history", headers=student()).json()
    assert [v["number"] for v in history["versions"]] == [2, 1]
    assert history["versions"][0]["target_level"] == "stand_out"
    v1 = client.get(f"/v1/goals/{gid}/versions/1", headers=student()).json()
    assert v1["target_level"] == "interview_ready" and v1["roadmap"]["items"]
    runs = history["workflows"]
    assert {r["workflow"] for r in runs} >= {"create_goal", "change_target"}
    steps = next(r for r in runs if r["workflow"] == "create_goal")["steps"]
    assert [s["step"] for s in steps] == ["understand", "analysis", "duplicate_check", "validate", "commit"]
    assert all(s["status"] == "ok" for s in steps)
