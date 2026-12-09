<script setup lang="ts">
// The green band at the top of every page (Ray's redesign spec, 2026-12-08):
// under the header, which is drawn on the same green, the link back to the
// page's parent, the page's one heading and the line under it.
//
// It is the page's first child, and is the width of the page's column; its
// green reaches the screen's edges by a shadow, not by being wider, so it
// can never make a page scroll sideways (App.vue: .page-band).
//
// The link back replaces the breadcrumb on screen (the spec's 2.1, which
// settles round 5's item 4): only the parent, "‹ Sources". The whole trail
// is still what search engines are given (pages.py: the BreadcrumbList).
//
// The default slot holds the h1 and the line under it. `actions` is for at
// most two buttons beside them, and `extra` for tabs or tags under them.
import { computed } from "vue";

const props = defineProps<{
  // From the top to the page's parent; only the parent is shown.
  trail?: { href: string; label: string }[];
}>();
const back = computed(() => props.trail?.at(-1));
</script>

<template>
  <div class="page-band">
    <nav v-if="back" class="crumbs" aria-label="Breadcrumb">
      <a :href="back.href" class="crumb-back">{{ back.label }}</a>
    </nav>
    <div class="band-head">
      <div class="band-title"><slot /></div>
      <div v-if="$slots.actions" class="band-actions"><slot name="actions" /></div>
    </div>
    <slot name="extra" />
  </div>
</template>
