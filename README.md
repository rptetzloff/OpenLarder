# OpenLarder

A free, open index of the recipes in cookbooks: which book, which page of which
edition, and what goes in them. See [SCOPING.md](SCOPING.md) for what it is and
what it is not, and [DATA_MODEL.svg](DATA_MODEL.svg) for the catalog's shape.

The catalog is open data under the ODbL. It stores facts about recipes, never a
book's instructions or headnotes.

## Stack

FastAPI and SQLAlchemy on PostgreSQL 17, migrations by Alembic, and a Vue 3 +
Vite front end. One container serves the API and the built SPA.

## Running it

Postgres in a container, the API from a virtualenv:

```sh
docker compose up -d db          # Postgres on localhost:54320
python -m venv .venv
.venv/Scripts/pip install -e '.[dev]'     # .venv/bin/pip off Windows
cp .env.example .env
.venv/Scripts/alembic upgrade head
.venv/Scripts/uvicorn openlarder.main:app --reload
```

The front end, in another terminal:

```sh
cd web && npm install && npm run dev     # http://localhost:5173
```

Or the whole thing as it deploys, built from the Dockerfile:

```sh
docker compose up --build        # http://localhost:8000
```

### Which site this is

| Variable | Value |
| --- | --- |
| `OPENLARDER_ENVIRONMENT` | `production` on the live site. Anything else (`development` unless set, `staging`) shows a band above the header on every page saying it's that site |
| `OPENLARDER_NOTICE` | Optional. A line of plain text shown in that band instead, in any environment, production included: "Down for maintenance at 9pm" |
| `OPENLARDER_META_TAGS` | Optional. `<meta>` tags for every page's head, as JSON by name, for site verification: `{"impact-site-verification": "56d10364-..."}` (Barnes & Noble's affiliate programme, through Impact). Each is written first in the head with the standard `content`, except Impact's, which is written with `value` alone, as its snippet has it |

### Analytics

Page views are counted with a self-hosted [Umami](https://umami.is)
(analytics.py). Without these settings nothing is counted; one without the
other, and the app refuses to start.

| Variable | Value |
| --- | --- |
| `OPENLARDER_UMAMI_SCRIPT_URL` | The tracker's address on the Umami server, `https://<umami host>/script.js` |
| `OPENLARDER_UMAMI_WEBSITE_ID` | The site's id in Umami (Settings → Websites → the site's tracking code shows it) |

A browser asking not to be tracked (Do Not Track or Global Privacy Control)
never loads the tracker. A page view sends the path only (no query string,
invite links as /invite), no page title, and the referring site's address
only. A sign-in sends one event more, "sign-in", saying whether the account
is new or returning and no page: the callback marks the address it goes to
(`#signed-in=new`) and the loader takes the mark off, so no cookie is set
for it. The privacy page names the Umami host when it's set.

### Sign-ups from ads

Google Ads can be told which ad clicks led to a new account, with none of
Google's script on the site (adclicks.py; *Ray, 2026-11-13*). Off unless
set.

| Variable | Value |
| --- | --- |
| `OPENLARDER_AD_CLICKS` | `true` to switch it on; `false` unless set. It needs `OPENLARDER_SESSION_SECRET`, which signs its cookie: without that the app refuses to start |

Switched on: an ad's click id (`?gclid=`, `gbraid` or `wbraid`) on a
page's address is kept in the cookie `ol_ad_click` for 90 days; a new
account made by that browser in that time adds one row to `ad_conversions`
(the click id, when it was clicked, the minute the account was made, and
nothing that says which account); the row is deleted 90 days later. The
privacy page says all this only while it's on.

Nothing is kept for a browser sending `Sec-GPC: 1` or `DNT: 1`, for
someone signed in, or for a visitor in the EEA, the UK or Switzerland.
The country is Cloudflare's `CF-IPCountry` header, **and without it
nothing is kept at all**: Cloudflare's IP Geolocation (Network → IP
Geolocation) has to be on, and a test from a machine that isn't behind
Cloudflare has to send the header itself.

Setting it up, in order:

1. **Google Ads.** Auto-tagging on (Admin → Account settings). A
   conversion action for offline conversions: category Sign-up, named
   `OpenLarder sign-up` exactly, count One, click-through window 90 days.
   Leave those countries out of the campaigns too. Wait four to six hours
   before the first import.
2. **The role.** Once, as a superuser, after migration 0075:
   `psql "$SUPERUSER_URL" -v role=ads_exporter -v password="$ADS_DB_PASSWORD" -f scripts/ads_role.sql`.
   It may read `ad_conversions` and mark a row exported, and nothing else.
3. **The sheet.** One tab, with this header row, shared only with the
   Google account that owns the Google Ads connection:
   `gclid | gbraid | wbraid | conversion_name | conversion_time | order_id`.
4. **n8n, every six hours**, as `ads_exporter`, with the two statements in
   `scripts/ads_export.sql`: run `pending`; append its rows to the sheet;
   then run `exported` once for each row the sheet confirmed, with its
   `order_id`. Once a day, delete the sheet's rows older than 90 days.
   The statements are tested as that role; the workflow around them isn't
   something this repo can run.
5. **Google Ads again.** Connect the sheet as a data source (Tools → Data
   manager), map the columns, and schedule the import. `conversion_time`
   is written as `2026-11-13 16:03:00+00:00`, UTC; if the mapping wants
   another format, change it in `pending`.
6. **Switch it on**, then check: `curl -si "https://openlarder.com/?gclid=TeSt_abc-123456" | grep -i set-cookie`
   shows `ol_ad_click`; with `-H "Sec-GPC: 1"`, or a malformed id, it
   shows nothing. Google refuses a made-up click id, so the whole path is
   checked with one real click on an ad and a new account.

### The service worker

The site can be installed as an app (`web/public/site.webmanifest`), and a
service worker, `web/public/sw.js`, gives it a page to show when there's no
connection (`web/public/offline.html`). For everyone, it keeps that one
page and nothing else, and every request goes to the network as if it
weren't there.

On a device where someone has switched it on ("Keep my kitchen on this
device", on Account's page), it also keeps a copy of what is theirs: the
larder, shelf, equipment and saved recipes pages, what those ask the server
for, what they're drawn with, and each recipe they have saved with their
notes on it, so its page opens too. Those are still fetched from the network
every time; the copy answers only when the network doesn't. The copy is
taken off the device when the switch is turned off, on signing out or
deleting the account, when the server says nobody or somebody else is
signed in, and after 30 days without the server saying its owner is. What
may be kept is listed in `sw.js` (`PAGES`, `DATA`, `RECIPE`), and
`tests/test_offline.py` fails when that list changes: adding to it adds to
what stays on a device, and to the Privacy page.

A browser that has opened the site keeps the worker until it's given
another, so:

- **To change it,** change `sw.js`. A browser fetches it again by itself
  (it's sent `no-cache`, as the page it keeps and the manifest are) and the
  new one takes over at once. If the page it keeps has changed, give `KEPT`
  a new name, so it's fetched again.
- **To be rid of it,** ship a `sw.js` whose `activate` calls
  `self.registration.unregister()`, and leave it there. Deleting the file
  leaves the old worker running in every browser that has it.

It isn't asked for under the dev server (`npm run dev`), only by a built
site.

### Data dumps

The weekly ODbL dumps (dumps.py) go to S3-compatible object storage, and
/data links them. Without these settings there are no dumps; with some but
not all, the app refuses to start. An administrator switches the dumps, and
the public API, off and on from Admin (switches.py); that needs no setting.

| Variable | Value |
| --- | --- |
| `OPENLARDER_DUMPS_ENDPOINT` | The store's API address. For Cloudflare R2, `https://<account id>.r2.cloudflarestorage.com` |
| `OPENLARDER_DUMPS_BUCKET` | The bucket, e.g. `openlarder-data` |
| `OPENLARDER_DUMPS_ACCESS_KEY` | An access key that can write to the bucket. For R2: an R2 API token with Object Read & Write on that bucket gives this and the next |
| `OPENLARDER_DUMPS_SECRET_KEY` | Its secret. Never committed |
| `OPENLARDER_DUMPS_PUBLIC_URL` | Where the bucket is read from: its custom domain (`https://data.openlarder.com`) or its `r2.dev` address |
| `OPENLARDER_DUMPS_REGION` | `auto` unless set, which R2 wants; another store's region otherwise |
| `OPENLARDER_TRUST_RECIPES` | Approved recipes that make a contributor trusted, `250` unless set (with the next, both needed) |
| `OPENLARDER_TRUST_BOOKS` | Different books those approved recipes are in, `5` unless set |
| `OPENLARDER_DUMPS_KEEP_DAYS` | How long a dump is kept, `365` unless set (at least 7). Older ones are deleted from the bucket and `/data`; the newest always stays |

The bucket needs public reading (R2: a custom domain or the r2.dev address
under the bucket's Settings). The access key needs to delete too, which R2's
Object Read & Write does.

### Sign-in

Sign-in goes through Authgear Cloud at `auth.openlarder.com` (see
[SCOPING.md](SCOPING.md#sign-in)). Without these variables the site runs with
sign-in off, and `/api/auth/login` answers 503. With some but not all of them,
the app refuses to start and names the ones missing.

| Variable | Value |
| --- | --- |
| `OPENLARDER_OIDC_ISSUER` | `https://auth.openlarder.com`, with no trailing slash: it is compared exactly |
| `OPENLARDER_OIDC_CLIENT_ID` | From the OpenLarder application in Authgear |
| `OPENLARDER_OIDC_CLIENT_SECRET` | From the same page. Never committed |
| `OPENLARDER_SESSION_SECRET` | Any long random string, e.g. `python -c "import secrets; print(secrets.token_urlsafe(32))"`. The same on every instance |
| `OPENLARDER_PUBLIC_URL` | `https://openlarder.com` in production. Unset locally |

`OPENLARDER_PUBLIC_URL` matters behind Coolify's proxy: the app sees plain
http there, so without it the callback URL it sends would be `http://` and
Authgear, which matches redirect URIs exactly, would refuse it. Authgear
accepts three: `/api/auth/callback` on `localhost:5173`, `localhost:8000` and
`openlarder.com`. A new address needs adding there first.

### Internet Archive

Each web recipe's page is copied to the Internet Archive when it's added
(`archive.py`). That works without these, as an anonymous visitor with lower
limits; set both to use an archive.org account's API keys instead. Both or
neither: with one alone, they're ignored.

| Variable | Value |
| --- | --- |
| `OPENLARDER_ARCHIVE_ACCESS_KEY` | From https://archive.org/account/s3.php, signed in to the account |
| `OPENLARDER_ARCHIVE_SECRET_KEY` | From the same page. Never committed |
| `OPENLARDER_ARCHIVE_WEB_PAGES` | `true` unless set; `false` stops web recipes asking the Internet Archive for a copy, for throwaway checks |

### Hardcover

Book covers come from Hardcover where it has one, else Open Library
(`hardcover.py`, `edition_covers.py`). Without a token nothing is asked and
covers are Open Library's. A book is looked up as it's added; Admin › Covers
from Hardcover looks up the rest, 500 editions a press. The free plan allows
5,000 requests a day, and one request looks up 100 ISBNs.

| Variable | Value |
| --- | --- |
| `OPENLARDER_HARDCOVER_TOKEN` | An API token from hardcover.app, Settings › Hardcover API. It expires when its account says; covers stop being looked up then, and the ones found stay. Never committed |

### ISBNdb

Books' details and covers from ISBNdb, a paid service (`isbndb.py`). A
book added by its ISBN is made from ISBNdb's record where it has one
(*Ray, 2026-12-13*): its title, subtitle, authors, publisher and year
become the book's own, the book is marked (`sources.from_isbndb`), and it
and its recipes are left out of the data dumps. An ISBN that ISBNdb lists
with an edition already here becomes another edition of that book instead,
with the ISBN alone and no moderator's step (*Ray, 2026-12-13: "Join
it"*); where ISBNdb is wrong, Split editions on the book's page takes it
out again. Open Library is asked
only for an ISBN ISBNdb doesn't know. The API isn't kept from such a
book: that rests on the API being switched off (Admin).

The rest of a record is kept apart, in `isbndb_records`, and shown on the
site's own pages only: never in a data dump, nor to a program reading the
API, as its licence asks. Its cover comes first, then Hardcover's, then Open Library's.
Its title, subtitle, publisher and year are shown in place of ours where a
person hasn't set ours by hand or kept it (the edit form's "Keep our
title"), and a title that isn't plainly ours waits in Suggestions
(`isbndb_titles.py`); ours is what the edit form, the API and the
dumps have. An author it names that our credits don't waits in
Suggestions; accepted, the name is shown after ours on the book's pages,
in the lists and beside its recipes, never added to the credits (`isbndb_authors.py`). Its synopsis, page
count, binding and (for a book not in English) language are shown on a
book's page too. A printed edition it lists that we don't have waits in
Suggestions; accepted, it's added as an edition of ours with the ISBN
alone (`isbndb_editions.py`). A cuisine or diet of ours that its subjects
name ("Cooking, Thai") waits in Suggestions; accepted, the book is tagged
with it (`isbndb_subjects.py`). A book is looked up as it's added; Admin › Details and covers from ISBNdb
looks up the rest, 500 editions a press, 100 ISBNs a request. Without a
key nothing is asked or shown.

**If the subscription ends**, its licence asks for everything taken from it
to be deleted: run `python -m openlarder.isbndb --forget` in the app's
container. It takes the suggestions of its titles, authors, editions and tags too, and the authors accepted; editions and tags accepted are ours, and stay. **It does not undo a book made from ISBNdb's record**: that book's title, authors, publisher and year are its own and stay, and the command says how many such books there are. Pages fall back to Hardcover and Open Library. Cloudflare may
keep showing an ISBNdb cover it had stored until it drops it; purge its
cache to be sure.

| Variable | Value |
| --- | --- |
| `OPENLARDER_ISBNDB_KEY` | The API key from isbndb.com's account page. Never committed |

Signing out goes on to Authgear's end-session endpoint, which returns people
to `https://openlarder.com/`. That address is registered in Authgear as a
post-logout redirect URI; an address that isn't is sent to Authgear's own page
instead.

`/healthz` answers when the process is up; `/readyz` when it can reach the
database, with the schema revision it is on. The API docs are at `/api/docs`.

### FoodData Central

Ingredients link to USDA FoodData Central's generic foods, kept in the
database. An administrator loads them from Admin › FoodData Central, or in
the app's container:

    python -m openlarder.fdc load

That downloads the files in `OPENLARDER_FDC_DATASETS` (JSON list; the
defaults are the Foundation, SR Legacy and survey CSV zips current in
November 2026). USDA publishes new Foundation and survey releases under new
file names, from https://fdc.nal.usda.gov/download-datasets; set the new
names and load again. Foods are updated in place and never removed.

### Emptying the catalog

To import the household index again from scratch, in the app's container
(Coolify's terminal for it):

```sh
python -m openlarder.reset                # the catalog
python -m openlarder.reset --everything   # and every account, group and request
```

It lists what it would delete and asks for the site's host name
(`OPENLARDER_PUBLIC_URL`'s, so `openlarder.com`); anything else deletes
nothing. The catalog reset deletes everything in the catalog, family
collections included, with people's larder items, the catalog's edit
history, flags, reports, suggested changes and import history; accounts,
groups, larder lists, requests (unlinked, to link again as their books
come back) and takedown requests stay. `--everything` deletes those too, with all edit history and
the list of published data dumps. Neither touches what the site starts
with: the tag list, the equipment list (what each recipe needs goes with
the recipe), the allergens and what diets avoid, FoodData Central's foods,
the shops, and the schema's version. After it you sign in as a new user, so make yourself owner again
by hand (`roles.py` has the statement). There's no undo: run a backup first
(Coolify's backups of the database, to their private R2 bucket; the data
dumps are no backup).

## Tests

```sh
.venv/Scripts/pytest
.venv/Scripts/ruff check . && .venv/Scripts/ruff format --check .
cd web && npm run typecheck
```

The tests need the Postgres from `docker compose up db`. Each run creates its
own database beside the configured one, migrates it, and drops it afterwards.
CI (`.github/workflows/ci.yml`) runs the same checks plus a build of the image,
and the accessibility check below.

The accessibility check (`web/a11y/check.mjs`) runs every kind of page through
axe-core's WCAG 2.1 AA rules in light and dark, and checks that none scrolls
sideways on a 360px touch screen, breaks an ordinary word in two, or squeezes
a table's column to a few letters; and the same of each page's layout, signed
in, at 700, 820, 900 and 1024px. `A11Y_BETWEEN=640,660,680` looks at other
widths in their place, for a sweep. It adds
a sample catalog through the API, so give it a throwaway database and an app
with archiving off:

```sh
docker compose exec -T db psql -U openlarder -d postgres -c "CREATE DATABASE openlarder_a11y"
docker run -d --name openlarder-a11y --network openlarder_default -p 8001:8000 \
  -e OPENLARDER_DATABASE_URL=postgresql+psycopg://openlarder:openlarder@db:5432/openlarder_a11y \
  -e OPENLARDER_ARCHIVE_WEB_PAGES=false -e OPENLARDER_AD_CLICKS=true \
  -e OPENLARDER_SESSION_SECRET=only-for-this-check openlarder-api
docker compose exec -T db psql -U openlarder -d openlarder_a11y < web/a11y/users.sql
cd web && A11Y_BASE=http://localhost:8001 npm run a11y
```

Ad clicks are on so that the privacy page is the one that says so, the longer
of its two; the check fails if it finds the other. It needs Chrome (`CHROME`
points at it if it isn't where the script looks), and
takes about a minute with four browsers at once (`A11Y_WORKERS` for another
number).

The countries a cuisine can name, `src/openlarder/countries.py`, are written
by `scripts/countries.py` from Natural Earth's countries at 1:50m (release
v5.1.2, public domain). Run it again rather than editing the file; it
fetches the release from GitHub. The map's outlines, `web/src/worldmap.json`,
are written the same way by `scripts/world_map.py`, from the same release.
Each country's cuisine, `src/openlarder/cuisine_adjectives.py` (India,
Indian), is written by `scripts/cuisine_adjectives.py` from Wikidata (CC0),
with the picks Ray checked kept in the script.

For speed, `scripts/perf/scale.sql` turns a copy of the catalog into one the
size of production's (every recipe 19 more times), and `scripts/perf/bench.sh`
times the search endpoints for any images against it. Local figures are a
fraction of production's, whose CPUs are slower; compare images, not numbers.

```sh
docker compose exec -T db psql -U openlarder -d postgres -c "CREATE DATABASE openlarder_perf"
docker compose exec -T db sh -c "pg_dump -U openlarder openlarder | psql -q -U openlarder -d openlarder_perf"
docker compose exec -T db psql -U openlarder -d openlarder_perf < scripts/perf/scale.sql
sh scripts/perf/bench.sh openlarder-api:latest
```

Once per clone, turn on the repo's git hooks:

```sh
git config core.hooksPath .githooks
```

`pre-push` refuses to push to a branch whose pull request has already merged.
It needs `gh`, and lets the push through when `gh` is missing or offline.

House rules for working here are in [CLAUDE.md](CLAUDE.md); reporting a
security problem is in [SECURITY.md](SECURITY.md).
