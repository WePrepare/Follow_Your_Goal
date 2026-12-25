/**
 * Goal interviews: fixed, versioned configurations. The same configuration
 * asks the same split every time, so two attempts on it can be compared; an
 * edit makes a new version and the old attempts stay on the old one.
 *
 * "Start" asks M06 for a session planned from the configuration's blueprint,
 * then records the attempt here, then opens M06's plan screen.
 */
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { ErrorNote, Icon, SkeletonRows } from "@ai/core";

import { useBlueprint, useCreateConfig, useDashboard, useEditConfig, useInterviews, useStartInterview } from "../../lib/api";
import type { Config, Interviews } from "../../lib/types";
import { TrendChart } from "./OverviewTab";
import { GhostButton, MixBar, Panel, PrimaryButton, areaColor, when } from "../ui";

const TO_M06: Record<string, string> = { easier: "practice", standard: "mock", harder: "final_boss" };
const DIFFICULTY: Record<string, string> = { easier: "Easier (hints on)", standard: "Standard", harder: "Harder" };
/** How the mock-interview page names its modes, so the two pages agree. */
const MODE_WORDS: Record<string, string> = {
  practice: "a practice interview, with hints",
  mock: "a mock interview, at the real round's pace",
  final_boss: "a final boss interview: harder follow-ups, no hints",
};

function attemptWords(status: string, held: number, asked: number, endedEarly: boolean): string {
  if (status === "abandoned") return "Left before any answer: nothing counted";
  if (status !== "scored") return "Not finished yet";
  if (asked === 0) return "Finished, but no answer was judged";
  const early = endedEarly ? " (ended early)" : "";
  return `${Math.round((100 * held) / asked)}% held across ${asked} question${asked === 1 ? "" : "s"}${early}`;
}

export function InterviewsTab({ goalId, start }: { goalId: string; start: string | null }) {
  const interviews = useInterviews(goalId);
  const [creating, setCreating] = useState(false);
  if (interviews.isLoading) return <SkeletonRows label="Loading interviews" rows={5} />;
  if (interviews.error) return <ErrorNote message={(interviews.error as Error).message} onRetry={() => interviews.refetch()} />;
  const data = interviews.data!;
  const configs = [...data.configs].sort((a, b) => Number(b.is_default) - Number(a.is_default));
  return (
    <div className="space-y-6">
      <div className="grid gap-5 lg:grid-cols-2">
        {configs.map((c) => (
          <ConfigCard key={c.series} goalId={goalId} config={c} data={data} autoStart={start === "default" && c.is_default} />
        ))}
        {creating ? (
          <NewConfig goalId={goalId} data={data} onDone={() => setCreating(false)} />
        ) : (
          <button
            type="button"
            onClick={() => setCreating(true)}
            className="flex min-h-48 flex-col items-center justify-center gap-2 rounded-2xl border border-dashed border-line-strong text-sm text-ink-soft transition hover:border-brand hover:text-brand"
          >
            <Icon name="plus" size={20} />
            New interview configuration
            <span className="max-w-xs text-center text-xs text-ink-faint">One area in depth, only your technologies, your weakest topics, or a full assessment.</span>
          </button>
        )}
      </div>
      {data.trends.some((t) => t.points.length > 0) && (
        <Panel title="Scores across attempts">
          <TrendChart trends={data.trends} />
        </Panel>
      )}
    </div>
  );
}

function ConfigCard({ goalId, config: c, data, autoStart }: { goalId: string; config: Interviews["configs"][number]; data: Interviews; autoStart: boolean }) {
  const [plan, setPlan] = useState(false);
  const [editing, setEditing] = useState(false);
  const [minutes, setMinutes] = useState(c.minutes);
  const startIt = useStartInterview(goalId);
  const navigate = useNavigate();
  const blueprint = useBlueprint(goalId, plan ? c.id : null);
  const begin = () =>
    startIt.mutate(
      { configId: c.id, mode: TO_M06[c.difficulty] ?? "mock", minutes },
      { onSuccess: (s) => navigate(`/mock/${s.id}/plan`) },
    );
  useEffect(() => {
    if (autoStart) setPlan(true);
  }, [autoStart]);

  if (editing) return <EditConfig goalId={goalId} config={c} data={data} onDone={() => setEditing(false)} />;
  return (
    <section className={`flex flex-col rounded-2xl border bg-surface p-5 ${autoStart ? "border-brand shadow-glow" : "border-line"}`}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <h3 className="truncate font-semibold text-ink">{c.name}</h3>
            <span className="rounded-full bg-surface-sunken px-2 py-0.5 text-[10px] font-medium text-ink-soft" title={`created ${when(c.created_at)}`}>v{c.version}</span>
            {c.is_default && <span className="rounded-full bg-brand-soft px-2 py-0.5 text-[10px] font-medium text-brand">the goal's own</span>}
          </div>
          <p className="mt-0.5 text-xs text-ink-soft">{data.modes[c.mode] ?? c.mode} · {DIFFICULTY[c.difficulty] ?? c.difficulty}</p>
        </div>
        <button type="button" onClick={() => setEditing(true)} className="shrink-0 text-xs font-medium text-ink-faint hover:text-ink">Edit</button>
      </div>

      <div className="mt-4">
        <MixBar mix={Object.fromEntries(c.mix_named.map((m) => [m.area, m.share]))} names={Object.fromEntries(c.mix_named.map((m) => [m.area, m.name]))} order={c.mix_named.map((m) => m.area)} />
      </div>
      {c.note && <p className="mt-3 text-xs text-ink-faint">{c.note}</p>}

      {plan && (
        <div className="mt-4 rounded-xl bg-surface-sunken p-3">
          {blueprint.isLoading ? (
            <SkeletonRows label="Working out the questions" rows={3} />
          ) : blueprint.data ? (
            <>
              <div className="mb-2 text-xs text-ink-soft">
                About <span className="font-semibold text-ink">{blueprint.data.questions}</span> questions in {blueprint.data.minutes} minutes, as {MODE_WORDS[blueprint.data.m06_mode] ?? "a mock interview"}.
              </div>
              <ul className="space-y-1.5">
                {blueprint.data.segments.map((s, i) => (
                  <li key={s.area + i} className="flex items-center gap-2 text-xs">
                    <span className="h-2 w-2 shrink-0 rounded-sm" style={{ background: areaColor(i) }} />
                    <span className="flex-1 truncate text-ink" title={s.rationale}>{s.title}</span>
                    <span className="tabular-nums text-ink-soft">{s.question_budget} q</span>
                  </li>
                ))}
              </ul>
              {blueprint.data.note && <p className="mt-2 text-xs text-reported">{blueprint.data.note}</p>}
            </>
          ) : null}
        </div>
      )}

      <div className="mt-auto flex flex-wrap items-center gap-2 pt-5">
        <select value={minutes} onChange={(e) => setMinutes(Number(e.target.value))} className="rounded-lg border border-line bg-surface px-2 py-2 text-sm text-ink">
          {/* The same lengths as its settings: one saved at 90 minutes showed as 15 here. */}
          {[15, 20, 30, 45, 60, 90].map((m) => <option key={m} value={m}>{m} min</option>)}
        </select>
        <PrimaryButton onClick={begin} disabled={startIt.isPending}>
          <Icon name="mic" size={15} /> {startIt.isPending ? "Planning…" : "Start"}
        </PrimaryButton>
        <GhostButton onClick={() => setPlan((p) => !p)}>{plan ? "Hide plan" : "See the plan"}</GhostButton>
      </div>
      {startIt.error && <p className="mt-2 text-sm text-contested">{(startIt.error as Error).message}</p>}

      {(c.attempts.length > 0 || c.versions.length > 1) && (
        <details className="mt-4 border-t border-line pt-3 text-xs">
          <summary className="cursor-pointer text-ink-soft">{c.attempts.length} attempt{c.attempts.length === 1 ? "" : "s"} · {c.versions.length} version{c.versions.length === 1 ? "" : "s"}</summary>
          <ul className="mt-2 space-y-1.5">
            {c.attempts.map((a) => {
              const areas = Object.entries(a.result.areas ?? {});
              const asked = areas.reduce((n, [, r]) => n + r.asked, 0);
              const held = areas.reduce((n, [, r]) => n + r.held + 0.5 * r.partly, 0);
              return (
                <li key={a.id} className="flex items-center gap-2">
                  <span className="text-ink-faint">v{a.version}</span>
                  <span className="text-ink">{when(a.started_at)}</span>
                  <span className="flex-1 text-ink-soft">{attemptWords(a.status, held, asked, Boolean(a.result.ended_early))}</span>
                  <Link to={`/mock/${a.session_id}/report`} className="text-brand">report</Link>
                </li>
              );
            })}
            {c.versions.length > 1 &&
              c.versions.map((v) => (
                <li key={v.id} className="text-ink-faint">
                  v{v.version} · {when(v.created_at)} · {v.note}
                </li>
              ))}
          </ul>
        </details>
      )}
    </section>
  );
}

function MixEditor({ mix, setMix, names }: { mix: Record<string, number>; setMix: (m: Record<string, number>) => void; names: Record<string, string> }) {
  const total = Object.values(mix).reduce((a, b) => a + b, 0);
  return (
    <div className="space-y-2">
      {Object.entries(mix).map(([area, share], i) => (
        <label key={area} className="grid grid-cols-[120px_minmax(0,1fr)_40px] items-center gap-2 text-xs">
          <span className="flex items-center gap-1.5 truncate text-ink"><span className="h-2 w-2 shrink-0 rounded-sm" style={{ background: areaColor(i) }} />{names[area] ?? area}</span>
          <input type="range" min={0} max={100} value={share} onChange={(e) => setMix({ ...mix, [area]: Number(e.target.value) })} className="accent-[var(--color-brand)]" />
          <span className="text-right tabular-nums text-ink-soft">{share}</span>
        </label>
      ))}
      <p className={`text-xs ${total === 100 ? "text-ink-faint" : "text-reported"}`}>Total {total}% {total !== 100 && "— shares are scaled to 100 when saved"}</p>
    </div>
  );
}

function normalise(mix: Record<string, number>): Record<string, number> {
  const total = Object.values(mix).reduce((a, b) => a + b, 0) || 1;
  const out = Object.fromEntries(Object.entries(mix).filter(([, v]) => v > 0).map(([k, v]) => [k, Math.round((100 * v) / total)]));
  const drift = 100 - Object.values(out).reduce((a, b) => a + b, 0);
  const top = Object.keys(out).sort((a, b) => out[b]! - out[a]!)[0];
  if (top) out[top] = out[top]! + drift;
  return out;
}

function EditConfig({ goalId, config: c, data, onDone }: { goalId: string; config: Config; data: Interviews; onDone: () => void }) {
  const edit = useEditConfig(goalId);
  const [name, setName] = useState(c.name);
  const [mix, setMix] = useState<Record<string, number>>(c.mix);
  const [difficulty, setDifficulty] = useState(c.difficulty);
  const [minutes, setMinutes] = useState(c.minutes);
  return (
    <section className="rounded-2xl border border-brand bg-surface p-5">
      <h3 className="text-sm font-semibold text-ink">Edit — saves as v{c.version + 1}</h3>
      <p className="mt-0.5 text-xs text-ink-faint">Attempts on v{c.version} stay on v{c.version}, so the trend compares like with like.</p>
      <div className="mt-4 space-y-4">
        <input value={name} onChange={(e) => setName(e.target.value)} className="w-full rounded-lg border border-line bg-surface px-3 py-2 text-sm text-ink" />
        {c.mode !== "domain" && c.mode !== "technology" && c.mode !== "weakness" && <MixEditor mix={mix} setMix={setMix} names={data.areas} />}
        <Settings difficulty={difficulty} setDifficulty={setDifficulty} minutes={minutes} setMinutes={setMinutes} />
      </div>
      <div className="mt-5 flex gap-2">
        <PrimaryButton
          disabled={edit.isPending}
          onClick={() => edit.mutate({ series: c.series, body: { name, mode: c.mode, mix: normalise(mix), difficulty, minutes, focus: c.focus } }, { onSuccess: onDone })}
        >
          Save v{c.version + 1}
        </PrimaryButton>
        <GhostButton onClick={onDone}>Cancel</GhostButton>
      </div>
      {edit.error && <p className="mt-2 text-sm text-contested">{(edit.error as Error).message}</p>}
    </section>
  );
}

function Settings({ difficulty, setDifficulty, minutes, setMinutes }: { difficulty: string; setDifficulty: (d: string) => void; minutes: number; setMinutes: (m: number) => void }) {
  return (
    <div className="grid grid-cols-2 gap-3">
      <label className="text-xs text-ink-soft">
        Difficulty
        <select value={difficulty} onChange={(e) => setDifficulty(e.target.value)} className="mt-1 w-full rounded-lg border border-line bg-surface px-2 py-2 text-sm text-ink">
          {Object.entries(DIFFICULTY).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
      </label>
      <label className="text-xs text-ink-soft">
        Minutes
        <select value={minutes} onChange={(e) => setMinutes(Number(e.target.value))} className="mt-1 w-full rounded-lg border border-line bg-surface px-2 py-2 text-sm text-ink">
          {[15, 20, 30, 45, 60, 90].map((m) => <option key={m} value={m}>{m}</option>)}
        </select>
      </label>
    </div>
  );
}

function NewConfig({ goalId, data, onDone }: { goalId: string; data: Interviews; onDone: () => void }) {
  const create = useCreateConfig(goalId);
  const dash = useDashboard(goalId);
  const [mode, setMode] = useState("domain");
  const [area, setArea] = useState("");
  const [tech, setTech] = useState<string[]>([]);
  const [difficulty, setDifficulty] = useState("standard");
  const [minutes, setMinutes] = useState(30);
  const goalAreas = Object.entries(dash.data?.graph_summary.areas ?? {});
  const stack = dash.data?.goal.stack ?? {};
  const techOptions = Object.entries(stack).flatMap(([slot, v]) => (Array.isArray(v) ? v : [v]).map((o) => `${slot}:${o}`));
  const ready = mode !== "domain" || area;
  return (
    <section className="rounded-2xl border border-brand bg-surface p-5">
      <h3 className="text-sm font-semibold text-ink">New interview configuration</h3>
      <div className="mt-4 space-y-4">
        <div className="grid gap-2 sm:grid-cols-2">
          {Object.entries(data.modes)
            .filter(([m]) => m !== "role")
            .map(([m, blurb]) => (
              <button key={m} type="button" onClick={() => setMode(m)} className={`rounded-lg border p-2.5 text-left text-xs ${mode === m ? "border-brand bg-brand-soft/50" : "border-line hover:border-line-strong"}`}>
                <span className="block font-semibold capitalize text-ink">{m}</span>
                <span className="text-ink-soft">{blurb}</span>
              </button>
            ))}
        </div>
        {mode === "domain" && (
          <select value={area} onChange={(e) => setArea(e.target.value)} className="w-full rounded-lg border border-line bg-surface px-3 py-2 text-sm text-ink">
            <option value="">Pick an area…</option>
            {goalAreas.map(([id, a]) => <option key={id} value={id}>{a.name}</option>)}
          </select>
        )}
        {mode === "technology" && (
          <div className="flex flex-wrap gap-2">
            {techOptions.length === 0 && <p className="text-xs text-ink-soft">This goal has no stack chosen.</p>}
            {techOptions.map((t) => (
              <button
                key={t}
                type="button"
                onClick={() => setTech((s) => (s.includes(t) ? s.filter((x) => x !== t) : [...s, t]))}
                className={`rounded-full border px-3 py-1 text-xs ${tech.includes(t) ? "border-brand bg-brand-soft text-brand" : "border-line text-ink-soft"}`}
              >
                {t.split(":")[1]}
              </button>
            ))}
          </div>
        )}
        <Settings difficulty={difficulty} setDifficulty={setDifficulty} minutes={minutes} setMinutes={setMinutes} />
      </div>
      <div className="mt-5 flex gap-2">
        <PrimaryButton
          disabled={!ready || create.isPending || (mode === "technology" && tech.length === 0)}
          onClick={() =>
            create.mutate(
              { mode, difficulty, minutes, focus: mode === "domain" ? { area } : mode === "technology" ? { technologies: tech } : {} },
              { onSuccess: onDone },
            )
          }
        >
          Create
        </PrimaryButton>
        <GhostButton onClick={onDone}>Cancel</GhostButton>
      </div>
      {create.error && <p className="mt-2 text-sm text-contested">{(create.error as Error).message}</p>}
    </section>
  );
}
