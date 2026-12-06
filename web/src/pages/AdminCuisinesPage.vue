<script setup lang="ts">
import Crumbs from "../components/Crumbs.vue";
// Cuisines, for moderators (*Ray, 2026-12-06: each cuisine names its
// countries, set by moderators; a regional one several*): the countries a
// book tagged with each goes on, on a map of someone's cookbooks. Added by a
// choice of country and taken off by a button beside each; what each change
// did is said for a screen reader.
import { computed, onMounted, reactive, ref } from "vue";
import AdminBar from "../components/AdminBar.vue";
import { type Country, type Cuisine, listCountries, listCuisines, setCountries } from "../cuisines";
import type { Me } from "../me";

const props = defineProps<{ user: Me | null | undefined }>();
document.title = "Cuisines · Admin · OpenLarder";

const cuisines = ref<Cuisine[] | null>(null);
const countries = ref<Country[]>([]);
const failed = ref(false);
const busy = ref(false);
const error = ref("");
const said = ref("");
// The country chosen to add, by cuisine.
const adding = reactive<Record<string, string>>({});
const allowed = computed(() => !!props.user?.may_edit);

onMounted(async () => {
  try {
    [cuisines.value, countries.value] = await Promise.all([listCuisines(), listCountries()]);
    // Nothing chosen yet: "Choose a country", not a blank choice.
    for (const c of cuisines.value) adding[c.id] = "";
  } catch {
    failed.value = true;
  }
});

// The countries it hasn't got, to choose from.
const others = (c: Cuisine) =>
  countries.value.filter((k) => !c.countries.some((has) => has.code === k.code));

async function change(c: Cuisine, codes: string[], done: string) {
  busy.value = true;
  error.value = "";
  try {
    const now = await setCountries(c.id, codes);
    cuisines.value = (cuisines.value ?? []).map((x) => (x.id === now.id ? now : x));
    said.value = done;
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
    said.value = "";
  } finally {
    busy.value = false;
  }
}

function add(c: Cuisine) {
  const code = adding[c.id];
  const country = countries.value.find((k) => k.code === code);
  if (!country) {
    error.value = `Choose a country to add to ${c.name}.`;
    return;
  }
  adding[c.id] = "";
  change(c, [...c.countries.map((k) => k.code), code], `${country.name} added to ${c.name}.`);
}

function remove(c: Cuisine, country: Country) {
  change(
    c,
    c.countries.filter((k) => k.code !== country.code).map((k) => k.code),
    `${country.name} taken off ${c.name}.`,
  );
}
</script>

<template>
  <AdminBar v-if="user?.may_edit" :user="user" current="/admin/cuisines" />
  <article class="wide">
    <Crumbs :trail="[{ href: '/admin', label: 'Admin' }]" />
    <div class="list-head">
      <h1>Cuisines</h1>
      <p class="muted">
        The countries each cuisine is from. A cookbook tagged with a cuisine goes on each of its
        countries, on a map of someone's cookbooks.
      </p>
    </div>
    <p v-if="!allowed" class="status">This is for moderators.</p>
    <template v-else>
      <p v-if="failed" role="alert">The cuisines couldn't be loaded. Try reloading the page.</p>
      <p v-else-if="!cuisines" class="status">Loading…</p>
      <template v-else>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <p class="visually-hidden" role="status">{{ said }}</p>
        <ul class="cuisines-admin">
          <li v-for="c in cuisines" :key="c.id">
            <h2 :id="`cuisine-${c.id}`" class="cuisine-name">{{ c.name }}</h2>
            <ul class="cuisine-countries" :aria-labelledby="`cuisine-${c.id}`">
              <li v-for="k in c.countries" :key="k.code" class="chip">
                {{ k.name }}
                <button
                  type="button"
                  class="link remove-country"
                  :disabled="busy"
                  :aria-label="`Take ${k.name} off ${c.name}`"
                  @click="remove(c, k)"
                >
                  <span aria-hidden="true">×</span>
                </button>
              </li>
              <li v-if="!c.countries.length" class="muted">
                No countries: its books aren't on the map.
              </li>
            </ul>
            <form class="add-country" @submit.prevent="add(c)">
              <label :for="`add-${c.id}`" class="visually-hidden">A country to add to {{ c.name }}</label>
              <select :id="`add-${c.id}`" v-model="adding[c.id]">
                <option value="">Choose a country</option>
                <option v-for="k in others(c)" :key="k.code" :value="k.code">{{ k.name }}</option>
              </select>
              <button type="submit" class="secondary small" :disabled="busy">
                Add<span class="visually-hidden"> to {{ c.name }}</span>
              </button>
            </form>
          </li>
        </ul>
      </template>
    </template>
  </article>
</template>

<style scoped>
.cuisines-admin {
  list-style: none;
  margin: 1.5rem 0 0;
  padding: 0;
}
.cuisines-admin > li {
  padding: 1rem 0;
  border-top: 1px solid var(--line);
}
.cuisine-name {
  margin: 0 0 0.5rem;
  font-size: var(--text-lg, 1.125rem);
}
.cuisine-countries {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  list-style: none;
  margin: 0 0 0.75rem;
  padding: 0;
}
.cuisine-countries .chip {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
}
.remove-country {
  min-width: 1.75rem;
  min-height: 1.75rem;
  font-size: 1.125rem;
  line-height: 1;
}
.add-country {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  align-items: center;
}
/* Its Add beside it, on a phone too: it was under the choice, which was as
   wide as its longest country's name ("South Georgia and the Islands")
   until min-width let it be narrower. */
.add-country select {
  flex: 1 1 12rem;
  min-width: 0;
  max-width: 20rem;
  font: inherit;
  padding: 0.375rem 0.625rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg);
  color: var(--fg);
}
</style>
