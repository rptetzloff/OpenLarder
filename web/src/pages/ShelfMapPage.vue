<script setup lang="ts">
// Your cookbooks on a map (*Ray, 2026-12-06: "so they can see all their
// cookbooks that have cuisine from a country"; asked: a shaded world map,
// tap a country, the books they have*). Each country is shaded by how many
// of your books are from it; tapping one goes to it in the list beside,
// which has every country with its books. The list is the page for a
// keyboard and a screen reader: the map's countries aren't each a stop.
//
// Disputed places are hatched and nobody's (*Ray: "the most neutral
// approach"*; scripts/world_map.py), drawn over the country that holds
// them, so tapping one chooses nothing.
//
// The books on your shelves and those shared with you (*Ray, 2026-12-06:
// "yes it should show shared... shared is intended for family situations
// (me and my wife)... there could be an additional option that doesn't
// show them"*): the option is search's choice of shelves (?sh=…), asked of
// someone who sees more than one.
import { computed, nextTick, ref, watch } from "vue";
import type { BookSummary } from "../books";
import Crumbs from "../components/Crumbs.vue";
import ShelfPicker from "../components/ShelfPicker.vue";
import SignInLink from "../components/SignInLink.vue";
import type { Me } from "../me";
import { type Shelf, myShelves } from "../shelf";
import {
  type MapCountry,
  type Outlines,
  SHADES,
  type ShelfMap,
  outlines,
  shadeOf,
  shelfMap,
} from "../shelfMap";

const props = defineProps<{ user: Me | null | undefined }>();
document.title = "Your cookbooks on a map · OpenLarder";

const found = ref<ShelfMap | null>(null);
const drawn = ref<Outlines | null>(null);
const error = ref("");
const chosen = ref("");
const shelfIds = ref<string[]>(new URLSearchParams(location.search).getAll("sh"));
const seenShelves = ref<Shelf[]>([]);

watch(
  () => props.user,
  async (user) => {
    if (!user || found.value) return;
    myShelves(false).then((s) => (seenShelves.value = s.shelves), () => {});
    try {
      [found.value, drawn.value] = await Promise.all([shelfMap(shelfIds.value), outlines()]);
    } catch (e) {
      error.value = e instanceof Error ? e.message : String(e);
    }
  },
  { immediate: true },
);

// Answers can arrive out of order as boxes are checked; only the latest counts.
let asked = 0;
async function reshelve() {
  const url = new URL(location.href);
  url.searchParams.delete("sh");
  for (const id of shelfIds.value) url.searchParams.append("sh", id);
  history.replaceState(null, "", url);
  chosen.value = "";
  const ticket = ++asked;
  try {
    const now = await shelfMap(shelfIds.value);
    if (ticket === asked) found.value = now;
  } catch (e) {
    if (ticket === asked) error.value = e instanceof Error ? e.message : String(e);
  }
}

const byCode = computed(
  () => new Map((found.value?.countries ?? []).map((c) => [c.code, c] as const)),
);
const book = computed(() => new Map((found.value?.books ?? []).map((b) => [b.id, b] as const)));
const booksOf = (c: MapCountry) =>
  c.books.map((id) => book.value.get(id)).filter((b): b is BookSummary => !!b);
const plural = (n: number) => `${n.toLocaleString()} ${n === 1 ? "book" : "books"}`;
const chosenShape = computed(() => drawn.value?.countries.find((c) => c.code === chosen.value));

// To the country in the list, with the focus, so the next Tab is its books.
async function choose(code: string) {
  if (!byCode.value.has(code)) return;
  chosen.value = code;
  await nextTick();
  document.getElementById(`country-${code}`)?.focus();
}

function tapped(e: MouseEvent) {
  const code = (e.target as Element).closest("[data-code]")?.getAttribute("data-code");
  if (code) choose(code);
}
</script>

<template>
  <article class="wide shelf-map-page">
    <Crumbs :trail="[{ href: '/shelf', label: 'Your shelves' }]" />
    <div class="list-head">
      <h1>Your cookbooks on a map</h1>
      <p class="muted">
        Each book you have, on your shelves and those shared with you, goes on the countries of its cuisines: an Italian book on Italy, a
        Mediterranean one on eleven countries. Tap a country to see its books.
      </p>
    </div>
    <p v-if="user === null" class="status"><SignInLink /> to see your cookbooks on a map.</p>
    <template v-else-if="user">
      <ShelfPicker
        v-if="seenShelves.length > 1"
        v-model="shelfIds"
        :shelves="seenShelves"
        @change="reshelve"
        @none="reshelve"
      />
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <p v-else-if="!found || !drawn" class="status">Loading…</p>
      <template v-else>
        <p v-if="!found.have && shelfIds.length" class="status">
          None of the books on the shelves checked is one you have.
        </p>
        <p v-else-if="!found.have" class="status">
          Nothing on <a href="/shelf">your shelf</a> yet. A book's page has “I have this book”.
        </p>
        <p v-else-if="!found.countries.length" class="status">
          None of your {{ plural(found.have) }} has a cuisine yet, so none is on the map. A book
          goes on it once it's tagged with one, on its page.
        </p>
        <div v-else class="shelf-map-layout">
          <figure class="shelf-map-figure">
            <svg
              class="shelf-map"
              :viewBox="`0 0 ${drawn.width} ${drawn.height}`"
              role="img"
              aria-labelledby="shelf-map-caption"
              @click="tapped"
            >
              <defs>
                <pattern
                  id="disputed-hatch"
                  width="4"
                  height="4"
                  patternUnits="userSpaceOnUse"
                  patternTransform="rotate(45)"
                >
                  <rect width="4" height="4" class="land" />
                  <line x1="0" y1="0" x2="0" y2="4" class="hatch" />
                </pattern>
              </defs>
              <path
                v-for="c in drawn.countries"
                :key="c.code"
                :d="c.d"
                :data-code="byCode.has(c.code) ? c.code : undefined"
                :class="byCode.has(c.code) ? `has ${shadeOf(byCode.get(c.code)!.books.length)}` : 'land'"
              >
                <title v-if="byCode.has(c.code)">
                  {{ byCode.get(c.code)!.name }}: {{ plural(byCode.get(c.code)!.books.length) }}
                </title>
              </path>
              <template v-for="c in drawn.countries" :key="`dot-${c.code}`">
                <circle
                  v-if="c.dot && byCode.has(c.code)"
                  :cx="c.dot[0]"
                  :cy="c.dot[1]"
                  r="4"
                  :data-code="c.code"
                  :class="`dot has ${shadeOf(byCode.get(c.code)!.books.length)}`"
                >
                  <title>
                    {{ byCode.get(c.code)!.name }}: {{ plural(byCode.get(c.code)!.books.length) }}
                  </title>
                </circle>
              </template>
              <path v-for="p in drawn.disputed" :key="p.name" :d="p.d" class="disputed">
                <title>{{ p.name }}: disputed</title>
              </path>
              <path v-if="chosenShape" :d="chosenShape.d" class="chosen-outline" />
            </svg>
            <figcaption id="shelf-map-caption">
              Your books are from {{ found.countries.length.toLocaleString() }}
              {{ found.countries.length === 1 ? "country" : "countries" }}.<template
                v-if="found.off_map"
              >
                Not on it: {{ found.off_map.toLocaleString() }} of your {{ plural(found.have) }},
                with no cuisine that has a country.</template
              >
            </figcaption>
            <ul class="shelf-map-legend" aria-label="Key">
              <li v-for="s in SHADES" :key="s.shade">
                <span :class="`swatch ${s.shade}`" aria-hidden="true"></span>{{ s.label }}
              </li>
              <li><span class="swatch disputed" aria-hidden="true"></span>Disputed</li>
            </ul>
          </figure>
          <section class="shelf-map-list" aria-labelledby="by-country">
            <h2 id="by-country">By country</h2>
            <section
              v-for="c in found.countries"
              :key="c.code"
              class="shelf-map-country"
              :class="{ 'tapped-country': c.code === chosen }"
            >
              <h3 :id="`country-${c.code}`" tabindex="-1">
                {{ c.name }} <span class="muted">{{ plural(c.books.length) }}</span>
              </h3>
              <ul>
                <li v-for="b in booksOf(c)" :key="b.id">
                  <a :href="`/sources/${b.id}`">{{ b.title }}</a
                  ><span v-if="b.authors.length" class="muted"> · {{ b.authors.join(", ") }}</span>
                </li>
              </ul>
            </section>
          </section>
        </div>
      </template>
    </template>
  </article>
</template>

<style scoped>
.shelf-map-layout {
  display: grid;
  gap: 1.5rem;
  margin-top: 1rem;
}
/* Beside it from a tablet's width, the map kept in view as the list scrolls. */
@media (min-width: 56rem) {
  .shelf-map-layout {
    grid-template-columns: minmax(0, 2fr) minmax(16rem, 1fr);
    align-items: start;
  }
  .shelf-map-figure {
    position: sticky;
    top: 1rem;
  }
}
.shelf-map-figure {
  margin: 0;
}
.shelf-map {
  display: block;
  width: 100%;
  height: auto;
}
.shelf-map path,
.shelf-map circle {
  stroke: var(--bg);
  stroke-width: 0.4;
}
.shelf-map .land {
  fill: var(--map-land);
}
.shelf-map .has {
  cursor: pointer;
}
.shelf-map .few,
.swatch.few {
  fill: var(--map-few);
  background: var(--map-few);
}
.shelf-map .some,
.swatch.some {
  fill: var(--map-some);
  background: var(--map-some);
}
.shelf-map .many,
.swatch.many {
  fill: var(--map-many);
  background: var(--map-many);
}
.shelf-map .dot {
  stroke-width: 1;
}
.shelf-map .hatch {
  stroke: var(--map-disputed);
  stroke-width: 1.5;
}
.shelf-map .disputed {
  fill: url(#disputed-hatch);
  stroke: var(--map-disputed);
  stroke-width: 0.3;
}
.shelf-map .chosen-outline {
  fill: none;
  stroke: var(--focus);
  stroke-width: 1.5;
  pointer-events: none;
}
figcaption {
  margin-top: 0.5rem;
  color: var(--muted);
  font-size: var(--text-sm);
}
.shelf-map-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 0.25rem 1rem;
  list-style: none;
  margin: 0.5rem 0 0;
  padding: 0;
  font-size: var(--text-sm);
}
.shelf-map-legend li {
  display: inline-flex;
  align-items: center;
  gap: 0.375rem;
}
.swatch {
  display: inline-block;
  width: 1rem;
  height: 1rem;
  border-radius: var(--radius-sm);
}
.swatch.disputed {
  background: repeating-linear-gradient(
    45deg,
    var(--map-disputed) 0 2px,
    var(--map-land) 2px 4px
  );
}
.shelf-map-list h2 {
  margin-top: 0;
}
.shelf-map-country {
  padding: 0.5rem 0.75rem;
  border-top: 1px solid var(--line);
}
/* The country tapped: on the surface, where a link is 4.5:1 (on --chip it
   was 3.9:1), with a bar in the focus ring's colour beside it. Not
   .chosen, which App.vue gives a chosen ingredient's pills. */
.shelf-map-country.tapped-country {
  background: var(--surface);
  box-shadow: inset 3px 0 0 var(--focus);
}
.shelf-map-country h3 {
  margin: 0 0 0.25rem;
  font-size: var(--text-md);
}
.shelf-map-country ul {
  list-style: none;
  margin: 0;
  padding: 0;
}
.shelf-map-country li {
  padding: 0.125rem 0;
}
</style>
