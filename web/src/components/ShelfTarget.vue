<script setup lang="ts">
// Where a batch of books goes (routers/shelf.py): which of the shelves you
// may change, and as books had, ordered or wanted, one choice a batch (*Ray,
// 2026-12-06*). The shelf is asked only of someone with more than one; with
// none, the server makes "My shelf" for the first book.
import { onMounted, ref } from "vue";
import { type Shelf, type ShelfState, myShelves, shelfName } from "../shelf";

const props = defineProps<{ id: string; disabled?: boolean }>();
const shelf = defineModel<string | null>("shelf", { default: null });
const state = defineModel<ShelfState>("state", { default: "have" });

const shelves = ref<Shelf[]>([]);
onMounted(async () => {
  try {
    shelves.value = (await myShelves(false)).shelves.filter((s) => s.editable);
  } catch {
    // Without the list, the batch goes to your first shelf.
  }
  if (!shelves.value.some((s) => s.id === shelf.value)) shelf.value = shelves.value[0]?.id ?? null;
});

const CHOICES: { state: ShelfState; label: string }[] = [
  { state: "have", label: "I have" },
  { state: "ordered", label: "I've ordered" },
  { state: "want", label: "I want" },
];
</script>

<template>
  <div class="shelf-target">
    <span v-if="shelves.length > 1" class="pair">
      <label :for="`${props.id}-shelf`">Shelf</label>
      <select :id="`${props.id}-shelf`" v-model="shelf" :disabled="disabled">
        <option v-for="s in shelves" :key="s.id" :value="s.id">{{ shelfName(s) }}</option>
      </select>
    </span>
    <fieldset class="shelf-target-state">
      <legend>These are books</legend>
      <label v-for="c in CHOICES" :key="c.state"
        ><input v-model="state" type="radio" :value="c.state" :disabled="disabled" />
        {{ c.label }}</label
      >
    </fieldset>
  </div>
</template>

<style scoped>
.shelf-target {
  min-width: 0;
  max-width: 100%;
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 0.5rem 1.5rem;
}
.shelf-target .pair {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  min-width: 0;
  max-width: 100%;
}
/* A select is as wide as its longest option, and a shelf's name may be
   long: nothing around it may grow to fit it, and it narrows instead. */
.shelf-target label[for] {
  flex: none;
  font-weight: 600;
}
.shelf-target select {
  flex: 1 1 auto;
  min-width: 0;
  max-width: 100%;
}
.shelf-target-state {
  display: flex;
  flex-wrap: wrap;
  gap: 0.25rem 1.25rem;
  border: none;
  margin: 0;
  padding: 0;
}
.shelf-target-state legend {
  padding: 0;
  margin-bottom: 0.25rem;
  font-weight: 600;
}
</style>
