<script setup lang="ts">
import PageBand from "../components/PageBand.vue";
import AdminBand from "../components/AdminBand.vue";
import { computed, onMounted, ref, watch } from "vue";
import IndexRow from "../components/IndexRow.vue";
import { coverColor } from "../coverColor";
import IngredientAllergens from "../components/IngredientAllergens.vue";
import IngredientPicker from "../components/IngredientPicker.vue";
import IngredientRecords from "../components/IngredientRecords.vue";
import ProducerCard from "../components/ProducerCard.vue";
import { grocerHref, grocerNow, loadGrocers } from "../grocery";
import HistoryPanel from "../components/HistoryPanel.vue";
import ReportButton from "../components/ReportButton.vue";
import SwapForm from "../components/SwapForm.vue";
import SwapList from "../components/SwapList.vue";
import {
  aboutIt,
  acrossSources,
  deleteAlias,
  deleteIngredient,
  fetchIngredient,
  type Ingredient,
  type ItemOrder,
  mergeIngredient,
  type Named,
  renameIngredient,
  setParent,
  setShoppingTerm,
  Taken,
} from "../ingredients";
import type { Me } from "../me";

const props = defineProps<{ id: string; user: Me | null | undefined }>();
// One ingredient (Ray's redesign spec, 2026-12-08, its 3.5). On the band:
// its name, how many recipes it's in and across how many books, and the
// search with it and the shop for it. Under the band, its recipes as an
// index, each with its book and the line as the book writes it; beside
// them, what it counts as and includes, its other names, what's recorded
// of allergens, and what it's most often with. A moderator's tools are
// under the recipes, reached from the admin strip.
const addingSwap = ref(false);
const ingredient = ref<Ingredient | null>(null);
const missing = ref(false);
const failed = ref(false);
const loading = ref(false);
// Ray's wireframe: the recipes counting what's under it, unless only this
// exact ingredient is asked for.
const exact = ref(false);
const hasChildren = computed(() => !!ingredient.value?.children.length);

// Thirty at first, as a book's page shows, so what's beside the list isn't
// a hundred rows down a phone; then a hundred more at a time.
const FIRST = 30;
const MORE = 100;
const order = ref<ItemOrder>("rated");
// Words of a title, to narrow the list as they're typed.
const filter = ref("");
// Which answer is the latest asked for: one that arrives after a later
// question was asked is dropped.
let asked = 0;
const asking = () => ({ under: !exact.value, order: order.value, q: filter.value });

async function load() {
  const mine = ++asked;
  loading.value = true;
  try {
    const page = await fetchIngredient(props.id, { ...asking(), limit: FIRST });
    if (mine !== asked) return;
    if (page === null) missing.value = true;
    else {
      ingredient.value = page;
      newName.value = page.name;
      term.value = page.shopping_term ?? "";
      document.title = `${page.name} · Ingredients · OpenLarder`;
    }
  } catch {
    if (mine === asked) failed.value = true;
  } finally {
    if (mine === asked) loading.value = false;
  }
}

// Only the list: the recipes again in another order or narrowed, or the
// next of them. Whatever a moderator has half typed below is left alone.
const listFailed = ref(false);
async function list(more = false) {
  const here = ingredient.value;
  if (!here) return;
  const mine = ++asked;
  loading.value = true;
  listFailed.value = false;
  try {
    const page = await fetchIngredient(props.id, {
      ...asking(),
      offset: more ? here.recipes.length : 0,
      limit: more ? MORE : FIRST,
    });
    if (mine !== asked) return;
    if (page === null) throw new Error("gone");
    here.recipes = more ? [...here.recipes, ...page.recipes] : page.recipes;
    here.listed_total = page.listed_total;
  } catch {
    if (mine === asked) listFailed.value = true;
  } finally {
    if (mine === asked) loading.value = false;
  }
}
let typing: ReturnType<typeof setTimeout> | undefined;
watch(filter, () => {
  clearTimeout(typing);
  typing = setTimeout(() => list(), 250);
});

const counted = (n: number) => `${n.toLocaleString()} ${n === 1 ? "recipe" : "recipes"}`;
// How many the list holds with nothing typed: every recipe using it, or
// only those using exactly it.
const whole = computed(() =>
  exact.value ? (ingredient.value?.total ?? 0) : (ingredient.value?.family_total ?? 0),
);
const heading = computed(() => {
  const here = ingredient.value;
  if (!here) return "";
  return filter.value.trim() && here.listed_total !== whole.value
    ? `${here.listed_total.toLocaleString()} of ${counted(whole.value)}`
    : counted(here.listed_total);
});

// Fixing it, for admins.

const newName = ref("");
const error = ref("");
// Set when the new name is another ingredient's, to offer merging into it.
const taken = ref<Named | null>(null);
const busy = ref(false);

async function rename() {
  if (!ingredient.value || !newName.value.trim()) return;
  error.value = "";
  taken.value = null;
  busy.value = true;
  try {
    const renamed = await renameIngredient(ingredient.value.id, newName.value);
    await load();
    newName.value = renamed.name;
  } catch (e) {
    if (e instanceof Taken) taken.value = e.ingredient;
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    busy.value = false;
  }
}

// What its Shop links search for, when that isn't its name: the column
// was there with nothing on the site that set it. Empty puts it back to
// the name.
const term = ref("");
async function saveTerm() {
  if (!ingredient.value) return;
  error.value = "";
  taken.value = null;
  busy.value = true;
  try {
    await setShoppingTerm(ingredient.value.id, term.value);
    await load();
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    busy.value = false;
  }
}

// Puts one ingredient under another (or under nothing), then shows the
// change here.
async function placeUnder(child: string, parent: string | null) {
  error.value = "";
  busy.value = true;
  try {
    await setParent(child, parent);
    await load();
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    busy.value = false;
  }
}

async function merge(into: Named) {
  const here = ingredient.value;
  if (!here) return;
  const n = here.total;
  const uses = n === 1 ? "The recipe that uses it" : `The ${n.toLocaleString()} recipes that use it`;
  const message =
    `Merge “${here.name}” into “${into.name}”?\n\n` +
    `${n ? `${uses} will use “${into.name}”, and ` : ""}` +
    `“${here.name}” will be another name for it.`;
  if (!confirm(message)) return;
  error.value = "";
  busy.value = true;
  try {
    const left = await mergeIngredient(here.id, into.id);
    location.href = `/ingredients/${left.id}`;
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
    busy.value = false;
  }
}

async function remove() {
  const here = ingredient.value;
  if (!here || !confirm(`Delete “${here.name}”? No recipe uses it.`)) return;
  error.value = "";
  try {
    await deleteIngredient(here.id);
    location.href = "/ingredients";
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
}

async function removeAlias(alias: Ingredient["aliases"][number]) {
  const here = ingredient.value;
  const message =
    `Stop matching “${alias.name}” to “${here?.name}”?\n\n` +
    "Recipes already matched keep it. Lines written that way from now on " +
    "become an ingredient of their own.";
  if (!here || !confirm(message)) return;
  error.value = "";
  try {
    await deleteAlias(here.id, alias.id);
    here.aliases = here.aliases.filter((a) => a.id !== alias.id);
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
}

// Whether anything is beside the recipes: for most ingredients nothing is
// recorded but what they're most often with.
const hasAside = computed(() => {
  const here = ingredient.value;
  return (
    !!here &&
    (!!here.parent ||
      !!here.children.length ||
      !!here.aliases.length ||
      !!here.allergens.length ||
      !!props.user?.may_edit ||
      !!here.most_with.length ||
      !!here.producers.length ||
      !!grocerNow())
  );
});

// As the book wrote it, which is often just the ingredient's name.
const sameName = (line: string | null) =>
  !!line && line.trim().toLowerCase() === ingredient.value?.name.toLowerCase();

onMounted(() => {
  load();
  loadGrocers();
});
</script>

<template>
  <article class="wide ingredient-page">
    <!-- With nothing to show, still the band, a heading and the way back
         (the redesign's acceptance checks: every page has them). -->
    <template v-if="missing || failed">
      <PageBand :trail="[{ href: '/ingredients', label: 'Ingredients' }]">
        <h1>{{ missing ? "Not found" : "Something went wrong" }}</h1>
      </PageBand>
      <p v-if="missing">There's no ingredient here. It may have been merged into another.</p>
      <p v-else role="alert">This ingredient couldn't be loaded. Try reloading the page.</p>
    </template>
    <p v-else-if="!ingredient" class="status">Loading…</p>
    <template v-else>
      <AdminBand v-if="user?.may_edit" id="admin-here" label="This ingredient" before="Admin: ">
        <a href="#ingredient-name">Rename</a>
        <a href="#merge-into">Merge into…</a>
        <a href="#parent-of">Count it as…</a>
        <a href="#child-of">Add an ingredient this includes…</a>
        <a href="#shopping-term">Shop links search for…</a>
        <a v-if="ingredient.aliases.length" href="#also-called">Edit other names</a>
        <a v-if="ingredient.total === 0" href="#delete-ingredient">Delete</a>
        <span v-else class="muted">Delete (only when nothing uses it)</span>
      </AdminBand>

      <PageBand :trail="[{ href: '/ingredients', label: 'Ingredients' }]">
        <h1>{{ ingredient.name }}</h1>
        <p v-if="ingredient.family_total" class="status">
          In {{ acrossSources(ingredient.family_total, ingredient.sources, ingredient.books)
          }}{{ hasChildren ? ", including everything it includes" : "" }}
        </p>
        <p v-else class="status">No recipe uses it yet.</p>
        <template #actions>
          <a :href="`/search?i=${ingredient.id}`" class="primary"
            >Search with {{ ingredient.name.toLowerCase() }}</a
          >
          <a
            v-if="grocerNow()"
            :href="grocerHref(grocerNow()!, ingredient.id)"
            class="secondary"
            rel="sponsored noopener"
            >Shop at {{ grocerNow()!.label }}</a
          >
        </template>
      </PageBand>

      <div class="source-layout" :class="{ 'no-aside': !hasAside }">
        <div class="source-main">
          <section class="item-recipes" aria-labelledby="recipes-title">
            <div class="recipes-head">
              <h2 id="recipes-title">{{ heading }}</h2>
              <div v-if="ingredient.family_total" class="table-controls recipes-controls">
                <label v-if="hasChildren" class="check"
                  ><input v-model="exact" type="checkbox" @change="list()" /> Only this exact
                  ingredient</label
                >
                <label for="recipe-order" class="order-label">Order</label>
                <select id="recipe-order" v-model="order" @change="list()">
                  <option value="rated">Top rated first</option>
                  <option value="title">A to Z</option>
                  <option value="book">By book</option>
                </select>
                <label for="recipe-filter" class="visually-hidden">Filter by title</label>
                <input
                  id="recipe-filter"
                  v-model="filter"
                  type="search"
                  autocomplete="off"
                  maxlength="200"
                  placeholder="Filter by title"
                />
              </div>
            </div>
            <ul v-if="ingredient.recipes.length" class="index-list">
              <IndexRow
                v-for="r in ingredient.recipes"
                :key="r.id"
                :href="`/recipes/${r.id}`"
                :title="r.title"
                :pages="r.pages"
                :color="coverColor(r.source_title, r.cover_color)"
              >
                <template #where>
                  <a :href="`/sources/${r.source_id}`">{{ r.source_title }}</a
                  ><template v-if="aboutIt(r)"> · {{ aboutIt(r) }}</template>
                  <!-- A line that only says the page's own name again
                       isn't said again. -->
                  <span v-if="r.line && !sameName(r.line)" class="as-written">
                    · as written: {{ r.line }}</span
                  >
                </template>
              </IndexRow>
            </ul>
            <p v-else-if="filter.trim()" class="status">
              No recipe here matches “{{ filter.trim() }}”.
            </p>
            <p v-else class="status">
              {{ exact ? "No recipe uses exactly this." : "No recipe uses it yet." }}
            </p>
            <p v-if="listFailed" class="error" role="alert">
              The recipes couldn't be loaded. Try again.
            </p>
            <div v-if="ingredient.recipes.length < ingredient.listed_total" class="recipes-foot">
              <p class="status">
                Showing {{ ingredient.recipes.length.toLocaleString() }} of
                {{ ingredient.listed_total.toLocaleString() }}
              </p>
              <p>
                <button type="button" class="secondary" :disabled="loading" @click="list(true)">
                  Show more
                </button>
              </p>
            </div>
          </section>
        </div>

        <aside v-if="hasAside" class="source-aside">
          <!-- Cheddar counts as cheese, and cheese includes cheddar (Ray,
               2026-11-15, for the words it had). A part with nothing to say
               isn't there (round 5, and the redesign's 3.5). -->
          <section v-if="ingredient.parent">
            <h2>Counts as</h2>
            <ul class="band-chips on-page">
              <li>
                <a :href="`/ingredients/${ingredient.parent.id}`"
                  ><span class="band-chip">{{ ingredient.parent.name }}</span></a
                >
              </li>
            </ul>
          </section>
          <section v-if="ingredient.children.length">
            <h2>Includes</h2>
            <ul class="band-chips on-page">
              <li v-for="c in ingredient.children" :key="c.id">
                <a :href="`/ingredients/${c.id}`"><span class="band-chip">{{ c.name }}</span></a>
              </li>
            </ul>
          </section>
          <section v-if="ingredient.aliases.length" id="also-called">
            <h2>Also called</h2>
            <p>
              <template v-for="(a, i) in ingredient.aliases" :key="a.id">
                <!-- Between plain names; with a × after each, the × parts them. -->
                <template v-if="i > 0 && !user?.may_edit"> · </template>
                <!-- Only with its ×: for anyone else the names are plain text. -->
                <span :class="{ 'with-remove': user?.may_edit }"
                  >{{ a.name }}
                  <button
                    v-if="user?.may_edit"
                    type="button"
                    class="remove"
                    :aria-label="`Stop matching ${a.name}`"
                    @click="removeAlias(a)"
                  >
                    ×
                  </button>
                </span>
              </template>
            </p>
          </section>

          <IngredientAllergens
            :ingredient="ingredient"
            :can-edit="!!user?.may_edit"
            @changed="load()"
          />

          <!-- Each leads to a search with the two, where the recipes using
               both come first. -->
          <section v-if="ingredient.most_with.length" class="most-with">
            <h2>Most often with</h2>
            <ul class="asks-rows">
              <li v-for="w in ingredient.most_with" :key="w.id">
                <a :href="`/search?i=${ingredient.id}&i=${w.id}`" class="asks-name">{{ w.name }}</a>
                <span class="asks-dots" aria-hidden="true"></span>
                <!-- The dots say nothing aloud: a colon does, between the two. -->
                <span class="asks-count"
                  ><span class="visually-hidden">: </span>{{ counted(w.recipes) }}</span
                >
              </li>
            </ul>
          </section>

          <!-- Producers that supply it, two at most (Ray's round 4 list, D4,
               2026-11-13). -->
          <section
            v-if="ingredient.producers.length"
            class="from-producer"
            aria-labelledby="from-producer"
          >
            <h2 id="from-producer">From a producer</h2>
            <div class="producer-cards">
              <ProducerCard
                v-for="p in ingredient.producers"
                :key="p.key"
                :producer="p"
                :level="3"
                brief
              />
            </div>
          </section>

          <!-- As a piece of equipment's page says it, of its own Shop link. -->
          <p v-if="grocerNow()" class="commission muted">
            OpenLarder may earn a commission from this Shop link.
            <template v-if="grocerNow()?.note">{{ grocerNow()!.note }}{{ " " }}</template>
            <a href="/terms#commissions">How this works</a>
          </p>
        </aside>
      </div>

      <!-- Under both columns, so that on a phone what's beside the recipes
           comes straight after them. -->
      <div class="item-more">
        <section v-if="ingredient.swaps.length || user?.may_edit" class="source-section">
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
            v-if="ingredient.swaps.length"
            :swaps="ingredient.swaps"
            :can-edit="!!user?.may_edit"
            @removed="(id) => (ingredient!.swaps = ingredient!.swaps.filter((s) => s.id !== id))"
          />
          <p v-else class="status">None recorded yet.</p>
          <SwapForm
            v-if="user?.may_edit && addingSwap"
            :choices="[{ kind: 'ingredient', id: ingredient.id, name: ingredient.name }]"
            @added="(s) => ingredient!.swaps.push(s)"
          />
        </section>

        <IngredientRecords :ingredient="ingredient" :can-edit="!!user?.may_edit" @changed="load()" />

        <section v-if="user?.may_edit" class="fix-ingredient source-section">
          <h2>Fix this ingredient</h2>
          <p class="status">
            A recipe matched to the wrong ingredient is fixed on the recipe, by correcting its line.
          </p>
          <p v-if="error" class="error" role="alert">
            {{ error }}
            <template v-if="taken">
              <button type="button" class="secondary small" :disabled="busy" @click="merge(taken)">
                Merge into “{{ taken.name }}”
              </button>
            </template>
          </p>

          <form class="isbn-form" @submit.prevent="rename">
            <label for="ingredient-name">Name</label>
            <div class="row">
              <input id="ingredient-name" v-model="newName" required autocomplete="off" />
              <button
                type="submit"
                class="primary"
                :disabled="busy || newName.trim() === ingredient.name"
              >
                Rename
              </button>
            </div>
          </form>

          <IngredientPicker
            input-id="merge-into"
            label="Merge into another ingredient"
            placeholder="the one to keep"
            :exclude="[ingredient.id]"
            :disabled="busy"
            @pick="merge"
          />

          <h3>What it counts as</h3>
          <p class="status">
            A search for an ingredient also finds everything that counts as it: make Fresh Ginger
            and Ground Ginger count as Ginger.
          </p>
          <p v-if="ingredient.parent">
            Counts as “{{ ingredient.parent.name }}”.
            <!-- In full (Ray, 2026-11-15): "Stop counting it as" alone was
                 half a sentence. -->
            <button
              type="button"
              class="secondary small"
              :disabled="busy"
              @click="placeUnder(ingredient.id, null)"
            >
              Stop counting it as {{ ingredient.parent.name }}
            </button>
          </p>
          <IngredientPicker
            input-id="parent-of"
            :label="ingredient.parent ? 'Count it as something else' : 'Count it as'"
            placeholder="ginger"
            :exclude="[ingredient.id, ingredient.parent?.id ?? '']"
            :disabled="busy"
            @pick="(p) => placeUnder(ingredient!.id, p.id)"
          />
          <IngredientPicker
            input-id="child-of"
            label="Add an ingredient that counts as this"
            placeholder="fresh ginger"
            :exclude="[ingredient.id, ...ingredient.children.map((c) => c.id)]"
            :disabled="busy"
            @pick="(c) => placeUnder(c.id, ingredient!.id)"
          />
          <p v-if="ingredient.children.length" class="status">
            Includes now:
            <template v-for="c in ingredient.children" :key="c.id">
              <span class="with-remove"
                >{{ c.name }}
                <button
                  type="button"
                  class="remove"
                  :disabled="busy"
                  :aria-label="`Stop counting ${c.name} as this`"
                  @click="placeUnder(c.id, null)"
                >
                  ×
                </button>
              </span>
            </template>
          </p>

          <h3>What Shop links search for</h3>
          <p class="status">
            A Shop link searches the grocer for the ingredient's name. Say something else when the
            name isn't what's on the shelf: “eggs, large” for Egg. Empty, it's the name again.
          </p>
          <form class="isbn-form" @submit.prevent="saveTerm">
            <label for="shopping-term">Search for</label>
            <div class="row">
              <input
                id="shopping-term"
                v-model="term"
                autocomplete="off"
                maxlength="200"
                :placeholder="ingredient.name"
              />
              <button
                type="submit"
                class="secondary"
                :disabled="busy || term.trim() === (ingredient.shopping_term ?? '')"
              >
                Save
              </button>
            </div>
          </form>

          <p v-if="ingredient.total === 0">
            <button id="delete-ingredient" type="button" class="secondary small" @click="remove">
              Delete this ingredient
            </button>
          </p>
        </section>
        <ReportButton kind="ingredient" :id="id" />
        <HistoryPanel kind="ingredients" :id="id" :can-revert="!!user?.may_edit" />
      </div>
    </template>
  </article>
</template>

<style scoped>
.producer-cards {
  display: grid;
  gap: 0.75rem;
}
</style>
