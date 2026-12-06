<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import {
  type BookOnShelf,
  type OnShelf,
  type ShelfState,
  onShelf,
  putOnShelf,
  shelfName,
  takeOffShelf,
} from "../shelf";
import PillToggle from "./PillToggle.vue";

// A book's "I have this book" (routers/shelf.py): a pill toggle (Ray's
// cleanup pass, 2026-11-11), pressed when it's on the shelf; with several
// editions, when the one shown is the one you have. "I want this book"
// beside it (Ray, 2026-11-14), and "I've ordered it" between (Ray,
// 2026-12-06): a book on a shelf is one of the three, so pressing one lets
// go of the other, and those further from had aren't offered for a book
// you have.
//
// With more than one shelf you may change, yours or one shared with you, a
// Shelf box says which the pills are for (Ray, 2026-12-06: shelves in
// places, a book on two if there's a copy on each). Under them, every shelf
// it's on.
const props = defineProps<{
  sourceId: string;
  // The book's editions, labelled as the page labels them.
  editions: { id: string; label: string }[];
  // The edition the page shows.
  shown: string | null;
}>();
// The edition on your shelf, or a shelf shared with you, once known, for
// the page to show; and whether you only want the book, for the page to
// put where to buy it first.
const emit = defineEmits<{ mine: [editionId: string]; wanted: [yes: boolean] }>();

const state = ref<OnShelf | null>(null);
const here = ref<string | null>(null);
const busy = ref(false);
const error = ref("");
const said = ref("");
const several = computed(() => props.editions.length > 1);
const label = (editionId: string | null) =>
  props.editions.find((e) => e.id === editionId)?.label ?? null;

const editable = computed(() => (state.value?.shelves ?? []).filter((s) => s.editable));
// The shelf the pills are for.
const target = computed<BookOnShelf | null>(
  () => editable.value.find((s) => s.shelf_id === here.value) ?? null,
);
const now = computed<ShelfState | null>(() => target.value?.state ?? null);
// Every shelf it's on.
const on = computed(() => (state.value?.shelves ?? []).filter((s) => s.state));
// Of several editions, another than the one shown is the one you have.
const another = computed(
  () =>
    several.value &&
    now.value === "have" &&
    !!target.value?.edition_id &&
    target.value.edition_id !== props.shown,
);
const pressed = computed(() => now.value === "have" && !another.value);

function took(next: OnShelf) {
  state.value = next;
  const mine = next.shelves.filter((s) => s.mine);
  emit(
    "wanted",
    mine.some((s) => s.state === "want") && !mine.some((s) => s.state && s.state !== "want"),
  );
  // The pills stay on the shelf chosen; at first, the one it's on, else
  // your first.
  if (!editable.value.some((s) => s.shelf_id === here.value))
    here.value =
      (editable.value.find((s) => s.state) ?? editable.value.find((s) => s.mine) ?? editable.value[0])
        ?.shelf_id ?? null;
}

onMounted(async () => {
  try {
    took(await onShelf(props.sourceId));
    const shelves = state.value!.shelves;
    const edition = (shelves.find((s) => s.mine && s.edition_id) ?? shelves.find((s) => s.edition_id))
      ?.edition_id;
    if (edition) emit("mine", edition);
  } catch {
    // Shown as on no shelf; adding says what's wrong.
    state.value = { source_id: props.sourceId, shelves: [] };
  }
});

async function act(job: () => Promise<OnShelf | void>, done: string) {
  // A press while the last one is still being saved does nothing. The
  // pills aren't disabled for it: a button that's disabled while it has
  // focus loses it, and whoever pressed it by keyboard is back at the top
  // of the page.
  if (busy.value) return;
  busy.value = true;
  error.value = "";
  said.value = "";
  try {
    took((await job()) ?? (await onShelf(props.sourceId)));
    said.value = done;
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    busy.value = false;
  }
}

// What the pills say has happened, of the shelf they're for.
const where = () => (target.value ? shelfName(target.value) : "your shelf");
// One edition is the one owned; of several, the one shown.
const edition = () => (several.value ? props.shown : (props.editions[0]?.id ?? null));
const put = (s: ShelfState) => putOnShelf(props.sourceId, edition(), s, here.value ?? undefined);
const off = () => takeOffShelf(here.value!, props.sourceId);

function toggle(s: ShelfState, words: string) {
  if (s === "have" ? pressed.value : now.value === s) act(off, `Taken off ${where()}`);
  else act(() => put(s), `On ${where()}${words}`);
}
const remove = (s: BookOnShelf) =>
  act(() => takeOffShelf(s.shelf_id, props.sourceId), `Taken off ${shelfName(s)}`);

const AS: Record<ShelfState, string> = { have: "", ordered: ", ordered", want: ", wanted" };
// "Ann wants it: it's on Ann's Kitchen." or "On Loft, ordered: 2019."
function line(s: BookOnShelf) {
  const edition = several.value && s.state !== "want" ? label(s.edition_id) : null;
  return `On ${shelfName(s)}${AS[s.state!]}${edition ? `: ${edition}` : ""}.`;
}
</script>

<template>
  <div v-if="state" class="shelf-button">
    <p v-if="editable.length > 1" class="shelf-which">
      <label :for="`shelf-for-${sourceId}`">Shelf</label>
      <select :id="`shelf-for-${sourceId}`" v-model="here">
        <option v-for="s in editable" :key="s.shelf_id" :value="s.shelf_id">
          {{ shelfName(s) }}
        </option>
      </select>
    </p>
    <div class="shelf-pills">
      <PillToggle :pressed="pressed" icon="check" @toggle="toggle('have', '')">
        {{ several ? "I have this edition" : "I have this book" }}
      </PillToggle>
      <!-- Not for a book you have: it's arrived. -->
      <PillToggle
        v-if="now !== 'have'"
        :pressed="now === 'ordered'"
        icon="check"
        @toggle="toggle('ordered', ', ordered')"
      >
        I've ordered it
      </PillToggle>
      <!-- Nor this, for one you have or have ordered. -->
      <PillToggle
        v-if="now !== 'have' && now !== 'ordered'"
        :pressed="now === 'want'"
        icon="bookmark"
        @toggle="toggle('want', ', as a book you want')"
      >
        I want this book
      </PillToggle>
    </div>
    <ul v-if="on.length" class="shelf-others muted">
      <li v-for="s in on" :key="s.shelf_id">
        <a href="/shelf">{{ line(s) }}</a>
        <button
          v-if="s.editable && s.shelf_id !== here"
          type="button"
          class="secondary small"
          :disabled="busy"
          :aria-label="`Take it off ${shelfName(s)}`"
          @click="remove(s)"
        >
          Take it off
        </button>
      </li>
    </ul>
    <p class="visually-hidden" aria-live="polite">{{ said }}</p>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
  </div>
</template>

<style scoped>
.shelf-button {
  margin: 0.5rem 0 0.75rem;
  /* Not grown to fit the Shelf box: see below. */
  min-width: 0;
  max-width: 100%;
}
.shelf-button .shelf-which {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  margin: 0 0 0.5rem;
}
/* A select is as wide as its longest option, and a shelf's name may be
   long: nothing around it may grow to fit it, and it narrows instead. */
.shelf-which label {
  flex: none;
  font-weight: 600;
}
.shelf-which select {
  flex: 1 1 auto;
  min-width: 0;
  max-width: 100%;
}
.shelf-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
}
.shelf-button p {
  margin: 0.3rem 0 0;
}
.shelf-others {
  font-size: var(--text-sm);
  list-style: none;
  padding: 0;
  margin: 0.3rem 0 0;
  display: grid;
  gap: 0.2rem;
}
.shelf-others a {
  color: inherit;
  overflow-wrap: anywhere;
}
.shelf-others button {
  margin-left: 0.35rem;
}
</style>
