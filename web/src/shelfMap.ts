// Your shelf on a map (routers/shelf.py, GET /api/shelf/map): the books you
// have, by the countries of their cuisines. *Ray, 2026-12-06.*
import type { BookSummary } from "./books";
// The outlines (scripts/world_map.py), fetched only by the map's page.
import outlinesUrl from "./worldmap.json?url";

export interface MapCountry {
  code: string;
  name: string;
  // Ids of the books, A to Z.
  books: string[];
}

export interface ShelfMap {
  // The most books first.
  countries: MapCountry[];
  books: BookSummary[];
  have: number;
  // Had, but on no country: no cuisine, or one with none.
  off_map: number;
}

export interface Outlines {
  width: number;
  height: number;
  countries: { code: string; d: string; dot?: [number, number] }[];
  // Drawn as nobody's (Ray, 2026-12-06: "the most neutral approach").
  disputed: { name: string; d: string }[];
}

async function got<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : "That didn't work. Try again.");
  }
  return res.json();
}

// Of the shelves named, of those you see; all of them when none are.
export async function shelfMap(shelves: string[] = []) {
  const query = new URLSearchParams();
  for (const id of shelves) query.append("shelf_list", id);
  return got<ShelfMap>(await fetch(`/api/shelf/map?${query}`));
}
export const outlines = async () => got<Outlines>(await fetch(outlinesUrl));

// How a country is shaded, by how many of the books are from it.
export type Shade = "few" | "some" | "many";
export const shadeOf = (books: number): Shade => (books >= 5 ? "many" : books >= 2 ? "some" : "few");
export const SHADES: { shade: Shade; label: string }[] = [
  { shade: "few", label: "1 book" },
  { shade: "some", label: "2 to 4" },
  { shade: "many", label: "5 or more" },
];
