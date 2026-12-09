import type { Review } from "./review";
// What /api/recipes returns, and saving one.

import type { RecipeAllergen } from "./allergens";
import type { BuyLink } from "./buying";
import type { Swap } from "./substitutions";
import type { RecipeTag } from "./tags";

export interface RecipePage {
  edition_id: string;
  edition_title: string | null;
  isbn13: string | null;
  published_year: number | null;
  page: string | null;
  cover_url: string | null;
  // That cover's color (cover_colors.py), where it has been taken.
  cover_color?: string | null;
  // Where to buy this edition; none until an affiliate ID is set.
  buy: BuyLink[];
}

export interface Recipe {
  id: string;
  title: string;
  // The chapter or section of its book, as the book names it.
  chapter: string | null;
  // Its tags, and its source's (from_source).
  tags: RecipeTag[];
  source: {
    id: string;
    title: string;
    kind: "book" | "website" | "magazine" | "newspaper" | "tv_show" | "podcast" | "video_channel" | "social" | "packaging" | "family";
    // Who it credits, in order, as it prints them.
    credits: { author_id: string; credited_as: string; name: string }[];
    // Names from ISBNdb a moderator accepted, after ours, on the site's
    // pages (isbndb_authors.py).
    isbndb_authors?: string[];
  };
  pages: RecipePage[];
  // A website's recipe: the page it's on.
  web_address: string | null;
  // That page, with the Internet Archive's copy when there is one.
  // A magazine's or newspaper's recipe: its issue, at its page.
  issue: { id: string; label: string; published_on: string | null; page: string | null } | null;
  // A TV show's, podcast's or video channel's recipe: its episode, at a time.
  episode: {
    id: string;
    // How it reads: Season 2, episode 5, “Fat”.
    name: string;
    season: number | null;
    number: number | null;
    title: string | null;
    url: string | null;
    aired_on: string | null;
    // 12:34, or 1:02:03.
    at: string | null;
  } | null;
  web_page: {
    id: string;
    url: string;
    archive_url: string | null;
    archived_at: string | null;
    // Marked when the page no longer has the recipe.
    gone: boolean;
  } | null;
  // As typed, for the edit form.
  ingredients: string[];
  // The same lines read into their options, page references linked.
  lines: {
    text: string;
    options: {
      name: string;
      page: string | null;
      recipe: { id: string; title: string } | null;
      ingredient: { id: string; name: string } | null;
    }[];
  }[];
  // Recipes in the book that use this one.
  // Its page, where it has one.
  used_in: { id: string; title: string; page: string | null }[];
  // What can stand in for its ingredients, the recipes it cites, or itself.
  swaps: Swap[];
  // What its ingredients contain or may contain; never what they don't.
  allergens: RecipeAllergen[];
  // What it can't be made without, in three states: not recorded yet
  // (equipment_checked false, none listed), nothing special (true, none
  // listed), or its needs. Needs with it false are at least those.
  equipment_checked: boolean;
  equipment: Need[];
  // Whether you may change or remove it.
  editable: boolean;
  // published, or (for its maker and moderators) pending or returned.
  review: Review;
  review_note: string | null;
  // Who added it (their public display name), and when.
  added_by: string | null;
  added_on: string | null;
}

// One need: a size where the source gives one, what meets it (the source's
// first choice first), and the need as the edit form's box takes it back.
export interface Need {
  detail: string | null;
  options: { id: string; name: string }[];
  text: string;
  // Whether you have something that meets it; null when there's nothing to
  // go by: signed out, or with no equipment of yours on a list.
  have?: boolean | null;
}

export interface RecipeIn {
  title: string;
  // Only the editions the recipe is in; page null = in it, page not recorded.
  editions: { edition_id: string; page: string | null }[];
  // A website's recipe instead: the page's address.
  web_address?: string | null;
  // A magazine's or newspaper's: the issue (its name, or its date) and page.
  issue?: string | null;
  issue_date?: string | null;
  issue_page?: string | null;
  // A show's: which episode (any of these), and the time in it.
  episode?: {
    season: number | null;
    number: number | null;
    title: string | null;
    address: string | null;
    aired_on: string | null;
    at: string | null;
  } | null;
  // The chapter or section it's in, as the book names it.
  chapter?: string | null;
  ingredients: string[];
  // A need a line. Left out, a recipe's needs stay as they are.
  equipment?: string[];
  // Said to need nothing special; false with no equipment is "not recorded".
  nothing_special?: boolean;
  // Both as one cell, as bulk entry has them: needs with commas between,
  // "none" for nothing special, empty for not recorded. In place of the two.
  equipment_cell?: string;
}

// Adds (bookId given) or changes (recipeId given) a recipe; resolves to its
// ID, or rejects with the server's reason to show beside the form.
export async function saveRecipe(
  body: RecipeIn,
  target: { bookId: string } | { recipeId: string },
): Promise<string> {
  const isNew = "bookId" in target;
  const res = await fetch(
    isNew ? `/api/sources/${target.bookId}/recipes` : `/api/recipes/${target.recipeId}`,
    {
      method: isNew ? "POST" : "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    },
  );
  const out = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(typeof out.detail === "string" ? out.detail : "That didn't save. Try again.");
  }
  return out.id;
}

// Suggest a change to a published recipe, for a moderator to apply
// (routers/proposals.py).
export async function proposeChange(
  recipeId: string,
  body: RecipeIn & { reason: string | null },
): Promise<void> {
  const res = await fetch(`/api/recipes/${recipeId}/proposals`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const out = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(typeof out.detail === "string" ? out.detail : "That didn't send. Try again.");
  }
}

export async function removeRecipe(recipeId: string): Promise<void> {
  const res = await fetch(`/api/recipes/${recipeId}`, { method: "DELETE" });
  if (!res.ok) throw new Error("That didn't remove it. Try again.");
}

// What the entry rules say about a line: shown under the form, never enforced.
export interface LineReview {
  problems: string[];
  // The line as the rules would have it, when that's a change.
  suggestion: string | null;
  // The rules would leave the whole line out.
  remove: boolean;
  // Saving refuses it as it is: it starts with an amount and a unit.
  refused: boolean;
  // How the line reads, once the rules have nothing to say about it: its
  // options in the source's order.
  options: LineOption[];
}

export interface LineOption {
  name: string;
  // A page it cites, and the recipe in the source that means, if any.
  page: string | null;
  recipe: { id: string; name: string } | null;
  recipe_pages: string[];
  // Unlinked: whether the page it cites holds other recipes.
  page_used: boolean;
  // Otherwise the ingredient it will be matched to, and whether by another
  // of its names; or, with none, ingredients named like it.
  ingredient: { id: string; name: string } | null;
  alias: boolean;
  similar: { id: string; name: string }[];
}

// Every recipe's ingredient lines as typed, for entering a whole book.
export async function recipeLines(
  sourceId: string,
): Promise<Map<string, { lines: string[]; equipment: string }>> {
  const res = await fetch(`/api/sources/${sourceId}/recipe-lines`);
  if (!res.ok) throw new Error("The recipes couldn't be loaded.");
  const found: { id: string; lines: string[]; equipment_cell: string }[] = await res.json();
  return new Map(found.map((r) => [r.id, { lines: r.lines, equipment: r.equipment_cell }]));
}

// Each line's review. With the source, page references are looked up in
// it; with the recipe being changed, it isn't taken to cite itself.
export async function checkLines(
  lines: string[],
  where: { sourceId?: string; recipeId?: string } = {},
): Promise<LineReview[]> {
  const res = await fetch("/api/ingredient-lines/check", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ lines, source_id: where.sourceId, recipe_id: where.recipeId }),
  });
  if (!res.ok) throw new Error("The lines couldn't be checked.");
  return (await res.json()).lines;
}

async function webPageCall(path: string, method: string, body?: unknown) {
  const res = await fetch(`/api/web-pages/${path}`, {
    method,
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const out = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof out.detail === "string" ? out.detail : "That didn't work.");
  return out;
}

// Asks the Internet Archive for a copy; it arrives after a minute or two.
export async function archivePage(pageId: string): Promise<void> {
  await webPageCall(`${pageId}/archive`, "POST");
}

// Every web page without a copy yet; resolves to how many were asked for.
export async function archiveMissing(): Promise<number> {
  return (await webPageCall("archive-missing", "POST")).pages;
}

export async function markGone(pageId: string, gone: boolean): Promise<void> {
  await webPageCall(`${pageId}/gone`, "PUT", { gone });
}

// Today's example for the home page's "What you get back": a well-indexed
// book's recipe as someone signed out sees it, or null when none is yet.
export async function exampleRecipe(): Promise<Recipe | null> {
  const res = await fetch("/api/recipes/example");
  if (!res.ok) throw new Error("The example didn't load.");
  return res.json();
}

// A few more recipes from a recipe's source, the nearest first, and how
// many the source has in all that you can see.
export interface More {
  recipes: { id: string; title: string; page: string | null }[];
  total: number;
}

export async function moreFrom(recipeId: string): Promise<More> {
  const res = await fetch(`/api/recipes/${recipeId}/more`);
  if (!res.ok) throw new Error("The source's other recipes didn't load.");
  return res.json();
}
