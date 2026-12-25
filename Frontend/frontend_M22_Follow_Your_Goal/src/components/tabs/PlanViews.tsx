/**
 * The roadmap's views beside the full list (2026-11-19), from the AIE Head's
 * review: "more elaborate … where they stand and what more to be done".
 *
 *   Path             what first, what next — prerequisites first, each with
 *                    its hours and its dates at the pace the student keeps
 *   Topics           every topic the goal needs: strong, average, weak, or
 *                    not yet assessed, with what the label rests on and the
 *                    student's own course that teaches it
 *   Problem solving  each DSA pattern by Easy / Medium / Hard, and the next step
 *   Projects         the goal's technologies against the student's repositories
 *   Timetable        the next two weeks on the days and time they chose
 *
 * Every number comes from `/v1/goals/{id}/plan`; this file only lays it out.
 */
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";

import { Icon } from "@ai/core";

import {
  downloadTimetable,
  useLogPractice,
  useRemovePractice,
  useSaveSchedule,
  useTickProblem,
  useUntickProblem,
} from "../../lib/api";
import type {
  Difficulty,
  Pace,
  PaceStatus,
  Pattern,
  Plan,
  PracticeEntry,
  ProblemRef,
  SessionKind,
  Strength,
  StudySession,
  TopicArea,
} from "../../lib/types";
import { Chip, GhostButton, Panel, PrimaryButton, areaColor, when } from "../ui";

/* ── shared bits ─────────────────────────────────────────────────────────── */

const PACE: Record<PaceStatus, { label: string; tone: string }> = {
  measuring: { label: "Measuring your pace", tone: "border-line bg-surface-sunken text-ink-soft" },
  ahead: { label: "Ahead of your deadline", tone: "border-confirmed-line bg-confirmed-soft text-confirmed" },
  on_pace: { label: "On pace", tone: "border-confirmed-line bg-confirmed-soft text-confirmed" },
  // A40: neutral, and framed as what the plan does about it, not a verdict.
  behind: { label: "Planned to your deadline", tone: "border-line bg-surface-sunken text-ink-soft" },
  open: { label: "No deadline", tone: "border-line bg-surface-sunken text-ink-soft" },
};

export const STRENGTH: Record<Strength, { label: string; tone: string; dot: string }> = {
  weak: { label: "Weak", tone: "border-contested-line bg-contested-soft text-contested", dot: "var(--color-contested)" },
  average: { label: "Average", tone: "border-brand-line bg-brand-soft text-brand", dot: "var(--color-brand)" },
  strong: { label: "Strong", tone: "border-confirmed-line bg-confirmed-soft text-confirmed", dot: "var(--color-confirmed)" },
  unassessed: { label: "Not yet assessed", tone: "border-line bg-surface-sunken text-ink-soft", dot: "var(--color-line-strong)" },
};

function StrengthPill({ strength }: { strength: Strength }) {
  const s = STRENGTH[strength];
  return (
    <span className={`inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] font-medium ${s.tone}`}>
      <span className="h-1.5 w-1.5 rounded-full" style={{ background: s.dot }} />
      {s.label}
    </span>
  );
}

function range(starts: string, ends: string): string {
  const a = new Date(starts);
  const b = new Date(ends);
  const day = (d: Date) => d.toLocaleDateString(undefined, { day: "numeric", month: "short" });
  if (starts === ends) return day(a);
  if (a.getMonth() === b.getMonth()) return `${a.getDate()}–${day(b)}`;
  return `${day(a)} – ${day(b)}`;
}

function Empty({ children }: { children: ReactNode }) {
  return <p className="rounded-xl border border-line px-4 py-6 text-center text-sm text-ink-soft">{children}</p>;
}

/* ── pace: always above the views ────────────────────────────────────────── */

export function PaceBanner({ pace }: { pace: Pace }) {
  const p = PACE[pace.status];
  const beyond = Boolean(pace.deadline && pace.projected_finish && pace.projected_finish > pace.deadline);
  return (
    <section className="flex flex-wrap items-center gap-x-8 gap-y-4 rounded-2xl border border-line bg-surface p-5">
      <div className="min-w-[13rem]">
        <span className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${p.tone}`}>
          <Icon name="clock" size={12} /> {p.label}
        </span>
        {/* A40 (24 Dec audit): never project past the deadline on the first screen ("the plan ends 29 May 2028"
            beside a January deadline). When the whole goal doesn't fit, the date shown is the deadline, and the note
            says what the plan does about it instead of how many hours a week it would take. */}
        {beyond ? (
          <>
            <div className="mt-2 text-xs text-ink-faint">Planned up to</div>
            <div className="text-2xl font-semibold tracking-tight text-ink">{when(pace.deadline!)}</div>
            <div className="text-xs text-ink-faint">your deadline</div>
          </>
        ) : (
          <>
            <div className="mt-2 text-xs text-ink-faint">At this pace the plan ends</div>
            <div className="text-2xl font-semibold tracking-tight text-ink">{pace.projected_finish ? when(pace.projected_finish) : "—"}</div>
            {pace.deadline && <div className="text-xs text-ink-faint">deadline {when(pace.deadline)}</div>}
          </>
        )}
      </div>
      <dl className="grid flex-1 grid-cols-2 gap-x-6 gap-y-2 text-sm sm:grid-cols-4">
        <div>
          <dt className="text-xs text-ink-faint">Planned</dt>
          <dd className="font-semibold tabular-nums text-ink">{pace.planned_hours_per_week} h/week</dd>
        </div>
        <div>
          <dt className="text-xs text-ink-faint">Your pace</dt>
          <dd className="font-semibold tabular-nums text-ink">
            {pace.measured_hours_per_week == null ? "after week 1" : `${pace.measured_hours_per_week} h/week`}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-ink-faint">Done since you set it</dt>
          <dd className="font-semibold tabular-nums text-ink">{Math.round(pace.done_hours)} h</dd>
        </div>
        <div>
          <dt className="text-xs text-ink-faint">{beyond ? "The whole goal" : "Work left"}</dt>
          <dd className="font-semibold tabular-nums text-ink">{Math.round(pace.remaining_hours)} h</dd>
        </div>
        <p className="col-span-2 text-xs leading-relaxed text-ink-soft sm:col-span-4">
          {beyond
            ? `More than fits before ${when(pace.deadline!)}: the plan starts with what matters most for it, and the rest comes after. You can change the pace any time.`
            : pace.note}
        </p>
      </dl>
    </section>
  );
}

/* ── path: what first, what next ─────────────────────────────────────────── */

export function PathView({ plan, areaIndex, onAll }: { plan: Plan; areaIndex: (area: string) => number; onAll: () => void }) {
  if (!plan.path.length) return <Empty>Every competency is at your target. Keep it fresh with a goal interview now and then.</Empty>;
  return (
    <Panel
      title="What first, what next"
      action={<span className="text-xs text-ink-faint">prerequisites first · dates at {plan.pace.hours_per_week} h/week</span>}
    >
      <ol className="relative">
        {plan.path.map((s, i) => {
          const colour = areaColor(Math.max(0, areaIndex(s.area)));
          const practise = `/mock?focus=${encodeURIComponent(s.concept_id)}&label=${encodeURIComponent(s.name)}&mode=practice&minutes=15`;
          return (
            <li key={s.concept_id} className="grid grid-cols-[6.5rem_2rem_minmax(0,1fr)] gap-x-3">
              <div className="pt-1 text-right">
                <div className="text-xs font-medium tabular-nums text-ink">{range(s.starts, s.ends)}</div>
                <div className="text-[11px] tabular-nums text-ink-faint">~{s.hours} h</div>
              </div>
              <div className="flex flex-col items-center">
                <span
                  className="grid h-7 w-7 shrink-0 place-items-center rounded-full text-[11px] font-semibold text-white"
                  style={{ background: colour }}
                >
                  {i + 1}
                </span>
                {i < plan.path.length - 1 && <span className="w-px flex-1 bg-line" />}
              </div>
              <div className="pb-5">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium text-ink">{s.name}</span>
                  {i === 0 && <span className="rounded-full bg-brand px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-white">Now</span>}
                  {i === 1 && <span className="rounded-full border border-brand-line px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-brand">Next</span>}
                  <span className="text-xs text-ink-faint">{s.area_name}</span>
                </div>
                {s.after.length > 0 && (
                  <p className="mt-0.5 text-xs text-ink-soft">
                    <span className="text-ink-faint">After </span>
                    {s.after.join(", ")} — it builds on {s.after.length === 1 ? "it" : "them"}
                  </p>
                )}
                {s.why && <p className="mt-0.5 text-xs text-ink-faint">{s.why}</p>}
                {i < 3 && (
                  <Link to={practise} className="mt-1.5 inline-flex items-center gap-1 text-xs font-medium text-brand">
                    Practise it <Icon name="arrowRight" size={12} />
                  </Link>
                )}
              </div>
            </li>
          );
        })}
      </ol>
      {plan.path_total > plan.path.length && (
        <button type="button" onClick={onAll} className="mt-1 text-xs font-medium text-brand">
          {plan.path_total - plan.path.length} more after these — see every competency →
        </button>
      )}
    </Panel>
  );
}

/* ── topics: weak, average, strong ───────────────────────────────────────── */

export function TopicsView({ plan, areaIndex }: { plan: Plan; areaIndex: (area: string) => number }) {
  const [only, setOnly] = useState<Strength | "all">("all");
  const totals = useMemo(() => {
    const out: Record<Strength, number> = { weak: 0, average: 0, strong: 0, unassessed: 0 };
    for (const a of plan.topics) for (const k of Object.keys(out) as Strength[]) out[k] += a.counts[k] ?? 0;
    return out;
  }, [plan.topics]);
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-1.5">
        <Chip active={only === "all"} onClick={() => setOnly("all")}>All</Chip>
        {(["weak", "average", "strong", "unassessed"] as const).map((k) => (
          <Chip key={k} active={only === k} onClick={() => setOnly(k)}>
            {STRENGTH[k].label} <span className="ml-1 tabular-nums text-ink-faint">{totals[k]}</span>
          </Chip>
        ))}
        <span className="ml-auto text-xs text-ink-faint">
          From marked answers in interviews and assessments{plan.courses_read ? " · courses from your curriculum" : ""}
        </span>
      </div>
      <div className="grid gap-4 xl:grid-cols-2">
        {plan.topics.map((area) => (
          <AreaCard key={area.area} area={area} only={only} colour={areaColor(Math.max(0, areaIndex(area.area)))} />
        ))}
      </div>
    </div>
  );
}

function AreaCard({ area, only, colour }: { area: TopicArea; only: Strength | "all"; colour: string }) {
  const topics = area.topics.filter((t) => only === "all" || t.strength === only);
  const total = area.topics.length || 1;
  if (!topics.length) return null;
  return (
    <section className="rounded-2xl border border-line bg-surface">
      <header className="border-b border-line px-5 py-3">
        <div className="flex items-center gap-2">
          <span className="h-2.5 w-2.5 rounded-sm" style={{ background: colour }} />
          <h3 className="flex-1 text-sm font-semibold text-ink">{area.name}</h3>
          {area.weight > 0 && <span className="text-xs text-ink-faint">{Math.round(area.weight * 100)}% of the interview</span>}
        </div>
        <div className="mt-2 flex h-1.5 overflow-hidden rounded-full bg-surface-sunken">
          {(["strong", "average", "weak"] as const).map((k) => (
            <span key={k} style={{ width: `${(100 * (area.counts[k] ?? 0)) / total}%`, background: STRENGTH[k].dot }} />
          ))}
        </div>
        <div className="mt-1.5 flex gap-3 text-[11px] tabular-nums text-ink-faint">
          <span>{area.counts.strong} strong</span>
          <span>{area.counts.average} average</span>
          <span>{area.counts.weak} weak</span>
          <span>{area.counts.unassessed} not yet assessed</span>
        </div>
      </header>
      <ul className="divide-y divide-line">
        {topics.map((t) => (
          <li key={t.concept_id} className="px-5 py-2.5">
            <div className="flex items-center gap-2">
              <span className="min-w-0 flex-1 truncate text-sm font-medium text-ink">{t.name}</span>
              <StrengthPill strength={t.strength} />
            </div>
            <p className="mt-0.5 text-xs text-ink-soft">{t.basis}</p>
            {t.courses.length > 0 && (
              <p className="mt-1 flex flex-wrap gap-1">
                {t.courses.map((c) => (
                  <span key={c} className="inline-flex items-center gap-1 rounded-md bg-surface-sunken px-1.5 py-0.5 text-[11px] text-ink-soft">
                    <Icon name="document" size={11} /> {c}
                  </span>
                ))}
              </p>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

/* ── problem solving: patterns by difficulty ─────────────────────────────── */

const DIFF: Record<Difficulty, { label: string; on: string }> = {
  easy: { label: "Easy", on: "var(--color-confirmed)" },
  medium: { label: "Medium", on: "var(--color-reported)" },
  hard: { label: "Hard", on: "var(--color-contested)" },
};

export function ProblemsView({ goalId, plan }: { goalId: string; plan: Plan }) {
  const ps = plan.problem_solving;
  if (!ps.patterns.length) return <Empty>This goal asks for no algorithm patterns.</Empty>;
  return (
    <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_300px]">
      <div className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-3">
          {(["easy", "medium", "hard"] as const).map((k) => (
            <div key={k} className="rounded-xl border border-line bg-surface px-4 py-3">
              <div className="flex items-center gap-1.5 text-xs text-ink-faint">
                <span className="h-2 w-2 rounded-full" style={{ background: DIFF[k].on }} /> {DIFF[k].label} done
              </div>
              <div className="mt-1 text-lg font-semibold tabular-nums text-ink">
                {ps.reached[k]} <span className="text-sm font-normal text-ink-faint">of {ps.patterns.length} patterns</span>
              </div>
              <div className="text-[11px] text-ink-faint">{ps.needs[k]} solved at {DIFF[k].label} counts it</div>
            </div>
          ))}
        </div>
        {ps.starting_out && ps.reached.easy < ps.patterns.length ? (
          // "Just getting started" at the welcome (2026-12-22): nothing to link yet, so the ladder starts wide.
          <div className="flex flex-wrap items-center gap-3 rounded-xl border border-brand-line bg-brand-soft px-4 py-3 text-sm text-ink">
            <Icon name="compass" size={15} className="text-brand" />
            <span className="flex-1">
              You're just getting started, so Easy problems in every pattern come first. Tick them off below or log what you
              solve; Medium opens once every pattern has its Easy ones.
            </span>
          </div>
        ) : !ps.linked && (
          <div className="flex flex-wrap items-center gap-3 rounded-xl border border-reported-line bg-reported-soft px-4 py-3 text-sm text-reported">
            <Icon name="link" size={15} />
            <span className="flex-1">
              Link LeetCode or Codeforces in GitHub projects and your solved problems fill this in — Codeforces by difficulty, topic
              by topic. Or log what you solve here.
            </span>
            <Link to="/github" className="font-semibold">Link a profile →</Link>
          </div>
        )}
        <Panel title="Patterns, in the order they build on each other" action={ps.focus ? <span className="text-xs text-ink-faint">focus: <span className="font-medium text-ink">{ps.focus}</span></span> : undefined}>
          <ul className="divide-y divide-line">
            {ps.patterns.map((p) => (
              <PatternRow key={p.concept_id} goalId={goalId} pattern={p} needs={ps.needs} focus={p.name === ps.focus} />
            ))}
          </ul>
        </Panel>
      </div>
      <aside className="space-y-4 xl:sticky xl:top-32 xl:self-start">
        <Panel title="How a level is counted">
          <ul className="space-y-1.5 text-xs text-ink-soft">
            <li>A difficulty is done for a pattern at {ps.needs.easy} Easy, {ps.needs.medium} Medium or {ps.needs.hard} Hard problems solved.</li>
            <li>Codeforces gives each topic by difficulty (from the problem's rating). LeetCode gives a topic's total only: it is shown, never guessed into a level.</li>
            <li>Your log is yours: it moves this ladder, never your readiness. Readiness moves with what an interview shows.</li>
          </ul>
        </Panel>
        <PracticeLog goalId={goalId} entries={plan.practice_log} ticked={ps.ticked} />
      </aside>
    </div>
  );
}

function PatternRow({ goalId, pattern: p, needs, focus }: { goalId: string; pattern: Pattern; needs: Record<Difficulty, number>; focus: boolean }) {
  const log = useLogPractice(goalId);
  const tick = useTickProblem(goalId);
  const [open, setOpen] = useState(false);
  const [difficulty, setDifficulty] = useState<Difficulty>(p.done.easy ? (p.done.medium ? "hard" : "medium") : "easy");
  const [count, setCount] = useState(1);
  return (
    <li className={`py-3 ${focus ? "-mx-5 border-l-2 border-brand bg-brand-soft/30 px-5" : ""}`}>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <div className="min-w-[11rem] flex-1">
          <div className="flex items-center gap-2">
            <span className="font-medium text-ink">{p.name}</span>
            {p.level !== "none" && (
              <span className="rounded-full border border-line px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-ink-soft">
                {DIFF[p.level].label} done
              </span>
            )}
          </div>
          {p.after.length > 0 && <div className="text-[11px] text-ink-faint">after {p.after.join(", ")}</div>}
        </div>
        <div className="flex items-center gap-1.5">
          {(["easy", "medium", "hard"] as const).map((k) => {
            const n = p.solved[k];
            const pct = Math.min(1, n / needs[k]);
            return (
              <div key={k} className="w-[4.75rem]" title={`${DIFF[k].label}: ${n} of ${needs[k]}`}>
                <div className="flex justify-between text-[10px] text-ink-faint">
                  <span>{DIFF[k].label}</span>
                  <span className="tabular-nums">{p.done[k] ? "✓" : `${n}/${needs[k]}`}</span>
                </div>
                <div className="mt-0.5 h-1.5 overflow-hidden rounded-full bg-surface-sunken">
                  <div className="h-full rounded-full" style={{ width: `${pct * 100}%`, background: DIFF[k].on }} />
                </div>
              </div>
            );
          })}
        </div>
        {/* A fixed slot, so the difficulty bars line up whatever the label. */}
        <div className="flex w-[8.5rem] justify-end">
          <StrengthPill strength={p.interview} />
        </div>
      </div>
      <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
        <span className="font-medium text-ink">{p.next_step}</span>
        {p.unrated > 0 && <span className="text-ink-faint">+{p.unrated} on LeetCode, difficulty not given per topic</span>}
        {p.sources.length > 0 && <span className="text-ink-faint">{p.sources.join(" · ")}</span>}
        <button type="button" onClick={() => setOpen((o) => !o)} className="ml-auto text-brand">
          {open ? "Close" : "Log solved"}
        </button>
      </div>
      {p.next_problems.length > 0 && (
        <ul className="mt-2 space-y-1 text-xs">
          {p.next_problems.map((q) => (
            <li key={q.id} className="flex items-center gap-2">
              <span className="h-1.5 w-1.5 rounded-full" style={{ background: DIFF[q.difficulty].on }} />
              <a href={q.url} target="_blank" rel="noreferrer" className="font-medium text-brand hover:underline">
                {q.title} ↗
              </a>
              <span className="text-ink-faint">{DIFF[q.difficulty].label}</span>
              <button
                type="button"
                disabled={tick.isPending}
                onClick={() => tick.mutate(q.id)}
                className="ml-auto text-ink-soft hover:text-ink"
              >
                Done
              </button>
            </li>
          ))}
        </ul>
      )}
      {open && (
        <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
          <span className="text-ink-faint">I solved</span>
          <input
            type="number"
            min={1}
            max={50}
            value={count}
            onChange={(e) => setCount(Math.max(1, Math.min(50, Number(e.target.value) || 1)))}
            className="w-14 rounded-md border border-line bg-surface px-2 py-1 tabular-nums text-ink"
            aria-label="How many"
          />
          {(["easy", "medium", "hard"] as const).map((k) => (
            <Chip key={k} active={difficulty === k} onClick={() => setDifficulty(k)}>
              {DIFF[k].label}
            </Chip>
          ))}
          <span className="text-ink-faint">{p.name} problem{count === 1 ? "" : "s"}</span>
          <PrimaryButton
            disabled={log.isPending}
            onClick={() => log.mutate({ concept_id: p.concept_id, difficulty, count }, { onSuccess: () => setOpen(false) })}
            className="px-3 py-1 text-xs"
          >
            {log.isPending ? "Saving…" : "Log it"}
          </PrimaryButton>
        </div>
      )}
    </li>
  );
}

function PracticeLog({ goalId, entries, ticked }: { goalId: string; entries: PracticeEntry[]; ticked: ProblemRef[] }) {
  const remove = useRemovePractice(goalId);
  const untick = useUntickProblem(goalId);
  return (
    <Panel title="Your log">
      {entries.length === 0 ? (
        <p className="text-xs text-ink-soft">Nothing logged yet. “Log solved” on a pattern adds it here.</p>
      ) : (
        <ul className="space-y-1.5 text-xs">
          {entries.slice(0, 12).map((e) => (
            <li key={e.id} className="flex items-center gap-2">
              <span className="h-1.5 w-1.5 rounded-full" style={{ background: DIFF[e.difficulty].on }} />
              <span className="flex-1 truncate text-ink">
                {e.count} {DIFF[e.difficulty].label} · {e.name}
              </span>
              <span className="text-ink-faint">{when(e.logged_at)}</span>
              <button type="button" onClick={() => remove.mutate(e.id)} className="text-ink-faint hover:text-contested" aria-label="Remove">
                <Icon name="close" size={12} />
              </button>
            </li>
          ))}
        </ul>
      )}
      {ticked.length > 0 && (
        <div className="mt-3 border-t border-line pt-3">
          <div className="text-xs font-medium text-ink-faint">Problems you ticked</div>
          <ul className="mt-1.5 space-y-1.5 text-xs">
            {ticked.map((q) => (
              <li key={q.id} className="flex items-center gap-2">
                <span className="h-1.5 w-1.5 rounded-full" style={{ background: DIFF[q.difficulty].on }} />
                <a href={q.url} target="_blank" rel="noreferrer" className="flex-1 truncate text-ink hover:underline">
                  {q.title} ↗
                </a>
                <button type="button" onClick={() => untick.mutate(q.id)} className="text-ink-faint hover:text-contested">
                  Undo
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Panel>
  );
}

/* ── projects: the GitHub analyser against the goal ──────────────────────── */

/** What a missing technology needs, in the student's words. */
const LEARN_STATUS: Record<string, string> = {
  not_started: "not started",
  in_progress: "in progress",
  studied: "studied, not yet checked",
  gap: "a gap",
  claimed: "on your resume, not checked",
  demonstrated: "demonstrated",
};

export function ProjectsView({ plan }: { plan: Plan }) {
  const pr = plan.projects;
  return (
    <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_320px]">
      <div className="space-y-4">
        {pr.state !== "ok" && (
          <div className="flex flex-wrap items-center gap-3 rounded-xl border border-reported-line bg-reported-soft px-4 py-3 text-sm text-reported">
            <Icon name="gitBranch" size={15} />
            <span className="flex-1">
              {pr.state === "unavailable"
                ? "The GitHub analyser can't be reached, so no repository is counted yet."
                : pr.state === "unresolved"
                ? "Your repositories are analysed, but the skill graph can't be reached to tell which technologies they show. Nothing is counted against you."
                : `No repository analysed yet. Analyse your projects and this shows which of the ${plan.role} stack they already use.`}
            </span>
            <Link to="/github" className="font-semibold">GitHub projects →</Link>
          </div>
        )}
        {pr.state === "ok" && (
          <Panel title="What to learn">
            <p className="text-sm text-ink">
              Your analysed repositories show {pr.summary.shown} of {pr.summary.total} technologies this {plan.role} goal needs.
              {pr.summary.missing.length > 0 && (
                <span className="text-ink-soft">
                  {" "}Not shown yet: {pr.summary.missing.join(", ")}. About {pr.summary.hours} h of learning.
                </span>
              )}
            </p>
            {pr.missing.length > 0 && (
              <ul className="mt-3 divide-y divide-line text-sm">
                {pr.missing.map((t) => (
                  <li key={t.concept_id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2">
                    <span className="min-w-0 flex-1 font-medium text-ink">{t.name}</span>
                    <span className="text-xs text-ink-soft">{LEARN_STATUS[t.status] ?? "not started"}</span>
                    <span className="text-xs tabular-nums text-ink-faint">about {t.hours} h</span>
                    {/* The same page: a link back to it did nothing, a section link scrolls. */}
                    <a href="#competencies" className="text-xs font-semibold">
                      In the roadmap →
                    </a>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        )}
      </div>
      <aside className="space-y-4">
        <Panel title={`The ${plan.role} stack`}>
          <div className="space-y-3 text-sm">
            <div>
              <div className="text-xs font-medium text-ink-faint">In your repositories</div>
              {pr.shown.length === 0 ? (
                <p className="mt-1 text-xs text-ink-soft">None yet.</p>
              ) : (
                <ul className="mt-1 space-y-1">
                  {pr.shown.map((t) => (
                    <li key={t.concept_id} className="flex items-start gap-2">
                      <Icon name="checkCircle" size={14} className="mt-0.5 text-confirmed" />
                      <span className="text-ink">
                        {t.name}
                        <span className="block text-[11px] text-ink-faint">{t.repos.join(", ")}</span>
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
            {pr.missing.length > 0 && (
              <div>
                <div className="text-xs font-medium text-ink-faint">Not shown in your analysed repositories</div>
                <ul className="mt-1 space-y-1">
                  {pr.missing.map((t) => (
                    <li key={t.concept_id} className="flex items-start gap-2">
                      <span className="mt-1.5 h-2 w-2 rounded-full border border-line-strong" />
                      <span className="text-ink-soft">
                        {t.name}
                        {t.on_resume && <span className="block text-[11px] text-reported">on your resume — show it in a repository</span>}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        </Panel>
      </aside>
    </div>
  );
}

/* ── timetable ───────────────────────────────────────────────────────────── */

const KIND: Record<SessionKind, { label: string; hue: number }> = {
  learn: { label: "Learn", hue: 160 },
  practise: { label: "Practise", hue: 250 },
  interview: { label: "Goal interview", hue: 310 },
  review: { label: "Review", hue: 200 },
};
const kindColour = (k: SessionKind, alpha = 1) => `oklch(0.62 0.13 ${(KIND[k] ?? KIND.learn).hue} / ${alpha})`;
const DAY_LETTERS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export function TimetableView({ goalId, plan }: { goalId: string; plan: Plan }) {
  const tt = plan.timetable;
  const save = useSaveSchedule(goalId);
  const [days, setDays] = useState<number[]>(tt.days);
  const [start, setStart] = useState(tt.start);
  const [minutes, setMinutes] = useState(tt.session_minutes);
  const [downloading, setDownloading] = useState(false);
  useEffect(() => {
    setDays(tt.days);
    setStart(tt.start);
    setMinutes(tt.session_minutes);
  }, [tt.days, tt.start, tt.session_minutes]);
  const dirty = days.join() !== tt.days.join() || start !== tt.start || minutes !== tt.session_minutes;
  const weeks = useMemo(() => {
    const out: { label: string; days: Plan["timetable"]["plan"] }[] = [];
    for (const d of tt.plan) {
      const monday = new Date(d.day);
      monday.setDate(monday.getDate() - ((monday.getDay() + 6) % 7));
      const label = out.length === 0 || out[out.length - 1]!.label !== monday.toDateString() ? monday.toDateString() : null;
      if (label) out.push({ label, days: [] });
      out[out.length - 1]!.days.push(d);
    }
    return out;
  }, [tt.plan]);

  return (
    <div className="space-y-4">
      <Panel
        title="When you study"
        action={
          <GhostButton
            disabled={downloading}
            onClick={async () => {
              setDownloading(true);
              try {
                await downloadTimetable(goalId);
              } finally {
                setDownloading(false);
              }
            }}
          >
            <Icon name="calendar" size={14} /> {downloading ? "Preparing…" : "Add to calendar"}
          </GhostButton>
        }
      >
        <div className="flex flex-wrap items-end gap-x-6 gap-y-3">
          <div>
            <div className="mb-1 text-xs text-ink-faint">Days</div>
            <div className="flex gap-1">
              {DAY_LETTERS.map((d, i) => (
                <button
                  key={d}
                  type="button"
                  onClick={() => setDays((ds) => (ds.includes(i) ? (ds.length > 1 ? ds.filter((x) => x !== i) : ds) : [...ds, i].sort()))}
                  className={`h-8 w-11 rounded-lg border text-xs font-medium ${days.includes(i) ? "border-brand bg-brand-soft text-brand" : "border-line text-ink-soft hover:border-line-strong"}`}
                  aria-pressed={days.includes(i)}
                >
                  {d}
                </button>
              ))}
            </div>
          </div>
          <label className="text-xs text-ink-faint">
            <div className="mb-1">Start at</div>
            <input type="time" value={start} onChange={(e) => setStart(e.target.value)} className="h-8 rounded-lg border border-line bg-surface px-2 text-sm text-ink" />
          </label>
          <div>
            <div className="mb-1 text-xs text-ink-faint">Session</div>
            <div className="flex gap-1">
              {[45, 60, 90].map((m) => (
                <Chip key={m} active={minutes === m} onClick={() => setMinutes(m)}>
                  {m} min
                </Chip>
              ))}
            </div>
          </div>
          <PrimaryButton disabled={!dirty || save.isPending} onClick={() => save.mutate({ days, start, session_minutes: minutes })}>
            {save.isPending ? "Saving…" : "Save and re-plan"}
          </PrimaryButton>
        </div>
        <p className="mt-3 text-xs text-ink-soft">
          {tt.sessions_per_week} sessions a week from your {tt.hours_per_week} hours: learning in prerequisite order, problems for your
          weakest pattern, one project session and one review, and a goal interview at the end of the week — mixed rather than in
          blocks, which is what makes it stick.
        </p>
        <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-soft">
          {(Object.keys(KIND) as SessionKind[]).filter((k) => tt.mix[k]).map((k) => (
            <span key={k} className="inline-flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-sm" style={{ background: kindColour(k) }} /> {KIND[k].label}{" "}
              <span className="tabular-nums text-ink">{tt.mix[k]}</span>
            </span>
          ))}
        </div>
      </Panel>

      {tt.plan.length === 0 ? (
        <Empty>No sessions in the next two weeks on these days.</Empty>
      ) : (
        weeks.map((w, wi) => (
          <section key={w.label}>
            <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-ink-faint">
              {wi === 0 ? "This week" : wi === 1 ? "Next week" : `Week of ${when(w.days[0]!.day)}`}
            </h3>
            <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
              {w.days.map((d) => (
                <article key={d.day} className="rounded-xl border border-line bg-surface p-3">
                  <div className="mb-2 flex items-baseline justify-between">
                    <span className="text-sm font-semibold text-ink">{d.weekday}</span>
                    <span className="text-xs text-ink-faint">{when(d.day)}</span>
                  </div>
                  <ul className="space-y-2">
                    {d.sessions.map((s, i) => (
                      <SessionCard key={i} s={s} />
                    ))}
                  </ul>
                </article>
              ))}
            </div>
          </section>
        ))
      )}
    </div>
  );
}

function SessionCard({ s }: { s: StudySession }) {
  const body = (
    <div className="rounded-lg border-l-[3px] px-2.5 py-1.5" style={{ borderColor: kindColour(s.kind), background: kindColour(s.kind, 0.08) }}>
      <div className="flex items-center justify-between text-[11px] tabular-nums text-ink-faint">
        <span>
          {s.start}–{s.end}
        </span>
        <span>{(KIND[s.kind] ?? KIND.learn).label}</span>
      </div>
      <div className="text-sm font-medium text-ink">{s.title}</div>
      {s.detail && <div className="text-[11px] leading-snug text-ink-soft">{s.detail}</div>}
    </div>
  );
  return <li>{s.link ? <Link to={s.link} className="block hover:brightness-95">{body}</Link> : body}</li>;
}
