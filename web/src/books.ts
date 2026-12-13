import type { Review } from "./review";
// What /api/sources returns, and adding a book by ISBN.

import type { BuyLink } from "./buying";
import type { Listed } from "./ingredients";
import type { Tag } from "./tags";

export interface BookSummary {
  id: string;
  kind: "book" | "website" | "magazine" | "newspaper" | "tv_show" | "podcast" | "video_channel" | "social" | "packaging" | "family";
  // A website's, as "smittenkitchen.com".
  host: string | null;
  title: string;
  subtitle: string | null;
  // ISBNdb's, shown in place of ours on the site's pages (isbndb_titles.py);
  // null where ours is shown. With a title, the subtitle is ISBNdb's too.
  isbndb_title?: string | null;
  isbndb_subtitle?: string | null;
  authors: string[];
  // Names from ISBNdb a moderator accepted, shown after ours on the site's
  // pages (isbndb_authors.py).
  isbndb_authors?: string[];
  cover_url: string | null;
  // That cover's color (cover_colors.py), where it has been taken.
  cover_color?: string | null;
  editions: number;
  recipes: number;
  // A family collection only its owner sees.
  private: boolean;
  // When it was first published: its earliest edition's year.
  year: number | null;
}

export interface Edition {
  id: string;
  title: string | null;
  isbn13: string | null;
  publisher: string | null;
  published_year: number | null;
  // What to show in place of those two, ISBNdb's where a person hasn't set
  // ours (isbndb_titles.py); null where ours are shown.
  shown_publisher?: string | null;
  shown_published_year?: number | null;
  // ISBNdb's page count, binding and, for one not in English, its
  // language (isbndb_titles.facts); we record none of these.
  isbndb_pages?: number | null;
  isbndb_binding?: string | null;
  isbndb_language?: string | null;
  cover_url: string | null;
  // The covers it could show, and a moderator's choice of them, none for the
  // usual: Hardcover's where it has one, else Open Library's
  // (edition_covers.py).
  open_library_cover_url: string | null;
  hardcover_cover_url: string | null;
  // ISBNdb's, on the site's own pages only (isbndb.py).
  isbndb_cover_url: string | null;
  cover_choice: CoverChoice;
  open_library_url: string | null;
  // Where to buy it; none until an affiliate ID is set.
  buy: BuyLink[];
}

// The title and subtitle a page shows: ISBNdb's in place of ours where the
// API gives one (isbndb_titles.py), else ours.
export function shownTitle(b: {
  title: string;
  subtitle: string | null;
  isbndb_title?: string | null;
  isbndb_subtitle?: string | null;
}): { title: string; subtitle: string | null } {
  return b.isbndb_title
    ? { title: b.isbndb_title, subtitle: b.isbndb_subtitle ?? null }
    : { title: b.title, subtitle: b.subtitle };
}

// Keep our title on the book's pages rather than ISBNdb's, or show ISBNdb's
// again (routers/sources.py keep_title).
export const keepTitle = async (sourceId: string, kept: boolean) =>
  sent(
    await fetch(`/api/sources/${sourceId}/title-kept`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ kept }),
    }),
  );

// Stop showing a name from ISBNdb a moderator accepted (isbndb_authors.py).
export const hideIsbndbAuthor = async (sourceId: string, name: string) =>
  sent(
    await fetch(`/api/sources/${sourceId}/isbndb-authors/hidden`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    }),
  );

// Who a book is by, as a list shows it: ours, then names from ISBNdb a
// moderator accepted.
export const shownAuthors = (b: { authors: string[]; isbndb_authors?: string[] }) => [
  ...b.authors,
  ...(b.isbndb_authors ?? []),
];

// An edition's publisher and year as shown: ISBNdb's where the API gives
// them, else ours.
export const shownPublisher = (e: Edition) => e.shown_publisher ?? e.publisher;
export const shownYear = (e: Edition) => e.shown_published_year ?? e.published_year;

export type CoverChoice = "isbndb" | "open_library" | "hardcover" | "none" | null;

async function sent(res: Response): Promise<void> {
  if (res.ok) return;
  const body = await res.json().catch(() => ({}));
  throw new Error(typeof body.detail === "string" ? body.detail : "That didn't work. Try again.");
}

// A moderator's choice of an edition's cover (routers/covers.py).
export const chooseCover = async (editionId: string, choice: CoverChoice) =>
  sent(
    await fetch(`/api/editions/${editionId}/cover`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ choice }),
    }),
  );

// Ask Hardcover again about a book's editions.
export const askHardcover = async (sourceId: string) =>
  sent(await fetch(`/api/sources/${sourceId}/covers/hardcover`, { method: "POST" }));

export interface Book {
  id: string;
  kind: "book" | "website" | "magazine" | "newspaper" | "tv_show" | "podcast" | "video_channel" | "social" | "packaging" | "family";
  host: string | null;
  // A website behind a subscription: linked, never copied.
  paywalled: boolean;
  // Ours, which the edit form changes; isbndb_title is what pages show in
  // its place, with its subtitle, where there's one (isbndb_titles.py).
  title: string;
  subtitle: string | null;
  isbndb_title?: string | null;
  isbndb_subtitle?: string | null;
  // Ours is kept, set or chosen by a person; and ISBNdb's, held back for it,
  // for the edit form to offer (site's pages only).
  title_kept?: boolean;
  isbndb_held_back?: string | null;
  open_library_url: string | null;
  // credited_as is what's stored (the edit form's); name is what to show.
  credits: { author_id: string; credited_as: string; name: string; role: string }[];
  // Names from ISBNdb a moderator accepted, shown after the credits on the
  // site's pages; never in them (isbndb_authors.py).
  isbndb_authors?: string[];
  // The publisher's description from ISBNdb: paragraphs between blank
  // lines, a list's items a line each (isbndb.synopsis).
  isbndb_synopsis?: string | null;
  editions: Edition[];
  // pages: one per edition it is in, newest first; null = not recorded.
  // issue: a magazine's or newspaper's recipe's issue; pages then its page.
  // episode and at: a show's recipe's episode, and the time in it.
  // Its tags, which every recipe in it has too.
  tags: Tag[];
  recipes: {
    id: string;
    title: string;
    // The chapter or section it's in, as the book names it.
    chapter: string | null;
    pages: (string | null)[];
    issue: string | null;
    episode: string | null;
    at: string | null;
    // A book's recipe: its page in each edition it's in (null, not recorded).
    editions: { edition_id: string; page: string | null }[];
    // The first of its ingredient lines, and how many there are.
    lines: string[];
    line_count: number;
    // Another recipe here uses it as a component.
    component: boolean;
    // published, or (for its maker and moderators) waiting or sent back.
    review: Review;
    // Its average and how many rated it; and its place among the source's
    // rated recipes, best first (routers/ratings.py). Null, not rated.
    spoons: number | null;
    ratings: number;
    rated_place: number | null;
  }[];
  // What its recipes need, counted: how many need nothing special, and
  // the things most of the rest need. Null until half the recipes have
  // theirs recorded (routers/sources.py: equipment_known).
  asks_for: {
    nothing_special: number;
    equipment: { id: string; name: string; recipes: number }[];
  } | null;
  // A magazine's or newspaper's issues, newest first.
  issues: { id: string; label: string; published_on: string | null }[];
  // A family collection only its owner sees; and whether you may add to and
  // change it.
  private: boolean;
  editable: boolean;
  // published, or (for its maker and moderators) pending or returned, with
  // the moderator's note; and whether you may change its details and tags.
  review: Review;
  review_note: string | null;
  details_editable: boolean;
  tags_editable: boolean;
  // A family collection's: whose it is, whether you may rename, delete or
  // share it, and the groups it's shared with (every one for its owner; the
  // ones you're in otherwise).
  owner_name: string | null;
  manageable: boolean;
  shared_with: { id: string; name: string }[];
  // A TV show's, podcast's or video channel's episodes, in order.
  episodes: {
    id: string;
    name: string;
    season: number | null;
    number: number | null;
    title: string | null;
    url: string | null;
    aired_on: string | null;
  }[];
  // The ingredients its recipes use most, with how many recipes use each.
  ingredients: { id: string; name: string; recipes: number }[];
  // Its top rated recipes, best first; none until three are rated, some well.
  top_rated: Listed[];
}

// One of the books an ISBN may be an edition of, where Open Library's work
// for it has been split here (book_split.py): asked, and answered with
// `into`. Its editions, "publisher · year · ISBN", tell it from the others.
export interface BookChoice {
  id: string;
  title: string;
  subtitle: string | null;
  editions: string[];
}

// Resolves to the book's ID, whether it was added now or was already here
// (`existing`), or to the books it may be of (`choices`, with the question
// to ask), or to `unknown`, the server's words when neither ISBNdb nor Open
// Library has the ISBN (the page then offers to add it by hand); or rejects
// with a reason to show beside the field.
export async function addByIsbn(
  isbn: string,
  into: string | null = null,
): Promise<
  { id: string; existing: boolean } | { asked: string; choices: BookChoice[] } | { unknown: string }
> {
  const res = await fetch("/api/sources", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ isbn, into }),
  });
  const body = await res.json().catch(() => ({}));
  if (res.status === 201) return { id: body.id, existing: false };
  if (res.status === 409 && body.detail?.source_id) return { id: body.detail.source_id, existing: true };
  if (res.status === 409 && body.detail?.choices) return { asked: body.detail.message, choices: body.detail.choices };
  if (res.status === 404) return { unknown: reason(body) };
  throw new Error(reason(body));
}

// The server's reason: a sentence, or {message} (someone else's book that's
// waiting for review is named but not linked).
function reason(body: { detail?: unknown }): string {
  const detail = body.detail as string | { message?: string } | undefined;
  if (typeof detail === "string") return detail;
  return detail?.message ?? "That didn't work. Try again.";
}

// A book neither ISBNdb nor Open Library knows, from its title and authors.
// A contributor's waits for review.
export async function addManually(
  title: string,
  authors: string[],
  year: number | null,
  isbn: string,
): Promise<{ id: string; existing: boolean }> {
  const res = await fetch("/api/sources/manual", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ title, authors, year, isbn: isbn.trim() || null }),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(reason(body));
  return body;
}

// What linking a book to Open Library would do; see routers/sources.py.
export interface LinkPreview {
  open_library_url: string | null;
  title: string;
  subtitle: string | null;
  edition: {
    title: string | null;
    isbn13: string | null;
    publisher: string | null;
    published_year: number | null;
    cover_url: string | null;
    open_library_url: string;
    step: "fill" | "add";
    fills_isbn13: string | null;
  } | null;
  authors: {
    name: string;
    open_library_url: string;
    outcome: "linked" | "link" | "add" | "unmatched";
    credited_as: string | null;
  }[];
  problem: string | null;
}

async function post(path: string, reference: string) {
  const res = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ reference }),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "That didn't work.");
  return body;
}

export async function previewLink(bookId: string, reference: string): Promise<LinkPreview> {
  return post(`/api/sources/${bookId}/open-library/preview`, reference);
}

export async function linkToOpenLibrary(bookId: string, reference: string): Promise<void> {
  await post(`/api/sources/${bookId}/open-library`, reference);
}

// What the edit form sends: credits in order, each naming an author already
// credited or (author_id null) a new name; editions left out are unchanged.
export interface BookIn {
  title: string;
  subtitle: string;
  credits: { author_id: string | null; name: string; role: string }[];
  editions: { id: string; title: string; publisher: string; published_year: number | null }[];
  // A website's only.
  paywalled?: boolean;
}

export async function saveBook(bookId: string, body: BookIn): Promise<void> {
  const res = await fetch(`/api/sources/${bookId}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    const out = await res.json().catch(() => ({}));
    throw new Error(typeof out.detail === "string" ? out.detail : "That didn't save. Try again.");
  }
}

// Suggest a change to a published source's details, for a moderator to
// apply (routers/proposals.py).
export async function proposeBookChange(
  bookId: string,
  body: BookIn & { reason: string | null },
): Promise<void> {
  const res = await fetch(`/api/sources/${bookId}/proposals`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    const out = await res.json().catch(() => ({}));
    throw new Error(typeof out.detail === "string" ? out.detail : "That didn't send. Try again.");
  }
}

// Merging one book into another (book_merge.py): what would move, and doing it.
export interface MergePlan {
  editions: number;
  recipes: number;
  credits: number;
  same_titles: string[];
}

export async function mergePlan(bookId: string, into: string): Promise<MergePlan> {
  const res = await fetch(`/api/sources/${bookId}/merge?into=${into}`);
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "That didn't work.");
  return body;
}

export async function mergeBook(bookId: string, into: string): Promise<string> {
  const res = await fetch(`/api/sources/${bookId}/merge`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ into }),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "That didn't merge.");
  return body.id;
}

// Splitting editions off into a book of their own (book_split.py): what
// would move, and the recipes in both for the moderator to choose for.
export interface SplitPlan {
  going: number;
  staying: number;
  shared: { id: string; title: string; going: string[]; staying: string[] }[];
  shelved: number;
}

export async function splitPlan(bookId: string, editions: string[]): Promise<SplitPlan> {
  const query = new URLSearchParams(editions.map((e) => ["edition", e]));
  const res = await fetch(`/api/sources/${bookId}/split?${query}`);
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "That didn't work.");
  return body;
}

export async function splitBook(
  bookId: string,
  editions: string[],
  title: string,
  moving: string[],
): Promise<string> {
  const res = await fetch(`/api/sources/${bookId}/split`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ editions, title, moving }),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "That didn't split.");
  return body.id;
}

// A few books with every word of q in the title, subtitle or a credited
// name, for type-to-find pickers.
export async function findBooks(q: string, limit = 8): Promise<BookSummary[]> {
  return (await listSources(q, 0, limit)).sources;
}

// A page of sources, narrowed by q; total is how many match in all.
export interface CuisineCount {
  id: string;
  name: string;
  sources: number;
}

// Which books, of yours or not: every source when "".
export type MineChoice = "" | "have" | "lacking" | "unshelved";

export async function listSources(
  q: string,
  offset = 0,
  limit?: number,
  // "recent": newest added first, for the front page; "recipes": the most
  // recipes first; "oldest" and "newest": by when first published; by
  // title otherwise.
  sort?: "recent" | "recipes" | "oldest" | "newest",
  // Only these kinds; every kind when empty.
  kinds: string[] = [],
  // Only sources with at least this many recipes; all of them when 0.
  minRecipes = 0,
  // Only those first published in this decade (1960 for the 1960s).
  decade: number | null = null,
  // Only those tagged with this cuisine (its tag's id).
  cuisine: string | null = null,
  // Only the books you have, on your shelves and those shared with you;
  // or those you don't have ("lacking", wanted and ordered ones too); or
  // those on none of your shelves ("unshelved").
  mine: MineChoice = "",
  // With mine, only those on these shelves; all of yours when empty.
  shelves: string[] = [],
): Promise<{
  sources: BookSummary[];
  total: number;
  kinds: Record<string, number>;
  // How many in each decade, keyed "1960".
  decades: Record<string, number>;
  // The cuisines sources are tagged with, the most first.
  cuisines: CuisineCount[];
}> {
  const query = new URLSearchParams({ q });
  if (minRecipes) query.set("min_recipes", String(minRecipes));
  if (decade !== null) query.set("decade", String(decade));
  if (cuisine !== null) query.set("cuisine", cuisine);
  if (mine === "have") query.set("mine", "true");
  if (mine === "lacking") query.set("not_mine", "have");
  if (mine === "unshelved") query.set("not_mine", "shelf");
  if (mine) for (const id of shelves) query.append("shelf_list", id);
  if (offset) query.set("offset", String(offset));
  if (limit) query.set("limit", String(limit));
  if (sort) query.set("sort", sort);
  for (const kind of kinds) query.append("kind", kind);
  const res = await fetch(`/api/sources?${query}`);
  if (!res.ok) throw new Error("The sources couldn't be loaded.");
  return res.json();
}

// One way the book here differs from Open Library now; for a cover, ours
// and theirs are image addresses.
export interface Difference {
  key: string;
  label: string;
  ours: string | null;
  theirs: string | null;
  cover: boolean;
}

export async function checkOpenLibrary(
  bookId: string,
): Promise<{ open_library_url: string; differences: Difference[] }> {
  const res = await fetch(`/api/sources/${bookId}/open-library/check`, { method: "POST" });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "That didn't work.");
  return body;
}

// Takes the ticked differences; resolves to how many, and what still differs.
export async function takeFromOpenLibrary(
  bookId: string,
  keys: string[],
): Promise<{ taken: number; differences: Difference[] }> {
  const res = await fetch(`/api/sources/${bookId}/open-library/take`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ keys }),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "That didn't work.");
  return body;
}

// A website as a source: the one already here for that site, or a new one.
export async function addWebsite(
  address: string,
  name: string,
  paywalled: boolean,
  authors: string[] = [],
): Promise<{ id: string; existing: boolean }> {
  const res = await fetch("/api/sources/websites", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ address, name: name || null, paywalled, authors }),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "That didn't work.");
  return body;
}

// A magazine or newspaper as a source: the one already here, or a new one.
export async function addPeriodical(
  kind: "magazine" | "newspaper",
  title: string,
  authors: string[] = [],
): Promise<{ id: string; existing: boolean }> {
  const res = await fetch("/api/sources/periodicals", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ kind, title, authors }),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "That didn't work.");
  return body;
}

// A TV show, podcast or video channel as a source: the one already here,
// or a new one.
export async function addShow(
  kind: "tv_show" | "podcast" | "video_channel",
  title: string,
  authors: string[] = [],
): Promise<{ id: string; existing: boolean }> {
  const res = await fetch("/api/sources/shows", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ kind, title, authors }),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "That didn't work.");
  return body;
}

// A social media account, or a product whose packaging prints recipes.
export async function addNamed(
  kind: "social" | "packaging",
  title: string,
  authors: string[] = [],
): Promise<{ id: string; existing: boolean }> {
  const res = await fetch(`/api/sources/${kind}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ title, authors }),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "That didn't work.");
  return body;
}

// A family collection of yours. private: only you see it (only an admin can
// add a public one for now); acknowledged: the form's tick box.
export async function addFamily(
  title: string,
  isPrivate: boolean,
  acknowledged: boolean,
): Promise<{ id: string; existing: boolean }> {
  const res = await fetch("/api/sources/family", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ title, private: isPrivate, acknowledged }),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "That didn't work.");
  return body;
}

// Rename a family collection.
export async function renameFamily(id: string, title: string): Promise<void> {
  const res = await fetch(`/api/sources/${id}/family`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ title }),
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : "That didn't work.");
  }
}

// Delete a family collection and its recipes.
export async function removeFamily(id: string): Promise<void> {
  const res = await fetch(`/api/sources/${id}`, { method: "DELETE" });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : "That didn't work.");
  }
}

export const SHOWS = ["tv_show", "podcast", "video_channel"];

// What a kind of source is called in a sentence: "this magazine".
export const KIND_NAMES: Record<string, string> = {
  book: "book",
  website: "website",
  magazine: "magazine",
  newspaper: "newspaper",
  tv_show: "TV show",
  podcast: "podcast",
  video_channel: "video channel",
  social: "social media account",
  packaging: "product",
  family: "family collection",
};

// How many sources one search takes (routers/search.py: MAX_SOURCES).
export const MAX_SEARCHED_SOURCES = 10;

// A kind of source in the plural, as a heading says it: "Books", "TV shows".
export function kindPlural(kind: string): string {
  const name = KIND_NAMES[kind] ?? "source";
  return `${name[0].toUpperCase()}${name.slice(1)}s`;
}

// An issue as people say it: one named by its date ("2024-09-18", as a
// newspaper's is) in words, "September 18, 2024"; any other as named.
export function issueName(label: string): string {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(label)) return label;
  const [y, m, d] = label.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(undefined, { dateStyle: "long" });
}
