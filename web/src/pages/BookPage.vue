<script setup lang="ts">
import AdminBand from "../components/AdminBand.vue";
import PageBand from "../components/PageBand.vue";
import BookCovers from "../components/BookCovers.vue";
import BookMerge from "../components/BookMerge.vue";
import BookSplit from "../components/BookSplit.vue";
import IndexRow from "../components/IndexRow.vue";
import ReviewNotice from "../components/ReviewNotice.vue";
import ShopChooser from "../components/ShopChooser.vue";
import ShelfButton from "../components/ShelfButton.vue";
import SourceCover from "../components/SourceCover.vue";
import { REVIEW_LABELS } from "../review";

// Back from suggesting a change (BookEditPage's propose).
const proposed = new URLSearchParams(location.search).has("proposed");
import HistoryPanel from "../components/HistoryPanel.vue";
import ReportButton from "../components/ReportButton.vue";
import { arrange } from "../shops";
import { buyHref, byFormat, DISCLOSURE, FORMAT_HEADINGS, FORMAT_SAID, notes } from "../buying";
import CuisineSuggest from "../components/CuisineSuggest.vue";
import TagEditor from "../components/TagEditor.vue";
import { setSourceTags } from "../tags";
import { computed, nextTick, onMounted, ref } from "vue";
import { useMedia } from "../narrow";
import {
  type Book,
  issueName,
  KIND_NAMES,
  kindPlural,
  removeFamily,
  renameFamily,
  shownPublisher,
  shownTitle,
  shownYear,
} from "../books";
import { type GroupSummary, listGroups, shareCollection } from "../groups";
import OpenLibraryCheck from "../components/OpenLibraryCheck.vue";
import OpenLibraryLink from "../components/OpenLibraryLink.vue";
import type { Me } from "../me";

// A source's page (Ray's redesign spec, 2026-12-08, its 3.4). On the band:
// the cover, the title and who wrote it, having it and searching in it.
// Under it the edition's line and the publisher's summary, then its
// recipes as an index, a chapter at a time; and beside them where to buy
// it, its editions, what it uses most and what it asks for.
const props = defineProps<{ id: string; user: Me | null | undefined }>();
// Under 56rem the page is one column, and where to buy the book comes
// before its recipes, not after everything beside them (the spec's phone
// order; *Ray's round 2 spec, 2026-11-13*: the list began 1,600px down).
// It is moved in the document itself (Teleport), not by CSS `order`, so Tab
// reaches it where it's seen. Wider, nothing moves.
const stacked = useMedia("not all and (min-width: 56rem)");
const book = ref<Book | null>(null);
const missing = ref(false);
const failed = ref(false);

// Each name links to its author; a role other than author is said.
const credits = computed(() =>
  (book.value?.credits ?? []).map((c) => ({
    ...c,
    role: c.role === "author" ? "" : ` (${c.role})`,
  })),
);
const cover = computed(() => book.value?.editions.find((e) => e.cover_url)?.cover_url ?? null);
const isBook = computed(() => book.value?.kind === "book");
// ISBNdb's title in place of ours, where the API gives one (isbndb_titles.py).
const heading = computed(() => (book.value ? shownTitle(book.value) : { title: "", subtitle: null }));

// The edition whose pages the list shows: the newest, until another is chosen.
const editionId = ref<string | null>(null);
const edition = computed(
  () => book.value?.editions.find((e) => e.id === editionId.value) ?? book.value?.editions[0],
);
type Edition = Book["editions"][number];
function editionLabel(e: Edition) {
  return [shownYear(e), e.isbn13 && `ISBN ${e.isbn13}`].filter(Boolean).join(" · ") || "Edition";
}
// The edition in a line, under the band: "Harbour Press, 2021. Paperback,
// 1,240 pages. French. ISBN 9780000000002." What isn't known is left out,
// not said to be missing.
const editionLine = computed(() => {
  const e = edition.value;
  if (!e || !isBook.value) return "";
  const pages = e.isbndb_pages ? `${e.isbndb_pages.toLocaleString()} pages` : "";
  return [
    [shownPublisher(e), shownYear(e)].filter(Boolean).join(", "),
    [e.isbndb_binding, pages].filter(Boolean).join(", "),
    e.isbndb_language,
    e.isbn13 && `ISBN ${e.isbn13}`,
  ]
    .filter(Boolean)
    .map((part) => `${part}.`)
    .join(" ");
});
// An edition's tab: its year and binding, "2017 hardcover"; with its ISBN
// where that doesn't tell two apart, or is all there is.
const tabLabels = computed(() => {
  const editions = book.value?.editions ?? [];
  const short = editions.map((e) =>
    [shownYear(e), e.isbndb_binding?.toLowerCase()].filter(Boolean).join(" "),
  );
  return new Map(
    editions.map((e, i) => {
      const alone = short[i] && short.filter((s) => s === short[i]).length === 1;
      const isbn = e.isbn13 ? `ISBN ${e.isbn13}` : "";
      return [e.id, alone ? short[i] : [short[i], isbn].filter(Boolean).join(" · ") || "Edition"];
    }),
  );
});

async function load() {
  try {
    const res = await fetch(`/api/sources/${props.id}`);
    if (res.status === 404 || res.status === 422) missing.value = true;
    else if (!res.ok) failed.value = true;
    else {
      book.value = await res.json();
      document.title = `${shownTitle(book.value!).title} · OpenLarder`;
    }
  } catch {
    failed.value = true;
  }
}

// The ingredients it uses most: a dozen, then all of them on request.
const allIngredients = ref(false);
const ingredients = computed(() =>
  allIngredients.value ? book.value!.ingredients : book.value!.ingredients.slice(0, 12),
);

// The recipes: narrowed by title, in the source's own order or another,
// and for a book with several editions, the ones not in this edition on
// request.
type Row = Book["recipes"][number];
const filter = ref("");
const showAbsent = ref(false);
const pageIn = (r: Row) => r.editions.find((p) => p.edition_id === edition.value?.id);
const inEdition = (r: Row) => !isBook.value || !edition.value || !!pageIn(r);
const absent = computed(() => (book.value?.recipes ?? []).filter((r) => !inEdition(r)).length);
// What places a recipe in this kind of source, which is the order its
// recipes are in to begin with; nothing does in a website or a collection.
const placed = computed<"page" | "issue" | "episode" | null>(() => {
  const kind = book.value?.kind ?? "";
  if (kind === "book") return "page";
  if (kind === "magazine" || kind === "newspaper") return "issue";
  if (["tv_show", "podcast", "video_channel"].includes(kind)) return "episode";
  return null;
});
const PLACE_ORDER = { page: "As in the book", issue: "By issue", episode: "By episode" };
type Order = "place" | "title" | "rated";
const chosenOrder = ref<Order | null>(null);
const order = computed<Order>({
  get: () => chosenOrder.value ?? (placed.value ? "place" : "title"),
  set: (to) => (chosenOrder.value = to),
});
// Where a recipe is, for putting them in order: a book's page, or an
// issue and its page, or an episode and the time in it.
function place(r: Row): string | null {
  if (isBook.value) return pageIn(r)?.page ?? null;
  if (r.issue) return `${issueName(r.issue)}${r.pages[0] ? `, p. ${r.pages[0]}` : ""}`;
  if (r.episode) return `${r.episode}${r.at ? `, at ${r.at}` : ""}`;
  return null;
}
const naturally = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });
const listed = computed(() =>
  (book.value?.recipes ?? []).filter((r) => showAbsent.value || inEdition(r)),
);
const rows = computed(() => {
  const words = filter.value.trim().toLowerCase();
  // As they arrive: by title.
  const list = listed.value.filter((r) => !words || r.title.toLowerCase().includes(words));
  // Best first, in the order Top rated is in everywhere (the server's
  // place); those nobody has rated after them, by title.
  if (order.value === "rated")
    return [...list].sort((a, b) => {
      if (a.rated_place === b.rated_place) return 0;
      if (a.rated_place === null) return 1;
      if (b.rated_place === null) return -1;
      return a.rated_place - b.rated_place;
    });
  if (order.value === "title" || !placed.value) return list;
  // The source's order: recorded places first, as numbers where they are
  // numbers.
  return [...list].sort((a, b) => {
    const ka = place(a);
    const kb = place(b);
    if (ka === kb) return naturally.compare(a.title, b.title);
    if (ka === null) return 1;
    if (kb === null) return -1;
    return naturally.compare(ka, kb);
  });
});
// The first thirty of the recipes listed (all of them are still filtered
// and sorted), and the rest on request (*Ray's round 2 spec*, on a phone;
// on every screen since the redesign).
const FIRST = 30;
const allShown = ref(false);
const shown = computed(() => (allShown.value ? rows.value : rows.value.slice(0, FIRST)));
// In the source's own order they are under what they're in: a book's
// chapter, a magazine's issue, a show's episode, each where its first
// recipe comes. In any other order they are one list.
const grouped = computed(() => order.value === "place" && !!placed.value);
function groupOf(r: Row): string | null {
  if (isBook.value) return r.chapter;
  if (r.issue) return issueName(r.issue);
  return r.episode;
}
const groups = computed(() => {
  if (!grouped.value) return [{ label: null as string | null, rows: shown.value }];
  const found = new Map<string | null, Row[]>();
  for (const r of shown.value) {
    const label = groupOf(r);
    if (!found.has(label)) found.set(label, []);
    found.get(label)!.push(r);
  }
  // With no chapter recorded for any, there are no headings at all.
  const named = [...found.keys()].some((label) => label !== null);
  return [...found].map(([label, rows]) => ({
    label: label ?? (named ? "Other recipes" : null),
    rows,
  }));
});
// The number at the end of a row: a book's page in the edition shown, a
// magazine's page in its issue. None where it isn't recorded.
function pagesOf(r: Row): string[] {
  const page = isBook.value ? pageIn(r)?.page : r.issue ? r.pages[0] : null;
  return page ? [page] : [];
}
// What a row says under its title: what its heading would have said, in
// an order without headings; and its rating, in that order.
function noteOf(r: Row): string {
  const parts: string[] = [];
  if (isBook.value && edition.value && !pageIn(r)) parts.push("Not in this edition");
  if (!grouped.value && r.issue) parts.push(issueName(r.issue));
  if (r.episode && !grouped.value) parts.push(r.at ? `${r.episode}, at ${r.at}` : r.episode);
  else if (r.episode && r.at) parts.push(`at ${r.at}`);
  if (order.value === "rated" && r.spoons !== null)
    parts.push(
      `${r.spoons} of 5 spoons, from ${r.ratings === 1 ? "1 rating" : `${r.ratings.toLocaleString()} ratings`}`,
    );
  return parts.join(" · ");
}
const counted = (n: number) => `${n.toLocaleString()} ${n === 1 ? "recipe" : "recipes"}`;
const recipeList = ref<HTMLElement | null>(null);
const showAll = ref<HTMLElement | null>(null);
async function toggleAll() {
  allShown.value = !allShown.value;
  await nextTick();
  // The button is now past everything it showed: focus goes to the first
  // recipe that wasn't there, where reading carries on. Shown fewer, the
  // button has moved up: keep it in view.
  if (allShown.value)
    recipeList.value
      ?.querySelector<HTMLElement>(`[data-recipe="${rows.value[FIRST]?.id}"] a`)
      ?.focus();
  else showAll.value?.scrollIntoView({ block: "nearest" });
}

// A family collection's owner renames or deletes it here.
const newName = ref("");
const renaming = ref(false);
const actionError = ref("");
async function rename() {
  actionError.value = "";
  try {
    await renameFamily(book.value!.id, newName.value);
    renaming.value = false;
    await load();
  } catch (e) {
    actionError.value = e instanceof Error ? e.message : String(e);
  }
}
async function remove() {
  const count = book.value!.recipes.length;
  const recipes = count === 1 ? "its recipe" : `its ${count} recipes`;
  if (!confirm(`Delete ${book.value!.title} and ${recipes}? This can't be undone.`)) return;
  try {
    await removeFamily(book.value!.id);
    location.href = "/sources";
  } catch (e) {
    actionError.value = e instanceof Error ? e.message : String(e);
  }
}

// Its owner picks which of their groups see it.
const myGroups = ref<GroupSummary[] | null>(null);
const sharing = ref<string[]>([]);
const shareNote = ref("");
async function loadSharing() {
  if (!book.value?.manageable || !book.value.private) return;
  sharing.value = book.value.shared_with.map((g) => g.id);
  myGroups.value = await listGroups().catch(() => []);
}
async function saveSharing() {
  shareNote.value = "";
  actionError.value = "";
  try {
    book.value!.shared_with = await shareCollection(book.value!.id, sharing.value);
    shareNote.value = "Saved.";
  } catch (e) {
    actionError.value = e instanceof Error ? e.message : String(e);
  }
}
const sharedNames = computed(() => (book.value?.shared_with ?? []).map((g) => g.name).join(", "));
// Whether a cover shown is Hardcover's or ISBNdb's, for the credit line.
const coversFromHardcover = computed(
  () => book.value?.editions.some((e) => e.cover_url && e.cover_url === e.hardcover_cover_url) ?? false,
);
const coversFromIsbndb = computed(
  () => book.value?.editions.some((e) => e.cover_url && e.cover_url === e.isbndb_cover_url) ?? false,
);
// The publisher's description, from ISBNdb, on the site's pages only
// (isbndb.synopsis; Ray, 2026-12-08: "Show it, pages only"): paragraphs,
// a list's items a line each.
const synopsis = computed(() =>
  (book.value?.isbndb_synopsis ?? "").split("\n\n").filter(Boolean).map((p) => p.split("\n")),
);
// Four lines of it, then the rest on request. Cut as one run of words: a
// list can't be cut to a number of lines in every browser. Whether it is
// longer than four lines is measured once it's drawn; one that isn't is
// shown whole, as written, with nothing to press. The limit: it isn't
// measured again when the window changes width.
const synopsisRun = computed(() => synopsis.value.map((lines) => lines.join(" ")).join(" "));
const synopsisCut = ref<HTMLElement | null>(null);
const synopsisLong = ref<boolean | null>(null);
const synopsisOpen = ref(false);
function measureSynopsis() {
  const cut = synopsisCut.value;
  if (cut) synopsisLong.value = cut.scrollHeight > cut.clientHeight + 1;
}
// Whether anything shown of the book's details is ISBNdb's: its title, an
// author, its description, or an edition's publisher, year, pages,
// binding or language.
const detailsFromIsbndb = computed(
  () =>
    !!book.value?.isbndb_title ||
    !!book.value?.isbndb_authors?.length ||
    !!book.value?.isbndb_synopsis ||
    (book.value?.editions.some((e) => e.isbndb_pages || e.isbndb_binding || e.isbndb_language) ??
      false) ||
    (book.value?.editions.some((e) => e.shown_publisher != null || e.shown_published_year != null) ??
      false),
);
const coversFrom = computed(() =>
  [coversFromIsbndb.value ? "ISBNdb" : "", coversFromHardcover.value ? "Hardcover" : ""].filter(Boolean),
);
const adminTools = computed(() => !!props.user?.may_edit && book.value?.kind !== "family");
// A cuisine suggested, by anyone signed in who can't tag it, for a source
// anyone can see (routers/cuisine_suggestions.py; Ray, 2026-12-06).
const suggestsCuisine = computed(() => {
  const b = book.value;
  return !!props.user && !!b && !b.tags_editable && !b.private && b.review === "published";
});
// What changes the source, for whoever may: on a phone, behind "More".
const moreOpen = ref(false);
const hasMore = computed(() => {
  const b = book.value;
  if (!b) return false;
  const suggests =
    !b.details_editable && !!props.user?.may_claim && b.review === "published" && b.kind !== "family";
  return (
    b.tags_editable ||
    b.editable ||
    suggests ||
    suggestsCuisine.value ||
    (b.details_editable && !adminTools.value)
  );
});

onMounted(async () => {
  await load();
  await nextTick();
  measureSynopsis();
  await loadSharing();
});

// Tags on the whole source, which its recipes have too.
async function saveTags(ids: string[]) {
  book.value!.tags = await setSourceTags(book.value!.id, ids);
}

// The selected edition's shops, in the reader's order, without those hidden.
const buyLinks = computed(() => (edition.value ? arrange(edition.value.buy) : []));
// Whether anything is beside the recipes: a collection of your own may
// have nothing, and its recipes then have the page's width.
const hasAside = computed(() => {
  const b = book.value;
  if (!b) return false;
  return (
    (!!edition.value && buyLinks.value.length > 0) ||
    (isBook.value && b.editions.length > 1) ||
    b.ingredients.length > 0 ||
    !!b.asks_for ||
    !!b.open_library_url ||
    !!b.host ||
    isBook.value
  );
});
</script>

<template>
  <article class="wide source-page" :class="{ hangs: isBook }">
    <p v-if="missing">There's nothing here. It may have been removed, or the link is wrong.</p>
    <p v-else-if="failed" role="alert">This couldn't be loaded. Try reloading the page.</p>
    <p v-else-if="!book" class="status">Loading…</p>
    <template v-else>
      <!-- "This book", "This website": the kind's name, as "Edit book" has
           it beside it. -->
      <AdminBand
        v-if="adminTools"
        id="admin-here"
        :label="`This ${KIND_NAMES[book.kind] ?? 'source'}`"
        before="Admin: "
      >
        <a :href="`/sources/${book.id}/edit`">Edit {{ KIND_NAMES[book.kind] }}</a>
        <a v-if="isBook" href="#open-library">
          {{ book.open_library_url ? "Check Open Library" : "Link to Open Library" }}
        </a>
        <a v-if="isBook && book.editions.length" href="#covers">Covers</a>
        <a v-if="isBook" href="#merge">Merge</a>
        <a v-if="isBook && book.editions.length > 1" href="#split">Split</a>
        <a href="/admin/flags">Flagged recipes</a>
      </AdminBand>

      <PageBand
        :trail="[
          { href: '/sources', label: 'Sources' },
          { href: `/sources?kind=${book.kind}`, label: kindPlural(book.kind) },
        ]"
      >
        <div class="book-head">
          <!-- Decoration: the title is beside it. -->
          <div class="book-cover cover-card">
            <SourceCover
              :src="cover"
              :title="heading.title"
              :byline="[...credits.map((c) => c.name), ...(book.isbndb_authors ?? [])].join(', ')"
              :kind="book.kind"
              eager
            />
          </div>
          <div class="book-titles">
            <!-- A book's cover says what it is; the others are said. -->
            <p v-if="!isBook" class="kind">{{ KIND_NAMES[book.kind] }}</p>
            <h1>{{ heading.title }}</h1>
            <p v-if="heading.subtitle" class="subtitle">{{ heading.subtitle }}</p>
            <p v-if="credits.length || book.isbndb_authors?.length" class="credits">
              by
              <template v-for="(c, i) in credits" :key="i"
                ><template v-if="i > 0">, </template
                ><a :href="`/authors/${c.author_id}`">{{ c.name }}</a>{{ c.role }}</template
              ><!-- ISBNdb's, accepted by a moderator: no author's page to link to
              (isbndb_authors.py). --><template v-for="(n, i) in book.isbndb_authors ?? []" :key="n"
                ><template v-if="i > 0 || credits.length">, </template>{{ n }}</template
              >
            </p>
          </div>
        </div>
        <template v-if="(user && isBook) || book.recipes.length" #actions>
          <ShelfButton
            v-if="user && isBook"
            :source-id="book.id"
            :editions="book.editions.map((e) => ({ id: e.id, label: editionLabel(e) }))"
            :shown="edition?.id ?? null"
            @mine="(id) => (editionId = id)"
          />
          <a
            v-if="book.recipes.length"
            :href="`/search?source=${book.id}`"
            class="secondary band-search"
            >Search in this {{ KIND_NAMES[book.kind] }}</a
          >
        </template>
        <template v-if="book.tags.length || book.paywalled" #extra>
          <ul class="band-chips" aria-label="Tags">
            <li v-for="t in book.tags" :key="t.id">
              <a :href="`/search?tag=${t.id}&source=${book.id}`"
                ><span class="band-chip">{{ t.name }}</span></a
              >
            </li>
            <li v-if="book.paywalled"><span class="band-chip">Subscription site</span></li>
          </ul>
        </template>
      </PageBand>

      <div class="source-layout" :class="{ 'no-aside': !hasAside }">
        <div class="source-main">
          <!-- Beside the cover's foot, where it hangs under the band. -->
          <div class="source-lede">
            <ReviewNotice :review="book.review" :note="book.review_note" :what="KIND_NAMES[book.kind]" />
            <p v-if="proposed" class="status" role="status">
              Thanks: your suggestion is with the moderators.
            </p>
            <p v-if="book.private && book.manageable" class="byline">
              A private family collection: only you{{
                sharedNames ? ` and ${sharedNames}` : ""
              }}
              see it.
            </p>
            <p v-else-if="book.private" class="byline">
              {{ book.owner_name ?? "Someone" }}'s private family collection, shared with you
              through {{ sharedNames }}.
            </p>
            <p v-if="editionLine" class="edition-line">{{ editionLine }}</p>
          </div>

          <section v-if="synopsis.length" class="synopsis" aria-labelledby="synopsis-title">
            <h2 id="synopsis-title" class="visually-hidden">About this book</h2>
            <p v-if="synopsisLong !== false && !synopsisOpen" ref="synopsisCut" class="synopsis-cut">
              {{ synopsisRun }}
            </p>
            <div v-else id="synopsis-whole">
              <template v-for="(lines, i) in synopsis" :key="i">
                <ul v-if="lines[0].startsWith('• ')">
                  <li v-for="(line, j) in lines" :key="j">{{ line.slice(2) }}</li>
                </ul>
                <p v-else>{{ lines.join(" ") }}</p>
              </template>
            </div>
            <p class="status synopsis-from">
              The publisher's description, from ISBNdb.
              <button
                v-if="synopsisLong"
                type="button"
                class="link"
                :aria-expanded="synopsisOpen"
                @click="synopsisOpen = !synopsisOpen"
              >
                {{ synopsisOpen ? "Show less" : "Read more" }}
              </button>
            </p>
          </section>

          <!-- Where the shops go when the page is one column. -->
          <div id="source-buy-first"></div>

          <!-- What changes the source, for whoever may. -->
          <div v-if="hasMore || book.manageable" class="source-tools">
            <button
              v-if="hasMore"
              type="button"
              class="secondary fold-toggle"
              :aria-expanded="moreOpen"
              aria-controls="book-more"
              @click="moreOpen = !moreOpen"
            >
              More
              <svg viewBox="0 0 10 6" aria-hidden="true"><path d="M1 1l4 4 4-4" /></svg>
            </button>
            <div v-if="hasMore" id="book-more" class="actions" :class="{ open: moreOpen }">
              <TagEditor
                v-if="book.tags_editable"
                what="source"
                :selected="book.tags.map((t) => t.id)"
                :can-add="!!user?.may_edit"
                :save="saveTags"
              />
              <CuisineSuggest v-if="suggestsCuisine" :source-id="book.id" />
              <a
                v-if="book.editable"
                :href="`/sources/${book.id}/recipes/new`"
                class="secondary"
                >Add a recipe</a
              >
              <a
                v-if="book.editable && isBook"
                :href="`/sources/${book.id}/bulk`"
                class="secondary"
                >Enter a whole book</a
              >
              <!-- A contributor suggests a change to a published source's details. -->
              <a
                v-if="
                  !book.details_editable &&
                  user?.may_claim &&
                  book.review === 'published' &&
                  book.kind !== 'family'
                "
                :href="`/sources/${book.id}/propose`"
                class="secondary"
                >Suggest a change</a
              >
              <!-- Its contributor fixes a book while it waits; moderators have the admin bar. -->
              <a
                v-if="book.details_editable && !adminTools"
                :href="`/sources/${book.id}/edit`"
                class="secondary"
                >Edit the {{ KIND_NAMES[book.kind] }}</a
              >
            </div>
            <template v-if="book.manageable">
              <form v-if="renaming" class="inline-form" @submit.prevent="rename">
                <label for="family-rename" class="visually-hidden">New name</label>
                <input id="family-rename" v-model="newName" required maxlength="300" />
                <button type="submit" class="primary">Rename</button>
                <button type="button" class="link" @click="renaming = false">Cancel</button>
              </form>
              <p v-else class="byline">
                <button
                  type="button"
                  class="secondary small"
                  @click="
                    newName = book.title;
                    renaming = true;
                  "
                >
                  Rename</button
                >&nbsp;
                <button type="button" class="secondary small" @click="remove">Delete</button>
              </p>
              <p v-if="actionError" class="error" role="alert">{{ actionError }}</p>
            </template>
          </div>

          <section class="source-recipes" aria-labelledby="recipes-title">
            <div class="recipes-head">
              <h2 id="recipes-title">
                {{
                  filter.trim() && rows.length !== listed.length
                    ? `${rows.length.toLocaleString()} of ${counted(listed.length)}`
                    : counted(listed.length)
                }}
              </h2>
              <div v-if="book.recipes.length" class="table-controls recipes-controls">
                <label for="recipe-order" class="order-label">Order</label>
                <select id="recipe-order" v-model="order">
                  <option v-if="placed" value="place">{{ PLACE_ORDER[placed] }}</option>
                  <option value="title">A to Z</option>
                  <option v-if="book.top_rated.length" value="rated">Top rated</option>
                </select>
                <label for="recipe-filter" class="visually-hidden">Filter by title</label>
                <input
                  id="recipe-filter"
                  v-model="filter"
                  type="search"
                  autocomplete="off"
                  placeholder="Filter by title"
                />
              </div>
            </div>
            <div v-if="rows.length" id="recipe-rows" ref="recipeList" class="recipe-groups">
              <div
                v-for="g in groups"
                :key="g.label ?? ''"
                class="recipe-group"
                :class="{ named: g.label }"
              >
                <h3 v-if="g.label" class="chapter-name">{{ g.label }}</h3>
                <ul class="chapter-rows">
                  <IndexRow
                    v-for="r in g.rows"
                    :key="r.id"
                    :data-recipe="r.id"
                    :href="`/recipes/${r.id}`"
                    :title="r.title"
                    :pages="pagesOf(r)"
                    :level="g.label ? 4 : 3"
                    compact
                  >
                    <template v-if="noteOf(r) || r.component || r.review !== 'published'" #where>
                      {{ noteOf(r) }}
                      <span v-if="r.component" class="badge">Component</span>
                      <span v-if="r.review !== 'published'" class="badge waiting">{{
                        REVIEW_LABELS[r.review]
                      }}</span>
                    </template>
                  </IndexRow>
                </ul>
              </div>
            </div>
            <div v-if="rows.length > FIRST" class="recipes-foot">
              <p class="status">
                Showing {{ shown.length.toLocaleString() }} of {{ rows.length.toLocaleString() }}
              </p>
              <p class="show-all">
                <button
                  ref="showAll"
                  type="button"
                  class="secondary"
                  :aria-expanded="allShown"
                  aria-controls="recipe-rows"
                  @click="toggleAll"
                >
                  {{ allShown ? `Show the first ${FIRST}` : `Show all ${rows.length.toLocaleString()}` }}
                </button>
              </p>
            </div>
            <p v-if="!rows.length && book.recipes.length && filter.trim()" class="status">
              No recipe here matches “{{ filter }}”.
            </p>
            <p v-else-if="!rows.length && book.recipes.length" class="status">
              None of its recipes is recorded in this edition yet.
            </p>
            <p v-else-if="!rows.length" class="status">No recipes indexed yet.</p>
            <p v-if="isBook && book.editions.length > 1 && absent" class="absent">
              <button type="button" class="link" @click="showAbsent = !showAbsent">
                {{
                  showAbsent
                    ? "Hide the recipes not in this edition"
                    : `Show ${absent} ${absent === 1 ? "recipe" : "recipes"} not in this edition`
                }}
              </button>
            </p>
          </section>
        </div>

        <aside v-if="hasAside" class="source-aside">
          <!-- The selected edition's shops: the tabs below change which
               edition this is. In one column they're moved up, before the
               recipes, in the document itself, so Tab and a screen reader
               meet them where they're seen. -->
          <Teleport to="#source-buy-first" :disabled="!stacked" defer>
            <section v-if="edition && buyLinks.length" class="source-buy" aria-labelledby="buy-title">
              <h2 id="buy-title">Get the book</h2>
              <p v-if="book.editions.length > 1" class="buy-edition">{{ editionLabel(edition) }}</p>
              <!-- The format is a heading and a button is only its shop (Ray's
                   round 5 list, item 7). A screen reader, which may meet a
                   link without its heading, hears both. -->
              <template v-for="g in byFormat(buyLinks)" :key="g.format">
                <h3 class="buy-format">{{ FORMAT_HEADINGS[g.format] }}</h3>
                <div class="buy-shops">
                  <a
                    v-for="b in g.links"
                    :key="b.retailer"
                    :href="buyHref(b)"
                    rel="sponsored noopener"
                    class="buy-button"
                    :aria-label="`Buy the ${FORMAT_SAID[g.format]} at ${b.label}`"
                    >{{ b.label }}</a
                  >
                </div>
              </template>
              <p class="buy-note">
                {{ DISCLOSURE }}
                <template v-for="n in notes(buyLinks)" :key="n">{{ n }}{{ " " }}</template>
                <a href="/terms#commissions">How this works</a>
              </p>
              <ShopChooser v-if="edition.buy.length > 1" :links="edition.buy" :signed-in="!!user" />
            </section>
          </Teleport>

          <section v-if="isBook && book.editions.length > 1" class="source-editions">
            <h2>Editions</h2>
            <div class="edition-tabs" role="group" aria-label="Editions">
              <button
                v-for="e in book.editions"
                :key="e.id"
                type="button"
                :aria-pressed="e.id === edition?.id"
                @click="editionId = e.id"
              >
                {{ tabLabels.get(e.id) }}
              </button>
            </div>
            <p v-if="edition" class="edition-pages">
              Page numbers shown are for this edition: {{ editionLabel(edition) }}. A recipe with
              no number is in it, on a page not recorded yet.
            </p>
          </section>

          <section v-if="book.ingredients.length" class="most-used" aria-labelledby="most-used-title">
            <h2 id="most-used-title">Most used in this {{ KIND_NAMES[book.kind] }}</h2>
            <ul class="ingredient-chips">
              <li v-for="i in ingredients" :key="i.id">
                <a :href="`/search?source=${book.id}&i=${i.id}`">{{ i.name }}</a>
                <span class="count"
                  >{{ i.recipes }}<span class="visually-hidden"> recipes</span></span
                >
              </li>
              <li v-if="book.ingredients.length > 12">
                <button type="button" class="chip-toggle" @click="allIngredients = !allIngredients">
                  {{ allIngredients ? "Show fewer" : `Show all ${book.ingredients.length}` }}
                </button>
              </li>
            </ul>
          </section>

          <!-- Only once half its recipes have theirs recorded
               (routers/sources.py: equipment_known). -->
          <section v-if="book.asks_for" class="asks-for" aria-labelledby="asks-title">
            <h2 id="asks-title">What it asks for</h2>
            <ul class="asks-rows">
              <li v-if="book.asks_for.nothing_special">
                <span class="asks-name">Nothing special</span>
                <span class="asks-dots" aria-hidden="true"></span>
                <!-- The dots say nothing aloud: a colon does, between the two. -->
                <span class="asks-count"
                  ><span class="visually-hidden">: </span
                  >{{ counted(book.asks_for.nothing_special) }}</span
                >
              </li>
              <li v-for="e in book.asks_for.equipment" :key="e.id">
                <a :href="`/equipment/${e.id}`" class="asks-name">{{ e.name }}</a>
                <span class="asks-dots" aria-hidden="true"></span>
                <span class="asks-count"
                  ><span class="visually-hidden">: </span>{{ counted(e.recipes) }}</span
                >
              </li>
            </ul>
          </section>

          <section
            v-if="book.open_library_url || book.host || edition?.open_library_url"
            class="source-elsewhere"
          >
            <h2>Elsewhere</h2>
            <p v-if="book.host">
              <a :href="`https://${book.host}`" rel="nofollow noopener">{{ book.host }}</a>
            </p>
            <p v-if="book.open_library_url">
              <a :href="book.open_library_url">See it on Open Library</a>
            </p>
            <p v-if="edition?.open_library_url">
              <a :href="edition.open_library_url">This edition on Open Library</a>
            </p>
          </section>

          <!-- Open Library asks for a courtesy link back where its data is shown;
               a cover from Hardcover or ISBNdb says so too, though neither asks. -->
          <p v-if="isBook" class="status credit-line">
            Book details<template v-if="!coversFrom.length"> and covers</template> from
            <template v-if="detailsFromIsbndb"><a href="https://isbndb.com">ISBNdb</a> and </template
            ><a href="https://openlibrary.org">Open Library</a
            ><template v-if="coversFrom.length"
              >; covers from
              <template v-for="(c, i) in coversFrom" :key="c"
                ><template v-if="i"> and </template
                ><a :href="c === 'ISBNdb' ? 'https://isbndb.com' : 'https://hardcover.app'">{{
                  c
                }}</a></template
              ></template
            >.
          </p>
        </aside>
      </div>

      <section v-if="book.manageable && book.private && myGroups" class="source-section">
        <h2>Shared with</h2>
        <form v-if="myGroups.length" class="recipe-form" @submit.prevent="saveSharing">
          <label v-for="g in myGroups" :key="g.id" class="check"
            ><input v-model="sharing" type="checkbox" :value="g.id" /> {{ g.name }}</label
          >
          <p class="help">
            Everyone in a checked group sees this collection; its editors and admins can add and
            change recipes. Only you can rename, delete or share it.
          </p>
          <button type="submit" class="primary">Save</button>
          <p v-if="shareNote" class="status" role="status">{{ shareNote }}</p>
        </form>
        <p v-else class="status">
          To share it with your family, <a href="/groups">make a group</a> and invite them.
        </p>
      </section>

      <section v-if="adminTools && isBook" id="open-library" class="source-section">
        <OpenLibraryLink v-if="!book.open_library_url" :book="book" />
        <OpenLibraryCheck v-else :book-id="book.id" @taken="load" />
      </section>

      <BookCovers
        v-if="adminTools && isBook && book.editions.length"
        :id="book.id"
        :title="book.title"
        :editions="book.editions"
      />
      <BookMerge v-if="adminTools && isBook" :id="book.id" :title="book.title" />
      <BookSplit
        v-if="adminTools && isBook && book.editions.length > 1"
        :id="book.id"
        :title="book.title"
        :editions="book.editions"
      />
      <ReportButton v-if="!book.private" kind="source" :id="id" />
      <HistoryPanel kind="sources" :id="id" :can-revert="!!user?.may_edit" />
    </template>
  </article>
</template>

<style scoped>
.source-page {
  /* The cover's width where it hangs; it is half again as tall. */
  --cover-w: 11.5rem;
  --hang: 70px;
}

/* The band: the cover beside the title. */
.book-head {
  display: grid;
  grid-template-columns: 6rem minmax(0, 1fr);
  gap: 1rem;
  align-items: start;
}
/* A card's cover leaves room for the title under it; this one has none. */
.book-cover :deep(.cover) {
  margin-bottom: 0;
  border-radius: 4px;
  box-shadow: var(--cover-shadow);
}
.book-titles {
  min-width: 0;
}
.book-titles p {
  margin: 0.5rem 0 0;
  color: var(--muted);
  overflow-wrap: anywhere;
}
.book-titles .kind {
  margin: 0 0 0.375rem;
  font-size: var(--text-sm);
  font-weight: 600;
  letter-spacing: 0.04em;
  text-transform: uppercase;
}
.book-titles .subtitle {
  font-size: var(--text-lg);
}
/* Who wrote it: the band's own ivory, underlined; the mustard is the
   link back's and the button's. */
.book-titles .credits {
  color: var(--fg);
}
.book-titles .credits a {
  color: var(--fg);
  font-weight: 700;
}
/* Searching in it: an outline pill, as the shelf's are. */
.band-search {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  box-sizing: border-box;
  min-height: 2.75rem;
  border-radius: 999px;
  text-align: center;
}
.source-page :deep(.band-actions .shelf-button) {
  margin: 0;
}
/* Under 56rem the title is beside a small cover: smaller, so a long one
   isn't a word a line (Ray's round 4 list, B12: seven lines, at the
   page's size). The buttons are under them, across the page. */
@media not all and (min-width: 56rem) {
  .book-titles h1 {
    font-size: var(--text-2xl);
    line-height: 1.1;
  }
  .book-titles .subtitle {
    font-size: var(--text-md);
  }
  /* No wider than the page, whatever is in them: a shelf's name in the
     Shelf box may be sixty letters, and the row was as wide as the box
     wanted (450px on a 360px phone). */
  .source-page :deep(.band-actions) {
    flex-basis: 100%;
    min-width: 0;
    max-width: 100%;
  }
  .source-page :deep(.band-actions > *) {
    flex: 1 1 100%;
    min-width: 0;
  }
  /* An author's name is 44px to tap, with the lines where they were: the
     link reaches up and down, and the margins take it back. */
  .book-titles .credits a {
    display: inline-block;
    margin-block: -0.75rem;
    padding-block: 0.75rem;
  }
}
@media (min-width: 56rem) {
  .book-head {
    grid-template-columns: 7.75rem minmax(0, 1fr);
    gap: 1.5rem;
  }
  /* The title is under the link back, not half-way down a band that the
     buttons beside it have made tall. */
  .source-page :deep(.band-head) {
    flex-wrap: nowrap;
    align-items: flex-start;
  }
  /* Having it and searching in it: one under the other, at the right. */
  .source-page :deep(.band-actions) {
    flex: none;
    flex-direction: column;
    align-items: stretch;
    width: 15rem;
  }
  .source-page :deep(.band-actions .shelf-pills) {
    flex-direction: column;
  }
  /* A book's cover hangs 70px below the band's edge. It is placed from the
     band's foot and its left edge, and the band keeps room for it: its
     words start past the cover, and it is never shorter than the cover
     needs. */
  .hangs :deep(.page-band) {
    position: relative;
    display: flex;
    flex-direction: column;
    justify-content: center;
    box-sizing: border-box;
    min-height: calc(var(--cover-w) * 1.5 - var(--hang) + 1.5rem);
    padding-left: calc(var(--cover-w) + 2.5rem);
  }
  .hangs .book-head {
    display: block;
  }
  .hangs .book-cover {
    position: absolute;
    bottom: calc(-1 * var(--hang));
    left: 0;
    z-index: 1;
    width: var(--cover-w);
  }
  /* What's first under the band is beside the cover's foot, and what
     follows starts under it: the band's own margin is 1.5rem of the 70px. */
  .hangs .source-lede {
    min-height: calc(var(--hang) - 1rem);
    padding-left: calc(var(--cover-w) + 2.5rem);
  }
}

/* Under the band: the recipes, and what's beside them. */
.source-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 2rem;
}
@media (min-width: 56rem) {
  .source-layout:not(.no-aside) {
    grid-template-columns: minmax(0, 1fr) 19rem;
    gap: 3.5rem;
  }
}
.source-main {
  min-width: 0;
}
.source-lede > :first-child {
  margin-top: 0;
}
.source-lede p {
  margin: 0.25rem 0;
}
.edition-line {
  color: var(--muted);
  overflow-wrap: anywhere;
}
.synopsis {
  max-width: 44rem;
  margin-top: 1rem;
  font-size: 1.0625rem;
  line-height: 1.6;
}
.synopsis p,
.synopsis ul {
  margin: 0 0 0.5rem;
}
.synopsis-cut {
  display: -webkit-box;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 4;
  line-clamp: 4;
}
.synopsis-from {
  font-size: var(--text-sm);
}
.synopsis-from button.link {
  min-height: 2.75rem;
  font-size: inherit;
}

/* The shops, where the page is one column: ruled off, over the recipes. */
#source-buy-first:not(:empty) {
  margin-top: 1.5rem;
  padding: 1.25rem 0;
  border-block: 1px solid var(--line);
}

.source-tools {
  margin-top: 1rem;
}
.source-tools .actions {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  gap: 0.5rem;
}
@media (max-width: 40rem) {
  .source-tools .actions {
    margin-top: 0.75rem;
  }
  .source-tools .actions:not(.open) {
    display: none;
  }
}

/* The recipes: a count, how they're ordered, and a rule under both. */
.source-recipes {
  margin-top: 2rem;
}
.recipes-head {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  justify-content: space-between;
  gap: 0.5rem 1rem;
  padding-bottom: 0.75rem;
  border-bottom: 2px solid var(--fg);
}
.recipes-head h2 {
  margin: 0;
  font-size: var(--text-xl);
}
.recipes-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem 0.75rem;
  min-width: 0;
}
.order-label {
  color: var(--muted);
}
.recipes-controls :is(input, select) {
  min-width: 0;
  max-width: 100%;
}
@media (max-width: 40rem) {
  .recipes-controls,
  .recipes-controls input {
    flex: 1 1 100%;
  }
}
/* A chapter at a time, in two columns where there's room: down the first,
   then the second, as a book's index reads. A chapter's name stays with
   its first recipe, and a recipe is never cut between columns. */
/* The space over the first chapter's name is the list's own, not the
   name's: a name at the top of the second column loses its margin to the
   break, and sat 12px higher than the first column's. */
.recipe-groups {
  margin-top: 0.25rem;
  padding-top: 0.75rem;
}
@media (min-width: 56rem) {
  .recipe-groups {
    columns: 2;
    column-gap: 3rem;
  }
}
.chapter-name {
  margin: 1.25rem 0 0.125rem;
  font-size: var(--text-lg);
  break-after: avoid;
  overflow-wrap: anywhere;
}
.recipe-group:first-child .chapter-name {
  margin-top: 0;
}
.chapter-rows {
  margin: 0;
  padding: 0;
  list-style: none;
}
.recipe-group.named .chapter-rows {
  padding-left: 1.25rem;
}
/* A row is the height of its link, 44px to tap: a list item's own margin
   under it made three hundred of them a fifth longer. */
.chapter-rows :deep(.index-row) {
  margin: 0;
  break-inside: avoid;
}
.chapter-rows :deep(.index-where) {
  margin: -0.5rem 0 0.375rem;
}
.chapter-rows .badge:first-child {
  margin-left: 0;
}
.recipes-foot {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem 1rem;
  margin-top: 1rem;
}
.recipes-foot p {
  margin: 0;
}
.absent {
  margin: 0.75rem 0 0;
}
.absent button.link {
  min-height: 2.75rem;
}

/* Beside the recipes: its parts under one another, a rule between them. */
.source-aside {
  display: grid;
  gap: 1.25rem;
  align-content: start;
  min-width: 0;
}
.source-aside > * {
  margin: 0;
  padding: 1.25rem 0 0;
  border-top: 1px solid var(--line);
}
.source-aside > :first-child {
  padding-top: 0;
  border-top: none;
}
.source-aside h2,
#source-buy-first h2 {
  margin: 0 0 0.5rem;
  font-size: var(--text-lg);
}
.source-aside section > p {
  margin: 0.25rem 0 0;
}
.edition-pages {
  margin-top: 0.75rem !important;
  color: var(--muted);
  font-size: var(--text-sm);
  overflow-wrap: anywhere;
}
/* What it uses most: chips, each a search within it. */
.most-used .ingredient-chips li {
  border-color: transparent;
  background: var(--chip);
}
.most-used .ingredient-chips a {
  color: var(--fg);
  font-weight: 600;
  text-decoration: none;
}
.most-used .ingredient-chips a:hover,
.most-used .ingredient-chips a:focus-visible {
  text-decoration: underline;
}
/* What it asks for: a row a thing, dots, and how many recipes. */
.asks-rows {
  margin: 0;
  padding: 0;
  list-style: none;
}
.asks-rows li {
  display: flex;
  align-items: center;
  gap: 0.375rem;
  min-height: 2.75rem;
}
.asks-name {
  min-width: 0;
  overflow-wrap: anywhere;
}
.asks-rows a {
  display: inline-flex;
  align-items: center;
  min-height: 2.75rem;
  color: var(--fg);
  text-decoration: none;
}
.asks-rows a:hover,
.asks-rows a:focus-visible {
  text-decoration: underline;
}
.asks-dots {
  flex: 1 1 1.5rem;
  min-width: 1rem;
  margin-top: 0.5em;
  border-bottom: 2px dotted var(--leader);
}
.asks-count {
  flex: none;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}
.source-elsewhere p a {
  display: inline-flex;
  align-items: center;
  min-height: 2.75rem;
}
.credit-line {
  font-size: var(--text-sm);
}
</style>
