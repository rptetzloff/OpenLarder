// The books checked for your shelf on Sources and in search
// (ShelfChooseBar.vue), kept in this tab while it's open: a reload, or
// going to another page and back, keeps them (TODO.md: they were lost).
// Both pages share them, so a batch can be gathered from either.
//
// sessionStorage, not localStorage (*Claude's choice*): it goes when the tab
// is closed, so a list half gathered isn't found days later, and it isn't
// shared between tabs, as the page's own list wasn't. Kept under the
// signed-in person's id, so someone else signing in on the tab doesn't
// find them; only book ids, which say nothing without the account.
import { type Ref, ref, watch } from "vue";
import type { Me } from "./me";
import { MAX_TICKED } from "./shelf";

const PREFIX = "openlarder.checked-books.";
// Twice what can be sent at once: the bar says to uncheck the rest.
const KEPT = MAX_TICKED * 2;

function read(key: string): string[] {
  try {
    const ids = JSON.parse(sessionStorage.getItem(key) ?? "[]");
    return Array.isArray(ids) ? ids.filter((i): i is string => typeof i === "string").slice(0, KEPT) : [];
  } catch {
    return [];
  }
}

export function keptTicks(user: () => Me | null | undefined): {
  choosing: Ref<boolean>;
  ticked: Ref<string[]>;
} {
  const choosing = ref(false);
  const ticked = ref<string[]>([]);
  let key: string | null = null;
  watch(
    () => user()?.id,
    (id) => {
      key = id ? PREFIX + id : null;
      ticked.value = key ? read(key) : [];
      // Books checked before: the bar is back, to add them.
      if (ticked.value.length) choosing.value = true;
    },
    { immediate: true },
  );
  watch(
    ticked,
    (ids) => {
      if (!key) return;
      try {
        if (ids.length) sessionStorage.setItem(key, JSON.stringify(ids.slice(0, KEPT)));
        else sessionStorage.removeItem(key);
      } catch {
        // Storage full or refused: the page's list still works, unkept.
      }
    },
    { deep: true },
  );
  return { choosing, ticked };
}
