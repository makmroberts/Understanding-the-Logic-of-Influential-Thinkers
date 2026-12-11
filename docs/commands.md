# Command reference

Every command, flag, environment variable and setting the pipeline reads. For a first run start
with [quickstart.md](quickstart.md); for what each output file contains see
[outputs.md](outputs.md); for your own documents, PDFs and new site parsers see
[own-documents.md](own-documents.md). How each part was measured, and what was tried and dropped,
is in the lab notebook, [notebook/](notebook/) (`scripts.md`, `ner_metadata.md`, `annotation.md`).

Paths are relative to the repository root unless stated otherwise. `<ws>` is the workspace folder
(see [Workspace](#workspace)). Commands are written to work unchanged in PowerShell, cmd, bash and
zsh: one line each, forward slashes in every path given to a container.

## Contents

- [The `kol` entry point](#the-kol-entry-point)
- [Compose services and images](#compose-services-and-images)
- [Environment variables](#environment-variables)
- [`python -m annotate`](#python--m-annotate) (`run`, `batch`, `ask`, ...)
- [`annotation/settings.yaml`](#annotationsettingsyaml)
- [Workspace](#workspace)
- [Underlying scripts](#underlying-scripts)
- [Running without Docker](#running-without-docker)
- [Exit codes and reports](#exit-codes-and-reports)
- [Glossary: the four ids](#glossary-the-four-ids)

## The `kol` entry point

`kol` (source: `docker/kol`) is the entry point of both images. It runs from `/app`, the
bind-mounted checkout. Most commands run in the `pipeline` image; the entity step runs in `ner`:

```
docker compose run --rm pipeline <command> [args]
docker compose run --rm ner <command> [args]
```

`kol` is copied into the image when it is built. After a change to `docker/kol` (a `git pull` can
bring one), run `docker compose build pipeline` and `docker compose build ner`, or the old entry
point keeps running.

| Command | Runs | Image | Key needed | Writes |
|---|---|---|---|---|
| `annotate --url <url>` / `--doc <id>` [run flags] | `cd annotation && python -m annotate run ...` | pipeline | yes, unless every answer is already cached | text, record, run folder (see [`run`](#run)) |
| `batch <items...>` [batch flags] | `cd annotation && python -m annotate batch ...` | pipeline | yes, except with `--dry-run` or a fully cached batch | as `annotate`, per article, plus a batch report |
| `ingest <folder>` [local.py flags] | `scripts/parsers/local.py --input <folder> ...`, then `scripts/extractors/metadata.py` (not with `--check` or `--init-manifest`) | pipeline | no | `<ws>/internal/extracted/`, `<ws>/data/articles/`; with `--check`, no file; with `--init-manifest`, only `manifest.csv` in `<folder>` |
| `entities` [propose flags] | `scripts/ner_metadata/propose_entities.py ...`, then `scripts/extractors/entities.py`, then `scripts/extractors/metadata.py` | **ner** | no | `<ws>/data/entities/`, updated `<ws>/data/articles/` |
| `ner-model` [`--check`] | `scripts/ner_metadata/fetch_model.py` | either | no | `internal/ner_metadata/models_kaggle/models/<run>/` (repo, not workspace) |
| `graph` [exporter flags] | `scripts/exporters/neo4j_graph.py --wipe-remote ...` | pipeline | no | the Neo4j database (**deletes its contents first**) |
| `obsidian` [exporter flags] | `scripts/exporters/obsidian_vault.py ...` | pipeline | no | `<ws>/obsidian/` (its generated folders are rewritten) |
| `smoke` | `cd annotation && python -m annotate run --doc setser_aug_14_24` | pipeline | no (needs the network: it downloads the article from cfr.org) | one article's text, record and run folder in `<ws>` |
| `help`, `-h`, `--help`, no command | prints the command list | either | no | nothing |
| anything else | `exec` of the arguments as given | either | depends | depends |

Notes per command:

- **`annotate`** passes every argument through to `annotate run`, so `--model`, `--repeat`,
  `--oracle` and `--tag` work here too.
- **`batch`**: a list file given by a relative path is looked for in the current directory, then
  in the repository root. In the container the current directory is `/app/annotation` and the
  root is `/app`, so give the path from the repository folder: `workspace/urls.txt`. The list
  must be inside the checkout, the only folder the container sees. An item that looks like a
  file (it holds a slash, or ends in `.txt`, `.csv`, `.lst` or `.list`) and is not an existing
  file stops the batch before anything runs (`no such list file`).
- **`ingest`** needs a folder inside the checkout (only the checkout is mounted); relative paths
  resolve from `/app`, the repository root. Extra arguments go to `local.py` after the folder,
  e.g. `kol ingest internal/inbox/batch1 --check`. Reads `.md`, `.txt` and `.pdf`. Prints each
  document's address (`local://<batch>/<doc_id>` unless the manifest or front matter gives a
  URL) to pass to `kol annotate --url`. The metadata extractor then runs over everything
  extracted in the workspace, even when `local.py` refused some files. With `--check` or
  `--init-manifest` the metadata extractor does not run and the workspace gets no file:
  `--check` only reports, and `--init-manifest` only writes a `manifest.csv` into the input
  folder. With no folder: prints usage, exit 2.
- **`entities`** needs the `ner` image and the model (`kol ner-model`, once). Each missing piece
  has its own message, and nothing is written:
  - in the `pipeline` image: `the entity step needs its own libraries (... is missing): run it
    in the ner image (docker compose run --rm ner)`;
  - no model: `no entity model in <folder>: download it with
    scripts/ner_metadata/fetch_model.py (kol ner-model)`;
  - no article read yet: `no article records in <folder> yet: read some articles first`.

  Arguments go to `propose_entities.py` (`--force`, `--model`, `--runtime`).
- **`graph`** always passes `--wipe-remote`, because inside the container the database is
  `http://neo4j:7474`, which the exporter does not count as local. It loads the records and
  official runs **of the current workspace only**. `kol graph --dry-run` builds and prints the
  counts and sends nothing. Start the database first and wait until it is healthy:
  `docker compose up -d --wait neo4j` (`docker compose ps neo4j` then shows `(healthy)`).
- **`obsidian`** writes the same records and official runs that `graph` loads, **of the current
  workspace only**, as an Obsidian vault in `<ws>/obsidian/`. It needs no database. Open that
  folder as a vault in Obsidian; `index.md` lists the articles. `kol obsidian --dry-run` prints
  the counts and writes nothing.
- **`smoke`** needs no key. It downloads one article from cfr.org and replays its saved model
  answers. It proves the image, the download and the workspace. It makes no live model call, so
  it does not prove that a key works.
- **Pass-through**: `kol python scripts/parsers/cfr.py --help`, `kol sh`, and so on.

## Compose services and images

`docker-compose.yml` defines three services.

| Service | Image | Profile | Started with | Purpose |
|---|---|---|---|---|
| `neo4j` | `neo4j:5-community` | none | `docker compose up -d neo4j` (or `up -d`) | the graph database; container name `argument-maps-neo4j` |
| `pipeline` | `kol-pipeline` (built from `Dockerfile`) | `run` | `docker compose run --rm pipeline ...` | parsers, extractors, annotation, exporters |
| `ner` | `kol-ner` (same `Dockerfile`, build arg `UV_GROUPS=--group ner`) | `ner` | `docker compose run --rm ner ...` | the same plus ONNX Runtime, tokenizer and NumPy for the entity model |

Build: `docker compose build pipeline` and, for entities, `docker compose build ner`. The images
hold Python 3.12, the locked packages (`uv sync --frozen`) and the `kol` entry point. The Python
code, the settings and the results come from the bind mount, so a change to them needs no rebuild.
A change to `docker/kol`, `Dockerfile`, `pyproject.toml` or `uv.lock` does: build again after
every `git pull`.

`docker compose up -d` starts only `neo4j`, since the other two are in profiles.

**neo4j**: ports 7474 (Browser, HTTP API) and 7687 (Bolt); credentials `neo4j` / `argumentmaps`
(a local development credential, set in `NEO4J_AUTH`); heap 1G, page cache 512M; named volumes
`neo4j-data` and `neo4j-logs`; `./data/neo4j` mounted read-only at `/import` (used by the older
`load.cypher` route only). The healthcheck runs `RETURN 1` through `cypher-shell` every 10
seconds. Wait for it before loading: `docker compose up -d --wait neo4j` returns when the
database is healthy, and `docker compose ps neo4j` shows `(healthy)`.

**pipeline / ner**, shared settings:

| Setting | Value | Effect |
|---|---|---|
| bind mount | `.:/app` | the checkout is the working tree; results land in it, under the workspace |
| volume | `annotate-runs:/app/annotation/runs` | LangGraph checkpoints (SQLite) kept off the bind mount |
| `env_file` | `.env`, optional | provider and keys reach the container from `.env`; `.env` never enters the image (`.dockerignore`) |
| `environment` | `NEO4J_HTTP_URL=http://neo4j:7474`, `KOL_WORKSPACE=${KOL_WORKSPACE:-workspace/default}` | the exporter talks to the compose `neo4j`; runs go to the workspace |
| `user` | `${KOL_UID:-1000}:${KOL_GID:-1000}` | when Docker runs on Linux, including Docker Engine inside WSL, set these to `id -u` / `id -g` so files written into the checkout belong to you. Docker Desktop does not need them |
| entry point | `kol`, default command `help` | |

The ner model is not in the image: `kol ner-model` downloads it into `internal/` in the checkout,
where the `ner` container reads it through the bind mount.

## Environment variables

Set them in `.env` (copied from `.env.example`) for Docker, or in the shell without Docker. Names
only; never commit values. To set one for a single command, whatever the shell, pass it with `-e`
before the service name: `docker compose run --rm -e NAME=value pipeline ...`.

| Variable | Read by | Meaning |
|---|---|---|
| `ANNOTATE_PROVIDER` | `annotate` (`llm.py`) | `openrouter` or `anthropic`. Overrides `provider` in `settings.yaml`. Any other value stops the run. |
| `ANTHROPIC_API_KEY` | `annotate`, provider `anthropic` | Claude API key. The variable name is `anthropic.key_env` in `settings.yaml`. |
| `OPENROUTER_API_KEY` | `annotate`, provider `openrouter` | OpenRouter key. The variable name is `gateway.key_env`. |
| `KOL_WORKSPACE` | `scripts/parsers/common.py`, `annotate/config.py` (and every script importing them) | Folder that receives everything a run writes. It must be a folder under `workspace/`, written from the repository root with forward slashes (`workspace/mine`); anything else is refused. Unset: the versioned folders. Compose default: `workspace/default`. |
| `ANNOTATE_HAND_MAP_SHAPE` | `annotate/config.py`, `annotate/pipeline.py` | For a prompt test only: `both`, `box_count`, `expected_roles`, `soft` or `none`. Overrides `hand_map_shape` in `settings.yaml` for one run and is refused without `--tag`. See [`run`](#run). |
| `KOL_UID`, `KOL_GID` | `docker-compose.yml` | User and group the containers run as. Default 1000. |
| `NEO4J_HTTP_URL` | `neo4j_graph.py` | Default for `--url`. Unset: `http://localhost:7474`. Set to `http://neo4j:7474` in the containers. |
| `NEO4J_USER` | `neo4j_graph.py` | Default for `--user`. Unset: `neo4j`. |
| `NEO4J_PASSWORD` | `neo4j_graph.py` | Default for `--password`. Unset: the compose credential. |
| `NER_MODEL_SOURCE` | `fetch_model.py` | A URL prefix or a local folder holding the model files, instead of the `source` in `scripts/ner_metadata/served_model.json`. Files are still checked against the listed sha256. |

Only the key for the chosen provider is needed, and only when a call is not in the answer cache.
On Windows without Docker, a key missing from the shell is also looked up in the user environment
(set with `setx`). Outside Docker nothing reads `.env`; set the variables in your shell.

Read by scripts outside this pipeline, listed for completeness: `ANTHROPIC_WORKSPACE_ID`
(`label_facets.py`'s own API mode) and `DOCCANO_URL`, `DOCCANO_USER`, `DOCCANO_PASSWORD`
(`scripts/ner_metadata/doccano_pull.py`, annotation tooling).

## `python -m annotate`

The annotation pipeline (`annotation/src/annotate/`). In Docker, `kol annotate` and `kol batch`
call it; `kol python -m annotate <subcommand>` reaches the rest. Settings always come from
`annotation/settings.yaml`, whatever the working directory.

### `run`

Maps one article: fetch, boxes, links, facets, save, then the knowledge-base step and, for an
article with a hand-drawn map, the evaluation.

| Flag | Default | Meaning |
|---|---|---|
| `--doc ID` | | The [doc key](#glossary-the-four-ids) of an article listed in `annotation/kb/scripts/source_urls.yaml`, or of one already mapped in this workspace. Exactly one of `--doc`/`--url`. |
| `--url URL` | | An `http(s)` URL whose site is in `settings.yaml` `parsers`, or a `local://` address from `ingest`. A URL with and without its last slash is the same article. |
| `--model NAME` | `settings.yaml` `models` | One model for all three steps, named as in `settings.yaml` (e.g. `anthropic/claude-opus-5.5`). With provider `anthropic` it must be listed under `anthropic.models`. |
| `--repeat N` | `0` | Ask the same questions again as repeat N (a separate cache key), for consistency checks. |
| `--oracle` | off | Use the hand-drawn map's boxes and run links and facets on them. Only for articles with a hand-drawn map. |
| `--tag NAME` | | Names a prompt or settings variant under test. The run is kept as an experiment. |
| `--rerun` | off | Replace the article's existing map when mapping it again needs the model. |

**An existing map is never replaced by accident.** Running an article that already has an
official map only re-builds it from its saved answers, which gives the same map. If that
would take a new model call, because the prompt, the settings or the text have changed, the
run stops with `kept: ...` and the map on disk is untouched. `--rerun` is the explicit way to
make a new one. Experiment runs (`--model`, `--repeat`, `--oracle`, `--tag`) are not held back.
Neo4j changes only when `graph` is run, and then it shows whatever maps are on disk.

What happens to an article without text: an `http(s)` URL is downloaded with the parser for its
site (subdomains included), then `metadata.py --file` writes its record. A URL from a site not
in `parsers` stops with a message; a `local://` address with no text stops and asks for `ingest`.
If the text no longer hashes to its record's `content_hash`, the run stops and asks for
`metadata.py` to be re-run.

The doc key of a new article is `<last word of the first author's name, lower case>_<published date>_<record id>`
(`author` when there is no author). See the [glossary](#glossary-the-four-ids).

**Official run vs experiment.** A run is *official* when it uses the three models in
`settings.yaml` `models` and none of `--repeat`, `--oracle`, `--tag`. Anything else is an
experiment.

| | Official | Experiment |
|---|---|---|
| Folder | `<ws>/annotation/articles/<doc>/<model>/` | `<ws>/internal/annotation_experiments/openrouter/<doc>/<run>/` |
| Run name | model name after the last `/` | that, then `_<tag>`, `_oracle`, `_r<N>` as applicable |
| Loaded by `kol graph` | yes | no |

Changing `models` in `settings.yaml` changes what counts as official.

**Answer cache.** Every model call is saved under a hash of the model, messages, JSON schema,
step parameters, `gateway.extra_body` and repeat index. The provider is not part of the key, so
OpenRouter and the Claude API share one cache. A call is looked up first in `<ws>/annotation/cache/`,
then in the committed `annotation/cache/`; new answers are written to `<ws>/annotation/cache/`.
So re-running an article, or a batch, after a stop or after adding entities costs nothing for the
steps already answered, and a prompt, schema, parameter or model change is a cache miss. Failed
calls are not cached. Every call, cached or not, is logged to the run's `calls.jsonl` with
`cached: true/false`.

**Resume.** A checkpoint after each step (`annotation/runs/checkpoints.sqlite`; the
`annotate-runs` volume in Docker) lets a run killed part-way resume at the step it was on. A
finished or failed run deletes its checkpoint; the next run starts fresh and replays from the
cache.

On success it prints `done: <run folder>` and lists `review.md` / `evaluation.md` if written.

**Prompt test: `ANNOTATE_HAND_MAP_SHAPE`.** The boxes prompt can quote two statistics of the
demo author's hand-drawn maps: how many boxes they have, and which roles nearly all of them
have. By default it quotes the roles and not the box count: an answer without one of those
roles is asked again once (`retries.reask`). The maps are an earlier reading, not a reference.
The permanent setting is `hand_map_shape` in `settings.yaml` (`box_count: false`,
`expected_roles: true` today; the 14 committed maps were made with both on). The environment
variable overrides it for one run:

| Value | Box count | Expected roles |
|---|---|---|
| `both` | quoted, re-ask when under the minimum | quoted, re-ask for a missing one |
| `box_count` | quoted, re-ask when under the minimum | not mentioned |
| `expected_roles` | not mentioned | quoted, re-ask for a missing one |
| `soft` | not mentioned | given as a checklist to look through, no re-ask |
| `none` | not mentioned | not mentioned |

A run that would be official is refused with the variable set
(`ANNOTATE_HAND_MAP_SHAPE changes the prompt for a test: add --tag <name>`), so a test never
replaces an article's official map:

```
docker compose run --rm -e ANNOTATE_HAND_MAP_SHAPE=soft pipeline annotate --url <url> --tag soft
```

Any value other than `expected_roles` changes the prompt, and so does changing `hand_map_shape`
in `settings.yaml`: saved answers no longer match, an article that already has a map is kept
unless `--rerun` is given, and a new article pays for new calls. `batch` refuses to start with
the variable set.

### `batch`

Runs `run` for each item, one after another, with one report.

| Argument / flag | Meaning |
|---|---|
| `items` (positional, any number) | URLs, `local://` addresses, doc keys, or text files listing them one per line (`#` starts a comment, also after ` #` on a line). A list file is looked for in the current directory, then the repository root (in the container: `/app/annotation`, then `/app`). Duplicates are run once; a URL with and without its last slash is one article. |
| `--pending` | Also every article in `<ws>/data/articles/` that has no map yet in `<ws>/annotation/articles/`. |
| `--limit N` | Run at most N; the rest are listed as not run. |
| `--budget USD` | Start no new article once this much has been spent on new model calls in this batch. Calls of articles that then failed count too; replays and calls with no price do not. Checked between articles, so the last one started can pass it. Ignored with `--dry-run`. |
| `--dry-run` | Download text and write records if needed, build each first prompt, call no model; report which articles would replay from the cache and a cost range for the rest. |
| `--rerun` | Replace existing maps when mapping again needs the model. Without it such an article is reported as `kept` and its map stays; that is not a failure. |

What a failure does:

| Failure | Status in the report | Batch |
|---|---|---|
| No parser for the site, text and record disagree, a step that fails its checks | `failed: ...` | goes on |
| The service refuses this one request: HTTP 400, 413 or 422 (too long, malformed) | `failed: ...` | goes on |
| The service itself: missing key, used-up credit or key budget, rate limit, network failure, any other HTTP error | `stopped: ...` | stops; the rest are `not run` |

After a stop, fix the cause (for a rate limit, wait) and run the same command again. It resumes
from the saved answers: finished calls are not paid for twice.

The estimate is a range, not a quote: first-prompt characters / `estimate.chars_per_token`,
times `estimate.tokens_in` and `tokens_out`, at `prices`. With no price for the model it says so
and gives no figure. Non-dry runs count cost as reported by OpenRouter, or tokens times `prices`
for the Claude API.

The report of a run states what was spent on new model calls, those of failed articles included.
It also flags articles mapped before the entity step read them (`entities_checked: no`): their
country and bloc tags were not checked against the places named in the text. Run
`docker compose run --rm ner entities`, then the same batch again. The rerun replays at no cost
and makes the check, also for an article in which the entity step found no entity.

### `ask`

```
docker compose run --rm pipeline ask "Will tariffs reduce the trade deficit?"
docker compose run --rm pipeline ask "Is the surplus understated?" --tag country/china --author setser
```

Retrieval. It prints the claims in the argument maps that bear on the question, grouped by
role (assumptions, mechanisms, evidence, conclusions, caveats ...), each with its node id,
author, date, cited paragraphs, the author's words where the map has an excerpt, and up to two
claims that limit or dispute it. It needs no key and calls no model: nothing is generated.

**Retrieval reads the `annotation.json` files, not Neo4j.** It searches the official map of
every article in the workspace and the committed maps (a workspace's map of an article wins).
Neo4j holds the same claims for browsing and Cypher; `ask` does not need it running.

| Flag | Meaning |
|---|---|
| `-n N`, `--per-section N` | claims shown per role group (default 3) |
| `--tag FACET/TERM` | only claims tagged with it, such as `country/china`; repeat to require several |
| `--author NAME` | only articles by an author whose name contains this |
| `--doc ID` | only this article (its doc key) |
| `--anyway` | show the nearest claims even when the maps hold little of the question |
| `--json` | the same result as JSON, with scores and matched words |

How it ranks: word overlap between the question and each claim (tf-idf, normalised by
length), raised when the claim carries a subject term the question names, and weighted by
role, so assumptions and mechanisms come before dated evidence. When the maps hold under a
quarter of the question's weight and the question names no subject term, it shows nothing
and says so. Limits: it matches words, not meaning, so a paraphrase with no shared word is
missed; the maps are model output not yet reviewed, and the output says so.

`scripts/ask.py` is the earlier version of this, over the hand-drawn maps only.

### `kb`

Puts the official run of every model-mapped article into `annotation/kb/data` and re-exports the
Obsidian vault. Writes versioned files, so it refuses to run when `KOL_WORKSPACE` is set (always
the case in Docker). The `run` step already does this for an official run when `KOL_WORKSPACE`
is unset, and skips it when it is set. Testers do not need it.

### `report`

Re-compares every official and experimental run of the demo articles that have a hand-drawn map
with that map and writes `<ws>/internal/annotation_experiments/openrouter/evaluation.md`. Prints
the path. The hand-drawn maps are one earlier reading, not a reference answer, so the figures are
agreement between two readings.

### `profile`

Prints, as JSON, what a hand-drawn map looks like (box counts, expected roles, role shares),
from the hand-drawn maps minus `held_out`. The completeness check and the prompts use it. Writes
nothing.

## `annotation/settings.yaml`

Paths in this file are relative to `annotation/`. The last column says whether a tester would
plausibly change the key.

| Key | Holds | Change? |
|---|---|---|
| `paths.repo` | repository root (parsers and extractors run from here) | no |
| `paths.extracted` | article text (`../internal/extracted`) | no; redirected by `KOL_WORKSPACE` |
| `paths.records` | metadata records (`../data/articles`) | no; redirected |
| `paths.kb` | the knowledge-base layout (`kb`: scripts, data, maps, vault) | no |
| `paths.ontology` | roles, relations, ID rules (`config/ontology.yaml`) | only to swap the vocabulary |
| `paths.articles` | official runs (`articles`) | no; redirected |
| `paths.experiments` | experiment runs and the cross-run report | no; redirected |
| `paths.cache` | model answers by request hash (`cache`) | no; a workspace writes its own and still reads this one |
| `paths.runs` | LangGraph checkpoints (`runs`) | no; not redirected |
| `parsers` | site → parser script, matched on the URL's host and its subdomains | **yes**, when adding a site whose parser exists or that you wrote ([own-documents.md](own-documents.md)) |
| `provider` | `openrouter` or `anthropic`; `ANNOTATE_PROVIDER` overrides it | **yes** (usually via `.env`) |
| `gateway.base_url`, `key_env`, `timeout_s` | the OpenAI-compatible service | **yes**, to use another such service |
| `gateway.extra_body` | sent with every OpenRouter call; part of every cache key | no: changing it invalidates every saved answer, for both providers |
| `anthropic.key_env`, `timeout_s` | the Claude API | rarely |
| `anthropic.models` | settings model name → Claude API model name | **yes**, when using another Claude model through the Claude API |
| `prices` | USD per million tokens, `{in, out}` per model | **yes**, to match your contract or a new model; used for Claude API costs and batch estimates |
| `estimate.chars_per_token`, `tokens_in`, `tokens_out` | batch estimate multipliers, from earlier runs | no (tuned to the demo corpus) |
| `models.boxes`, `models.links`, `models.facets` | the official model for each step | **yes**; a change makes runs with the new model official |
| `models.compare` | a list of models | no; no code reads it |
| `params.<step>` | `max_tokens`, `reasoning_effort` per step | rarely; part of the cache key. The Claude API accepts only these two keys |
| `retries.format` | fix rounds before a step stops for a person | no (tuned) |
| `retries.reask` | targeted re-asks when the completeness check finds a gap | no (tuned) |
| `completeness.expect_share` | share of hand-drawn maps a role must appear in to be expected | no (tuned to the demo corpus) |
| `hand_map_shape.box_count`, `hand_map_shape.expected_roles` | which statistics of the hand-drawn maps the boxes prompt quotes and re-asks for: `box_count` is `true` or `false`; `expected_roles` is `true`, `false` or `soft` (a checklist, no re-ask). See [`run`](#run) | only on purpose: any change alters the prompt of every article, so no saved answer replays. For a test use `ANNOTATE_HAND_MAP_SHAPE` with `--tag` |
| `example_articles` | hand-drawn maps shown to the model as worked examples; the first is also the links-prompt example | no (demo corpus) |
| `held_out` | maps excluded from prompt tuning and from `profile`, scored only at the end | no (demo corpus) |
| `meaning.enabled`, `model`, `revision`, `threshold` | cross-encoder meaning check in the evaluation of hand-mapped articles | no. Skipped silently when its packages are missing, which is the case in both images |

## Workspace

`KOL_WORKSPACE` names the folder that receives everything a run writes, in the repository's own
layout. It must be a folder under `workspace/`, given from the repository root with forward
slashes, such as `workspace/mine`. Anything else (`workspace` itself, another folder of the
repository, a path outside it) stops with
`KOL_WORKSPACE=...: name a folder under workspace/, such as workspace/mine`. `workspace/` is
gitignored. In Docker the default is `workspace/default`. Delete the folder to start empty; use
another name to keep two sets of runs apart (they also never share a resume checkpoint). Set it in
`.env`, or for one command with `docker compose run --rm -e KOL_WORKSPACE=workspace/mine pipeline ...`.

```text
<ws>/
  internal/extracted/                article text, one .md per article, and _manifest.csv
  internal/.cache_html/              downloaded pages, so a re-parse is offline
  internal/wikidata_cache/           identifiers.py answers
  internal/annotation_experiments/openrouter/   experiment runs, evaluation.md from `report`
  data/articles/                     metadata records (<id>.json)
  data/entities/                     mentions/, articles/, registry.json, identifiers.json
  annotation/articles/<doc>/<model>/ official runs
  annotation/cache/                  new model answers
  batches/                           batch reports
```

Still read from the repository, whatever the workspace:

| What | Where |
|---|---|
| committed model answers (read after the workspace's own) | `annotation/cache/` |
| knowledge base: `source_urls.yaml`, facet vocabulary `facets.yaml`, `link_passages.py`, hand-drawn maps and their tables | `annotation/kb/` |
| ontology | `annotation/config/ontology.yaml` |
| settings | `annotation/settings.yaml` |
| role hierarchy and facet list for the graph | `scripts/schema_map.yaml`, `scripts/facets.yaml` |
| entity places and overrides | `scripts/entity_places.yaml`, `scripts/entity_overrides.yaml` |
| NER model | `internal/ner_metadata/models_kaggle/models/<run>/` |
| CFR registry for `cfr.py --owner/--year/--all` | `scripts/sources_followthemoney.csv` |

Not redirected, but not versioned: LangGraph checkpoints (`annotation/runs/`) and the passage
linker's scratch folder (`annotation/kb/internal/`).

With a workspace set, a run never writes into `annotation/kb/` or the vault. A new workspace's
entity registry starts empty, without the committed registry's Wikidata links.

## Underlying scripts

All run from the repository root and honour `KOL_WORKSPACE` for their default input and output
folders. In Docker, prefix with `kol` (e.g. `kol python scripts/parsers/fed.py --help`). Every
parser writes to `<ws>/internal/extracted/` by default and accepts `--out DIR`.

### Parsers (`scripts/parsers/`)

| Script | Source | Flags |
|---|---|---|
| `cfr.py` | cfr.org articles | `--url URL`; `--owner NAME`, `--year YYYY` (both repeatable) and `--all` select from `scripts/sources_followthemoney.csv`; `--no-cache`; `--out` |
| `fed.py` | federalreserve.gov speeches | `--url URL` (repeatable); `--index CSV` writes the list of all speeches and stops; `--no-cache`; `--check`; `--out` |
| `jwmason.py` | jwmason.org posts | `--url URL` (repeatable); `--index CSV`; `--owner`; `--no-cache`; `--check`; `--out` |
| `substack.py` | Substack posts, also on own domains | `--url URL` (required, repeatable); `--owner`; `--no-cache`; `--check`; `--out` |
| `local.py` | a folder of `.md`, `.txt`, `.pdf` files with an optional `manifest.csv` | `--input DIR` (required); `--init-manifest` writes a `manifest.csv` listing the files into the input folder if none exists, and stops; `--check`; `--out` |
| `pdf.py` | not a command: the PDF reader `local.py` calls for `.pdf` files (needs `pypdf`) | none |
| `bis.py` | BIS central bankers' speeches, from the yearly CSV zip | `--download YEAR` saves that year's zip and stops; `--zip FILE` (repeatable); `--url URL` (repeatable, filter); `--limit N`; `--check`; `--out` |
| `citadel.py` | Citadel Securities notes saved with a web clipper | `--clip FILE` (required, repeatable); `--check`; `--out` |
| `pozsar.py` | one publisher's PDF notes | `--input DIR` (required); `--source-index manifest.json`; `--check`; `--out` |

`--check` parses and reports and writes no file. `--no-cache` re-fetches pages. Only the sites in
`settings.yaml` `parsers` are used automatically by `annotate run --url`; the others are run by
hand, followed by `metadata.py`. `common.py` is the shared library, not a command.

### Extractors and entities

| Script | Does | Flags |
|---|---|---|
| `scripts/extractors/metadata.py` | text → metadata record, deterministic; folds in resolved entities when present | `--file FILE` (repeatable; default: every `*.md` in `--input`); `--input DIR` (default `<ws>/internal/extracted`); `--out DIR` (default `<ws>/data/articles`); `--check` |
| `scripts/ner_metadata/propose_entities.py` | runs the NER model over every record's paragraphs → `<ws>/data/entities/mentions/` (ner image) | `--model DIR` (default: the served model folder); `--force` re-runs up-to-date articles; `--runtime auto\|torch\|onnx` (default `auto`: ONNX when `model.onnx` is present; the image has no PyTorch) |
| `scripts/extractors/entities.py` | mentions → entities with stable ids → `<ws>/data/entities/registry.json` and `articles/` | `--check`; `--show ENTITY_ID` |
| `scripts/extractors/identifiers.py` | registry people and organizations → Wikidata ids; sends entity names only to Wikidata | `--check`; `--offline` (cache only; a miss is an error) |
| `scripts/ner_metadata/fetch_model.py` | downloads the served NER model, verifying each file's sha256; never overwrites a differing file | `--check` reports missing or different files (exit 1 if any) |

`kol entities` runs `propose_entities.py`, `entities.py`, `metadata.py`, in that order, and stops at
the first that fails. `identifiers.py` is not part of it. To add Wikidata links, run these three
after `kol entities`, in this order (the `pipeline` image is enough):

```
docker compose run --rm pipeline python scripts/extractors/identifiers.py
docker compose run --rm pipeline python scripts/extractors/entities.py
docker compose run --rm pipeline python scripts/extractors/metadata.py
```

`identifiers.py` reads the registry that `entities.py` wrote, and the second `entities.py` run
writes the links into the registry.

### Graph exporter

`scripts/exporters/neo4j_graph.py` loads `<ws>/data/articles/`, the text in
`<ws>/internal/extracted/`, and the official run of each article in `<ws>/annotation/articles/`
into Neo4j over its HTTP API. **Every run deletes everything in the database first**, including
data loaded by other means. After loading it compares the database counts with the files.

| Flag | Default | Meaning |
|---|---|---|
| `--url` | `NEO4J_HTTP_URL`, else `http://localhost:7474` | HTTP endpoint |
| `--user` | `NEO4J_USER`, else `neo4j` | |
| `--password` | `NEO4J_PASSWORD`, else the compose credential | |
| `--dry-run` | | build the batches, print the counts, send nothing |
| `--check` | | only compare database counts with the files |
| `--no-text` | | leave paragraph text out of the graph |
| `--wipe-remote` | | allow a load on a host other than localhost / 127.0.0.1 / ::1 (without it, such a load stops) |

The graph's structure is described in [outputs.md](outputs.md).

### Obsidian exporter

`scripts/exporters/obsidian_vault.py` reads the same files as the graph exporter and writes them
as Markdown notes: one per article, claim, subject term and entity. The folders `articles/`,
`claims/`, `subjects/`, `entities/` and the file `index.md` are deleted and rewritten on every
run. Anything else in the vault is kept, including `.obsidian/` and notes written by hand at the
top level. `.obsidian/graph.json` is written only when it does not exist yet.

| Flag | Default | Meaning |
|---|---|---|
| `--out DIR` | `<ws>/obsidian/`; without a workspace, `internal/obsidian/` | the vault folder (the repository's `obsidian/` is refused: it is the hand-drawn maps' vault) |
| `--dry-run` | | print the counts, write nothing |

The notes are described in [outputs.md](outputs.md#12-the-obsidian-vault).

## Running without Docker

The root `pyproject.toml` and `uv.lock` define the same environment the images use (Python 3.12
or later):

```
uv sync --frozen
uv sync --frozen --group ner
uv sync --frozen --group analysis
```

The first line installs the parsers, extractors, annotation (`annotation/` as the package
`annotate`), exporters and `pypdf`. `--group ner` adds onnxruntime, transformers and numpy for the
entity model. `--group analysis` adds numpy and scipy (`scripts/trace.py`).

Then run the same commands as `kol` does, from the repository root, e.g.
`uv run python -m annotate run --url <url>` or `uv run python scripts/parsers/local.py --input <dir>`.
The `annotate` package reads `annotation/settings.yaml` wherever it is started.

Differences from Docker:

- Nothing reads `.env`. Set `ANNOTATE_PROVIDER`, the key and `KOL_WORKSPACE` in your shell.
- **Set `KOL_WORKSPACE`** (e.g. `workspace/default`). Unset, runs write into the versioned
  folders (`internal/extracted/`, `data/articles/`, `annotation/articles/`, `annotation/cache/`),
  and an official run of a new article also rewrites `annotation/kb/data` and the vault.
- The Neo4j exporter talks to `http://localhost:7474` by default and needs no `--wipe-remote`.
- The Obsidian exporter writes to `internal/obsidian/` when no workspace is set.
- The meaning check (`settings.yaml` `meaning`) needs the `meaning` extra of
  `annotation/pyproject.toml` (sentence-transformers, torch), which the root project does not
  install. Without it the check is skipped.

## Exit codes and reports

| Command | 0 | Non-zero |
|---|---|---|
| `kol annotate` / `annotate run` | run finished (`review.md` may still list items to check) | 1: the model service failed, a step failed its checks, no parser for the site, text and record disagree, or a parser error |
| `kol batch` / `annotate batch` | every article done (or would run/replay, with `--dry-run`); articles not run because of `--limit`/`--budget` do not count as failures | 1: any article failed or the service stopped the batch; also when there is nothing to do, a named list file does not exist, or `KOL_WORKSPACE` is refused |
| `kol smoke` | install works | 1: as `annotate` |
| `kol ingest` | every file written (with `--check`: every file would be written; with `--init-manifest`: the manifest was written) | 1: `local.py` refused at least one file (without `--check` the others are still written and get records), or a manifest already exists for `--init-manifest`; 2: no folder given, or `metadata.py` found no input |
| `kol entities` | all three steps ran | the failing step's code; stops at the first failure (1 in the `pipeline` image, with no model, or with no records) |
| `kol ner-model` / `fetch_model.py` | all files present and matching | 1: with `--check`, files missing or different; without, a download or hash failure |
| `kol graph` / `neo4j_graph.py` | loaded, counts match (or `--dry-run`) | 1: database counts differ from the files, or a remote URL without `--wipe-remote` |
| `kol obsidian` / `obsidian_vault.py` | vault written (or `--dry-run`) | 1: no article record in the workspace, or `--out` names the repository's `obsidian/` |
| parsers | every requested page written | 1: at least one page failed |

**Batch report:** `<ws>/batches/<UTC timestamp>.md` and `.json` for a run,
`<UTC timestamp>_estimate.md` / `.json` for `--dry-run`. Without a workspace: `internal/batches/`.
The path is printed at the end of the run. The Markdown holds a summary (articles, failed, not run,
dollars spent or the estimated range) and one row per article; the JSON holds the same rows.

## Glossary: the four ids

Four ids appear in the commands, the files and the graph. [outputs.md](outputs.md) shows each in
place.

| Id | Example | What it is | Where you meet it |
|---|---|---|---|
| **Record id** | `chinas-imaginary-trade-data` | The source's own slug for one article. For a local file: the manifest's `doc_id`, else the file name in lower case with `-` for other characters. | `doc_id:` in the extracted text; the file name `data/articles/<record id>.json`; the key of an `Article` node in Neo4j and the first part of every `Paragraph` and `Claim` key; citations (`<record id>#p27[0:124]`); `local://<batch>/<record id>`. |
| **Doc key** (also written doc ID) | `setser_aug_14_24` | The knowledge-base key of one article. For the demo articles it is listed in `annotation/kb/scripts/source_urls.yaml`. For any other article it is `<last word of the first author's name, lower case>_<published date>_<record id>`, for example `fishman_2026-05-19_did-li-keqiang-really-say-600-million`; with no author and no date, `author__<record id>`. | `--doc`; items of a batch list; the run folder `annotation/articles/<doc key>/`; `article.id` in `annotation.json`; `kb_doc` in Neo4j; the `doc` column of a batch report. |
| **Node id** | `n001` | One claim within an article, numbered in the order the model returned the claims. | `nodes[].id` and `edges[].from` / `to` in `annotation.json`; `node_id` on a `Claim` in Neo4j, whose key is `<record id>#n001`. |
| **Legacy id** (slot id) | `K`, `P1`, `E2` | The same claim named by its role, in the style of the hand-drawn maps: a fixed id per role (`Q`, `K`, `QF`) or a group letter with a counter (`P1`, `E2`). | `review.md`; `boxes.json` and `links.json`; `legacy_id` in `annotation.json` and Neo4j. |

Two names to keep apart: the `doc_id` column of `manifest.csv` and the `doc_id:` line of an
extracted text file hold the **record id**, not the doc key. The annotation's
`article.metadata_extension.source_record` gives the record id for a doc key.
