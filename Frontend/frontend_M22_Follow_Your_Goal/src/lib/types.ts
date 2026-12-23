/** M22's API shapes, as router.py serves them. */

export type Status = "demonstrated" | "in_progress" | "gap" | "claimed" | "studied" | "not_started";
export type Band = "high" | "medium" | "low";
export type Level = "get_started" | "interview_ready" | "stand_out";

export interface Option {
  id: string;
  name: string;
  why: string;
  watch: string;
  postings: number;
}

export interface Slot {
  id?: string;
  name: string;
  choose: "one" | "many";
  max: number;
  options: Option[];
}

export interface RoleSummary {
  id: string;
  name: string;
  category: string;
  summary: string;
  areas: { id: string; name: string; short: string; weight: number }[];
  stack: Record<string, string | string[]>;
  slots: string[];
  outside_scope: string | null;
  postings: number;
  companies: string[];
  names_in_postings: string[];
  /** The phrases the goal reader matches postings with ("sde", "software developer"). */
  phrases?: string[];
}

export interface Catalogue {
  version: string;
  categories: { id: string; name: string }[];
  roles: RoleSummary[];
  haveloc: { postings: number; synced_at: string | null; unmatched: number };
  levels: Record<Level, { label: string; p: number; blurb: string }>;
  slots: Record<string, Slot>;
}

export interface RoleDetail {
  id: string;
  name: string;
  category: string;
  summary: string;
  outside_scope: string | null;
  stack: Record<string, string | string[]>;
  stack_label: string;
  areas: {
    id: string;
    name: string;
    short: string;
    track: string;
    weight: number;
    competencies: { concept_id: string; name: string; tier: string; weight: number; asked_in: number; facets: string[] }[];
  }[];
  slots: (Slot & { id: string })[];
  postings: {
    count: number;
    companies: string[];
    names: string[];
    list: { file: string; company: string; title: string; role: string; ctc_lpa: number | null; via: string }[];
    top_skills: { concept_id: string; name: string; count: number }[];
  };
  interview_mix: Record<string, number>;
}

export interface Milestone {
  index: number;
  title: string;
  areas: string[];
  concepts: string[];
  hours: number;
  starts_week: number;
  ends_week: number;
  due: string | null;
}

export interface AreaInfo {
  name: string;
  short: string;
  track: string;
  weight: number;
  concepts: string[];
  count: number;
}

export interface Readiness {
  score: number;
  demonstrated: number;
  in_progress: number;
  claimed: number;
  unassessed: number;
  confidence: number;
  prerequisites_in_place: number;
  by_area: Record<string, { weight: number; readiness: number; demonstrated: number; total: number; name: string }>;
  explanation: string[];
}

export interface Preview {
  role: string;
  stack: Record<string, string | string[]>;
  stack_label: string;
  competencies: number;
  by_tier: Record<string, number>;
  shared: { concept_id: string; name: string; with: string[] }[];
  readiness: Readiness;
  roadmap: { total_hours: number; feasibility: string; note: string; milestones: Milestone[] };
  interview_mix: Record<string, number>;
  questions: QuestionSummary;
  areas: Record<string, AreaInfo>;
}

export interface QuestionSummary {
  available: boolean;
  total?: number;
  concepts_covered?: number;
  concepts?: number;
  by_area?: Record<string, number>;
  thin?: { concept_id: string; name: string; questions: number }[];
}

export interface GoalOut {
  id: string;
  title: string;
  role_id: string;
  role: string;
  category: string;
  status: string;
  priority: number;
  target_level: Level;
  target_label: string;
  deadline: string | null;
  hours_per_week: number;
  stack: Record<string, string | string[]>;
  stack_label: string;
  slots: string[];
  version: number;
  counters: Record<string, number>;
  created_at: string;
  updated_at: string;
  outside_scope: string | null;
}

export interface NextAction {
  kind: string;
  title: string;
  body: string;
  link: string;
  concept_id?: string;
}

export interface Overview {
  goals: (GoalOut & {
    readiness?: number;
    /** False while the readiness rests on claims alone (24 Dec audit, A40). Absent from an older M22. */
    readiness_measured?: boolean;
    next_action?: NextAction;
    feasibility?: string;
    gaps?: number;
    hours_left?: number;
  })[];
  shared: { concept_id: string; name: string; goals: string[]; status: Status }[];
  shared_hours_saved: number;
  week: { hours: number; plan: { concept_id: string; name: string; hours: number; goals: string[]; status: Status; band: Band }[] };
  /** The role named at the welcome step, while there is no active goal. */
  profile_role?: string | null;
}

export interface Gap {
  concept_id: string;
  name: string;
  kind: string;
  detail: string;
  root_causes: string[];
  since: string | null;
}

export interface Dashboard {
  goal: GoalOut;
  readiness: Readiness;
  strongest: { concept_id: string; name: string; current: number; target: number; area: string }[];
  weakest: { concept_id: string; name: string; current: number; target: number; area: string; status: Status }[];
  gaps: Gap[];
  pending_prerequisites: { concept_id: string; name: string; blocks: string[]; count: number }[];
  milestones: Milestone[];
  milestone_progress: { demonstrated: number; total: number; open: number; milestones: number };
  feasibility: { status: string; note: string; total_hours: number; available_hours: number | null };
  alignment: { score: number | null; answers: number; on_goal: number; note: string };
  time: { goal_interviews: number; interview_minutes: number; answers_last_4_weeks: number };
  next_action: NextAction;
  trends: Trend[];
  sources: { module: string; name: string; ok: boolean; note: string }[];
  questions: QuestionSummary;
  graph_summary: {
    nodes: number;
    areas: Record<string, AreaInfo>;
    shared: number;
    postings: number;
    companies: string[];
    ontology: { version: string; source: string };
  };
  interview_mix: Record<string, number>;
  version: { number: number; counters: Record<string, number>; changed_at: string | null };
  pending_change: { id: string; kind: string; headline: string } | null;
}

export interface Trend {
  series: string;
  name: string;
  points: { session_id: string; version: number; at: string; overall: number | null; areas: Record<string, number | null> }[];
}

export interface RoadmapItem {
  concept_id: string;
  name: string;
  area: string;
  tier: string;
  status: Status;
  current: number | null;
  target: number;
  gap: number;
  priority: number;
  band: Band;
  effort_hours: number;
  confidence: number;
  last_evaluated: string | null;
  prerequisites: string[];
  waiting_on: string[];
  shared_with: string[];
  milestone: number | null;
  why: string[];
  reassess: boolean;
}

export interface Roadmap {
  items: RoadmapItem[];
  milestones: Milestone[];
  total_hours: number;
  available_hours: number | null;
  weeks_left: number | null;
  feasibility: string;
  feasibility_note: string;
  gaps: Gap[];
  areas: Record<string, AreaInfo>;
  marks: Record<string, { status: string; note: string; reassess_due: string | null }>;
  since_version: { number: number | null; at: string | null; changes: { concept_id: string; name: string; change: string; from?: string; to?: string }[] };
}

export interface GraphNode {
  concept_id: string;
  name: string;
  domain: string;
  level: string;
  area: string;
  areas: string[];
  tier: string;
  weight: number;
  because: string;
  depth: number;
  prerequisites: string[];
  dependents: string[];
  related: string[];
  facets: string[];
  asked_in: number;
  shared_with: string[];
  status: Status;
  current: number | null;
  target: number | null;
  priority: number;
  gap: boolean;
  questions: number;
  evidence: {
    state: string;
    mastery_p: number | null;
    confidence: number;
    n_direct: number;
    claimed: string[];
    practice: string[];
    held: number;
    missed: number;
    last_evidence_at: string | null;
  } | null;
}

export interface GoalGraph {
  nodes: GraphNode[];
  edges: { src: string; dst: string; kind: string; strength: number }[];
  areas: Record<string, AreaInfo>;
  hash: string;
  ontology: { version: string; source: string };
  version: number;
}

export interface Impact {
  kind: string;
  headline: string;
  introduced: ImpactRow[];
  removed: ImpactRow[];
  preserved: ImpactRow[];
  transferable: ImpactRow[];
  reweighted: ImpactRow[];
  evidence_kept: number;
  milestones_before: Milestone[];
  milestones_after: Milestone[];
  interview_before: Record<string, number>;
  interview_after: Record<string, number>;
  questions_before: QuestionSummary;
  questions_after: QuestionSummary;
  readiness_before: number | null;
  readiness_after: number | null;
  hours_before: number | null;
  hours_after: number | null;
  explanation: string[];
  significant: boolean;
}

export interface ImpactRow {
  concept_id: string;
  name: string;
  area: string;
  tier: string;
  why: string;
  evidence: boolean;
}

export interface Proposal {
  id: string;
  goal_id: string;
  kind: string;
  status: string;
  request: Record<string, unknown>;
  impact: Impact;
  significant: boolean;
  base_version: number;
  created_at: string;
  decided_at: string | null;
  decided_by: string | null;
}

export interface Config {
  id: string;
  series: string;
  version: number;
  name: string;
  mode: string;
  mix: Record<string, number>;
  difficulty: string;
  minutes: number;
  focus: Record<string, unknown>;
  is_default: boolean;
  current: boolean;
  archived: boolean;
  note: string;
  stack_version: number;
  created_at: string;
  mix_named: { area: string; name: string; share: number }[];
}

export interface Attempt {
  id: string;
  session_id: string;
  config_id: string;
  series: string;
  version: number;
  status: string;
  result: {
    areas?: Record<string, { asked: number; held: number; partly: number; missed: number }>;
    /** The session was left part-way; what was answered still counts. */
    ended_early?: boolean;
  };
  started_at: string;
  scored_at: string | null;
}

export interface Interviews {
  modes: Record<string, string>;
  configs: (Config & { versions: Config[]; attempts: Attempt[] })[];
  trends: Trend[];
  areas: Record<string, string>;
}

export interface Blueprint {
  config_id: string;
  version: number;
  name: string;
  mode: string;
  m06_mode: string;
  minutes: number;
  questions: number;
  segments: { area: string; title: string; track: string; kind: string; concept_ids: string[]; question_budget: number; share: number; rationale: string }[];
  note: string;
}

export interface History {
  versions: {
    number: number;
    counters: Record<string, number>;
    change_kind: string;
    reason: string;
    summary: Record<string, unknown>;
    role: string;
    stack_label: string;
    target_level: string;
    deadline: string | null;
    readiness: number | null;
    total_hours: number | null;
    created_at: string;
  }[];
  events: { id: string; type: string; payload: Record<string, unknown>; source: string; at: string }[];
  workflows: { id: string; workflow: string; status: string; steps: { step: string; agent: string; status: string; ms: number; summary: string }[]; started_at: string }[];
}

export interface Understanding {
  role_id: string | null;
  alternatives: { role_id: string; name: string; score: number; why: string }[];
  stack: Record<string, string | string[]>;
  target_level: Level;
  deadline: string | null;
  hours_per_week: number;
  read_by: string;
  notes: string[];
}

export interface Fit {
  title: string;
  concepts: { concept_id: string; name: string }[];
  goals: { goal_id: string; title: string; coverage: number | null; ready: number | null; same_role: boolean; to_work_on: { concept_id: string; name: string; status: string }[]; outside_goal: { concept_id: string; name: string }[] }[];
  looks_like: { role_id: string; name: string; matched: number; score: number }[];
}

/* ── 2026-11-19: the plan beside the roadmap (`GET /v1/goals/{id}/plan`) ── */

export type PaceStatus = "measuring" | "ahead" | "on_pace" | "behind" | "open";

export interface Pace {
  planned_hours_per_week: number;
  measured_hours_per_week: number | null;
  hours_per_week: number;
  weeks_measured: number;
  done_hours: number;
  remaining_hours: number;
  projected_finish: string | null;
  deadline: string | null;
  weeks_late: number | null;
  status: PaceStatus;
  note: string;
  needed_hours_per_week: number | null;
}

export interface PathStep {
  concept_id: string;
  name: string;
  area: string;
  area_name: string;
  status: Status;
  hours: number;
  starts: string;
  ends: string;
  after: string[];
  why: string;
}

export type Strength = "strong" | "average" | "weak" | "unassessed";

export interface Topic {
  concept_id: string;
  name: string;
  strength: Strength;
  basis: string;
  courses: string[];
  current: number | null;
  target: number;
}

export interface TopicArea {
  area: string;
  name: string;
  weight: number;
  counts: Record<Strength, number>;
  topics: Topic[];
}

export type Difficulty = "easy" | "medium" | "hard";

/** A problem from the curated list: title and link only. */
export interface ProblemRef {
  id: string;
  title: string;
  url: string;
  difficulty: Difficulty;
  pattern: string;
}

export interface Pattern {
  concept_id: string;
  name: string;
  depth: number;
  solved: Record<Difficulty, number>;
  unrated: number;
  sources: string[];
  level: "none" | Difficulty;
  done: Record<Difficulty, boolean>;
  next_step: string;
  interview: Strength;
  after: string[];
  /** Up to three unticked problems at the first level not yet done. */
  next_problems: ProblemRef[];
}

export interface ProblemSolving {
  patterns: Pattern[];
  reached: Record<Difficulty, number>;
  linked: boolean;
  focus: string | null;
  needs: Record<Difficulty, number>;
  /** Every problem from the list the student ticked. */
  ticked: ProblemRef[];
  /** "Just getting started" at the welcome (2026-12-22): Easy in every pattern before Medium in any. */
  starting_out: boolean;
}

export interface Technology {
  concept_id: string;
  name: string;
  area: string;
  repos: string[];
  on_resume: boolean;
  /** The roadmap item's status: demonstrated · in_progress · gap · claimed · studied · not_started. */
  status: string;
  /** The roadmap item's effort in hours. */
  hours: number;
}

export interface GapSummary {
  shown: number;
  total: number;
  missing: string[];
  hours: number;
}

export interface Projects {
  state: "ok" | "none_analysed" | "unavailable" | "unresolved";
  repos: string[];
  shown: Technology[];
  missing: Technology[];
  summary: GapSummary;
}

export type SessionKind = "learn" | "practise" | "interview" | "review";

export interface StudySession {
  day: string;
  start: string;
  end: string;
  kind: SessionKind;
  title: string;
  detail: string;
  concept_id: string | null;
  link: string | null;
}

export interface Timetable {
  days: number[];
  start: string;
  session_minutes: number;
  sessions_per_week: number;
  hours_per_week: number;
  plan: { day: string; weekday: string; sessions: StudySession[] }[];
  mix: Partial<Record<SessionKind, number>>;
  note: string;
}

export interface PracticeEntry {
  id: string;
  concept_id: string;
  name: string;
  difficulty: Difficulty;
  count: number;
  note: string;
  logged_at: string;
}

export interface Plan {
  goal_id: string;
  role: string;
  pace: Pace;
  path: PathStep[];
  path_total: number;
  topics: TopicArea[];
  courses_read: boolean;
  problem_solving: ProblemSolving;
  practice_log: PracticeEntry[];
  projects: Projects;
  timetable: Timetable;
  sources: { module: string; name: string; ok: boolean; note: string }[];
}
