<script setup lang="ts">
// Books as spines on a shelf (Ray's redesign spec, 2026-12-08, its 2.3): a
// row standing on a board, a bookend after the last, and the chosen book's
// card beside the bookend on a desktop and under the board on a phone.
//
// Choosing a spine selects it, lifting it and showing its card; choosing it
// again opens it (Ray, 2026-12-08: "Select, then open", phones too). Enter
// on a spine opens it at once, as a link's Enter does, and so does a click
// that opens a new tab. Without JavaScript each spine is a plain link.
//
// Too many to fit, the row scrolls sideways: a finger, a trackpad, or the
// arrow keys once it has focus, with a fade on the right while more remains.
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from "vue";
import BookSpine, { type SpineBook } from "./BookSpine.vue";

export interface ShelfBook extends SpineBook {
  // How many of its recipes are indexed.
  recipes: number;
}

const props = defineProps<{
  books: ShelfBook[];
  // The heading's id, to name the row.
  labelledby: string;
  // Books that aren't here yet, ordered or wanted: drawn faded.
  faded?: boolean;
}>();

const id = useId();
const selected = ref<string | null>(null);
const chosen = computed(() => props.books.find((b) => b.id === selected.value) ?? null);

let byEnter = false;
function onKey(e: KeyboardEvent) {
  byEnter = e.key === "Enter";
}
function onClick(e: MouseEvent, book: ShelfBook) {
  const opening =
    byEnter || e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0 || selected.value === book.id;
  byEnter = false;
  if (opening) return;
  e.preventDefault();
  selected.value = book.id;
}

const scroller = ref<HTMLElement | null>(null);
const overflowing = ref(false);
const more = ref(false);
function measure() {
  const el = scroller.value;
  if (!el) return;
  overflowing.value = el.scrollWidth > el.clientWidth + 1;
  more.value = el.scrollLeft + el.clientWidth < el.scrollWidth - 1;
}
let watcher: ResizeObserver | undefined;
onMounted(() => {
  measure();
  watcher = new ResizeObserver(measure);
  if (scroller.value) watcher.observe(scroller.value);
});
onBeforeUnmount(() => watcher?.disconnect());
watch(
  () => props.books.length,
  () => nextTick(measure),
);

const count = (n: number) => `${n} ${n === 1 ? "recipe" : "recipes"} indexed`;
</script>

<template>
  <div class="shelf" :class="{ faded }">
    <p :id="`${id}-how`" class="visually-hidden">
      Choose a book to see it beside the shelf; choose it again, or press Enter, to open it.
    </p>
    <div class="shelf-line">
      <div class="shelf-books" :class="{ more }">
        <!-- Focusable only when it scrolls, so the arrow keys can move it;
             a tab stop that does nothing otherwise. -->
        <div
          ref="scroller"
          class="shelf-scroller"
          role="group"
          :aria-labelledby="labelledby"
          :aria-describedby="`${id}-how`"
          :tabindex="overflowing ? 0 : undefined"
          @scroll.passive="measure"
        >
          <ul>
            <li v-for="b in books" :key="b.id">
              <BookSpine
                :book="b"
                :selected="b.id === selected"
                :faded="faded"
                :aria-describedby="b.id === selected ? `${id}-card` : undefined"
                @keydown="onKey"
                @click="onClick($event, b)"
              />
            </li>
          </ul>
        </div>
      </div>
      <span class="bookend" aria-hidden="true"></span>
      <div :id="`${id}-card`" class="shelf-card" aria-live="polite">
        <template v-if="chosen">
          <p class="shelf-card-title">{{ chosen.title }}</p>
          <p v-if="chosen.by" class="shelf-card-by">{{ chosen.by }}</p>
          <p class="shelf-card-count">{{ count(chosen.recipes) }}</p>
          <a :href="chosen.href" class="shelf-card-open">Open this book</a>
        </template>
        <p v-else class="shelf-card-hint">Choose a book to see it here.</p>
      </div>
      <span class="board" aria-hidden="true"></span>
    </div>
  </div>
</template>

<style scoped>
.shelf {
  /* What the fade fades into: the page, or the band it sits on. */
  --shelf-under: var(--bg);
}
.shelf-line {
  display: grid;
  grid-template-columns: minmax(0, max-content) auto minmax(12rem, 1fr);
  align-items: end;
}
.shelf-books {
  position: relative;
  grid-column: 1;
  grid-row: 1;
  min-width: 0;
}
.shelf-scroller {
  overflow-x: auto;
  scroll-snap-type: x proximity;
  /* Room above for a lifted spine (22px) and its outline, and at the sides
     for the outline, which the scroller would otherwise clip. */
  padding: 1.75rem 0.25rem 0;
  /* No scrollbar between the books and their board: a finger, a trackpad
     or the arrow keys move it, and the fade says there's more. */
  scrollbar-width: none;
}
.shelf-scroller::-webkit-scrollbar {
  display: none;
}
ul {
  display: flex;
  align-items: flex-end;
  gap: 2px;
  margin: 0;
  padding: 0;
  list-style: none;
}
li {
  flex: 0 0 auto;
  margin: 0;
  scroll-snap-align: start;
  line-height: 0;
}
.shelf-books.more::after {
  content: "";
  position: absolute;
  top: 0;
  right: 0;
  bottom: 0;
  width: 3rem;
  background: linear-gradient(to right, transparent, var(--shelf-under));
  pointer-events: none;
}
.bookend {
  grid-column: 2;
  grid-row: 1;
  width: 16px;
  height: 150px;
  background: var(--shelf);
}
/* The bookend of books not here yet, as faded as they are. */
.faded .bookend {
  background: color-mix(in srgb, var(--shelf) 55%, var(--shelf-under));
}
.board {
  grid-column: 1 / -1;
  grid-row: 2;
  height: 16px;
  background: var(--shelf);
}
.shelf-card {
  grid-column: 3;
  grid-row: 1;
  align-self: end;
  min-width: 0;
  padding: 0 0 1rem 1.5rem;
}
.shelf-card p {
  margin: 0 0 0.25rem;
  overflow-wrap: anywhere;
}
.shelf-card-title {
  font-size: var(--text-xl);
  font-weight: 700;
  line-height: 1.2;
}
.shelf-card-by,
.shelf-card-count,
.shelf-card-hint {
  color: var(--muted);
}
.shelf-card-open {
  display: inline-flex;
  align-items: center;
  min-height: 2.75rem;
  font-weight: 600;
}
/* A phone: three-quarters size, a 12px board, and the card under it. The
   third column is what the card's words widen: with two, a shelf of two
   books was made as wide as the card, and its bookend stood 60px from the
   last book. */
@media (max-width: 40rem) {
  .shelf-line {
    grid-template-columns: minmax(0, max-content) auto minmax(0, 1fr);
  }
  .bookend {
    width: 12px;
    height: 112px;
  }
  .board {
    height: 12px;
  }
  .shelf-card {
    grid-column: 1 / -1;
    grid-row: 3;
    padding: 0.75rem 0 0;
  }
}
</style>
