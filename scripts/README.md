# scripts

The command-line steps of the pipeline that sit outside the annotation package:
parsers that turn a source into the shared text format, extractors that turn that
text into a metadata record with entities, and the exporter that loads records and
annotation JSON into Neo4j. The folder also holds the scripts of the earlier
hand-drawn-map demo, which read `mermaid_code/*.mmd`. The model step itself is in
`annotation/`.

Commands are written as `python scripts/...` and run from the repository root, in
the repo's uv environment (`uv sync --frozen`, then `uv run python scripts/...`) or
in the Docker image (`kol python scripts/...`).

## What is here

| Path | What it does |
|---|---|
| `parsers/` | One parser per source, over the shared `common.py`. Each writes the same text format to `internal/extracted/`. |
| `extractors/metadata.py` | Text to metadata record (`data/articles/<id>.json`). Deterministic, no model. |
| `extractors/entities.py` | Entity mentions to entities with stable ids (`data/entities/`). No model. |
| `extractors/identifiers.py` | Wikidata ids for the people and organizations in the entity registry. |
| `ner_metadata/` | The entity (NER) model: `propose_entities.py` and `fetch_model.py` serve it; the rest is training, baselines and scoring. See `ner_metadata/README.md`. |
| `exporters/neo4j_graph.py` | Loads records, paragraphs, entities and the model's argument maps into Neo4j. `neo4j_queries.cypher` has example queries. |
| `exporters/obsidian_vault.py` | Writes the same files as an Obsidian vault in `<workspace>/obsidian/` (`internal/obsidian/` without a workspace); never touches the hand-drawn maps' `obsidian/`. |
| `entity_overrides.yaml`, `entity_places.yaml` | A person's corrections to the entities; the table of countries and named groupings. |
| `facets.yaml`, `schema_map.yaml` | The subject vocabulary and the role hierarchy. Read by both the current pipeline and the earlier demo. |
| `sources_followthemoney.csv` | Registry of the CFR articles that `parsers/cfr.py --all`, `--owner` and `--year` select from. |
| `parse_maps.py` and the other top-level `.py` files | The earlier hand-drawn-map demo. See "Earlier demo" below. |

Parsers: `cfr.py` (cfr.org articles), `substack.py` (Substack posts), `fed.py`
(Federal Reserve Board speeches), `jwmason.py` (jwmason.org posts), `bis.py` (BIS
central bankers' speeches, from the yearly CSV zip), `citadel.py` (Citadel
Securities notes saved with a web clipper), `pozsar.py` (one publisher's PDF notes),
`local.py` (a folder of `.md`, `.txt` and `.pdf` files) and `pdf.py` (the PDF reader
`local.py` calls; not a command).

## Running the current pipeline

```bash
# 1. source -> text (internal/extracted/*.md)
python scripts/parsers/cfr.py --url https://www.cfr.org/articles/<slug>
python scripts/parsers/cfr.py --all                    # every article in the registry
python scripts/parsers/fed.py --url <url>                # substack.py and jwmason.py take the same flag
python scripts/parsers/local.py --input <folder>       # your own .md/.txt/.pdf files

# 2. text -> metadata record (data/articles/<id>.json)
python scripts/extractors/metadata.py

# 3. entities (needs `uv sync --frozen --group ner`, or the `ner` Docker image)
python scripts/ner_metadata/fetch_model.py             # download the model once, about 710 MB
python scripts/ner_metadata/propose_entities.py        # model -> data/entities/mentions/
python scripts/extractors/entities.py                  # mentions -> registry and per-article entities
python scripts/extractors/metadata.py                  # fold the entities into the records
python scripts/extractors/identifiers.py               # optional: Wikidata ids (sends entity names only);
                                                       # then run entities.py and metadata.py again

# 4. graph
docker compose up -d
python scripts/exporters/neo4j_graph.py                # rebuild, then compare counts with the files
python scripts/exporters/neo4j_graph.py --check        # counts only
python scripts/exporters/obsidian_vault.py             # the same files as an Obsidian vault
```

The annotation step (`python -m annotate run`, in `annotation/`) runs before step 4 and
writes one `annotation.json` per article: the pipeline's current output, which the graph shows.

Things to know before running:

- `metadata.py` and every parser except `cfr.py` take `--check` (report, write nothing).
- `neo4j_graph.py` deletes everything in the database before each load, and refuses a
  database on another machine without `--wipe-remote`. `--dry-run` sends nothing.
- Set `KOL_WORKSPACE` (for example `workspace/default`) to keep what a run writes
  under one folder. Unset, the steps write into the versioned folders.
- Article text lives in `internal/`, which is not versioned. A fresh clone has
  records and no text until a parser has run.

## Earlier demo: the hand-drawn maps

These scripts belong to the first demo, in which articles were mapped by hand as Mermaid
flowcharts (`mermaid_code/*.mmd`). They still run, and the current pipeline does not depend
on them; new code must not. `parse_maps.py` runs first; the rest read `data/`.

```bash
python scripts/parse_maps.py                 # maps -> data/graph.json, nodes.csv, edges.csv, review.md
python scripts/label_facets.py --report      # subject tags (data/node_facets.csv): distribution audit
python scripts/graph_indices.py              # signed edges and graph indices
python scripts/link_passages.py              # claim -> paragraph (data/node_passages.csv)
python scripts/export_obsidian.py            # Obsidian vault in obsidian/
python scripts/export_canvas.py              # one Obsidian canvas per article
python scripts/export_compare.py             # hand-drawn map next to the model's map, as canvases
python scripts/build_viewer.py --open        # standalone viewer/index.html
python scripts/export_neo4j.py               # data/neo4j/ (load.cypher and CSVs)
python scripts/export_assumptions.py         # data/assumptions.csv and .json
python scripts/export_aif.py                 # data/aif/ (Argument Interchange Format)
python scripts/export_citations.py           # what each article cites
```

Checks and lookups:

```bash
python scripts/trace.py --audit                      # provenance coverage
python scripts/trace.py setser_aug_14_24#P2          # one claim, full chain
python scripts/link_passages.py --show setser_aug_14_24#RC
python scripts/label_facets.py --eval                # score against the question fixtures
python scripts/export_aif.py --check                 # conformance only
python scripts/review_passages.py --status           # passage review progress (--worksheet, --apply)
python scripts/agreement.py --selftest               # the agreement arithmetic
python scripts/verify_urls.py                        # open each mapped URL and check it is the article
python scripts/worked_example.py --list              # articles a walkthrough can be written for
python scripts/ask.py "Will tariffs reduce the trade deficit?"     # retrieve his reasoning, cited
python scripts/graph_prefs.py                        # restore the vault's graph colours (Obsidian closed)
```

`label_facets.py` without flags calls the Claude API; `--import-json FILE` takes the same
payload from a file and needs no key. `ask.py` retrieves claims and never generates an answer.

## Hand-maintained files

Code reads these and never rewrites them. Where a person has made a decision, code
may propose a change and a person applies it.

| File | Holds |
|---|---|
| `schema_map.yaml` | The role hierarchy and the normalization of the vocabulary the maps use. |
| `facets.yaml` | The closed subject vocabulary. A copy is in `annotation/kb/scripts/`; keep the two the same. |
| `competency_questions.yaml` | The question shapes that govern `facets.yaml`: a term is admitted only when a question needs it. `competency_questions.v1.yaml` and `competency_questions_derived.yaml` are an earlier and an alternative set. |
| `concepts.yaml` | The same claim argued in several articles. |
| `source_urls.yaml` | Article to published URL, with the evidence for each. |
| `passage_review.yaml` | A person's verdicts on candidate passage links. `review_passages.py --apply` creates it from the edited worksheet; none is recorded yet, so the file does not exist. |
| `entity_overrides.yaml` | A person's corrections to the entities. Every entry wins over the model and the matcher. |
| `worked_example_notes.yaml` | The hand-written part of the walkthrough `worked_example.py` builds. |

`mermaid_code/*.mmd` are hand-authored too and no script writes them.
`label_facets.py --force` relabels model rows only; rows marked `source: hand` stay.

## Known limits

- Parsing is regex-based and site-specific. When a site changes its markup the
  parser prints `WARNING: no body paragraphs matched` and writes no file.
- `parsers/cfr.py` reads authors from the page's structured data, which omits co-authors
  from outside CFR. Figure titles come from image filenames; some are placeholders.
- `parsers/pdf.py` uses no layout model and no OCR. It refuses scans and encrypted
  files, and it can merge paragraphs or keep title-page lines as paragraphs.
- `parsers/local.py` reads an affiliation after a comma in a by-line as a second
  author, and does not take a plain first line of a `.txt` as the title.
- The entity model runs in the `ner` image or with the `ner` dependency group, not in the
  pipeline image, so the order of entity step and annotation is reported, not enforced.
- A new workspace's entity registry starts without the committed registry's Wikidata
  links. Wikidata changes, so a run with an empty cache can give different links.
- `facets.yaml` is an international-macroeconomics vocabulary. Content outside it
  gets the nearest term or none.
- Earlier demo: `ask.py` ranks by word overlap over the hand-drawn maps and does not use the
  subject tags. Retrieval over the model's maps is `python -m annotate ask` (`kol ask`), which
  reads the annotation JSON files.
  `concepts.yaml` covers a small share of the claims. `link_passages.py` rewrites
  `data/node_passages.csv` from the local article text, so do not run it without
  every article's text in `internal/extracted/`.

## Where to go next

- Running it in Docker: `docs/quickstart.md`, `docs/commands.md`, `docs/outputs.md`
  and, for your own documents, `docs/own-documents.md`.
- Adding a source: `scripts/parsers/README.md`.
- The dated record of what was tried and measured: `docs/notebook/scripts.md`.
