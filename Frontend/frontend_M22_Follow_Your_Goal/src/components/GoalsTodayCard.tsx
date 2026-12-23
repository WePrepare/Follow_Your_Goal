/**
 * The goal card on the shell's Today page (2026-11-13).
 *
 * M22 owns it so Today never re-derives a goal's readiness or next step: the
 * shell mounts it and this card reads `/v1/goals` like the goals page does.
 *
 * Progressive disclosure, as the rest of Today: a student with no goal, or a
 * moment when the goal engine is not answering, gets nothing here rather
 * than an empty card. Two goals at most, by the priority the student gave
 * them; the rest are one link away.
 */
import { Link } from "react-router-dom";

import { Icon } from "@ai/core";

import { useOverview } from "../lib/api";
import { Ring, when } from "./ui";

const FEASIBILITY: Record<string, { label: string; tone: string }> = {
  on_track: { label: "On track", tone: "text-confirmed" },
  tight: { label: "Tight", tone: "text-reported" },
  over: { label: "Picked what fits", tone: "text-ink-soft" }, // A40: never red on day one
  done: { label: "At target", tone: "text-confirmed" },
};

export function GoalsTodayCard({ className = "" }: { className?: string }) {
  const overview = useOverview();
  const goals = (overview.data?.goals ?? [])
    .filter((g) => g.status === "active")
    .sort((a, b) => a.priority - b.priority || (b.readiness ?? 0) - (a.readiness ?? 0));
  if (!goals.length) return null;
  const shown = goals.slice(0, 2);
  return (
    <section className={`panel p-6 ${className}`} aria-label="Your goals">
      <div className="flex items-center justify-between">
        <p className="flex items-center gap-2 text-xs font-medium text-ink-faint">
          <Icon name="target" size={14} />
          {goals.length === 1 ? "Your goal" : "Your goals"}
        </p>
        <Link to="/goals" className="text-xs font-medium text-brand">
          {goals.length > shown.length ? `All ${goals.length} goals` : "Open"}
        </Link>
      </div>
      <ul className={`mt-4 grid gap-4 ${shown.length > 1 ? "md:grid-cols-2" : ""}`}>
        {shown.map((g) => {
          const feasible = g.feasibility ? FEASIBILITY[g.feasibility] : undefined;
          const next = g.next_action;
          return (
            <li key={g.id} className="flex min-w-0 gap-4">
              <Ring value={g.readiness ?? 0} size={64} stroke={6} measured={g.readiness_measured !== false} />
              <div className="min-w-0 flex-1">
                <Link to={`/goals/${g.id}`} className="block truncate text-base font-semibold text-ink hover:text-brand">
                  {g.title}
                </Link>
                <p className="truncate text-xs text-ink-faint">
                  {g.target_label}
                  {g.deadline ? ` · by ${when(g.deadline)}` : ""}
                  {feasible ? (
                    <>
                      {" · "}
                      <span className={feasible.tone}>{feasible.label}</span>
                    </>
                  ) : null}
                </p>
                {next && (
                  <Link
                    to={next.link || `/goals/${g.id}`}
                    className="mt-2 flex items-start gap-1.5 rounded-lg bg-surface-sunken px-2.5 py-2 text-sm text-ink hover:text-brand"
                  >
                    <Icon name="arrowRight" size={14} className="mt-0.5 shrink-0 text-brand" />
                    <span className="line-clamp-2">{next.title}</span>
                  </Link>
                )}
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
