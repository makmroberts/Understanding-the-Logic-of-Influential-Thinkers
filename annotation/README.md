# Annotation step

Turns one article into an argument map: boxes (one per move in the argument, each with a role,
a level and the paragraphs it cites), typed links between the boxes, and subject tags. A model
makes the judgements; scripts number, check, save and export. The result is one
`annotation.json` per article, which the Neo4j loader reads. Every box cites its paragraphs,
and an excerpt is kept only when it is found word for word in the article.

For every command and setting see [docs/commands.md](../docs/commands.md); for the files a run
writes see [docs/outputs.md](../docs/outputs.md). The dated record of how the step was tuned is
in [docs/notebook/annotation.md](../docs/notebook/annotation.md). Paths below are relative to
`annotation/`.

## Steps

A LangGraph state graph (`src/annotate/pipeline.py`). Each step writes its file before the next
starts.

| Step | Does | Writes |
|---|---|---|
| fetch | Gets the article text (downloading with the parser for its site if needed) and its metadata record. Stops if the text does not hash to the record's `content_hash`. | text, record |
| boxes | Model: the argument's moves, with role, claim, excerpt, cited paragraphs and a reason. Script: IDs, levels, excerpt placement by character. | `boxes.json` |
| links | Model: typed links between the boxes. Script: signs, removal of self-links and duplicates. | `links.json` |
| facets | Model: subject tags from the closed vocabulary in `kb/scripts/facets.yaml`, validated and repaired by `kb/scripts/label_facets.py`. | `facets.json` |
| save | Builds the record, pins each cited paragraph's hash, runs the passage linker as a second opinion, checks place tags against the article's entities. | `annotation.json`, `review.md` if needed |
| kb | Official run of an article without a hand-drawn map, no workspace set: adds it to `kb/data` and re-exports the vault. Otherwise does nothing. | `kb/data`, `kb/obsidian` |
| evaluate | Only for an article that has a hand-drawn map: compares the two. | `evaluation.md` |

Every model call, saved or new, is logged in the run's `calls.jsonl`.

## Checks

A check has one of three outcomes. Nothing in `review.md` is changed automatically.

| Outcome | Boxes | Links | Facets |
|---|---|---|---|
| **Sent back to the model** with the problems listed, at most `retries.format` rounds | answer does not match the schema; an excerpt is not word for word in any paragraph; a box cites no paragraph or has an empty claim | answer does not match the schema | answer is not valid JSON |
| **Re-asked** once (`retries.reask`), and "the article makes no such move" is a valid answer | an expected role is missing (and, only with `hand_map_shape.box_count` on, fewer boxes than any hand-drawn map has) | a box takes part in no link (roles in `linked_exempt` excepted) | none |
| **Listed in `review.md`** for a person | a figure or name in a claim that occurs nowhere in the article | a relation joining two levels it never joins in the hand-drawn maps; two relations given for the same pair | whatever the labeller's validation and repairs report |

Self-links and second links between the same two boxes are dropped and listed in `links.json`.
The save step adds three kinds of review item: a paragraph the passage linker anchors to a box
that the box does not cite; an excerpt that cannot be placed by character; a country or bloc
tag whose entity was not found in the article (only when the entity step has read it). A step
with no usable answer after the fix rounds stops the run; problems left on a usable answer go
to `review.md`.

## Ontology and settings

`config/ontology.yaml` is the fixed vocabulary: roles (with level, ID rule, definition, boundary
and guidance), level order, relations (with sign and the level pairs each joins), the roles
exempt from the unlinked check, and the granularity rules. The code reads all of it from the
file, so another vocabulary is another file: point `paths.ontology` in `settings.yaml` at it.
Each `annotation.json` records the ontology ID and version it was made with.

Also in `settings.yaml`:

| Key | Sets |
|---|---|
| `provider` | `openrouter` or `anthropic` |
| `gateway`, `anthropic` | each service's address, key variable and timeout; `anthropic.models` maps a model name to its Claude API name |
| `models` | the model for each of boxes, links and facets; these define the official run |
| `params` | `max_tokens` and `reasoning_effort` per step |
| `retries` | `format` (fix rounds) and `reask` (targeted re-asks) |
| `prices`, `estimate` | USD per million tokens, and the multipliers behind the batch cost estimate |
| `hand_map_shape` | whether the boxes prompt quotes the hand-drawn maps' box count and common roles, and whether a missing one is re-asked (`expected_roles`: `true`, `soft` or `false`) |
| `example_articles` | hand-drawn maps shown to the model as worked examples; never scored |
| `held_out` | articles left out of the profile and kept apart in the report |

It also holds `parsers` (which parser downloads an article, by site), `completeness` and
`meaning` (see Evaluation). `params`, the prompts, the schema and `gateway.extra_body` are part
of every cache key, so changing any of them means new model calls.

## Providers and keys

Two services answer: OpenRouter (key in `OPENROUTER_API_KEY`) or the Claude API (key in
`ANTHROPIC_API_KEY`). `provider` in `settings.yaml` chooses, and the environment variable
`ANNOTATE_PROVIDER` overrides it. Keys are read from environment variables only. In Docker,
compose passes them from the `.env` file at the repository root (copy `.env.example`). Outside
Docker nothing reads `.env`: set the variables in the shell. Keys are never committed.

Only the chosen provider's key is needed, and only when a call is not already saved. There is no
automatic fallback to another model or service: a refusal, a missing key or used-up credit stops
the run with a message. With `anthropic`, a model must be listed under `anthropic.models`, and
cost is computed from `prices`.

## Cache, official runs and experiments

Every answer is saved under a hash of the model, messages, schema, step parameters,
`gateway.extra_body` and repeat index. The provider is not in the hash, so both services share
the saved answers. Asking the same question again returns the saved answer: no call, no key, no
cost, the same text. This is what "replay at no cost" means. The answers of the committed runs
are in `cache/`. Failed calls are not saved.

A run cut off part-way (sleep, kill) resumes at the step it was on, from a checkpoint in `runs/`.
A run that stopped on an error starts afresh, and its finished steps replay.

| | Official run | Experiment run |
|---|---|---|
| Is | the models in `settings.yaml`, no other flag | any of `--model` (another model), `--repeat N`, `--oracle`, `--tag NAME` |
| Folder | `articles/<doc>/<model>/` | `../internal/annotation_experiments/openrouter/<doc>/<run>/` |
| Run name | model name after the last `/` | that, plus `_<tag>`, `_oracle`, `_r<N>` |
| Loaded into Neo4j | yes | no |

`--repeat N` asks the same questions again under a separate cache key. `--oracle` runs links and
facets on the hand-drawn boxes, and needs an article that has a hand-drawn map. `--tag` names a
prompt or settings variant under test. The test override `ANNOTATE_HAND_MAP_SHAPE` is refused
without `--tag`.

## Workspace

With `KOL_WORKSPACE=workspace/<name>`, everything a run writes goes under that folder, in the
repository's own layout: text, records, official runs, experiments, new saved answers and batch
reports. No versioned file is touched. The folder must be under `workspace/`, which git ignores;
any other value stops with a message. Committed answers in `cache/` are still read.
`annotate kb` is refused while it is set, and the kb step of a run is skipped. Docker sets it to
`workspace/default`. Unset, a run writes into the versioned folders.

## Commands

`python -m annotate <subcommand>`:

| Subcommand | Does |
|---|---|
| `run --doc ID` or `run --url URL` | Maps one article. Optional: `--model NAME`, `--repeat N`, `--oracle`, `--tag NAME`, `--rerun`. An article that already has an official map is re-built from its saved answers only; if that would need the model, the run stops and the map is kept unless `--rerun` is given. |
| `batch [items...]` | Maps many, one after another, with the official models, and writes one report. Items are URLs, `local://` addresses, doc IDs, or text files listing them one per line. `--pending` adds every article that has a record and no map. `--limit N` stops after N articles. `--budget USD` starts no new article once that much is spent. `--dry-run` calls no model and reports which articles would replay and a cost range for the rest. `--rerun` replaces existing maps. |
| `ask "question"` | Retrieval: the claims in the official maps that bear on the question, by role, each with its citation. Reads the `annotation.json` files (a workspace's and the committed ones), not Neo4j; no model, nothing generated. `--tag FACET/TERM`, `--author NAME`, `--doc ID`, `-n N`, `--anyway`, `--json`. |
| `kb` | Rewrites the model-mapped rows of `kb/data` from the official runs and re-exports the vault. |
| `report` | Re-scores every run of the articles that have a hand-drawn map; writes `evaluation.md` in the experiments folder. |
| `profile` | Prints the box counts and common roles of the hand-drawn maps, as used by the completeness check. |

In a batch, an article that fails is recorded and the batch goes on; a failure of the model
service stops it, and the same command continues from the saved answers. The report goes to
`<workspace>/batches/`, or `../internal/batches/` without a workspace.

## Evaluation

Some articles also have an earlier hand-drawn map. For those, `run` writes `evaluation.md`:
which boxes pair up (same level, and a shared paragraph or the only box of that role), and how
far links and tags agree on the paired boxes. `report` does the same across runs.

The hand-drawn maps are an earlier reading of the same articles by a person. They are not ground
truth, gold, a target or a reference. The comparison shows agreement between two readings, not
correctness. Whether a box is right is checked against the article, through its citation.

The optional meaning check (`meaning` in `settings.yaml`) scores whether two paired boxes say the
same thing, with a local cross-encoder at a pinned revision. It needs `pip install -e ".[meaning]"`
and is skipped when those packages are absent, as in the Docker images.

## Running

In Docker, from the repository root (see [docs/quickstart.md](../docs/quickstart.md)):

```bash
docker compose build pipeline
docker compose run --rm pipeline smoke                      # no key: one article, saved answers
docker compose run --rm pipeline annotate --url <url>       # one article; takes the run flags
docker compose run --rm pipeline batch urls.txt --pending --dry-run
docker compose run --rm pipeline batch urls.txt --limit 5 --budget 2
```

Directly, with Python 3.12 or later. From the repository root, `uv sync --frozen` installs this
package (editable) with the rest of the pipeline. Then, with that environment active:

```bash
cd annotation
python -m annotate run --url https://www.cfr.org/articles/<slug>
python -m annotate run --doc setser_aug_14_24 --repeat 1      # an experiment run
python -m annotate batch urls.txt --pending --dry-run
python -m annotate report
```

`pip install -e .` in this folder installs the package alone. Set `KOL_WORKSPACE` first unless
the run is meant to write the versioned folders.

## Known limits

- Roles are the least stable judgement: the same content can sit under different roles in two
  readings of one article.
- The 14 committed maps were made when the prompt also quoted the hand-drawn maps' box
  count; it no longer does. They are kept as they are; `--rerun` re-maps one.
- Hidden assumptions tend to be nearly stated premises, not the deeper unstated one.
- The box's `reason` is in `annotation.json` only; `kb/data/nodes.csv` has no column for it.
  `genre`, `shape` and `topics` stay empty in `documents.csv` for model-mapped articles.
- The passage linker weighs a word by its rarity across the article texts on the machine, so
  its review notes can differ slightly between machines. The map itself does not.
- The meaning check's threshold was set on pairs labelled by models, not yet by a person.
- When the ontology version changes, model-mapped articles must be re-run, or `kb/` mixes versions.
- Windows refuses paths over 260 characters and article IDs are long. If a path fails, enable
  long paths or clone into a shorter folder.
