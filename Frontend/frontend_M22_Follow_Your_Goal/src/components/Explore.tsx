/**
 * /goals/explore — every role the placement portal has posted, by category.
 *
 * The list on the left, the chosen role on the right: what it is, the areas it
 * is interviewed on, the competencies each area needs, and the postings it was
 * read from. Nothing here is a goal yet; "Set this goal" opens the configure
 * screen with this role chosen.
 */
import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { EmptyState, ErrorNote, Icon, PageHeader, SkeletonRows } from "@ai/core";

import { useCatalogue, useOverview, useRole } from "../lib/api";
import { searchRoles } from "../lib/roleSearch";
import type { RoleSummary } from "../lib/types";
import { Chip, MixBar, Panel, areaColor } from "./ui";

export function Explore() {
  const catalogue = useCatalogue();
  const overview = useOverview();
  const [params, setParams] = useSearchParams();
  const [query, setQuery] = useState("");
  const category = params.get("category") ?? "all";
  const selected = params.get("role");

  const mine = useMemo(() => new Set((overview.data?.goals ?? []).filter((g) => g.status === "active").map((g) => g.role_id)), [overview.data]);

  const roles = useMemo(() => {
    const all = (catalogue.data?.roles ?? []).filter((r) => category === "all" || r.category === category);
    if (!query.trim()) return [...all].sort((a, b) => b.postings - a.postings || a.name.localeCompare(b.name));
    // The same matcher as the first-goal box: aliases, a typo, closest first.
    const names = Object.fromEntries((catalogue.data?.categories ?? []).map((c) => [c.id, c.name]));
    const ranked = searchRoles(query, all, names, all.length);
    const byId = new Map(all.map((r) => [r.id, r]));
    return ranked.map((m) => byId.get(m.role.id)!).filter(Boolean);
  }, [catalogue.data, category, query]);

  const set = (key: string, value: string | null) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    // Picking a role far down the list jumped the page to the top (the shell's ScrollRestoration
    // resets on every navigation); the list stays where it is, and the panel beside it is sticky.
    setParams(next, { replace: true, preventScrollReset: true });
  };

  if (catalogue.error) return <div className="mx-auto max-w-6xl px-6 py-8"><ErrorNote message={(catalogue.error as Error).message} onRetry={() => catalogue.refetch()} /></div>;
  const data = catalogue.data;
  const pick = selected ?? roles[0]?.id ?? null;

  return (
    <div className="mx-auto w-full max-w-7xl px-6 py-8">
      <PageHeader
        eyebrow={<Link to="/goals" className="hover:text-ink">Follow your goal</Link>}
        title="Explore roles"
        subtitle={
          data
            ? `${data.roles.length} roles, read from ${data.haveloc.postings} placement-portal postings.`
            : "Every role the placement portal has posted."
        }
        how={
          <>
            <p>Each role is built from the postings the placement cell received: the title companies used, the skills they listed, and the areas a role like it is interviewed on.</p>
            <p>A role's posting count is how many of those postings read as that role. Roles with none are in the catalogue because students ask for them, not because a company posted one yet.</p>
          </>
        }
      >
        <div className="flex flex-col gap-3 md:flex-row md:items-center">
          <label className="relative block shrink-0 md:w-80">
            <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-ink-faint"><Icon name="search" size={15} /></span>
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search roles, skills, titles…"
              className="w-full rounded-lg border border-line bg-surface py-2 pl-9 pr-3 text-sm text-ink outline-none focus:border-brand"
            />
          </label>
          <div className="flex flex-wrap gap-1.5">
            <Chip active={category === "all"} onClick={() => set("category", null)}>All</Chip>
            {(data?.categories ?? []).map((c) => (
              <Chip key={c.id} active={category === c.id} onClick={() => set("category", c.id)}>{c.name}</Chip>
            ))}
          </div>
        </div>
      </PageHeader>

      <div className="mt-6 grid gap-6 lg:grid-cols-[minmax(0,420px)_minmax(0,1fr)]">
        <div className="space-y-2">
          {!data ? (
            <SkeletonRows label="Loading roles" rows={8} />
          ) : roles.length === 0 ? (
            <EmptyState title="No role matches">Try a broader word — a skill like "react" or a title like "analyst".</EmptyState>
          ) : (
            roles.map((r) => <RoleRow key={r.id} role={r} active={r.id === pick} mine={mine.has(r.id)} onPick={() => set("role", r.id)} />)
          )}
        </div>
        <div className="lg:sticky lg:top-20 lg:max-h-[calc(100dvh-6rem)] lg:self-start lg:overflow-y-auto lg:overscroll-contain lg:rounded-2xl">{pick ? <RolePanel roleId={pick} mine={mine.has(pick)} /> : null}</div>
      </div>
    </div>
  );
}

function RoleRow({ role, active, mine, onPick }: { role: RoleSummary; active: boolean; mine: boolean; onPick: () => void }) {
  return (
    <button
      type="button"
      onClick={onPick}
      className={`w-full rounded-xl border p-4 text-left transition ${
        active ? "border-brand bg-brand-soft/40 shadow-glow" : "border-line bg-surface hover:border-line-strong"
      }`}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <span className="truncate font-semibold text-ink">{role.name}</span>
            {mine && <span className="rounded-full bg-confirmed-soft px-1.5 py-0.5 text-[10px] font-medium text-confirmed">Your goal</span>}
          </div>
          <p className="mt-0.5 line-clamp-2 text-xs text-ink-soft">{role.summary}</p>
        </div>
        <span className="shrink-0 text-right">
          <span className="block text-sm font-semibold tabular-nums text-ink">{role.postings}</span>
          <span className="block text-[10px] text-ink-faint">posting{role.postings === 1 ? "" : "s"}</span>
        </span>
      </div>
      <div className="mt-3 flex h-1.5 overflow-hidden rounded-full">
        {role.areas.map((a, i) => (
          <span key={a.id} style={{ width: `${a.weight * 100}%`, background: areaColor(i) }} title={`${a.name} ${Math.round(a.weight * 100)}%`} />
        ))}
      </div>
      {role.companies.length > 0 && <p className="mt-2 truncate text-[11px] text-ink-faint">{role.companies.slice(0, 4).join(" · ")}</p>}
    </button>
  );
}

function RolePanel({ roleId, mine }: { roleId: string; mine: boolean }) {
  const role = useRole(roleId);
  const catalogue = useCatalogue();
  const [open, setOpen] = useState<string | null>(null);
  if (role.isLoading) return <Panel><SkeletonRows label="Loading the role" rows={6} /></Panel>;
  if (role.error) return <ErrorNote message={(role.error as Error).message} />;
  const r = role.data!;
  const names = Object.fromEntries(r.areas.map((a) => [a.id, a.name]));
  const total = r.areas.reduce((n, a) => n + a.competencies.length, 0);
  return (
    <div className="space-y-4">
      <section className="relative overflow-hidden rounded-2xl border border-line bg-surface">
        <div aria-hidden className="bg-grid pointer-events-none absolute inset-0" />
        <div className="relative p-6">
          <div className="text-xs font-medium text-ink-faint">{catalogue.data?.categories.find((c) => c.id === r.category)?.name ?? r.category.replace(/_/g, " ")}</div>
          <h2 className="mt-1 text-2xl font-semibold tracking-tight text-ink">{r.name}</h2>
          <p className="mt-2 max-w-2xl text-sm text-ink-soft">{r.summary}</p>
          {r.outside_scope && (
            <p className="mt-3 flex gap-2 rounded-lg border border-reported-line bg-reported-soft p-3 text-xs text-reported">
              <Icon name="info" size={14} /> {r.outside_scope}
            </p>
          )}
          <div className="mt-5 flex flex-wrap items-center gap-3">
            <Link
              // One active goal per role: a second one was offered here and then always refused.
              to={mine ? "/goals" : `/goals/new?role=${r.id}`}
              className="bg-brand-gradient inline-flex items-center gap-2 rounded-lg px-4 py-2 text-sm font-semibold text-white shadow-glow"
            >
              <Icon name="target" size={15} /> {mine ? "Already your goal: open it" : "Set this goal"}
            </Link>
            <span className="text-xs text-ink-soft">
              {total} competencies · default stack: {r.stack_label || "none"}
            </span>
          </div>
        </div>
      </section>

      <Panel title="How it is interviewed">
        <MixBar mix={r.interview_mix} names={names} order={r.areas.map((a) => a.id)} />
        <div className="mt-4 divide-y divide-line">
          {r.areas.map((a, i) => (
            <div key={a.id}>
              <button type="button" onClick={() => setOpen(open === a.id ? null : a.id)} className="flex w-full items-center gap-3 py-2.5 text-left">
                <span className="h-2.5 w-2.5 shrink-0 rounded-sm" style={{ background: areaColor(i) }} />
                <span className="flex-1 text-sm font-medium text-ink">{a.name}</span>
                <span className="text-xs text-ink-soft">{a.competencies.length} {a.competencies.length === 1 ? "competency" : "competencies"}</span>
                <Icon name={open === a.id ? "chevronUp" : "chevronDown"} size={14} className="text-ink-faint" />
              </button>
              {open === a.id && (
                <div className="flex flex-wrap gap-1.5 pb-3 pl-5">
                  {a.competencies.map((c) => (
                    <span
                      key={c.concept_id}
                      className={`rounded-full border px-2 py-0.5 text-[11px] ${c.tier === "core" ? "border-line-strong text-ink" : "border-line text-ink-soft"}`}
                      title={`${c.tier}${c.asked_in ? ` · in ${c.asked_in} posting${c.asked_in > 1 ? "s" : ""}` : ""}`}
                    >
                      {c.name}
                      {c.asked_in > 0 && <span className="ml-1 text-brand">●</span>}
                    </span>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
        <p className="mt-2 text-[11px] text-ink-faint"><span className="text-brand">●</span> named in at least one posting for this role</p>
      </Panel>

      <div className="grid gap-4 xl:grid-cols-2">
        <Panel title="What postings asked for">
          {r.postings.top_skills.length === 0 ? (
            <p className="text-sm text-ink-soft">No posting has read as this role yet, so this list comes from the role's definition alone.</p>
          ) : (
            <ul className="space-y-1.5">
              {r.postings.top_skills.map((s) => (
                <li key={s.concept_id} className="flex items-center gap-2 text-sm">
                  <span className="flex-1 truncate text-ink">{s.name}</span>
                  <span className="h-1.5 w-24 overflow-hidden rounded-full bg-surface-sunken">
                    <span className="block h-full bg-brand" style={{ width: `${(100 * s.count) / Math.max(1, r.postings.count)}%` }} />
                  </span>
                  <span className="w-8 text-right text-xs tabular-nums text-ink-soft">{s.count}</span>
                </li>
              ))}
            </ul>
          )}
        </Panel>
        <Panel title={`Postings (${r.postings.count})`}>
          {r.postings.list.length === 0 ? (
            <p className="text-sm text-ink-soft">None yet.</p>
          ) : (
            <ul className="max-h-72 space-y-2 overflow-y-auto pr-1">
              {r.postings.list.map((p) => (
                <li key={p.file} className="rounded-lg border border-line px-3 py-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate text-sm font-medium text-ink">{p.company}</span>
                    {p.ctc_lpa != null && <span className="shrink-0 text-xs tabular-nums text-ink-soft">{p.ctc_lpa} LPA</span>}
                  </div>
                  <div className="truncate text-xs text-ink-soft">{p.title || p.role}</div>
                </li>
              ))}
            </ul>
          )}
          {r.postings.names.length > 0 && (
            <p className="mt-3 text-[11px] text-ink-faint">Also posted as: {r.postings.names.slice(0, 6).join(", ")}</p>
          )}
        </Panel>
      </div>
    </div>
  );
}
