<script setup lang="ts">
import Crumbs from "../components/Crumbs.vue";
import { computed, reactive, ref, watch } from "vue";
import AdminBar from "../components/AdminBar.vue";
import type { Me } from "../me";
import EquipmentPicker from "../components/EquipmentPicker.vue";
import IngredientPicker from "../components/IngredientPicker.vue";
import ProposalDiff from "../components/ProposalDiff.vue";
import { type WaitingCuisine, decideCuisine, waitingCuisines } from "../cuisineSuggestions";
import { mergeEquipment } from "../equipment";
import { mergeIngredient, type Named } from "../ingredients";
import {
  type Group,
  type Item,
  type Proposal,
  REVIEW_LABELS,
  approveAll,
  decide,
  decideProposal,
  openProposals,
  reviewQueue,
} from "../review";

// What contributors have added, waiting for a moderator. *Ray, 2026-11-10:*
// each item on its own, or all of a source's at once; one sent back keeps
// the reason, and comes back here once its contributor changes it.
const props = defineProps<{ user: Me | null | undefined }>();
document.title = "Review · Admin · OpenLarder";

const allowed = computed(() => !!props.user?.may_edit);
const groups = ref<Group[] | null>(null);
const proposals = ref<Proposal[]>([]);
// Cuisines members suggest for a book (Ray, 2026-12-06), and the name each
// is to be approved as: the one suggested unless a moderator changes it.
const cuisines = ref<WaitingCuisine[]>([]);
const cuisineNames = reactive<Record<string, string>>({});
const pending = ref(0);
const error = ref("");
const busy = ref(false);
const day = (iso: string) => new Date(iso).toLocaleDateString(undefined, { dateStyle: "medium" });

async function load() {
  error.value = "";
  try {
    const [queue, suggested, typed] = await Promise.all([
      reviewQueue(),
      openProposals(),
      waitingCuisines(),
    ]);
    proposals.value = suggested;
    cuisines.value = typed;
    for (const c of typed) cuisineNames[c.id] ??= c.name;
    groups.value = queue.groups;
    pending.value = queue.pending;
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
}

async function act(work: () => Promise<unknown>) {
  busy.value = true;
  error.value = "";
  try {
    await work();
    await load();
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    busy.value = false;
  }
}

function sendBack(what: "sources" | "recipes", item: Item) {
  const note = prompt(`What needs fixing in “${item.title}”? The contributor reads this.`)?.trim();
  if (note) act(() => decide(what, item.id, "return", note));
}

function apply(p: Proposal) {
  if (p.changed_since && !confirm("It has changed since this was suggested. Apply it anyway, replacing that change?"))
    return;
  act(() => decideProposal(p.id, "apply", undefined, p.changed_since));
}

function declineProposal(p: Proposal) {
  const note = prompt(`Why not apply the change to “${p.title}”? The contributor reads this.`)?.trim();
  if (note) act(() => decideProposal(p.id, "decline", note));
}

// The new ingredient being merged: "recipe:ingredient", one at a time.
const merging = ref("");

function mergeInto(from: Named, into: Named) {
  const asked =
    `Merge “${from.name}” into “${into.name}”? Every recipe using “${from.name}” will use ` +
    `“${into.name}”, and “${from.name}” becomes another name for it.`;
  if (!confirm(asked)) return;
  merging.value = "";
  act(() => mergeIngredient(from.id, into.id));
}

// The same for a new piece of equipment ("recipe:kit:thing" in merging).
function mergeKitInto(from: Named, into: Named) {
  const asked =
    `Merge “${from.name}” into “${into.name}”? Every recipe needing “${from.name}” will need ` +
    `“${into.name}”, and “${from.name}” becomes another name for it.`;
  if (!confirm(asked)) return;
  merging.value = "";
  act(() => mergeEquipment(from.id, into.id));
}

const waitingIn = (g: Group) =>
  (g.source.review === "pending" ? 1 : 0) + g.recipes.filter((r) => r.review === "pending").length;

watch(allowed, (yes) => yes && !groups.value && load(), { immediate: true });
</script>

<template>
  <AdminBar v-if="user?.may_edit" :user="user" current="/admin/review" />
  <article class="wide">
    <Crumbs :trail="[{ href: '/admin', label: 'Admin' }]" />
    <div class="list-head">
      <h1>Review</h1>
      <p class="muted">
        Changes contributors have suggested to published recipes and sources, then the books and
        recipes they've added, oldest first.
      </p>
    </div>
    <p v-if="!user?.may_edit" class="status">This is for moderators.</p>
    <template v-else>
      <details class="how">
        <summary>How this works</summary>
        <p>
          Until approved, only they and moderators see them. Send one back with what needs fixing,
          and it returns here once they've changed it.
        </p>
      </details>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <p v-if="!groups" class="status">Loading…</p>
      <p v-else-if="pending" class="status">{{ pending.toLocaleString() }} waiting.</p>
      <section v-if="groups && proposals.length" class="review-proposals" aria-labelledby="proposals-title">
        <h2 id="proposals-title">Suggested changes</h2>
        <article v-for="p in proposals" :key="p.id" class="review-group">
          <div class="review-head">
            <div>
              <h3>
                <a :href="p.href">{{ p.title }}</a>
                <span v-if="p.kind === 'recipe'" class="muted"> in {{ p.source_title }}</span>
                <span v-else class="muted"> (its details)</span>
              </h3>
              <p class="muted">Suggested by {{ p.by ?? "someone" }} on {{ day(p.created_at) }}</p>
              <p v-if="p.reason" class="review-reason">“{{ p.reason }}”</p>
              <p v-if="p.changed_since" class="error">
                It has changed since; applying this replaces that change.
              </p>
            </div>
            <div class="row-actions">
              <button type="button" class="primary small" :disabled="busy" @click="apply(p)">Apply</button>
              <button type="button" class="secondary small" :disabled="busy" @click="declineProposal(p)">
                Decline
              </button>
            </div>
          </div>
          <ProposalDiff :proposal="p" />
        </article>
      </section>
      <section v-if="groups && cuisines.length" class="review-proposals" aria-labelledby="cuisines-title">
        <h2 id="cuisines-title">Suggested cuisines</h2>
        <article v-for="c in cuisines" :key="c.id" class="review-group suggested-cuisine">
          <div class="review-head">
            <div>
              <h3><a :href="`/sources/${c.source_id}`">{{ c.source_title }}</a></h3>
              <p class="muted">
                Suggested by {{ c.by ?? "someone" }} on {{ day(c.created_at) }}, typed as “{{ c.typed }}”
              </p>
              <p>
                <template v-if="c.exists">{{ c.name }}, a cuisine there is.</template>
                <template v-else>
                  A new cuisine<template v-if="c.countries.length">
                    of {{ c.countries.map((k) => k.name).join(", ") }}</template
                  ><template v-else>, of no country yet</template>.
                </template>
              </p>
            </div>
            <form class="row-actions" @submit.prevent="act(() => decideCuisine(c.id, 'approve', cuisineNames[c.id]))">
              <label :for="`cuisine-name-${c.id}`" class="visually-hidden">
                The cuisine to tag {{ c.source_title }} with
              </label>
              <input :id="`cuisine-name-${c.id}`" v-model="cuisineNames[c.id]" maxlength="60" required />
              <button type="submit" class="primary small" :disabled="busy">Approve</button>
              <button
                type="button"
                class="secondary small"
                :disabled="busy"
                @click="act(() => decideCuisine(c.id, 'decline'))"
              >
                Decline
              </button>
            </form>
          </div>
        </article>
      </section>
      <template v-if="groups?.length">
        <section v-for="g in groups" :key="g.source.id" class="review-group" :aria-labelledby="`rg-${g.source.id}`">
          <div class="review-head">
            <div>
              <h2 :id="`rg-${g.source.id}`">
                <a :href="`/sources/${g.source.id}`">{{ g.source.title }}</a>
              </h2>
              <p class="muted">
                <template v-if="g.source.review !== 'published'">
                  {{ REVIEW_LABELS[g.source.review] }} · added by {{ g.source.by ?? "someone" }} on
                  {{ day(g.source.created_at) }}
                </template>
                <template v-else>Published; recipes added to it are waiting.</template>
              </p>
              <p v-if="g.source.review === 'returned'" class="review-reason">
                “{{ g.source.review_note }}”
              </p>
            </div>
            <div class="row-actions">
              <button
                v-if="waitingIn(g) > 1"
                type="button"
                class="primary small"
                :disabled="busy"
                @click="act(() => approveAll(g.source.id))"
              >
                Approve all {{ waitingIn(g) }}
              </button>
              <template v-if="g.source.review === 'pending'">
                <button
                  type="button"
                  class="secondary small"
                  :disabled="busy"
                  @click="act(() => decide('sources', g.source.id, 'approve'))"
                >
                  Approve the {{ g.kind === "book" ? "book" : "source" }}
                </button>
                <button type="button" class="secondary small" :disabled="busy" @click="sendBack('sources', g.source)">
                  Send back
                </button>
              </template>
            </div>
          </div>
          <ul v-if="g.recipes.length" class="review-items">
            <li v-for="r in g.recipes" :key="r.id">
              <div>
                <a :href="`/recipes/${r.id}`">{{ r.title }}</a>
                <span class="muted">
                  · {{ REVIEW_LABELS[r.review] }} · {{ r.by ?? "someone" }}, {{ day(r.created_at) }}
                </span>
                <p v-if="r.review === 'returned'" class="review-reason">“{{ r.review_note }}”</p>
                <div v-if="r.new_ingredients.length" class="review-new">
                  <p>
                    New {{ r.new_ingredients.length === 1 ? "ingredient" : "ingredients" }}:
                    approving keeps {{ r.new_ingredients.length === 1 ? "it" : "them" }}, or merge
                    {{ r.new_ingredients.length === 1 ? "it" : "one" }} into the ingredient it's
                    another name for.
                  </p>
                  <ul>
                    <li v-for="i in r.new_ingredients" :key="i.id">
                      <a :href="`/ingredients/${i.id}`">{{ i.name }}</a>
                      <button
                        type="button"
                        class="secondary small"
                        :aria-expanded="merging === `${r.id}:${i.id}`"
                        @click="merging = merging === `${r.id}:${i.id}` ? '' : `${r.id}:${i.id}`"
                      >
                        Merge into…
                      </button>
                      <IngredientPicker
                        v-if="merging === `${r.id}:${i.id}`"
                        :input-id="`merge-${r.id}-${i.id}`"
                        :label="`Merge “${i.name}” into`"
                        placeholder="Find the ingredient"
                        :exclude="[i.id]"
                        :disabled="busy"
                        @pick="(into) => mergeInto(i, into)"
                      />
                    </li>
                  </ul>
                </div>
                <!-- Its new equipment, as its new ingredients (Ray's equipment
                     spec, 2026-11-15: "goes through the same review"). -->
                <div v-if="r.new_equipment.length" class="review-new">
                  <p>
                    New equipment, not in the list: approving keeps
                    {{ r.new_equipment.length === 1 ? "it" : "them" }} with the recipe, or merge
                    {{ r.new_equipment.length === 1 ? "it" : "one" }} into the equipment it's
                    another name for.
                  </p>
                  <ul>
                    <li v-for="e in r.new_equipment" :key="e.id">
                      <a :href="`/equipment/${e.id}`">{{ e.name }}</a>
                      <button
                        type="button"
                        class="secondary small"
                        :aria-expanded="merging === `${r.id}:kit:${e.id}`"
                        @click="merging = merging === `${r.id}:kit:${e.id}` ? '' : `${r.id}:kit:${e.id}`"
                      >
                        Merge into…
                      </button>
                      <EquipmentPicker
                        v-if="merging === `${r.id}:kit:${e.id}`"
                        :input-id="`merge-kit-${r.id}-${e.id}`"
                        :label="`Merge “${e.name}” into`"
                        placeholder="Find the equipment"
                        :exclude="[e.id]"
                        :disabled="busy"
                        @pick="(into) => mergeKitInto(e, into)"
                      />
                    </li>
                  </ul>
                </div>
              </div>
              <div v-if="r.review === 'pending'" class="row-actions">
                <button
                  type="button"
                  class="secondary small"
                  :disabled="busy"
                  @click="act(() => decide('recipes', r.id, 'approve'))"
                >
                  Approve
                </button>
                <button type="button" class="secondary small" :disabled="busy" @click="sendBack('recipes', r)">
                  Send back
                </button>
              </div>
            </li>
          </ul>
        </section>
      </template>
      <p v-if="groups && !groups.length && !proposals.length && !cuisines.length" class="status">
        Nothing waiting for review.
      </p>
    </template>
  </article>
</template>
