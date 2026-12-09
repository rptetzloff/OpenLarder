// A book list exported from another site (Goodreads, LibraryThing,
// StoryGraph), read in the browser for its ISBNs: only those are sent, one
// at a time, as pasted ones are (shelf.ts). *Ray, 2026-12-06: one choice of
// shelf and have, ordered or want for the whole file, not each book's
// status in it; a row with no ISBN is listed and skipped, nothing guessed.*
//
// None of the three documents its columns, so none is named here: an ISBN
// is looked for in every column whose heading says ISBN ("ISBN", "ISBN13",
// "ISBNs", "ISBN/UID"), which is what each was found to have in other
// tools' notes, 2026-12-06. Goodreads writes them ="0393541118", which
// the digits are read out of; a StoryGraph UID that isn't an ISBN is passed
// over. A row is one book, so one ISBN from it: the first of thirteen
// digits, else the first of ten.

export interface BookFile {
  // A row's ISBN each, once each, in the file's order.
  isbns: string[];
  // Rows with no ISBN: their title (and author) as the file has it.
  without: string[];
  rows: number;
  // Of those, how many had an ISBN a spreadsheet saved as a number
  // (9.78039E+12), which keeps six digits of thirteen: lost, not guessed.
  asNumbers: number;
}

// A number in a spreadsheet's scientific notation: 9.78039E+12.
const AS_NUMBER = /^\s*[0-9](?:\.[0-9]+)?e\+?[0-9]+\s*$/i;

export class NotABookList extends Error {}

// Rows, as RFC 4180 has them: quoted cells may hold the separator, a line
// break, or a quote doubled. Tabs if the heading has more of them than
// commas (LibraryThing's export is tab-separated).
function rowsOf(text: string): string[][] {
  // A byte-order mark before the first heading (StoryGraph's, as other
  // tools describe it) needs nothing: trim() takes it off with the spaces.
  const firstLine = text.slice(0, text.search(/\r?\n|$/));
  const sep = (firstLine.match(/\t/g)?.length ?? 0) > (firstLine.match(/,/g)?.length ?? 0) ? "\t" : ",";
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = "";
  let quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) {
      if (c === '"' && text[i + 1] === '"') {
        cell += '"';
        i++;
      } else if (c === '"') quoted = false;
      else cell += c;
    } else if (c === '"' && cell === "") quoted = true;
    else if (c === sep) {
      row.push(cell);
      cell = "";
    } else if (c === "\n" || c === "\r") {
      if (c === "\r" && text[i + 1] === "\n") i++;
      row.push(cell);
      rows.push(row);
      row = [];
      cell = "";
    } else cell += c;
  }
  if (cell !== "" || row.length) {
    row.push(cell);
    rows.push(row);
  }
  return rows.filter((r) => r.some((c) => c.trim()));
}

const ISBN = /(?<![0-9])(?:97[89][0-9]{10}|[0-9]{9}[0-9Xx])(?![0-9])/g;

export function readBookFile(text: string): BookFile {
  const [heading, ...rows] = rowsOf(text);
  if (!heading) throw new NotABookList("The file is empty.");
  const names = heading.map((h) => h.trim().toLowerCase());
  const isbnCols = names.flatMap((h, i) => (h.includes("isbn") ? [i] : []));
  if (!isbnCols.length) {
    throw new NotABookList("This file has no ISBN column. Export your books as a CSV file, and choose that.");
  }
  const find = (...want: string[]) => {
    for (const w of want) {
      const i = names.indexOf(w);
      if (i >= 0) return i;
    }
    return -1;
  };
  const titleCol = find("title", "book title", "source title");
  const authorCol = find("author", "authors", "primary author", "author(s)", "author (last, first)");
  const isbns: string[] = [];
  const without: string[] = [];
  let asNumbers = 0;
  for (const [n, row] of rows.entries()) {
    const found = isbnCols.flatMap((i) => (row[i] ?? "").replace(/-/g, "").match(ISBN) ?? []);
    const isbn = found.find((s) => s.length === 13) ?? found[0];
    if (isbn) {
      isbns.push(isbn.toUpperCase());
      continue;
    }
    const title = (row[titleCol] ?? "").replace(/\s+/g, " ").trim();
    const author = (row[authorCol] ?? "").replace(/\s+/g, " ").trim();
    const named = title ? (author ? `${title}, by ${author}` : title) : `Row ${n + 2}`;
    const number = isbnCols.map((i) => (row[i] ?? "").replace(/^="?|"$/g, "")).find((c) => AS_NUMBER.test(c));
    if (number) asNumbers++;
    without.push(number ? `${named} (its ISBN was saved as a number: ${number.trim()})` : named);
  }
  return { isbns: [...new Set(isbns)], without, rows: rows.length, asNumbers };
}
