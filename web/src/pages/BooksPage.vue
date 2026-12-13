<script setup lang="ts">
import PageBand from "../components/PageBand.vue";
import SourceCover from "../components/SourceCover.vue";
import { computed, nextTick, onMounted, ref, watch } from "vue";
import AdminBar from "../components/AdminBar.vue";
import AgreementPanel from "../components/AgreementPanel.vue";
import ShelfChooseBar from "../components/ShelfChooseBar.vue";
import { keptTicks } from "../checkedBooks";
import ShelfPicker from "../components/ShelfPicker.vue";
import WhichBook from "../components/WhichBook.vue";
import {
  addByIsbn,
  type BookChoice,
  addManually,
  addFamily,
  addPeriodical,
  addNamed,
  addShow,
  addWebsite,
  type BookSummary,
  type CuisineCount,
  KIND_NAMES,
  kindPlural,
  type MineChoice,
  listSources,
  shownAuthors,
  shownTitle,
} from "../books";
import type { Me } from "../me";
import { type Shelf, myShelves } from "../shelf";

const props = defineProps<{ user: Me | null | undefined }>();
document.title = "Sources · OpenLarder";

// The covers asked for at once, not when scrolled to: the grid's first row at
// its widest, six across. On a phone, two across, that is the first three rows.
const FIRST_ROW = 6;
const books = ref<BookSummary[] | null>(null);
const total = ref(0);
const failed = ref(false);
const loading = ref(false);
const isbn = ref("");
const addOpen = ref(false);
const adding = ref(false);
const error = ref("");

// A page of sources at a time, narrowed on the server as someone types (by
// title, subtitle, author or a website's address): the whole catalog is too
// much for one answer.
const params = new URLSearchParams(location.search);
const filter = ref(params.get("q") ?? "");
// Which kinds to show (all when none), and in what order.
const kinds = ref<string[]>(params.getAll("kind").filter((k) => k in KIND_NAMES));
const sort = ref<"title" | "recipes" | "recent" | "oldest" | "newest">(
  (["recipes", "recent", "oldest", "newest"] as const).find((s) => s === params.get("sort")) ??
    "title",
);
// When first published (*Ray, 2026-12-06*): a decade, as 1960, or any time.
const asDecade = (value: string | null) =>
  value && /^\d{0,3}0$/.test(value) && Number(value) <= 2100 ? Number(value) : null;
const decade = ref<number | null>(asDecade(params.get("decade")));
// A cuisine, by its tag's id (*Ray, 2026-12-06: a cookbook's country is
// its cuisine tags, made easier to browse*), or any.
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const cuisine = ref<string | null>(
  UUID.test(params.get("cuisine") ?? "") ? params.get("cuisine") : null,
);
// Only your books (*Ray, 2026-12-06*: the ones you have, on your shelves
// and those shared with you), so the decades and cuisines are yours. Asked
// for once it's known someone is signed in; until then, everyone's.
// Or the books not yours (*Ray, 2026-12-06: "we need to be able to show
// books that are *not* on a user's shelf too"; asked, both*): those you
// don't have, wanted and ordered ones among them, or those on none of your
// shelves. In the address as mine=1, mine=lacking or mine=unshelved.
const MINE_IN_ADDRESS: Record<string, MineChoice> = {
  "1": "have",
  lacking: "lacking",
  unshelved: "unshelved",
};
const mine = ref<MineChoice>(MINE_IN_ADDRESS[params.get("mine") ?? ""] ?? "");
const mineAsked = computed<MineChoice>(() => (props.user ? mine.value : ""));
// Which of them (*Ray, 2026-12-06*: a family's shelf, shared, left off by
// choice), as search keeps to shelves: all when none are checked.
const shelfIds = ref<string[]>(params.getAll("sh"));
const seenShelves = ref<Shelf[]>([]);
watch(
  () => props.user?.id,
  (id) => {
    if (id) myShelves(false).then((found) => (seenShelves.value = found.shelves), () => {});
  },
  { immediate: true },
);
// How many of each kind match the words.
const kindCounts = ref<Record<string, number>>({});
// And how many from each decade, and of each cuisine.
const decadeCounts = ref<Record<string, number>>({});
const cuisineCounts = ref<CuisineCount[]>([]);
const anyKind = computed(() => Object.values(kindCounts.value).reduce((a, b) => a + b, 0));
// Answers can arrive out of order as someone types; only the latest counts.
let asked = 0;

async function load(more = false) {
  const ticket = ++asked;
  loading.value = true;
  failed.value = false;
  try {
    const page = await listSources(
      filter.value,
      more ? (books.value?.length ?? 0) : 0,
      undefined,
      sort.value === "title" ? undefined : sort.value,
      kinds.value,
      0,
      decade.value,
      cuisine.value,
      mineAsked.value,
      shelfIds.value,
    );
    if (ticket !== asked) return;
    books.value = more ? [...(books.value ?? []), ...page.sources] : page.sources;
    total.value = page.total;
    kindCounts.value = page.kinds;
    decadeCounts.value = page.decades;
    cuisineCounts.value = page.cuisines;
  } catch {
    if (ticket === asked) failed.value = true;
  } finally {
    if (ticket === asked) loading.value = false;
  }
}

// The address keeps what's chosen, so a filtered list can be shared.
function remember() {
  const url = new URL(location.href);
  url.searchParams.delete("q");
  url.searchParams.delete("kind");
  url.searchParams.delete("sort");
  url.searchParams.delete("decade");
  url.searchParams.delete("cuisine");
  url.searchParams.delete("mine");
  url.searchParams.delete("sh");
  if (filter.value.trim()) url.searchParams.set("q", filter.value.trim());
  for (const kind of kinds.value) url.searchParams.append("kind", kind);
  if (sort.value !== "title") url.searchParams.set("sort", sort.value);
  if (decade.value !== null) url.searchParams.set("decade", String(decade.value));
  if (cuisine.value !== null) url.searchParams.set("cuisine", cuisine.value);
  if (mine.value) url.searchParams.set("mine", mine.value === "have" ? "1" : mine.value);
  if (mine.value) for (const id of shelfIds.value) url.searchParams.append("sh", id);
  history.replaceState(null, "", url);
}

let timer: ReturnType<typeof setTimeout> | undefined;
watch(filter, () => {
  clearTimeout(timer);
  timer = setTimeout(() => {
    remember();
    load();
  }, 200);
});
watch([kinds, sort, decade, cuisine, mineAsked, shelfIds], () => {
  remember();
  load();
});
onMounted(() => load());

function toggleKind(kind: string) {
  kinds.value = kinds.value.includes(kind)
    ? kinds.value.filter((k) => k !== kind)
    : [...kinds.value, kind];
}
// The kinds there are, most first, and any chosen that has none now.
const kindChoices = computed(() => {
  const found = Object.entries(kindCounts.value).sort((a, b) => b[1] - a[1]);
  for (const kind of kinds.value) if (!(kind in kindCounts.value)) found.push([kind, 0]);
  return found;
});
// The decades there are, newest first, and the one chosen if it has none.
const decadeChoices = computed(() => {
  const found = Object.entries(decadeCounts.value).map(([d, n]) => [Number(d), n]);
  if (decade.value !== null && !(String(decade.value) in decadeCounts.value))
    found.push([decade.value, 0]);
  return found.sort((a, b) => b[0] - a[0]);
});
// The cuisine chosen, by name, once the server has said; null if none is.
const cuisineName = computed(
  () => cuisineCounts.value.find((c) => c.id === cuisine.value)?.name ?? null,
);
const capitalised = (kind: string) => {
  const name = KIND_NAMES[kind] ?? "source";
  return name[0].toUpperCase() + name.slice(1);
};

// A family collection: anyone signed in adds one, private unless an admin
// makes it public; the tick box is required.
const familyName = ref("");
const familyPublic = ref(false);
const familyPrivate = computed(() => !familyPublic.value);
const familyAcknowledged = ref(false);
const familyError = ref("");
async function addCollection() {
  familyError.value = "";
  try {
    const { id } = await addFamily(familyName.value, familyPrivate.value, familyAcknowledged.value);
    location.href = `/sources/${id}`;
  } catch (e) {
    familyError.value = e instanceof Error ? e.message : String(e);
  }
}

// Adding a source other than a book by ISBN: a website (any address on it
// finds the site), or a magazine, newspaper, TV show, podcast, video
// channel, social media account or product by name.
type OtherKind =
  | "website"
  | "magazine"
  | "newspaper"
  | "tv_show"
  | "podcast"
  | "video_channel"
  | "social"
  | "packaging";
const siteKind = ref<OtherKind>("website");
const NAME_EXAMPLES: Record<OtherKind, string> = {
  website: "Smitten Kitchen",
  magazine: "Bon Appétit",
  newspaper: "The New York Times",
  tv_show: "Salt Fat Acid Heat",
  podcast: "The Sporkful",
  video_channel: "Binging with Babish",
  social: "Half Baked Harvest (Instagram)",
  packaging: "Quaker Old Fashioned Oats",
};
// Who a source is by, as the form asks it.
const WHO: Partial<Record<OtherKind, string>> = {
  tv_show: "Who hosts it",
  podcast: "Who hosts it",
  video_channel: "Who hosts it",
  social: "Whose account it is",
  packaging: "Who makes it",
};
const siteAddress = ref("");
const siteName = ref("");
const sitePaywalled = ref(false);
// Who writes it: names separated by commas.
const siteAuthors = ref("");
const siteError = ref("");
async function addSite() {
  siteError.value = "";
  try {
    const authors = siteAuthors.value.split(",").map((a) => a.trim()).filter(Boolean);
    const { id } =
      siteKind.value === "website"
        ? await addWebsite(siteAddress.value, siteName.value, sitePaywalled.value, authors)
        : siteKind.value === "magazine" || siteKind.value === "newspaper"
          ? await addPeriodical(siteKind.value, siteName.value, authors)
          : siteKind.value === "social" || siteKind.value === "packaging"
            ? await addNamed(siteKind.value, siteName.value, authors)
            : await addShow(siteKind.value, siteName.value, authors);
    location.href = `/sources/${id}`;
  } catch (e) {
    siteError.value = e instanceof Error ? e.message : String(e);
  }
}

// A book without an ISBN, or with one neither ISBNdb nor Open Library
// knows: then its panel is opened with the ISBN in it (`add`).
const handOpen = ref(false);
const handTitle = ref("");
const handAuthors = ref("");
const handYear = ref("");
const handIsbn = ref("");
const handError = ref("");
async function addByHand() {
  handError.value = "";
  try {
    const authors = handAuthors.value.split(",").map((a) => a.trim()).filter(Boolean);
    const year = handYear.value.trim() ? Number(handYear.value) : null;
    const { id } = await addManually(handTitle.value, authors, year, handIsbn.value);
    location.href = `/sources/${id}`;
  } catch (e) {
    handError.value = e instanceof Error ? e.message : String(e);
  }
}

const reload = () => location.reload();

// Ticking books to put on your shelf or want list at once (*Ray,
// 2026-12-06: "tick books in lists"*). Books only: a website or a family
// collection doesn't go on a shelf. Kept across "Show more" and a change of
// words, so a list can be gathered from several searches; and across a
// reload, kept in the tab with search's (checkedBooks.ts).
const { choosing, ticked } = keptTicks(() => props.user);
const anyBooks = computed(() => books.value?.some((b) => b.kind === "book") ?? false);

// Where the ISBN's Open Library work has been split here: which book it's
// of, asked (WhichBook.vue).
const which = ref<{ asked: string; choices: BookChoice[] } | null>(null);

async function add(into: string | null = null) {
  adding.value = true;
  error.value = "";
  try {
    const added = await addByIsbn(isbn.value, into);
    if ("choices" in added) {
      which.value = added;
      adding.value = false;
      return;
    }
    if ("unknown" in added) {
      // Nobody has it: say so, and open the form for adding it by hand with
      // the ISBN already in it.
      error.value = added.unknown;
      handIsbn.value = isbn.value.trim();
      handOpen.value = true;
      adding.value = false;
      await nextTick();
      document.getElementById("hand-title")?.focus();
      return;
    }
    // A full load, so the new book's page fetches what was just stored.
    location.href = `/sources/${added.id}`;
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
    adding.value = false;
  }
}
</script>

<template>
  <AdminBar v-if="user?.may_edit" :user="user" />
  <article class="wide sources-page">
    <PageBand>
      <h1>Sources</h1>
      <p class="muted">
        Cookbooks, websites, magazines, shows and more, with the recipes indexed from them.
        <a href="/authors">Browse by author</a>
      </p>
      <!-- The box to find one with is on the band, under the title (Ray's
           redesign spec, 3.10); what narrows and orders the list, and the
           ways to add a source, stay over the list. -->
      <template #extra>
        <div class="list-find">
          <label for="book-filter">Find a source</label>
          <input
            id="book-filter"
            v-model="filter"
            type="search"
            autocomplete="off"
            placeholder="Title, author or website"
          />
          <!-- Requests is in the footer; this is where someone wants it. -->
          <p class="help request-prompt">
            Can't find a source? <a href="/requests">Request it</a>
          </p>
        </div>
      </template>
    </PageBand>

    <!-- Four ways to add one are four rows of buttons on a phone, above the
         search box: there they're behind one button (Ray's round 4 list, B9,
         2026-11-14). Someone with only the one way sees it as it was. -->
    <button
      v-if="user?.may_claim && user.agreed"
      type="button"
      class="secondary fold-toggle add-toggle"
      :aria-expanded="addOpen"
      aria-controls="add-panels"
      @click="addOpen = !addOpen"
    >
      Add a source
      <svg viewBox="0 0 10 6" aria-hidden="true"><path d="M1 1l4 4 4-4" /></svg>
    </button>
    <div
      v-if="user"
      id="add-panels"
      class="add-panels"
      :class="{ several: user.may_claim && user.agreed, open: addOpen }"
    >
      <!-- Contributors add books, which wait for review; the agreement first. -->
      <AgreementPanel v-if="user.may_claim && !user.agreed" :agreed="false" @accepted="reload" />
      <p v-if="user.may_claim && !user.may_edit && !user.trusted && user.agreed" class="muted add-note">
        Books you add wait for a moderator's review before anyone else sees them.
      </p>
      <details v-if="user.may_claim && user.agreed" class="add-panel">
        <summary>Add a book by ISBN</summary>
        <form class="isbn-form" @submit.prevent="add()">
          <label for="isbn">ISBN</label>
          <div class="row">
            <input
              id="isbn"
              v-model="isbn"
              @input="which = null"
              inputmode="numeric"
              autocomplete="off"
              placeholder="978-0-393-54111-3"
              required
              :aria-invalid="error ? 'true' : undefined"
              aria-describedby="isbn-error"
            />
            <button type="submit" class="primary" :disabled="adding">
              {{ adding ? "Looking it up…" : "Add" }}
            </button>
          </div>
          <p v-if="error" id="isbn-error" class="error" role="alert">{{ error }}</p>
          <WhichBook
            v-if="which"
            name="isbn-which"
            :question="which.asked"
            :choices="which.choices"
            :busy="adding"
            @choose="add"
          />
        </form>
      </details>
      <details
        v-if="user.may_claim && user.agreed"
        class="add-panel"
        :open="handOpen"
        @toggle="handOpen = ($event.target as HTMLDetailsElement).open"
      >
        <summary>Add a book by hand</summary>
        <form class="recipe-form" @submit.prevent="addByHand">
          <label for="hand-title">Title</label>
          <input id="hand-title" v-model="handTitle" required maxlength="300" />
          <label for="hand-authors">Authors (optional; separate names with commas)</label>
          <input id="hand-authors" v-model="handAuthors" maxlength="500" />
          <label for="hand-year">Year (optional)</label>
          <input id="hand-year" v-model="handYear" inputmode="numeric" maxlength="4" />
          <label for="hand-isbn">ISBN, if it has one (optional)</label>
          <input id="hand-isbn" v-model="handIsbn" inputmode="numeric" maxlength="40" />
          <p v-if="handError" class="error" role="alert">{{ handError }}</p>
          <button type="submit" class="primary">Add the book</button>
        </form>
      </details>
      <details v-if="user.may_edit && user.agreed" class="add-panel">
        <summary>Add another kind of source</summary>
        <form class="recipe-form site-form" @submit.prevent="addSite">
          <label for="site-kind">What it is</label>
          <select id="site-kind" v-model="siteKind">
            <option value="website">A website</option>
            <option value="magazine">A magazine</option>
            <option value="newspaper">A newspaper</option>
            <option value="tv_show">A TV show</option>
            <option value="podcast">A podcast</option>
            <option value="video_channel">A video channel</option>
            <option value="social">A social media account</option>
            <option value="packaging">A product's packaging</option>
          </select>
          <template v-if="siteKind === 'website'">
            <label for="site-address">Any page on it</label>
            <input
              id="site-address"
              v-model="siteAddress"
              required
              autocomplete="off"
              placeholder="https://smittenkitchen.com"
            />
            <label for="site-name">What it calls itself (optional)</label>
            <input id="site-name" v-model="siteName" maxlength="300" placeholder="Smitten Kitchen" />
          </template>
          <template v-else>
            <label for="site-name">Its name</label>
            <input
              id="site-name"
              v-model="siteName"
              required
              maxlength="300"
              :placeholder="NAME_EXAMPLES[siteKind]"
            />
          </template>
          <label for="site-authors"
            >{{ WHO[siteKind] ?? "Who writes it" }} (optional; separate names with
            commas)</label
          >
          <input id="site-authors" v-model="siteAuthors" maxlength="500" placeholder="Deb Perelman" />
          <label v-if="siteKind === 'website'" class="check"
            ><input v-model="sitePaywalled" type="checkbox" /> Behind a subscription</label
          >
          <p v-if="siteError" class="error" role="alert">{{ siteError }}</p>
          <button type="submit" class="primary">Add the {{ KIND_NAMES[siteKind] }}</button>
        </form>
      </details>
      <details class="add-panel">
        <summary>Add a family collection</summary>
        <form class="recipe-form family-form" @submit.prevent="addCollection">
          <label for="family-name">Its name</label>
          <input
            id="family-name"
            v-model="familyName"
            required
            maxlength="300"
            placeholder="Grandma's recipe box"
          />
          <p class="help">
            A recipe box, a church or school cookbook, a class's handouts: recipes your family keeps.
          </p>
          <div class="notice">
            <p>
              <strong>What OpenLarder keeps:</strong> the collection's name, each recipe's title and
              the names of its ingredients. Never amounts or the method.
            </p>
            <p v-if="familyPrivate">
              <strong>Who sees it:</strong> only you. It isn't listed, searched or counted for anyone
              else, admins included. The people who run the site can reach anything stored on it, as
              on any website.
            </p>
            <p v-else>
              <strong>Who sees it:</strong> everyone. It becomes part of OpenLarder's open data,
              which anyone may copy under the ODbL.
            </p>
          </div>
          <label v-if="user.may_edit" class="check"
            ><input v-model="familyPublic" type="checkbox" /> Public, for everyone</label
          >
          <label class="check"
            ><input v-model="familyAcknowledged" type="checkbox" required /> I understand what
            OpenLarder keeps and who sees it</label
          >
          <p v-if="familyError" class="error" role="alert">{{ familyError }}</p>
          <button type="submit" class="primary">Add the collection</button>
        </form>
      </details>
    </div>

    <div class="list-tools">
      <!-- Each label stays beside its choice: on a phone the row wraps,
           and "Published" ended one line with its choice on the next. -->
      <div class="table-controls">
        <span v-if="user" class="pair">
          <label for="source-mine">Show</label>
          <select id="source-mine" v-model="mine">
            <option value="">Every source</option>
            <option value="have">Your books</option>
            <option value="lacking">Books you don't have</option>
            <option value="unshelved">Books on none of your shelves</option>
          </select>
        </span>
        <span class="pair">
          <label for="source-sort">Sort</label>
          <select id="source-sort" v-model="sort">
            <option value="title">Title</option>
            <option value="recipes">Most recipes</option>
            <option value="recent">Newest added</option>
            <option value="oldest">Oldest published</option>
            <option value="newest">Newest published</option>
          </select>
        </span>
        <span class="pair">
          <label for="source-decade">Published</label>
          <select id="source-decade" v-model="decade">
            <option :value="null">Any time</option>
            <option v-for="[d, count] in decadeChoices" :key="d" :value="d">
              {{ d }}s ({{ count.toLocaleString() }})
            </option>
          </select>
        </span>
        <span v-if="cuisineCounts.length || cuisine !== null" class="pair">
          <label for="source-cuisine">Cuisine</label>
          <select id="source-cuisine" v-model="cuisine">
            <option :value="null">Any</option>
            <option v-for="c in cuisineCounts" :key="c.id" :value="c.id">
              {{ c.name }} ({{ c.sources.toLocaleString() }})
            </option>
          </select>
        </span>
      </div>
    </div>
    <ShelfPicker
      v-if="mineAsked && seenShelves.length > 1"
      v-model="shelfIds"
      :shelves="seenShelves"
      @none="mine = ''"
    />
    <div v-if="kindChoices.length > 1 || kinds.length" class="kind-filter" role="group" aria-label="Kinds">
      <button type="button" class="secondary small" :aria-pressed="!kinds.length" @click="kinds = []">
        All <span class="count">{{ anyKind.toLocaleString() }}</span>
      </button>
      <button
        v-for="[kind, count] in kindChoices"
        :key="kind"
        type="button"
        class="secondary small"
        :aria-pressed="kinds.includes(kind)"
        @click="toggleKind(kind)"
      >
        {{ kindPlural(kind) }} <span class="count">{{ count.toLocaleString() }}</span>
      </button>
    </div>

    <p v-if="failed" role="alert">The sources couldn't be loaded. Try reloading the page.</p>
    <p v-else-if="books === null" class="status">Loading…</p>
    <p
      v-else-if="
        total === 0 && !filter.trim() && !kinds.length && decade === null && cuisine === null
      "
    >
      <template v-if="mineAsked === 'lacking'">You have every book there is.</template>
      <template v-else-if="mineAsked === 'unshelved'">
        Every book is on {{ shelfIds.length ? "one of the shelves checked" : "one of your shelves" }}.
      </template>
      <template v-else-if="mineAsked && shelfIds.length">
        None of the books on the shelves checked is one you have.
      </template>
      <template v-else-if="mineAsked">
        You haven't a book on a shelf yet. <a href="/shelf">Your shelves</a> is where you add them.
      </template>
      <template v-else>No sources yet.</template>
    </p>
    <p v-else class="status results-count" role="status">
      <template v-if="mineAsked === 'have'">{{ total.toLocaleString() }} of your books</template
      ><template v-else-if="mineAsked === 'lacking'"
        >{{ total.toLocaleString() }} {{ total === 1 ? "book" : "books" }} you don't have{{
          shelfIds.length ? " on the shelves checked" : ""
        }}</template
      ><template v-else-if="mineAsked === 'unshelved'"
        >{{ total.toLocaleString() }} {{ total === 1 ? "book" : "books" }} on none of
        {{ shelfIds.length ? "the shelves checked" : "your shelves" }}</template
      ><template v-else>{{ total.toLocaleString() }} {{ total === 1 ? "source" : "sources" }}</template
      ><template
        v-if="filter.trim()"
      >
        {{ total === 1 ? "matches" : "match" }} “{{ filter.trim() }}”</template
      ><template v-if="cuisineName">, {{ cuisineName }}</template
      ><template v-if="decade !== null">, first published in the {{ decade }}s</template>.
      <!-- Recipes tagged with it in any source, as well as these sources'. -->
      <a v-if="cuisineName" class="cuisine-recipes" :href="`/search?tag=${cuisine}`"
        >See every {{ cuisineName }} recipe</a
      >
      <a v-if="total === 0 && filter.trim()" :href="`/search?q=${encodeURIComponent(filter.trim())}`"
        >Look for recipes with “{{ filter.trim() }}” instead</a
      >
    </p>
    <p v-if="user && (anyBooks || choosing)" class="choose-toggle">
      <button
        type="button"
        class="secondary small"
        :aria-pressed="choosing"
        @click="choosing = !choosing"
      >
        Check books for your shelf
      </button>
    </p>
    <ul v-if="books?.length" class="cover-grid">
      <li v-for="(book, i) in books" :key="book.id">
        <label v-if="choosing && book.kind === 'book'" class="check choose-book"
          ><input v-model="ticked" type="checkbox" :value="book.id" /> Check<span
            class="visually-hidden"
            >: {{ shownTitle(book).title }}</span
          ></label
        >
        <!-- Not a book, so not for a shelf: the row kept empty, so its
             cover stays level with the books' beside it. -->
        <span v-else-if="choosing" class="choose-book" aria-hidden="true"></span>
        <a :href="`/sources/${book.id}`" class="cover-card">
          <SourceCover
            :src="book.cover_url"
            :title="shownTitle(book).title"
            :byline="shownAuthors(book).join(', ') || book.host"
            :kind="book.kind"
            :eager="i < FIRST_ROW"
          />
          <span class="kind"
            >{{ KIND_NAMES[book.kind] ?? "source"
            }}<template v-if="book.year"> · {{ book.year }}</template></span
          >
          <strong>{{ shownTitle(book).title }}</strong>
          <span v-if="shownAuthors(book).length" class="byline">{{ shownAuthors(book).join(", ") }}</span>
          <span v-else-if="book.host" class="byline">{{ book.host }}</span>
          <span class="byline"
            >{{ book.recipes.toLocaleString() }} {{ book.recipes === 1 ? "recipe" : "recipes"
            }}<template v-if="book.private"> · private</template></span
          >
        </a>
      </li>
    </ul>
    <p v-if="books && books.length < total" class="show-more">
      <button type="button" class="secondary" :disabled="loading" @click="load(true)">
        Show more ({{ (total - books.length).toLocaleString() }} left)
      </button>
    </p>
    <ShelfChooseBar v-if="user && choosing" :ids="ticked" @clear="ticked = []" />
  </article>
</template>
