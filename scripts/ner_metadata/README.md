# Entity recognition for metadata

This step finds the people, organizations and places named in an article's body and
adds them to the article's metadata record. A fine-tuned token-classification model
proposes the names; everything after the model is deterministic.

```
parser -> text -> metadata record -> entities (this step) -> annotation -> annotation.json -> Neo4j
```

## What it produces

| type | covers | identifier |
|---|---|---|
| person | named individuals; a bare surname counts | Wikidata id, when linked |
| organization | government bodies, international organizations, firms, outlets, research institutes | Wikidata id, when linked |
| place | countries, territories, cities, groupings of economies | ISO 3166-1 alpha-2, for countries in `scripts/entity_places.yaml` |

The model also has a `source` label (named reports, datasets, indices). Its output for
that label is discarded, because no fine-tuned model recalls it. Cited sources come
from the citation step instead. Events, policies, currencies and concepts are left to
annotation. Footnotes are not read.

Identifiers live in the entity registry, not in the article record. Places in the
places table carry their ISO code. People and organizations get a Wikidata id only
when `scripts/extractors/identifiers.py` has been run; a link also lists the LEI and
ISNI that Wikidata holds for the item, when it holds any. Other entities have no
identifier.

## The three steps

| step | script | reads | writes |
|---|---|---|---|
| propose | `scripts/ner_metadata/propose_entities.py` | article records and their source text | `data/entities/mentions/<id>.json`: name, type, paragraph, offsets, score |
| resolve | `scripts/extractors/entities.py` | mentions, the registry, `scripts/entity_places.yaml`, `scripts/entity_overrides.yaml` | `data/entities/registry.json`, `data/entities/articles/<id>.json` |
| record | `scripts/extractors/metadata.py` | the resolved entities | `extensions.entities` in `data/articles/<id>.json` |

Only the first step runs a model. The second gives each name a stable entity id and
matches it to entities already known. The third copies the result into the record.

**Model output reaches the record without a review step.** Each such entry is marked
`"role": "mentioned"`, `"source": "model"`, and carries the model's run name, the
written forms, the paragraph offsets, the best score and any flags. The author and
publisher entries in the same list come from the page structure, not the model.

Corrections are made by hand in `scripts/entity_overrides.yaml` (reject, retype, alias,
merge, set). They always win over the model and over Wikidata links.

Flags mark entries to check and never drop anything: `ambiguous` (the name matches two
known entities, so the entity id is null), `surname_only`, and `low_confidence` (best
score below 0.6). The record gets `entities_stale` when a paragraph changed after the
model read it; that paragraph's mentions are left out until the step runs again.

## Running it

Commands run from the repository root, in the repo's uv environment with the `ner`
dependency group (`uv sync --frozen --group ner`), or in the `ner` Docker image
(`docker compose build ner`).

Get the model once. It is not in the repository (about 710 MB). Each file is checked
against the sha256 in `served_model.json`.

```bash
python scripts/ner_metadata/fetch_model.py            # download what is missing
python scripts/ner_metadata/fetch_model.py --check    # only compare what is on disk
docker compose run --rm ner ner-model                 # the same, in Docker
```

Run the step. Article records must exist first (`scripts/extractors/metadata.py`).

```bash
python scripts/ner_metadata/propose_entities.py       # add --force to re-read every article
python scripts/extractors/entities.py                 # --check reports and writes nothing
python scripts/extractors/metadata.py
docker compose run --rm ner entities                  # all three, in Docker
```

An article is skipped when its paragraphs and the model are unchanged. In Docker,
arguments after `entities` go to `propose_entities.py` (`--force`, `--model`,
`--runtime`). To add Wikidata links, run `python scripts/extractors/identifiers.py`,
then `entities.py` again; this sends entity names, never article text, to Wikidata,
and is not part of `entities` in Docker.

**Runtimes.** `--runtime auto` (the default) uses ONNX Runtime when the model folder
has `model.onnx`, and PyTorch otherwise. The downloaded model is the ONNX file, and the
`ner` group and image have no PyTorch. `export_onnx.py` writes `model.onnx` from a
trained model's `model.safetensors`; it needs `requirements.txt` from this folder.

**Where output goes.** Under `data/entities/` and `data/articles/` in the repository.
When `KOL_WORKSPACE` is set, as it is in Docker, under that folder instead (for example
`workspace/default/data/entities/`). The model always stays in
`internal/ner_metadata/models_kaggle/models/<run>/`.

## Files

Used by the step:

| file | what it is |
|---|---|
| `propose_entities.py` | runs the served model over every article record and writes the mentions |
| `predict.py` | word splitting, sliding windows and span decoding; also predicts over the test sets |
| `runtime.py` | loads a model on ONNX Runtime or PyTorch |
| `corpus.py` | the one reader of body paragraphs, shared by labelling and prediction |
| `fetch_model.py` | downloads the served model and checks each file's hash |
| `served_model.json` | the served model: name, download source, files with sizes and hashes |
| `export_onnx.py` | writes and checks `model.onnx` for a trained model |

Used to build and evaluate the model:

| file | what it is |
|---|---|
| `GUIDELINE.md` | the annotation guideline: what to label, the types, span rules, decisions |
| `train_bert.py` | fine-tunes BERT or EconBERTa (`--run a\|b\|c`, `--base`, `--seed`) |
| `kaggle/` | the notebooks that trained the GPU models; see `kaggle/README.md` |
| `score.py`, `error_analysis.py` | scores per mention and per article; errors sorted by cause |
| `results_table.py`, `plots.py` | the results table and figures, from the score files |
| `wordlist_baseline.py`, `spacy_predict.py`, `gliner_predict.py`, `llm_baseline.py` | the baselines |
| `review.py`, `agreement_sample.py`, `doccano_pull.py` | labelling: compare two labellings, the second annotator's sample, read labels from doccano |
| `dataset_extraction.py`, `finer_ord_sample.py`, `finer-ord-analysis.ipynb` | download and checks of the FiNER-ORD dataset |
| `source_kinds.yaml` | hand-kept list of what kind each labelled source is, for scoring |
| `requirements.txt` | pinned dependencies for training, baselines and the ONNX export |

Labels, predictions and scores contain article text, so they stay in the gitignored
`internal/ner_metadata/`.

## The model

The served model is `run_c_plus_source_posts_econberta_s2`: EconBERTa
(`worldbank/econberta`) fine-tuned for token classification. Training data is
FiNER-ORD (financial news, with indices and data products masked) plus hand-checked
labels on this project's own articles, following `GUIDELINE.md`. It was trained on a
Kaggle GPU (`kaggle/README.md`).

It was evaluated on nine test sets it never saw: two of the same author as the
training articles, five of other authors, and two of central-bank speeches. Scores are
strict (exact span and type) per mention, and per article as the set of distinct
names, with bootstrap intervals over articles. Baselines were a word list, spaCy,
GLiNER zero-shot, a prompted LLM and fine-tuned BERT. The base model was chosen on
held-out recall and the seed on validation F1. The numbers are in
`docs/notebook/ner_metadata.md`.

## Known limits

- `source` is not produced. Fine-tuned recall on it is between 0.00 and 0.02.
- Nothing is reviewed before it reaches the record. The flags and
  `scripts/entity_overrides.yaml` are the check.
- Identifiers are partial: many people and organizations have no Wikidata link, and
  groupings and places the model adds have no code. A fresh workspace starts with an
  empty registry and no Wikidata links.
- The test sets are small (2 to 8 articles each), so intervals are wide.
- Every test set's labels include a model-assisted pass. The model-free check is one
  second annotator on 120 paragraphs.
- The model is about 700 MB. An 8-bit quantized export changed its output and is not
  used.
- Training cannot be repeated from the repository alone: the labelled text is private.

The dated record of the experiments is in `docs/notebook/ner_metadata.md`.
