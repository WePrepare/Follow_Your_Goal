/**
 * Every version of the goal, why it changed, and the audit trail behind it:
 * each workflow the agents ran, step by step, and the events they raised.
 * Version numbers carry their parts (goal · stack · graph · roadmap ·
 * interview), so "v7" says which of them moved.
 */
import { useState } from "react";

import { ErrorNote, Icon, SkeletonRows } from "@ai/core";

import { useHistory } from "../../lib/api";
import { Chip, Panel, when } from "../ui";

const PARTS = ["goal", "stack", "graph", "roadmap", "interview"] as const;

const EVENT_LABEL: Record<string, string> = {
  GOAL_CREATED: "Goal set",
  ROLE_CHANGED: "Role changed",
  STACK_CHANGED: "Stack changed",
  TARGET_CHANGED: "Target changed",
  CHANGE_PROPOSED: "Change worked out",
  CHANGE_APPROVED: "Change approved",
  CHANGE_REJECTED: "Change kept back",
  ROADMAP_REVISED: "Roadmap revised",
  GOAL_UPDATED: "Goal edited",
  GOAL_STATUS_CHANGED: "Paused or resumed",
  COMPETENCY_GAP_DETECTED: "Gap found",
  GAP_CLOSED: "Gap closed",
  ASSESSMENT_COMPLETED: "Interview marked",
  INTERVIEW_CONFIG_CHANGED: "Interview configuration saved",
};

export function HistoryTab({ goalId }: { goalId: string }) {
  const history = useHistory(goalId);
  const [view, setView] = useState<"versions" | "audit" | "events">("versions");
  if (history.isLoading) return <SkeletonRows label="Loading history" rows={6} />;
  if (history.error) return <ErrorNote message={(history.error as Error).message} onRetry={() => history.refetch()} />;
  const h = history.data!;
  return (
    <div className="space-y-4">
      <div className="flex gap-1.5">
        <Chip active={view === "versions"} onClick={() => setView("versions")}>Versions <span className="ml-1 text-ink-faint">{h.versions.length}</span></Chip>
        <Chip active={view === "audit"} onClick={() => setView("audit")}>Agent runs <span className="ml-1 text-ink-faint">{h.workflows.length}</span></Chip>
        <Chip active={view === "events"} onClick={() => setView("events")}>Events <span className="ml-1 text-ink-faint">{h.events.length}</span></Chip>
      </div>

      {view === "versions" && (
        <ol className="relative space-y-4 border-l border-line pl-6">
          {h.versions.map((v) => (
            <li key={v.number} className="relative">
              <span className="absolute -left-[31px] top-1 grid h-4 w-4 place-items-center rounded-full border-2 border-brand bg-surface" />
              <Panel>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-base font-semibold text-ink">v{v.number}</span>
                  <span className="rounded-full bg-surface-sunken px-2 py-0.5 text-[11px] text-ink-soft">{v.change_kind}</span>
                  <span className="text-xs text-ink-faint">{when(v.created_at)}</span>
                  <span className="ml-auto font-mono text-[11px] text-ink-faint" title={PARTS.join(" · ")}>
                    {PARTS.map((p) => v.counters[p] ?? 0).join(".")}
                  </span>
                </div>
                {v.reason && <p className="mt-2 text-sm text-ink">{v.reason}</p>}
                <div className="mt-3 grid gap-2 text-xs text-ink-soft sm:grid-cols-4">
                  <span><span className="text-ink-faint">Role </span>{v.role}</span>
                  <span className="truncate" title={v.stack_label}><span className="text-ink-faint">Stack </span>{v.stack_label || "—"}</span>
                  <span><span className="text-ink-faint">Readiness </span>{v.readiness == null ? "—" : `${Math.round(v.readiness)}%`}</span>
                  <span><span className="text-ink-faint">Work </span>{v.total_hours == null ? "—" : `${Math.round(v.total_hours)} h`}</span>
                </div>
                <Summary summary={v.summary} />
              </Panel>
            </li>
          ))}
        </ol>
      )}

      {view === "audit" && (
        <div className="space-y-3">
          {h.workflows.map((w) => (
            <details key={w.id} className="rounded-xl border border-line bg-surface">
              <summary className="flex cursor-pointer list-none items-center gap-3 px-4 py-3 [&::-webkit-details-marker]:hidden">
                <Icon name={w.status === "committed" ? "checkCircle" : w.status === "awaiting_approval" ? "clock" : "alert"} size={15} className={w.status === "committed" ? "text-confirmed" : w.status === "awaiting_approval" ? "text-reported" : "text-contested"} />
                <span className="flex-1 text-sm font-medium text-ink">{w.workflow.replace(/_/g, " ")}</span>
                <span className="text-xs text-ink-soft">{w.status.replace(/_/g, " ")}</span>
                <span className="text-xs text-ink-faint">{when(w.started_at)}</span>
              </summary>
              <ol className="border-t border-line px-4 py-3">
                {w.steps.map((s, i) => (
                  <li key={s.step + i} className="grid grid-cols-[20px_140px_minmax(0,1fr)_56px] items-center gap-2 py-1 text-xs">
                    <span className={`h-2 w-2 rounded-full ${s.status === "ok" ? "bg-confirmed" : s.status === "skipped" ? "bg-line-strong" : "bg-contested"}`} />
                    <span className="text-ink">{s.agent}</span>
                    <span className="truncate text-ink-soft" title={s.summary}>{s.summary || s.step}</span>
                    <span className="text-right tabular-nums text-ink-faint">{s.ms} ms</span>
                  </li>
                ))}
              </ol>
            </details>
          ))}
        </div>
      )}

      {view === "events" && (
        <Panel>
          <ul className="divide-y divide-line text-sm">
            {h.events.map((e) => (
              <li key={e.id} className="flex items-center gap-3 py-2">
                <span className="w-44 shrink-0 font-medium text-ink">{EVENT_LABEL[e.type] ?? e.type}</span>
                <span className="flex-1 truncate text-xs text-ink-soft">{describe(e.payload)}</span>
                <span className="text-[11px] text-ink-faint">{e.source}</span>
                <span className="w-16 text-right text-[11px] text-ink-faint">{when(e.at)}</span>
              </li>
            ))}
          </ul>
        </Panel>
      )}
    </div>
  );
}

function describe(payload: Record<string, unknown>): string {
  for (const key of ["headline", "what", "name", "title", "detail"]) {
    if (typeof payload[key] === "string" && payload[key]) return payload[key] as string;
  }
  return Object.entries(payload)
    .filter(([, v]) => typeof v !== "object")
    .slice(0, 3)
    .map(([k, v]) => `${k}: ${String(v)}`)
    .join(" · ");
}

function Summary({ summary }: { summary: Record<string, unknown> }) {
  const list = (k: string) => (Array.isArray(summary[k]) ? (summary[k] as { name?: string }[]) : []);
  const introduced = list("introduced");
  const removed = list("removed");
  if (!introduced.length && !removed.length) return null;
  return (
    <div className="mt-3 space-y-1 text-xs">
      {introduced.length > 0 && <p className="text-brand">+ {introduced.slice(0, 8).map((r) => r.name).join(", ")}{introduced.length > 8 ? ` and ${introduced.length - 8} more` : ""}</p>}
      {removed.length > 0 && <p className="text-contested">− {removed.slice(0, 8).map((r) => r.name).join(", ")}{removed.length > 8 ? ` and ${removed.length - 8} more` : ""}</p>}
    </div>
  );
}
