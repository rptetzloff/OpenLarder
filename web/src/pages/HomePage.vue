<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { listSources, shownAuthors, shownTitle } from "../books";
import { coverColor } from "../coverColor";
import IndexRow from "../components/IndexRow.vue";
import IngredientPicker from "../components/IngredientPicker.vue";
import PageBand from "../components/PageBand.vue";
import Shelf, { type ShelfBook } from "../components/Shelf.vue";
import { type Example, findExamples } from "../examples";
import type { Named } from "../ingredients";
import { exampleRecipe, type Recipe } from "../recipes";

// The front page (Ray's redesign spec, 2026-12-08, its 3.1): on the band,
// the search and a shelf of the newest books; under it, searching by what
// you have, and one real recipe as the site shows it.

// The search is a plain form to /search, so it works before the page's
// script has: words of a title go as q, as Search's own links send them.
// Chosen ingredients go as i.
const have = ref<Named[]>([]);
// As many as Search takes.
const MAX_INGREDIENTS = 30;
function findRecipes() {
  const query = new URLSearchParams();
  for (const i of have.value) query.append("i", i.id);
  location.href = `/search?${query}`;
}

// Finished searches to try (examples.ts).
const examples = ref<Example[]>([]);

// The shelf: the newest sources with a recipe (the cleanup spec's rule),
// as many as a desktop's row holds; and how many sources there are in all,
// for the link to them.
const SHELF = 16;
const shelf = ref<ShelfBook[] | null>(null);
const sources = ref<number | null>(null);

// One recipe as an entry, as it would be found: a different one each day.
const example = ref<Recipe | null>(null);
const examplePage = computed(() => {
  const page = example.value?.pages.find((p) => p.page);
  return page ?? null;
});
const exampleBy = computed(() => {
  const credits = example.value?.source.credits ?? [];
  if (!credits.length) return "";
  return credits.length > 1 ? `${credits[0].name} and others` : credits[0].name;
});
const exampleDiets = computed(() =>
  (example.value?.tags ?? []).filter((t) => t.kind === "diet").map((t) => t.name),
);
const exampleNeeds = computed(() => {
  const r = example.value;
  if (!r) return "";
  if (r.equipment.length) return `Needs ${r.equipment.map((n) => n.text).join(", ")}`;
  return r.equipment_checked ? "No special equipment" : "";
});
function ingredientNames(r: Recipe) {
  const names = r.lines.map((l) => l.options[0]?.ingredient?.name ?? l.options[0]?.name ?? l.text);
  return [...new Set(names)].join(", ");
}

onMounted(async () => {
  document.title = "OpenLarder";
  findExamples().then((found) => (examples.value = found));
  exampleRecipe()
    .then((r) => (example.value = r))
    .catch(() => (example.value = null));
  listSources("", 0, 1)
    .then((all) => (sources.value = all.total))
    .catch(() => (sources.value = null));
  const newest = await listSources("", 0, SHELF, "recent", [], 1).catch(() => null);
  shelf.value = (newest?.sources ?? []).map((s) => ({
    id: s.id,
    title: shownTitle(s).title,
    by: shownAuthors(s).join(" and ") || s.host || "",
    href: `/sources/${s.id}`,
    color: s.cover_color,
    recipes: s.recipes,
  }));
});
</script>

<template>
  <article class="wide home">
    <PageBand>
      <div class="home-head">
        <h1>Find the recipe on your shelf.</h1>
        <p class="home-lede">
          A free reference to where recipes live: which cookbook, magazine or website, which page,
          and what goes in it.
        </p>
      </div>
      <form class="home-search" role="search" action="/search" method="get">
        <label for="home-q">Recipe title</label>
        <div class="home-search-row">
          <input id="home-q" name="q" type="search" autocomplete="off" maxlength="200" />
          <button type="submit" class="primary">Search</button>
        </div>
        <a href="#cook-with" class="home-jump">Cook with what you have</a>
      </form>

      <template #extra>
        <section class="home-shelf" aria-labelledby="shelf-title">
          <h2 id="shelf-title" class="visually-hidden">Recently indexed</h2>
          <Shelf v-if="shelf?.length" :books="shelf" labelledby="shelf-title" />
          <p v-else-if="shelf" class="status">Nothing indexed yet.</p>
          <p class="home-browse">
            <a href="/sources"
              >Browse all{{ sources === null ? "" : ` ${sources}` }}
              {{ sources === 1 ? "source" : "sources" }}</a
            >
          </p>
        </section>
      </template>
    </PageBand>

    <div class="home-columns">
      <section id="cook-with" aria-labelledby="cook-with-title">
        <h2 id="cook-with-title">Cook with what you have</h2>
        <IngredientPicker
          input-id="home-have"
          label="Add what you have"
          placeholder="Add an ingredient"
          :exclude="have.map((i) => i.id)"
          :disabled="have.length >= MAX_INGREDIENTS"
          @pick="(i) => have.length < MAX_INGREDIENTS && have.push(i)"
        />
        <ul v-if="have.length" class="chosen">
          <li v-for="(i, n) in have" :key="i.id">
            {{ i.name }}
            <button
              type="button"
              class="remove"
              :aria-label="`Remove ${i.name}`"
              @click="have.splice(n, 1)"
            >
              ×
            </button>
          </li>
        </ul>
        <button v-if="have.length" type="button" class="primary" @click="findRecipes">
          Find recipes
        </button>
        <p class="help">Up to 30 ingredients. Recipes using more of them rank higher.</p>
        <p v-if="examples.length" class="try">
          <span class="muted">Try:</span>
          <!-- Named by what it does and the words on it: a name that
               left the visible words out would fail speech control. -->
          <a v-for="e in examples" :key="e.href" :href="e.href"
            ><span class="visually-hidden">Search for recipes using </span
            ><span class="chip">{{ e.label }}</span></a
          >
        </p>
      </section>

      <section v-if="example" aria-labelledby="get-back-title" class="get-back">
        <h2 id="get-back-title">What you get back</h2>
        <p class="get-back-how">
          Where a recipe is and what goes in it. The amounts and the method stay in the book.
        </p>
        <ul class="index-list">
          <IndexRow
            :href="`/recipes/${example.id}`"
            :title="example.title"
            :pages="examplePage?.page ? [examplePage.page] : []"
            :color="coverColor(example.source.title, examplePage?.cover_color)"
          >
            <template #where>
              <a :href="`/sources/${example.source.id}`">{{ example.source.title }}</a
              ><template v-if="exampleBy"> · {{ exampleBy }}</template>
            </template>
            <p class="get-back-line">
              <span class="get-back-label">What goes in it:</span> {{ ingredientNames(example) }}
            </p>
            <p v-if="exampleNeeds" class="get-back-line">{{ exampleNeeds }}</p>
            <p v-if="exampleDiets.length" class="get-back-line">
              <span class="get-back-label">Tagged:</span> {{ exampleDiets.join(", ") }}
            </p>
          </IndexRow>
        </ul>
      </section>
    </div>
  </article>
</template>

<style scoped>
/* The headline and the line under it: side by side on a desktop. */
.home-head {
  display: grid;
  gap: 0.75rem 2.5rem;
  align-items: end;
}
.home-head h1 {
  font-size: clamp(var(--text-3xl), 5vw, var(--text-5xl));
}
.home-lede {
  margin: 0;
  max-width: 32rem;
  color: var(--muted);
  font-size: var(--text-lg);
}
@media (min-width: 56rem) {
  .home-head {
    grid-template-columns: minmax(0, 1.3fr) minmax(0, 1fr);
  }
}

/* The largest control on the page: 60px tall, up to 760px wide. */
.home-search {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  justify-items: start;
  gap: 0.375rem;
  max-width: 47.5rem;
  margin-top: 1.75rem;
}
.home-search label {
  font-weight: 600;
}
.home-search-row {
  /* A grid, not a flex row: the box's column can't be wider than what's
     left beside the button, whatever width a browser gives a search box
     of its own. As flex rows, the form and this put the button 20px (the
     form's gap) past a 360px screen in CI's Chrome, and not in Windows'. */
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  justify-self: stretch;
  gap: 0.5rem;
}
.home-search input {
  width: 100%;
  min-width: 0;
  height: 3.75rem;
  box-sizing: border-box;
  padding: 0 1rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg);
  color: var(--fg);
  font: inherit;
  font-size: var(--text-lg);
}
.home-search button.primary {
  min-height: 3.75rem;
  padding: 0 1.5rem;
}
.home-jump {
  display: inline-flex;
  align-items: center;
  min-height: 2.75rem;
  font-weight: 600;
}

.home-shelf {
  margin-top: 2rem;
  --shelf-under: var(--band);
}
.home-browse {
  margin: 0.5rem 0 0;
}
.home-browse a {
  display: inline-flex;
  align-items: center;
  min-height: 2.75rem;
  font-weight: 600;
}

.home-columns {
  display: grid;
  gap: 2.5rem 3rem;
  margin-top: 1rem;
}
@media (min-width: 56rem) {
  .home-columns {
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  }
}
.home-columns h2 {
  margin: 0 0 1rem;
  font-size: var(--text-2xl);
}
.chosen {
  margin-bottom: 0.75rem;
}
.chosen li {
  background: var(--chip);
  border-color: transparent;
}
.help {
  margin: 0.5rem 0 0;
  color: var(--muted);
  font-size: var(--text-sm);
}
.get-back .index-list {
  margin: 0;
  padding: 0;
  list-style: none;
}
.get-back-how {
  margin: 0 0 1rem;
  color: var(--muted);
}
.get-back-line {
  margin: 0.25rem 0 0;
  font-size: 0.9375rem;
}
.get-back-label {
  font-weight: 600;
}

/* The example searches: chips like a tag's, each 44px to tap. */
.try {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0 0.5rem;
  margin: 0.25rem 0 0;
  font-size: var(--text-sm);
}
.try a {
  display: inline-flex;
  align-items: center;
  min-height: 2.75rem;
  color: var(--fg);
  text-decoration: none;
}
.try .chip {
  padding: 0.125rem 0.625rem;
  border-radius: 999px;
  background: var(--chip);
}
.try a:hover .chip,
.try a:focus-visible .chip {
  text-decoration: underline;
}
</style>
