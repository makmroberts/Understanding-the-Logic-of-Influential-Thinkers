# Quickstart: run the pipeline in Docker

The pipeline reads a published article and turns it into a structured record of how the
author argues. It downloads the page and writes its text with numbered paragraphs, extracts
a source record (title, authors, date, links) by rule, finds the people, organizations and
places it names, and asks a model to draw the argument as boxes and links. Every box cites
the paragraphs it draws on. Nearly every box also carries the author's exact words, located
by character; a box for something the article implies but does not say (an unstated
assumption, an implied question) can have none. The result is one annotation JSON per
article, which loads into a Neo4j graph. The pipeline only retrieves and structures what the
author wrote. It never writes opinions for the author.

Other docs:

- [commands.md](commands.md): every command, flag and setting, and a
  [glossary of the ids](commands.md#glossary-the-four-ids)
- [outputs.md](outputs.md): what each output file and the graph contain
- [own-documents.md](own-documents.md): local files, PDFs, the manifest, adding a site

The commands on this page are the same in PowerShell, cmd, bash and zsh. Type each one on a
single line, from the repository folder. Write paths with forward slashes
(`workspace/urls.txt`) on every system: they are read inside a Linux container.

## Prerequisites

- Docker with Compose v2 (`docker compose version`).
- One API key: Anthropic (Claude API) or OpenRouter. Both run Claude Opus 5.5 by default.
  You don't need a key for the smoke test.
- Network access to the article sites, to the model service and, for the smoke test, to
  `cfr.org`.
- Disk: the images are about 0.4 GB for `pipeline`, 0.7 GB for `ner` and 1 GB for Neo4j.
  The entity model is about 710 MB more, downloaded once into `internal/`.
- Memory: Neo4j is configured for a 1 GB heap plus a 512 MB page cache. Allow 2 GB or more
  for Docker.

## Setup

```
git clone https://github.com/makmroberts/Understanding-the-Logic-of-Influential-Thinkers.git
cd Understanding-the-Logic-of-Influential-Thinkers
cp .env.example .env
```

In cmd, the last line is `copy .env.example .env`.

Edit `.env` and fill in one key:

```ini
ANNOTATE_PROVIDER=anthropic
ANTHROPIC_API_KEY=sk-ant-...
OPENROUTER_API_KEY=
```

`ANNOTATE_PROVIDER` is `anthropic` or `openrouter` and must match the key you entered. If the
line is missing, the setting in `annotation/settings.yaml` applies, and that setting is
`openrouter`. `.env` is never committed and never copied into an image. On Linux, including
Docker Engine inside WSL, also set `KOL_UID` and `KOL_GID` in `.env` to the output of `id -u`
and `id -g`, so that the files are written as your user.

Build the images. `pipeline` does parsing, metadata, annotation and the graph load. `ner` is
the same plus the runtime of the entity model, and is needed only for the entity step.

```
docker compose build pipeline
docker compose build ner
```

Build again after every `git pull`. The Python code and the settings are read from the
repository folder, so editing them needs no rebuild. The `kol` entry point (`docker/kol`) and
the installed packages are inside the image, so a change to `docker/kol`, `Dockerfile`,
`pyproject.toml` or `uv.lock` takes effect only after `docker compose build pipeline` (and
`ner`).

## Check the install (no key needed)

```
docker compose run --rm pipeline smoke
```

This command downloads one article from `cfr.org`, so it needs the network. It then replays
that article's saved model answers from `annotation/cache/`. It needs no key and makes no
paid call. It should end with lines like these:

```
done: /app/workspace/default/annotation/articles/setser_aug_14_24/claude-opus-5.5
  review.md
  evaluation.md
```

`/app` inside the container is the repository folder on your machine.

What it proves: the image runs, the download and the text extraction work, and files are
written to the workspace. What it does not prove: that your key works. No live model call is
made; the first `annotate` below is that test. The replay holds as long as the page still
gives the text the answers were saved for. If the page has changed, the replay becomes a
live call: without a key it stops with `the API key is not set`.

## First article

```
docker compose run --rm pipeline annotate --url https://www.cfr.org/articles/<slug>
```

The URL must come from a supported site (see [Known limits](#known-limits)). A URL with and
without its last slash is the same article. The command downloads the page, writes the text
and source record, makes three or four model calls, and prints the run folder. If that folder
has a `review.md`, open it first. It lists every point the checks flagged for a person to
look at. The map itself is `annotation.json`.

## Many articles

A batch reads a text file with one URL (or `local://` address, or doc key) per line. Lines
starting with `#` are ignored. Keep the list inside the repository folder and give its path
from that folder. A list kept in the gitignored `workspace/` folder is passed as
`workspace/urls.txt`.

First see what it would cost. This downloads the text and calls no model:

```
docker compose run --rm pipeline batch workspace/urls.txt --dry-run
```

> **A dry run leaves its articles pending.** Pricing a list downloads every article on it
> and writes its record. A later batch with `--pending` maps every downloaded article that has
> no map yet, so it also maps, and charges for, the articles you only priced. To map only some
> of them, run the batch on a list of those articles without `--pending`, or set `--budget` or
> `--limit`. To discard the priced articles, delete the workspace, or use a separate workspace
> for pricing (`-e KOL_WORKSPACE=workspace/pricing`).

Then run it with a spending limit in US dollars:

```
docker compose run --rm pipeline batch workspace/urls.txt --budget 5
```

- `--budget 5` starts no new article once $5 has been spent on new model calls in this batch.
  The calls of articles that then failed count too. The check is made between articles, so
  the last article started can take the total past the limit.
- `--pending` adds every article that has been downloaded or ingested but not yet mapped.
- `--limit N` stops after N articles.
- **One article fails, the batch goes on.** This covers a site with no parser, an answer that
  keeps failing its checks, and a request the model service refuses for that article alone
  (HTTP 400, 413 or 422, for example a document that is too long).
- **The service fails, the batch stops.** This covers a missing key, used-up credit, a rate
  limit and a network failure. Fix the cause, or wait out the rate limit, and run the same
  command again. It resumes from the saved answers and pays for nothing twice.

Each run writes one report to `<workspace>/batches/<timestamp>.md` (and `.json`) and exits
with code 1 if any article failed or the batch was stopped.

## Entities (people, organizations, places)

These steps run in the `ner` image and need no API key:

```
docker compose run --rm ner ner-model
docker compose run --rm ner entities
```

`ner-model` downloads the entity model once (about 710 MB). It checks each file against a
listed sha256 and can safely be repeated. `entities` reads every article read so far in the
workspace. A line saying `PyTorch was not found` during `entities` is expected: the image
uses ONNX Runtime.

`entities` says plainly what is missing:

| Message starts with | Do this |
|---|---|
| `the entity step needs its own libraries` | You ran it in the `pipeline` image. Use `docker compose run --rm ner entities`. |
| `no entity model in ...` | Run `docker compose run --rm ner ner-model`. |
| `no article records in ... yet` | Read some articles first (`annotate --url`, `batch` or `ingest`). |

**Order matters for one check.** The mapping step checks each country or bloc tag against
the places the entity step found in the article. An article mapped before the entity step
read it has no such check. The batch report then says so and shows `no` in its
`entities_checked` column. To fill the check in, run `entities`, then run the same batch
again. The rerun replays the saved model answers, costs nothing, and makes the check. The
check is also made for an article in which the entity step found no entity at all.

## Neo4j

Start the database and wait until it is healthy. `--wait` returns when it is, usually within
a minute:

```
docker compose up -d --wait neo4j
```

`docker compose ps neo4j` shows `(healthy)` in its STATUS column when the database is ready.
Then load:

```
docker compose run --rm pipeline graph
```

`graph` **deletes everything in the database first** and then loads every source record and
annotated article in the workspace. It ends by comparing the database counts with the files
(`loaded; database matches the files`). To see what it would load without touching the
database, add `--dry-run`.

Open <http://localhost:7474> and log in as `neo4j` with password `argumentmaps`. This is a
local development credential, so change it before you expose the database anywhere.

```cypher
// every claim in each article, with each paragraph it cites
MATCH (a:Article)-[:HAS_CLAIM]->(c:Claim)-[r:CITES]->(:Paragraph)
RETURN a.title, c.node_id, c.role, c.text, r.citation
ORDER BY a.title, c.node_id LIMIT 50;

// everything that bears directly on each main claim, pushback included
MATCH (m:MainClaim)-[r]-(x:Claim)
RETURN m.text AS main_claim, type(r) AS relation, r.sign AS sign,
       CASE WHEN startNode(r) = m THEN 'main claim -> other'
            ELSE 'other -> main claim' END AS direction,
       x.role, x.text
ORDER BY main_claim, sign DESC, relation;

// claims tagged with a place, and the articles whose text names that place
MATCH (c:Claim)-[:TAGGED]->(t:Term)-[:NAMES]->(p:Place)-[:MENTIONED_IN]->(a:Article)
RETURN DISTINCT t.key, p.name, c.text, a.title LIMIT 25;
```

Two things to know when you write your own queries:

- **A relation keeps the direction it has in the annotation.** Support points at the claim it
  backs (`SUPPORTS`, `LICENSES`: other → main claim). A caveat or a rival explanation is
  pointed at by the claim it limits (`QUALIFIED_BY`, `UNDERCUT_BY`: main claim → other), and
  `REBUTS` points from a claim to the view it argues against. A pattern with an arrow into
  the main claim, `(x)-[r]->(m:MainClaim)`, therefore returns only what backs it. To see
  everything that bears on a claim, match without a direction, as the second query does, and
  read `direction` and `sign`: `+1` backs, `-1` pushes back or limits, `0` frames or defers.
- **`(:Term)-[:NAMES]->(:Place)` exists only after the entity step.** Places come from the
  entity step, so the third query returns rows only when `entities` has run on the loaded
  articles and `graph` has been run again after it. The loader writes one `MENTIONED_IN`
  edge per place and article.

Claim text also has a full-text index:
`CALL db.index.fulltext.queryNodes('claim_text', 'tariff') YIELD node, score RETURN node.text, score`.
The node and relation types are described in [outputs.md](outputs.md).

## Obsidian

```
docker compose run --rm pipeline obsidian
```

This writes the same articles and maps that `graph` loads as an Obsidian vault, in
`workspace/default/obsidian/` in the repository folder. It needs no database and no key. In
Obsidian, choose **Open folder as vault** and pick that folder. `index.md` lists the articles.
Each claim is a note that shows its citation, the author's words with the full paragraph
folded beneath, and its links to other claims. Run the command again after new articles are
mapped. It rewrites the generated notes and keeps the vault's settings. The notes are
described in [outputs.md](outputs.md#12-the-obsidian-vault).

## Ask a question

```
docker compose run --rm pipeline ask "Will tariffs reduce the trade deficit?"
```

This retrieves the claims in the maps that bear on the question, grouped by role, each with
its citation and the author's words. It needs no key, calls no model and generates nothing.
It reads the `annotation.json` files (your workspace's maps and the committed ones), not
Neo4j, so it works with the database stopped. Filters and limits:
[commands.md](commands.md#ask).

## Where results land

Everything a run writes goes under one workspace folder: text, page cache, records,
entities, maps, saved model answers and batch reports. The `KOL_WORKSPACE` variable sets the
folder, and the default is `workspace/default`. `workspace/` is gitignored, and the versioned
folders are only read.

- Start empty: delete `workspace/default`.
- Keep two sets of runs apart: set `KOL_WORKSPACE=workspace/<name>` in `.env`, or for one
  command: `docker compose run --rm -e KOL_WORKSPACE=workspace/<name> pipeline ...`.
- The folder must be under `workspace/`, for example `workspace/mine`. Any other value is
  refused with `KOL_WORKSPACE=...: name a folder under workspace/`.

Saved model answers are read from the workspace first, then from the committed
`annotation/cache/`. Asking the same question twice never pays twice.

## Cost and time

- Each article takes three or four model calls (boxes, links, tags, and sometimes one
  re-ask).
- **To get a figure for your own documents, run the batch with `--dry-run`.** It prints a
  cost range per article and for the batch. The range comes from earlier runs and is not a
  quote. Then set `--budget`.
- The Claude API reports tokens but no cost. On that path, cost is tokens times the prices in
  `annotation/settings.yaml` `prices`. OpenRouter reports the charged cost directly.
- Replays from saved answers, the smoke test, entities, the graph load and the vault cost
  nothing.

## Known limits

- **Supported sites** are the ones listed under `parsers` in `annotation/settings.yaml`:
  `cfr.org`, `federalreserve.gov`, `jwmason.org`, `substack.com` (any subdomain) and
  `feelingthestones.com`. Any other URL stops with `no parser for this site`. For other
  documents, save them as Markdown, text or PDF and use `kol ingest`, or add a parser. Both
  options are covered in [own-documents.md](own-documents.md).
- **The prompts were tuned on one author.** The worked examples and
  the expected roles come from hand-drawn maps of one macroeconomics blogger. Those maps
  are an earlier reading of his articles, not a reference answer. Short or differently built
  documents can be asked again for roles they do not have.
- **The tag vocabulary is closed and macro-specific.** Subject tags come from a fixed list of
  international-macro terms (`scripts/facets.yaml`). Content outside the list gets the
  nearest term or no term. For example, a speech about France can be tagged as the euro
  area. Entities name the actual places, so the two can be compared in the graph.
- Every model output is a proposal for a person to check. `review.md` lists what the checks
  flagged. `evaluation.md`, written only for the demo articles, shows how far the map agrees
  with an earlier hand-drawn reading. It is agreement between two readings, not accuracy.

## Troubleshooting

| Message | Meaning and fix |
|---|---|
| `the API key is not set: put it in the environment variable ANTHROPIC_API_KEY` (or `OPENROUTER_API_KEY`) | `.env` is missing, or `ANNOTATE_PROVIDER` names the other service. |
| `unknown provider '...': use openrouter or anthropic` | A typo in `ANNOTATE_PROVIDER`. |
| `KOL_WORKSPACE=...: name a folder under workspace/, such as workspace/mine` | The workspace must be a folder under `workspace/`. Write it with forward slashes. |
| `<host>: no parser for this site` | The site is not supported. Save the page and use `kol ingest`. See [own-documents.md](own-documents.md). |
| `<address>: no text for this document yet - run kol ingest <folder>` | A `local://` address that has not been ingested in this workspace. |
| `<name>: no such list file (looked in ... and ...)` | The batch list was not found. Give its path from the repository folder (`workspace/urls.txt`); the file must be inside that folder to be visible in the container. |
| `<name>: no URL in kb/scripts/source_urls.yaml - pass --url instead` | The item was read as a doc key and no article is known under it. Pass the article's URL or `local://` address. |
| `<file>: the text is not the one its metadata record describes` | The text changed after its record was written. Run `docker compose run --rm pipeline python scripts/extractors/metadata.py`. |
| `the parser found no paragraphs` / `WARNING: no body paragraphs matched` | The site's page layout did not match its parser. Save the article as text and ingest it instead. |
| `the account's credit is used up` / `the key's budget is used up` | The batch stops. Top up, then run the same command again. Finished steps come from the saved answers. |
| `<model>: rate limit reached ...` (OpenRouter: `rate or daily limit reached`) | The batch stops. Wait, then run the same command again. It resumes from the last finished step. |
| `... is not reachable; check the network` | No connection to the model service. The batch stops. |
| `<model>: the Gateway refused the request (400): ...` (also 413, 422) | The service refused this one request. A single run stops. In a batch the article is marked failed and the batch continues. Any other status code stops the batch. |
| `not run: --budget 5.0 reached` (in the batch report) | The articles marked `not run` were not started. Raise `--budget` and run the batch again. |
| `<step>: no usable answer after N fix rounds` | The model's answer kept failing validation. A single run stops; in a batch the article is marked failed and the batch continues. |
| `ANNOTATE_HAND_MAP_SHAPE changes the prompt for a test: add --tag <name>` | That variable is for prompt tests only. See [commands.md](commands.md#run). Remove it, or add `--tag`. |
| `the entity step needs its own libraries (... is missing)` | `entities` was run in the `pipeline` image. Use `docker compose run --rm ner entities`. |
| `no entity model in ...` / `no model.onnx in ...` | The entity model is missing: run `docker compose run --rm ner ner-model`. |
| `no article records in ... yet: read some articles first` | The workspace holds no article yet. Run `annotate --url`, `batch` or `ingest` first. |
| `Neo4j not reachable at ...` | Start it and wait until it is healthy: `docker compose up -d --wait neo4j`. |
| A new command or flag is not recognised | The image is older than the checkout. Run `docker compose build pipeline` (and `ner`). |
| Files owned by another user, or `Permission denied`, on Linux or in WSL | Set `KOL_UID` and `KOL_GID` in `.env` to `id -u` and `id -g`. |
