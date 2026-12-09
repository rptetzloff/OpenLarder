<script setup lang="ts">
import PageBand from "../components/PageBand.vue";
import ShelfIsbnAdd from "../components/ShelfIsbnAdd.vue";
import SignInLink from "../components/SignInLink.vue";
import { computed, ref, watch } from "vue";
import SourceCover from "../components/SourceCover.vue";
import type { Me } from "../me";
import { type CuisineCount, listSources, shownAuthors, shownTitle } from "../books";
import {
  type Shelf,
  type ShelfBook,
  type ShelfState,
  type Shelves,
  addShelf,
  moveBooks,
  myShelves,
  orderShelves,
  putOnShelf,
  removeShelf,
  renameShelf,
  shareShelf,
  takeOffShelf,
} from "../shelf";

// Your shelves (routers/shelf.py): the books you own, then the shelves
// shared with you. SCOPING.md: "mark books you own, filter search to your
// shelf"; shared with household groups as a larder list is (Ray,
// 2026-11-11); several, named, each shared on its own, and books ordered
// (Ray, 2026-12-06). Under each shelf's books are the ones ordered, then
// the ones wanted, apart, since search and the count are of the books had.
const props = defineProps<{ user: Me | null | undefined }>();
document.title = "Your shelves · OpenLarder";

const shelves = ref<Shelves | null>(null);
const error = ref("");
const busy = ref(false);
const filter = ref("");
const sharing = ref<string | null>(null);
const newShelf = ref("");

function matching(books: ShelfBook[]) {
  const words = filter.value.toLowerCase().split(/\s+/).filter(Boolean);
  return books.filter((b) => {
    // What's shown is found too, ISBNdb's title where it's shown.
    const text = [b.title, b.subtitle, b.isbndb_title, b.isbndb_subtitle, ...b.authors].join(" ").toLowerCase();
    return words.every((w) => text.includes(w));
  });
}
const inState = (s: Shelf, state: ShelfState) => s.books.filter((b) => b.state === state);
const all = computed(() => shelves.value?.shelves ?? []);
const every = computed(() => all.value.flatMap((s) => s.books));
// Nothing on the page: signed out, or no book on any shelf shown.
const empty = computed(() => props.user === null || (!!shelves.value && !every.value.length));
// Each book once, wherever it is: the count beside "Search my shelves" is
// of the books had.
const distinct = (state: ShelfState) =>
  new Set(every.value.filter((b) => b.state === state).map((b) => b.id)).size;
const count = computed(() => distinct("have"));
const orderedCount = computed(() => distinct("ordered"));
const wantCount = computed(() => distinct("want"));

// Your books by decade and by cuisine (*Ray, 2026-12-06*: "both", here and
// as "Your books" on Sources, which each links to): the books you have, on
// your shelves and those shared with you. Asked again whenever the shelves
// are, since a book put on or taken off changes them.
const decades = ref<[number, number][]>([]);
const cuisines = ref<CuisineCount[]>([]);
watch(
  () => [shelves.value, count.value] as const,
  async ([, n]) => {
    if (!n) {
      decades.value = [];
      cuisines.value = [];
      return;
    }
    try {
      const yours = await listSources("", 0, 1, undefined, [], 0, null, null, "have");
      decades.value = Object.entries(yours.decades)
        .map(([d, k]): [number, number] => [Number(d), k])
        .sort((a, b) => b[0] - a[0]);
      cuisines.value = yours.cuisines;
    } catch {
      // Only a summary: the shelves are still there without it.
      decades.value = [];
      cuisines.value = [];
    }
  },
);

const heading = (s: Shelf) => (s.mine ? s.name : `${s.owner_name ?? "Someone"}'s ${s.name}`);

function editionLabel(b: ShelfBook) {
  return [b.edition_year, b.edition_isbn13 && `ISBN ${b.edition_isbn13}`]
    .filter(Boolean)
    .join(" · ");
}

async function act(work: () => Promise<unknown>) {
  busy.value = true;
  error.value = "";
  try {
    await work();
    shelves.value = await myShelves();
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    busy.value = false;
  }
}

function add() {
  const name = newShelf.value.trim();
  if (!name) return;
  act(async () => {
    await addShelf(name);
    newShelf.value = "";
  });
}
function rename(s: Shelf) {
  const name = prompt("The shelf's new name", s.name)?.trim();
  if (name && name !== s.name) act(() => renameShelf(s.id, name));
}
function drop(s: Shelf) {
  const n = s.books.length;
  const what = n ? ` and the ${n === 1 ? "book" : `${n.toLocaleString()} books`} on it` : "";
  if (confirm(`Remove “${s.name}”${what}?`)) act(() => removeShelf(s.id));
}
// Your shelves in your own order (*Ray, 2026-12-08*: "Shelf order"): one up
// or down, the whole order sent, so two never share a place.
function shift(s: Shelf, by: -1 | 1) {
  const ids = mine.value.map((x) => x.id);
  const i = ids.indexOf(s.id);
  const j = i + by;
  if (i < 0 || j < 0 || j >= ids.length) return;
  [ids[i], ids[j]] = [ids[j], ids[i]];
  act(() => orderShelves(ids));
}
function toggleGroup(s: Shelf, groupId: string, on: boolean) {
  const ids = new Set(s.shared_with.map((g) => g.id));
  if (on) ids.add(groupId);
  else ids.delete(groupId);
  act(() => shareShelf(s.id, [...ids]));
}

const remove = (s: Shelf, b: ShelfBook) => act(() => takeOffShelf(s.id, b.id));
// Ordered, arrived, or bought after all: the edition stays as it was said.
const setState = (s: Shelf, b: ShelfBook, state: ShelfState) =>
  act(() => putOnShelf(b.id, b.edition_id, state, s.id));

// Moving books between shelves: checked here, moved together (Ray,
// 2026-12-06: shelves in places, so a shelf made before them can be split).
// Any shelf you may change, yours or one shared with you to change (Ray,
// 2026-12-08; your own only until then).
const mine = computed(() => all.value.filter((s) => s.mine));
const changeable = computed(() => all.value.filter((s) => s.editable));
const moving = ref(false);
// "shelf id:book id", so a book on two shelves is checked on one.
const checked = ref<string[]>([]);
const moveTo = ref<string | null>(null);
const moveSaid = ref("");
watch(
  () => checked.value.length,
  (n) => {
    if (n) moveSaid.value = "";
  },
);
async function move() {
  // Said, not disabled, so the button says why when pressed.
  const to = moveTo.value;
  if (!checked.value.length) {
    moveSaid.value = "Check a book first.";
    return;
  }
  if (!to) {
    moveSaid.value = "Choose the shelf to move them to.";
    return;
  }
  const byShelf = new Map<string, string[]>();
  for (const key of checked.value) {
    const [from, book] = key.split(":");
    if (from !== to) byShelf.set(from, [...(byShelf.get(from) ?? []), book]);
  }
  let moved = 0;
  let already = 0;
  await act(async () => {
    for (const [from, books] of byShelf) {
      const r = await moveBooks(from, books, to);
      moved += r.moved;
      already += r.already;
    }
  });
  if (error.value) return;
  const target = changeable.value.find((s) => s.id === to);
  const name = target ? heading(target) : "the shelf";
  const books = (n: number) => `${n.toLocaleString()} ${n === 1 ? "book" : "books"}`;
  moveSaid.value =
    `${books(moved)} moved to ${name}` +
    (already ? `; ${books(already)} there already, taken off where they were` : "") +
    ".";
  checked.value = [];
}

watch(
  () => props.user,
  (user) => {
    if (user && !shelves.value) act(async () => {});
  },
  { immediate: true },
);
</script>

<template>
  <article class="wide shelf-page">
    <PageBand>
      <h1>Your shelves</h1>
      <p class="muted">
        Only you see your shelves, and the household <a href="/groups">groups</a> you share each
        with.
      </p>
    </PageBand>
    <!-- One sentence under the heading, who can see it, and the rest here,
         closed (Ray's round 5 list, item 8, 2026-11-15: seven lines on a phone, and
         the first book 476px down). Open when there's nothing on
         the page, which is when it's wanted. -->
    <details class="how" :open="empty">
      <summary>How this works</summary>
      <p>
        The cookbooks you own, on as many shelves as you have places for them. Search can keep to
        them, and a recipe's page opens at the page in the edition you have. To add a book, open
        its page and choose “I have this book”, “I've ordered it” or “I want this book”. Put
        your shelves in the order you like with the arrows beside each.
      </p>
    </details>
    <p v-if="user === null" class="status">
      <SignInLink /> to keep your shelves.
    </p>
    <template v-else-if="user">
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <p v-if="!shelves && !error" class="status">Loading…</p>
      <template v-else-if="shelves">
        <p v-if="count || orderedCount || wantCount" class="status shelf-summary">
          <span
            >{{ count.toLocaleString() }} {{ count === 1 ? "book" : "books"
            }}<template v-if="orderedCount">, {{ orderedCount.toLocaleString() }} ordered</template
            ><template v-if="wantCount">, {{ wantCount.toLocaleString() }} wanted</template>.</span
          >
          <a v-if="count" href="/search?own=1" class="secondary">Search my shelves</a>
          <a v-if="count" href="/shelf/map" class="secondary">See them on a map</a>
        </p>
        <div v-if="decades.length || cuisines.length" class="shelf-themes">
          <p v-if="decades.length">
            <span class="shelf-themes-label">Published</span>
            <template v-for="([d, n], i) in decades" :key="d"
              >{{ i ? " · " : " " }}<a :href="`/sources?mine=1&decade=${d}`">{{ d }}s</a
              >{{ " " + `(${n.toLocaleString()})` }}</template
            >
          </p>
          <p v-if="cuisines.length">
            <span class="shelf-themes-label">Cuisine</span>
            <template v-for="(c, i) in cuisines" :key="c.id"
              >{{ i ? " · " : " " }}<a :href="`/sources?mine=1&cuisine=${c.id}`">{{ c.name }}</a
              >{{ " " + `(${c.sources.toLocaleString()})` }}</template
            >
          </p>
        </div>
        <ShelfIsbnAdd
          :publishes-directly="user.may_edit || (user.may_claim && user.trusted)"
          @done="act(async () => {})"
        />
        <form class="inline-form shelf-add" @submit.prevent="add">
          <label for="new-shelf">A new shelf</label>
          <input
            id="new-shelf"
            v-model="newShelf"
            maxlength="100"
            autocomplete="off"
            placeholder="Kitchen, Loft…"
          />
          <button type="submit" class="secondary" :disabled="busy">Add the shelf</button>
        </form>
        <div class="shelf-tools">
          <div v-if="every.length > 8" class="list-find">
            <label for="shelf-filter">Find on the shelves</label>
            <input
              id="shelf-filter"
              v-model="filter"
              type="search"
              autocomplete="off"
              placeholder="Title or author"
            />
          </div>
          <p
            v-if="changeable.length > 1 && changeable.some((s) => s.books.length)"
            class="choose-toggle"
          >
            <button
              type="button"
              class="secondary small"
              :aria-pressed="moving"
              @click="moving = !moving"
            >
              Move books between shelves
            </button>
          </p>
        </div>
        <p v-if="!all.length" class="status">
          Nothing on a shelf yet. Find your books on <a href="/sources">Sources</a>.
        </p>
        <section
          v-for="s in all"
          :key="s.id"
          class="shelf-section"
          :aria-labelledby="`shelf-${s.id}`"
        >
          <div class="larder-list-head">
            <h2 :id="`shelf-${s.id}`">{{ heading(s) }}</h2>
            <span v-if="s.mine">
              <template v-if="mine.length > 1">
                <button
                  type="button"
                  class="secondary small"
                  :disabled="busy || mine[0].id === s.id"
                  @click="shift(s, -1)"
                >
                  <span aria-hidden="true">↑</span
                  ><span class="visually-hidden">Move {{ s.name }} up</span>
                </button>
                <button
                  type="button"
                  class="secondary small"
                  :disabled="busy || mine[mine.length - 1].id === s.id"
                  @click="shift(s, 1)"
                >
                  <span aria-hidden="true">↓</span
                  ><span class="visually-hidden">Move {{ s.name }} down</span>
                </button>
              </template>
              <button type="button" class="secondary small" :disabled="busy" @click="rename(s)">
                Rename<span class="visually-hidden">{{ " " + s.name }}</span>
              </button>
              <button
                v-if="shelves.groups.length"
                type="button"
                class="secondary small"
                :aria-expanded="sharing === s.id"
                @click="sharing = sharing === s.id ? null : s.id"
              >
                Share<span class="visually-hidden">{{ " " + s.name }}</span>
              </button>
              <button type="button" class="secondary small" :disabled="busy" @click="drop(s)">
                Remove<span class="visually-hidden">{{ " " + s.name }}</span>
              </button>
            </span>
          </div>
          <p v-if="!s.mine" class="muted">
            Shared with you through {{ s.shared_with.map((g) => g.name).join(", ")
            }}{{ s.editable ? "" : ": you can see it, not change it" }}.
          </p>
          <p v-else-if="s.shared_with.length && sharing !== s.id" class="muted">
            Shared with {{ s.shared_with.map((g) => g.name).join(", ") }}.
          </p>
          <fieldset v-if="s.mine && sharing === s.id" class="larder-share">
            <legend>Who else sees it</legend>
            <label v-for="g in shelves.groups" :key="g.id" class="check">
              <input
                type="checkbox"
                :checked="s.shared_with.some((x) => x.id === g.id)"
                :disabled="busy"
                @change="toggleGroup(s, g.id, ($event.target as HTMLInputElement).checked)"
              />
              {{ g.name }}
            </label>
            <p class="help">
              Its members see this shelf; editors and admins of the group change what's on it.
            </p>
          </fieldset>
          <p v-if="!s.books.length" class="status">Nothing on it yet.</p>
          <template v-for="part in (['have', 'ordered', 'want'] as const)" :key="part">
            <template v-if="inState(s, part).length">
              <h3 v-if="part !== 'have'" :class="part === 'want' ? 'shelf-wants' : 'shelf-ordered'">
                {{ part === "want" ? "Wanted" : "Ordered" }}
              </h3>
              <ul class="cover-grid">
                <li v-for="b in matching(inState(s, part))" :key="b.id">
                  <label v-if="moving && s.editable" class="check choose-book"
                    ><input v-model="checked" type="checkbox" :value="`${s.id}:${b.id}`" />
                    Check<span class="visually-hidden">: {{ shownTitle(b).title }}</span></label
                  >
                  <a :href="`/sources/${b.id}`" class="cover-card">
                    <SourceCover
                      :src="b.cover_url"
                      :title="shownTitle(b).title"
                      :byline="shownAuthors(b).join(', ')"
                      :kind="b.kind"
                    />
                    <strong>{{ shownTitle(b).title }}</strong>
                    <span v-if="shownAuthors(b).length" class="byline">{{ shownAuthors(b).join(", ") }}</span>
                    <span v-if="b.editions > 1 && editionLabel(b)" class="byline"
                      >{{ s.mine ? "Yours" : "Theirs" }}: {{ editionLabel(b) }}</span
                    >
                    <span class="byline"
                      >{{ b.recipes.toLocaleString() }}
                      {{ b.recipes === 1 ? "recipe" : "recipes" }}</span
                    >
                  </a>
                  <div v-if="s.editable" class="shelf-book-actions">
                    <button
                      v-if="part === 'want'"
                      type="button"
                      class="secondary small"
                      :disabled="busy"
                      @click="setState(s, b, 'ordered')"
                    >
                      {{ s.mine ? "I've ordered it" : "They've ordered it"
                      }}<span class="visually-hidden">: {{ shownTitle(b).title }}</span>
                    </button>
                    <button
                      v-if="part !== 'have'"
                      type="button"
                      class="secondary small"
                      :disabled="busy"
                      @click="setState(s, b, 'have')"
                    >
                      {{
                        part === "ordered" ? "Arrived" : s.mine ? "I have it now" : "They have it now"
                      }}<span class="visually-hidden">: {{ shownTitle(b).title }}</span>
                    </button>
                    <button
                      type="button"
                      class="secondary small"
                      :disabled="busy"
                      @click="remove(s, b)"
                    >
                      Take off<span class="visually-hidden">{{ " " + shownTitle(b).title }}</span>
                    </button>
                  </div>
                </li>
              </ul>
              <p v-if="!matching(inState(s, part)).length" class="status">
                Nothing here matches “{{ filter }}”.
              </p>
            </template>
          </template>
        </section>
        <div
          v-if="moving"
          class="shelf-move-bar"
          role="region"
          aria-label="Books you've checked"
        >
          <p class="ticked-count">
            {{
              checked.length
                ? `${checked.length.toLocaleString()} ${checked.length === 1 ? "book" : "books"} checked`
                : "Check the books to move"
            }}
          </p>
          <span class="pair">
            <label for="move-to">Move to</label>
            <select id="move-to" v-model="moveTo" :disabled="busy">
              <option :value="null" disabled hidden>Choose a shelf</option>
              <option v-for="s in changeable" :key="s.id" :value="s.id">{{ heading(s) }}</option>
            </select>
          </span>
          <button type="button" class="primary" :disabled="busy" @click="move">Move them</button>
          <button
            v-if="checked.length"
            type="button"
            class="secondary"
            :disabled="busy"
            @click="checked = []"
          >
            Uncheck all
          </button>
          <p class="ticked-said" role="status">{{ moveSaid }}</p>
        </div>
      </template>
    </template>
  </article>
</template>

<style scoped>
.shelf-themes p {
  margin: 0 0 0.25rem;
  overflow-wrap: anywhere;
}
.shelf-themes-label {
  font-weight: 600;
}
.shelf-summary {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem 1rem;
}
.shelf-add {
  margin: 1rem 0;
  max-width: 36rem;
}
.shelf-add label {
  font-weight: 600;
}
.shelf-section {
  margin-top: 2rem;
}
.shelf-section h3 {
  margin: 1.5rem 0 0.75rem;
  font-size: 1.125rem;
}
.shelf-book-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.25rem 0.375rem;
  margin-top: 0.25rem;
}
.shelf-move-bar {
  position: sticky;
  bottom: 0;
  z-index: 5;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem 1rem;
  margin-top: 1.5rem;
  padding: 0.75rem 1rem;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 8px 8px 0 0;
}
.shelf-move-bar .ticked-count {
  margin: 0;
  font-weight: 600;
  flex-basis: 100%;
}
.shelf-move-bar .pair {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  min-width: 0;
  max-width: 100%;
}
/* A select is as wide as its longest option, and a shelf's name may be
   long: nothing around it may grow to fit it, and it narrows instead. */
.shelf-move-bar .pair label {
  flex: none;
}
.shelf-move-bar select {
  flex: 1 1 auto;
  min-width: 0;
  max-width: 100%;
}
.shelf-move-bar .ticked-said {
  flex-basis: 100%;
  margin: 0;
}
</style>
