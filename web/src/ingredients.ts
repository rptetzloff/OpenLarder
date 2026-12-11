// Canonical ingredients: what /api/ingredients returns.

import type { IngredientAllergen } from "./allergens";
import { issueName } from "./books";
import type { ProducerCard } from "./producers";
import type { Swap } from "./substitutions";

export interface IngredientSummary {
  id: string;
  name: string;
  recipes: number;
  // What it comes under, and its other names ("Root Ginger (UK)").
  parent?: { id: string; name: string } | null;
  aliases?: string[];
}

export interface IngredientList {
  ingredients: IngredientSummary[];
  total: number;
}

export interface Ingredient {
  id: string;
  name: string;
  // Other names lines are matched by: names it had, and ingredients merged in.
  aliases: { id: string; name: string }[];
  // Broader and narrower: cheese above cheddar, aged cheddar below it.
  parent: { id: string; name: string } | null;
  children: { id: string; name: string }[];
  // With the line naming it, as written.
  recipes: (Listed & { line: string | null })[];
  // Recipes using exactly this one; and how many the list holds in all.
  total: number;
  listed_total: number;
  // Recipes using it or anything under it, as search counts them.
  family_total: number;
  // The sources those are in, and how many of them are books.
  sources: number;
  books: number;
  // The ingredients most often in a recipe with it, each with how many
  // recipes use both.
  most_with: Counted[];
  // What can stand in for it.
  swaps: Swap[];
  // What a Shop link searches a grocer for, when it isn't the name.
  shopping_term: string | null;
  // The same food in USDA FoodData Central and Wikidata, and other
  // ingredients linked to the same record (likely one to merge).
  fdc: Food | null;
  wikidata: { id: string; label: string | null; url: string } | null;
  same_records: { id: string; name: string }[];
  // What it records about allergens, or inherits (allergens.ts).
  allergens: IngredientAllergen[];
  // Producers that supply it, or a broader ingredient it's under: two at most.
  producers: ProducerCard[];
}

// A generic food in USDA FoodData Central (fdc.py).
export interface Food {
  fdc_id: number;
  description: string;
  data_type: "foundation_food" | "sr_legacy_food" | "survey_fndds_food";
  category: string | null;
  url: string;
}

export const DATA_TYPES: Record<Food["data_type"], string> = {
  foundation_food: "Foundation",
  sr_legacy_food: "SR Legacy",
  survey_fndds_food: "Survey",
};

// A recipe in a listing, and where it is: its source's kind, cover and
// credits, and a magazine's issue, a show's episode and time, or a site.
export interface Listed {
  id: string;
  title: string;
  source_id: string;
  source_title: string;
  pages: string[];
  source_kind: string;
  cover_url: string | null;
  // That cover's color (cover_colors.py), where it has been taken.
  cover_color?: string | null;
  authors: string[];
  issue: string | null;
  episode: string | null;
  at: string | null;
  site: string | null;
  // Its rating (routers/ratings.py): the average, and how many gave one.
  spoons?: number | null;
  ratings?: number;
}

// Where a listed recipe is, after its source's name: "Claire Ptak · p. 112",
// "May 2024 · p. 42", "Season 1, episode 2, at 12:34", "example.com"; and
// its rating, when it has one: "4.5 of 5 spoons".
export function whereItIs(r: Listed): string {
  const parts: string[] = [];
  if (r.authors.length) parts.push(r.authors.length > 1 ? `${r.authors[0]} and others` : r.authors[0]);
  if (r.issue) parts.push(issueName(r.issue));
  if (r.episode) parts.push(r.at ? `${r.episode}, at ${r.at}` : r.episode);
  if (r.site) parts.push(r.site);
  if (r.source_kind === "packaging") parts.push("on the packaging");
  if (r.source_kind === "family") parts.push("family collection");
  const pages = [...new Set(r.pages)];
  if (pages.length) parts.push(`p. ${pages.join(" / ")}`);
  if (r.spoons != null) parts.push(`${r.spoons} of 5 spoons`);
  return parts.join(" · ");
}

// The same without its authors and pages, for an index row (IndexRow.vue),
// which shows the page as its number and the authors beside the source:
// "May 2024", "Season 1, episode 2, at 12:34", "4.5 of 5 spoons".
export function aboutIt(r: Listed): string {
  return whereItIs({ ...r, authors: [], pages: [] });
}

// sort "name": A to Z, rather than most used first; top: only those that
// come under nothing; under: each one's count takes in what's under it,
// which is what a search finds when it's chosen.
export async function listIngredients(
  q: string,
  offset = 0,
  options: { sort?: "uses" | "name"; top?: boolean; under?: boolean } = {},
): Promise<IngredientList> {
  const query = new URLSearchParams({ q });
  if (offset) query.set("offset", String(offset));
  if (options.sort === "name") query.set("sort", "name");
  if (options.top) query.set("top", "true");
  if (options.under) query.set("under", "true");
  const res = await fetch(`/api/ingredients?${query}`);
  if (!res.ok) throw new Error("The ingredients couldn't be loaded.");
  return res.json();
}

// The ingredients with exactly these names, whatever the case; those
// that aren't there are left out.
export async function ingredientsNamed(names: string[]): Promise<IngredientSummary[]> {
  const query = new URLSearchParams(names.map((name) => ["name", name]));
  const res = await fetch(`/api/ingredients?${query}`);
  if (!res.ok) throw new Error("The ingredients couldn't be loaded.");
  return ((await res.json()) as IngredientList).ingredients;
}

// Something a list of recipes has, and how many of them have it.
export interface Counted {
  id: string;
  name: string;
  recipes: number;
}

// How an ingredient's or a piece of equipment's recipes are ordered: the
// rated ones first, A to Z, or by book.
export type ItemOrder = "rated" | "title" | "book";

// Which of its recipes a page asks for: from where in the list, how many,
// in what order, and with what words in their titles. under: the recipes
// using anything under it too.
export interface ItemList {
  offset?: number;
  limit?: number;
  under?: boolean;
  order?: ItemOrder;
  q?: string;
}

export function itemQuery(list: ItemList): URLSearchParams {
  const query = new URLSearchParams();
  if (list.offset) query.set("offset", String(list.offset));
  if (list.limit) query.set("limit", String(list.limit));
  if (list.under) query.set("under", "true");
  if (list.order) query.set("order", list.order);
  if (list.q?.trim()) query.set("q", list.q.trim());
  return query;
}

// "In 212 recipes across 48 books", for the band of an ingredient's page
// and, with "Needed for", a piece of equipment's. Sources that aren't all
// books are sources.
export function acrossSources(recipes: number, sources: number, books: number): string {
  const all = books === sources;
  const what = sources === 1 ? (all ? "book" : "source") : all ? "books" : "sources";
  return (
    `${recipes.toLocaleString()} ${recipes === 1 ? "recipe" : "recipes"} ` +
    `${sources === 1 ? "in" : "across"} ${sources.toLocaleString()} ${what}`
  );
}

export async function fetchIngredient(id: string, list: ItemList = {}): Promise<Ingredient | null> {
  const res = await fetch(`/api/ingredients/${id}?${itemQuery(list)}`);
  if (res.status === 404 || res.status === 422) return null;
  if (!res.ok) throw new Error("This ingredient couldn't be loaded.");
  return res.json();
}

export interface Named {
  id: string;
  name: string;
}

// A rename onto a name another ingredient has: the page offers to merge.
export class Taken extends Error {
  constructor(
    message: string,
    readonly ingredient: Named,
  ) {
    super(message);
  }
}

async function send(path: string, method: string, body?: unknown) {
  const res = await fetch(path, {
    method,
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const out = res.status === 204 ? {} : await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = out.detail;
    if (detail?.ingredient) throw new Taken(detail.message, detail.ingredient);
    throw new Error(typeof detail === "string" ? detail : "That didn't work. Try again.");
  }
  return out;
}

export async function renameIngredient(id: string, name: string): Promise<Named> {
  return send(`/api/ingredients/${id}`, "PATCH", { name });
}

// Resolves to the ingredient that's left.
export async function mergeIngredient(id: string, into: string): Promise<Named> {
  return send(`/api/ingredients/${id}/merge`, "POST", { into });
}

export async function deleteIngredient(id: string): Promise<void> {
  await send(`/api/ingredients/${id}`, "DELETE");
}

export async function deleteAlias(id: string, aliasId: string): Promise<void> {
  await send(`/api/ingredients/${id}/aliases/${aliasId}`, "DELETE");
}

export interface SearchResult {
  // With your larder: how many of its things counted.
  larder_items?: number | null;
  // Kept to your shelf: how many books are on it.
  shelf_books?: number | null;
  // Kept to what you have the equipment for: how many of your things
  // counted, and how many of the recipes found have none recorded.
  equipment_items?: number | null;
  unrecorded?: number | null;
  // The sources searched within, if any were.
  sources: Named[];
  ingredients: Named[];
  // Those you don't have or want: recipes needing one are left out.
  without: Named[];
  // IDs in the search that name no ingredient now, as after a merge.
  missing: string[];
  missing_sources: string[];
  // Equipment every recipe found needs, equipment none of them needs, and
  // the IDs asked for that name nothing now.
  needing: Named[];
  no_equipment: Named[];
  missing_equipment: string[];
  // The tags searched for, and those that name nothing now.
  tags: Named[];
  missing_tags: string[];
  // The words searched for: each in the recipe's title, an ingredient's
  // name or its source's title.
  q: string;
  // With ingredients: how many of the recipe's lines you have, of how many,
  // and the lines you don't. Null without ingredients.
  recipes: (Listed & {
    have: number | null;
    lines: number | null;
    needs: string[];
    // Which of the ingredients you have it uses, in your order.
    uses: string[];
    // What it can't be made without, a need each ("Stand mixer or Hand
    // mixer"). `needs`, above, is the lines of it you don't have.
    equipment: string[];
    // Whether its equipment is recorded: a need, or nothing special said.
    equipment_recorded: boolean;
    // Its ingredients with a word searched for in the name, when the title
    // hasn't every word.
    found_in: string[];
  })[];
  total: number;
  // Recipes a page holds.
  per_page: number;
}

// Recipes ranked by how much of them the ingredients cover, narrowed by
// words, sources and kinds of source.
export async function searchRecipes(
  ids: string[],
  {
    offset = 0,
    sources = [],
    q = "",
    kinds = [],
    without = [],
    tags = [],
    larder = false,
    larderLists = [],
    larderItems = [],
    larderWithout = [],
    onShelf = false,
    notMine = null,
    shelves = [],
    saved = false,
    byRating = false,
    missingMax = null,
    needs = [],
    noEquipment = [],
    equipment = false,
    equipmentLists = [],
    equipmentItems = [],
    equipmentWithout = [],
  }: {
    offset?: number;
    sources?: string[];
    q?: string;
    kinds?: string[];
    without?: string[];
    tags?: string[];
    // With what's in your larder too: the lists, only some things in them,
    // or all but some.
    larder?: boolean;
    larderLists?: string[];
    larderItems?: string[];
    larderWithout?: string[];
    // Only the books on your shelves: those named, if some are.
    onShelf?: boolean;
    // Or only books not yours: "have", those you don't have; "shelf", those
    // on none of your shelves; of those named, if some are.
    notMine?: "have" | "shelf" | null;
    shelves?: string[];
    // Only the recipes you've saved.
    saved?: boolean;
    // The rated recipes first, best first, then the rest as they'd come.
    byRating?: boolean;
    // With ingredients or a larder: only recipes missing at most this many
    // lines; 0 is what you can make now.
    missingMax?: number | null;
    // Only recipes needing all of this equipment, and none that can't do
    // without any of that.
    needs?: string[];
    noEquipment?: string[];
    // Only what you have the equipment for: the lists, only some things on
    // them, or all but some, as a larder's.
    equipment?: boolean;
    equipmentLists?: string[];
    equipmentItems?: string[];
    equipmentWithout?: string[];
  } = {},
): Promise<SearchResult> {
  const query = new URLSearchParams(ids.map((id) => ["ingredient", id]));
  if (q.trim()) query.set("q", q.trim());
  for (const source of sources) query.append("source", source);
  for (const kind of kinds) query.append("kind", kind);
  for (const id of without) query.append("without", id);
  for (const id of tags) query.append("tag", id);
  for (const id of needs) query.append("needs", id);
  for (const id of noEquipment) query.append("no_equipment", id);
  if (equipment) {
    query.set("equipment", "mine");
    for (const id of equipmentLists) query.append("equipment_list", id);
    for (const id of equipmentItems) query.append("equipment_item", id);
    for (const id of equipmentWithout) query.append("equipment_without", id);
  }
  if (larder) {
    query.set("larder", "true");
    for (const id of larderLists) query.append("larder_list", id);
    for (const id of larderItems) query.append("larder_item", id);
    for (const id of larderWithout) query.append("larder_without", id);
  }
  if (onShelf) query.set("shelf", "true");
  if (notMine) query.set("not_mine", notMine);
  if (onShelf || notMine) for (const id of shelves) query.append("shelf_list", id);
  if (saved) query.set("saved", "true");
  if (byRating) query.set("sort", "rating");
  if (missingMax !== null) query.set("missing_max", String(missingMax));
  if (offset) query.set("offset", String(offset));
  const res = await fetch(`/api/search?${query}`);
  if (!res.ok) throw new Error("The search didn't work. Try again.");
  return res.json();
}

// What its Shop links search for; empty, or the name again, is the name.
export async function setShoppingTerm(id: string, term: string): Promise<void> {
  await send(`/api/ingredients/${id}/shopping-term`, "PUT", { term });
}

// Puts an ingredient under another, or (parent null) under nothing.
export async function setParent(id: string, parent: string | null): Promise<void> {
  await send(`/api/ingredients/${id}/parent`, "PUT", { parent });
}

// FoodData Central foods to link an ingredient to: an ID, or words.
export async function findFoods(q: string): Promise<Food[]> {
  const res = await fetch(`/api/fdc/foods?${new URLSearchParams({ q })}`);
  if (!res.ok) throw new Error("FoodData Central's foods couldn't be searched. Try again.");
  return res.json();
}

// Links an ingredient to a food and a Wikidata item (an ID or a link), or
// unlinks it (null, or an empty string).
export async function setLinks(id: string, fdcId: number | null, wikidata: string): Promise<void> {
  await send(`/api/ingredients/${id}/links`, "PUT", { fdc_id: fdcId, wikidata });
}
