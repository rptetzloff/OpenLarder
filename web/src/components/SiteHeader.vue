<script setup lang="ts">
import SignInLink from "./SignInLink.vue";
import { computed, ref } from "vue";
import type { Me } from "../me";
import HeaderMenu from "./HeaderMenu.vue";
import { INSTALL_STEPS, canInstall, install, installByHand } from "../install";

// The site's header (Ray's cleanup pass, section 3, 2026-11-11): the logo
// and its sections; signed in, two menus, "My kitchen" and the account.
// Equipment is the fifth section (Ray, 2026-11-15: not the footer, where
// his spec had put it to spare the row).
// On a phone, the logo, Search and one Menu with everything in it; and on
// anything up to 62rem, where the row of sections and menus doesn't fit
// (Ray's round 5 list, 2d, 2026-11-15: signed in with a name of nine
// letters it was 39px too wide at 700px, and it can't wrap). It was 56rem
// with four sections. With five, and a name of twelve letters or more,
// which is all the button shows, the row fits whole from 972px: at 961px
// nothing ran over, but "My kitchen" was squeezed from 122px to 111px.
// 62rem (992px) leaves 20px to spare; 61rem would leave 4px.
// Requests is in the footer: it doesn't need to be prominent.
// "Install the app" is in the footer and, where there's a Menu, at the end
// of it too, whenever the footer has it (install.ts): the footer is a
// scroll to the bottom away.
const props = defineProps<{
  // undefined while asking, null when signed out.
  user: Me | null | undefined;
  // The page's path, to mark where you are.
  path: string;
}>();

const SECTIONS = [
  { href: "/search", label: "Search" },
  { href: "/sources", label: "Sources" },
  { href: "/ingredients", label: "Ingredients" },
  { href: "/equipment", label: "Equipment" },
  { href: "/authors", label: "Authors" },
];
// Your own equipment: under My kitchen, though its address is under the
// catalog's Equipment, which isn't where you are when you're on it.
const MY_EQUIPMENT = "/equipment/mine";
const KITCHEN = [
  { href: "/larder", label: "Larder" },
  // Ray's equipment spec, 2026-11-15: "Equipment", after Larder.
  { href: MY_EQUIPMENT, label: "Equipment" },
  { href: "/shelf", label: "Shelf" },
  { href: "/saved", label: "Saved" },
  { href: "/groups", label: "Groups" },
];
const account = computed(() => [
  { href: "/account", label: "Account" },
  ...(props.user?.may_edit ? [{ href: "/admin", label: "Admin" }] : []),
]);
const here = (href: string) =>
  (
    props.path === MY_EQUIPMENT
      ? href === MY_EQUIPMENT
      : props.path === href || props.path.startsWith(`${href}/`)
  )
    ? "page"
    : undefined;
const name = computed(() => props.user?.display_name ?? "Account");
// The account menu's button shows about twelve letters of a name; a longer
// one is said in full inside the menu.
const cut = computed(() => name.value.length > 12);
// On an iPhone or iPad, how to install it, shown when asked.
const installShown = ref(false);
</script>

<template>
  <header class="site-header">
    <div class="bar">
      <a href="/" class="brand">
        <!-- The logo with its ivory disc, the one for a dark ground: the
             header is on the band's green in either theme. -->
        <img src="/logo-dark.svg" alt="OpenLarder" width="150" height="44" />
      </a>

      <!-- Where there's room for the row: the sections, then the menus. -->
      <nav class="sections wide-only" aria-label="Main">
        <a v-for="s in SECTIONS" :key="s.href" :href="s.href" :aria-current="here(s.href)">{{
          s.label
        }}</a>
      </nav>
      <div class="menus wide-only">
        <template v-if="user">
          <HeaderMenu id="kitchen-menu" label="My kitchen" outlined>
            <ul>
              <li v-for="k in KITCHEN" :key="k.href">
                <a :href="k.href" :aria-current="here(k.href)">{{ k.label }}</a>
              </li>
            </ul>
          </HeaderMenu>
          <HeaderMenu id="account-menu" :label="name" clipped>
            <h2 v-if="cut" id="wide-account">{{ name }}</h2>
            <ul :aria-labelledby="cut ? 'wide-account' : undefined">
              <li v-for="a in account" :key="a.href">
                <a :href="a.href" :aria-current="here(a.href)">{{ a.label }}</a>
              </li>
              <li>
                <!-- A form, not fetch: signing out ends at the broker, which
                     ends the session there and sends the browser back here. -->
                <form method="post" action="/api/auth/logout">
                  <button type="submit">Sign out</button>
                </form>
              </li>
            </ul>
          </HeaderMenu>
        </template>
        <SignInLink v-else-if="user === null" class="secondary" />
      </div>

      <!-- A phone, and anything too narrow for the row: Search, and one
           menu with the rest. -->
      <div class="menus phone-only">
        <a href="/search" class="search-link" :aria-current="here('/search')">Search</a>
        <HeaderMenu id="phone-menu" label="Menu" outlined full>
          <nav aria-label="Main">
            <ul>
              <li v-for="s in SECTIONS" :key="s.href">
                <a :href="s.href" :aria-current="here(s.href)">{{ s.label }}</a>
              </li>
            </ul>
          </nav>
          <template v-if="user">
            <h2 id="phone-kitchen">My kitchen</h2>
            <ul aria-labelledby="phone-kitchen">
              <li v-for="k in KITCHEN" :key="k.href">
                <a :href="k.href" :aria-current="here(k.href)">{{ k.label }}</a>
              </li>
            </ul>
            <h2 id="phone-account">{{ name }}</h2>
            <ul aria-labelledby="phone-account">
              <li v-for="a in account" :key="a.href">
                <a :href="a.href" :aria-current="here(a.href)">{{ a.label }}</a>
              </li>
              <li>
                <form method="post" action="/api/auth/logout">
                  <button type="submit">Sign out</button>
                </form>
              </li>
            </ul>
          </template>
          <ul v-else-if="user === null">
            <li><SignInLink /></li>
          </ul>
          <ul v-if="installByHand || canInstall" class="install">
            <li>
              <button
                v-if="installByHand"
                type="button"
                aria-controls="menu-install-how"
                :aria-expanded="installShown"
                @click="installShown = !installShown"
              >
                Install the app
              </button>
              <button v-else type="button" @click="install">Install the app</button>
              <p v-if="installByHand" id="menu-install-how" :hidden="!installShown">
                {{ INSTALL_STEPS }}
              </p>
            </li>
          </ul>
        </HeaderMenu>
      </div>
    </div>
  </header>
</template>

<style scoped>
/* On the band's green in both themes (Ray's redesign spec, 2026-12-08),
   which the page's own band continues below it. Its menus' panels keep the
   page's colors: these rules name the header's own links and buttons. */
.site-header {
  background: var(--band);
  color: var(--on-band);
}
.bar > :not(.menus) :focus-visible,
.bar > .brand:focus-visible,
.menus > :focus-visible,
.menus :deep(.menu > button:focus-visible) {
  outline-color: var(--band-accent);
}
.menus :deep(.menu > button) {
  color: var(--on-band);
}
.menus :deep(.menu > button.outlined) {
  border-color: var(--on-band-muted);
}
.menus :deep(.menu > button:hover),
.menus :deep(.menu > button[aria-expanded="true"]) {
  border-color: var(--on-band);
}
.menus > :deep(.secondary) {
  border-color: var(--on-band-muted);
  background: transparent;
  color: var(--on-band);
}
.menus > :deep(.secondary:hover) {
  border-color: var(--on-band);
}
.bar {
  position: relative;
  display: flex;
  align-items: center;
  gap: 0.5rem 1.75rem;
  max-width: var(--page);
  margin: 0 auto;
  padding: 0.75rem 1.5rem;
}
.brand img {
  display: block;
  height: 2.75rem;
  width: auto;
}
.sections {
  display: flex;
  gap: 0 1.25rem;
}
.sections a,
.search-link {
  display: inline-flex;
  align-items: center;
  min-height: 2.75rem;
  color: var(--on-band);
  font-weight: 500;
  text-decoration: none;
}
.sections a:hover,
.search-link:hover {
  text-decoration: underline;
}
.sections a[aria-current="page"],
.search-link[aria-current="page"] {
  font-weight: 700;
}
.menus {
  display: flex;
  align-items: center;
  gap: 0.25rem 0.5rem;
  margin-left: auto;
}
.phone-only {
  display: none;
}
/* Set off from what's above it: it isn't a page of the site. */
.install {
  margin-top: 0.5rem;
  padding-top: 0.5rem;
  border-top: 1px solid var(--line);
}
.install p {
  margin: 0.25rem 0 0;
  padding: 0 0.625rem;
  color: var(--fg);
}
@media (max-width: 62rem) {
  .wide-only {
    display: none;
  }
  .phone-only {
    display: flex;
    gap: 0.25rem 1rem;
  }
}
@media (max-width: 40rem) {
  .bar {
    padding: 0.5rem 1rem;
  }
  .brand img {
    height: 2.25rem;
  }
}
</style>
