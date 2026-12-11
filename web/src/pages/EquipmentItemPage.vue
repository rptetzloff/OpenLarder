<script setup lang="ts">
import PageBand from "../components/PageBand.vue";
import { computed, onMounted, ref, watch } from "vue";
import AdminBand from "../components/AdminBand.vue";
import IndexRow from "../components/IndexRow.vue";
import { coverColor } from "../coverColor";
import EquipmentPicker from "../components/EquipmentPicker.vue";
import HistoryPanel from "../components/HistoryPanel.vue";
import ReportButton from "../components/ReportButton.vue";
import { equipmentHref, kitchenShopNow, loadKitchenShops } from "../kitchen";
import {
  addAlias,
  countAs,
  deleteAlias,
  deleteEquipment,
  type Equipment,
  fetchEquipment,
  mergeEquipment,
  type Related,
  renameEquipment,
  setAssumed,
  setShoppingTerm,
  stopCountingAs,
  Taken,
} from "../equipment";
import { aboutIt, acrossSources, type ItemOrder } from "../ingredients";
import type { Me } from "../me";

// One piece of equipment, drawn as an ingredient's page is (Ray's redesign
// spec, 2026-12-08, its 3.5: "the same page with equipment words"; and
// Ray, 2026-11-16: equipment is treated as ingredients are). On the band:
// its name, how many recipes need it and across how many books, and the
// search with it and the shop for it. Under the band, the recipes that
// need it as an index, each with its book and the need as it's listed;
// beside them, what it counts as and includes, its other names, and what
// is most often needed with it. A moderator's tools (Ray's spec,
// 2026-11-15: rename, merge into, count as, also called, mark as any
// kitchen's, delete when unused) are under the recipes, reached from the
// admin strip. What any kitchen has is in no recipe's list, so it has no
// recipes, search or shop.
const props = defineProps<{ id: string; user: Me | null | undefined }>();
const equipment = ref<Equipment | null>(null);
const missing = ref(false);
const failed = ref(false);

const loading = ref(false);
// The recipes needing anything that counts as it too, unless only this
// exact thing is asked for, as an ingredient's page has it.
const exact = ref(false);
const hasNarrower = computed(() => !!equipment.value?.includes.length);

// As an ingredient's page: thirty at first, then a hundred more at a time;
// ordered and narrowed the same ways.
const FIRST = 30;
const MORE = 100;
const order = ref<ItemOrder>("rated");
const filter = ref("");
// Which answer is the latest asked for: an earlier one arriving late is
// dropped.
let asked = 0;
const asking = () => ({ under: !exact.value, order: order.value, q: filter.value });

async function load() {
  const mine = ++asked;
  loading.value = true;
  try {
    const found = await fetchEquipment(props.id, { ...asking(), limit: FIRST });
    if (mine !== asked) return;
    if (found === null) missing.value = true;
    else {
      equipment.value = found;
      newName.value = found.name;
      term.value = found.shopping_term ?? "";
      document.title = `${found.name} · Equipment · OpenLarder`;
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
  const here = equipment.value;
  if (!here) return;
  const mine = ++asked;
  loading.value = true;
  listFailed.value = false;
  try {
    const found = await fetchEquipment(props.id, {
      ...asking(),
      offset: more ? here.recipes.length : 0,
      limit: more ? MORE : FIRST,
    });
    if (mine !== asked) return;
    if (found === null) throw new Error("gone");
    here.recipes = more ? [...here.recipes, ...found.recipes] : found.recipes;
    here.listed_total = found.listed_total;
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
// How many the list holds with nothing typed: every recipe needing it, or
// only those needing exactly it.
const whole = computed(() =>
  exact.value ? (equipment.value?.total ?? 0) : (equipment.value?.family_total ?? 0),
);
const heading = computed(() => {
  const here = equipment.value;
  if (!here) return "";
  return filter.value.trim() && here.listed_total !== whole.value
    ? `${here.listed_total.toLocaleString()} of ${counted(whole.value)}`
    : counted(here.listed_total);
});

// The need as it's listed, which is often just the thing's name.
const sameName = (line: string | null) =>
  !!line && line.trim().toLowerCase() === equipment.value?.name.toLowerCase();

// Whether anything is beside the recipes.
const hasAside = computed(() => {
  const here = equipment.value;
  return (
    !!here &&
    (!!here.counts_as.length ||
      !!here.includes.length ||
      !!here.aliases.length ||
      !!here.most_with.length ||
      (!here.assumed && !!kitchenShopNow()))
  );
});

// Fixing it, for moderators.

const newName = ref("");
const otherName = ref("");
const error = ref("");
// Set when a name typed is another thing's, to offer merging into it.
const taken = ref<Related | null>(null);
const busy = ref(false);

// Runs one change, then shows the page as it is now; what's refused is
// said above the tools.
async function change(what: () => Promise<unknown>) {
  error.value = "";
  taken.value = null;
  busy.value = true;
  try {
    await what();
    await load();
    return true;
  } catch (e) {
    if (e instanceof Taken) taken.value = e.equipment;
    error.value = e instanceof Error ? e.message : String(e);
    return false;
  } finally {
    busy.value = false;
  }
}

// What its Shop links search for, when that isn't its name, as an
// ingredient's page has it. Empty puts it back to the name.
const term = ref("");
const saveTerm = () => {
  const here = equipment.value;
  if (here) change(() => setShoppingTerm(here.id, term.value));
};

const rename = () => {
  const here = equipment.value;
  if (here && newName.value.trim()) change(() => renameEquipment(here.id, newName.value));
};

async function alsoCall() {
  const here = equipment.value;
  if (!here || !otherName.value.trim()) return;
  if (await change(() => addAlias(here.id, otherName.value))) otherName.value = "";
}

async function removeAlias(alias: Related) {
  const here = equipment.value;
  const message =
    `Stop finding “${here?.name}” by “${alias.name}”?\n\n` +
    "A recipe that already lists it keeps it.";
  if (!here || !confirm(message)) return;
  change(() => deleteAlias(here.id, alias.id));
}

async function merge(into: Related) {
  const here = equipment.value;
  if (!here) return;
  const n = here.total;
  const needing = n === 1 ? "The recipe that lists it" : `The ${n.toLocaleString()} recipes that list it`;
  const message =
    `Merge “${here.name}” into “${into.name}”?\n\n` +
    `${n ? `${needing} will list “${into.name}”, and ` : ""}` +
    `“${here.name}” will be another name for it.`;
  if (!confirm(message)) return;
  error.value = "";
  busy.value = true;
  try {
    const left = await mergeEquipment(here.id, into.id);
    location.href = `/equipment/${left.id}`;
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
    busy.value = false;
  }
}

async function remove() {
  const here = equipment.value;
  if (!here || !confirm(`Delete “${here.name}”? No recipe lists it.`)) return;
  error.value = "";
  try {
    await deleteEquipment(here.id);
    location.href = "/equipment";
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
}

onMounted(() => {
  load();
  loadKitchenShops();
});
</script>

<template>
  <article class="wide equipment-page">
    <!-- With nothing to show, still the band, a heading and the way back
         (the redesign's acceptance checks: every page has them). -->
    <template v-if="missing || failed">
      <PageBand :trail="[{ href: '/equipment', label: 'Equipment' }]">
        <h1>{{ missing ? "Not found" : "Something went wrong" }}</h1>
      </PageBand>
      <p v-if="missing">There's no equipment here. It may have been merged into another.</p>
      <p v-else role="alert">This equipment couldn't be loaded. Try reloading the page.</p>
    </template>
    <p v-else-if="!equipment" class="status">Loading…</p>
    <template v-else>
      <AdminBand v-if="user?.may_edit" id="admin-here" label="This equipment" before="Admin: ">
        <a href="#equipment-name">Rename</a>
        <a href="#merge-into">Merge into…</a>
        <a href="#counts-as">Count it as…</a>
        <a href="#other-name">Add another name</a>
        <a v-if="!equipment.assumed" href="#shopping-term">Shop links search for…</a>
        <a href="#any-kitchen">{{
          equipment.assumed ? "Let recipes list it" : "Mark as any kitchen's"
        }}</a>
        <a
          v-if="equipment.total === 0 && !equipment.includes.length"
          href="#delete-equipment"
          >Delete</a
        >
        <span v-else class="muted">Delete (only when nothing uses it)</span>
      </AdminBand>

      <PageBand :trail="[{ href: '/equipment', label: 'Equipment' }]">
        <h1>{{ equipment.name }}</h1>
        <p v-if="equipment.assumed" class="status">
          Expected in any kitchen, so recipes don't list it.
        </p>
        <p v-else-if="equipment.family_total" class="status">
          Needed for {{ acrossSources(equipment.family_total, equipment.sources, equipment.books)
          }}{{ equipment.includes.length ? ", including everything it includes" : "" }}
        </p>
        <p v-else class="status">No recipe lists it yet.</p>
        <!-- As an ingredient's page has (Ray's equipment spec, 2026-11-15:
             "Search with this", to /search?needs=, and "a Shop button"). Not
             for what any kitchen has: no recipe lists it, so there's nothing
             to find, and it's never shopped for. -->
        <template v-if="!equipment.assumed" #actions>
          <a :href="`/search?needs=${equipment.id}`" class="primary"
            >Search with {{ equipment.name.toLowerCase() }}</a
          >
          <a
            v-if="kitchenShopNow()"
            :href="equipmentHref(kitchenShopNow()!, equipment.id)"
            class="secondary"
            rel="sponsored noopener"
            >Shop at {{ kitchenShopNow()!.label }}</a
          >
        </template>
      </PageBand>

      <!-- One column where there are no recipes to be beside. -->
      <div
        class="source-layout"
        :class="{ 'no-aside': !hasAside || equipment.assumed || !equipment.family_total }"
      >
        <div class="source-main">
          <section
            v-if="!equipment.assumed && equipment.family_total"
            class="item-recipes"
            aria-labelledby="recipes-title"
          >
            <div class="recipes-head">
              <h2 id="recipes-title">{{ heading }}</h2>
              <div class="table-controls recipes-controls">
                <label v-if="hasNarrower" class="check"
                  ><input v-model="exact" type="checkbox" @change="list()" /> Only this exact
                  thing</label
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
            <ul v-if="equipment.recipes.length" class="index-list">
              <IndexRow
                v-for="r in equipment.recipes"
                :key="r.id"
                :href="`/recipes/${r.id}`"
                :title="r.title"
                :pages="r.pages"
                :color="coverColor(r.source_title, r.cover_color)"
              >
                <template #where>
                  <a :href="`/sources/${r.source_id}`">{{ r.source_title }}</a
                  ><template v-if="aboutIt(r)"> · {{ aboutIt(r) }}</template>
                  <!-- A need that only says the page's own name again isn't
                       said again. -->
                  <span v-if="r.line && !sameName(r.line)" class="as-written">
                    · as listed: {{ r.line }}</span
                  >
                </template>
              </IndexRow>
            </ul>
            <p v-else-if="filter.trim()" class="status">
              No recipe here matches “{{ filter.trim() }}”.
            </p>
            <p v-else class="status">No recipe lists exactly this.</p>
            <p v-if="listFailed" class="error" role="alert">
              The recipes couldn't be loaded. Try again.
            </p>
            <div v-if="equipment.recipes.length < equipment.listed_total" class="recipes-foot">
              <p class="status">
                Showing {{ equipment.recipes.length.toLocaleString() }} of
                {{ equipment.listed_total.toLocaleString() }}
              </p>
              <p>
                <button type="button" class="secondary" :disabled="loading" @click="list(true)">
                  Show more
                </button>
              </p>
            </div>
          </section>
        </div>

        <!-- As an ingredient's page: a part with nothing to say isn't there. -->
        <aside v-if="hasAside" class="source-aside">
          <section v-if="equipment.counts_as.length">
            <h2>Counts as</h2>
            <ul class="band-chips on-page">
              <li v-for="c in equipment.counts_as" :key="c.id">
                <a :href="`/equipment/${c.id}`"><span class="band-chip">{{ c.name }}</span></a>
              </li>
            </ul>
          </section>
          <section v-if="equipment.includes.length">
            <h2>Includes</h2>
            <ul class="band-chips on-page">
              <li v-for="c in equipment.includes" :key="c.id">
                <a :href="`/equipment/${c.id}`"><span class="band-chip">{{ c.name }}</span></a>
              </li>
            </ul>
          </section>
          <section v-if="equipment.aliases.length">
            <h2>Also called</h2>
            <p>
              <template v-for="(a, i) in equipment.aliases" :key="a.id"
                ><template v-if="i > 0"> · </template>{{ a.name }}</template
              >
            </p>
          </section>

          <!-- Each leads to a search for what needs the two. -->
          <section v-if="equipment.most_with.length" class="most-with">
            <h2>Most often with</h2>
            <ul class="asks-rows">
              <li v-for="w in equipment.most_with" :key="w.id">
                <a :href="`/search?needs=${equipment.id}&needs=${w.id}`" class="asks-name">{{
                  w.name
                }}</a>
                <span class="asks-dots" aria-hidden="true"></span>
                <!-- The dots say nothing aloud: a colon does, between the two. -->
                <span class="asks-count"
                  ><span class="visually-hidden">: </span>{{ counted(w.recipes) }}</span
                >
              </li>
            </ul>
          </section>

          <!-- The spec: the disclosure "on the equipment page, worded as the
               ingredient one is". -->
          <p v-if="!equipment.assumed && kitchenShopNow()" class="commission muted">
            OpenLarder may earn a commission from this Shop link.
            <template v-if="kitchenShopNow()?.note">{{ kitchenShopNow()!.note }}{{ " " }}</template>
            <a href="/terms#commissions">How this works</a>
          </p>
        </aside>
      </div>

      <!-- Under both columns, so that on a phone what's beside the recipes
           comes straight after them. -->
      <div class="item-more">
        <section v-if="user?.may_edit" class="fix-ingredient source-section">
          <h2>Fix this equipment</h2>
          <p v-if="error" class="error" role="alert">
            {{ error }}
            <template v-if="taken">
              <button type="button" class="secondary small" :disabled="busy" @click="merge(taken)">
                Merge into “{{ taken.name }}”
              </button>
            </template>
          </p>

          <form class="isbn-form" @submit.prevent="rename">
            <label for="equipment-name">Name</label>
            <div class="row">
              <input id="equipment-name" v-model="newName" required autocomplete="off" />
              <button
                type="submit"
                class="primary"
                :disabled="busy || newName.trim() === equipment.name"
              >
                Rename
              </button>
            </div>
          </form>

          <EquipmentPicker
            input-id="merge-into"
            label="Merge into another piece of equipment"
            placeholder="the one to keep"
            :exclude="[equipment.id]"
            :disabled="busy"
            @pick="merge"
          />

          <h3>What it counts as</h3>
          <p class="status">
            Having a thing covers a recipe that needs anything it counts as: a stand mixer counts as
            a mixer. It can count as more than one.
          </p>
          <p v-if="equipment.counts_as.length" class="status">
            Counts as now:
            <template v-for="c in equipment.counts_as" :key="c.id">
              <span class="with-remove"
                >{{ c.name }}
                <button
                  type="button"
                  class="remove"
                  :disabled="busy"
                  :aria-label="`Stop counting it as ${c.name}`"
                  @click="change(() => stopCountingAs(equipment!.id, c.id))"
                >
                  ×
                </button>
              </span>
            </template>
          </p>
          <EquipmentPicker
            input-id="counts-as"
            :label="equipment.counts_as.length ? 'Count it as something else too' : 'Count it as'"
            placeholder="mixer"
            :exclude="[equipment.id, ...equipment.counts_as.map((c) => c.id)]"
            :disabled="busy"
            @pick="(p) => change(() => countAs(equipment!.id, p.id))"
          />
          <EquipmentPicker
            input-id="includes"
            label="Add something that counts as this"
            placeholder="stand mixer"
            :exclude="[
              equipment.id,
              ...equipment.includes.map((c) => c.id),
              ...equipment.counts_as.map((c) => c.id),
            ]"
            :disabled="busy"
            @pick="(c) => change(() => countAs(c.id, equipment!.id))"
          />
          <p v-if="equipment.includes.length" class="status">
            Includes now:
            <template v-for="c in equipment.includes" :key="c.id">
              <span class="with-remove"
                >{{ c.name }}
                <button
                  type="button"
                  class="remove"
                  :disabled="busy"
                  :aria-label="`Stop counting ${c.name} as this`"
                  @click="change(() => stopCountingAs(c.id, equipment!.id))"
                >
                  ×
                </button>
              </span>
            </template>
          </p>

          <h3>What it's also called</h3>
          <p class="status">A name typed for a recipe finds it by any of these.</p>
          <p v-if="equipment.aliases.length" class="status">
            Also called now:
            <template v-for="a in equipment.aliases" :key="a.id">
              <span class="with-remove"
                >{{ a.name }}
                <button
                  type="button"
                  class="remove"
                  :disabled="busy"
                  :aria-label="`Stop calling it ${a.name}`"
                  @click="removeAlias(a)"
                >
                  ×
                </button>
              </span>
            </template>
          </p>
          <form class="isbn-form" @submit.prevent="alsoCall">
            <label for="other-name">Another name for it</label>
            <div class="row">
              <input id="other-name" v-model="otherName" autocomplete="off" placeholder="stick blender" />
              <button type="submit" class="secondary" :disabled="busy || !otherName.trim()">
                Add the name
              </button>
            </div>
          </form>

          <!-- What any kitchen has is never shopped for: it has no link. -->
          <template v-if="!equipment.assumed">
            <h3>What Shop links search for</h3>
            <p class="status">
              A Shop link searches the kitchen shop for the thing's name. Say something else when the
              name isn't what's sold: “enameled dutch oven” for Dutch oven. Empty, it's the name
              again.
            </p>
            <form class="isbn-form" @submit.prevent="saveTerm">
              <label for="shopping-term">Search for</label>
              <div class="row">
                <input
                  id="shopping-term"
                  v-model="term"
                  autocomplete="off"
                  maxlength="200"
                  :placeholder="equipment.name"
                />
                <button
                  type="submit"
                  class="secondary"
                  :disabled="busy || term.trim() === (equipment.shopping_term ?? '')"
                >
                  Save
                </button>
              </div>
            </form>
          </template>

          <h3>Whether any kitchen has it</h3>
          <p v-if="equipment.assumed" class="status">
            Expected in any kitchen, so it can't be put on a recipe.
          </p>
          <p v-else class="status">
            A recipe can list it. What any kitchen has (a knife, a mixing bowl) is never listed.
          </p>
          <p>
            <button
              id="any-kitchen"
              type="button"
              class="secondary small"
              :disabled="busy"
              @click="change(() => setAssumed(equipment!.id, !equipment!.assumed))"
            >
              {{ equipment.assumed ? "Let recipes list it" : "Mark as expected in any kitchen" }}
            </button>
          </p>

          <p v-if="equipment.total === 0 && !equipment.includes.length">
            <button id="delete-equipment" type="button" class="secondary small" @click="remove">
              Delete this equipment
            </button>
          </p>
        </section>
        <!-- As an ingredient's page has (Ray, 2026-11-16: treated the same). -->
        <ReportButton kind="equipment" :id="id" />
        <HistoryPanel kind="equipment" :id="id" :can-revert="!!user?.may_edit" />
      </div>
    </template>
  </article>
</template>
