/**
 * The small pieces every Follow Your Goal screen shares. Built on the
 * platform's tokens (text-ink, bg-surface, confirmed/reported/contested), so
 * light, dark and every accent theme work with nothing to add.
 */
import type { ReactNode } from "react";

import type { Band, Status } from "../lib/types";

export const STATUS: Record<Status, { label: string; tone: string; dot: string }> = {
  demonstrated: { label: "Shown", tone: "bg-confirmed-soft text-confirmed border-confirmed-line", dot: "var(--color-confirmed)" },
  in_progress: { label: "In progress", tone: "bg-brand-soft text-brand border-brand-line", dot: "var(--color-brand)" },
  gap: { label: "Gap", tone: "bg-contested-soft text-contested border-contested-line", dot: "var(--color-contested)" },
  claimed: { label: "Claimed — verify", tone: "bg-reported-soft text-reported border-reported-line", dot: "var(--color-reported)" },
  studied: { label: "Studied — recheck", tone: "bg-reported-soft text-reported border-reported-line", dot: "var(--color-reported)" },
  not_started: { label: "Not started", tone: "bg-surface-sunken text-ink-soft border-line", dot: "var(--color-line-strong)" },
};

export function StatusPill({ status }: { status: Status }) {
  const s = STATUS[status] ?? STATUS.not_started;
  return (
    <span className={`inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] font-medium ${s.tone}`}>
      <span className="h-1.5 w-1.5 rounded-full" style={{ background: s.dot }} />
      {s.label}
    </span>
  );
}

export function BandPill({ band }: { band: Band }) {
  const tone =
    band === "high" ? "text-contested border-contested-line" : band === "medium" ? "text-reported border-reported-line" : "text-ink-faint border-line";
  return <span className={`rounded-full border px-2 py-0.5 text-[11px] font-medium ${tone}`}>{band} priority</span>;
}

/** A readiness ring: the score, and how much of it is only claimed. */
export function Ring({
  value,
  size = 112,
  stroke = 10,
  label,
  measured = true,
}: {
  value: number;
  size?: number;
  stroke?: number;
  label?: string;
  /** False with no qualifying evidence yet (24 Dec audit, A40): "1%" on day one read as a verdict. */
  measured?: boolean;
}) {
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const v = measured ? Math.max(0, Math.min(100, value)) : 0;
  // A64 (24 Dec audit, agreed): no arc under 15%. A sliver at 1% reads as a failing gauge; the number says it.
  const arc = v >= 15 ? v : 0;
  return (
    <div className="relative shrink-0" style={{ width: size, height: size }}>
      <svg width={size} height={size} className="-rotate-90" aria-hidden>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--color-line)" strokeWidth={stroke} />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          stroke="var(--color-brand)"
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={c}
          strokeDashoffset={c * (1 - arc / 100)}
          style={{ transition: "stroke-dashoffset 700ms cubic-bezier(.22,.61,.36,1)" }}
        />
      </svg>
      <div className="absolute inset-0 grid place-items-center text-center">
        <div>
          {measured ? (
            <>
              <div className="text-2xl font-semibold tracking-tight text-ink tabular-nums">{Math.round(v)}%</div>
              {label && <div className="text-[11px] text-ink-faint">{label}</div>}
            </>
          ) : (
            <div className="px-2 text-[11px] leading-tight text-ink-soft">Not measured yet</div>
          )}
        </div>
      </div>
    </div>
  );
}

/** Current against target, on M04's 0..1 scale. "Not tested" draws dashed, never 0. */
export function Meter({ current, target, className = "" }: { current: number | null; target: number; className?: string }) {
  return (
    <div className={`relative h-2 w-full rounded-full bg-surface-sunken ${className}`} title={current == null ? "Not measured yet" : `${Math.round(current * 100)} of ${Math.round(target * 100)}`}>
      {current == null ? (
        <div className="absolute inset-0 rounded-full border border-dashed border-line-strong" />
      ) : (
        <div
          className="h-2 rounded-full"
          style={{
            width: `${Math.min(100, current * 100)}%`,
            background: current >= target ? "var(--color-confirmed)" : current < 0.45 ? "var(--color-contested)" : "var(--color-brand)",
          }}
        />
      )}
      <div className="absolute -top-1 h-4 w-0.5 rounded bg-ink" style={{ left: `calc(${target * 100}% - 1px)` }} aria-hidden />
    </div>
  );
}

/** A stacked bar: shown / in progress / claimed / not assessed. */
export function Breakdown({ parts }: { parts: { label: string; value: number; color: string }[] }) {
  return (
    <div>
      <div className="flex h-2.5 w-full overflow-hidden rounded-full bg-surface-sunken">
        {parts.map((p) => (
          <div key={p.label} style={{ width: `${p.value}%`, background: p.color }} title={`${p.label}: ${p.value.toFixed(0)}%`} />
        ))}
      </div>
      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-soft">
        {parts.map((p) => (
          <span key={p.label} className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-sm" style={{ background: p.color }} />
            {p.label} <span className="tabular-nums text-ink">{p.value.toFixed(0)}%</span>
          </span>
        ))}
      </div>
    </div>
  );
}

/** Area colours: one hue per area, stable, readable in both themes. */
export function areaColor(index: number, alpha = 1): string {
  const hue = (index * 47 + 160) % 360;
  return `oklch(0.66 0.13 ${hue} / ${alpha})`;
}

export function MixBar({ mix, names, order }: { mix: Record<string, number>; names: Record<string, string>; order?: string[] }) {
  const keys = order ?? Object.keys(mix).sort((a, b) => mix[b]! - mix[a]!);
  return (
    <div>
      <div className="flex h-3 w-full overflow-hidden rounded-full">
        {keys.map((k, i) => (
          <div key={k} style={{ width: `${mix[k]}%`, background: areaColor(i) }} title={`${names[k] ?? k}: ${mix[k]}%`} />
        ))}
      </div>
      <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-xs text-ink-soft">
        {keys.map((k, i) => (
          <span key={k} className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-sm" style={{ background: areaColor(i) }} />
            {names[k] ?? k.replace(/_/g, " ")} <span className="tabular-nums text-ink">{mix[k]}%</span>
          </span>
        ))}
      </div>
    </div>
  );
}

export function Panel({ title, action, children, className = "" }: { title?: ReactNode; action?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`rounded-2xl border border-line bg-surface p-5 ${className}`}>
      {(title || action) && (
        <div className="mb-4 flex items-center justify-between gap-3">
          {title && <h2 className="text-sm font-semibold text-ink">{title}</h2>}
          {action}
        </div>
      )}
      {children}
    </section>
  );
}

export function Chip({ active, onClick, children }: { active?: boolean; onClick?: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`max-w-full rounded-full border px-3 py-1 text-left text-xs font-medium transition ${
        active ? "border-brand bg-brand-soft text-brand" : "border-line bg-surface text-ink-soft hover:border-line-strong hover:text-ink"
      }`}
    >
      {children}
    </button>
  );
}

export function Stat({ label, value, hint }: { label: string; value: ReactNode; hint?: ReactNode }) {
  return (
    <div className="rounded-xl border border-line bg-surface px-4 py-3">
      <div className="text-xs text-ink-faint">{label}</div>
      <div className="mt-1 text-lg font-semibold tracking-tight text-ink tabular-nums">{value}</div>
      {hint && <div className="mt-0.5 text-xs text-ink-soft">{hint}</div>}
    </div>
  );
}

export function PrimaryButton({ children, ...props }: React.ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      type="button"
      {...props}
      className={`bg-brand-gradient inline-flex items-center justify-center gap-2 rounded-lg px-4 py-2 text-sm font-semibold text-white shadow-glow transition hover:brightness-110 disabled:opacity-50 ${props.className ?? ""}`}
    >
      {children}
    </button>
  );
}

export function GhostButton({ children, ...props }: React.ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      type="button"
      {...props}
      className={`inline-flex items-center justify-center gap-2 rounded-lg border border-line bg-surface px-3 py-2 text-sm text-ink transition hover:border-line-strong disabled:opacity-50 ${props.className ?? ""}`}
    >
      {children}
    </button>
  );
}

export function when(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: d.getFullYear() === new Date().getFullYear() ? undefined : "numeric" });
}
