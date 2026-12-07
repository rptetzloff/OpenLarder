<script setup lang="ts">
// Which of your shelves count, under search's "Books", Sources' "Show"
// and on the map (*Ray, 2026-12-06: "Search can keep to one shelf or
// more"*): yours and those shared with you; for books not yours, the
// shelves they aren't on. None chosen is every shelf, so a new
// shelf is in the search without being ticked; the page keeps the choice in
// the address (?sh=…). Asked only of someone who sees more than one.
import { type Shelf, shelfName } from "../shelf";

const props = defineProps<{ shelves: Shelf[] }>();
const chosen = defineModel<string[]>({ required: true });
// The last shelf unchecked: no shelf left to keep to, so the page stops
// keeping to shelves, rather than searching none.
const emit = defineEmits<{ change: []; none: [] }>();

const isOn = (id: string) => !chosen.value.length || chosen.value.includes(id);

function toggle(id: string, on: boolean) {
  const all = props.shelves.map((s) => s.id);
  const now = all.filter((s) => (s === id ? on : isOn(s)));
  if (!now.length) {
    chosen.value = [];
    emit("none");
    return;
  }
  chosen.value = now.length === all.length ? [] : now;
  emit("change");
}
</script>

<template>
  <fieldset class="larder-picker shelf-picker">
    <legend>Shelves</legend>
    <div class="larder-picker-lists">
      <label v-for="s in shelves" :key="s.id" class="check">
        <input
          type="checkbox"
          :checked="isOn(s.id)"
          @change="toggle(s.id, ($event.target as HTMLInputElement).checked)"
        />
        {{ shelfName(s) }}
      </label>
    </div>
  </fieldset>
</template>
