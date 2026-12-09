<script setup lang="ts">
// How much of what you have a recipe uses, as a row of small bars (Ray's
// redesign spec, 2026-12-08, its 2.5): one for each thing you have, filled
// for each the recipe uses. Decoration only: the words beside it say the
// same, and a screen reader is given those. Past eight things the bars are
// too many to count at a glance, and only the words are shown.
import { computed } from "vue";

const MOST = 8;
const props = defineProps<{ have: number; of: number }>();
const shown = computed(() => props.of >= 1 && props.of <= MOST);
</script>

<template>
  <span v-if="shown" class="have-bars" aria-hidden="true">
    <span v-for="n in of" :key="n" :class="{ on: n <= have }"></span>
  </span>
</template>

<style scoped>
.have-bars {
  display: inline-flex;
  flex: none;
  gap: 3px;
  align-items: center;
}
.have-bars > span {
  width: 14px;
  height: 6px;
  border-radius: 1px;
  background: var(--bar-off);
}
.have-bars > span.on {
  background: var(--bar-on);
}
</style>
