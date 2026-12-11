<script setup lang="ts">
// An author's page (Ray's redesign spec, 2026-12-08, its 3.6). On the band,
// how much of theirs is indexed. Under it, their books standing on a shelf
// with the titles listed beside, and their top rated recipes as an index;
// beside those, what's known about them, what they cook with most, and what
// their recipes ask for. Fixing the author is under both.
import PageBand from "../components/PageBand.vue";
import AdminBand from "../components/AdminBand.vue";
import SourceCover from "../components/SourceCover.vue";
import OptionList from "../components/OptionList.vue";
import { computed, onMounted, ref, watch } from "vue";
import HistoryPanel from "../components/HistoryPanel.vue";
import IndexRow from "../components/IndexRow.vue";
import ReportButton from "../components/ReportButton.vue";
import Shelf, { type ShelfBook } from "../components/Shelf.vue";
import { coverColor } from "../coverColor";
import { aboutIt, type Listed } from "../ingredients";
import { useMedia, useNarrow } from "../narrow";
import {
  addLink,
  type Author,
  type AuthorSummary,
  fetchAuthor,
  lifespan,
  listAuthors,
  mergeAuthor,
  removeLink,
  saveAuthor,
  setWikidata,
} from "../authors";
import { KIND_NAMES, MAX_SEARCHED_SOURCES, shownTitle } from "../books";
import type { Me } from "../me";

const props = defineProps<{ id: string; user: Me | null | undefined }>();
const author = ref<Author | null>(null);
const missing = ref(false);
const failed = ref(false);

// Fixing it, for admins.
const name = ref("");
const kind = ref<Author["kind"]>("person");
const linkUrl = ref("");
const linkLabel = ref("");
const error = ref("");
const busy = ref(false);

async function load() {
  try {
    const found = await fetchAuthor(props.id);
    if (found === null) missing.value = true;
    else {
      author.value = found;
      name.value = found.name;
      kind.value = found.kind;
      wikidataRef.value = found.wikidata_url?.split("/").pop() ?? "";
      document.title = `${found.name} · OpenLarder`;
    }
  } catch {
    failed.value = true;
  }
}

async function act(work: () => Promise<unknown>) {
  error.value = "";
  busy.value = true;
  try {
    await work();
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    busy.value = false;
  }
}

const save = () =>
  act(async () => {
    await saveAuthor(props.id, name.value, kind.value);
    await load();
  });

// Which Wikidata item the author is, for admins; its facts come with it.
const wikidataRef = ref("");
const saveWikidata = (reference: string | null) =>
  act(async () => {
    author.value = await setWikidata(props.id, reference);
    wikidataRef.value = author.value.wikidata_url?.split("/").pop() ?? "";
  });

// What's known about them: that it's an organization (a person goes
// unsaid), years, country; and the website unless it's a link already.
const facts = computed(() => {
  const a = author.value;
  if (!a) return [];
  return [a.kind === "organisation" ? "Organization" : "", lifespan(a), a.country ?? ""].filter(
    Boolean,
  );
});
const website = computed(() => {
  const a = author.value;
  return a?.website && !a.links.some((l) => l.url === a.website) ? a.website : null;
});
// A website as people say it: "example.com".
function host(url: string): string {
  try {
    return new URL(url).host.replace(/^www\./, "");
  } catch {
    return "Website";
  }
}
// Years, country and website are Wikidata's, so it's credited beside them;
// with none of those shown it's one more link.
const fromWikidata = computed(() => {
  const a = author.value;
  return !!a?.wikidata_url && !!(a.born_year || a.died_year || a.country || a.website);
});
const hasAbout = computed(() => {
  const a = author.value;
  return (
    !!a && (facts.value.length > 0 || a.links.length > 0 || !!(a.website || a.open_library_url || a.wikidata_url))
  );
});

const add = () =>
  act(async () => {
    const link = await addLink(props.id, linkUrl.value, linkLabel.value);
    author.value!.links.push(link);
    linkUrl.value = "";
    linkLabel.value = "";
  });

// Merging: another record of this person into this one, or this one into
// another found by typing.
async function merge(gone: AuthorSummary | Author, kept: AuthorSummary | Author) {
  const message =
    `Merge “${gone.name}” into “${kept.name}”?

` +
    `Everything credited to “${gone.name}” will be credited to “${kept.name}”. ` +
    "Each book or site still prints the name it prints.";
  if (!confirm(message)) return;
  await act(async () => {
    await mergeAuthor(gone.id, kept.id);
    if (kept.id === props.id) await load();
    else location.href = `/authors/${kept.id}`;
  });
}

const mergeQuery = ref("");
const candidates = ref<AuthorSummary[]>([]);
let asked = 0;
let timer: ReturnType<typeof setTimeout> | undefined;
watch(mergeQuery, () => {
  clearTimeout(timer);
  timer = setTimeout(async () => {
    const mine = ++asked;
    const q = mergeQuery.value.trim();
    const found = q ? (await listAuthors(q).catch(() => null))?.authors : [];
    if (mine === asked && found) candidates.value = found.filter((a) => a.id !== props.id).slice(0, 8);
  }, 200);
});

const remove = (link: Author["links"][number]) =>
  act(async () => {
    if (!confirm(`Remove the link to ${link.label ?? link.url}?`)) return;
    await removeLink(props.id, link.id);
    author.value!.links = author.value!.links.filter((x) => x.id !== link.id);
  });

const counted = (n: number, word = "recipe") => `${n.toLocaleString()} ${word}${n === 1 ? "" : "s"}`;

// "2 books", "1 magazine", "3 TV shows", by what they've made; "4 sources"
// for a mix.
const sourcesCount = computed(() => {
  const kinds = [...new Set(author.value?.sources.map((s) => s.kind))];
  return counted(
    author.value?.sources.length ?? 0,
    kinds.length === 1 ? (KIND_NAMES[kinds[0]] ?? "source") : "source",
  );
});
const indexed = computed(() => {
  const a = author.value;
  if (!a?.sources.length) return "Nothing of theirs is indexed yet";
  return a.recipes
    ? `${sourcesCount.value} and ${counted(a.recipes)} indexed`
    : `${sourcesCount.value}, with no recipes indexed yet`;
});

// "photographer", or "author and photographer"; plain authorship goes unsaid.
function roles(list: string[]) {
  return list.length === 1 && list[0] === "author" ? "" : list.join(" and ");
}

// Under a book's title: "2012, 105 recipes indexed · photographer · printed
// as “A. Author”".
function about(b: Author["sources"][number]): string {
  const indexed = b.recipes ? `${counted(b.recipes)} indexed` : "no recipes indexed yet";
  return [
    [b.year, indexed].filter(Boolean).join(", "),
    roles(b.roles),
    b.name !== author.value?.name ? `printed as “${b.name}”` : "",
  ]
    .filter(Boolean)
    .join(" · ");
}

// Their books stand as covers while they fit side by side, and as spines
// past that (components/Shelf.vue). Six covers is the spec's number, on a
// desktop; four fit the narrower column between a phone and that, and
// three a phone, at about 100px each: six there would be 46px wide.
const narrow = useNarrow();
const roomy = useMedia("(min-width: 72rem)");
const asCovers = computed(
  () => (author.value?.sources.length ?? 0) <= (narrow.value ? 3 : roomy.value ? 6 : 4),
);
// The titles are listed beside the covers while there's room for both, and
// under the shelf otherwise.
const beside = computed(() => {
  const n = author.value?.sources.length ?? 0;
  return asCovers.value && (n === 1 || (n === 2 && !narrow.value) || (n === 3 && roomy.value));
});
const spines = computed<ShelfBook[]>(() =>
  (author.value?.sources ?? []).map((b) => ({
    id: b.id,
    title: shownTitle(b).title,
    by: b.name,
    href: `/sources/${b.id}`,
    color: b.cover_color,
    recipes: b.recipes,
  })),
);

// Under a top rated recipe's source: its issue or episode, and its rating
// as a source's page says it in Top rated order.
function rated(r: Listed): string {
  const from = r.ratings === 1 ? "1 rating" : `${(r.ratings ?? 0).toLocaleString()} ratings`;
  return [aboutIt({ ...r, spoons: null }), `${r.spoons} of 5 spoons, from ${from}`]
    .filter(Boolean)
    .join(" · ");
}

// An ingredient they cook with leads to a search for it in their sources;
// with more sources than a search takes, to the ingredient's own page.
function cooksWith(ingredient: string): string {
  const sources = author.value?.sources ?? [];
  if (sources.length > MAX_SEARCHED_SOURCES) return `/ingredients/${ingredient}`;
  return `/search?${new URLSearchParams([["i", ingredient], ...sources.map((s) => ["source", s.id])])}`;
}

onMounted(load);
</script>

<template>
  <article class="wide author-page">
    <!-- With nothing to show, still the band, a heading and the way back
         (the redesign's acceptance checks: every page has them). -->
    <template v-if="missing || failed">
      <PageBand :trail="[{ href: '/authors', label: 'Authors' }]">
        <h1>{{ missing ? "Not found" : "Something went wrong" }}</h1>
      </PageBand>
      <p v-if="missing">There's no author here. The link may be wrong.</p>
      <p v-else role="alert">This author couldn't be loaded. Try reloading the page.</p>
    </template>
    <p v-else-if="!author" class="status">Loading…</p>
    <template v-else>
      <AdminBand v-if="user?.may_edit" id="admin-here" label="This author" before="Admin: ">
        <a href="#author-name">Edit name and kind</a>
        <a href="#link-url">Edit links</a>
        <a href="#wikidata-item">Wikidata</a>
        <span v-if="author.same_name.length">
          Possible duplicate:
          <a :href="`/authors/${author.same_name[0].id}`">{{ author.same_name[0].name }}</a>
          ·
          <a href="#same-name">Merge</a>
        </span>
      </AdminBand>

      <PageBand :trail="[{ href: '/authors', label: 'Authors' }]">
        <h1>{{ author.name }}</h1>
        <p class="status">{{ indexed }}</p>
      </PageBand>

      <div class="source-layout">
        <div class="source-main">
          <section
            v-if="author.sources.length"
            class="author-sources"
            aria-labelledby="author-sources-title"
          >
            <h2 id="author-sources-title">{{ sourcesCount }}</h2>
            <div class="author-shelf" :class="{ beside }">
              <!-- The covers say nothing a title in the list doesn't, so
                   they're a picture to tap, not a second link to hear. -->
              <ul v-if="asCovers" class="author-covers">
                <li v-for="b in author.sources" :key="b.id">
                  <a :href="`/sources/${b.id}`" class="cover-card" aria-hidden="true" tabindex="-1">
                    <SourceCover
                      :src="b.cover_url"
                      :title="shownTitle(b).title"
                      :byline="b.name"
                      :kind="b.kind"
                      eager
                    />
                  </a>
                </li>
              </ul>
              <Shelf v-else :books="spines" labelledby="author-sources-title" />
              <ul class="author-books">
                <li v-for="b in author.sources" :key="b.id">
                  <a :href="`/sources/${b.id}`">{{ shownTitle(b).title }}</a>
                  <span class="about muted">{{ about(b) }}</span>
                </li>
              </ul>
            </div>
          </section>

          <!-- Left off when there are none, not filled with some other
               ranking (routers/ratings.py). -->
          <section
            v-if="author.top_rated.length"
            class="item-recipes author-rated"
            aria-labelledby="top-rated-title"
          >
            <div class="recipes-head">
              <h2 id="top-rated-title">Top rated recipes</h2>
            </div>
            <ul class="index-list">
              <IndexRow
                v-for="r in author.top_rated"
                :key="r.id"
                :href="`/recipes/${r.id}`"
                :title="r.title"
                :pages="r.pages"
                :color="coverColor(r.source_title, r.cover_color)"
              >
                <template #where>
                  <a :href="`/sources/${r.source_id}`">{{ r.source_title }}</a> · {{ rated(r) }}
                </template>
              </IndexRow>
            </ul>
          </section>
        </div>

        <aside class="source-aside" aria-label="About this author">
          <section v-if="hasAbout" class="author-about" aria-labelledby="about-title">
            <h2 id="about-title">About</h2>
            <p v-if="facts.length" class="author-facts">{{ facts.join(" · ") }}</p>
            <ul
              v-if="
                website ||
                author.links.length ||
                author.open_library_url ||
                (author.wikidata_url && !fromWikidata)
              "
              class="author-links"
            >
              <li v-if="website">
                <a :href="website" rel="nofollow noopener">{{ host(website) }}</a>
              </li>
              <li v-for="link in author.links" :key="link.id">
                <a :href="link.url" rel="nofollow noopener">{{ link.label ?? link.url }}</a>
                <button
                  v-if="user?.may_edit"
                  type="button"
                  class="remove"
                  :disabled="busy"
                  :aria-label="`Remove the link to ${link.label ?? link.url}`"
                  @click="remove(link)"
                >
                  ×
                </button>
              </li>
              <li v-if="author.open_library_url">
                <a :href="author.open_library_url">Open Library</a>
              </li>
              <li v-if="author.wikidata_url && !fromWikidata">
                <a :href="author.wikidata_url">Wikidata</a>
              </li>
            </ul>
            <p v-if="fromWikidata" class="author-credit muted">
              Facts from <a :href="author.wikidata_url!">Wikidata</a>.
            </p>
          </section>

          <!-- Each leads to a search for it in this author's sources. -->
          <section v-if="author.cooks_with.length" class="cooks-with" aria-labelledby="cooks-title">
            <h2 id="cooks-title">Cooks most with</h2>
            <ul class="band-chips on-page">
              <li v-for="c in author.cooks_with" :key="c.id">
                <a :href="cooksWith(c.id)"><span class="band-chip">{{ c.name }}</span></a>
              </li>
            </ul>
          </section>

          <!-- Only once half the recipes have theirs recorded
               (routers/sources.py: equipment_known). -->
          <section v-if="author.asks_for" class="asks-for" aria-labelledby="asks-title">
            <h2 id="asks-title">What the recipes ask for</h2>
            <ul class="asks-rows">
              <li v-if="author.asks_for.nothing_special">
                <span class="asks-name">Nothing special</span>
                <span class="asks-dots" aria-hidden="true"></span>
                <!-- The dots say nothing aloud: a colon does, between the two. -->
                <span class="asks-count"
                  ><span class="visually-hidden">: </span
                  >{{ counted(author.asks_for.nothing_special) }}</span
                >
              </li>
              <li v-for="e in author.asks_for.equipment" :key="e.id">
                <a :href="`/equipment/${e.id}`" class="asks-name">{{ e.name }}</a>
                <span class="asks-dots" aria-hidden="true"></span>
                <span class="asks-count"
                  ><span class="visually-hidden">: </span>{{ counted(e.recipes) }}</span
                >
              </li>
            </ul>
          </section>

          <section v-if="author.coauthors.length" class="credited-with" aria-labelledby="with-title">
            <h2 id="with-title">Credited with</h2>
            <ul class="asks-rows">
              <li v-for="c in author.coauthors" :key="c.id">
                <a :href="`/authors/${c.id}`" class="asks-name">{{ c.name }}</a>
                <span class="asks-dots" aria-hidden="true"></span>
                <span class="asks-count"
                  ><span class="visually-hidden">: </span>{{ counted(c.sources, "source") }}</span
                >
              </li>
            </ul>
          </section>
        </aside>
      </div>

      <!-- Under both columns, as wide as a form reads. -->
      <div class="item-more">
        <section v-if="user?.may_edit" class="fix-ingredient source-section">
          <h2>Fix this author</h2>
          <template v-if="author.same_name.length">
            <h3 id="same-name">Possibly the same person</h3>
            <ul class="recipe-list">
              <li v-for="a in author.same_name" :key="a.id">
                <a :href="`/authors/${a.id}`">{{ a.name }}</a>
                <span class="page-ref">{{ a.sources }} {{ a.sources === 1 ? "source" : "sources" }}</span>
                <button type="button" class="secondary small merge-here" :disabled="busy" @click="merge(a, author)">
                  Merge into this one
                </button>
              </li>
            </ul>
          </template>
          <p class="status">
            The author's own name, wherever it's shown for them. To change how one book prints it,
            edit the book.
          </p>
          <p v-if="error" class="error" role="alert">{{ error }}</p>
          <form class="recipe-form" @submit.prevent="save">
            <label for="author-name">Name</label>
            <input id="author-name" v-model="name" required maxlength="200" />
            <label for="author-kind">A person or an organization</label>
            <select id="author-kind" v-model="kind">
              <option value="person">Person</option>
              <option value="organisation">Organization</option>
            </select>
            <button type="submit" class="primary" :disabled="busy">Save</button>
          </form>
          <form class="recipe-form author-link-form" @submit.prevent="add">
            <label for="link-url">Add a link: their website or an account</label>
            <input
              id="link-url"
              v-model="linkUrl"
              type="url"
              required
              maxlength="500"
              placeholder="https://ottolenghi.co.uk"
            />
            <label for="link-label">Label (optional)</label>
            <input id="link-label" v-model="linkLabel" maxlength="100" placeholder="Website" />
            <button type="submit" class="primary" :disabled="busy">Add the link</button>
          </form>
          <form class="recipe-form author-wikidata" @submit.prevent="saveWikidata(wikidataRef)">
            <label for="wikidata-item">Wikidata item</label>
            <input
              id="wikidata-item"
              v-model="wikidataRef"
              autocomplete="off"
              maxlength="300"
              placeholder="Q214477, or a link to the item"
              aria-describedby="wikidata-help"
            />
            <p id="wikidata-help" class="help">
              Born and died, country and website come from it. An author with an Open Library
              record is usually found by that, from the Admin page.
            </p>
            <div class="row-actions">
              <button type="submit" class="primary" :disabled="busy || !wikidataRef.trim()">
                Use this item
              </button>
              <button
                v-if="author.wikidata_url"
                type="button"
                class="secondary small"
                :disabled="busy"
                @click="saveWikidata(null)"
              >
                Take it off
              </button>
            </div>
          </form>
          <div class="isbn-form author-merge">
            <label for="merge-author">Merge this author into another</label>
            <div class="row">
              <input
                id="merge-author"
                v-model="mergeQuery"
                type="search"
                autocomplete="off"
                placeholder="the one to keep"
              />
            </div>
            <OptionList
              v-slot="{ option: c }"
              :options="candidates"
              for="merge-author"
              :disabled="busy"
              @pick="(c) => merge(author!, c)"
            >
              {{ c.name }}
              <span class="page-ref">{{ c.sources }} {{ c.sources === 1 ? "source" : "sources" }}</span>
            </OptionList>
          </div>
        </section>
        <ReportButton kind="author" :id="id" />
        <HistoryPanel kind="authors" :id="id" :can-revert="!!user?.may_edit" />
      </div>
    </template>
  </article>
</template>
