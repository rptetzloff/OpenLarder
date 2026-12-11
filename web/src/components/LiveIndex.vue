<script setup lang="ts">
// The search box that answers as you type, as a book's index would (Ray's
// redesign spec, 2026-12-08, its 2.7): head terms with the letters typed
// marked, and under each a few recipes, their book and page.
//
// It is the box and its panel; the form, the label and the button are the
// page's. The button goes in the slot, so it stays beside the box. Without
// JavaScript, or when the index doesn't answer, nothing opens and the form
// submits as it always did.
//
// The box is a combobox (which says by itself that what it opens is a
// listbox: with aria-haspopup written out too, axe can't decide whether
// aria-controls is right) and the panel's list a listbox of groups: Down and
// Up go through the entries, across the groups; Enter opens the one marked,
// or submits the form when none is; Escape closes it and keeps the text.
// The count is said once the typing has stopped, not at every letter.
//
// On a phone the box goes to the top of the screen with a Cancel button,
// and the index fills the screen under it.
//
// An ingredient found by another name it goes by has that name beside its
// own, with the letters marked there: "Eggplant (Aubergine)".
//
// What it adds to the spec: under an ingredient or a source, a last entry
// for its own page. A head term isn't an entry, so the keyboard would never
// reach the ingredient or the book that was typed.
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { useNarrow } from "../narrow";
import { type LiveIndexFound, liveIndex, marked, MIN_LETTERS, tidy } from "../searchIndex";

const text = defineModel<string>({ default: "" });
defineProps<{
  inputId: string;
  name?: string;
  placeholder?: string;
  // The home page's box: 60px tall.
  large?: boolean;
}>();

// 150ms after a key (the spec): a word typed at speed asks once or twice.
const WAIT = 150;
// And the count is said after this long with nothing typed.
const SETTLED = 700;

const uid = useId();
const listId = `${uid}-list`;
const root = ref<HTMLElement>();
const input = ref<HTMLInputElement>();
const found = ref<LiveIndexFound | null>(null);
// The text `found` answers.
const answered = ref("");
const open = ref(false);
const active = ref(-1);
const said = ref("");
const narrow = useNarrow();
const full = computed(() => open.value && narrow.value);

interface Option {
  id: string;
  href: string;
  label: string;
  book?: string;
  page?: string | null;
}
const groups = computed(() => {
  let n = 0;
  return (found.value?.groups ?? []).map((g, gi) => {
    const options: Option[] = g.entries.map((e) => ({
      id: `${uid}-o${n++}`,
      href: `/recipes/${e.recipe_id}`,
      label: e.label,
      book: e.source_title,
      page: e.page,
    }));
    if (g.id && g.term_kind !== "word")
      options.push({
        id: `${uid}-o${n++}`,
        href: g.term_kind === "book" ? `/sources/${g.id}` : `/ingredients/${g.id}`,
        label: g.term_kind === "book" ? "Everything in it" : "Everything with it",
      });
    return { key: `${g.term_kind}:${g.term}`, labelId: `${uid}-g${gi}`, term: g, options };
  });
});
const options = computed(() => groups.value.flatMap((g) => g.options));
const count = computed(() => {
  const n = found.value?.total ?? 0;
  return n === 0 ? "No entries" : `${n.toLocaleString()} ${n === 1 ? "entry" : "entries"}`;
});
const all = computed(() => `/search?${new URLSearchParams({ q: answered.value })}`);

let timer: ReturnType<typeof setTimeout> | undefined;
let settle: ReturnType<typeof setTimeout> | undefined;
let asking: AbortController | undefined;

function close() {
  open.value = false;
  active.value = -1;
  said.value = "";
  clearTimeout(settle);
}

function typed(event: Event) {
  clearTimeout(timer);
  clearTimeout(settle);
  asking?.abort();
  active.value = -1;
  const q = tidy((event.target as HTMLInputElement).value);
  if (q.length < MIN_LETTERS) {
    found.value = null;
    close();
    return;
  }
  timer = setTimeout(async () => {
    const mine = (asking = new AbortController());
    try {
      const got = await liveIndex(q, mine.signal);
      if (mine.signal.aborted) return;
      found.value = got;
      answered.value = q;
      // Only for someone still in the box: an answer that comes after they
      // have left opens nothing.
      if (root.value?.contains(document.activeElement)) {
        open.value = true;
        settle = setTimeout(() => (said.value = count.value), SETTLED);
      }
    } catch {
      // Refused, offline or cancelled for the next letter: no index, and
      // the form still searches.
      if (!mine.signal.aborted) {
        found.value = null;
        close();
      }
    }
  }, WAIT);
}

function move(by: 1 | -1) {
  const n = options.value.length;
  if (!n) return;
  active.value = active.value === -1 ? (by === 1 ? 0 : n - 1) : (active.value + by + n) % n;
  void nextTick(() =>
    document.getElementById(options.value[active.value].id)?.scrollIntoView({ block: "nearest" }),
  );
}

function key(event: KeyboardEvent) {
  if (event.key === "ArrowDown" || event.key === "ArrowUp") {
    if (!found.value) return;
    event.preventDefault();
    if (!open.value) open.value = true;
    else move(event.key === "ArrowDown" ? 1 : -1);
  } else if (event.key === "Enter") {
    const chosen = open.value ? options.value[active.value] : undefined;
    if (chosen) {
      event.preventDefault();
      location.assign(chosen.href);
    } else close();
  } else if (event.key === "Escape" && open.value) {
    // A search box empties itself at Escape: not while this is open.
    event.preventDefault();
    close();
  }
}

function focused() {
  if (found.value && answered.value === tidy(text.value)) open.value = true;
}

function left(event: FocusEvent) {
  // On a phone it stays until Cancel: a touch on the page under the keys
  // takes the focus, and would close what was being read.
  if (full.value) return;
  if (!root.value?.contains(event.relatedTarget as Node | null)) close();
}

function cancel() {
  close();
  input.value?.blur();
}

// "See them all" is the form's own search: the page decides what that is
// (Search keeps what else is chosen). Its address is for a new tab.
function seeAll(event: MouseEvent) {
  if (event.ctrlKey || event.metaKey || event.shiftKey || !input.value?.form) return;
  event.preventDefault();
  close();
  input.value.form.requestSubmit();
}

// The page under the index doesn't scroll with it.
watch(full, (is) => (document.documentElement.style.overflow = is ? "hidden" : ""));
onBeforeUnmount(() => {
  clearTimeout(timer);
  clearTimeout(settle);
  asking?.abort();
  document.documentElement.style.overflow = "";
});
</script>

<template>
  <div ref="root" class="live-index" :class="{ full }" @focusout="left">
    <div class="live-bar">
      <input
        :id="inputId"
        ref="input"
        v-model="text"
        class="live-input"
        :class="{ large }"
        type="search"
        :name="name"
        autocomplete="off"
        maxlength="200"
        :placeholder="placeholder"
        role="combobox"
        aria-autocomplete="list"
        :aria-expanded="open"
        :aria-controls="open ? listId : undefined"
        :aria-activedescendant="open && active >= 0 ? options[active].id : undefined"
        @input="typed"
        @keydown="key"
        @focus="focused"
      />
      <div class="live-submit"><slot /></div>
      <button v-if="full" type="button" class="live-cancel" @click="cancel">Cancel</button>
    </div>
    <!-- mousedown is stopped so the box keeps the focus, and the keys, when
         the panel is pressed; a link in it is still followed. -->
    <div v-if="open && found" class="live-panel off-band" @mousedown.prevent>
      <p class="live-count">
        <span>{{ count }} {{ found.total === 1 ? "matches" : "match" }} “{{ answered }}”</span>
        <a v-if="found.total" :href="all" @click="seeAll">See them all</a>
      </p>
      <div :id="listId" class="live-groups" role="listbox" :aria-label="`Index for ${answered}`">
        <div
          v-for="g in groups"
          :key="g.key"
          class="live-group"
          role="group"
          :aria-labelledby="g.labelId"
        >
          <div :id="g.labelId" class="live-term">
            <template v-for="(part, i) in marked(g.term.term, answered)" :key="i">
              <mark v-if="i === 1 && part">{{ part }}</mark>
              <template v-else>{{ part }}</template>
            </template>
            <!-- Found by another name it goes by: the letters are in that. -->
            <span v-if="g.term.also" class="live-also">
              (<template v-for="(part, i) in marked(g.term.also, answered)" :key="i"
                ><mark v-if="i === 1 && part">{{ part }}</mark
                ><template v-else>{{ part }}</template></template
              >)</span
            >
          </div>
          <a
            v-for="o in g.options"
            :id="o.id"
            :key="o.id"
            class="live-entry"
            :class="{ active: options[active]?.id === o.id, more: !o.book }"
            role="option"
            :aria-selected="options[active]?.id === o.id"
            :href="o.href"
            tabindex="-1"
          >
            <span class="live-label">{{ o.label }}</span>
            <template v-if="o.book">
              <span class="visually-hidden">, </span>
              <span class="live-dots" aria-hidden="true"></span>
              <span class="live-book">{{ o.book }}</span>
              <span v-if="o.page" class="live-page"
                ><span class="visually-hidden">, page </span>{{ o.page }}</span
              >
            </template>
          </a>
        </div>
      </div>
      <p v-if="options.length && !full" class="live-foot">
        Arrow keys move through entries. Enter opens one.
      </p>
    </div>
    <p class="visually-hidden" role="status" aria-live="polite">{{ said }}</p>
  </div>
</template>

<style scoped>
.live-index {
  position: relative;
}
.live-bar {
  /* A grid, not a flex row: the box's column can't be wider than what's
     left beside the button, whatever width a browser gives a search box of
     its own (HomePage's box ran 20px past a 360px screen as a flex row). */
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 0.5rem;
}
.live-input {
  width: 100%;
  min-width: 0;
  min-height: 2.75rem;
  box-sizing: border-box;
  padding: 0.625rem 0.75rem;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg);
  color: var(--fg);
  font: inherit;
}
.live-input.large {
  height: 3.75rem;
  padding: 0 1rem;
  font-size: var(--text-lg);
}
.live-submit {
  display: flex;
}
.live-submit:empty {
  display: none;
}

/* Over what's under the box: as wide as the box and its button, and never
   more than 760px (the spec). */
.live-panel {
  position: absolute;
  z-index: 30;
  top: calc(100% + 0.375rem);
  left: 0;
  width: min(47.5rem, 100%);
  box-sizing: border-box;
  padding: 0.75rem 1.5rem 1rem;
  border: 1px solid var(--line);
  border-radius: var(--radius-lg);
  background: var(--bg);
  color: var(--fg);
  box-shadow: var(--cover-shadow);
  font-weight: 400;
  text-align: left;
}
.live-count {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0 1rem;
  margin: 0;
  padding-bottom: 0.5rem;
  border-bottom: 1px solid var(--line);
  color: var(--muted);
  font-size: var(--text-sm);
  overflow-wrap: anywhere;
}
.live-count a {
  display: inline-flex;
  align-items: center;
  min-height: 2.75rem;
  font-weight: 600;
}
/* Two columns where each has 17rem, one where not. */
.live-groups {
  columns: 2 17rem;
  column-gap: 3rem;
  padding-top: 0.75rem;
}
.live-group {
  break-inside: avoid;
  padding-bottom: 0.75rem;
}
.live-term {
  font-family: var(--font-display, inherit);
  font-size: var(--text-lg);
  font-weight: 700;
  overflow-wrap: anywhere;
}
.live-term mark {
  border-radius: 2px;
  background: var(--mark);
  color: inherit;
}
/* The other name an ingredient was found by: beside its own, and lighter. */
.live-also {
  font-weight: 400;
}
/* An entry is a link in the page's own ink, as an index's line is: named
   with the panel so it outweighs the band's rule for its links (App.vue).
   The dots, the book and the page sit on the label's last line. */
.live-panel a.live-entry {
  display: flex;
  align-items: baseline;
  align-items: last baseline;
  gap: 0.375rem;
  min-height: 2.25rem;
  box-sizing: border-box;
  padding: 0.375rem 0.375rem 0.375rem 1rem;
  border-radius: var(--radius-sm);
  color: var(--fg);
  text-decoration: none;
}
.live-entry:hover .live-label,
.live-entry.active .live-label {
  text-decoration: underline;
}
/* The entry the keys are on: the ring a focused link has, since the focus
   itself stays in the box. */
.live-entry.active {
  box-shadow: inset 0 0 0 2px var(--focus);
}
.live-label {
  min-width: 0;
  overflow-wrap: anywhere;
}
.live-panel a.live-entry.more .live-label {
  color: var(--link);
  font-weight: 600;
}
.live-dots {
  flex: 1 1 1rem;
  min-width: 1rem;
  border-bottom: 2px dotted var(--leader);
  transform: translateY(-0.25em);
}
/* The book keeps its line while it's under two fifths of the row: a long
   label is what wraps. */
.live-book {
  flex: none;
  max-width: 40%;
  color: var(--muted);
  font-size: var(--text-sm);
  text-align: right;
  overflow-wrap: anywhere;
}
.live-page {
  min-width: 2ch;
  color: var(--page-number);
  font-weight: 700;
  text-align: right;
  font-variant-numeric: tabular-nums;
}
.live-foot {
  margin: 0;
  padding-top: 0.625rem;
  border-top: 1px solid var(--line);
  color: var(--muted);
  font-size: var(--text-sm);
}

/* On a phone: the whole screen, the box at its top on the band's green. */
.live-index.full {
  position: fixed;
  z-index: 100;
  inset: 0;
  /* Whatever margin the page gave the box's row would hold this off the
     screen's edge. */
  margin: 0;
  display: flex;
  flex-direction: column;
  background: var(--bg);
}
.full .live-bar {
  flex: none;
  align-items: center;
  padding: 0.625rem 0.75rem;
  background: var(--band);
}
.full .live-submit {
  display: none;
}
.live-cancel {
  min-height: 2.75rem;
  padding: 0 0.5rem;
  border: 0;
  background: none;
  color: var(--on-band);
  font: inherit;
  font-weight: 600;
  cursor: pointer;
}
.full .live-panel {
  position: static;
  flex: 1;
  width: auto;
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
  padding: 0.5rem 1rem 1.5rem;
  border: 0;
  border-radius: 0;
  box-shadow: none;
}
/* The book on a line of its own, under the entry. */
.full .live-panel a.live-entry {
  display: grid;
  grid-template-columns: auto minmax(1rem, 1fr) auto;
  grid-template-areas: "label dots page" "book book book";
  column-gap: 0.375rem;
  min-height: 2.75rem;
  padding: 0.5rem 0.25rem 0.5rem 0.75rem;
}
.full .live-label {
  grid-area: label;
}
.full .live-dots {
  grid-area: dots;
  align-self: end;
  transform: translateY(-0.45em);
}
.full .live-page {
  grid-area: page;
}
.full .live-book {
  grid-area: book;
  max-width: none;
  text-align: left;
}
</style>
