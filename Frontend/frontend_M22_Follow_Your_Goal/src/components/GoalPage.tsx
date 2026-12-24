/**
 * /goals/:goalId — one goal, on one page (24 Dec audit, A41; agreed with the amendments). The header never moves
 * (readiness, version, a change waiting); under it the goal is one scrolling page with a sticky index, not six tabs
 * and six more: where you stand, what first, topics, problem solving, projects, timetable, every competency, the map
 * and the interviews. Topics, Problem solving and Projects keep their place (the HOD review); only the tab bars go.
 *
 * Sections have stable links (#what-first, #topics …); old links (`?tab=roadmap&view=topics`, `?tab=graph`,
 * `?tab=interviews&start=…`) land on their section. The heavy parts (the map, every competency, the interviews)
 * mount as they come near. Change goal and History open from the header, on their own.
 */
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";

import { ErrorNote, Icon, SkeletonCards, SkeletonRows, type IconName } from "@ai/core";

import { useDashboard, usePlan, useRoadmap, useSync, useUpdateGoal } from "../lib/api";
import { ChangeTab } from "./tabs/ChangeTab";
import { GraphTab } from "./tabs/GraphTab";
import { HistoryTab } from "./tabs/HistoryTab";
import { InterviewsTab } from "./tabs/InterviewsTab";
import { OverviewTab } from "./tabs/OverviewTab";
import { PaceBanner, PathView, ProblemsView, ProjectsView, TimetableView, TopicsView } from "./tabs/PlanViews";
import { AllCompetencies } from "./tabs/RoadmapTab";
import { GhostButton, Ring, when } from "./ui";

/** The old tab and view names, kept so every link out there still lands somewhere. */
type Tab = "overview" | "roadmap" | "graph" | "interviews" | "change" | "history";
const ALIASES: Record<string, Tab> = { settings: "change", stack: "change", versions: "history" };

const SECTIONS: { id: string; label: string; icon: IconName }[] = [
  { id: "where", label: "Where you stand", icon: "chart" },
  { id: "what-first", label: "What first", icon: "compass" },
  { id: "topics", label: "Topics", icon: "layers" },
  { id: "problems", label: "Problem solving", icon: "code" },
  { id: "projects", label: "Projects", icon: "gitBranch" },
  { id: "timetable", label: "Timetable", icon: "calendar" },
  { id: "competencies", label: "All competencies", icon: "listChecks" },
  { id: "map", label: "Map", icon: "graph" },
  { id: "interviews", label: "Interviews", icon: "mic" },
];
/** Old `?tab=` / `?view=` names to the section they now are. */
const SECTION_OF: Record<string, string> = {
  overview: "where",
  roadmap: "what-first",
  path: "what-first",
  topics: "topics",
  problems: "problems",
  projects: "projects",
  timetable: "timetable",
  all: "competencies",
  graph: "map",
  interviews: "interviews",
};

/** Mounts its children once they come near the screen (the heavy parts). */
function WhenNear({ children, label }: { children: ReactNode; label: string }) {
  const ref = useRef<HTMLDivElement | null>(null);
  const [near, setNear] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el || near) return undefined;
    if (typeof IntersectionObserver === "undefined") {
      setNear(true);
      return undefined;
    }
    const watch = new IntersectionObserver((entries) => entries.some((e) => e.isIntersecting) && setNear(true), {
      rootMargin: "600px 0px",
    });
    watch.observe(el);
    return () => watch.disconnect();
  }, [near]);
  return <div ref={ref}>{near ? children : <SkeletonRows label={label} rows={3} />}</div>;
}

function Section({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section id={id} aria-labelledby={`${id}-title`} className="scroll-mt-24 border-t border-line pt-6 first:border-t-0 first:pt-0">
      <h2 id={`${id}-title`} className="mb-4 text-lg font-semibold tracking-tight text-ink">
        {title}
      </h2>
      {children}
    </section>
  );
}

export function GoalPage() {
  const { goalId = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const raw = params.get("tab") ?? "overview";
  const tab: Tab = (ALIASES[raw] ?? raw) as Tab;
  const dash = useDashboard(goalId);
  const plan = usePlan(goalId);
  const roadmap = useRoadmap(goalId);
  const sync = useSync(goalId);
  const update = useUpdateGoal(goalId);
  const [menu, setMenu] = useState(false);
  const alone = tab === "change" || tab === "history";

  /** A section, by an old tab name or its own id; Change goal and History open on their own. */
  const go = (t: string, extra?: Record<string, string>) => {
    if (t === "change" || t === "history") {
      setParams(new URLSearchParams({ tab: t, ...(extra ?? {}) }));
      return;
    }
    if (extra && Object.keys(extra).length) setParams(new URLSearchParams({ ...extra }));
    else if (alone) setParams(new URLSearchParams());
    const id = SECTION_OF[t] ?? t;
    window.setTimeout(() => document.getElementById(id)?.scrollIntoView({ block: "start" }), alone ? 80 : 0);
  };

  // An old link (`?tab=roadmap&view=topics`, `?tab=graph`) lands on its section once the page is drawn.
  const landed = useRef(false);
  useEffect(() => {
    if (landed.current || !dash.data || alone) return;
    const target = SECTION_OF[params.get("view") ?? ""] ?? (tab !== "overview" ? SECTION_OF[tab] : undefined) ?? window.location.hash.slice(1);
    landed.current = true;
    if (target) window.setTimeout(() => document.getElementById(target)?.scrollIntoView({ block: "start" }), 150);
  }, [dash.data, alone, params, tab]);

  if (dash.isLoading) return <div className="mx-auto max-w-7xl px-6 py-8"><SkeletonCards label="Loading the goal" cards={3} /></div>;
  if (dash.error) return <div className="mx-auto max-w-7xl px-6 py-8"><ErrorNote message={(dash.error as Error).message} onRetry={() => dash.refetch()} /></div>;
  const d = dash.data!;
  const g = d.goal;
  const measured = d.readiness.demonstrated + d.readiness.in_progress > 0;
  const firstInterview = !measured && d.next_action.kind === "baseline";
  const areaIds = Object.keys(roadmap.data?.areas ?? {});
  const areaIndex = (area: string) => areaIds.indexOf(area);
  const planned = (render: () => ReactNode) =>
    plan.isLoading ? <SkeletonRows label="Working out your plan" rows={4} /> : plan.error ? <ErrorNote message={(plan.error as Error).message} onRetry={() => plan.refetch()} /> : render();

  const index = (
    <ol className="space-y-0.5 text-sm">
      {SECTIONS.map((s) => (
        <li key={s.id}>
          <a href={`#${s.id}`} className="flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-ink-soft hover:bg-surface-sunken hover:text-ink">
            <Icon name={s.icon} size={14} /> {s.label}
          </a>
        </li>
      ))}
    </ol>
  );

  return (
    <div className="mx-auto w-full max-w-7xl px-6 py-8">
      <Link to="/goals" className="inline-flex items-center gap-1 text-sm text-ink-faint hover:text-ink">
        <Icon name="arrowLeft" size={14} /> All goals
      </Link>

      <header className="mt-3 border-b border-line pb-6">
        <div className="flex items-center gap-6">
        {measured && <Ring value={d.readiness.score} size={104} stroke={9} label="ready" />}
        <div className="min-w-0 flex-1">
          <h1 className="text-title font-semibold tracking-tight text-ink">{g.title}</h1>
          <p className="mt-1 text-sm text-ink-soft">{g.stack_label || "No stack chosen"}</p>
          <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-ink-faint">
            <span>{g.target_label}</span>
            <span>·</span>
            <span>{g.deadline ? `by ${when(g.deadline)}` : "no deadline"}</span>
            <span>·</span>
            <span>{g.hours_per_week} h/week</span>
            <span>·</span>
            <span title={Object.entries(d.version.counters).map(([k, v]) => `${k} ${v}`).join(" · ")}>version {d.version.number}</span>
            {g.status !== "active" && <span className="rounded-full border border-line px-2 py-0.5 text-ink-soft">{g.status}</span>}
          </div>
        </div>
        </div>
        {/* A row of their own: beside the title the three buttons squeezed it into a narrow column. */}
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <GhostButton onClick={() => sync.mutate()} disabled={sync.isPending} title="Read the newest marked answers now">
            <Icon name="refresh" size={14} className={sync.isPending ? "animate-spin" : ""} /> {sync.isPending ? "Reading…" : "Refresh evidence"}
          </GhostButton>
          {g.status === "active" ? (
            <GhostButton onClick={() => update.mutate({ status: "paused" })}>Pause this goal</GhostButton>
          ) : (
            <GhostButton onClick={() => update.mutate({ status: "active" })}>Resume</GhostButton>
          )}
          {/* Change goal and History, from the header (A41): they are things you do to the goal, not parts of it. */}
          <span className="relative">
            <GhostButton onClick={() => setMenu((m) => !m)} aria-expanded={menu} aria-haspopup="menu">
              More <Icon name="chevronDown" size={14} />
            </GhostButton>
            {menu && (
              <span role="menu" className="absolute right-0 top-full z-20 mt-1 w-48 rounded-xl border border-line bg-surface p-1 shadow-raised">
                <button type="button" role="menuitem" onClick={() => { setMenu(false); go("change"); }} className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm text-ink hover:bg-surface-sunken">
                  <Icon name="settings" size={14} /> Change goal
                  {d.pending_change && <span className="ml-auto h-1.5 w-1.5 rounded-full bg-reported" />}
                </button>
                <button type="button" role="menuitem" onClick={() => { setMenu(false); go("history"); }} className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm text-ink hover:bg-surface-sunken">
                  <Icon name="clock" size={14} /> History
                </button>
              </span>
            )}
          </span>
        </div>
        {/* Before anything is marked there is no percentage to draw, so say what starts it (2026-12-24). */}
        {!measured && (
          <div className="enter mt-5 flex flex-wrap items-center gap-4 rounded-2xl border border-brand-line bg-brand-soft/40 p-5">
            <div className="min-w-0 flex-1">
              <p className="text-lg font-semibold text-ink">
                {firstInterview ? "Readiness starts after your first interview" : "Readiness starts with your first marked answer"}
              </p>
              <p className="mt-0.5 text-sm text-ink-soft">
                {firstInterview ? d.next_action.body : "It appears here once an answer on this goal's topics has been marked."}
              </p>
            </div>
            {firstInterview && (
              <button type="button" onClick={() => go("interviews", { start: "default" })} className="bg-brand-gradient inline-flex items-center gap-2 rounded-lg px-4 py-2 text-sm font-semibold text-white shadow-glow">
                <Icon name="mic" size={15} /> Start interview
              </button>
            )}
          </div>
        )}
      </header>

      {d.pending_change && tab !== "change" && (
        <button
          type="button"
          onClick={() => go("change")}
          className="mt-4 flex w-full items-center gap-3 rounded-xl border border-reported-line bg-reported-soft px-4 py-3 text-left text-sm text-reported"
        >
          <Icon name="alert" size={16} />
          <span className="flex-1"><span className="font-semibold">A change is waiting for you:</span> {d.pending_change.headline}</span>
          <span className="font-medium">Review →</span>
        </button>
      )}

      {alone ? (
        <div className="mt-6">
          <button type="button" onClick={() => go("where")} className="mb-4 inline-flex items-center gap-1 text-sm text-ink-faint hover:text-ink">
            <Icon name="arrowLeft" size={14} /> Back to the goal
          </button>
          {tab === "change" ? <ChangeTab goalId={goalId} d={d} /> : <HistoryTab goalId={goalId} />}
        </div>
      ) : (
        <div className="mt-6 grid gap-8 lg:grid-cols-[12rem_minmax(0,1fr)]">
          <nav aria-label="On this page" className="lg:sticky lg:top-20 lg:self-start">
            <details className="rounded-xl border border-line p-2 lg:hidden">
              <summary className="cursor-pointer px-2 py-1 text-sm font-medium text-ink">Contents</summary>
              <div className="mt-1">{index}</div>
            </details>
            <div className="hidden lg:block">{index}</div>
          </nav>
          <div className="min-w-0 space-y-10">
            <Section id="where" title="Where you stand">
              <OverviewTab d={d} go={go as Go} />
            </Section>
            <Section id="what-first" title="What first">
              <div className="space-y-5">
                {plan.data && <PaceBanner pace={plan.data.pace} />}
                {planned(() => <PathView plan={plan.data!} areaIndex={areaIndex} onAll={() => go("competencies")} />)}
              </div>
            </Section>
            <Section id="topics" title="Topics">{planned(() => <TopicsView plan={plan.data!} areaIndex={areaIndex} />)}</Section>
            <Section id="problems" title="Problem solving">{planned(() => <ProblemsView goalId={goalId} plan={plan.data!} />)}</Section>
            <Section id="projects" title="Projects">{planned(() => <ProjectsView plan={plan.data!} />)}</Section>
            <Section id="timetable" title="Timetable">{planned(() => <TimetableView goalId={goalId} plan={plan.data!} />)}</Section>
            <Section id="competencies" title="All competencies">
              <WhenNear label="Loading every competency"><AllCompetencies goalId={goalId} /></WhenNear>
            </Section>
            <Section id="map" title="Map">
              <WhenNear label="Loading the map"><GraphTab goalId={goalId} /></WhenNear>
            </Section>
            <Section id="interviews" title="Interviews">
              <WhenNear label="Loading the interviews"><InterviewsTab goalId={goalId} start={params.get("start")} /></WhenNear>
            </Section>
          </div>
        </div>
      )}
    </div>
  );
}

export type Go = (t: Tab, extra?: Record<string, string>) => void;
