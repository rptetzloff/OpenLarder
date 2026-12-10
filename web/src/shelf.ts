import type { BookChoice } from "./books";

// Your shelves (routers/shelf.py): the books you own, and which edition, the
// books you've ordered and the books you want; several shelves, named, each
// shared with household groups as a larder list is (Ray, 2026-12-06).

export type ShelfState = "have" | "ordered" | "want";

// What each state is called, in the order a book goes through them.
export const STATES: { state: ShelfState; label: string }[] = [
  { state: "want", label: "Want" },
  { state: "ordered", label: "Ordered" },
  { state: "have", label: "Have" },
];

export interface GroupRef {
  id: string;
  name: string;
}

export interface ShelfBook {
  id: string;
  kind: string;
  host: string | null;
  title: string;
  subtitle: string | null;
  // ISBNdb's, shown in place of ours (books.ts, shownTitle).
  isbndb_title?: string | null;
  isbndb_subtitle?: string | null;
  authors: string[];
  // From ISBNdb, accepted by a moderator (isbndb_authors.py).
  isbndb_authors?: string[];
  cover_url: string | null;
  // That cover's color (cover_colors.py), where it has been taken.
  cover_color?: string | null;
  editions: number;
  recipes: number;
  private: boolean;
  edition_id: string | null;
  edition_year: number | null;
  edition_isbn13: string | null;
  state: ShelfState;
  added_at: string;
}

export interface Shelf {
  id: string;
  name: string;
  position: number;
  books: ShelfBook[];
  // Yours, or shared with you by its owner.
  mine: boolean;
  owner_name: string | null;
  // Whether you may change what's on it.
  editable: boolean;
  // The groups it's shared with: all of them for its owner, the ones
  // you're in otherwise.
  shared_with: GroupRef[];
}

export interface Shelves {
  // Yours in your order, then those shared with you.
  shelves: Shelf[];
  // Your groups, to share a shelf with.
  groups: GroupRef[];
}

// A shelf you see, and the book on it, or not.
export interface BookOnShelf {
  shelf_id: string;
  name: string;
  mine: boolean;
  owner_name: string | null;
  editable: boolean;
  state: ShelfState | null;
  edition_id: string | null;
}

export interface OnShelf {
  source_id: string;
  // Every shelf you see, yours first.
  shelves: BookOnShelf[];
}

// What a shelf is called where it might be someone else's: "Kitchen", or
// "Ann's Kitchen".
export function shelfName(s: { name: string; mine: boolean; owner_name: string | null }): string {
  return s.mine ? s.name : `${s.owner_name ?? "Someone"}'s ${s.name}`;
}

async function failed(res: Response): Promise<never> {
  const body = await res.json().catch(() => ({}));
  throw new Error(typeof body.detail === "string" ? body.detail : "That didn't work. Try again.");
}

async function send<T>(url: string, method: string, body?: unknown): Promise<T> {
  const res = await fetch(url, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) await failed(res);
  return res.status === 204 ? (undefined as T) : res.json();
}

export const myShelves = (books = true) =>
  send<Shelves>(books ? "/api/shelf" : "/api/shelf?books=false", "GET");
export const onShelf = (sourceId: string) => send<OnShelf>(`/api/shelf/${sourceId}`, "GET");

export const addShelf = (name: string) => send<Shelf>("/api/shelf/shelves", "POST", { name });
export const renameShelf = (id: string, name: string) =>
  send<Shelf>(`/api/shelf/shelves/${id}`, "PATCH", { name });
export const removeShelf = (id: string) => send<void>(`/api/shelf/shelves/${id}`, "DELETE");
export const shareShelf = (id: string, groups: string[]) =>
  send<Shelf>(`/api/shelf/shelves/${id}/groups`, "PUT", { groups });
// Your shelves in this order, every one of them.
export const orderShelves = (ids: string[]) =>
  send<Shelves>("/api/shelf/shelves", "PUT", { shelves: ids });

// A book onto a shelf, as had, ordered or wanted, with the edition if said
// (a wanted one takes none); with no shelf said, onto your first, made if
// you have none.
export function putOnShelf(
  sourceId: string,
  editionId: string | null,
  state: ShelfState = "have",
  shelfId?: string,
): Promise<OnShelf> {
  const body = { edition_id: state === "want" ? null : editionId, state };
  return shelfId
    ? send<OnShelf>(`/api/shelf/shelves/${shelfId}/books/${sourceId}`, "PUT", body)
    : send<OnShelf>(`/api/shelf/${sourceId}`, "POST", body);
}

export const takeOffShelf = (shelfId: string, sourceId: string) =>
  send<void>(`/api/shelf/shelves/${shelfId}/books/${sourceId}`, "DELETE");

export interface Moved {
  moved: number;
  already: number;
}
// Books from one shelf to another you may change, each as it was.
export const moveBooks = (from: string, sources: string[], to: string) =>
  send<Moved>(`/api/shelf/shelves/${from}/move`, "POST", { sources, to });

// One ISBN of a batch pasted on Your shelves (routers/shelf.py).
export type IsbnOutcome = "added" | "already" | "new" | "waiting" | "not_found" | "which";
export interface ShelvedByIsbn {
  isbn13: string;
  outcome: IsbnOutcome;
  source_id: string | null;
  title: string | null;
  // Which shelf it's on, and as what: for "already", where it was and what
  // it stayed.
  shelf_id: string | null;
  shelf_name: string | null;
  state: ShelfState | null;
  // For "which": the books a split work became, to choose from.
  choices: BookChoice[];
}

export const shelveByIsbn = (
  isbn: string,
  state: ShelfState,
  shelfId: string | null,
  into: string | null = null,
) => send<ShelvedByIsbn>("/api/shelf/isbn", "POST", { isbn, state, shelf_id: shelfId, into });

// The ISBNs in what was pasted, once each, in order: ten or thirteen
// digits (an ISBN-10 may end in X), with or without hyphens, anywhere in a
// line, so a list with titles beside them works too.
export function isbnsIn(text: string): string[] {
  const found = (text.match(/[0-9][0-9-]{8,16}[0-9Xx]/g) ?? [])
    .map((s) => s.replace(/-/g, "").toUpperCase())
    .filter((s) => /^(\d{9}[\dX]|\d{13})$/.test(s));
  return [...new Set(found)];
}

// Books checked in the Sources list or search's results, put on a shelf at
// once (routers/shelf.py). What isn't a book you can see is skipped, and
// counted.
export const MAX_TICKED = 500;
export interface ShelvedTicked {
  added: number;
  already: number;
  skipped: number;
  shelf_id: string;
  shelf_name: string;
}

export const shelveTicked = (sources: string[], state: ShelfState, shelfId: string | null) =>
  send<ShelvedTicked>("/api/shelf/chosen", "POST", { sources, state, shelf_id: shelfId });
