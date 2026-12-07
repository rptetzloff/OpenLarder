<script setup lang="ts">
import Crumbs from "../components/Crumbs.vue";
import { computed, ref, watch } from "vue";
import AdminBar from "../components/AdminBar.vue";
import type { Me } from "../me";
import { KIND_LABEL, type State, type Takedown, decideTakedown, takedownQueue } from "../takedowns";

// Requests sent from /takedown, oldest first, for administrators: they hold
// a name and an email (routers/takedowns.py). *Ray, 2026-12-06: "just have
// an admin page/form for it".*
const props = defineProps<{ user: Me | null | undefined }>();
document.title = "Takedown requests · Admin · OpenLarder";

const STATES = [
  { state: "open", label: "Open" },
  { state: "done", label: "Done" },
  { state: "declined", label: "Declined" },
] as const;
const state = ref<State>("open");
const requests = ref<Takedown[] | null>(null);
const counts = ref<Record<string, number>>({});
const error = ref("");
const busy = ref(false);
const allowed = computed(() => !!props.user?.may_run);
const when = (iso: string) => new Date(iso).toLocaleDateString(undefined, { dateStyle: "medium" });
const lines = (text: string) => text.split("\n").filter(Boolean);
// One of OpenLarder's own pages is linked; anything else is shown as typed.
const ours = (line: string) => {
  try {
    const url = new URL(line, location.origin);
    return url.origin === location.origin ? url.pathname + url.search + url.hash : null;
  } catch {
    return null;
  }
};

async function load() {
  error.value = "";
  try {
    const page = await takedownQueue(state.value);
    requests.value = page.requests;
    counts.value = page.counts;
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
}

async function decide(r: Takedown, action: "done" | "declined") {
  const asked = action === "done" ? "What was done? (optional)" : "Why is it declined? (optional)";
  const note = prompt(asked);
  if (note === null) return;
  busy.value = true;
  try {
    await decideTakedown(r.id, action, note.trim());
    await load();
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    busy.value = false;
  }
}

watch(state, load);
watch(allowed, (yes) => yes && !requests.value && load(), { immediate: true });
</script>

<template>
  <AdminBar v-if="user?.may_edit" :user="user" current="/admin/takedowns" />
  <article class="wide">
    <Crumbs :trail="[{ href: '/admin', label: 'Admin' }]" />
    <div class="list-head">
      <h1>Takedown requests</h1>
      <p class="muted">
        Sent from <a href="/takedown">the takedown form</a>: something that copies someone's work,
        or something taken down by mistake. Oldest first.
      </p>
    </div>
    <p v-if="!user?.may_run" class="status">This is for administrators.</p>
    <template v-else>
      <div class="kind-filter" role="group" aria-label="Show">
        <button
          v-for="s in STATES"
          :key="s.state"
          type="button"
          class="secondary small"
          :aria-pressed="state === s.state"
          @click="state = s.state"
        >
          {{ s.label }}<span class="count">{{ counts[s.state] ?? 0 }}</span>
        </button>
      </div>
      <details class="how">
        <summary>How this works</summary>
        <p>
          For a cover, open the book and choose "Neither: the drawn cover" under Covers. For
          anything else, edit or remove it on its page. Then mark the request done, and reply to
          the sender by email. Their name and email are seen only here.
        </p>
      </details>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <p v-if="!requests" class="status">Loading…</p>
      <ul v-else-if="requests.length" class="review-items takedown-list">
        <li v-for="r in requests" :key="r.id">
          <div>
            <p class="takedown-kind">
              <strong>{{ KIND_LABEL[r.kind] }}</strong>
              <span class="muted"> · {{ when(r.created_at) }}</span>
            </p>
            <p>
              From {{ r.name }},
              <a :href="`mailto:${r.email}`">{{ r.email }}</a>
              <template v-if="r.by"> (signed in as {{ r.by }})</template>
            </p>
            <p class="takedown-work">{{ r.work }}</p>
            <ul class="takedown-pages">
              <li v-for="(line, i) in lines(r.pages)" :key="i">
                <a v-if="ours(line)" :href="ours(line)!">{{ line }}</a>
                <span v-else>{{ line }}</span>
              </li>
            </ul>
            <p v-if="r.resolution" class="muted">{{ r.resolution }}</p>
          </div>
          <div v-if="r.status === 'open'" class="row-actions">
            <button type="button" class="primary small" :disabled="busy" @click="decide(r, 'done')">
              Done
            </button>
            <button
              type="button"
              class="secondary small"
              :disabled="busy"
              @click="decide(r, 'declined')"
            >
              Decline
            </button>
          </div>
        </li>
      </ul>
      <p v-else class="status">{{ state === "open" ? "Nothing waiting." : "None." }}</p>
    </template>
  </article>
</template>

<style scoped>
.takedown-list p {
  margin: 0.25rem 0;
}
.takedown-work {
  white-space: pre-line;
  overflow-wrap: anywhere;
}
.takedown-pages {
  margin: 0.25rem 0;
  padding-left: 1.25rem;
  overflow-wrap: anywhere;
}
</style>
