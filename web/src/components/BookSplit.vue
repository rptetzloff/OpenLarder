<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { type Edition, type SplitPlan, splitBook, splitPlan } from "../books";

// Splitting editions off into a book of their own (book_split.py), for
// moderators: where Open Library has put two books under one work, and the
// second arrived as an edition of the first (*Ray, 2026-12-06*). Check the
// editions, see what goes, choose for each recipe printed in both whether
// it goes or stays (*Ray: the moderator chooses, one by one*), name the
// new book, split. Merging it back undoes it.
const props = defineProps<{ id: string; title: string; editions: Edition[] }>();

const going = ref<string[]>([]);
const plan = ref<SplitPlan | null>(null);
const moving = ref<string[]>([]);
const newTitle = ref("");
const error = ref("");
const busy = ref(false);
let asked = 0;

const label = (e: Edition) =>
  [e.title ?? props.title, e.published_year, e.publisher, e.isbn13].filter(Boolean).join(" · ");
const plural = (n: number, one: string, many: string) => `${n.toLocaleString()} ${n === 1 ? one : many}`;
const ready = computed(() => !!plan.value && !!newTitle.value.trim() && !busy.value);

watch(going, async (now) => {
  const ticket = ++asked;
  plan.value = null;
  error.value = "";
  moving.value = [];
  if (!now.length) return;
  // The new book's title, from the first edition checked that has one.
  const titled = props.editions.find((e) => now.includes(e.id) && e.title);
  if (!newTitle.value.trim() || props.editions.some((e) => e.title === newTitle.value))
    newTitle.value = titled?.title ?? "";
  try {
    const found = await splitPlan(props.id, now);
    if (ticket === asked) plan.value = found;
  } catch (e) {
    if (ticket === asked) error.value = e instanceof Error ? e.message : String(e);
  }
});

async function split() {
  busy.value = true;
  error.value = "";
  try {
    const made = await splitBook(props.id, going.value, newTitle.value, moving.value);
    location.href = `/sources/${made}`;
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
    busy.value = false;
  }
}
</script>

<template>
  <section id="split" class="source-section book-split" aria-labelledby="split-title">
    <h2 id="split-title">Split editions off into a book of their own</h2>
    <p class="muted">
      When Open Library has put another book under this one as an edition, check its editions to
      make it a book of its own. Their recipes, buy links and the copies on people's shelves go
      with them. To undo it, merge the new book back into this one.
    </p>
    <fieldset class="split-editions">
      <legend>Editions to split off</legend>
      <label v-for="e in editions" :key="e.id" class="check">
        <input v-model="going" type="checkbox" :value="e.id" />
        {{ label(e) }}
      </label>
    </fieldset>
    <template v-if="plan">
      <p>
        {{ plural(plan.going, "recipe goes", "recipes go") }} with them and
        {{ plural(plan.staying, "stays", "stay") }}<template v-if="plan.shelved"
          >; {{ plural(plan.shelved, "copy", "copies") }} on people's shelves
          {{ plan.shelved === 1 ? "goes" : "go" }} too</template
        >.
      </p>
      <template v-if="plan.shared.length">
        <p>
          {{ plan.shared.length === 1 ? "This recipe is" : "These recipes are" }} in both. Choose
          where each goes; the book it leaves loses its page there.
        </p>
        <fieldset v-for="r in plan.shared" :key="r.id" class="split-shared">
          <legend>{{ r.title }}</legend>
          <label class="check">
            <input
              type="radio"
              :name="`split-${r.id}`"
              :checked="!moving.includes(r.id)"
              @change="moving = moving.filter((m) => m !== r.id)"
            />
            Stays with “{{ title }}” ({{ r.staying.join("; ") }})
          </label>
          <label class="check">
            <input
              type="radio"
              :name="`split-${r.id}`"
              :checked="moving.includes(r.id)"
              @change="moving = [...moving, r.id]"
            />
            Goes with the new book ({{ r.going.join("; ") }})
          </label>
        </fieldset>
      </template>
      <label for="split-title-input">The new book's title</label>
      <input id="split-title-input" v-model="newTitle" maxlength="500" autocomplete="off" />
      <div class="row-actions">
        <button type="button" class="primary" :disabled="!ready" @click="split">
          {{ busy ? "Splitting…" : "Split them off" }}
        </button>
      </div>
    </template>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
  </section>
</template>

<style scoped>
.split-editions,
.split-shared {
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 0.5rem 0.75rem;
  margin: 0.5rem 0;
  display: grid;
  gap: 0.25rem;
  min-width: 0;
}
.split-editions legend,
.split-shared legend {
  font-weight: 600;
  overflow-wrap: anywhere;
}
.split-editions label,
.split-shared label {
  overflow-wrap: anywhere;
}
label[for="split-title-input"] {
  display: block;
  font-weight: 600;
}
#split-title-input {
  font: inherit;
  padding: 0.5rem 0.625rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg);
  color: var(--fg);
  width: 100%;
  box-sizing: border-box;
  margin: 0.25rem 0 0.5rem;
}
</style>
