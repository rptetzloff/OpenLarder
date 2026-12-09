<script setup lang="ts">
import { adoptGrocer } from "./grocery";
import { adoptKitchenShop } from "./kitchen";
import { adoptAccount } from "./shops";
import { computed, onMounted, ref } from "vue";
import { INSTALL_STEPS, canInstall, install, installByHand, watchForInstall } from "./install";
import { keepAnOfflinePage, keptAsOf } from "./offline";
import { chooseTheme, savedTheme, type ThemeChoice } from "./theme";
import type { Me } from "./me";
import AccountPage from "./pages/AccountPage.vue";
import AdminApiUsagePage from "./pages/AdminApiUsagePage.vue";
import AdminChangesPage from "./pages/AdminChangesPage.vue";
import AdminClicksPage from "./pages/AdminClicksPage.vue";
import AdminPeoplePage from "./pages/AdminPeoplePage.vue";
import AdminReportsPage from "./pages/AdminReportsPage.vue";
import AdminTakedownsPage from "./pages/AdminTakedownsPage.vue";
import AdminReviewPage from "./pages/AdminReviewPage.vue";
import AdminImportPage from "./pages/AdminImportPage.vue";
import AdminImportsPage from "./pages/AdminImportsPage.vue";
import AdminLinksPage from "./pages/AdminLinksPage.vue";
import AdminMergesPage from "./pages/AdminMergesPage.vue";
import AdminShopsPage from "./pages/AdminShopsPage.vue";
import AdminCuisinesPage from "./pages/AdminCuisinesPage.vue";
import AdminPage from "./pages/AdminPage.vue";
import AuthorPage from "./pages/AuthorPage.vue";
import AuthorsPage from "./pages/AuthorsPage.vue";
import EquipmentItemPage from "./pages/EquipmentItemPage.vue";
import EquipmentListPage from "./pages/EquipmentListPage.vue";
import FlagsPage from "./pages/FlagsPage.vue";
import HomePage from "./pages/HomePage.vue";
import GroupPage from "./pages/GroupPage.vue";
import GroupsPage from "./pages/GroupsPage.vue";
import InvitePage from "./pages/InvitePage.vue";
import IngredientPage from "./pages/IngredientPage.vue";
import IngredientsPage from "./pages/IngredientsPage.vue";
import LarderPage from "./pages/LarderPage.vue";
import MyEquipmentPage from "./pages/MyEquipmentPage.vue";
import ShelfMapPage from "./pages/ShelfMapPage.vue";
import ShelfPage from "./pages/ShelfPage.vue";
import SavedPage from "./pages/SavedPage.vue";
import BookEditPage from "./pages/BookEditPage.vue";
import BookPage from "./pages/BookPage.vue";
import BulkEntryPage from "./pages/BulkEntryPage.vue";
import BooksPage from "./pages/BooksPage.vue";
import RecipeFormPage from "./pages/RecipeFormPage.vue";
import RecipePage from "./pages/RecipePage.vue";
import RequestsPage from "./pages/RequestsPage.vue";
import SearchPage from "./pages/SearchPage.vue";
import SignInFailedPage from "./pages/SignInFailedPage.vue";
import SuggestionsPage from "./pages/SuggestionsPage.vue";
import DataPage from "./pages/DataPage.vue";
import PrivacyPage from "./pages/PrivacyPage.vue";
import ProducersPage from "./pages/ProducersPage.vue";
import TermsPage from "./pages/TermsPage.vue";
import TakedownPage from "./pages/TakedownPage.vue";
import WelcomePage from "./pages/WelcomePage.vue";
import SiteHeader from "./components/SiteHeader.vue";
import { adoptSite, siteOpen } from "./siteOpen";

// The server returns this app for any path it has no file for, so the page
// is chosen from the address. A handful of pages, one with an ID in it,
// still don't need a router library; that changes when pages need nested
// routes or navigation without a full load.
const pages: Record<string, unknown> = {
  "/privacy": PrivacyPage,
  "/terms": TermsPage,
  "/takedown": TakedownPage,
  "/data": DataPage,
  "/producers": ProducersPage,
};
// Books became sources (migration 0019): an old /books address, saved or
// shared, goes to the same page under /sources.
if (/^\/books(\/|$)/.test(location.pathname)) {
  location.replace(location.pathname.replace(/^\/books/, "/sources") + location.search);
}
const path = location.pathname.replace(/\/+$/, "");
const page = pages[path];
const onAccount = path === "/account";
const onBooks = path === "/sources";
const onIngredients = path === "/ingredients";
const onEquipment = path === "/equipment";
const onSearch = path === "/search";
const onAuthors = path === "/authors";
const onAdmin = path === "/admin";
const onGroups = path === "/groups";
const onImport = path === "/admin/import";
const onImports = path === "/admin/imports";
const onSuggestions = path === "/admin/suggestions";
const onLinks = path === "/admin/links";
const onApiUsage = path === "/admin/api";
const onClicks = path === "/admin/clicks";
const onPeople = path === "/admin/people";
const onChanges = path === "/admin/changes";
const onMerges = path === "/admin/merges";
const onShops = path === "/admin/shops";
const onCuisines = path === "/admin/cuisines";
const onReview = path === "/admin/review";
const onReports = path === "/admin/reports";
const onTakedowns = path === "/admin/takedowns";
const onRequests = path === "/requests";
const onLarder = path === "/larder";
// Ray's equipment spec, 2026-11-15: "/equipment/mine". It isn't a piece of
// equipment's page: those are /equipment/<id>.
const onMyEquipment = path === "/equipment/mine";
const onShelf = path === "/shelf";
const onShelfMap = path === "/shelf/map";
const onSaved = path === "/saved";
// Sign-in's own two pages (routers/auth.py): where a new account chooses
// its name, and where a sign-in that didn't work lands.
const onWelcome = path === "/welcome";
const onSignInFailed = path === "/sign-in-failed";
const flagScope = ({ "/admin/flags": "all", "/account/flags": "mine" } as const)[path];
const UUID = "([0-9a-f-]{36})";
const match = (pattern: string) => path.match(new RegExp(`^${pattern}$`, "i"))?.[1] ?? null;
const bookId = match(`/sources/${UUID}`);
const newRecipeFor = match(`/sources/${UUID}/recipes/new`);
const editBookId = match(`/sources/${UUID}/edit`);
const proposeBookId = match(`/sources/${UUID}/propose`);
const bulkFor = match(`/sources/${UUID}/bulk`);
const recipeId = match(`/recipes/${UUID}`);
const ingredientId = match(`/ingredients/${UUID}`);
const equipmentId = match(`/equipment/${UUID}`);
const authorId = match(`/authors/${UUID}`);
const editRecipeId = match(`/recipes/${UUID}/edit`);
const proposeRecipeId = match(`/recipes/${UUID}/propose`);
const groupId = match(`/groups/${UUID}`);
// An invite link's token (secrets.token_urlsafe).
const inviteCode = match("/invite/([A-Za-z0-9_-]+)");

const theme = ref<ThemeChoice>(savedTheme());
// The browser may offer to install the site as an app at any time from
// here on (install.ts); the footer has the button while it does.
watchForInstall();
// On an iPhone or iPad, how to install it, shown when asked.
const installShown = ref(false);
// And something to show when it's opened with no connection (offline.ts).
keepAnOfflinePage();

// undefined while asking, null when signed out.
const user = ref<Me | null | undefined>(undefined);
// Someone signed in who hasn't chosen a name yet is asked for one before
// anything else, on the welcome page: the callback sends them there, and
// this sends anyone who reaches another page without one. The privacy,
// terms and data pages stay readable.
const needsName = computed(
  () => !!user.value && !user.value.display_name && !page && !onWelcome,
);

// The band above the header: this isn't production, or a notice.
const notice = ref<string | null>(null);
// Whether any producer is listed (producers.py): the footer links their
// page only then, so it never leads to an empty one.
const anyProducers = ref(false);

// Said in the band under the header while the page is showing the copy
// kept on this device: how old it is, in the reader's own time.
const keptSaid = computed(() =>
  keptAsOf.value === null
    ? ""
    : new Date(keptAsOf.value).toLocaleString(undefined, { dateStyle: "long", timeStyle: "short" }),
);

// "Skip to content": focus goes to the page, without the address changing.
const content = ref<HTMLElement | null>(null);
const skip = () => content.value?.focus();

onMounted(async () => {
  fetch("/api/site")
    .then((r) => (r.ok ? r.json() : null))
    .then((site) => {
      notice.value = site?.notice ?? null;
      anyProducers.value = site?.producers === true;
      adoptSite(site);
    })
    .catch(() => {});
  try {
    const res = await fetch("/api/auth/me");
    user.value = res.ok ? await res.json() : null;
    adoptAccount(user.value);
    adoptGrocer(user.value);
    adoptKitchenShop(user.value);
  } catch {
    user.value = null;
  }
  if (needsName.value) location.replace("/welcome");
});
</script>

<template>
  <!-- The first thing Tab reaches: past the header, to the page. -->
  <a href="#content" class="skip-link" @click.prevent="skip">Skip to content</a>
  <aside v-if="notice" class="site-notice" aria-label="About this site">
    <p>{{ notice }}</p>
  </aside>
  <SiteHeader :user="user" :path="path" />
  <!-- With no connection, on a device that keeps a copy of what is yours
       (offline.ts): the page is that copy, and says so, with how old it
       is and that nothing can be changed until the connection is back. -->
  <aside v-if="keptSaid" class="kept-notice" role="status">
    <p>
      No connection. This is the copy kept on this device, as it was on {{ keptSaid }}. Changes
      can't be saved until you're back online.
    </p>
  </aside>
  <!-- A page's admin tools go here, under the header (BookPage's Teleport). -->
  <div id="admin-bar"></div>
  <main id="content" ref="content" tabindex="-1">
    <component :is="page" v-if="page" />
    <!-- On the way to the welcome page: nothing to draw. -->
    <template v-else-if="needsName" />
    <WelcomePage v-else-if="onWelcome" :user="user" />
    <SignInFailedPage v-else-if="onSignInFailed" />
    <AccountPage v-else-if="onAccount" :user="user" @saved="(me) => (user = me)" />
    <BooksPage v-else-if="onBooks" :user="user" />
    <IngredientsPage v-else-if="onIngredients" />
    <SearchPage v-else-if="onSearch" :user="user" />
    <AuthorsPage v-else-if="onAuthors" />
    <AuthorPage v-else-if="authorId" :id="authorId" :user="user" />
    <IngredientPage v-else-if="ingredientId" :id="ingredientId" :user="user" />
    <EquipmentListPage v-else-if="onEquipment" :user="user" />
    <EquipmentItemPage v-else-if="equipmentId" :id="equipmentId" :user="user" />
    <AdminPage v-else-if="onAdmin" :user="user" />
    <GroupsPage v-else-if="onGroups" :user="user" />
    <GroupPage v-else-if="groupId" :id="groupId" :user="user" />
    <InvitePage v-else-if="inviteCode" :code="inviteCode" :user="user" />
    <AdminImportPage v-else-if="onImport" :user="user" />
    <AdminImportsPage v-else-if="onImports" :user="user" />
    <SuggestionsPage v-else-if="onSuggestions" :user="user" />
    <AdminLinksPage v-else-if="onLinks" :user="user" />
    <AdminApiUsagePage v-else-if="onApiUsage" :user="user" />
    <AdminClicksPage v-else-if="onClicks" :user="user" />
    <AdminPeoplePage v-else-if="onPeople" :user="user" />
    <AdminChangesPage v-else-if="onChanges" :user="user" />
    <AdminMergesPage v-else-if="onMerges" :user="user" />
    <AdminShopsPage v-else-if="onShops" :user="user" />
    <AdminCuisinesPage v-else-if="onCuisines" :user="user" />
    <AdminReviewPage v-else-if="onReview" :user="user" />
    <AdminReportsPage v-else-if="onReports" :user="user" />
    <AdminTakedownsPage v-else-if="onTakedowns" :user="user" />
    <RequestsPage v-else-if="onRequests" :user="user" />
    <LarderPage v-else-if="onLarder" :user="user" />
    <MyEquipmentPage v-else-if="onMyEquipment" :user="user" />
    <ShelfPage v-else-if="onShelf" :user="user" />
    <ShelfMapPage v-else-if="onShelfMap" :user="user" />
    <SavedPage v-else-if="onSaved" :user="user" />
    <FlagsPage v-else-if="flagScope" :user="user" :scope="flagScope" />
    <BookPage v-else-if="bookId" :id="bookId" :user="user" />
    <RecipeFormPage v-else-if="newRecipeFor" :book-id="newRecipeFor" :user="user" />
    <BookEditPage v-else-if="editBookId" :id="editBookId" />
    <BookEditPage v-else-if="proposeBookId" :id="proposeBookId" propose />
    <BulkEntryPage v-else-if="bulkFor" :id="bulkFor" />
    <RecipeFormPage v-else-if="editRecipeId" :recipe-id="editRecipeId" :user="user" />
    <RecipeFormPage v-else-if="proposeRecipeId" :recipe-id="proposeRecipeId" :user="user" propose />
    <RecipePage v-else-if="recipeId" :id="recipeId" :user="user" />
    <HomePage v-else />
  </main>
  <footer class="site-footer">
    <div class="bar">
      <span
        >Catalog data under the
        <a href="https://opendatacommons.org/licenses/odbl/1-0/">ODbL</a></span
      >
      <a href="/requests" :aria-current="onRequests ? 'page' : undefined">Requests</a>
      <a
        v-if="anyProducers"
        href="/producers"
        :aria-current="path === '/producers' ? 'page' : undefined"
        >Producers</a
      >
      <!-- Switched off on Admin (switches.py), a link isn't offered. -->
      <a v-if="siteOpen.api" href="/api/docs">API</a>
      <a v-if="siteOpen.dumps" href="/data">Open data</a>
      <a href="/privacy">Privacy</a>
      <a href="/terms">Terms</a>
      <!-- On an iPhone or iPad it says how; elsewhere, only while the
           browser offers it: a button that did nothing would be worse than
           none (install.ts). -->
      <button
        v-if="installByHand"
        type="button"
        class="link install-app"
        aria-controls="install-how"
        :aria-expanded="installShown"
        @click="installShown = !installShown"
      >
        Install the app
      </button>
      <button v-else-if="canInstall" type="button" class="link install-app" @click="install">
        Install the app
      </button>
      <span class="theme-choice">
        <label for="theme">Theme</label>
        <select id="theme" v-model="theme" @change="chooseTheme(theme)">
          <option value="system">Same as device</option>
          <option value="light">Light</option>
          <option value="dark">Dark</option>
        </select>
      </span>
    </div>
    <p v-if="installByHand" id="install-how" class="install-how" :hidden="!installShown">
      {{ INSTALL_STEPS }}
    </p>
  </footer>
</template>

<style>
/* The brand's type (the brand kit, made with Claude for Ray, 2026-11-09): Outfit, served from here
   rather than a font service, so no one else hears of a visit. */
@font-face {
  font-family: "Outfit";
  font-weight: 300;
  font-style: normal;
  font-display: swap;
  src: url("/fonts/outfit-300.woff2") format("woff2");
}
@font-face {
  font-family: "Outfit";
  font-weight: 400;
  font-style: normal;
  font-display: swap;
  src: url("/fonts/outfit-400.woff2") format("woff2");
}
@font-face {
  font-family: "Outfit";
  font-weight: 700;
  font-style: normal;
  font-display: swap;
  src: url("/fonts/outfit-700.woff2") format("woff2");
}

/* The brand's colours, once: the kit's THEMES.md (2026-11-09), light and dark.
   data-theme on <html> is always "light" or "dark" (see index.html and
   theme.ts). The kit's tokens map onto these: --bg, --surface (cards,
   panels, bands), --fg, --muted, --accent (its primary: buttons), --link,
   --line (its border: hairlines) and --focus. Two the kit leaves to the
   site: --border, input and button edges, which must keep 3:1 against
   --bg and so is darker than the kit's hairline; and the tints for chips,
   admin bands, "fine" tags and errors, drawn from its colours. Light links
   are only just 4.5:1 on ivory, so they're never set on a band darker than
   it. test_colour_tokens.py checks every pair a page puts together. */
:root {
  --bg: #faf6ec;
  --surface: #ffffff;
  --fg: #2e4a3b;
  --muted: #56665c;
  --link: #b5532c;
  --accent: #2e4a3b;
  --accent-hover: #1f3329;
  --on-accent: #faf6ec;
  --focus: #b5532c;
  --border: #8a8775;
  --line: #e4ddcb;
  --chip: #f3e4c2;
  --ok-bg: #e1ebdf;
  --admin-bg: #f6e3b8;
  --admin-line: #e8b866;
  --error: #a8321e;
  --notice-bg: #b5532c;
  --notice-fg: #ffffff;
  /* The brand's deep mustard: decorative only on light backgrounds, so
     the rating's number is always beside its spoons. */
  --rating: #d49a2a;
  /* The map of someone's cookbooks (ShelfMapPage): land with none of
     their books; then one, two to four, five or more, each 3:1 against
     the bare land; and a disputed place's hatching. */
  --map-land: #e4ddcb;
  --map-few: #5a8569;
  --map-some: #46705a;
  --map-many: #2e4a3b;
  --map-disputed: #7a7765;
  /* The new look (Ray's redesign spec, 2026-12-08): the green band at the
     top of every page, and the index row's page numbers and dots. Measured,
     light then dark (test_colour_tokens.py checks each):
     --on-band on --band 9.01, 10.83; --on-band-muted 7.42, 7.74;
     --band-accent 5.32, 6.92 (links, the focus ring and the main button on
     the band); --on-band-accent on --band-accent 7.34, 9.17, on
     --band-accent-hover 8.57, 10.72; --page-number on --bg 4.59, 6.56, on
     --surface 4.95, 5.78; --fg on --field-on-band 9.01, 14.36; --fg on
     --mark 7.73, 7.18; --bar-on on --bar-off 6.38, 7.45.
     Three of the spec's pairs fell short, so the band uses others: the
     focus ring (--focus on --band, 1.96 light) is --band-accent there; an
     edge on the band (--border, 2.69 light) is --on-band-muted; and a dark
     field on the band (1.33 against it) is outlined in --on-band-muted,
     not the spec's --border, for one rule in both themes. The dots are
     decoration, exempt, and kept visible: 1.65, 2.59 on --bg. */
  --band: #2e4a3b;
  --on-band: #faf6ec;
  --on-band-muted: #dce3d8;
  --band-accent: #e8b866;
  --band-accent-hover: #f0c987;
  --on-band-accent: #1f3329;
  --page-number: #b5532c;
  --leader: #c9c2ae;
  --shelf: #e8b866;
  --bar-on: #2e4a3b;
  --bar-off: #d8d1be;
  --field-on-band: #faf6ec;
  --mark: #f3e4c2;
  /* Sizes and corners (Ray's cleanup pass, 2026-11-11): used by what
     that pass touches, the rest as each page is. Phones end at 40rem,
     tablets at 56rem; media queries can't read variables. */
  --text-xs: 0.8125rem;
  --text-sm: 0.875rem;
  --text-md: 1rem;
  --text-lg: 1.125rem;
  --text-xl: 1.375rem;
  --text-2xl: 1.625rem; /* section headings */
  --text-3xl: 2.125rem; /* page titles on phones */
  --text-4xl: 3.25rem; /* page titles on desktop */
  --text-5xl: 3.875rem; /* home's headline on desktop */
  --radius-sm: 4px;
  --radius: 8px;
  --radius-lg: 12px;
  --page: 72rem;
  color-scheme: light;
}
:root[data-theme="dark"] {
  color-scheme: dark;
  --bg: #14201a;
  --surface: #1c2b23;
  --fg: #f2ede0;
  --muted: #a9b5ac;
  --link: #e58b63;
  --accent: #e8b866;
  --accent-hover: #f0c987;
  --on-accent: #14201a;
  --focus: #e8b866;
  --border: #6f8577;
  --line: #34493d;
  --chip: #24372d;
  --ok-bg: #22402e;
  --admin-bg: #3a3218;
  --admin-line: #6b5520;
  --error: #f2a8a2;
  --notice-bg: #e58b63;
  --notice-fg: #14201a;
  --rating: #e8b866;
  --map-land: #2b3d33;
  --map-few: #a08348;
  --map-some: #c99d4f;
  --map-many: #e8b866;
  --map-disputed: #7d9384;
  --band: #24372d;
  --on-band: #f2ede0;
  --on-band-muted: #c3cdc4;
  --band-accent: #e8b866;
  --band-accent-hover: #f0c987;
  --on-band-accent: #14201a;
  --page-number: #e58b63;
  --leader: #4a6455;
  --shelf: #e8b866;
  --bar-on: #f2ede0;
  --bar-off: #3a5044;
  --field-on-band: #14201a;
  /* The spec's rgba(232, 184, 102, 0.3) laid on --bg: the test reads hex. */
  --mark: #534e31;
}
:focus-visible {
  outline: 2px solid var(--focus);
  outline-offset: 2px;
}
body {
  margin: 0;
  background: var(--bg);
  color: var(--fg);
  font-family: "Outfit", system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  line-height: 1.55;
}
h1,
h2,
h3 {
  letter-spacing: -0.02em;
}
/* Hidden until Tab reaches it. */
.skip-link {
  position: absolute;
  left: 0.5rem;
  top: -4rem;
  z-index: 30;
  padding: 0.625rem 1rem;
  border-radius: var(--radius);
  background: var(--accent);
  color: var(--on-accent);
  font-weight: 600;
}
.skip-link:focus {
  top: 0.5rem;
}
main:focus {
  outline: none;
}
/* What a person typed can be one long word: a title, a name, a note, a web
   address. It breaks where it must, on every page, said once here and not
   by each place that shows one (Ray's round 4 list, A2, 2026-11-14: a web
   address in a report's note made Reports 255px too wide on a phone, and a
   title of one word did the same to seven other pages, where six rules of
   this file's had each covered a place of their own). The header is left
   out: its words are the site's but for the account's name, which is 32
   letters at most, and its phone menu fitted one of those at 320px. */
main,
.admin-bar,
footer {
  overflow-wrap: anywhere;
}
/* And what holds it may be narrower than the word, in a row or a grid. */
main :where(td, th, li, p, h1, h2, h3, a, dd, dt) {
  min-width: 0;
}
/* The other side of that: a table no longer keeps a column as wide as its
   longest word, so one long name beside them gave "Sources" and "Recipes"
   less than their own width and broke them in two (the authors' list at
   1280px, 2026-11-14). A column's heading and a number stay whole. */
main thead th,
main .numeric {
  white-space: nowrap;
}
.site-footer .bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.75rem 1.75rem;
  max-width: var(--page);
  margin: 0 auto;
  padding: 0.75rem 1.5rem;
}
.theme-choice {
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
  margin-left: auto;
}
.theme-choice select {
  font: inherit;
  padding: 0.25rem 0.5rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg);
  color: var(--fg);
}
.site-footer {
  margin-top: 3rem;
  border-top: 1px solid var(--line);
  color: var(--muted);
  font-size: 0.875rem;
}
.site-footer .bar {
  gap: 0.5rem 1.25rem;
  padding: 1.25rem 1.5rem 2rem;
}
.site-footer a,
.site-footer button.link {
  color: var(--link);
}
.install-how {
  max-width: var(--page);
  margin: -1rem auto 0;
  padding: 0 1.5rem 2rem;
  color: var(--fg);
}
main > article,
main > section {
  max-width: 40rem;
  margin: 0 auto;
  padding: 2rem 1rem 0;
}

/* A page laid out to the full width, as the redesigned ones are. */
main > article.wide {
  max-width: var(--page);
  padding: 2rem 1.5rem 0;
  box-sizing: border-box;
}
/* A phone has less to give to the space round a page (Ray's round 4 list,
   B3, 2026-11-14: an admin page's first thing to act on was one to two
   screens down). The rules that go with this one are each after the rule
   they tighten: .page-band, .section-title and .tool-panel. */
@media (max-width: 40rem) {
  main > article.wide {
    padding: 1rem 1rem 0;
  }
}
/* Buttons. One primary and one secondary, on a <button> or on a link that
   is one; 44px tall, for a thumb. A link in a sentence is terracotta and
   underlined (main a), and button.link is for a low-stakes extra only. */
button.primary,
a.primary,
button.secondary,
a.secondary {
  box-sizing: border-box;
  min-height: 2.75rem;
  padding: 0.5625rem 1rem;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg);
  color: var(--fg);
  font: inherit;
  line-height: 1.5;
  cursor: pointer;
}
a.primary,
a.secondary {
  display: inline-block;
  text-align: center;
  text-decoration: none;
}
button.primary,
a.primary {
  align-self: flex-start;
  border-color: var(--accent);
  background: var(--accent);
  color: var(--on-accent);
  font-weight: 600;
}
button.primary:hover,
a.primary:hover {
  border-color: var(--accent-hover);
  background: var(--accent-hover);
}
button.secondary:hover,
a.secondary:hover {
  background: var(--surface);
}
/* A file box's button, as the browser draws it, is light grey on either
   theme; drawn as a secondary button instead (Claude's choice, #248). */
input[type="file"] {
  max-width: 100%;
  font: inherit;
  color: var(--fg);
}
input[type="file"]::file-selector-button {
  box-sizing: border-box;
  min-height: 2.75rem;
  margin-right: 0.75rem;
  padding: 0.5625rem 1rem;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg);
  color: var(--fg);
  font: inherit;
  line-height: 1.5;
  cursor: pointer;
}
input[type="file"]::file-selector-button:hover {
  background: var(--surface);
}
button.primary:disabled {
  opacity: 0.6;
  cursor: default;
}
button.primary:disabled:hover {
  border-color: var(--accent);
  background: var(--accent);
}
button.secondary:disabled {
  opacity: 0.45;
  cursor: default;
}
button.secondary:disabled:hover {
  background: var(--bg);
}
button.secondary[aria-current="page"] {
  border-color: var(--fg);
  font-weight: 700;
}
button.secondary[aria-pressed="true"] {
  border-color: var(--fg);
  background: var(--fg);
  color: var(--bg);
}
button.secondary[aria-pressed="true"] .count {
  color: inherit;
}
/* The × that takes a chip, a name or a line away: drawn small, 44px square
   to tap. The square is its own box, beside what it follows, so it never
   lies over a link next to it; the margins keep it from making its line
   any taller. */
button.remove {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  box-sizing: border-box;
  min-width: 2.75rem;
  min-height: 2.75rem;
  margin: -0.75rem 0;
  padding: 0;
  border: none;
  background: none;
  color: var(--fg);
  font: inherit;
  font-size: var(--text-lg);
  line-height: 1;
  vertical-align: middle;
  cursor: pointer;
}
button.remove:disabled {
  opacity: 0.45;
  cursor: default;
}
/* A name in running text with the × that takes it away: one box, so the
   × never wraps away from what it removes, and 44px tall, so where
   several wrap, one line's × doesn't lie over the next line's (three
   other names in a narrow card did, by 19px). The box is as wide as its
   name, and moves to the next line whole; only a name wider than the
   page breaks inside it. It was `nowrap`, and a name of sixty letters
   that a moderator typed put its × 147px past a phone's edge (found
   2026-11-15 by the check, on a piece of equipment's tools). */
.with-remove {
  display: inline-flex;
  align-items: center;
  max-width: 100%;
  min-height: 2.75rem;
}
/* In a row of a table or a list: drawn smaller, and still 44px to tap. */
button.primary.small,
a.primary.small,
button.secondary.small,
a.secondary.small {
  position: relative;
  min-height: 0;
  padding: 0.25rem 0.625rem;
  font-size: var(--text-sm);
}
button.primary.small::after,
a.primary.small::after,
button.secondary.small::after,
a.secondary.small::after {
  content: "";
  position: absolute;
  top: 50%;
  left: 50%;
  width: max(100%, 2.75rem);
  height: max(100%, 2.75rem);
  transform: translate(-50%, -50%);
}
.chip-input {
  display: flex;
  flex-wrap: wrap;
  /* 0.8125rem between rows: with a chip 31px tall, rows are 44px apart,
     the height of a chip's × to tap. At 0.375rem one row's × lay over the
     next row's, and over the text box below; at 0.625rem, still over the
     next row's by 7px (measured at 390px with three chips). */
  gap: 0.8125rem 0.375rem;
  align-items: center;
  padding: 0.375rem 0.5rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg);
  cursor: text;
}
.chip-input input {
  flex: 1 1 10rem;
  min-width: 0;
  border: none;
  padding: 0.25rem;
  font: inherit;
  background: transparent;
  color: var(--fg);
}
.chip-input input:focus {
  outline: none;
}
.chip-input:focus-within {
  outline: 2px solid var(--accent);
  outline-offset: 1px;
}
.chip {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
  /* Nothing on the right: its × has its own room (button.remove). */
  padding: 0.25rem 0 0.25rem 0.5rem;
  border-radius: 6px;
  background: var(--chip);
  color: var(--fg);
  font-size: 0.9375rem;
}

/* Search: what its page shares with others. Its form's rules are its own
   (pages/SearchPage.vue). */
/* What you're leaving out: struck through, so it reads as "not this". */
.chip-unwanted {
  text-decoration: line-through;
  text-decoration-thickness: 1px;
}
.muted {
  color: var(--muted);
  font-weight: normal;
}
.hits {
  list-style: none;
  margin: 0;
  padding: 0;
}
.hits .hit {
  display: flex;
  gap: 1rem;
  margin: 0 0 0.75rem;
  padding: 0.875rem 1rem;
  border: 1px solid var(--line);
  border-radius: 8px;
}
/* A source's cover beside a recipe (CoverThumb.vue): its picture, on a
   block of its drawn cover's colour, which is what shows where there's no
   picture or it hasn't come. */
.hit-cover {
  position: relative;
  flex: none;
  width: 3rem;
  height: 4.5rem;
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: 4px;
  background: var(--cover, #2e4a3b);
}
.hit-cover img {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
  opacity: 0;
}
.hit-cover img.arrived {
  opacity: 1;
}
.hit h3 {
  margin: 0 0 0.125rem;
  font-size: 1.0625rem;
}
.hit p {
  margin: 0.125rem 0 0;
  font-size: 0.9375rem;
}
.hit-where,
.hit-needs {
  color: var(--muted);
}
.hit-have {
  font-weight: 600;
}
.pager {
  display: flex;
  flex-wrap: wrap;
  gap: 0.375rem;
  align-items: center;
  justify-content: center;
  margin: 1.25rem 0 0;
}

/* The yellow band of admin tools under the header, from the wireframes. */
/* The band above the header on a site that isn't production, or with a
   notice (routers/site.py). */
.site-notice {
  background: var(--notice-bg);
  color: var(--notice-fg);
  font-size: 0.9375rem;
  font-weight: 600;
}
.site-notice p {
  max-width: var(--page);
  margin: 0 auto;
  padding: 0.5rem 1rem;
  text-align: center;
}
/* The band under the header while the page is the copy kept on this
   device (offline.ts). */
.kept-notice {
  background: var(--chip);
  color: var(--fg);
  font-size: 0.9375rem;
}
.kept-notice p {
  max-width: var(--page);
  margin: 0 auto;
  padding: 0.5rem 1.5rem;
}
.kept-here .check {
  display: block;
  font-weight: 600;
}
.admin-bar {
  background: var(--admin-bg);
  border-bottom: 1px solid var(--admin-line);
  font-size: 0.9375rem;
}
.admin-bar .bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.375rem 1.25rem;
  max-width: var(--page);
  margin: 0 auto;
  padding: 0.5rem 1.5rem;
}
.admin-bar a {
  color: var(--fg);
}
.admin-bar a[aria-current="page"] {
  font-weight: 700;
  text-decoration: none;
}
/* The band at the top of every page (PageBand.vue; Ray's redesign spec,
   2026-12-08). It is the width of its page's column. Its green reaches the
   screen's edges by a border image drawn outside its box, which never makes
   a page scroll: a band 100vw wide would be wider than the page wherever
   there's a scrollbar, by the scrollbar. Not a shadow cut off by a
   clip-path, which would cut off a list hanging from a box on the band too.

   What's in it is set in the band's colors by renaming the page's: a line,
   a link or a button inside reads --fg and gets --on-band. A box keeps the
   page's own, through --page-fg and --page-muted, set on <main> where they
   are still the page's. */
main {
  --page-fg: var(--fg);
  --page-muted: var(--muted);
  --page-link: var(--link);
  --page-focus: var(--focus);
  --page-border: var(--border);
  --page-accent: var(--accent);
  --page-accent-hover: var(--accent-hover);
  --page-on-accent: var(--on-accent);
}
main > :is(article, section):has(> .page-band) {
  padding-top: 0;
}
.page-band {
  --fg: var(--on-band);
  --muted: var(--on-band-muted);
  --link: var(--band-accent);
  --focus: var(--band-accent);
  --border: var(--on-band-muted);
  --accent: var(--band-accent);
  --accent-hover: var(--band-accent-hover);
  --on-accent: var(--on-band-accent);
  margin-bottom: 1.5rem;
  padding: 1.5rem 0 1.75rem;
  background: var(--band);
  border-image: linear-gradient(var(--band) 0 0) fill 0 / / 0 100vmax;
  color: var(--fg);
}
/* A box on the band is the page's: drawn in --bg, which is
   --field-on-band in both themes, with what's in it in the page's colors;
   so are a chip, a list of choices hanging from a box, and a panel opened
   from the band (.off-band: Search's More options). A box's edge against
   the band is its fill in light (9.01) and, in dark, its --border (3.19). */
.page-band :where(input, select, textarea, .chip-input, .chip, .options, .off-band) {
  --fg: var(--page-fg);
  --muted: var(--page-muted);
  --link: var(--page-link);
  --focus: var(--page-focus);
  --border: var(--page-border);
  --accent: var(--page-accent);
  --accent-hover: var(--page-accent-hover);
  --on-accent: var(--page-on-accent);
  color: var(--fg);
}
.page-band a:not(.primary, .secondary) {
  color: var(--link);
}
.page-band :is(button, a).secondary,
.page-band :is(button, a).secondary:hover {
  background: transparent;
}
.page-band :is(button, a).secondary:hover {
  border-color: var(--fg);
}
.band-head {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  justify-content: space-between;
  gap: 1rem 1.5rem;
}
.band-title {
  flex: 1 1 20rem;
  min-width: 0;
}
.band-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
}
/* Page titles: 34px on a phone up to 52px on a desktop, by the width. */
.page-band h1 {
  margin: 0;
  font-size: clamp(var(--text-3xl), 5vw, var(--text-4xl));
  font-weight: 700;
  line-height: 1.02;
  letter-spacing: -0.02em;
}
.page-band .band-title > p {
  margin: 0.625rem 0 0;
  color: var(--muted);
}
.page-band .band-title > .kind {
  margin: 0 0 0.375rem;
  color: var(--muted);
  font-size: var(--text-sm);
  font-weight: 600;
  letter-spacing: 0.04em;
  text-transform: uppercase;
}
/* The link back: the parent only, on one line however long its name, and
   44px to tap: 12px of the link above and below its words, which the
   margins take back (as the breadcrumb's was, round 2 spec, 2026-11-13). */
.page-band .crumbs {
  margin: 0 0 0.5rem;
  font-size: var(--text-sm);
}
.page-band .crumb-back {
  display: block;
  width: fit-content;
  max-width: 100%;
  margin: -0.75rem 0;
  padding: 0.75rem 0;
  overflow: hidden;
  text-decoration: none;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.page-band .crumb-back:hover {
  text-decoration: underline;
}
.page-band .crumb-back::before {
  content: "‹ ";
}
@media (max-width: 40rem) {
  .page-band {
    margin-bottom: 1rem;
    padding: 1rem 0 1.25rem;
  }
  /* The buttons go under the title, side by side, the width of the page. */
  .band-actions {
    flex-basis: 100%;
  }
  .band-actions > * {
    flex: 1 1 0;
  }
}

/* A source's page. */
.source-head {
  display: grid;
  grid-template-columns: 9rem minmax(0, 1fr) 16rem;
  gap: 1.5rem;
  align-items: start;
}
@media (max-width: 56rem) {
  .source-head {
    grid-template-columns: 6rem minmax(0, 1fr);
  }
  .source-side {
    grid-column: 1 / -1;
  }
}
/* Beside the cover: where to buy the selected edition, then elsewhere. */
.source-side {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}
.source-buy {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  padding: 0.75rem 1rem 1rem;
  border: 1px solid var(--line);
  border-radius: 8px;
}
.source-buy h2 {
  margin: 0;
  font-size: 1rem;
}
.source-buy .buy-edition {
  margin: -0.25rem 0 0.25rem;
  color: var(--muted);
  font-size: 0.8125rem;
}
.source-buy a.secondary {
  display: block;
  text-align: center;
}
.source-buy .buy-note {
  margin: 0.125rem 0 0;
}
/* Choosing the shops, under the buttons. */
.shop-chooser {
  margin-top: 0.5rem;
  font-size: 0.875rem;
}
.shop-chooser summary {
  color: var(--link);
  cursor: pointer;
  text-decoration: underline;
}
.shop-chooser .help {
  margin: 0.5rem 0;
  color: var(--muted);
}
.shop-list {
  margin: 0;
  padding: 0;
  list-style: none;
}
.shop-list li {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
  padding: 0.25rem 0;
  border-top: 1px solid var(--line);
}
.shop-list label {
  display: flex;
  align-items: center;
  gap: 0.375rem;
}
.shop-moves {
  display: flex;
  gap: 0.25rem;
}
.source-cover {
  width: 100%;
  aspect-ratio: 2 / 3;
  /* Whole and padded, as in the grid (.cover-card). */
  object-fit: contain;
  border: 1px solid var(--line);
  border-radius: 4px;
  background: var(--surface);
  box-sizing: border-box;
}
.source-about p {
  margin: 0.25rem 0;
}
.tags {
  display: flex;
  flex-wrap: wrap;
  gap: 0.375rem;
  list-style: none;
  margin: 0.5rem 0;
  padding: 0;
}
.tags li {
  margin: 0;
  padding: 0.125rem 0.5rem;
  border-radius: 4px;
  background: var(--surface);
  font-size: 0.8125rem;
}
.source-about .actions,
.book-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  gap: 0.5rem;
  margin-top: 0.75rem;
}
/* In a row with the search, the shelf's button starts where the row does. */
.source-about .book-actions > .shelf-button {
  margin: 0;
}
@media (max-width: 40rem) {
  /* The title has the page's width, over the cover and what's beside it:
     beside a 6rem cover a long one was seven lines (Ray's round 4 list,
     B12). The kind and the title are in the band above now (Ray's
     redesign spec, 2026-12-08). What's in .source-about is laid out here, a
     row each: beside the cover, and from the buttons on, across. */
  .source-head {
    column-gap: 1rem;
    row-gap: 0;
  }
  .source-about {
    display: contents;
  }
  .source-about > * {
    grid-column: 2;
  }
  .source-about > #source-buy-first,
  .source-about > .book-actions,
  .source-about > .book-actions ~ * {
    grid-column: 1 / -1;
  }
  /* The shops, for a book that's wanted (BookPage.vue): empty otherwise,
     and then it takes no room. */
  .source-about > #source-buy-first:not(:empty) {
    margin: 0.75rem 0 0.25rem;
  }
  .source-head > .source-cover {
    grid-column: 1;
    grid-row: 1 / span 9;
    align-self: start;
  }
  .source-head > .source-side {
    margin-top: 1.5rem;
  }
  /* Having it and searching in it share a row while both fit. */
  .book-actions > * {
    flex: 1 1 0;
  }
  .book-actions > a.secondary {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    padding-left: 0.75rem;
    padding-right: 0.75rem;
    text-align: center;
  }
  .source-about > .fold-toggle {
    justify-self: start;
  }
  .source-about .actions:not(.open) {
    display: none;
  }
}
.source-elsewhere {
  padding: 0.75rem 1rem;
  border: 1px solid var(--line);
  border-radius: 8px;
}
.source-elsewhere h2 {
  margin: 0 0 0.375rem;
  font-size: 1rem;
}
.source-elsewhere p {
  margin: 0.25rem 0;
}
.source-section {
  margin-top: 2rem;
}
.source-section h2 {
  margin: 0 0 0.5rem;
  font-size: 1.125rem;
}
.edition-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 0 0.25rem;
  border-bottom: 1px solid var(--line);
}
.edition-tabs button {
  font: inherit;
  font-size: 0.9375rem;
  padding: 0.5rem 0.75rem;
  border: none;
  border-bottom: 3px solid transparent;
  background: none;
  color: var(--muted);
  cursor: pointer;
}
.edition-tabs button[aria-pressed="true"] {
  border-bottom-color: var(--accent);
  color: var(--fg);
  font-weight: 700;
}
.edition-facts {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(10rem, 1fr));
  gap: 0.75rem 1.5rem;
  margin: 0.75rem 0 0;
}
.edition-facts dt {
  color: var(--muted);
  font-size: 0.8125rem;
}
.edition-facts dd {
  margin: 0;
}
.ingredient-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  list-style: none;
  padding: 0;
  margin: 0;
}
.ingredient-chips li {
  margin: 0;
  padding: 0.25rem 0.75rem;
  border: 1px solid var(--line);
  border-radius: 999px;
  font-size: 0.9375rem;
}
.ingredient-chips .count {
  margin-left: 0.375rem;
  color: var(--muted);
}
.chip-toggle {
  font: inherit;
  border: none;
  background: none;
  color: var(--fg);
  padding: 0;
  cursor: pointer;
}
.table-head {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 0.5rem 1rem;
  margin-bottom: 0.5rem;
}
.table-head h2 {
  margin: 0;
}
.table-controls {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
}
.table-controls .pair {
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
}
.table-controls input,
.table-controls select {
  font: inherit;
  padding: 0.375rem 0.625rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg);
  color: var(--fg);
  min-width: 0;
}
.recipe-table {
  width: 100%;
  border-collapse: collapse;
  border: 1px solid var(--line);
  font-size: 0.9375rem;
}
.recipe-table th {
  background: var(--surface);
  text-align: left;
  font-weight: 600;
}
.recipe-table th,
.recipe-table td {
  padding: 0.5rem 0.75rem;
  border-bottom: 1px solid var(--line);
  vertical-align: top;
}
.recipe-table td:first-child {
  white-space: nowrap;
}
.recipe-table .lines {
  color: var(--muted);
}
.recipe-table .chapter-note {
  font-size: 0.8125rem;
}
.buy-links {
  margin-top: 0.75rem;
}
.buy-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.375rem 0.75rem;
  margin: 0;
}
.buy-note {
  margin: 0.375rem 0 0;
  color: var(--muted);
  font-size: 0.8125rem;
}
.find-chapter {
  margin: 0.5rem 0 0;
  color: var(--muted);
  font-size: 0.875rem;
}
/* On a phone each row becomes a small card. */
@media (max-width: 40rem) {
  .recipe-table thead {
    display: none;
  }
  .recipe-table tr {
    display: block;
    padding: 0.5rem 0.75rem;
    border-bottom: 1px solid var(--line);
  }
  .recipe-table,
  .recipe-table tbody {
    display: block;
  }
  .recipe-table td,
  .recipe-table td:first-child {
    display: block;
    padding: 0.125rem 0;
    border: none;
    white-space: normal;
  }
}
/* And on anything up to a small laptop, for the tables whose columns don't
   fit one (Ray's round 5 list, item 2, 2026-11-15): the recipes using an
   ingredient, records with numbers (Buy-link clicks, API usage), People
   and Merged books up to 56rem, the flags up to 60rem. The four rules above, said
   again, since a media query can't be given a list of widths; :where()
   keeps them no stronger than those, so each table's own card rules,
   further down, still decide. */
@media (max-width: 56rem) {
  .recipe-table:where(.uses-table, .pairs, .tally, .people-table, .merge-table) thead {
    display: none;
  }
  .recipe-table:where(.uses-table, .pairs, .tally, .people-table, .merge-table) tr {
    display: block;
    padding: 0.5rem 0.75rem;
    border-bottom: 1px solid var(--line);
  }
  .recipe-table:where(.uses-table, .pairs, .tally, .people-table, .merge-table),
  .recipe-table:where(.uses-table, .pairs, .tally, .people-table, .merge-table) tbody {
    display: block;
  }
  .recipe-table:where(.uses-table, .pairs, .tally, .people-table, .merge-table) td,
  .recipe-table:where(.uses-table, .pairs, .tally, .people-table, .merge-table) td:first-child {
    display: block;
    padding: 0.125rem 0;
    border: none;
    white-space: normal;
  }
}
@media (max-width: 60rem) {
  .recipe-table:where(.flag-table) thead {
    display: none;
  }
  .recipe-table:where(.flag-table) tr {
    display: block;
    padding: 0.5rem 0.75rem;
    border-bottom: 1px solid var(--line);
  }
  .recipe-table:where(.flag-table),
  .recipe-table:where(.flag-table) tbody {
    display: block;
  }
  .recipe-table:where(.flag-table) td,
  .recipe-table:where(.flag-table) td:first-child {
    display: block;
    padding: 0.125rem 0;
    border: none;
    white-space: normal;
  }
}
.badge {
  display: inline-block;
  margin-left: 0.5rem;
  padding: 0 0.375rem;
  border: 1px solid var(--border);
  border-radius: 4px;
  color: var(--muted);
  font-size: 0.75rem;
}
.table-foot {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 0.25rem 1rem;
  margin-top: 0.5rem;
}
.table-foot .status {
  margin: 0;
}
.credit-line {
  margin-top: 2rem;
}

/* A recipe's page. */
.recipe-title {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem 0.75rem;
}
.recipe-title .badge {
  margin: 0;
}
.recipe-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 16rem;
  gap: 2rem;
  margin-top: 1.25rem;
}
@media (max-width: 56rem) {
  .recipe-layout {
    grid-template-columns: minmax(0, 1fr);
    gap: 1rem;
  }
}
.find-it {
  display: flex;
  gap: 1rem;
  padding: 1rem 1.25rem;
  border-radius: 8px;
  background: var(--surface);
}
.find-cover {
  flex: none;
  width: 4rem;
  height: 6rem;
  object-fit: cover;
  border: 1px solid var(--line);
  border-radius: 4px;
  background: var(--bg);
}
.find-about {
  min-width: 0;
}
.find-about p {
  margin: 0.125rem 0;
}
.find-label {
  color: var(--muted);
  font-size: 0.8125rem;
}
.find-source {
  font-size: 1.125rem;
  font-weight: 700;
}
.find-place {
  margin-top: 0.375rem !important;
  font-size: 1.375rem;
  font-weight: 700;
}
.find-place .web-address {
  font-size: 1rem;
  font-weight: normal;
}
.find-edition {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 0.25rem 0.75rem;
}
.find-edition label,
.find-edition-only {
  color: var(--muted);
  font-size: 0.875rem;
}
.find-edition select {
  font: inherit;
  font-size: 0.9375rem;
  padding: 0.25rem 0.5rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg);
  color: var(--fg);
  max-width: 100%;
}
.reference-note {
  color: var(--muted);
  font-size: 0.9375rem;
}
.recipe-section {
  margin-top: 1.75rem;
}
.recipe-section h2 {
  margin: 0;
  font-size: 1.125rem;
}
.recipe-section .table-head {
  margin-bottom: 0.625rem;
}
.copy-list {
  display: inline-flex;
  align-items: center;
  gap: 0.75rem;
}
.ingredient-lines {
  list-style: none;
  margin: 0;
  padding: 0;
  border: 1px solid var(--line);
  border-radius: 8px;
}
.ingredient-lines li {
  margin: 0;
  padding: 0.625rem 0.875rem;
  border-bottom: 1px solid var(--line);
}
.ingredient-lines li:last-child {
  border-bottom: none;
}
.used-in {
  display: flex;
  justify-content: space-between;
  gap: 1rem;
}
/* Beside allergen information, wherever it is (allergens.ts): small and
   muted, as it was written to be. Until 2026-11-15 the rule began
   ".used-in", left from an edit to the one before it, so it matched only a
   notice inside a "Used in" row, where there is none, and the notice was an
   ordinary paragraph from the day it was added. *Ray, 2026-11-15, shown
   both: "yes, apply the allergen style".* */
.allergen-notice {
  font-size: 0.875rem;
  color: var(--muted);
  margin: 0.5rem 0 0.75rem;
  max-width: 48rem;
}
/* An ingredient line's grocery links (grocery.ts): quiet beside the line. */
.shop-links {
  color: var(--muted);
  font-size: 0.875rem;
  white-space: nowrap;
}
.page-ref {
  white-space: nowrap;
}
.recipe-aside {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}
.flag-box {
  padding: 0.75rem 1rem;
  border: 1px solid var(--admin-line);
  border-radius: 8px;
  background: var(--admin-bg);
}
.flag-box h2 {
  margin: 0 0 0.375rem;
  font-size: 1rem;
}
.recipe-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  align-items: center;
}
.added-by {
  margin: 0;
  padding-top: 0.75rem;
  border-top: 1px solid var(--line);
}

/* An ingredient's page and an author's. */
.ingredient-head {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-start;
  gap: 0.75rem 1.5rem;
}
/* An ingredient's page: search with it, and shop for it (grocery.ts). */
.ingredient-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  align-items: center;
}
.ingredient-cards {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(14rem, 1fr));
  gap: 1rem;
  margin-top: 1.25rem;
}
.ingredient-cards > div {
  padding: 0.75rem 1rem;
  border: 1px solid var(--line);
  border-radius: 8px;
}
.no-relations {
  margin: 1.25rem 0 0;
}
/* The recipes using it, as a table: each column has its share (Ray's round
   5 list, 2a). Left to the browser, and with any word free to break, the
   book's column was given 71px of an 820px screen and a title ran down six
   lines of it, while the recipe's took 491px. */
.uses-table {
  table-layout: fixed;
}
.uses-table th {
  box-sizing: border-box;
}
.uses-table th:nth-child(1) {
  width: 43%;
}
.uses-table th:nth-child(2) {
  width: 29%;
}
/* 7.5rem, not the list's 5.5rem: with its padding off, that left 64px for
   "p. 22 · 4.5 of 5 spoons", which is four lines of it. The line as
   written has the rest: 118px on the narrowest screen that shows a table. */
.uses-table th:nth-child(3) {
  width: 7.5rem;
}
.uses-table td:first-child {
  white-space: normal;
}
@media (max-width: 56rem) {
  /* A recipe using it: its title, then one line of which book and where
     (Ray's round 4 list, B10); and so up to 56rem, where four columns
     are still too many (round 5, 2a). */
  .uses-table tr {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    column-gap: 0.75rem;
  }
  .uses-table td,
  .uses-table td:first-child {
    grid-column: 1 / -1;
  }
  .uses-table td.uses-source {
    grid-column: 1;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .uses-table td.uses-where {
    grid-column: 2;
    white-space: nowrap;
  }
  .uses-table td.lines.same {
    display: none;
  }
}
.ingredient-cards h2 {
  margin: 0 0 0.25rem;
  color: var(--muted);
  font-size: 0.875rem;
  font-weight: 600;
}
.ingredient-cards p {
  margin: 0;
}
.recipe-table a.strong {
  font-weight: 600;
}
.show-more {
  margin-top: 0.75rem;
}
.author-facts {
  margin: 0 0 0.5rem;
  color: var(--muted);
}
.author-wikidata .help {
  margin: 0;
  color: var(--muted);
  font-size: 0.875rem;
}
.clash-list {
  margin: 0;
  padding-left: 1.25rem;
  font-size: 0.9375rem;
}
.author-links {
  display: flex;
  flex-wrap: wrap;
  gap: 0.25rem 1.25rem;
  list-style: none;
  margin: 0.5rem 0 0;
  padding: 0;
}
.author-links li {
  margin: 0;
}

/* The front page. */
.hero {
  background: var(--surface);
  border-bottom: 1px solid var(--line);
}
.hero-inner {
  max-width: 44rem;
  margin: 0 auto;
  padding: 3.5rem 1.5rem 2.5rem;
}
.hero h1 {
  margin: 0 0 0.75rem;
  font-size: clamp(1.75rem, 5vw, 2.5rem);
  line-height: 1.15;
}
.lede {
  margin: 0 0 1.5rem;
  color: var(--muted);
  font-size: 1.0625rem;
}
.hero-search {
  display: flex;
  gap: 0.5rem;
  margin-bottom: 1.25rem;
}
.hero-search input {
  flex: 1;
  min-width: 0;
  font: inherit;
  padding: 0.625rem 0.75rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg);
  color: var(--fg);
}
.hero-search button.primary {
  align-self: stretch;
}
.hero-have .isbn-form {
  margin-bottom: 0.75rem;
}
.hero-have .chosen {
  margin-bottom: 0.75rem;
}
.hero-have .chosen li {
  background: var(--chip);
  border-color: transparent;
}
.hero-have .help {
  margin: 0.5rem 0 0;
  color: var(--muted);
  font-size: 0.875rem;
}
.home-section {
  max-width: var(--page);
  margin: 2.5rem auto 0;
  padding: 0 1.5rem;
  box-sizing: border-box;
}
.section-head {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: baseline;
  gap: 0.5rem 1rem;
}
.section-head h2 {
  margin: 0 0 1rem;
  font-size: 1.25rem;
}
/* The list pages: Sources, Ingredients, Authors. */
.add-panels {
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem;
  align-items: flex-start;
  margin: 1.25rem 0 0;
}
.add-panel {
  flex: 0 1 auto;
}
/* A button that opens what a phone has no room to leave open: the ways to
   add a source, what changes a book. Not drawn on a wide screen, where
   what it opens is in view. */
.fold-toggle {
  display: none;
}
.fold-toggle svg {
  width: 0.625rem;
  height: 0.375rem;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.5;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.fold-toggle[aria-expanded="true"] svg {
  transform: rotate(180deg);
}
@media (max-width: 40rem) {
  .fold-toggle {
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
    margin-top: 0.75rem;
  }
  .add-panels.several:not(.open) {
    display: none;
  }
  .add-panels.several {
    margin-top: 0.75rem;
  }
}
.add-panel[open] {
  flex: 1 1 100%;
  padding: 0 1rem 1rem;
  border: 1px solid var(--line);
  border-radius: 8px;
}
.add-panel > summary {
  display: inline-block;
  padding: 0.375rem 0.875rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  cursor: pointer;
  font-size: 0.9375rem;
  list-style: none;
}
.add-panel > summary::-webkit-details-marker {
  display: none;
}
.add-panel > summary::before {
  content: "+ ";
}
.add-panel[open] > summary {
  margin: 0.75rem 0;
  padding: 0;
  border: none;
  font-weight: 600;
}
.add-panel[open] > summary::before {
  content: "− ";
}
.add-panel .isbn-form {
  max-width: 32rem;
  margin-bottom: 0;
}
.list-tools {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-end;
  gap: 0.75rem 1.5rem;
  margin: 1.5rem 0 0.75rem;
}
.list-find {
  display: flex;
  flex-direction: column;
  gap: 0.375rem;
  flex: 1 1 18rem;
  max-width: 32rem;
}
.list-find label {
  font-weight: 600;
}
.list-find input {
  font: inherit;
  padding: 0.5rem 0.75rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg);
  color: var(--fg);
}
.kind-filter {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  margin-bottom: 1rem;
}
.kind-filter .count {
  margin-left: 0.25rem;
  color: var(--muted);
}
.author-list .numeric {
  text-align: right;
}
/* Its columns have their shares too (found by the check between a phone
   and a desktop, round 5, 2e): a name is kept on one line in a first
   column, and one of sixty letters made the page 72px wider than a 700px
   screen, with "Known for" in what was left. */
.author-list {
  table-layout: fixed;
}
.author-list th {
  box-sizing: border-box;
}
.author-list th:nth-child(1) {
  width: 42%;
}
.author-list th.numeric {
  width: 5.5rem;
}
.author-list td:first-child {
  white-space: normal;
}
.cell-label {
  display: none;
}
@media (max-width: 56rem) {
  /* With the cards that records with numbers, and merges, are up to here. */
  :where(.pairs, .tally, .merge-table) .cell-label {
    display: inline;
    color: var(--muted);
  }
}
@media (max-width: 40rem) {
  .cell-label {
    display: inline;
    color: var(--muted);
  }
  .author-list td.empty {
    display: none;
  }
  .author-list .numeric {
    text-align: left;
  }
  .author-list td.numeric {
    display: inline-block;
    margin-right: 1rem;
  }
}
.results-count {
  margin: 0 0 1rem;
}.cover-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(9.5rem, 1fr));
  gap: 1.5rem 1.25rem;
  list-style: none;
  padding: 0;
  margin: 0;
}
.cover-grid li {
  margin: 0;
}
.cover-card {
  display: flex;
  flex-direction: column;
  gap: 0.125rem;
  color: var(--fg);
  text-decoration: none;
}
/* A cover: the printed face, which gives the card its shape, and the picture
   laid over it once it has arrived (components/SourceCover.vue). */
.cover-card .cover {
  position: relative;
  display: block;
  margin-bottom: 0.5rem;
}
.cover-card .cover-blank {
  width: 100%;
  aspect-ratio: 2 / 3;
  border-radius: 4px;
  box-sizing: border-box;
}
.cover-card .cover img {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  /* The whole cover, padded where it isn't 2:3, never cut to fit (Ray,
     2026-12-08). The frame stays 2:3, so a row's titles still line up. */
  object-fit: contain;
  border: 1px solid var(--line);
  border-radius: 4px;
  background: var(--surface);
  box-sizing: border-box;
  opacity: 0;
  transition: opacity 0.2s ease-out;
}
.cover-card .cover img.arrived {
  opacity: 1;
}
/* Under a picture the face is gone, not only covered, so the browser's find
   doesn't stop on a title nobody can see. After the fade, not at its start. */
.cover-card .cover:has(img.arrived) .cover-blank {
  visibility: hidden;
  transition: visibility 0s 0.2s;
}
@media (prefers-reduced-motion: reduce) {
  .cover-card .cover img,
  .cover-card .cover:has(img.arrived) .cover-blank {
    transition: none;
  }
}
.cover-card strong {
  color: var(--link);
  text-decoration: underline;
}
.cover-card .kind {
  color: var(--muted);
  font-size: 0.75rem;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}
.cover-card .byline {
  color: var(--muted);
  font-size: 0.8125rem;
}
/* Ticking books for your shelf, on the Sources list and search's results
   (components/ShelfChooseBar.vue): a box a finger can find, 2.75rem tall,
   above a book's card and under a recipe's book. */
.choose-toggle {
  margin: 0 0 1rem;
}
.choose-book {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  min-height: 2.75rem;
  cursor: pointer;
}
.choose-book input {
  width: 1.25rem;
  height: 1.25rem;
  margin: 0;
  flex: none;
}
.value-cards {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(15rem, 1fr));
  gap: 1rem;
}
.value-cards > div {
  padding: 1rem 1.25rem;
  border: 1px solid var(--line);
  border-radius: 8px;
}
.value-cards h3 {
  margin: 0 0 0.375rem;
  font-size: 1rem;
}
.value-cards p {
  margin: 0;
  color: var(--muted);
  font-size: 0.9375rem;
}
.status,
.updated {
  color: var(--muted);
  font-size: 0.875rem;
}
/* A link: terracotta and underlined, in a sentence or as a card's title. */
main a {
  color: var(--link);
}
main li {
  margin-bottom: 0.5rem;
}
main h2 {
  margin-top: 2rem;
  font-size: 1.125rem;
}
.name-form {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  max-width: 24rem;
}
.name-form label {
  font-weight: 600;
}
.name-form input {
  font: inherit;
  padding: 0.5rem 0.625rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg);
  color: var(--fg);
}
.name-form .help {
  margin: 0;
  color: var(--muted);
  font-size: 0.875rem;
}
.name-form .error {
  margin: 0;
  color: var(--error);
}
.isbn-form {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  margin-bottom: 2rem;
}
.isbn-form label {
  font-weight: 600;
}
.isbn-form .row {
  display: flex;
  gap: 0.5rem;
}
.isbn-form input {
  flex: 1;
  min-width: 0;
  font: inherit;
  padding: 0.5rem 0.625rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg);
  color: var(--fg);
}
.isbn-form .error {
  margin: 0;
  color: var(--error);
}
.book-list {
  list-style: none;
  padding: 0;
  display: grid;
  gap: 0.75rem;
}
.byline,
.subtitle {
  display: block;
  color: var(--muted);
}
.book-head {
  display: flex;
  gap: 1.25rem;
  align-items: flex-start;
}
.book-head img {
  width: 120px;
  border-radius: 4px;
  flex: none;
}
.book-head h1 {
  margin-top: 0;
}
@media (max-width: 480px) {
  .book-head {
    flex-direction: column;
  }
}
.editions li,
.recipe-list li {
  margin-bottom: 0.5rem;
}
.page-ref {
  margin-left: 0.5rem;
  color: var(--muted);
  font-size: 0.875rem;
}
.ol-link {
  margin-top: 2rem;
}
.ol-link .isbn-form {
  margin-bottom: 1rem;
}
.ol-preview ul {
  padding-left: 1.25rem;
}
.ol-preview li {
  margin-bottom: 0.25rem;
}
.ol-differences {
  list-style: none;
  padding: 0;
}
.ol-differences li {
  margin-bottom: 0.75rem;
}
.ol-values,
.ol-covers {
  display: block;
  margin-left: 1.75rem;
  color: var(--muted);
}
.ol-values .theirs {
  color: var(--fg);
}
.ol-covers img {
  width: 48px;
  vertical-align: middle;
  border-radius: 4px;
}
.ol-link .error {
  color: var(--error);
}
.recipe-form {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  max-width: 32rem;
}
.recipe-form > label,
.recipe-form > .form-heading {
  font-weight: 600;
  margin: 0.75rem 0 0;
}
.recipe-form input:not([type="checkbox"]),
.recipe-form textarea {
  font: inherit;
  padding: 0.5rem 0.625rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg);
  color: var(--fg);
}
.recipe-form fieldset {
  border: none;
  padding: 0;
  margin: 0.75rem 0 0;
}
.recipe-form legend {
  font-weight: 600;
  padding: 0;
}
.recipe-form .help {
  margin: 0;
  color: var(--muted);
  font-size: 0.875rem;
}
.recipe-form > label.check {
  font-weight: normal;
}
.family-add {
  margin: 1rem 0 1.5rem;
}
.family-add summary {
  cursor: pointer;
  font-weight: 600;
}
.family-add .recipe-form {
  margin-top: 0.75rem;
}
/* What a family collection keeps and who sees it, before the tick box. */
.notice {
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 0.25rem 0.875rem;
  font-size: 0.9375rem;
}
.notice p {
  margin: 0.5rem 0;
}
.inline-form {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  align-items: center;
  margin: 0.5rem 0;
}
.inline-form input {
  font: inherit;
  padding: 0.375rem 0.5rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg);
  color: var(--fg);
  min-width: 0;
  flex: 1 1 12rem;
}
.visually-hidden {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0 0 0 0);
  white-space: nowrap;
}
.recipe-form .error {
  color: var(--error);
}
/* Adding a recipe: four steps, then a box per ingredient line with its
   check beside it (Ray's wireframe). */
.steps {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  list-style: none;
  padding: 0;
  margin: 0 0 1.5rem;
}
.steps li {
  margin: 0;
}
.step {
  font: inherit;
  font-size: 0.875rem;
  padding: 0.375rem 0.875rem;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: var(--bg);
  color: var(--fg);
  cursor: pointer;
}
.step[aria-current="step"] {
  border-color: var(--fg);
  background: var(--fg);
  color: var(--bg);
  font-weight: 600;
}
.step:disabled {
  border-color: var(--line);
  color: var(--muted);
  cursor: default;
}
.add-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 17rem;
  gap: 2rem;
  align-items: start;
}
.add-layout.solo {
  grid-template-columns: minmax(0, 48rem);
}
@media (max-width: 52rem) {
  .add-layout {
    grid-template-columns: minmax(0, 1fr);
  }
}
.add-recipe h2 {
  margin: 0 0 0.5rem;
  font-size: 1.125rem;
}
.add-recipe h2:focus {
  outline: none;
}
.add-summary {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 0.5rem 1.25rem;
  align-items: start;
  margin: 0 0 1.5rem;
  padding: 0.75rem 1rem;
  border: 1px solid var(--line);
  border-radius: 8px;
}
.add-summary dl {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0.5rem 1.25rem;
  margin: 0;
}
.add-summary dt {
  color: var(--muted);
  font-size: 0.8125rem;
}
.add-summary dd {
  margin: 0;
}
@media (max-width: 40rem) {
  .add-summary,
  .add-summary dl {
    grid-template-columns: minmax(0, 1fr);
  }
  .add-summary button {
    justify-self: start;
  }
}
.add-recipe .help {
  color: var(--muted);
  font-size: 0.875rem;
}
.line-rows {
  display: flex;
  flex-direction: column;
  gap: 0.625rem;
  list-style: none;
  padding: 0;
  margin: 1rem 0;
}
.line-row {
  margin: 0;
  padding: 0.75rem;
  border: 1px solid var(--line);
  border-radius: 8px;
}
.line-main {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 0.5rem 0.75rem;
  align-items: start;
}
@media (max-width: 40rem) {
  .line-main {
    grid-template-columns: minmax(0, 1fr);
  }
}
.line-input {
  display: flex;
  gap: 0.5rem;
  align-items: center;
}
.line-input input {
  flex: 1;
  min-width: 0;
  font: inherit;
  padding: 0.5rem 0.625rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg);
  color: var(--fg);
}
.line-tag {
  margin: 0;
  padding: 0.5rem 0.625rem;
  border-radius: 6px;
  color: var(--fg);
  font-size: 0.875rem;
}
.tone-ok {
  background: var(--ok-bg);
}
.tone-info {
  background: var(--chip);
}
.tone-warn {
  background: var(--admin-bg);
}
.line-options {
  margin: 0.5rem 0 0;
  padding-left: 1.25rem;
  font-size: 0.875rem;
}
.line-options li {
  margin-bottom: 0.125rem;
}
.line-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  align-items: center;
  margin-top: 0.5rem;
  font-size: 0.875rem;
}

/* The admin pages: cards to each, filters, tables and panels. */
.list-filters {
  margin: 1.25rem 0 0.25rem;
}
.list-filters .kind-filter {
  margin-bottom: 0.75rem;
}
/* An admin page says what it is in a sentence under its heading; how it
   works is folded away here, after its controls, for whoever wants it
   (Ray's round 4 list, B2, 2026-11-14: Suggestions had 470px of it on a
   phone above its first control). */
.how {
  margin: 0 0 1rem;
  color: var(--muted);
  font-size: 0.9375rem;
}
.how > summary {
  width: fit-content;
  cursor: pointer;
  color: var(--fg);
}
.how > p {
  max-width: 44rem;
  margin: 0.5rem 0 0;
}
@media (max-width: 40rem) {
  /* 44px to tap: its line and this above and below it, which came to
     43.25px until the height was said as well (2026-11-15, when the check
     first measured it). */
  .how > summary {
    box-sizing: border-box;
    min-height: 2.75rem;
    padding: 0.625rem 0;
  }
  .how {
    margin-bottom: 0.5rem;
  }
  .how > p {
    margin: 0 0 0.5rem;
  }
}
/* Cards that are links: the account page's. */
.link-cards {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(15rem, 1fr));
  gap: 1rem;
  margin: 1.5rem 0 0;
  padding: 0;
  list-style: none;
}
.link-cards li {
  margin: 0;
}
.link-cards a {
  display: block;
  height: 100%;
  padding: 1rem 1.25rem;
  border: 1px solid var(--line);
  border-radius: 8px;
  box-sizing: border-box;
  color: var(--fg);
  text-decoration: none;
}
.link-cards a:hover {
  border-color: var(--border);
  background: var(--surface);
}
.link-cards h2 {
  margin: 0 0 0.25rem;
  color: var(--link);
  font-size: 1.0625rem;
  text-decoration: underline;
}
.link-cards p {
  margin: 0;
  color: var(--muted);
  font-size: 0.9375rem;
}
.link-cards .count {
  margin-bottom: 0.375rem;
  color: var(--fg);
  font-weight: 600;
}
/* Admin's tools: a row each, the whole row a link, with what's waiting
   there at its right; and what it's for under that, where something is.
   A grid of them on a wide screen. */
.admin-rows {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 18rem), 1fr));
  gap: 0.75rem;
  margin: 1.5rem 0 0;
  padding: 0;
  list-style: none;
}
.admin-rows li {
  margin: 0;
}
.admin-rows a {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 0.125rem 1rem;
  box-sizing: border-box;
  height: 100%;
  min-height: 3.5rem;
  padding: 0.625rem 1rem;
  border: 1px solid var(--line);
  border-radius: 8px;
  color: var(--fg);
  text-decoration: none;
}
.admin-rows a:hover {
  border-color: var(--border);
  background: var(--surface);
}
.admin-rows .tool-name {
  color: var(--link);
  font-weight: 600;
  text-decoration: underline;
}
.admin-rows .tool-count {
  font-weight: 600;
  white-space: nowrap;
}
.admin-rows .tool-about {
  grid-column: 1 / -1;
  color: var(--muted);
  font-size: 0.875rem;
}
@media (max-width: 40rem) {
  .admin-rows {
    gap: 0.5rem;
    margin-top: 1rem;
  }
  /* One line of it, as the row is one tool: the page it leads to says the
     rest. */
  .admin-rows .tool-about {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
}
.section-title {
  margin: 2.5rem 0 1rem;
  font-size: 1.25rem;
}
/* A column is 20rem or the whole row, whichever is less: at 320px a page
   has less than 20rem across, and Admin and Buy-link clicks were 24px too
   wide there. */
.tool-panels {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 20rem), 1fr));
  gap: 1rem;
}
.tool-panel {
  padding: 1rem 1.25rem 1.25rem;
  border: 1px solid var(--line);
  border-radius: 8px;
}
@media (max-width: 40rem) {
  .section-title {
    margin-top: 1.5rem;
  }
  .tool-panel {
    padding: 0.75rem 1rem;
  }
}
.tool-panel h2,
.tool-panel h3 {
  margin: 0 0 0.375rem;
  font-size: 1rem;
}
.account-panels {
  margin-top: 2rem;
}
/* Requests for books: the ask form, then the list with votes on the left. */
.request-ask {
  margin-bottom: 1.5rem;
}
.request-controls {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem 1rem;
  align-items: flex-start;
  justify-content: space-between;
}
.request-sort {
  display: flex;
  gap: 0.5rem;
  align-items: center;
}
.request-sort select {
  font: inherit;
  padding: 0.25rem 0.5rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg);
  color: var(--fg);
}
.request-list {
  list-style: none;
  padding: 0;
  margin: 0;
}
.request-list > li {
  display: grid;
  grid-template-columns: 3.5rem minmax(0, 1fr) auto;
  gap: 0.75rem 1rem;
  align-items: start;
  padding: 1rem 0;
  border-top: 1px solid var(--line);
}
.request-votes {
  display: flex;
  flex-direction: column;
  align-items: center;
  font-size: 0.8125rem;
  color: var(--muted);
}
.request-votes strong {
  font-size: 1.375rem;
  color: var(--fg);
}
.request-title {
  font-size: 1.125rem;
  margin: 0;
}
.request-body p {
  margin: 0.25rem 0 0;
}
.request-note {
  font-style: italic;
}
.request-state {
  font-size: 0.875rem;
}
.request-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  justify-content: flex-end;
}
@media (max-width: 40rem) {
  .request-list > li {
    grid-template-columns: 3rem minmax(0, 1fr);
  }
  .request-actions {
    grid-column: 2;
    justify-content: flex-start;
  }
}
.trust-actions button {
  margin-left: 0.5rem;
}
.people-table select {
  font: inherit;
  padding: 0.25rem 0.5rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg);
  color: var(--fg);
}
.larder-lists {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 22rem), 1fr));
  gap: 1rem;
}
/* The buttons go under the list's name when both don't fit, and don't
   squeeze it: beside three buttons on a phone "Pantry" was broken in two. */
.larder-list-head {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: baseline;
  gap: 0.5rem;
}
.larder-list-head > span {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 0.375rem;
}
.larder-items {
  list-style: none;
  padding: 0;
  margin: 0.5rem 0 0;
}
.larder-items > li {
  padding: 0.5rem 0;
  border-top: 1px solid var(--line);
}
.larder-items > li.state-out .larder-item-name strong {
  text-decoration: line-through;
  color: var(--muted);
}
/* Equipment someone wants (MyEquipmentPage.vue): on the list, not had. Not
   struck through, which says gone; its Want button says which it is. */
.larder-items > li.state-want .larder-item-name strong {
  color: var(--muted);
}
.larder-item-name button {
  margin-left: 0.25rem;
}
.larder-item-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.25rem 0.75rem;
  align-items: center;
  margin-top: 0.25rem;
}
.larder-item-actions .kind-filter {
  margin: 0;
}
.larder-move select {
  font: inherit;
  padding: 0.125rem 0.375rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg);
  color: var(--fg);
}
/* A cover drawn for a source, shown where it has no picture and until its
   picture arrives: its title and byline on a colour picked from its title,
   the same in both themes, like a printed cover. */
.cover-blank.cover-blank {
  display: block;
  container-type: inline-size;
  overflow: hidden;
  color: #faf6ec;
  background: var(--cover, #2e4a3b);
  border: 0;
  text-align: left;
}
.cover-blank .cover-face {
  display: flex;
  flex-direction: column;
  gap: 6cqi;
  height: 100%;
  box-sizing: border-box;
  padding: 10cqi 9cqi 9cqi 13cqi;
  box-shadow: inset 4cqi 0 0 rgb(0 0 0 / 0.22);
}
.cover-blank .cover-kind {
  font-size: 7cqi;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  opacity: 0.85;
}
.cover-blank .cover-title {
  margin-top: auto;
  color: #e8b866;
  font-weight: 700;
  font-size: 12cqi;
  line-height: 1.1;
  display: -webkit-box;
  -webkit-line-clamp: 5;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.cover-blank .cover-byline {
  font-size: 7.5cqi;
  line-height: 1.25;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
/* A link to a shop that sells the book: one style, on a recipe's page and
   a book's (Ray's round 5 list, item 7, 2026-11-15). It is the outline the
   recipe's page had (his cleanup pass, section 2, 2026-11-11). A book's
   page had dark bars, filled like its "I have this book", which is the
   one thing there meant to be pressed first. */
.buy-button {
  display: inline-flex;
  align-items: center;
  min-height: 2.75rem;
  padding: 0 0.875rem;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--surface);
  color: var(--fg);
  font-size: var(--text-sm);
  font-weight: 600;
  text-decoration: none;
}
.buy-button:hover {
  border-color: var(--fg);
}
/* The buy box on a book's page: a small heading for each format, and its
   shops under it, each only the shop's name. As many to a row as the box
   has room for at 8.5rem each. Measured: one beside the cover, where the
   box is 16rem (900px and up); two on a phone of 360px or 384px, and one
   at 320px, where "Barnes & Noble" would not fit in half; four at 700px
   and five at 820px, where the box is the page's width and one to a row
   made each button 723px wide. By the box's width and not the screen's,
   so there is no breakpoint to keep in step with where the box moves. */
.source-buy .buy-format {
  margin: 0.375rem 0 0;
  color: var(--muted);
  font-size: var(--text-xs);
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}
.source-buy .buy-shops {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(8.5rem, 1fr));
  gap: 0.5rem;
}
.source-buy .buy-button {
  justify-content: center;
  text-align: center;
}
.review-new {
  margin-top: 0.5rem;
}
.review-new p {
  margin: 0 0 0.25rem;
  color: var(--muted);
}
.review-new ul {
  margin: 0;
  padding-left: 1.25rem;
}
.review-new li > button {
  margin-left: 0.5rem;
}
.report-problem {
  margin-top: 1.5rem;
}
.report-form {
  margin-top: 0.5rem;
}
.report-form .check {
  display: block;
  font-weight: normal;
}
.report-reason {
  margin: 0.25rem 0 0;
}
.larder-picker {
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 0.5rem 0.875rem 0.25rem;
  margin: 0 0 1rem;
}
.larder-picker legend {
  font-weight: 600;
  padding: 0 0.25rem;
}
.larder-picker-lists {
  display: flex;
  flex-wrap: wrap;
  gap: 0.25rem 1rem;
}
.larder-picker-lists .muted {
  font-size: 0.875rem;
}
.larder-picker-label {
  display: block;
  font-weight: 600;
  margin: 0.75rem 0 0.25rem;
}
.larder-ticked {
  position: sticky;
  top: 0;
  z-index: 1;
  background: var(--bg);
  padding: 0.5rem 0;
}
.larder-ticked a.secondary {
  margin: 0 0.5rem;
}
.larder-search-list {
  margin: 0 0 0.5rem;
  font-size: 0.9375rem;
}
.larder-tick {
  margin-right: 0.375rem;
}
.larder-shared {
  margin: 0 0 0.5rem;
  font-size: 0.875rem;
}
.larder-share {
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 0.5rem 0.75rem;
  margin: 0 0 0.75rem;
}
.larder-share legend {
  font-weight: 600;
  padding: 0 0.25rem;
}
.larder-share .check {
  display: block;
}
.larder-state {
  margin: 0.25rem 0 0;
  font-size: 0.875rem;
}
.larder-summary a.secondary {
  margin-left: 0.5rem;
}
.larder-new {
  margin-top: 1.5rem;
  max-width: 32rem;
}
.book-merge .merge-search {
  font: inherit;
  width: 100%;
  max-width: 32rem;
  padding: 0.5rem 0.75rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg);
  color: var(--fg);
}
.attribution {
  margin: 0.5rem 0 1rem;
  padding: 0.5rem 0.875rem;
  border-left: 3px solid var(--accent);
  font-style: italic;
}
.dump-list {
  padding-left: 1.25rem;
}
/* Review: waiting and sent-back notices, the queue, and the agreement. */
.review-notice {
  border: 1px solid var(--admin-line);
  background: var(--admin-bg);
  border-radius: 8px;
  padding: 0.25rem 0.875rem;
  margin: 0.75rem 0;
  font-size: 0.9375rem;
}
.review-notice p {
  margin: 0.5rem 0;
}
.review-reason {
  margin: 0.25rem 0 0;
  font-style: italic;
}
.badge.waiting {
  background: var(--admin-bg);
  color: var(--fg);
}
.review-group {
  border-top: 1px solid var(--line);
  padding: 1rem 0;
}
.review-head {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem 1rem;
  justify-content: space-between;
  align-items: flex-start;
}
.review-head h2 {
  font-size: 1.125rem;
  margin: 0;
}
.review-head p {
  margin: 0.25rem 0 0;
}
.review-items {
  list-style: none;
  padding: 0;
  margin: 0.5rem 0 0;
}
.review-items > li {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem 1rem;
  justify-content: space-between;
  align-items: center;
  padding: 0.5rem 0;
  border-top: 1px solid var(--line);
}
.review-recipes {
  margin: 0.25rem 0 0;
  padding-left: 1.25rem;
}
.review-proposals {
  margin-bottom: 1.5rem;
}
.review-head h3 {
  font-size: 1.0625rem;
  margin: 0;
}
.proposal-diff th[scope="row"] {
  width: 7rem;
  text-align: left;
}
.agreement-points {
  padding-left: 1.25rem;
}
.agreement-points li {
  margin: 0.5rem 0;
}
.add-note {
  margin: 0 0 0.5rem;
}
/* Edit history: on each record's page, folded away, and Recent changes. */
.history-panel {
  margin-top: 2rem;
  border-top: 1px solid var(--line);
  padding-top: 1rem;
}
.history-panel summary {
  cursor: pointer;
  font-weight: 600;
}
.change-list {
  list-style: none;
  padding: 0;
  margin: 0.75rem 0 0;
}
.change-list > li {
  padding: 0.75rem 0;
  border-bottom: 1px solid var(--line);
}
.change-head {
  margin: 0 0 0.25rem;
}
.change-undo {
  margin-left: 0.75rem;
}
.change-entries,
.change-fields {
  margin: 0;
  padding-left: 1.25rem;
  font-size: 0.9375rem;
}
.change-fields {
  color: var(--muted);
}
.change-action {
  font-weight: 600;
}
.change-action.removed {
  color: var(--error);
}
/* Admin monitoring: API usage and buy-link clicks. */
.usage-table .numeric,
.people-table .numeric,
.clicks-panels .numeric {
  text-align: right;
}
/* An ISBN is one thing: its column was 58px, and it broke in four. And
   what's counted, a book's title or a page's address, may wrap: kept on
   one line, as a table's first column is, a title of a hundred letters
   made the page 66px wider than a 900px screen. */
.tally td.isbn {
  white-space: nowrap;
}
.tally td:first-child {
  white-space: normal;
}
.usage-table td.warn {
  color: var(--error);
  font-weight: 700;
}
.clicks-panels {
  margin-top: 1rem;
}
.clicks-panels .tool-panel h2 {
  margin-bottom: 0.75rem;
}
.day-bars {
  margin: 0;
  padding: 0;
  list-style: none;
  font-size: 0.875rem;
}
.day-bars li {
  display: grid;
  grid-template-columns: 4.5rem minmax(0, 1fr) 3rem;
  align-items: center;
  gap: 0.5rem;
  padding: 0.125rem 0;
}
.day-bar {
  height: 0.75rem;
  min-width: 2px;
  border-radius: 3px;
  background: var(--accent);
}
.day-count {
  text-align: right;
}
@media (max-width: 56rem) {
  .usage-table .numeric,
  .people-table .numeric,
  .clicks-panels .numeric {
    text-align: left;
  }
}
.api-keys {
  margin-top: 1rem;
}
.key-list {
  margin: 0 0 1rem;
  padding: 0;
  list-style: none;
}
.key-list li {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 0.5rem 1rem;
  padding: 0.5rem 0;
  border-top: 1px solid var(--line);
}
.key-list .muted {
  font-size: 0.875rem;
}
.key-form input {
  font: inherit;
  flex: 1 1 14rem;
  padding: 0.375rem 0.625rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg);
  color: var(--fg);
}
/* Tags: chips under a title, each a search; and choosing them. */
.tag-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 0.375rem;
  margin: 0.5rem 0;
  padding: 0;
  list-style: none;
}
.tag-chips li {
  margin: 0;
}
.tag-chips a {
  display: inline-block;
  padding: 0.125rem 0.625rem;
  border-radius: 999px;
  background: var(--chip);
  color: var(--fg);
  font-size: 0.875rem;
  text-decoration: none;
}
.tag-chips a:hover {
  text-decoration: underline;
}
.tag-chip {
  display: inline-block;
  padding: 0.125rem 0.625rem;
  border-radius: 999px;
  background: var(--chip);
  color: var(--fg);
  font-size: 0.875rem;
}
.tag-editor {
  margin: 0.25rem 0 0.75rem;
}
.tag-editor[open] {
  max-width: 48rem;
}
.tag-kind {
  margin: 0 0 0.75rem;
  padding: 0;
  border: 0;
}
.tag-kind legend {
  margin-bottom: 0.375rem;
  font-weight: 600;
}
.tag-kind .kind-filter {
  margin: 0;
}
.tag-editor .help {
  color: var(--muted);
  font-size: 0.875rem;
}
.tag-new {
  margin-top: 1rem;
  padding-top: 0.75rem;
  border-top: 1px solid var(--line);
}
.tag-new label {
  font-weight: 600;
}
.tag-new select,
.tag-new input,
.cuisine-suggest input,
.suggested-cuisine input {
  font: inherit;
  padding: 0.25rem 0.5rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg);
  color: var(--fg);
}
/* A cuisine typed for a book, and its name in Review (Ray, 2026-12-06). */
.cuisine-suggest label {
  display: block;
  font-weight: 600;
}
.cuisine-suggest input {
  flex: 1 1 10rem;
  min-width: 0;
}
/* Groups: the list, a group's page and an invite. */
.group-form {
  max-width: 32rem;
}
.group-table .numeric {
  text-align: right;
}
.group-table {
  margin-top: 1.25rem;
}
.group-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 22rem;
  gap: 0 2rem;
  align-items: start;
}
.group-layout > .tool-panel {
  margin-top: 2.5rem;
}
.group-layout > .tool-panel h3 {
  margin-top: 1.25rem;
}
/* One column up to 64rem, not 56 (found by a sweep of every 20px, round 5,
   2e): at 900px the members' table had 468px beside the invite panel, and
   a name's column of it was 84px. */
@media (max-width: 64rem) {
  .group-layout {
    grid-template-columns: minmax(0, 1fr);
  }
}
@media (max-width: 40rem) {
  .group-table .numeric {
    text-align: left;
  }
}
/* A member's name may wrap, and "Remove" may not: beside the invite panel
   the name's column kept its line and the button was left a column one
   letter wide (found by the check at 1024px, round 5, 2e). */
.member-table td:first-child {
  white-space: normal;
}
.member-table button {
  white-space: nowrap;
}
.member-table select {
  font: inherit;
  max-width: 100%;
  padding: 0.25rem 0.5rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg);
  color: var(--fg);
}
.invite-list {
  margin: 0;
  padding: 0;
  list-style: none;
}
.invite-list li {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.25rem 0.75rem;
  padding: 0.375rem 0;
  border-bottom: 1px solid var(--line);
}
.invite-panel {
  max-width: 36rem;
  margin-top: 1rem;
}
.invite-panel p {
  margin: 0 0 0.75rem;
}
.tool-panel > p.muted {
  margin: 0 0 1rem;
  font-size: 0.9375rem;
}
.import-form {
  max-width: 36rem;
  margin-top: 1.5rem;
}
.row-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem 0.75rem;
  align-items: center;
  margin-top: 0.5rem;
}
.flag-table .flag-actions {
  min-width: 12rem;
}
/* What a person's row says in one line on a phone; the table's columns say
   it on a wide screen. */
.people-table .person-line {
  display: none;
}
/* The book under the recipe on a wide screen; on a phone, in the line that
   says why (FlagRow.vue). */
.flag-table .flag-in {
  display: none;
}
.flag-table .flag-actions > button + button {
  margin-left: 0.5rem;
}
.flag-table .dismiss {
  display: flex;
  flex-direction: column;
  gap: 0.375rem;
}
.flag-table .error,
.import-table .error {
  margin: 0.25rem 0 0;
  color: var(--error);
}
.import-table .numeric {
  text-align: right;
}
@media (max-width: 40rem) {
  .import-table .numeric {
    text-align: left;
  }
}
@media (max-width: 60rem) {
  /* A flag: the recipe and its two buttons, then why and where on one
     line, then the detail. Up to 60rem, not only on a phone: "Why it's
     flagged" and "Deal with it" didn't fit beside a recipe's title, and
     the page was 141px wider than an 820px screen (round 5, 2b). */
  .flag-table tr {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    column-gap: 0.75rem;
    align-items: start;
  }
  .flag-table td.flag-why {
    grid-column: 1 / -1;
  }
  .flag-table td.flag-actions {
    grid-area: 1 / 2;
    min-width: 0;
    white-space: nowrap;
  }
  .flag-table .flag-book {
    display: none;
  }
  .flag-table .flag-in {
    display: inline;
  }
  .flag-table .flag-reason {
    overflow: hidden;
    color: var(--muted);
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  /* More than two buttons' worth: under the rest, at full width. */
  .flag-table tr.flag-wide td.flag-actions {
    grid-area: auto;
    grid-column: 1 / -1;
    padding-top: 0.5rem;
    white-space: normal;
  }
}
@media (max-width: 56rem) {
  /* A person: their name and role, then one line of the rest. Up to 56rem:
     at 700px the column of what's trusted was 71px, ten lines deep (found
     by the check at those widths, round 5, 2e). */
  .people-table tr {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    column-gap: 0.75rem;
    align-items: center;
  }
  .people-table td.person-trust {
    grid-column: 1 / -1;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 0 0.5rem;
  }
  .people-table td.person-more,
  .people-table .person-trusted {
    display: none;
  }
  .people-table .person-line {
    display: inline;
    font-size: 0.875rem;
  }
  .people-table select {
    min-height: 2.75rem;
  }
  /* A record with numbers: two to a row, each with its label at the left
     and the number at the right (Ray's round 4 list, B8, 2026-11-14). Up
     to 56rem since round 5 (2c): Buy-link clicks was wider than an 860px
     screen, its ISBNs in a column 58px wide. */
  .recipe-table.pairs tr {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    column-gap: 1.5rem;
  }
  .recipe-table.pairs td {
    grid-column: 1 / -1;
  }
  .recipe-table.pairs td.numeric {
    grid-column: auto;
    display: flex;
    justify-content: space-between;
    gap: 0.5rem;
  }
  /* And one with a single number: beside its name. */
  .recipe-table.tally tr {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    column-gap: 0.75rem;
  }
  .recipe-table.tally td {
    grid-column: 1 / -1;
  }
  .recipe-table.tally td:first-child {
    grid-column: 1;
  }
  .recipe-table.tally td.numeric {
    grid-area: 1 / 2;
  }
}
.change-more {
  min-height: 2.75rem;
  font-size: 0.9375rem;
}
.suggestion-cards {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 22rem), 1fr));
  gap: 1rem;
  margin: 0.5rem 0 0;
  padding: 0;
  list-style: none;
}
.suggestion {
  margin: 0;
  padding: 1rem 1.25rem;
  border: 1px solid var(--line);
  border-radius: 8px;
}
.suggestion h2 {
  margin: 0 0 0.375rem;
  font-size: 1rem;
}
.suggestion p {
  margin: 0.25rem 0;
}
.line-add {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem 0.75rem;
  align-items: center;
  margin: 0 0 1.5rem;
}
.review-heading {
  margin: 0 0 0.5rem;
  font-size: 1rem;
}
.review-lines {
  margin: 0 0 1rem;
  padding-left: 1.5rem;
}
.review-lines li {
  margin-bottom: 0.125rem;
}
.add-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem;
  align-items: center;
  margin-top: 1.5rem;
  padding: 1rem;
  border-radius: 8px;
  background: var(--surface);
}
.add-actions .help,
.add-actions .error {
  flex-basis: 100%;
  margin: 0;
}
.add-actions .error {
  color: var(--error);
}
/* Entering a whole book: a row per recipe (Ray's wireframe). */
.bulk-head {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-end;
  gap: 1rem;
}
.bulk-edition {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
  font-size: 0.875rem;
  max-width: 100%;
}
.bulk-edition select,
.bulk-row input,
.bulk-row textarea {
  font: inherit;
  padding: 0.375rem 0.5rem;
  border: 1px solid var(--border);
  border-radius: 6px;
  background: var(--bg);
  color: var(--fg);
  min-width: 0;
  max-width: 100%;
  box-sizing: border-box;
}
.bulk-progress {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem 2rem;
  margin: 1.25rem 0 1rem;
  padding: 0.75rem 1rem;
  border-radius: 8px;
  background: var(--surface);
  font-size: 0.9375rem;
}
.bulk-entry .help {
  color: var(--muted);
  font-size: 0.875rem;
}
.bulk-filter {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
}
.bulk-grid {
  border: 1px solid var(--line);
  border-radius: 8px;
}
.bulk-title {
  display: flex;
  flex-direction: column;
  gap: 0.375rem;
}
.bulk-row input.bulk-chapter {
  font-size: 0.875rem;
  padding: 0.25rem 0.5rem;
}
.bulk-row {
  display: grid;
  grid-template-columns: 6rem minmax(0, 1fr) minmax(0, 2fr) 10rem;
  gap: 0.5rem 0.75rem;
  align-items: start;
  padding: 0.75rem;
  border-top: 1px solid var(--line);
}
.bulk-row:first-child {
  border-top: none;
}
.bulk-row.has-checks {
  background: var(--admin-bg);
}
.bulk-row.fresh:last-child {
  background: var(--chip);
}
.bulk-labels {
  padding-top: 0.5rem;
  padding-bottom: 0.5rem;
  background: var(--surface);
  color: var(--muted);
  font-size: 0.8125rem;
  font-weight: 600;
}
.bulk-lines textarea {
  /* A block, so two of them stack with the gap the stylesheet gives and
     not a line's leftover under each. */
  display: block;
  width: 100%;
  resize: vertical;
  /* As tall as what's typed, where the browser sizes a field to its
     content; elsewhere it stays the height its rows give and scrolls, as
     both did. Measured at 384px (2026-11-16): the biscuits' three needs
     wanted 62px of a 39px box, and all but the first were out of sight.
     Never shorter than its rows: two lines of ingredients. */
  field-sizing: content;
  min-height: calc(2lh + 0.75rem + 2px);
}
/* The row's equipment, under its ingredients, and the same kind of box:
   the smaller of the two, as the chapter is under the title. */
.bulk-row textarea.bulk-equipment {
  margin-top: 0.375rem;
  font-size: 0.875rem;
  padding: 0.25rem 0.5rem;
  /* One line until there's more. */
  min-height: calc(1lh + 0.5rem + 2px);
}
/* Full size where it's typed with a thumb, as the chapter is there. */
@media (max-width: 48rem) {
  .bulk-row textarea.bulk-equipment {
    font-size: inherit;
    padding: 0.375rem 0.5rem;
    min-height: calc(1lh + 0.75rem + 2px);
  }
}
.bulk-summary {
  margin: 0.25rem 0 0;
  color: var(--muted);
  font-size: 0.8125rem;
}
.bulk-row.has-checks .bulk-summary,
.bulk-row.fresh:last-child .bulk-summary {
  color: var(--fg);
}
.bulk-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 0.375rem;
  list-style: none;
  padding: 0;
  margin: 0.375rem 0 0;
}
.bulk-chips li {
  margin: 0;
  padding: 0.125rem 0.5rem;
  border: 1px solid var(--line);
  border-radius: 6px;
  color: var(--fg);
  font-size: 0.8125rem;
}
.bulk-chips button.link {
  margin-left: 0.25rem;
  color: var(--fg);
  font-weight: 600;
}
.bulk-status {
  margin: 0.375rem 0 0;
  font-size: 0.875rem;
}
.bulk-status.error {
  color: var(--error);
}
.bulk-row.has-checks .bulk-status.error {
  color: var(--fg);
}
.bulk-empty {
  margin: 0;
  padding: 1rem;
}
@media (max-width: 40rem) {
  /* How the book is going, in a line. */
  .bulk-progress {
    gap: 0 0.5rem;
    margin: 0.75rem 0 0.5rem;
    padding: 0.5rem 0.75rem;
  }
  .bulk-progress span:not(:last-child)::after {
    content: " ·";
  }
  /* The page and the chapter on one line, then the title with the whole
     width to itself (Ray's round 4 list, B11). The title is still the box
     after the page for a keyboard. */
  .bulk-title {
    display: contents;
  }
  .bulk-row .bulk-title input:not(.bulk-chapter) {
    grid-column: 1 / -1;
    grid-row: 2;
  }
  .bulk-row input.bulk-chapter {
    grid-area: 1 / 2;
    align-self: stretch;
    font-size: inherit;
    padding: 0.375rem 0.5rem;
  }
}
@media (max-width: 48rem) {
  .bulk-row {
    grid-template-columns: 5rem minmax(0, 1fr);
  }
  .bulk-lines,
  .bulk-status {
    grid-column: 1 / -1;
  }
  .bulk-labels {
    display: none;
  }
  .bulk-row:nth-child(2) {
    border-top: none;
  }
}.aside-card {
  padding: 1rem;
  border: 1px solid var(--line);
  border-radius: 8px;
}
.aside-card h2 {
  margin: 0 0 0.375rem;
  font-size: 1rem;
}
.aside-card p {
  color: var(--muted);
  font-size: 0.875rem;
}
.credit-row {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  align-items: center;
  margin-top: 0.5rem;
}
.credit-row input {
  flex: 1 1 10rem;
  min-width: 0;
}
.credit-row select,
.recipe-form select {
  font: inherit;
  padding: 0.375rem 0.5rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg);
  color: var(--fg);
}
.recipe-form fieldset > button {
  margin-top: 0.5rem;
}
.edition-edit {
  display: flex;
  flex-direction: column;
  gap: 0.375rem;
}
.edition-row {
  display: flex;
  gap: 0.75rem;
  align-items: center;
  justify-content: space-between;
  margin-top: 0.5rem;
}
.edition-row .check,
.edition-row .only-edition {
  flex: 1;
  min-width: 0;
}
.recipe-list li > button {
  margin-left: 0.75rem;
}
.member-list {
  list-style: none;
  padding: 0;
}
.member-list li {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem 0.75rem;
  align-items: center;
  margin-bottom: 0.5rem;
}
.member-list li > span:first-child {
  flex: 1 1 10rem;
}
.member-list select {
  font: inherit;
  padding: 0.25rem 0.5rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg);
  color: var(--fg);
}
.episode-numbers {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem 0.75rem;
  align-items: center;
  margin-top: 0.75rem;
}
.episode-numbers > span {
  display: flex;
  gap: 0.5rem;
  align-items: center;
}
.episode-numbers label {
  font-weight: 600;
}
.recipe-form .page-input {
  width: 6rem;
  flex: none;
}
.recipe-form .page-input:disabled {
  opacity: 0.5;
}
progress {
  width: 100%;
  accent-color: var(--accent);
}
.flag-list {
  list-style: none;
  padding: 0;
}
.flag {
  padding: 0.75rem 0;
  border-bottom: 1px solid var(--border);
}
.flag p {
  margin: 0.25rem 0;
}
/* A suggested merge: which name to keep, one choice a line. */
.keep-name {
  border: 0;
  padding: 0;
  margin: 0.25rem 0;
}
.keep-name legend {
  padding: 0;
  font-size: 0.9em;
  color: var(--muted);
}
.keep-name label {
  display: block;
  padding: 0.2rem 0;
}
/* How sure the model says it is, as a small tag in the byline. */
.certainty {
  padding: 0.0625rem 0.375rem;
  border-radius: 4px;
  color: var(--fg);
}
.dismiss input {
  font: inherit;
  padding: 0.25rem 0.5rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg);
  color: var(--fg);
}
.dismiss {
  display: flex;
  flex-direction: column;
  gap: 0.375rem;
  max-width: 24rem;
}
.recipe-flags .admin-actions,
.flag .admin-actions {
  margin-top: 0.25rem;
}
.run-list > li {
  margin-bottom: 1.5rem;
}
.admin-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem 1rem;
  margin-top: 2rem;
}
.admin-actions a,
button.link {
  color: var(--fg);
  text-decoration: underline;
  background: none;
  border: none;
  padding: 0;
  font: inherit;
  cursor: pointer;
}
.aliases {
  color: var(--muted);
}
.fix-ingredient {
  margin-top: 2.5rem;
  border-top: 1px solid var(--border);
}
.fix-ingredient .error {
  color: var(--error);
}
.recipe-list .match {
  display: block;
  color: var(--muted);
  font-size: 0.875rem;
}
.author-links {
  list-style: none;
  padding: 0;
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem 1rem;
}
.merge-here {
  margin-left: 0.5rem;
}
.author-merge {
  margin-top: 1.5rem;
}
.author-link-form {
  margin-top: 1.5rem;
}
.swap-list {
  padding-left: 1.25rem;
}
.swap-list li {
  margin-bottom: 0.5rem;
}
.swap-note {
  display: block;
  color: var(--muted);
  font-size: 0.875rem;
}
.swap-form {
  margin-top: 1rem;
}
.swap-form fieldset {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 0.375rem;
}
.swap-form fieldset > label:not(.check) {
  font-weight: 600;
  margin-top: 0.5rem;
}
.swap-form fieldset > .isbn-form {
  align-self: stretch;
  margin-bottom: 0;
}
.swap-form .check {
  font-weight: normal;
}
.swap-form select {
  max-width: 100%;
}
.chosen {
  display: flex;
  flex-wrap: wrap;
  /* Rows 44px apart, as for .chip-input: no × lies over the next row's. */
  gap: 0.625rem 0.5rem;
  list-style: none;
  padding: 0;
  margin: 0 0 1.5rem;
}
.chosen li {
  display: inline-flex;
  align-items: center;
  margin: 0;
  /* Nothing on the right: its × has its own room (button.remove). */
  padding: 0.25rem 0 0.25rem 0.75rem;
  border: 1px solid var(--border);
  border-radius: 999px;
}
.chosen button:not(.remove) {
  margin-left: 0.25rem;
  padding: 0 0.25rem;
}
</style>
