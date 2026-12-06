// Your shelf (routers/shelf.py): the books you own, and which edition, and
// the books you want (Ray, 2026-11-14); shared with household groups as a
// larder list is.

export type ShelfState = "have" | "want";

export interface GroupRef {
  id: string;
  name: string;
}

// A shelf shared with you, and whether a book is on it.
export interface OtherShelf {
  owner_id: string;
  owner_name: string | null;
  editable: boolean;
  // They have it; or they want it. Never both.
  on_shelf: boolean;
  wanted: boolean;
  edition_id: string | null;
}

export interface OnShelf {
  source_id: string;
  // You have it; or you want it. Never both.
  on_shelf: boolean;
  wanted: boolean;
  edition_id: string | null;
  others: OtherShelf[];
}

export interface ShelfBook {
  id: string;
  kind: string;
  host: string | null;
  title: string;
  subtitle: string | null;
  authors: string[];
  cover_url: string | null;
  editions: number;
  recipes: number;
  private: boolean;
  edition_id: string | null;
  edition_year: number | null;
  edition_isbn13: string | null;
  state: ShelfState;
  added_at: string;
}

export interface SharedShelf {
  owner_id: string;
  owner_name: string | null;
  // Whether you may change what's on it.
  editable: boolean;
  // The groups of yours it's shared through.
  through: GroupRef[];
  books: ShelfBook[];
}

export interface Shelf {
  books: ShelfBook[];
  // The groups yours is shared with, and your groups to choose from.
  shared_with: GroupRef[];
  groups: GroupRef[];
  shared: SharedShelf[];
}

async function failed(res: Response): Promise<never> {
  const body = await res.json().catch(() => ({}));
  throw new Error(typeof body.detail === "string" ? body.detail : "That didn't work. Try again.");
}

// Someone else's shelf, shared with you to change, or your own.
const whose = (owner?: string) => (owner ? `?owner=${owner}` : "");

export async function myShelf(): Promise<Shelf> {
  const res = await fetch("/api/shelf");
  if (!res.ok) await failed(res);
  return res.json();
}

export async function onShelf(sourceId: string): Promise<OnShelf> {
  const res = await fetch(`/api/shelf/${sourceId}`);
  if (!res.ok) await failed(res);
  return res.json();
}

// As a book had, with the edition if it's been said; or as one wanted,
// which takes no edition.
export async function putOnShelf(
  sourceId: string,
  editionId: string | null,
  owner?: string,
  state: ShelfState = "have",
): Promise<OnShelf> {
  const res = await fetch(`/api/shelf/${sourceId}${whose(owner)}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ edition_id: state === "want" ? null : editionId, state }),
  });
  if (!res.ok) await failed(res);
  return res.json();
}

export async function takeOffShelf(sourceId: string, owner?: string): Promise<void> {
  const res = await fetch(`/api/shelf/${sourceId}${whose(owner)}`, { method: "DELETE" });
  if (!res.ok) await failed(res);
}

export async function shareShelf(groups: string[]): Promise<Shelf> {
  const res = await fetch("/api/shelf/groups", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ groups }),
  });
  if (!res.ok) await failed(res);
  return res.json();
}

// One ISBN of a batch pasted on Your shelf (routers/shelf.py).
export type IsbnOutcome = "added" | "already" | "new" | "waiting" | "not_found";
export interface ShelvedByIsbn {
  isbn13: string;
  outcome: IsbnOutcome;
  source_id: string | null;
  title: string | null;
  // Had already, when the batch wanted it: left as had.
  had: boolean;
}

export async function shelveByIsbn(isbn: string, state: ShelfState): Promise<ShelvedByIsbn> {
  const res = await fetch("/api/shelf/isbn", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ isbn, state }),
  });
  if (!res.ok) await failed(res);
  return res.json();
}

// The ISBNs in what was pasted, once each, in order: ten or thirteen
// digits (an ISBN-10 may end in X), with or without hyphens, anywhere in a
// line, so a list with titles beside them works too.
export function isbnsIn(text: string): string[] {
  const found = (text.match(/[0-9][0-9-]{8,16}[0-9Xx]/g) ?? [])
    .map((s) => s.replace(/-/g, "").toUpperCase())
    .filter((s) => /^(\d{9}[\dX]|\d{13})$/.test(s));
  return [...new Set(found)];
}

// Books ticked in the Sources list or search's results, put on your shelf or
// your want list at once (routers/shelf.py). What isn't a book you can see
// is skipped, and counted.
export const MAX_TICKED = 500;
export interface ShelvedTicked {
  added: number;
  already: number;
  skipped: number;
}

export async function shelveTicked(sources: string[], state: ShelfState): Promise<ShelvedTicked> {
  const res = await fetch("/api/shelf/chosen", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ sources, state }),
  });
  if (!res.ok) await failed(res);
  return res.json();
}
