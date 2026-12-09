<script setup lang="ts">
import PageBand from "../components/PageBand.vue";
import { computed, ref, watch } from "vue";
import AdminBar from "../components/AdminBar.vue";
import DietAvoids from "../components/DietAvoids.vue";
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

// What's waiting, on each tool's row; null until known, or if it couldn't be.
const openFlags = ref<number | null>(null);
const openSuggestions = ref<number | null>(null);
const waiting = ref<number | null>(null);
const reported = ref<number | null>(null);
const takedowns = ref<number | null>(null);
const imports = ref<number | null>(null);
const linksWaiting = ref<number | null>(null);
// How much of the published catalog has equipment recorded
// (routers/overview.py, which words the share); null if it couldn't be had.
const kit = ref<{ recipes: number; recorded: number; share: string } | null>(null);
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
      .then((o) => (kit.value = o.equipment)),
  ]);
  if (flags.status === "fulfilled") openFlags.value = sum(flags.value.open_by_kind);
  if (suggestions.status === "fulfilled") openSuggestions.value = sum(suggestions.value.open_by_kind);
  if (runs.status === "fulfilled") imports.value = runs.value.length;
  counted.value = true;
}
// The tools, a row each: its name, and what's waiting there. Those with
// something waiting come first, and only they say what they're for (Ray's
// round 4 list, B4, 2026-11-14: thirteen cards with a description each were
// 4,744px on a phone, and said again what the bar above them says). Drawn
// once the counts are in, so the rows don't change places as they arrive.
const counted = ref(false);
const tools = computed(() => {
  const rows = [
    {
      href: "/admin/reports",
      name: "Reports",
      count: reported.value,
      unit: "open",
      about: "Problems people have reported with recipes, sources, ingredients, equipment and authors.",
    },
    {
      href: "/admin/takedowns",
      name: "Takedown requests",
      count: takedowns.value,
      unit: "open",
      about: "Asked from the takedown form: something that copies someone's work, or taken down by mistake.",
      run: true,
    },
    {
      href: "/admin/review",
      name: "Review",
      count: waiting.value,
      unit: "waiting",
      about: "Books and recipes contributors have added, for a moderator to approve.",
    },
    {
      href: "/admin/flags",
      name: "Flagged recipes",
      count: openFlags.value,
      unit: "open",
      about: "Anything an entry or import flagged for a look.",
    },
    {
      href: "/admin/suggestions",
      name: "Suggestions",
      count: openSuggestions.value,
      unit: "open",
      about: "Ingredients a local model thinks are the same, or count as another.",
    },
    {
      href: "/admin/links",
      name: "Ingredient links",
      count: linksWaiting.value,
      unit: "likely",
      about: "The USDA FoodData Central food and Wikidata item each ingredient is probably the same as.",
    },
    { href: "/admin/import", name: "Bulk import", run: true },
    { href: "/admin/api", name: "API usage", run: true },
    { href: "/admin/clicks", name: "Buy-link clicks", run: true },
    { href: "/admin/shops", name: "Shops", run: true },
    { href: "/admin/changes", name: "Recent changes" },
    { href: "/admin/merges", name: "Merged books", run: true },
    { href: "/admin/people", name: "People and roles" },
    // The countries each cuisine is of, for the map of someone's cookbooks.
    { href: "/admin/cuisines", name: "Cuisines" },
    // How many there have been, not something waiting: it keeps its place.
    { href: "/admin/imports", name: "Import history", run: true, said: n(imports.value, "import", "imports") },
  ].filter((t) => !t.run || props.user?.may_run);
  const waits = (t: (typeof rows)[number]) => (t.count ?? 0) > 0;
  return [...rows.filter(waits), ...rows.filter((t) => !waits(t))].map((t) => ({
    ...t,
    said: t.said ?? (t.unit && t.count != null ? `${t.count.toLocaleString()} ${t.unit}` : ""),
    about: waits(t) ? t.about : "",
  }));
});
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
      <p class="muted">Keeping the catalog in order: what's been flagged or suggested, and imports.</p>
    </PageBand>
    <p v-if="!user?.may_edit" class="status">This is for moderators.</p>
    <template v-else>
      <p v-if="!counted" class="status">Loading…</p>
      <ul v-else class="admin-rows">
        <li v-for="t in tools" :key="t.href">
          <a :href="t.href">
            <span class="tool-name">{{ t.name }}</span>
            <span v-if="t.said" class="tool-count">{{ t.said }}</span>
            <span v-if="t.about" class="tool-about">{{ t.about }}</span>
          </a>
        </li>
      </ul>

      <!-- Ray's equipment spec, 2026-11-15: "how many recipes have equipment
           recorded, as a percentage". -->
      <template v-if="counted && kit">
        <h2 class="section-title">The catalog</h2>
        <p v-if="kit.recipes" class="catalog-stat">
          Equipment is recorded on <strong>{{ kit.share }}</strong> of published recipes:
          {{ kit.recorded.toLocaleString() }} of {{ kit.recipes.toLocaleString() }}.
        </p>
        <p v-else class="status">No published recipes yet.</p>
      </template>

      <template v-if="user.may_run">
        <h2 class="section-title">Open to everyone</h2>
        <p v-if="!switchList && !switchError" class="status">Loading…</p>
        <div v-else-if="switchList" class="tool-panels">
          <section
            v-for="s in switchList"
            :key="s.key"
            class="tool-panel"
            :aria-labelledby="`switch-${s.key}-title`"
          >
            <h3 :id="`switch-${s.key}-title`">{{ s.label }}</h3>
            <p class="muted">{{ SWITCH_ABOUT[s.key] }}</p>
            <label class="check">
              <input
                type="checkbox"
                :data-switch="s.key"
                :checked="s.enabled"
                :disabled="switching"
                @change="flip(s, ($event.target as HTMLInputElement).checked)"
              />
              On<span class="visually-hidden">: {{ s.label }}</span>
            </label>
            <p class="muted">{{ switchWhen(s) }}</p>
          </section>
        </div>
        <p v-if="switchSaid" class="status" aria-live="polite">{{ switchSaid }}</p>
        <p v-if="switchError" class="error" role="alert">{{ switchError }}</p>
      </template>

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
        <section v-if="user.may_run" class="tool-panel" aria-labelledby="hardcover-title">
          <h3 id="hardcover-title">Covers from Hardcover</h3>
          <p class="muted">
            Books show Hardcover's cover of an edition where it has one, else Open Library's. A book
            added is looked up as it's added; this looks up the editions not asked about yet, then
            those asked longest ago, 500 at a time.
          </p>
          <p v-if="covers" class="status">
            <template v-if="!covers.configured"
              >Hardcover isn't set up: OPENLARDER_HARDCOVER_TOKEN, in Coolify.</template
            >
            <template v-else
              >{{ covers.asked.toLocaleString() }} of {{ covers.editions.toLocaleString() }} editions
              with an ISBN asked about; Hardcover has a cover for
              {{ covers.with_cover.toLocaleString() }}.</template
            >
          </p>
          <button type="button" class="primary" :disabled="askingCovers" @click="askCovers()">
            {{ askingCovers ? "Asking…" : "Ask Hardcover" }}
          </button>
          <p v-if="coversError && coversAsked === 'hardcover'" class="error" role="alert">
            {{ coversError }}
          </p>
        </section>
        <section v-if="user.may_run" class="tool-panel" aria-labelledby="isbndb-title">
          <h3 id="isbndb-title">Details and covers from ISBNdb</h3>
          <p class="muted">
            ISBNdb's cover of an edition comes first, on this site's pages only: never in the data
            dump or to a program reading the API, as its license asks. A book added is looked up as
            it's added; this looks up the rest, 500 at a time. Everything from it is deleted with
            <code>python -m openlarder.isbndb --forget</code> if the subscription ends.
          </p>
          <p v-if="covers" class="status">
            <template v-if="!covers.isbndb_configured"
              >ISBNdb isn't set up: OPENLARDER_ISBNDB_KEY, in Coolify.</template
            >
            <template v-else
              >{{ covers.isbndb_asked.toLocaleString() }} of
              {{ covers.editions.toLocaleString() }} editions with an ISBN asked about; ISBNdb
              knows {{ covers.isbndb_found.toLocaleString() }}.</template
            >
          </p>
          <button
            type="button"
            class="primary"
            :disabled="askingCovers"
            @click="askCovers('isbndb')"
          >
            {{ askingCovers ? "Asking…" : "Ask ISBNdb" }}
          </button>
          <p v-if="coversError && coversAsked === 'isbndb'" class="error" role="alert">
            {{ coversError }}
          </p>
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
