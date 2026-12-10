<script setup lang="ts">
import PageBand from "../components/PageBand.vue";
import { computed, ref, watch } from "vue";
import AdminBar from "../components/AdminBar.vue";
import DietAvoids from "../components/DietAvoids.vue";
import IndexRow from "../components/IndexRow.vue";
import { type WikidataRun, checkWikidata } from "../authors";
import { type BookSummary, listSources } from "../books";
import { buildDump, size } from "../dumps";
import { type SiteSwitch, listSwitches, setSwitch } from "../switches";
import { fetchFlags } from "../flags";
import { reportQueue } from "../reports";
import { takedownQueue } from "../takedowns";
import { reviewQueue } from "../review";
import { fetchSuggestions } from "../suggestions";
import { archiveMissing } from "../recipes";
import type { Me } from "../me";

const props = defineProps<{ user: Me | null | undefined }>();
document.title = "Admin · OpenLarder";

// What's waiting, on each row; null until known, or if it couldn't be.
const openFlags = ref<number | null>(null);
const openSuggestions = ref<number | null>(null);
const waiting = ref<number | null>(null);
const reported = ref<number | null>(null);
const takedowns = ref<number | null>(null);
const imports = ref<number | null>(null);
const linksWaiting = ref<number | null>(null);
// The counts no other request here gives (routers/overview.py, which says
// what each counts): how much of the published catalog has equipment
// recorded, and a number for a row each. Merged books and shops are null
// for a moderator, whose pages they aren't.
type Overview = {
  equipment: { recipes: number; recorded: number; share: string };
  proposals: number;
  requests: number;
  changes: number;
  people: number;
  merges: number | null;
  shops: number | null;
};
const overview = ref<Overview | null>(null);
const kit = computed(() => overview.value?.equipment ?? null);
const sum = (counts: Record<string, number>) => Object.values(counts).reduce((a, b) => a + b, 0);
const n = (v: number | null, one: string, many: string) =>
  v === null ? "" : `${v.toLocaleString()} ${v === 1 ? one : many}`;

async function loadCounts() {
  const [flags, suggestions, runs] = await Promise.allSettled([
    fetchFlags({ scope: "all", state: "open" }),
    fetchSuggestions({ state: "open" }),
    props.user?.may_run
      ? fetch("/api/import/runs").then((r) => (r.ok ? r.json() : Promise.reject()))
      : Promise.reject(),
    reviewQueue().then((q) => (waiting.value = q.pending)),
    reportQueue("open").then((q) => (reported.value = q.counts.open ?? 0)),
    props.user?.may_run
      ? takedownQueue("open").then((q) => (takedowns.value = q.counts.open ?? 0))
      : Promise.reject(),
    fetch("/api/fdc/suggestions")
      .then((r) => (r.ok ? r.json() : Promise.reject()))
      .then((p) => (linksWaiting.value = p.counts.likely)),
    fetch("/api/admin/overview")
      .then((r) => (r.ok ? r.json() : Promise.reject()))
      .then((o) => (overview.value = o)),
  ]);
  if (flags.status === "fulfilled") openFlags.value = sum(flags.value.open_by_kind);
  if (suggestions.status === "fulfilled") openSuggestions.value = sum(suggestions.value.open_by_kind);
  if (runs.status === "fulfilled") imports.value = runs.value.length;
  counted.value = true;
}
// The overview is three columns of rows as a book's index has them (Ray's
// redesign spec, 2026-12-08, its 3.9): a name, dots, and a count where the
// page number would be. ~~A row each in a grid, those with something
// waiting first and only they saying what they're for (round 4, B4).~~
// The rows keep their places now, and a queue with something in it is
// bold with its count in the page number's color. Drawn once the counts
// are in, so no row fills in after the others.
const counted = ref(false);
type Row = {
  href?: string;
  name: string;
  // What stands where the page number would; none for a page with nothing
  // to count, or whose count couldn't be had.
  said?: string;
  // How many things wait here to be done: bold with any, its count colored.
  waits?: number;
  // An administrator's page.
  run?: boolean;
};
const count = (v: number | null | undefined) => (v == null ? "" : v.toLocaleString());
const mine = (rows: Row[]) => rows.filter((r) => !r.run || props.user?.may_run);
// A queue: its count, and bold when there's something in it.
const queue = (href: string, name: string, v: number | null | undefined, run = false): Row => ({
  href,
  name,
  said: count(v),
  waits: v ?? 0,
  run,
});
const queues = computed(() =>
  mine([
    queue("/admin/review", "Review queue", waiting.value),
    queue("/admin/suggestions", "Suggestions", openSuggestions.value),
    // On the review page, under what's been added.
    queue("/admin/review", "Proposed changes", overview.value?.proposals),
    queue("/admin/flags", "Flagged recipes", openFlags.value),
    queue("/admin/reports", "Reports", reported.value),
    queue("/admin/takedowns", "Takedown requests", takedowns.value, true),
  ]),
);
// How many things wait in them all, for the band's line. Books asked for
// aren't among them: they wait for anyone who has the book, not for a
// moderator, and their row is never bold.
const things = computed(() => {
  const total = queues.value.reduce((a, r) => a + (r.waits ?? 0), 0);
  if (!total) return "Nothing is waiting.";
  return total === 1 ? "1 thing is waiting." : `${total.toLocaleString()} things are waiting.`;
});
const waitingRows = computed<Row[]>(() => [
  ...queues.value,
  { href: "/requests", name: "Book requests", said: count(overview.value?.requests) },
]);
const catalog = computed(() =>
  mine([
    { href: "/admin/import", name: "Import a book list", run: true },
    { href: "/admin/imports", name: "Imports", said: n(imports.value, "run", "runs"), run: true },
    {
      href: "/admin/links",
      name: "Ingredient links",
      said: linksWaiting.value === null ? "" : `${count(linksWaiting.value)} likely`,
    },
    { href: "/admin/merges", name: "Merged books", said: count(overview.value?.merges), run: true },
    {
      href: "/admin/shops",
      name: "Shops and producers",
      said: count(overview.value?.shops),
      run: true,
    },
    { href: "/admin/people", name: "People", said: count(overview.value?.people) },
    // The countries each cuisine is of, for the map of someone's cookbooks.
    { href: "/admin/cuisines", name: "Cuisines" },
    { href: "/admin/api", name: "API usage", run: true },
    { href: "/admin/clicks", name: "Buy-link clicks", run: true },
    {
      href: "/admin/changes",
      name: "All changes",
      // The last 24 hours, not "today": the server's day isn't the reader's.
      said: overview.value ? `${count(overview.value.changes)} in 24 hours` : "",
    },
  ]),
);
// Who's signed in arrives after the page mounts.
watch(
  () => props.user?.may_edit,
  (yes) => {
    if (yes) loadCounts();
  },
  { immediate: true },
);
// Covers from Hardcover (hardcover.py): how many editions it's been asked
// about, and asking about the rest, 500 a press.
type CoverCounts = {
  configured: boolean;
  editions: number;
  asked: number;
  with_cover: number;
  isbndb_configured: boolean;
  isbndb_asked: number;
  isbndb_found: number;
  // Editions ISBNdb was asked about in the last 24 hours, and when it was
  // last asked about any (null before the first).
  isbndb_day: number;
  isbndb_last: string | null;
  // Covers the site shows, and how many have had their color taken for a
  // book's spine and bar (cover_colors.py).
  covers_shown: number;
  colors_taken: number;
};
const covers = ref<CoverCounts | null>(null);
const askingCovers = ref(false);
const coversError = ref("");
async function coverStatus() {
  const res = await fetch("/api/covers");
  if (res.ok) covers.value = await res.json();
}
// Which was asked, so its panel says what went wrong.
const coversAsked = ref<"hardcover" | "isbndb" | "colors">("hardcover");
async function askCovers(of: "hardcover" | "isbndb" | "colors" = "hardcover") {
  askingCovers.value = true;
  coversError.value = "";
  coversAsked.value = of;
  try {
    const res = await fetch(`/api/covers/${of}`, { method: "POST" });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "That didn't work.");
    covers.value = body;
    coversDone.value = of;
  } catch (e) {
    coversError.value = e instanceof Error ? e.message : String(e);
  } finally {
    askingCovers.value = false;
  }
}
watch(
  () => props.user?.may_run,
  (yes) => {
    if (yes) coverStatus();
  },
  { immediate: true },
);
// What an "Ask" just did, under its button: said once one has been pressed.
const coversDone = ref<"hardcover" | "isbndb" | "colors" | "">("");
const coversSaid = computed(() => {
  const c = covers.value;
  if (!c || !coversDone.value || coversDone.value === "colors") return "";
  const asked = (v: number) =>
    `${v.toLocaleString()} of ${c.editions.toLocaleString()} editions with an ISBN asked about`;
  return coversDone.value === "isbndb"
    ? `ISBNdb: ${asked(c.isbndb_asked)}; it knows ${c.isbndb_found.toLocaleString()}.`
    : `Hardcover: ${asked(c.asked)}; it has a cover for ${c.with_cover.toLocaleString()}.`;
});
// The day and month, and the year when it isn't this one.
const day = (at: string) => {
  const d = new Date(at);
  return d.toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    year: d.getFullYear() === new Date().getFullYear() ? undefined : "numeric",
  });
};
// ISBNdb's and Hardcover's figures, as rows with nowhere to lead. Editions
// and not calls: no count of calls is kept, and one call can ask about
// many. The editions without a record are bold while some haven't been
// asked about, which "Ask ISBNdb" would settle; those ISBNdb doesn't know
// stay without one whatever is pressed. (The row said how many weren't
// asked yet as well, "4, 4 not asked yet", and its name then took two
// lines of a column beside six dots.)
const outside = computed<Row[]>(() => {
  const c = covers.value;
  if (!c) return [];
  const rows: Row[] = [];
  if (c.isbndb_configured) {
    const unasked = c.editions - c.isbndb_asked;
    const without = c.editions - c.isbndb_found;
    rows.push(
      { name: "ISBNdb asked in 24 hours", said: n(c.isbndb_day, "edition", "editions") },
      {
        name: "Without an ISBNdb record",
        said: n(without, "edition", "editions"),
        waits: Math.max(unasked, 0),
      },
      { name: "ISBNdb last asked", said: c.isbndb_last ? day(c.isbndb_last) : "never" },
    );
  }
  if (c.configured)
    rows.push({
      name: "Hardcover has a cover for",
      said: `${count(c.with_cover)} of ${count(c.editions)}`,
    });
  return rows;
});
// FoodData Central's generic foods, to link ingredients to (fdc.py).
const foods = ref<{ foods: number; loaded_at: string | null } | null>(null);
const loadingFoods = ref(false);
const foodsError = ref("");
async function foodStatus() {
  const res = await fetch("/api/fdc");
  if (res.ok) foods.value = await res.json();
}
async function loadFoods() {
  loadingFoods.value = true;
  foodsError.value = "";
  try {
    const res = await fetch("/api/fdc/load", { method: "POST" });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "That didn't work.");
    foods.value = body;
  } catch (e) {
    foodsError.value = e instanceof Error ? e.message : String(e);
  } finally {
    loadingFoods.value = false;
  }
}
watch(
  () => props.user?.may_run,
  (yes) => {
    if (yes) foodStatus();
  },
  { immediate: true },
);
// The public API and the data dumps, on or off (switches.py). *Ray,
// 2026-12-08: "turn off the public dumps and api easily".*
const switchList = ref<SiteSwitch[] | null>(null);
const switching = ref(false);
const switchError = ref("");
const switchSaid = ref("");
const SWITCH_ABOUT: Record<SiteSwitch["key"], string> = {
  api:
    "Programs reading the catalog from elsewhere, with a key or without. Off, they're refused and the API's page says so; this site's own pages and search engines go on as before. A program made to look like a browser can still read it: off closes the API, it doesn't lock it.",
  dumps:
    "Off, no dump is built and none is listed on Open data. Those already built stay in the bucket, and anyone who kept a file's address can still download it until public reading is turned off on the bucket, in Cloudflare.",
};
// updated_at moves only when it's switched, so "since" holds; who is
// unknown for the switch as it started, or once their account is gone.
const switchWhen = (s: SiteSwitch) =>
  `${s.enabled ? "On" : "Off"} since ${new Date(s.updated_at).toLocaleDateString(undefined, { dateStyle: "long" })}${s.updated_by ? `, switched by ${s.updated_by}` : ""}.`;
// Both at a glance, under the switches; and what neither changes.
const SWITCH_IS: Record<SiteSwitch["key"], string> = {
  api: "The Public API is",
  dumps: "Data dumps are",
};
const switchesSaid = computed(() => {
  const list = switchList.value ?? [];
  const on = list.filter((s) => s.enabled).length;
  const both =
    on === list.length
      ? "Both are on."
      : on === 0
        ? "Both are off."
        : list.map((s) => `${SWITCH_IS[s.key]} ${s.enabled ? "on" : "off"}.`).join(" ");
  return `${both} Licensed book details never leave either way.`;
});
async function loadSwitches() {
  try {
    switchList.value = await listSwitches();
  } catch (e) {
    switchError.value = e instanceof Error ? e.message : String(e);
  }
}
async function flip(s: SiteSwitch, enabled: boolean) {
  switching.value = true;
  switchError.value = switchSaid.value = "";
  try {
    switchList.value = await setSwitch(s.key, enabled);
    switchSaid.value = `${s.label}: ${enabled ? "on" : "off"}.`;
  } catch (e) {
    switchError.value = e instanceof Error ? e.message : String(e);
    await loadSwitches();
  } finally {
    switching.value = false;
  }
}
watch(
  () => props.user?.may_run,
  (yes) => {
    if (yes) loadSwitches();
  },
  { immediate: true },
);
// A data dump now, rather than waiting for the week's (dumps.py).
const dumping = ref(false);
const dumped = ref("");
const dumpError = ref("");
async function dumpNow() {
  dumping.value = true;
  dumped.value = dumpError.value = "";
  try {
    const d = await buildDump();
    dumped.value = `Built: ${size(d.csv_bytes)} of CSV and ${size(d.json_bytes)} of JSON Lines.`;
  } catch (e) {
    dumpError.value = e instanceof Error ? e.message : String(e);
  } finally {
    dumping.value = false;
  }
}
// Wikidata's facts for every author it may know (by Open Library or
// Wikidata ID), a batch at a time; each batch is one query.
const asking = ref(false);
const asked = ref("");
const askError = ref("");
const clashes = ref<WikidataRun["clashes"]>([]);
async function askWikidata() {
  asking.value = true;
  askError.value = "";
  clashes.value = [];
  let checked = 0;
  let found = 0;
  try {
    for (;;) {
      const run = await checkWikidata();
      checked += run.checked;
      found += run.found;
      clashes.value.push(...run.clashes);
      asked.value = `${checked.toLocaleString()} asked about, ${found.toLocaleString()} found; ${run.remaining.toLocaleString()} to go.`;
      if (!run.remaining || !run.checked) break;
    }
    asked.value = checked
      ? `Done: ${n(checked, "author", "authors")} asked about, ${found.toLocaleString()} found on Wikidata.`
      : "Every author has been asked about lately.";
  } catch (e) {
    askError.value = e instanceof Error ? e.message : String(e);
  } finally {
    asking.value = false;
  }
}

// Links page references and matches ingredients in recipes stored before
// either existed. One
// request a book, so none runs long; running it again changes nothing.
const linking = ref(false);
const progress = ref("");
const linkError = ref("");

async function linkAll() {
  linking.value = true;
  linkError.value = "";
  try {
    // Every source, a page at a time.
    const books: BookSummary[] = [];
    for (let total = 1; books.length < total; ) {
      const page = await listSources("", books.length);
      books.push(...page.sources);
      total = page.total;
      if (!page.sources.length) break;
    }
    let linked = 0;
    for (const [i, book] of books.entries()) {
      progress.value = `${i + 1} of ${books.length}: ${book.title}`;
      const done = await fetch(`/api/sources/${book.id}/references`, { method: "POST" });
      if (!done.ok) throw new Error(`${book.title} couldn't be linked. Try again.`);
      linked += (await done.json()).linked;
    }
    progress.value = `Done: ${books.length.toLocaleString()} books, ${linked.toLocaleString()} references linked.`;
  } catch (e) {
    linkError.value = e instanceof Error ? e.message : String(e);
  } finally {
    linking.value = false;
  }
}

// Web recipes' pages with no Internet Archive copy yet, as when the Archive
// was down when they were added.
const archiveNote = ref("");
async function archiveAll() {
  try {
    const pages = await archiveMissing();
    archiveNote.value = pages
      ? `Asked the Internet Archive for ${pages} ${pages === 1 ? "page" : "pages"}, one at a time.`
      : "Every web page has a copy already.";
  } catch (e) {
    archiveNote.value = e instanceof Error ? e.message : String(e);
  }
}
</script>

<template>
  <AdminBar v-if="user?.may_edit" :user="user" current="/admin" />
  <article class="wide admin-page">
    <PageBand>
      <h1>Admin</h1>
      <!-- What's waiting; and Ray's equipment spec, 2026-11-15: "how many
           recipes have equipment recorded, as a percentage". -->
      <p v-if="user?.may_edit && counted" class="admin-state">
        <span class="waiting-said">{{ things }}</span>
        <span v-if="kit?.recipes" class="catalog-stat">
          Equipment is recorded on {{ kit.share }} of published recipes:
          {{ kit.recorded.toLocaleString() }} of {{ kit.recipes.toLocaleString() }}.
        </span>
      </p>
    </PageBand>
    <p v-if="!user?.may_edit" class="status">This is for moderators.</p>
    <template v-else>
      <p v-if="!counted" class="status">Loading…</p>
      <div v-else class="admin-columns">
        <section aria-labelledby="admin-waiting">
          <h2 id="admin-waiting">Waiting on you</h2>
          <ul class="admin-index">
            <IndexRow
              v-for="r in waitingRows"
              :key="r.name"
              compact
              counted
              :class="{ waits: r.waits }"
              :href="r.href"
              :title="r.name"
              :pages="r.said ? [r.said] : []"
            />
          </ul>
        </section>
        <section aria-labelledby="admin-catalog">
          <h2 id="admin-catalog">Catalog</h2>
          <ul class="admin-index">
            <IndexRow
              v-for="r in catalog"
              :key="r.name"
              compact
              counted
              :href="r.href"
              :title="r.name"
              :pages="r.said ? [r.said] : []"
            />
          </ul>
        </section>
        <section v-if="user.may_run" aria-labelledby="admin-outside">
          <h2 id="admin-outside">Outside sources</h2>
          <ul v-if="outside.length" class="admin-index">
            <IndexRow
              v-for="r in outside"
              :key="r.name"
              compact
              counted
              :class="{ waits: r.waits }"
              :title="r.name"
              :pages="r.said ? [r.said] : []"
            />
          </ul>
          <template v-if="covers">
            <p v-if="!covers.isbndb_configured" class="status outside-off">
              ISBNdb isn't set up: OPENLARDER_ISBNDB_KEY, in Coolify.
            </p>
            <p v-if="!covers.configured" class="status outside-off">
              Hardcover isn't set up: OPENLARDER_HARDCOVER_TOKEN, in Coolify.
            </p>
          </template>
          <p class="outside-ask">
            <button
              type="button"
              class="secondary"
              :disabled="askingCovers"
              @click="askCovers('isbndb')"
            >
              {{ askingCovers && coversAsked === "isbndb" ? "Asking…" : "Ask ISBNdb" }}
            </button>
            <button type="button" class="secondary" :disabled="askingCovers" @click="askCovers()">
              {{ askingCovers && coversAsked === "hardcover" ? "Asking…" : "Ask Hardcover" }}
            </button>
          </p>
          <p v-if="coversSaid" class="status" aria-live="polite">{{ coversSaid }}</p>
          <p v-if="coversError && coversAsked !== 'colors'" class="error" role="alert">
            {{ coversError }}
          </p>
          <details class="how">
            <summary>What asking does</summary>
            <p>
              ISBNdb's cover of an edition comes first, on this site's pages only: never in the data
              dump or to a program reading the API, as its license asks. A book added is looked up
              as it's added; “Ask ISBNdb” looks up the rest, 500 at a time. Everything from it is
              deleted with <code>python -m openlarder.isbndb --forget</code> if the subscription
              ends.
            </p>
            <p>
              Books show Hardcover's cover of an edition where ISBNdb has none, else Open Library's.
              “Ask Hardcover” looks up the editions not asked about yet, then those asked longest
              ago, 500 at a time.
            </p>
          </details>

          <h3 id="admin-public">Public access</h3>
          <p v-if="!switchList && !switchError" class="status">Loading…</p>
          <template v-else-if="switchList">
            <div v-for="s in switchList" :key="s.key" class="switch-row" :data-switch-row="s.key">
              <label :for="`switch-${s.key}`">{{ s.label }}</label>
              <span class="switch-state" aria-hidden="true">{{ s.enabled ? "On" : "Off" }}</span>
              <input
                :id="`switch-${s.key}`"
                type="checkbox"
                role="switch"
                class="switch"
                :data-switch="s.key"
                :checked="s.enabled"
                :disabled="switching"
                :aria-describedby="`switch-${s.key}-when`"
                @change="flip(s, ($event.target as HTMLInputElement).checked)"
              />
              <p :id="`switch-${s.key}-when`" class="switch-when">{{ switchWhen(s) }}</p>
            </div>
            <p class="switch-both">{{ switchesSaid }}</p>
            <details class="how">
              <summary>What off does</summary>
              <p v-for="s in switchList" :key="s.key">
                <strong>{{ s.label }}.</strong> {{ SWITCH_ABOUT[s.key] }}
              </p>
            </details>
          </template>
          <p v-if="switchSaid" class="status" aria-live="polite">{{ switchSaid }}</p>
          <p v-if="switchError" class="error" role="alert">{{ switchError }}</p>
        </section>
      </div>

      <h2 class="section-title">Catching up</h2>
      <div class="tool-panels">
        <section class="tool-panel" aria-labelledby="link-title">
          <h3 id="link-title">References and ingredients</h3>
          <p class="muted">
            Links each “(p. 269)” in an ingredient list to the recipe on that page, and matches
            every other ingredient to its canonical ingredient, in every book. New and edited
            recipes are done as they're saved; this catches up the ones stored before.
          </p>
          <button type="button" class="primary" :disabled="linking" @click="linkAll">
            {{ linking ? "Linking…" : "Link references and ingredients" }}
          </button>
          <p v-if="progress" class="status" aria-live="polite">{{ progress }}</p>
          <p v-if="linkError" class="error" role="alert">{{ linkError }}</p>
        </section>
        <DietAvoids />
        <section class="tool-panel" aria-labelledby="archive-title">
          <h3 id="archive-title">Internet Archive</h3>
          <p class="muted">
            Each web recipe's page is copied to the Internet Archive when it's added, so a page that
            disappears can still be read. This asks again for the pages with no copy yet.
          </p>
          <button type="button" class="primary" @click="archiveAll">Archive pages without a copy</button>
          <p v-if="archiveNote" class="status" aria-live="polite">{{ archiveNote }}</p>
        </section>
        <section class="tool-panel" aria-labelledby="wikidata-title">
          <h3 id="wikidata-title">Wikidata facts</h3>
          <p class="muted">
            Born and died, country and website for each author Wikidata knows, found by their Open
            Library record. Each is asked about again after a month, since Wikidata grows.
          </p>
          <button type="button" class="primary" :disabled="asking" @click="askWikidata">
            {{ asking ? "Asking…" : "Fetch Wikidata facts" }}
          </button>
          <p v-if="asked" class="status" aria-live="polite">{{ asked }}</p>
          <p v-if="askError" class="error" role="alert">{{ askError }}</p>
          <template v-if="clashes.length">
            <p class="status">
              These fit an item another author has already; probably one person twice. Merge them
              from the author's page:
            </p>
            <ul class="clash-list">
              <li v-for="c in clashes" :key="c.author.id">
                <a :href="`/authors/${c.author.id}`">{{ c.author.name }}</a> and
                <a :href="`/authors/${c.other.id}`">{{ c.other.name }}</a>
              </li>
            </ul>
          </template>
        </section>
        <section v-if="user.may_run" class="tool-panel" aria-labelledby="fdc-title">
          <h3 id="fdc-title">FoodData Central</h3>
          <p class="muted">
            USDA's generic foods (public domain), for linking ingredients to on their pages: Foundation
            Foods, SR Legacy and the survey foods, without branded products. Load again when USDA
            publishes a new release.
          </p>
          <p v-if="foods" class="status">
            <template v-if="foods.foods"
              >{{ foods.foods.toLocaleString() }} foods, loaded
              {{ new Date(foods.loaded_at!).toLocaleDateString() }}.</template
            >
            <template v-else>None loaded yet.</template>
          </p>
          <button type="button" class="primary" :disabled="loadingFoods" @click="loadFoods">
            {{ loadingFoods ? "Loading…" : foods?.foods ? "Load again" : "Load FoodData Central" }}
          </button>
          <p v-if="foodsError" class="error" role="alert">{{ foodsError }}</p>
        </section>
        <section v-if="user.may_run" class="tool-panel" aria-labelledby="colors-title">
          <h3 id="colors-title">Cover colors</h3>
          <p class="muted">
            A book's spine on the shelf, and the bar beside its recipes, are its cover's color. A
            cover's is taken when this site serves it; this takes the rest, 30 at a time.
          </p>
          <p v-if="covers" class="status">
            {{ covers.colors_taken.toLocaleString() }} of
            {{ covers.covers_shown.toLocaleString() }} covers have their color.
          </p>
          <button
            type="button"
            class="primary"
            :disabled="askingCovers"
            @click="askCovers('colors')"
          >
            {{ askingCovers && coversAsked === "colors" ? "Taking…" : "Take cover colors" }}
          </button>
          <p v-if="coversError && coversAsked === 'colors'" class="error" role="alert">
            {{ coversError }}
          </p>
        </section>
        <section v-if="user.may_run" class="tool-panel" aria-labelledby="dump-title">
          <h3 id="dump-title">Data dump</h3>
          <p class="muted">
            The public catalog as CSV and JSON Lines, uploaded to the data bucket and listed on
            <a href="/data">Open data</a>. One is built each week; this builds one now.
          </p>
          <button type="button" class="primary" :disabled="dumping" @click="dumpNow">
            {{ dumping ? "Building…" : "Build a dump now" }}
          </button>
          <p v-if="dumped" class="status" aria-live="polite">{{ dumped }}</p>
          <p v-if="dumpError" class="error" role="alert">{{ dumpError }}</p>
        </section>
      </div>
    </template>
  </article>
</template>

<style scoped>
.admin-state span + span {
  margin-left: 0.25em;
}
/* Three columns where there's room for three, and one under another where
   there isn't: 17rem is the narrowest a row's name, dots and count keep
   to one line ("Books without an ISBNdb record" wraps before that). */
.admin-columns {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 17rem), 1fr));
  gap: 2rem 3.5rem;
  align-items: start;
  margin-top: 2rem;
}
.admin-columns h2 {
  margin: 0 0 0.25rem;
  padding-bottom: 0.5rem;
  border-bottom: 2px solid var(--fg);
  font-size: 1.25rem;
}
.admin-columns h3 {
  margin: 1.5rem 0 0.25rem;
  font-size: 1rem;
}
.admin-index {
  margin: 0;
  padding: 0;
  list-style: none;
}
/* A count is the words' color: the page number's is kept for a queue
   with something in it, which is bold as well, so it isn't color alone
   that says so. */
.admin-index :deep(.index-page) {
  color: var(--fg);
}
.admin-index .waits :deep(.index-title) {
  font-weight: 700;
}
.admin-index .waits :deep(.index-page) {
  color: var(--page-number);
}
.outside-off {
  margin: 0.5rem 0 0;
}
.outside-ask {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  margin: 0.75rem 0 0.5rem;
}
/* A switch: its name, whether it's on in a word, and the switch, with
   since when under them. The whole row is the label's and the switch's to
   press, 44px tall. */
.switch-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto auto;
  align-items: center;
  gap: 0 0.625rem;
  min-height: 2.75rem;
}
.switch-row label {
  padding-block: 0.6875rem;
  cursor: pointer;
}
.switch-state {
  color: var(--muted);
  font-size: 0.875rem;
}
.switch-when {
  grid-column: 1 / -1;
  margin: -0.375rem 0 0.375rem;
  color: var(--muted);
  font-size: 0.875rem;
}
/* Off: an input's edge and a knob of the same color, each 3:1 on the
   page (--border on --bg). On: the button's color with its words' color
   for the knob (--accent on --bg, --on-accent on --accent). The knob's
   place says which as well as the color, and the word beside it. */
.switch {
  position: relative;
  flex: none;
  appearance: none;
  box-sizing: border-box;
  width: 3.25rem;
  height: 1.75rem;
  margin: 0;
  border: 2px solid var(--border);
  border-radius: 999px;
  background: var(--bg);
  cursor: pointer;
}
.switch::before {
  content: "";
  position: absolute;
  top: 2px;
  left: 2px;
  width: 1.25rem;
  height: 1.25rem;
  border-radius: 50%;
  background: var(--border);
  transition: transform 0.15s;
}
.switch:checked {
  border-color: var(--accent);
  background: var(--accent);
}
.switch:checked::before {
  background: var(--on-accent);
  transform: translateX(1.5rem);
}
.switch:disabled {
  cursor: default;
  opacity: 0.6;
}
@media (prefers-reduced-motion: reduce) {
  .switch::before {
    transition: none;
  }
}
.switch-both {
  margin: 0.5rem 0 0;
  color: var(--muted);
  font-size: 0.875rem;
}
</style>
