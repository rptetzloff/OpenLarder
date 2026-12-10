<script setup lang="ts">
import PageBand from "../components/PageBand.vue";
import IndexRow from "../components/IndexRow.vue";
import SignInLink from "../components/SignInLink.vue";
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { coverColor } from "../coverColor";
import { aboutIt } from "../ingredients";
import type { Me } from "../me";
import { useNarrow } from "../narrow";
import { allNotes, type NotedRecipe } from "../notes";
import { mySaved, save, type Saved, type SavedRecipe, shareSaved, type State, unsave } from "../saved";

// Saved recipes (routers/saved.py): what you want to cook and what you
// have, then the lists shared with you. SCOPING.md: "Saves, likes, 'want to
// cook' lists"; shared with household groups as the shelf is.
const props = defineProps<{ user: Me | null | undefined }>();
document.title = "Saved recipes · OpenLarder";

const saved = ref<Saved | null>(null);
// On a phone a row's button is the small one, still 44px to tap: with the
// full one a row whose second line wraps ("saved Dec 10" did, where "Dec 9"
// hadn't) was 150px tall, and round 5's item 6 wants it under that.
const narrow = useNarrow();
const error = ref("");
const busy = ref(false);
const sharing = ref(false);
// Want to cook, cooked, or the recipes with notes you can see
// (routers/notes.py), which needn't be saved.
const tab = ref<State | "notes">(location.hash === "#notes" ? "notes" : "want");
const notes = ref<NotedRecipe[]>([]);
const when = (at: string) =>
  new Date(at).toLocaleDateString(undefined, { year: "numeric", month: "long", day: "numeric" });
// "Nov 30", and the year when it isn't this one.
function savedOn(at: string) {
  const day = new Date(at);
  const thisYear = day.getFullYear() === new Date().getFullYear();
  return day.toLocaleDateString(undefined, {
    year: thisYear ? undefined : "numeric",
    month: "short",
    day: "numeric",
  });
}

// Yours, then each shared with you: one layout for both.
const lists = computed(() =>
  saved.value
    ? [
        { key: "mine", owner: undefined, title: "", note: "", editable: true, recipes: saved.value.recipes },
        ...saved.value.shared.map((s) => ({
          key: s.owner_id,
          owner: s.owner_id as string | undefined,
          title: `${s.owner_name ?? "Someone"}'s list`,
          note: `Shared with you through ${s.through.map((g) => g.name).join(", ")}${
            s.editable ? "" : ": you can see it, not change it"
          }.`,
          editable: s.editable,
          recipes: s.recipes,
        })),
      ]
    : [],
);
const every = computed(() => lists.value.flatMap((l) => l.recipes));
// Nothing on the page: signed out, or no recipe on any list and no note.
const empty = computed(
  () => props.user === null || (!!saved.value && !every.value.length && !notes.value.length),
);
const count = (state: State) => new Set(every.value.filter((r) => r.state === state).map((r) => r.id)).size;
const of = (recipes: SavedRecipe[]) => recipes.filter((r) => r.state === tab.value);

async function act(work: () => Promise<Saved | unknown>) {
  busy.value = true;
  error.value = "";
  try {
    await work();
    saved.value = await mySaved();
    notes.value = await allNotes();
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    busy.value = false;
  }
}

// What a card's buttons do (Ray's round 5 list, item 6, 2026-11-15: "one
// button per tab over the two pills"). The page is in tabs by state, so the
// recipe page's two pills only repeated the tab here, and taking a recipe
// off the list meant pressing the pill that was already on, which nothing
// said. A card has the one move its tab leaves, "Cooked it" or "Cook
// again", and "Remove". None asks first: a line where the card was says
// what happened and offers Undo. The cards are index rows now (the
// redesign spec's 3.8, 2026-12-08), and the line names the recipe, as its
// drawing does: with no card there, nothing else on the page says which.
type List = (typeof lists.value)[number];
interface Done {
  list: string;
  owner?: string;
  recipe: SavedRecipe;
  was: State;
  // Where its card was among the tab's, and where it was in the whole list.
  at: number;
  whole: number;
  words: string;
}
const done = ref<Done | null>(null);
const said = ref("");
const page = ref<HTMLElement | null>(null);
// "About 8 seconds, or until the next action" (the same list). The eight
// seconds aren't counted while focus is on Undo, and start again, whole,
// when it leaves. *Ray, 2026-11-15, asked whether the line should stay
// while focus is on Undo: "Yes on undo".* WCAG 2.2.1 asks that a time
// limit can be turned off or extended, and as the list had it the line
// went from under a keyboard's focus at eight seconds. Focus is put on
// Undo when a card goes, so the line now stays until the reader moves on,
// and eight seconds after.
const UNDO_MS = 8000;
let timer = 0;
function countDown() {
  clearTimeout(timer);
  timer = window.setTimeout(clear, UNDO_MS);
}
function pause() {
  clearTimeout(timer);
}
// A window that loses focus sends the button the same event, with focus
// still on it; that isn't leaving.
function resume() {
  if (!onUndo()) countDown();
}
let undoButton: HTMLButtonElement | null = null;
function hold(el: unknown) {
  undoButton = el as HTMLButtonElement | null;
}

// A tab's cards for one list, with the line where a card just was.
type Row = { recipe: SavedRecipe; done?: undefined } | { done: Done; recipe?: undefined };
function rows(l: List): Row[] {
  const cards: Row[] = of(l.recipes).map((recipe) => ({ recipe }));
  const d = done.value;
  if (d && d.list === l.key && d.was === tab.value) cards.splice(Math.min(d.at, cards.length), 0, { done: d });
  return cards;
}

// One request at a time, in the order they were asked for: Undo can be
// pressed before the change it undoes has been answered. The page changes
// first and isn't loaded again after, so the tabs' counts move at once; if
// the server says no, what it has is loaded and shown instead.
let sending: Promise<unknown> = Promise.resolve();
function send(work: () => Promise<unknown>) {
  sending = sending.then(work).catch(async (e) => {
    error.value = e instanceof Error ? e.message : String(e);
    // The line goes, and the card is back with what the server has: focus
    // that was on Undo goes to the card's own title.
    const d = done.value;
    const held = onUndo();
    clearTimeout(timer);
    done.value = null;
    saved.value = await mySaved().catch(() => saved.value);
    if (d && held) nextTick(() => (titleOf(d) ?? after(d))?.focus());
  });
}

const onUndo = () => !!undoButton && document.activeElement === undoButton;
// A card's title, where the card is there.
const titleOf = (d: Done) =>
  page.value?.querySelector<HTMLElement>(`[data-list="${d.list}"] [data-recipe="${d.recipe.id}"] a.index-link`);
// Where focus goes when a refused change's card can't be found: the title
// of the card that came after it, the last card if none did, or the tab if
// the list has no cards left.
function after(d: Done) {
  const titles = page.value?.querySelectorAll<HTMLElement>(`[data-list="${d.list}"] a.index-link`);
  return (
    titles?.[Math.min(d.at, titles.length - 1)] ??
    page.value?.querySelector<HTMLElement>('.band-tabs [aria-pressed="true"]')
  );
}

function say(words: string) {
  // Emptied first, so the same words twice running are said twice.
  said.value = "";
  nextTick(() => (said.value = words));
}

// The line goes: focus has been off its Undo for eight seconds, so there
// is none to move. (Until 2026-11-15 the line could go with focus on it,
// and focus was then moved to the next card's title, as the list said.)
function clear() {
  clearTimeout(timer);
  done.value = null;
}

// Moves a recipe to the other tab, or with no state takes it off the list.
function change(l: List, r: SavedRecipe, to: State | null) {
  error.value = "";
  clearTimeout(timer);
  const was = r.state;
  const at = of(l.recipes).findIndex((x) => x.id === r.id);
  const whole = l.recipes.findIndex((x) => x.id === r.id);
  const words = to
    ? `Moved “${r.title}” to ${to === "cooked" ? "Cooked" : "Want to cook"}.`
    : `Removed “${r.title}”.`;
  if (to) r.state = to;
  else l.recipes.splice(whole, 1);
  done.value = { list: l.key, owner: l.owner, recipe: { ...r, state: was }, was, at, whole, words };
  say(words);
  countDown();
  // Focus on Undo stops the count. Said here as well as by the button's
  // focus event: a second card's line reuses the first's button, which
  // has focus already and is sent no event.
  nextTick(() => {
    undoButton?.focus();
    if (onUndo()) pause();
  });
  send(() => (to ? save(r.id, to, l.owner) : unsave(r.id, l.owner)));
}

// Puts it back as it was: the same tab and the same place, which is the
// list's order by source and title. What isn't the same is the date it was
// saved, when it had been removed: it is saved again, today, and says so.
function undo() {
  const d = done.value;
  const l = lists.value.find((x) => x.key === d?.list);
  if (!d || !l) return;
  clearTimeout(timer);
  done.value = null;
  const now = l.recipes.find((x) => x.id === d.recipe.id);
  if (now) now.state = d.was;
  else l.recipes.splice(Math.min(d.whole, l.recipes.length), 0, { ...d.recipe, saved_at: new Date().toISOString() });
  say("Put back.");
  nextTick(() => titleOf(d)?.focus());
  send(() => save(d.recipe.id, d.was, d.owner));
}
onBeforeUnmount(() => clearTimeout(timer));

function toggleGroup(groupId: string, on: boolean) {
  const ids = new Set(saved.value!.shared_with.map((g) => g.id));
  if (on) ids.add(groupId);
  else ids.delete(groupId);
  act(() => shareSaved([...ids]));
}

watch(
  () => props.user,
  (user) => {
    if (user && !saved.value) act(async () => {});
  },
  { immediate: true },
);
</script>

<template>
  <article ref="page" class="wide saved-page">
    <PageBand>
      <h1>Saved recipes</h1>
      <p>What you mean to cook, and what you have.</p>
      <template v-if="saved && every.length" #actions>
        <a href="/search?sv=1" class="secondary">Search my saved recipes</a>
      </template>
      <!-- The tabs stand on the band's lower edge, the chosen one over a
           line of the band's mustard (the redesign spec's 3.8). Buttons
           that say which is pressed, as they were: nothing else on the
           page is a tab, and a pressed button needs no arrow keys. -->
      <template v-if="saved" #extra>
        <div class="band-tabs" role="group" aria-label="Which recipes">
          <button type="button" :aria-pressed="tab === 'want'" @click="tab = 'want'">
            Want to cook <span class="count">{{ count("want").toLocaleString() }}</span>
          </button>
          <button type="button" :aria-pressed="tab === 'cooked'" @click="tab = 'cooked'">
            Cooked <span class="count">{{ count("cooked").toLocaleString() }}</span>
          </button>
          <button type="button" :aria-pressed="tab === 'notes'" @click="tab = 'notes'">
            Notes <span class="count">{{ notes.length.toLocaleString() }}</span>
          </button>
        </div>
      </template>
    </PageBand>
    <!-- No wider than 900px, so the dots don't run the width of a wide
         screen (the same section). -->
    <div class="saved-body">
      <p v-if="user === null" class="status">
        <SignInLink /> to save recipes.
      </p>
      <template v-else-if="user">
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <p v-if="!saved && !error" class="status">Loading…</p>
        <template v-else-if="saved">
          <section v-if="tab === 'notes'" class="saved-section">
            <p v-if="!notes.length" class="status">
              No notes yet. On a recipe's page, “Add a note” keeps your own words about it: yours
              alone, unless you share it with a group.
            </p>
            <ul v-else class="index-list">
              <IndexRow
                v-for="(n, i) in notes"
                :key="i"
                :href="`/recipes/${n.id}`"
                :title="n.title"
                :pages="n.pages"
                :color="coverColor(n.source_title, n.cover_color)"
              >
                <template #where>
                  <a :href="`/sources/${n.source_id}`">{{ n.source_title }}</a
                  ><template v-if="aboutIt(n)"> · {{ aboutIt(n) }}</template>
                </template>
                <p class="saved-note">{{ n.body }}</p>
                <p class="saved-noted">
                  {{ n.mine ? "Your note" : `${n.author ?? "Someone"}'s note` }} ·
                  {{ when(n.noted_at) }}
                </p>
              </IndexRow>
            </ul>
          </section>
          <section v-for="l in tab === 'notes' ? [] : lists" :key="l.key" class="saved-section">
            <template v-if="l.owner">
              <h2>{{ l.title }}</h2>
              <p class="muted">{{ l.note }}</p>
            </template>
            <p v-if="!rows(l).length" class="status">
              <template v-if="tab === 'want'">
                {{ l.owner ? "Nothing they want to cook yet." : "Nothing you want to cook yet." }}
                <template v-if="!l.owner">
                  Open a recipe's page and choose “Want to cook”, or
                  <a href="/search">search</a> for something.</template
                >
              </template>
              <template v-else>Nothing marked cooked yet.</template>
            </p>
            <ul v-else class="index-list" :data-list="l.key">
              <template v-for="row in rows(l)" :key="row.done ? 'done' : row.recipe.id">
                <!-- Where a row just was: what happened to it, and Undo. -->
                <li v-if="row.done" class="done-line">
                  <span>{{ row.done.words }}</span>
                  <button
                    :ref="hold"
                    type="button"
                    class="link"
                    :aria-label="`Undo: ${row.done.recipe.title}`"
                    @click="undo"
                    @focus="pause"
                    @blur="resume"
                  >
                    Undo
                  </button>
                </li>
                <IndexRow
                  v-else
                  :data-recipe="row.recipe.id"
                  :href="`/recipes/${row.recipe.id}`"
                  :title="row.recipe.title"
                  :pages="row.recipe.pages"
                  :color="coverColor(row.recipe.source_title, row.recipe.cover_color)"
                >
                  <template #where>
                    <a :href="`/sources/${row.recipe.source_id}`">{{ row.recipe.source_title }}</a
                    ><template v-if="aboutIt(row.recipe)"> · {{ aboutIt(row.recipe) }}</template>
                    · saved {{ savedOn(row.recipe.saved_at) }}
                  </template>
                  <!-- Plain buttons, not toggles: each does one thing and
                       its row goes. Named with the recipe, since a screen
                       reader may meet a button without its row. -->
                  <template v-if="l.editable" #actions>
                    <button
                      v-if="tab === 'want'"
                      type="button"
                      class="secondary"
                      :class="{ small: narrow }"
                      :aria-label="`Cooked it: ${row.recipe.title}`"
                      @click="change(l, row.recipe, 'cooked')"
                    >
                      Cooked it
                    </button>
                    <button
                      v-else
                      type="button"
                      class="secondary"
                      :class="{ small: narrow }"
                      :aria-label="`Cook again: ${row.recipe.title}`"
                      @click="change(l, row.recipe, 'want')"
                    >
                      Cook again
                    </button>
                    <button
                      type="button"
                      class="link"
                      :aria-label="`Remove: ${row.recipe.title}`"
                      @click="change(l, row.recipe, null)"
                    >
                      Remove
                    </button>
                  </template>
                </IndexRow>
              </template>
            </ul>
            <!-- Who else sees yours, under the list (it was over it, and
                 the first recipe below it). -->
            <template v-if="!l.owner && saved.groups.length">
              <p class="saved-sharing">
                <span v-if="!sharing" class="muted">{{
                  saved.shared_with.length
                    ? `Shared with ${saved.shared_with.map((g) => g.name).join(", ")}.`
                    : "Not shared with a group."
                }}</span>
                <button type="button" class="secondary small" :aria-expanded="sharing" @click="sharing = !sharing">
                  Share
                </button>
              </p>
              <fieldset v-if="sharing" class="larder-share">
                <legend>Who else sees them</legend>
                <label v-for="g in saved.groups" :key="g.id" class="check">
                  <input
                    type="checkbox"
                    :checked="saved.shared_with.some((x) => x.id === g.id)"
                    :disabled="busy"
                    @change="toggleGroup(g.id, ($event.target as HTMLInputElement).checked)"
                  />
                  {{ g.name }}
                </label>
                <p class="help">
                  Its members see your saved recipes; editors and admins of the group change what's
                  on the list.
                </p>
              </fieldset>
            </template>
          </section>
          <p class="visually-hidden" aria-live="polite">{{ said }}</p>
        </template>
      </template>
      <!-- Who can see it, and how the page works, folded (Ray's round 5
           list, item 8, 2026-11-15): under the list since the redesign,
           whose band says what the page is. Open when there's nothing on
           the page, which is when it's wanted. -->
      <div class="yours-foot">
        <p class="foot-note">
          Only you see them, and the household <a href="/groups">groups</a> you share them with.
        </p>
        <details class="how" :open="empty">
          <summary>How this works</summary>
          <p>
            The recipes you want to cook, the ones you have, and your notes. To save one, open its
            page and choose “Want to cook”.
          </p>
        </details>
      </div>
    </div>
  </article>
</template>

<style scoped>
.saved-body {
  max-width: 900px;
}
/* The tabs stand on the band's lower edge: the band's padding under them
   is taken back, and the chosen one's line is the edge. */
.band-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 0 0.5rem;
  margin: 1.25rem 0 -1.75rem;
}
.band-tabs button {
  box-sizing: border-box;
  min-height: 2.75rem;
  padding: 0.5rem 1rem 0.375rem;
  border: none;
  border-bottom: 4px solid transparent;
  border-radius: 0;
  background: none;
  color: var(--muted);
  font: inherit;
  font-weight: 600;
  cursor: pointer;
}
.band-tabs button:hover {
  color: var(--fg);
}
.band-tabs button[aria-pressed="true"] {
  border-bottom-color: var(--band-accent);
  color: var(--fg);
  font-weight: 700;
}
.band-tabs .count {
  margin-left: 0.25rem;
  color: var(--muted);
  font-weight: 400;
}
@media (max-width: 40rem) {
  .band-tabs {
    gap: 0;
    margin-bottom: -1.25rem;
  }
  .band-tabs button {
    padding-inline: 0.625rem;
  }
}
.saved-section + .saved-section {
  margin-top: 2rem;
}
.index-list {
  margin: 0;
  padding: 0;
  list-style: none;
}
.saved-sharing {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.25rem 0.75rem;
  margin: 1rem 0 0;
}
.saved-note {
  margin: 0.375rem 0 0;
  white-space: pre-line;
}
.saved-noted {
  margin: 0.125rem 0 0;
  color: var(--muted);
  font-size: 0.9375rem;
}
/* The tab's one move and "Remove", on one row on a phone too, level with
   the middle of the entry beside them. */
.index-row :deep(.index-actions) {
  align-self: center;
  align-items: center;
  flex-wrap: nowrap;
  gap: 1rem;
}
.index-row .secondary {
  white-space: nowrap;
}
/* "Remove" and "Undo" are words to press: drawn as text, and 44px to tap
   as the button beside them is. */
.saved-section button.link {
  position: relative;
  flex: none;
  font-size: var(--text-sm);
}
.saved-section button.link::after {
  content: "";
  position: absolute;
  top: 50%;
  left: 50%;
  width: max(100%, 2.75rem);
  height: max(100%, 2.75rem);
  transform: translate(-50%, -50%);
}
/* Where a row was: a line in the chips' color, what happened on its left
   and Undo on its right. */
.done-line {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem 1rem;
  min-height: 2.75rem;
  margin: 0.5rem 0;
  padding: 0.25rem 1rem;
  border-radius: var(--radius);
  background: var(--chip);
  overflow-wrap: anywhere;
}
/* In the words' own color: the links' terracotta is 3.9:1 on a chip. */
.done-line button.link {
  font-weight: 700;
}
</style>
