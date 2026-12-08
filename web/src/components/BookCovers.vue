<script setup lang="ts">
// Each edition's cover, for moderators (edition_covers.py): ISBNdb's,
// Hardcover's and Open Library's side by side, and a choice where the usual
// is wrong (*Ray, 2026-12-08: ISBNdb's first; 2026-12-06: Hardcover's are
// "way better covers generally"; one of them was an author's photo, and
// some of ISBNdb's say "Cover to be revealed"*). Saved as it's chosen; the
// page shows it once reloaded.
import { ref } from "vue";
import { type CoverChoice, type Edition, askHardcover, chooseCover } from "../books";

const props = defineProps<{ id: string; title: string; editions: Edition[] }>();

const chosen = ref<Record<string, CoverChoice>>(
  Object.fromEntries(props.editions.map((e) => [e.id, e.cover_choice])),
);
const said = ref<Record<string, string>>({});
const failed = ref<Record<string, boolean>>({});
const asking = ref(false);
const askSaid = ref("");
const askFailed = ref(false);

const name = (e: Edition) =>
  [e.title ?? props.title, e.published_year, e.isbn13].filter(Boolean).join(" · ");

async function choose(e: Edition, choice: CoverChoice) {
  chosen.value[e.id] = choice;
  said.value[e.id] = "Saving…";
  failed.value[e.id] = false;
  try {
    await chooseCover(e.id, choice);
    said.value[e.id] = "Saved.";
  } catch (err) {
    said.value[e.id] = err instanceof Error ? err.message : String(err);
    failed.value[e.id] = true;
  }
}

async function again() {
  asking.value = true;
  askSaid.value = "";
  askFailed.value = false;
  try {
    await askHardcover(props.id);
    location.reload();
  } catch (err) {
    askSaid.value = err instanceof Error ? err.message : String(err);
    askFailed.value = true;
    asking.value = false;
  }
}
</script>

<template>
  <section id="covers" class="source-section book-covers" aria-labelledby="covers-title">
    <h2 id="covers-title">Covers</h2>
    <p class="muted">
      Each edition shows ISBNdb's cover where it has one, else Hardcover's, else Open Library's.
      Choose another where that one's wrong.
    </p>
    <fieldset v-for="e in editions" :key="e.id" class="cover-choice">
      <legend>{{ name(e) }}</legend>
      <div class="cover-options">
        <!-- Only where it has one: without a key there's never one. -->
        <figure v-if="e.isbndb_cover_url">
          <img :src="e.isbndb_cover_url" alt="" loading="lazy" />
          <figcaption>ISBNdb's</figcaption>
        </figure>
        <figure>
          <img v-if="e.hardcover_cover_url" :src="e.hardcover_cover_url" alt="" loading="lazy" />
          <span v-else class="cover-none">None</span>
          <figcaption>Hardcover's</figcaption>
        </figure>
        <figure>
          <img v-if="e.open_library_cover_url" :src="e.open_library_cover_url" alt="" loading="lazy" />
          <span v-else class="cover-none">None</span>
          <figcaption>Open Library's</figcaption>
        </figure>
      </div>
      <label class="check">
        <input
          type="radio"
          :name="`cover-${e.id}`"
          :checked="chosen[e.id] === null"
          @change="choose(e, null)"
        />
        The usual
      </label>
      <label v-if="e.isbndb_cover_url" class="check">
        <input
          type="radio"
          :name="`cover-${e.id}`"
          :checked="chosen[e.id] === 'isbndb'"
          @change="choose(e, 'isbndb')"
        />
        ISBNdb's
      </label>
      <label v-if="e.hardcover_cover_url" class="check">
        <input
          type="radio"
          :name="`cover-${e.id}`"
          :checked="chosen[e.id] === 'hardcover'"
          @change="choose(e, 'hardcover')"
        />
        Hardcover's
      </label>
      <label v-if="e.open_library_cover_url" class="check">
        <input
          type="radio"
          :name="`cover-${e.id}`"
          :checked="chosen[e.id] === 'open_library'"
          @change="choose(e, 'open_library')"
        />
        Open Library's
      </label>
      <label class="check">
        <input
          type="radio"
          :name="`cover-${e.id}`"
          :checked="chosen[e.id] === 'none'"
          @change="choose(e, 'none')"
        />
        None of these: the drawn cover
      </label>
      <p class="cover-said" :class="{ error: failed[e.id] }" role="status">{{ said[e.id] }}</p>
    </fieldset>
    <div class="row-actions">
      <button type="button" class="secondary" :disabled="asking" @click="again">
        {{ asking ? "Asking…" : "Ask Hardcover and ISBNdb again" }}
      </button>
    </div>
    <p v-if="askSaid" :class="{ error: askFailed }" role="alert">{{ askSaid }}</p>
  </section>
</template>

<style scoped>
.cover-choice {
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 0.5rem 0.75rem;
  margin: 0.5rem 0;
  display: grid;
  gap: 0.25rem;
  min-width: 0;
}
.cover-choice legend {
  font-weight: 600;
  overflow-wrap: anywhere;
}
.cover-options {
  display: flex;
  gap: 1rem;
  flex-wrap: wrap;
}
.cover-options figure {
  margin: 0;
  display: grid;
  justify-items: center;
  gap: 0.25rem;
}
.cover-options img,
.cover-none {
  height: 9rem;
  width: 6rem;
  object-fit: contain;
}
.cover-none {
  display: flex;
  align-items: center;
  justify-content: center;
  border: 1px dashed var(--line);
  border-radius: 4px;
}
.cover-said {
  margin: 0;
}
.cover-said:empty {
  display: none;
}
.error {
  color: var(--error);
}
</style>
