/**
 * The goal's knowledge graph, drawn so it reads left to right: one lane per
 * area, one column per prerequisite depth (what nothing else in the goal
 * stands under on the left, what stands on the most on the right). Each node
 * is coloured by where the student stands; picking one lights its
 * prerequisites and dependents and opens its evidence.
 */
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { ErrorNote, Icon, SkeletonRows } from "@ai/core";

import { useGraph } from "../../lib/api";
import type { GraphNode, Status } from "../../lib/types";
import { Chip, Meter, Panel, STATUS, StatusPill, areaColor, when } from "../ui";

const NODE_W = 172;
const NODE_H = 34;
const COL_GAP = 64;
const ROW_GAP = 10;
const LANE_PAD = 14;
const LANE_HEAD = 26;

const TIERS = ["core", "stack", "supporting", "foundation"] as const;

export function GraphTab({ goalId }: { goalId: string }) {
  const graph = useGraph(goalId);
  const [picked, setPicked] = useState<string | null>(null);
  const [hover, setHover] = useState<string | null>(null);
  const [showRelated, setShowRelated] = useState(false);
  const [tiers, setTiers] = useState<Set<string>>(new Set(TIERS));

  const layout = useMemo(() => {
    if (!graph.data) return null;
    const nodes = graph.data.nodes.filter((n) => tiers.has(n.tier));
    const ids = new Set(nodes.map((n) => n.concept_id));
    const areaIds = Object.keys(graph.data.areas).filter((a) => nodes.some((n) => n.area === a));
    const maxDepth = Math.max(0, ...nodes.map((n) => n.depth));
    const pos = new Map<string, { x: number; y: number; node: GraphNode }>();
    const lanes: { id: string; y: number; h: number }[] = [];
    let y = 0;
    for (const area of areaIds) {
      const inLane = nodes.filter((n) => n.area === area);
      const cols = new Map<number, GraphNode[]>();
      for (const n of inLane) cols.set(n.depth, [...(cols.get(n.depth) ?? []), n]);
      const tallest = Math.max(1, ...[...cols.values()].map((c) => c.length));
      const h = LANE_HEAD + LANE_PAD + tallest * (NODE_H + ROW_GAP);
      for (const [depth, list] of cols) {
        list.sort((a, b) => TIERS.indexOf(a.tier as never) - TIERS.indexOf(b.tier as never) || b.weight - a.weight);
        list.forEach((n, i) => pos.set(n.concept_id, { x: 16 + depth * (NODE_W + COL_GAP), y: y + LANE_HEAD + i * (NODE_H + ROW_GAP), node: n }));
      }
      lanes.push({ id: area, y, h });
      y += h;
    }
    const edges = graph.data.edges.filter((e) => ids.has(e.src) && ids.has(e.dst) && (showRelated || e.kind === "prerequisite_of"));
    return { pos, lanes, edges, width: 32 + (maxDepth + 1) * (NODE_W + COL_GAP), height: y + 8, areaIds };
  }, [graph.data, tiers, showRelated]);

  if (graph.isLoading) return <SkeletonRows label="Drawing the graph" rows={8} />;
  if (graph.error) return <ErrorNote message={(graph.error as Error).message} onRetry={() => graph.refetch()} />;
  const g = graph.data!;
  const L = layout!;
  const focus = hover ?? picked;
  const near = new Set<string>();
  if (focus) {
    near.add(focus);
    for (const e of L.edges) {
      if (e.src === focus) near.add(e.dst);
      if (e.dst === focus) near.add(e.src);
    }
  }
  const node = picked ? g.nodes.find((n) => n.concept_id === picked) ?? null : null;
  const names = Object.fromEntries(g.nodes.map((n) => [n.concept_id, n.name]));
  const allAreaIds = Object.keys(g.areas);

  return (
    <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_340px]">
      <div className="min-w-0 space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          {TIERS.map((t) => (
            <Chip
              key={t}
              active={tiers.has(t)}
              onClick={() =>
                setTiers((s) => {
                  const next = new Set(s);
                  if (next.has(t) && next.size > 1) next.delete(t);
                  else next.add(t);
                  return next;
                })
              }
            >
              {t} <span className="ml-1 tabular-nums text-ink-faint">{g.nodes.filter((n) => n.tier === t).length}</span>
            </Chip>
          ))}
          <span className="mx-1 h-4 w-px bg-line" />
          <Chip active={showRelated} onClick={() => setShowRelated((v) => !v)}>related edges</Chip>
          <span className="ml-auto flex flex-wrap gap-3 text-[11px] text-ink-soft">
            {(Object.keys(STATUS) as Status[]).map((s) => (
              <span key={s} className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-full" style={{ background: STATUS[s].dot }} />{STATUS[s].label}</span>
            ))}
          </span>
        </div>

        <div className="overflow-auto rounded-2xl border border-line bg-surface" style={{ maxHeight: "72vh" }}>
          <svg width={L.width} height={L.height} className="block" role="img" aria-label="The goal's competencies and their prerequisites">
            <defs>
              <marker id="m22-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                <path d="M0,0 L8,4 L0,8 z" fill="var(--color-line-strong)" />
              </marker>
            </defs>
            {L.lanes.map((lane) => {
              const idx = allAreaIds.indexOf(lane.id);
              return (
                <g key={lane.id}>
                  <rect x={0} y={lane.y} width={L.width} height={lane.h} fill={areaColor(idx, 0.06)} />
                  <line x1={0} x2={L.width} y1={lane.y} y2={lane.y} stroke="var(--color-line)" />
                  <text x={16} y={lane.y + 17} fontSize="11" fontWeight={600} fill={areaColor(idx)}>{g.areas[lane.id]?.name}</text>
                </g>
              );
            })}
            {L.edges.map((e) => {
              const a = L.pos.get(e.src);
              const b = L.pos.get(e.dst);
              if (!a || !b) return null;
              const lit = focus ? e.src === focus || e.dst === focus : false;
              const x1 = a.x + NODE_W;
              const y1 = a.y + NODE_H / 2;
              const x2 = b.x;
              const y2 = b.y + NODE_H / 2;
              const back = x2 <= x1;
              const d = back
                ? `M${a.x + NODE_W / 2},${a.y + NODE_H} C${a.x + NODE_W / 2},${a.y + NODE_H + 30} ${b.x + NODE_W / 2},${b.y - 30} ${b.x + NODE_W / 2},${b.y}`
                : `M${x1},${y1} C${x1 + COL_GAP / 1.4},${y1} ${x2 - COL_GAP / 1.4},${y2} ${x2 - 2},${y2}`;
              return (
                <path
                  key={`${e.src}-${e.dst}-${e.kind}`}
                  d={d}
                  fill="none"
                  stroke={lit ? "var(--color-brand)" : "var(--color-line-strong)"}
                  strokeWidth={lit ? 2 : 1}
                  strokeDasharray={e.kind === "prerequisite_of" ? undefined : "3 4"}
                  opacity={focus && !lit ? 0.15 : 0.8}
                  markerEnd={e.kind === "prerequisite_of" ? "url(#m22-arrow)" : undefined}
                />
              );
            })}
            {[...L.pos.values()].map(({ x, y, node: n }) => {
              const dim = focus && !near.has(n.concept_id);
              const s = STATUS[n.status] ?? STATUS.not_started;
              return (
                <g
                  key={n.concept_id}
                  transform={`translate(${x},${y})`}
                  onMouseEnter={() => setHover(n.concept_id)}
                  onMouseLeave={() => setHover(null)}
                  onClick={() => setPicked(n.concept_id === picked ? null : n.concept_id)}
                  style={{ cursor: "pointer", opacity: dim ? 0.3 : 1, transition: "opacity 160ms" }}
                >
                  <rect
                    width={NODE_W}
                    height={NODE_H}
                    rx={9}
                    fill="var(--color-surface)"
                    stroke={picked === n.concept_id ? "var(--color-brand)" : n.gap ? "var(--color-contested)" : "var(--color-line-strong)"}
                    strokeWidth={picked === n.concept_id || n.gap ? 2 : 1}
                    strokeDasharray={n.tier === "foundation" ? "4 3" : undefined}
                  />
                  <rect x={0} y={0} width={5} height={NODE_H} rx={2} fill={s.dot} />
                  <text x={13} y={NODE_H / 2 + 4} fontSize="11.5" fontWeight={n.tier === "core" ? 600 : 400} fill="var(--color-ink)">
                    {n.name.length > 22 ? `${n.name.slice(0, 21)}…` : n.name}
                  </text>
                  {n.current != null && n.target != null && (
                    <g transform={`translate(${NODE_W - 30},${NODE_H / 2 - 3})`}>
                      <rect width={22} height={6} rx={3} fill="var(--color-surface-sunken)" />
                      <rect width={Math.min(22, 22 * (n.current / Math.max(0.01, n.target)))} height={6} rx={3} fill={s.dot} />
                    </g>
                  )}
                  {n.shared_with.length > 0 && <circle cx={NODE_W - 6} cy={6} r={3} fill="var(--color-brand)"><title>shared with another goal</title></circle>}
                  <title>{`${n.name} — ${s.label}${n.because ? ` · ${n.because}` : ""}`}</title>
                </g>
              );
            })}
          </svg>
        </div>
        <p className="text-[11px] text-ink-faint">
          Arrows point from a prerequisite to what stands on it. Dashed boxes are foundations the goal pulled in; a red border is a gap. Ontology {g.ontology.version} · graph v{g.version} · {g.hash.slice(0, 8)}
        </p>
      </div>

      <aside className="xl:sticky xl:top-32 xl:self-start">
        {node ? (
          <NodePanel node={node} names={names} areaName={g.areas[node.area]?.name ?? node.area} />
        ) : (
          <Panel title="Pick a competency">
            <p className="text-sm text-ink-soft">Click any box to see why it is in this goal, the evidence behind its status, what it stands on and what it unlocks.</p>
            <div className="mt-4 grid grid-cols-2 gap-2 text-xs">
              {TIERS.map((t) => (
                <div key={t} className="rounded-lg bg-surface-sunken p-2.5">
                  <div className="text-lg font-semibold tabular-nums text-ink">{g.nodes.filter((n) => n.tier === t).length}</div>
                  <div className="text-ink-soft">{t}</div>
                </div>
              ))}
            </div>
          </Panel>
        )}
      </aside>
    </div>
  );
}

function NodePanel({ node: n, names, areaName }: { node: GraphNode; names: Record<string, string>; areaName: string }) {
  const e = n.evidence;
  return (
    <Panel>
      <div className="text-xs text-ink-faint">{areaName} · {n.tier}</div>
      <h3 className="mt-1 text-lg font-semibold tracking-tight text-ink">{n.name}</h3>
      <div className="mt-2 flex flex-wrap gap-2">
        <StatusPill status={n.status} />
        {n.gap && <span className="rounded-full border border-contested-line px-2 py-0.5 text-[11px] text-contested">gap</span>}
      </div>
      {n.target != null && (
        <div className="mt-4">
          <div className="mb-1 flex justify-between text-xs text-ink-soft">
            <span>where you stand</span>
            <span className="tabular-nums">{n.current == null ? "not tested" : Math.round(n.current * 100)} / {Math.round(n.target * 100)}</span>
          </div>
          <Meter current={n.current} target={n.target} />
        </div>
      )}
      <dl className="mt-4 space-y-2 text-xs">
        {n.because && <Row k="Why it's here" v={n.because} />}
        {n.asked_in > 0 && <Row k="In postings" v={`${n.asked_in} for this role`} />}
        <Row k="Questions" v={n.questions ? `${n.questions} in the bank` : "none yet — it is on the list of topics that need questions written"} />
        {n.facets.length > 0 && <Row k="Asked about" v={n.facets.join(", ")} />}
        {n.prerequisites.length > 0 && <Row k="Stands on" v={n.prerequisites.map((c) => names[c] ?? c).join(", ")} />}
        {n.dependents.length > 0 && <Row k="Unlocks" v={n.dependents.map((c) => names[c] ?? c).join(", ")} />}
        {n.shared_with.length > 0 && <Row k="Also in" v={n.shared_with.join(", ")} />}
      </dl>
      {e && (
        <div className="mt-4 rounded-xl bg-surface-sunken p-3 text-xs text-ink-soft">
          <div className="font-medium text-ink">Evidence</div>
          <p className="mt-1">
            {e.n_direct} marked answer{e.n_direct === 1 ? "" : "s"} · held {e.held} · fell short {e.missed} · confidence {Math.round(e.confidence * 100)}%
          </p>
          {e.claimed.length > 0 && <p className="mt-1">Claimed on: {e.claimed.join(", ")}</p>}
          {e.practice.length > 0 && <p className="mt-1">Practised in: {e.practice.join(", ")}</p>}
          {e.last_evidence_at && <p className="mt-1">Last evidence {when(e.last_evidence_at)}</p>}
        </div>
      )}
      {n.status !== "demonstrated" && (
        <Link
          to={`/mock?focus=${encodeURIComponent(n.concept_id)}&label=${encodeURIComponent(n.name)}&mode=practice&minutes=15`}
          className="mt-4 inline-flex items-center gap-1.5 text-sm font-medium text-brand"
        >
          Practise {n.name} <Icon name="arrowRight" size={14} />
        </Link>
      )}
    </Panel>
  );
}

function Row({ k, v }: { k: string; v: string }) {
  return (
    <div className="grid grid-cols-[88px_minmax(0,1fr)] gap-2">
      <dt className="text-ink-faint">{k}</dt>
      <dd className="text-ink">{v}</dd>
    </div>
  );
}
