/**
 * The first-goal box (2026-11-14): type, or browse.
 *
 * A student new to the platform does not know which roles exist, so the box is
 * also a menu: focusing it with nothing typed, or pressing "Browse", lists
 * every role, grouped by category, most-posted first. Typing turns the menu
 * into the closest matches (`lib/roleSearch.ts`): by name, by the phrases
 * postings use, by area, by stack, forgiving a typo. Picking a role opens the
 * configure screen for it; Enter on a sentence nothing matches reads it whole,
 * as before. "Browse" never throws away what was typed.
 *
 * A combobox in the ARIA sense: arrow keys move (in the menu too), Enter picks,
 * Escape closes, and the input names the active option.
 */
import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";

import { Icon } from "@ai/core";

import { searchRoles, type RoleMatch, type SearchableRole } from "../lib/roleSearch";
import type { Catalogue } from "../lib/types";

interface Props {
  catalogue: Catalogue | undefined;
  value: string;
  onChange: (text: string) => void;
  /** A role was picked from the list. */
  onPick: (roleId: string) => void;
  /** Enter with nothing to pick: read the sentence. */
  onSubmit: () => void;
  placeholder?: string;
}

type Row =
  | { kind: "header"; key: string; label: string }
  | { kind: "role"; key: string; role: SearchableRole; match?: RoleMatch };

function searchable(catalogue: Catalogue): SearchableRole[] {
  return catalogue.roles.map((r) => ({
    ...r,
    stack_names: Object.entries(r.stack).flatMap(([slot, picked]) =>
      (Array.isArray(picked) ? picked : [picked])
        .map((id) => catalogue.slots[slot]?.options.find((o) => o.id === id)?.name)
        .filter((n): n is string => Boolean(n)),
    ),
  }));
}

function Highlighted({ text, ranges }: { text: string; ranges: [number, number][] }) {
  if (!ranges.length) return <>{text}</>;
  const parts: ReactNode[] = [];
  let at = 0;
  ranges.forEach(([a, b], i) => {
    if (a > at) parts.push(<span key={`t${i}`}>{text.slice(at, a)}</span>);
    parts.push(
      <span key={`m${i}`} className="font-semibold text-brand">
        {text.slice(a, b)}
      </span>,
    );
    at = b;
  });
  if (at < text.length) parts.push(<span key="end">{text.slice(at)}</span>);
  return <>{parts}</>;
}

export function RolePicker({ catalogue, value, onChange, onPick, onSubmit, placeholder }: Props) {
  const [open, setOpen] = useState(false);
  /** The whole menu was asked for ("Browse"), whatever is typed. */
  const [browsing, setBrowsing] = useState(false);
  const [active, setActive] = useState(0);
  const listId = useId();
  const inputRef = useRef<HTMLInputElement>(null);

  const roles = useMemo(() => (catalogue ? searchable(catalogue) : []), [catalogue]);
  const categoryNames = useMemo(
    () => Object.fromEntries((catalogue?.categories ?? []).map((c) => [c.id, c.name])),
    [catalogue],
  );
  const text = value.trim();
  const matches = useMemo(() => searchRoles(value, roles, categoryNames, 8), [value, roles, categoryNames]);
  const showMatches = !browsing && text.length > 0 && matches.length > 0;
  /** Typed something no role matches: Enter reads it as a sentence. */
  const unmatched = !browsing && text.length > 0 && matches.length === 0;
  /** Enter picks the highlighted role (rather than reading the sentence). */
  const picking = showMatches || browsing || text.length === 0;

  const rows: Row[] = useMemo(() => {
    if (showMatches) return matches.map((m) => ({ kind: "role", key: m.role.id, role: m.role, match: m }));
    const out: Row[] = [];
    for (const c of catalogue?.categories ?? []) {
      const inCat = roles
        .filter((r) => r.category === c.id)
        .sort((a, b) => b.postings - a.postings || a.name.localeCompare(b.name));
      if (!inCat.length) continue;
      out.push({ kind: "header", key: `h:${c.id}`, label: c.name });
      out.push(...inCat.map((r): Row => ({ kind: "role", key: r.id, role: r })));
    }
    return out;
  }, [showMatches, matches, roles, catalogue]);
  const options = rows.filter((r): r is Extract<Row, { kind: "role" }> => r.kind === "role");
  const optionId = (key: string) => `${listId}-${key}`;
  const activeKey = open && picking ? options[active]?.key : undefined;

  // Keep the highlighted role in view while moving through a long menu.
  useEffect(() => {
    if (activeKey) document.getElementById(optionId(activeKey))?.scrollIntoView({ block: "nearest" });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeKey]);

  const choose = (roleId: string) => {
    setOpen(false);
    setBrowsing(false);
    onPick(roleId);
  };

  const onKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (!open) {
        setOpen(true);
        setActive(0);
        return;
      }
      const step = e.key === "ArrowDown" ? 1 : -1;
      setActive((i) => (options.length ? (i + step + options.length) % options.length : 0));
    } else if (e.key === "Enter") {
      e.preventDefault();
      const picked = open && picking ? options[active] : undefined;
      if (picked) choose(picked.role.id);
      else if (text) {
        setOpen(false);
        onSubmit();
      }
    } else if (e.key === "Escape") {
      setOpen(false);
      setBrowsing(false);
    }
  };

  const heading = showMatches
    ? `Closest roles to “${text}”`
    : unmatched
      ? `No role matches “${text}” — press Enter to read it as a sentence, or pick from all ${catalogue?.roles.length ?? ""} roles`
      : `All ${catalogue?.roles.length ?? ""} roles, by category`;

  return (
    <div className="relative min-w-0 flex-1">
      <div className="relative">
        <input
          ref={inputRef}
          value={value}
          role="combobox"
          aria-expanded={open}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={activeKey ? optionId(activeKey) : undefined}
          onChange={(e) => {
            onChange(e.target.value);
            setBrowsing(false);
            setOpen(true);
            setActive(0);
          }}
          onFocus={() => setOpen(true)}
          onBlur={() => {
            setOpen(false);
            setBrowsing(false);
          }}
          onKeyDown={onKey}
          placeholder={placeholder}
          className="w-full rounded-xl border border-line bg-surface py-3 pl-4 pr-28 text-sm text-ink outline-none focus:border-brand"
        />
        <button
          type="button"
          tabIndex={-1}
          aria-label="Browse every role"
          onMouseDown={(e) => {
            e.preventDefault();
            if (open && !showMatches) {
              setOpen(false);
              setBrowsing(false);
            } else {
              setBrowsing(true);
              setOpen(true);
              setActive(0);
              inputRef.current?.focus();
            }
          }}
          className="absolute right-1.5 top-1/2 inline-flex -translate-y-1/2 items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-medium text-ink-soft hover:bg-surface-sunken hover:text-ink"
        >
          Browse <Icon name={open && !showMatches ? "chevronUp" : "chevronDown"} size={13} />
        </button>
      </div>

      {open && catalogue && (
        <div
          className="absolute left-0 right-0 z-30 mt-2 overflow-hidden rounded-xl border border-line bg-surface shadow-[0_16px_48px_rgba(22,59,39,0.14)]"
          onMouseDown={(e) => e.preventDefault()}
        >
          <div className="flex items-center justify-between gap-3 border-b border-line px-3 py-2 text-[11px] text-ink-faint">
            <span className="min-w-0 truncate">{heading}</span>
            <span className="hidden shrink-0 sm:inline">
              {picking ? "↑↓ to move · Enter to pick" : "Enter reads your sentence"}
            </span>
          </div>
          <ul id={listId} role="listbox" aria-label="Roles" className="max-h-80 overflow-y-auto py-1">
            {rows.map((row) => {
              if (row.kind === "header") {
                return (
                  <li
                    key={row.key}
                    role="presentation"
                    className="sticky top-0 z-10 bg-surface-sunken px-3 py-1 text-[11px] font-medium text-ink-soft"
                  >
                    {row.label}
                  </li>
                );
              }
              const index = options.findIndex((o) => o.key === row.key);
              const isActive = row.key === activeKey;
              const r = row.role;
              return (
                <li
                  key={row.key}
                  id={optionId(row.key)}
                  role="option"
                  aria-selected={isActive}
                  onMouseEnter={() => setActive(index)}
                  onClick={() => choose(r.id)}
                  className={`flex cursor-pointer items-center gap-3 px-3 py-2 ${isActive ? "bg-brand-soft" : "hover:bg-surface-sunken"}`}
                  title={r.summary}
                >
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm text-ink">
                      <Highlighted text={r.name} ranges={row.match?.highlight ?? []} />
                    </span>
                    {showMatches && (
                      <span className="block truncate text-xs text-ink-soft">{row.match?.why ?? r.summary}</span>
                    )}
                  </span>
                  <span className="shrink-0 text-[11px] tabular-nums text-ink-faint">
                    {r.postings ? `${r.postings} posting${r.postings === 1 ? "" : "s"}` : ""}
                  </span>
                </li>
              );
            })}
          </ul>
          {text && (
            <button
              type="button"
              onClick={() => {
                setOpen(false);
                setBrowsing(false);
                onSubmit();
              }}
              className="flex w-full items-center gap-2 border-t border-line px-3 py-2.5 text-left text-xs text-ink-soft hover:bg-surface-sunken"
            >
              <Icon name="search" size={13} className="text-brand" />
              <span className="truncate">Read “{text}” as a sentence, with its stack, deadline and hours</span>
            </button>
          )}
        </div>
      )}
    </div>
  );
}
