import { onBeforeUnmount, ref, type Ref } from "vue";

// Whether the window matches a media query, kept up to date. For what CSS
// can't do alone: putting a page's parts in another order in the document
// itself, so that Tab and a screen reader meet them in the order they're
// seen (CSS `order` moves only the picture).
export function useMedia(media: string): Ref<boolean> {
  const query = window.matchMedia(media);
  const matches = ref(query.matches);
  const update = () => (matches.value = query.matches);
  query.addEventListener("change", update);
  onBeforeUnmount(() => query.removeEventListener("change", update));
  return matches;
}

// Whether the window is a phone's width: 40rem and under, the breakpoint
// the stylesheets use.
export function useNarrow(): Ref<boolean> {
  return useMedia("(max-width: 40rem)");
}
