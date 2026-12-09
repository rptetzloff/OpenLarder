<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import {
  list,
  loadAllergens,
  notice,
  setAllergens,
  STATUS_WORDS,
  type Status,
} from "../allergens";
import type { Ingredient } from "../ingredients";

// What an ingredient records about allergens, or inherits from a broader
// one; moderators record them here (allergens.py). Crowdsourced, so the
// notice is always beside them.
const props = defineProps<{ ingredient: Ingredient; canEdit: boolean }>();
const emit = defineEmits<{ changed: [] }>();

const editing = ref(false);
// Allergen: its own status, or "" for nothing recorded here.
const chosen = ref<Record<string, Status | "">>({});
const saving = ref(false);
const error = ref("");

onMounted(loadAllergens);

const own = computed(() => props.ingredient.allergens.filter((a) => !a.inherited));
const inherited = computed(() =>
  Object.fromEntries(
    props.ingredient.allergens.filter((a) => a.inherited).map((a) => [a.key, a]),
  ),
);

function start() {
  chosen.value = Object.fromEntries(
    (list.value ?? []).map((a) => [a.key, own.value.find((o) => o.key === a.key)?.status ?? ""]),
  );
  error.value = "";
  editing.value = true;
}

async function save() {
  saving.value = true;
  error.value = "";
  try {
    const statuses = Object.fromEntries(
      Object.entries(chosen.value).filter(([, s]) => s !== ""),
    ) as Record<string, Status>;
    await setAllergens(props.ingredient.id, statuses);
    editing.value = false;
    emit("changed");
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    saving.value = false;
  }
}

function inheritedWords(key: string): string {
  const a = inherited.value[key];
  if (!a) return "None";
  const from = a.inherited_from ? ` from ${a.inherited_from.name}` : " from an ingredient it counts as";
  return `${STATUS_WORDS[a.status]}${from}`;
}
</script>

<template>
  <section
    v-if="canEdit || ingredient.allergens.length"
    class="source-section ingredient-allergens"
    aria-labelledby="allergens-title"
  >
    <div class="table-head">
      <h2 id="allergens-title">Allergens, meat and alcohol</h2>
      <button v-if="canEdit && !editing && list?.length" type="button" class="secondary small" @click="start">
        {{ own.length ? "Change" : "+ Record" }}
      </button>
    </div>
    <!-- With nothing recorded there's nothing for the notice to qualify:
         it's folded away (Ray's round 4 list, B10, 2026-11-14: nine lines
         on a phone above an empty list). Beside anything recorded it stays
         in view, which is where it matters. -->
    <details v-if="!ingredient.allergens.length && !editing" class="how">
      <summary>How this works</summary>
      <p class="allergen-notice">{{ notice }}</p>
    </details>
    <p v-else class="allergen-notice">{{ notice }}</p>
    <template v-if="!editing">
      <ul v-if="ingredient.allergens.length" class="allergen-list">
        <li v-for="a in ingredient.allergens" :key="a.key">
          <strong>{{ STATUS_WORDS[a.status] }} {{ a.label.toLowerCase() }}</strong>
          <span v-if="a.inherited" class="muted">
            · as
            <a v-if="a.inherited_from" :href="`/ingredients/${a.inherited_from.id}`">{{
              a.inherited_from.name
            }}</a>
            <template v-else>an ingredient it counts as</template>
            records</span
          >
        </li>
      </ul>
      <p v-else class="status">Nothing recorded yet.</p>
    </template>

    <form v-else class="allergens-form" @submit.prevent="save">
      <p class="muted">
        What {{ ingredient.name.toLowerCase() }} records itself. Ingredients that count as it
        inherit it; “Doesn't contain” overrides what an ingredient it counts as records.
      </p>
      <table class="allergen-table">
        <thead>
          <tr>
            <th scope="col">Allergen, meat or alcohol</th>
            <th scope="col">Here</th>
            <th scope="col">Inherited</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="a in list" :key="a.key">
            <th scope="row">
              <label :for="`allergen-${a.key}`">{{ a.label }}</label>
            </th>
            <td>
              <select :id="`allergen-${a.key}`" v-model="chosen[a.key]">
                <option value="">Not recorded here</option>
                <option value="contains">Contains</option>
                <option value="may_contain">May contain</option>
                <option value="free">Doesn't contain</option>
              </select>
            </td>
            <td class="muted"><span class="cell-label">Inherited: </span>{{ inheritedWords(a.key) }}</td>
          </tr>
        </tbody>
      </table>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <div class="actions">
        <button type="submit" class="primary" :disabled="saving">
          {{ saving ? "Saving…" : "Save" }}
        </button>
        <button type="button" class="secondary" :disabled="saving" @click="editing = false">
          Cancel
        </button>
      </div>
    </form>
  </section>
</template>

<style scoped>
.allergen-list {
  list-style: none;
  padding: 0;
  margin: 0;
  display: grid;
  gap: 0.3rem;
}
.allergen-table {
  border-collapse: collapse;
  margin: 0 0 1rem;
  width: 100%;
  max-width: 40rem;
}
.allergen-table th,
.allergen-table td {
  text-align: left;
  padding: 0.3rem 0.75rem 0.3rem 0;
  vertical-align: middle;
}
.allergen-table tbody th {
  font-weight: 400;
}
.allergen-table select {
  font: inherit;
  padding: 0.25rem 0.4rem;
  border: 1px solid var(--border);
  border-radius: 6px;
  background: var(--bg);
  color: var(--fg);
  max-width: 100%;
}
.actions {
  display: flex;
  gap: 0.75rem;
}
/* Three columns have no room beside the recipes, where this is (19rem),
   nor on a phone: at 360px "Inherited" was three lines of three letters.
   Each allergen is a row of its own: its name, then its choice with
   what's inherited beside it, or under it. */
.allergen-table,
.allergen-table tbody {
  display: block;
}
.allergen-table thead {
  display: none;
}
.allergen-table tr {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.25rem 0.75rem;
  padding: 0.5rem 0;
  border-bottom: 1px solid var(--line);
}
.allergen-table th,
.allergen-table td {
  padding: 0;
}
.allergen-table tbody th {
  flex-basis: 100%;
  font-weight: 600;
}
.allergen-table select {
  min-height: 2.75rem;
}
/* What a column's heading said, now that the columns are gone. */
.allergen-table .cell-label {
  display: inline;
  color: var(--muted);
}
</style>
