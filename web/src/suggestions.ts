// What local models suggest: what /api/suggestions returns, and deciding one.

export interface Side {
  id: string | null;
  name: string;
  recipes: number;
  exists: boolean;
}

export interface Suggestion {
  id: string;
  kind:
    | "merge"
    | "parent"
    | "line_fix"
    | "tag"
    | "allergen"
    | "title_case"
    | "title_apostrophe"
    | "subtitle_case"
    | "isbndb_title"
    | "isbndb_author"
    | "isbndb_edition"
    | "isbndb_tag"
    | "equipment";
  decision: string | null;
  keep: "a" | "b" | null;
  a: Side | null;
  b: Side | null;
  // tag: the recipe, and the tag for it.
  recipe: {
    id: string;
    title: string;
    chapter: string | null;
    source_id: string | null;
    source_title: string | null;
    exists: boolean;
  } | null;
  tag: { id: string; kind: string; name: string; exists: boolean; already: boolean } | null;
  // allergen: the ingredient (as a), and the allergen for it; already when
  // the ingredient records or inherits something about it.
  allergen: {
    key: string;
    label: string;
    status: "contains" | "may_contain";
    already: boolean;
    exists: boolean;
  } | null;
  // title_case, title_apostrophe: the book, the title it had when this was
  // suggested and the one proposed (title_rules.py). unchanged: it still
  // has that title. subtitle_case: the same, of its subtitle. isbndb_title:
  // ours and ISBNdb's, each title and subtitle together (isbndb_titles.py).
  title: {
    source_id: string;
    was: string;
    proposed: string;
    exists: boolean;
    unchanged: boolean;
    book: string | null;
  } | null;
  // isbndb_author: the book, and a name ISBNdb gives it that its credits
  // don't (isbndb_authors.py). missing: ISBNdb still names them, and the
  // credits still don't.
  author?: {
    source_id: string;
    name: string;
    book: string | null;
    exists: boolean;
    missing: boolean;
  } | null;
  // isbndb_edition: the book, and a printed ISBN ISBNdb lists for it
  // (isbndb_editions.py). missing: not an edition here yet.
  edition?: {
    source_id: string;
    isbn13: string;
    book: string | null;
    exists: boolean;
    missing: boolean;
  } | null;
  // isbndb_tag: the book, and a cuisine or diet ISBNdb's subjects name
  // (isbndb_subjects.py), with the subjects that name it. exists: the book
  // and the tag are still here; missing: the book isn't tagged with it yet.
  book_tag?: {
    source_id: string;
    book: string | null;
    exists: boolean;
    tag_id: string;
    kind: string | null;
    name: string | null;
    subjects: string[];
    missing: boolean;
  } | null;
  // equipment: the recipe (as recipe), and the piece of equipment it
  // probably needs (equipment_rules.py). exists: still in the list, and
  // not marked as any kitchen's; already: the recipe needs it, or
  // something that counts as it.
  // others_in_source: for one suggested because of its source, how many
  // other open ones say the same of that source's recipes.
  equipment: {
    id: string;
    name: string;
    exists: boolean;
    already: boolean;
    others_in_source: number;
  } | null;
  // parent, from the ingredients' names: the family it is one of (its
  // head, "Cheese"), and how many other open ones are of that family.
  family: { id: string; name: string; others: number } | null;
  reason: string | null;
  similarity: number | null;
  // merge-v2 on: the model's word for how sure it is.
  certainty: "certain" | "likely" | null;
  confidence: number | null;
  model: string;
  prompt_version: string;
  status: "open" | "accepted" | "dismissed";
  created_at: string;
  decided_at: string | null;
  actionable: boolean;
}

export interface SuggestionPage {
  suggestions: Suggestion[];
  open_by_kind: Record<string, number>;
  total: number;
}

export const KIND_LABELS: Record<string, string> = {
  merge: "Same ingredient",
  parent: "One counts as another",
  tag: "Tag a recipe",
  allergen: "Allergen",
  title_case: "Title capitals",
  title_apostrophe: "Title apostrophe",
  subtitle_case: "Subtitle capitals",
  isbndb_title: "ISBNdb's title",
  isbndb_author: "ISBNdb's author",
  isbndb_edition: "ISBNdb's edition",
  isbndb_tag: "ISBNdb's subject",
  equipment: "Equipment for a recipe",
  line_fix: "Line fix",
};

export async function fetchSuggestions(params: {
  state: "open" | "decided";
  kind?: string;
  offset?: number;
}): Promise<SuggestionPage> {
  const query = new URLSearchParams({ state: params.state });
  if (params.kind) query.set("kind", params.kind);
  if (params.offset) query.set("offset", String(params.offset));
  const res = await fetch(`/api/suggestions?${query}`);
  if (!res.ok) throw new Error("The suggestions couldn't be loaded.");
  return res.json();
}

async function post(path: string, body: unknown = {}) {
  const res = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const out = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof out.detail === "string" ? out.detail : "That didn't work.");
  return out;
}

// Administrators: suggest allergens from ingredients' names; how many are new.
export async function suggestAllergens(): Promise<number> {
  return (await post("/api/suggestions/allergens")).suggested;
}

// Administrators: suggest fixes to books' titles (capitals, a lost
// apostrophe); how many are new.
export async function suggestTitles(): Promise<number> {
  return (await post("/api/suggestions/titles")).suggested;
}

// Administrators: suggest equipment for the recipes with none recorded,
// from their titles, tags and sources; how many are new.
export async function suggestEquipment(): Promise<number> {
  return (await post("/api/suggestions/equipment")).suggested;
}

// Administrators: suggest what counts as what among ingredients, from
// the families their names put them in; how many are new.
export async function suggestFamilies(): Promise<number> {
  return (await post("/api/suggestions/families")).suggested;
}

// Accept a "counts as" suggestion and every other open one of its family.
export async function acceptForFamily(id: string): Promise<{ done: number; skipped: number }> {
  return post(`/api/suggestions/${id}/accept-family`);
}

// Accept an equipment suggestion and every other like it for its source.
export async function acceptForSource(id: string): Promise<{ done: number; skipped: number }> {
  return post(`/api/suggestions/${id}/accept-source`);
}

// Accept many allergen suggestions at once.
export async function acceptAllergens(ids: string[]): Promise<{ done: number; skipped: number }> {
  return post("/api/suggestions/accept-allergens", { ids });
}

// Accept many capitals suggestions at once, titles' and subtitles'.
export async function acceptCapitals(ids: string[]): Promise<{ done: number; skipped: number }> {
  return post("/api/suggestions/accept-capitals", { ids });
}

// Accepts (with the name to keep, for a merge) or dismisses; resolves to the
// suggestion as it now stands, or rejects with the server's reason.
export async function decide(
  id: string,
  action: "accept" | "dismiss",
  keep?: "a" | "b",
): Promise<Suggestion> {
  const res = await fetch(`/api/suggestions/${id}/${action}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(keep ? { keep } : {}),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "That didn't work.");
  return body;
}
