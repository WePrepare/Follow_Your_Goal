/**
 * Changing a goal: the role, the stack, or the target and time. Every change
 * is worked out first — what it introduces, removes and keeps, what evidence
 * carries over, how the hours and the interview split move — and shown here.
 * A role or stack change, or any change that moves things a lot, waits for
 * the student's approval; a small one applies itself and says what it did.
 */
import { useEffect, useState } from "react";

import { ErrorNote, Icon, SkeletonRows } from "@ai/core";

import { useCatalogue, useChanges, useDecide, useProposeChange, useRole } from "../../lib/api";
import type { Dashboard, Impact, ImpactRow, Level, Proposal } from "../../lib/types";
import { Chip, GhostButton, MixBar, Panel, PrimaryButton, when } from "../ui";

type Kind = "stack" | "target" | "role";

export function ChangeTab({ goalId, d }: { goalId: string; d: Dashboard }) {
  const changes = useChanges(goalId);
  const [kind, setKind] = useState<Kind>("stack");
  const pending = changes.data?.find((p) => p.status === "pending");
  const past = (changes.data ?? []).filter((p) => p.status !== "pending");
  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
      <div className="space-y-4">
        <Panel title="What do you want to change?">
          <div className="flex flex-wrap gap-2">
            <Chip active={kind === "stack"} onClick={() => setKind("stack")}>Stack</Chip>
            <Chip active={kind === "target"} onClick={() => setKind("target")}>Target and time</Chip>
            <Chip active={kind === "role"} onClick={() => setKind("role")}>Role</Chip>
          </div>
          <div className="mt-5">
            {kind === "stack" && <StackForm goalId={goalId} d={d} />}
            {kind === "target" && <TargetForm goalId={goalId} d={d} />}
            {kind === "role" && <RoleForm goalId={goalId} d={d} />}
          </div>
        </Panel>
        {past.length > 0 && (
          <Panel title="Earlier changes">
            <ul className="divide-y divide-line text-sm">
              {past.slice(0, 12).map((p) => (
                <li key={p.id} className="flex items-center gap-3 py-2">
                  <span className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${p.status === "approved" ? "bg-confirmed-soft text-confirmed" : "bg-surface-sunken text-ink-soft"}`}>{p.status}</span>
                  <span className="flex-1 truncate text-ink">{p.impact.headline}</span>
                  <span className="text-xs text-ink-faint">{when(p.created_at)}{p.decided_by === "auto" ? " · auto" : ""}</span>
                </li>
              ))}
            </ul>
          </Panel>
        )}
      </div>
      <div>
        {changes.isLoading ? (
          <SkeletonRows label="Loading changes" rows={4} />
        ) : changes.error ? (
          <ErrorNote message={(changes.error as Error).message} />
        ) : pending ? (
          <Review goalId={goalId} proposal={pending} />
        ) : (
          <Panel>
            <div className="flex items-start gap-3 text-sm text-ink-soft">
              <Icon name="scales" size={18} className="mt-0.5 shrink-0 text-ink-faint" />
              <p>Propose a change on the left and its full impact appears here before anything moves. Your evidence is never thrown away — what transfers to the new goal is counted, and the old version stays readable in History.</p>
            </div>
          </Panel>
        )}
      </div>
    </div>
  );
}

function StackForm({ goalId, d }: { goalId: string; d: Dashboard }) {
  const role = useRole(d.goal.role_id, d.goal.stack);
  const propose = useProposeChange(goalId);
  const [stack, setStack] = useState<Record<string, string | string[]>>(d.goal.stack);
  useEffect(() => setStack(d.goal.stack), [d.goal.stack]);
  if (!role.data) return <SkeletonRows label="Loading the stack" rows={3} />;
  if (role.data.slots.length === 0) return <p className="text-sm text-ink-soft">This role has no stack to choose.</p>;
  const changed = JSON.stringify(stack) !== JSON.stringify(d.goal.stack);
  return (
    <div className="space-y-4">
      {role.data.slots.map((slot) => {
        const v = stack[slot.id];
        const chosen = new Set(Array.isArray(v) ? v : v ? [v] : []);
        return (
          <div key={slot.id}>
            <div className="mb-1.5 text-xs font-medium text-ink-soft">{slot.name}</div>
            <div className="flex flex-wrap gap-1.5">
              {slot.options.map((o) => (
                <Chip
                  key={o.id}
                  active={chosen.has(o.id)}
                  onClick={() => {
                    if (slot.choose === "many") {
                      const next = new Set(chosen);
                      if (next.has(o.id)) next.delete(o.id);
                      else if (next.size < slot.max) next.add(o.id);
                      setStack({ ...stack, [slot.id]: [...next] });
                    } else setStack({ ...stack, [slot.id]: o.id });
                  }}
                >
                  {o.name}
                </Chip>
              ))}
            </div>
          </div>
        );
      })}
      <PrimaryButton disabled={!changed || propose.isPending} onClick={() => propose.mutate({ kind: "stack", stack })}>
        {propose.isPending ? "Working out the impact…" : "See the impact"}
      </PrimaryButton>
      {propose.error && <p className="text-sm text-contested">{(propose.error as Error).message}</p>}
    </div>
  );
}

function TargetForm({ goalId, d }: { goalId: string; d: Dashboard }) {
  const catalogue = useCatalogue();
  const propose = useProposeChange(goalId);
  const [level, setLevel] = useState<Level>(d.goal.target_level);
  const [deadline, setDeadline] = useState(d.goal.deadline ?? "");
  const [hours, setHours] = useState(d.goal.hours_per_week);
  const result = propose.data;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-1.5">
        {catalogue.data &&
          (Object.entries(catalogue.data.levels) as [Level, { label: string }][]).map(([id, l]) => (
            <Chip key={id} active={level === id} onClick={() => setLevel(id)}>{l.label}</Chip>
          ))}
      </div>
      <div className="grid grid-cols-2 gap-3">
        <label className="text-xs text-ink-soft">
          Deadline
          <input type="date" value={deadline} onChange={(e) => setDeadline(e.target.value)} className="mt-1 w-full rounded-lg border border-line bg-surface px-3 py-2 text-sm text-ink" />
        </label>
        <label className="text-xs text-ink-soft">
          Hours a week: <span className="tabular-nums text-ink">{hours}</span>
          <input type="range" min={1} max={30} value={hours} onChange={(e) => setHours(Number(e.target.value))} className="mt-3 w-full accent-[var(--color-brand)]" />
        </label>
      </div>
      <PrimaryButton
        disabled={propose.isPending}
        onClick={() => propose.mutate({ kind: "target", target_level: level, deadline: deadline || null, hours_per_week: hours })}
      >
        {propose.isPending ? "Working it out…" : "Apply"}
      </PrimaryButton>
      {result && result.status === "approved" && (
        <p className="rounded-lg bg-confirmed-soft p-3 text-sm text-confirmed">Applied: {result.impact.headline}</p>
      )}
      {propose.error && <p className="text-sm text-contested">{(propose.error as Error).message}</p>}
    </div>
  );
}

function RoleForm({ goalId, d }: { goalId: string; d: Dashboard }) {
  const catalogue = useCatalogue();
  const propose = useProposeChange(goalId);
  const [role, setRole] = useState("");
  const [q, setQ] = useState("");
  const roles = (catalogue.data?.roles ?? []).filter((r) => r.id !== d.goal.role_id && (!q || r.name.toLowerCase().includes(q.toLowerCase())));
  return (
    <div className="space-y-3">
      <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search roles…" className="w-full rounded-lg border border-line bg-surface px-3 py-2 text-sm text-ink" />
      <div className="max-h-64 space-y-1 overflow-y-auto pr-1">
        {roles.map((r) => (
          <button key={r.id} type="button" onClick={() => setRole(r.id)} className={`flex w-full items-center justify-between rounded-lg border px-3 py-2 text-left text-sm ${role === r.id ? "border-brand bg-brand-soft/50" : "border-line hover:border-line-strong"}`}>
            <span className="text-ink">{r.name}</span>
            <span className="text-xs text-ink-faint">{r.postings} posting{r.postings === 1 ? "" : "s"}</span>
          </button>
        ))}
      </div>
      <PrimaryButton disabled={!role || propose.isPending} onClick={() => propose.mutate({ kind: "role", role_id: role })}>
        {propose.isPending ? "Working out the impact…" : "See the impact"}
      </PrimaryButton>
      {propose.error && <p className="text-sm text-contested">{(propose.error as Error).message}</p>}
    </div>
  );
}

function Review({ goalId, proposal: p }: { goalId: string; proposal: Proposal }) {
  const decide = useDecide(goalId);
  const i = p.impact;
  return (
    <section className="overflow-hidden rounded-2xl border border-reported-line bg-surface">
      <header className="border-b border-reported-line bg-reported-soft px-5 py-4">
        <div className="text-xs font-medium uppercase tracking-wide text-reported">Waiting for your approval</div>
        <h3 className="mt-1 text-lg font-semibold text-ink">{i.headline}</h3>
      </header>
      <div className="space-y-5 p-5">
        <div className="grid grid-cols-3 gap-2 text-center">
          <Delta label="Readiness" before={i.readiness_before} after={i.readiness_after} unit="%" />
          <Delta label="Hours of work" before={i.hours_before} after={i.hours_after} unit=" h" lowerIsBetter />
          <div className="rounded-xl bg-surface-sunken p-3">
            <div className="text-xs text-ink-faint">Evidence kept</div>
            <div className="mt-1 text-lg font-semibold tabular-nums text-ink">{i.evidence_kept}</div>
          </div>
        </div>
        <ul className="space-y-1.5 text-sm text-ink-soft">
          {i.explanation.map((line) => (
            <li key={line} className="flex gap-2"><Icon name="cornerDownRight" size={14} className="mt-0.5 shrink-0 text-ink-faint" />{line}</li>
          ))}
        </ul>
        <Rows title="New" tone="text-brand" rows={i.introduced} />
        <Rows title="Removed" tone="text-contested" rows={i.removed} />
        <Rows title="New, but builds on what you have" tone="text-confirmed" rows={i.transferable} />
        <Rows title="Kept" tone="text-ink-soft" rows={i.preserved} collapsed />
        <MixChange impact={i} />
        <div className="flex gap-2 border-t border-line pt-4">
          <PrimaryButton disabled={decide.isPending} onClick={() => decide.mutate({ proposal: p.id, approve: true })}>
            <Icon name="check" size={15} /> Approve — make version {p.base_version + 1}
          </PrimaryButton>
          <GhostButton disabled={decide.isPending} onClick={() => decide.mutate({ proposal: p.id, approve: false })}>Keep my goal as it is</GhostButton>
        </div>
        {decide.error && <p className="text-sm text-contested">{(decide.error as Error).message}</p>}
      </div>
    </section>
  );
}

function Delta({ label, before, after, unit, lowerIsBetter }: { label: string; before: number | null; after: number | null; unit: string; lowerIsBetter?: boolean }) {
  const diff = before != null && after != null ? after - before : null;
  const good = diff != null && (lowerIsBetter ? diff < 0 : diff > 0);
  return (
    <div className="rounded-xl bg-surface-sunken p-3">
      <div className="text-xs text-ink-faint">{label}</div>
      <div className="mt-1 text-lg font-semibold tabular-nums text-ink">
        {before == null ? "—" : Math.round(before)}{unit} → {after == null ? "—" : Math.round(after)}{unit}
      </div>
      {diff != null && Math.round(diff) !== 0 && <div className={`text-xs ${good ? "text-confirmed" : "text-contested"}`}>{diff > 0 ? "+" : ""}{Math.round(diff)}{unit}</div>}
    </div>
  );
}

function Rows({ title, rows, tone, collapsed }: { title: string; rows: ImpactRow[]; tone: string; collapsed?: boolean }) {
  const [open, setOpen] = useState(!collapsed);
  if (rows.length === 0) return null;
  return (
    <div>
      <button type="button" onClick={() => setOpen((o) => !o)} className={`flex items-center gap-1.5 text-sm font-semibold ${tone}`}>
        <Icon name={open ? "chevronDown" : "chevronRight"} size={14} /> {title} <span className="font-normal text-ink-faint">({rows.length})</span>
      </button>
      {open && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {rows.slice(0, 40).map((r) => (
            <span key={r.concept_id} title={r.why} className="rounded-full border border-line px-2 py-0.5 text-xs text-ink">
              {r.name}
              {r.evidence && <span className="ml-1 text-confirmed">●</span>}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

function MixChange({ impact: i }: { impact: Impact }) {
  if (JSON.stringify(i.interview_before) === JSON.stringify(i.interview_after)) return null;
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <div>
        <div className="mb-1.5 text-xs text-ink-faint">Interview split now</div>
        <MixBar mix={i.interview_before} names={{}} />
      </div>
      <div>
        <div className="mb-1.5 text-xs text-ink-faint">After</div>
        <MixBar mix={i.interview_after} names={{}} />
      </div>
    </div>
  );
}
