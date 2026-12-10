<script setup lang="ts">
import PageBand from "../components/PageBand.vue";
import ShelfBoard, { type ShelfBook as Spine } from "../components/Shelf.vue";
import ShelfIsbnAdd from "../components/ShelfIsbnAdd.vue";
import SignInLink from "../components/SignInLink.vue";
import { computed, nextTick, ref, watch } from "vue";
import SourceCover from "../components/SourceCover.vue";
import type { Me } from "../me";
import {
  type CuisineCount,
  MAX_SEARCHED_SOURCES,
  listSources,
  shownAuthors,
  shownTitle,
} from "../books";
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
  shelfName,
  takeOffShelf,
} from "../shelf";

// Your shelves (routers/shelf.py): the books you own, then the shelves
// shared with you. SCOPING.md: "mark books you own, filter search to your
// shelf"; shared with household groups as a larder list is (Ray,
// 2026-11-11); several, named, each shared on its own, and books ordered
// (Ray, 2026-12-06).
//
// Each shelf is drawn as one: its books as spines on a board (Ray's
// redesign spec, 2026-12-08, its 3.7). The books that aren't here yet stand
// on two shelves of their own after the rest, "On order" and "Wanted",
// faded, since search and the count are of the books had. What was under
// every book (Arrived, Take off, the box to move it) is under "Edit shelf",
// which shows that shelf's books as the covers they were.
const props = defineProps<{ user: Me | null | undefined }>();
document.title = "Your shelves · OpenLarder";

const shelves = ref<Shelves | null>(null);
const error = ref("");
const busy = ref(false);
const filter = ref("");
const sharing = ref<string | null>(null);
const newShelf = ref("");

function matching<T>(found: T[], book: (x: T) => ShelfBook): T[] {
  const words = filter.value.toLowerCase().split(/\s+/).filter(Boolean);
  return found.filter((x) => {
    const b = book(x);
    // What's shown is found too, ISBNdb's title where it's shown.
    const text = [b.title, b.subtitle, b.isbndb_title, b.isbndb_subtitle, ...b.authors].join(" ").toLowerCase();
    return words.every((w) => text.includes(w));
  });
}
const all = computed(() => shelves.value?.shelves ?? []);
const every = computed(() => all.value.flatMap((s) => s.books));
// Nothing on the page: signed out, or no book on any shelf shown.
const empty = computed(() => props.user === null || (!!shelves.value && !every.value.length));
// Each book once, wherever it is: the count on the band is of the books
// had.
const distinct = (state: ShelfState) =>
  new Set(every.value.filter((b) => b.state === state).map((b) => b.id)).size;
const count = computed(() => distinct("have"));
const orderedCount = computed(() => distinct("ordered"));
const wantCount = computed(() => distinct("want"));

const books = (n: number) => (n ? `${n.toLocaleString()} ${n === 1 ? "book" : "books"}` : "No books");
// The band's line: "16 books on 2 shelves, 2 on order and 1 wanted."
const summary = computed(() => {
  if (!shelves.value) return "";
  if (!all.value.length) return "No shelves yet.";
  const on = all.value.length === 1 ? "one shelf" : `${all.value.length.toLocaleString()} shelves`;
  const coming = [
    orderedCount.value ? `${orderedCount.value.toLocaleString()} on order` : "",
    wantCount.value ? `${wantCount.value.toLocaleString()} wanted` : "",
  ].filter(Boolean);
  const had = `${books(count.value)} on ${on}`;
  if (!coming.length) return `${had}.`;
  return coming.length === 1 ? `${had}, and ${coming[0]}.` : `${had}, ${coming.join(" and ")}.`;
});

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

// What stands on the page as a shelf: each of the shelves, with the books
// had, then the two for the books that aren't here yet, from every shelf.
interface Entry {
  shelf: Shelf;
  book: ShelfBook;
}
interface Board {
  key: string;
  title: string;
  // "9 books, shared with Household".
  about: string;
  faded: boolean;
  // The shelf it is; none for the two at the end.
  shelf: Shelf | null;
  editable: boolean;
  // The spines on it, each book once, of those the filter leaves.
  spines: Spine[];
  // How many it holds, whatever the filter leaves.
  holds: number;
  // What "Edit shelf" lists: a shelf's books had, then ordered, then
  // wanted; the one list for the two at the end.
  parts: { label: string; state: ShelfState; entries: Entry[] }[];
  search: string | null;
}
function spine(b: ShelfBook): Spine {
  return {
    id: b.id,
    title: shownTitle(b).title,
    by: shownAuthors(b).join(" and ") || b.host || "",
    href: `/sources/${b.id}`,
    color: b.cover_color,
    recipes: b.recipes,
  };
}
function once(entries: Entry[]): ShelfBook[] {
  return [...new Map(entries.map((e) => [e.book.id, e.book])).values()];
}
function shared(s: Shelf) {
  const names = s.shared_with.map((g) => g.name).join(", ");
  if (s.mine) return names ? `shared with ${names}` : "only you";
  return `shared with you through ${names}${s.editable ? "" : ": you can see it, not change it"}`;
}
const PARTS: { state: ShelfState; label: string }[] = [
  { state: "have", label: "" },
  { state: "ordered", label: "Ordered" },
  { state: "want", label: "Wanted" },
];
const boards = computed<Board[]>(() => {
  const found: Board[] = all.value.map((s) => {
    const entries = s.books.map((book) => ({ shelf: s, book }));
    const had = entries.filter((e) => e.book.state === "have");
    return {
      key: s.id,
      title: shelfName(s),
      about: `${books(had.length)}, ${shared(s)}`,
      faded: false,
      shelf: s,
      editable: s.editable,
      spines: matching(once(had), (b) => b).map(spine),
      holds: had.length,
      parts: PARTS.map((p) => ({
        ...p,
        entries: matching(
          entries.filter((e) => e.book.state === p.state),
          (e) => e.book,
        ),
      })).filter((p) => p.entries.length),
      search: had.length ? `/search?own=1&sh=${s.id}` : null,
    };
  });
  const coming: [ShelfState, string, string][] = [
    ["ordered", "On order", "not here yet"],
    ["want", "Wanted", "not ordered yet"],
  ];
  for (const [state, title, what] of coming) {
    const entries = all.value.flatMap((s) =>
      s.books.filter((b) => b.state === state).map((book) => ({ shelf: s, book })),
    );
    if (!entries.length) continue;
    const each = once(entries);
    const shown = matching(entries, (e) => e.book);
    found.push({
      key: state,
      title,
      about: `${books(each.length)}, ${what}`,
      faded: true,
      shelf: null,
      editable: entries.some((e) => e.shelf.editable),
      spines: matching(each, (b) => b).map(spine),
      holds: each.length,
      parts: shown.length ? [{ label: "", state, entries: shown }] : [],
      // Search keeps to the books had (routers/shelf.py), so these are
      // named one by one, which a search takes ten of at most.
      search:
        each.length <= MAX_SEARCHED_SOURCES
          ? `/search?${each.map((b) => `source=${b.id}`).join("&")}`
          : null,
    });
  }
  return found;
});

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

// The band's two buttons each open what they name under the band, and put
// the cursor in it.
const isbnOpen = ref(false);
const adding = ref(false);
async function toggleIsbn() {
  isbnOpen.value = !isbnOpen.value;
  if (!isbnOpen.value) return;
  await nextTick();
  document.getElementById("shelf-isbns")?.focus();
}
async function toggleAdding() {
  adding.value = !adding.value;
  if (!adding.value) return;
  await nextTick();
  document.getElementById("new-shelf")?.focus();
}

function add() {
  const name = newShelf.value.trim();
  if (!name) return;
  act(async () => {
    await addShelf(name);
    newShelf.value = "";
    adding.value = false;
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

// The shelves being edited: the ones "Edit shelf" was pressed on, and while
// books are being moved, every shelf of your own that can be changed (each
// of its books is in it once, so not the two at the end as well).
const edited = ref<string[]>([]);
const editing = (b: Board) =>
  edited.value.includes(b.key) || (moving.value && !!b.shelf && b.editable);
function toggleEdit(b: Board) {
  edited.value = edited.value.includes(b.key)
    ? edited.value.filter((k) => k !== b.key)
    : [...edited.value, b.key];
}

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
    for (const [from, found] of byShelf) {
      const r = await moveBooks(from, found, to);
      moved += r.moved;
      already += r.already;
    }
  });
  if (error.value) return;
  const target = changeable.value.find((s) => s.id === to);
  const name = target ? shelfName(target) : "the shelf";
  const some = (n: number) => `${n.toLocaleString()} ${n === 1 ? "book" : "books"}`;
  moveSaid.value =
    `${some(moved)} moved to ${name}` +
    (already ? `; ${some(already)} there already, taken off where they were` : "") +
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
      <p v-if="summary">{{ summary }}</p>
      <p v-else>The cookbooks you own, and the ones you've ordered or want.</p>
      <template v-if="user && shelves" #actions>
        <button type="button" class="primary" :aria-expanded="isbnOpen" @click="toggleIsbn">
          Add a book by ISBN
        </button>
        <button type="button" class="secondary" :aria-expanded="adding" @click="toggleAdding">
          New shelf
        </button>
      </template>
    </PageBand>
    <p v-if="user === null" class="status">
      <SignInLink /> to keep your shelves.
    </p>
    <template v-else-if="user">
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <p v-if="!shelves && !error" class="status">Loading…</p>
      <template v-else-if="shelves">
        <ShelfIsbnAdd
          v-show="isbnOpen"
          v-model:open="isbnOpen"
          :publishes-directly="user.may_edit || (user.may_claim && user.trusted)"
          @done="act(async () => {})"
        />
        <form v-if="adding" class="inline-form shelf-add" @submit.prevent="add">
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
        <div v-if="every.length" class="shelf-tools">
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
          <p class="choose-toggle">
            <a v-if="count" href="/search?own=1" class="secondary small">Search my shelves</a>
            <a v-if="count" href="/shelf/map" class="secondary small">See them on a map</a>
            <button
              v-if="changeable.length > 1 && changeable.some((s) => s.books.length)"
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
          v-for="b in boards"
          :key="b.key"
          class="shelf-section"
          :aria-labelledby="`shelf-${b.key}`"
        >
          <div class="shelf-head">
            <h2 :id="`shelf-${b.key}`">{{ b.title }}</h2>
            <p class="shelf-about">{{ b.about }}</p>
            <p v-if="b.search || b.editable" class="shelf-links">
              <a v-if="b.search" :href="b.search"
                >Search these books<span class="visually-hidden">: {{ b.title }}</span></a
              >
              <button
                v-if="b.editable"
                type="button"
                class="link"
                :aria-expanded="editing(b)"
                @click="toggleEdit(b)"
              >
                Edit shelf<span class="visually-hidden">: {{ b.title }}</span>
              </button>
            </p>
          </div>
          <div v-if="editing(b)" class="shelf-edit">
            <p v-if="b.shelf?.mine" class="shelf-edit-tools">
              <template v-if="mine.length > 1">
                <button
                  type="button"
                  class="secondary small"
                  :disabled="busy || mine[0].id === b.shelf.id"
                  @click="shift(b.shelf, -1)"
                >
                  <span aria-hidden="true">↑</span
                  ><span class="visually-hidden">Move {{ b.shelf.name }} up</span>
                </button>
                <button
                  type="button"
                  class="secondary small"
                  :disabled="busy || mine[mine.length - 1].id === b.shelf.id"
                  @click="shift(b.shelf, 1)"
                >
                  <span aria-hidden="true">↓</span
                  ><span class="visually-hidden">Move {{ b.shelf.name }} down</span>
                </button>
              </template>
              <button type="button" class="secondary small" :disabled="busy" @click="rename(b.shelf)">
                Rename<span class="visually-hidden">{{ " " + b.shelf.name }}</span>
              </button>
              <button
                v-if="shelves.groups.length"
                type="button"
                class="secondary small"
                :aria-expanded="sharing === b.shelf.id"
                @click="sharing = sharing === b.shelf.id ? null : b.shelf.id"
              >
                Share<span class="visually-hidden">{{ " " + b.shelf.name }}</span>
              </button>
              <button type="button" class="secondary small" :disabled="busy" @click="drop(b.shelf)">
                Remove<span class="visually-hidden">{{ " " + b.shelf.name }}</span>
              </button>
            </p>
            <fieldset v-if="b.shelf?.mine && sharing === b.shelf.id" class="larder-share">
              <legend>Who else sees it</legend>
              <label v-for="g in shelves.groups" :key="g.id" class="check">
                <input
                  type="checkbox"
                  :checked="b.shelf.shared_with.some((x) => x.id === g.id)"
                  :disabled="busy"
                  @change="toggleGroup(b.shelf, g.id, ($event.target as HTMLInputElement).checked)"
                />
                {{ g.name }}
              </label>
              <p class="help">
                Its members see this shelf; editors and admins of the group change what's on it.
              </p>
            </fieldset>
            <p v-if="!b.parts.length" class="status">
              {{ filter.trim() ? `Nothing here matches “${filter.trim()}”.` : "Nothing on it yet." }}
            </p>
            <template v-for="part in b.parts" :key="part.state">
              <h3 v-if="part.label" :class="part.state === 'want' ? 'shelf-wants' : 'shelf-ordered'">
                {{ part.label }}
              </h3>
              <ul class="cover-grid">
                <li v-for="e in part.entries" :key="`${e.shelf.id}:${e.book.id}`">
                  <label v-if="moving && e.shelf.editable" class="check choose-book"
                    ><input v-model="checked" type="checkbox" :value="`${e.shelf.id}:${e.book.id}`" />
                    Check<span class="visually-hidden">: {{ shownTitle(e.book).title }}</span></label
                  >
                  <a :href="`/sources/${e.book.id}`" class="cover-card">
                    <SourceCover
                      :src="e.book.cover_url"
                      :title="shownTitle(e.book).title"
                      :byline="shownAuthors(e.book).join(', ')"
                      :kind="e.book.kind"
                    />
                    <strong>{{ shownTitle(e.book).title }}</strong>
                    <span v-if="shownAuthors(e.book).length" class="byline">{{
                      shownAuthors(e.book).join(", ")
                    }}</span>
                    <span v-if="e.book.editions > 1 && editionLabel(e.book)" class="byline"
                      >{{ e.shelf.mine ? "Yours" : "Theirs" }}: {{ editionLabel(e.book) }}</span
                    >
                    <span class="byline"
                      >{{ e.book.recipes.toLocaleString() }}
                      {{ e.book.recipes === 1 ? "recipe" : "recipes" }}</span
                    >
                    <!-- Which shelf it's for, on the two at the end. -->
                    <span v-if="!b.shelf && all.length > 1" class="byline"
                      >For {{ shelfName(e.shelf) }}</span
                    >
                  </a>
                  <div v-if="e.shelf.editable" class="shelf-book-actions">
                    <button
                      v-if="part.state === 'want'"
                      type="button"
                      class="secondary small"
                      :disabled="busy"
                      @click="setState(e.shelf, e.book, 'ordered')"
                    >
                      {{ e.shelf.mine ? "I've ordered it" : "They've ordered it"
                      }}<span class="visually-hidden">: {{ shownTitle(e.book).title }}</span>
                    </button>
                    <button
                      v-if="part.state !== 'have'"
                      type="button"
                      class="secondary small"
                      :disabled="busy"
                      @click="setState(e.shelf, e.book, 'have')"
                    >
                      {{
                        part.state === "ordered"
                          ? "Arrived"
                          : e.shelf.mine
                            ? "I have it now"
                            : "They have it now"
                      }}<span class="visually-hidden">: {{ shownTitle(e.book).title }}</span>
                    </button>
                    <button
                      type="button"
                      class="secondary small"
                      :disabled="busy"
                      @click="remove(e.shelf, e.book)"
                    >
                      Take off<span class="visually-hidden">{{ " " + shownTitle(e.book).title }}</span>
                    </button>
                  </div>
                </li>
              </ul>
            </template>
          </div>
          <template v-else>
            <ShelfBoard
              v-if="b.spines.length"
              :books="b.spines"
              :labelledby="`shelf-${b.key}`"
              :faded="b.faded"
            />
            <p v-else class="status">
              {{
                b.holds
                  ? `Nothing here matches “${filter.trim()}”.`
                  : b.shelf?.books.length
                    ? "None of its books are here yet: they're under On order or Wanted."
                    : "Nothing on it yet."
              }}
            </p>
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
              <option v-for="s in changeable" :key="s.id" :value="s.id">{{ shelfName(s) }}</option>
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
      </template>
    </template>
    <!-- Who can see them, and how the page works, folded (Ray's round 5
         list, item 8, 2026-11-15): under the shelves since the redesign,
         whose band counts the books. Open when there's nothing on the page,
         which is when it's wanted. -->
    <div class="yours-foot">
      <p class="foot-note">
        Only you see your shelves, and the household <a href="/groups">groups</a> you share each
        with.
      </p>
      <details class="how" :open="empty">
        <summary>How this works</summary>
        <p>
          The cookbooks you own, on as many shelves as you have places for them. Search can keep to
          them, and a recipe's page opens at the page in the edition you have. To add a book, open
          its page and choose “I have this book”, “I've ordered it” or “I want this book”; to
          move one, open it and choose its shelf. “Edit shelf” renames a shelf, shares it, puts it
          before or after the others, and takes books off it.
        </p>
      </details>
    </div>
  </article>
</template>

<style scoped>
.shelf-themes {
  margin-top: 2.5rem;
}
.shelf-themes p {
  margin: 0 0 0.25rem;
  overflow-wrap: anywhere;
}
.shelf-themes-label {
  font-weight: 600;
}
.shelf-add {
  margin: 1rem 0;
  max-width: 36rem;
}
.shelf-add label {
  font-weight: 600;
}
.shelf-tools {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-end;
  gap: 0.75rem 1.5rem;
}
.shelf-tools .choose-toggle {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  margin: 0 0 0 auto;
}
.shelf-section {
  margin-top: 2.5rem;
}
/* Its name, how many and who sees it, and on the right what can be done
   with it; under the name when they don't fit beside it. */
.shelf-head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 0 1rem;
}
.shelf-head h2 {
  min-width: 0;
  margin: 0;
  font-size: var(--text-xl);
  overflow-wrap: anywhere;
}
.shelf-about {
  flex: 1 1 auto;
  min-width: 0;
  margin: 0;
  color: var(--muted);
  overflow-wrap: anywhere;
}
.shelf-links {
  display: flex;
  flex-wrap: wrap;
  gap: 0 1.25rem;
  margin: 0;
}
/* Words to press, 44px to tap. */
.shelf-links > * {
  display: inline-flex;
  align-items: center;
  min-height: 2.75rem;
  font-size: var(--text-sm);
}
.shelf-links button.link {
  color: var(--link);
}
.shelf-edit {
  margin-top: 0.5rem;
}
.shelf-edit-tools {
  display: flex;
  flex-wrap: wrap;
  gap: 0.375rem;
  margin: 0 0 1rem;
}
.shelf-edit h3 {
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
