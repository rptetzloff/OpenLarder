<script setup lang="ts">
// One book on a shelf, as its spine (Ray's redesign spec, 2026-12-08, its
// 2.3): a link to the book, its title set upright along it.
//
// Its size is the book's own and the same on every visit (spine.ts); its
// color is the cover's, or the drawn one where the cover's hasn't been
// taken, with the title in whichever ink reads better on it. Selecting
// and opening are the shelf's (Shelf.vue): this draws the spine and passes
// its events up.
//
// A screen reader hears "Title, by Author": the visible title comes first,
// so the name speech control is given still works.
import { computed } from "vue";
import { coverColor } from "../coverColor";
import { spineColors, spineSize } from "../spine";

export interface SpineBook {
  id: string;
  title: string;
  // Who wrote it, as one line: "Ann Author and Bea Baker".
  by: string;
  href: string;
  // Its cover's color, where taken (cover_colors.py).
  color?: string | null;
}

// faded: a book that isn't here yet (spine.ts), its background only.
const props = defineProps<{ book: SpineBook; selected?: boolean; faded?: boolean }>();

const size = computed(() => spineSize(props.book.id));
const colors = computed(() =>
  spineColors(coverColor(props.book.title, props.book.color), props.faded),
);
// 13px on the narrowest, 15px on the widest.
const type = computed(() => (size.value.width < 46 ? 13 : size.value.width < 56 ? 14 : 15));
const name = computed(() => (props.book.by ? `${props.book.title}, by ${props.book.by}` : props.book.title));
</script>

<template>
  <a
    :href="book.href"
    class="spine"
    :class="[`ink-${colors.ink}`, { selected, faded }]"
    :aria-label="name"
    :style="{
      '--w': size.width,
      '--h': size.height,
      '--type': type,
      background: colors.background,
    }"
    ><span class="spine-title">{{ book.title }}</span></a
  >
</template>

<style scoped>
.spine {
  /* Desktop size; a phone draws it at 75% (the redesign's 2.3). */
  --scale: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  box-sizing: border-box;
  width: calc(var(--w) * var(--scale) * 1px);
  height: calc(var(--h) * var(--scale) * 1px);
  padding: 0.625rem 0;
  border-radius: 2px 2px 0 0;
  overflow: hidden;
  text-decoration: none;
  /* An edge in its own ink, faint, and a darker inner left edge: a cover
     the color of what it stands on (the band's green is one of the drawn
     covers') is still a book. */
  box-shadow:
    inset 0 0 0 1px color-mix(in srgb, currentColor 35%, transparent),
    inset 3px 0 0 color-mix(in srgb, var(--spine-ink-dark) 30%, transparent);
  transition: transform 0.15s ease;
}
/* Doubled, to outrank the band's color for its links (.page-band a). */
.spine.ink-dark {
  color: var(--spine-ink-dark);
}
.spine.ink-light {
  color: var(--spine-ink-light);
}
.spine-title {
  writing-mode: vertical-rl;
  max-height: 100%;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
  font-size: calc(var(--type) * var(--scale) * 1px);
  font-weight: 700;
  line-height: 1.1;
}
/* At 75% the title still has 13px: 10px would be too small to read. */
@media (max-width: 40rem) {
  .spine {
    --scale: 0.75;
  }
  .spine-title {
    font-size: 13px;
  }
}
.spine:hover .spine-title {
  text-decoration: underline;
}
.spine.selected {
  transform: translateY(-22px);
  outline: 3px solid var(--shelf);
  outline-offset: 0;
}
@media (prefers-reduced-motion: reduce) {
  .spine {
    transition: none;
  }
  .spine.selected {
    transform: none;
  }
}
</style>
