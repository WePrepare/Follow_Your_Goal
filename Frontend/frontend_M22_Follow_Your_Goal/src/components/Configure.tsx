/**
 * /goals/new?role=… — shape a goal before setting it.
 *
 * The stack, the target and the time on the left; on the right, what the goal
 * would be, recomputed as each choice changes: how many competencies, how much
 * is already shown, the hours it needs against the hours there are, the first
 * milestones and how its interview would be split. Nothing is saved until
 * "Set this goal".
 */
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import { ErrorNote, Icon, PageHeader, SkeletonRows } from "@ai/core";

import { type GoalInput, useCatalogue, useCreateGoal, usePreview, useRole } from "../lib/api";
import type { Level, Slot } from "../lib/types";
import { Breakdown, MixBar, Panel, PrimaryButton, Ring, Stat } from "./ui";

type Stack = Record<string, string | string[]>;

function parseStack(raw: string | null, slots: Record<string, Slot>): Stack {
  const out: Stack = {};
  for (const pair of (raw ?? "").split(",")) {
    const [slot, option] = pair.split(":");
    if (!slot || !option) continue;
    if (slots[slot]?.choose === "many") out[slot] = [...((out[slot] as string[]) ?? []), option];
    else out[slot] = option;
  }
  return out;
}

function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

export function Configure() {
  const [params] = useSearchParams();
  const roleId = params.get("role");
  const catalogue = useCatalogue();
  const role = useRole(roleId);
  const create = useCreateGoal();
  const navigate = useNavigate();

  const [stack, setStack] = useState<Stack | null>(null);
  const [level, setLevel] = useState<Level>("interview_ready");
  const [deadline, setDeadline] = useState<string>(params.get("deadline") ?? "");
  const [hours, setHours] = useState<number>(Number(params.get("hours")) || 6);
  const [priority, setPriority] = useState(2);

  // The role's default stack, overlaid with whatever the link asked for.
  useEffect(() => {
    if (stack || !role.data || !catalogue.data) return;
    setStack({ ...role.data.stack, ...parseStack(params.get("stack"), catalogue.data.slots) });
  }, [role.data, catalogue.data, stack, params]);

  const input: GoalInput | null = useMemo(
    () => (roleId && stack ? { role_id: roleId, stack, target_level: level, deadline: deadline || null, hours_per_week: hours, priority } : null),
    [roleId, stack, level, deadline, hours, priority],
  );
  const preview = usePreview(useDebounced(input, 250));

  if (!roleId) {
    return (
      // Not an error: a goal starts from a role, and none is picked yet (2026-12-10: this was a red error box with no title).
      <div className="mx-auto w-full max-w-3xl px-6 py-8">
        <PageHeader title="Set a goal" subtitle="A goal starts from a role: pick the one you are aiming for, then choose your stack, level and time." />
        <Link
          to="/goals/explore"
          className="mt-6 inline-flex h-10 items-center gap-2 rounded-lg bg-brand px-4 text-sm font-semibold text-on-brand hover:bg-brand-hover"
        >
          Explore roles <Icon name="arrowRight" size={15} />
        </Link>
      </div>
    );
  }
  if (role.error) return <div className="mx-auto max-w-6xl px-6 py-8"><ErrorNote message={(role.error as Error).message} /></div>;

  const r = role.data;
  const levels = catalogue.data?.levels;
  const p = preview.data;
  const names = Object.fromEntries((r?.areas ?? []).map((a) => [a.id, a.name]));

  return (
    <div className="mx-auto w-full max-w-7xl px-6 py-8">
      <PageHeader
        eyebrow={<Link to={`/goals/explore?role=${roleId}`} className="hover:text-ink">← {r?.name ?? "Role"}</Link>}
        title={r ? `Set your goal: ${r.name}` : "Set your goal"}
        subtitle="Choose your stack, how far you want to go and the time you have. The preview on the right follows every choice."
      />
      <div className="mt-6 grid gap-6 lg:grid-cols-[minmax(0,1fr)_400px]">
        <div className="space-y-6">
          {!r || !stack ? (
            <Panel><SkeletonRows label="Loading the role" rows={5} /></Panel>
          ) : (
            <>
              {r.slots.length > 0 && (
                <Panel title="Your stack" action={<span className="text-xs text-ink-faint">counts are postings that named it</span>}>
                  <div className="space-y-6">
                    {r.slots.map((slot) => (
                      <SlotPicker
                        key={slot.id}
                        slot={slot}
                        value={stack[slot.id]}
                        onChange={(v) => setStack((s) => {
                          const next = { ...(s ?? {}) };
                          if (v == null || (Array.isArray(v) && v.length === 0)) delete next[slot.id];
                          else next[slot.id] = v;
                          return next;
                        })}
                      />
                    ))}
                  </div>
                </Panel>
              )}

              <Panel title="How far">
                <div className="grid gap-3 sm:grid-cols-3">
                  {levels &&
                    (Object.entries(levels) as [Level, { label: string; p: number; blurb: string }][]).map(([id, l]) => (
                      <button
                        key={id}
                        type="button"
                        onClick={() => setLevel(id)}
                        className={`rounded-xl border p-4 text-left transition ${level === id ? "border-brand bg-brand-soft/50 shadow-glow" : "border-line hover:border-line-strong"}`}
                      >
                        <div className="flex items-center justify-between">
                          <span className="text-sm font-semibold text-ink">{l.label}</span>
                          <span className="text-[11px] tabular-nums text-ink-faint">{Math.round(l.p * 100)}</span>
                        </div>
                        <p className="mt-1 text-xs text-ink-soft">{l.blurb}</p>
                      </button>
                    ))}
                </div>
              </Panel>

              <Panel title="Your time">
                <div className="grid gap-6 sm:grid-cols-3">
                  <label className="block">
                    <span className="text-xs font-medium text-ink-soft">Deadline (optional)</span>
                    <input
                      type="date"
                      value={deadline}
                      min={new Date().toISOString().slice(0, 10)}
                      onChange={(e) => setDeadline(e.target.value)}
                      className="mt-1.5 w-full rounded-lg border border-line bg-surface px-3 py-2 text-sm text-ink outline-none focus:border-brand"
                    />
                  </label>
                  <label className="block">
                    <span className="flex items-center justify-between text-xs font-medium text-ink-soft">
                      Hours a week <span className="tabular-nums text-ink">{hours}</span>
                    </span>
                    <input type="range" min={1} max={30} value={hours} onChange={(e) => setHours(Number(e.target.value))} className="mt-3 w-full accent-[var(--color-brand)]" />
                  </label>
                  <div>
                    <span className="text-xs font-medium text-ink-soft">Priority</span>
                    <div className="mt-1.5 flex overflow-hidden rounded-lg border border-line">
                      {[1, 2, 3].map((n) => (
                        <button
                          key={n}
                          type="button"
                          onClick={() => setPriority(n)}
                          className={`flex-1 py-2 text-xs ${priority === n ? "bg-brand-soft font-semibold text-brand" : "text-ink-soft hover:text-ink"}`}
                        >
                          {n === 1 ? "Top" : n === 2 ? "Normal" : "Low"}
                        </button>
                      ))}
                    </div>
                  </div>
                </div>
              </Panel>
            </>
          )}
        </div>

        <aside className="lg:sticky lg:top-20 lg:self-start">
          <div className={`rounded-2xl border border-line bg-surface p-5 transition ${preview.isFetching ? "opacity-80" : ""}`}>
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-ink">This goal would be</h2>
              {preview.isFetching && <span className="text-[11px] text-ink-faint">updating…</span>}
            </div>
            {preview.error && <p className="mt-3 text-sm text-contested">{(preview.error as Error).message}</p>}
            {!p ? (
              <div className="mt-4"><SkeletonRows label="Working it out" rows={4} /></div>
            ) : (
              <div className="mt-4 space-y-5">
                <div className="flex items-center gap-4">
                  <Ring value={p.readiness.score} size={96} stroke={9} label="ready now" />
                  <div className="min-w-0 text-xs text-ink-soft">
                    <div className="text-sm font-medium text-ink">{p.stack_label || "No stack"}</div>
                    <p className="mt-1">{p.readiness.explanation[0]}</p>
                  </div>
                </div>
                <Breakdown
                  parts={[
                    { label: "Shown", value: p.readiness.demonstrated, color: "var(--color-confirmed)" },
                    { label: "In progress", value: p.readiness.in_progress, color: "var(--color-brand)" },
                    { label: "Claimed", value: p.readiness.claimed, color: "var(--color-reported)" },
                    { label: "No evidence", value: p.readiness.unassessed, color: "var(--color-line-strong)" },
                  ]}
                />
                <div className="grid grid-cols-2 gap-2">
                  <Stat label="Competencies" value={p.competencies} hint={`${p.by_tier.core ?? 0} core · ${p.by_tier.stack ?? 0} stack · ${p.by_tier.foundation ?? 0} foundation`} />
                  <Stat label="Work left" value={`${Math.round(p.roadmap.total_hours)} h`} hint={<Feasibility status={p.roadmap.feasibility} />} />
                </div>
                {p.roadmap.note && <p className="text-xs text-ink-soft">{p.roadmap.note}</p>}
                <div>
                  <div className="mb-2 text-xs font-medium text-ink-soft">Interview split</div>
                  <MixBar mix={p.interview_mix} names={names} />
                </div>
                {p.roadmap.milestones.length > 0 && (
                  <div>
                    <div className="mb-2 text-xs font-medium text-ink-soft">First milestones</div>
                    <ol className="space-y-1.5">
                      {p.roadmap.milestones.slice(0, 4).map((m) => (
                        <li key={m.index} className="flex items-center gap-2 text-xs">
                          <span className="grid h-5 w-5 shrink-0 place-items-center rounded-full bg-surface-sunken text-[10px] font-semibold text-ink-soft">{m.index}</span>
                          <span className="flex-1 truncate text-ink">{m.title}</span>
                          <span className="tabular-nums text-ink-faint">wk {m.starts_week}–{m.ends_week}</span>
                        </li>
                      ))}
                    </ol>
                  </div>
                )}
                {p.questions.available && (
                  <p className="text-xs text-ink-soft">
                    {p.questions.total} questions in the bank on {p.questions.concepts_covered} of its {p.questions.concepts} competencies.
                  </p>
                )}
                {p.shared.length > 0 && (
                  <p className="rounded-lg bg-confirmed-soft p-2.5 text-xs text-confirmed">
                    {p.shared.length} competencies shared with your other goals — learned once, counted for both.
                  </p>
                )}
                <PrimaryButton
                  className="w-full"
                  disabled={!input || create.isPending}
                  onClick={() => input && create.mutate(input, { onSuccess: (g) => navigate(`/goals/${g.goal_id}`) })}
                >
                  {create.isPending ? "Setting it up…" : "Set this goal"} <Icon name="arrowRight" size={15} />
                </PrimaryButton>
                {create.error && <p className="text-sm text-contested">{(create.error as Error).message}</p>}
              </div>
            )}
          </div>
        </aside>
      </div>
    </div>
  );
}

function Feasibility({ status }: { status: string }) {
  const map: Record<string, [string, string]> = {
    on_track: ["fits your time", "text-confirmed"],
    tight: ["tight for your time", "text-reported"],
    over: ["more than your time", "text-contested"],
    open: ["no deadline set", "text-ink-faint"],
    done: ["already at target", "text-confirmed"],
  };
  const [label, tone] = map[status] ?? [status, "text-ink-soft"];
  return <span className={tone}>{label}</span>;
}

function SlotPicker({ slot, value, onChange }: { slot: Slot & { id: string }; value: string | string[] | undefined; onChange: (v: string | string[] | null) => void }) {
  const chosen = new Set(Array.isArray(value) ? value : value ? [value] : []);
  const many = slot.choose === "many";
  const toggle = (id: string) => {
    if (!many) return onChange(chosen.has(id) ? null : id);
    const next = new Set(chosen);
    if (next.has(id)) next.delete(id);
    else if (next.size < slot.max) next.add(id);
    onChange([...next]);
  };
  const focus = slot.options.find((o) => chosen.has(o.id)) ?? null;
  return (
    <div>
      <div className="mb-2 flex items-center justify-between">
        <span className="text-sm font-medium text-ink">{slot.name}</span>
        <span className="text-[11px] text-ink-faint">{many ? `up to ${slot.max}` : "pick one"}</span>
      </div>
      <div className="flex flex-wrap gap-2">
        {slot.options.map((o) => (
          <button
            key={o.id}
            type="button"
            onClick={() => toggle(o.id)}
            title={o.why}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-sm transition ${
              chosen.has(o.id) ? "border-brand bg-brand-soft font-medium text-brand" : "border-line text-ink-soft hover:border-line-strong hover:text-ink"
            }`}
          >
            {chosen.has(o.id) && <Icon name="check" size={13} />}
            {o.name}
            {o.postings > 0 && <span className="rounded bg-surface-sunken px-1 text-[10px] tabular-nums text-ink-faint">{o.postings}</span>}
          </button>
        ))}
      </div>
      {focus && (focus.why || focus.watch) && (
        <div className="mt-2 grid gap-2 text-xs sm:grid-cols-2">
          {focus.why && <p className="rounded-lg bg-surface-sunken p-2.5 text-ink-soft"><span className="font-medium text-ink">Why {focus.name}: </span>{focus.why}</p>}
          {focus.watch && <p className="rounded-lg bg-surface-sunken p-2.5 text-ink-soft"><span className="font-medium text-ink">Watch for: </span>{focus.watch}</p>}
        </div>
      )}
    </div>
  );
}
