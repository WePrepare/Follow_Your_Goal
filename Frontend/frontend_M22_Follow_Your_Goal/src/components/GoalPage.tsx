/**
 * /goals/:goalId — one goal. A header that never moves (readiness, version,
 * a change waiting for approval) over six tabs; the tab lives in the URL so a
 * link from Rovix or Today lands on the right one.
 */
import { Link, useParams, useSearchParams } from "react-router-dom";

import { ErrorNote, Icon, SkeletonCards } from "@ai/core";

import { useDashboard, useSync, useUpdateGoal } from "../lib/api";
import { ChangeTab } from "./tabs/ChangeTab";
import { GraphTab } from "./tabs/GraphTab";
import { HistoryTab } from "./tabs/HistoryTab";
import { InterviewsTab } from "./tabs/InterviewsTab";
import { OverviewTab } from "./tabs/OverviewTab";
import { RoadmapTab } from "./tabs/RoadmapTab";
import { GhostButton, Ring, when } from "./ui";

const TABS = [
  { id: "overview", label: "Overview", icon: "chart" },
  { id: "roadmap", label: "Roadmap", icon: "listChecks" },
  { id: "graph", label: "Knowledge graph", icon: "graph" },
  { id: "interviews", label: "Interviews", icon: "mic" },
  { id: "change", label: "Change goal", icon: "settings" },
  { id: "history", label: "History", icon: "clock" },
] as const;
type Tab = (typeof TABS)[number]["id"];

const ALIASES: Record<string, Tab> = { settings: "change", stack: "change", versions: "history" };

export function GoalPage() {
  const { goalId = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const raw = params.get("tab") ?? "overview";
  const tab: Tab = (ALIASES[raw] ?? (TABS.some((t) => t.id === raw) ? raw : "overview")) as Tab;
  const dash = useDashboard(goalId);
  const sync = useSync(goalId);
  const update = useUpdateGoal(goalId);

  const go = (t: Tab, extra?: Record<string, string>) => {
    const next = new URLSearchParams({ tab: t, ...(extra ?? {}) });
    setParams(next);
  };

  if (dash.isLoading) return <div className="mx-auto max-w-7xl px-6 py-8"><SkeletonCards label="Loading the goal" cards={3} /></div>;
  if (dash.error) return <div className="mx-auto max-w-7xl px-6 py-8"><ErrorNote message={(dash.error as Error).message} onRetry={() => dash.refetch()} /></div>;
  const d = dash.data!;
  const g = d.goal;

  return (
    <div className="mx-auto w-full max-w-7xl px-6 py-8">
      <Link to="/goals" className="inline-flex items-center gap-1 text-sm text-ink-faint hover:text-ink">
        <Icon name="arrowLeft" size={14} /> All goals
      </Link>

      <header className="mt-3 flex flex-wrap items-center gap-6 border-b border-line pb-6">
        <Ring value={d.readiness.score} size={104} stroke={9} label="ready" measured={d.readiness.demonstrated + d.readiness.in_progress > 0} />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2 text-xs text-ink-faint">
            <span>{g.target_label}</span>
            <span>·</span>
            <span>{g.deadline ? `by ${when(g.deadline)}` : "no deadline"}</span>
            <span>·</span>
            <span>{g.hours_per_week} h/week</span>
            <span>·</span>
            <span title={Object.entries(d.version.counters).map(([k, v]) => `${k} ${v}`).join(" · ")}>version {d.version.number}</span>
            {g.status !== "active" && <span className="rounded-full border border-line px-2 py-0.5 text-ink-soft">{g.status}</span>}
          </div>
          <h1 className="mt-1 text-title font-semibold tracking-tight text-ink">{g.title}</h1>
          <p className="mt-1 text-sm text-ink-soft">{g.stack_label || "No stack chosen"}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <GhostButton onClick={() => sync.mutate()} disabled={sync.isPending} title="Read the newest marked answers now">
            <Icon name="refresh" size={14} className={sync.isPending ? "animate-spin" : ""} /> {sync.isPending ? "Reading…" : "Refresh evidence"}
          </GhostButton>
          {g.status === "active" ? (
            <GhostButton onClick={() => update.mutate({ status: "paused" })}>Pause this goal</GhostButton>
          ) : (
            <GhostButton onClick={() => update.mutate({ status: "active" })}>Resume</GhostButton>
          )}
        </div>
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

      <nav className="sticky top-14 z-10 mt-4 overflow-x-auto border-b border-line bg-canvas" aria-label="Goal sections">
        <div className="flex gap-1">
          {TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => go(t.id)}
              className={`inline-flex shrink-0 items-center gap-1.5 border-b-2 px-3 py-3 text-sm transition ${
                tab === t.id ? "border-brand font-semibold text-ink" : "border-transparent text-ink-soft hover:text-ink"
              }`}
              aria-current={tab === t.id ? "page" : undefined}
            >
              <Icon name={t.icon} size={14} /> {t.label}
              {t.id === "change" && d.pending_change && <span className="h-1.5 w-1.5 rounded-full bg-reported" />}
            </button>
          ))}
        </div>
      </nav>

      <div className="mt-6">
        {tab === "overview" && <OverviewTab d={d} go={go} />}
        {tab === "roadmap" && <RoadmapTab goalId={goalId} />}
        {tab === "graph" && <GraphTab goalId={goalId} />}
        {tab === "interviews" && <InterviewsTab goalId={goalId} start={params.get("start")} />}
        {tab === "change" && <ChangeTab goalId={goalId} d={d} />}
        {tab === "history" && <HistoryTab goalId={goalId} />}
      </div>
    </div>
  );
}

export type Go = (t: Tab, extra?: Record<string, string>) => void;
