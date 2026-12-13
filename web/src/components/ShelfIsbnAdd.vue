<script setup lang="ts">
// Books put on a shelf, as had, ordered or wanted, by their ISBNs, pasted or
// scanned as a batch (*Ray, 2026-12-06: "bulk add books to shelf or want
// list"; asked: one choice for the batch, and a book not here added and
// asked to be indexed*; added from ISBNdb's record, or Open Library's when
// ISBNdb doesn't know it, *Ray, 2026-12-13*). Sent one at a time, so each
// line says what happened as it does, and those two are asked at a person's
// pace; Stop ends it after the one in hand. Or read out of a file another
// site exported (bookFile.ts), into the same box.
import { computed, ref } from "vue";
import ShelfTarget from "./ShelfTarget.vue";
import WhichBook from "./WhichBook.vue";
import type { BookChoice } from "../books";
import { NotABookList, readBookFile } from "../bookFile";
import { type ShelfState, type ShelvedByIsbn, isbnsIn, shelveByIsbn } from "../shelf";

const props = defineProps<{ publishesDirectly: boolean }>();
const emit = defineEmits<{ done: [] }>();
// Whether it's open: Your shelves opens it from a button on its band.
const open = defineModel<boolean>("open", { default: false });

const text = ref("");
const state = ref<ShelfState>("have");
const shelf = ref<string | null>(null);
const running = ref(false);
const stopping = ref(false);
type Line = { isbn: string; title: string | null; said: string; failed: boolean; choices?: BookChoice[] };
const results = ref<Line[]>([]);
// The batch's shelf and state, for an ISBN answered after it (WhichBook).
const sentTo = ref<{ state: ShelfState; shelf: string | null }>({ state: "have", shelf: null });
const answering = ref("");
const isbns = computed(() => isbnsIn(text.value));
const doneCount = computed(() => results.value.length);
const total = ref(0);

// What a file chosen held: how many books, and those with no ISBN, which
// are listed to add by hand (*Ray, 2026-12-06*), not looked for by title.
const fileSaid = ref("");
const fileFailed = ref(false);
const without = ref<string[]>([]);
// A file bigger than any book list is likely to be: 20 MB is some 50,000
// books exported with reviews (Claude's choice).
const MAX_FILE = 20 * 1024 * 1024;
const books = (n: number) => `${n.toLocaleString()} ${n === 1 ? "book" : "books"}`;

async function chooseFile(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  fileSaid.value = "";
  fileFailed.value = false;
  without.value = [];
  if (!file) return;
  try {
    if (file.size > MAX_FILE) throw new NotABookList("That file is over 20 MB: is it a list of books?");
    const found = readBookFile(await file.text());
    // Beside anything pasted already, less what's there.
    const there = new Set(isbnsIn(text.value));
    const adding = found.isbns.filter((i) => !there.has(i));
    text.value = [text.value.trim(), ...adding].filter(Boolean).join("\n");
    without.value = found.without;
    fileSaid.value =
      `${books(found.rows)} in ${file.name}: ` +
      (found.isbns.length === 1
        ? "the one with an ISBN is added to the box above"
        : found.isbns.length
          ? `the ${found.isbns.length.toLocaleString()} with an ISBN are added to the box above`
          : "none has an ISBN") +
      (found.without.length ? `; ${found.without.length.toLocaleString()} without one, listed below to add by hand.` : ".") +
      // A spreadsheet opened the file and kept only the ISBN's first digits.
      (found.asNumbers
        ? ` ${found.asNumbers === 1 ? "One" : found.asNumbers.toLocaleString()} of those had an ISBN a spreadsheet saved as a number, which loses its last digits: export the file again and choose it without opening it first.`
        : "");
  } catch (e) {
    fileFailed.value = true;
    fileSaid.value = e instanceof NotABookList ? e.message : "That file couldn't be read.";
  }
  // The same file again reads again.
  input.value = "";
}

// "On Kitchen, as one you want."
const AS: Record<ShelfState, string> = {
  have: "",
  ordered: ", as ordered",
  want: ", as one you want",
};
const where = (r: ShelvedByIsbn) => `on ${r.shelf_name ?? "your shelf"}${AS[r.state ?? "have"]}`;

function said(r: ShelvedByIsbn): string {
  switch (r.outcome) {
    case "added":
      return `Put ${where(r)}.`;
    case "already":
      return `Already ${where(r)}: left there.`;
    case "new":
      return (
        `New to OpenLarder: added, put ${where(r)}, and asked to be indexed.` +
        (props.publishesDirectly ? "" : " Others see it once a moderator has looked at it.")
      );
    case "waiting":
      return "Someone has added it already, and it's waiting for review.";
    case "not_found":
      return "No book was found for this ISBN.";
    case "which":
      return "Open Library has it under a book that has been split in two here.";
  }
}

const line = (isbn: string, r: ShelvedByIsbn): Line => ({
  isbn,
  title: r.title,
  said: said(r),
  failed: false,
  choices: r.outcome === "which" ? r.choices : undefined,
});

// Which of the books it's of, chosen: sent again, to the batch's shelf.
async function answer(i: number, into: string) {
  const was = results.value[i];
  answering.value = was.isbn;
  try {
    results.value[i] = line(was.isbn, await shelveByIsbn(was.isbn, sentTo.value.state, sentTo.value.shelf, into));
  } catch (e) {
    results.value[i] = { ...was, said: e instanceof Error ? e.message : String(e), failed: true };
  }
  answering.value = "";
  emit("done");
}

async function run() {
  const batch = isbns.value;
  if (!batch.length) return;
  running.value = true;
  stopping.value = false;
  results.value = [];
  total.value = batch.length;
  sentTo.value = { state: state.value, shelf: shelf.value };
  for (const isbn of batch) {
    if (stopping.value) break;
    try {
      results.value.push(line(isbn, await shelveByIsbn(isbn, state.value, shelf.value)));
    } catch (e) {
      const message = e instanceof Error ? e.message : String(e);
      results.value.push({ isbn, title: null, said: message, failed: true });
      // A limit reached ends the batch: the rest would say the same.
      if (/a day|at most/.test(message)) break;
    }
  }
  running.value = false;
  text.value = "";
  emit("done");
}
</script>

<template>
  <details
    class="add-panel shelf-isbn-add"
    :open="open"
    @toggle="open = ($event.target as HTMLDetailsElement).open"
  >
    <summary>Add books by ISBN, or from a file</summary>
    <form @submit.prevent="run">
      <label for="shelf-isbns">ISBNs, one per line</label>
      <p id="shelf-isbns-help" class="help">
        Paste them, or scan the barcodes. A book not in OpenLarder yet is added, and asked to be
        indexed.
      </p>
      <textarea
        id="shelf-isbns"
        v-model="text"
        rows="6"
        aria-describedby="shelf-isbns-help"
        :disabled="running"
        placeholder="9780393541113"
      ></textarea>
      <label for="shelf-isbn-file">Or a file of your books</label>
      <p id="shelf-isbn-file-help" class="help">
        Exported from Goodreads, LibraryThing or StoryGraph, as a CSV file. Its ISBNs are added to the
        box above; only they are sent, as if you'd pasted them.
      </p>
      <input
        id="shelf-isbn-file"
        type="file"
        accept=".csv,.tsv,.txt,text/csv,text/tab-separated-values"
        aria-describedby="shelf-isbn-file-help"
        :disabled="running"
        @change="chooseFile"
      />
      <p class="shelf-isbn-file-said" :class="{ error: fileFailed }" role="status">{{ fileSaid }}</p>
      <details v-if="without.length" class="shelf-isbn-without">
        <summary>{{ without.length === 1 ? "The book" : `The ${without.length.toLocaleString()} books` }} with no ISBN</summary>
        <ul>
          <li v-for="(w, i) in without" :key="i">{{ w }}</li>
        </ul>
      </details>
      <ShelfTarget
        id="shelf-isbns-to"
        v-model:shelf="shelf"
        v-model:state="state"
        :disabled="running"
      />
      <div class="row-actions">
        <button v-if="!running" type="submit" class="primary" :disabled="!isbns.length">
          Add {{ isbns.length ? isbns.length.toLocaleString() : "" }}
          {{ isbns.length === 1 ? "book" : "books" }}
        </button>
        <button v-else type="button" class="secondary" :disabled="stopping" @click="stopping = true">
          Stop
        </button>
      </div>
    </form>
    <p v-if="total" class="status" role="status">
      <template v-if="running">{{ doneCount.toLocaleString() }} of {{ total.toLocaleString() }}…</template>
      <template v-else>Done: {{ doneCount.toLocaleString() }} of {{ total.toLocaleString() }}.</template>
    </p>
    <ol v-if="results.length" class="shelf-isbn-results">
      <li v-for="(r, i) in results" :key="r.isbn" :class="{ error: r.failed }">
        <strong>{{ r.title ?? r.isbn }}</strong>
        <span v-if="r.title" class="muted"> ({{ r.isbn }})</span>: {{ r.said }}
        <WhichBook
          v-if="r.choices"
          :name="`which-${r.isbn}`"
          question="Which is it an edition of?"
          :choices="r.choices"
          :busy="answering === r.isbn"
          @choose="answer(i, $event)"
        />
      </li>
    </ol>
  </details>
</template>

<style scoped>
form {
  display: grid;
  /* As wide as the panel, not as its widest box: a file box's button and
     "No file chosen" beside it are 357px on a 360px phone. */
  grid-template-columns: minmax(0, 1fr);
  gap: 0.5rem;
}
form > input[type="file"] {
  min-width: 0;
}
form > label {
  font-weight: 600;
}
form > .help {
  margin: 0;
}
textarea {
  font: inherit;
  padding: 0.5rem 0.625rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg);
  color: var(--fg);
  width: 100%;
  box-sizing: border-box;
}
.shelf-isbn-file-said {
  margin: 0;
}
.shelf-isbn-file-said:empty {
  display: none;
}
.shelf-isbn-without ul {
  margin: 0.25rem 0 0;
  padding-left: 1.5rem;
}
.shelf-isbn-without li,
.shelf-isbn-file-said {
  overflow-wrap: anywhere;
}
.shelf-isbn-results {
  margin: 0.5rem 0 0;
  padding-left: 1.5rem;
}
.shelf-isbn-results li {
  padding: 0.125rem 0;
  overflow-wrap: anywhere;
}
</style>
