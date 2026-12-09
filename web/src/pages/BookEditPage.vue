<script setup lang="ts">
import PageBand from "../components/PageBand.vue";
import { onMounted, ref } from "vue";
import {
  type Book,
  type BookIn,
  KIND_NAMES,
  hideIsbndbAuthor,
  keepTitle,
  proposeBookChange,
  saveBook,
  shownTitle,
} from "../books";

// With propose, the edit is sent as a suggestion for a moderator to apply
// (routers/proposals.py), for a contributor and a published source.
const props = defineProps<{ id: string; propose?: boolean }>();
const reason = ref("");

const ROLES = ["author", "editor", "contributor", "photographer", "illustrator", "translator"];

const book = ref<Book | null>(null);
const form = ref<BookIn | null>(null);
// Years as typed, so a half-typed one doesn't jump about.
const years = ref<string[]>([]);
// The edition's page shows ISBNdb's publisher or year in place of ours.
const fromIsbndb = (i: number) => {
  const e = book.value?.editions[i];
  return !!e && (e.shown_publisher != null || e.shown_published_year != null);
};
const error = ref("");
const saving = ref(false);
const loadFailed = ref(false);

// Which title the book's page shows, ours or ISBNdb's, chosen at once
// rather than with the form's Save: for one ISBNdb has in the same letters
// but worse, which an edit can't say.
const titleError = ref("");
const titleSaid = ref("");
async function chooseTitle(kept: boolean) {
  titleError.value = titleSaid.value = "";
  try {
    await keepTitle(props.id, kept);
    const res = await fetch(`/api/sources/${props.id}`);
    if (!res.ok) throw new Error("Done, but the page couldn't be read again. Reload it.");
    const b: Book = await res.json();
    book.value = { ...book.value!, ...b };
    titleSaid.value = kept ? "The book's page shows our title now." : "The book's page shows ISBNdb's title now.";
  } catch (e) {
    titleError.value = e instanceof Error ? e.message : String(e);
  }
}

// Names from ISBNdb shown after the credits: one a moderator stops showing
// goes at once, not with Save, as the title's choice does.
const namesError = ref("");
const namesSaid = ref("");
async function hideName(name: string) {
  namesError.value = namesSaid.value = "";
  try {
    await hideIsbndbAuthor(props.id, name);
    book.value = { ...book.value!, isbndb_authors: (book.value!.isbndb_authors ?? []).filter((n) => n !== name) };
    namesSaid.value = `The book's page doesn't show ${name} now.`;
  } catch (e) {
    namesError.value = e instanceof Error ? e.message : String(e);
  }
}

onMounted(async () => {
  try {
    const res = await fetch(`/api/sources/${props.id}`);
    if (!res.ok) throw new Error();
    const b: Book = await res.json();
    book.value = b;
    form.value = {
      title: b.title,
      subtitle: b.subtitle ?? "",
      credits: b.credits.map((c) => ({ author_id: c.author_id, name: c.credited_as, role: c.role })),
      editions: b.editions.map((e) => ({
        id: e.id,
        title: e.title ?? "",
        publisher: e.publisher ?? "",
        published_year: e.published_year,
      })),
      // Only a website's is sent.
      paywalled: b.kind === "website" ? b.paywalled : undefined,
    };
    years.value = b.editions.map((e) => (e.published_year ? String(e.published_year) : ""));
    document.title = `Edit · ${b.title} · OpenLarder`;
  } catch {
    loadFailed.value = true;
  }
});

function move(i: number, by: number) {
  const credits = form.value!.credits;
  const [credit] = credits.splice(i, 1);
  credits.splice(i + by, 0, credit);
}

async function save() {
  if (!form.value) return;
  error.value = "";
  const editions = form.value.editions.map((e, i) => ({
    ...e,
    published_year: years.value[i].trim() ? Number(years.value[i]) : null,
  }));
  if (editions.some((e) => e.published_year !== null && !Number.isInteger(e.published_year))) {
    error.value = "A year is a number, like 2019.";
    return;
  }
  saving.value = true;
  try {
    if (props.propose) {
      await proposeBookChange(props.id, {
        ...form.value,
        editions,
        reason: reason.value.trim() || null,
      });
      location.href = `/sources/${props.id}?proposed=1`;
      return;
    }
    await saveBook(props.id, { ...form.value, editions });
    location.href = `/sources/${props.id}`;
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
    saving.value = false;
  }
}
</script>

<template>
  <article>
    <PageBand :trail="[{ href: `/sources/${id}`, label: book ? shownTitle(book).title : 'Back to the book' }]">
      <h1>{{ propose ? "Suggest a change to the" : "Edit" }} {{ KIND_NAMES[book?.kind ?? "book"] }}</h1>
      <p v-if="propose" class="muted">
        A moderator sees what you'd change beside how it reads now, and applies it or says why not.
      </p>
    </PageBand>
    <p v-if="loadFailed" role="alert">This couldn't be loaded. Try reloading the page.</p>
    <form v-else-if="form && book" class="recipe-form" @submit.prevent="save">
      <label for="book-title">Title</label>
      <input
        id="book-title"
        v-model="form.title"
        required
        maxlength="300"
        :aria-describedby="
          book.isbndb_title || (book.title_kept && book.isbndb_held_back) ? 'book-title-isbndb' : undefined
        "
      />
      <!-- Ours is what's edited, and what the API and the data downloads
           have; the page may show ISBNdb's (isbndb_titles.py). -->
      <div v-if="book.isbndb_title" class="help">
        <p id="book-title-isbndb">
          The book's page shows ISBNdb's title, “{{
            [book.isbndb_title, book.isbndb_subtitle].filter(Boolean).join(": ")
          }}”, in place of this one. Change the title or subtitle here and yours is shown instead.
        </p>
        <button v-if="!propose" type="button" class="secondary small" @click="chooseTitle(true)">
          Keep our title
        </button>
      </div>
      <div v-else-if="book.title_kept && book.isbndb_held_back" class="help">
        <p id="book-title-isbndb">
          The book's page shows this title, not ISBNdb's “{{ book.isbndb_held_back }}”.
        </p>
        <button v-if="!propose" type="button" class="secondary small" @click="chooseTitle(false)">
          Show ISBNdb's title
        </button>
      </div>
      <p v-if="titleSaid" class="status" role="status">{{ titleSaid }}</p>
      <p v-if="titleError" class="status" role="alert">{{ titleError }}</p>
      <label v-if="book.kind === 'website'" class="check"
        ><input v-model="form.paywalled" type="checkbox" /> Behind a subscription</label
      >
      <label for="book-subtitle">Subtitle</label>
      <input id="book-subtitle" v-model="form.subtitle" maxlength="500" />

      <fieldset>
        <legend>
          {{ book.kind === "website" ? "Who writes it, in order" : "Credits, in the order the book prints them" }}
        </legend>
        <p class="help">
          Names as the {{ book.kind === "website" ? "site gives" : "cover prints" }} them. Fixing a name here fixes the author's own name too,
          unless they're on other books or come from Open Library.
        </p>
        <div v-for="(c, i) in form.credits" :key="i" class="credit-row">
          <input
            v-model="c.name"
            required
            maxlength="200"
            :aria-label="`Name ${i + 1}`"
            placeholder="Name"
          />
          <select v-model="c.role" :aria-label="`Role of ${c.name || `name ${i + 1}`}`">
            <option v-for="r in ROLES" :key="r" :value="r">{{ r }}</option>
          </select>
          <button
            type="button"
            class="secondary small"
            :disabled="i === 0"
            :aria-label="`Move ${c.name} up`"
            @click="move(i, -1)"
          >
            ↑
          </button>
          <button
            type="button"
            class="secondary small"
            :disabled="i === form.credits.length - 1"
            :aria-label="`Move ${c.name} down`"
            @click="move(i, 1)"
          >
            ↓
          </button>
          <button
            type="button"
            class="secondary small"
            :aria-label="`Remove ${c.name}`"
            @click="form.credits.splice(i, 1)"
          >
            Remove
          </button>
        </div>
        <button
          type="button"
          class="secondary small"
          @click="form.credits.push({ author_id: null, name: '', role: 'author' })"
        >
          Add a name
        </button>
        <!-- Shown after ours, never part of them (isbndb_authors.py). -->
        <div v-if="book.isbndb_authors?.length" class="help">
          <p id="book-isbndb-authors">
            The book's page also names, from ISBNdb: {{ book.isbndb_authors.join(", ") }}. They aren't
            in these credits; add one here and it's shown as ours instead.
          </p>
          <template v-if="!propose">
            <button
              v-for="n in book.isbndb_authors"
              :key="n"
              type="button"
              class="secondary small"
              aria-describedby="book-isbndb-authors"
              @click="hideName(n)"
            >
              Don't show {{ n }}
            </button>
          </template>
        </div>
        <p v-if="namesSaid" class="status" role="status">{{ namesSaid }}</p>
        <p v-if="namesError" class="status" role="alert">{{ namesError }}</p>
      </fieldset>

      <fieldset v-for="(e, i) in form.editions" :key="e.id" class="edition-edit">
        <legend>
          Edition{{ book.editions[i].isbn13 ? ` · ISBN ${book.editions[i].isbn13}` : "" }}
        </legend>
        <label :for="`edition-title-${i}`">Title, if it differs from the book's</label>
        <input :id="`edition-title-${i}`" v-model="e.title" maxlength="300" />
        <label :for="`edition-publisher-${i}`">Publisher</label>
        <input
          :id="`edition-publisher-${i}`"
          v-model="e.publisher"
          maxlength="200"
          :aria-describedby="fromIsbndb(i) ? `edition-isbndb-${i}` : undefined"
        />
        <label :for="`edition-year-${i}`">Year published</label>
        <input
          :id="`edition-year-${i}`"
          v-model="years[i]"
          class="page-input"
          inputmode="numeric"
          maxlength="4"
          placeholder="2019"
          :aria-describedby="fromIsbndb(i) ? `edition-isbndb-${i}` : undefined"
        />
        <!-- Ours are what's edited; the page may show ISBNdb's (isbndb_titles.py). -->
        <p v-if="fromIsbndb(i)" :id="`edition-isbndb-${i}`" class="help">
          The book's page shows
          {{
            [book.editions[i].shown_publisher, book.editions[i].shown_published_year].filter(Boolean).join(", ")
          }}, from ISBNdb where it has them. Change the publisher or the year here and yours is shown
          instead.
        </p>
      </fieldset>

      <template v-if="propose">
        <label for="book-reason">Why (optional)</label>
        <textarea
          id="book-reason"
          v-model="reason"
          rows="2"
          maxlength="500"
          placeholder="The cover gives the subtitle"
        ></textarea>
      </template>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <button type="submit" class="primary" :disabled="saving">
        {{ propose ? (saving ? "Sending…" : "Send the suggestion") : saving ? "Saving…" : "Save" }}
      </button>
    </form>
    <p v-else class="status">Loading…</p>
  </article>
</template>
