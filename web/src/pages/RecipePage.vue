<script setup lang="ts">
import PageBand from "../components/PageBand.vue";
import { arrange } from "../shops";
import GrocerChooser from "../components/GrocerChooser.vue";
import KitchenShopChooser from "../components/KitchenShopChooser.vue";
import DietCheck from "../components/DietCheck.vue";
import { grocerHref, grocerNow, loadGrocers } from "../grocery";
import { equipmentHref, kitchenShopNow, loadKitchenShops } from "../kitchen";
import { loadAllergens, notice as allergenNotice } from "../allergens";
import { buyHref, byFormat, DISCLOSURE, FORMAT_HEADINGS, FORMAT_SAID, notes } from "../buying";
import IndexRow from "../components/IndexRow.vue";
import ShopChooser from "../components/ShopChooser.vue";
import SourceCover from "../components/SourceCover.vue";
import TagEditor from "../components/TagEditor.vue";
import ReviewNotice from "../components/ReviewNotice.vue";
import HistoryPanel from "../components/HistoryPanel.vue";
import ReportButton from "../components/ReportButton.vue";
import { setRecipeTags } from "../tags";
import { computed, onMounted, ref } from "vue";
import { issueName } from "../books";
import FlagItem from "../components/FlagItem.vue";
import SwapForm from "../components/SwapForm.vue";
import SwapList from "../components/SwapList.vue";
import { type Flag, recipeFlags, typo } from "../flags";
import type { Me } from "../me";
import { archivePage, markGone, type More, moreFrom, type Recipe, removeRecipe } from "../recipes";
import { type OnShelf, onShelf, shelfName } from "../shelf";
import RecipeActions from "../components/RecipeActions.vue";
import RecipeNotes from "../components/RecipeNotes.vue";
import type { Thing } from "../substitutions";

// Back from suggesting a change (RecipeFormPage's propose).
const proposed = new URLSearchParams(location.search).has("proposed");

// A recipe's page (Ray's redesign spec, 2026-12-08, its 3.2). On the band:
// its title and tags, and where to find it, the page number the largest
// thing there. Under it: what you need, what goes in it, what uses it and
// what can stand in; beside those, where to get the book, cooking for a
// diet, your shelf, and more from the same source.
const props = defineProps<{ id: string; user: Me | null | undefined }>();
const recipe = ref<Recipe | null>(null);
// How many of its needs you haven't the equipment for (Need.have).
const lacking = computed(
  () => (recipe.value?.equipment ?? []).filter((n) => n.have === false).length,
);
const missing = ref(false);
const failed = ref(false);
const error = ref("");
// Only whoever may deal with them gets any back: an admin, or who added it.
const flags = ref<Flag[]>([]);
const openFlags = computed(() => flags.value.filter((f) => !f.resolution));
// Whoever can't change this recipe and may suggest a change to it, which a
// moderator applies: "Suggest a change", and "Add it" where its equipment
// isn't recorded (Ray's equipment spec, 2026-11-15: anyone signed in can
// use "Add it", through the proposals flow if they aren't trusted yet).
const maySuggest = computed(
  () =>
    !!recipe.value &&
    !recipe.value.editable &&
    !!props.user?.may_claim &&
    recipe.value.review === "published" &&
    recipe.value.source.kind !== "family",
);

// A flag dealt with. One whose change was made ("Change to …", for a
// possible typo in an ingredient or in equipment) changed the recipe too,
// so that's read again: the page had gone on showing the old spelling until
// it was loaded afresh.
async function flagResolved(updated: Flag) {
  flags.value = flags.value.map((x) => (x.id === updated.id ? updated : x));
  if (updated.resolution !== "fixed" || !typo(updated)) return;
  const res = await fetch(`/api/recipes/${props.id}`);
  if (res.ok) recipe.value = await res.json();
}

onMounted(loadAllergens);
// The grocers, for the rows' Shop buttons.
onMounted(loadGrocers);
// And the kitchen shops, for the needs' (kitchen.ts).
onMounted(loadKitchenShops);
onMounted(async () => {
  try {
    const res = await fetch(`/api/recipes/${props.id}`);
    if (res.status === 404 || res.status === 422) missing.value = true;
    else if (!res.ok) failed.value = true;
    else {
      recipe.value = await res.json();
      editionId.value = recipe.value!.pages[0]?.edition_id ?? null;
      if (props.user && recipe.value!.source.kind === "book") showYours(recipe.value!);
      // Its flags are beside the recipe, not the recipe: if they can't be
      // fetched, the page is the recipe without them. (They aren't in the
      // copy kept on a device, and their failing took the whole page.)
      if (props.user !== null) flags.value = await recipeFlags(props.id).catch(() => []);
      // Beside the recipe too: without them the page is the recipe.
      moreFrom(props.id)
        .then((found) => (more.value = found))
        .catch(() => (more.value = null));
      document.title = `${recipe.value!.title} · ${recipe.value!.source.title} · OpenLarder`;
    }
  } catch {
    failed.value = true;
  }
});

// A few more recipes from its source, the nearest first (routers/recipes.py).
const more = ref<More | null>(null);

// A book's recipe: the edition whose page shows, the newest until chosen.
const editionId = ref<string | null>(null);
const edition = computed(
  () => recipe.value?.pages.find((p) => p.edition_id === editionId.value) ?? recipe.value?.pages[0],
);
const cover = computed(
  () => edition.value?.cover_url ?? recipe.value?.pages.find((p) => p.cover_url)?.cover_url ?? null,
);
function editionLabel(p: Recipe["pages"][number]) {
  const label =
    [p.published_year, p.isbn13 && `ISBN ${p.isbn13}`].filter(Boolean).join(" · ") || "Edition";
  return p.edition_id === yours.value ? `${label} (${whose.value})` : label;
}
// The other editions it's in, behind "2 other editions" until asked for.
const choosingEdition = ref(false);
const otherEditions = computed(() => {
  const n = (recipe.value?.pages.length ?? 1) - 1;
  return n > 0 ? `${n} other ${n === 1 ? "edition" : "editions"}` : "";
});
// Who the cover's drawn with, when there's no picture of it.
const coverBy = computed(() => recipe.value?.source.credits.map((c) => c.name).join(", ") ?? "");
// A web page's site, for "Read it at smittenkitchen.com".
const site = computed(() => {
  try {
    return new URL(recipe.value?.web_page?.url ?? "").hostname.replace(/^www\./, "");
  } catch {
    return "";
  }
});
// The edition on your shelf (routers/shelf.py), or failing that on a shelf
// shared with you, shown first if the recipe is in it.
const yours = ref<string | null>(null);
const whose = ref("yours");
// The book had on a shelf of yours, or one shared with you, for the
// sidebar to say: yours first, in your order.
const shelf = ref<OnShelf | null>(null);
const shelved = computed(() => {
  const had = shelf.value?.shelves.find((s) => s.state === "have");
  if (!had) return null;
  const page = recipe.value?.pages.find((p) => p.edition_id === had.edition_id);
  return {
    where: `On ${shelfName(had)}`,
    edition: page
      ? [page.published_year, page.isbn13 && `ISBN ${page.isbn13}`].filter(Boolean).join(" · ")
      : "",
  };
});
async function showYours(r: Recipe) {
  try {
    const mine = await onShelf(r.source.id);
    shelf.value = mine;
    const has = (id: string | null) => !!id && r.pages.some((p) => p.edition_id === id);
    // Had or ordered, yours first: an ordered copy's pages are the ones
    // it will have.
    const found = mine.shelves.find((s) => s.state !== "want" && has(s.edition_id));
    if (found) {
      if (!found.mine) whose.value = `${found.owner_name ?? "someone"}'s`;
      yours.value = found.edition_id;
      editionId.value = found.edition_id;
    }
  } catch {
    // The newest edition, as for anyone.
  }
}

// What the box says it's in, by the kind of source.
const findLabel = computed(() => {
  const r = recipe.value;
  if (!r) return "";
  if (r.web_page) return "Find it on";
  if (r.source.kind === "packaging") return "On the packaging of";
  if (r.source.kind === "family") return "From the family collection";
  return "Find it in";
});
// A line's ingredients a grocer can be searched for: one Shop button each.
type Line = Recipe["lines"][number];
const shoppable = (line: Line) => line.options.filter((o) => o.ingredient);
const between = (line: Line, j: number) =>
  j < line.options.length - 1 ? ", " : line.options.length > 2 ? ", or " : " or ";
// Commissions are said beside the links they're about (Ray, 2026-11-12):
// a line under the buy buttons, with the wording a shop's programme
// requires while its button is showing (Amazon's Associates statement),
// and one under the ingredients for all their Shop links.
const shopping = computed(
  () => !!grocerNow() && !!recipe.value?.lines.some((l) => shoppable(l).length),
);
// History, folded away until asked for from the sidebar's foot.
const showHistory = ref(false);

// The ingredient lines, as typed, to paste into a shopping list.
const copyNote = ref("");
async function copyList() {
  try {
    await navigator.clipboard.writeText(recipe.value!.ingredients.join("\n"));
    copyNote.value = "Copied";
  } catch {
    copyNote.value = "Couldn't copy";
  }
  setTimeout(() => (copyNote.value = ""), 3000);
}

// What a swap entered here can replace: the ingredients, the recipes the
// lines cite, and the recipe itself.
const swapChoices = computed<Thing[]>(() => {
  const r = recipe.value;
  if (!r) return [];
  const seen = new Map<string, Thing>();
  for (const line of r.lines) {
    for (const o of line.options) {
      if (o.ingredient) seen.set(o.ingredient.id, { kind: "ingredient", ...o.ingredient });
      else if (o.recipe) seen.set(o.recipe.id, { kind: "recipe", id: o.recipe.id, name: o.recipe.title });
    }
  }
  seen.set(r.id, { kind: "recipe", id: r.id, name: r.title });
  return [...seen.values()];
});
// The book and page a printed swap starts at: this recipe's.
const firstPage = computed(() => recipe.value?.pages.find((p) => p.page) ?? recipe.value?.pages[0]);
const addingSwap = ref(false);

// "8 November 2026", for an archived copy's date.
function day(iso: string | null) {
  return iso ? new Date(iso).toLocaleDateString(undefined, { dateStyle: "long" }) : "";
}
// "Nov 8, 2026", for when it was added.
function shortDay(iso: string | null) {
  return iso ? new Date(iso).toLocaleDateString(undefined, { dateStyle: "medium" }) : "";
}

// The page's copy, and whether it's gone, for admins.
const pageNote = ref("");
async function archiveNow() {
  const page = recipe.value?.web_page;
  if (!page) return;
  try {
    await archivePage(page.id);
    pageNote.value = "Asked the Internet Archive for a copy. Reload in a minute or two to see it.";
  } catch (e) {
    pageNote.value = e instanceof Error ? e.message : String(e);
  }
}
async function setGone(gone: boolean) {
  const page = recipe.value?.web_page;
  if (!page) return;
  try {
    await markGone(page.id, gone);
    page.gone = gone;
  } catch (e) {
    pageNote.value = e instanceof Error ? e.message : String(e);
  }
}

async function remove() {
  if (!recipe.value || !confirm(`Remove “${recipe.value.title}” from the index?`)) return;
  try {
    await removeRecipe(recipe.value.id);
    location.href = `/sources/${recipe.value.source.id}`;
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
}

// Tags: the recipe's own; its source's come with it.
async function saveTags(ids: string[]) {
  recipe.value!.tags = await setRecipeTags(recipe.value!.id, ids);
}
// "book", "site": what the source is, for a tag that came from it.
const sourceWord = computed(() => (recipe.value?.source.kind === "book" ? "book" : "source"));

// This edition's shops, in the reader's order, without those hidden.
const buyLinks = computed(() => (edition.value ? arrange(edition.value.buy) : []));
</script>

<template>
  <article class="wide recipe-page">
    <p v-if="missing">There's no recipe here. It may have been removed, or the link is wrong.</p>
    <p v-else-if="failed" role="alert">This recipe couldn't be loaded. Try reloading the page.</p>
    <p v-else-if="!recipe" class="status">Loading…</p>
    <template v-else>
      <PageBand
        :trail="[
          { href: '/sources', label: 'Sources' },
          { href: `/sources/${recipe.source.id}`, label: recipe.source.title },
        ]"
      >
        <h1>{{ recipe.title }}</h1>
        <!-- Its tags, and its chapter after them, as chips on the band. -->
        <ul v-if="recipe.tags.length || recipe.chapter" class="band-chips" aria-label="Tags and chapter">
          <li v-for="t in recipe.tags" :key="t.id">
            <a :href="`/search?tag=${t.id}`"
              ><span class="band-chip">{{ t.name }}</span
              ><span v-if="t.from_source" class="visually-hidden"> (from the {{ sourceWord }})</span></a
            >
          </li>
          <li v-if="recipe.chapter">
            <span class="band-chip">Chapter: {{ recipe.chapter }}</span>
          </li>
        </ul>

        <template #actions>
          <section class="find-it" aria-labelledby="find-it-label">
            <!-- .cover-card gives a cover its shape (App.vue). -->
            <div class="find-cover cover-card">
              <SourceCover
                :src="cover"
                :title="recipe.source.title"
                :byline="coverBy"
                :kind="recipe.source.kind"
                eager
              />
            </div>
            <div class="find-about">
              <p id="find-it-label" class="find-label">{{ findLabel }}</p>
              <p class="find-source">
                <a :href="`/sources/${recipe.source.id}`">{{ recipe.source.title }}</a>
              </p>
              <p
                v-if="recipe.source.credits.length || recipe.source.isbndb_authors?.length"
                class="find-credits"
              >
                <template v-for="(c, i) in recipe.source.credits" :key="c.author_id"
                  ><template v-if="i > 0">, </template
                  ><a :href="`/authors/${c.author_id}`">{{ c.name }}</a></template
                ><!-- ISBNdb's, accepted by a moderator: no author's page to link to
                (isbndb_authors.py). --><template
                  v-for="(n, i) in recipe.source.isbndb_authors ?? []"
                  :key="n"
                  ><template v-if="i > 0 || recipe.source.credits.length">, </template>{{ n }}</template
                >
              </p>

              <!-- What locates it is the largest thing here: a book's page;
                   an issue and its page; an episode; or the way to a web
                   page. -->
              <template v-if="recipe.web_page">
                <p v-if="!recipe.web_page.gone" class="find-go">
                  <a :href="recipe.web_page.url" rel="nofollow noopener" class="primary"
                    >Read it at {{ site || "its page" }}</a
                  >
                </p>
                <p v-if="recipe.web_page.gone" class="find-note">
                  This page no longer has the recipe.
                  <a
                    v-if="recipe.web_page.archive_url"
                    :href="recipe.web_page.archive_url"
                    rel="nofollow noopener"
                    >The Internet Archive's copy, from {{ day(recipe.web_page.archived_at) }}</a
                  >
                </p>
                <p v-else-if="recipe.web_page.archive_url" class="find-note">
                  <a :href="recipe.web_page.archive_url" rel="nofollow noopener"
                    >Archived copy, {{ day(recipe.web_page.archived_at) }}</a
                  >
                </p>
              </template>
              <template v-else-if="recipe.issue">
                <p class="find-place find-place-long">
                  {{ issueName(recipe.issue.label)
                  }}{{ recipe.issue.page ? `, page ${recipe.issue.page}` : "" }}
                </p>
              </template>
              <template v-else-if="recipe.episode">
                <p class="find-place find-place-long">
                  <a v-if="recipe.episode.url" :href="recipe.episode.url" rel="nofollow noopener">{{
                    recipe.episode.name
                  }}</a>
                  <template v-else>{{ recipe.episode.name }}</template>
                </p>
                <p v-if="recipe.episode.at || recipe.episode.aired_on" class="find-note">
                  {{ recipe.episode.at ? `At ${recipe.episode.at}` : ""
                  }}{{ recipe.episode.at && recipe.episode.aired_on ? " · " : ""
                  }}{{ recipe.episode.aired_on ? `Aired ${issueName(recipe.episode.aired_on)}` : "" }}
                </p>
              </template>
              <template v-else-if="edition">
                <p v-if="edition.page" class="find-place">page {{ edition.page }}</p>
                <p v-else class="find-place find-place-none">Page not recorded yet</p>
                <p class="find-note find-edition">
                  <span>{{ editionLabel(edition) }}.</span>
                  <button
                    v-if="otherEditions && !choosingEdition"
                    type="button"
                    class="link"
                    @click="choosingEdition = true"
                  >
                    {{ otherEditions }}
                  </button>
                </p>
                <p v-if="choosingEdition" class="find-editions">
                  <label for="recipe-edition">Edition</label>
                  <select id="recipe-edition" v-model="editionId">
                    <option v-for="p in recipe.pages" :key="p.edition_id" :value="p.edition_id">
                      {{ editionLabel(p) }}
                    </option>
                  </select>
                </p>
              </template>
            </div>
          </section>
        </template>
      </PageBand>

      <div v-if="recipe.review !== 'published' || recipe.used_in.length" class="recipe-title">
        <ReviewNotice :review="recipe.review" :note="recipe.review_note" what="recipe" />
        <span v-if="recipe.used_in.length" class="badge">Component recipe</span>
      </div>
      <TagEditor
        v-if="recipe.editable"
        what="recipe"
        :selected="recipe.tags.filter((t) => !t.from_source).map((t) => t.id)"
        :inherited="recipe.tags.filter((t) => t.from_source).map((t) => t.id)"
        :can-add="!!user?.may_edit"
        :save="saveTags"
      />
      <RecipeActions v-if="user !== undefined" :recipe-id="recipe.id" :signed-in="!!user" />

      <div class="recipe-layout">
        <div class="recipe-main">
          <!-- What it can't be made without (Ray's equipment spec,
               2026-11-15), above the ingredients, in three states that
               are never confused: its needs; "No special equipment",
               when someone has said so; "not recorded yet" when nobody
               has. -->
          <section
            v-if="recipe.equipment.length"
            class="recipe-section recipe-needs"
            aria-labelledby="needs-heading"
          >
            <div class="table-head">
              <h2 id="needs-heading">
                You need
                <!-- Ray's equipment spec, 2026-11-15: "Needs · 1 you don't
                     have", for someone with equipment on a list. -->
                <span v-if="lacking" class="heading-note needs-lacking">
                  · {{ lacking }} you don't have</span
                >
              </h2>
            </div>
            <ul class="ingredient-lines ingredient-rows">
              <li v-for="(need, i) in recipe.equipment" :key="i">
                <span class="row-names">
                  <!-- The spaces are written out: between elements on their
                       own lines there are none, and the row read "Stand
                       mixerorHand mixer" to whatever reads its text. -->
                  <template v-for="(o, j) in need.options" :key="o.id"
                    ><span v-if="j > 0" class="muted">{{ " or " }}</span
                    ><a :href="`/equipment/${o.id}`">{{ o.name }}</a></template
                  ><template v-if="need.detail"
                    >{{ " " }}<span class="page-ref">{{ need.detail }}</span></template
                  >
                </span>
                <span class="row-dots" aria-hidden="true"></span>
                <!-- The row's right end: what isn't had, then Shop, "like
                     ingredients have" (Ray's equipment spec, 2026-11-15). -->
                <span v-if="need.have === false || kitchenShopNow()" class="row-shop need-end">
                  <!-- The spec: muted, on what isn't had, and nothing on what
                       is: "no green ticks". Its space is written out, as the
                       row's are: the two are side by side with nothing
                       between them, and it read "Biscuit cutterYou don't have
                       this" (the a11y check). -->
                  <span v-if="need.have === false" class="muted need-lacking">{{
                    " You don't have this"
                  }}</span>
                  <!-- One Shop button for each thing the need names: "Shop",
                       or with a choice of them, the thing's name. -->
                  <template v-if="kitchenShopNow()">
                    <a
                      v-for="o in need.options"
                      :key="o.id"
                      :href="equipmentHref(kitchenShopNow()!, o.id)"
                      rel="sponsored noopener"
                      class="shop-pill"
                    >
                      <span>
                        <svg viewBox="0 0 20 20" aria-hidden="true">
                          <path d="M2 3h2.5l2 9.5h8.5l1.75-6.5H5.6" />
                          <circle cx="8" cy="16" r="1.1" />
                          <circle cx="14" cy="16" r="1.1" />
                        </svg>
                        <template v-if="need.options.length > 1"
                          ><span class="visually-hidden">Shop for </span>{{ o.name }}</template
                        >
                        <template v-else
                          >Shop<span class="visually-hidden"> for {{ o.name.toLowerCase() }}</span></template
                        >
                      </span>
                    </a>
                  </template>
                </span>
              </li>
            </ul>
            <p v-if="!recipe.equipment_checked" class="status">
              At least these: nobody has said yet whether that's all.
            </p>
            <!-- A third notice on the page, on purpose, for the reason the
                 first two are separate: each is beside the links it's
                 about (the spec; Ray, 2026-11-12, of the first two). -->
            <div v-if="kitchenShopNow()" class="commission">
              <p class="muted">
                OpenLarder may earn a commission from these Shop links.
                <template v-if="kitchenShopNow()?.note">{{ kitchenShopNow()!.note }}{{ " " }}</template>
                <a href="/terms#commissions">How this works</a>
              </p>
              <KitchenShopChooser :signed-in="!!user" />
            </div>
          </section>
          <!-- With nothing to list, the heading and one line: the two are
               never said as each other. -->
          <div v-else class="recipe-section recipe-needs-none">
            <h2>You need</h2>
            <p v-if="recipe.equipment_checked" class="recipe-needs">Nothing special.</p>
            <p v-else class="recipe-needs">
              Not recorded yet.
              <a v-if="recipe.editable" :href="`/recipes/${recipe.id}/edit#equipment`">Add it</a>
              <a v-else-if="maySuggest" :href="`/recipes/${recipe.id}/propose#equipment`">Add it</a>
            </p>
          </div>

          <section class="recipe-section">
            <div class="table-head">
              <h2>Goes in it</h2>
              <span v-if="recipe.lines.length" class="copy-list">
                <span class="status" role="status">{{ copyNote }}</span>
                <button type="button" class="secondary" @click="copyList">Copy list</button>
              </span>
            </div>
            <ul v-if="recipe.lines.length" class="ingredient-lines ingredient-rows">
              <li v-for="(line, i) in recipe.lines" :key="i">
                <span class="row-names">
                  <template v-for="(o, j) in line.options" :key="j">
                    <span v-if="j > 0" class="muted">{{ between(line, j) }}</span>
                    <a v-if="o.recipe" :href="`/recipes/${o.recipe.id}`">{{ o.name }}</a>
                    <a v-else-if="o.ingredient" :href="`/ingredients/${o.ingredient.id}`">{{
                      o.name
                    }}</a>
                    <span v-else>{{ o.name }}</span>
                    <span v-if="o.page" class="page-ref">p. {{ o.page }}</span>
                  </template>
                </span>
                <span class="row-dots" aria-hidden="true"></span>
                <!-- One Shop button for each ingredient the line names: "Shop",
                     or with a choice of them, the ingredient's name. -->
                <span v-if="grocerNow() && shoppable(line).length" class="row-shop">
                  <a
                    v-for="o in shoppable(line)"
                    :key="o.ingredient!.id"
                    :href="grocerHref(grocerNow()!, o.ingredient!.id)"
                    rel="sponsored noopener"
                    class="shop-pill"
                  >
                    <span>
                      <svg viewBox="0 0 20 20" aria-hidden="true">
                        <path d="M2 3h2.5l2 9.5h8.5l1.75-6.5H5.6" />
                        <circle cx="8" cy="16" r="1.1" />
                        <circle cx="14" cy="16" r="1.1" />
                      </svg>
                      <template v-if="shoppable(line).length > 1"
                        ><span class="visually-hidden">Shop for </span>{{ o.name }}</template
                      >
                      <template v-else
                        >Shop<span class="visually-hidden"> for {{ o.name.toLowerCase() }}</span></template
                      >
                    </span>
                  </a>
                </span>
              </li>
            </ul>
            <p v-else class="status">Nothing recorded yet.</p>
            <div v-if="shopping" class="commission">
              <p class="muted">
                OpenLarder may earn a commission from these Shop links.
                <template v-if="grocerNow()?.note">{{ grocerNow()!.note }}{{ " " }}</template>
                <a href="/terms#commissions">How this works</a>
              </p>
              <GrocerChooser :signed-in="!!user" />
            </div>
            <!-- What the site leaves in the book, and where: said once, under
                 what it does record. -->
            <p v-if="edition?.page" class="in-the-book">
              Amounts and method are in the book, on page {{ edition.page }}.
            </p>
          </section>

          <RecipeNotes v-if="user" :recipe-id="recipe.id" />

          <section
            v-if="recipe.allergens.length"
            class="recipe-section"
            aria-labelledby="recipe-allergens"
          >
            <h2 id="recipe-allergens">Allergens, meat and alcohol recorded</h2>
            <ul class="ingredient-lines recipe-allergens">
              <li v-for="a in recipe.allergens" :key="a.key">
                <strong
                  >{{ a.status === "contains" ? "Contains" : "May contain" }}
                  {{ a.label.toLowerCase() }}:</strong
                >{{ " " }}<template v-for="(x, i) in a.ingredients" :key="x.id"
                  ><template v-if="i > 0">, </template
                  ><a :href="`/ingredients/${x.id}`">{{ x.name }}</a
                  ><template v-if="a.status === 'contains' && x.status === 'may_contain'">
                    (may)</template
                  ></template
                >
              </li>
            </ul>
            <p class="allergen-notice">
              Only what the catalog records about these ingredients: one with nothing recorded may
              still contain any of them. {{ allergenNotice }}
            </p>
          </section>

          <section v-if="recipe.used_in.length" class="recipe-section">
            <h2>Used in</h2>
            <ul class="ingredient-lines">
              <li v-for="r in recipe.used_in" :key="r.id" class="used-in">
                <a :href="`/recipes/${r.id}`">{{ r.title }}</a>
                <span v-if="r.page" class="page-ref">p. {{ r.page }}</span>
              </li>
            </ul>
          </section>

          <section v-if="recipe.swaps.length || user?.may_edit" class="recipe-section">
            <div class="table-head">
              <h2>Swaps</h2>
              <button
                v-if="user?.may_edit && !addingSwap"
                type="button"
                class="secondary small"
                @click="addingSwap = true"
              >
                + Add a swap
              </button>
            </div>
            <SwapList
              v-if="recipe.swaps.length"
              :swaps="recipe.swaps"
              :can-edit="!!user?.may_edit"
              @removed="(id) => (recipe!.swaps = recipe!.swaps.filter((s) => s.id !== id))"
            />
            <p v-else class="status">None recorded yet.</p>
            <SwapForm
              v-if="user?.may_edit && addingSwap"
              :choices="swapChoices"
              :book-id="recipe.source.id"
              :edition-id="firstPage?.edition_id"
              :page="firstPage?.page"
              @added="(s) => recipe!.swaps.push(s)"
            />
          </section>
        </div>

        <aside class="recipe-aside">
          <!-- The format is a heading and a button is only its shop (Ray's
               round 5 list, item 7), as on the book's page. -->
          <section v-if="buyLinks.length && edition" class="recipe-buy" aria-labelledby="buy-title">
            <h2 id="buy-title">Get the book</h2>
            <template v-for="g in byFormat(buyLinks)" :key="g.format">
              <h3 class="buy-format">{{ FORMAT_HEADINGS[g.format] }}</h3>
              <div class="buy-shops">
                <a
                  v-for="b in g.links"
                  :key="b.retailer"
                  :href="buyHref(b)"
                  rel="sponsored noopener"
                  class="buy-button"
                  :aria-label="`Buy the ${FORMAT_SAID[g.format]} at ${b.label}`"
                  >{{ b.label }}</a
                >
              </div>
            </template>
            <p class="buy-note">
              {{ DISCLOSURE }}
              <template v-for="n in notes(buyLinks)" :key="n">{{ n }}{{ " " }}</template>
              <a href="/terms#commissions">How this works</a>
            </p>
            <ShopChooser v-if="edition.buy.length > 1" :links="edition.buy" :signed-in="!!user" />
          </section>
          <DietCheck
            v-if="recipe.lines.some((l) => l.options.some((o) => o.ingredient))"
            :recipe-id="recipe.id"
            :notice-shown="recipe.allergens.length > 0"
          />
          <section v-if="shelved" class="shelf-status" aria-labelledby="shelf-status-title">
            <h2 id="shelf-status-title">On your shelf</h2>
            <p>
              <a href="/shelf">{{ shelved.where }}</a
              ><span v-if="shelved.edition" class="muted">{{ " " }}{{ shelved.edition }}</span>
            </p>
          </section>
          <section v-if="more?.recipes.length" class="more-from" aria-labelledby="more-from-title">
            <h2 id="more-from-title">More from this {{ sourceWord }}</h2>
            <ul class="index-list">
              <IndexRow
                v-for="r in more.recipes"
                :key="r.id"
                :href="`/recipes/${r.id}`"
                :title="r.title"
                :pages="r.page ? [r.page] : []"
                compact
              />
            </ul>
            <p>
              <a :href="`/sources/${recipe.source.id}`"
                >All {{ more.total.toLocaleString() }} recipes</a
              >
            </p>
          </section>
          <section v-if="openFlags.length" class="flag-box">
            <h2>Open flags</h2>
            <ul class="flag-list">
              <FlagItem
                v-for="f in openFlags"
                :key="f.id"
                :flag="f"
                :show-recipe="false"
                @resolved="flagResolved"
              />
            </ul>
          </section>
          <!-- A contributor suggests a change to a published recipe; a moderator applies it. -->
          <div v-if="maySuggest" class="recipe-actions">
            <p v-if="proposed" class="status" role="status">
              Thanks: your suggestion is with the moderators.
            </p>
            <a :href="`/recipes/${recipe.id}/propose`" class="secondary">Suggest a change</a>
          </div>
          <div v-if="recipe.editable" class="recipe-actions">
            <a :href="`/recipes/${recipe.id}/edit`" class="secondary">Edit</a>
            <button type="button" class="secondary" @click="remove">Remove</button>
            <template v-if="recipe.web_page && user?.may_edit">
              <button
                v-if="!recipe.web_page.archive_url"
                type="button"
                class="secondary"
                @click="archiveNow"
              >
                Archive now
              </button>
              <button type="button" class="secondary" @click="setGone(!recipe.web_page.gone)">
                {{ recipe.web_page.gone ? "The page is back" : "The page is gone" }}
              </button>
            </template>
          </div>
          <p v-if="pageNote" class="status" role="status">{{ pageNote }}</p>
          <p v-if="error" class="error" role="alert">{{ error }}</p>
          <div class="aside-foot muted">
            <span v-if="recipe.added_by || recipe.added_on"
              >Added{{ recipe.added_by ? ` by ${recipe.added_by}` : ""
              }}{{ recipe.added_on ? `, ${shortDay(recipe.added_on)}` : "" }}</span
            >
            <button
              type="button"
              class="link"
              :aria-expanded="showHistory"
              aria-controls="recipe-history"
              @click="showHistory = !showHistory"
            >
              History
            </button>
            <ReportButton kind="recipe" :id="id" />
          </div>
        </aside>
      </div>
      <div id="recipe-history">
        <HistoryPanel
          v-if="showHistory"
          kind="recipes"
          :id="id"
          :can-revert="!!user?.may_edit"
          start-open
        />
      </div>
    </template>
  </article>
</template>

<style scoped>
/* The band (Ray's redesign spec, 2026-12-08, its 3.2): the title and its
   chips on the left, where to find it on the right. */
.recipe-page :deep(.band-head) {
  align-items: flex-start;
}
/* Tags and the chapter: outline chips, drawn 32px tall, a tag's 44px to
   tap. */
.band-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 0 0.5rem;
  margin: 0.5rem 0 0;
  padding: 0;
  list-style: none;
}
.band-chips li {
  display: inline-flex;
  align-items: center;
  min-height: 2.75rem;
  margin: 0;
}
.band-chips a {
  display: inline-flex;
  align-items: center;
  min-height: 2.75rem;
  text-decoration: none;
}
.band-chip {
  display: inline-flex;
  align-items: center;
  box-sizing: border-box;
  min-height: 2rem;
  padding: 0 0.875rem;
  border: 1px solid var(--border);
  border-radius: 999px;
  color: var(--fg);
  font-size: var(--text-sm);
  overflow-wrap: anywhere;
}
.band-chips a:hover .band-chip,
.band-chips a:focus-visible .band-chip {
  border-color: var(--fg);
  text-decoration: underline;
}

.find-it {
  display: flex;
  gap: 1rem;
  align-items: flex-start;
  max-width: 100%;
}
.find-cover {
  flex: none;
  width: 5.25rem;
}
/* A card's cover leaves room for the title under it; this one has none. */
.find-cover :deep(.cover) {
  margin-bottom: 0;
  border-radius: 4px;
  box-shadow: var(--cover-shadow);
}
.find-about {
  min-width: 0;
}
.find-about p {
  margin: 0;
  overflow-wrap: anywhere;
}
.find-label,
.find-note {
  color: var(--muted);
}
.find-note {
  font-size: 0.9375rem;
}
/* The source and who wrote it: the band's own ivory, underlined, so the
   mustard is the page number's. */
.find-it .find-source a,
.find-it .find-credits a {
  color: var(--fg);
}
.find-source {
  font-size: var(--text-lg);
  font-weight: 700;
  line-height: 1.3;
}
/* What locates it: "page 24", the largest words after the title. */
.find-place {
  margin-top: 0.375rem !important;
  color: var(--band-accent);
  font-size: var(--text-3xl);
  font-weight: 700;
  line-height: 1.05;
  letter-spacing: -0.02em;
}
/* An issue's name or an episode's is a line of words, not a number. */
.find-place-long {
  font-size: var(--text-2xl);
  line-height: 1.2;
}
.find-it .find-place-long a {
  color: var(--band-accent);
}
.find-place-none {
  color: var(--muted);
  font-size: var(--text-lg);
  letter-spacing: normal;
}
.find-go {
  margin-top: 0.625rem !important;
}
.find-edition {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 0 0.375rem;
  margin-top: 0.25rem !important;
}
.find-edition button.link {
  font-size: inherit;
}
.find-editions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.25rem 0.5rem;
  margin-top: 0.375rem !important;
  color: var(--muted);
  font-size: var(--text-sm);
}
.find-editions select {
  max-width: 100%;
  min-height: 2.75rem;
  padding: 0.25rem 0.5rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg);
  color: var(--fg);
  font: inherit;
  font-size: 0.9375rem;
}
/* On a desktop the cover hangs 34px below the band's edge. It is placed
   from the band's foot, not from the lines beside it, so it hangs by that
   much however tall the title is; across, it stays where it would have
   been. What follows the band starts under it: nothing is laid beside a
   cover it could run into (Claude's choice; the drawing has the rating's
   row there). */
@media (min-width: 56rem) {
  .recipe-page :deep(.page-band) {
    position: relative;
    margin-bottom: calc(34px + 1rem);
  }
  .find-it {
    min-height: 8.5rem;
    max-width: 30rem;
  }
  .find-cover {
    position: absolute;
    bottom: -34px;
    z-index: 1;
    width: 7.75rem;
  }
  .find-about {
    margin-left: calc(7.75rem + 1.5rem);
  }
  .find-place {
    font-size: var(--text-4xl);
  }
  .find-place-long {
    font-size: var(--text-2xl);
  }
}
/* On a phone, the links of "Find it in" are 44px to tap, with the lines
   where they were (round 2 spec, 2026-11-13). The source's link reaches up,
   over its label; an author's reaches down, over the page number, which
   isn't a link; the link under the page number reaches down, into the
   band's own space. Each keeps its own height for the line (the margin
   takes back what the padding adds), so nothing moves and no two meet.
   The limit: with more authors than a line holds, a name on the first line
   is as tall to tap as its line, since the next line's names lie under it. */
@media (max-width: 40rem) {
  .find-source a {
    display: inline-block;
    margin-top: -1.3125rem;
    padding-top: 1.3125rem;
  }
  .find-credits a {
    display: inline-block;
    position: relative;
    z-index: 1;
    margin-bottom: -1.375rem;
    padding-bottom: 1.375rem;
  }
  .find-note a,
  .find-edition button.link {
    display: inline-block;
    margin-bottom: -1.375rem;
    padding-bottom: 1.375rem;
  }
  /* An episode's link is the large line itself: its own space, the one
     place the lines move apart. */
  .find-place-long a {
    display: inline-block;
    padding-block: 0.4375rem;
  }
}

/* Under the band: what you need and what goes in it, and the sidebar. */
.recipe-layout {
  gap: 1.5rem;
}
@media (min-width: 56rem) {
  .recipe-layout {
    grid-template-columns: minmax(0, 1fr) 19rem;
    gap: 3.5rem;
  }
}
.recipe-main :deep(.recipe-section h2) {
  font-size: var(--text-xl);
}
.recipe-main > .recipe-section:first-child {
  margin-top: 0;
}
.heading-note {
  margin-left: 0.25rem;
  color: var(--muted);
  font-size: var(--text-md);
  font-weight: 400;
}
/* One line where there's nothing to list: "Nothing special.", or that it
   isn't recorded. Its link is 44px to tap. */
p.recipe-needs {
  margin: 0.375rem 0 0;
  color: var(--muted);
  font-size: var(--text-lg);
}
p.recipe-needs a {
  display: inline-flex;
  align-items: center;
  min-height: 2.75rem;
}
/* What someone hasn't the equipment for: at the row's right end, where an
   ingredient's Shop is, and whole when the row wraps. */
.need-lacking {
  font-size: var(--text-sm);
  white-space: nowrap;
}
/* Beside Shop, on its line, and a word's width from it (after .row-shop's
   own gap, which is between pills). */
.row-shop.need-end {
  align-items: center;
  gap: 0 0.75rem;
}
/* A row, as an index has them: the names, a line of dots, and Shop at the
   right end. No box round them. */
.ingredient-rows {
  border: none;
  border-radius: 0;
}
/* A row wraps before it squeezes: where the names and Shop don't fit on a
   line (a phone, a need nobody has), Shop goes under them, at the right,
   and the names keep their words whole. As one line that never wrapped, a
   360px phone gave "Biscuit cutter" 50px. */
.ingredient-rows li {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0 0.625rem;
  min-height: 2.75rem;
  padding: 0;
  border-bottom: none;
}
.row-names {
  max-width: 100%;
  font-size: 1.0625rem;
  font-weight: 500;
}
/* The dots lead to Shop: with nothing at the row's end, there are none. */
.row-dots {
  display: none;
  flex: 1 1 1.5rem;
  min-width: 1rem;
  margin-top: 0.5em;
  border-bottom: 2px dotted var(--leader);
}
.ingredient-rows li:has(> .row-shop) > .row-dots {
  display: block;
}
/* The row's height is the link's, not the row's padding around it: a name is
   44px to tap, where it was the 20px of its text (round 2 spec, 2026-11-13).
   Shop, at the right, is its own. */
.row-names a {
  display: inline-flex;
  align-items: center;
  min-height: 2.75rem;
  color: var(--fg);
  text-decoration: none;
}
.row-names a:hover,
.row-names a:focus-visible {
  text-decoration: underline;
}
.row-names .muted {
  font-weight: 400;
}
.row-shop {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 0 0.25rem;
  max-width: 100%;
  margin-left: auto;
}
/* 44px to tap, drawn as a smaller pill. */
.shop-pill {
  display: inline-flex;
  align-items: center;
  min-height: 2.75rem;
  color: var(--muted);
  font-size: var(--text-sm);
  text-decoration: none;
  white-space: nowrap;
}
.shop-pill > span {
  display: inline-flex;
  align-items: center;
  gap: 0.35rem;
  padding: 0.2rem 0.625rem;
  border: 1px solid var(--line);
  border-radius: 999px;
}
.shop-pill:hover > span,
.shop-pill:focus-visible > span {
  border-color: var(--border);
  color: var(--fg);
}
.shop-pill svg {
  width: 1rem;
  height: 1rem;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.4;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.commission {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: 0.25rem 1rem;
  margin-top: 0.5rem;
  font-size: var(--text-sm);
}
.commission p {
  margin: 0;
}
.in-the-book {
  margin: 1rem 0 0;
  color: var(--muted);
}

/* The sidebar: its parts under one another, a rule between them. */
.recipe-aside {
  gap: 1.25rem;
}
.recipe-aside > :is(.recipe-buy, .diet-check, .shelf-status, .more-from, .aside-foot) {
  padding: 1.25rem 0 0;
  border: none;
  border-top: 1px solid var(--line);
  border-radius: 0;
  background: none;
}
.recipe-aside > :is(.recipe-buy, .diet-check, .shelf-status, .more-from):first-child {
  padding-top: 0;
  border-top: none;
}
.recipe-aside h2,
.recipe-aside :deep(.diet-check h2) {
  margin: 0 0 0.5rem;
  font-size: var(--text-lg);
}
.recipe-aside section > p {
  margin: 0;
}
.buy-note {
  margin-top: 0.625rem !important;
  font-size: var(--text-sm);
}
.shelf-status .muted {
  font-size: var(--text-sm);
}
.more-from .index-list {
  margin: 0;
  padding: 0;
  list-style: none;
}
.more-from p a,
.shelf-status p a {
  display: inline-flex;
  align-items: center;
  min-height: 2.75rem;
}
.aside-foot {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0 0.75rem;
  font-size: var(--text-sm);
}
.aside-foot :deep(.report-problem) {
  margin-top: 0;
}
.aside-foot :deep(.report-form) {
  flex-basis: 100%;
}
.aside-foot :deep(button.link) {
  min-height: 2.75rem;
}
</style>
