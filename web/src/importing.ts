// Driving a bulk import from the browser, in short requests: read both
// files, add each book, then send recipes in batches. See importer.py.

export interface ParsedBook {
  source_title: string;
  authors: string[];
  isbn13: string | null;
  year: number | null;
  recipes: number;
}

export interface ParsedRecipe {
  row: number;
  source: string;
  title: string;
  page: string | null;
  ingredients: string[];
  // The book's chapter, from the list's Tag column.
  chapter: string | null;
  // What it can't be made without, as the list's Equipment column has it;
  // empty where the list has no such column.
  equipment: string;
}

export interface Parsed {
  books: ParsedBook[];
  recipes: ParsedRecipe[];
  blank_rows: number;
  untitled_rows: number[];
  unknown_sources: string[];
}

export interface ReportLine {
  row: number | null;
  book: string;
  recipe: string;
  kind: string;
  detail: string;
}

export const BATCH = 200;

async function post(url: string, body: unknown): Promise<{ status: number; body: any }> {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return { status: res.status, body: await res.json().catch(() => ({})) };
}

function reason(body: any, fallback: string): string {
  if (typeof body?.detail === "string") return body.detail;
  if (typeof body?.detail?.message === "string") return body.detail.message;
  return fallback;
}

export async function parseFiles(booksCsv: string, recipesCsv: string): Promise<Parsed> {
  const { status, body } = await post("/api/import/parse", {
    books_csv: booksCsv,
    recipes_csv: recipesCsv,
  });
  if (status !== 200) throw new Error(reason(body, "Those files couldn't be read."));
  return body as Parsed;
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

// Adds one book and resolves to its work ID: by ISBN from ISBNdb, or Open
// Library when ISBNdb doesn't know it, or from the list's own title and
// authors when it has no ISBN or neither knows it. Already in the catalog
// counts as success.
export async function addBook(book: ParsedBook): Promise<{ id: string; how: string }> {
  if (book.isbn13) {
    for (let attempt = 1; attempt <= 3; attempt++) {
      const { status, body } = await post("/api/sources", { isbn: book.isbn13 });
      if (status === 201)
        return {
          id: body.id,
          // Another edition of a book already here, on ISBNdb's word.
          how: body.joined
            ? "added to a book already here, as another edition"
            : body.via === "isbndb"
              ? "added from ISBNdb"
              : "added from Open Library",
        };
      if (status === 409 && body.detail?.source_id) return { id: body.detail.source_id, how: "already here" };
      // Its work was split in two here: which it's of is a person's choice.
      if (status === 409 && body.detail?.choices)
        throw new Error(
          "Open Library has this ISBN under a book that has been split in two here. Add it on Sources first, choosing which, then import again.",
        );
      if (status === 404) break; // neither knows it: fall back to the list's details
      if (status !== 502) throw new Error(reason(body, `Adding it failed (${status}).`));
      await sleep(2000 * attempt); // Open Library didn't answer; give it a moment
    }
  }
  // Keeps the ISBN when neither knows it: the recipes name
  // their book by ISBN, and would find no edition without it.
  const { status, body } = await post("/api/sources/manual", {
    title: book.source_title,
    authors: book.authors,
    year: book.year,
    isbn: book.isbn13,
  });
  if (status !== 200) throw new Error(reason(body, `Adding it failed (${status}).`));
  return { id: body.id, how: body.existing ? "already here" : "added from the book list" };
}

// Import history: a run is opened before importing and closed after, and
// the server records each batch in it, so the history survives a closed tab.
export async function startRun(books: number, recipes: number, untitled: number[]): Promise<string> {
  const { status, body } = await post("/api/import/runs", {
    books_in_list: books,
    recipes_in_file: recipes,
    untitled_rows: untitled,
  });
  if (status !== 201) throw new Error(reason(body, "The import couldn't be started."));
  return body.id;
}

export async function addRunLines(
  runId: string,
  lines: { row: number | null; book: string; recipe: string; kind: "not_imported" | "book_not_added"; detail: string }[],
): Promise<void> {
  for (let i = 0; i < lines.length; i += 1000) {
    await post(`/api/import/runs/${runId}/lines`, { lines: lines.slice(i, i + 1000) });
  }
}

// Possible typos, flagged once a run's recipes are all in (typos.py): in
// an ingredient's name (possible_typo), or in equipment that isn't in the
// list (equipment_typo).
export interface TypoFlag {
  recipe_id: string;
  recipe: string;
  book: string;
  detail: string;
  kind: string;
}

export async function finishRun(
  runId: string,
  books: { books_added: number; books_existing: number; books_failed: number },
): Promise<TypoFlag[]> {
  const res = await post(`/api/import/runs/${runId}/finish`, books);
  return (res.body as { typos?: TypoFlag[] }).typos ?? [];
}

export async function importBatch(
  runId: string | null,
  items: {
    row: number;
    source_id: string;
    isbn13: string | null;
    title: string;
    page: string | null;
    ingredients: string[];
    chapter: string | null;
    equipment: string;
  }[],
): Promise<{
  created: number;
  skipped: number;
  errors: { row: number; reason: string }[];
  flags: { row: number; recipe_id: string; kind: string; detail: string | null }[];
}> {
  const { status, body } = await post("/api/import/recipes", { run_id: runId, items });
  if (status !== 200) throw new Error(reason(body, `A batch failed (${status}).`));
  return body;
}

// A CSV of everything worth a look, quoted so commas and quotes survive.
export function reportCsv(lines: ReportLine[]): string {
  const cell = (v: string | number | null) => `"${String(v ?? "").replaceAll('"', '""')}"`;
  const header = ["Row", "Book", "Recipe", "What", "Detail"].map(cell).join(",");
  return [header, ...lines.map((l) => [l.row, l.book, l.recipe, l.kind, l.detail].map(cell).join(","))].join("\r\n");
}
