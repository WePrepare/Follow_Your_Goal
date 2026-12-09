/**
 * /goals — every goal at a glance, what they share, and this week's plan.
 *
 * A student with no goal yet is asked one question, in their own words, and
 * shown the roles that fit; the catalogue is one click away for browsing.
 */
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { ErrorNote, Icon, PageHeader, SkeletonCards } from "@ai/core";

import { stackParam, useCatalogue, useFit, useOverview, useUnderstand } from "../lib/api";
import type { Overview } from "../lib/types";
import { RolePicker } from "./RolePicker";
import { Chip, GhostButton, Panel, PrimaryButton, Ring, STATUS, when } from "./ui";

const FEASIBILITY: Record<string, string> = {
  on_track: "On track",
  tight: "Tight",
  over: "Needs more time",
  open: "No deadline",
  done: "At target",
};

export function GoalsHome() {
  const overview = useOverview();
  if (overview.isLoading) return <div className="mx-auto max-w-6xl px-6 py-8"><SkeletonCards label="Loading your goals" cards={3} /></div>;
  if (overview.error) return <div className="mx-auto max-w-6xl px-6 py-8"><ErrorNote message={(overview.error as Error).message} onRetry={() => overview.refetch()} /></div>;
  const data = overview.data!;
  const active = data.goals.filter((g) => g.status === "active");
  return (
    <div className="mx-auto w-full max-w-6xl px-6 py-8">
      <PageHeader
        eyebrow="Follow your goal"
        title={active.length ? "Your goals" : "Where are you heading?"}
        subtitle={
          active.length
            ? "How close each goal is, what it shares with the others, and what to do next."
            : "Set a goal and every interview, roadmap and recommendation here starts working toward it."
        }
        actions={
          <Link to="/goals/explore" className="bg-brand-gradient inline-flex items-center gap-2 rounded-lg px-4 py-2 text-sm font-semibold text-white shadow-glow">
            <Icon name="plus" size={15} /> Add a goal
          </Link>
        }
        how={
          <>
            <p>Each goal is a career role from the placement cell's postings, broken into the competencies it needs, with the prerequisites they stand on.</p>
            <p>Readiness counts only what was shown in marked answers against your target. A resume claim counts a little until an interview checks it; a topic never assessed counts nothing — not zero skill, just no evidence yet.</p>
          </>
        }
      />
      {active.length === 0 ? <FirstGoal profileRole={data.profile_role} /> : <Goals data={data} />}
      <div className="mt-8 grid gap-6 lg:grid-cols-2">
        <JobFit hasGoals={active.length > 0} />
        {data.goals.some((g) => g.status !== "active") && <Archived data={data} />}
      </div>
    </div>
  );
}

function FirstGoal({ profileRole }: { profileRole?: string | null }) {
  const [text, setText] = useState(profileRole ? `I want to be a ${profileRole}` : "");
  const understand = useUnderstand();
  const catalogue = useCatalogue();
  const navigate = useNavigate();
  const examples = ["I want to be a backend developer working with Python", "Data analyst at a product company in 4 months", "Full stack with React, 10 hours a week"];
  return (
    // Not overflow-hidden: the role list opens below the box and must not be
    // clipped by the card. The grid layer carries the rounding instead.
    <div className="mt-8 rounded-3xl border border-line bg-surface">
      <div className="relative p-8 md:p-10">
        {/* The grid is a backdrop: the shell's bg-grid fades (and in dark
            mode hides) the element it is on, so it never holds content. */}
        <div aria-hidden className="bg-grid pointer-events-none absolute inset-0 rounded-3xl" />
        <div className="relative">
        <p className="text-sm font-medium text-brand">Tell me in a sentence</p>
        <h2 className="mt-2 max-w-2xl text-2xl font-semibold tracking-tight text-ink md:text-3xl">What do you want to become?</h2>
        {profileRole && (
          <p className="mt-2 text-sm text-ink-soft">
            You said <span className="font-medium text-ink">{profileRole}</span> when you joined. Add a stack, a deadline or your hours, or change it.
          </p>
        )}
        <form
          className="mt-6 flex max-w-2xl flex-col gap-3 sm:flex-row"
          onSubmit={(e) => {
            e.preventDefault();
            if (text.trim()) understand.mutate(text.trim());
          }}
        >
          <RolePicker
            catalogue={catalogue.data}
            value={text}
            onChange={setText}
            onPick={(roleId) => navigate(`/goals/new?role=${roleId}`)}
            onSubmit={() => text.trim() && understand.mutate(text.trim())}
            placeholder="Type a role, or press Browse to see them all"
          />
          <PrimaryButton type="submit" disabled={!text.trim() || understand.isPending}>
            {understand.isPending ? "Reading…" : "Find my role"}
          </PrimaryButton>
        </form>
        <div className="mt-3 flex flex-wrap gap-2">
          {examples.map((ex) => (
            <Chip key={ex} onClick={() => { setText(ex); understand.mutate(ex); }}>{ex}</Chip>
          ))}
        </div>
        {understand.error && <p className="mt-4 text-sm text-contested">{(understand.error as Error).message}</p>}
        {understand.data && (
          <div className="mt-6 grid max-w-3xl gap-3 sm:grid-cols-2">
            {understand.data.alternatives.map((alt, i) => (
              <button
                key={alt.role_id}
                type="button"
                onClick={() => {
                  const params = new URLSearchParams({ role: alt.role_id });
                  const stack = stackParam(understand.data!.stack);
                  if (i === 0 && stack) params.set("stack", stack);
                  if (understand.data!.deadline) params.set("deadline", understand.data!.deadline);
                  params.set("hours", String(understand.data!.hours_per_week));
                  navigate(`/goals/new?${params}`);
                }}
                className="group rounded-2xl border border-line bg-surface p-4 text-left transition hover:border-brand hover:shadow-glow"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-ink">{alt.name}</span>
                  {i === 0 && <span className="rounded-full bg-brand-soft px-2 py-0.5 text-[11px] font-medium text-brand">Best match</span>}
                </div>
                <p className="mt-1 text-xs text-ink-soft">{alt.why}</p>
                <span className="mt-3 inline-flex items-center gap-1 text-xs font-medium text-brand">Set this goal <Icon name="arrowRight" size={13} /></span>
              </button>
            ))}
          </div>
        )}
        <p className="mt-6 text-sm text-ink-soft">
          Or <Link to="/goals/explore" className="font-medium text-brand underline-offset-4 hover:underline">browse every role</Link> the placement portal has posted.
        </p>
        </div>
      </div>
    </div>
  );
}

/** "About 567 h of work left. 12 weeks to 1 Mar: about 47 h a week, against the 10 you planned." */
function paceLine(hoursLeft: number | undefined, deadline: string | null, perWeek: number): string {
  if (!hoursLeft) return "";
  const left = `About ${Math.round(hoursLeft)} h of work left.`;
  if (!deadline) return `${left} At ${perWeek} h a week, about ${Math.max(1, Math.ceil(hoursLeft / Math.max(perWeek, 1)))} weeks.`;
  // The backend's own sum (agents/roadmap.py): whole days to the deadline over 7, and hours left over
  // that, rounded up, so the card and the goal's page give the same number.
  const today = new Date(new Date().toDateString()).getTime();
  const days = Math.max(0, Math.floor((new Date(deadline).getTime() - today) / 86_400_000));
  const weeksLeft = days / 7;
  const need = Math.ceil(hoursLeft / Math.max(weeksLeft, 0.1));
  const weeks = Math.max(1, Math.round(weeksLeft));
  return `${left} ${weeks} week${weeks === 1 ? "" : "s"} to ${when(deadline)}: about ${need} h a week, against the ${perWeek} you planned.`;
}

function Goals({ data }: { data: Overview }) {
  const active = data.goals.filter((g) => g.status === "active");
  return (
    <>
      <div className="mt-8 grid gap-5 md:grid-cols-2 xl:grid-cols-3">
        {active.length === 1 && (
          <Link
            to="/goals/explore"
            className="order-last flex flex-col justify-center rounded-2xl border border-dashed border-line p-5 text-sm text-ink-soft transition hover:border-brand-line hover:text-ink"
          >
            <span className="font-medium text-ink">A second goal?</span>
            <span className="mt-1 max-w-md leading-relaxed">
              Many students aim at two roles. What they share is learned once and counted for both — browse the
              roles the placement portal has posted.
            </span>
            <span className="mt-3 inline-flex items-center gap-1 text-xs font-medium text-brand">
              Explore roles <Icon name="arrowRight" size={13} />
            </span>
          </Link>
        )}
        {active.map((g) => (
          <Link key={g.id} to={`/goals/${g.id}`} className={`group flex flex-col rounded-2xl border border-line bg-surface p-5 transition hover:-translate-y-0.5 hover:border-line-strong hover:shadow-glow ${active.length === 1 ? "xl:col-span-2" : ""}`}>
            <div className="flex items-start gap-4">
              <Ring value={g.readiness ?? 0} size={84} stroke={8} label="ready" />
              <div className="min-w-0 flex-1">
                <div className="text-xs font-medium text-ink-faint">{g.priority === 1 ? "Top priority" : g.priority === 3 ? "Low priority" : "Goal"}</div>
                <h3 className="mt-0.5 truncate text-lg font-semibold tracking-tight text-ink">{g.title}</h3>
                <p className="mt-1 line-clamp-2 text-xs text-ink-soft">{g.stack_label || "No stack chosen"}</p>
              </div>
            </div>
            <div className="mt-4 flex flex-wrap gap-2 text-[11px]">
              <span className="rounded-full border border-line px-2 py-0.5 text-ink-soft">{g.target_label}</span>
              <span className="rounded-full border border-line px-2 py-0.5 text-ink-soft">{g.deadline ? `by ${when(g.deadline)}` : "no deadline"}</span>
              {g.feasibility && g.feasibility !== "open" && (
                <span className={`rounded-full border px-2 py-0.5 ${g.feasibility === "over" ? "border-contested-line text-contested" : g.feasibility === "tight" ? "border-reported-line text-reported" : "border-confirmed-line text-confirmed"}`}>
                  {FEASIBILITY[g.feasibility] ?? g.feasibility}
                </span>
              )}
              {!!g.gaps && <span className="rounded-full border border-contested-line px-2 py-0.5 text-contested">{g.gaps} gap{g.gaps > 1 ? "s" : ""}</span>}
            </div>
            {g.next_action && (
              <div className="mt-4 rounded-xl bg-surface-sunken p-3">
                <div className="text-xs font-medium text-ink-faint">Next</div>
                <div className="mt-0.5 text-sm font-medium text-ink">{g.next_action.title}</div>
                <p className="mt-0.5 line-clamp-2 text-xs text-ink-soft">{g.next_action.body}</p>
              </div>
            )}
            {/* 2026-12-10: why the badge says what it says — the sum behind it, on the card. */}
            <p className={`mt-auto pt-4 text-xs leading-relaxed ${g.feasibility === "over" ? "text-ink-soft" : "text-ink-faint"}`}>
              {paceLine(g.hours_left, g.deadline, g.hours_per_week)}
            </p>
          </Link>
        ))}
      </div>
      {/* With one goal and nothing shared, "Shared between goals" only repeated the invitation above;
          the week takes the row. */}
      <div className={`mt-6 grid gap-6 ${data.shared.length > 0 || active.length > 1 ? "lg:grid-cols-[minmax(0,1fr)_380px]" : ""}`}>
        <Panel title="This week" action={<span className="text-xs text-ink-faint">{data.week.hours} h across your goals</span>}>
          {data.week.plan.length === 0 ? (
            <p className="text-sm text-ink-soft">Nothing open — every competency is at target or waiting on its prerequisites.</p>
          ) : (
            <ul className="divide-y divide-line">
              {data.week.plan.map((p) => (
                <li key={p.concept_id} className="flex items-center gap-3 py-2.5">
                  <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: STATUS[p.status]?.dot }} />
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-sm font-medium text-ink">{p.name}</div>
                    <div className="truncate text-xs text-ink-soft">{p.goals.join(" · ")}</div>
                  </div>
                  <span className="text-xs tabular-nums text-ink-soft">{p.hours} h</span>
                  <Link to={`/mock?focus=${encodeURIComponent(p.concept_id)}&label=${encodeURIComponent(p.name)}`} className="rounded-lg border border-line px-2 py-1 text-xs text-ink hover:border-brand">Practise</Link>
                </li>
              ))}
            </ul>
          )}
        </Panel>
        {(data.shared.length > 0 || active.length > 1) && <Panel title="Shared between goals" action={data.shared_hours_saved > 0 ? <span className="text-xs text-confirmed">saves ~{Math.round(data.shared_hours_saved)} h</span> : undefined}>
          {data.shared.length === 0 ? (
            <p className="text-sm text-ink-soft">Add a second goal and the competencies they share show up here — learned once, counted for both.</p>
          ) : (
            <div className="flex flex-wrap gap-2">
              {data.shared.slice(0, 18).map((s) => (
                <span key={s.concept_id} className="inline-flex items-center gap-1.5 rounded-full border border-line px-2.5 py-1 text-xs text-ink" title={`${s.goals.length} goals`}>
                  <span className="h-1.5 w-1.5 rounded-full" style={{ background: STATUS[s.status]?.dot }} />
                  {s.name}
                </span>
              ))}
              {data.shared.length > 18 && <span className="px-1 py-1 text-xs text-ink-faint">and {data.shared.length - 18} more</span>}
            </div>
          )}
        </Panel>}
      </div>
    </>
  );
}

function JobFit({ hasGoals }: { hasGoals: boolean }) {
  const [text, setText] = useState("");
  const fit = useFit();
  return (
    <Panel title="Check a job against your goals">
      {/* What Compare gives back, said before it is pressed (round 3). */}
      <p className="-mt-1 mb-3 text-sm text-ink-soft">
        Paste a posting and see how much of it each goal already covers, what you have shown of it, and what it
        asks that none of your goals does.
      </p>
      <textarea
        value={text}
        onChange={(e) => setText(e.target.value)}
        rows={4}
        placeholder="Paste a job description from the placement portal…"
        className="w-full resize-y rounded-xl border border-line bg-surface p-3 text-sm text-ink outline-none focus:border-brand"
      />
      <div className="mt-3 flex items-center justify-end gap-3">
        {text.trim().length > 0 && text.trim().length < 40 && <span className="text-xs text-ink-faint">A few more lines of the posting, please</span>}
        <GhostButton disabled={text.trim().length < 40 || fit.isPending} onClick={() => fit.mutate({ text })}>
          {fit.isPending ? "Reading the posting…" : "Compare"}
        </GhostButton>
      </div>
      {fit.error && <p className="mt-3 text-sm text-contested">{(fit.error as Error).message}</p>}
      {fit.data && (
        <div className="mt-4 space-y-4">
          {fit.data.looks_like[0] && (
            <p className="text-sm text-ink-soft">
              It reads like <span className="font-medium text-ink">{fit.data.looks_like[0].name}</span>, asking for {fit.data.concepts.length} competencies.
            </p>
          )}
          {!hasGoals && <p className="text-sm text-ink-soft">Set a goal to see how much of it you are ready for.</p>}
          {fit.data.goals.map((g) => (
            <div key={g.goal_id} className="rounded-xl border border-line p-3">
              <div className="flex items-center justify-between">
                <span className="text-sm font-medium text-ink">{g.title}</span>
                <span className="text-xs text-ink-soft">{g.coverage ?? 0}% in your goal · {g.ready ?? 0}% already shown</span>
              </div>
              {g.to_work_on.length > 0 && <p className="mt-2 text-xs text-ink-soft">Work on: {g.to_work_on.map((c) => c.name).join(", ")}</p>}
              {g.outside_goal.length > 0 && <p className="mt-1 text-xs text-ink-faint">Not in this goal: {g.outside_goal.map((c) => c.name).join(", ")}</p>}
            </div>
          ))}
        </div>
      )}
    </Panel>
  );
}

function Archived({ data }: { data: Overview }) {
  return (
    <Panel title="Paused and past goals">
      <ul className="divide-y divide-line">
        {data.goals.filter((g) => g.status !== "active").map((g) => (
          <li key={g.id} className="flex items-center justify-between py-2 text-sm">
            <Link to={`/goals/${g.id}`} className="text-ink hover:text-brand">{g.title}</Link>
            <span className="text-xs text-ink-faint">{g.status} · v{g.version}</span>
          </li>
        ))}
      </ul>
      <p className="mt-3 text-xs text-ink-faint">Every version, roadmap and interview stays readable on the goal's History tab.</p>
    </Panel>
  );
}

