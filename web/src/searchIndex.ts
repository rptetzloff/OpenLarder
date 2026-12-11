// The live index (routers/search_index.py): head terms for the letters
// typed so far, each with a few recipes under it.

export interface IndexEntry {
  recipe_id: string;
  label: string;
  source_title: string;
  page: string | null;
}

export interface IndexGroup {
  term: string;
  term_kind: "ingredient" | "word" | "book";
  // The ingredient or the source; a word has none.
  id: string | null;
  // An ingredient found by another name it goes by: that name.
  also: string | null;
  recipes: number;
  entries: IndexEntry[];
}

export interface LiveIndexFound {
  groups: IndexGroup[];
  total: number;
}

export const MIN_LETTERS = 2;

// What's typed as the server reads it: spaces at the ends gone, runs of
// them one.
export function tidy(typed: string): string {
  return typed.trim().split(/\s+/).join(" ");
}

export async function liveIndex(q: string, signal: AbortSignal): Promise<LiveIndexFound> {
  const res = await fetch(`/api/search/index?${new URLSearchParams({ q })}`, { signal });
  if (!res.ok) throw new Error("The index didn't load.");
  return res.json();
}

// A head term in three parts, the middle the letters typed: for the mark.
// The place they begin a word, before a place inside one.
export function marked(term: string, typed: string): [string, string, string] {
  const low = term.toLowerCase();
  const want = typed.toLowerCase();
  if (!want || low.length !== term.length) return [term, "", ""];
  let at = -1;
  for (let i = low.indexOf(want); i !== -1; i = low.indexOf(want, i + 1)) {
    if (at === -1) at = i;
    if (i === 0 || !/[\p{L}\p{N}]/u.test(low[i - 1])) {
      at = i;
      break;
    }
  }
  if (at === -1) return [term, "", ""];
  return [term.slice(0, at), term.slice(at, at + want.length), term.slice(at + want.length)];
}
