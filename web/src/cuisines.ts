// A cuisine's countries (routers/tags.py, migration 0087): where its books go
// on a map of someone's cookbooks. *Ray, 2026-12-06.*

export interface Country {
  // ISO 3166, as "IT".
  code: string;
  name: string;
}

export interface Cuisine {
  id: string;
  name: string;
  countries: Country[];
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
  return res.json();
}

export const listCuisines = () => send<Cuisine[]>("/api/cuisines");
export const listCountries = () => send<Country[]>("/api/countries");
// All of them: any not given are taken off.
export const setCountries = (id: string, codes: string[]) =>
  send<Cuisine>(`/api/cuisines/${id}/countries`, "PUT", { countries: codes });
