<script setup lang="ts">
// Which book an ISBN is an edition of, where Open Library's work for it has
// been split here (book_split.py): asked of whoever adds it (*Ray,
// 2026-12-06*), with each book's title and its editions to tell it by. On
// Sources' add form and in a shelf's batch of ISBNs.
import { ref } from "vue";
import type { BookChoice } from "../books";

const props = defineProps<{ name: string; question: string; choices: BookChoice[]; busy?: boolean }>();
const emit = defineEmits<{ choose: [id: string] }>();
const picked = ref("");
const said = ref("");

function choose() {
  if (!picked.value) {
    said.value = "Choose the book it's an edition of.";
    return;
  }
  said.value = "";
  emit("choose", picked.value);
}
</script>

<template>
  <fieldset class="which-book">
    <legend>{{ question }}</legend>
    <label v-for="c in choices" :key="c.id" class="check">
      <input v-model="picked" type="radio" :name="name" :value="c.id" />
      <span>
        <strong>{{ c.title }}</strong><template v-if="c.subtitle">: {{ c.subtitle }}</template>
        <!-- The space keeps a screen reader's name for the choice from
             running its title into its first edition. -->
        <template v-for="e in c.editions" :key="e">
          {{ " " }}<span class="muted which-book-edition">{{ e }}</span>
        </template>
      </span>
    </label>
    <div class="row-actions">
      <button type="button" class="primary" :disabled="props.busy" @click="choose">
        {{ props.busy ? "Adding…" : "Add it to that one" }}
      </button>
    </div>
    <p v-if="said" class="error" role="alert">{{ said }}</p>
  </fieldset>
</template>

<style scoped>
.which-book {
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 0.5rem 0.75rem;
  margin: 0.5rem 0;
  display: grid;
  gap: 0.5rem;
  min-width: 0;
}
.which-book legend {
  font-weight: 600;
  overflow-wrap: anywhere;
}
.which-book label {
  display: flex;
  gap: 0.5rem;
  align-items: flex-start;
  overflow-wrap: anywhere;
  min-width: 0;
}
.which-book-edition {
  display: block;
}
/* Its own, not the form's around it: on a shelf there's none. */
.which-book .error {
  margin: 0;
  color: var(--error);
}
/* A radio's own size: Sources' add form styles every input in it as its
   ISBN box (App.vue, .isbn-form input), which stretched one radio and shrank
   the other to nothing on a phone. */
.which-book input[type="radio"] {
  flex: none;
  min-width: auto;
  width: auto;
  padding: 0;
  margin: 0.25rem 0 0;
}
</style>
