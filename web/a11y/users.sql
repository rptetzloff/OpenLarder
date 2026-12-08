-- Three people for the accessibility check (check.mjs): an admin, who adds
-- the catalog it looks at, an ordinary person with a private collection and
-- a group, and someone new who hasn't chosen a name, for the welcome page.
-- Their session tokens are fixed and known, so this is for a throwaway
-- database only: CI's, or a local one.
WITH people AS (
  -- Both have accepted the contributor agreement (its version is
-- agreement.VERSION); Cy is a contributor, so what he adds waits for review.
-- His name is one word as long as a name may be (names.MAX_LENGTH, 32), so
-- the check sees every place a name is shown with nowhere to break it.
INSERT INTO users (issuer, subject, display_name, role, agreed_at, agreed_version)
  VALUES ('a11y-check', 'admin', 'Ada Admin', 'owner', now(), '2026-11-10.2'),
         ('a11y-check', 'cook', 'Cylopadotemachoselachogaleokrani', 'contributor', now(), '2026-11-10.2'),
         ('a11y-check', 'new', NULL, 'user', NULL, NULL)
  ON CONFLICT (issuer, subject) DO UPDATE SET display_name = EXCLUDED.display_name
  RETURNING id, subject
)
INSERT INTO user_sessions (user_id, token_hash, expires_at)
SELECT id, sha256(('a11y-check-token-' || subject || '-0123456789abcdef')::bytea),
       now() + interval '1 day'
FROM people
ON CONFLICT (token_hash) DO UPDATE SET expires_at = EXCLUDED.expires_at;

-- Four more sessions of Cy's, each ended for real by one view of the check:
-- signing out takes the copy kept on a device with it (public/sw.js), and
-- the session the rest of the check uses is left alone.
INSERT INTO user_sessions (user_id, token_hash, expires_at)
SELECT u.id, sha256(('a11y-check-token-leaving-' || view || '-0123456789abcdef')::bytea),
       now() + interval '1 day'
FROM users u, (VALUES ('light-1280'), ('light-360'), ('dark-1280'), ('dark-360')) AS views(view)
WHERE u.issuer = 'a11y-check' AND u.subject = 'cook'
ON CONFLICT (token_hash) DO UPDATE SET expires_at = EXCLUDED.expires_at;

-- Suggestions for the admin queue, as n8n writes them; nothing in the API
-- adds one. The ingredients are used by nothing, so anyone may see them; the
-- third suggestion names one that has gone.
WITH i AS (
  INSERT INTO ingredients (name, match_key)
  VALUES ('Quick-Cooking Oats', 'a11y quick cooking oat'), ('Quick-Cook Oats', 'a11y quick cook oat')
  ON CONFLICT DO NOTHING
  RETURNING id, name
), pair AS (
  SELECT (SELECT id FROM i WHERE name = 'Quick-Cooking Oats') AS a,
         (SELECT id FROM i WHERE name = 'Quick-Cook Oats') AS b
)
INSERT INTO suggestions (kind, target, proposal, reason, confidence, model, prompt_version)
SELECT kind, jsonb_build_array(LEAST(a, x)::text, GREATEST(a, x)::text),
       jsonb_build_object('a_id', a, 'b_id', x, 'a_name', 'Quick-Cooking Oats', 'b_name', b_name,
                          'decision', decision, 'keep_name', 'a', 'similarity', similarity,
                          'certainty', certainty),
       'Interchangeable names for the same product.', 1, 'gemma4:12b', 'merge-v1'
FROM pair, (VALUES ('merge', 'same', '0.9875', 'Quick-Cook Oats', true, 'certain'),
                   ('parent', 'b_under_a', '0.84', 'Quick-Cook Oats', true, 'likely'),
                   ('merge', 'same', '0.81', 'Rolled Oats', false, NULL)) AS v(kind, decision, similarity, b_name, real, certainty),
     LATERAL (SELECT CASE WHEN real THEN b ELSE gen_random_uuid() END AS x) AS other
WHERE a IS NOT NULL
ON CONFLICT DO NOTHING;

-- A tag suggestion, as Workflow 4 writes one, for a recipe of a small public
-- source of its own (the check's catalog is added later, through the API).
WITH s AS (
  INSERT INTO sources (title) VALUES ('Tag Suggestion Kitchen') RETURNING id
), r AS (
  INSERT INTO recipes (source_id, title, chapter)
  SELECT id, 'Seeded Rye Loaf', 'Yeast Breads' FROM s RETURNING id
)
INSERT INTO suggestions (kind, target, proposal, reason, confidence, model, prompt_version)
SELECT 'tag', jsonb_build_array(r.id::text, t.id::text),
       jsonb_build_object('recipe_id', r.id, 'tag_id', t.id, 'recipe_title', 'Seeded Rye Loaf',
                          'tag_name', t.name, 'certainty', 'certain'),
       'A loaf of bread, in the Yeast Breads chapter.', 0.9, 'gemma4:12b', 'tag-v1'
FROM r, tags t WHERE t.kind = 'course' AND t.name = 'Bread'
ON CONFLICT DO NOTHING;

-- A merge of two books, one undone, for Merged books (book_merge.py): into
-- the source above, by the administrator.
INSERT INTO book_merges (gone_id, gone_title, kept_id, merged_by, saved, undone_by, undone_at)
SELECT gen_random_uuid(), t.title, s.id, u.id,
       jsonb_build_object('editions', jsonb_build_array(gen_random_uuid()::text),
                          'recipes', '[]'::jsonb),
       CASE WHEN t.undone THEN u.id END, CASE WHEN t.undone THEN now() END
FROM sources s, users u,
     (VALUES ('Tag Suggestion Kitchen (second printing)', false),
             ('Tag Suggestion Kitchen, revised', true)) AS t (title, undone)
WHERE s.title = 'Tag Suggestion Kitchen' AND u.subject = 'admin';

-- Two books with a cover picture, for the cards that show one
-- (components/SourceCover.vue). Nothing in the API gives a book a cover
-- without asking Open Library, and the check doesn't: it answers for these
-- two itself, sending a picture for cover 1 and failing cover 2.
WITH s AS (
  INSERT INTO sources (title) VALUES ('Picture on the Cover'), ('Picture That Never Came')
  RETURNING id, title
)
INSERT INTO editions (source_id, open_library_cover_id)
SELECT id, CASE title WHEN 'Picture on the Cover' THEN 1 ELSE 2 END FROM s;

-- Two books ISBNdb was asked about, as asking it leaves them (nothing in
-- the check asks it): one whose title ISBNdb has in better capitals, which
-- its pages show at once, with ISBNdb's long subtitle, publisher and year;
-- one whose ISBNdb title isn't plainly ours, waiting in Suggestions; and
-- one whose title a moderator kept, ISBNdb's offered back (isbndb_titles.py).
-- The first shows an author from ISBNdb a moderator accepted, with a word
-- of sixty letters in it; the second's waits in Suggestions
-- (isbndb_authors.py). The first has ISBNdb's synopsis too, two paragraphs
-- and a list, as isbndb.synopsis leaves one, and its page count, binding
-- and a language that isn't English.
WITH s AS (
  INSERT INTO sources (title, title_by_person) VALUES
    ('Shown From Isbndb', false), ('Asked About Its Title', false), ('Kept et Back', true)
  RETURNING id, title
), e AS (
  INSERT INTO editions (source_id) SELECT id FROM s RETURNING id, source_id
)
INSERT INTO isbndb_records (edition_id, found, title, subtitle, publisher, published_year, authors,
  authors_accepted, synopsis, pages, binding, language, other_isbns, subjects)
SELECT e.id, true,
  CASE s.title WHEN 'Shown From Isbndb' THEN 'Shown from ISBNdb'
    WHEN 'Kept et Back' THEN 'Kept Et Back' ELSE 'Another Almanac Entirely' END,
  CASE s.title WHEN 'Shown From Isbndb'
    THEN 'Lopadotemachoselachogaleokranioleipsanodrimhypotrimmatosilph and Other Bakes' END,
  'Harbour Press', 2021,
  CASE s.title WHEN 'Shown From Isbndb' THEN ARRAY['Tess Lopadotemachoselachogaleokranioleipsanodrimhypotrimmatosilph']
    WHEN 'Asked About Its Title' THEN ARRAY['Oli Other'] ELSE '{}' END,
  CASE s.title WHEN 'Shown From Isbndb' THEN ARRAY['Tess Lopadotemachoselachogaleokranioleipsanodrimhypotrimmatosilph']
    ELSE '{}' END,
  CASE s.title WHEN 'Shown From Isbndb' THEN
    E'Bakes for every day, and Lopadotemachoselachogaleokranioleipsanodrimhypotrimmatosilph for the rest.\n\nInside:\n\n'
    || E'• Cakes\n• Pies' END,
  CASE s.title WHEN 'Shown From Isbndb' THEN 1240 END,
  CASE s.title WHEN 'Shown From Isbndb' THEN 'Paperback' END,
  CASE s.title WHEN 'Shown From Isbndb' THEN 'fre' ELSE 'eng' END,
  CASE s.title WHEN 'Asked About Its Title' THEN ARRAY['9780000000019'] ELSE '{}' END,
  CASE s.title WHEN 'Asked About Its Title' THEN ARRAY['Cookbooks', 'Cooking, Thai']
    ELSE '{}' END
FROM e JOIN s ON s.id = e.source_id;
INSERT INTO suggestions (kind, target, proposal, reason, model, prompt_version)
SELECT 'isbndb_author', jsonb_build_object('source_id', s.id::text, 'name', 'Oli Other'),
  jsonb_build_object('source_id', s.id::text, 'edition_id', e.id::text, 'name', 'Oli Other'),
  'ISBNdb names them as an author of this book; its credits don''t.',
  'rules', 'isbndb-authors-v1'
FROM sources s JOIN editions e ON e.source_id = s.id
WHERE s.title = 'Asked About Its Title';
-- And a cuisine its subjects name (isbndb_subjects.py).
INSERT INTO suggestions (kind, target, proposal, reason, model, prompt_version)
SELECT 'isbndb_tag', jsonb_build_object('source_id', s.id::text, 'tag_id', t.id::text),
  jsonb_build_object('source_id', s.id::text, 'tag_id', t.id::text,
    'subjects', jsonb_build_array('Cooking, Thai')),
  'ISBNdb''s subjects for the book name it.',
  'rules', 'isbndb-subjects-v1'
FROM sources s, tags t
WHERE s.title = 'Asked About Its Title' AND t.kind = 'cuisine' AND t.name = 'Thai';
-- And a printed edition ISBNdb lists for it that isn't here
-- (isbndb_editions.py).
INSERT INTO suggestions (kind, target, proposal, reason, model, prompt_version)
SELECT 'isbndb_edition', jsonb_build_object('source_id', s.id::text, 'isbn13', '9780000000019'),
  jsonb_build_object('source_id', s.id::text, 'isbn13', '9780000000019',
    'from_edition_id', e.id::text),
  'ISBNdb lists it as another printed edition of this book.',
  'rules', 'isbndb-editions-v1'
FROM sources s JOIN editions e ON e.source_id = s.id
WHERE s.title = 'Asked About Its Title';
INSERT INTO suggestions (kind, target, proposal, reason, model, prompt_version)
SELECT 'isbndb_title', jsonb_build_object('source_id', s.id::text),
  jsonb_build_object('source_id', s.id::text, 'edition_id', e.id::text,
    'title_now', s.title, 'subtitle_now', NULL, 'title', 'Another Almanac Entirely',
    'subtitle', NULL, 'run_on', false),
  'ISBNdb''s title isn''t plainly ours: it may be another book, or another name for it.',
  'rules', 'isbndb-titles-v1'
FROM sources s JOIN editions e ON e.source_id = s.id
WHERE s.title = 'Asked About Its Title';

-- Foods, and links suggested to them, as FoodData Central's load and
-- fdc_match.py leave them (nothing in the API adds a food): for Ingredient
-- links, and for linking an ingredient by hand on its own page. The
-- descriptions are as long as USDA writes them, which is what a phone has
-- to fit. The numbers are made up; the check follows no link.
INSERT INTO fdc_foods (fdc_id, data_type, description, category) VALUES
  (1, 'sr_legacy_food', 'Cereals, oats, regular and quick, not fortified, dry', 'Breakfast Cereals'),
  (2, 'survey_fndds_food',
   'Oatmeal, quick-cooking oats, regular or instant, made with water, no added fat, salted in cooking',
   'Cooked Cereals'),
  (3, 'foundation_food', 'Oats, quick-cooking, whole grain, rolled, old fashioned', 'Cereal Grains and Pasta')
ON CONFLICT DO NOTHING;
INSERT INTO ingredient_link_suggestions
  (ingredient_id, source, fdc_id, wikidata_id, label, alias, region, certainty)
SELECT i.id, v.source, v.fdc_id, v.wikidata_id, v.label, v.alias, v.region, v.certainty
FROM ingredients i
JOIN (VALUES
  ('Quick-Cooking Oats', 'fdc', 1, NULL, NULL, NULL, NULL, 'likely'),
  ('Quick-Cook Oats', 'fdc', 2, NULL, NULL, NULL, NULL, 'unsure'),
  ('Quick-Cooking Oats', 'wikidata', NULL, 'Q999999991', 'oat', NULL, NULL, 'unsure'),
  ('Quick-Cooking Oats', 'alias', NULL, 'Q999999991', 'oat', 'Porridge oats', 'UK', 'likely')
) AS v (name, source, fdc_id, wikidata_id, label, alias, region, certainty) ON v.name = i.name
ON CONFLICT DO NOTHING;

-- A book Open Library has put another under, as an edition of it: for
-- splitting the second off (book_split.py). Its second edition is titled
-- with the long word, which the split's labels must wrap. Its recipes are
-- added through the API (check.mjs), one of them printed in both.
WITH s AS (
  INSERT INTO sources (title) VALUES ('Two Books in One') RETURNING id
)
INSERT INTO editions (source_id, title, published_year)
SELECT id, t.title, t.year FROM s,
  (VALUES (NULL, 2012),
          ('Lopadotemachoselachogaleokranioleipsanodrimhypotrimmatosilph', 2016)) AS t (title, year);
