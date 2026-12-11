<script setup lang="ts">
// One recipe as an entry in a cookbook's index (Ray's redesign spec,
// 2026-12-08, its 2.2): the title, a line of dots, and the page number,
// all one link to the recipe; under it where it is, and then whatever the
// list adds (what you have of it, what it needs).
//
// A source with no page number (a website, a show) has no dots and no
// number. A screen reader hears "Lemon Tart, page 142": the dots are
// decoration. Several pages, one an edition's, read "142 / 156".
//
// The color bar on its left is its source's cover color; decoration too.
// Rows are an <li>: the list they're in is the page's.
//
// A list of other things borrows it with a count where the page number
// would be (the admin overview's rows): `counted` says so, and then the
// number isn't read out as a page. A row with nowhere to lead (a figure
// and no page of its own) has no `href`, and is words, not a link. Where
// the list's heading says what is counted (the Ingredients list's
// "Recipes"), `unit` says it after each number to a screen reader, which
// has no column to look up: "Butter, 12 recipes".
import { computed } from "vue";

const props = withDefaults(
  defineProps<{
    href?: string;
    title: string;
    pages?: string[];
    // The number is a count of something, not a page.
    counted?: boolean;
    // What it counts, read out after it and not shown; a count without
    // being told so.
    unit?: string;
    // Its source's cover color; no bar without one.
    color?: string;
    // The heading the title is, under the list's own heading.
    // 4 under a chapter's own heading, on a book's page.
    level?: 2 | 3 | 4;
    // In a sidebar ("More from this book"): closer together, the title
    // at the weight of the words around it, and no rule between rows.
    compact?: boolean;
  }>(),
  { href: undefined, pages: () => [], unit: undefined, color: undefined, level: 3, compact: false },
);
const page = computed(() => [...new Set(props.pages)].join(" / "));
</script>

<template>
  <li class="index-row" :class="{ compact }">
    <span v-if="color" class="index-bar" aria-hidden="true" :style="{ '--cover': color }"></span>
    <div class="index-body">
      <component :is="href ? 'a' : 'div'" :href="href" class="index-link">
        <component :is="`h${level}`" class="index-title">{{ title }}</component>
        <template v-if="page">
          <span class="index-dots" aria-hidden="true"></span>
          <span class="index-page"
            ><span class="visually-hidden">{{ counted || unit ? ", " : ", page " }}</span
            >{{ page
            }}<span v-if="unit" class="visually-hidden">&nbsp;{{ unit }}</span></span
          >
        </template>
      </component>
      <p v-if="$slots.where" class="index-where"><slot name="where" /></p>
      <slot />
    </div>
    <div v-if="$slots.actions" class="index-actions"><slot name="actions" /></div>
  </li>
</template>

<style scoped>
.index-row {
  display: flex;
  gap: 0.875rem;
  min-height: 2.75rem;
  padding: 0.75rem 0;
  border-bottom: 1px solid var(--line);
}
.index-bar {
  flex: none;
  align-self: stretch;
  width: 10px;
  border-radius: 2px;
  background: var(--cover);
}
/* A drawn cover's color is dark, for the cream words on it, and nearly
   the dark page's own: an edge, so the bar is still seen there. */
:global(:root[data-theme="dark"]) .index-bar {
  box-shadow: inset 0 0 0 1px var(--border);
}
/* From nothing, not its contents' width: a title of one long word made
   it as wide as the word, and on a phone it wrapped under the bar. */
.index-body {
  flex: 1 1 0;
  min-width: 0;
}
/* The dots and the number sit on the title's last line, however many
   lines it wraps to: aligned to the last baseline, not the first. */
.index-link {
  display: flex;
  align-items: last baseline;
  gap: 0.375rem;
  color: var(--fg);
  text-decoration: none;
}
.index-title {
  flex: 0 1 auto;
  min-width: 0;
  margin: 0;
  font-size: 1.0625rem;
  font-weight: 600;
  letter-spacing: normal;
  line-height: 1.35;
}
.compact.index-row {
  padding: 0;
  border-bottom: none;
}
/* The link is the row, so the row's 44px is its to tap: a line and the
   space over and under it, with the number still on the title's last line. */
.compact .index-link {
  padding-block: 0.6875rem;
}
.compact .index-title {
  font-size: var(--text-md);
  font-weight: 400;
}
a.index-link:hover .index-title {
  text-decoration: underline;
}
.index-dots {
  flex: 1 1 1.5rem;
  min-width: 1rem;
  border-bottom: 2px dotted var(--leader);
}
.index-page {
  flex: none;
  color: var(--page-number);
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}
.index-where {
  margin: 0.125rem 0 0;
  color: var(--muted);
  font-size: 0.9375rem;
}
.index-actions {
  flex: none;
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  gap: 0.5rem;
}
@media (max-width: 40rem) {
  .index-row {
    flex-wrap: wrap;
    gap: 0.5rem 0.75rem;
  }
  .index-bar {
    width: 8px;
  }
  /* Their own row, under the entry, from beside the bar. The row's width
     with the space beside the bar inside it: added to it, the row was
     20px wider than a phone (found on Saved recipes, the first to have
     actions). */
  .index-actions {
    box-sizing: border-box;
    flex-basis: 100%;
    padding-left: calc(8px + 0.75rem);
  }
}
</style>
