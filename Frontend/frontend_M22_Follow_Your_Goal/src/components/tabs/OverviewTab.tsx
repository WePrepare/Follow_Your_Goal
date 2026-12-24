/**
 * The goal's dashboard: the next thing to do first, then why readiness is what
 * it is, then the detail (strongest, weakest, gaps, prerequisites, milestones,
 * trends, time and alignment).
 */
import { Link } from "react-router-dom";

import { Icon } from "@ai/core";

import type { Dashboard, Trend } from "../../lib/types";
import type { Go } from "../GoalPage";
import { Breakdown, Meter, Panel, Stat, StatusPill, areaColor, when } from "../ui";

export function OverviewTab({ d, go }: { d: Dashboard; go: Go }) {
  const r = d.readiness;
  const areaOrder = Object.keys(d.graph_summary.areas);
  const weakest = d.weakest.filter((w) => !d.strongest.some((st) => st.concept_id === w.concept_id));
  return (
    <div className="space-y-6">
      {/* The first interview is offered once, in the goal's header, while nothing is measured yet. */}
      {!(d.next_action.kind === "baseline" && d.readiness.demonstrated + d.readiness.in_progress === 0) && <NextAction d={d} go={go} />}

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
        <Panel title="Why readiness is what it is">
          <Breakdown
            parts={[
              { label: "Shown", value: r.demonstrated, color: "var(--color-confirmed)" },
              { label: "In progress", value: r.in_progress, color: "var(--color-brand)" },
              { label: "Claimed", value: r.claimed, color: "var(--color-reported)" },
              { label: "No evidence", value: r.unassessed, color: "var(--color-line-strong)" },
            ]}
          />
          <ul className="mt-4 space-y-2 text-sm text-ink-soft">
            {r.explanation.map((line) => (
              <li key={line} className="flex gap-2">
                <Icon name="cornerDownRight" size={14} className="mt-0.5 shrink-0 text-ink-faint" />
                <span>{line}</span>
              </li>
            ))}
          </ul>
          <div className="mt-5 space-y-3">
            {Object.entries(r.by_area)
              .sort((a, b) => b[1].weight - a[1].weight)
              .map(([id, a]) => (
                <div key={id}>
                  <div className="mb-1 flex items-center justify-between text-xs">
                    <span className="flex items-center gap-2 text-ink">
                      <span className="h-2 w-2 rounded-sm" style={{ background: areaColor(Math.max(0, areaOrder.indexOf(id))) }} />
                      {a.name}
                      <span className="text-ink-faint">{Math.round(a.weight * 100)}% of the role</span>
                    </span>
                    <span className="tabular-nums text-ink-soft">{a.demonstrated}/{a.total} shown · {Math.round(a.readiness)}%</span>
                  </div>
                  <div className="h-1.5 overflow-hidden rounded-full bg-surface-sunken">
                    <div className="h-full rounded-full bg-brand" style={{ width: `${a.readiness}%` }} />
                  </div>
                </div>
              ))}
          </div>
        </Panel>

        <div className="space-y-6">
          <div className="grid grid-cols-2 gap-3">
            <Stat label="Work left" value={`${Math.round(d.feasibility.total_hours)} h`} hint={d.feasibility.available_hours != null ? `${Math.round(d.feasibility.available_hours)} h before the deadline` : "no deadline"} />
            <Stat label="Milestones" value={`${d.milestone_progress.demonstrated}/${d.milestone_progress.total}`} hint={`competencies shown across ${d.milestone_progress.milestones} milestones`} />
            <Stat label="Goal interviews" value={d.time.goal_interviews} hint={`${d.time.interview_minutes} min · ${d.time.answers_last_4_weeks} answers in 4 weeks`} />
            <Stat
              label="On-goal practice"
              value={d.alignment.score == null ? "—" : `${Math.round(d.alignment.score)}%`}
              hint={d.alignment.answers ? `${d.alignment.on_goal} of ${d.alignment.answers} answers` : "no answers yet"}
            />
          </div>
          {d.feasibility.note && (
            <p className={`rounded-xl border p-3 text-sm ${d.feasibility.status === "over" ? "border-line bg-surface text-ink-soft" : d.feasibility.status === "tight" ? "border-reported-line bg-reported-soft text-reported" : "border-line bg-surface text-ink-soft"}`}>
              {d.feasibility.note}
            </p>
          )}
          {d.alignment.note && <p className="text-xs text-ink-soft">{d.alignment.note}</p>}
          <Sources d={d} />
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Panel title="Strongest">
          {d.strongest.length === 0 ? (
            <p className="text-sm text-ink-soft">Nothing shown at target yet. One interview on this goal starts this list.</p>
          ) : (
            <ul className="space-y-3">
              {d.strongest.map((c) => (
                <li key={c.concept_id}>
                  <div className="mb-1 flex justify-between text-sm"><span className="text-ink">{c.name}</span><span className="text-xs text-ink-faint">{d.graph_summary.areas[c.area]?.name}</span></div>
                  <Meter current={c.current} target={c.target} />
                </li>
              ))}
            </ul>
          )}
        </Panel>
        {/* Round 3: with only a few topics measured, the same ones were listed as both strongest and weakest.
            A topic shows on one side only. */}
        <Panel title="Weakest">
          {weakest.length === 0 ? (
            <p className="text-sm text-ink-soft">
              {d.weakest.length > 0
                ? "Too few topics measured to tell your weakest from your strongest yet. A goal interview fills this in."
                : "No marked answer has fallen short yet."}
            </p>
          ) : (
            <ul className="space-y-3">
              {weakest.map((c) => (
                <li key={c.concept_id}>
                  <div className="mb-1 flex items-center justify-between gap-2 text-sm">
                    <span className="truncate text-ink">{c.name}</span>
                    <StatusPill status={c.status} />
                  </div>
                  <Meter current={c.current} target={c.target} />
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>

      {d.gaps.length > 0 && (
        <Panel title="Gaps found" action={<span className="text-xs text-ink-faint">from your marked answers</span>}>
          <div className="grid gap-3 md:grid-cols-2">
            {d.gaps.map((gap) => (
              <div key={gap.concept_id} className="rounded-xl border border-contested-line bg-contested-soft/40 p-4">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium text-ink">{gap.name}</span>
                  <span className="text-[11px] text-contested">{gap.kind.replace(/_/g, " ")}</span>
                </div>
                <p className="mt-1 text-xs text-ink-soft">{gap.detail}</p>
                {gap.root_causes.length > 0 && (
                  <p className="mt-2 text-xs text-ink-soft">
                    <span className="font-medium text-ink">Likely underneath: </span>
                    {gap.root_causes.join(", ")}
                  </p>
                )}
                <Link
                  to={`/mock?focus=${encodeURIComponent([gap.concept_id].join(","))}&label=${encodeURIComponent(gap.name)}&mode=practice&minutes=15`}
                  className="mt-3 inline-flex items-center gap-1 text-xs font-medium text-brand"
                >
                  Practise it <Icon name="arrowRight" size={12} />
                </Link>
              </div>
            ))}
          </div>
        </Panel>
      )}

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
        <Panel title="Milestones" action={<button type="button" onClick={() => go("roadmap")} className="text-xs font-medium text-brand">Roadmap →</button>}>
          <Timeline d={d} />
        </Panel>
        <Panel title="Prerequisites still open">
          {d.pending_prerequisites.length === 0 ? (
            <p className="text-sm text-ink-soft">Every prerequisite under your next competencies is in place.</p>
          ) : (
            <ul className="space-y-2.5">
              {d.pending_prerequisites.map((p) => (
                <li key={p.concept_id} className="text-sm">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-ink">{p.name}</span>
                    <span className="text-xs text-ink-faint">unlocks {p.count}</span>
                  </div>
                  <p className="truncate text-xs text-ink-soft">{p.blocks.join(", ")}</p>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>

      {d.trends.some((t) => t.points.length > 0) && (
        <Panel title="Interview trend" action={<button type="button" onClick={() => go("interviews")} className="text-xs font-medium text-brand">Interviews →</button>}>
          <TrendChart trends={d.trends} />
        </Panel>
      )}
    </div>
  );
}

function NextAction({ d, go }: { d: Dashboard; go: Go }) {
  const a = d.next_action;
  const internal = a.link.startsWith(`/goals/${d.goal.id}`);
  const onInternal = () => {
    const url = new URL(a.link, "http://x");
    const extra: Record<string, string> = {};
    url.searchParams.forEach((v, k) => {
      if (k !== "tab") extra[k] = v;
    });
    go((url.searchParams.get("tab") ?? "overview") as Parameters<Go>[0], extra);
  };
  return (
    <section className="relative overflow-hidden rounded-2xl border border-brand-line bg-brand-soft/40 p-6">
      <div className="flex flex-wrap items-center gap-5">
        <span className="bg-brand-gradient grid h-12 w-12 shrink-0 place-items-center rounded-xl text-white shadow-glow">
          <Icon name={a.kind === "baseline" || a.kind === "maintain" ? "mic" : a.kind === "plan" ? "clock" : a.kind === "gap" ? "alert" : "target"} size={22} />
        </span>
        <div className="min-w-0 flex-1">
          <div className="text-xs font-medium uppercase tracking-wide text-brand">Do this next</div>
          <div className="mt-0.5 text-lg font-semibold text-ink">{a.title}</div>
          <p className="mt-0.5 text-sm text-ink-soft">{a.body}</p>
        </div>
        {internal ? (
          <button type="button" onClick={onInternal} className="bg-brand-gradient inline-flex items-center gap-2 rounded-lg px-4 py-2 text-sm font-semibold text-white shadow-glow">
            Go <Icon name="arrowRight" size={15} />
          </button>
        ) : (
          <Link to={a.link} className="bg-brand-gradient inline-flex items-center gap-2 rounded-lg px-4 py-2 text-sm font-semibold text-white shadow-glow">
            Go <Icon name="arrowRight" size={15} />
          </Link>
        )}
      </div>
    </section>
  );
}

function Timeline({ d }: { d: Dashboard }) {
  if (d.milestones.length === 0) return <p className="text-sm text-ink-soft">Every competency is at target.</p>;
  const last = Math.max(...d.milestones.map((m) => m.ends_week), 1);
  // The deadline on the same weeks: "week 1 … week 43" against a 3-week deadline read as a plan that fits
  // (21 Dec live run, #103). Weeks counted as the backend counts them: whole days over 7, from today.
  const deadlineWeek = d.goal.deadline
    ? Math.max(1, Math.ceil((new Date(d.goal.deadline).getTime() - new Date(new Date().toDateString()).getTime()) / (7 * 86_400_000)))
    : null;
  const marker = deadlineWeek !== null && deadlineWeek < last ? (deadlineWeek / last) * 100 : null;
  return (
    <div className="space-y-2">
      {d.milestones.slice(0, 8).map((m, i) => (
        <div key={m.index} className="grid grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)] items-center gap-3 text-xs">
          <span className="truncate text-ink" title={m.title}>{m.index}. {m.title}</span>
          <div className="relative h-5 rounded bg-surface-sunken">
            {marker !== null && <span aria-hidden className="absolute top-0 z-10 h-5 w-px bg-contested" style={{ left: `${marker}%` }} />}
            <div
              className="absolute top-0 h-5 rounded"
              style={{
                left: `${((m.starts_week - 1) / last) * 100}%`,
                width: `${Math.max(4, ((m.ends_week - m.starts_week + 1) / last) * 100)}%`,
                background: areaColor(i, 0.55),
              }}
              title={`${m.hours} h · weeks ${m.starts_week}–${m.ends_week}${m.due ? ` · due ${when(m.due)}` : ""}`}
            />
          </div>
        </div>
      ))}
      <div className="flex justify-between pl-[45%] text-[10px] text-ink-faint">
        <span>week 1</span>
        <span>week {last}</span>
      </div>
      {marker !== null && deadlineWeek !== null && (
        <p className="text-xs text-contested">
          The red line is your deadline, week {deadlineWeek}. At {d.goal.hours_per_week} h a week the plan runs to week {last}: only the
          milestones before the line fit in time.
        </p>
      )}
    </div>
  );
}

export function TrendChart({ trends }: { trends: Trend[] }) {
  const W = 640;
  const H = 180;
  const pad = 28;
  const series = trends.filter((t) => t.points.length > 0);
  const longest = Math.max(...series.map((s) => s.points.length), 2);
  const x = (i: number) => pad + (i * (W - 2 * pad)) / (longest - 1);
  const y = (v: number) => H - pad - (v / 100) * (H - 2 * pad);
  return (
    <div>
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label="Overall score per interview">
        {[0, 50, 100].map((v) => (
          <g key={v}>
            <line x1={pad} x2={W - pad} y1={y(v)} y2={y(v)} stroke="var(--color-line)" strokeDasharray={v === 50 ? "3 4" : undefined} />
            <text x={4} y={y(v) + 4} fontSize="10" fill="var(--color-ink-faint)">{v}</text>
          </g>
        ))}
        {series.map((s, si) => {
          const pts = s.points.map((p, i) => (p.overall == null ? null : [x(i), y(p.overall)] as const)).filter(Boolean) as (readonly [number, number])[];
          return (
            <g key={s.series}>
              <polyline points={pts.map((p) => p.join(",")).join(" ")} fill="none" stroke={areaColor(si)} strokeWidth={2.5} strokeLinejoin="round" />
              {pts.map((p, i) => (
                <circle key={i} cx={p[0]} cy={p[1]} r={4} fill="var(--color-surface)" stroke={areaColor(si)} strokeWidth={2}>
                  <title>{`${s.name} · v${s.points[i]?.version} · ${s.points[i]?.overall}%`}</title>
                </circle>
              ))}
            </g>
          );
        })}
      </svg>
      <div className="mt-1 flex flex-wrap gap-3 text-xs text-ink-soft">
        {series.map((s, si) => (
          <span key={s.series} className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full" style={{ background: areaColor(si) }} />
            {s.name} <span className="text-ink-faint">({s.points.length})</span>
          </span>
        ))}
      </div>
    </div>
  );
}

function Sources({ d }: { d: Dashboard }) {
  return (
    <Panel title="Where the evidence comes from">
      <ul className="space-y-1.5 text-xs">
        {d.sources.map((s) => (
          <li key={s.module} className="flex items-center gap-2">
            <span className={`h-1.5 w-1.5 rounded-full ${s.ok ? "bg-confirmed" : "bg-line-strong"}`} />
            <span className="w-32 shrink-0 text-ink">{s.name}</span>
            <span className="truncate text-ink-soft">{s.note}</span>
          </li>
        ))}
      </ul>
      <p className="mt-3 text-[11px] text-ink-faint">
        Skill graph {d.graph_summary.ontology.version}{d.graph_summary.ontology.source.includes("snapshot") ? " (saved copy: the skill graph service is not answering)" : ""} · {d.graph_summary.nodes} competencies · {d.graph_summary.postings} posting{d.graph_summary.postings === 1 ? "" : "s"} for this role
      </p>
    </Panel>
  );
}
