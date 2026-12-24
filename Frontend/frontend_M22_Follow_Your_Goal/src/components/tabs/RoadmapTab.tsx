/**
 * The roadmap. Since 2026-11-19 (the AIE Head's review) it opens on the plan:
 * a pace banner over six views — what first and next, topics by strength,
 * problem solving by pattern and difficulty, projects against the goal's
 * stack, a timetable, and every competency (below, as it was). The view is
 * in the URL (`?view=`), so a timetable session links to its own.
 *
 * All competencies: milestones in order, each competency with where it stands,
 * why it is here, what it waits on, and what changed since the last version.
 *
 * A student can mark one as being studied or studied; that never counts as
 * shown. A "studied" mark asks for a short recheck in an interview after
 * three days, which is what turns it into evidence.
 */
import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { ErrorNote, Icon, SkeletonRows, type IconName } from "@ai/core";

import { useMark, usePlan, useRoadmap } from "../../lib/api";
import type { RoadmapItem, Status } from "../../lib/types";
import { BandPill, Chip, Meter, Panel, STATUS, StatusPill, areaColor, when } from "../ui";
import { PaceBanner, PathView, ProblemsView, ProjectsView, TimetableView, TopicsView } from "./PlanViews";

const VIEWS: { id: string; label: string; icon: IconName }[] = [
  { id: "path", label: "What first, what next", icon: "compass" },
  { id: "topics", label: "Topics", icon: "layers" },
  { id: "problems", label: "Problem solving", icon: "code" },
  { id: "projects", label: "Projects", icon: "gitBranch" },
  { id: "timetable", label: "Timetable", icon: "calendar" },
  { id: "all", label: "All competencies", icon: "listChecks" },
];

export function RoadmapTab({ goalId }: { goalId: string }) {
  const [params, setParams] = useSearchParams();
  const raw = params.get("view") ?? "path";
  const view = VIEWS.some((v) => v.id === raw) ? raw : "path";
  const plan = usePlan(goalId);
  const roadmap = useRoadmap(goalId);
  const areaIds = Object.keys(roadmap.data?.areas ?? {});
  const areaIndex = (area: string) => areaIds.indexOf(area);
  const show = (id: string) => {
    const next = new URLSearchParams(params);
    next.set("view", id);
    setParams(next);
  };

  return (
    <div className="space-y-5">
      {plan.data && <PaceBanner pace={plan.data.pace} />}
      <div className="flex flex-wrap gap-1 rounded-xl border border-line bg-surface-sunken p-1" role="tablist" aria-label="Roadmap views">
        {VIEWS.map((v) => (
          <button
            key={v.id}
            type="button"
            role="tab"
            aria-selected={view === v.id}
            onClick={() => show(v.id)}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm transition ${
              view === v.id ? "bg-surface font-semibold text-ink shadow-sm" : "text-ink-soft hover:text-ink"
            }`}
          >
            <Icon name={v.icon} size={14} /> {v.label}
          </button>
        ))}
      </div>
      {view === "all" ? (
        <AllCompetencies goalId={goalId} />
      ) : plan.isLoading ? (
        <SkeletonRows label="Working out your plan" rows={6} />
      ) : plan.error ? (
        <ErrorNote message={(plan.error as Error).message} onRetry={() => plan.refetch()} />
      ) : (
        <>
          {view === "path" && <PathView plan={plan.data!} areaIndex={areaIndex} onAll={() => show("all")} />}
          {view === "topics" && <TopicsView plan={plan.data!} areaIndex={areaIndex} />}
          {view === "problems" && <ProblemsView goalId={goalId} plan={plan.data!} />}
          {view === "projects" && <ProjectsView plan={plan.data!} />}
          {view === "timetable" && <TimetableView goalId={goalId} plan={plan.data!} />}
        </>
      )}
    </div>
  );
}

const FILTERS: { id: "open" | "all" | Status; label: string }[] = [
  { id: "open", label: "Open" },
  { id: "gap", label: "Gaps" },
  { id: "in_progress", label: "In progress" },
  { id: "claimed", label: "Claimed" },
  { id: "not_started", label: "Not started" },
  { id: "demonstrated", label: "Shown" },
  { id: "all", label: "All" },
];

/** Every competency, milestone by milestone (also a section of the one-page goal, A41). */
export function AllCompetencies({ goalId }: { goalId: string }) {
  const roadmap = useRoadmap(goalId);
  const mark = useMark(goalId);
  const [filter, setFilter] = useState<(typeof FILTERS)[number]["id"]>("open");
  const [area, setArea] = useState<string | null>(null);
  // The first two milestones open; the rest are a click away, so the page
  // reads as a plan rather than a list of a hundred topics.
  const [toggled, setToggled] = useState<Set<string>>(new Set());

  const items = useMemo(() => {
    const all = roadmap.data?.items ?? [];
    return all
      .filter((i) => (filter === "all" ? true : filter === "open" ? i.status !== "demonstrated" : i.status === filter))
      .filter((i) => !area || i.area === area);
  }, [roadmap.data, filter, area]);

  if (roadmap.isLoading) return <SkeletonRows label="Loading the roadmap" rows={8} />;
  if (roadmap.error) return <ErrorNote message={(roadmap.error as Error).message} onRetry={() => roadmap.refetch()} />;
  const r = roadmap.data!;
  const areaIds = Object.keys(r.areas);
  const byMilestone = new Map<number | null, RoadmapItem[]>();
  for (const i of items) byMilestone.set(i.milestone, [...(byMilestone.get(i.milestone) ?? []), i]);
  const counts = (s: Status) => r.items.filter((i) => i.status === s).length;
  const names: Record<string, string> = Object.fromEntries(r.items.map((i) => [i.concept_id, i.name]));

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
      <div className="space-y-5">
        {r.since_version.changes.length > 0 && (
          <div className="rounded-xl border border-brand-line bg-brand-soft/40 p-4">
            <div className="flex items-center gap-2 text-sm font-semibold text-ink">
              <Icon name="sparkles" size={15} className="text-brand" /> Since version {r.since_version.number}
              {r.since_version.at && <span className="text-xs font-normal text-ink-faint">({when(r.since_version.at)})</span>}
            </div>
            <ul className="mt-2 space-y-1 text-sm text-ink-soft">
              {r.since_version.changes.slice(0, 8).map((c) => (
                <li key={c.concept_id + c.change}>
                  <span className="font-medium text-ink">{c.name}</span> — {c.change}
                  {c.from && c.to && <span className="text-ink-faint"> ({STATUS[c.from as Status]?.label ?? c.from} → {STATUS[c.to as Status]?.label ?? c.to})</span>}
                </li>
              ))}
            </ul>
          </div>
        )}

        <div className="flex flex-wrap items-center gap-1.5">
          {FILTERS.map((f) => (
            <Chip key={f.id} active={filter === f.id} onClick={() => setFilter(f.id)}>
              {f.label}
              {f.id !== "open" && f.id !== "all" && <span className="ml-1 tabular-nums text-ink-faint">{counts(f.id)}</span>}
            </Chip>
          ))}
        </div>

        {items.length === 0 ? (
          <Panel><p className="text-sm text-ink-soft">Nothing here with these filters.</p></Panel>
        ) : (
          [...byMilestone.entries()]
            .sort((a, b) => (a[0] ?? 999) - (b[0] ?? 999))
            .map(([m, list], position) => {
              const milestone = r.milestones.find((x) => x.index === m);
              const key = String(m);
              const open = (position < 2 || filter !== "open" || !!area) !== toggled.has(key);
              const flip = () =>
                setToggled((s) => {
                  const next = new Set(s);
                  if (next.has(key)) next.delete(key);
                  else next.add(key);
                  return next;
                });
              return (
                <section key={key} className="rounded-2xl border border-line bg-surface">
                  <header
                    role="button"
                    tabIndex={0}
                    aria-expanded={open}
                    onClick={flip}
                    onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), flip())}
                    className={`flex cursor-pointer flex-wrap items-center gap-3 px-5 py-3 ${open ? "border-b border-line" : ""}`}
                  >
                    <span className="grid h-7 w-7 place-items-center rounded-full bg-surface-sunken text-xs font-semibold text-ink-soft">{m ?? "✓"}</span>
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-sm font-semibold text-ink">{milestone?.title ?? (m == null ? "Already at target" : `Milestone ${m}`)}</div>
                      {milestone && (
                        <div className="text-xs text-ink-faint">
                          weeks {milestone.starts_week}–{milestone.ends_week} · {milestone.hours} h{milestone.due ? ` · by ${when(milestone.due)}` : ""}
                        </div>
                      )}
                    </div>
                    <span className="text-xs text-ink-faint">{list.length} {list.length === 1 ? "competency" : "competencies"}</span>
                    <Icon name={open ? "chevronUp" : "chevronDown"} size={15} className="text-ink-faint" />
                  </header>
                  {open && (
                  <ul className="divide-y divide-line">
                    {list.map((i) => (
                      <Item key={i.concept_id} item={i} names={names} areaIndex={areaIds.indexOf(i.area)} areaName={r.areas[i.area]?.name ?? i.area} mark={r.marks[i.concept_id]} onMark={(status) => mark.mutate({ concept: i.concept_id, status })} />
                    ))}
                  </ul>
                  )}
                </section>
              );
            })
        )}
      </div>

      <aside className="space-y-4 lg:sticky lg:top-32 lg:self-start">
        <Panel title="Plan">
          <div className="space-y-1 text-sm">
            <div className="flex justify-between"><span className="text-ink-soft">Work left</span><span className="font-medium tabular-nums text-ink">{Math.round(r.total_hours)} h</span></div>
            <div className="flex justify-between"><span className="text-ink-soft">Time available</span><span className="font-medium tabular-nums text-ink">{r.available_hours == null ? "—" : `${Math.round(r.available_hours)} h`}</span></div>
            <div className="flex justify-between"><span className="text-ink-soft">Weeks left</span><span className="font-medium tabular-nums text-ink">{r.weeks_left ?? "—"}</span></div>
          </div>
          {r.feasibility_note && <p className="mt-3 text-xs text-ink-soft">{r.feasibility_note}</p>}
        </Panel>
        <Panel title="Areas">
          <div className="flex flex-col gap-1">
            <button type="button" onClick={() => setArea(null)} className={`rounded-lg px-2 py-1.5 text-left text-sm ${!area ? "bg-surface-sunken font-medium text-ink" : "text-ink-soft hover:text-ink"}`}>
              All areas
            </button>
            {areaIds.map((id, idx) => {
              const list = r.items.filter((i) => i.area === id);
              const shown = list.filter((i) => i.status === "demonstrated").length;
              return (
                <button key={id} type="button" onClick={() => setArea(id === area ? null : id)} className={`flex items-center gap-2 rounded-lg px-2 py-1.5 text-left text-sm ${area === id ? "bg-surface-sunken font-medium text-ink" : "text-ink-soft hover:text-ink"}`}>
                  <span className="h-2 w-2 rounded-sm" style={{ background: areaColor(idx) }} />
                  <span className="flex-1 truncate">{r.areas[id]?.name}</span>
                  <span className="text-xs tabular-nums text-ink-faint">{shown}/{list.length}</span>
                </button>
              );
            })}
          </div>
        </Panel>
        {r.gaps.length > 0 && (
          <Panel title="Gaps">
            <ul className="space-y-1.5 text-sm">
              {r.gaps.map((g) => (
                <li key={g.concept_id} className="text-ink">
                  {g.name}
                  {g.root_causes.length > 0 && <span className="block text-xs text-ink-soft">check {g.root_causes.join(", ")}</span>}
                </li>
              ))}
            </ul>
          </Panel>
        )}
      </aside>
    </div>
  );
}

function Item({
  item,
  names,
  areaIndex,
  areaName,
  mark,
  onMark,
}: {
  item: RoadmapItem;
  names: Record<string, string>;
  areaIndex: number;
  areaName: string;
  mark?: { status: string; note: string; reassess_due: string | null };
  onMark: (status: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const practise = `/mock?focus=${encodeURIComponent(item.concept_id)}&label=${encodeURIComponent(item.name)}&mode=practice&minutes=15`;
  return (
    <li className="px-5 py-3">
      <div className="flex items-center gap-3">
        <span className="h-8 w-1 shrink-0 rounded-full" style={{ background: areaColor(Math.max(0, areaIndex)) }} title={areaName} />
        <button type="button" onClick={() => setOpen((o) => !o)} className="min-w-0 flex-1 text-left">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium text-ink">{item.name}</span>
            <StatusPill status={item.status} />
            {item.status !== "demonstrated" && <BandPill band={item.band} />}
            {item.shared_with.length > 0 && <span className="rounded-full border border-line px-1.5 py-0.5 text-[10px] text-ink-soft" title={item.shared_with.join(", ")}>shared</span>}
            {item.tier === "foundation" && <span className="text-[10px] uppercase tracking-wide text-ink-faint">foundation</span>}
          </div>
          <div className="mt-1.5 flex items-center gap-3">
            <Meter current={item.current} target={item.target} className="max-w-xs" />
            <span className="shrink-0 text-xs tabular-nums text-ink-faint">{item.status === "demonstrated" ? "at target" : `~${item.effort_hours} h`}</span>
          </div>
        </button>
        {item.status !== "demonstrated" && (
          <Link to={practise} className="shrink-0 rounded-lg border border-line px-2.5 py-1.5 text-xs font-medium text-ink hover:border-brand hover:text-brand">
            Practise
          </Link>
        )}
      </div>
      {open && (
        <div className="ml-4 mt-3 space-y-2 border-l border-line pl-4 text-xs text-ink-soft">
          {item.why.map((w) => <p key={w}>{w}</p>)}
          {item.waiting_on.length > 0 && <p><span className="font-medium text-ink">Waits on: </span>{item.waiting_on.map((c) => names[c] ?? c).join(", ")}</p>}
          {item.prerequisites.length > 0 && <p><span className="font-medium text-ink">Stands on: </span>{item.prerequisites.map((c) => names[c] ?? c).join(", ")}</p>}
          {item.last_evaluated && <p>Last assessed {when(item.last_evaluated)} · confidence {Math.round(item.confidence * 100)}%</p>}
          {item.reassess && <p className="text-reported">Due for a recheck — a short question in your next interview turns this into evidence.</p>}
          <div className="flex flex-wrap items-center gap-2 pt-1">
            <span className="text-ink-faint">Mark:</span>
            {(["studying", "studied", "skip"] as const).map((s) => (
              <button
                key={s}
                type="button"
                onClick={() => onMark(mark?.status === s ? "clear" : s)}
                className={`rounded-full border px-2 py-0.5 ${mark?.status === s ? "border-brand bg-brand-soft text-brand" : "border-line hover:border-line-strong"}`}
              >
                {s === "studying" ? "Studying" : s === "studied" ? "Studied" : "Skip for now"}
              </button>
            ))}
            {mark?.reassess_due && <span className="text-ink-faint">recheck from {when(mark.reassess_due)}</span>}
          </div>
        </div>
      )}
    </li>
  );
}
