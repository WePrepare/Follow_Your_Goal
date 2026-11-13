/**
 * Which roles match what a student is typing (2026-11-14).
 *
 * The first-goal box takes either a role's name ("data an…") or a sentence
 * ("I want to be a backend developer working with Python"), so matching works
 * word by word: the filler words of a sentence are dropped, each remaining
 * word is matched against everything the catalogue knows about a role, and a
 * role that matches more of the words ranks first.
 *
 * Nothing here is a list of roles or skills. A role is matched by its own name,
 * the phrases the catalogue reads postings with (`phrases`), the titles real
 * postings used (`names_in_postings`), its areas, its category and its default
 * stack — so a role added to the catalogue is found without an edit here.
 *
 * Forgiving on purpose: the word being typed matches by prefix ("dev" →
 * developer), and a word of four letters or more survives one typo ("devloper"),
 * seven or more two.
 */

export interface SearchableRole {
  id: string;
  name: string;
  category: string;
  summary: string;
  postings: number;
  areas: { name: string; short: string }[];
  phrases?: string[];
  names_in_postings: string[];
  /** Names of the role's default stack options ("Python + FastAPI"). */
  stack_names?: string[];
}

export interface RoleMatch {
  role: SearchableRole;
  score: number;
  /** How many of the typed words this role matched. */
  matched: number;
  /** Character ranges of `role.name` to emphasise. */
  highlight: [number, number][];
  /** Why it matched, when the name alone does not say: "also called “SDE”". */
  why: string | null;
}

/** Words that carry no meaning about a role: the glue of a sentence. */
const FILLER = new Set(
  (
    "i im i'm me my want wanna would like love to be become becoming a an the as and or of in at on for with " +
    "into using use work working job jobs career role goal aim aiming plan planning someday get got good great " +
    "by month months week weeks hour hours day days year years per each hrs hr h"
  ).split(" "),
);

const FIELDS = {
  name: 1.0,
  phrase: 0.9,
  posted: 0.7,
  area: 0.45,
  category: 0.45,
  stack: 0.4,
  summary: 0.25,
} as const;
type Field = keyof typeof FIELDS;

export function normalise(text: string): string {
  return text
    .toLowerCase()
    .replace(/[^a-z0-9+#.\s]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function words(text: string): string[] {
  return normalise(text)
    .split(" ")
    .map((w) => w.replace(/^[.]+|[.]+$/g, ""))
    .filter(Boolean);
}

/** The meaningful words typed, and whether the last one is still being typed. */
export function queryWords(text: string): { tokens: string[]; partialLast: boolean } {
  const all = words(text);
  const typing = !/\s$/.test(text);
  const tokens = all.filter((w, i) => {
    if (/^\d+$/.test(w)) return false;
    if (!FILLER.has(w)) return true;
    // The word still being typed after a real one: "data an" is "data an(alyst)".
    const last = typing && i === all.length - 1 && w.length >= 2 && w.length <= 3;
    return last && all.slice(0, i).some((p) => !FILLER.has(p) && !/^\d+$/.test(p));
  });
  return { tokens, partialLast: tokens.length > 0 && typing && all[all.length - 1] === tokens[tokens.length - 1] };
}

/** Damerau-Levenshtein distance, stopping early once it exceeds `max`. */
export function editDistance(a: string, b: string, max = 2): number {
  if (Math.abs(a.length - b.length) > max) return max + 1;
  const d: number[][] = Array.from({ length: a.length + 1 }, (_, i) => [i, ...Array<number>(b.length).fill(0)]);
  for (let j = 1; j <= b.length; j++) d[0]![j] = j;
  for (let i = 1; i <= a.length; i++) {
    let rowMin = Infinity;
    for (let j = 1; j <= b.length; j++) {
      const cost = a[i - 1] === b[j - 1] ? 0 : 1;
      let v = Math.min(d[i - 1]![j]! + 1, d[i]![j - 1]! + 1, d[i - 1]![j - 1]! + cost);
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) v = Math.min(v, d[i - 2]![j - 2]! + 1);
      d[i]![j] = v;
      rowMin = Math.min(rowMin, v);
    }
    if (rowMin > max) return max + 1;
  }
  return d[a.length]![b.length]!;
}

/** How well one typed word matches one word of a role: 0 (not at all) to 1. */
export function wordMatch(token: string, word: string, partial: boolean): number {
  if (!token || !word) return 0;
  if (word === token) return 1;
  if (word.startsWith(token)) {
    // Flat, not by how much of the word was typed: "so" is as good a start of
    // "software" as of "soc", and the tie goes to what students pick more.
    if (token.length >= 2) return 0.8;
    return partial ? 0.6 : 0;
  }
  if (token.length >= 3 && word.includes(token)) return 0.45;
  if (token.length >= 4) {
    const max = token.length >= 7 ? 2 : 1;
    const whole = editDistance(token, word, max);
    // The word being typed is compared with the same length of the role's word.
    const prefix = partial && word.length > token.length ? editDistance(token, word.slice(0, token.length), max) : max + 1;
    if (Math.min(whole, prefix) <= max) return 0.55;
  }
  return 0;
}

interface Hit {
  value: number;
  field: Field;
  text: string;
}

function fieldsOf(role: SearchableRole, categoryName: string): [Field, string][] {
  return [
    ["name", role.name],
    ...(role.phrases ?? []).map((p): [Field, string] => ["phrase", p]),
    ...role.names_in_postings.map((p): [Field, string] => ["posted", p]),
    ...role.areas.flatMap((a): [Field, string][] => [["area", a.name], ["area", a.short]]),
    ["category", categoryName],
    ...(role.stack_names ?? []).map((s): [Field, string] => ["stack", s]),
    ["summary", role.summary],
  ];
}

function bestHit(token: string, partial: boolean, fields: [Field, string][]): Hit | null {
  let best: Hit | null = null;
  for (const [field, text] of fields) {
    words(text).forEach((w, i) => {
      const match = wordMatch(token, w, partial);
      // The role's name starting with what is typed is the strongest signal.
      const lead = field === "name" && i === 0 && match > 0 ? 0.1 : 0;
      const value = FIELDS[field] * match + lead;
      if (value > (best?.value ?? 0)) best = { value, field, text };
    });
  }
  return best;
}

/** A role's name without its bracketed abbreviation: "Software Engineer (SDE)" → "software engineer". */
function bareName(name: string): string {
  return normalise(name.replace(/\([^)]*\)/g, " "));
}

function nameHighlight(name: string, tokens: string[]): [number, number][] {
  const lower = name.toLowerCase();
  const ranges: [number, number][] = [];
  for (const t of tokens) {
    if (t.length < 2) continue;
    // A word start first ("de" in "Backend Developer" is Developer's, not backend's).
    const re = new RegExp(`(^|[^a-z0-9])(${t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")})`, "i");
    const m = re.exec(lower);
    // Only a word's start, or a longer fragment anywhere: "so" in "Associate"
    // is a coincidence, not the match.
    const start = m ? m.index + m[1]!.length : t.length >= 3 ? lower.indexOf(t) : -1;
    if (start >= 0) ranges.push([start, start + t.length]);
  }
  ranges.sort((a, b) => a[0] - b[0]);
  return ranges.reduce<[number, number][]>((out, r) => {
    const last = out[out.length - 1];
    if (last && r[0] <= last[1]) last[1] = Math.max(last[1], r[1]);
    else out.push([r[0], r[1]]);
    return out;
  }, []);
}

const WHY: Partial<Record<Field, (text: string) => string>> = {
  phrase: (t) => `also called “${t}”`,
  posted: (t) => `posted as “${t}”`,
  area: (t) => `interviews on ${t}`,
  stack: (t) => `default stack includes ${t}`,
  category: (t) => t,
};

/**
 * Roles ranked for what was typed: most typed words matched first, then the
 * strength of the match, then how often the placement portal posted the role.
 * Empty when nothing meaningful has been typed.
 */
export function searchRoles(
  query: string,
  roles: SearchableRole[],
  categoryNames: Record<string, string> = {},
  limit = 8,
): RoleMatch[] {
  const { tokens, partialLast } = queryWords(query);
  if (tokens.length === 0) return [];
  const phrase = tokens.join(" ");
  const out: RoleMatch[] = [];
  for (const role of roles) {
    const fields = fieldsOf(role, categoryNames[role.category] ?? role.category.replace(/_/g, " "));
    let score = 0;
    let matched = 0;
    let why: Hit | null = null;
    for (const [i, token] of tokens.entries()) {
      const hit = bestHit(token, partialLast && i === tokens.length - 1, fields);
      if (!hit || hit.value <= 0) continue;
      matched += 1;
      score += hit.value;
      if (hit.field !== "name" && hit.field !== "summary" && (!why || hit.value > why.value)) why = hit;
    }
    if (matched === 0) continue;
    // The whole thing typed is the start of the role's own name (strongest), one
    // of its phrases, or a title a posting used (weakest: joint postings name
    // several roles at once).
    const name = normalise(role.name);
    const phrases = (role.phrases ?? []).map(normalise);
    const posted = role.names_in_postings.map(normalise);
    // Exact words beat a prefix: "sde" is Software Engineer (SDE) before SDET,
    // "ml" is Machine Learning Engineer ("ml engineer") before MLOps.
    // An alias that STARTS with the typed word(s) ("ml engineer") is a name for
    // the role; one that only contains them ("cv ml") is a neighbour.
    const whole = (n: string) => ` ${n} `.includes(` ${phrase} `);
    const leads = (n: string) => n === phrase || n.startsWith(`${phrase} `);
    score += Math.max(
      whole(name) ? 2.5 : 0,
      phrases.some(leads) ? 2.3 : 0,
      name.startsWith(phrase) ? 1.8 : 0,
      phrases.some(whole) ? 1.6 : 0,
      phrases.some((n) => n.startsWith(phrase)) ? 1.0 : 0,
      // At a word's start ("embedded SOftware"), never mid-word ("asSOciate").
      ` ${name}`.includes(` ${phrase}`) ? 0.8 : 0,
      posted.some((n) => n.startsWith(phrase)) ? 0.5 : 0,
    );
    // A sentence that contains the role's whole name: "…a backend developer working with Python".
    const bare = bareName(role.name);
    if (tokens.length > 1 && bare.includes(" ") && ` ${phrase} `.includes(` ${bare} `)) score += 1.5;
    const highlight = nameHighlight(role.name, tokens);
    out.push({
      role,
      score,
      matched,
      highlight,
      why: why && highlight.length < tokens.length ? (WHY[why.field]?.(why.text) ?? null) : null,
    });
  }
  // Roles that match only a minority of the typed words, or far more weakly
  // than the best (a word in a description), are noise once others match well.
  const most = Math.max(0, ...out.map((m) => m.matched));
  const top = Math.max(0, ...out.map((m) => m.score));
  // Capped, so it only ever removes description-only matches (0.25 a word),
  // never a role matched by its name, aliases, areas or stack ("java" → every
  // role whose default stack is Java).
  const floor = Math.min(top * 0.25, FIELDS.summary + 0.05);
  return out
    .filter((m) => m.matched >= Math.max(1, Math.ceil(most / 2)) && m.score > floor)
    .sort((a, b) => b.score - a.score || b.matched - a.matched || b.role.postings - a.role.postings || a.role.name.localeCompare(b.role.name))
    .slice(0, limit);
}
