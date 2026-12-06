// Cuisines members suggest for a book, and moderators decide on in Review
// (routers/cuisine_suggestions.py). *Ray, 2026-12-06.*
import type { Country } from "./cuisines";
import type { Tag } from "./tags";

export interface Suggested {
  name: string;
  countries: Country[];
  // A moderator's own: tagged at once.
  applied: boolean;
  tags: Tag[];
}

export interface WaitingCuisine {
  id: string;
  source_id: string;
  source_title: string;
  typed: string;
  name: string;
  countries: Country[];
  // A cuisine by that name is there already.
  exists: boolean;
  by: string | null;
  created_at: string;
}

async function send<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    const failed = await res.json().catch(() => ({}));
    throw new Error(
      typeof failed.detail === "string" ? failed.detail : "That didn't work. Try again.",
    );
  }
  return res.status === 204 ? (undefined as T) : res.json();
}

export const suggestCuisine = (sourceId: string, typed: string) =>
  send<Suggested>(`/api/sources/${sourceId}/cuisines`, "POST", { typed });
export const mySuggested = (sourceId: string) =>
  send<string[]>(`/api/sources/${sourceId}/cuisines/suggested`);
export const waitingCuisines = () => send<WaitingCuisine[]>("/api/review/cuisines");
// Approved as named, or as another name; or declined.
export const decideCuisine = (id: string, action: "approve" | "decline", name?: string) =>
  send<void>(`/api/review/cuisines/${id}`, "POST", { action, name });
