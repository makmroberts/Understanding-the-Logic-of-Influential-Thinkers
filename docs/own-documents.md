# Running your own documents and authors

This page covers how to get your own documents into the pipeline, what it reads from them,
and where the method still reflects the one author it was built on. Setup and the first run
are in [quickstart.md](quickstart.md). Every command and setting is in
[commands.md](commands.md), and the output files are described in [outputs.md](outputs.md).
The ids used on this page (record id, doc key, node id, legacy id) are defined in the
[glossary](commands.md#glossary-the-four-ids).

Commands are shown for Docker (`docker compose run --rm pipeline ...`), run from the
repository root. They are the same in PowerShell, cmd, bash and zsh: type each on one line and
write paths with forward slashes. The container sees only the repository folder, so **put
input folders inside the repository**. `internal/` and `workspace/` are both gitignored.
Everything a run writes goes under the workspace folder (`KOL_WORKSPACE`, `workspace/default`
unless `.env` sets another). A workspace must be a folder under `workspace/`, such as
`workspace/mine`; anything else is refused.

## Three ways in

| Route | Use it for | How |
|---|---|---|
| A URL on a supported site | Pages on a site that has a wired parser | `docker compose run --rm pipeline annotate --url <url>` downloads, extracts and maps |
| Local files | Anything you can save as `.md`, `.txt` or `.pdf` (see [PDF files](#pdf-files)) | `docker compose run --rm pipeline ingest <folder>`, then map each `local://` address it prints |
| A new parser | A site you will read many pages from | Write `scripts/parsers/<publisher>.py` and register its host (see [Adding a parser for a new site](#adding-a-parser-for-a-new-site)) |

Sites with a wired parser (`annotation/settings.yaml`, `parsers`). A host matches itself and
its subdomains:

| Host | Parser |
|---|---|
| `cfr.org` | `scripts/parsers/cfr.py` |
| `federalreserve.gov` | `scripts/parsers/fed.py` |
| `jwmason.org` | `scripts/parsers/jwmason.py` |
| `substack.com` | `scripts/parsers/substack.py` |
| `feelingthestones.com` | `scripts/parsers/substack.py` (a Substack on its own domain) |

A URL from any other host stops with `<host>: no parser for this site`. The pipeline never
falls back to another site's parser. A URL with and without its last slash is the same
article, in a command and in a batch list.

Three more parsers exist in `scripts/parsers/` but are not wired to URLs. Run each by hand
first. Once its output is in the workspace, the pipeline finds the text by the `url:` line,
so `annotate --url <that url>` works without a download.

| Parser | Reads | Input |
|---|---|---|
| `bis.py` | BIS central bankers' speeches | BIS's yearly CSV zip (`--download YEAR`, `--zip`, `--url`) |
| `citadel.py` | Citadel Securities notes | Saved web clippings (`--clip <file.md>`) |
| `pozsar.py` | Zoltan Pozsar's Credit Suisse "Global Money Notes" | A folder of those PDFs and a source index. Built for that layout only. |

For example, `docker compose run --rm pipeline python scripts/parsers/bis.py --help`.

## Local files

`scripts/parsers/local.py` reads a folder of `.md`, `.txt` and `.pdf` files (for PDFs see
[PDF files](#pdf-files)) and writes them in the shared text format. It downloads nothing
and calls no model.

### Folder

```
internal/inbox/<batch>/
    manifest.csv          optional, hand-kept
    note-one.md
    note-two.txt
    report.pdf
```

The folder name becomes the batch name, lower-cased, with `-` for any other character. Files
with other extensions are ignored. Subfolders are not read.

### manifest.csv

Columns: `file,doc_id,title,authors,date_published,publisher,series,url,license,doc_type`.
Only `file` is required. A manifest without a `file` column stops the whole run.

- The parser reads the manifest and never changes it. `--init-manifest` writes one into the
  folder that lists its files with every other cell blank, and only if there is no manifest
  yet. It reads no document, writes nothing to the workspace and does not run the metadata
  step:

  ```
  docker compose run --rm pipeline ingest internal/inbox/<batch> --init-manifest
  ```

- A blank cell stays blank, and the next source below is tried.
- `authors`: names separated by `;`, for example `Jane Doe; Ana de la Cruz`.
- `date_published`: a real calendar date written `YYYY-MM-DD`. Any other form, and a date
  that does not exist (`2025-02-30`), refuses that file.
- `doc_id`: letters, digits, `-` and `_` only, starting with a letter or a digit. Anything
  else refuses that file. This is the document's [record id](commands.md#glossary-the-four-ids).
- `series`, `license` and `doc_type` come only from the manifest. When `doc_type` is blank,
  the record gets `AnalysisNewsArticle`.
- A row whose file is not in the folder is reported as refused.

### Where each metadata field comes from

Each field comes from the first source that states it, in this order: `manifest.csv`, then
the file's front matter, then the lines of the document itself (the first heading, a `By ...`
line and a date-only line under the title), then, for a PDF, its document properties. If no
source states a field, it stays blank. No model is used for metadata at any point.

| Order | Source | Fields it can give |
|---|---|---|
| 1 | `manifest.csv` | title, authors, date_published, url, publisher (plus series, license, doc_type) |
| 2 | The file's front matter: a `---` block on the very first line | `title`; `authors` or `author`; `date_published`, `published` or `date`; `url` or `source`; `publisher` or `site` |
| 3 | The document's own first lines | title (a `# Heading` as the first block); authors (a `By ...` line under the title); date (a date-only line under the title) |
| 4 | PDF properties, `.pdf` only | title and authors. See [PDF files](#pdf-files). |

A blank field is flagged by the metadata extractor in the record's `validation.flags`:
`missing_title`, `missing_authors`, `missing_published_date`, `missing_url`. A local file
always has an address, so `missing_url` does not occur for one. A blank publisher is never
flagged; the ingest report prints `blank: publisher` and that is all.

Notes on each source:

- **Front matter.** Keys are case-insensitive. A value may be a scalar, a `[a, b]` list, or
  `- item` lines. Obsidian `[[Name]]` links are unwrapped. A date is used only if it starts
  with a real calendar date written `YYYY-MM-DD`, and a time after the date is dropped. Any
  other date is noted in the file and not used. `created` is never read as a publication date. A `url` or `source` that
  is not an `http(s)://` address is ignored. Other keys are ignored.
- **Header lines.** The parser looks at up to three blocks right after the title and stops at
  the first block that is neither a by-line nor a date line. A by-line is a whole block of at
  most 12 words. It starts with `By`, has no full stop except after an initial or at its very
  end, and every word is capitalised except name particles (`de`, `van`, `von`, `la` and
  similar). Names are split on `,`, `and` and `&`. A date line is the whole block
  `2025-01-02` or `January 2, 2025` (English month names). Lines that were used are removed
  from the paragraphs.
- **Known limit: an affiliation on the by-line becomes an author.** Names are split at every
  comma, so `By Jane Doe, Example Bank` gives two authors, `Jane Doe` and `Example Bank`. Give
  the authors in the manifest or the front matter for such a file.
- **Each header line must be its own block, separated by blank lines.** Lines with no blank
  line between them are joined into one paragraph. `By Jane Doe` followed directly by
  `March 3, 2025` on the next line is then neither a by-line nor a date, and stays in the text.
- **Known limit: a plain first line is not a title.** In a `.txt` (or `.md`) file whose first
  line is a bare title, that line is read as paragraph 1. The title stays blank, and the
  header lines under it are not read. Put `# ` in front of the title, or give the title in
  the manifest.
- **Manifest title and first heading.** If the manifest title differs from the first
  heading, the heading stays in the text as paragraph 1.

The `extraction_note` in each output file names the source of every field, for example
`metadata sources - title: first heading; authors: by-line under the title; ...`.

### How paragraphs are cut

- Blocks separated by a blank line are paragraphs. The lines of a block are joined with a
  space.
- Every heading is its own paragraph, without its `#` marks.
- Every list item is its own paragraph. A `*` or `+` marker becomes `-`, and numbered items
  stay as written.
- A block that is only an image, `![title](src)`, becomes a figure: its title, source and the
  paragraph it follows. The model sees only the title.
- Links stay as written. Every Markdown link and bare `http(s)` URL goes into the
  references list once.
- Paragraph numbers (`p1`, `p2`, ...) are the citation handles. If you change how a file is
  split after it has been mapped, its citations no longer point at the same text.

### What is refused

A refused file is skipped and the rest are written. The run exits with code 1 if any file
was refused.

| Message | Cause |
|---|---|
| `no paragraphs found` | The file is empty, or holds only a title and header lines |
| `not UTF-8 text (...)` | Another encoding, for example UTF-16. Re-save the file as UTF-8. |
| `date_published '...' is not a date written YYYY-MM-DD` | A manifest date in another form, or a date, in the manifest or on a date line under the title, that does not exist (`2025-02-30`) |
| `no doc_id: the file name has no letters or digits` | Rename the file or set `doc_id` |
| `doc_id '...': use letters, digits, '-' and '_' only` | A manifest `doc_id` with a space, a dot, a slash or another character, or one that starts with `-` or `_` |
| `same doc_id as <file>: <id>` / `same url as <file>: <url>` | Two files in the batch would get the same key, for example `a b.md` and `a-b.md` |
| `doc_id <id> is already used by <file> (<url>)` | An extracted document in the workspace already has that id under another address |
| `url <url> is already the address of <file>` | The file claims the URL of an article already read in this workspace under another id. Two documents cannot share an address. |
| `the PDF is encrypted` | A password-protected PDF. Save an unprotected copy. |
| `the PDF has no text layer (a scan?); it needs OCR first` | A scanned PDF. Run OCR on it first. |
| `not a readable PDF (...)` | The file is damaged or is not a PDF. |
| `already extracted as <file> under another date; move that file away first` | The date changed since the last ingest. Remove the old file from `<workspace>/internal/extracted/`. |
| `listed in manifest.csv but not in the folder` | A manifest row for a missing file |

The doc_id and url checks exist because the metadata extractor would otherwise record a
second document as a revision of the first. They compare with the other files of the folder
and with everything already extracted in the workspace. Ingesting a file again with the same date and
changed text overwrites its text. The record then moves to revision 2 and is flagged
`source_changed_review_passages`.

### Addresses and IDs

The four ids of the pipeline are defined once, in the
[glossary](commands.md#glossary-the-four-ids). For a local file:

- **doc_id** (the record id): the manifest's `doc_id`, or else the file name without its
  extension, lower-cased, with `-` for any other character (`Rates Outlook.md` gives
  `rates-outlook`).
- **url**: the manifest's or front matter's web address, or else
  `local://<batch>/<doc_id>`. This is a key and not a web address. You pass it to
  `annotate --url` and put it in batch lists.
- **Text file**: `<workspace>/internal/extracted/<date or undated>_<doc_id>.md`.
- **Doc key of a mapped document**: `<last word of the first author, lower-cased>_<date>_<doc_id>`.
  `Ana de la Cruz` gives `cruz_...`. If no author is known, the prefix is `author`, and if
  no date is known that part is empty (`author__<doc_id>`). It names the run folder and is
  what `--doc` takes.

### Check before writing

`--check` parses the folder and prints the same report, refusals included. It writes no text
file and no record, and the metadata step does not run:

```
docker compose run --rm pipeline ingest internal/inbox/<batch> --check
```

Without `--check` (and without `--init-manifest`), `ingest` writes the text files and then
runs the metadata extractor over everything extracted in the workspace, also when some files
were refused. Other extra arguments are passed through to `local.py`.

### Worked example

A folder `internal/inbox/research-notes/` with three files.

`rates-outlook.md`, which has front matter:

```markdown
---
title: "Rates outlook for 2025"
author:
  - Jane Doe
published: 2025-01-15T09:00:00
source: https://example.com/notes/rates-outlook
created: 2025-02-01
---
# Rates outlook for 2025

The central bank is likely to cut twice this year, because core inflation has fallen faster than the [staff projection](https://example.com/projection) expected.

## Why the market disagrees

* Futures price only one cut.
* Term premia have risen.

![Policy rate path](charts/path.png)

By the end of 2025, the policy rate should sit near neutral.
```

`credit.txt`, which has a by-line and a date line, each in its own block:

```text
# Credit conditions

By Ana de la Cruz and Tom Lee

March 3, 2025

Bank lending standards tightened again in the fourth quarter. The survey shows demand fell as well.

See https://example.org/survey for the data.
```

`draft.md`, which has nothing but a heading and one line. Its metadata comes from the
manifest.

`manifest.csv`:

```csv
file,doc_id,title,authors,date_published,publisher,series,url,license,doc_type
credit.txt,,,,,Example Research,,,,
draft.md,q1-draft,Q1 draft,Jane Doe; Ana de la Cruz,2025-04-01,Example Research,,,,
rates-outlook.md,,,,,,,,,
```

Ingest:

```
docker compose run --rm pipeline ingest internal/inbox/research-notes
```

```text
credit.txt -> 2025-03-03_credit.md  (2 paras, 21 words, 0 figs, 1 refs)
    local://research-notes/credit
draft.md -> 2025-04-01_q1-draft.md  (2 paras, 5 words, 0 figs, 0 refs)
    local://research-notes/q1-draft
rates-outlook.md -> 2025-01-15_rates-outlook.md  (5 paras, 48 words, 1 figs, 1 refs)  blank: publisher
    https://example.com/notes/rates-outlook

manifest: /app/workspace/default/internal/extracted/_manifest.csv (3 rows)

3 written, 0 refused
3 articles, 9 paragraphs, 2 citations (0 inside this batch)
3 written, 0 unchanged
0 flagged
```

How each file was read:

- `rates-outlook.md`: everything came from the front matter, and `created` was ignored. The
  `##` subheading and both list items became paragraphs 2 to 4, and the image became a
  figure. "By the end of 2025, ..." is not mistaken for a by-line. Its address is the
  front-matter `source`, not a `local://` key.
- `credit.txt`: the title came from the heading. Authors and date came from the header
  lines, which were removed from the text. The publisher came from the manifest.
- `draft.md`: the manifest title "Q1 draft" differs from the heading "Untitled draft", so the
  heading stays in the text as paragraph 1.

See what mapping would cost, without calling a model. `--pending` needs no list file. If you
keep one, put it inside the repository and give its path from the repository folder, for
example `workspace/urls.txt`: a list file is looked for in the command's current directory,
then in the repository root.

```
docker compose run --rm pipeline batch --pending --dry-run
```

```text
| item | doc | words | status | first_prompt_tokens | usd_low | usd_high |
|---|---|---|---|---|---|---|
| local://research-notes/credit | cruz_2025-03-03_credit | 21 | would call the model | 6601 | 0.126734 | 0.252148 |
| local://research-notes/q1-draft | doe_2025-04-01_q1-draft | 5 | would call the model | 6536 | 0.125498 | 0.249689 |
| https://example.com/notes/rates-outlook | doe_2025-01-15_rates-outlook | 48 | would call the model | 6665 | 0.12797 | 0.254606 |
```

Then map them with `batch --pending --budget <USD>`, or map one with
`annotate --url local://research-notes/credit`.

`--pending` queues every record in the workspace that has no model map yet. Outside a
workspace, for example when a script is run directly without `KOL_WORKSPACE`, that includes
the committed demo records. Use a workspace.

## PDF files

Put `.pdf` files in the ingest folder next to `.md` and `.txt` files. They use the same
`manifest.csv`, the same refusals and the same `local://` addresses. The reader
(`scripts/parsers/pdf.py`) is deliberately plain: it uses the text the PDF carries, with fixed
rules and no OCR or layout model.

| | |
|---|---|
| Text | Each page's text, in page order. |
| Dropped | A top or bottom line that recurs on at least half the pages (three or more), digits ignored, and a line that is only a page number. This removes running titles and "Page 3 of 12". |
| Paragraphs | A PDF stores lines, not paragraphs, so they are rebuilt. A paragraph ends at a blank line, before a bullet or numbered item, and after a line that ends a sentence and stops well short of the usual line length. A word hyphenated across a line break is joined. A paragraph runs on across a page break only when the page stops mid-sentence and the next starts in lower case. |
| Metadata | The PDF's Title and Author properties are the last source, after the manifest and the lines under the title. An Author property with several names is split at `;`, `&` and "and", not at commas, so `Smith, John` stays one name. A title that is a file name (`Microsoft Word - note.docx`, `x.pdf`) is not used. The creation date is not a publication date and is not used. |
| Refused | An encrypted PDF: `the PDF is encrypted`. A PDF with no text layer (a scan): `the PDF has no text layer (a scan?); it needs OCR first`. A damaged file: `not a readable PDF (...)`. |

Fill in the manifest for PDFs. Document properties are often wrong: on a central-bank speech
they gave the institution as the author, and another file's title property named a different
document.

What to expect, from one speech read both ways: the PDF gave 21 paragraphs where the same
speech from its web page gave 14. Eight were title-page lines, one a footnote, one the numbers
of a chart, and two pairs of body paragraphs were merged because their last lines ran the full
width. Citations still point at real text, but check paragraph boundaries before relying on
them.

Limits: two-column pages come out in the order the PDF stores them; tables become short
lines; a footnote at the foot of a page can land inside a paragraph that continues overleaf;
headings are not recognised. For a document where this matters, convert it to Markdown by hand
and ingest that.

## Adding a parser for a new site

The full rules are in [scripts/parsers/README.md](../scripts/parsers/README.md). The
interface is the shared text format that `common.render` writes, not any one parser. The
metadata extractor reads only that format, so a new site should need no change outside
`scripts/parsers/` and the one settings line.

1. **One parser per publisher**, `scripts/parsers/<publisher>.py`. The web parsers use the
   standard library and regular expressions only (no `bs4` or `lxml`); keep it that way. Before you write code, look at several pages from
   different years, and keep a few pages back to test on afterwards.
2. **Return the doc dict** documented at the top of `scripts/parsers/common.py` (`url`,
   `slug`, `title`, `authors`, `publisher`, `date_published`, `paragraphs`, `figures`,
   `references`, `word_count`, ...). Then either use `common.process` (fetch with a cache,
   render, write, merge `_manifest.csv`), or call `common.render` yourself and set
   `page_sha256` and `retrieved_at`. Call `common.warn_empty` so that an empty extraction
   says so.
3. **Never guess metadata.** A field the page does not state stays empty and gets flagged.
   No model is allowed in this path, and no author or series is hardcoded.
4. **Accept `--url <url>`.** The pipeline runs `python <parser> --url <url>` from the
   repository root. It then looks for an extracted file whose `url:` line is exactly that
   string, so do not rewrite the URL. Also accept `--out` (a scratch folder) and `--check`
   (report, write nothing), as most of the other parsers do.
5. **Register the host** in `annotation/settings.yaml` under `parsers`, for example
   `example.org: scripts/parsers/example.py`. The entry covers subdomains. A publication on
   a custom domain needs its own line, even when an existing parser reads it.
6. **Check it.** Send output to a scratch folder with `--out`. Compare the paragraph count
   and every link against the raw page. Read the first, last and some middle paragraphs by
   hand. Run `python scripts/extractors/metadata.py --input <scratch> --out <scratch2>` and
   explain every flag, then run it again and confirm nothing changes.

## Entities in your documents

The `ner` image finds people, organizations and places in every record in the workspace,
gives each a stable ID, and adds them to the record. The commands are in
[quickstart.md](quickstart.md#entities-people-organizations-places).

- It runs only in the `ner` image, after the model has been downloaded once:
  `docker compose run --rm ner ner-model`, then `docker compose run --rm ner entities`. Run in
  the `pipeline` image it stops with `the entity step needs its own libraries`; with no model
  it says to run `kol ner-model`; with no records it says to read articles first.
- Run it after `ingest` and before mapping. The place check below needs the entity step to
  have read the article at mapping time. If you mapped first, run `entities`, then run the
  same batch again. The rerun replays the saved answers at no cost and makes the check. The
  batch report's `entities_checked` column shows which articles were checked.
- **The place check.** Each `country` and `bloc` term in the subject vocabulary lists the
  entity IDs that name the same place (`entity:` in `facets.yaml`, for example
  `place:US`). Every country or bloc tag in the annotation carries these as `entity_ids`.
  When the entity step has read the article, the tag also gets `entity_in_article:
  true/false`. This holds also when the step found no entity in it: every such tag is then
  false. If the value is false, the box gets a review reason:
  `entities: tagged country/<term>, but no entity for it (...) was found in the article`.
  The tag itself is never changed. Groupings the author made up (`asia-surplus`, `latam`,
  `em-commodity`, `em-weak-balance-sheet`, `global`) have no entity, so they are not checked.
- The check joins what the vocabulary can say to what the text names. It does not widen the
  vocabulary (see the next section).
- Footnotes are not read by the entity model.
- **A new workspace starts with an empty entity registry.** None of its entities are linked
  to Wikidata. `entities` does not create those links. `scripts/extractors/identifiers.py`
  does: it sends entity names (never article text) to the Wikidata API. Run it yourself if
  you want them, after `entities`, followed by `entities.py` and `metadata.py`. The three
  commands are in [commands.md](commands.md#extractors-and-entities).

## The ontology is the fixed part

What the pipeline holds constant is the ontology: the roles a box can play, their levels, and
the relations between boxes. It is one file, `annotation/config/ontology.yaml`, named by
`paths.ontology` in `annotation/settings.yaml`. The prompts, the answer schema and the checks
are built from it at run time, so editing it or pointing the setting at another file changes
the vocabulary without touching code. The roles and relations are listed in
[outputs.md](outputs.md).

Three things do not yet follow a changed ontology on their own:

- The Neo4j loader takes each role's family from `scripts/schema_map.yaml`. A role missing
  there loads with a warning and no family.
- The article summary line reads the roles `question` and `main_claim`, and the passage
  relation treats `hidden_assumption` specially (`annotation/src/annotate/record.py`). An
  ontology without them leaves the summary empty.
- The prompt also quotes statistics of the demo author's hand-drawn maps; see the first limit
  below. Those maps are an earlier reading of the demo articles, not a reference answer.

## Limits

Each of these limits was checked against the code. Changing a prompt, an example or the
vocabulary changes the request, so saved answers no longer replay, and each article costs a
new model call.

| Limit | What to expect | What to change |
|---|---|---|
| **The prompts are shaped by one author.** The boxes prompt states the roles that nearly all "hand-drawn maps of this author's articles" have, whoever the author is. Its worked examples, and the links prompt's example, are his hand-drawn maps. | A short note gets one re-ask for "missing" roles. To see the roles it expects, run `docker compose run --rm pipeline python -m annotate profile`. | `annotation/settings.yaml`: `hand_map_shape` (whether the expected roles, and optionally the box count, are quoted and re-asked for), `example_articles`, `completeness.expect_share`, and `retries.reask` (0 turns the re-ask off). To try another `hand_map_shape` on one article without changing the setting, use `ANNOTATE_HAND_MAP_SHAPE` with `--tag` ([commands.md](commands.md#run)). The prompt text is in `annotation/src/annotate/boxes.py` `system_prompt`, and the profile in `annotation/src/annotate/config.py` `profile()`. Examples must be hand-drawn maps in `annotation/kb/data/nodes.csv`, so new examples mean drawing maps of your own author. |
| **The subject vocabulary is closed** and covers international macroeconomics as that author writes about it. Only listed terms can be assigned. | Places outside the list land on the nearest term. A speech about France was tagged `country/euro-area` on nearly every where-tag, and a Singapore speech `bloc/southeast-asia`. Countries such as France and India have no term. Topics outside macro get the nearest variable or instrument, or none. | The facets step reads `annotation/kb/scripts/facets.yaml`, a copy of `scripts/facets.yaml` (identical today). Edit both. A term needs `def` (what the labeller reads), `aka`, and for a place an `entity:` list. Under the project's rule, a term is admitted only when a question in `scripts/competency_questions.yaml` needs it to tell two answers apart, so add or extend that question too. |
| **No chunking.** The whole document goes into the boxes prompt and again into the links prompt, in one piece. | It works for documents up to a few thousand words. Longer documents are untested, and the boxes answer is capped at `params.boxes.max_tokens` (16000). | Nothing is built in for this. Split a long document into several files yourself, each with its own doc_id. |
| **Language and layout.** Tested on English only. Every text file is written with `language: en`. The by-line and date rules know English month names only. | Tables and code blocks come through as ordinary paragraphs. A paragraph that starts with `*` (not a `* ` list item) is read downstream as a footnote. For figures, the model sees titles only, never the image. | Convert tables you care about to sentences before ingesting. |
| **Nothing is human-reviewed.** Every box, link and passage in an annotation has review status `pending`. | `review.md` lists what the checks flagged. Everything else is unchecked model output with citations. | Review is a person's job. See [outputs.md](outputs.md) for where the status lives. |
| **Empty entity registry** in a new workspace | No Wikidata links on people or organizations. Places still get their ISO codes from `scripts/entity_places.yaml`. | Run `scripts/extractors/identifiers.py` after `entities`, then `entities.py` and `metadata.py` ([commands.md](commands.md#extractors-and-entities)). Corrections go in `scripts/entity_overrides.yaml`. |
| **Unpriced calls are invisible to `--budget`** | When a model is not listed in `settings.yaml` `prices` and the service reports no cost (the Claude API does not), those calls count as $0 toward `--budget`. The report says how many calls were unpriced. | Add the model to `prices`. |

## Cost and time

**To get a figure for your own documents, run the batch with `--dry-run`.** It fetches the
text, builds each first prompt and calls no model. It reports which articles would replay
from saved answers and a cost range for the rest, per article and in all. The range comes
from earlier runs (`settings.yaml` `estimate`) and is not a quote.

- Each article takes three or four model calls (boxes, links, facets, and sometimes a
  re-ask).
- The committed runs of the demo author's articles, which are blog-length posts, cost $0.17
  to $0.42 each and took one to two and a half minutes of model time.
- A replay from saved answers costs nothing and takes a few seconds.
- The Claude API reports tokens but no cost. On that path, cost is tokens times
  `settings.yaml` `prices` ($4 in, $20 out per million tokens for Opus 5.5).

Controls (details in [commands.md](commands.md#batch)):

- `--budget USD` starts no new article once the batch has spent that amount on new model
  calls. The calls of articles that then failed count too. The article that crosses the line
  still finishes, so the total can exceed the budget by one article.
- `--limit N` stops after N items, replays included.
- A rate limit, used-up credit, a missing key or a network failure stops the batch. Run the
  same command again later: it resumes from the saved answers. A request the service refuses
  for one article alone (HTTP 400, 413 or 422, for example a document that is too long) fails
  that article and the batch goes on.
