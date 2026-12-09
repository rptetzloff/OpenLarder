<script setup lang="ts">
import PageBand from "../components/PageBand.vue";
// Asking for something to be taken down, or put back: what the Terms'
// Copyright section asks for, as a form (routers/takedowns.py). *Ray,
// 2026-12-06: "just have an admin page/form for it".* Only administrators
// see what's sent.
import { ref } from "vue";
import { KIND_LABEL, type Kind, sendTakedown } from "../takedowns";

document.title = "Ask for something to be taken down · OpenLarder";

const kind = ref<Kind>("takedown");
const work = ref("");
const pages = ref("");
const name = ref("");
const email = ref("");
const goodFaith = ref(false);
// Never shown to people; a bot fills it in.
const website = ref("");
const sent = ref(false);
const error = ref("");
const busy = ref(false);

// Said on pressing, not by a disabled button (what's missing, by name).
function missing(): string {
  const gaps = [
    !work.value.trim() && (kind.value === "takedown" ? "what the work is" : "why it was a mistake"),
    !pages.value.trim() && "where it is on OpenLarder",
    !name.value.trim() && "your name",
    !email.value.trim() && "your email",
  ].filter(Boolean);
  if (gaps.length) return `Please say ${gaps.join(", ")}.`;
  if (!goodFaith.value) return "Please check the box by the statement at the end.";
  return "";
}

async function submit() {
  error.value = missing();
  if (error.value) return;
  busy.value = true;
  try {
    await sendTakedown({
      kind: kind.value,
      work: work.value,
      pages: pages.value,
      name: name.value,
      email: email.value,
      good_faith: true,
      website: website.value,
    });
    sent.value = true;
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <article>
    <PageBand><h1>Ask for something to be taken down</h1></PageBand>
    <p>
      If something on OpenLarder, a cover or anything else, copies your work without permission,
      say so here. If something you added was taken down and you believe that was a mistake, say
      that here too. See <a href="/terms#copyright">the Terms</a> for what happens next.
    </p>
    <p v-if="sent" class="status" role="status">
      Thanks: it's been sent, and you'll hear back by email.
    </p>
    <form v-else class="recipe-form takedown-form" novalidate @submit.prevent="submit">
      <fieldset>
        <legend>What is it about?</legend>
        <label v-for="(label, k) in KIND_LABEL" :key="k" class="check">
          <input v-model="kind" type="radio" name="takedown-kind" :value="k" />
          {{ label }}
        </label>
      </fieldset>
      <label for="takedown-work">{{
        kind === "takedown"
          ? "The work, and whose it is"
          : "What was taken down, and why it shouldn't have been"
      }}</label>
      <p id="takedown-work-help" class="help">
        {{
          kind === "takedown"
            ? "Say if you're acting for its owner."
            : "For instance, that you have the publisher's permission."
        }}
      </p>
      <textarea
        id="takedown-work"
        v-model="work"
        rows="4"
        maxlength="2000"
        aria-describedby="takedown-work-help"
      ></textarea>
      <label for="takedown-pages">Where it is on OpenLarder</label>
      <p id="takedown-pages-help" class="help">The address of each page, one a line.</p>
      <textarea
        id="takedown-pages"
        v-model="pages"
        rows="3"
        maxlength="4000"
        aria-describedby="takedown-pages-help"
        placeholder="https://openlarder.com/sources/…"
      ></textarea>
      <label for="takedown-name">Your name</label>
      <input id="takedown-name" v-model="name" maxlength="200" autocomplete="name" />
      <label for="takedown-email">Your email</label>
      <input
        id="takedown-email"
        v-model="email"
        type="email"
        maxlength="320"
        autocomplete="email"
      />
      <label class="check takedown-statement">
        <input v-model="goodFaith" type="checkbox" />
        I believe in good faith that
        {{ kind === "takedown" ? "this use isn't authorized" : "it was taken down by mistake" }},
        and what I've said is accurate.
      </label>
      <div class="visually-hidden" aria-hidden="true">
        <label for="takedown-website">Leave this empty</label>
        <input id="takedown-website" v-model="website" tabindex="-1" autocomplete="off" />
      </div>
      <p class="help">
        Only the people who run OpenLarder see your name and email, to reply to you.
        <a href="/privacy#takedowns">What's kept</a>.
      </p>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <div class="row-actions">
        <button type="submit" class="primary" :disabled="busy">
          {{ busy ? "Sending…" : "Send" }}
        </button>
      </div>
    </form>
  </article>
</template>

<style scoped>
/* A line each, as the report form's. */
.takedown-form fieldset .check {
  display: block;
  font-weight: normal;
}
.takedown-statement {
  margin-top: 0.75rem;
}
.error {
  color: var(--error);
}
</style>
