// A book drawn as a spine on a shelf (BookSpine.vue, the redesign's section
// 2.3): its size and its colors.

// Its size, from a hash of the source's id, so each book is its own and the
// same on every visit. In pixels, at desktop size; a phone draws them at 75%
// (BookSpine's CSS).
export const SPINE = { minWidth: 38, maxWidth: 64, minHeight: 196, maxHeight: 252 };

function hash(text: string, seed: number): number {
  let h = seed >>> 0;
  for (const c of text) h = Math.imul(h ^ c.charCodeAt(0), 2654435761) >>> 0;
  return h;
}

export function spineSize(id: string): { width: number; height: number } {
  const span = (lo: number, hi: number, seed: number) => lo + (hash(id, seed) % (hi - lo + 1));
  return {
    width: span(SPINE.minWidth, SPINE.maxWidth, 17),
    height: span(SPINE.minHeight, SPINE.maxHeight, 101),
  };
}

// Its colors: the cover's for the background, and for the title whichever
// of the two spine inks (App.vue's --spine-ink-dark and --spine-ink-light)
// reads better on it. A mid-tone cover reads under 4.5:1 with either, so
// the background is moved toward black or white, a step at a time, until
// the better ink reaches it; most covers aren't moved at all.
// 4.6, not 4.5: at exactly 4.5 a checker rounding the other way fails it.
const TEXT = 4.6;

function luminance(hex: string): number {
  const linear = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2];
}

function contrast(a: string, b: string): number {
  const [high, low] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (high + 0.05) / (low + 0.05);
}

function mix(hex: string, toward: number, amount: number): string {
  return (
    "#" +
    [1, 3, 5]
      .map((i) => {
        const c = parseInt(hex.slice(i, i + 2), 16);
        return Math.round(c + (toward - c) * amount)
          .toString(16)
          .padStart(2, "0");
      })
      .join("")
  );
}

// The inks, read once from the tokens so the hex lives in App.vue alone.
let inks: { dark: string; light: string } | null = null;
function readInks() {
  if (!inks) {
    const css = getComputedStyle(document.documentElement);
    inks = {
      dark: css.getPropertyValue("--spine-ink-dark").trim(),
      light: css.getPropertyValue("--spine-ink-light").trim(),
    };
  }
  return inks;
}

export function spineColors(cover: string): { background: string; ink: "dark" | "light" } {
  const { dark, light } = readInks();
  if (!/^#[0-9a-f]{6}$/i.test(dark) || !/^#[0-9a-f]{6}$/i.test(light)) {
    return { background: cover, ink: "light" };
  }
  const ink = contrast(cover, dark) >= contrast(cover, light) ? "dark" : "light";
  // Dark ink wants a lighter background, light ink a darker one.
  const toward = ink === "dark" ? 255 : 0;
  const against = ink === "dark" ? dark : light;
  let background = cover;
  for (let step = 1; step <= 20 && contrast(background, against) < TEXT; step++) {
    background = mix(cover, toward, step * 0.05);
  }
  return { background, ink };
}
