// Accessibility check: every kind of page, as the built app serves it, run
// through axe-core's WCAG 2.1 A and AA rules (contrast among them) in the
// light and dark themes, and checked for sideways scrolling on a phone: 360px
// wide, a touch screen, with a word of sixty letters in what people typed.
// Ray, 2026-11-08: "make sure we're passing accessibility checks, contrast,
// etc. along the way".
//
// It adds what it looks at through the API, as the people users.sql plants,
// so run it against a throwaway database only, with
// OPENLARDER_ARCHIVE_WEB_PAGES=false so web recipes ask the Internet Archive
// for nothing. It answers for cover pictures itself, so Open Library is asked
// for none either:
//
// A page also fails for breaking an ordinary word in two, which is what
// something squeezed does now that any word may break (BROKEN_WORDS).
//
//   psql "$DATABASE" -f a11y/users.sql
//   node a11y/check.mjs                 # A11Y_BASE, CHROME, A11Y_WORKERS to override
//
// Four browsers look at pages at once (fewer on a machine with fewer
// processors), each its own Chrome with its own cookies, and each looks at a
// page as soon as it has stopped (settle). Ray, 2026-11-14: "is there a way
// we can speed up tests?" It was one browser waiting at least 1.25s for
// every view: nine of the ten minutes it took.
//
// What axe can't judge (whether wording is clear, whether focus order makes
// sense, how a screen reader actually sounds) still needs a person.

import { spawn } from "node:child_process";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { availableParallelism, tmpdir } from "node:os";
import { join } from "node:path";

const BASE = process.env.A11Y_BASE ?? "http://localhost:8000";
const CHROME =
  process.env.CHROME ??
  (process.platform === "win32"
    ? "C:/Program Files/Google/Chrome/Application/chrome.exe"
    : "/usr/bin/google-chrome");
const TOKENS = {
  admin: "a11y-check-token-admin-0123456789abcdef",
  cook: "a11y-check-token-cook-0123456789abcdef",
  // Signed in, with no name chosen yet: only the welcome page is theirs.
  new: "a11y-check-token-new-0123456789abcdef",
};
// Sessions of Cy's that a view ends for real, by signing out (how.leaving):
// one for each view that does, so the one the rest use is left alone
// (users.sql).
const LEAVING = (theme, width) => `a11y-check-token-leaving-${theme}-${width}-0123456789abcdef`;
const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"];
const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const WORKERS = Math.max(1, Number(process.env.A11Y_WORKERS) || Math.min(4, availableParallelism()));
// The phone the layout is checked on (Ray's round 4 list, A4, 2026-11-14):
// 360px, the narrowest of the three widths the overflow was measured at, and
// a touch screen, because the rating's spoons are 44px wide only for a finger
// (pointer: coarse). At 390px with a mouse, as this was until then, a recipe's
// page passed while it was 24px too wide on a 384px phone.
const PHONE = 360;
// Between a phone and a desktop (Ray's round 5 list, item 2, 2026-11-15): a
// tablet, a small laptop window, a phone held sideways. Nothing looked
// there, and an ingredient's table, the flags, Buy-link clicks and the
// signed-in header were all too wide or squeezed somewhere from 640px to
// 1100px. Layout only, in one theme (a page is as wide in the dark), and
// signed in, since the header with a name in it is the widest: Cy's name
// is thirty-two letters. A small tablet, a large one and a small laptop,
// which are the list's three; 900px, the first step past 56rem, where the
// tables come back with the least room they will ever have (a sweep of
// every 20px found three pages the other three widths passed, nearly all
// of it from 900px to 960px); and 996px, the first past 62rem, where the
// header's full row does, since it has five sections.
// A11Y_BETWEEN=640,660,… looks at others, for a sweep.
const BETWEEN = process.env.A11Y_BETWEEN?.split(",").map(Number) ?? [700, 820, 900, 996, 1024];
// One word of sixty letters, which nothing but the page can break: what
// anyone may type as a title, a name or a note. (The dish in Aristophanes'
// Assemblywomen, cut short.) users.sql gives Cy a name of the same kind.
const LONG = "Lopadotemachoselachogaleokranioleipsanodrimhypotrimmatosilph";
// The words a page has broken in two. The long word breaks where it must
// because every word may (App.vue: overflow-wrap), and the cost of that is
// that something squeezed no longer runs over, where the layout check would
// see it; it breaks its words instead, "Inherited" into three lines of three
// letters. So an ordinary word, of up to twenty-five letters, in two pieces
// is a problem. Not on a drawn cover, whose title is fitted to it.
const BROKEN_WORDS = `(() => {
  const name = (e) => e.tagName.toLowerCase() + (typeof e.className === "string" && e.className ? "." + e.className.trim().split(/\\s+/).join(".") : "");
  const broken = new Set();
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const range = document.createRange();
  for (let n; (n = walker.nextNode()); ) {
    const el = n.parentElement;
    if (!el || el.closest(".cover-blank, .visually-hidden, script, style")) continue;
    if (getComputedStyle(el).visibility === "hidden") continue;
    const runs = /\\S+/g;
    for (let run; (run = runs.exec(n.data)); ) {
      if (run[0].length > 25) continue;
      // A run may break at a hyphen or a slash; each word between them may not.
      const words = /[\\p{L}\\p{N}][\\p{L}\\p{N}'’.,:]*/gu;
      for (let word; (word = words.exec(run[0])); ) {
        if (word[0].length < 2) continue;
        range.setStart(n, run.index + word.index);
        range.setEnd(n, run.index + word.index + word[0].length);
        const lines = [...range.getClientRects()].filter((r) => r.width > 0);
        if (lines.length > 1 && Math.abs(lines[0].top - lines[lines.length - 1].top) > 2)
          broken.add('"' + word[0] + '" (' + name(el) + " in " + name(el.parentElement) + ")");
      }
    }
  }
  return [...broken].slice(0, 5);
})()`;
// A table's cells that are squeezed: narrower than 6rem and holding more
// than three lines (Ray's round 5 list, 2e). A column can be left almost no
// room and still not run over, now that any word may break: an ingredient's
// Source column was 71px at 820px, with a book's title down six lines of it.
// Lines are counted by where the text's boxes sit, so two sizes of text on
// one line are one line.
const SQUEEZED_CELLS = `(() => {
  const rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
  const squeezed = [];
  const range = document.createRange();
  for (const cell of document.querySelectorAll("td, th")) {
    const box = cell.getBoundingClientRect();
    if (box.width === 0 || box.width >= 6 * rem) continue;
    range.selectNodeContents(cell);
    const boxes = [...range.getClientRects()].filter((r) => r.width > 0 && r.height > 0).sort((a, b) => a.top - b.top);
    let lines = 0;
    let bottom = -Infinity;
    for (const r of boxes) {
      if (r.top >= bottom - 1) lines++;
      bottom = Math.max(bottom, r.bottom);
    }
    if (lines > 3)
      squeezed.push(JSON.stringify(cell.textContent.trim().replace(/\\s+/g, " ").slice(0, 40)) + " is " + lines + " lines in a cell " + Math.round(box.width) + "px wide");
  }
  return squeezed.slice(0, 5);
})()`;
// A cover's picture, two pixels by three, for the one book users.sql gives a
// cover that arrives.
const COVER =
  "iVBORw0KGgoAAAANSUhEUgAAAAIAAAADCAIAAAA2iEnWAAAAEElEQVR42mPY6qUDRAwoFABM4AcD1RnCuAAAAABJRU5ErkJggg==";
// A source's page and an author's have their Top rated, which a change to
// what it waits for could quietly take out of the check.
// ~~A recipe in a list has its source's cover beside it: the picture, or a
// block of the colour its drawn cover has (Ray's round 5 list, item 3,
// 2026-11-15).~~ Saved recipes was the last list with them, and has the
// bar now.
// Search shows each recipe's source as its cover's color, a bar, not a
// thumbnail (Ray, 2026-12-08: "Color bar only", the redesign spec's 2.4);
// so do Saved recipes and its notes.
const COLOR_BARS = `(() => {
  const rows = [...document.querySelectorAll(".index-list .index-row")];
  if (!rows.length) return "The page lists no recipes";
  if (document.querySelector(".index-list img")) return "A recipe in the results has a picture beside it, not its cover's color";
  const page = getComputedStyle(document.body).backgroundColor;
  for (const row of rows) {
    const bar = row.querySelector(".index-bar");
    const colour = bar ? getComputedStyle(bar).backgroundColor : "";
    if (!bar?.style.getPropertyValue("--cover") || colour === page || colour === "rgba(0, 0, 0, 0)")
      return "A recipe has no cover color beside it (" + colour + ")";
  }
  return "";
})()`;
// The home page (HomePage.vue): a shelf of spines, each a link named
// "Title, by …", the search a plain form to /search, and the day's example
// recipe as an index row.
const HOME_EXAMPLE = `(() => {
  const spines = [...document.querySelectorAll(".shelf a.spine")];
  if (!spines.length) return "The home page has no shelf of spines";
  const unnamed = spines.find((a) => !a.getAttribute("aria-label")?.startsWith(a.textContent.trim()));
  if (unnamed) return "A spine's name doesn't start with its title: " + unnamed.getAttribute("aria-label");
  const form = document.querySelector("form.home-search");
  if (form?.getAttribute("action") !== "/search" || !form.querySelector("input[name=q]"))
    return "The home page's search isn't a form to /search";
  if (!document.querySelector(".get-back .index-list .index-row")) return "No example recipe under What you get back";
  return "";
})()`;
// The live index (LiveIndex.vue; Ray's redesign spec, 2026-12-08, its 2.7):
// typing in the box opens an index under it, a listbox of groups, each named
// by its head term with the letters typed marked. The keys alone work it:
// Down and Up mark an entry, Escape closes it and keeps the text. The count
// is said once, after the typing stops. On a desktop it's a panel no wider
// than 760px in two columns; on a phone it fills the screen in one, the box
// at the top beside Cancel, each entry's book under it. It's left open, an
// entry marked, for the checks that follow. `more`: where the last entry
// under `term` leads, for an ingredient's or a source's.
const LIVE_INDEX = (box, typed, term, more) => `(async () => {
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const typed = ${JSON.stringify(typed)};
  const input = document.getElementById(${JSON.stringify(box)});
  if (input?.getAttribute("role") !== "combobox") return "The search box isn't a combobox";
  if (input.getAttribute("aria-expanded") !== "false") return "The index is said to be open before anything is typed";
  input.focus();
  input.value = typed;
  input.dispatchEvent(new Event("input", { bubbles: true }));
  const list = () => document.getElementById(input.getAttribute("aria-controls") ?? "-");
  for (let i = 0; i < 80 && !list(); i++) await wait(100);
  if (!list()) return "Typing “" + typed + "” in the box opens no index";
  if (list().getAttribute("role") !== "listbox" || input.getAttribute("aria-expanded") !== "true")
    return "The index isn't a listbox the box says is open";
  const panel = list().closest(".live-panel");
  const count = /^(\\d[\\d,]*) entr(y|ies) match(es)? “(.*)”$/.exec(words(panel.querySelector(".live-count span")));
  if (count?.[4] !== typed) return "The index's count reads “" + words(panel.querySelector(".live-count span")) + "”";
  if (panel.querySelector(".live-count a")?.getAttribute("href") !== "/search?q=" + encodeURIComponent(typed))
    return "See them all doesn't lead to the search for what was typed";
  const groups = [...list().children];
  const heads = [];
  for (const g of groups) {
    const head = words(document.getElementById(g.getAttribute("aria-labelledby") ?? "-"));
    if (g.getAttribute("role") !== "group" || !head) return "A group of the index has no name";
    if (!g.querySelector('[role="option"]')) return "“" + head + "” has no entries";
    heads.push(head);
  }
  const at = heads.indexOf(${JSON.stringify(term)});
  if (at === -1) return "The index for “" + typed + "” has “" + heads.join(" | ") + "”, without “" + ${JSON.stringify(term)} + "”";
  const marks = [...list().querySelectorAll(".live-term mark")].map((m) => m.textContent.toLowerCase());
  if (marks.length !== groups.length || marks.some((m) => m !== typed)) return "The letters typed aren't marked in every head term: " + marks.join(" | ");
  const options = [...list().querySelectorAll('[role="option"]')];
  const stray = options.find((o) => !/^\\/(recipes|sources|ingredients)\\/[0-9a-f-]{36}$/.test(o.getAttribute("href")));
  if (stray) return "An entry leads to " + stray.getAttribute("href");
  const last = [...groups[at].querySelectorAll('[role="option"]')].at(-1);
  const wanted = ${JSON.stringify(more ?? "/recipes/")};
  if (!last.getAttribute("href").startsWith(wanted)) return "The last entry under “" + heads[at] + "” leads to " + last.getAttribute("href") + ", not " + wanted;
  const entry = options.find((o) => o.querySelector(".live-page"));
  if (!entry || !/, .+, page \\S+$/.test(words(entry))) return "An entry reads “" + words(entry) + "”, not its label, its book and its page";
  // What's said: the count, once the typing has stopped.
  const said = () => words(input.closest(".live-index").querySelector('[role="status"]'));
  for (let i = 0; i < 30 && !said(); i++) await wait(100);
  if (said() !== count[1] + (count[1] === "1" ? " entry" : " entries")) return "The count is said as “" + said() + "”";
  // The keys.
  const key = async (k) => {
    input.dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true }));
    await wait(50);
  };
  const marked = () => document.getElementById(input.getAttribute("aria-activedescendant") ?? "-");
  if (marked()) return "An entry is marked before a key is pressed";
  await key("ArrowDown");
  if (marked() !== options[0] || options[0].getAttribute("aria-selected") !== "true") return "Down doesn't mark the first entry";
  await key("ArrowUp");
  if (marked() !== options.at(-1) || options[0].getAttribute("aria-selected") !== "false") return "Up from the first entry doesn't mark the last";
  await key("Escape");
  if (list() || input.getAttribute("aria-expanded") !== "false") return "Escape doesn't close the index";
  if (input.value !== typed) return "Escape emptied the box";
  await key("ArrowDown");
  await key("ArrowDown");
  if (!list() || marked() !== list().querySelector('[role="option"]')) return "Down doesn't open the index again and mark its first entry";
  // Where it is.
  const root = input.closest(".live-index");
  const shown = list().closest(".live-panel").getBoundingClientRect();
  const box = input.getBoundingClientRect();
  const lefts = new Set([...list().children].map((g) => Math.round(g.getBoundingClientRect().left)));
  if (innerWidth < 640) {
    const whole = root.getBoundingClientRect();
    if (whole.top > 0 || whole.left > 0 || whole.right < innerWidth || whole.bottom < innerHeight) return "On a phone the index doesn't fill the screen";
    if (box.top > 24) return "On a phone the box isn't at the top of the screen: " + Math.round(box.top) + "px down";
    const cancel = [...root.querySelectorAll("button")].find((b) => words(b) === "Cancel");
    if (!cancel || cancel.getBoundingClientRect().left < box.right) return "On a phone there's no Cancel beside the box";
    if (lefts.size !== 1) return "On a phone the index is in " + lefts.size + " columns";
    const e = list().querySelector('[role="option"]:has(.live-book)');
    if (e.querySelector(".live-book").getBoundingClientRect().top < e.querySelector(".live-label").getBoundingClientRect().bottom - 1)
      return "On a phone an entry's book isn't on a line under it";
  } else {
    if (shown.width > 760.5) return "The index's panel is " + Math.round(shown.width) + "px wide";
    if (shown.top < box.bottom || Math.abs(shown.left - box.left) > 1) return "The index's panel isn't under the box";
    if (groups.length > 1 && lefts.size !== 2) return "The index's " + groups.length + " groups are in " + lefts.size + " columns, not two";
    const open = list().closest(".live-panel");
    if (!words(open).includes("Arrow keys move through entries. Enter opens one.")) return "The panel doesn't say how the keys work";
    // Its foot, where what's under the box on the page would show through.
    open.scrollIntoView({ block: "end" });
    const foot = open.getBoundingClientRect();
    const under = document.elementFromPoint(foot.left + foot.width / 2, foot.bottom - 8);
    if (!open.contains(under)) return "Something on the page is drawn over the index's panel: " + (under?.className || under?.tagName);
  }
  return "";
})()`;
// Choosing the first spine selects it (Shelf.vue): the first press doesn't
// open it.
const CHOOSE_SPINE = `document.querySelector(".shelf a.spine")?.click()`;
const SPINE_CHOSEN = `(() => {
  if (location.pathname !== "/") return "Choosing a spine opened it at once: " + location.pathname;
  const spine = document.querySelector(".shelf a.spine");
  if (!spine?.classList.contains("selected")) return "The spine chosen isn't selected";
  const card = document.querySelector(".shelf-card");
  if (!card?.querySelector("a.shelf-card-open")) return "No card for the chosen book";
  if (card.getBoundingClientRect().top < document.querySelector(".shelf .board").getBoundingClientRect().bottom - 1)
    return "On a phone the card isn't under the shelf";
  return "";
})()`;
// An index row (IndexRow.vue): its title, dots and page number one link,
// the number on the title's last line however many lines it wraps to, and
// read as "page 142"; with no page, no dots and no number.
const INDEX_ROWS = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const rows = [...document.querySelectorAll(".index-list .index-row")];
  if (!rows.length) return "The list has no index rows";
  let numbered = 0;
  for (const row of rows) {
    const link = row.querySelector("a.index-link");
    const title = link?.querySelector(".index-title");
    const dots = link?.querySelector(".index-dots");
    const number = link?.querySelector(".index-page");
    if (!title) return "A row's title isn't inside its link";
    if (!!dots !== !!number) return "“" + words(title) + "” has dots without a number, or a number without dots";
    if (!number) continue;
    numbered++;
    if (!/^, page \\S/.test(words(number))) return "“" + words(title) + "”'s number reads “" + words(number) + "”, not “, page …”";
    const last = [...title.getClientRects()].at(-1);
    const r = number.getBoundingClientRect();
    if (Math.abs(r.bottom - last.bottom) > 6) return "“" + words(title).slice(0, 30) + "”'s page number isn't on the title's last line (" + Math.round(r.bottom - last.bottom) + "px)";
    if (dots.getBoundingClientRect().width < 8) return "“" + words(title).slice(0, 30) + "” has no room for its dots";
  }
  return numbered ? "" : "No row in the list has a page number";
})()`;
// An author's page (the redesign's 3.6). The band counts what's indexed.
// Their books stand as covers while they fit side by side (six on a
// desktop, three on a phone) and as spines past that, with every title
// listed once either way: a cover is a picture, not a second link to hear.
// Top rated is an index, each row with its source's color and its rating.
// Beside those: a link of theirs, and what they cook with most, each a
// search for it in their sources.
const AUTHOR_PAGE = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const said = words(document.querySelector(".page-band .band-title .status"));
  if (!/^\\d+ books? and \\d+ recipes? indexed$/.test(said)) return "The band says “" + said + "”";
  const count = Number(said.split(" ")[0]);
  const heading = words(document.getElementById("author-sources-title"));
  if (heading !== said.split(" and ")[0]) return "The books' heading reads “" + heading + "”";
  const listed = document.querySelectorAll('.author-books a[href^="/sources/"]').length;
  if (listed !== count) return listed + " of the " + count + " books are listed";
  const covers = [...document.querySelectorAll(".author-covers a")];
  const spines = document.querySelectorAll(".author-shelf .spine").length;
  const fits = innerWidth <= 640 ? 3 : innerWidth >= 1152 ? 6 : 4;
  if (count <= fits ? covers.length !== count || spines > 0 : spines !== count || covers.length > 0) return count + " books are drawn as " + covers.length + " covers and " + spines + " spines at " + innerWidth + "px";
  if (covers.some((a) => a.getAttribute("aria-hidden") !== "true" || a.tabIndex !== -1)) return "A cover is a second link to its book";
  if (covers.some((a) => a.getBoundingClientRect().width < 90)) return "A cover is under 90px wide";
  const rated = [...document.querySelectorAll("#top-rated-title")].length ? [...document.querySelectorAll(".author-rated .index-row")] : [];
  if (!rated.length) return "Top rated isn't shown";
  for (const li of rated) {
    if (!li.querySelector(".index-bar")) return "A top rated recipe has no color bar";
    if (!li.querySelector('.index-where a[href^="/sources/"]')) return "A top rated recipe doesn't say its source";
    if (!/ · \\d(\\.\\d)? of 5 spoons, from \\d+ ratings?$/.test(words(li.querySelector(".index-where")))) return "A top rated recipe reads “" + words(li.querySelector(".index-where")) + "”";
  }
  const links = [...document.querySelectorAll(".author-about .author-links a")].map(words);
  if (!links.includes("Ann's site")) return "About lists “" + links.join(" | ") + "”";
  const chips = [...document.querySelectorAll(".cooks-with .band-chips a")];
  if (!chips.length || chips.length > 6) return "Cooks most with names " + chips.length + " ingredients";
  const wrong = chips.find((a) => !/^\\/search\\?i=[0-9a-f-]{36}(&source=[0-9a-f-]{36})+$/.test(a.getAttribute("href")));
  if (wrong) return "“" + words(wrong) + "” leads to " + wrong.getAttribute("href");
  if ((chips[0].getAttribute("href").match(/&source=/g) ?? []).length !== count) return "An ingredient's search isn't in all " + count + " books";
  const small = chips.find((a) => a.getBoundingClientRect().height < 44);
  if (small) return "“" + words(small) + "” is " + Math.round(small.getBoundingClientRect().height) + "px to tap";
  return "";
})()`;
// A source's page has it as an order its recipes can be put in (the
// redesign's 3.4), offered once it has a top rated: chosen, the first
// recipe is a rated one and says so.
const CHOOSE_TOP_RATED = `(() => {
  const order = document.getElementById("recipe-order");
  order.value = "rated";
  order.dispatchEvent(new Event("change", { bubbles: true }));
})()`;
const TOP_RATED_FIRST = `(() => {
  if (document.getElementById("recipe-order")?.value !== "rated") return "The source's recipes can't be put in Top rated order";
  const first = document.querySelector(".source-recipes .index-row .index-where");
  return /of 5 spoons, from \\d+ rating/.test(first?.textContent ?? "") ? "" : "In Top rated order the first recipe doesn't say its rating";
})()`;
// The privacy page as it reads with ad clicks kept (adclicks.py), which is
// how the check's site runs: the longer page, with a section, a cookie and
// two sentences the other hasn't. Without this, a run with the setting
// left off would look at the shorter page and say nothing.
const AD_PRIVACY = `(() => {
  const section = document.querySelector("#from-an-ad");
  if (!section) return "The privacy page doesn't say what's kept from an ad click: is OPENLARDER_AD_CLICKS set?";
  const cookies = [...document.querySelectorAll("li code")].map((c) => c.textContent);
  return cookies.includes("ol_ad_click") ? "" : "The privacy page's cookies don't list ol_ad_click";
})()`;
// A book Cy wants (routers/shelf.py): "I want this book" is pressed on its
// page. Its shops are before its recipes where the page is one column, in
// the document itself, and beside them on a wide screen: for any book,
// since the redesign (they were first only for a wanted one). And his
// shelf, and Ada's view of it, have what he wants under what he has.
const WANTED_BOOK = `(() => {
  const want = [...document.querySelectorAll(".shelf-pills button")].find((b) => b.textContent.trim() === "I want this book");
  if (!want) return "There's no “I want this book” on the book's page";
  if (want.getAttribute("aria-pressed") !== "true") return "“I want this book” isn't pressed for a book that's wanted";
  const buy = document.querySelector(".source-buy");
  if (!buy) return "The wanted book has no shops to buy it from";
  const stacked = !matchMedia("(min-width: 56rem)").matches;
  const first = !!buy.closest("#source-buy-first");
  if (stacked && !first) return "In one column the book's shops aren't before its recipes";
  if (!stacked && first) return "On a wide screen the book's shops have left the recipes' side";
  if (stacked && !(buy.compareDocumentPosition(document.querySelector(".source-recipes")) & Node.DOCUMENT_POSITION_FOLLOWING))
    return "The book's shops aren't before its recipes in the document";
  return "";
})()`;
// A link to a shop is an outline button, on a recipe's page and a book's
// alike (Ray's round 5 list, item 7, 2026-11-15: a book's were dark bars,
// and the two pages disagreed).
const BUY_OUTLINED = `(() => {
  const links = [...document.querySelectorAll("main a.buy-button")].filter((a) => a.getClientRects().length);
  if (!links.length) return "The page has no links to shops";
  const token = (name) => {
    const probe = document.createElement("span");
    probe.style.color = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    document.body.append(probe);
    const colour = getComputedStyle(probe).color;
    probe.remove();
    return colour;
  };
  for (const link of links) {
    const style = getComputedStyle(link);
    if (style.backgroundColor !== token("--surface") || style.color !== token("--fg") || style.borderTopWidth !== "1px" || style.borderTopColor !== token("--border"))
      return "The link to " + link.textContent.trim() + " isn't an outline button: " + style.backgroundColor + " with a " + style.borderTopWidth + " border";
    if (link.getBoundingClientRect().height < 44) return "The link to " + link.textContent.trim() + " is under 44px tall";
  }
  return "";
})()`;
// And on a book's page they are under a heading for each format, each only
// its shop's name, and named in full for a screen reader: "Print" on a
// button read as printing the page. Two to a row on a phone, where the box
// is the screen's width, and one to a row beside the cover.
const BUY_BY = (where) => `(() => {
  const box = document.querySelector(${JSON.stringify(where)});
  if (!box) return "The book has no shops to buy it from";
  const said = { "Print book": "print book", "Ebook": "ebook" };
  const heads = [...box.querySelectorAll("h3")];
  if (!heads.length) return "The book's shops aren't under a heading for their format";
  let links = 0;
  for (const head of heads) {
    const format = said[head.textContent.trim()];
    if (!format) return "The book's shops are under a heading that says " + JSON.stringify(head.textContent.trim());
    const shops = [...(head.nextElementSibling?.querySelectorAll("a.buy-button") ?? [])];
    if (!shops.length) return "The heading " + JSON.stringify(head.textContent.trim()) + " has no shop under it";
    links += shops.length;
    const wrong = shops.find((a) => a.getAttribute("aria-label") !== "Buy the " + format + " at " + a.textContent.trim());
    if (wrong) return "The link to " + wrong.textContent.trim() + " is named " + JSON.stringify(wrong.getAttribute("aria-label"));
    if (shops.length > 1) {
      const beside = Math.abs(shops[0].getBoundingClientRect().top - shops[1].getBoundingClientRect().top) < 2;
      const narrow = matchMedia("(max-width: 40rem)").matches;
      if (narrow && !beside) return "On a phone the book's shops aren't two to a row";
    }
  }
  if (links !== box.querySelectorAll("a.buy-button").length) return "A link to a shop isn't under a format's heading";
  if (![...box.querySelectorAll(".buy-note a")].some((a) => a.textContent.trim() === "How this works")) return "The book's shops don't say how the links work";
  return "";
})()`;
// On a phone a recipe's first ingredient is within one screen of the top
// (the redesign's acceptance checks), for someone signed out and a recipe
// that needs nothing special: the band, the rating and "You need" are all
// that come before it.
const FIRST_INGREDIENT_SEEN = `(() => {
  const head = [...document.querySelectorAll("section.recipe-section h2")].find((h) => h.textContent.includes("Goes in it"));
  const row = head?.closest("section").querySelector(".ingredient-rows li");
  if (!row) return "The recipe lists nothing under Goes in it";
  const foot = Math.round(row.getBoundingClientRect().bottom + scrollY);
  return foot <= innerHeight ? "" : "The first ingredient ends " + foot + "px down a screen " + innerHeight + "px tall";
})()`;
const BUY_BY_FORMAT = BUY_BY(".source-buy");
// A recipe's page has them in its sidebar, "Get the book", the same way.
const RECIPE_BUY = BUY_BY(".recipe-buy");
// A book's page (the redesign's 3.4). Its cover hangs 70px below the band
// on a desktop and is inside it on a phone; only the edition's line is
// beside the cover's foot, and nothing under the band runs into it. Its
// recipes are index rows under their chapters, in the book's order, two
// columns on a desktop and one on a phone, each 44px to tap; one with no
// chapter is under "Other recipes". And what the book asks for is counted.
const BOOK_BAND = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const band = document.querySelector(".page-band");
  const cover = band?.querySelector(".book-cover")?.getBoundingClientRect();
  if (!cover?.height) return "The band has no cover";
  const hangs = Math.round(cover.bottom - band.getBoundingClientRect().bottom);
  const wide = matchMedia("(min-width: 56rem)").matches;
  if (wide ? hangs !== 70 : hangs > 0) return "The cover's foot is " + hangs + "px below the band's";
  for (const part of [".synopsis", ".source-tools", ".source-recipes", ".source-aside"]) {
    const box = document.querySelector(part)?.getBoundingClientRect();
    if (box && box.top < cover.bottom - 1 && box.left < cover.right - 1) return part + " runs into the cover";
  }
  const line = document.querySelector(".edition-line")?.getBoundingClientRect();
  if (!line) return "The book has no edition's line under the band";
  if (wide && line.left < cover.right) return "The edition's line is under the cover";
  const heads = [...document.querySelectorAll(".source-recipes h3.chapter-name")].map(words);
  if (heads.filter((h) => h !== "Other recipes").join(" | ") !== "Basics | Breads | Soups") return "The recipes are under “" + heads.join(" | ") + "”";
  const rows = [...document.querySelectorAll(".source-recipes .index-row a.index-link")];
  if (!rows.length) return "The book's recipes aren't index rows";
  if (rows.some((a) => !a.closest(".recipe-group.named"))) return "A recipe is under no heading, in a book with chapters";
  const low = rows.find((a) => a.getBoundingClientRect().height < 44);
  if (low) return "“" + words(low) + "” is " + Math.round(low.getBoundingClientRect().height) + "px to tap";
  const columns = new Set(rows.map((a) => Math.round(a.getBoundingClientRect().left))).size;
  if (columns !== (wide ? 2 : 1)) return "The recipes are in " + columns + " columns";
  const asks = [...document.querySelectorAll(".asks-for .asks-rows li")].map(words);
  if (!/^Nothing special: \\d+ recipes?$/.test(asks[0] ?? "")) return "What it asks for begins “" + asks[0] + "”";
  if (asks.length < 2) return "What it asks for lists no equipment";
  return "";
})()`;
// On a phone a book's recipes start within two screens of the top (the
// redesign's acceptance checks), for someone signed out.
const RECIPES_WITHIN_TWO = `(() => {
  const list = document.querySelector(".source-recipes");
  if (!list) return "The source has no list of recipes";
  const top = Math.round(list.getBoundingClientRect().top + scrollY);
  return top <= 2 * innerHeight ? "" : "The recipes start " + top + "px down a screen " + innerHeight + "px tall";
})()`;
// A recipe's page (the redesign's 3.2): on the band, where to find it,
// its page the largest words there after the title; a book's cover, hanging
// below the band on a desktop and inside it on a phone; and in the sidebar
// more from the same book, as index rows, with a link to them all.
const RECIPE_BAND = (place) => `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const band = document.querySelector(".page-band");
  const find = band?.querySelector("section.find-it");
  if (!find) return "Where to find the recipe isn't on the band";
  const said = words(find.querySelector(".find-place"));
  if (said !== ${JSON.stringify(place)}) return "The band says it's at “" + said + "”, not “${place}”";
  const size = (e) => parseFloat(getComputedStyle(e).fontSize);
  const larger = [...find.querySelectorAll("p")].find((p) => size(p) > size(find.querySelector(".find-place")));
  if (larger) return "“" + words(larger) + "” is larger than the page number";
  const cover = find.querySelector(".find-cover")?.getBoundingClientRect();
  if (!cover?.height) return "The band has no cover";
  const hangs = Math.round(cover.bottom - band.getBoundingClientRect().bottom);
  const narrow = matchMedia("(max-width: 55.99rem)").matches;
  if (narrow ? hangs > 0 : hangs !== 34) return "The cover's foot is " + hangs + "px below the band's";
  const next = band.nextElementSibling?.getBoundingClientRect();
  if (next && next.top < cover.bottom - 1) return "What follows the band starts under the cover";
  const more = document.querySelector(".more-from");
  const rows = [...(more?.querySelectorAll(".index-row a.index-link") ?? [])];
  if (!rows.length) return "The sidebar has no more from this book";
  const low = rows.find((a) => a.getBoundingClientRect().height < 44);
  if (low) return "“" + words(low) + "” is " + Math.round(low.getBoundingClientRect().height) + "px to tap";
  if (!/^All \\d+ recipes$/.test(words(more.querySelector("p a")))) return "More from this book ends “" + words(more.querySelector("p")) + "”";
  return "";
})()`;
// Your shelf, Your larder and Saved recipes (Ray's round 5 list, item 8,
// 2026-11-15): one sentence under the heading, who can see it, and how the
// page works folded under it. Closed where there's something on the page;
// open where there's nothing, which is when it's wanted. foot: on Your
// shelves and Saved recipes both are under the list since the redesign,
// whose band says what the page holds (its spec's 3.7 and 3.8).
const HOW_FOLDED = (open, foot = false) => `(() => {
  const intro = document.querySelector(${JSON.stringify(foot ? "main .yours-foot .foot-note" : "main .page-band .band-title > p")});
  const how = document.querySelector(${JSON.stringify(foot ? "main .yours-foot .foot-note + details.how" : "main .page-band + details.how")});
  if (!intro) return "The page has no sentence saying who sees it";
  if (!how) return "The page has no “How this works” after that sentence";
  if (${foot} && !document.querySelector("main .page-band .band-title > p")?.textContent.trim()) return "The band has no line under its heading";
  const words = intro.textContent.trim();
  if (!words.startsWith("Only you see") || words.split(". ").length > 1)
    return "Under the heading isn't the one sentence, who can see it: " + JSON.stringify(words.slice(0, 60));
  if (how.querySelector("summary").textContent.trim() !== "How this works") return "The folded part isn't called “How this works”";
  if (!how.querySelector("p")?.textContent.trim()) return "“How this works” has nothing in it";
  if (how.open !== ${open}) return "“How this works” is " + (how.open ? "open" : "closed") + ${JSON.stringify(open ? " on a page with nothing on it" : " on a page with something on it")};
  // On a phone its row is 44px to tap, in space it takes back from the
  // sentence above and the row below (Ray, 2026-11-15: "a little less
  // padding"): neither may be inside it.
  if (innerWidth < 640) {
    const row = how.querySelector("summary").getBoundingClientRect();
    if (row.height < 44) return "“How this works” is " + Math.round(row.height) + "px to tap on a phone, under 44px";
    if (intro.getBoundingClientRect().bottom > row.top) return "“How this works” is over the sentence above it";
    const after = (how.open ? how.querySelector("p") : how.nextElementSibling)?.getBoundingClientRect();
    if (after && after.top < row.bottom) return "“How this works” is over what comes after it";
  }
  return "";
})()`;
// Your account: the agreement, once accepted, is the day it was and its
// words folded under "Read the agreement" (the same item: in full it made
// the page 2,734px on a phone).
const AGREEMENT_FOLDED = `(() => {
  const panel = document.querySelector(".agreement-panel");
  if (!panel) return "Your account has no contributor agreement";
  const said = panel.querySelector(".status")?.textContent.trim() ?? "";
  if (!said.startsWith("Accepted on ") || !said.includes(String(new Date().getFullYear()))) return "The agreement doesn't say when it was accepted: " + JSON.stringify(said.slice(0, 60));
  const fold = panel.querySelector("details");
  if (!fold || fold.querySelector("summary").textContent.trim() !== "Read the agreement") return "The accepted agreement has no “Read the agreement”";
  const points = [...panel.querySelectorAll(".agreement-points li")];
  if (!points.length || points.some((li) => !fold.contains(li))) return "The accepted agreement's words aren't folded under “Read the agreement”";
  if (innerWidth >= 640 && fold.open) return "The accepted agreement is open before it's asked for";
  return "";
})()`;
// Your shelves (the redesign spec's 3.7): the band counts the books and has
// the two buttons; each shelf is its name, how many and who sees it, and
// its books as spines, with no covers until "Edit shelf" is pressed.
const SHELVES_DRAWN = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const said = words(document.querySelector(".shelf-page .page-band .band-title > p"));
  if (!/^\\d+ books? on (one shelf|\\d+ shelves)(, and \\d+ (on order|wanted)|, \\d+ on order and \\d+ wanted)?\\.$/.test(said)) return "The band says “" + said + "”";
  const buttons = [...document.querySelectorAll(".shelf-page .band-actions button")].map(words).join(" | ");
  if (buttons !== "Add a book by ISBN | New shelf") return "The band's buttons are “" + buttons + "”";
  const first = document.querySelector(".shelf-page .shelf-section");
  const name = words(first?.querySelector("h2"));
  if (!/^\\d+ books?, shared with .+$/.test(words(first?.querySelector(".shelf-about")))) return "“" + name + "” says “" + words(first?.querySelector(".shelf-about")) + "”";
  const spines = [...first.querySelectorAll(".shelf a.spine")];
  if (spines.length < 2) return "“" + name + "” has " + spines.length + " spines, not its two books";
  if (spines.some((a) => a.classList.contains("faded"))) return "A book that is here is drawn faded";
  const search = first.querySelector(".shelf-links a");
  if (!words(search).startsWith("Search these books") || !/^\\/search\\?own=1&sh=[0-9a-f-]{36}$/.test(search.getAttribute("href"))) return "“Search these books” leads to " + search?.getAttribute("href");
  const edit = first.querySelector(".shelf-links button");
  if (words(edit) !== "Edit shelf: " + name || edit.getAttribute("aria-expanded") !== "false") return "“" + name + "” has no “Edit shelf”, closed";
  const low = [...document.querySelectorAll(".shelf-page .shelf-links > *")].find((e) => e.getBoundingClientRect().height < 44);
  if (low) return "“" + words(low) + "” is " + Math.round(low.getBoundingClientRect().height) + "px to tap";
  if (document.querySelector(".shelf-page .cover-grid")) return "A shelf shows covers before “Edit shelf” is pressed";
  if (document.querySelector(".shelf-page details.shelf-isbn-add")?.getClientRects().length) return "Adding by ISBN is open before its button is pressed";
  // On a phone the bookend stands against the last book: the card under
  // the board once made the row as wide as its words.
  const last = spines.at(-1).getBoundingClientRect();
  const bookend = first.querySelector(".bookend").getBoundingClientRect();
  if (bookend.left - last.right > 12) return "The bookend stands " + Math.round(bookend.left - last.right) + "px from the last book";
  return "";
})()`;
// The books that aren't here yet stand on shelves of their own after the
// rest, faded: the background only, so the title still reads, which this
// measures on each; and a book that is also had is a different color there.
const NOT_HERE_YET = (title, about) => `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const found = [...document.querySelectorAll(".shelf-page .shelf-section")].filter((s) => words(s.querySelector("h2")) === ${JSON.stringify(title)});
  if (found.length !== 1) return "The shelf page has " + found.length + " shelves called “${title}”, not one";
  if (words(found[0].querySelector(".shelf-about")) !== ${JSON.stringify(about)}) return "“${title}” says “" + words(found[0].querySelector(".shelf-about")) + "”";
  const spines = [...found[0].querySelectorAll(".shelf.faded a.spine.faded")];
  if (spines.length !== 1) return "“${title}” has " + spines.length + " faded spines, not the one planted";
  const light = (rgb) => {
    const [r, g, b] = rgb.match(/[\\d.]+/g).slice(0, 3).map((c) => c / 255).map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  for (const spine of spines) {
    const [ink, ground] = [getComputedStyle(spine).color, getComputedStyle(spine).backgroundColor].map(light);
    const ratio = (Math.max(ink, ground) + 0.05) / (Math.min(ink, ground) + 0.05);
    if (ratio < 4.5) return "A faded spine's title is " + ratio.toFixed(2) + ":1 on it";
    const had = [...document.querySelectorAll(".shelf-page .shelf:not(.faded) a.spine")].find((a) => a.getAttribute("aria-label") === spine.getAttribute("aria-label"));
    if (had && getComputedStyle(had).backgroundColor === getComputedStyle(spine).backgroundColor) return "A faded spine is the color it is where the book is had";
  }
  return "";
})()`;
// "Edit shelf" pressed on every shelf that has one: each then shows its
// books as covers, with what can be done to each under it.
const EDIT_SHELVES = `document.querySelectorAll('.shelf-page .shelf-links button[aria-expanded="false"]').forEach((b) => b.click())`;
// The band's button opens adding by ISBN, and puts the cursor in its box.
const PRESS_ISBN = `[...document.querySelectorAll(".shelf-page .band-actions button")].find((b) => b.textContent.trim() === "Add a book by ISBN").click()`;
const ISBN_OPENED = `(() => {
  const panel = document.querySelector(".shelf-page details.shelf-isbn-add");
  if (!panel?.open || !panel.getClientRects().length) return "“Add a book by ISBN” doesn't open the box to add them in";
  const button = [...document.querySelectorAll(".shelf-page .band-actions button")].find((b) => b.textContent.trim() === "Add a book by ISBN");
  if (button.getAttribute("aria-expanded") !== "true") return "“Add a book by ISBN” doesn't say it's open";
  return document.activeElement?.id === "shelf-isbns" ? "" : "The cursor isn't in the ISBNs' box once it's opened";
})()`;
// A shelf being edited lists its wanted books under "Wanted".
const WANTS_ON_SHELF = `(() => {
  const heads = [...document.querySelectorAll(".shelf-wants")];
  if (heads.length !== 1) return "The shelf page has " + heads.length + " lists of wanted books, not one";
  const cards = heads[0].nextElementSibling?.querySelectorAll(".cover-card").length ?? 0;
  return cards === 1 ? "" : "The wanted books' list has " + cards + " books, not the one planted";
})()`;
// Producers (producers.py): the check plants two, so their page has cards,
// the footer its link, an ingredient's page its card, and the privacy page
// and the terms their paragraphs. Without these a run that planted none
// would look at the emptier pages and say nothing.
const PRODUCERS_SHOWN = `(() => {
  const cards = document.querySelectorAll(".producer-list .producer-card").length;
  if (cards !== 2) return "The Producers page shows " + cards + " producers, not the two planted";
  if (!document.querySelector('.site-footer a[href="/producers"]')) return "The footer doesn't link the Producers page";
  for (const card of document.querySelectorAll(".producer-card")) {
    const link = card.querySelector('a[href^="/go/producer/"]');
    if (!link) return "A producer's card has no link";
    if (!link.nextElementSibling?.matches(".buy-note") || !link.nextElementSibling.textContent.trim())
      return "A producer's link doesn't say beside it what it earns";
  }
  return "";
})()`;
const PRODUCER_ON_INGREDIENT = `(() => {
  const cards = document.querySelectorAll(".from-producer .producer-card").length;
  return cards === 2 ? "" : "The ingredient's page shows " + cards + " producers, not the two that supply it";
})()`;
const PRODUCERS_SAID = `document.querySelector('main a[href="/producers"]') ? "" : "The page doesn't speak of producers"`;
// The notice beside allergen information is small and muted (Ray,
// 2026-11-15). Its rule had a selector that matched nothing, and nothing
// here recorded an allergen, so no page with the notice in view was looked
// at. The check records milk on the ingredient aged cheddar counts as.
const ALLERGEN_NOTICE = `(() => {
  const notice = [...document.querySelectorAll(".allergen-notice")].find((p) => p.getClientRects().length);
  if (!notice) return "The page shows no notice beside its allergen information";
  const style = getComputedStyle(notice);
  const muted = getComputedStyle(document.documentElement).getPropertyValue("--muted").trim();
  const probe = document.createElement("span");
  probe.style.color = muted;
  document.body.append(probe);
  const colour = getComputedStyle(probe).color;
  probe.remove();
  if (style.fontSize !== "14px" || style.color !== colour)
    return "The allergen notice is " + style.fontSize + " in " + style.color + ", not 14px in the muted colour";
  return "";
})()`;
// The ingredient hierarchy's words (Ray, 2026-11-15, for "Comes under"):
// cheddar counts as cheese, and cheese includes cheddar. A part with nothing
// to say isn't there, and nothing says "Nothing broader yet" (nor, since
// the redesign's 3.5, that there is nothing to say at all). The check puts
// Aged cheddar under another ingredient, so one page has each part. They
// are beside the recipes, each thing a filled chip 44px to tap.
const HIERARCHY = (has, hasnt, to = "/ingredients/") => `(() => {
  const main = document.querySelector("main");
  const old = /comes under|nothing broader|nothing narrower|what's under|nothing it counts as/i.exec(main.textContent);
  if (old) return 'The page still says "' + old[0] + '"';
  const cards = [...document.querySelectorAll(".source-aside > section")];
  const card = (words) => cards.find((c) => c.querySelector("h2")?.textContent.trim() === words);
  for (const words of ${JSON.stringify(has)}) {
    if (!card(words)) return 'The page has no "' + words + '" beside its recipes';
    const links = [...card(words).querySelectorAll('.band-chips a[href^="${to}"]')];
    if (!links.length) return '"' + words + '" links nothing under ${to}';
    const short = links.find((a) => a.getBoundingClientRect().height < 44);
    if (short) return 'Under "' + words + '", “' + short.textContent.trim().slice(0, 30) + '” is ' + Math.round(short.getBoundingClientRect().height) + "px tall to tap";
    if (getComputedStyle(links[0].querySelector(".band-chip")).backgroundColor === "rgba(0, 0, 0, 0)") return 'Under "' + words + '" a chip has no fill';
  }
  for (const words of ${JSON.stringify(hasnt)})
    if (card(words)) return 'The page has "' + words + '" with nothing to say';
  return "";
})()`;
// How many the list of ingredients found, as a sentence: it read "10
// ingredientsmatch" until this looked, the space lost with a template.
const COUNT_SAID = (words) => `(() => {
  const said = document.querySelector(".results-count")?.textContent.replace(/\\s+/g, " ").trim();
  return ${words}.test(said ?? "") ? "" : 'The count reads "' + said + '"';
})()`;
const COUNTS_AS = HIERARCHY(["Counts as"], ["Includes"]);
const INCLUDES = HIERARCHY(["Includes"], ["Counts as"]);
const NEITHER = HIERARCHY([], ["Counts as", "Includes"]);
// Equipment is a section of the header, after Ingredients, in the row or in
// the Menu, whichever shows, and the one marked on its own pages. Nowhere
// else: not a link in the footer, where the spec had it, and not a pair of
// tabs over the two lists, which it had too and which were there for a
// day (Ray, 2026-11-15, of each).
const IN_HEADER = (here) => `(() => {
  const navs = [...document.querySelectorAll('.site-header nav[aria-label="Main"]')];
  const sections = navs.map((nav) => [...nav.querySelectorAll("a")].map((a) => a.textContent.trim()).join(", "));
  const without = sections.find((said) => !said.includes("Ingredients, Equipment"));
  if (!sections.length || without !== undefined) return "The header's sections read “" + (without ?? "") + "”, without Equipment after Ingredients";
  const marked = navs.map((nav) => [...nav.querySelectorAll('a[aria-current="page"]')].map((a) => a.textContent.trim()).join());
  const wrong = marked.find((said) => said !== ${JSON.stringify(here)});
  if (wrong !== undefined) return "The header marks “" + wrong + "” as this page, not ${here}";
  const heading = document.querySelector("main h1")?.textContent.trim();
  if (heading !== ${JSON.stringify(here)}) return "The page's heading is " + heading + ", not ${here}";
  if (document.querySelector('footer a[href="/equipment"]')) return "Equipment is a link in the footer";
  const tabs = [...document.querySelectorAll("main nav")].find((nav) => nav.querySelector('a[href="/equipment"]') && nav.querySelector('a[href="/ingredients"]'));
  if (tabs) return "The list has tabs for Ingredients and Equipment over it";
  return "";
})()`;
// The Equipment list is what a recipe can list. What any kitchen has is
// there only when asked for (the switch, or its name typed), and says so.
// A thing that counts as two says both, each a link. How many recipes need
// each is a number on its row, with a way to sort by it, where any on the
// page is needed by one: each thing a recipe can list then has its count,
// and what any kitchen has has none. The whole list has it, the biscuits
// needing three things.
//
// Its rows are an index's (the redesign's 3.10, as the Ingredients list's
// are: NAME_INDEX): the count where a recipe's page number would be, and
// no dots and no number on a row with no count.
const EQUIPMENT_LIST = (assumed, atLeast = 50) => `(() => {
  const rows = [...document.querySelectorAll("ul.equipment-list > li.index-row")];
  if (rows.length < ${atLeast}) return "The equipment list has " + rows.length + " rows";
  const said = (r) => r.textContent.replace(/\\s+/g, " ").trim();
  const name = (r) => r.querySelector(".index-title").textContent.trim();
  // As it's read out: "1 recipe", the unit unseen.
  const count = (r) => (r.querySelector(".index-page")?.textContent ?? "").replace(/\\s+/g, " ").replace(/^, /, "").trim();
  const any = rows.filter((r) => said(r).includes("Expected in any kitchen"));
  if (${assumed} !== any.length > 0) return any.length + " rows are of what any kitchen has";
  const column = document.querySelector(".name-index-counts")?.textContent.trim() === "Recipes";
  if (column !== !!document.querySelector("#equipment-sort")) return "The list has Recipes over its numbers without a way to sort by them, or the other way round";
  if (!column && rows.some((r) => r.querySelector(".index-page"))) return "A row has a number with nothing over the list to say what it counts";
  if (column) {
    const counted = any.find((r) => r.querySelector(".index-page, .index-dots"));
    if (counted) return "“" + name(counted) + "” is any kitchen's, with a count or dots to one";
    const bare = rows.find((r) => !any.includes(r) && !/^\\d[\\d,]* recipes?$/.test(count(r)));
    if (bare) return "“" + name(bare) + "” has the count “" + count(bare) + "”";
  }
  if (rows.length < 50) return "";
  if (!column) return "The list doesn't count the recipes that need each thing";
  const stand = rows.find((r) => name(r) === "Stand mixer");
  if (!stand || count(stand) !== "1 recipe") return "Stand mixer isn't counted as needed by one recipe";
  const multi = rows.find((r) => name(r) === "Multicooker");
  if (!multi) return "Multicooker isn't in the list";
  if (multi.querySelectorAll('.index-where a[href^="/equipment/"]').length !== 2 || !said(multi).includes("Counts as Pressure cooker and Slow cooker"))
    return "Multicooker's line reads “" + said(multi) + "”";
  return "";
})()`;
// The Ingredients and Equipment lists are an index's rows (the redesign's
// 3.10), not a table: a name, dots, and how many recipes where a recipe's
// page number would be, each name a link 44px tall; "Recipes" over the
// numbers, and to a screen reader "Butter, 12 recipes", never "page 12".
// A name's line under it is its own: nearer its name than the next one.
const NAME_INDEX = (list) => `(() => {
  if (document.querySelector("main table")) return "The list is still a table";
  const rows = [...document.querySelectorAll("ul.${list} > li.index-row")];
  if (!rows.length) return "The list has no rows";
  const name = (r) => r.querySelector(".index-title").textContent.trim();
  const short = rows.find((r) => r.querySelector("a.index-link")?.getBoundingClientRect().height < 44);
  if (short) return "“" + name(short) + "” is " + Math.round(short.querySelector("a.index-link").getBoundingClientRect().height) + "px to tap";
  const numbered = rows.filter((r) => r.querySelector(".index-page"));
  if (!numbered.length) return "No row has a count";
  const read = (r) => r.querySelector("a.index-link").textContent.replace(/\\s+/g, " ").trim();
  const wrong = numbered.find((r) => !/, \\d[\\d,]* recipes?$/.test(read(r)) || read(r).includes("page"));
  if (wrong) return "A row reads “" + read(wrong) + "”";
  const undotted = numbered.find((r) => !r.querySelector(".index-dots"));
  if (undotted) return "“" + name(undotted) + "” has a count and no dots to it";
  const over = document.querySelector(".name-index-counts");
  if (over?.textContent.trim() !== "Recipes") return "Nothing over the numbers says what they count";
  // The word is over the numbers: their right edges are the same.
  const edge = numbered[0].querySelector(".index-page").getBoundingClientRect().right;
  if (Math.abs(over.getBoundingClientRect().right - edge) > 1) return "“Recipes” ends " + Math.round(over.getBoundingClientRect().right - edge) + "px from the numbers under it";
  const i = rows.findIndex((r) => r.querySelector(".index-where"));
  if (i >= 0 && rows[i + 1]) {
    const line = rows[i].querySelector(".index-where").getBoundingClientRect();
    const above = line.top - rows[i].querySelector(".index-title").getBoundingClientRect().bottom;
    const below = rows[i + 1].querySelector(".index-title").getBoundingClientRect().top - line.bottom;
    // Twice as near, at least: 4px and 21px as drawn. Left where the row's
    // own spacing put it, it was 12px and 21px, and read as between the two.
    if (above * 2 > below) return "“" + name(rows[i]) + "”’s line is " + Math.round(above) + "px under its name and " + Math.round(below) + "px over the next";
  }
  return "";
})()`;
// The box a list is searched with is on the band, under its title (the
// redesign's 3.10: "band with title and filter"), with its label; what
// orders the list is not.
const FIND_ON_BAND = (id) => `(() => {
  const box = document.querySelector(".page-band #${id}");
  if (!box) return "The box to find one with isn't on the band";
  if (!document.querySelector('.page-band label[for="${id}"]')) return "The box on the band has no label there";
  if (!(document.querySelector(".page-band h1").compareDocumentPosition(box) & Node.DOCUMENT_POSITION_FOLLOWING)) return "The box is over the title";
  if (document.querySelector(".page-band select")) return "What orders the list is on the band too";
  return "";
})()`;
// A recipe's page says what it can't be made without, above its
// ingredients, in three states (Ray's equipment spec, 2026-11-15). Its
// needs: a row each, what meets it as links 44px to tap with "or" between
// a choice, and a size beside it. Or one line: "No special equipment.", or
// that it isn't recorded yet, which is never said as the other. Whoever
// may change the recipe has "Add it" there, 44px to tap.
const NEEDS = (rows) => `(() => {
  const block = document.querySelector("section.recipe-needs");
  if (!block) return "The recipe's page has no You need";
  const ingredients = [...document.querySelectorAll("section.recipe-section")].find((x) => x.querySelector("h2")?.textContent.includes("Goes in it"));
  if (!(block.compareDocumentPosition(ingredients) & Node.DOCUMENT_POSITION_FOLLOWING)) return "You need isn't above Goes in it";
  // A row's own words: what it needs, without the Shop links at its end.
  const sans = (li) => { const row = li.cloneNode(true); row.querySelectorAll(".shop-pill").forEach((a) => a.remove()); return row; };
  const said = [...block.querySelectorAll("li")].map((li) => sans(li).textContent.replace(/\\s+/g, " ").trim());
  if (said.join(" | ") !== ${JSON.stringify(rows.join(" | "))}) return "Needs reads “" + said.join(" | ") + "”";
  const short = [...block.querySelectorAll('li a[href^="/equipment/"]')].find((a) => a.getBoundingClientRect().height < 44);
  if (short) return "“" + short.textContent.trim() + "” is " + Math.round(short.getBoundingClientRect().height) + "px to tap";
  // Each thing a row names is a link to it: the row, without its size, is its links with "or" between them.
  const named = (li) => { const row = sans(li); row.querySelector(".page-ref")?.remove(); return row.textContent.replace(/\\s+/g, " ").trim(); };
  const plain = [...block.querySelectorAll("li")].find((li) => named(li) !== [...li.querySelectorAll('a[href^="/equipment/"]')].map((a) => a.textContent.trim()).join(" or "));
  if (plain) return "A thing in “" + named(plain) + "” isn't a link to its equipment";
  // And each has a Shop link, "like ingredients have" (Ray's equipment
  // spec, 2026-11-15, Part 8): through OpenLarder's own address, which
  // counts the click, for the thing it's beside, and named for it. With
  // the notice of the commission under the block, the page's third.
  for (const li of block.querySelectorAll("li")) {
    const things = [...li.querySelectorAll('.row-names a[href^="/equipment/"]')];
    const pills = [...li.querySelectorAll("a.shop-pill")];
    const wanted = things.map((a) => "/go/equipment/amazon/" + a.getAttribute("href").split("/").pop() + "?from=" + encodeURIComponent(location.pathname));
    if (pills.map((a) => a.getAttribute("href")).join() !== wanted.join()) return "The Shop links of “" + named(li) + "” go to “" + pills.map((a) => a.getAttribute("href")).join(" | ") + "”";
    const names = things.map((a) => "Shop for " + (things.length > 1 ? a.textContent.trim() : a.textContent.trim().toLowerCase()));
    if (pills.map((a) => a.textContent.replace(/\\s+/g, " ").trim()).join() !== names.join()) return "The Shop links of “" + named(li) + "” read “" + pills.map((a) => a.textContent.replace(/\\s+/g, " ").trim()).join(" | ") + "”";
    if (pills.some((a) => a.getAttribute("rel") !== "sponsored noopener")) return "A Shop link of “" + named(li) + "” isn't marked as sponsored";
  }
  const notice = block.querySelector(".commission")?.textContent.replace(/\\s+/g, " ").trim() ?? "";
  if (!notice.startsWith("OpenLarder may earn a commission from these Shop links. As an Amazon Associate") || !block.querySelector('.commission a[href="/terms#commissions"]')) return "Under Needs the notice of the commission reads “" + notice + "”";
  // And, with two shops on offer, which the links go to is the visitor's
  // to choose, as a grocer is (Ray, 2026-11-16: treated the same): a
  // labelled choice beside the notice, on the first until they choose.
  const choice = block.querySelector(".kitchen-shop-chooser select");
  const offered = [...(choice?.options ?? [])].map((o) => o.textContent.trim());
  if (offered.join() !== "Amazon,Panhandle" || choice.value !== "amazon") return "The kitchen shops to choose from are “" + offered.join(" | ") + "”, on “" + choice?.value + "”";
  if (!choice.closest("label")?.textContent.trim().startsWith("Shop at")) return "The choice of kitchen shop has no label";
  return "";
})()`;
// addIt: nothing for whoever can't add it; true for whoever may change the
// recipe, whose "Add it" leads to its form; "propose" for whoever may only
// suggest a change, whose "Add it" leads to the same boxes in that form.
const NEEDS_LINE = (words, addIt) => `(() => {
  if (document.querySelector("section.recipe-needs")) return "The recipe's page lists needs";
  const line = document.querySelector("p.recipe-needs");
  const said = line?.textContent.replace(/\\s+/g, " ").trim() ?? "";
  if (said !== ${JSON.stringify(words)} + (${!!addIt} ? " Add it" : "")) return "Under You need the page says “" + said + "”";
  if (line.previousElementSibling?.textContent.trim() !== "You need") return "The line isn't under a heading, You need";
  const link = line.querySelector("a");
  if (${!!addIt} && (!link?.getAttribute("href").endsWith(${JSON.stringify(addIt === "propose" ? "/propose#equipment" : "/edit#equipment")}) || link.getBoundingClientRect().height < 44)) return "“Add it” leads to " + link?.getAttribute("href") + ", or isn't 44px to tap";
  return "";
})()`;
// What a moderator is shown of a suggested change to a recipe's equipment:
// what's recorded now beside what's proposed, and what it would add that
// isn't in the list, with what that's named like, as for an ingredient.
const PROPOSED_EQUIPMENT = `(() => {
  const row = [...document.querySelectorAll(".proposal-diff tbody tr")].find((tr) => tr.querySelector("th")?.textContent.trim() === "Equipment");
  const cells = [...(row?.querySelectorAll("td") ?? [])].map((td) => td.textContent.replace(/\\s+/g, " ").replace(/^(Now|Proposed) /, "").trim());
  if (cells.join(" | ") !== "Biscuit cutter; Stand mixer or Hand mixer; 10-inch Cast-iron skillet | Biscuit cutter; Stand mixer or Hand mixer; 10-inch Cast-iron skillet; Bisquit tin") return "The suggestion's equipment reads “" + cells.join(" | ") + "”";
  const added = [...document.querySelectorAll(".review-new")].find((d) => d.textContent.includes("isn't in the list"));
  const named = added?.querySelector("li")?.textContent.replace(/\\s+/g, " ").trim();
  if (!named?.startsWith("Bisquit tin")) return "What the suggestion would add to the equipment reads “" + named + "”";
  return "";
})()`;
// The recipe form's Equipment, after the ingredients: a box a need, each
// saying what it was matched to, and "Nothing special", which can't be
// ticked while a need is typed.
const FORM_NEEDS = (hints) => `(() => {
  const heading = document.querySelector("#equipment");
  if (heading?.textContent.trim() !== "Equipment") return "The form has no Equipment";
  const rows = [...document.querySelectorAll(".need-rows .line-row")];
  const said = rows.map((r) => r.querySelector(".line-tag")?.textContent.replace(/\\s+/g, " ").trim()).filter(Boolean);
  if (said.join(" | ") !== ${JSON.stringify(hints.join(" | "))}) return "The needs' checks read “" + said.join(" | ") + "”";
  const unnamed = rows.find((r) => !/^Equipment \\d+$/.test(r.querySelector("input").getAttribute("aria-label") ?? ""));
  if (unnamed) return "A need's box has no name";
  const none = document.querySelector(".need-none input");
  if (!none) return "The form has no “Nothing special”";
  if (${hints.length > 0} !== none.disabled) return "“Nothing special” can be ticked with a need typed, or can't with none";
  const choice = rows.find((r) => r.querySelector(".line-tag")?.textContent.includes("options"));
  const listed = [...(choice?.querySelectorAll(".line-options li") ?? [])].map((li) => li.textContent.replace(/\\s+/g, " ").trim());
  if (choice && listed.join(" | ") !== "Stand mixer · first choice | Hand mixer · or this") return "The need with a choice lists “" + listed.join(" | ") + "”";
  return "";
})()`;
// A need nothing in the list matches, typed into the form's last box: it
// is asked about as an ingredient line is (Ray, 2026-11-16: equipment is
// treated as ingredients are), with what's named like it to take up, which
// keeps the size typed, and "It's new".
const TYPE_NEED = (words) => `(async () => {
  const boxes = [...document.querySelectorAll(".need-rows .line-row input")];
  const box = boxes[boxes.length - 1];
  box.value = ${JSON.stringify(words)};
  box.dispatchEvent(new Event("input", { bubbles: true }));
  for (let i = 0; i < 80 && !box.closest(".line-row").querySelector(".line-tag"); i++) await new Promise((r) => setTimeout(r, 100));
})()`;
const NEED_ASKED = (meant, taken) => `(async () => {
  const rows = [...document.querySelectorAll(".need-rows .line-row")].filter((r) => r.querySelector("input").value);
  const row = rows[rows.length - 1];
  const said = row?.querySelector(".line-tag")?.textContent.replace(/\\s+/g, " ").trim();
  if (!said?.startsWith("No exact match")) return "A need nothing matches is told “" + said + "”";
  const actions = row.querySelector(".line-actions");
  const buttons = [...(actions?.querySelectorAll("button") ?? [])].map((b) => b.textContent.trim());
  if (!actions?.textContent.includes("Did you mean") || buttons.join(" | ") !== ${JSON.stringify(meant + " | It's new")}) return "It's offered “" + buttons.join(" | ") + "”";
  actions.querySelector("button").click();
  await new Promise((r) => setTimeout(r, 50));
  if (row.querySelector("input").value !== ${JSON.stringify(taken)}) return "Taking it up leaves “" + row.querySelector("input").value + "” in the box";
  return "";
})()`;
// A piece of equipment's page lists the recipes that need it, each with
// how the need reads there.
const EQUIPMENT_RECIPES = (rows) => `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const found = [...document.querySelectorAll(".equipment-page .item-recipes .index-row")].map((li) => words(li.querySelector(".index-title")) + ": " + words(li.querySelector(".as-written")).replace(/^· as listed: /, ""));
  return found.join(" | ") === ${JSON.stringify(rows.join(" | "))} ? "" : "The recipes needing it read “" + found.join(" | ") + "”";
})()`;
// An ingredient's page and a piece of equipment's, drawn alike (Ray's
// redesign spec, 2026-12-08, its 3.5). The band says how many recipes and
// across how many sources, and holds the search with it. The recipes are
// an index, not a table: a color bar, the book, and the line as written.
// They're put in another order and narrowed by a title's words where they
// are, thirty at first. Beside them, what it's most often with, each a
// search with the two; on a phone that's straight after the recipes,
// before a moderator's tools.
const ITEM_PAGE = ({ says, note, typed, by = "i" }) => `(async () => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const until = async (ok) => {
    for (let i = 0; i < 80; i++) {
      if (ok()) return true;
      await new Promise((r) => setTimeout(r, 50));
    }
    return false;
  };
  const band = document.querySelector(".page-band");
  const said = words(band.querySelector(".band-title .status"));
  if (!${says}.test(said)) return "The band says “" + said + "”";
  const search = band.querySelector(".band-actions a.primary");
  if (!words(search).startsWith("Search with ")) return "The band's first button reads “" + words(search) + "”";
  if (document.querySelector("main table.recipe-table")) return "The recipes are still a table";
  const rows = () => [...document.querySelectorAll(".item-recipes .index-row")];
  const titles = () => rows().map((li) => words(li.querySelector(".index-title")));
  if (!rows().length) return "The recipes aren't index rows";
  if (rows().some((li) => !li.querySelector(".index-bar"))) return "A recipe has no color bar";
  if (rows().some((li) => !li.querySelector('.index-where a[href^="/sources/"]'))) return "A recipe doesn't say its source";
  const noted = rows().map((li) => words(li.querySelector(".as-written"))).filter(Boolean);
  if (!noted.length || noted.some((n) => !n.startsWith("· ${note}: "))) return "The lines read “" + noted.join(" | ") + "”";
  const heading = () => words(document.getElementById("recipes-title"));
  const whole = heading();
  if (!/^\\d+ recipes?$/.test(whole)) return "The list's heading reads “" + whole + "”";
  const all = Number(whole.split(" ")[0]);
  const foot = () => words(document.querySelector(".item-recipes .recipes-foot"));
  if (all > 30) {
    if (rows().length !== 30 || !foot().startsWith("Showing 30 of " + all)) return "Of " + all + " recipes, " + rows().length + " are shown, over “" + foot() + "”";
    [...document.querySelectorAll(".item-recipes .recipes-foot button")].find((b) => words(b) === "Show more").click();
    if (!(await until(() => rows().length === all))) return "Show more leaves " + rows().length + " of " + all;
    if (foot()) return "With every recipe shown the list still ends “" + foot() + "”";
  }
  const order = document.getElementById("recipe-order");
  if (words(document.querySelector('label[for="recipe-order"]')) !== "Order" || [...order.options].map((o) => o.textContent.trim()).join(" | ") !== "Top rated first | A to Z | By book") return "The order's choices read “" + [...order.options].map((o) => o.textContent.trim()).join(" | ") + "”";
  if (all > 1) {
    const before = titles().join(" | ");
    order.value = "title";
    order.dispatchEvent(new Event("change"));
    if (!(await until(() => titles().join(" | ") !== before))) return "A to Z leaves the recipes as they were";
    const first = titles().slice(0, 2);
    if (first[0].localeCompare(first[1], "en", { sensitivity: "base" }) > 0) return "A to Z begins “" + first.join("”, “") + "”";
  }
  const typed = ${JSON.stringify(typed ?? "")};
  if (typed) {
    const box = document.getElementById("recipe-filter");
    if (words(document.querySelector('label[for="recipe-filter"]')) !== "Filter by title") return "The filter isn't labelled";
    box.value = typed;
    box.dispatchEvent(new Event("input"));
    if (!(await until(() => /^\\d+ of \\d+ recipes$/.test(heading())))) return "With “" + typed + "” typed the heading reads “" + heading() + "”";
    const other = titles().find((t) => !t.toLowerCase().includes(typed));
    if (other) return "With “" + typed + "” typed, “" + other + "” is still listed";
    box.value = "";
    box.dispatchEvent(new Event("input"));
    if (!(await until(() => heading() === whole))) return "With the filter emptied the heading reads “" + heading() + "”";
  }
  const most = [...document.querySelectorAll(".most-with .asks-rows li")];
  if (!most.length || words(document.querySelector(".most-with h2")) !== "Most often with") return "The page doesn't say what it's most often with";
  for (const li of most) {
    const link = li.querySelector("a.asks-name");
    if (!/^\\/search\\?${by}=[0-9a-f-]{36}&${by}=[0-9a-f-]{36}$/.test(link?.getAttribute("href") ?? "")) return "“" + words(li) + "” leads to " + link?.getAttribute("href");
    if (!/^: \\d+ recipes?$/.test(words(li.querySelector(".asks-count")))) return "Its count reads “" + words(li.querySelector(".asks-count")) + "”";
    if (link.getBoundingClientRect().height < 44) return "“" + words(link) + "” is " + Math.round(link.getBoundingClientRect().height) + "px tall to tap";
  }
  const list = document.querySelector(".item-recipes").getBoundingClientRect();
  const aside = document.querySelector(".source-aside").getBoundingClientRect();
  const more = document.querySelector(".item-more").getBoundingClientRect();
  if (innerWidth >= 900 && (aside.left < list.right || aside.top > list.top + 40)) return "On a desktop what it's most often with isn't beside the recipes";
  if (innerWidth < 600 && (aside.top < list.bottom || aside.bottom > more.top + 1)) return "On a phone what's beside the recipes isn't straight after them";
  return "";
})()`;
// Entering a whole book: each row has its equipment in one cell under its
// ingredients, named for a screen reader, with what was saved: the
// biscuits' needs with semicolons between, "none" for the blend, and
// nothing for a recipe whose equipment isn't recorded. It's treated as the
// ingredients are (Ray, 2026-11-16): the same kind of box, and the row says
// of it what it says of them, how many and whether all matched, with a
// need's choice as a chip.
const BULK_EQUIPMENT = `(() => {
  const rows = [...document.querySelectorAll(".bulk-row[role=group]")];
  const row = (title) => rows.find((r) => r.getAttribute("aria-label").startsWith(title));
  const cell = (title) => row(title)?.querySelector("textarea.bulk-equipment");
  const unnamed = rows.find((r) => r.querySelector("textarea.bulk-equipment")?.getAttribute("aria-label") !== "Equipment");
  if (!rows.length || unnamed) return "A row has no Equipment box of the ingredients' kind, or it has no name";
  const biscuits = cell("Cheddar Biscuits")?.value;
  if (biscuits !== "Biscuit cutter; Stand mixer or Hand mixer; 10-inch Cast-iron skillet") return "The biscuits' equipment reads “" + biscuits + "”";
  if (cell("Biscuit Blend")?.value !== "none") return "The blend's equipment reads “" + cell("Biscuit Blend")?.value + "”, not “none”";
  const unrecorded = cell("Slow-Roasted").value;
  if (unrecorded !== "") return "A recipe whose equipment isn't recorded has “" + unrecorded + "” in its cell";
  const under = rows.find((r) => { const lines = r.querySelector("textarea"), kit = r.querySelector("textarea.bulk-equipment"); return !(lines.compareDocumentPosition(kit) & Node.DOCUMENT_POSITION_FOLLOWING) || kit.getBoundingClientRect().top < lines.getBoundingClientRect().bottom; });
  if (under) return "A row's equipment isn't under its ingredients";
  const summed = (title) => row(title).querySelector(".bulk-summary")?.textContent.replace(/\\s+/g, " ").trim() ?? "";
  if (!summed("Cheddar Biscuits").endsWith("· 3 pieces of equipment, all matched")) return "The biscuits' row says “" + summed("Cheddar Biscuits") + "”";
  if (!summed("Biscuit Blend").endsWith("· No special equipment")) return "The blend's row says “" + summed("Biscuit Blend") + "”";
  if (!summed("Slow-Roasted").endsWith("· Equipment not recorded yet")) return "The row of a recipe whose equipment isn't recorded says “" + summed("Slow-Roasted") + "”";
  const chips = [...row("Cheddar Biscuits").querySelectorAll(".bulk-chips li")].map((li) => li.textContent.replace(/\\s+/g, " ").trim());
  if (!chips.includes("2 options: Stand mixer, then Hand mixer")) return "The biscuits' chips are “" + chips.join(" | ") + "”, with none for the mixers";
  return "";
})()`;
// Equipment saving refuses, and a name nothing matches, typed into a row
// and the row left. Nothing is saved (saving refuses the row for what any
// kitchen has), so the four browsers looking at once each see their own.
// The row says why it didn't save, and under it each need has a chip as a
// line has: the refused one with Remove, the unmatched one with what it's
// named like, Use and It's new.
const TYPE_KIT = `(async () => {
  const row = [...document.querySelectorAll(".bulk-row[role=group]")].find((r) => r.getAttribute("aria-label").startsWith("Slow-Roasted"));
  const box = row.querySelector("textarea.bulk-equipment");
  box.focus();
  box.value = "mixing bowl; 8-inch wafle iron";
  box.dispatchEvent(new Event("input", { bubbles: true }));
  box.blur();
  for (let i = 0; i < 80 && !row.querySelector(".bulk-chips")?.textContent.includes("Mixing bowl"); i++) await new Promise((r) => setTimeout(r, 100));
})()`;
const BULK_CHECKS = `(async () => {
  const row = [...document.querySelectorAll(".bulk-row[role=group]")].find((r) => r.getAttribute("aria-label").startsWith("Slow-Roasted"));
  const status = row.querySelector(".bulk-status").textContent.replace(/\\s+/g, " ").trim();
  if (!status.includes("expected in any kitchen")) return "The row's status says “" + status + "”";
  const chips = [...row.querySelectorAll(".bulk-chips li.tone-warn")].map((li) => li.textContent.replace(/\\s+/g, " ").trim());
  const refused = chips.find((c) => c.startsWith("“Mixing bowl” is expected in any kitchen") && c.endsWith("Remove"));
  const asked = chips.find((c) => c === "“wafle iron” → Waffle iron? Use It's new");
  if (!refused || !asked) return "The row's chips for its equipment are “" + chips.join(" | ") + "”";
  if (!row.classList.contains("has-checks")) return "A row with checks on its equipment isn't marked as having checks";
  const summed = row.querySelector(".bulk-summary").textContent.replace(/\\s+/g, " ").trim();
  if (!summed.endsWith("· 2 pieces of equipment")) return "The row says “" + summed + "”";
  return "";
})()`;
// A misspelt ingredient and a misspelt piece of equipment typed into a row
// and the row left, which saves it. Saving makes each a thing of its own
// that every later check finds matched to itself, so the row has to be
// asked before it saves (Ray, 2026-11-16) and keep the question after:
// each with what it's named like, Use and It's new, and the row not said
// to be all matched. It's new takes the question away.
//
// The server isn't told of the save: the browsers looking at once would
// each change the book for the rest. The save is answered here, and each
// check after it is answered as the server answers once a row has saved,
// a name nothing matched now matched to itself. The checks before it are
// the server's own.
const TYPE_MISSPELT = `(async () => {
  const real = window.fetch;
  let saved = false;
  const answer = (body) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
  window.fetch = async (url, init) => {
    const path = String(url);
    if (init?.method === "PUT" && /\\/api\\/recipes\\/[^/]+$/.test(path)) {
      saved = true;
      return answer({ id: path.split("/").pop() });
    }
    const res = await real(url, init);
    if (!saved || !/\\/api\\/(ingredient-lines\\/check|equipment\\/check-cell)$/.test(path)) return res;
    const body = await res.json();
    const itself = (o) => ({ id: "00000000-0000-4000-8000-000000000000", name: o.name });
    for (const line of body.lines ?? []) for (const o of line.options) if (!o.ingredient && o.page === null) { o.ingredient = itself(o); o.similar = []; }
    for (const need of body.needs ?? []) for (const o of need.options) if (!o.equipment) { o.equipment = itself(o); o.similar = []; }
    return answer(body);
  };
  const row = [...document.querySelectorAll(".bulk-row[role=group]")].find((r) => r.getAttribute("aria-label").startsWith("Slow-Roasted"));
  const type = (box, words) => { box.focus(); box.value = words; box.dispatchEvent(new Event("input", { bubbles: true })); };
  type(row.querySelector("textarea"), row.querySelector("textarea").value + "; aged chedar");
  type(row.querySelector("textarea.bulk-equipment"), "8-inch wafle iron");
  row.querySelector("textarea.bulk-equipment").blur();
  for (let i = 0; i < 80 && !(row.querySelector(".bulk-status").textContent.includes("Saved") && row.querySelector(".bulk-summary")?.textContent.includes("equipment")); i++) await new Promise((r) => setTimeout(r, 100));
})()`;
const BULK_ASKED = `(async () => {
  const row = [...document.querySelectorAll(".bulk-row[role=group]")].find((r) => r.getAttribute("aria-label").startsWith("Slow-Roasted"));
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  if (!words(row.querySelector(".bulk-status")).includes("Saved")) return "The row with misspelt names in it didn't save: “" + words(row.querySelector(".bulk-status")) + "”";
  const chips = () => [...row.querySelectorAll(".bulk-chips li.tone-warn")].map(words);
  for (const asked of ["“aged chedar” → Aged cheddar? Use It's new", "“wafle iron” → Waffle iron? Use It's new"])
    if (!chips().includes(asked)) return "A saved row's chips are “" + chips().join(" | ") + "”, without " + asked;
  if (words(row.querySelector(".bulk-summary")).includes("all matched")) return "A row with a question open says “" + words(row.querySelector(".bulk-summary")) + "”";
  [...row.querySelectorAll(".bulk-chips li.tone-warn")].find((li) => words(li).includes("wafle")).querySelectorAll("button")[1].click();
  await new Promise((r) => setTimeout(r, 100));
  if (chips().some((c) => c.includes("wafle"))) return "“It's new” leaves the question there";
  if (!words(row.querySelector(".bulk-summary")).endsWith("· 1 piece of equipment, all matched")) return "With its equipment answered the row says “" + words(row.querySelector(".bulk-summary")) + "”";
  return "";
})()`;
// What an import flags of a recipe's equipment (Ray, 2026-11-16: treated as
// its ingredients are): what any kitchen has, left out, said in the words
// the form refuses it with; and equipment that isn't in the list and is
// spelt like something that is, with its change a click away as an
// ingredient's possible typo has.
const FLAGGED = (words, change) => `(() => {
  const said = document.querySelector("main").textContent.replace(/\\s+/g, " ");
  for (const w of ${JSON.stringify(words)}) if (!said.includes(w)) return "The page doesn't say “" + w + "”";
  const buttons = [...document.querySelectorAll("main button")].map((b) => b.textContent.replace(/\\s+/g, " ").trim());
  return buttons.includes(${JSON.stringify(change)}) ? "" : "There's no “" + ${JSON.stringify(change)} + "” button among “" + buttons.join(" | ") + "”";
})()`;
const EQUIPMENT_FLAGS = FLAGGED(
  ["Possible typo in equipment", "Springfrom pan → Springform pan", "Equipment left out", "“Mixing bowl” is expected in any kitchen, so it isn't recorded."],
  "Change to “Springform pan”",
);
// The import page says what its lists' columns are, the Equipment one
// among them, to whoever opens "How this works".
const IMPORT_COLUMNS = `(() => {
  const how = document.querySelector("main details.how");
  if (!how?.open) return "“How this works” isn't open";
  const columns = [...how.querySelectorAll("strong")].map((b) => b.textContent.trim());
  for (const c of ["Source", "Recipe Name", "Pg #", "Ingredients", "Tag", "Equipment", "none"]) if (!columns.includes(c)) return "“How this works” doesn't name " + c;
  return "";
})()`;
// A recipe waiting for review lists the equipment it brings that isn't in
// the list, as it lists its new ingredients, each with "Merge into…",
// which opens a box to find the thing it's another name for.
const REVIEW_NEW_EQUIPMENT = (open) => `(() => {
  const block = [...document.querySelectorAll(".review-items .review-new")].find((d) => d.textContent.includes("New equipment"));
  const item = block?.querySelector("li");
  if (item?.querySelector("a")?.textContent.trim() !== "Pie bird") return "The waiting recipe's new equipment reads “" + (item?.textContent.replace(/\\s+/g, " ").trim() ?? "") + "”";
  if (!item.querySelector("a").getAttribute("href").startsWith("/equipment/")) return "The new equipment isn't a link to its page";
  const button = item.querySelector("button");
  if (button?.textContent.trim() !== "Merge into…") return "The new equipment has no “Merge into…”";
  if (${open}) {
    const box = item.querySelector("input");
    if (button.getAttribute("aria-expanded") !== "true" || !box) return "“Merge into…” opens no box to find the equipment in";
    if (!document.querySelector('label[for="' + box.id + '"]')?.textContent.includes("Merge “Pie bird” into")) return "The box to find the equipment in has no label saying what it's for";
  }
  return "";
})()`;
// What a Shop link searches for is set on an ingredient's page and on a
// piece of equipment's, by the same field (the column was there for both
// with nothing on the site that set it). One with a term shows it; the bar
// leads to the field; empty, it shows the name a link searches for; and
// there's nothing to save until it's changed. What any kitchen has is
// never shopped for, and has no field.
const SHOP_TERM = ({ name, term, none }) => `(() => {
  const input = document.getElementById("shopping-term");
  const link = document.querySelector('#admin-bar a[href="#shopping-term"]');
  if (${!!none}) return input || link ? "What any kitchen has is offered a shopping term" : "";
  if (!input) return "The page has no field for what its Shop links search for";
  if (!link) return "The admin bar doesn't lead to the shopping term";
  const form = input.closest("form");
  const label = form.querySelector('label[for="shopping-term"]')?.textContent.trim();
  if (label !== "Search for") return "The field is labelled “" + label + "”";
  if (input.value !== ${JSON.stringify(term ?? "")}) return "The field holds “" + input.value + "”, not “${term ?? ""}”";
  if (input.placeholder !== ${JSON.stringify(name ?? "")}) return "Empty, the field shows “" + input.placeholder + "”";
  const save = form.querySelector('button[type="submit"]');
  if (save?.textContent.trim() !== "Save" || !save.disabled) return "With nothing changed, Save can be pressed";
  const heading = form.previousElementSibling?.previousElementSibling;
  if (heading?.tagName !== "H3" || heading.textContent.trim() !== "What Shop links search for") return "The field's heading is “" + heading?.textContent.trim() + "”";
  return "";
})()`;
// History, opened and loaded, on each kind of page that has one: it is
// one component, and only equipment's was looked at. A record with
// changes lists them; one with none says since when there could have been
// any, which for equipment is later than for the rest.
const OPEN_HISTORY = `(async () => {
  const panel = () => document.querySelector("details.history-panel");
  // A recipe's is behind a button; the others' are folded on the page.
  if (!panel()) [...document.querySelectorAll("main button")].find((b) => b.textContent.trim() === "History")?.click();
  for (let i = 0; i < 80 && !panel(); i++) await new Promise((r) => setTimeout(r, 100));
  if (!panel()) return;
  panel().open = true;
  for (let i = 0; i < 80 && (panel().children.length < 2 || panel().textContent.includes("Loading…")); i++) await new Promise((r) => setTimeout(r, 100));
})()`;
const HISTORY_LISTS = `(() => {
  const panel = document.querySelector("details.history-panel");
  if (!panel?.open) return "History isn't open";
  const changes = panel.querySelectorAll("ol.change-list > li");
  if (!changes.length) return "History lists no change: “" + panel.textContent.replace(/\\s+/g, " ").trim() + "”";
  const unnamed = [...changes].find((li) => !li.querySelector(".change-head strong")?.textContent.trim() || !li.querySelector("time[datetime]"));
  return unnamed ? "A change doesn't say who made it, or when" : "";
})()`;
const HISTORY_BEGAN = (when) => `(() => {
  const panel = document.querySelector("details.history-panel");
  const said = [...(panel?.querySelectorAll("p.status") ?? [])].map((p) => p.textContent.replace(/\\s+/g, " ").trim()).join(" ");
  return said === "No changes recorded yet. History began on ${when}." ? "" : "With no changes, History says “" + said + "”";
})()`;
// A moderator's tools on a piece of equipment's page (Ray's spec,
// 2026-11-15: rename, merge into, count as, also called, mark as any
// kitchen's, delete when unused). Each of the bar's links leads to
// something on the page; and what it counts as now can each be stopped, by
// a button that says which.
const EQUIPMENT_TOOLS = `(() => {
  const links = [...document.querySelectorAll('#admin-bar a[href^="#"]')];
  if (links.length < 5) return "The admin bar has " + links.length + " links to the page's tools";
  const lost = links.find((a) => !document.getElementById(a.getAttribute("href").slice(1)));
  if (lost) return "The admin bar's “" + lost.textContent.trim() + "” leads to nothing on the page";
  for (const id of ["equipment-name", "merge-into", "counts-as", "includes", "other-name", "any-kitchen"])
    if (!document.getElementById(id)) return "The tools have nothing with the id " + id;
  const counted = [...document.querySelectorAll(".source-aside > section")].find((c) => c.querySelector("h2")?.textContent.trim() === "Counts as");
  const stops = [...document.querySelectorAll(".fix-ingredient button.remove")].map((b) => b.getAttribute("aria-label") ?? "");
  for (const a of counted?.querySelectorAll("a") ?? [])
    if (!stops.includes("Stop counting it as " + a.textContent.trim())) return "Nothing stops it counting as " + a.textContent.trim();
  if (!document.querySelector("details.history-panel")) return "The page has no History";
  return "";
})()`;
// "Report a problem" (Ray, 2026-11-10), opened. A recipe's offers
// "Equipment is wrong or missing" (Ray's equipment spec, 2026-11-15) and
// nothing else's does: only a recipe has equipment recorded. A piece of
// equipment's page has the button, as an ingredient's has.
const REPORT_BUTTON = `[...document.querySelectorAll(".report-problem button")].some((b) => b.textContent.trim() === "Report a problem") ? "" : "The page has no “Report a problem”"`;
const OPEN_REPORT = `document.querySelector(".report-problem button").click()`;
const REPORT_REASONS = (equipment) => `(() => {
  const reasons = [...document.querySelectorAll(".report-form fieldset label")].map((l) => l.textContent.trim());
  if (reasons.length < 5) return "The report's form offers " + reasons.length + " reasons";
  if (reasons.includes("Equipment is wrong or missing") !== ${equipment}) return "The report's form " + (${equipment} ? "doesn't offer" : "offers") + " “Equipment is wrong or missing”: " + reasons.join(" | ");
  return "";
})()`;
// The moderators' list says both: the reason in the spec's words on the
// recipe's report, and the piece of equipment as a link to its page.
const REPORTED_EQUIPMENT = `(() => {
  const items = [...document.querySelectorAll(".report-list > li")];
  const words = (e) => e.textContent.replace(/\\s+/g, " ").trim();
  const recipe = items.find((li) => li.querySelector(".report-reason strong")?.textContent.trim() === "Equipment is wrong or missing");
  if (!recipe?.querySelector('a[href^="/recipes/"]')) return "No recipe's report says “Equipment is wrong or missing”";
  const thing = items.find((li) => li.querySelector('a[href^="/equipment/"]'));
  if (thing?.querySelector("a").textContent.trim() !== "Wok" || !words(thing).includes("· equipment ·")) return "The report of a piece of equipment reads “" + (thing ? words(thing) : "") + "”";
  return "";
})()`;
// The admin overview says how much of the published catalog has equipment
// recorded (Ray's equipment spec, 2026-11-15), as a share and as the two
// numbers it's a share of. The numbers are the server's, pinned in
// tests/test_overview.py: here, that they're said and agree with each other.
// The admin overview (Ray's redesign spec, 2026-12-08, its 3.9): three
// columns of rows as an index has them, a count where the page number
// would be. A queue with something in it is bold with its count in the
// page number's color, and one with nothing isn't; the band says how many
// things wait in them all. As an administrator sees it: the check has no
// moderator, who has no Outside sources and none of an administrator's
// pages (tests/test_overview.py has what the server tells each).
const ADMIN_OVERVIEW = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const admin = true;
  const columns = [...document.querySelectorAll(".admin-columns > section")];
  const titles = columns.map((c) => words(c.querySelector("h2"))).join(", ");
  const wanted = admin ? "Waiting on you, Catalog, Outside sources" : "Waiting on you, Catalog";
  if (titles !== wanted) return "The overview's columns are: " + titles;
  if (innerWidth >= 1280) {
    const tops = new Set(columns.map((c) => Math.round(c.getBoundingClientRect().top)));
    if (tops.size !== 1) return "On a desktop the overview's columns aren't side by side";
  }
  const rows = (c) => [...c.querySelectorAll(".admin-index > .index-row")].map((r) => ({
    name: words(r.querySelector(".index-title")),
    said: words(r.querySelector(".index-page")).replace(/^, /, ""),
    href: r.querySelector("a.index-link")?.getAttribute("href") ?? null,
    weight: Number(getComputedStyle(r.querySelector(".index-title")).fontWeight),
    color: r.querySelector(".index-page") ? getComputedStyle(r.querySelector(".index-page")).color : "",
    dots: !!r.querySelector(".index-dots"),
    page: words(r.querySelector(".index-page .visually-hidden")),
  }));
  const queues = rows(columns[0]);
  const names = queues.map((r) => r.name).join(", ");
  const expected = admin
    ? "Review queue, Suggestions, Proposed changes, Flagged recipes, Reports, Takedown requests, Book requests"
    : "Review queue, Suggestions, Proposed changes, Flagged recipes, Reports, Book requests";
  if (names !== expected) return "Waiting on you lists: " + names;
  const ink = getComputedStyle(document.querySelector(".admin-columns h2")).color;
  let total = 0;
  let some = 0;
  for (const r of queues) {
    if (!r.href) return r.name + " isn't a link";
    if (!/^[\\d,]+$/.test(r.said)) return r.name + "'s count reads “" + r.said + "”";
    if (r.page.includes("page")) return r.name + "'s count is read out as a page";
    const count = Number(r.said.replaceAll(",", ""));
    const queue = r.name !== "Book requests";
    if (queue) total += count;
    const bold = r.weight >= 700;
    if (bold !== (queue && count > 0)) return r.name + ", with " + count + ", is " + (bold ? "" : "not ") + "bold";
    if ((r.color !== ink) !== (queue && count > 0)) return r.name + ", with " + count + ", has its count in " + r.color;
    if (queue && count > 0) some++;
  }
  // Book requests, with one planted, is the plain row beside them.
  if (!some) return "The check's queues are all empty: nothing tells a bold row from a plain one";
  const state = words(document.querySelector(".page-band .waiting-said"));
  const says = total === 1 ? "1 thing is waiting." : total.toLocaleString() + " things are waiting.";
  if (state !== says) return "The band says “" + state + "” with " + total + " in the queues";
  const catalog = rows(columns[1]);
  const listed = catalog.map((r) => r.name).join(", ");
  const pages = admin
    ? "Import a book list, Imports, Ingredient links, Merged books, Shops and producers, People, Cuisines, API usage, Buy-link clicks, All changes"
    : "Ingredient links, People, Cuisines, All changes";
  if (listed !== pages) return "Catalog lists: " + listed;
  const by = Object.fromEntries(catalog.map((r) => [r.name, r]));
  if (!/^[\\d,]+ in 24 hours$/.test(by["All changes"].said)) return "All changes says “" + by["All changes"].said + "”";
  if (!/^[\\d,]+$/.test(by["People"].said) || by["People"].said === "0") return "People says “" + by["People"].said + "”";
  // A page with nothing to count has no dots and no number.
  if (by["Cuisines"].said || by["Cuisines"].dots) return "Cuisines, which counts nothing, has dots or a number";
  if (admin && !/^[\\d,]+$/.test(by["Shops and producers"].said)) return "Shops and producers says “" + by["Shops and producers"].said + "”";
  if (catalog.some((r) => r.weight >= 700)) return "A row of the catalog is bold";
  if (document.querySelector(".admin-rows")) return "The old grid of tools is still drawn";
  return "";
})()`;
const EQUIPMENT_RECORDED = `(() => {
  const line = [...document.querySelectorAll(".admin-page .catalog-stat")].map((p) => p.textContent.replace(/\\s+/g, " ").trim())[0] ?? "";
  const said = line.match(/^Equipment is recorded on (under 1%|over 99%|\\d+%) of published recipes: ([\\d,]+) of ([\\d,]+)\\.$/);
  if (!said) return "The overview's line about equipment reads “" + line + "”";
  const [recorded, recipes] = [said[2], said[3]].map((n) => Number(n.replaceAll(",", "")));
  if (!(recorded >= 2 && recorded < recipes)) return "The overview counts equipment on " + recorded + " of " + recipes + " recipes";
  const percent = (100 * recorded) / recipes;
  const share = percent < 1 ? "under 1%" : percent > 99 ? "over 99%" : Math.round(percent) + "%";
  if (said[1] !== share) return "The overview calls " + recorded + " of " + recipes + " “" + said[1] + "”";
  return "";
})()`;
// Search by equipment (Ray's equipment spec, 2026-11-15): a link's
// ?needs= or ?no_equipment= is a chip among the filters in use and a chip
// in its box under "More options", which is open for it. `has` is a recipe
// the search finds, with what its line says it needs; `hasnt` is one it
// doesn't find. The biscuits need "Stand mixer or Hand mixer": needing a
// stand mixer finds them, leaving one out keeps them (there's the hand
// mixer), and leaving out every mixer doesn't.
const SEARCH_EQUIPMENT = ({ chip, box, has, needs, hasnt }) => `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const chips = [...document.querySelectorAll(".narrowing .filter-chip")].map(words);
  if (!chips.includes(${JSON.stringify(chip)})) return "The filters in use are “" + chips.join(" | ") + "”, without “${chip}”";
  const input = document.getElementById(${JSON.stringify(box)});
  if (!input || !input.getClientRects().length) return "More options isn't open on the equipment's box";
  const inBox = [...input.closest(".chip-input").querySelectorAll(".chip")].map((c) => words(c).replace(/ ×$/, ""));
  if (inBox.join() !== ${JSON.stringify(chip.replace(/^(Needs|Without) /, ""))}) return "The equipment's box holds “" + inBox.join(" | ") + "”";
  const hits = Object.fromEntries([...document.querySelectorAll(".index-list .index-row")].map((li) => [words(li.querySelector(".index-title")), words(li.querySelector(".index-kit"))]));
  const has = ${JSON.stringify(has ?? "")}, hasnt = ${JSON.stringify(hasnt ?? "")};
  if (has && !(has in hits)) return "The search doesn't find “" + has + "”: " + Object.keys(hits).join(" | ");
  if (has && hits[has] !== ${JSON.stringify(needs ?? "")}) return "The recipe's equipment line reads “" + hits[has] + "”";
  if (hasnt && hasnt in hits) return "The search finds “" + hasnt + "”";
  return "";
})()`;
// A search box's suggestions say what choosing each one finds: a thing's
// recipes and those of whatever counts as it, an ingredient's and those of
// everything under it. By the recipes naming it alone, "Mixer" said 0
// recipes and found the stand mixer's. Typed here, and read once offered.
const TYPE_IN = (box, words) => `(async () => {
  const input = document.getElementById(${JSON.stringify(box)});
  input.focus();
  input.value = ${JSON.stringify(words)};
  input.dispatchEvent(new Event("input", { bubbles: true }));
  const list = () => input.closest(".chip-input").nextElementSibling;
  for (let i = 0; i < 80 && !list()?.matches("ul.options"); i++) await new Promise((r) => setTimeout(r, 100));
})()`;
const OFFERED = (box, wanted) => `(() => {
  const list = document.getElementById(${JSON.stringify(box)}).closest(".chip-input").nextElementSibling;
  const said = list?.matches("ul.options") ? [...list.querySelectorAll(".option")].map((b) => b.textContent.replace(/\\s+/g, " ").trim()) : [];
  for (const line of ${JSON.stringify(wanted)}) if (!said.includes(line)) return "Typing in the box offers “" + said.join(" | ") + "”, without “" + line + "”";
  return "";
})()`;
// A piece of equipment's page leads to the search for what needs it, as an
// ingredient's does, and to a shop for it, with the notice of the
// commission under them (Ray's equipment spec, 2026-11-15, Part 8); what
// any kitchen has leads nowhere, and has no notice.
const SEARCH_WITH = (words) => `(() => {
  const links = [...document.querySelectorAll(".equipment-page .band-actions a")].map((a) => a.textContent.replace(/\\s+/g, " ").trim() + " " + a.getAttribute("href").replace(/[0-9a-f-]{36}/g, "ID"));
  const wanted = ${JSON.stringify(words ? `${words} /search?needs=ID | Shop at Amazon /go/equipment/amazon/ID?from=%2Fequipment%2FID` : "")};
  if (links.join(" | ") !== wanted) return "The page's search and shop links read “" + links.join(" | ") + "”";
  const notice = document.querySelector(".equipment-page .commission")?.textContent.replace(/\\s+/g, " ").trim() ?? "";
  if (${!!words} ? !notice.startsWith("OpenLarder may earn a commission from this Shop link. As an Amazon Associate") : notice) return "The page's notice of the commission reads “" + notice + "”";
  return "";
})()`;
// Your equipment (Ray, 2026-11-16: "Named lists, like the larder", and
// "Have / Want"). Its owner sees his two lists; in the kitchen, a thing
// matched to a piece of equipment, one that isn't and says so, and one he
// wants, which is marked and doesn't count. How many count is said, and
// agrees with the list.
const MY_EQUIPMENT = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const lists = [...document.querySelectorAll(".equipment-lists-page .larder-list")];
  if (lists.map((l) => words(l.querySelector("h2"))).join() !== "Kitchen,Cabin") return "The lists are “" + lists.map((l) => words(l.querySelector("h2"))).join(" | ") + "”";
  const item = (name) => [...lists[0].querySelectorAll(".larder-items > li")].find((li) => words(li.querySelector("strong")) === name);
  const pressed = (li) => [...li.querySelectorAll('.kind-filter button[aria-pressed="true"]')].map(words).join();
  const mixer = item("Stand mixer"), cauldron = item("Nana's cauldron"), maker = item("Ice cream maker");
  if (!mixer?.querySelector('.larder-item-name a[href^="/equipment/"]') || pressed(mixer) !== "Have") return "The stand mixer reads “" + words(mixer) + "”";
  if (!words(cauldron).includes("not matched, so search can't use it") || !words(cauldron).includes("Choose what it is")) return "The thing nothing matches reads “" + words(cauldron) + "”";
  // What counts has a box to search with it; what's wanted or unmatched
  // hasn't. The list and the page lead to the search too.
  if (!mixer.querySelector(".larder-tick input") || cauldron.querySelector(".larder-tick") || maker.querySelector(".larder-tick")) return "The boxes to search with are on the wrong things";
  if (!(lists[0].querySelector(".larder-search-list a")?.getAttribute("href") ?? "").startsWith("/search?el=")) return "The kitchen has no “Search with this list”";
  if (document.querySelector(".larder-summary a")?.getAttribute("href") !== "/search?equipment=mine") return "The page has no “What can I make?”";
  if (pressed(maker) !== "Want" || !maker.classList.contains("state-want")) return "The thing wanted reads “" + words(maker) + "”";
  const group = maker.querySelector(".kind-filter");
  if (group.getAttribute("role") !== "group" || group.getAttribute("aria-label") !== "Ice cream maker: have or want" || [...group.querySelectorAll("button")].map(words).join() !== "Have,Want") return "A thing's states are “" + words(group) + "”, named “" + group.getAttribute("aria-label") + "”";
  const said = words(document.querySelector(".larder-summary")).match(/^(\\d+) of (\\d+) things count in a search\\. What can I make\\?$/);
  const had = [...document.querySelectorAll(".larder-items > li")].filter((li) => pressed(li) === "Have" && li.querySelector('.larder-item-name a[href^="/equipment/"]')).length;
  if (!said || Number(said[1]) !== had || Number(said[2]) !== document.querySelectorAll(".larder-items > li").length) return "The page says “" + words(document.querySelector(".larder-summary")) + "” of " + had + " had";
  if (!words(lists[0].querySelector(".larder-shared")).startsWith("Shared with ")) return "The kitchen doesn't say who it's shared with";
  return "";
})()`;
// Someone it's shared with to view sees it as its owner's, with what each
// thing is and no way to change it.
const MY_EQUIPMENT_SHARED = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const [list] = [...document.querySelectorAll(".equipment-lists-page .larder-list")];
  if (words(list?.querySelector("h2")) !== "Kitchen") return "The list shared with her is “" + words(list?.querySelector("h2")) + "”";
  if (!/'s, shared with you through .+: you can see it, not change it\\.$/.test(words(list.querySelector(".larder-shared")))) return "The shared list says “" + words(list.querySelector(".larder-shared")) + "”";
  if (list.querySelector("form, .kind-filter, .larder-list-head button")) return "A list she can only see has something to change it with";
  const states = [...list.querySelectorAll(".larder-state")].map(words);
  if (!states.includes("Have") || !states.includes("Want")) return "The shared list's things say “" + states.join(" | ") + "”";
  return "";
})()`;
// It's under My kitchen, and that's where the header says you are: not in
// the catalog's Equipment, whose address its own begins with.
const MINE_IN_MENU = `(() => {
  const marked = [...document.querySelectorAll('.site-header a[aria-current="page"]')].map((a) => a.getAttribute("href"));
  if (!marked.length || marked.some((href) => href !== "/equipment/mine")) return "On Your equipment the header marks “" + marked.join(" | ") + "”";
  const kitchen = [...document.querySelectorAll('.site-header a[href="/equipment/mine"]')].map((a) => a.textContent.trim());
  if (!kitchen.length || kitchen.some((said) => said !== "Equipment")) return "My kitchen's link to it reads “" + kitchen.join(" | ") + "”";
  const after = [...document.querySelectorAll('.site-header a[href="/equipment/mine"]')].every((a) => a.closest("li")?.previousElementSibling?.querySelector('a[href="/larder"]'));
  return after ? "" : "Equipment isn't after Larder in My kitchen";
})()`;
// "Choose what it is", pressed: a box to find the piece of equipment in,
// labelled with the thing's own name.
const CHOOSE_EQUIPMENT = `(() => {
  const box = document.querySelector('.equipment-lists-page input[id^="pick-"]');
  if (!box) return "“Choose what it is” opens no box";
  return document.querySelector('label[for="' + box.id + '"]')?.textContent.includes("What “Nana's cauldron” is") ? "" : "The box to find the equipment in isn't labelled with the thing's name";
})()`;
// A search kept to what someone has the equipment for (Ray's equipment
// spec, 2026-11-15; his lists as a larder's, Ray, 2026-11-16). Its box is
// ticked under "More options", which is open for it, with the lists it's
// kept to; it's a chip among the filters in use. `has` is a recipe it
// finds, `hasnt` one it doesn't. `all`: the whole catalog he's equipped
// for, where the recipes with no equipment recorded are counted in the
// heading, say so on their lines, and come after every one that's judged.
// (A search for a title may find some too: the seed has a second recipe
// with cheddar in its name and nothing recorded.)
const OWN_EQUIPMENT = ({ lists, has, hasnt, all }) => `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const chips = [...document.querySelectorAll(".narrowing .filter-chip")].map(words);
  if (!chips.includes("Equipment I have")) return "The filters in use are “" + chips.join(" | ") + "”, without “Equipment I have”";
  const box = document.querySelector(".own-equipment input");
  if (!box?.checked || !box.getClientRects().length) return "“Only what I have the equipment for” isn't ticked under More options";
  const ticked = [...document.querySelectorAll(".equipment-picker .larder-picker-lists label")].filter((l) => l.querySelector("input").checked).map((l) => words(l).replace(/ \\d+$/, ""));
  if (ticked.join() !== ${JSON.stringify(lists.join())}) return "The lists ticked are “" + ticked.join(" | ") + "”";
  const hits = [...document.querySelectorAll(".index-list .index-row")].map((li) => [words(li.querySelector(".index-title")), words(li.querySelector(".index-kit"))]);
  const has = ${JSON.stringify(has ?? "")}, hasnt = ${JSON.stringify(hasnt ?? "")};
  if (has && !hits.some(([title]) => title === has)) return "The search doesn't find “" + has + "”: " + hits.map(([title]) => title).join(" | ");
  if (hasnt && hits.some(([title]) => title === hasnt)) return "The search finds “" + hasnt + "”";
  const head = words(document.querySelector(".results-head"));
  if (${!!all}) {
    const said = head.match(/^([\\d,]+) recipes · ([\\d,]+) without equipment recorded/);
    if (!said || Number(said[2].replaceAll(",", "")) >= Number(said[1].replaceAll(",", ""))) return "The heading reads “" + head + "”";
    const unjudged = hits.map(([, kit]) => kit === "Equipment not recorded");
    if (!unjudged.includes(true) || !unjudged.includes(false)) return "The page has " + unjudged.filter(Boolean).length + " of " + hits.length + " recipes marked “Equipment not recorded”";
    if (unjudged.indexOf(true) < unjudged.lastIndexOf(false)) return "A recipe with no equipment recorded comes before one that's judged";
  }
  return "";
})()`;
// "You don't have this" (Ray's equipment spec, 2026-11-15): on a recipe's
// page, for someone with equipment on a list, each need they can't meet
// says so, and the heading counts them; a need they can meet says nothing
// ("no green ticks"). Cy has everything the biscuits need across his two
// lists; Ada sees only his kitchen, which has the stand mixer.
const LACKING = (rows, lacking) => `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const block = document.querySelector("section.recipe-needs");
  if (!block) return "The recipe's page has no Needs";
  // A row's own words, without the Shop links at its end.
  const said = [...block.querySelectorAll("li")].map((li) => { const row = li.cloneNode(true); row.querySelectorAll(".shop-pill").forEach((a) => a.remove()); return words(row); });
  if (said.join(" | ") !== ${JSON.stringify(rows.join(" | "))}) return "Needs reads “" + said.join(" | ") + "”";
  const head = words(block.querySelector("h2"));
  const wanted = ${JSON.stringify(lacking ? `You need · ${lacking} you don't have` : "You need")};
  if (head !== wanted) return "The heading reads “" + head + "”, not “" + wanted + "”";
  const cut = [...block.querySelectorAll(".need-lacking")].find((n) => n.getBoundingClientRect().height > 30);
  if (cut) return "“You don't have this” is broken over two lines";
  return "";
})()`;
// Equipment in the Suggestions queue (Ray's equipment spec, 2026-11-15): a
// recipe with none recorded, the thing its title says it probably needs,
// and why, for a moderator to accept or dismiss; an administrator has the
// button that reads the whole catalog again.
const SUGGESTED_EQUIPMENT = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const card = [...document.querySelectorAll(".suggestion-cards > li")].find((li) => words(li.querySelector("h2")) === "Needs Grill?");
  if (!card) return "No suggestion asks whether a recipe needs a grill: " + [...document.querySelectorAll(".suggestion-cards h2")].map(words).join(" | ");
  const links = [...card.querySelectorAll("a")].map((a) => words(a) + " " + a.getAttribute("href").replace(/[0-9a-f-]{36}/, "ID"));
  if (links.join(" | ") !== "Grilled Corn /recipes/ID | The grilling book /sources/ID | Grill /equipment/ID") return "The suggestion's links read “" + links.join(" | ") + "”";
  if (words(card.querySelector(".suggestion-reason")) !== "Its title says “grilled”.") return "The suggestion's reason reads “" + words(card.querySelector(".suggestion-reason")) + "”";
  const buttons = [...card.querySelectorAll("button")].map(words);
  if (!buttons.includes("Accept") || !buttons.includes("Dismiss")) return "The suggestion's buttons are “" + buttons.join(" | ") + "”";
  if (![...document.querySelectorAll(".row-actions button")].some((b) => words(b) === "Suggest equipment")) return "An administrator has no “Suggest equipment”";
  // What a recipe's own title says is decided one at a time. What its
  // source says is said of every recipe in it, and those have a button to
  // accept them together, saying how many.
  if (buttons.some((b) => b.startsWith("Accept for all"))) return "A suggestion from a recipe's own title can be accepted for its whole source";
  const shared = [...document.querySelectorAll(".suggestion-cards > li")].filter((li) => words(li.querySelector("h2")) === "Needs Slow cooker?");
  const said = shared.map((li) => words(li.querySelector('a[href^="/recipes/"]')) + ": " + words(li.querySelector(".suggestion-reason")) + " " + [...li.querySelectorAll("button")].map(words).join(", "));
  const wanted = ["Bean Chili", "Pot Roast"].map((title) => title + ": Its source's title says “slow cooker”. Accept, Accept for all 2 in this source, Dismiss");
  if (said.sort().join(" | ") !== wanted.join(" | ")) return "The slow-cooker book's suggestions read “" + said.join(" | ") + "”";
  return "";
})()`;
// Ingredients that count as another by their names, in the same queue
// (Ray, 2026-11-17: a list of families he approves). Each member of a
// family has a suggestion saying what it counts as and why, the nearest
// of the family first; each can be accepted with the rest of its family,
// by a button saying how many and which; and an administrator has the
// button that reads the ingredients again.
// A subtitle's suggestion names its book, since a subtitle alone doesn't
// say which it is (title_rules.py).
const SUGGESTED_SUBTITLE = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const card = [...document.querySelectorAll(".suggestion-cards > li")].find((li) => words(li.querySelector("h2")) === "Capitals in this subtitle?");
  if (!card) return "No suggestion asks about a subtitle's capitals: " + [...document.querySelectorAll(".suggestion-cards h2")].map(words).join(" | ");
  const rows = [...card.querySelectorAll(".title-change > div")].map((d) => words(d.querySelector("dt")) + " " + words(d.querySelector("dd")));
  if (rows.join(" | ") !== "Book Slow Cooker Suppers | Now easy dinners from one pot | Suggested Easy Dinners from One Pot") return "The subtitle's suggestion reads “" + rows.join(" | ") + "”";
  const links = [...card.querySelectorAll(".title-change a")].map((a) => words(a) + " " + a.getAttribute("href").replace(/[0-9a-f-]{36}/, "ID"));
  if (links.join(" | ") !== "Slow Cooker Suppers /sources/ID") return "The subtitle's suggestion links “" + links.join(" | ") + "”";
})()`;

// The list kept to subtitle capitals: the page shown can be accepted at
// once (Ray, 2026-12-07), and the button says how many.
const PICK_SUBTITLES = `(() => { const s = document.querySelector("#suggestion-kind"); s.value = "subtitle_case"; s.dispatchEvent(new Event("change")); })()`;
const ACCEPT_CAPITALS = `(() => {
  const cards = [...document.querySelectorAll(".suggestion-cards > li h2")].map((h) => h.textContent.trim());
  if (!cards.length || cards.some((c) => c !== "Capitals in this subtitle?")) return "Kept to subtitle capitals, the list shows: " + cards.join(" | ");
  const button = [...document.querySelectorAll(".row-actions button")].find((b) => b.textContent.trim().startsWith("Accept"));
  if (!button) return "No button accepts the subtitle capitals shown";
  const want = cards.length === 1 ? "Accept the one shown" : "Accept all " + cards.length + " shown";
  if (button.textContent.trim() !== want) return "The button reads “" + button.textContent.trim() + "”, for " + cards.length;
})()`;

// ISBNdb's title, in place of ours (isbndb_titles.py, users.sql): a book's
// page shows it, with its publisher and year, and says where they're from;
// its edit form has ours and says why the page differs; and one not plainly
// ours is asked about in Suggestions.
const ISBNDB_SHOWN = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  if (words(document.querySelector("h1")) !== "Shown from ISBNdb") return "The book's heading is “" + words(document.querySelector("h1")) + "”, not ISBNdb's title";
  const sub = words(document.querySelector(".page-band .subtitle"));
  if (!sub.endsWith("and Other Bakes")) return "The book's subtitle is “" + sub + "”, not ISBNdb's";
  if (!document.title.startsWith("Shown from ISBNdb · ")) return "The tab says “" + document.title + "”";
  const line = words(document.querySelector(".edition-line"));
  if (!line.startsWith("Harbour Press, 2021.")) return "The edition says “" + line + "”, not ISBNdb's publisher and year";
  // Its page count, binding and language, which we don't record.
  for (const fact of ["Paperback, 1,240 pages.", "French."]) {
    if (!line.includes(fact)) return "The edition says “" + line + "”, not “" + fact + "”";
  }
  // The publisher's description: its paragraphs, its list, and whose.
  const about = document.querySelector("section.synopsis");
  if (words(about?.querySelector("h2")) !== "About this book") return "There's no “About this book”";
  const said = [...about.querySelectorAll("p, li")].map(words);
  // Whole: cut to four lines, its entry pressed "Read more" first.
  const wanted = ["Bakes for every day, and Lopadotemachoselachogaleokranioleipsanodrimhypotrimmatosilph for the rest.", "Inside:", "Cakes", "Pies"];
  if (said.slice(0, -1).join(" | ") !== wanted.join(" | ")) return "About this book reads “" + said.join(" | ") + "”";
  if (!said.at(-1).startsWith("The publisher's description, from ISBNdb.")) return "About this book ends “" + said.at(-1) + "”";
  if (about.querySelectorAll("ul > li").length !== 2) return "The description's list isn't a list";
  const credit = words(document.querySelector(".credit-line"));
  if (!credit.includes("from ISBNdb and Open Library")) return "The credit line reads “" + credit + "”";
  // An author from ISBNdb a moderator accepted: named, with no author's
  // page to link to (isbndb_authors.py).
  const credits = document.querySelector(".page-band .credits");
  if (words(credits) !== "by Tess Lopadotemachoselachogaleokranioleipsanodrimhypotrimmatosilph") return "The credits read “" + words(credits) + "”, not ISBNdb's author";
  if (credits.querySelector("a")) return "ISBNdb's author links to an author's page";
})()`;
const ISBNDB_EXPLAINED = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const title = document.getElementById("book-title");
  if (title?.value !== "Shown From Isbndb") return "The form's title is “" + title?.value + "”, not ours";
  const note = document.getElementById("book-title-isbndb");
  if (!note || title.getAttribute("aria-describedby") !== "book-title-isbndb") return "The title doesn't say the page shows ISBNdb's";
  if (!words(note).includes("“Shown from ISBNdb: Lopadotemacho")) return "The note reads “" + words(note) + "”";
  const edition = document.getElementById("edition-isbndb-0");
  if (!words(edition).includes("Harbour Press, 2021")) return "The edition's note reads “" + words(edition) + "”";
  if (document.getElementById("edition-publisher-0")?.getAttribute("aria-describedby") !== "edition-isbndb-0") return "The edition's publisher doesn't point to its note";
  const keep = [...document.querySelectorAll("form button")].find((b) => words(b) === "Keep our title");
  if (!keep || keep.getAttribute("type") !== "button") return "There's no “Keep our title” beside ISBNdb's, or it would send the form";
  const names = document.getElementById("book-isbndb-authors");
  if (!words(names).startsWith("The book's page also names, from ISBNdb: Tess Lopadotemachoselachogaleokranioleipsanodrimhypotrimmatosilph.")) return "The note on ISBNdb's authors reads “" + words(names) + "”";
  const hide = [...document.querySelectorAll("form button")].find((b) => words(b) === "Don't show Tess Lopadotemachoselachogaleokranioleipsanodrimhypotrimmatosilph");
  if (!hide || hide.getAttribute("type") !== "button") return "There's no “Don't show” for ISBNdb's author, or it would send the form";
})()`;
// Ours kept by a moderator: the form says the page shows ours, names
// ISBNdb's, and offers it back (Ray, 2026-12-08: "sounds good").
const TITLE_KEPT = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const note = document.getElementById("book-title-isbndb");
  if (words(note) !== "The book's page shows this title, not ISBNdb's “Kept Et Back”.") return "The kept title's note reads “" + words(note) + "”";
  if (document.getElementById("book-title")?.getAttribute("aria-describedby") !== "book-title-isbndb") return "The title doesn't point to its note";
  const back = [...document.querySelectorAll("form button")].find((b) => words(b) === "Show ISBNdb's title");
  if (!back || back.getAttribute("type") !== "button") return "There's no “Show ISBNdb's title” to offer it back";
})()`;
// A recipe's page names its book as the book's page does: ISBNdb's title.
const NAMED_AS_SHOWN = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  // Each link that names the book: not "All 3 recipes", which leads to it
  // by saying how many it has (.more-from).
  const named = [...document.querySelectorAll("a")].filter((a) => /^\\/sources\\/[0-9a-f-]{36}$/.test(a.getAttribute("href") ?? "") && !a.closest(".more-from")).map(words);
  if (!named.length || named.some((n) => n !== "Shown from ISBNdb")) return "The recipe names its book “" + named.join(" | ") + "”, not as its page does";
  if (!document.title.includes(" · Shown from ISBNdb · ")) return "The tab says “" + document.title + "”";
  const credits = words(document.querySelector(".find-credits"));
  if (!credits.endsWith("Tess Lopadotemachoselachogaleokranioleipsanodrimhypotrimmatosilph")) return "The recipe credits its book “" + credits + "”, without the name ISBNdb gives that a moderator accepted";
})()`;
const PICK_ISBNDB_TITLES = `(() => { const s = document.querySelector("#suggestion-kind"); s.value = "isbndb_title"; s.dispatchEvent(new Event("change")); })()`;
const SUGGESTED_ISBNDB_TITLE = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const cards = [...document.querySelectorAll(".suggestion-cards > li")];
  if (cards.length !== 1 || words(cards[0].querySelector("h2")) !== "Show ISBNdb's title on this book's pages?") return "Kept to ISBNdb's titles, the list shows: " + cards.map((c) => words(c.querySelector("h2"))).join(" | ");
  const rows = [...cards[0].querySelectorAll(".title-change > div")].map((d) => words(d.querySelector("dt")) + " " + words(d.querySelector("dd")));
  if (rows.join(" | ") !== "Ours Asked About Its Title | ISBNdb's Another Almanac Entirely") return "ISBNdb's suggestion reads “" + rows.join(" | ") + "”";
})()`;
const PICK_ISBNDB_AUTHORS = `(() => { const s = document.querySelector("#suggestion-kind"); s.value = "isbndb_author"; s.dispatchEvent(new Event("change")); })()`;
const SUGGESTED_ISBNDB_AUTHOR = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const cards = [...document.querySelectorAll(".suggestion-cards > li")];
  if (cards.length !== 1 || words(cards[0].querySelector("h2")) !== "Show ISBNdb's author on this book's pages?") return "Kept to ISBNdb's authors, the list shows: " + cards.map((c) => words(c.querySelector("h2"))).join(" | ");
  const rows = [...cards[0].querySelectorAll(".title-change > div")].map((d) => words(d.querySelector("dt")) + " " + words(d.querySelector("dd")));
  if (rows.join(" | ") !== "Book Asked About Its Title | ISBNdb names Oli Other") return "ISBNdb's author suggestion reads “" + rows.join(" | ") + "”";
  if (![...cards[0].querySelectorAll("button")].some((b) => words(b) === "Accept")) return "ISBNdb's author can't be accepted";
})()`;
const PICK_ISBNDB_EDITIONS = `(() => { const s = document.querySelector("#suggestion-kind"); s.value = "isbndb_edition"; s.dispatchEvent(new Event("change")); })()`;
const SUGGESTED_ISBNDB_EDITION = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const cards = [...document.querySelectorAll(".suggestion-cards > li")];
  if (cards.length !== 1 || words(cards[0].querySelector("h2")) !== "Add this edition to the book?") return "Kept to ISBNdb's editions, the list shows: " + cards.map((c) => words(c.querySelector("h2"))).join(" | ");
  const rows = [...cards[0].querySelectorAll(".title-change > div")].map((d) => words(d.querySelector("dt")) + " " + words(d.querySelector("dd")));
  if (rows.join(" | ") !== "Book Asked About Its Title | ISBN 9780000000019") return "ISBNdb's edition suggestion reads “" + rows.join(" | ") + "”";
  if (![...cards[0].querySelectorAll("button")].some((b) => words(b) === "Accept")) return "ISBNdb's edition can't be accepted";
})()`;
const PICK_ISBNDB_TAGS = `(() => { const s = document.querySelector("#suggestion-kind"); s.value = "isbndb_tag"; s.dispatchEvent(new Event("change")); })()`;
const SUGGESTED_ISBNDB_TAG = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const cards = [...document.querySelectorAll(".suggestion-cards > li")];
  if (cards.length !== 1 || words(cards[0].querySelector("h2")) !== "Tag this book Thai?") return "Kept to ISBNdb's subjects, the list shows: " + cards.map((c) => words(c.querySelector("h2"))).join(" | ");
  const rows = [...cards[0].querySelectorAll(".title-change > div")].map((d) => words(d.querySelector("dt")) + " " + words(d.querySelector("dd")));
  if (rows.join(" | ") !== "Book Asked About Its Title | Tag Thai, a cuisine | ISBNdb files it under Cooking, Thai") return "ISBNdb's subject suggestion reads “" + rows.join(" | ") + "”";
  if (![...cards[0].querySelectorAll("button")].some((b) => words(b) === "Accept")) return "ISBNdb's subject can't be accepted";
})()`;

const SUGGESTED_FAMILY = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const counting = [...document.querySelectorAll(".suggestion-cards > li")].filter((li) => words(li.querySelector("h2")) === "Does one count as the other?");
  // One that something else suggested is one of no family, and is decided
  // by itself.
  const cards = counting.filter((li) => words(li.querySelector(".suggestion-reason")).startsWith("Its name ends with"));
  if (counting.length === cards.length) return "The queue has no “counts as” suggestion but the families'";
  if (counting.some((li) => !cards.includes(li) && li.querySelector("button.accept-family"))) return "A suggestion that isn't one of a family can be accepted with one";
  const said = cards.map((li) => words(li.querySelector("p")) + ": " + words(li.querySelector(".suggestion-reason")) + " " + [...li.querySelectorAll("button")].map(words).join(", "));
  const wanted = [
    "Pearl onion counts as Onion: Its name ends with “Onion”, one of the Onion family. Accept, Accept for all 2 in the Onion family, Dismiss",
    "Red pearl onion counts as Pearl onion: Its name ends with “Pearl onion”, one of the Onion family. Accept, Accept for all 2 in the Onion family, Dismiss",
  ];
  if (said.sort().join(" | ") !== wanted.join(" | ")) return "The onion family's suggestions read “" + said.join(" | ") + "”";
  const links = [...cards[0].querySelectorAll("p a")].map((a) => (a.getAttribute("href") ?? "").replace(/[0-9a-f-]{36}/, "ID"));
  if (links.join() !== "/ingredients/ID,/ingredients/ID") return "A suggestion's ingredients lead to “" + links.join(" | ") + "”";
  if (![...document.querySelectorAll(".row-actions button")].some((b) => words(b) === "Suggest ingredient families")) return "An administrator has no “Suggest ingredient families”";
  return "";
})()`;
// Installing the site as an app (Ray, 2026-11-17: the installable web
// app, for now). Whether a browser offers to is Chrome's to say, and an
// entry can ask it (how.installable): of the manifest as it was it said
// "start-url-not-valid", and no browser offered. The footer has a button
// only while there is an offer. Chrome makes a real one here, which can't
// be pressed by a script; so one is made by hand, as Chrome makes it, and
// the button asks that one's question once and goes.
// An iPhone, and an iPad asking for the desktop site, which says it's a
// Mac and has a touch screen (how.ua). Safari offers nothing a page can
// take up, so the footer's button says how instead, when pressed.
const IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 Mobile/15E148 Safari/604.1";
const MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 Safari/605.1.15";
const INSTALL_HOW = (shown) => `(async () => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const how = document.getElementById("install-how");
  const button = document.querySelector('.site-footer button[aria-controls="install-how"]');
  if (!${shown}) return how || button ? "A computer is told how to install the app on an iPhone" : "";
  if (!how || !button) return "On an iPhone the footer doesn't say how to install the app";
  if (document.querySelectorAll(".site-footer .install-app").length !== 1) return "The footer has more than one way to install the app";
  if (words(button) !== "Install the app" || button.type !== "button") return "The footer's button reads “" + words(button) + "”";
  if (button.getAttribute("aria-expanded") !== "false" || !how.hidden) return "How to install it is shown before anyone asked";
  button.click();
  await new Promise((r) => setTimeout(r, 100));
  if (button.getAttribute("aria-expanded") !== "true" || how.hidden || !how.getClientRects().length) return "Pressed, the button doesn't show how to install it";
  if (!/tap Share .*, then Add to Home Screen\\./.test(words(how))) return "How to install it says “" + words(how) + "”";
  return "";
})()`;
// The same, from the header's Menu, where there is one (up to 62rem):
// "iphone", it says how, and the Menu stays open to read it; "offer", it
// asks the browser's question once and goes.
const MENU_INSTALL = (kind) => `(async () => {
  if (!matchMedia("(max-width: 62rem)").matches) return "";
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const menu = document.querySelector('.site-header button[aria-controls="phone-menu"]');
  if (!menu) return "There's no Menu";
  menu.click();
  await new Promise((r) => setTimeout(r, 100));
  const items = [...document.querySelectorAll("#phone-menu button")].filter((b) => words(b) === "Install the app");
  if (items.length !== 1) return "The Menu has " + items.length + " “Install the app”";
  const [item] = items;
  if (!item.getClientRects().length || item.type !== "button") return "The Menu's “Install the app” can't be pressed";
  if (${JSON.stringify(kind)} === "offer") {
    item.click();
    await new Promise((r) => setTimeout(r, 200));
    if (window.__asked !== 1) return "Pressing the Menu's asked the browser " + (window.__asked ?? 0) + " times";
    return document.querySelector("#phone-menu .install") ? "Once answered, the Menu still offers to install the app" : "";
  }
  const how = document.getElementById("menu-install-how");
  if (!how || item.getAttribute("aria-controls") !== "menu-install-how") return "On an iPhone the Menu's “Install the app” doesn't say how";
  if (item.getAttribute("aria-expanded") !== "false" || !how.hidden) return "In the Menu, how to install it is shown before anyone asked";
  item.click();
  await new Promise((r) => setTimeout(r, 100));
  if (item.getAttribute("aria-expanded") !== "true" || how.hidden || !how.getClientRects().length) return "Pressed, the Menu's “Install the app” doesn't show how";
  if (!/tap Share .*, then Add to Home Screen\\./.test(words(how))) return "In the Menu, how to install it says “" + words(how) + "”";
  if (menu.getAttribute("aria-expanded") !== "true") return "Pressing “Install the app” closed the Menu before it could be read";
  return words(how) === words(document.getElementById("install-how")) ? "" : "The Menu and the footer say different things";
})()`;
const OFFER_INSTALL = `(async () => {
  const offer = new Event("beforeinstallprompt", { cancelable: true });
  offer.prompt = async () => { window.__asked = (window.__asked ?? 0) + 1; };
  offer.userChoice = Promise.resolve({ outcome: "dismissed" });
  window.dispatchEvent(offer);
  window.__barStopped = offer.defaultPrevented;
  await new Promise((r) => setTimeout(r, 200));
})()`;
const INSTALL_OFFERED = `(async () => {
  if (!window.__barStopped) return "The browser's own bar isn't held back for the footer's button";
  const button = document.querySelector(".site-footer button.install-app");
  if (!button) return "With the browser's offer, the footer has no button to install the app";
  if (button.textContent.replace(/\\s+/g, " ").trim() !== "Install the app" || button.type !== "button") return "The footer's button reads “" + button.textContent.trim() + "”";
  button.click();
  await new Promise((r) => setTimeout(r, 200));
  if (window.__asked !== 1) return "Pressing it asked the browser " + (window.__asked ?? 0) + " times";
  if (document.querySelector(".site-footer .install-app")) return "Once answered, the button is still there, with no offer behind it";
  return "";
})()`;
// A page opened with no connection (how.offline): the site's own page says
// so, where the browser's error was, at the address that was asked for,
// which "Try again" asks for again. It is the one thing kept on the
// device, so it draws on nothing else of the site's; and it is in the
// theme the rest is in.
const OFFLINE_PAGE = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  if (words(document.querySelector("h1")) !== "No connection") return "With no connection the page is headed “" + words(document.querySelector("h1")) + "”, titled “" + document.title + "”";
  if (document.title !== "No connection · OpenLarder") return "The page with no connection is titled “" + document.title + "”";
  if (location.pathname + location.search !== "/search?q=biscuits") return "The address is " + location.pathname + location.search + ", not the page asked for";
  const again = [...document.querySelectorAll("a")].find((a) => words(a) === "Try again");
  if (!again || again.href !== location.href) return "“Try again” leads to " + (again ? again.href : "nothing") + ", not the page asked for";
  const fetched = document.querySelectorAll('link[rel="stylesheet"], script[src], img, link[rel="preload"], iframe');
  if (fetched.length) return "The page asks for " + fetched.length + " thing(s) that can't arrive with no connection";
  const dark = matchMedia("(prefers-color-scheme: dark)").matches;
  const ground = getComputedStyle(document.body).backgroundColor;
  if (ground !== (dark ? "rgb(20, 32, 26)" : "rgb(250, 246, 236)")) return "In the " + (dark ? "dark" : "light") + " theme its background is " + ground;
  if (document.querySelector('meta[name="robots"]')?.content !== "noindex") return "The page with no connection may be indexed";
  return "";
})()`;
// A copy of what is someone's, kept on a device to read with no connection
// (Ray, 2026-11-17: "only where switched on"). The switch is on Account's
// page, off to begin with, and says what switching it on leaves behind.
const KEPT_SWITCH_OFF = `(async () => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const panel = document.querySelector(".kept-here");
  if (!panel) return "Account's page has nothing about this device";
  if (words(panel.querySelector("h2")) !== "This device") return "The panel is headed “" + words(panel.querySelector("h2")) + "”";
  const box = panel.querySelector('input[type="checkbox"]#keep-here');
  if (!box) return "The panel has no switch";
  for (let i = 0; i < 50 && box.disabled; i++) await new Promise((r) => setTimeout(r, 100));
  if (box.checked || box.disabled) return "The switch is " + (box.checked ? "on" : "not to be pressed") + " before anyone has pressed it";
  if (words(box.closest("label")) !== "Keep my kitchen on this device") return "The switch is labelled “" + words(box.closest("label")) + "”";
  const help = words(document.getElementById(box.getAttribute("aria-describedby")));
  if (!help.includes("stays on this device until you switch this off or sign out") || !help.includes("Leave it off on a computer you share")) return "The switch is explained “" + help + "”";
  if (await caches.has("openlarder-yours-v1")) return "A copy is kept on this device with the switch off";
  return "";
})()`;
// Switched on as a person would (how.kept, how.leaving): the box pressed,
// and the copy waited for. Answers what went wrong, or nothing.
const KEEP_HERE = `(async () => {
  if (!("serviceWorker" in navigator)) return "This browser has no service workers";
  await navigator.serviceWorker.ready;
  for (let i = 0; i < 100 && !navigator.serviceWorker.controller; i++) await new Promise((r) => setTimeout(r, 100));
  const box = document.getElementById("keep-here");
  if (!box) return "Account's page has no switch to keep a copy";
  for (let i = 0; i < 50 && box.disabled; i++) await new Promise((r) => setTimeout(r, 100));
  box.click();
  const said = () => (document.querySelector(".kept-here .status, .kept-here .error")?.textContent ?? "").replace(/\\s+/g, " ").trim();
  for (let i = 0; i < 200 && said() !== "A copy is kept on this device."; i++) await new Promise((r) => setTimeout(r, 100));
  if (said() !== "A copy is kept on this device.") return "Switched on, the panel says “" + said() + "”";
  return (await caches.has("openlarder-yours-v1")) ? "" : "The panel says a copy is kept, and none is";
})()`;
// With no connection, one of the four pages is the copy: drawn as it was,
// under a band that says it is a copy and how old.
const KEPT_PAGE = (heading, has) => `(async () => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  if (words(document.querySelector("h1")) !== ${JSON.stringify(heading)}) return "With no connection the page is headed “" + words(document.querySelector("h1")) + "”, titled “" + document.title + "”";
  const band = document.querySelector('aside.kept-notice[role="status"]');
  const said = words(band);
  if (!/^No connection\\. This is the copy kept on this device, as it was on .*\\d{4}.*\\. Changes can't be saved until you're back online\\.$/.test(said)) return "The band says “" + said + "”";
  if (document.querySelector(".site-header") && !(band.compareDocumentPosition(document.querySelector("main")) & Node.DOCUMENT_POSITION_FOLLOWING)) return "The band isn't above the page";
  const shown = words(document.querySelector("main"));
  if (!shown.includes(${JSON.stringify(has)})) return "The page from the copy doesn't show “${has}”";
  if (/couldn't be loaded|Loading…/.test(shown)) return "The page from the copy says “" + shown.slice(0, 120) + "”";
  return (await caches.has("openlarder-yours-v1")) ? "" : "The copy is gone while it's being read";
})()`;
// And a page that isn't one of the four is the page for no connection,
// which leads to the four.
const KEPT_LINKS = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  if (words(document.querySelector("h1")) !== "No connection") return "With no connection the page is headed “" + words(document.querySelector("h1")) + "”";
  const nav = document.querySelector("nav#kept");
  if (!nav || nav.hidden || !nav.getClientRects().length) return "The page for no connection doesn't lead to what's kept on this device";
  const links = [...nav.querySelectorAll("a")].map((a) => words(a) + " " + a.getAttribute("href"));
  if (links.join(" | ") !== "Larder /larder | Shelf /shelf | Equipment /equipment/mine | Saved recipes /saved") return "What's kept is listed as “" + links.join(" | ") + "”";
  return words(nav.querySelector("h2")) === "Kept on this device" ? "" : "The list is headed “" + words(nav.querySelector("h2")) + "”";
})()`;
// Signing out by the site's own form takes the copy off the device
// (how.leaving, which signs out for real, with a session of its own).
const LEFT = `(async () => {
  if (await caches.has("openlarder-yours-v1")) return "Signed out, the copy is still on the device";
  if (!document.querySelector('a[href^="/api/auth/login"]')) return "After signing out the page doesn't offer to sign in";
  return "";
})()`;
// Only a moderator has them, and the way to add to the list.
const NO_TOOLS = `document.querySelector("#admin-bar .admin-bar, .fix-ingredient, .add-panel") ? "Someone who isn't a moderator is shown the tools" : ""`;
const ADD_EQUIPMENT = `(() => {
  const panel = document.querySelector("main details.add-panel");
  if (panel?.querySelector("summary")?.textContent.trim() !== "Add equipment") return "A moderator has no “Add equipment” on the list";
  if (innerWidth < 640 && !panel.open) return "“Add equipment” didn't open";
  return panel.querySelector("#new-equipment") && panel.querySelector('input[type="checkbox"]') ? "" : "“Add equipment” has no name box, or no way to say any kitchen has one";
})()`;
// What a piece of equipment's page says under its name.
const EQUIPMENT_SAYS = (words) => `(() => {
  const said = [...document.querySelectorAll(".equipment-page .status")].map((p) => p.textContent.replace(/\\s+/g, " ").trim());
  return said.includes(${JSON.stringify(words)}) ? "" : "The page says “" + said.join("” and “") + "”, not “${words}”";
})()`;
// A breadcrumb stops at the page's parent (Ray's round 5 list, item 4,
// 2026-11-15): its last part had been the page's own title, above the same
// words as the heading. On a phone it's one link back, with its chevron,
// on one line however long the parent's name, and still 44px to tap.
const CRUMBS = `(() => {
  const nav = document.querySelector("nav.crumbs");
  if (!nav) return "The page has no breadcrumb";
  // Each part is a link to somewhere else. The page's own title was the
  // one that wasn't a link. (Not by its words: a recipe may be named as
  // its book is, and the check's long one is.)
  const shown = [...nav.querySelectorAll("a, span:not([aria-hidden])")].filter((e) => e.getClientRects().length);
  if (!shown.length) return "The breadcrumb shows nothing";
  const here = shown.find((e) => e.tagName !== "A" || new URL(e.href).pathname === location.pathname);
  if (here) return 'The breadcrumb ends at the page itself ("' + here.textContent.trim().slice(0, 40) + '"), not its parent';
  if (!matchMedia("(max-width: 40rem)").matches) return "";
  if (shown.length !== 1 || shown[0].tagName !== "A")
    return "On a phone the breadcrumb shows " + shown.length + " parts, not the one link back";
  const height = Math.round(shown[0].getBoundingClientRect().height);
  if (height < 44 || height > 50) return "The link back is " + height + "px tall, not one line 44px to tap";
  if (!getComputedStyle(shown[0], "::before").content.includes("‹")) return "The link back has no chevron";
  return "";
})()`;
// The admin bar: its links in the bar on a wide screen; on a phone one row,
// with a button that says `label` (the admin page's name, or "This
// ingredient" on a page's own bar: Ray's round 5 list, item 5), and the
// links only once it's pressed, each then tall enough for a thumb.
const ADMIN_BAR = (label) => `(() => {
  const bar = document.querySelector("#admin-bar .admin-bar");
  if (!bar) return "the admin bar isn't shown";
  const button = bar.querySelector(".bar-toggle");
  if (!button) return "the admin bar has no button to fold its links under on a phone";
  const links = [...bar.querySelectorAll("a")].filter((a) => a.getClientRects().length);
  if (innerWidth >= 640)
    return links.length && !button.getClientRects().length ? "" : "the admin bar's links aren't in the bar on a wide screen";
  if (!button.textContent.includes(${JSON.stringify(label)}))
    return "the admin bar's button says " + JSON.stringify(button.textContent.trim()) + ", not " + ${JSON.stringify(JSON.stringify(label))};
  if (button.getAttribute("aria-expanded") === "true") {
    if (!links.length) return "the admin bar's button didn't open its links";
    const low = links.find((a) => a.getBoundingClientRect().height < 44);
    return low ? "the admin bar's link " + JSON.stringify(low.textContent.trim()) + " is " + Math.round(low.getBoundingClientRect().height) + "px tall, under 44px" : "";
  }
  if (links.length) return "the admin bar's links show on a phone before its button is pressed";
  const tall = Math.round(bar.getBoundingClientRect().height);
  if (tall > 56) return "the admin bar is " + tall + "px tall on a phone, more than one row";
  return "";
})()`;
const OPEN_HOW = `document.querySelector("main details.how").open = true`;
const OPEN_BAR = `document.querySelector(".bar-toggle").click()`;
// An author's bar offers the other author of the same name, to merge.
const DUPLICATE_SAID = `document.querySelector("#admin-bar").textContent.includes("Possible duplicate:") ? "" : "The author's admin bar doesn't offer the other author of that name"`;
// Saved recipes (Ray's round 5 list, item 6, 2026-11-15): a card has its
// tab's one move and "Remove", on one row; both are plain buttons, not
// toggles, named with the recipe; and on a phone a card whose title is one
// line is under 150px tall (it was 209px, with the two pills stacked).
const SAVED_CARDS = (move) => `(() => {
  const cards = [...document.querySelectorAll(".saved-page .index-list .index-row")].filter((c) => c.querySelector("h3") && c.querySelector("button"));
  if (!cards.length) return "Saved recipes shows no card with buttons";
  for (const card of cards) {
    const heading = card.querySelector("h3");
    const title = heading.textContent.trim();
    const buttons = [...card.querySelectorAll("button")];
    const words = buttons.map((b) => b.textContent.trim()).join(", ");
    if (words !== ${JSON.stringify(move + ", Remove")}) return "A saved recipe's buttons are " + JSON.stringify(words) + ", not " + ${JSON.stringify(JSON.stringify(move + ", Remove"))};
    const wrong = buttons.find((b) => b.hasAttribute("aria-pressed") || b.getAttribute("aria-label") !== b.textContent.trim() + ": " + title);
    if (wrong) return "A saved recipe's button " + JSON.stringify(wrong.textContent.trim()) + " is a toggle, or isn't named with its recipe";
    const middles = buttons.map((b) => b.getBoundingClientRect()).map((r) => r.top + r.height / 2);
    if (Math.abs(middles[0] - middles[1]) > 2) return "A saved recipe's two buttons aren't on one row";
    const lines = Math.round(heading.getBoundingClientRect().height / parseFloat(getComputedStyle(heading).lineHeight));
    const tall = Math.round(card.getBoundingClientRect().height);
    if (innerWidth < 640 && lines === 1 && tall >= 150) return "A saved recipe's card with a one-line title is " + tall + "px tall on a phone, not under 150px";
  }
  return "";
})()`;
// A list shared with you that you can't change has no buttons.
const SAVED_READ_ONLY = `document.querySelector(".saved-page .index-list .index-row") && !document.querySelector(".saved-page .index-list button") ? "" : "A saved list that can't be changed shows no cards, or shows buttons"`;
// A click is only made on a phone (how.then), so what it should leave is
// only asked there.
const onPhone = (expect) => `innerWidth >= 640 ? "" : (${expect})`;
const OPEN_COOKED = `[...document.querySelectorAll(".saved-page .band-tabs button")].find((b) => b.textContent.trim().startsWith("Cooked")).click()`;
// Pressing a card's button, without the server being told: four browsers
// look at this page at once, in both themes, and a real press would move
// the recipe for all of them. The page changes itself first and isn't
// loaded again after, so what it shows is what a real press shows. And a
// wait of five seconds or more is over in a twentieth of one, so the line's
// eight seconds can be seen to pass: with focus on Undo they aren't
// counted, and the line is still there when axe has finished with it
// (Ray, 2026-11-15: the line stays while focus is on Undo); once focus
// has left, it goes.
const SAVED_PRESS = (words) => `(() => {
  const real = window.fetch;
  window.fetch = (url, init) =>
    init?.method && init.method !== "GET" && String(url).startsWith("/api/saved/")
      ? Promise.resolve(new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } }))
      : real(url, init);
  const later = window.setTimeout;
  window.setTimeout = (f, ms, ...rest) => later(f, ms >= 5000 ? 50 : ms, ...rest);
  [...document.querySelectorAll(".saved-page .index-list .index-row button")].find((b) => b.textContent.trim() === ${JSON.stringify(words)}).click();
})()`;
// And what it shows then: a line where the card was, which names the
// recipe (says: its words, as a pattern with the title in brackets), with
// the same words in the live region, and focus on its Undo.
const SAVED_DONE = (says) => `(() => {
  const words = (e) => (e?.innerText ?? "").replace(/\\s+/g, " ").trim();
  const line = document.querySelector(".saved-page .done-line");
  if (!line) return "Saved recipes shows no line where the card was";
  const said = words(line).match(new RegExp(${JSON.stringify("^(" + says + ") Undo$")}));
  if (!said) return "The line where a saved recipe was says " + JSON.stringify(words(line));
  const live = document.querySelector(".saved-page [aria-live]").textContent.trim();
  if (live !== said[1]) return "The live region says " + JSON.stringify(live) + ", not the line's words";
  const focus = document.activeElement;
  if (!line.contains(focus) || focus.textContent.trim() !== "Undo") return "Focus isn't on Undo after a saved recipe's card goes";
  if (focus.getAttribute("aria-label") !== "Undo: " + said[2]) return "Undo isn't named with its recipe";
  if (focus.getBoundingClientRect().right > innerWidth || line.getBoundingClientRect().height < 44) return "The line with Undo is under 44px tall, or Undo is off the screen";
  return "";
})()`;
// Saved recipes (the redesign spec's 3.8): the tabs on the band, standing
// on its lower edge, one pressed, each with its count and 44px to tap; the
// list no wider than 900px; and each recipe says when it was saved.
const SAVED_BAND = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const tabs = [...document.querySelectorAll(".saved-page .page-band .band-tabs button")];
  if (tabs.map(words).join(" | ").replace(/\\d+/g, "N") !== "Want to cook N | Cooked N | Notes N") return "The band's tabs are “" + tabs.map(words).join(" | ") + "”";
  const pressed = tabs.filter((b) => b.getAttribute("aria-pressed") === "true");
  if (pressed.length !== 1 || !words(pressed[0]).startsWith("Want to cook")) return "The pressed tab is “" + pressed.map(words).join() + "”";
  const low = tabs.find((b) => b.getBoundingClientRect().height < 44);
  if (low) return "The tab “" + words(low) + "” is " + Math.round(low.getBoundingClientRect().height) + "px to tap";
  const band = document.querySelector(".saved-page .page-band").getBoundingClientRect();
  if (Math.abs(pressed[0].getBoundingClientRect().bottom - band.bottom) > 1) return "The tabs don't stand on the band's lower edge";
  const list = document.querySelector(".saved-page .index-list")?.getBoundingClientRect();
  if (!list || list.width > 900) return "The list is " + Math.round(list?.width ?? 0) + "px wide, not 900px at most";
  const where = [...document.querySelectorAll(".saved-page .index-row .index-where")].map(words);
  if (where.some((w) => !/ · saved \\S.*\\d$/.test(w))) return "A saved recipe doesn't say when it was saved: “" + where.join(" | ") + "”";
  return "";
})()`;
// Focus taken off Undo, and the line's time left to pass: the line has
// gone, and the card it stood for hasn't come back.
const SAVED_LEAVE = `(async () => {
  // Once the page has put focus on Undo, which it does after it has drawn
  // the line.
  await new Promise((r) => setTimeout(r, 100));
  const cards = document.querySelectorAll(".saved-page .index-list > li").length;
  if (document.activeElement.textContent.trim() !== "Undo") throw new Error("Focus isn't on Undo to take off it");
  document.activeElement.blur();
  await new Promise((r) => setTimeout(r, 400));
  window.cardsWithLine = cards;
})()`;
const SAVED_GONE = `(() => {
  if (document.querySelector(".saved-page .done-line")) return "The line where a saved recipe was is still there after focus left Undo";
  const cards = document.querySelectorAll(".saved-page .index-list > li").length;
  return cards === window.cardsWithLine - 1 ? "" : "With the line gone there are " + cards + " cards, not one fewer than the " + window.cardsWithLine + " with it";
})()`;
// Search, kept to what can be made now: every recipe listed has everything,
// and with none to list, the next step is offered.
const MAKE_NOW = `(() => {
  if (document.querySelector("#search-show")?.value !== "0") return "a link's missing=0 isn't the choice shown";
  const hits = [...document.querySelectorAll(".index-list .index-row")];
  if (hits.some((h) => !h.querySelector(".hit-have")?.textContent.includes("You have everything")))
    return "“Only what I can make now” lists a recipe that's missing something";
  if (!hits.length && !document.querySelector(".nothing button")?.textContent.includes("missing 2 or fewer"))
    return "an empty “Only what I can make now” doesn't offer two or fewer";
  return "";
})()`;
// Search's filters (Ray's round 5 list, item 9, 2026-11-15: "Filters
// probably makes sense under More options"). On a phone they are inside
// that panel and not a landmark, and above the results there is one button
// that opens anything, before a search and after (the search box opens its
// index by being typed in, and isn't a button: LiveIndex.vue). On a wide
// screen they are the rail beside the results, a landmark called
// "Filters", as before.
const FILTERS_IN_MORE = `(() => {
  const results = document.querySelector("#results");
  const panel = document.querySelector("#search-more");
  const filters = document.querySelector("main .filters");
  if (!filters || !filters.querySelector("input[type=checkbox]")) return "Search has no filters";
  if (!matchMedia("(max-width: 40rem)").matches)
    return filters.tagName === "ASIDE" && filters.getAttribute("aria-label") === "Filters" && !panel.contains(filters)
      ? ""
      : "On a wide screen the filters aren't the rail beside the results";
  if (!panel.contains(filters)) return "On a phone the filters aren't inside “More options”";
  if (filters.tagName === "ASIDE" || filters.hasAttribute("aria-label") || document.querySelector("main aside")) return "On a phone the filters are still a landmark";
  const openers = [...document.querySelectorAll('main [aria-expanded]:not([role="combobox"]), main summary')].filter(
    (e) => e.getClientRects().length && !panel.contains(e) && e.compareDocumentPosition(results) & Node.DOCUMENT_POSITION_FOLLOWING,
  );
  if (openers.length !== 1 || !openers[0].textContent.trim().startsWith("More options"))
    return "On a phone " + openers.length + " things open something above the results (" + openers.map((e) => e.textContent.trim()).join(", ") + "), not “More options” alone";
  if (openers[0].getAttribute("aria-controls") !== panel.id) return "“More options” doesn't say which panel it opens";
  const title = panel.querySelector("h2");
  if (title?.textContent.trim() !== "Filters" || !(title.compareDocumentPosition(filters) & Node.DOCUMENT_POSITION_FOLLOWING)) return "In “More options” the filters have no “Filters” heading over them";
  return "";
})()`;
// A link that arrives with a filter set: on a phone "More options" is open
// and counts it, with its box ticked inside; on a wide screen the panel
// stays shut and counts nothing, the filter being in the rail. Either way
// it is among the filters in use, above the results.
const FILTER_ARRIVED = `(() => {
  const more = document.querySelector(".more-toggle");
  const narrow = matchMedia("(max-width: 40rem)").matches;
  const words = more.textContent.trim();
  const ticked = [...document.querySelectorAll("main .filters input:checked")].filter((i) => i.getClientRects().length);
  if (!ticked.some((i) => i.closest("label").textContent.trim() === "Vegetarian")) return "The link's filter isn't shown ticked";
  if (![...document.querySelectorAll(".filter-chip")].some((c) => c.textContent.trim() === "Vegetarian")) return "The link's filter isn't among the filters in use";
  if (narrow) return more.getAttribute("aria-expanded") === "true" && words === "More options (1)" ? "" : "On a phone a link with a filter leaves “More options” " + (more.getAttribute("aria-expanded") === "true" ? "open" : "shut") + ", saying " + JSON.stringify(words);
  return more.getAttribute("aria-expanded") === "false" && words === "More options" ? "" : "On a wide screen a link with a filter has “More options” saying " + JSON.stringify(words);
})()`;
// A word that is in an ingredient's name finds the recipes with it, after
// those with the word in the title; each of those says which ingredient,
// and one with the word in its title doesn't. The box says what it reads.
const FOUND_IN = (first, other, said) => `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const label = words(document.querySelector('label[for="search-title"]'));
  if (label !== "Recipe, ingredient or book") return "The search box is labelled “" + label + "”";
  const rows = [...document.querySelectorAll(".index-list > li")];
  const titled = rows.map((r) => words(r.querySelector(".index-title")));
  if (!titled[0]?.startsWith(${JSON.stringify(first)})) return "The first found is “" + titled[0] + "”, not the one with the word in its title";
  if (rows[0].querySelector(".hit-found")) return "A recipe with the word in its title says “" + words(rows[0].querySelector(".hit-found")) + "”";
  const at = titled.indexOf(${JSON.stringify(other)});
  if (at < 1) return "“" + ${JSON.stringify(other)} + "” isn't found after it: " + titled.join(" | ");
  const why = words(rows[at].querySelector(".hit-found"));
  if (why !== ${JSON.stringify(said)}) return "“" + titled[at] + "” says “" + why + "”, not “" + ${JSON.stringify(said)} + "”";
  return "";
})()`;
// A search link made before the form was rearranged opens the same search:
// its words in the bar, and what it leaves out shown where that now is.
const OLD_LINK = `(() => {
  if (document.querySelector("#search-title")?.value !== "biscuits") return "the link's title words aren't in the bar";
  if (document.querySelector(".more-toggle")?.getAttribute("aria-expanded") !== "true")
    return "More options isn't open for a link that uses one";
  if (![...document.querySelectorAll(".filter-chip")].some((c) => c.textContent.includes("Without Aged cheddar")))
    return "what the link leaves out isn't among the filters in use";
  return "";
})()`;
// On the sources page: the cover that arrived is shown, and the one that
// failed has left the printed face with its title, not a broken picture.
// Sources from one decade, oldest first (*Ray, 2026-12-06*): the decade
// chosen is the one the address names, said with how many; each card says
// its year, from that decade, in order; and the count says which decade.
const FROM_DECADE = (decade) => `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const chosen = document.getElementById("source-decade");
  if (!chosen) return "The Sources page has no choice of when they were published";
  const label = document.querySelector('label[for="source-decade"]');
  if (words(label) !== "Published") return "The decade's choice is labelled “" + words(label) + "”";
  const option = chosen.selectedOptions[0];
  if (!/^${decade}s \\(\\d+\\)$/.test(words(option))) return "The decade chosen reads “" + words(option) + "”";
  if (![...chosen.options].some((o) => words(o) === "Any time")) return "There's no “Any time” to go back to";
  if (document.getElementById("source-sort").value !== "oldest") return "The sort isn't oldest published";
  const years = [...document.querySelectorAll(".cover-card .kind")].map((k) => Number((words(k).match(/ · (\\d{4})$/) ?? [])[1]));
  if (!years.length) return "No sources are listed from the ${decade}s";
  if (years.some((y) => !(y >= ${decade} && y <= ${decade} + 9))) return "A card's year isn't from the ${decade}s: " + years.join(", ");
  if (years.some((y, i) => i && y < years[i - 1])) return "The cards aren't oldest first: " + years.join(", ");
  if (Number(words(option).match(/\\((\\d+)\\)/)[1]) !== years.length) return "The decade says " + words(option) + " and " + years.length + " are listed";
  if (!words(document.querySelector(".results-count")).endsWith(", first published in the ${decade}s.")) return "The count reads “" + words(document.querySelector(".results-count")) + "”";
  return "";
})()`;
// Sources of one cuisine (*Ray, 2026-12-06*): the cuisine chosen is the
// one the address names, with how many; each listed is tagged with it (the
// one seeded book); the count says which; and a link leads on to every
// recipe of the cuisine, in Search.
const OF_CUISINE = (id, name) => `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const chosen = document.getElementById("source-cuisine");
  if (!chosen) return "The Sources page has no choice of cuisine";
  if (words(document.querySelector('label[for="source-cuisine"]')) !== "Cuisine") return "The cuisine's choice isn't labelled “Cuisine”";
  if (chosen.value !== ${JSON.stringify(id)} || words(chosen.selectedOptions[0]) !== ${JSON.stringify(name + " (1)")}) return "The cuisine chosen reads “" + words(chosen.selectedOptions[0]) + "”";
  if (words(chosen.options[0]) !== "Any") return "There's no “Any” to go back to";
  const titles = [...document.querySelectorAll(".cover-card strong")].map(words);
  if (titles.join() !== "The A11y Kitchen") return "Listed for ${name}: " + titles.join(", ");
  const count = words(document.querySelector(".results-count"));
  if (!count.startsWith("1 source, ${name}.")) return "The count reads “" + count + "”";
  const more = document.querySelector(".results-count a.cuisine-recipes");
  if (!more || words(more) !== "See every ${name} recipe") return "There's no way on to every ${name} recipe";
  if (new URL(more.href).pathname + new URL(more.href).search !== "/search?tag=" + ${JSON.stringify(id)}) return "“See every ${name} recipe” leads to " + more.href;
  return "";
})()`;
// The Cuisines page (*Ray, 2026-12-06*), for moderators: each cuisine
// with its countries (Italian, Italy; Mediterranean, Ray's eleven), each
// with a button that names what it takes off; choosing a country and
// pressing Add puts it on, and says so (not done here, where other views
// run at once and read the same cuisines: the PR's own run does it).
const CUISINES_PAGE = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const rows = [...document.querySelectorAll(".cuisines-admin > li")];
  const row = (name) => rows.find((li) => words(li.querySelector("h2")) === name);
  const has = (name) => [...(row(name)?.querySelectorAll(".cuisine-countries .chip") ?? [])].map((c) => words(c).replace(/ ×$/, ""));
  if (words(document.querySelector("h1")) !== "Cuisines") return "The page is headed “" + words(document.querySelector("h1")) + "”";
  if (rows.length < 14) return rows.length + " cuisines are listed";
  if (has("Italian").join() !== "Italy") return "Italian is of " + has("Italian").join(", ");
  if (has("Mediterranean").length !== 11) return "Mediterranean is of " + has("Mediterranean").join(", ");
  const off = row("Italian").querySelector(".remove-country");
  if (off?.getAttribute("aria-label") !== "Take Italy off Italian") return "Italy's button is named “" + off?.getAttribute("aria-label") + "”";
  if (!document.querySelector('label[for="' + row("Italian").querySelector("select").id + '"]')) return "Italian's choice of country has no label";
  if (has("Korean").join() !== "South Korea") return "Korean is of " + has("Korean").join(", ");
  // It was a blank choice, as nothing was chosen to begin with.
  if (words(row("Italian").querySelector("select").selectedOptions[0]) !== "Choose a country") return "Italian's choice of country shows “" + words(row("Italian").querySelector("select").selectedOptions[0]) + "”";
  return "";
})()`;
// Your books on Sources (*Ray, 2026-12-06*: your own decades and cuisines;
// the books you have, on your shelves and those shared with you). The cook
// has two, both of the 2020s, the A11y Kitchen tagged Italian; the long one
// he wants isn't his. The choice reads "Your books", the count says so,
// and the decades and cuisines are counted of his.
const YOUR_BOOKS = ({ count, titles, decade, cuisine }) => `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const chosen = document.getElementById("source-mine");
  if (!chosen) return "Signed in, Sources has no choice of your books";
  if (words(document.querySelector('label[for="source-mine"]')) !== "Show") return "The choice of your books isn't labelled “Show”";
  if (words(chosen.selectedOptions[0]) !== "Your books") return "The choice reads “" + words(chosen.selectedOptions[0]) + "”";
  const said = words(document.querySelector(".results-count"));
  if (!said.startsWith(${JSON.stringify(count)})) return "The count reads “" + said + "”";
  const listed = [...document.querySelectorAll(".cover-card strong")].map(words).sort();
  if (listed.join("|") !== ${JSON.stringify(titles.join("|"))}) return "Listed as yours: " + listed.map((t) => t.slice(0, 20)).join(", ");
  const decades = [...document.getElementById("source-decade").options].slice(1).map(words);
  if (decades.join() !== ${JSON.stringify(decade)}) return "The decades read " + decades.join(", ");
  const cuisines = [...(document.getElementById("source-cuisine")?.options ?? [])].slice(1).map(words);
  if (cuisines.join() !== ${JSON.stringify(cuisine)}) return "The cuisines read " + cuisines.join(", ");
  return "";
})()`;
// Your shelves sums them up: the decades and cuisines of the books he has,
// each leading to them on Sources.
const SHELF_THEMES = (italian) => `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const lines = [...document.querySelectorAll(".shelf-themes p")].map(words);
  if (lines.join(" / ") !== "Published 2020s (2) / Cuisine Italian (1)") return "Your shelves sums up “" + lines.join(" / ") + "”";
  const to = [...document.querySelectorAll(".shelf-themes a")].map((a) => new URL(a.href).pathname + new URL(a.href).search);
  if (to.join() !== "/sources?mine=1&decade=2020,/sources?mine=1&cuisine=" + ${JSON.stringify(italian)}) return "The summary leads to " + to.join(", ");
  return "";
})()`;
// The shelves to keep to, on the map and Sources' Your books (*Ray,
// 2026-12-06*: a family's shelf, shared, left off by choice): "Shelves",
// with a box for each of the cook's two, checked as the address says; and
// with only the loft checked, where he has nothing, the page says so.
const SHELVES_KEPT = (checked) => `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const set = document.querySelector(".shelf-picker");
  if (!set || words(set.querySelector("legend")) !== "Shelves") return "There are no “Shelves” to keep to";
  const boxes = [...set.querySelectorAll("label")].map((l) => [words(l), l.querySelector("input[type=checkbox]")?.checked]);
  if (JSON.stringify(boxes.map((b) => b[1])) !== ${JSON.stringify(JSON.stringify(checked))} || !boxes[0][0].startsWith("My shelf")) return "The shelves offered: " + boxes.map((b) => b[0].slice(0, 20) + (b[1] ? " (checked)" : "")).join(", ");
  if (${JSON.stringify(checked)}.every(Boolean)) return "";
  return document.querySelector("main")?.textContent.includes("None of the books on the shelves checked is one you have.") ? "" : "With only the loft checked, the page doesn't say none of his books is there";
})()`;
// Your cookbooks on a map (*Ray, 2026-12-06*): the cook has the A11y
// Kitchen, tagged Italian, and a book with no cuisine. Italy is shaded as
// one book's, and nothing else is; the 28 disputed places are drawn as
// nobody's; the list beside has Italy and the book, and the caption says
// the other book isn't on it.
const SHELF_MAP = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  if (words(document.querySelector("h1")) !== "Your cookbooks on a map") return "The map's page is headed “" + words(document.querySelector("h1")) + "”";
  const map = document.querySelector("svg.shelf-map");
  if (map?.getAttribute("role") !== "img") return "The map isn't an image to a screen reader";
  const caption = words(document.getElementById(map.getAttribute("aria-labelledby")));
  if (caption !== "Your books are from 1 country. Not on it: 1 of your 2 books, with no cuisine that has a country.") return "The map's caption reads “" + caption + "”";
  const shaded = [...map.querySelectorAll("path.has")].map((p) => p.dataset.code);
  if (shaded.join() !== "IT") return "The map shades " + (shaded.join(", ") || "nothing");
  if (!map.querySelector('path[data-code="IT"]').classList.contains("few")) return "Italy isn't shaded as one book's";
  if (map.querySelectorAll("path.disputed").length !== 28) return map.querySelectorAll("path.disputed").length + " disputed places are drawn";
  if (map.querySelector("path.disputed.has, path.disputed[data-code]")) return "A disputed place is drawn as a country's";
  const countries = [...document.querySelectorAll(".shelf-map-country")];
  if (countries.length !== 1 || words(countries[0].querySelector("h3")) !== "Italy 1 book") return "The list has " + countries.map((c) => words(c.querySelector("h3"))).join(", ");
  const link = countries[0].querySelector("a");
  if (words(link) !== "The A11y Kitchen" || !new URL(link.href).pathname.startsWith("/sources/")) return "Italy's book is “" + words(link) + "”";
  if (document.querySelectorAll(".shelf-map-legend li").length !== 4) return "The key has " + document.querySelectorAll(".shelf-map-legend li").length + " entries";
  return "";
})()`;
// Tapping Italy on the map: its place in the list is chosen and has the
// focus, and Italy is outlined.
const TAP_ITALY = `document.querySelector('.shelf-map path[data-code="IT"]').dispatchEvent(new MouseEvent("click", { bubbles: true }))`;
const ITALY_TAPPED = `(() => {
  const chosen = document.querySelector(".shelf-map-country.tapped-country h3");
  if (!chosen?.textContent.includes("Italy")) return "Tapping Italy chose " + (chosen?.textContent.trim() ?? "nothing");
  if (document.activeElement !== chosen) return "Tapping Italy didn't move the focus to it in the list";
  if (!document.querySelector(".shelf-map .chosen-outline")) return "Italy isn't outlined once tapped";
  return "";
})()`;
// Suggesting a cuisine (Ray, 2026-12-06): on a phone, behind More, a
// labelled box offering the cuisines and the countries, saying a country is
// taken as its cuisine, and what of the cook's is waiting.
const OPEN_SUGGEST = `document.querySelector(".fold-toggle").click(); document.querySelector("details.cuisine-suggest").open = true`;
const CUISINE_SUGGEST = `(() => {
  const box = document.querySelector("details.cuisine-suggest");
  if (!box?.open) return "The book's page has no “Suggest a cuisine” for the cook";
  const input = box.querySelector("input");
  const label = document.querySelector('label[for="' + input?.id + '"]');
  if (label?.textContent.trim() !== "A cuisine, or a country") return "The cuisine's box is labelled “" + label?.textContent.trim() + "”";
  const offered = [...(input.list?.options ?? [])].map((o) => o.value);
  if (!offered.includes("Italian") || !offered.includes("Morocco")) return "The box offers " + offered.length + " choices, not the cuisines and countries";
  if (!document.getElementById(input.getAttribute("aria-describedby"))?.textContent.includes("Morocco is Moroccan")) return "The box doesn't say a country is taken as its cuisine";
  const waiting = box.querySelector(".suggested-cuisines")?.textContent.replace(/\\s+/g, " ").trim();
  if (waiting !== "Waiting for a moderator: Moroccan.") return "What's waiting reads “" + waiting + "”";
  return "";
})()`;
// Review shows it: the book, who and what they typed, that it's new and of
// Morocco, and the name to approve it as, labelled, to change.
const REVIEW_CUISINE = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const item = [...document.querySelectorAll(".suggested-cuisine")].find((a) => words(a).includes("“morocco”"));
  if (!item) return "Review doesn't show the cuisine typed as “morocco”";
  if (words(item.querySelector("h3")) !== "The A11y Kitchen") return "The suggestion is for “" + words(item.querySelector("h3")) + "”";
  if (!words(item).includes("A new cuisine of Morocco.")) return "The suggestion doesn't say it's a new cuisine of Morocco";
  const input = item.querySelector("input");
  if (input?.value !== "Moroccan") return "It's to be approved as “" + input?.value + "”";
  if (!document.querySelector('label[for="' + input.id + '"]')) return "The cuisine's name has no label";
  const buttons = [...item.querySelectorAll("button")].map(words);
  if (buttons.join() !== "Approve,Decline") return "Its buttons are " + buttons.join(", ");
  return "";
})()`;
// Adding books by ISBN (Ray, 2026-12-06): a labelled box, described, two
// labelled choices under a legend, and a button that counts the ISBNs in
// what's typed, once each, not the rest (not pressed here: views run at
// once on the same shelf).
const TYPE_ISBNS = `(() => {
  [...document.querySelectorAll(".shelf-page .band-actions button")].find((b) => b.textContent.trim() === "Add a book by ISBN").click();
  const box = document.getElementById("shelf-isbns");
  box.value = "Love Is a Pink Cake 978-0-393-54111-3\\n0393541119\\nnot one\\n9780393541113";
  box.dispatchEvent(new Event("input"));
})()`;
const ISBNS_TYPED = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const panel = document.querySelector("details.shelf-isbn-add");
  if (!panel?.open) return "Your shelf has no “Add books by ISBN”";
  if (words(document.querySelector('label[for="shelf-isbns"]')) !== "ISBNs, one per line") return "The box isn't labelled";
  if (!words(document.getElementById(document.getElementById("shelf-isbns").getAttribute("aria-describedby"))).includes("is added, and asked to be indexed")) return "The box doesn't say what happens to a book not here";
  if (words(panel.querySelector("legend")) !== "These are books") return "The choice of have or want has no legend";
  const choices = [...panel.querySelectorAll('input[type="radio"]')].map((r) => words(r.closest("label")));
  if (choices.join() !== "I have,I've ordered,I want") return "The choices are " + choices.join(", ");
  // The cook has two shelves: which one is asked, labelled.
  const which = document.getElementById("shelf-isbns-to-shelf");
  if (words(panel.querySelector('label[for="shelf-isbns-to-shelf"]')) !== "Shelf" || which?.options.length !== 2) return "The shelf the books go on isn't asked, or isn't labelled";
  const button = words(panel.querySelector('button[type="submit"]'));
  if (button !== "Add 2 books") return "With two ISBNs typed (one twice) the button reads “" + button + "”";
  return "";
})()`;
// A file of books exported from another site, chosen on Your shelves (Ray,
// 2026-12-06: Goodreads, LibraryThing or StoryGraph; one choice for the
// file; a row with no ISBN listed, not guessed). Made up here in each
// site's shape, as other tools describe them (none documents its own), and
// handed to the file box as a person's choosing would. Not added: views run
// at once, and adding would change the cook's shelf for the rest.
const CHOOSE_FILE = (name, lines, pasted = "") => `(async () => {
  [...document.querySelectorAll(".shelf-page .band-actions button")].find((b) => b.textContent.trim() === "Add a book by ISBN").click();
  const box = document.getElementById("shelf-isbns");
  box.value = ${JSON.stringify(pasted)};
  box.dispatchEvent(new Event("input"));
  const input = document.getElementById("shelf-isbn-file");
  const chosen = new DataTransfer();
  chosen.items.add(new File([${JSON.stringify(lines)}.join("\\r\\n")], ${JSON.stringify(name)}, { type: "text/csv" }));
  input.files = chosen.files;
  input.dispatchEvent(new Event("change"));
  for (let i = 0; i < 50 && !document.querySelector(".shelf-isbn-file-said")?.textContent.trim(); i++) await new Promise((r) => setTimeout(r, 100));
  const without = document.querySelector(".shelf-isbn-without");
  if (without) without.open = true;
})()`;
const FILE_READ = ({ said, without = [], button = null, error = false }) => `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const panel = document.querySelector("details.shelf-isbn-add");
  if (words(panel?.querySelector("summary")) !== "Add books by ISBN, or from a file") return "Your shelves have no “Add books by ISBN, or from a file”";
  if (words(panel.querySelector('label[for="shelf-isbn-file"]')) !== "Or a file of your books") return "The file box isn't labelled";
  if (!words(document.getElementById(document.getElementById("shelf-isbn-file").getAttribute("aria-describedby"))).includes("only they are sent")) return "The file box doesn't say only ISBNs are sent";
  const line = panel.querySelector(".shelf-isbn-file-said");
  if (line?.getAttribute("role") !== "status") return "What the file held isn't said as a status";
  if (words(line) !== ${JSON.stringify(said)}) return "Choosing the file says “" + words(line) + "”";
  if (line.classList.contains("error") !== ${error}) return "The file's line is " + (${error} ? "not " : "") + "shown as an error";
  const listed = [...panel.querySelectorAll(".shelf-isbn-without li")].map(words);
  if (listed.join(" | ") !== ${JSON.stringify(without.join(" | "))}) return "The books with no ISBN listed: " + listed.join(" | ");
  const button = words(panel.querySelector('button[type="submit"]'));
  if (${JSON.stringify(button)} !== null && button !== ${JSON.stringify(button)}) return "After the file the button reads “" + button + "”";
  return "";
})()`;
const GOODREADS = [
  "Book Id,Title,Author,Author l-f,Additional Authors,ISBN,ISBN13,My Rating,Exclusive Shelf,Bookshelves",
  '1,"Salt, Fat, Acid, Heat",Samin Nosrat,"Nosrat, Samin",,"=""1476753830""","=""9781476753836""",5,read,',
  '2,"A Title ""Quoted"" and',
  'Broken over a Line",Someone,"One, Some",,"=""""","=""""",0,to-read,to-read',
  '3,Plenty,Yotam Ottolenghi,"Ottolenghi, Yotam",,"=""0-8118-5166-6""","=""""",4,read,',
  '4,Love Is a Pink Cake,Claire Ptak,"Ptak, Claire",,"=""0393541118""","=""9780393541113""",0,to-read,',
];
const STORYGRAPH = [
  "﻿Title,Authors,Contributors,ISBN/UID,Format,Read Status,Date Added",
  "Jolene,Dolly Cook,,9780393541113,hardcover,to-read,2026/12/06",
  `${LONG},${LONG},,8f1c2a7e-uid-not-an-isbn,digital,read,2026/12/06`,
];
// Opened in a spreadsheet and saved: an ISBN kept as a number, its last
// digits gone (made-up books).
const SPREADSHEET = [
  "Title,Author,ISBN13",
  "Harbour Suppers,Ann Author,9780000000019",
  "Lost Digits,Oli Other,9.78E+12",
];
const LIBRARYTHING = [
  "Book Id\tTitle\tPrimary Author\tISBNs\tISBN\tCollections",
  "9\tFalastin\tSami Tamimi\t1785038737, 9781785038730\t[1785038737]\tYour library",
  "10\tGran's Notebook\tGran\t\t\tYour library",
  "11\tTen With an X\tX Author\t080442957x\t\tWishlist",
];
// Ticking books for your shelf (Ray, 2026-12-06: "tick books in lists"):
// the button says it's pressed, Add pressed with nothing ticked says why
// (nothing is sent), and then one book ticked, which takes that away. Not added: views run at
// once, and adding would change the cook's shelf for the rest.
const TICK_BOOKS = `(async () => {
  const wait = async (ok) => { for (let i = 0; i < 50 && !ok(); i++) await new Promise((r) => setTimeout(r, 100)); };
  document.querySelector(".choose-toggle button").click();
  await wait(() => document.querySelector(".shelf-choose-bar"));
  [...document.querySelectorAll(".shelf-choose-bar button")].find((b) => b.textContent.trim() === "Add them").click();
  await wait(() => document.querySelector(".ticked-said")?.textContent.trim());
  window.saidWithNone = document.querySelector(".ticked-said").textContent.trim();
  document.querySelector(".choose-book input").click();
  await wait(() => document.querySelector(".ticked-count")?.textContent.includes("1 book"));
})()`;
// And kept in the tab, under the cook's id, for a reload (checkedBooks.ts). The
// reload itself is in no view: a page's script doesn't outlive it.
const TICKS_KEPT = `(() => {
  const kept = Object.keys(sessionStorage).filter((k) => k.startsWith("openlarder.checked-books."));
  if (kept.length !== 1) return "Books checked are kept under " + kept.length + " keys, not one";
  const ids = JSON.parse(sessionStorage.getItem(kept[0]));
  const box = [...document.querySelectorAll(".choose-book input")].find((b) => b.checked);
  if (!box || ids.length !== 1 || ids[0] !== box.value) return "The tab keeps " + JSON.stringify(ids) + ", not the book checked";
})()`;
const BOOKS_TICKED = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const toggle = document.querySelector(".choose-toggle button");
  if (toggle?.getAttribute("aria-pressed") !== "true") return "“Check books for your shelf” isn't pressed, or isn't there";
  const bar = document.querySelector(".shelf-choose-bar");
  if (!bar) return "No bar of ticked books";
  if (window.saidWithNone !== "Check a book first.") return "Add with nothing ticked says “" + window.saidWithNone + "”";
  if (words(bar.querySelector(".ticked-said"))) return "With a book ticked, the bar still says “" + words(bar.querySelector(".ticked-said")) + "”";
  if (bar.querySelector(".ticked-said").getAttribute("role") !== "status") return "What Add says isn't a status";
  if (words(bar.querySelector(".ticked-count")) !== "1 book checked") return "With one ticked the bar says “" + words(bar.querySelector(".ticked-count")) + "”";
  const buttons = [...bar.querySelectorAll("button")].map(words).join();
  if (buttons !== "Add them,Uncheck all") return "The bar's buttons are " + buttons;
  const asked = [...bar.querySelectorAll('input[type="radio"]')].map((r) => words(r.closest("label"))).join();
  if (asked !== "I have,I've ordered,I want" || words(bar.querySelector("legend")) !== "These are books") return "The bar asks “" + asked + "” as what they are";
  if (words(bar.querySelector('label[for="ticked-to-shelf"]')) !== "Shelf" || bar.querySelector("#ticked-to-shelf")?.options.length !== 2) return "The bar doesn't ask which of the cook's two shelves";
  const boxes = [...document.querySelectorAll(".choose-book input")];
  if (!boxes.length) return "No books have a box";
  for (const box of boxes) {
    const label = box.closest("label");
    if (!label || label.querySelector("a")) return "A box isn't in a label of its own";
    if (label.closest("a")) return "A box is inside a link";
  }
  const sources = document.querySelector(".cover-grid");
  if (sources) {
    // A box on every book's card, and on nothing else's.
    for (const li of sources.children) {
      const book = words(li.querySelector(".cover-card .kind")).startsWith("book");
      const box = li.querySelector("label.choose-book");
      if (book !== !!box) return (book ? "A book has no box: " : "Not a book, but has a box: ") + words(li.querySelector(".cover-card strong"));
      if (box && words(box) !== "Check: " + words(li.querySelector(".cover-card strong"))) return "A box is labelled “" + words(box) + "”";
    }
    // And each cover level with the others in its row, box or none (Ray,
    // 2026-12-06: a TV show's cover sat a row higher than the books').
    const rows = new Map();
    for (const li of sources.children) {
      const top = Math.round(li.getBoundingClientRect().top);
      const cover = Math.round(li.querySelector(".cover-card").getBoundingClientRect().top);
      if (rows.has(top) && rows.get(top).cover !== cover) return "Covers in a row aren't level: " + rows.get(top).title + " and " + words(li.querySelector(".cover-card strong"));
      rows.set(top, { cover, title: words(li.querySelector(".cover-card strong")) });
    }
  } else {
    // A recipe's box names its book; one book's box is ticked wherever it is.
    for (const box of boxes) {
      const hit = box.closest(".index-row");
      const book = words(hit.querySelector(".index-where a"));
      if (words(box.closest("label")) !== "Check its book, " + book) return "A recipe's box is labelled “" + words(box.closest("label")) + "”";
      if (box.checked !== (box.value === boxes[0].value)) return "One book's boxes don't agree";
    }
  }
  return "";
})()`;
// Shelves in places (Ray, 2026-12-06): the cook's wordy book is on two of
// his shelves, had on "My shelf" and ordered on the one named with the long
// word. Its page asks which shelf the pills are for, labelled; says both;
// and offers to take it off the other.
const SHELVES_ON_BOOK = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const box = document.querySelector(".shelf-which select");
  if (!box || words(document.querySelector('label[for="' + box.id + '"]')) !== "Shelf") return "A book on two of the cook's shelves doesn't ask which, labelled “Shelf”";
  if (box.options.length !== 2) return "The Shelf box offers " + box.options.length + " shelves, not the cook's two";
  const lines = [...document.querySelectorAll(".shelf-others li")].map((li) => words(li.querySelector("a")));
  if (lines.length !== 2 || !lines[0].startsWith("On My shelf") || !lines[1].endsWith(", ordered.")) return "The shelves it's on read: " + lines.join(" | ");
  const off = [...document.querySelectorAll(".shelf-others button")];
  if (off.length !== 1 || !off[0].getAttribute("aria-label")?.startsWith("Take it off ")) return "“Take it off” isn't on the other shelf's line alone, named";
  const pills = [...document.querySelectorAll(".shelf-pills button")].map(words);
  if (pills.length !== 1 || !pills[0].startsWith("I have this")) return "A book had on the shelf chosen offers " + pills.join(", ");
  return "";
})()`;
// Search kept to some of the cook's shelves (Ray, 2026-12-06: "Search can
// keep to one shelf or more"): "Books" chosen as the link says ("On my
// shelves" unless told), under it a box for each shelf, checked as the link
// says, and the chip says which.
const SHELVES_PICKED = ({ checked, chip, choice = "On my shelves" }) => `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const own = document.getElementById("search-own");
  if (!own || words(document.querySelector('label[for="search-own"]')) !== "Books") return "Search has no choice of books labelled “Books”";
  if (words(own.selectedOptions[0]) !== ${JSON.stringify(choice)}) return "Books reads “" + words(own.selectedOptions[0]) + "”, not “${choice}”";
  const set = document.querySelector(".shelf-picker");
  if (!set || words(set.querySelector("legend")) !== "Shelves") return "No “Shelves” to choose from under it";
  const boxes = [...set.querySelectorAll("label")].map((l) => [words(l), l.querySelector("input[type=checkbox]")?.checked]);
  const want = ${JSON.stringify(checked)};
  if (JSON.stringify(boxes.map((b) => b[1])) !== JSON.stringify(want) || !boxes[0][0].startsWith("My shelf")) return "The shelves offered: " + boxes.map((b) => b[0].slice(0, 20) + (b[1] ? " (checked)" : "")).join(", ");
  const chips = [...document.querySelectorAll(".narrowing .filter-chip")].map(words);
  if (!chips.some((c) => c.startsWith(${JSON.stringify(chip)}))) return "The filters in use read: " + chips.join(", ");
  return "";
})()`;
// Splitting editions off a book (*Ray, 2026-12-06: "split editions from
// books"*), for moderators, on a book with two: the band leads to it, and
// each edition is a box, newest first, named by its title (the book's
// when it has none) and year.
// Each edition's cover, for moderators (*Ray, 2026-12-06*): a fieldset an
// edition, named by it, its covers captioned, and the choices labelled, the
// usual chosen. Two Books in One has no covers in the check: none from
// either, so only the usual and the drawn one are offered.
const COVERS_OFFERED = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const section = document.getElementById("covers");
  if (!section) return "A moderator has no Covers section";
  if (!document.querySelector('#admin-here a[href="#covers"]')) return "The band has no Covers link";
  const sets = [...section.querySelectorAll("fieldset.cover-choice")];
  if (sets.length !== 2) return sets.length + " editions' covers, not 2";
  if (!words(sets[0].querySelector("legend")).includes("${LONG}")) return "The first edition is named “" + words(sets[0].querySelector("legend")) + "”";
  const captions = [...sets[0].querySelectorAll("figcaption")].map(words);
  if (captions.join(" / ") !== "Hardcover's / Open Library's") return "Its covers are captioned " + captions.join(" / ");
  const choices = [...sets[0].querySelectorAll("label")].map((l) => [words(l), l.querySelector("input")?.type, l.querySelector("input")?.checked]);
  const want = [["The usual", "radio", true], ["None of these: the drawn cover", "radio", false]];
  if (JSON.stringify(choices) !== JSON.stringify(want)) return "Its choices: " + JSON.stringify(choices);
  if (![...section.querySelectorAll("button")].some((b) => words(b) === "Ask Hardcover and ISBNdb again")) return "There's no “Ask Hardcover and ISBNdb again”";
  return "";
})()`;
// Admin's panel, with no token in the check: it says what's missing.
// The public API's and the data dumps' switches (Ray, 2026-12-08), on
// Admin for an administrator: both on, each box named with its switch.
const SWITCHES_PANEL = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const rows = ["api", "dumps"].map((k) => document.querySelector('[data-switch-row="' + k + '"]'));
  if (rows.some((r) => !r)) return "Admin hasn't both switches, Public API and Data dumps";
  const light = (rgb) => {
    const [r, g, b] = rgb.match(/[\\d.]+/g).slice(0, 3).map((c) => c / 255).map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const contrast = (one, other) => {
    const [a, b] = [one, other].map(light);
    return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
  };
  for (const r of rows) {
    const box = r.querySelector("input[type=checkbox][role=switch]");
    const name = words(document.querySelector('label[for="' + box?.id + '"]'));
    if (!["Public API", "Data dumps"].includes(name)) return "A switch is named “" + name + "”";
    if (!box.checked) return name + " isn't shown on";
    if (words(r.querySelector(".switch-state")) !== "On") return name + " is on, and the word beside it is “" + words(r.querySelector(".switch-state")) + "”";
    const since = words(r.querySelector(".switch-when"));
    if (!since.startsWith("On since ")) return name + " says “" + since + "”";
    if (box.getAttribute("aria-describedby") !== r.querySelector(".switch-when").id) return name + "'s switch isn't described by since when";
    // The switch is drawn: an edge 3:1 against the page, and a knob at
    // its right when on.
    const drawn = getComputedStyle(box);
    if (drawn.appearance !== "none" || parseFloat(drawn.width) < 44) return name + "'s switch is drawn as a " + Math.round(parseFloat(drawn.width)) + "px box";
    const edges = contrast(drawn.borderTopColor, getComputedStyle(document.body).backgroundColor);
    if (edges < 3) return name + "'s switch is " + edges.toFixed(2) + ":1 against the page";
  }
  const both = words(document.querySelector(".switch-both"));
  if (both !== "Both are on. Licensed book details never leave either way.") return "Under the switches it says “" + both + "”";
  return "";
})()`;
// Pressing the API's box, without the server being told: four browsers
// look at pages at once, and switching it off for real would change what
// the others show. The answer is the list as the server would give it.
const FLIP_API = `(() => {
  const real = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const url = typeof input === "string" ? input : input.url;
    if (init?.method === "PUT" && url.endsWith("/api/admin/switches/api")) {
      const list = await (await real("/api/admin/switches")).json();
      const now = list.map((s) => (s.key === "api" ? { ...s, enabled: false, updated_at: new Date().toISOString(), updated_by: "Ada" } : s));
      return new Response(JSON.stringify(now), { status: 200, headers: { "Content-Type": "application/json" } });
    }
    return real(input, init);
  };
  document.querySelector('input[data-switch="api"]').click();
})()`;
const API_FLIPPED = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const p = document.querySelector('[data-switch-row="api"]');
  const box = p?.querySelector("input[type=checkbox]");
  if (!box || box.checked) return "Pressed, the Public API's switch is still on";
  if (words(p.querySelector(".switch-state")) !== "Off") return "Switched off, the word beside it is “" + words(p.querySelector(".switch-state")) + "”";
  const since = words(p.querySelector(".switch-when"));
  if (!/^Off since .+, switched by Ada\\.$/.test(since)) return "Switched off, it says “" + since + "”";
  const both = words(document.querySelector(".switch-both"));
  if (!both.startsWith("The Public API is off. Data dumps are on.")) return "With one off, under the switches it says “" + both + "”";
  if (![...document.querySelectorAll("p.status")].some((s) => words(s) === "Public API: off.")) return "Nothing says the Public API is off";
  return "";
})()`;
// As if both were switched off (how.closed): the site's answers say so,
// before the page's own scripts run. What the server does then is
// tests/test_switches.py's; this is what the pages show of it.
const SWITCHED_OFF = `(() => {
  const real = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const res = await real(input, init);
    const path = new URL(typeof input === "string" ? input : input.url, location.href).pathname;
    if (path !== "/api/site" && path !== "/api/dumps") return res;
    const body = await res.clone().json();
    if (path === "/api/site") Object.assign(body, { api: false, dumps: false });
    else Object.assign(body, { available: false, switched_off: true, latest: null, older: [] });
    return new Response(JSON.stringify(body), { status: res.status, headers: { "Content-Type": "application/json" } });
  };
})()`;
const SWITCHED_OFF_SHOWN = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const offered = [...document.querySelectorAll(".site-footer a")].map(words).filter((w) => w === "API" || w === "Open data");
  if (offered.length) return "Switched off, the footer still links " + offered.join(" and ");
  if (document.querySelector('a[href="/api/docs"]')) return "Switched off, the page still links the API's docs";
  if (location.pathname === "/data" && !words(document.body).includes("Downloads are switched off for now.")) return "Open data doesn't say downloads are switched off";
  if (location.pathname === "/account" && !document.querySelector("[data-api-closed]")) return "API keys don't say the API is switched off";
  return "";
})()`;
const COVERS_PANEL = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const panel = document.getElementById("admin-outside")?.closest("section");
  if (!panel) return "Admin has no Outside sources";
  if (!words(panel).includes("Hardcover isn't set up: OPENLARDER_HARDCOVER_TOKEN")) return "Without a token it says: " + words(panel.querySelector(".status"));
  // ISBNdb's beside it (Ray, 2026-12-08), set up in the check without a key.
  if (!words(panel).includes("ISBNdb isn't set up: OPENLARDER_ISBNDB_KEY")) return "Without a key it says: " + words(panel.querySelector(".status"));
  const asks = [...panel.querySelectorAll(".outside-ask button")].map(words);
  if (asks.join(", ") !== "Ask ISBNdb, Ask Hardcover") return "Its buttons are: " + asks.join(", ");
  // Neither set up, there's no figure of theirs to show.
  if (panel.querySelector(".admin-index .index-row")) return "With neither set up it shows: " + words(panel.querySelector(".admin-index"));
  const how = panel.querySelector("details.how");
  if (!how || how.open || words(how.querySelector("summary")) !== "What asking does") return "What asking does isn't folded under the buttons";
  return "";
})()`;
// The takedown form (*Ray, 2026-12-06: "just have an admin page/form for
// it"*): its two kinds as radios of a radio's size (the form's own box
// rule once shrank one to nothing), each field labelled, and, pressed
// empty, what's missing said by name.
const TAKEDOWN_FORM = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const form = document.querySelector(".takedown-form");
  if (!form) return "/takedown has no form";
  const kinds = [...form.querySelectorAll('input[type="radio"]')];
  if (kinds.length !== 2) return kinds.length + " kinds of request, not 2";
  if (kinds.some((r) => { const w = r.getBoundingClientRect().width; return w < 12 || w > 24; })) return "A kind's radio button is " + kinds.map((r) => Math.round(r.getBoundingClientRect().width)).join(" and ") + "px wide";
  // A line each: run together, the second's words wrapped under the first.
  const [one, two] = kinds.map((r) => r.closest("label").getBoundingClientRect());
  if (two.top < one.bottom - 1) return "The two kinds share a line";
  const labelled = ["takedown-work", "takedown-pages", "takedown-name", "takedown-email"].map((id) => words(form.querySelector('label[for="' + id + '"]')));
  if (labelled.join(" / ") !== "The work, and whose it is / Where it is on OpenLarder / Your name / Your email") return "Its fields read: " + labelled.join(" / ");
  if (!words(form.querySelector(".takedown-statement")).startsWith("I believe in good faith")) return "There's no good-faith statement";
  return "";
})()`;
const PRESS_SEND = `[...document.querySelectorAll(".takedown-form button")].find((b) => b.textContent.trim() === "Send").click()`;
const TAKEDOWN_MISSING = `(() => {
  const said = (document.querySelector('.takedown-form [role="alert"]')?.textContent ?? "").replace(/\\s+/g, " ").trim();
  return said === "Please say what the work is, where it is on OpenLarder, your name, your email." ? "" : "Pressed empty, it says: " + (said || "nothing");
})()`;
// The administrators' page: who sent it, the address to reply to, what
// they said with its lines kept, and our own pages as links.
const TAKEDOWN_LISTED = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const item = document.querySelector(".takedown-list > li");
  if (!item) return "No takedown request listed";
  if (!words(item).startsWith("Something here copies my work")) return "It's listed as: " + words(item).slice(0, 40);
  if (item.querySelector('a[href^="mailto:"]')?.getAttribute("href") !== "mailto:photographer@example.com") return "There's no address to reply to";
  const pages = [...item.querySelectorAll(".takedown-pages li")];
  if (pages.length !== 2) return pages.length + " pages listed, not 2";
  if (!pages[0].querySelector("a")?.getAttribute("href")?.startsWith("/sources/")) return "Our own page isn't a link";
  if (pages[1].querySelector("a")) return "Another site's address is a link";
  if (!item.querySelector('button') || words(item.querySelector(".row-actions")) !== "Done Decline") return "It can't be marked done or declined";
  return "";
})()`;
const SPLIT_OFFERED = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const section = document.getElementById("split");
  if (words(section?.querySelector("h2")) !== "Split editions off into a book of their own") return "A book with two editions offers no split";
  if (!document.querySelector('#admin-here a[href="#split"]')) return "The admin band doesn't lead to the split";
  const set = section.querySelector(".split-editions");
  if (words(set?.querySelector("legend")) !== "Editions to split off") return "The editions aren't “Editions to split off”";
  const boxes = [...set.querySelectorAll("label")].map(words);
  if (boxes.join(" / ") !== "${LONG} · 2016 / Two Books in One · 2012") return "The editions offered: " + boxes.join(" / ");
  return "";
})()`;
// The 2016 edition checked: what goes and stays, the recipe in both with
// a choice (staying, to begin with), and the new book named for it.
const CHECK_SECOND = `(async () => {
  const box = [...document.querySelectorAll(".split-editions label")].find((l) => l.textContent.includes("${LONG}"));
  box.querySelector("input").click();
  for (let i = 0; i < 50 && !document.querySelector(".split-shared"); i++) await new Promise((r) => setTimeout(r, 100));
})()`;
const SPLIT_PLANNED = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const section = document.getElementById("split");
  const said = [...section.querySelectorAll("p")].map(words);
  if (!said.includes("1 recipe goes with them and 1 stays.")) return "The plan reads: " + said.join(" / ");
  const shared = [...section.querySelectorAll(".split-shared")];
  if (shared.length !== 1 || words(shared[0].querySelector("legend")) !== "Stew in Both") return "In both: " + shared.map((s) => words(s.querySelector("legend"))).join(", ");
  const choices = [...shared[0].querySelectorAll("label")].map((l) => [words(l), l.querySelector("input").checked]);
  const want = [["Stays with “Two Books in One” (Two Books in One (2012), p. 12)", true], ["Goes with the new book (${LONG} (2016), p. 14)", false]];
  if (JSON.stringify(choices) !== JSON.stringify(want)) return "Its choices: " + JSON.stringify(choices);
  const title = document.getElementById("split-title-input");
  if (words(document.querySelector('label[for="split-title-input"]')) !== "The new book's title") return "The new title's box isn't labelled";
  if (title.value !== "${LONG}") return "The new book is named “" + title.value + "”";
  const button = [...section.querySelectorAll("button")].find((b) => words(b) === "Split them off");
  if (!button || button.disabled) return "There's no “Split them off” to press";
  return "";
})()`;
// An ISBN of a work split here asks which book it's of (*Ray, 2026-12-06:
// ask whoever adds it*). Open Library isn't asked in the check: the page's
// fetch answers the add as the server does when it asks, with two books,
// one named with the long word. Pressed before one is chosen, it says so.
const ASK_WHICH = `(async () => {
  const real = window.fetch;
  window.fetch = (url, init) => String(url) === "/api/sources" && init?.method === "POST"
    ? Promise.resolve(new Response(JSON.stringify({ detail: {
        message: "Open Library has this ISBN under a book that has been split in two here. Which is it an edition of?",
        choices: [
          { id: "00000000-0000-0000-0000-000000000001", title: "Plenty", subtitle: "Vibrant Vegetable Recipes", editions: ["Chronicle Books · 2011 · 9781452101248"] },
          { id: "00000000-0000-0000-0000-000000000002", title: "${LONG}", subtitle: null, editions: ["${LONG} · 2014 · 9781607746218"] },
        ] } }), { status: 409, headers: { "Content-Type": "application/json" } }))
    : real(url, init);
  document.querySelector(".add-toggle")?.click();
  await new Promise((r) => setTimeout(r, 100));
  const panel = [...document.querySelectorAll("details.add-panel")].find((d) => d.querySelector("#isbn"));
  panel.open = true;
  const box = document.getElementById("isbn");
  box.value = "9780393541113";
  box.dispatchEvent(new Event("input"));
  panel.querySelector("form").requestSubmit();
  for (let i = 0; i < 50 && !document.querySelector(".which-book"); i++) await new Promise((r) => setTimeout(r, 100));
  [...document.querySelectorAll(".which-book button")].find((b) => b.textContent.includes("Add it"))?.click();
  await new Promise((r) => setTimeout(r, 100));
})()`;
// The same, as a line of a batch pasted on a shelf.
const SHELF_ASKS_WHICH = `(async () => {
  const real = window.fetch;
  window.fetch = (url, init) => String(url) === "/api/shelf/isbn"
    ? Promise.resolve(new Response(JSON.stringify({
        isbn13: "9780393541113", outcome: "which", source_id: null, title: "${LONG}",
        shelf_id: null, shelf_name: null, state: null,
        choices: [
          { id: "00000000-0000-0000-0000-000000000001", title: "Plenty", subtitle: "Vibrant Vegetable Recipes", editions: ["Chronicle Books · 2011 · 9781452101248"] },
          { id: "00000000-0000-0000-0000-000000000002", title: "${LONG}", subtitle: null, editions: ["${LONG} · 2014 · 9781607746218"] },
        ] }), { status: 200, headers: { "Content-Type": "application/json" } }))
    : real(url, init);
  [...document.querySelectorAll(".shelf-page .band-actions button")].find((b) => b.textContent.trim() === "Add a book by ISBN").click();
  const box = document.getElementById("shelf-isbns");
  box.value = "9780393541113";
  box.dispatchEvent(new Event("input"));
  await new Promise((r) => setTimeout(r, 100));
  document.querySelector("details.shelf-isbn-add form").requestSubmit();
  for (let i = 0; i < 50 && !document.querySelector(".which-book"); i++) await new Promise((r) => setTimeout(r, 100));
  [...document.querySelectorAll(".which-book button")].find((b) => b.textContent.includes("Add it"))?.click();
  await new Promise((r) => setTimeout(r, 100));
})()`;
const WHICH_ASKED = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const asked = document.querySelector(".which-book");
  if (!asked) return "Adding an ISBN of a split work asks nothing";
  if (!words(asked.querySelector("legend")).endsWith("Which is it an edition of?")) return "It asks: " + words(asked.querySelector("legend"));
  const labels = [...asked.querySelectorAll("label")];
  if (labels.length !== 2 || labels.some((l) => l.querySelector("input")?.type !== "radio")) return "The books aren't two choices";
  // The form's own box rule once stretched one radio and shrank the other to nothing.
  if (labels.some((l) => { const r = l.querySelector("input").getBoundingClientRect(); return r.width < 12 || r.width > 24; })) return "A choice's radio button is " + labels.map((l) => Math.round(l.querySelector("input").getBoundingClientRect().width)).join(" and ") + "px wide";
  if (!words(labels[0]).startsWith("Plenty: Vibrant Vegetable Recipes Chronicle Books · 2011")) return "The first reads: " + words(labels[0]);
  if (!words(labels[1]).includes("${LONG} · 2014 · 9781607746218")) return "The second doesn't show its edition";
  if (words(asked.querySelector('[role="alert"]')) !== "Choose the book it's an edition of.") return "Pressed with none chosen, it doesn't say why";
  return "";
})()`;
// Recipes from books not the cook's (*Ray, 2026-12-06: "show books that
// are *not* on a user's shelf too"; both*). He wants the book of 32 bakes,
// so they're from a book he doesn't have, but it's on a shelf; nobody has
// the grilling book on one. Books reads as the link says, the chip says it,
// and the recipes found are those, and only those.
const NOT_HIS = ({ choice, chip, found }) => `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const own = document.getElementById("search-own");
  if (!own || words(own.selectedOptions[0]) !== ${JSON.stringify(choice)}) return "Books reads “" + words(own?.selectedOptions[0]) + "”, not “${choice}”";
  const chips = [...document.querySelectorAll(".narrowing .filter-chip")].map(words);
  if (!chips.some((c) => c.startsWith(${JSON.stringify(chip)}))) return "The filters in use read: " + chips.join(", ");
  const hits = [...document.querySelectorAll(".index-list .index-title")].map(words);
  const want = ${JSON.stringify(found)};
  if (!want.length) return hits.length ? "Found from a book on his shelf: " + hits.slice(0, 3).join(", ") : "";
  if (!hits.length || hits.some((h) => !h.startsWith(want))) return "Found: " + (hits.slice(0, 3).join(", ") || "nothing");
  return "";
})()`;
// And on Sources: the books he doesn't have, Thirty-Two Bakes he wants
// among them, or those on none of his shelves, without it; neither has his
// two, or anything that isn't a book; the count says which.
const NOT_HIS_BOOKS = ({ choice, count, wanted }) => `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const chosen = document.getElementById("source-mine");
  if (words(chosen?.selectedOptions[0]) !== ${JSON.stringify(choice)}) return "Show reads “" + words(chosen?.selectedOptions[0]) + "”";
  const said = words(document.querySelector(".results-count"));
  if (!/^[0-9,]+ /.test(said) || !said.replace(/^[0-9,]+ /, "").startsWith(${JSON.stringify(count)})) return "The count reads “" + said + "”";
  const titles = [...document.querySelectorAll(".cover-card strong")].map(words);
  if (!titles.includes("The grilling book")) return "The grilling book, on nobody's shelf, isn't listed";
  if (titles.includes("Thirty-Two Bakes") !== ${wanted}) return "The book he wants is " + (${wanted} ? "not " : "") + "listed";
  if (titles.includes("The A11y Kitchen")) return "A book he has is listed";
  const kinds = [...document.querySelectorAll(".cover-card .kind")].map(words).filter((k) => !k.toLowerCase().startsWith("book"));
  if (kinds.length) return "Listed that aren't books: " + kinds.join(", ");
  return "";
})()`;
// The shelf page's Ordered list, under the long-named shelf: its book, with
// "Arrived" and "Take off", each naming it to a screen reader.
const ORDERED_ON_SHELF = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const heads = [...document.querySelectorAll(".shelf-ordered")];
  if (heads.length !== 1 || words(heads[0]) !== "Ordered") return "The shelf page has " + heads.length + " Ordered lists, not one";
  const cards = [...heads[0].nextElementSibling.children];
  if (cards.length !== 1) return "The Ordered list has " + cards.length + " books, not the one planted";
  const buttons = [...cards[0].querySelectorAll(".shelf-book-actions button")].map(words);
  const title = words(cards[0].querySelector(".cover-card strong"));
  if (buttons.join("|") !== "Arrived: " + title + "|Take off " + title) return "An ordered book's buttons read " + buttons.join(", ");
  return "";
})()`;
// Moving books between shelves: the button says it's pressed; Move with
// nothing checked says why, and with no shelf chosen says that; a box on
// each of his own shelves' books, in a label of its own. Not moved: views
// run at once, on the same shelves.
const MOVE_BOOKS = `(async () => {
  const wait = async (ok) => { for (let i = 0; i < 50 && !ok(); i++) await new Promise((r) => setTimeout(r, 100)); };
  const said = () => document.querySelector(".shelf-move-bar .ticked-said")?.textContent.trim() ?? "";
  const press = () => [...document.querySelectorAll(".shelf-move-bar button")].find((b) => b.textContent.trim() === "Move them").click();
  [...document.querySelectorAll(".choose-toggle button")].find((b) => b.textContent.includes("Move books")).click();
  await wait(() => document.querySelector(".shelf-move-bar"));
  press();
  await wait(said);
  window.saidWithNone = said();
  document.querySelector(".shelf-page .choose-book input").click();
  await wait(() => !said());
  press();
  await wait(said);
})()`;
// Your shelves in your order (Ray, 2026-12-08): each of yours has Move up
// and Move down, named for it, once "Edit shelf" is pressed; the first
// can't go up, the last down. Not pressed here: other views are of the same
// shelves.
const SHELVES_ORDERED = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const heads = [...document.querySelectorAll(".shelf-page .shelf-section")].filter((h) => h.querySelector(".shelf-edit-tools button"));
  if (heads.length < 2) return "The cook's shelves show " + heads.length + " with buttons, not two or more";
  for (const [i, h] of heads.entries()) {
    const name = words(h.querySelector("h2"));
    const up = [...h.querySelectorAll("button")].find((b) => words(b.querySelector(".visually-hidden")) === "Move " + name + " up");
    const down = [...h.querySelectorAll("button")].find((b) => words(b.querySelector(".visually-hidden")) === "Move " + name + " down");
    if (!up || !down) return "“" + name + "” has no Move up and Move down named for it";
    if (up.disabled !== (i === 0)) return "“" + name + "”'s Move up is " + (up.disabled ? "off" : "on");
    if (down.disabled !== (i === heads.length - 1)) return "“" + name + "”'s Move down is " + (down.disabled ? "off" : "on");
  }
  return "";
})()`;
const BOOKS_MOVING = `(() => {
  const words = (e) => (e?.textContent ?? "").replace(/\\s+/g, " ").trim();
  const toggle = [...document.querySelectorAll(".choose-toggle button")].find((b) => b.textContent.includes("Move books"));
  if (toggle?.getAttribute("aria-pressed") !== "true") return "“Move books between shelves” isn't pressed, or isn't there";
  const bar = document.querySelector(".shelf-move-bar");
  if (!bar) return "No bar of books to move";
  if (window.saidWithNone !== "Check a book first.") return "Move with nothing checked says “" + window.saidWithNone + "”";
  const said = bar.querySelector(".ticked-said");
  if (said?.getAttribute("role") !== "status" || words(said) !== "Choose the shelf to move them to.") return "Move with no shelf chosen says “" + words(said) + "”";
  if (words(bar.querySelector(".ticked-count")) !== "1 book checked") return "With one checked the bar says “" + words(bar.querySelector(".ticked-count")) + "”";
  if (words(bar.querySelector('label[for="move-to"]')) !== "Move to") return "The shelf to move to isn't labelled";
  const buttons = [...bar.querySelectorAll("button")].map(words).join();
  if (buttons !== "Move them,Uncheck all") return "The bar's buttons are " + buttons;
  for (const li of document.querySelectorAll(".shelf-section .cover-grid > li")) {
    const box = li.querySelector(".choose-book");
    if (!box) return "A book on his shelf has no box: " + words(li.querySelector(".cover-card strong"));
    if (box.closest("a") || box.querySelector("a")) return "A box is inside a link";
    if (words(box) !== "Check: " + words(li.querySelector(".cover-card strong"))) return "A box is labelled “" + words(box) + "”";
  }
  return "";
})()`;
// The pictures load as they're scrolled near (loading="lazy"), so it goes to
// them first, as a person would, and waits for each to arrive or fail. Since
// #256 filed "The ..." titles under their next word, the two cards are
// 3,293px down a phone's list, and nothing had asked for either picture.
const COVERS_SHOWN = `(async () => {
  const cover = (title) =>
    [...document.querySelectorAll(".cover-card")]
      .find((a) => a.querySelector("strong")?.textContent === title)
      ?.querySelector(".cover");
  const came = cover("Picture on the Cover");
  const lost = cover("Picture That Never Came");
  came?.scrollIntoView({ block: "center" });
  for (let i = 0; i < 100 && !(came?.querySelector("img.arrived") && !lost?.querySelector("img")); i++)
    await new Promise((r) => setTimeout(r, 50));
  // The picture fades in; one that never ends (a spinner) isn't waited for.
  const fading = document.getAnimations().filter((a) => Number.isFinite(a.effect?.getComputedTiming().endTime));
  await Promise.all(fading.map((a) => a.finished.catch(() => null)));
  window.scrollTo(0, 0);
  const picture = came?.querySelector("img.arrived");
  if (!picture || getComputedStyle(picture).opacity !== "1")
    return "the cover that arrived isn't shown";
  // Whole, padded where it isn't 2:3, never cut to the frame (Ray,
  // 2026-12-08). The planted picture is 2:3, where the two look the same, so
  // this asks the browser what it was told to do.
  if (getComputedStyle(picture).objectFit !== "contain")
    return "the cover that arrived is cut to its frame (object-fit: " + getComputedStyle(picture).objectFit + ")";
  if (!lost || lost.querySelector("img")) return "the cover that failed left a picture behind";
  const face = lost.querySelector(".cover-title");
  if (face?.textContent !== "Picture That Never Came" || getComputedStyle(face).visibility !== "visible")
    return "the cover that failed didn't leave its title";
  return "";
})()`;

// A book's own cover, whole and padded as the grid's are (Ray, 2026-12-08).
const BOOK_COVER_WHOLE = `(async () => {
  let img;
  for (let i = 0; i < 100 && !(img = document.querySelector(".book-cover img"))?.complete; i++)
    await new Promise((r) => setTimeout(r, 50));
  if (!img || !img.naturalWidth) return "the book's cover didn't arrive";
  const fit = getComputedStyle(img).objectFit;
  return fit === "contain" ? "" : "the book's cover is cut to its frame (object-fit: " + fit + ")";
})()`;

// The API, as one of the planted people.
async function api(path, who, body, method = body ? "POST" : "GET") {
  const res = await fetch(`${BASE}${path}`, {
    method,
    headers: {
      Cookie: `openlarder_session=${TOKENS[who]}`,
      // As the site's own pages: the API's rate limit leaves them alone.
      "Sec-Fetch-Site": "same-origin",
      ...(body ? { "Content-Type": "application/json" } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(`${method} ${path}: ${res.status} ${JSON.stringify(data)}`);
  return data;
}

// One of each kind of source, with recipes, so every page has something on it.
async function seed() {
  const book = await api("/api/sources/manual", "admin", {
    title: "The A11y Kitchen",
    authors: ["Ann Author", "Pat Photographer"],
    year: 2020,
    // An ISBN, so its pages show buy links when an affiliate ID is set, as
    // CI's is (a made-up one; the check never follows a link).
    isbn: "9780393541113",
  });
  const edition = (await api(`/api/sources/${book.id}`, "admin")).editions[0].id;
  const recipe = (title, page, ingredients, more = {}) =>
    api(`/api/sources/${book.id}/recipes`, "admin", {
      title,
      editions: [{ edition_id: edition, page }],
      ingredients,
      ...more,
    });
  // What a recipe can't be made without, in its three states: the blend
  // is said to need nothing special, the biscuits have needs (one with a
  // choice, one with a size), and the rest aren't recorded.
  const blend = await recipe("Biscuit Blend", "14", ["Glutinous rice flour", "Cornstarch"], { nothing_special: true, chapter: "Basics" });
  // Indexed well enough to be the home page's example (routers/recipes.py:
  // a page, six lines and its equipment recorded), so "What you get back"
  // is there to look at.
  await recipe("Harvest Soup", "31", ["Leeks", "Potatoes", "Carrots", "Celery", "Bay leaves", "Thyme", "Stock"], {
    nothing_special: true,
    chapter: "Soups",
  });
  const biscuits = await recipe(
    "Cheddar Biscuits",
    "22",
    ["Biscuit Blend (p. 14)", "Aged cheddar", "Butter or coconut oil", "Pie crust (p. 99)"],
    { equipment: ["biscuit cutter", "stand mixer or hand mixer", "10-inch cast-iron skillet"], chapter: "Breads" },
  );
  // Tags on the recipe and on its book, so both kinds of chip show.
  const allTags = await api("/api/tags", "admin");
  const tagged = (name) => allTags.find((t) => t.name === name).id;
  const vegetarian = tagged("Vegetarian");
  await api(`/api/recipes/${biscuits.id}/tags`, "admin", { tags: [vegetarian, tagged("Bread")] }, "PUT");
  // A cuisine too, so the Sources page can be narrowed to one.
  const italian = tagged("Italian");
  await api(`/api/sources/${book.id}/tags`, "admin", { tags: [tagged("Gluten-Free"), italian] }, "PUT");
  // A long title, so a table that can't wrap shows up at phone width (the
  // ingredient page's did, with real titles, before this was here).
  // It names a recipe the book hasn't got, so it's flagged: Flagged
  // recipes was wider than a tablet with a title this long in it (Ray's
  // round 5 list, 2b), and had only a short one to show here.
  const slow = await recipe("Slow-Roasted Aged Cheddar and Caramelised Onion Biscuits with Brown Butter", "30", [
    "Aged cheddar",
    "Onion",
    "Shortcrust pastry (p. 98)",
  ]);
  const ids = await api("/api/ingredients?q=cheddar", "admin");
  const cheddar = ids.ingredients.find((i) => i.name === "Aged cheddar").id;
  const cheese = (await api("/api/ingredients?q=butter", "admin")).ingredients[0].id;
  await api(`/api/ingredients/${cheddar}/parent`, "admin", { parent: cheese }, "PUT");
  // And its Shop links search for more than its name.
  await api(`/api/ingredients/${cheddar}/shopping-term`, "admin", { term: "aged cheddar cheese" }, "PUT");
  // And it contains milk, so its page, aged cheddar's and a recipe's with
  // either have allergen information, and the notice beside it.
  await api(`/api/ingredients/${cheese}/allergens`, "admin", { statuses: { milk: "contains" } }, "PUT");

  // Two books whose titles the rules question as they arrive (title_rules.py),
  // for the Suggestions queue: one in sentence case, one missing an apostrophe.
  const grilling = await api("/api/sources/manual", "admin", { title: "The grilling book", authors: ["Ann Author"] });
  // And a recipe in it with no equipment said, whose title the rules read
  // as needing a grill (equipment_rules.py): that goes to the queue too.
  const grillingBook = await api(`/api/sources/${grilling.id}`, "admin");
  await api(`/api/sources/${grilling.id}/recipes`, "admin", {
    title: "Grilled Corn",
    editions: [{ edition_id: grillingBook.editions[0].id, page: "12" }],
    ingredients: ["Corn"],
  });
  // A book about one appliance: each of its recipes gets the same
  // suggestion, which a moderator may accept for all of them at once.
  const cookerBook = await api("/api/sources/manual", "admin", { title: "Slow Cooker Suppers", authors: ["Ann Author"] });
  const cookerBookShown = await api(`/api/sources/${cookerBook.id}`, "admin");
  // The pot roast has two more onions, which count as onion by their
  // names (name_families.py): filed here as an administrator's button
  // files them, for the queue.
  for (const [title, page, more] of [["Bean Chili", "8", []], ["Pot Roast", "20", ["Pearl onion", "Red pearl onion"]]]) {
    await api(`/api/sources/${cookerBook.id}/recipes`, "admin", {
      title,
      editions: [{ edition_id: cookerBookShown.editions[0].id, page }],
      ingredients: ["Onions", ...more],
    });
  }
  await api("/api/suggestions/families", "admin", {});
  // Its subtitle in a catalogue's lower case, as Open Library sends many:
  // the rules suggest its capitals, beside the book's title.
  await api(`/api/sources/${cookerBook.id}`, "admin", {
    title: "Slow Cooker Suppers",
    subtitle: "easy dinners from one pot",
    credits: [{ name: "Ann Author" }],
  }, "PUT");
  await api("/api/suggestions/titles", "admin", {});
  await api("/api/sources/manual", "admin", {
    title: "Ann Authors Best Bakes",
    authors: ["Ann Author"],
  });
  const site = await api("/api/sources/websites", "admin", {
    address: "https://example.com/",
    name: "Example Kitchen",
  });
  const web = await api(`/api/sources/${site.id}/recipes`, "admin", {
    title: "Rhubarb Galette",
    web_address: "https://example.com/rhubarb-galette",
    ingredients: ["Rhubarb", "Butter"],
  });
  const magazine = await api("/api/sources/periodicals", "admin", { kind: "magazine", title: "Kitchen Monthly" });
  const issue = await api(`/api/sources/${magazine.id}/recipes`, "admin", {
    title: "Plum Torte",
    issue: "May 2024",
    issue_page: "42",
    ingredients: ["Plums", "Butter"],
  });
  const show = await api("/api/sources/shows", "admin", { kind: "tv_show", title: "Salt and Time" });
  const episode = await api(`/api/sources/${show.id}/recipes`, "admin", {
    title: "Buttermilk Chicken",
    episode: { season: 1, number: 2, title: "Salt", at: "12:34" },
    // Chicken, lemon and garlic: one of the front page's example searches,
    // so its chip is there to be checked.
    ingredients: ["Buttermilk", "Chicken", "Lemon", "Garlic"],
  });

  const box = await api("/api/sources/family", "cook", { title: "Gran's Box", acknowledged: true });
  const pie = await api(`/api/sources/${box.id}/recipes`, "cook", {
    title: "Sour Cream Raisin Pie",
    ingredients: ["Sour cream", "Raisins"],
  });
  const group = await api("/api/groups", "cook", { name: "The Cook family" });
  await api(`/api/groups/${group.id}/invites`, "cook", { role: "view" });
  await api(`/api/sources/${box.id}/groups`, "cook", { groups: [group.id] }, "PUT");
  const author = (await api(`/api/sources/${book.id}`, "admin")).credits[0].author_id;
  // A link of theirs, so their page has its About.
  await api(`/api/authors/${author}/links`, "admin", { url: "https://example.com/ann", label: "Ann's site" });
  // A contributor's book and recipe, waiting for review.
  const waiting = await api("/api/sources/manual", "cook", { title: "Cy's Kitchen Notebook", authors: ["Cy Cook"] });
  const waitingBook = await api(`/api/sources/${waiting.id}`, "cook");
  await api(`/api/sources/${waiting.id}/recipes`, "cook", {
    title: "Waiting Pie",
    editions: [{ edition_id: waitingBook.editions[0].id, page: "3" }],
    ingredients: ["Apples", "Butter"],
    // Something that isn't in the equipment list, which waits with it.
    equipment: ["pie bird"],
  });
  // A change Cy suggests to a published recipe.
  const biscuitPage = await api(`/api/recipes/${biscuits.id}`, "admin");
  await api(`/api/recipes/${biscuits.id}/proposals`, "cook", {
    title: biscuitPage.title,
    editions: biscuitPage.pages.map((p) => ({ edition_id: p.edition_id, page: "31" })),
    ingredients: [...biscuitPage.ingredients, "Chives"],
    // And to its equipment: one thing more, which isn't in the list.
    equipment: [...biscuitPage.equipment.map((n) => n.text), "bisquit tin"],
    reason: "Page 31 in my printing.",
  });
  // A cuisine typed as a country, waiting in Review (Ray, 2026-12-06).
  await api(`/api/sources/${book.id}/cuisines`, "cook", { typed: "morocco" });
  // And one to the book's details.
  const bookPage = await api(`/api/sources/${book.id}`, "admin");
  await api(`/api/sources/${book.id}/proposals`, "cook", {
    title: bookPage.title,
    subtitle: "Recipes for Every Reader",
    credits: bookPage.credits.map((c) => ({ author_id: c.author_id, name: c.credited_as, role: c.role })),
    editions: [],
    reason: "The cover has a subtitle.",
  });
  // Cy's larder: matched, unmatched, and out.
  const pantry = await api("/api/larder/lists", "cook", { name: "Pantry" });
  await api("/api/larder/lists", "cook", { name: "Spice drawer" });
  await api(`/api/larder/lists/${pantry.id}/items`, "cook", { name: "Aged cheddar" });
  await api(`/api/larder/lists/${pantry.id}/items`, "cook", { name: "Grandma's mystery jar" });
  const butter = await api(`/api/larder/lists/${pantry.id}/items`, "cook", { name: "Butter" });
  // Cy shares his pantry with his family group, which Ada joins to view.
  await api(`/api/larder/lists/${pantry.id}/groups`, "cook", { groups: [group.id] }, "PUT");
  const seat = await api(`/api/groups/${group.id}/invites`, "cook", { role: "view" });
  await api(`/api/invites/${seat.token}/accept`, "admin", {});
  await api(`/api/larder/items/${butter.id}`, "cook", { state: "out" }, "PATCH");
  // Cy's equipment, in lists as his larder is (Ray, 2026-11-16): a thing
  // matched, one under a name of his own that matches nothing, and one he
  // wants. His kitchen is shared with the family, as his pantry is; Ada
  // views it.
  const kitchen = await api("/api/equipment-lists/lists", "cook", { name: "Kitchen" });
  // At the cabin, the rest of what the biscuits need: with both lists he
  // can make them, and with the kitchen's alone he can't.
  const cabin = await api("/api/equipment-lists/lists", "cook", { name: "Cabin" });
  await api(`/api/equipment-lists/lists/${cabin.id}/items`, "cook", { name: "Biscuit cutter" });
  await api(`/api/equipment-lists/lists/${cabin.id}/items`, "cook", { name: "Cast-iron skillet" });
  await api(`/api/equipment-lists/lists/${kitchen.id}/items`, "cook", { name: "Stand mixer" });
  await api(`/api/equipment-lists/lists/${kitchen.id}/items`, "cook", { name: "Nana's cauldron" });
  await api(`/api/equipment-lists/lists/${kitchen.id}/items`, "cook", { name: "Ice cream maker", state: "want" });
  await api(`/api/equipment-lists/lists/${kitchen.id}/groups`, "cook", { groups: [group.id] }, "PUT");
  // Cy owns the book, the edition with the recipe's page.
  await api(`/api/shelf/${book.id}`, "cook", { edition_id: biscuitPage.pages[0].edition_id });
  // And shares his shelf with the family group: Ada sees it.
  const cyShelf = (await api("/api/shelf?books=false", "cook")).shelves[0];
  await api(`/api/shelf/shelves/${cyShelf.id}/groups`, "cook", { groups: [group.id] }, "PUT");
  // Cy wants to cook the biscuits, has cooked the blend, and shares the list.
  await api(`/api/saved/${biscuits.id}`, "cook", { state: "want" }, "PUT");
  await api(`/api/saved/${blend.id}`, "cook", { state: "cooked" }, "PUT");
  await api("/api/saved/groups", "cook", { groups: [group.id] }, "PUT");
  // Spoons from both, so a rating shows.
  await api(`/api/recipes/${biscuits.id}/rating`, "cook", { spoons: 5 }, "PUT");
  await api(`/api/recipes/${biscuits.id}/rating`, "admin", { spoons: 4 }, "PUT");
  // And on two more of the book's, one of them poor: Top rated is left off
  // until three of a source's recipes are rated (routers/ratings.py).
  await api(`/api/recipes/${blend.id}/rating`, "cook", { spoons: 4 }, "PUT");
  await api(`/api/recipes/${slow.id}/rating`, "admin", { spoons: 2 }, "PUT");
  // Cy's note on the biscuits, shared with the family; Ada's, her own.
  await api(`/api/recipes/${biscuits.id}/notes`, "cook", { body: "Double the cheddar.\nBake five minutes less.", groups: [group.id] }, "PUT");
  await api(`/api/recipes/${biscuits.id}/notes`, "admin", { body: "Good with soup.", groups: [] }, "PUT");
  // A problem reported with a recipe.
  await api("/api/reports", "cook", { kind: "recipe", id: biscuits.id, reason: "wrong", note: "Page 23 in mine." });
  // Requests: one asked for twice, one claimed, one declined.
  await api("/api/requests", "cook", { title: "Plenty", author: "Yotam Ottolenghi", note: "The vegetable one." });
  await api("/api/requests", "admin", { title: "plenty" });
  const claimed = await api("/api/requests", "cook", { title: "Salt, Fat, Acid, Heat", author: "Samin Nosrat" });
  await api(`/api/requests/${claimed.request.id}/claim`, "admin", {});
  const odd = await api("/api/requests", "cook", { title: "A Car Manual" });
  await api(`/api/requests/${odd.request.id}/decline`, "admin", { reason: "Not a cookbook." });

  // A book long enough that a phone lists only its first thirty recipes,
  // with shops, an edition and something rated, so every part that moves
  // on a phone is there to move.
  const long = await api("/api/sources/manual", "admin", {
    title: "Thirty-Two Bakes",
    authors: ["Ann Author"],
    year: 2021,
    isbn: "9780393541120",
  });
  const longEdition = (await api(`/api/sources/${long.id}`, "admin")).editions[0].id;
  for (let n = 1; n <= 32; n++) {
    const bake = await api(`/api/sources/${long.id}/recipes`, "admin", {
      title: `Bake Number ${n}`,
      editions: [{ edition_id: longEdition, page: String(n) }],
      ingredients: ["Flour", "Butter"],
    });
    // Three rated, as Top rated needs: five, four and three spoons.
    if (n <= 3) await api(`/api/recipes/${bake.id}/rating`, "cook", { spoons: 6 - n }, "PUT");
  }

  // The long word, wherever a person can type one: a book's title and its
  // author, a recipe's title (twice in the book, so both are flagged as
  // having the same title), an ingredient, and what's said about them.
  const wordy = await api("/api/sources/manual", "admin", {
    title: LONG,
    authors: [LONG],
    year: 2022,
    isbn: "9780393541137",
  });
  const wordyPage = await api(`/api/sources/${wordy.id}`, "admin");
  const wordyEdition = wordyPage.editions[0].id;
  const wordyRecipe = (page) =>
    api(`/api/sources/${wordy.id}/recipes`, "admin", {
      title: LONG,
      editions: [{ edition_id: wordyEdition, page }],
      ingredients: ["Aged cheddar", LONG],
    });
  const word = await wordyRecipe("1");
  await wordyRecipe("2");
  const address = `https://example.com/${LONG}/${LONG}?${LONG}=${LONG}`;
  await api("/api/reports", "cook", { kind: "recipe", id: word.id, reason: "wrong", note: `${LONG} ${address}` });
  await api(`/api/recipes/${word.id}/notes`, "cook", { body: `${LONG}\n${address}`, groups: [group.id] }, "PUT");
  await api(`/api/saved/${word.id}`, "cook", { state: "want" }, "PUT");
  await api(`/api/shelf/${wordy.id}`, "cook", { edition_id: wordyEdition });
  // And wants the long one, which has an ISBN and so shops to buy it from.
  await api(`/api/shelf/${long.id}`, "cook", { state: "want" });
  // A second shelf, named with the long word, and a second copy of the
  // wordy book on it, ordered (Ray, 2026-12-06: shelves in places, a book on
  // two, and ordered): a book's page then asks which shelf, and the shelf
  // page has an Ordered list.
  const loft = await api("/api/shelf/shelves", "cook", { name: LONG });
  await api(`/api/shelf/shelves/${loft.id}/books/${wordy.id}`, "cook", { state: "ordered", edition_id: wordyEdition }, "PUT");
  await api(`/api/recipes/${word.id}/rating`, "cook", { spoons: 5 }, "PUT");
  await api("/api/requests", "cook", { title: LONG, author: LONG, note: `${LONG} ${address}` });
  await api(`/api/larder/lists/${pantry.id}/items`, "cook", { name: LONG });
  await api(`/api/equipment-lists/lists/${kitchen.id}/items`, "cook", { name: LONG });
  // A click on its buy link, as a browser sends one (a click with no
  // browser's name is taken for a bot's and not counted), so Buy-link clicks
  // has the title to show. The shop it leads to is never asked for anything.
  const click = await fetch(`${BASE}/go/bookshop/${wordyEdition}?from=/sources/${wordy.id}`, {
    redirect: "manual",
    headers: { "User-Agent": "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/130.0 Mobile Safari/537.36" },
  });
  if (click.status < 300 || click.status >= 400) throw new Error(`The buy link answered ${click.status}`);
  // And a click on a book with a title of many ordinary words, which is
  // what a real one has: Buy-link clicks kept such a title on one line and
  // was wider than a tablet (Ray's round 5 list, 2c).
  const windy = await api("/api/sources/manual", "admin", {
    title: "The Long Way Round the Kitchen: Three Hundred Unhurried Recipes for Cold Evenings and Slow Weekends",
    authors: ["Ann Author"],
    year: 2021,
    isbn: "9780393541151",
  });
  const windyEdition = (await api(`/api/sources/${windy.id}`, "admin")).editions[0].id;
  const windyClick = await fetch(`${BASE}/go/bookshop/${windyEdition}?from=/sources/${windy.id}`, {
    redirect: "manual",
    headers: { "User-Agent": "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/130.0 Mobile Safari/537.36" },
  });
  if (windyClick.status < 300 || windyClick.status >= 400)
    throw new Error(`The buy link answered ${windyClick.status}`);
  // Two producers, switched on (producers.py): one as a farm would be set
  // up, one with the long word wherever an administrator types, earning
  // nothing and shipping everywhere. Both supply what aged cheddar is
  // under, so its page has both; and one has a click, for Buy-link clicks.
  for (const producer of [
    {
      key: "green-acre",
      label: "Green Acre Farm",
      description:
        "Grass-fed beef, pastured pork and farmstead butter from a family farm, sent frozen to your door.",
      offer: "New customers get $10 off their first order",
      ships_to: ["WI", "MN", "IL", "IA", "MI", "IN", "OH"],
      earns: "referral",
      note: "If you order through this link you get $10 off your first order, and the person who runs OpenLarder gets $20 in store credit at Green Acre Farm.",
    },
    { key: "long-mill", label: LONG, description: `${LONG} ${LONG}`, offer: LONG, ships_to: [], earns: "none", note: null },
  ]) {
    await api("/api/admin/shops", "admin", {
      ...producer,
      kind: "producer",
      builder: "direct",
      product_template: `https://producer.example/${producer.key}?ref=openlarder`,
      enabled: true,
      supplies: [cheese],
    });
  }
  // The kitchen shop, switched on: it's seeded off, with the booksellers'
  // tag (migration 0086), and equipment's Shop links wait for it.
  const kitchenShop = (await api("/api/admin/shops", "admin")).find((g) => g.kind === "kitchen").shops[0];
  await api(`/api/admin/shops/${kitchenShop.id}/enabled`, "admin", { enabled: true }, "PUT");
  // And a second, after it, so there's a choice of them to show.
  await api("/api/admin/shops", "admin", {
    key: "panhandle",
    kind: "kitchen",
    label: "Panhandle",
    builder: "template",
    product_template: "https://panhandle.example/search?q={term}",
    earns: "none",
    enabled: true,
  });
  const visit = await fetch(`${BASE}/go/producer/green-acre?from=/producers`, {
    redirect: "manual",
    headers: { "User-Agent": "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/130.0 Mobile Safari/537.36" },
  });
  if (visit.status < 300 || visit.status >= 400) throw new Error(`The producer's link answered ${visit.status}`);
  // A recipe in each of the two books users.sql gives a picture, for the
  // thumbnail beside a recipe in a list.
  // The book users.sql gives ISBNdb's record, shown in place of ours.
  const fromIsbndb = (await api(`/api/sources?q=${encodeURIComponent("Shown From Isbndb")}`, "admin")).sources[0].id;
  // And the one whose title a moderator kept; and a recipe in the first, for
  // its book named beside it as its page names it.
  const keptBack = (await api(`/api/sources?q=${encodeURIComponent("Kept et Back")}`, "admin")).sources[0].id;
  const isbndbEdition = (await api(`/api/sources/${fromIsbndb}`, "admin")).editions[0].id;
  const isbndbRecipe = (
    await api(`/api/sources/${fromIsbndb}/recipes`, "admin", {
      title: "Harbour Soup",
      editions: [{ edition_id: isbndbEdition, page: "7" }],
      ingredients: ["Leek"],
    })
  ).id;
  let pictured;
  for (const title of ["Picture on the Cover", "Picture That Never Came"]) {
    const found = (await api(`/api/sources?q=${encodeURIComponent(title)}`, "admin")).sources.find(
      (b) => b.title === title,
    );
    pictured ??= found.id;
    const picturedEdition = (await api(`/api/sources/${found.id}`, "admin")).editions[0].id;
    await api(`/api/sources/${found.id}/recipes`, "admin", {
      title: `Thumbnail Toast, ${title}`,
      editions: [{ edition_id: picturedEdition, page: "1" }],
      ingredients: ["Bread", "Butter"],
    });
  }
  const wordyAuthor = wordyPage.credits[0].author_id;
  // A link with no label is shown as its address: one long word.
  await api(`/api/authors/${wordyAuthor}/links`, "admin", {
    url: "https://example.com/lopadotemachoselachogaleokranioleipsanodrimhypotrimmatosilph",
  });
  // A second author named as Ann Author is, and a second named the long
  // word, so each one's page offers the other to merge in its admin bar:
  // the bar's longest state, and the one with a typed name in it. A name
  // that's already an author's means that author, so each is made under
  // another name and then renamed, which nothing refuses. Last, so that
  // nothing after it credits "Ann Author" and gets a third.
  for (const [title, name] of [
    ["The Other Ann's Book", "Ann Author"],
    ["The Other Long Book", LONG],
  ]) {
    const twinBook = await api("/api/sources/manual", "admin", { title, authors: [`${title}'s author`] });
    const twin = (await api(`/api/sources/${twinBook.id}`, "admin")).credits[0].author_id;
    await api(`/api/authors/${twin}`, "admin", { name, kind: "person" }, "PATCH");
  }
  // The ingredient users.sql suggests links for, and has foods like.
  const oats = (await api("/api/ingredients?q=Quick-Cooking Oats", "admin")).ingredients.find(
    (i) => i.name === "Quick-Cooking Oats",
  ).id;
  const wordyIngredient = (await api(`/api/recipes/${word.id}`, "admin")).lines
    .flatMap((l) => l.options)
    .find((o) => o.ingredient?.name.toLowerCase() === LONG.toLowerCase()).ingredient.id;
  // The equipment list is there from the start (migration 0079): one thing
  // that counts as two others, one that includes it, one with nothing to
  // say, and one any kitchen has.
  const kit = (await api("/api/equipment?assumed=true", "admin")).equipment;
  const [multicooker, slowCooker, wok, stovetop, blender, standMixer, mixer] = ["Multicooker", "Slow cooker", "Wok", "Stovetop", "Blender", "Stand mixer", "Mixer"].map(
    (name) => kit.find((e) => e.name === name).id,
  );
  // One whose Shop links search for more than its name.
  await api(`/api/equipment/${multicooker}/shopping-term`, "admin", { term: "electric multicooker" }, "PUT");
  // Two more problems reported: a recipe's equipment, which is a reason of
  // its own, and a piece of equipment.
  await api("/api/reports", "admin", { kind: "recipe", id: biscuits.id, reason: "equipment", note: "It needs a rolling pin." });
  await api("/api/reports", "cook", { kind: "equipment", id: wok, reason: "duplicate", note: "Also here as a karahi." });
  // A takedown request, with the long word in what was said, and one of
  // our own pages and another site's.
  await api("/api/takedowns", "cook", {
    kind: "takedown",
    work: `The cover photograph of ${LONG}, which I took.\nI sell prints of it.`,
    pages: `${BASE}/sources/${book.id}\nhttps://example.com/${LONG}`,
    name: `Pat ${LONG}`,
    email: "photographer@example.com",
    good_faith: true,
  });
  // And one a moderator added, named with the long word, called it too and
  // counting as something: what a person typed, on the list and its page,
  // with a history to show.
  const wordyKit = (await api("/api/equipment", "admin", { name: LONG })).id;
  await api(`/api/equipment/${wordyKit}/aliases`, "admin", { name: `Old ${LONG}` });
  await api(`/api/equipment/${wordyKit}/counts-as/${blender}`, "admin", undefined, "PUT");
  // A list imported with an Equipment column, in a book of its own: one
  // recipe, needing something any kitchen has and something misspelt (in
  // a way nothing else here types: once a misspelt thing exists, the same
  // misspelling typed again is matched to it, and isn't asked about). The
  // first is left out and flagged as the import adds it; the second when
  // the run finishes.
  const importedBook = await api("/api/sources/manual", "admin", { title: "Imported Bakes", authors: ["Ann Author"] });
  const importRun = await api("/api/import/runs", "admin", { books_in_list: 1, recipes_in_file: 1 });
  await api("/api/import/recipes", "admin", {
    run_id: importRun.id,
    items: [{ row: 2, source_id: importedBook.id, title: "Imported Waffles", page: "8", ingredients: ["Egg"], equipment: "9-inch springfrom pan; mixing bowl" }],
  });
  await api(`/api/import/runs/${importRun.id}/finish`, "admin", { books_added: 1, books_existing: 0, books_failed: 0 });
  const imported = (await api(`/api/sources/${importedBook.id}`, "admin")).recipes[0].id;
  // Two books in one (users.sql): a recipe in each edition, and one in both.
  const twoInOne = (await api(`/api/sources?q=${encodeURIComponent("Two Books in One")}`, "admin")).sources[0];
  const [firstBook, secondBook] = (await api(`/api/sources/${twoInOne.id}`, "admin")).editions
    .sort((a, b) => a.published_year - b.published_year)
    .map((e) => e.id);
  for (const [title, places] of [
    ["Soup of the First", [[firstBook, "4"]]],
    ["Salad of the Second", [[secondBook, "9"]]],
    ["Stew in Both", [[firstBook, "12"], [secondBook, "14"]]],
  ])
    await api(`/api/sources/${twoInOne.id}/recipes`, "admin", {
      title,
      editions: places.map(([edition_id, page]) => ({ edition_id, page })),
      ingredients: ["Water"],
    });
  return { pictured, fromIsbndb, keptBack, isbndbRecipe, twoInOne: twoInOne.id, secondBook, italian, loft: loft.id, kitchenList: kitchen.id, cabinList: cabin.id, imported, long, oats, wordy, word, wordyAuthor, wordyIngredient, waiting: waiting.id, vegetarian, book, blend, biscuits, site, web, magazine, issue, show, episode, box, pie, group, author, cheddar, cheese, multicooker, slowCooker, wok, stovetop, blender, wordyKit, standMixer, mixer };
}

// Script that presses the button whose words begin so; with none, it throws,
// and the check stops, so a renamed button can't pass by showing nothing.
const press = (words) =>
  `[...document.querySelectorAll("main button")].find((b) => b.textContent.trim().startsWith(${JSON.stringify(words)})).click()`;

function pages(s) {
  // [path, who, how]: who is signed in, or nobody. how.phone: axe at the
  // phone's width too, for a page that shows a phone something of its
  // own; how.then: script to run there first, for a state a click makes;
  // how.expect: script that answers what the page shows wrongly, or nothing;
  // how.installable: ask Chrome whether it would offer to install the site;
  // how.ua: as that browser says it is (an iPhone);
  // how.offline: open the page with no connection; how.kept: the same, on
  // a device that keeps a copy of what is theirs; how.leaving: sign out
  // first, having kept one; how.closed: as if the API and the dumps were
  // switched off (SWITCHED_OFF).
  return [
    ["/", null, { expect: HOME_EXAMPLE }],
    ["/", "admin"],
    // The index that opens as the search box is typed in, on the home page
    // and on Search: an ingredient's group ends with its own page.
    ["/", null, { phone: true, expect: LIVE_INDEX("home-q", "bis", "Biscuit") }],
    ["/search", null, { phone: true, expect: LIVE_INDEX("search-title", "chedd", "Aged cheddar", "/ingredients/") }],
    // A spine chosen on a phone: lifted, with its card under the shelf.
    ["/", null, { phone: true, then: CHOOSE_SPINE, expect: onPhone(SPINE_CHOSEN) }],
    ["/", null, { phone: true, installable: true, then: OFFER_INSTALL, expect: onPhone(INSTALL_OFFERED) }],
    ["/", null, { phone: true, ua: IPHONE, expect: INSTALL_HOW(true) }],
    ["/", null, { phone: true, then: OFFER_INSTALL, expect: onPhone(MENU_INSTALL("offer")) }],
    ["/", "cook", { phone: true, ua: IPHONE, expect: MENU_INSTALL("iphone") }],
    // A Mac with no touch screen is a computer; at a phone's width the
    // check gives it one, and it's an iPad.
    ["/", null, { ua: MAC, expect: `innerWidth < 640 ? "" : (${INSTALL_HOW(false)})` }],
    ["/search?q=biscuits", null, { phone: true, offline: true, expect: OFFLINE_PAGE }],
    ["/account", "cook", { phone: true, expect: KEPT_SWITCH_OFF }],
    ["/larder", "cook", { phone: true, kept: true, expect: KEPT_PAGE("Your larder", "Pantry") }],
    ["/shelf", "cook", { phone: true, kept: true, expect: KEPT_PAGE("Your shelves", "Wanted") }],
    ["/equipment/mine", "cook", { phone: true, kept: true, expect: KEPT_PAGE("Your equipment", "Kitchen") }],
    ["/saved", "cook", { phone: true, kept: true, expect: KEPT_PAGE("Saved recipes", "Cheddar Biscuits") }],
    ["/search?q=biscuits", "cook", { phone: true, kept: true, expect: KEPT_LINKS }],
    // A recipe he has saved is in the copy, with what it needs; one he
    // hasn't is the page for no connection.
    [`/recipes/${s.biscuits.id}`, "cook", { phone: true, kept: true, expect: KEPT_PAGE("Cheddar Biscuits", "Aged cheddar") }],
    [`/recipes/${s.web.id}`, "cook", { phone: true, kept: true, expect: KEPT_LINKS }],
    ["/", "cook", { phone: true, leaving: true, expect: LEFT }],
    ["/search", null, { expect: FILTERS_IN_MORE }],
    [`/search?i=${s.cheddar}`, null],
    ["/search?q=biscuits", null, { expect: `(${COLOR_BARS}) || (${INDEX_ROWS}) || (${FILTERS_IN_MORE})` }],
    ["/search?q=thumbnail+toast", null, { expect: COLOR_BARS }],
    ["/search?q=aged", null, { phone: true, expect: FOUND_IN("Slow-Roasted Aged Cheddar", "Cheddar Biscuits", "With Aged cheddar") }],
    ["/search?q=biscuits&kind=book&kind=website", null],
    ["/search?q=biscuits", "cook", { phone: true, then: TICK_BOOKS, expect: onPhone(BOOKS_TICKED) }],
    ["/search?q=biscuits&own=1", "cook", { phone: true, expect: SHELVES_PICKED({ checked: [true, true], chip: "On my shelves" }) }],
    [`/search?q=biscuits&own=1&sh=${s.loft}`, "cook", { phone: true, expect: SHELVES_PICKED({ checked: [false, true], chip: `On ${LONG}` }) }],
    ["/search?q=bake&own=lacking", "cook", { phone: true, expect: NOT_HIS({ choice: "Ones I don't have", chip: "Books I don't have", found: "Bake Number" }) }],
    // "number", not "bake": a word is read in a source's title too, and
    // Imported Bakes, on no shelf of his, would be found by its own.
    ["/search?q=number&own=unshelved", "cook", { expect: NOT_HIS({ choice: "On none of my shelves", chip: "On none of my shelves", found: "" }) }],
    ["/search?q=grilled&own=unshelved", "cook", { expect: NOT_HIS({ choice: "On none of my shelves", chip: "On none of my shelves", found: "Grilled Corn" }) }],
    [`/search?q=bake&own=lacking&sh=${s.loft}`, "cook", { expect: SHELVES_PICKED({ checked: [false, true], chip: `Not had on ${LONG}`, choice: "Ones I don't have" }) }],
    ["/sources?mine=lacking", "cook", { phone: true, expect: NOT_HIS_BOOKS({ choice: "Books you don't have", count: "books you don't have", wanted: true }) }],
    ["/sources?mine=unshelved", "cook", { expect: NOT_HIS_BOOKS({ choice: "Books on none of your shelves", count: "books on none of your shelves", wanted: false }) }],
    [`/search?tag=${s.vegetarian}`, null, { expect: `(${FILTERS_IN_MORE}) || (${FILTER_ARRIVED})` }],
    [`/search?q=biscuits&x=${s.cheddar}`, null, { expect: OLD_LINK }],
    // The long word's two recipes, pages 1 and 2: a title that wraps on a
    // phone keeps its number on its last line.
    [`/search?q=${LONG}`, null, { phone: true, expect: INDEX_ROWS }],
    ["/sources", null, { expect: COVERS_SHOWN }],
    [`/sources/${s.pictured}`, null, { expect: BOOK_COVER_WHOLE }],
    ["/sources", "cook", { expect: FIND_ON_BAND("book-filter") }],
    ["/sources", "cook", { phone: true, then: TICK_BOOKS, expect: onPhone(BOOKS_TICKED) }],
    ["/sources", "cook", { phone: true, then: TICK_BOOKS, expect: onPhone(TICKS_KEPT) }],
    ["/sources", "admin"],
    ["/sources?kind=book&kind=website&sort=recipes", null],
    ["/sources?decade=2020&sort=oldest", null, { phone: true, expect: FROM_DECADE(2020) }],
    [`/sources?cuisine=${s.italian}`, null, { phone: true, expect: OF_CUISINE(s.italian, "Italian") }],
    [`/sources?mine=1&sh=${s.loft}`, "cook", { phone: true, expect: SHELVES_KEPT([false, true]) }],
    ["/sources?mine=1", "cook", { expect: SHELVES_KEPT([true, true]) }],
    ["/sources?mine=1", "cook", { phone: true, expect: YOUR_BOOKS({ count: "2 of your books.", titles: [LONG, "The A11y Kitchen"].sort(), decade: "2020s (2)", cuisine: "Italian (1)" }) }],
    [`/sources?mine=1&cuisine=${s.italian}`, "cook", { expect: YOUR_BOOKS({ count: "1 of your books, Italian.", titles: ["The A11y Kitchen"], decade: "2020s (1)", cuisine: "Italian (1)" }) }],
    // The admin has none of his own, and views the cook's shelf through the
    // family: its books are his here, as in search.
    ["/sources?mine=1", "admin", { expect: YOUR_BOOKS({ count: "2 of your books.", titles: [LONG, "The A11y Kitchen"].sort(), decade: "2020s (2)", cuisine: "Italian (1)" }) }],
    ["/sources?mine=1", null, { expect: `!document.getElementById("source-mine") && /^\\d+ sources/.test(document.querySelector(".results-count")?.textContent.trim() ?? "") ? "" : "Signed out, Sources doesn't show every source"` }],
    ["/shelf", "cook", { phone: true, expect: SHELF_THEMES(s.italian) }],
    [`/sources/${s.book.id}`, null, { expect: `(${CRUMBS}) || (${BUY_BY_FORMAT}) || (${BUY_OUTLINED})` }],
    [`/sources/${s.book.id}`, null, { phone: true, then: CHOOSE_TOP_RATED, expect: onPhone(TOP_RATED_FIRST) }],
    [`/sources/${s.book.id}`, null, { phone: true, expect: `(${BOOK_BAND}) || (${onPhone(RECIPES_WITHIN_TWO)})` }],
    [`/sources/${s.book.id}`, "admin", { phone: true, expect: BOOK_BAND }],
    [`/sources/${s.book.id}`, "admin", { expect: `(${ADMIN_BAR("This book")}) || (document.getElementById("split") ? "A book of one edition offers a split" : "")` }],
    [`/sources/${s.twoInOne}`, "admin", { expect: SPLIT_OFFERED }],
    [`/sources/${s.twoInOne}`, "admin", { expect: COVERS_OFFERED }],
    ["/admin", "admin", { phone: true, expect: ADMIN_OVERVIEW }],
    ["/admin", "admin", { expect: COVERS_PANEL }],
    ["/admin", "admin", { expect: SWITCHES_PANEL }],
    ["/admin", "admin", { phone: true, then: FLIP_API, expect: onPhone(API_FLIPPED) }],
    ["/", null, { closed: true, expect: SWITCHED_OFF_SHOWN }],
    ["/data", null, { closed: true, expect: SWITCHED_OFF_SHOWN }],
    ["/account", "cook", { closed: true, expect: SWITCHED_OFF_SHOWN }],
    [`/sources/${s.twoInOne}`, "admin", { phone: true, then: CHECK_SECOND, expect: onPhone(SPLIT_PLANNED) }],
    [`/sources/${s.twoInOne}`, "cook", { expect: `document.getElementById("split") ? "The cook is offered a split" : ""` }],
    [`/sources/${s.site.id}`, null],
    [`/sources/${s.magazine.id}`, null],
    [`/sources/${s.show.id}`, null],
    [`/sources/${s.box.id}`, "cook"],
    [`/sources/${s.book.id}/edit`, "admin"],
    [`/sources/${s.fromIsbndb}`, null, { phone: true, then: `document.querySelector(".synopsis button")?.click()`, expect: ISBNDB_SHOWN }],
    [`/sources/${s.fromIsbndb}/edit`, "admin", { phone: true, expect: ISBNDB_EXPLAINED }],
    [`/sources/${s.keptBack}/edit`, "admin", { phone: true, expect: TITLE_KEPT }],
    [`/recipes/${s.isbndbRecipe}`, null, { phone: true, expect: NAMED_AS_SHOWN }],
    ["/admin/suggestions", "admin", { phone: true, then: PICK_ISBNDB_TITLES, expect: onPhone(SUGGESTED_ISBNDB_TITLE) }],
    ["/admin/suggestions", "admin", { phone: true, then: PICK_ISBNDB_AUTHORS, expect: onPhone(SUGGESTED_ISBNDB_AUTHOR) }],
    ["/admin/suggestions", "admin", { phone: true, then: PICK_ISBNDB_EDITIONS, expect: onPhone(SUGGESTED_ISBNDB_EDITION) }],
    ["/admin/suggestions", "admin", { phone: true, then: PICK_ISBNDB_TAGS, expect: onPhone(SUGGESTED_ISBNDB_TAG) }],
    [`/sources/${s.book.id}/recipes/new`, "admin"],
    [`/sources/${s.show.id}/recipes/new`, "admin"],
    [`/sources/${s.box.id}/recipes/new`, "cook"],
    [`/sources/${s.book.id}/bulk`, "admin", { phone: true, expect: BULK_EQUIPMENT }],
    [`/sources/${s.book.id}/bulk`, "admin", { phone: true, then: TYPE_KIT, expect: onPhone(BULK_CHECKS) }],
    [`/sources/${s.book.id}/bulk`, "admin", { phone: true, then: TYPE_MISSPELT, expect: onPhone(BULK_ASKED) }],
    [`/recipes/${s.biscuits.id}`, null, { phone: true, expect: `(${CRUMBS}) || (${BUY_OUTLINED}) || (${RECIPE_BUY}) || (${RECIPE_BAND("page 22")}) || (${NEEDS(["Biscuit cutter", "Stand mixer or Hand mixer", "Cast-iron skillet 10-inch"])})` }],
    [`/recipes/${s.blend.id}`, null, { expect: NEEDS_LINE("Nothing special.", false) }],
    [`/recipes/${s.blend.id}`, null, { phone: true, expect: onPhone(FIRST_INGREDIENT_SEEN) }],
    [`/recipes/${s.biscuits.id}`, "admin", { expect: `(${RECIPE_BUY}) || (${RECIPE_BAND("page 22")})` }],
    [`/recipes/${s.web.id}`, null, { expect: NEEDS_LINE("Not recorded yet.", false) }],
    [`/recipes/${s.web.id}`, "admin", { phone: true, expect: NEEDS_LINE("Not recorded yet.", true) }],
    [`/recipes/${s.web.id}`, "cook", { phone: true, expect: NEEDS_LINE("Not recorded yet.", "propose") }],
    [`/recipes/${s.issue.id}`, null],
    [`/recipes/${s.episode.id}`, null],
    [`/recipes/${s.pie.id}`, "cook"],
    [`/recipes/${s.biscuits.id}/edit`, "admin", { phone: true, expect: FORM_NEEDS(["Matched: Biscuit cutter", "2 options, in the book's order", "Matched: Cast-iron skillet, 10-inch"]) }],
    [`/recipes/${s.biscuits.id}/edit`, "admin", { phone: true, then: TYPE_NEED("8-inch wafle iron"), expect: onPhone(NEED_ASKED("Waffle iron", "8-inch Waffle iron")) }],
    [`/recipes/${s.word.id}/edit`, "admin", { phone: true, then: TYPE_NEED(LONG.slice(0, -2)), expect: onPhone(NEED_ASKED(LONG, LONG)) }],
    [`/recipes/${s.blend.id}/edit`, "admin", { expect: FORM_NEEDS([]) }],
    ["/ingredients", null, { phone: true, expect: `(${IN_HEADER("Ingredients")}) || (${NAME_INDEX("ingredient-list")}) || (${FIND_ON_BAND("ingredient-filter")})` }],
    ["/ingredients?top=true&sort=name", null, { expect: COUNT_SAID("/^\\d+ main ingredients\\.$/") }],
    ["/ingredients?q=cheddar", null, { expect: `(${COUNT_SAID("/^1 ingredient matches “cheddar”\\.$/")}) || (document.querySelector('ul.ingredient-list .index-where a[href^="/ingredients/"]')?.parentElement.textContent.trim().startsWith("Counts as Butter") ? "" : "Aged cheddar's line doesn't say what it counts as, with a link to it")` }],
    [`/ingredients/${s.cheddar}`, null, { expect: `(${COUNTS_AS}) || (${CRUMBS})` }],
    [`/ingredients/${s.cheddar}`, "admin", { expect: `(${COUNTS_AS}) || (${ADMIN_BAR("This ingredient")}) || (${SHOP_TERM({ name: "Aged cheddar", term: "aged cheddar cheese" })})` }],
    [`/ingredients/${s.cheese}`, null, { expect: `(${INCLUDES}) || (${ALLERGEN_NOTICE})` }],
    [`/ingredients/${s.cheese}`, null, { phone: true, expect: ITEM_PAGE({ says: /^In \d+ recipes across \d+ sources, including everything it includes$/, note: "as written", typed: "bake" }) }],
    ["/equipment", null, { phone: true, expect: `(${IN_HEADER("Equipment")}) || (${EQUIPMENT_LIST(false)}) || (${NAME_INDEX("equipment-list")}) || (${FIND_ON_BAND("equipment-filter")}) || (${COUNT_SAID("/^\\d+ pieces of equipment\\.$/")})` }],
    ["/equipment?assumed=true&sort=name", null, { phone: true, expect: EQUIPMENT_LIST(true) }],
    ["/equipment?q=frying+pan", null, { expect: `(${EQUIPMENT_LIST(true, 1)}) || (${COUNT_SAID("/^1 piece of equipment matches “frying pan”\\.$/")})` }],
    ["/equipment?q=no+such+thing", null, { expect: NO_TOOLS }],
    ["/equipment", "cook", { expect: NO_TOOLS }],
    ["/equipment", "admin", { phone: true, then: `document.querySelector("main details.add-panel").open = true`, expect: ADD_EQUIPMENT }],
    [`/equipment/${s.multicooker}`, "cook", { expect: NO_TOOLS }],
    [`/equipment/${s.standMixer}`, "cook", { expect: SEARCH_WITH("Search with stand mixer") }],
    [`/equipment/${s.stovetop}`, "cook", { expect: SEARCH_WITH("") }],
    [`/search?needs=${s.standMixer}`, null, { phone: true, expect: SEARCH_EQUIPMENT({ chip: "Needs Stand mixer", box: "search-needs", has: "Cheddar Biscuits", needs: "Needs Biscuit cutter, Stand mixer or Hand mixer and 1 more" }) }],
    [`/search?q=cheddar&no_equipment=${s.standMixer}`, "cook", { phone: true, expect: SEARCH_EQUIPMENT({ chip: "Without Stand mixer", box: "search-no-equipment", has: "Cheddar Biscuits", needs: "Needs Biscuit cutter, Stand mixer or Hand mixer and 1 more" }) }],
    [`/search?q=cheddar&no_equipment=${s.mixer}`, null, { expect: SEARCH_EQUIPMENT({ chip: "Without Mixer", box: "search-no-equipment", hasnt: "Cheddar Biscuits" }) }],
    [`/search?needs=${s.wok}`, null, { phone: true, then: TYPE_IN("search-needs", "mixer"), expect: onPhone(OFFERED("search-needs", ["Mixer 1 recipe", "Stand mixer 1 recipe", "Hand mixer 1 recipe"])) }],
    // 37 recipes name butter; 3 more use the aged cheddar put under it.
    ["/search", null, { phone: true, then: TYPE_IN("search-ingredient", "butter"), expect: onPhone(OFFERED("search-ingredient", ["Butter 40 recipes"])) }],
    [`/equipment/${s.standMixer}`, null, { phone: true, expect: `(${EQUIPMENT_RECIPES(["Cheddar Biscuits: Stand mixer or Hand mixer"])}) || (${EQUIPMENT_SAYS("Needed for 1 recipe in 1 book")})` }],
    [`/equipment/${s.standMixer}`, "cook", { phone: true, expect: ITEM_PAGE({ says: /^Needed for 1 recipe in 1 book$/, note: "as listed", by: "needs" }) }],
    [`/equipment/${s.mixer}`, null, { expect: `(${EQUIPMENT_RECIPES(["Cheddar Biscuits: Stand mixer or Hand mixer"])}) || (${EQUIPMENT_SAYS("Needed for 1 recipe in 1 book, including everything it includes")})` }],
    [`/equipment/${s.multicooker}`, "admin", { expect: `(${ADMIN_BAR("This equipment")}) || (${EQUIPMENT_TOOLS}) || (${SHOP_TERM({ name: "Multicooker", term: "electric multicooker" })})` }],
    [`/equipment/${s.wok}`, "admin", { phone: true, expect: SHOP_TERM({ name: "Wok", term: "" }) }],
    [`/equipment/${s.multicooker}`, "admin", { phone: true, then: OPEN_BAR, expect: ADMIN_BAR("This equipment") }],
    [`/equipment/${s.stovetop}`, "admin", { expect: `(${EQUIPMENT_TOOLS}) || (${SHOP_TERM({ none: true })})` }],
    [`/equipment/${s.wordyKit}`, null, { expect: HIERARCHY(["Counts as"], ["Includes"], "/equipment/") }],
    [`/equipment/${s.wordyKit}`, "admin", { phone: true, then: OPEN_HISTORY, expect: onPhone(HISTORY_LISTS) }],
    [`/equipment/${s.blender}`, null, { phone: true, then: OPEN_HISTORY, expect: onPhone(HISTORY_BEGAN("November 15, 2026")) }],
    [`/ingredients/${s.cheddar}`, "admin", { phone: true, then: OPEN_HISTORY, expect: onPhone(HISTORY_LISTS) }],
    [`/recipes/${s.biscuits.id}`, "admin", { phone: true, then: OPEN_HISTORY, expect: onPhone(HISTORY_LISTS) }],
    [`/sources/${s.book.id}`, "admin", { phone: true, then: OPEN_HISTORY, expect: onPhone(HISTORY_LISTS) }],
    [`/authors/${s.author}`, "admin", { phone: true, then: OPEN_HISTORY, expect: onPhone(HISTORY_LISTS) }],
    [`/equipment/${s.blender}`, "admin", { expect: `(${HIERARCHY(["Includes"], ["Counts as"], "/equipment/")}) || (${EQUIPMENT_TOOLS})` }],
    [`/equipment/${s.multicooker}`, null, { expect: `(${HIERARCHY(["Counts as"], ["Includes"], "/equipment/")}) || (${CRUMBS}) || (${EQUIPMENT_SAYS("No recipe lists it yet.")})` }],
    [`/equipment/${s.slowCooker}`, null, { expect: HIERARCHY(["Includes"], ["Counts as", "Also called"], "/equipment/") }],
    [`/equipment/${s.wok}`, null, { expect: HIERARCHY([], ["Counts as", "Includes", "Also called"], "/equipment/") }],
    [`/equipment/${s.stovetop}`, null, { expect: EQUIPMENT_SAYS("Expected in any kitchen, so recipes don't list it.") }],
    ["/authors", null, { expect: FIND_ON_BAND("author-filter") }],
    ["/authors?sort=recipes&kind=person", null],
    // Nothing has this id: each kind of page says so, under its band.
    ["/sources/00000000-0000-4000-8000-000000000000", null, { expect: NOT_THERE("Sources", "There's nothing here.") }],
    ["/recipes/00000000-0000-4000-8000-000000000000", null, { expect: NOT_THERE("Sources", "There's no recipe here.") }],
    ["/ingredients/00000000-0000-4000-8000-000000000000", null, { expect: NOT_THERE("Ingredients", "There's no ingredient here.") }],
    ["/equipment/00000000-0000-4000-8000-000000000000", null, { expect: NOT_THERE("Equipment", "There's no equipment here.") }],
    ["/authors/00000000-0000-4000-8000-000000000000", null, { expect: NOT_THERE("Authors", "There's no author here.") }],
    ["/groups/00000000-0000-4000-8000-000000000000", "cook", { expect: NOT_THERE("Groups", "There's no group here") }],
    [`/authors/${s.author}`, null, { phone: true, expect: `(${AUTHOR_PAGE}) || (${CRUMBS})` }],
    [`/authors/${s.author}`, "admin", { expect: ADMIN_BAR("This author") }],
    ["/groups", "cook"],
    [`/groups/${s.group.id}`, "cook", { expect: CRUMBS }],
    ["/invite/not-a-real-invite", null],
    ["/account", "cook", { expect: AGREEMENT_FOLDED }],
    ["/account", "cook", { phone: true, then: `document.querySelector(".agreement-panel details").open = true`, expect: AGREEMENT_FOLDED }],
    ["/account/flags", "admin"],
    ["/admin", "admin", { phone: true, expect: EQUIPMENT_RECORDED }],
    ["/admin/flags", "admin", { phone: true, expect: `(${ADMIN_BAR("Flagged recipes")}) || (${EQUIPMENT_FLAGS})` }],
    [`/recipes/${s.imported}`, "admin", { phone: true, expect: EQUIPMENT_FLAGS }],
    ["/admin/import", "admin", { phone: true, then: `document.querySelector("main details.how").open = true`, expect: onPhone(IMPORT_COLUMNS) }],
    ["/admin/imports", "admin"],
    ["/admin/suggestions", "admin", { phone: true, expect: `(${SUGGESTED_EQUIPMENT}) || (${SUGGESTED_FAMILY}) || (${SUGGESTED_SUBTITLE})` }],
    ["/admin/api", "admin"],
    ["/admin/clicks", "admin", { expect: CRUMBS }],
    ["/admin/merges", "admin"],
    ["/admin/shops", "admin"],
    ["/admin/shops", "cook"],
    ["/admin/cuisines", "admin", { phone: true, expect: CUISINES_PAGE }],
    ["/shelf/map", "cook", { phone: true, expect: `(${SHELF_MAP}) || (${SHELVES_KEPT([true, true])})` }],
    [`/shelf/map?sh=${s.loft}`, "cook", { phone: true, expect: SHELVES_KEPT([false, true]) }],
    ["/shelf/map", "cook", { phone: true, then: TAP_ITALY, expect: onPhone(ITALY_TAPPED) }],
    // The admin has no books of his own, and views the cook's shelf through
    // the family: its books are on his map (*Ray, 2026-12-06: "yes it should
    // show shared"*). He sees one shelf, so he's offered no choice of them.
    ["/shelf/map", "admin", { expect: `(${SHELF_MAP}) || (document.querySelector(".shelf-picker") ? "One shelf, and the map offers a choice of shelves" : "")` }],
    ["/shelf/map", null, { expect: `document.querySelector("main .status")?.textContent.includes("to see your cookbooks on a map") ? "" : "Signed out, the map doesn't offer to sign in"` }],
    ["/admin/cuisines", "cook", { expect: `document.querySelector("main .status")?.textContent.trim() === "This is for moderators." ? "" : "Someone not a moderator isn't told the page is for moderators"` }],
    ["/admin/links", "admin"],
    ["/admin/people", "admin"],
    ["/admin/changes", "admin"],
    ["/admin/review", "admin", { phone: true, expect: `(${PROPOSED_EQUIPMENT}) || (${REVIEW_NEW_EQUIPMENT(false)}) || (${REVIEW_CUISINE})` }],
    [`/sources/${s.book.id}`, "cook", { phone: true, then: OPEN_SUGGEST, expect: onPhone(CUISINE_SUGGEST) }],
    ["/admin/review", "admin", { phone: true, then: `[...document.querySelectorAll(".review-items .review-new")].find((d) => d.textContent.includes("New equipment")).querySelector("button").click()`, expect: onPhone(REVIEW_NEW_EQUIPMENT(true)) }],
    ["/admin/reports", "admin", { expect: REPORTED_EQUIPMENT }],
    [`/recipes/${s.biscuits.id}`, null, { phone: true, then: OPEN_REPORT, expect: onPhone(REPORT_REASONS(true)) }],
    [`/equipment/${s.wok}`, null, { phone: true, then: OPEN_REPORT, expect: `innerWidth >= 640 ? (${REPORT_BUTTON}) : (${REPORT_REASONS(false)})` }],
    [`/ingredients/${s.cheddar}`, null, { phone: true, then: OPEN_REPORT, expect: onPhone(REPORT_REASONS(false)) }],
    [`/sources/${s.waiting}`, "cook"],
    [`/recipes/${s.biscuits.id}/propose`, "cook", { phone: true, expect: FORM_NEEDS(["Matched: Biscuit cutter", "2 options, in the book's order", "Matched: Cast-iron skillet, 10-inch"]) }],
    [`/sources/${s.book.id}/propose`, "cook"],
    [`/recipes/${s.biscuits.id}`, "cook", { expect: ALLERGEN_NOTICE }],
    ["/account", "admin", { expect: AGREEMENT_FOLDED }],
    ["/requests", null],
    ["/requests", "cook"],
    ["/admin/suggestions", "admin", { phone: true, then: PICK_SUBTITLES, expect: onPhone(ACCEPT_CAPITALS) }],
    ["/admin/suggestions", "cook"],
    ["/data", null],
    ["/larder", "cook", { expect: HOW_FOLDED(false) }],
    ["/larder", "admin"],
    ["/search?larder=1", "cook"],
    ["/larder", null, { expect: HOW_FOLDED(true) }],
    ["/equipment/mine", "cook", { phone: true, expect: `(${HOW_FOLDED(false)}) || (${MY_EQUIPMENT}) || (${MINE_IN_MENU})` }],
    ["/equipment/mine", "admin", { phone: true, expect: MY_EQUIPMENT_SHARED }],
    ["/equipment/mine", null, { expect: HOW_FOLDED(true) }],
    [`/recipes/${s.biscuits.id}`, "cook", { phone: true, expect: LACKING(["Biscuit cutter", "Stand mixer or Hand mixer", "Cast-iron skillet 10-inch"], 0) }],
    [`/recipes/${s.biscuits.id}`, "admin", { phone: true, expect: LACKING(["Biscuit cutter You don't have this", "Stand mixer or Hand mixer", "Cast-iron skillet 10-inch You don't have this"], 2) }],
    ["/search?equipment=mine", "cook", { phone: true, expect: OWN_EQUIPMENT({ lists: ["Kitchen", "Cabin"], has: "Cheddar Biscuits", all: true }) }],
    [`/search?q=cheddar&el=${s.kitchenList}&el=${s.cabinList}`, "cook", { expect: OWN_EQUIPMENT({ lists: ["Kitchen", "Cabin"], has: "Cheddar Biscuits" }) }],
    [`/search?q=cheddar&el=${s.kitchenList}`, "cook", { phone: true, expect: OWN_EQUIPMENT({ lists: ["Kitchen"], hasnt: "Cheddar Biscuits" }) }],
    ["/shelf", "cook", { phone: true, expect: `(${SHELVES_DRAWN}) || (${NOT_HERE_YET("Wanted", "1 book, not ordered yet")}) || (${NOT_HERE_YET("On order", "1 book, not here yet")}) || (${HOW_FOLDED(false, true)})` }],
    ["/shelf", "cook", { phone: true, then: MOVE_BOOKS, expect: onPhone(BOOKS_MOVING) }],
    ["/shelf", "cook", { phone: true, then: EDIT_SHELVES, expect: onPhone(`(${WANTS_ON_SHELF}) || (${ORDERED_ON_SHELF}) || (${SHELVES_ORDERED})`) }],
    ["/shelf", "cook", { phone: true, then: PRESS_ISBN, expect: onPhone(ISBN_OPENED) }],
    ["/shelf", "admin", { phone: true, expect: NOT_HERE_YET("Wanted", "1 book, not ordered yet") }],
    ["/shelf", null, { phone: true, expect: HOW_FOLDED(true, true) }],
    // The book Cy wants: its shops first, on a phone.
    [`/sources/${s.long.id}`, "cook", { phone: true, expect: `(${WANTED_BOOK}) || (${BUY_BY_FORMAT})` }],
    ["/saved", "cook", { expect: `(${COLOR_BARS}) || (${SAVED_BAND}) || (${SAVED_CARDS("Cooked it")}) || (${HOW_FOLDED(false, true)})` }],
    ["/saved", "admin", { expect: SAVED_READ_ONLY }],
    // Its other tab, and a card's two buttons pressed, each of which leaves
    // a line with Undo where the card was.
    ["/saved", "cook", { phone: true, then: OPEN_COOKED, expect: onPhone(SAVED_CARDS("Cook again")) }],
    ["/saved", "cook", { phone: true, then: SAVED_PRESS("Cooked it"), expect: onPhone(SAVED_DONE("Moved “(.+)” to Cooked\\.")) }],
    ["/saved", "cook", { phone: true, then: SAVED_PRESS("Remove"), expect: onPhone(SAVED_DONE("Removed “(.+)”\\.")) }],
    [
      "/saved",
      "cook",
      { phone: true, then: `${SAVED_PRESS("Cooked it")}; ${SAVED_LEAVE}`, expect: onPhone(SAVED_GONE) },
    ],
    ["/saved", null, { expect: HOW_FOLDED(true, true) }],
    // "How this works" opened by hand on each, on a phone.
    ["/shelf", "cook", { phone: true, then: OPEN_HOW }],
    ["/shelf", "cook", { phone: true, then: TYPE_ISBNS, expect: onPhone(ISBNS_TYPED) }],
    ["/shelf", "cook", { phone: true, then: SHELF_ASKS_WHICH, expect: onPhone(WHICH_ASKED) }],
    ["/shelf", "cook", { phone: true, then: CHOOSE_FILE("goodreads_library_export.csv", GOODREADS, "9780393541113"), expect: onPhone(FILE_READ({ said: "4 books in goodreads_library_export.csv: the 3 with an ISBN are added to the box above; 1 without one, listed below to add by hand.", without: ['A Title "Quoted" and Broken over a Line, by Someone'], button: "Add 3 books" })) }],
    ["/shelf", "cook", { phone: true, then: CHOOSE_FILE("storygraph_export.csv", STORYGRAPH), expect: onPhone(FILE_READ({ said: "2 books in storygraph_export.csv: the one with an ISBN is added to the box above; 1 without one, listed below to add by hand.", without: [`${LONG}, by ${LONG}`], button: "Add 1 book" })) }],
    ["/shelf", "cook", { phone: true, then: CHOOSE_FILE("spreadsheet.csv", SPREADSHEET), expect: onPhone(FILE_READ({ said: "2 books in spreadsheet.csv: the one with an ISBN is added to the box above; 1 without one, listed below to add by hand. One of those had an ISBN a spreadsheet saved as a number, which loses its last digits: export the file again and choose it without opening it first.", without: ["Lost Digits, by Oli Other (its ISBN was saved as a number: 9.78E+12)"], button: "Add 1 book" })) }],
    ["/shelf", "cook", { phone: true, then: CHOOSE_FILE("librarything_export.tsv", LIBRARYTHING), expect: onPhone(FILE_READ({ said: "3 books in librarything_export.tsv: the 2 with an ISBN are added to the box above; 1 without one, listed below to add by hand.", without: ["Gran's Notebook, by Gran"], button: "Add 2 books" })) }],
    ["/shelf", "cook", { phone: true, then: CHOOSE_FILE("my_books.csv", ["Title,Author", "Plenty,Yotam Ottolenghi"]), expect: onPhone(FILE_READ({ said: "This file has no ISBN column. Export your books as a CSV file, and choose that.", error: true })) }],
    ["/larder", "cook", { phone: true, then: OPEN_HOW }],
    ["/equipment/mine", "cook", { phone: true, then: OPEN_HOW }],
    ["/equipment/mine", "cook", { phone: true, then: `[...document.querySelectorAll(".equipment-lists-page .larder-items > li")].find((li) => li.querySelector("strong").textContent.trim() === "Nana's cauldron").querySelector(".larder-item-name button").click()`, expect: onPhone(CHOOSE_EQUIPMENT) }],
    ["/equipment/mine", "cook", { phone: true, then: `[...document.querySelectorAll(".equipment-lists-page .larder-list-head button")].find((b) => b.textContent.trim() === "Share").click()`, expect: onPhone(`document.querySelector(".equipment-lists-page fieldset.larder-share legend")?.textContent.trim() === "Who else sees it" ? "" : "Share opens nothing to choose a group in"`) }],
    ["/saved", "cook", { phone: true, then: OPEN_HOW }],
    ["/saved#notes", "cook", { expect: COLOR_BARS }],
    ["/saved#notes", "admin"],
    ["/search?sv=1", "cook"],
    [`/sources/${s.book.id}`, "cook"],
    ["/search?own=1&q=biscuit", "cook"],
    ["/privacy", null, { expect: `(${AD_PRIVACY}) || (${PRODUCERS_SAID})` }],
    ["/privacy", null, { phone: true, expect: `(${AD_PRIVACY}) || (${PRODUCERS_SAID})` }],
    ["/terms", null, { expect: PRODUCERS_SAID }],
    // Asking for something to be taken down, and the administrators' list.
    ["/takedown", null, { phone: true, expect: TAKEDOWN_FORM }],
    ["/takedown", null, { phone: true, then: PRESS_SEND, expect: onPhone(TAKEDOWN_MISSING) }],
    ["/admin/takedowns", "admin", { phone: true, expect: TAKEDOWN_LISTED }],
    ["/admin/takedowns", "cook"],
    // Producers: their page, with a card's list of states opened on a phone;
    // and on the page of an ingredient under what they supply.
    ["/producers", null, { expect: PRODUCERS_SHOWN }],
    ["/producers", "cook", { expect: PRODUCERS_SHOWN }],
    [
      "/producers",
      null,
      { phone: true, then: `document.querySelector(".producer-card details summary").click()`, expect: PRODUCERS_SHOWN },
    ],
    [`/ingredients/${s.cheddar}`, null, { phone: true, expect: PRODUCER_ON_INGREDIENT }],
    ["/welcome", "new"],
    ["/sign-in-failed", null],
    // A long book: on a phone its parts are in another order, with the
    // first thirty recipes; then with all of them shown.
    [`/sources/${s.long.id}`, null, { phone: true, then: CHOOSE_TOP_RATED, expect: onPhone(TOP_RATED_FIRST) }],
    [
      `/sources/${s.long.id}`,
      "cook",
      { phone: true, then: `document.querySelector(".show-all button").click()` },
    ],
    // Ingredient links' other tables, and the two forms a moderator opens on
    // an ingredient's page: on a phone each is laid out for one.
    ["/admin/links", "admin", { phone: true, then: press("Unsure foods") }],
    ["/admin/links", "admin", { phone: true, then: press("Other names") }],
    [`/ingredients/${s.oats}`, "admin", { phone: true, then: press("+ Record") }],
    [`/ingredients/${s.oats}`, "admin", { phone: true, then: press("+ Link") }],
    // The admin bar on a phone, opened; and an admin page's "How this
    // works", which is closed until asked for.
    [
      "/admin/flags",
      "admin",
      { phone: true, then: OPEN_BAR, expect: ADMIN_BAR("Flagged recipes") },
    ],
    // And the bars an ingredient's, a source's and an author's page add for
    // themselves, opened: an ingredient with recipes, so "Delete" is a
    // sentence and not a link, and two authors with a second of their name
    // to merge, one of them the long word.
    [`/ingredients/${s.cheddar}`, "admin", { phone: true, then: OPEN_BAR, expect: ADMIN_BAR("This ingredient") }],
    [`/sources/${s.book.id}`, "admin", { phone: true, then: OPEN_BAR, expect: ADMIN_BAR("This book") }],
    [`/authors/${s.author}`, "admin", { phone: true, then: OPEN_BAR, expect: `(${ADMIN_BAR("This author")}) || (${DUPLICATE_SAID})` }],
    [`/authors/${s.wordyAuthor}`, "admin", { phone: true, then: OPEN_BAR, expect: `(${ADMIN_BAR("This author")}) || (${DUPLICATE_SAID})` }],
    [
      "/admin/suggestions",
      "admin",
      { phone: true, then: OPEN_HOW },
    ],
    // Search: "More options" opened, signed out and with a larder, which
    // on a phone has the filters in it; opened by a link with a filter set;
    // and kept to what can be made now, with recipes to list and with none.
    ["/search", null, { phone: true, then: `document.querySelector(".more-toggle").click()` }],
    ["/search?larder=1", "cook", { phone: true, then: `document.querySelector(".more-toggle").click()` }],
    [`/search?tag=${s.vegetarian}`, null, { phone: true, expect: FILTER_ARRIVED }],
    [`/search?i=${s.cheddar}&missing=0`, null, { phone: true, expect: MAKE_NOW }],
    [`/search?i=${s.cheddar}&missing=0&tag=${s.vegetarian}`, null, { phone: true, expect: MAKE_NOW }],
    // What a phone folds away, opened: a flag being dismissed, a change's
    // rows, the ways to add a source, and what changes a book.
    [
      "/admin/flags",
      "admin",
      {
        phone: true,
        then: `[...document.querySelectorAll(".flag-actions button")].find((b) => b.textContent.includes("Dismiss")).click()`,
      },
    ],
    ["/admin/changes", "admin", { phone: true, then: `document.querySelector(".change-more").click()` }],
    ["/sources", "admin", { phone: true, then: `document.querySelector(".add-toggle").click()` }],
    ["/sources", "admin", { phone: true, then: ASK_WHICH, expect: onPhone(WHICH_ASKED) }],
    [`/sources/${s.book.id}`, "admin", { phone: true, then: `document.querySelector(".fold-toggle").click()` }],
    // Shops: one being changed, with a link tried; and one being added.
    [
      "/admin/shops",
      "admin",
      {
        phone: true,
        then: `(async () => {
          document.querySelector(".shop-controls [data-edit]").click();
          await new Promise((r) => setTimeout(r, 100));
          [...document.querySelectorAll(".shop-form button")].find((b) => b.textContent.trim() === "Test link").click();
        })()`,
      },
    ],
    ["/admin/shops", "admin", { phone: true, then: `document.querySelector("[data-add]").click()` }],
    // A producer being changed, with what it supplies; and one being added.
    [
      "/admin/shops",
      "admin",
      { phone: true, then: `document.querySelector('section[aria-labelledby="shops-producer"] [data-edit]').click()` },
    ],
    ["/admin/shops", "admin", { phone: true, then: `document.querySelector('[data-add="producer"]').click()` }],
    // Admin's diets: one being changed, and one being added.
    ["/admin", "admin", { phone: true, then: `document.querySelector(".diet-avoids .change").click()` }],
    ["/admin", "admin", { phone: true, then: `document.querySelector(".diet-avoids .add-diet").click()` }],
    // The long word's own pages. Its other places are on pages above: both
    // lists of flags, the reports, the clicks, the requests, Cy's larder,
    // shelf and saved recipes, the lists of sources, ingredients and authors.
    [`/sources/${s.wordy.id}`, null],
    [`/sources/${s.wordy.id}`, "admin"],
    [`/sources/${s.wordy.id}`, "cook", { phone: true, expect: SHELVES_ON_BOOK }],
    [`/sources/${s.wordy.id}/edit`, "admin"],
    [`/sources/${s.wordy.id}/bulk`, "admin"],
    [`/recipes/${s.word.id}`, null, { expect: CRUMBS }],
    [`/recipes/${s.word.id}`, "admin"],
    [`/recipes/${s.word.id}`, "cook"],
    [`/recipes/${s.word.id}/edit`, "admin"],
    [`/authors/${s.wordyAuthor}`, null],
    [`/authors/${s.wordyAuthor}`, "admin"],
    [`/ingredients/${s.wordyIngredient}`, null, { expect: NEITHER }],
    [`/ingredients/${s.wordyIngredient}`, "admin"],
    [`/search?q=${LONG}`, null],
    [`/search?i=${s.wordyIngredient}`, "cook"],
  ];
}

// Chrome over the DevTools protocol, as the render checks drive it.
const PORT = 9400 + Math.floor(Math.random() * 400);
async function browser(n) {
  const port = PORT + n;
  const proc = spawn(CHROME, [
    "--headless=new",
    "--disable-gpu",
    "--no-sandbox",
    `--remote-debugging-port=${port}`,
    `--user-data-dir=${join(tmpdir(), `openlarder-a11y-${port}`)}`,
    "about:blank",
  ]);
  let ws;
  for (let i = 0; i < 100 && !ws; i++) {
    try {
      const list = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
      const page = list.find((t) => t.type === "page");
      if (page) ws = new WebSocket(page.webSocketDebuggerUrl);
    } catch {}
    if (!ws) await sleep(200);
  }
  if (!ws) throw new Error(`Chrome didn't start (${CHROME})`);
  await new Promise((r) => ws.addEventListener("open", r));
  let id = 0;
  const pending = new Map();
  const failures = [];
  // What the page is still waiting for (settle): its requests not yet
  // answered, and whether the document asked for has loaded. Both are kept
  // by the document they belong to (Chrome's loader id), since the page
  // before can still be asking, or only now saying it has loaded, as it's
  // left: a recipe form's check of its lines was waited ten seconds for by
  // the page after it.
  const inflight = new Map();
  const state = { loader: "", loaded: new Set() };
  // The site's service worker, as Chrome attaches it: it has a connection
  // of its own, which cutting the page's leaves alone (connection, below).
  const workers = new Set();
  ws.addEventListener("message", (e) => {
    const m = JSON.parse(e.data);
    if (m.id && pending.has(m.id)) {
      pending.get(m.id)(m);
      pending.delete(m.id);
    }
    if (m.method === "Target.attachedToTarget" && m.params.targetInfo.type === "service_worker")
      workers.add(m.params.sessionId);
    if (m.method === "Target.detachedFromTarget") workers.delete(m.params.sessionId);
    // What a worker asks for isn't the page's to wait for.
    if (m.sessionId) return;
    // Not the tab's icon: Chrome asks for that itself, and was seen never
    // to say it had come.
    if (m.method === "Network.requestWillBeSent" && !m.params.request.url.includes("/favicon."))
      inflight.set(m.params.requestId, { url: m.params.request.url, loader: m.params.loaderId });
    if (m.method === "Network.loadingFinished" || m.method === "Network.loadingFailed")
      inflight.delete(m.params.requestId);
    if (m.method === "Page.lifecycleEvent" && m.params.name === "load")
      state.loaded.add(m.params.loaderId);
    if (m.method === "Runtime.exceptionThrown")
      failures.push(m.params.exceptionDetails?.exception?.description?.split("\n")[0]);
    // The check answers for covers itself, so the app asks Open Library for
    // none: cover 1 is a picture, and any other fails (users.sql has one of each).
    if (m.method === "Fetch.requestPaused") {
      const { requestId, request } = m.params;
      if (request.url.includes("/covers/1-"))
        send("Fetch.fulfillRequest", {
          requestId,
          responseCode: 200,
          responseHeaders: [{ name: "Content-Type", value: "image/png" }],
          body: COVER,
        });
      else send("Fetch.failRequest", { requestId, errorReason: "Failed" });
    }
  });
  const send = (method, params = {}, sessionId) =>
    new Promise((r) => {
      const n = ++id;
      pending.set(n, r);
      ws.send(JSON.stringify({ id: n, method, params, ...(sessionId ? { sessionId } : {}) }));
    });
  // The connection cut, or put back: the page's, and the service worker's
  // own, since what the worker fetches for a page goes by that.
  const connection = async (offline) => {
    const how = { offline, latency: 0, downloadThroughput: -1, uploadThroughput: -1 };
    await send("Network.emulateNetworkConditions", how);
    for (const worker of workers) {
      await send("Network.enable", {}, worker);
      await send("Network.emulateNetworkConditions", how, worker);
    }
  };
  const evaluate = async (expression) => {
    const m = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
    if (m.result?.exceptionDetails) throw new Error(m.result.exceptionDetails.exception?.description);
    return m.result?.result?.value;
  };
  await send("Page.enable");
  // Books checked for a shelf are kept in the tab (checkedBooks.ts), and a
  // browser's views share one: each page starts with none, as a new tab's
  // would. Before the page's own script, so nothing hangs on a dialog.
  await send("Page.addScriptToEvaluateOnNewDocument", { source: "try { sessionStorage.clear(); } catch {}" });
  await send("Page.setLifecycleEventsEnabled", { enabled: true });
  await send("Runtime.enable");
  await send("Network.enable");
  // The page has the window's focus, as it does in front of a person. A
  // headless browser's has none, and then no element is sent a focus or a
  // blur event whatever is focused: the Undo line on Saved recipes, which
  // waits for focus to leave it, never saw it leave (2026-11-15).
  await send("Emulation.setFocusEmulationEnabled", { enabled: true });
  // What it says it is, to say again after a view that says otherwise.
  const userAgent = (await send("Browser.getVersion")).result.userAgent;
  await send("Fetch.enable", { patterns: [{ urlPattern: "*/covers/*" }] });
  await send("Target.setAutoAttach", { autoAttach: true, waitForDebuggerOnStart: false, flatten: true });
  return {
    userAgent,
    send,
    evaluate,
    connection,
    failures,
    inflight,
    state,
    close: () => (ws.close(), proc.kill()),
  };
}

// Pages load their data after they're drawn: "Loading…" is still up, or a
// recipe's ingredient lines aren't checked yet. And a font not yet in, or
// something still moving (a cover fading in), would be measured as it won't
// stay.
const BUSY = `[
  document.readyState !== "complete" && "the document",
  /Loading…/.test(document.querySelector("main")?.innerText ?? "") && "“Loading…”",
  !!document.querySelector(".line-row input:not(:placeholder-shown)") && !document.querySelector(".line-tag") && "the ingredient lines' check",
  document.fonts.status !== "loaded" && "a font",
  document.getAnimations().some((a) => a.playState === "running" && Number.isFinite(a.effect?.getComputedTiming().endTime)) && "something moving",
].filter(Boolean).join(", ")`;
const QUIET = 3;

// Waits for the page to stop: loaded, nothing asked for and not yet answered,
// and nothing BUSY, three times running, 50ms apart. What an answer sets off
// (another request, a redraw) starts at once, so a page quiet that long has
// finished. Answers nothing, or what it was still waiting for after ten
// seconds: that one is looked at as it is, and named at the end.
async function settle(b) {
  const until = Date.now() + 10_000;
  let quiet = 0;
  let busy = "";
  while (quiet < QUIET && Date.now() < until) {
    await sleep(50);
    if (!b.state.loaded.has(b.state.loader)) busy = "the page to load";
    else
      busy = [...b.inflight.values()]
        .filter((r) => r.loader === b.state.loader)
        .map((r) => r.url)
        .join(", ");
    // Mid-load there's no page to answer, and that isn't quiet.
    busy ||= (await b.evaluate(BUSY)) ?? "the page to answer";
    quiet = busy ? 0 : quiet + 1;
  }
  return busy;
}

// Loads a page afresh, and waits for it. From /saved to /saved#notes is no
// load at all to Chrome, and the page stays as whoever was signed in before
// saw it: every view of the notes had been the signed-out page. That one
// goes by way of an empty page, so it's loaded like any other.
async function go(b, url) {
  let went = await b.send("Page.navigate", { url });
  if (!went.result?.loaderId) {
    await b.send("Page.navigate", { url: "about:blank" });
    went = await b.send("Page.navigate", { url });
    if (!went.result?.loaderId) throw new Error(`${url} wasn't loaded afresh`);
  }
  // This document's from here on; what the ones before left is dropped.
  b.state.loader = went.result.loaderId;
  b.state.loaded = new Set([...b.state.loaded].filter((id) => id === b.state.loader));
  for (const [id, r] of b.inflight) if (r.loader !== b.state.loader) b.inflight.delete(id);
  return settle(b);
}

// axe's WCAG A and AA rules on the page as it is: what fails, and what it
// couldn't decide (contrast over an image, say), which is reported, not failed.
async function runAxe(b) {
  if (!(await b.evaluate("typeof axe !== 'undefined'"))) await b.evaluate(AXE);
  return b.evaluate(
    `axe.run(document, { runOnly: { type: "tag", values: ${JSON.stringify(TAGS)} } }).then(r => ({ incomplete: r.incomplete.map(v => ({ id: v.id, nodes: v.nodes.slice(0, 2).map(n => n.target.join(" ")) })), violations: r.violations.map(v => ({ id: v.id, impact: v.impact, help: v.help, nodes: v.nodes.slice(0, 3).map(n => n.target.join(" ") + (n.any[0]?.message ? " — " + n.any[0].message : "")) })) }))`,
  );
}

// Against the width asked for, not innerWidth: with a phone's emulation the
// browser widens its layout viewport to fit what's too wide, so innerWidth
// grows with the overflow and hides anything short of extreme.
const overflowOf = (b, width) => b.evaluate(`document.documentElement.scrollWidth - ${width}`);
// Which elements reach past the screen's right edge: the innermost of
// them, so the one to fix is named rather than guessed at (a CI-only
// overflow on the home page, 2026-12-09, gave only its 20px).
const widest = (b, width) =>
  b.evaluate(`(() => {
    // Not what a box scrolls or clips: that doesn't widen the page.
    const clipped = (e) => {
      for (let p = e.parentElement; p && p !== document.body; p = p.parentElement)
        if (getComputedStyle(p).overflowX !== "visible") return true;
      return false;
    };
    const over = [...document.querySelectorAll("body *")].filter(
      (e) => e.getBoundingClientRect().right > ${width} + 0.5 && !clipped(e),
    );
    const inner = over.filter((e) => !over.some((o) => o !== e && e.contains(o)));
    const name = (e) => e.tagName.toLowerCase() + (e.id ? "#" + e.id : "") + [...e.classList].map((c) => "." + c).join("");
    const said = inner.slice(0, 4).map((e) => name(e) + " to " + Math.round(e.getBoundingClientRect().right) + "px");
    return said.length ? ": " + said.join(", ") : "";
  })()`);

// Every page has the band under the header and one h1 (Ray's redesign
// spec, 2026-12-08, its acceptance checks). The heading is on the band;
// search's is the count of what it found, under the band, which has the
// search box where a title would be (the spec's 3.3). Looked for on every
// page the check opens, in whatever state the entry leaves it: a source
// that isn't there had neither until this looked.
//
// Not the page for no connection (OFFLINE_PAGE): it isn't the app's. The
// service worker hands it over whole, and it may ask for nothing, the
// stylesheet with the band's colors included.
const BAND = `(() => {
  if (document.title === "No connection · OpenLarder" && !document.querySelector(".site-header")) return "";
  const bands = document.querySelectorAll("main .page-band").length;
  if (bands !== 1) return "has " + bands + " bands under the header, not one";
  const headings = [...document.querySelectorAll("h1")];
  if (headings.length !== 1) return "has " + headings.length + " h1 headings, not one";
  if (!headings[0].textContent.trim()) return "its h1 says nothing";
  return headings[0].closest(".page-band") || headings[0].matches(".search-page .results-head") ? "" : "its h1 isn't on the band";
})()`;
// A page of something that isn't there (a wrong link, a thing merged or
// removed) says so under a band with a heading and the way back to the
// list it would be in.
const NOT_THERE = (parent, words) => `(() => {
  const heading = document.querySelector("main .page-band h1")?.textContent.trim();
  if (heading !== "Not found") return "The page's heading is “" + heading + "”, not “Not found”";
  const back = document.querySelector("main .page-band a.crumb-back");
  if (back?.textContent.trim() !== ${JSON.stringify(parent)}) return "The link back reads “" + back?.textContent.trim() + "”, not ${parent}";
  const said = [...document.querySelectorAll("main article > p")].map((p) => p.textContent.trim()).join(" ");
  return said.startsWith(${JSON.stringify(words)}) ? "" : "Under the band it says “" + said + "”";
})()`;

// The control: a page with problems planted in it must fail, or a clean run
// means nothing (the checker isn't running, or isn't looking).
async function control(b) {
  await phone(b, PHONE);
  await go(b, `${BASE}/privacy`);
  // Too wide by 20px, which is less than a recipe's page was over by. (As
  // wide as the screen exactly isn't too wide at all: main has no padding
  // of its own, and the control said so.)
  await b.evaluate(
    `document.querySelector("main").insertAdjacentHTML("beforeend", '<p style="color:#ccc;background:#fff">faint</p><img src="/x.png"><div style="width:${PHONE + 20}px">wide</div><p style="width:2rem">Breakfast</p><table><tr><td style="width:4rem">a title of a good many words in a column left no room</td></tr></table>')`,
  );
  const found = (await runAxe(b)).violations.map((v) => v.id);
  const wide = await overflowOf(b, PHONE);
  const missed = ["color-contrast", "image-alt"].filter((id) => !found.includes(id));
  if (wide <= 0) missed.push("overflow");
  if (!(await b.evaluate(BROKEN_WORDS)).some((w) => w.startsWith('"Breakfast"'))) missed.push("a broken word");
  if (!(await b.evaluate(SQUEEZED_CELLS)).some((c) => c.startsWith('"a title of a good many words'))) missed.push("a squeezed cell");
  // The page as it is has its band and heading; with a second heading
  // planted, or its band taken away, it hasn't.
  if (await b.evaluate(BAND)) missed.push("a page with its band and one heading, called wrong");
  await b.evaluate(`document.querySelector("main").insertAdjacentHTML("beforeend", "<h1>Another</h1>")`);
  if (!(await b.evaluate(BAND)).includes("2 h1 headings")) missed.push("a second h1");
  await b.evaluate(`document.querySelector("main .page-band").remove()`);
  if (!(await b.evaluate(BAND)).includes("0 bands")) missed.push("a page without the band");
  if (missed.length)
    throw new Error(`The control wasn't caught (missed ${missed.join(", ")}); the check proves nothing.`);
  // What's only too wide under a finger is missed if the phone has a mouse.
  if (!(await b.evaluate(`matchMedia("(pointer: coarse)").matches`)))
    throw new Error("The phone isn't a touch screen; what's sized for a finger isn't being checked.");
}

// The screen a page is looked at on: under 600px it's a phone, with a finger.
async function phone(b, width) {
  await b.send("Emulation.setDeviceMetricsOverride", {
    width,
    height: 900,
    deviceScaleFactor: 1,
    mobile: width < 600,
  });
  await b.send("Emulation.setTouchEmulationEnabled", { enabled: width < 600, maxTouchPoints: 5 });
}

// The site's service worker is running this page and has kept its one
// page; or what's missing, after ten seconds.
const SERVICE_WORKER_READY = `(async () => {
  if (!("serviceWorker" in navigator)) return "This browser has no service workers";
  for (let i = 0; i < 100; i++) {
    if (navigator.serviceWorker.controller && (await caches.match("/offline.html"))) return "";
    await new Promise((r) => setTimeout(r, 100));
  }
  return navigator.serviceWorker.controller ? "The service worker hasn't kept a page for when there's no connection" : "No service worker is running the page";
})()`;

// One view: what's wrong with it, what axe couldn't decide, and what it was
// still waiting for if it never stopped.
async function check(b, path, who, theme, width, how = {}) {
  await b.send("Emulation.setEmulatedMedia", {
    features: [{ name: "prefers-color-scheme", value: theme }],
  });
  await phone(b, width);
  await b.send("Network.clearBrowserCookies");
  if (who)
    await b.send("Network.setCookie", {
      name: "openlarder_session",
      value: how.leaving ? LEAVING(theme, width) : TOKENS[who],
      url: `${BASE}/`,
      httpOnly: true,
    });
  const stopped = (problem) => ({ problems: [problem], undecided: [], busy: "" });
  // With no connection: the site is opened first, so its service worker
  // is there and has kept its page, and then the connection is cut. It is
  // put back when the view has been looked at (below), whatever was found.
  if (how.offline) {
    await go(b, `${BASE}/`);
    const ready = await b.evaluate(SERVICE_WORKER_READY);
    if (ready) return stopped(ready);
  }
  // A copy of what is theirs, switched on as a person would, on Account's
  // page. how.kept: then the connection is cut, and the page is read from
  // the copy. how.leaving: then they sign out by the site's own form, for
  // real, and the page is opened signed out.
  if (how.kept || how.leaving) {
    await go(b, `${BASE}/account`);
    const kept = await b.evaluate(KEEP_HERE);
    if (kept) return stopped(kept);
  }
  if (how.leaving) {
    await b.evaluate(`document.querySelector('form[action="/api/auth/logout"]').submit()`);
    await sleep(1500);
  }
  if (how.offline || how.kept) await b.connection(true);
  if (how.ua)
    await b.send("Emulation.setUserAgentOverride", {
      userAgent: how.ua,
      platform: how.ua.includes("iPhone") ? "iPhone" : "MacIntel",
    });
  const closed = how.closed
    ? await b.send("Page.addScriptToEvaluateOnNewDocument", { source: SWITCHED_OFF })
    : null;
  try {
    return await look(b, path, theme, width, how);
  } finally {
    if (closed) await b.send("Page.removeScriptToEvaluateOnNewDocument", { identifier: closed.identifier });
    if (how.ua) await b.send("Emulation.setUserAgentOverride", { userAgent: b.userAgent });
    if (how.offline || how.kept) await b.connection(false);
    // The next view begins with no copy on the device, as a device does.
    if (how.kept) await b.evaluate(`caches.delete("openlarder-yours-v1")`).catch(() => {});
  }
}

// A page as it is opened, and what's wrong with it.
async function look(b, path, theme, width, how) {
  let busy = await go(b, `${BASE}${path}`);
  if (how.then && width < 600) {
    await b.evaluate(how.then);
    busy = (await settle(b)) || busy;
  }
  const problems = [];
  const undecided = [];
  // What the page should be showing, where an entry says: its answer is
  // what's wrong, or nothing.
  // (Not between a phone and a desktop: those views are for layout, and
  // are signed in whoever the entry was written for.)
  const between = BETWEEN.includes(width);
  if (how.expect && !between) {
    const wrong = await b.evaluate(how.expect);
    if (wrong) problems.push(wrong);
  }
  // Chrome's own word on whether the site can be installed as an app. It
  // is of the site, not the page, so one entry asks, once a theme.
  if (how.installable && width >= 600) {
    const said = await b.send("Page.getInstallabilityErrors");
    for (const e of said.result?.installabilityErrors ?? [{ errorId: "Chrome didn't say" }])
      problems.push(`Chrome won't offer to install the site: ${e.errorId}`);
  }
  const overflow = await overflowOf(b, width);
  if (overflow > 0) problems.push(`scrolls sideways by ${overflow}px at ${width}px wide${await widest(b, width)}`);
  for (const word of await b.evaluate(BROKEN_WORDS)) problems.push(`breaks ${word} in two`);
  for (const cell of await b.evaluate(SQUEEZED_CELLS)) problems.push(`squeezes a table: ${cell}`);
  const band = await b.evaluate(BAND);
  if (band) problems.push(band);
  // axe once per theme and page, at desktop width; the phone pass is for
  // layout, unless the page shows a phone something of its own.
  if (!between && (width >= 600 || how.phone)) {
    const { violations, incomplete } = await runAxe(b);
    for (const v of violations)
      problems.push(`${v.id} (${v.impact}): ${v.help}\n      ${v.nodes.join("\n      ")}`);
    for (const v of incomplete)
      for (const node of v.nodes) undecided.push(`${v.id}: ${path} (${theme}) ${node}`);
  }
  return { problems, undecided, busy };
}

const s = await seed();
const views = [];
for (const theme of ["light", "dark"])
  for (const [path, who, how] of pages(s))
    for (const width of [1280, PHONE]) views.push({ path, who, theme, width, how });
// Between the two, each page once at each width, signed in: as Cy where the
// entry is signed out or his, as Ada where only she may see it.
const middle = new Map(
  pages(s).map(([path, who]) => [`${path} ${who ?? "cook"}`, { path, who: who ?? "cook" }]),
);
for (const { path, who } of middle.values())
  for (const width of BETWEEN) views.push({ path, who, theme: "light", width, how: {} });
const browsers = await Promise.all(
  Array.from({ length: Math.min(WORKERS, views.length) }, (_, n) => browser(n)),
);
// Each browser takes the next view not yet taken; what they find is kept by
// the view's place, so it's printed in the order it always was.
const found = new Array(views.length);
let next = 0;
let failed = 0;
try {
  await control(browsers[0]);
  await Promise.all(
    browsers.map(async (b) => {
      for (let n = next++; n < views.length; n = next++) {
        const v = views[n];
        found[n] = await check(b, v.path, v.who, v.theme, v.width, v.how);
      }
    }),
  );
  for (const b of browsers)
    for (const f of b.failures) {
      failed++;
      console.log(`✗ script error: ${f}`);
    }
} finally {
  for (const b of browsers) b.close();
}
const checked = views.length;
const named = (v) => `${v.path} (${v.who ?? "signed out"}, ${v.theme}, ${v.width}px)`;
views.forEach((v, n) => {
  if (!found[n].problems.length) return;
  failed++;
  console.log(`✗ ${named(v)}`);
  for (const p of found[n].problems) console.log(`    ${p}`);
});
const undecided = new Set(found.flatMap((f) => f.undecided));
if (undecided.size) {
  console.log("For a person to look at, where axe couldn't decide:");
  for (const where of undecided) console.log(`    ${where}`);
}
if (found.some((f) => f.busy)) {
  console.log("Still busy after ten seconds, and looked at as they were:");
  views.forEach((v, n) => found[n].busy && console.log(`    ${named(v)}: waiting for ${found[n].busy}`));
}
console.log(
  `${checked} page views checked (axe at 1280px, and at ${PHONE}px where a phone has its own; layout at ${PHONE}px, as a touch screen, and signed in at ${BETWEEN.join(", ")}px), ${failed} with problems.`,
);
process.exit(failed ? 1 : 0);
