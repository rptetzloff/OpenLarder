<script setup lang="ts">
import Crumbs from "../components/Crumbs.vue";
import SignInLink from "../components/SignInLink.vue";
import { computed, ref, watch } from "vue";
import AdminBar from "../components/AdminBar.vue";
import FilterChoice from "../components/FilterChoice.vue";
import SuggestionItem from "../components/SuggestionItem.vue";
import {
  acceptAllergens,
  acceptCapitals,
  fetchSuggestions,
  KIND_LABELS,
  type Suggestion,
  type SuggestionPage,
  suggestAllergens,
  suggestEquipment,
  suggestFamilies,
  suggestTitles,
} from "../suggestions";
import type { Me } from "../me";

// What local models suggest, for an admin to accept or dismiss.
const props = defineProps<{ user: Me | null | undefined }>();
document.title = "Suggestions · OpenLarder";

const state = ref<"open" | "decided">("open");
const kind = ref("");
const capitalsKind = computed(() => kind.value === "title_case" || kind.value === "subtitle_case");
const page = ref<SuggestionPage | null>(null);
const items = ref<Suggestion[]>([]);
const failed = ref(false);
const loading = ref(false);
const allowed = computed(() => !!props.user?.may_edit);
const openTotal = computed(() =>
  Object.values(page.value?.open_by_kind ?? {}).reduce((a, b) => a + b, 0),
);
// The kinds worth a button: those with open suggestions, and the one chosen.
const kindChoices = computed(() =>
  Object.keys(KIND_LABELS).filter(
    (k) => (page.value?.open_by_kind[k] ?? 0) > 0 || k === kind.value || state.value !== "open",
  ),
);
// To choose among: buttons, or on a phone one select.
const kindOptions = computed(() => [
  { value: "", label: "Any kind" },
  ...kindChoices.value.map((k) => ({
    value: k,
    label: KIND_LABELS[k],
    count: state.value === "open" ? (page.value?.open_by_kind[k] ?? 0).toLocaleString() : undefined,
  })),
]);

async function load(more = false) {
  loading.value = true;
  failed.value = false;
  try {
    const next = await fetchSuggestions({
      state: state.value,
      kind: kind.value || undefined,
      offset: more ? items.value.length : 0,
    });
    page.value = next;
    items.value = more ? [...items.value, ...next.suggestions] : next.suggestions;
  } catch {
    failed.value = true;
  } finally {
    loading.value = false;
  }
}

// Allergens: suggested from names by an administrator, and the likely
// ones shown accepted at once.
const busy = ref(false);
const note = ref("");
const actionError = ref("");
const likelyShown = computed(() =>
  items.value.filter(
    (s) =>
      s.kind === "allergen" && s.status === "open" && s.actionable && s.certainty === "likely",
  ),
);

// Capitals suggestions shown, for accepting the page at once once it's been
// looked over. *Ray, 2026-12-07.*
const capitalsShown = computed(() =>
  items.value.filter(
    (s) =>
      (s.kind === "title_case" || s.kind === "subtitle_case") &&
      s.status === "open" &&
      s.actionable,
  ),
);

async function acceptAllCapitals() {
  const shown = capitalsShown.value;
  if (!shown.length) return;
  const what = shown.length === 1 ? "the capitals suggestion" : `all ${shown.length} capitals suggestions`;
  if (!confirm(`Accept ${what} shown?`)) return;
  busy.value = true;
  note.value = actionError.value = "";
  try {
    const { done, skipped } = await acceptCapitals(shown.map((s) => s.id));
    note.value = `Accepted ${done.toLocaleString()}${skipped ? `; ${skipped} couldn't be` : ""}.`;
    await load();
  } catch (e) {
    actionError.value = e instanceof Error ? e.message : String(e);
  } finally {
    busy.value = false;
  }
}

async function runTitles() {
  busy.value = true;
  note.value = actionError.value = "";
  try {
    const n = await suggestTitles();
    note.value =
      n === 0
        ? "Nothing new to suggest."
        : `${n.toLocaleString()} new title ${n === 1 ? "suggestion" : "suggestions"}.`;
    kind.value = "";
    await load();
  } catch (e) {
    actionError.value = e instanceof Error ? e.message : String(e);
  } finally {
    busy.value = false;
  }
}

async function runEquipment() {
  busy.value = true;
  note.value = actionError.value = "";
  try {
    const n = await suggestEquipment();
    note.value =
      n === 0
        ? "Nothing new to suggest."
        : `${n.toLocaleString()} new equipment ${n === 1 ? "suggestion" : "suggestions"}.`;
    kind.value = n ? "equipment" : "";
    await load();
  } catch (e) {
    actionError.value = e instanceof Error ? e.message : String(e);
  } finally {
    busy.value = false;
  }
}

async function runAllergens() {
  busy.value = true;
  note.value = actionError.value = "";
  try {
    const n = await suggestAllergens();
    note.value =
      n === 0
        ? "Nothing new to suggest."
        : `${n.toLocaleString()} new allergen ${n === 1 ? "suggestion" : "suggestions"}.`;
    kind.value = "allergen";
    await load();
  } catch (e) {
    actionError.value = e instanceof Error ? e.message : String(e);
  } finally {
    busy.value = false;
  }
}

async function acceptLikely() {
  const shown = likelyShown.value;
  if (!shown.length) return;
  const what = shown.length === 1 ? "the likely allergen suggestion" : `the ${shown.length} likely allergen suggestions`;
  if (!confirm(`Accept ${what} shown?`)) return;
  busy.value = true;
  note.value = actionError.value = "";
  try {
    const { done, skipped } = await acceptAllergens(shown.map((s) => s.id));
    note.value = `Accepted ${done.toLocaleString()}${skipped ? `; ${skipped} couldn't be` : ""}.`;
    await load();
  } catch (e) {
    actionError.value = e instanceof Error ? e.message : String(e);
  } finally {
    busy.value = false;
  }
}

async function runFamilies() {
  busy.value = true;
  note.value = actionError.value = "";
  try {
    const n = await suggestFamilies();
    note.value =
      n === 0
        ? "Nothing new to suggest."
        : `${n.toLocaleString()} new “counts as” ${n === 1 ? "suggestion" : "suggestions"}.`;
    kind.value = n ? "parent" : "";
    await load();
  } catch (e) {
    actionError.value = e instanceof Error ? e.message : String(e);
  } finally {
    busy.value = false;
  }
}

// A source's equipment suggestions, or a family's, accepted together: say
// how many, and load again, since they aren't all on the page.
async function together(done: number) {
  note.value = `Accepted ${done.toLocaleString()}.`;
  actionError.value = "";
  await load();
}

function decided(updated: Suggestion) {
  // Stays in place, marked, until the next load; the counts follow now.
  items.value = items.value.map((s) => (s.id === updated.id ? updated : s));
  if (page.value?.open_by_kind[updated.kind]) page.value.open_by_kind[updated.kind]--;
}

watch([state, kind], () => load());
// Who's signed in arrives after the page mounts, so load once it says yes.
watch(allowed, (yes) => {
  if (yes && !page.value) load();
}, { immediate: true });
</script>

<template>
  <AdminBar v-if="user?.may_edit" :user="user" current="/admin/suggestions" />
  <article class="wide">
    <Crumbs :trail="[{ href: '/admin', label: 'Admin' }]" />
    <div class="list-head">
      <h1>Suggestions</h1>
      <p class="muted">
        A local model compared ingredients that look alike, and read recipes for the tags they
        could have, and suggests what to do. Rules read names and titles, and suggest allergens,
        title fixes, equipment and which ingredients count as another.
      </p>
    </div>
    <p v-if="!user" class="status"><SignInLink /> to see suggestions.</p>
    <p v-else-if="!allowed" class="status">This is for moderators.</p>
    <template v-else>
      <div class="list-filters">
        <div class="kind-filter" role="group" aria-label="Show">
          <button type="button" class="secondary small" :aria-pressed="state === 'open'" @click="state = 'open'">
            Open <span class="count">{{ openTotal.toLocaleString() }}</span>
          </button>
          <button
            type="button"
            class="secondary small"
            :aria-pressed="state === 'decided'"
            @click="state = 'decided'"
          >
            Decided
          </button>
        </div>
        <FilterChoice
          v-if="kindChoices.length"
          id="suggestion-kind"
          v-model="kind"
          label="Kind"
          :options="kindOptions"
          @again="kind = ''"
        />
      </div>
      <div
        v-if="
          user.may_run ||
          (kind === 'allergen' && likelyShown.length) ||
          (capitalsKind && state === 'open' && capitalsShown.length)
        "
        class="row-actions"
      >
        <button
          v-if="user.may_run"
          type="button"
          class="secondary small"
          :disabled="busy"
          @click="runAllergens"
        >
          Suggest allergens
        </button>
        <button
          v-if="user.may_run"
          type="button"
          class="secondary small"
          :disabled="busy"
          @click="runTitles"
        >
          Suggest title fixes
        </button>
        <button
          v-if="user.may_run"
          type="button"
          class="secondary small"
          :disabled="busy"
          @click="runEquipment"
        >
          Suggest equipment
        </button>
        <button
          v-if="user.may_run"
          type="button"
          class="secondary small"
          :disabled="busy"
          @click="runFamilies"
        >
          Suggest ingredient families
        </button>
        <button
          v-if="kind === 'allergen' && state === 'open' && likelyShown.length"
          type="button"
          class="primary small"
          :disabled="busy"
          @click="acceptLikely"
        >
          {{
            likelyShown.length === 1
              ? "Accept the likely one shown"
              : `Accept the ${likelyShown.length} likely ones shown`
          }}
        </button>
        <!-- Only with the list kept to capitals, so what's accepted is all
             of what's on the page, and nothing else is. -->
        <button
          v-if="capitalsKind && state === 'open' && capitalsShown.length"
          type="button"
          class="primary small"
          :disabled="busy"
          @click="acceptAllCapitals"
        >
          {{
            capitalsShown.length === 1
              ? "Accept the one shown"
              : `Accept all ${capitalsShown.length} shown`
          }}
        </button>
      </div>
      <details class="how">
        <summary>How this works</summary>
        <p>
          Accepting does it as if you'd done it by hand; a merged name stays as another name for
          the one kept, so lines written that way still find it. Those the model is certain of
          come first, then those it thinks likely, each with the closest pairs first.
        </p>
        <p>
          Allergens are suggested from ingredients' names (“butter”: contains milk), and accepting
          one records it on the ingredient, under the crowdsourced notice. Check each: a name can
          mislead.
        </p>
        <p>
          A book's title or subtitle that looks to be in sentence case, or a title that looks to
          have lost an apostrophe, is suggested with the change: every word capitalized but the
          articles, conjunctions and prepositions inside it. Accepting changes the title or
          subtitle; dismiss one that's styled that way on purpose, and it isn't suggested for that
          book again. With the list kept to title or subtitle capitals, the page shown can be
          accepted at once, once you've looked it over.
        </p>
        <p>
          A book's title from ISBNdb is shown on its pages at once where it's plainly ours with
          better capitals or punctuation. One that isn't plainly ours (it may be another book), or
          that runs its subtitle on with nothing between, is suggested here instead. Accepting shows
          ISBNdb's on the book's pages; ours stays as it is, and is what the API and the data
          downloads have. Dismissed, it isn't suggested again while ISBNdb says the same.
        </p>
        <p>
          An author ISBNdb names that a book's credits don't is suggested here too, from
          “Suggest title fixes” and whenever ISBNdb is asked about a book. A name that's one of
          ours written another way (a middle initial, letters after it) isn't. Accepting shows the
          name after ours on the book's pages, as ISBNdb gives it, with no role; the credits stay
          as they are, and are what the API and the data downloads have. Dismissed, it isn't
          suggested for that book again. A moderator can stop showing one from the book's edit
          form.
        </p>
        <p>
          A printed edition ISBNdb lists for a book that isn't here is suggested too: eBooks aren't,
          having no page numbers. Nothing checks it's the same book, so look at the ISBN before
          accepting: a revised edition, or one with another title, has its own. Accepting adds an
          edition with that ISBN alone; ISBNdb is then asked about it, as for one added by hand.
          Dismissed, it isn't suggested for that book again.
        </p>
        <p>
          A cuisine or diet is suggested for a book when the subjects ISBNdb files it under name
          one of our tags (“Cooking, Thai”: Thai). A tag on a book is on every recipe in it, and
          ISBNdb's subjects are sometimes wrong, so check the book before accepting. Accepting tags
          the book, as Edit tags on its page would. Dismissed, it isn't suggested for that book
          again.
        </p>
        <p>
          Equipment is suggested for a recipe with none recorded, from its title (“gelato”: an ice
          cream maker), its tags and its book. Accepting adds it to what the recipe needs, and
          leaves the recipe saying that may not be all. Check each: a grilled cheese needs no grill.
          Dismissed, it isn't suggested for that recipe again. One that comes from the recipe's
          source (a book about slow cookers) can be accepted for all of that source's recipes at
          once.
        </p>
        <p>
          An ingredient is suggested to count as another where its name ends with the other's and
          the other is one of the families listed for it (“Goat Cheese”: cheese), so a search for
          cheese finds it. Only those families: almond butter isn't butter, and nothing says it
          is. A family was looked at whole before it was listed, so its suggestions can be
          accepted together; one that counts as something else by then is left for you.
        </p>
      </details>
      <p v-if="note" class="status" role="status">{{ note }}</p>
      <p v-if="actionError" class="error" role="alert">{{ actionError }}</p>
      <p v-if="failed" role="alert">The suggestions couldn't be loaded. Try reloading the page.</p>
      <p v-else-if="!page" class="status">Loading…</p>
      <p v-else-if="items.length === 0" class="status">
        {{ state === "open" ? "No open suggestions." : "None decided yet." }}
      </p>
      <ul v-else class="suggestion-cards">
        <SuggestionItem
          v-for="s in items"
          :key="s.id"
          :suggestion="s"
          @decided="decided"
          @together="together"
        />
      </ul>
      <button
        v-if="page && items.length < page.total"
        type="button"
        class="secondary show-more"
        :disabled="loading"
        @click="load(true)"
      >
        Show more ({{ (page.total - items.length).toLocaleString() }} left)
      </button>
    </template>
  </article>
</template>
