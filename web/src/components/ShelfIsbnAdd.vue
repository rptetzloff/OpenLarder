<script setup lang="ts">
// Books added to your shelf, or your want list, by their ISBNs, pasted or
// scanned as a batch (*Ray, 2026-12-06: "bulk add books to shelf or want
// list"; asked: one choice for the batch, and a book not here added from
// Open Library and asked to be indexed*). Sent one at a time, so each line
// says what happened as it does, and Open Library is asked at a person's
// pace; Stop ends it after the one in hand.
import { computed, ref } from "vue";
import { type ShelfState, type ShelvedByIsbn, isbnsIn, shelveByIsbn } from "../shelf";

const props = defineProps<{ publishesDirectly: boolean }>();
const emit = defineEmits<{ done: [] }>();

const text = ref("");
const state = ref<ShelfState>("have");
const running = ref(false);
const stopping = ref(false);
const results = ref<{ isbn: string; title: string | null; said: string; failed: boolean }[]>([]);
const isbns = computed(() => isbnsIn(text.value));
const doneCount = computed(() => results.value.length);
const total = ref(0);

const where = () => (state.value === "have" ? "your shelf" : "your want list");

function said(r: ShelvedByIsbn): string {
  switch (r.outcome) {
    case "added":
      return `On ${where()}.`;
    case "already":
      return r.had ? "You have it already: left on your shelf." : `On ${where()} already.`;
    case "new":
      return (
        `New to OpenLarder: added from Open Library, on ${where()}, and asked to be indexed.` +
        (props.publishesDirectly ? "" : " Others see it once a moderator has looked at it.")
      );
    case "waiting":
      return "Someone has added it already, and it's waiting for review.";
    case "not_found":
      return "Open Library doesn't know this ISBN.";
  }
}

async function run() {
  const batch = isbns.value;
  if (!batch.length) return;
  running.value = true;
  stopping.value = false;
  results.value = [];
  total.value = batch.length;
  for (const isbn of batch) {
    if (stopping.value) break;
    try {
      const r = await shelveByIsbn(isbn, state.value);
      results.value.push({ isbn, title: r.title, said: said(r), failed: false });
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
  <details class="add-panel shelf-isbn-add">
    <summary>Add books by ISBN</summary>
    <form @submit.prevent="run">
      <label for="shelf-isbns">ISBNs, one per line</label>
      <p id="shelf-isbns-help" class="help">
        Paste them, or scan the barcodes. A book not in OpenLarder yet is added from Open Library,
        and asked to be indexed.
      </p>
      <textarea
        id="shelf-isbns"
        v-model="text"
        rows="6"
        aria-describedby="shelf-isbns-help"
        :disabled="running"
        placeholder="9780393541113"
      ></textarea>
      <fieldset class="shelf-isbn-state">
        <legend>These are books</legend>
        <label><input v-model="state" type="radio" value="have" :disabled="running" /> I have</label>
        <label><input v-model="state" type="radio" value="want" :disabled="running" /> I want</label>
      </fieldset>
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
      <li v-for="r in results" :key="r.isbn" :class="{ error: r.failed }">
        <strong>{{ r.title ?? r.isbn }}</strong>
        <span v-if="r.title" class="muted"> ({{ r.isbn }})</span>: {{ r.said }}
      </li>
    </ol>
  </details>
</template>

<style scoped>
form {
  display: grid;
  gap: 0.5rem;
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
.shelf-isbn-state {
  display: flex;
  flex-wrap: wrap;
  gap: 0.25rem 1.25rem;
  border: none;
  margin: 0;
  padding: 0;
}
.shelf-isbn-state legend {
  padding: 0;
  margin-bottom: 0.25rem;
  font-weight: 600;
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
