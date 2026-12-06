<script setup lang="ts">
// The books checked in a list, put on a shelf at once, as had, ordered or
// wanted (*Ray, 2026-12-06: "tick books in lists"; one choice a batch*).
// Along the bottom of the Sources list and search's results while someone
// is choosing; the page keeps what's checked, across "Show more" and
// search's pages.
import { ref, watch } from "vue";
import ShelfTarget from "./ShelfTarget.vue";
import { MAX_TICKED, type ShelfState, shelveTicked } from "../shelf";

const props = defineProps<{ ids: string[] }>();
const emit = defineEmits<{ clear: [] }>();

const sending = ref(false);
const said = ref("");
const failed = ref(false);
const shelf = ref<string | null>(null);
const state = ref<ShelfState>("have");

// What was said goes once something is checked: "Check a book first" is
// wrong as soon as one is, and a batch's result is about the last batch.
// Not when everything is unchecked, which a batch sent does itself.
watch(
  () => props.ids.length,
  (n) => {
    if (n) {
      said.value = "";
      failed.value = false;
    }
  },
);

const books = (n: number) => `${n.toLocaleString()} ${n === 1 ? "book" : "books"}`;
const AS: Record<ShelfState, string> = { have: "", ordered: ", as ordered", want: ", as wanted" };

async function send() {
  failed.value = false;
  // Pressed with nothing checked, or too much: said, not disabled, so the
  // button says why when pressed.
  if (!props.ids.length) {
    said.value = "Check a book first.";
    return;
  }
  if (props.ids.length > MAX_TICKED) {
    said.value = `At most ${MAX_TICKED.toLocaleString()} at once: uncheck ${(props.ids.length - MAX_TICKED).toLocaleString()}.`;
    return;
  }
  sending.value = true;
  said.value = "";
  try {
    const r = await shelveTicked(props.ids, state.value, shelf.value);
    // A book already on one of the shelf's owner's shelves stays where it
    // is (routers/shelf.py), so "already" says "on a shelf", not which.
    const parts = [`${books(r.added)} put on ${r.shelf_name}${AS[state.value]}`];
    if (r.already) parts.push(`${books(r.already)} on a shelf already`);
    if (r.skipped) parts.push(`${books(r.skipped)} you can't add`);
    said.value = parts.join("; ") + ".";
    emit("clear");
  } catch (e) {
    failed.value = true;
    said.value = e instanceof Error ? e.message : String(e);
  } finally {
    sending.value = false;
  }
}

function clear() {
  said.value = "";
  emit("clear");
}
</script>

<template>
  <div class="shelf-choose-bar" role="region" aria-label="Books you've checked">
    <p class="ticked-count">{{ ids.length ? `${books(ids.length)} checked` : "Check the books to add" }}</p>
    <ShelfTarget id="ticked-to" v-model:shelf="shelf" v-model:state="state" :disabled="sending" />
    <div class="ticked-actions">
      <button type="button" class="primary" :disabled="sending" @click="send">Add them</button>
      <button v-if="ids.length" type="button" class="secondary" :disabled="sending" @click="clear">
        Uncheck all
      </button>
    </div>
    <p class="ticked-said" :class="{ error: failed }" role="status">{{ said }}</p>
  </div>
</template>

<style scoped>
.shelf-choose-bar {
  position: sticky;
  bottom: 0;
  z-index: 5;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem 1rem;
  margin-top: 1.5rem;
  padding: 0.75rem 1rem;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 8px 8px 0 0;
}
.ticked-count {
  margin: 0;
  font-weight: 600;
  flex-basis: 100%;
}
.ticked-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
}
.ticked-said {
  flex-basis: 100%;
  margin: 0;
}
</style>
