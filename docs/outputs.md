# Outputs: what the pipeline writes and how to check it

This page describes every file a run produces, what each field means, how a claim is tied
back to the source text, what the review flags mean, and how to query the Neo4j graph.
To run the pipeline, see [quickstart.md](quickstart.md). For commands and settings, see
[commands.md](commands.md). For your own files and their limits, see
[own-documents.md](own-documents.md).

Nothing in these outputs has been checked by a person unless a field says so. Every claim,
link and passage citation starts with `review.status: pending`.

## Contents

1. [Where things are written](#1-where-things-are-written)
2. [Extracted text](#2-extracted-text)
3. [The source record](#3-the-source-record-dataarticlesidjson)
4. [Entities](#4-entities)
5. [The annotation run folder](#5-the-annotation-run-folder)
6. [annotation.json](#6-annotationjson)
7. [Checking a claim against the text by hand](#7-checking-a-claim-against-the-text-by-hand)
8. [The ontology: roles, levels, relations](#8-the-ontology-roles-levels-relations)
9. [Subject tags (facets)](#9-subject-tags-facets)
10. [Review flags](#10-review-flags)
11. [The Neo4j graph](#11-the-neo4j-graph)
12. [The Obsidian vault](#12-the-obsidian-vault)

---

## 1. Where things are written

When `KOL_WORKSPACE` is set, these paths sit under that folder, laid out the same way as the
repository; the last two rows are the exceptions. Without it, they are written in the
repository itself.

| Path | Written by | Holds |
|---|---|---|
| `internal/extracted/<date>_<slug>.md` | a parser in `scripts/parsers/` | The article text in the shared text format. One file per article. A file without a date is named `undated_<slug>.md`. |
| `internal/extracted/_manifest.csv` | the parser | One row per extracted file: `file, doc_id, owner, year, date_published, title, word_count, n_paragraphs, n_figures, n_references, url, page_sha256`. |
| `data/articles/<id>.json` | `scripts/extractors/metadata.py` | The **source record**: metadata, paragraph hashes, references, entities, validation flags. It holds no article text. |
| `data/entities/mentions/<id>.json` | the NER step (`scripts/ner_metadata/propose_entities.py`) | Raw name mentions found by the NER model. |
| `data/entities/articles/<id>.json` | `scripts/extractors/entities.py` | The resolved entities for each article, with ids, locations and flags. |
| `data/entities/registry.json` | `scripts/extractors/entities.py` | Every entity seen so far, with its stable id, written forms and identifier. |
| `data/entities/identifiers.json`, `review_identifiers.md` | `scripts/extractors/identifiers.py` | Wikidata links for people and organizations, and the candidates left for a person to pick. |
| `annotation/articles/<doc>/<model>/` | the annotation pipeline (`python -m annotate`) | One **run folder** per article and model. See [section 5](#5-the-annotation-run-folder). |
| `annotation/cache/<hash>.json` | the annotation pipeline | Saved model answers, keyed by a hash of the request. A repeated request is answered from the cache at no cost. Inside a workspace, the committed `annotation/cache/` is read and new answers go to the workspace's own `annotation/cache/`. |
| `batches/<UTC stamp>.{md,json}` (in a workspace) or `internal/batches/` (without one) | `python -m annotate batch` | One report per batch run. `<stamp>_estimate.{md,json}` is a dry-run cost estimate. |
| `obsidian/` (in a workspace) or `internal/obsidian/` (without one) | `scripts/exporters/obsidian_vault.py` (`kol obsidian`) | The records and maps as an Obsidian vault. See [section 12](#12-the-obsidian-vault). |
| `annotation/runs/checkpoints.sqlite` | the annotation pipeline | Resume state, so a stopped run continues where it stopped. Always in the repository, even with a workspace; in Docker it is a named volume. |
| `annotation/kb/data/*.csv`, `annotation/kb/data/graph.json`, `annotation/kb/obsidian/` | the annotation pipeline | Rewritten by an official run made outside a workspace for an article with no hand-drawn map. This never happens in Docker, where a workspace is always set. |

The run folder name `<model>` is the last part of the configured model id (for example
`claude-opus-5.5`). Runs with another model, a repeat, a tag or `--oracle` are experiments and
are written to `internal/annotation_experiments/openrouter/`, not to `annotation/articles/`.
Their folder names add `_<tag>`, `_oracle` and `_r<N>` to the model name, in that order. Only
the official run goes into the graph.

The article key `<doc>` and the record id `<id>` are different:

- **Record id**: the source's own slug, such as `chinas-imaginary-trade-data`. Neo4j uses it
  to key articles, paragraphs and claims.
- **Doc key**: the knowledge-base key, such as `setser_aug_14_24`. An article that is not listed in
  `annotation/kb/scripts/source_urls.yaml` gets `<author surname>_<date>_<record id>`, for example
  `fishman_2026-05-19_did-li-keqiang-really-say-600-million`. With no author and no date it
  becomes `author__<record id>`.

The annotation's `article.metadata_extension.source_record` connects the doc key to the
record id.

### Batch reports

`batches/<stamp>.json` is a list with one row per item. `batches/<stamp>.md` shows the same
rows as a table.

| Field | Meaning |
|---|---|
| `item`, `doc` | What was asked for (URL or doc key) and the doc key it resolved to. |
| `status` | `done`, `failed: <reason>`, `stopped: <reason>` (the model service failed, so the rest of the batch was not run) or `not run: <reason>` (`--limit`, `--budget`, or `the model service failed on an earlier article`). |
| `seconds` | Wall time for the item. Every row that was attempted has it. |
| `boxes`, `links` | The number of claims and links in `annotation.json`. |
| `calls`, `calls_saved` | Model calls in the run, and how many of them were answered from the cache. |
| `tokens_in`, `tokens_out`, `usd`, `unpriced_calls` | Usage and cost of the new (uncached) calls only. A model with no price in `settings.yaml` is counted under `unpriced_calls`. |
| `review` | Whether the run folder has a `review.md`. |
| `entities_checked` | Whether the record had resolved entities when the article was annotated. If `no`, the where-tags were not checked against the places found in the text. |
| `folder` | The run folder, as seen by the process that ran the batch. Inside Docker this is a container path such as `/app/...`. |

The `.md` table leaves out `folder` and `unpriced_calls`; the `.json` has them.

An estimate row has `words`, `saved` (whether the first answer is already cached),
`first_prompt_tokens`, `usd_low`, `usd_high` and a status of `would call the model` or
`would replay (saved answer)`. The cost is a range taken from earlier runs. It is not a quote.

---

## 2. Extracted text

`internal/extracted/*.md` is the only place where article text is kept. Every later step
reads it, and nothing writes it except the parser. It is a fixed format, written by
`scripts/parsers/common.py` `render()`:

```text
---
# Stage 1a - deterministic metadata (parsed, do not hand-edit)
doc_id: chinas-imaginary-trade-data
title: "China’s Imaginary Trade Data"
authors: ["Brad W. Setser"]
publisher: "Council on Foreign Relations"
...
n_paragraphs: 40
n_references: 3
url: https://www.cfr.org/articles/chinas-imaginary-trade-data
retrieved_at: 2026-12-05T05:01:23Z
page_sha256: 75e20a19…
...
# Stage 1b - inferred metadata (fill in during annotation)
genre: TODO ...
---

# China’s Imaginary Trade Data

*Brad W. Setser - 2024-08-14 - [source](https://www.cfr.org/articles/chinas-imaginary-trade-data)*

## Body

<!-- p1 -->
The most important part of the [IMF’s latest assessment of China](https://www.imf.org/…) …

<!-- p2 -->
It at least explains why …

## Figures (charts cited as evidence)

1. **Customs v BoP Goods Surplus**
   https://static.cfr.org/…/Customs%20v%20BoP%20Goods%20Surplus.png
   after_paragraph: p2

## References (inline citations, in order)

1. [IMF’s latest assessment of China](https://www.imf.org/…)
```

- `<!-- pN -->` marks the start of paragraph `pN`. These ids are used everywhere downstream:
  in the record, in the annotation, in the entity locations and in Neo4j.
- The Stage 1b block contains `TODO` placeholders. Nothing reads it.

**Plain paragraph text.** Every character offset in the outputs points into a paragraph's
*plain text*: the Markdown under its anchor, with lines joined by single spaces and each
link `[label](url)` replaced by its `label`. The function that produces it is
`links_and_plain()` in `scripts/extractors/metadata.py`. A paragraph's hash is
`sha256` of that plain text after NFC normalisation and whitespace collapsing.

---

## 3. The source record (`data/articles/<id>.json`)

The record is deterministic. No model is involved in writing it. Each field is read either
from the front matter or from a fixed heading rule (an H1 title and a byline). A field that
neither source provides is set to `null` and flagged. Nothing is guessed. The record holds
hashes and offsets only, never paragraph text.

Top level: `schema_version` (`source-record-0.1`), `article`, `paragraphs`, `revisions`,
`extensions`, `validation`.

### `article`

| Field | Meaning |
|---|---|
| `id` | The record id: the front matter `doc_id`, or the file name without its date prefix. |
| `title`, `authors`, `published_date`, `url`, `publisher`, `series` | Article metadata. A missing value is `null` (`[]` for authors). |
| `source_text.path` | The extracted text file, relative to the repository root. |
| `source_text.paragraph_count` | The number of paragraphs. |
| `source_text.content_hash` | `sha256` of all normalised paragraph texts joined with newlines. The annotation step refuses to run if the text no longer matches this hash. |
| `source_text.revision` | Starts at 1. It goes up by one each time the text or its links change on a re-extraction. |
| `references[]` | One entry per link in the body. See below. |
| `metadata_extension.field_sources` | Where each core field came from: `frontmatter`, `heading_rule`, or `none` (not found). `+joint_post_rule` means extra authors were added from a "joint post by ..." opening line. |
| `metadata_extension.references_status` | `preserved` when the source file declares its reference count. `unknown` otherwise, which does not mean the article cites nothing. |
| `metadata_extension.links_hash` | A hash of every `(paragraph, label, href)` triple, used to detect revisions. |
| `metadata_extension.*` (other keys) | Copied from the front matter when present: `subtitle`, `published_at`, `programs`, `source_tags`, `license`, `section`, `doc_type`, `language`, `word_count`, `date_modified`, `retrieved_at`, `page_sha256`. `figures` is the parsed Figures list (`title`, `src`, and `after_paragraph`, which is a paragraph id, `start`, or `null`). |

A reference:

```json
{"id": "r001", "paragraph_id": "p1", "char_start": 31, "char_end": 63,
 "label": "IMF’s latest assessment of China", "href": "https://www.imf.org/…",
 "kind": "hyperlink", "placement": "body",
 "source_key": "https://imf.org/en/publications/cr/…", "host": "imf.org",
 "target_article_id": null}
```

- `char_start` and `char_end` locate the link label in the paragraph's plain text.
- `kind` is `hyperlink` or `bare_url`. For a `bare_url` the label is empty and the offsets
  locate the URL itself.
- `placement` is `footnote` when the paragraph is a footnote or reference-list entry, and
  `body` otherwise.
- `source_key` is the normalised URL: lower-cased, `http` turned into `https`, and `www.`,
  query, fragment and trailing slash removed. All citations of the same work share it.
- `target_article_id` is set when the link points at another article in the same corpus.

### `paragraphs[]`

Each entry has `{"id": "p1", "sha256": "sha256:8243…", "n_chars": 150}`. `n_chars` is the
length of the plain text. Each annotation citation stores this hash, so you can tell
whether a cited paragraph has changed since the annotation was made.

### `revisions[]`

There is one entry per text revision: `revision`, `content_hash`, `links_hash`,
`paragraph_count`, `retrieved_at`, and `changed_paragraphs`. `changed_paragraphs` lists the
paragraph ids whose hash changed from the previous revision.

### `extensions`

- `entities[]`: the people, organizations and places tied to the article. Authors and the
  publisher come from the metadata (role `author` or `publisher`, `entity_id: null`). The
  rest come from the entity step (role `mentioned`, `source: "model"`). See
  [section 4](#4-entities).
- `cited_sources[]`: one row per distinct `source_key`, with `host` and the `reference_ids`
  that cite it.

### `validation.flags`

| Flag | Meaning |
|---|---|
| `missing_title`, `missing_authors`, `missing_published_date`, `missing_url` | The field could not be read from the text. It is `null`, and `field_sources` says `none`. |
| `no_paragraphs` | The text has no body paragraphs. |
| `paragraph_count_mismatch` | The front matter `n_paragraphs` disagrees with the paragraphs found. |
| `reference_count_mismatch` | The front matter `n_references` disagrees with the distinct links found. |
| `entities_stale` | Some entity locations point at paragraphs whose text has changed. Those locations were dropped. Re-run the entity step. |
| `source_changed_review_passages` | The text changed between revisions. Citations into the changed paragraphs need a person's look. The flag stays on later runs until someone clears it. |

---

## 4. Entities

Entities are found by a fine-tuned NER model (the `model` field names the run, for example
`run_c_plus_source_posts_econberta_s2`). Matching mentions to ids is deterministic
(`scripts/extractors/entities.py`). Corrections a person writes in
`scripts/entity_overrides.yaml` always win over the model.

### Types and ids

| Type | Id form | Example |
|---|---|---|
| `place` | `place:<ISO 3166-1 alpha-2>` for a country in `scripts/entity_places.yaml` | `place:CN`, `place:FR` |
| `place` | `place:<CODE>` for a named grouping in that table | `place:EU`, `place:EUROAREA`, `place:ASEAN`, `place:GCC` |
| `place` | `place:<slug>` for a place the model found that is not in the table | `place:europe` |
| `organization` | `org:<slug of the full name>` | `org:banque-de-france` |
| `person` | `person:<slug of the full name>` | `person:enrico-letta` |

An id never changes once created. When two entities are merged, the old id is kept as an
alias in `registry.json` `aliases`.

### Per-article entity (in the record's `extensions.entities`)

```json
{"entity_id": "person:enrico-letta", "type": "person", "name": "Enrico Letta",
 "role": "mentioned", "source": "model", "model": "run_c_plus_source_posts_econberta_s2",
 "forms": ["Enrico Letta", "Letta"],
 "locations": [{"paragraph_id": "p25", "start": 141, "end": 153}],
 "score": 0.9796, "flags": []}
```

- `role`: `author` or `publisher` (from the metadata), or `mentioned` (found in the prose).
- `forms`: ways the article writes the name. One entity id can currently appear as several
  entries in one article's list, each with some of the forms (`place:US` appears three times
  in `data/articles/trumps-tax-success-expense-his-trade-agenda.json`, as `U.S.`, `United
  States` and `US`). In Neo4j the place is still one node, with one `MENTIONED_IN` edge to the
  article.
- `locations`: character offsets of each mention in the paragraph's plain text (`start`,
  `end`). The file `data/entities/articles/<id>.json` has the same entities plus `mentions`
  (a count) and the paragraph hashes they were found against.
- `score`: the highest model confidence over the entity's mentions.
- `flags`:

| Flag | Meaning |
|---|---|
| `surname_only` | The article names this person by surname alone. It was joined to a full name only if exactly one candidate existed. |
| `low_confidence` | The best mention scored below 0.6. |
| `ambiguous` | The name matches two existing entities. The id is left `null` rather than guessed. |

Flags never drop an entity. Only an override does.

### Registry and identifiers

`data/entities/registry.json` maps each id to `type`, `name`, `forms`, `identifier`, `origin`
and `articles` (the number of articles naming it). `origin` is one of:

- `places_table`: seeded from `entity_places.yaml`.
- `model`: first seen in the NER output.
- `override`: set by a person.

`identifier` is filled in three ways:

- A country carries `{"scheme": "ISO 3166-1 alpha-2", "value": "CN"}`.
- A person or organization linked by `identifiers.py` carries
  `{"scheme": "Wikidata", "value": "Q…", "source": "wikidata", "also": [...]}`. `also` lists
  any LEI or ISNI that Wikidata gives.
- A link a person set in `entity_overrides.yaml` has no `source`.

A Wikidata link is made when exactly one candidate passes the matching rules (rule `unique`),
or when the top candidate has at least 20 sitelinks and at least three times as many as the
next (rule `dominant`). The rules are documented at the top of
`scripts/extractors/identifiers.py`. Otherwise the identifier stays
`null`, and any candidates are listed in `data/entities/review_identifiers.md`.

Identifiers live only in the registry. They are not copied into the record or into Neo4j.

---

## 5. The annotation run folder

`annotation/articles/<doc>/<model>/` contains:

| File | Holds |
|---|---|
| `annotation.json` | The canonical output: claims, links, citations, tags, review status. See [section 6](#6-annotationjson). |
| `boxes.json` | Step 2 output. `result` holds the claims as the model step left them: `id` (short ids `Q`, `P1`, `E2`, `K`, ...), `claim`, `role`, `level`, `explicit`, `reason`, `kind`, `claim_type`, `excerpt`, `excerpt_para`, `excerpt_spans`, cited `paragraphs` (as numbers). It also has `review`, `gaps_left`, `dropped`, `fix_rounds`, `reasks`. |
| `links.json` | Step 3 output. Each link in `result` is `{from, relation, to, sign}` over the short ids. Same bookkeeping keys as `boxes.json`. |
| `facets.json` | Step 4 output. `result` holds one row per tag: `{doc, node_id, facet, value, role, source, model}`. |
| `calls.jsonl` | One line per model call, cached or not: `time`, `step`, `model`, `params`, `key` (the cache key), `prompt_sha`, `schema_sha`, `request_id`, `served_model`, `finish`, `tokens_in`, `tokens_out`, `cost_usd`, `seconds`, `cached`, `repeat`, and the raw `response`. Newer calls also carry `provider`, and a failed call carries `error`. A cached line repeats the original call's tokens, cost and seconds, so sum `cost_usd` over lines with `cached: false` only. |
| `review.md` | Written only when a step raised something for a person to look at. Grouped by step. See [section 10](#10-review-flags). |
| `evaluation.md` | Written only for the demo articles that also have a hand-drawn map. It reports how far the model's claims, links and tags agree with that map, with 95% Wilson intervals, and lists matched and unmatched claims. The hand-drawn maps are one earlier reading, not a reference answer: read the figures as agreement between two readings, not as accuracy. |

Every step writes its file before the next step starts, so a stopped run can be inspected
part-way through.

---

## 6. `annotation.json`

Top level: `schema_version` (`0.1-draft`), `article`, `annotation`, `summary`, `nodes`,
`edges`, `validation`, `extensions` (currently empty).

### `article`

This is a copy of the source record's `article` block with two changes:

- `id` is the doc key, not the record id.
- `metadata_extension.source_record` holds the record id.

`source_text.content_hash` pins the text that was annotated.

### `annotation`

```json
{"annotated_at": "2026-12-05T05:10:13+00:00",
 "ontology": {"id": "setser_argument", "version": 3},
 "facets_version": 1, "pipeline_version": "",
 "status": "needs_review",
 "runs": [{"run_id": "claude-opus-5.5_boxes", "stage": "boxes", "method": "llm",
           "model": "anthropic/claude-opus-5.5",
           "parameters": {"max_tokens": 16000, "reasoning_effort": "medium"},
           "timestamp": "…", "calls": 2, "cost_usd": 0.25224}, …]}
```

- `status` is `needs_review` if any step raised a review item, and `draft` otherwise.
- `pipeline_version` is the short git commit, with `+uncommitted` appended when there are
  local changes under `annotation/src` or `annotation/config` (changes elsewhere do not show).
  It is empty for runs made in the container, which has no git.
- There is one entry in `runs` per model step (`boxes`, `links`, `facets`). Each node, edge
  and tag carries the matching `run_id`.

### `summary`

- `central_question`: the text of the `question` claim.
- `main_thesis`: the text of the first `main_claim`.
- `argument_summary`: always `null` for now.

### A node (one claim)

Abridged: the claim has three passages, and two are shown.

```json
{
 "id": "n002", "legacy_id": "P1", "role": "stated_assumption", "level": "L1",
 "content": {
  "text": "The balance of payments exists to track foreign exchange flows, so …",
  "label": null, "explicit": true,
  "reason": "External accounts should record only transactions that affect a country's foreign exchange position."
 },
 "source": {"passages": [
  {"paragraph_id": "p26", "paragraph_sha256": "sha256:a801…", "relation": "abstracts",
   "link_method": "llm_citation", "anchor_grade": "cited", "review_status": "pending",
   "source_excerpt": null, "source_spans": null},
  {"paragraph_id": "p27", "paragraph_sha256": "sha256:1bfa…", "relation": "states",
   "link_method": "llm_citation", "anchor_grade": "excerpt", "review_status": "pending",
   "source_excerpt": "Production in China for sale in China has no impact on the flow of foreign exchange and thus the “true” balance of payments.",
   "source_spans": [{"char_start": 0, "char_end": 124}]}
 ]},
 "facets": {
  "variable": [{"term": "current-account", "assignment_source": "llm", "run_id": "claude-opus-5.5_facets"}],
  "country": [], "bloc": [], "instrument": [],
  "data_basis": [{"term": "balance-of-payments", "assignment_source": "llm", "run_id": "claude-opus-5.5_facets"}]
 },
 "attributes": {},
 "provenance": {"method": "llm", "run_id": "claude-opus-5.5_boxes"},
 "review": {"status": "pending", "reasons": [
  "facets: `setser_aug_14_24#P1` where_subject empty - every claim needs a country or a bloc (assignment.requires_one_of) - needs review"]}
}
```

| Field | Meaning |
|---|---|
| `id` | `n001`, `n002`, ... in the order the model returned the claims. Unique within the article. A citable claim reference is `<doc>#<id>` together with the record's `revision`. |
| `legacy_id` | The slot id used in the hand-drawn maps and in `review.md`: a fixed id per role (`Q`, `K`, `X`, `QF`, ...), or a group letter with a counter (`P1`, `E2`, `M1`, `C1`, `R1`). The ids are listed in `annotation/config/ontology.yaml`. |
| `role`, `level` | The claim's role and level. See [section 8](#8-the-ontology-roles-levels-relations). |
| `content.text` | The claim, written by the model in its own words. **This is the model's paraphrase, not the author's text.** The author's words are in `source_excerpt`. |
| `content.label` | Always `null` for now. |
| `content.explicit` | `true` if the article states the claim, `false` if it was inferred (for example an unstated assumption or an implied question). |
| `content.reason` | The general rule the author relies on at this step, phrased so it would apply to another country or period. This is the model's reading of the argument, not a quotation. |
| `attributes` | Present only for some roles: `kind` (`economic` or `distortion`) on `mechanism`, and `claim_type` (`single`, `enumerated`, `typology`, `unresolved`) on `main_claim`. |
| `provenance` | `method: llm` and the run that produced the claim. |
| `review` | `status` is always `pending` when written. `reasons` lists every review item that names this claim. See [section 10](#10-review-flags). |

**Passages** (`source.passages[]`): one entry for each paragraph the claim draws on.

| Field | Meaning |
|---|---|
| `paragraph_id` | The cited paragraph, for example `p27`. |
| `paragraph_sha256` | The paragraph's hash at annotation time. If it differs from the record's current hash, the text has changed since the annotation. |
| `relation` | `states`: the paragraph contains the excerpt. `abstracts`: the claim summarises the paragraph without quoting it. `presupposes`: every passage of a `hidden_assumption`, including one that carries an excerpt, so for that role `states` never appears. |
| `link_method` | `llm_citation`: the model cited the paragraph. |
| `anchor_grade` | `excerpt`: the paragraph that holds the verbatim excerpt (at most one per claim). `cited`: any other paragraph the model cited. Only an `excerpt` passage is a checkable quotation. A `cited` passage tells you where to look. |
| `review_status` | `pending`. |
| `source_excerpt` | On the `excerpt` passage only: the author's words, as the model copied them. Its presence in the paragraph was checked word for word before the run was saved. |
| `source_spans` | On the `excerpt` passage only: `[{char_start, char_end}]` into the paragraph's plain text. An excerpt with an ellipsis gives one span per part, in order. `null` if the excerpt could not be placed (a `spans` review item says so). |

A claim with no excerpt has only `cited` passages.

**Facets** on a node: one list per family. The five families are always present, and a list
may be empty. Each entry has the following fields:

| Field | Meaning |
|---|---|
| `term` | A term from the closed vocabulary. See [section 9](#9-subject-tags-facets). |
| `assignment_source` | `llm` (the model tagged it), `inherited` (filled in by a repair rule; see section 9) or `hand`. |
| `run_id` | The facets run. |
| `geo_role` | `country` and `bloc` only. `subject` is the economy the claim is about. `counterpart` is the other side in a bilateral or comparative claim. |
| `entity_ids` | `country` and `bloc` only, and only when `facets.yaml` gives the term an `entity:` key. These are the place ids that name the same place. |
| `entity_in_article` | Set only when the record had resolved entities at annotation time. `true` if one of `entity_ids` is among the places found in the article, `false` if none is. A `false` value adds an `entities:` review reason. The tag itself is never changed. |

The committed demo annotations under `annotation/articles/` predate `entity_ids` and
`entity_in_article` and do not have them; runs made now do. The graph's `NAMES` edges do not
use these fields: they come from `facets.yaml` at load time.

### An edge (one link)

```json
{"id": "e001", "from": "n001", "to": "n002", "relation": "frames", "sign": 0,
 "provenance": {"method": "llm", "run_id": "claude-opus-5.5_links"},
 "review": {"status": "pending", "reasons": []}}
```

An edge reads `<from> <relation> <to>`. For example, `n007 qualified_by n020` means n020 is
the caveat that limits n007. `review.reasons` holds the `links` review items that name both
ends, stored without the `links: ` prefix that a node's reasons carry.

**Signs are argumentative, not causal.**

- `+1`: `from` backs `to`.
- `-1`: the link pushes back on, limits or revises a claim.
- `0`: the link neither backs nor attacks. Either a question frames what follows, or a
  point is explicitly deferred.

A sign never means "increases" or "decreases". `defers` is `0` on purpose: setting a question
aside is not a concession.

### `validation`

- `status`: `needs_review` or `passed`.
- `checks`: run statistics, for example
  `"boxes: 22, fix rounds 1, re-asks 0, gaps left none"`, plus the passage-linker agreement
  counts (`anchored`, `anchored_cited`, `candidate`, `candidate_cited`).
- `review_items`: every review item from every step, prefixed with the step name. This is
  the same list as `review.md`.

---

## 7. Checking a claim against the text by hand

A citation reads `<record id>#<paragraph>[start:end]`, for example
`chinas-imaginary-trade-data#p27[0:124]`. To check it:

1. Open the record's `article.source_text.path` (the extracted `.md` file) and find the
   `<!-- p27 -->` anchor.
2. Take that paragraph's plain text: join its lines with spaces and replace each
   `[label](url)` with `label`.
3. Characters `char_start` up to (but not including) `char_end` should read as
   `source_excerpt`. Curly versus straight quotes and dashes, and runs of whitespace, are
   treated as equal.
4. Compare `paragraph_sha256` with the record's `paragraphs[].sha256` for that id. If they
   differ, the paragraph has changed since the annotation, and the span may no longer
   point at the same words.

The same steps as a script, using the extractor's own functions so the offsets and hashes
are exactly the record's. Run it from the repository root:

```python
import json, sys
from pathlib import Path
sys.path.insert(0, "scripts")
from extractors.metadata import split_frontmatter, body_lines, links_and_plain, normalized, sha256

ann = json.load(open(sys.argv[1], encoding="utf-8"))          # path to an annotation.json
src = Path(ann["article"]["source_text"]["path"])
plain = {pid: links_and_plain(md)[0]
         for pid, md in body_lines(split_frontmatter(src.read_text(encoding="utf-8"))[1])[0]}

for n in ann["nodes"]:
    for p in n["source"]["passages"]:
        text = plain[p["paragraph_id"]]
        same = sha256(normalized(text)) == p["paragraph_sha256"]
        for s in p["source_spans"] or []:
            print(n["legacy_id"], p["paragraph_id"], "hash ok" if same else "TEXT CHANGED",
                  repr(text[s["char_start"]:s["char_end"]]))
```

Output, with each line cut short here at "…":

```text
Q p2 hash ok 'It at least explains why China’s balance of payments trade surplus div…'
P1 p27 hash ok 'Production in China for sale in China has no impact on the flow of for…'
```

Reference offsets (`references[].char_start/char_end`) and entity locations
(`locations[].start/end`) point into the same plain text, so they can be checked the same
way. In Neo4j, each `CITES` relationship carries the same spans and each `Paragraph` carries
its text. See [query 3](#3-a-claims-cited-paragraphs-and-quoted-span).

Checking a span proves that the words are the author's. It does not prove that the
claim (`content.text`) is a fair reading of them. That judgement is what review is for.

---

## 8. The ontology: roles, levels, relations

The vocabulary is defined in `annotation/config/ontology.yaml` (`id: setser_argument`,
`version: 3`), and each annotation records the version it used. Levels give the reading
order, `L0` → `L1` → `L1B` → `L2` → ... → `L6`. Links normally run from a lower level to the
same or a higher one.

### Roles

| Level | Role | Name | Slot id | Meaning |
|---|---|---|---|---|
| L0 | `question` | Question | Q | The central question or problem motivating the author's argument. |
| L0 | `position_map` | Position map | POS | Multiple identifiable actors and their differing positions in a debate. |
| L0 | `anomaly` | Anomaly | ANOM | An identifiable prediction or forecast that failed, motivating the investigation. |
| L1 | `stated_assumption` | Stated assumption | P*n* | An explicitly stated premise the author accepts without supporting argument. |
| L1 | `hidden_assumption` | Hidden assumption | P*n* | An unstated, nontrivial premise essential to a specific step in the reasoning. |
| L1 | `revised_prior` | Revised prior | P*n* | An earlier belief or prediction the author explicitly acknowledges was mistaken or needs revision. |
| L1 | `accounting_identity` | Accounting identity | ID | An accounting relationship that holds by definition and serves as a premise. |
| L1 | `source_credibility` | Source credibility | SC | An assessment of the reliability or incentives of a source producing evidence. |
| L1B | `scope_choice` | Scope choice | SCP | An explicit choice of what is included, excluded or measured that materially affects the conclusion. |
| L1B | `benchmark` | Benchmark | BM | An externally established reference standard against which the author evaluates evidence. |
| L2 | `evidence_data` | Data | E*n* | An empirical observation, statistic or qualitative finding used to support or challenge a claim. |
| L2 | `evidence_source` | Studies and sources | E*n* | A study, report, dataset or expert invoked as evidentiary authority. |
| L2 | `evidence_rival` | Rival measurement | E*n* | An alternative measurement of the same quantity, used to compare, corroborate or challenge. |
| L2 | `evidence_discrepancy` | Discrepancy | E*n* | A consequential disagreement between measurements of the same quantity, used as evidence. |
| L3 | `mechanism` | Mechanism | M*n* | A causal process explaining how or why one condition produces an outcome. Attribute `kind`: `economic` or `distortion`. |
| L4 | `intermediate_claim` | Intermediate claim | C*n* | A distinct conclusion drawn from earlier steps that contributes to the main conclusion. |
| L4 | `case_type` | Case type | C*n* | A classification dividing the argument into cases with different implications. |
| L4 | `policy_reductio` | Policy reductio | C*n* | An argument against another actor's proposal, by showing a consequence they would reject. |
| L5 | `main_claim` | Main claim | K | The author's central conclusion. Attribute `claim_type`: `single`, `enumerated`, `typology` or `unresolved`. |
| L5 | `reconstruction` | Reconstruction | RC | A replacement estimate built after identifying shortcomings in an existing measurement. |
| L5 | `recommendation` | Recommendation | REC | A specific action or policy the author advocates in response to the findings. |
| L6 | `opposing_view` | Opposing view | X | A position held by others that the author challenges. |
| L6 | `caveat` | Caveat | QF | A limitation or qualification the author acknowledges on their own argument. |
| L6 | `other_explanation` | Other explanation | R*n* | An alternative causal explanation the author acknowledges but does not adopt. |
| L6 | `deferred_question` | Deferred question | DF | A question the author explicitly postpones rather than resolving. |

The ontology file also gives a `boundary` and `guidance` text for each role. Those are the
full definitions the model is given.

A fixed slot id repeats with a counter when a role occurs twice (`QF`, `QF2`). Group ids
(`P`, `E`, `M`, `C`, `R`) share one counter across the roles in the group.

In Neo4j, each claim also carries two coarser groupings taken from
`scripts/schema_map.yaml` `role_families`:

- `toulmin`: `claim`, `grounds`, `warrant`, `backing`, `qualifier`, `rebuttal`, `framing`,
  `revision`, `unassigned`.
- `oper`: the same, except that `claim` splits into `claim.step` and `claim.final`, and
  `warrant` splits into `warrant.prior` and `warrant.mechanism`.

### Relations

| Relation | Sign | Meaning (`<from> … <to>`) |
|---|---|---|
| `supports` | +1 | `from` gives a reason to accept `to`. |
| `licenses` | +1 | `from` is the rule behind the step to `to`. Without it the step is invalid. |
| `bounds` | +1 | `from` fixes how `to` is measured or what it is compared against. |
| `motivates` | +1 | `from` is the reason `to` is raised or proposed. |
| `reconstructs` | +1 | `from` leads to `to`, a replacement for a quantity shown to be wrong. |
| `revises` | -1 | `from` is a belief the author admits was wrong. `to` is the assumption that admission bears on. |
| `rebuts` | -1 | `from` argues directly against `to`. |
| `qualified_by` | -1 | `to` limits where `from` holds. `to` is the caveat. |
| `undercut_by` | -1 | `to` weakens `from` without refuting it. `to` is the rival cause or offsetting force. |
| `defers` | 0 | `from` explicitly sets `to` aside for later. |
| `frames` | 0 | `from` sets up `to` without arguing for it. |

Note the direction of `qualified_by` and `undercut_by`. The arrow points from the claim
being limited to the claim that limits it.

---

## 9. Subject tags (facets)

Roles say what a claim *does*. Facets say what it is *about*. The vocabulary is closed and
written by hand in `scripts/facets.yaml`. The annotation step reads an identical copy at
`annotation/kb/scripts/facets.yaml`, and each annotation records its `facets_version`. The
model can only pick terms from this list. An off-list term fails validation and is reported.
It is never added to the vocabulary.

| Family | What it records | Example terms |
|---|---|---|
| `variable` | The measurable magnitude the claim is about. | `current-account`, `goods-trade-balance` |
| `country` | One reporting economy. Carries `geo_role`. | `us`, `china`, `euro-area`, `japan` |
| `bloc` | Several economies treated together, or the world. Carries `geo_role`. | `southeast-asia`, `asia-surplus`, `gulf`, `global` |
| `instrument` | The policy lever being argued about. | `tariffs`, `fx-intervention`, `industrial-policy` |
| `data_basis` | The measurement regime the claim rests on. | `customs`, `balance-of-payments`, `mirror-statistics` |

Each term in `facets.yaml` has a `def` (the definition the model sees) and may have a
`parent` (a two-level rollup), an `align` (the published code it corresponds to, for
example ISO 3166, SITC or BPM6) and `aka` (surface forms for people).

**The where axis.** `country` and `bloc` together answer "where, or about whom". A tag on
either carries a `geo_role`:

- `subject`: the economy whose variable the claim is about.
- `counterpart`: the other side, when the claim is bilateral or comparative.

Every claim is expected to have a where-subject (`assignment.requires_one_of`). When one is
missing, the claim gets a review reason. It is not given a default.

**The `entity:` key.** Some `country` and `bloc` terms list the place entity ids that name
the same place, for example `china: {…, entity: [place:CN]}` and
`euro-area: {…, entity: [place:EUROAREA, place:EU, place:europe]}`. This key is what joins a
claim's where-tag to the places the NER step found in the text: `entity_ids` and
`entity_in_article` in the annotation, and `(:Term)-[:NAMES]->(:Place)` in Neo4j. Terms with
no `entity:` key (`asia-surplus`, `em-weak-balance-sheet`, `em-commodity`, `latam`, `global`)
are never checked against the text.

**Repairs.** Three rules can add or change a tag. Each one marks the tag
`assignment_source: inherited` and adds a review reason:

- A claim with no variable takes its article's two most common variables.
- A claim with no where-tag takes the where-tags of the claim it attaches to, along
  `qualified_by`, `undercut_by`, `rebuts` or `defers` only.
- A counterpart with no subject is promoted to subject.

---

## 10. Review flags

Every node and edge is written with `review.status: pending`. The pipeline never sets any
other status, so nothing here has been checked by a person unless someone has changed it.
`review.md`, `validation.review_items` and each `review.reasons` list are prompts for a
person. A few say what the pipeline already dropped or repaired (off-list terms, values over a
cap, duplicate links, repair rules); nothing else was changed in response to them.

Items are grouped by the step that raised them:

| Step | Message (pattern) | What it means |
|---|---|---|
| `boxes` | `` `E2` the figure `430billion` does not occur in the article `` | A number in the model's claim does not appear in the text, figure titles or reference labels. It may be a paraphrase or a calculation. It may be invented. |
| `boxes` | `` `C1` the name `mfn` does not occur in the article `` | The same check for a capitalised name. The name is shown lower-cased. |
| `boxes` | `25 boxes, more than any hand-drawn map (24)` | The map is finer-grained than any hand-drawn one. This item is not attached to any claim. It appears only in maps made while the prompt quoted the box count (the committed ones); the default no longer does. |
| `boxes` | `still wrong after 2 fix rounds: …` | A format problem the model did not fix within `retries.format` rounds. |
| `links` | `` `P3` bounds `E2` joins L1→L2, which no hand-drawn bounds link does `` | The relation joins two levels that no hand-drawn link of that relation joins. The link may be right. It is unusual. |
| `links` | `` `A` → `B` given as both supports and licenses; kept supports `` | The model gave two relations for one pair. The first was kept. |
| `facets` | `` `doc#P1` where_subject empty - every claim needs a country or a bloc … `` | The claim has no where-subject. |
| `facets` | `` `doc#X` where_subject: `foo` is not in the vocabulary `` | The model returned an off-list term (`where_counterpart:` or a family name such as `variable:` for the other lists). The term was dropped. |
| `facets` | `` `doc#X` variable: 4 values over cap 3; kept the first 3 `` | Too many terms for one family. The extras were dropped. |
| `facets` | `` `doc#X` where: 3 values over total cap 2; trimmed subject `` | Too many where-tags. Subjects were dropped to fit; counterparts were kept. |
| `facets` | `` `doc#X` returned twice; kept the first `` | The model tagged one claim twice. The second set was dropped. |
| `facets` | `` `doc` model returned unknown node id `X` `` | The model tagged a claim that does not exist. Attached to no claim. |
| `facets` | `` `doc#X` no variable and the document has none to inherit `` | The variable repair (section 9) had nothing to copy. |
| `facets` | `` `doc#X` inherited variable […] / inherited its where-axis value … / had a counterpart … promoted to subject - check this one `` | A repair rule filled in or changed a tag (see section 9). |
| `facets` | `` `doc#X` was not returned by the model `` | The claim received no tags. |
| `passages` | `` `M1`: the team's passage linker anchors it to p12 (shared: 430billion), which the box does not cite `` | An independent, non-model passage linker found a paragraph that shares a distinctive figure or name with the claim, and the model did not cite it. The citation may be incomplete. |
| `spans` | `` `E3`: its excerpt could not be placed by character in p15 `` | The excerpt was found but could not be mapped to character offsets. `source_spans` is `null`. |
| `entities` | `` `doc#X` tagged country/euro-area, but no entity for it (place:EUROAREA, place:EU, place:europe) was found in the article `` | The claim is tagged with a place that the NER step did not find anywhere in the article. Either the tag is wrong or the NER missed the place. On the node the reason reads `entities: tagged ...`. |

Each item is attached to the nodes and edges it names:

- A `facets` or `entities` item names one claim (`doc#ID`).
- A `boxes`, `passages` or `spans` item is attached to every claim whose short id it names.
- A `links` item is attached to both claims and to the edge.

On a node, each reason starts with its step name (`facets: ...`); on an edge it does not.
Items that name no claim appear only in `validation.review_items` and `review.md`. An
`entities` item appears only when the article's entities had been found before it was mapped.

Beyond these items, a person should check three things that the pipeline cannot check:

- whether `content.text` is a fair paraphrase of the excerpt,
- whether the role and relation are right,
- whether claims are missing. Nothing measures this: there is no reference map to compare with.

---

## 11. The Neo4j graph

`scripts/exporters/neo4j_graph.py` builds the graph from the source records, the extracted
text and the official run's `annotation.json` files, with the role families from
`scripts/schema_map.yaml` and the `entity:` keys from `scripts/facets.yaml`. It never reads the
hand-drawn maps. **Each load deletes all nodes and relationships in the database first.**
Indexes and constraints left by an older load can remain. The graph is a view of the files and
can be rebuilt at any time. For a dry run that sends nothing, use `--dry-run`. For a
comparison of database counts against the files, use `--check`. See
[commands.md](commands.md).

### Nodes

Every node has a `key` (unique within its label, enforced by a constraint) and a `name` (the
caption Neo4j Browser shows).

| Label | `key` | Main properties |
|---|---|---|
| `Article` | record id, for example `chinas-imaginary-trade-data` | `title`, `url`, `published_date`, `publisher`, `series`, `subtitle`, `language`, `word_count`, `revision`, `content_hash`, `paragraph_count`, `kb_doc` (the doc key, when annotated) |
| `Paragraph` | `<record id>#p3` | `article`, `paragraph_id`, `position`, `sha256`, `n_chars`, `text` (plain text; absent with `--no-text` or when the extracted file is missing) |
| `Source` | normalised URL (`source_key`) | `host` |
| `Person` | the name | `name`, `entity_id` (absent for authors) |
| `Organization` | the name | `name`, `entity_id` (absent for publishers) |
| `Place` | the entity id (`place:CN`), or the name if it has none | `name`, `entity_id` |
| `Claim` | `<record id>#n001` | `article`, `kb_doc`, `node_id`, `legacy_id`, `role`, `level`, `toulmin`, `oper`, `text`, `explicit`, `reason`, `method`, `run_id`, `review_status`, `review_reasons`, `annotation_status`, `attr_kind` / `attr_claim_type` (when set) |
| `Term` | `<facet>/<term>`, for example `country/china` | `facet`, `term` |

Each `Claim` also has a second label for its role, in PascalCase: `:Question`,
`:StatedAssumption`, `:EvidenceData`, `:Mechanism`, `:MainClaim`, `:Caveat`, and so on.

`Person` and `Organization` are keyed by name, so an author or publisher and a mentioned
entity with the same name are one node, and the first entry loaded keeps its `entity_id`. A
mentioned organization can therefore have no `entity_id`.

Empty lists and nulls are not stored. A claim with no review reasons has no
`review_reasons` property at all, so test it with `IS NOT NULL`.

Entity locations, scores, NER flags and Wikidata identifiers are not loaded. They are in the
record and the registry.

### Relationships

| Type | Direction | Properties |
|---|---|---|
| `AUTHORED` | `(:Person)->(:Article)` | `role` |
| `PUBLISHED` | `(:Organization)->(:Article)` | `role` |
| `MENTIONED_IN` | `(:Person\|:Organization\|:Place)->(:Article)` | `role` (`mentioned`) |
| `HAS_PARAGRAPH` | `(:Article)->(:Paragraph)` | none |
| `LINKS_TO` | `(:Paragraph)->(:Source)` | `ref_id`, `label`, `href`, `kind`, `placement`, `char_start`, `char_end` |
| `IS_ARTICLE` | `(:Source)->(:Article)` | none. The cited URL is another article in the graph. |
| `HAS_CLAIM` | `(:Article)->(:Claim)` | none |
| `CITES` | `(:Claim)->(:Paragraph)` | `relation`, `link_method`, `anchor_grade`, `review_status`, `source_excerpt`, `paragraph_sha256`, `source_changed` (true if the paragraph's hash changed since annotation), `span_starts`, `span_ends` (parallel lists), `citation` (for example `villeroy-remarks#p3[215:304]`) |
| `TAGGED` | `(:Claim)->(:Term)` | `facet`, `geo_role`, `assignment_source`, `run_id` |
| `NAMES` | `(:Term)->(:Place)` | none. Comes from the `entity:` key in `facets.yaml`. Created only for terms some claim uses and places some article mentions. |
| `SUPPORTS`, `LICENSES`, `BOUNDS`, `MOTIVATES`, `RECONSTRUCTS`, `REVISES`, `REBUTS`, `QUALIFIED_BY`, `UNDERCUT_BY`, `DEFERS`, `FRAMES` | `(:Claim)->(:Claim)`, in the same direction as the annotation's `from` → `to` | `edge_id`, `relation`, `sign`, `method`, `run_id`, `review_status`, `review_reasons` |

Only claim-to-claim relationships have a `sign` property, so
`MATCH (:Claim)-[r]->(:Claim) WHERE r.sign IS NOT NULL` selects just the argument links.

### Full-text indexes

These use Lucene's English analyzer:

| Index | Over |
|---|---|
| `claim_text` | `Claim.text`, `Claim.reason` |
| `paragraph_text` | `Paragraph.text` |

### Queries

The examples use claims from `setser_aug_14_24`. Replace the doc key, slot id or term with
your own.

#### 1. Claims of one role about one country

```cypher
MATCH (a:Article)-[:HAS_CLAIM]->(c:Mechanism)-[t:TAGGED {geo_role: 'subject'}]->(:Term {key: 'country/china'})
RETURN a.title, a.published_date, c.legacy_id, c.text
ORDER BY a.published_date
```

Use any role label in place of `:Mechanism`, or filter on `c.toulmin = 'warrant'` to get a
whole family. Drop `{geo_role: 'subject'}` to include counterparts.

#### 2. The support and attack neighbourhood of a claim

```cypher
MATCH (c:Claim {kb_doc: 'setser_aug_14_24', legacy_id: 'K'})
MATCH (c)-[r]-(x:Claim)
RETURN CASE WHEN startNode(r) = c THEN 'out' ELSE 'in' END AS dir,
       type(r) AS relation, r.sign AS sign, x.legacy_id, x.role, x.text
ORDER BY sign DESC, relation
```

Every chain that leads to the main claim through backing links only:

```cypher
MATCH p = (x:Claim)-[:SUPPORTS|LICENSES|BOUNDS*1..5]->(k:MainClaim {kb_doc: 'setser_aug_14_24'})
RETURN p
```

#### 3. A claim's cited paragraphs and quoted span

```cypher
MATCH (c:Claim {kb_doc: 'setser_aug_14_24', legacy_id: 'P1'})-[r:CITES]->(p:Paragraph)
RETURN p.paragraph_id, r.relation, r.anchor_grade, r.citation, r.source_changed,
       r.source_excerpt,
       CASE WHEN r.span_starts IS NOT NULL
            THEN substring(p.text, r.span_starts[0], r.span_ends[0] - r.span_starts[0]) END AS quoted,
       p.text
ORDER BY p.position
```

`quoted` should read the same as `source_excerpt`. If `source_changed` is true, the
paragraph has changed since annotation.

#### 4. Where-tags against the places found in the same article

```cypher
MATCH (a:Article)-[:HAS_CLAIM]->(c:Claim)-[t:TAGGED]->(term:Term)
WHERE term.facet IN ['country', 'bloc']
OPTIONAL MATCH (term)-[:NAMES]->(pl:Place)-[:MENTIONED_IN]->(a)
RETURN a.kb_doc, c.legacy_id, term.term, t.geo_role,
       collect(DISTINCT pl.name) AS named_in_text
ORDER BY size(named_in_text), a.kb_doc
```

An empty `named_in_text` means that no place for the tag was found in the article. This
happens either because the tag has no `entity:` key (see section 9) or because the place does
not appear in the text. The reverse question asks which places an
article names that no claim is tagged with:

```cypher
MATCH (pl:Place)-[:MENTIONED_IN]->(a:Article)
WHERE NOT EXISTS { MATCH (a)-[:HAS_CLAIM]->(:Claim)-[:TAGGED]->(:Term)-[:NAMES]->(pl) }
RETURN a.title, collect(pl.name) AS untagged_places
```

#### 5. Articles that mention an organization

```cypher
MATCH (o:Organization)-[:MENTIONED_IN]->(a:Article)
WHERE o.entity_id = 'org:imf'
RETURN DISTINCT o.name, o.entity_id, a.title, a.published_date
ORDER BY a.published_date
```

To find which paragraphs mention it, use the entity's `locations` in the record. Locations
are not loaded into the graph.

#### 6. Claims and links flagged for review

```cypher
MATCH (a:Article)-[:HAS_CLAIM]->(c:Claim)
WHERE c.review_reasons IS NOT NULL
UNWIND c.review_reasons AS reason
RETURN a.kb_doc, c.legacy_id, c.role, split(reason, ':')[0] AS step, reason
ORDER BY a.kb_doc, c.legacy_id
```

```cypher
MATCH (x:Claim)-[r]->(y:Claim)
WHERE r.review_reasons IS NOT NULL
RETURN x.kb_doc, x.legacy_id, type(r), y.legacy_id, r.review_reasons
```

Citations into paragraphs that have changed since annotation:

```cypher
MATCH (c:Claim)-[r:CITES {source_changed: true}]->(p:Paragraph)
RETURN c.key, p.key, r.citation
```

#### 7. Full-text search over claims and paragraphs

```cypher
CALL db.index.fulltext.queryNodes('claim_text', 'factoryless OR "contract manufacturing"')
YIELD node, score
RETURN node.kb_doc, node.legacy_id, node.role, node.text, score
LIMIT 20
```

```cypher
CALL db.index.fulltext.queryNodes('paragraph_text', '"current account"')
YIELD node AS p, score
OPTIONAL MATCH (c:Claim)-[:CITES]->(p)
RETURN p.key, score, collect(c.legacy_id) AS cited_by, left(p.text, 200)
ORDER BY score DESC LIMIT 20
```

#### 8. Articles in the graph that cite each other

```cypher
MATCH (a:Article)-[:HAS_PARAGRAPH]->(p:Paragraph)-[l:LINKS_TO]->(:Source)-[:IS_ARTICLE]->(b:Article)
RETURN a.title, p.paragraph_id, l.label, b.title
```

---

## 12. The Obsidian vault

`scripts/exporters/obsidian_vault.py` (`kol obsidian`) writes the same source records and
official runs that the graph loads as a folder of Markdown notes. Open the folder in Obsidian
with **Open folder as vault**. No database is involved, and the vault is rewritten from the files
on every run.

| Path in the vault | One note per | Holds |
|---|---|---|
| `index.md` | | every article, newest first, with its number of claims |
| `articles/<date> <title>.md` | article | authors, publisher, date and link; the map's central question and main thesis; the claims grouped by the top level of the role hierarchy; the people, organizations and places named. An article without a map gets a note that says so. |
| `claims/<role>/<claim text>.md` | claim | its role, its reference (`<record id>#n002`), each cited paragraph with its citation (`<record id>#p10[0:219]`), the author's words where the map has an excerpt, the full paragraph folded beneath, the links from and to the claim with relation and sign, its subject tags and any review flags |
| `subjects/<facet>/<facet> · <term>.md` | subject term in use | every claim tagged with the term, with its article |
| `entities/<type>/<name>.md` | person, organization or place | every article that names it, and whether as author or publisher |

Each note's front matter holds the fields the note is built from (`role`, `toulmin`, `oper`,
`ref`, `review_status`, `facet`, ...) and tags such as `role/mechanism`, `toulmin/warrant` and
`country/china`, so Obsidian's search and graph filters can use them. On the first run the graph
view is coloured by the top level of the role hierarchy.

A claim's title is the start of its text. When two claims would get the same title, the second
gets its reference added in brackets. The paragraph text comes from `internal/extracted/`; an
article whose text is missing still gets its citations, without the paragraphs, and the exporter
prints a warning.
