<script setup lang="ts">
// Suggesting a cuisine for a book, for anyone signed in who can't tag it
// themselves (*Ray, 2026-12-06: "I have a book that is moroccan for
// example"*): typed as a cuisine or a country ("morocco" is Moroccan), and
// waiting for a moderator in Review. The choices offered are the cuisines
// there are and the countries; anything else can be typed too.
import { ref } from "vue";
import { mySuggested, suggestCuisine } from "../cuisineSuggestions";
import { type Country, listCountries, listCuisines } from "../cuisines";

const props = defineProps<{ sourceId: string }>();

const loaded = ref(false);
const names = ref<string[]>([]);
const waiting = ref<string[]>([]);
const typed = ref("");
const busy = ref(false);
const error = ref("");
const said = ref("");

async function toggled(e: Event) {
  if (!(e.target as HTMLDetailsElement).open || loaded.value) return;
  try {
    const [cuisines, countries, mine] = await Promise.all([
      listCuisines(),
      listCountries(),
      mySuggested(props.sourceId),
    ]);
    names.value = [...cuisines.map((c) => c.name), ...countries.map((k: Country) => k.name)];
    waiting.value = mine;
    loaded.value = true;
  } catch (err) {
    error.value = err instanceof Error ? err.message : String(err);
  }
}

async function submit() {
  busy.value = true;
  error.value = "";
  said.value = "";
  try {
    const done = await suggestCuisine(props.sourceId, typed.value);
    waiting.value = [...waiting.value, done.name];
    said.value = `${done.name} suggested. A moderator will look at it.`;
    typed.value = "";
  } catch (err) {
    error.value = err instanceof Error ? err.message : String(err);
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <details class="add-panel cuisine-suggest" @toggle="toggled">
    <summary>Suggest a cuisine</summary>
    <form @submit.prevent="submit">
      <label :for="`cuisine-typed-${sourceId}`">A cuisine, or a country</label>
      <p :id="`cuisine-typed-help-${sourceId}`" class="help">
        A country is taken as its cuisine: Morocco is Moroccan. A moderator looks at it before
        it's on the book.
      </p>
      <div class="row-actions">
        <input
          :id="`cuisine-typed-${sourceId}`"
          v-model="typed"
          :list="`cuisine-names-${sourceId}`"
          :aria-describedby="`cuisine-typed-help-${sourceId}`"
          autocomplete="off"
          maxlength="60"
          placeholder="Moroccan"
          required
        />
        <datalist :id="`cuisine-names-${sourceId}`">
          <option v-for="n in names" :key="n" :value="n"></option>
        </datalist>
        <button type="submit" class="secondary small" :disabled="busy">Suggest</button>
      </div>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <p class="status" role="status">{{ said }}</p>
      <p v-if="waiting.length" class="help suggested-cuisines">
        Waiting for a moderator: {{ waiting.join(", ") }}.
      </p>
    </form>
  </details>
</template>
