# Lab notebook: entity recognition for metadata

The dated record of the entity-recognition experiments: data, runs, scores, errors and
what was dropped. Entries are kept as written. The short reference for the step is
`scripts/ner_metadata/README.md`. Paths in entries are relative to
`scripts/ner_metadata/` unless they start with `scripts/`, `internal/` or `data/`.

Can a model find the people, organizations, places and data sources named in an
article well enough to fill the source record's `extensions.entities`?

## Scope

This is metadata extraction, done before any argument is mapped. It is a separate
step from entity annotation, whose draft scheme (`entity_types.yaml`, parked locally
in `internal/entities/`) is used once annotations are parsed and is not read here.

Four types, chosen because each is useful before any argument exists, can take one
identifier, is quick to check by hand, and means the same across authors:

| type         | covers                                                                              | identifier       |
| ------------ | ----------------------------------------------------------------------------------- | ---------------- |
| person       | named individuals                                                                   | ISNI (ISO 27729) |
| organization | government bodies, international organizations, firms, outlets, research institutes | LEI (ISO 17442)  |
| place        | countries, territories, cities, groupings of economies                              | ISO 3166         |
| source       | named reports, statistical releases, databases, indices                             | none             |

Events, policies, currencies, instruments and concepts are left to annotation.

The record's flow is fixed by the source record spec §6: a model proposes names to a
review queue, a person approves them into an entity list, and only approved names are
matched in text. Model output never goes straight into a record. That is why recall
is the primary metric: a reviewer can reject a wrong proposal but never sees a
missed one.

## Where it stands (2026-11-29)

The dated log under **Status** below has the detail and the reasons; this is the
summary. All numbers are in `internal/ner_metadata/scores/RESULTS.md`
(`results_table.py`), which leads with strict mention-level recall.

**Data.**

| role | data | gold |
|---|---|---|
| train | FiNER-ORD (financial news; person, organization, place; indices and data products masked) | published |
| train, ours | Setser batch 2, GMN (run B); plus Setser source-rich posts (run C) | Isaac, LLM pre-labels corrected by hand |
| validation | Setser batch 1 (runs B, C); FiNER-ORD validation (run A) | Isaac |
| test, by article | Setser random (5 articles), Setser source-rich (4) | Isaac from scratch, then a Claude review he decided |
| test, held-out author | GMN (3), Fishman (6), Citadel (2), Mason (6), Mason source-rich (8) | Opus and Sonnet, differences decided by Claude, checked by Isaac |
| test, held-out genre | BIS speeches (6), Fed speeches (6) | as for held-out authors |
| agreement sample | 120 paragraphs across the nine test sets | Sicheng, blind (F1 0.95 against the gold) |

**Methods, against the proposal.**

| proposal | done |
|---|---|
| word list | yes, from the training labels |
| spaCy transformer, labels mapped | yes, `en_core_web_trf` |
| GLiNER zero-shot | yes, plus a post-hoc source-subtype variant that failed its training check |
| Claude, prompted | yes, Opus 5.5 by batch |
| BERT fine-tuned | yes, runs A, B, C; run C with 3 seeds |
| FinBERT | no: uncased vocabulary, and capitalisation is most of the signal for names |
| EconBERTa | yes, runs A, B, C; run C with 3 seeds |
| CRF, BiLSTM-CRF | no ("if time allows") |
| evaluation | P/R/F1 strict, per type; article-level F1; bootstrap intervals over articles; error analysis by cause for every model |

**What the numbers say so far.** An off-the-shelf model (spaCy) already recalls about as
much as the fine-tuned ones; fine-tuning on our labels buys our conventions, which shows
as precision. Over three seeds each, EconBERTa's article-level F1 is above BERT's on
seven of nine sets, most on GMN, Citadel and BIS (about +0.04), and below it on Setser
random and Mason; the gaps are small against the bootstrap intervals.
`source` is the type every fine-tuned model fails on, and the one the two annotators
agree on least. Claude scores highest; every gold set has a Claude pass in it, but
against Sicheng's model-free labels its lead over the fine-tuned models holds (F1 0.93
against 0.87), so it is not an artefact of the gold. The annotators agree at F1 0.95.

**Served model**: `run_c_plus_source_posts_econberta_s2` (EconBERTa, run C, seed 2;
base chosen on held-out recall, seed on validation F1). The ten final GPU models are in
a private Kaggle dataset (`kaggle/README.md`).

**Open.** The write-up, which must state where the method moved from the proposal: four
types instead of five with demonyms out, test gold that is not "labelled from scratch by
both of us" (Sicheng's 120-paragraph sample is the model-free check), FinBERT dropped,
no CRF.

**Original plan (2026-11-23).** Course feedback (Prof. Rayn Sakaguchi) was to start with
one or two methods before building out the rest, so GLiNER and BERT came first, on
Setser alone, with the other baselines, encoders and test sets deferred until those had
numbers. They were added in that order; the log records each.

## FiNER-ORD against the guideline

Downloaded 2026-11-23 from Hugging Face (`gtfintechlab/finer-ord`) to
`internal/ner_metadata/text/finer-ord/`: one row per token; 135 train, 24 validation and
42 test documents. Label ids, read off the tokens: 0 O, 1/2 B/I-PER, 3/4 B/I-LOC,
5/6 B/I-ORG.

**Indices are mostly unlabelled, and not consistently.** Mentions of Nikkei, S&P,
Dow, FTSE, Nasdaq, Topix and similar: 105 in all, 58 O and 47 B-ORG. But 38 of the
B-ORG are one article (train doc 83) about Nikkei Inc. buying the FT, where Nikkei is
the company and ORG is right. Without it: 67 mentions, 58 O, 9 B-ORG. So "the S&P
500 was down 12 points" is O (train 62) while "the FTSE 100 trading at a lower level"
is B-ORG (train 20). Our guideline makes an index a source. Plan: mask index spans
(label -100) when fine-tuning on FiNER-ORD, so it teaches neither "source" nor "not an
entity" for them, and leave its published labels unchanged. Company uses (Nikkei Inc
in doc 83) must be told apart from index uses before masking, and named data products
such as "Source: S&P Capital IQ" (train 64, O) are sources in our guideline too.

**Types are consistent.** Rebuilding spans from BIO (about 5,500 entity spans), 19
strings carry more than one type and 10 string-document pairs conflict inside one
article. Reading those 10 pairs:

- **Errors, 6 spans in 4 articles**: "China" PER in "A China-based spokesman"
  (train 6); "Doxim" LOC once among 16 ORG (train 73); "Fell", a person, ORG three
  times (train 143); "Parliament House" ORG and LOC, both as a venue (validation 78).
- **Real ambiguity**: a person and the firm named after them (Bowlus and "Mr.
  Bowlus", train 104; Kerry Packer and "another Packer editor", train 34). "Geneva" as
  PER is right: it is a daughter's name (train 104).
- **Convention**: "Italian Embassy" is LOC as a venue ("at the Italian Embassy") and
  ORG as an actor ("hosted by the Italian Embassy", train 13). This prompted
  guideline decision 6: label what the name names, so an institution is an
  organization even as a venue and a building is a place even as an actor. FiNER-ORD's
  venue labels therefore differ from ours where they follow the sentence's role.
- **Boilerplate is labelled**: both "UK" ORG conflicts are datelines ("Fri, Oct 2,
  2015, 16:16 BST - UK", train 70 and 153). FiNER-ORD keeps photo credits, datelines,
  tickers and media contacts that our parsers remove and the guideline excludes.

**Missed entities are rarer than the raw number says; the systematic gaps matter
more.** Every occurrence of a labelled entity string whose tokens are all O,
skipping sentence-initial one-token strings: 171 strings, 543 unlabelled occurrences
against 1,134 labelled, so at most 32.4% of these strings' occurrences are misses. That
is an upper bound and overstates them. 181 of the 543 are in an article that labels
the same string elsewhere. Reading the ten strings with the most such occurrences (78
of the 181):

- **Real misses, about 10**: "3D Systems" 7 times in prose in an article that labels
  it 16 times (train 64); "The Project Apollo Archive's collection" and two similar
  prose mentions (train 91).
- **Correctly O**: slide credits ("NASA / Project Apollo Archive Slide 3 of 13", train
  91), tickers ("Other OTC : IRLD"), and product names (Chevy "Bolt", "Apple Watch",
  "Apple Pay", the App Store). The one labelled "Bolt" is the error.
- **Convention: O in FiNER-ORD, labelled in our guideline**: indices ("S&P 500"),
  named data products ("Zacks Rank #2", "Source: S&P Capital IQ"), both sources for
  us; and "Hollywood" for the film industry, a place under decision 4.
- **Ambiguous**: "Nokia Here", a mapping service and a business unit.

So within this sample real misses are about one in eight same-article occurrences,
and the larger mismatch is whole categories FiNER-ORD leaves O that we label:
indices, data products and place-name metonyms. All three need masking, not just
indices. The other 103 same-article occurrences are unread, so the rate is not
established. Also unread: "Labor", "Liberal" and "Coalition" (Australian parties;
21, 8 and 7 occurrences O), which the guideline has no rule for. What this check
cannot see is an entity FiNER-ORD never labels anywhere; only reading a sample of
articles against the guideline measures that.

**Hand check (in progress).** `finer_ord_sample.py export` drew four train articles
with seed 0 (docs 11, 80, 116, 125; 98 FiNER-ORD spans) as an unlabelled doccano
import in `internal/ner_metadata/doccano/`, with FiNER-ORD's labels kept apart.
They are labelled from scratch under `GUIDELINE.md`, then `compare` scores the export
against FiNER-ORD. The comparison passed a self-test (FiNER-ORD against itself: 98 of
98 agree). It trims whitespace at span edges, because doccano selections take the
following space; nothing else is relaxed.

Result, 2026-11-23, one annotator (Isaac), all four articles: 60 spans agree, 35
FiNER-ORD only, 10 ours only, 3 differ in type. Every disagreement was read in context:

- **FiNER-ORD missed no real entity in the sample.** The 10 ours-only spans are five
  indices (the known convention gap), four boundary slips of ours, and one heading
  fragment.
- **16 FiNER-ORD-only spans are correctly unlabelled under the guideline**: its own
  errors ("Economics" and "Tough" in a heading, "Labour market"), "Atlantic" twice,
  "Exchequer" in a title, "the Government", and nine dateline or byline spans.
- **The other 19 FiNER-ORD-only spans, and all 3 type differences, are the
  annotator's misses and misclicks**: unlabelled "UK", "Tokyo", "New York",
  "Washington-based", "Kanu Nwankwo", "Emirates Stadium", "High Court", "(GRA)" and
  similar; "UK" and "United Kingdom" as person, "International Monetary Fund" as place.

After a second pass over the same four articles (labels saved to
`internal/ner_metadata/doccano/finer_ord_sample_isaac.jsonl`): 78 agree, 19 FiNER-ORD
only, 6 ours only, 1 type differs. All but three disagreements are explained by the
guideline: 16 of the FiNER-ORD-only spans are its errors, our exclusions or datelines;
5 ours-only spans are indices; "Legon Medium Tax Payer Office" against FiNER-ORD's
"Audit Legon Medium Tax Payer Office" is a boundary call ("Head of Audit" read as a
title). The three left: "Mizuho Securities Co." tagged source (a misclick), and
"Nigeria" and "Kanu Nwankwo" in the first sentence after the CAJ News dateline, which
belong to the body and so should be labelled.

Final, after a third pass fixed those three: **81 agree, 17 FiNER-ORD only, 6 ours
only, 0 type differences**, and every difference is explained by the guideline: 16
FiNER-ORD-only spans are its errors, our exclusions or datelines, 5 ours-only spans are
indices, and one boundary call ("Head of Audit" read as a title) accounts for the last
pair. FiNER-ORD finds 93% of our spans with the same type; the rest are indices it does
not label. It missed no entity our guideline counts, in four articles.

So on four articles FiNER-ORD's recall beat one from-scratch pass of ours. That
supports using it (after masking indices and data products) and argues for a fixed
second pass over every gold article before it counts. Four articles is a small
sample; the rate is indicative only. Guideline additions from this pass: capitalised
"Index"/"Average" is part of an index name, an abbreviation's full stop is part of the
name, datelines and bylines inside the text are boilerplate.

### Masking for fine-tuning (2026-11-24)

`train_bert.py` masks, in memory, the words where FiNER-ORD's convention differs from
the guideline: label -100, so they teach neither "entity" nor "not an entity". The
parquets are unchanged. `--mask-report` applies the rules and prints this without
loading a model; a run stores the same report in `run.json`. Rules were written from
a survey of how these mentions occur in FiNER-ORD, in this order:

- **data product**: exact phrases (Zacks Rank / ESP / Consensus Estimate, S&P Capital
  IQ, Capital IQ).
- **index**: names that are only ever indices (Topix, DAX, CAC, Kospi, Sensex, VIX,
  Stoxx) always; ambiguous ones (S&P, FTSE, Nikkei, Nasdaq, Russell, ASX, MSCI) only
  when a number or a capitalised series word follows; Dow, Hang, Euro and Shanghai
  only with Jones (then an index word), Seng, Stoxx and Composite.
- **party** (decision 7), **metonym** (Hollywood, decision 4): only where FiNER-ORD
  has O.
- **geography** (Atlantic, Gulf of Mexico): only where FiNER-ORD has place.

| rule             | train                   | validation       | test      |
| ---------------- | ----------------------- | ---------------- | --------- |
| data product     | 11 (9 O, 2 ORG)         | 3 (3 ORG)        | 1 (1 ORG) |
| index            | 44 (38 O, 4 ORG, 2 LOC) | 14 (10 O, 4 ORG) | 2 (2 O)   |
| party            | 23                      | 4                | 22        |
| metonym          | 5                       | 0                | 1         |
| geography        | 2                       | 1                | 0         |
| **words masked** | **154**                 | **39**           | **30**    |

Spans per rule, with FiNER-ORD's tag on the first word in brackets. The most frequent
index spans are S&P 500 (14 in train) and FTSE 100 (9). None of the 38 Nikkei Inc.
mentions in train doc 83 is masked, because "Nikkei" there is never followed by a
series word; nor are "NASDAQ : MSFT" (the exchange) or "Nikkei Asian Review" (the
outlet). No masked span cuts a FiNER-ORD span (0 stray I- after masking).

Before masking, the strict-IOB2 repair turns an I- tag with no B- of its type before it
into B-: 18 in train, 4 in validation, 11 in test. (An earlier estimate of about 1,100
was wrong.)

Known limits:

- A bare ambiguous name ("the Dow components", "FTSE ," in a headline) is left as
  FiNER-ORD labelled it, so a few O-labelled index mentions still reach training.
- 17 of the 22 test party masks are "Labor" in one Australian article (test 27), not
  yet read one by one for the US Labor Department. One test metonym is a game title
  ("Story Mode – Hollywood premiere"); masking it is harmless.
- Venues labelled by role (decision 6, "at the Italian Embassy" as LOC) have no rule;
  they cannot be told from a sentence's tokens.
- Validation and test are masked too, so selection follows our guideline, and the
  FiNER-ORD test score is not exactly the paper's setup.

## Possible later use (not in scope)

If the model works, it could also propose entities for the annotation stage, whose
draft scheme is parked in `internal/entities/entity_types.yaml`. The four types here
are that scheme's coarse level minus `policy` and `event`, so its fine labels would
split them: organization into official body, international organization, company
and outlet, and place into gpe and region. Two rules here differ from the draft and
would need reconciling first: groupings of states are always place here (the draft
leans to organization when they act), and indices count as sources here. Nothing in
this experiment depends on that file.

## Labelling tools

doccano (github.com/doccano/doccano), run locally in Docker, so article text never
leaves the machine. Sequence-labelling projects import JSONL, one record per paragraph:
`{"text": ..., "label": [[start, end, "person"], ...], "id": "<article_id>#<pN>"}`,
which keeps every label traceable to a paragraph. `doccano_pull.py` reads a project
back (credentials from `DOCCANO_USER`/`DOCCANO_PASSWORD`, never from a file).

For an annotator without the local doccano, `agreement_sample.py html` writes a single
offline page in the same JSONL shape (select, keys 1-4; snaps to whole words).

Gold for the held-out sets was made by two independent model labellings (Opus and
Sonnet, from the guideline alone), merged with `review.py`; agreed spans become
candidates, every difference is decided with its reason, and Isaac checks the result in
doccano. A person's decision is final; code applies decided lists only.

## Where files go

Article text and labels contain article text, so they stay in the gitignored
`internal/ner_metadata/`. This folder holds the guideline, the scripts, the Kaggle
notebooks (`kaggle/`) and this log.

| path under `internal/ner_metadata/` | holds |
|---|---|
| `text/` | parsed articles per source, FiNER-ORD parquet |
| `doccano/` | test-set exports (`<set>.jsonl`) and their article lists (`<set>_articles.json`) |
| `gold/` | the labels: `*_isaac.jsonl` (Isaac), `*_reviewed.jsonl` (model-labelled, decided, checked) |
| `review/` | labelling chunks, both labellers' outputs, disagreement worksheets |
| `models/` | CPU runs A, B, C (final models only) |
| `models_kaggle/models/` | the ten GPU runs and `SERVING.md`; same as the private `ner-models` Kaggle dataset |
| `kaggle/ner-train/` | the training package uploaded as the private `ner-train` Kaggle dataset |
| `predictions/`, `scores/`, `errors/` | per model and test set; `scores/RESULTS.md` is the summary |
| `agreement/` | Sicheng's sample, labelling page and instructions |
| `archive/` | predictions and scores from before the 2026-11-26 tokenizer change |

## Status (dated log)

- 2026-11-23: scope agreed (four types); plan cut to two methods; guideline v0.1
  written with its five decisions settled. Next: pilot it on one article.
- 2026-11-23: GMN training text. `parsers/pozsar.py` run unchanged over the 41 local
  PDFs (pypdf 7.1.1) into `internal/ner_metadata/text/gmn/`: 41 notes, 4,857
  paragraphs, none empty, 5 without an author (the known 2015-16 limit). No legal
  footer or sidebar text reached the body. Two leaks did: a first-page disclaimer box
  ("This report represents the views of the Investment Strategy Department…"), 26
  paragraphs over 8 or 9 notes; and end-of-note reading lists ("Sweeney, James and
  Wilmot, Jonathan, [When Collateral Is King]…"), at least 47 paragraphs. About 1.5%
  of paragraphs in all, but the reading lists are dense with person names.
- 2026-11-23: `pozsar.py` fixed (see `scripts/README.md`, PDF test section) and
  re-run with the repo's uv `.venv` (pypdf 6.19.0): 41 notes, 4,817 paragraphs, 706
  links, box and back-page names gone, the 100 reading-list entries kept as `[fnN]`
  paragraphs, which the guideline's body-only rule excludes. The first runs above
  used the system Python's pypdf 7.1.1 and gave 4,811 paragraphs from the same
  PDFs: the pypdf version changes segmentation, so it is part of what makes this
  text reproducible. Run everything from `.venv`.
- 2026-11-24: **run A** (`train_bert.py`: `bert-base-cased` fine-tuned on FiNER-ORD
  train with the masking above; seed 42, 3 epochs, lr 3e-5, batch 16, max 128
  subwords; CPU, about an hour). Validation F1 by epoch 0.854, 0.883, 0.881; epoch 2
  kept. Strict span-level scores (seqeval, IOB2):

  |                          | precision | recall | F1    |
  | ------------------------ | --------- | ------ | ----- |
  | validation               | 0.881     | 0.885  | 0.883 |
  | test                     | 0.792     | 0.863  | 0.826 |
  | test: person (286 spans) | 0.933     | 0.923  | 0.928 |
  | test: organization (550) | 0.723     | 0.836  | 0.776 |
  | test: place (299)        | 0.805     | 0.856  | 0.830 |

  Organization is the weakest type on both splits. Test is FiNER-ORD's own, masked as
  in training, so it is a sanity check, not the paper's setup and **not a result on
  our corpus**; that needs our gold test articles and `predict.py`. No `source` type:
  FiNER-ORD has none.
  Three problems found on the way, all fixed in the script: transformers 5.24's
  `load_best_model_at_end` skips every LayerNorm weight on reload (saved as
  gamma/beta), so the best checkpoint is reloaded with `from_pretrained` instead
  (validation F1 after reload, 0.883, matches the epoch-2 score); one FiNER-ORD token
  is NaN (train doc 152 sent 11, "None" read as missing by pandas), restored as
  "None"; 7 sentences exceed 128 subwords and are truncated (4 / 2 / 1). Model and
  `run.json` in `internal/ner_metadata/models/run_a_finer_ord/`.

- 2026-11-25: **gold test set**: the 5 Setser articles drawn by `corpus.py export`
  (seed 0; 233 body paragraphs, about 11,400 words; list in
  `internal/ner_metadata/doccano/setser_test_articles.json`), in doccano project
  `setser_test_ner`. Isaac labels every article from scratch. Review pass: Claude
  labels the same article independently and lists the disagreements (possible
  misses, misclicks, boundary and type differences, each with paragraph id and
  guideline rule); Isaac decides each one, and labels change only by his decision
  (Claude may apply a decided list through the doccano API, never its own calls).
  Accepted and rejected suggestions are counted here by kind.
- 2026-11-25: **review, batch 1** (the first two test articles, 71 paragraphs;
  `review.py` worksheet in `internal/ner_metadata/review/`). Before review: 123 of
  Isaac's 136 spans agreed with the second labelling; 20 items. Isaac accepted all
  20, and Claude applied them through the API on his instruction: 10 boundary slips
  (7 × "U.S" missing its full stop, rule 7; 3 with the possessive apostrophe
  inside; "United State"), 7 misses (2 × "euro area", 2 × "U.S.", "China", "Trump",
  "Ramin Toloui"), 3 removals ("Korean", a demonym, decision 1; "NAFTA" and "China"
  in "China 2025", decision 8). The removals came from three guideline gaps settled
  as decisions 8 to 10 (GUIDELINE v0.2). After: 140 spans, all agreeing. Rejected:
  none. So one careful pass missed 7 of 140 spans (5%) and mis-edged 10 (7%), most
  of them a doccano double-click dropping the dot of "U.S.".
- 2026-11-25: **review, batch 2** (the other three test articles, 162 paragraphs;
  the-confidence-machine kept). First, 7 edge slips of the batch-1 kinds were fixed
  on Isaac's instruction, by rule, without a second labelling: 4 words cut short
  ("nited States" ×2, "Union Investmen", "Chin"), 2 × "U.S" missing its dot, 1
  apostrophe inside. Then the comparison: 181 of 183 gold spans agreed, no gold span
  was flagged as wrong. Isaac accepted 15 suggestions, applied through the API: 14
  misses (Beijing ×3, U.S. ×2, United States ×2, China ×2, Evergrande ×2, Volkmar
  Baur, Keynes, Ministry of Finance) and "Asia" -> "East Asia". Three calls, settled
  as decisions 11 to 13 (GUIDELINE v0.3): "UN Comtrade" stays one source span; "the
  Gulf" meaning the Gulf states is a place (added); headings the parser kept as
  paragraphs are not labelled. Rejected: the split "UN" + "Comtrade" and "Beijing"
  in the p108 heading. Miss rate this pass 14 of about 197 (7%), most of them in
  the long essay.
- 2026-11-25: **gold test set complete**: 5 articles, 338 spans: place 273, organization
  40, person 24, source 1. Place is 81% of it ("China" alone is a large share), so
  overall scores mostly measure place. Person and organization are thin (below
  about 50 spans, the recall interval is roughly ±10 points), and source is
  effectively absent: this set cannot score source at all. Adding articles chosen
  for sources (data-heavy posts) is the way to fix that; more random Setser articles
  would mostly add places. Measured: China/Beijing are 44% of mentions and
  U.S./United States 27% (70% together), but only a handful of the 77 distinct
  (article, name, type) pairs (place 37, organization 22, person 17, source 1).
- 2026-11-25: **run A on the Setser gold set** (`score.py`; report in
  `internal/ner_metadata/scores/run_a_finer_ord/setser_test.md`). Two levels: mention
  (strict spans) and article (distinct name and type per article, found if predicted
  at least once; the metadata view and the main metric). Brackets are 95% bootstrap
  intervals over the 5 articles, rough at this size (a 1.00 [1.00, 1.00] only means
  no article had an error).

  | all four types                 | precision          | recall             | F1                 |
  | ------------------------------ | ------------------ | ------------------ | ------------------ |
  | article level (77 gold pairs)  | 0.812 [0.71, 0.92] | 0.896 [0.87, 0.94] | 0.852 [0.78, 0.92] |
  | mention level (338 gold spans) | 0.929 [0.85, 0.98] | 0.970 [0.95, 0.99] | 0.949 [0.90, 0.98] |

  Article level by type: place P 1.000 R 0.946; person P 1.000 R 0.824 (missed Xi,
  Trump in one article, Keynes as organization); organization P 0.556 R 0.909; source
  0 of 1. The mention score is high because China and the U.S. are easy and
  repeated, which is why the article level is the main metric. **Organization
  precision is the problem**: 16 of 36 predicted organization names are not
  entities by the guideline: concepts and abbreviations (Covid ×4, APC for "average
  propensity to consume" ×3, CPI, Ricardian), the bonds (Treasury ×3, Treasuries,
  Agencies), sources typed as organization (UN Comtrade, SITC, International Trade
  Classification; run A has no source type), a named meeting (Central Economic Work
  Conference), "Administration", and "WIP" from a heading. Two spurious places are
  ours by decision: "China" in "China 2025" (decision 8) and "Beijing" in the p108
  heading (decision 13). Misses are few: euro area ×2 and Eurozone, OECD, WTO, Xi,
  Keynes, one Trump, one Beijing. Run A has no source type, so these numbers do not
  measure source at all.

- 2026-11-25: **GLiNER zero-shot** (`gliner_predict.py`: `urchade/gliner_medium-v2.1`,
  the four type names as written, threshold 0.5, both fixed before any score was
  seen; paragraphs over 200 words split at sentence ends, 2 of 233). Installing
  gliner 0.2.30 needs transformers < 5.23, so `.venv` went from 5.24.1 to 5.22.2
  (and gained sentencepiece and protobuf; without protobuf the DeBERTa tokenizer
  fails to load with a misleading tiktoken error). Run A's predictions were re-run
  under 5.22.2 and are byte-identical. Scores, all four types:

  |               | precision | recall | F1    |
  | ------------- | --------- | ------ | ----- |
  | article level | 0.372     | 0.870  | 0.521 |
  | mention level | 0.598     | 0.811  | 0.688 |

  Against run A (article F1 0.852) it loses on every type: organization P 0.22,
  person P 0.57, place P 0.55 and R 0.84. The type names alone are read as generic
  categories: "organization" takes groups of people (households ×14, Chinese
  households ×12, policymakers, developers, banks, central banks), "person" takes
  pronouns and roles ("I" ×12, "Someone", first-time buyers), "place" takes "world"
  and "property", and all 9 "source" predictions are generic ("Chinese data",
  "data"). It also finds no span at all for 34 of the 238 gold China and U.S.
  mentions, and takes "the"/"The" into spans the guideline keeps outside. A fair
  second try would give GLiNER descriptions or a threshold chosen on training
  articles, never on this test set; the corrected training batch can serve as that
  development set.

- 2026-11-25: **run B, training batch 1 pre-labelled**: 3 Setser articles drawn
  from the 21 outside the test split (seed 0; `setser_train_articles.json`): 90
  paragraphs, 209 pre-labelled spans (place 155, organization 31, person 22,
  source 1), in doccano project `setser_train_ner` for Isaac to correct. Flagged for
  him: lower-case "external sector report" labelled source
  (`chinas-stealth-trade-surplus#p27`), and "China" in "China shock"
  (`china-also-fighting-trade-war-europe-and-winning#p20`). Isaac's check changed 1
  span of 209: he added "Italy" in `trade-deals-or-macroeconomic-shocks#p16`, then
  removed it again: that paragraph is a section heading (decision 13), which doccano's
  one-paragraph view does not make obvious.
- 2026-11-25: **run B, training batch 2 pre-labelled**: the other 18 Setser training
  articles (`setser_train2_articles.json`; 641 paragraphs, 1,425 spans, appended to
  `setser_train_ner`) and 5 Global Money Notes (seed 0 of 41,
  `gmn_train_articles.json`; 571 paragraphs, 393 spans, project `gmn_train_ner`). Nine
  parallel pre-labellers, 135 paragraphs each, from GUIDELINE v0.3; three
  occurrences skipped by hand-checked occurrence number ("Crapo" inside "Crapo Act";
  "Bagehot" in a section title and in "Bagehot Rule"). **Source stays scarce**: 16
  spans in 1,212 paragraphs (8 Setser, 8 GMN), against 1,187 places, so run B will
  see few examples of it. Calls the guideline does not settle, left for Isaac's
  check: "Global Money Notes" as source (could be an outlet); titles of papers and
  reports as source ("Geneva Report", "Bagehot Was a Shadow Banker") while another
  cited title and books are unlabelled; place names inside currency names ("Taiwan
  dollar", "U.S. dollar") as place; benchmarks split (ISM and ABX as source; Libor,
  WTI and Brent unlabelled); "City" (of London) as place but "the Street" unlabelled;
  "Fund" meaning the IMF as organization; "NIEs" as place.
- 2026-11-26: Isaac settled those calls as GUIDELINE decisions 14 to 18 (v0.4): a
  report series is a source; titles of reports and papers are sources, books are
  not; named benchmarks (Libor, WTI, Brent) are sources like indices; "the City" and
  "the Street" are places; currency-name places, "Fund" and "NIEs" as pre-labelled.
  Applied through the API: 6 spans added (Brent, WTI, Concentrated Ambiguity, Libor
  ×2, Street), all in the training projects; the test set has no occurrence of any
  of them. Note: predict.py's word splitter keeps "Libor-OIS" as one word, so the
  "Libor" span is learned as the whole word.
- 2026-11-26: **training data checked**: Isaac checked all 1,212 batch-2 paragraphs
  and changed nothing (1,818 pre-labelled spans; the only differences are the 6
  decision-14-to-18 additions). Batch 1 had 1 change in 209. So the run B training
  data is best described as pre-labelled by Claude and checked by hand with almost
  no corrections; a check pass cannot show its own misses, so its error rate is
  unmeasured (the test set's from-scratch passes missed 5 to 7%). Pulled to
  `internal/ner_metadata/gold/`: `setser_train1_isaac.jsonl` (90, run B's
  validation), `setser_train2_isaac.jsonl` (641), `gmn_train_isaac.jsonl` (571).
  Loaded as training pieces of at most 60 words: 1,723 pieces with person 158, place
  1,188, organization 457, source 21; 5 spans have an edge inside a word.
- 2026-11-26: **run B** (`train_bert.py --run b`: run A's settings, plus `source`,
  plus our 1,723 pieces; validation on training batch 1; about 51 minutes on CPU).
  Validation F1 by epoch 0.939, 0.926, 0.907, so epoch 1 was kept (the validation set
  is 112 pieces, so the decline may be noise). FiNER-ORD test F1 0.837 (run A 0.826),
  so adding our data did not cost anything on news. On the Setser test set, all four
  types:

  | article level    | precision | recall    | F1 [95% interval]      |
  | ---------------- | --------- | --------- | ---------------------- |
  | run A            | 0.812     | 0.896     | 0.852 [0.78, 0.92]     |
  | **run B**        | **0.902** | **0.961** | **0.931 [0.88, 0.98]** |
  | GLiNER zero-shot | 0.372     | 0.870     | 0.521                  |

  Mention level: run B P 0.960, R 0.988, F1 0.974 (run A 0.949). By type (article
  level), run A to run B: organization F1 0.69 to 0.88 (precision 0.56 to 0.81),
  person 0.90 to 0.97, place 0.97 to 0.96 (recall 1.00 now, precision 0.93: "East",
  "Himalayan-sized", "Ricardian" as places). The bond and naming errors mostly went
  (Treasury ×3 to ×1, no Treasuries, Agencies, SITC, Administration or WIP), but
  Covid ×3 and APC ×3 stayed: neither string appears in the training data. It
  predicts no `source` at all on the test set (UN Comtrade typed organization), so
  21 training spans were not enough to learn it, and the test set could not show it
  anyway. Misses: OECD, Keynes, one euro area.
  **Caveat on the gain:** the training labels were pre-labelled by Claude, and the
  test gold was reviewed against an independent Claude labelling, with guideline
  decisions 8 to 13 made on the test articles themselves. Part of run B's advantage
  over run A may be agreement with Claude's reading of the guideline rather than
  with the guideline alone. Sicheng's independent agreement sample is what can
  separate the two; until then the run B number should be reported with this
  caveat. The intervals overlap (run A's upper bound 0.92, run B's lower 0.88), and
  this is one author.

- 2026-11-26: **source data**. Every parsed Setser text was already used, and the
  CFR registry is exhausted, so 12 more Setser posts were found by web search on
  data topics (TIC, COFER, SAFE, balance of payments; 2005 to 2026) and parsed with
  `parsers/cfr.py --url ... --out internal/ner_metadata/text/setser_source/`, outside
  the project corpus in `internal/extracted/`. They were **chosen for named sources,
  not at random**, so they form a second, separate test set and are not pooled with
  the random one. Split with seed 0 (`setser_source_split.json`): 4 test posts (131
  paragraphs) in doccano project `setser_source_test_ner`, unlabelled, for Isaac to
  label from scratch; 8 training posts (240 paragraphs) being pre-labelled. Even in
  these posts, source is sparse: a pattern count finds the real source names to be
  mostly TIC (about 20 mentions), plus COFER, SDDS and a few named reports; the
  most frequent hits (SAFE, PBOC) are organizations. So `source` is rare in this
  genre, not merely under-sampled. Chart captions do not help: CFR charts are
  images, and their source lines are inside the picture. The 36 unused GMN notes
  were ranked too: their candidate hits are mostly benchmark rates (Libor, EFFR,
  SOFR, and OIS, which is a contract type rather than a named benchmark), the same
  few names repeated.
- 2026-11-26: the 8 source-rich training posts pre-labelled: 240 paragraphs, 584
  spans (place 439, organization 105, source 26, person 14), in doccano project
  `setser_source_train_ner` for Isaac to check. That 26 source spans in 240
  paragraphs (7 distinct names: TIC, Treasury International Capital, COFER, SDDS,
  LIBOR, Article IV, and a paper title) more than doubles run B's source examples
  (21 before). One call made consistent before upload: the pre-labeller split "US
  Treasury" into place + organization, while the checked training data has "U.S.
  Treasury" as one organization span (3 of 4 occurrences; span rule 3), so 5 split
  pairs were merged into one span where Treasury means the department. Caveat: the review
  leans the gold set slightly toward Claude's reading of the guideline; Sicheng's
  agreement sample is kept out of the review so it can show that. `predict.py`
  (run A) has already run on these paragraphs; the predictions are not to be looked
  at while labelling.
- 2026-11-26: **source training posts checked** (0 corrections in 240 paragraphs;
  `gold/setser_source_train_isaac.jsonl`) and **source test set labelled** by Isaac
  from scratch (319 spans), then reviewed the same way as the random set:
  275 agreed, 54 possibly missed, 26 typed differently, 12 boundaries, 6 extra.
  Isaac approved the review's calls with two exceptions: "Survey" in "the Survey data"
  stays unlabelled, and "US" in `one-graph-rule-them-all#p5` was a miss by the second
  labeller, so it stays. Applied through the API (43 deletes, 91 creates). A re-check
  of the comparison finds nothing left to change. The misses were mostly repeated
  U.S. mentions in long paragraphs (8 inside "non-U.S."), which puts the
  from-scratch miss rate near 15% here, against 5 to 7% on the random set.
  The type differences were 21 × SAFE, which became decision 19, plus outlets as
  organizations and OPEC/GCC as places (decision 2). Final gold: **367 spans**
  (place 251, organization 106, person 5, source 5), 75 article pairs. **Only 3 of
  those pairs are sources** (TIC, the spelled-out "Treasury international Capital",
  SAFE's "Annual Report"), so even this set barely measures source recall. Most of
  the names that look like data in these posts belong to agencies that publish data.
- 2026-11-26: the existing models on the source test set (no retraining; all four
  types, article level):

  |                  | precision | recall | F1 [95% interval]  |
  | ---------------- | --------- | ------ | ------------------ |
  | run A            | 0.786     | 0.880  | 0.830 [0.77, 0.91] |
  | run B            | 0.855     | 0.867  | 0.861 [0.81, 0.92] |
  | GLiNER zero-shot | 0.406     | 0.773  | 0.532 [0.44, 0.58] |

  None of the three finds a source: GLiNER predicts 12 source pairs, all of them
  wrong. Every model misses the same names: TIC, Fannie, Freddie, Oil Fund,
  Judson, and OPEC and GCC as places. Run B's gain over run A is smaller here than on
  the random set (organization precision 0.70 to 0.82), and the intervals overlap.

- 2026-11-26: **run C** (`train_bert.py --run c`): run B plus the 8 checked
  source-rich training posts, giving 2,055 pieces and 47 source spans (run B had
  21). Validation F1 by epoch was 0.944, 0.929, 0.946, so epoch 3 was kept.
  FiNER-ORD test F1 was 0.829 (run B 0.837). Article level, all four types:

  |           | random test set        | source test set        |
  | --------- | ---------------------- | ---------------------- |
  | run A     | 0.852                  | 0.830                  |
  | run B     | 0.931                  | 0.861                  |
  | **run C** | **0.938 [0.89, 1.00]** | **0.889 [0.83, 0.95]** |

  On the random set, run C is about the same as run B (place recall 1.00; misses
  Keynes and UN Comtrade). On the source set it is the first model to predict a
  source: TIC, twice as a source and once as an organization. Source recall is
  1 of 3 article pairs, and 2 of 5 mentions. It still misses the spelled-out
  "Treasury international Capital" (predicted as "U.S. Treasury international
  Capital", an organization), "Annual Report", Oil Fund and Judson, and it types
  OPEC and GCC as organizations. The added posts are the same genre and partly the
  same topic as the source test posts (TIC and China's reserves), so the gain on
  that set partly reflects matching material rather than general learning. With
  3 source pairs, the source number cannot be read as a rate.

- 2026-11-26: **three test sets from other writers**:
  - **GMN:** 3 of the 36 unused Global Money Notes, drawn with `random.Random(0)`.
    That is 241 paragraphs, and Pozsar is also in training.
  - **Fishman:** 6 posts parsed with `parsers/substack.py`, 420 paragraphs. These are
    his most recent analytical posts, with the travelogue and interview series left
    out, so they are not random. This makes Fishman a held-out author.
  - **Citadel:** 2 notes, 7 paragraphs. The new `parsers/citadel.py` reads them from
    Isaac's clippings, because the site serves scripts a bot challenge. This is a
    held-out publisher, and far too small for a rate.

  Correction: Fishman's "The Confidence Machine" was already in `internal/extracted/`,
  so it is one of the 5 articles in the "Setser" random test set. That set is 4
  Setser posts and 1 Fishman post.

  **Gold made differently.** Each set was labelled by an Opus subagent and,
  independently, by a Sonnet subagent, from GUIDELINE.md v0.5, in 7 chunks. They
  agreed on 1,013 spans and differed on 46: 41 only Opus had, 2 only Sonnet had, and
  3 boundaries, with no type differences. Isaac decided all 46, every one in favour
  of the Opus labelling, which added decisions 20 to 24. So the gold is the Opus
  labelling, reviewed only where the two disagreed. A name both missed is missed
  here. It is not Isaac's from-scratch labelling, and these scores measure agreement
  with Claude's reading of the guideline. Final gold, in
  `gold/<set>_reviewed.jsonl` and doccano projects `gmn_test_ner`, `fishman_test_ner`
  and `citadel_test_ner`:

  | set     | spans | article pairs | source pairs |
  | ------- | ----- | ------------- | ------------ |
  | GMN     | 375   | 77            | 10           |
  | Fishman | 650   | 209           | 10           |
  | Citadel | 32    | 23            | 2            |

  Article-level F1, all four types:

  |           | GMN                    | Fishman                | Citadel |
  | --------- | ---------------------- | ---------------------- | ------- |
  | run A     | 0.644                  | 0.667                  | 0.800   |
  | run B     | 0.769                  | 0.665                  | 0.810   |
  | **run C** | **0.805 [0.78, 0.88]** | **0.694 [0.60, 0.86]** | 0.810   |
  | GLiNER    | 0.357                  | 0.429                  | 0.681   |

  **Off Setser, every model drops**, from 0.94 to 0.69 for run C on Fishman. Our
  Setser data helps on Pozsar (A to C: 0.64 to 0.81) but hardly on Fishman (0.67 to
  0.69). Run C's errors there have three causes:
  1. **Names in Chinese script.** 13 of 47 article-level misses are names like 林芝 and
     派镇. bert-base-cased covers CJK poorly, and no training data has them.
  2. **Physical geography predicted as place.** Himalayas, Brahmaputra, Bay of
     Bengal, glaciers and mountains, which FiNER-ORD labels LOC.
  3. **Genre.** Markets, halls, dams and Zhihu users, none of them seen in training.

  Source is still the weak type: run C finds 2 of 10 source pairs on GMN and 0 of 10
  on Fishman. On GMN it types Libor, Global Money Notes and S&P500 as organizations,
  so the errors are of type, not detection.

- 2026-11-26: **a fourth test set, J. W. Mason** (held-out author, economics blog).
  Six posts from 2011 to 2016, parsed with the new `parsers/jwmason.py`, 101
  paragraphs. Selection is in `doccano/jwmason_test_articles.json`: `random.Random(0)`
  over all 574 posts, first 4 used to build the parser, next 6 of at least 400 words.
  Gold made as for the other three sets (Opus and Sonnet, guideline v0.6): 281
  agreed, 10 differed. Claude decided the 10 and Isaac accepted them on 2026-11-27
  (`review/mason_review.md`). Gold in `gold/jwmason_test_reviewed.jsonl` and doccano
  project `jwmason_test_ner` (round trip identical). Isaac then checked every span in
  doccano on 2026-11-27 and changed none, so unlike the GMN, Fishman and Citadel
  gold, this set has had a full human pass. Opus on 5 (OECD and "Main Economic Indicators" as two
  spans, decision 11; Occam, Koch and Trump-in-law as persons, decision 24), Sonnet
  on 5 (Opus had left the two "[1]"/"[2]" note paragraphs of
  `varieties-of-keynesianis` unlabelled, but they are scored text). Gold: 291 spans,
  124 article pairs (person 74, organization 28, place 18, source 4).

  | article-level F1, all types | Mason              |
  | --------------------------- | ------------------ |
  | run A                       | 0.823              |
  | run B                       | 0.837              |
  | run C                       | 0.823 [0.71, 0.90] |
  | GLiNER                      | 0.703              |

  The three BERT runs are tied here, and better than on Fishman. Mason's entities are
  mostly economists' surnames and countries, which FiNER-ORD covers. The misses are
  names in front of ideas (Fisher dynamics, the Paulson trade), sources (0 of 4 for
  every model), and outlets and platforms ("What'd You Miss", twitter).

  **Measurement problem found, affecting every new set.** `predict.WORD_RE` keeps
  `-` and `/` compounds as one word, as FiNER-ORD does, so a gold span inside one can
  never be predicted: "Hicks" in "Hicks-Patinkin-Samuelson", "Libor" in "Libor-OIS",
  "Twitter" in "Twitter/X", "U.S." in "non-U.S." (tokenized "non-U . S ."). Gold
  spans affected: GMN 25 of 375, Fishman 17 of 650, Mason 10 of 291, Setser source
  set 8 of 367, Citadel and the Setser random set 0. At article level, where most of
  these names also occur alone, the recall ceiling is 0.967 for Fishman (7 of 209
  pairs) and 0.960 for Mason (5 of 124), and 1.0 for the rest. The training gold has
  the same problem (13 spans across the training files), so those spans were labelled
  but could not be learned.

- 2026-11-27: **fixed: `-` and `/` are words of their own**, in prediction
  (`predict.WORD_RE`) and training (`train_bert.split_compounds` splits the FiNER-ORD
  tokens still joined: 257 train, 48 validation, 67 test; tags carry over, B- then
  I-). `&`, apostrophes and decimals stay inside a word, and "non-U.S." is now
  "non - U.S.". Unreachable gold spans: 0 in every file, training and test. All three
  runs retrained (same seed and settings); the old predictions and scores are in
  `archive/2026-11-26_joined_compounds/` (the old models were deleted on 2026-11-28),
  so the tables above are the old numbers.
  FiNER-ORD test F1: A 0.826 to 0.829, B 0.837 to 0.822, C 0.829 to 0.831. Best epoch:
  A 2 to 3, B 1 to 2, C 3.

  Article-level F1, all types, old to new:

  |       | Setser random     | Setser source     | GMN               | Fishman       | Citadel       | Mason             |
  | ----- | ----------------- | ----------------- | ----------------- | ------------- | ------------- | ----------------- |
  | run A | 0.852 → 0.857     | 0.830 → 0.846     | 0.644 → 0.674     | 0.667 → 0.713 | 0.800 → 0.800 | 0.823 → 0.851     |
  | run B | 0.931 → 0.943     | 0.861 → 0.868     | 0.769 → **0.859** | 0.665 → 0.714 | 0.810 → 0.732 | 0.837 → 0.854     |
  | run C | 0.938 → **0.949** | 0.889 → **0.932** | 0.805 → 0.785     | 0.694 → 0.713 | 0.810 → 0.791 | 0.823 → **0.870** |

  15 of 18 cells go up; mention level rises the same way. A retrain is a new model, so
  not every change is the split. Run C on GMN shows both: the split removed its
  hyphen false positives (Libor-OIS, FRA-OIS, Libor-like, Russia-non-Russia, ".S."),
  and the retrained model made new mistakes elsewhere ("Global" and "Money Notes" as
  two spans, "Marc Rich + Co" broken up, TBAC as a source). Citadel (23 pairs) moved by
  one name each way. Run B on Citadel lost more than that, but the set is too small to
  read. Run C is still the best or tied on 4 of 6 sets; run B is now best on GMN.

- 2026-11-27: **all 574 Mason posts parsed** (`text/jwmason_all/`, 784,680 words), which
  found two parser gaps the 10-post check had missed: 46 posts with one combined
  `published updated` date element (dates came out empty), and Blogger/Word imports
  that put paragraphs in `<div>`s (59 posts lost over 5% of their words, 27,838 in
  all). Both fixed in `parsers/jwmason.py`; the six test posts parse byte-identical.
  13 posts still lose 1,990 words to broken markup (0.25%) and are left out of draws.
- 2026-11-27: **a fifth test set, Mason chosen for sources** (`jwmason_source_test`),
  because the random Mason set has only 4 source pairs: he mostly cites by hyperlink
  with generic link text ("this recent article", "Fed paper"), which the guideline
  does not label. Selection: 40 data-source cues fixed before looking (Flow of Funds,
  Z.1, Financial Accounts, NIPA, National Income and Product Accounts, FRED, Current
  Population Survey, CPS, Survey of Consumer Finances, SCF, Economic Report of the
  President, World Economic Outlook, WEO, Fiscal Monitor, Monetary Policy Report, Beige
  Book, Employment Situation, JOLTS, Penn World Table, World Development Indicators,
  AMECO, Eurostat, Statistical Abstract, Historical Statistics, Compustat, Survey of
  Professional Forecasters, SPF, Budget and Economic Outlook, Economic Outlook,
  Case-Shiller, Michigan survey, Fixed Assets, BEA, BLS, CBO, Census, Economic Census,
  Annual Report, Working Paper, Staff Report), counted per post. 477 of 551 eligible
  posts match none; 17 match 2 or more, and 8 were drawn from those with
  `random.Random(0)`. 312 paragraphs, 27,777 words. Not random, and says so.

  Gold as before (Opus and Sonnet, v0.6, 4 chunks): 655 agreed, 15 differed, decided
  by Claude in `review/masonsrc_review.md`, and accepted by Isaac after a full check in
  doccano on 2026-11-27. Two new calls among them: FRB/US (the Fed's model, quoted for
  numbers) is a source, and the movements "Fight for $15" and "Tea Party" are not
  labelled. 665 spans, 374 article pairs, **62 source
  pairs**, but 37 of them are paper titles in one post's reference list
  (`strange-defea`, the EPW article with Jayadev); the other 7 posts have 25.
  Doccano project `jwmason_source_test_ner`.

  |        | article-level F1, all types | source pairs found (of 62) |
  | ------ | --------------------------- | -------------------------- |
  | run A  | 0.661                       | 0 (no source type)         |
  | run B  | 0.701                       | 0                          |
  | run C  | 0.708 [0.66, 0.82]          | 0                          |
  | GLiNER | 0.548                       | 9 (P 0.26)                 |

  **No fine-tuned model finds a source.** Of the 62, run C predicts nothing for 43
  (mostly paper and article titles), the exact span as an organization for 12 (World
  Economic Outlook, Compustat, S&P 500), and a name inside the title for the rest
  ("Europe" in "Monetary policy is no panacea for Europe", Reinhart and Rogoff inside
  a paper title). So data products are found but mistyped, and titles are not treated
  as entities at all. GLiNER zero-shot gets 9 (FRED, Flow of Funds, Compustat, CPS,
  ACS, two FRED series codes, two paper titles) at the cost of 26 wrong ones (books,
  outlets, "textbooks"). Run C's training has 47 source spans: 40 are data releases,
  benchmarks and report series (TIC 17 times, Libor 6, COFER 3, Geneva Report, Article
  IV), 4 are Global Money Notes, and only
  3 are paper titles ("Concentrated Ambiguity", "Bagehot Was a Shadow Banker", "China's
  $1.7 trillion dollar bet"), against 37 titles in this test set.

- 2026-11-27: **source scored by kind** (`source_kinds.yaml`, a hand-maintained
  overlay; Claude's proposal over the 85 gold source strings, pending Isaac): `data`
  (datasets, surveys, releases, series codes, indices, benchmarks, models), `series`
  (named recurring publications) and `title` (one work). `score.py` now reports
  article-level source recall by kind, with "exact span, other type" counted
  separately. Summed over all seven test sets (92 source pairs):

  |        | data (40)       | series (11) | title (41) |
  | ------ | --------------- | ----------- | ---------- |
  | run A  | 0 (15 mistyped) | 0 (2)       | 0          |
  | run B  | 0 (11)          | 0           | 0          |
  | run C  | 3 (11)          | 0 (2)       | 0          |
  | GLiNER | 8 (13)          | 0 (1)       | 3          |

  The fine-tuned models have never found a title, and the data products they find
  are mostly typed organization.

- 2026-11-27: **tried and dropped: GLiNER with source subtypes** (`gliner_predict.py
--variant source_subtypes`: "dataset", "statistical release", "report", "title of a
  paper or article", "price index or benchmark", all mapped to source). Written after
  seeing the test errors, so it was checked on training gold first, and it failed
  there; it was not run on any test set. Article-level F1 fell (Setser source train
  0.593 to 0.550, GMN train 0.331 to 0.294) and source pairs went from 23 predicted, 0
  right, to 68 predicted, 1 right (Setser) and from 3/0 to 54/1 (GMN). The prompts pull
  in descriptions with the name: "TIC data", "US TIC data", "balance of payments data",
  "customs data", "call reports", "Exhibit 9", "G-SIB scores". The guideline labels the
  name only, so these are errors. Trimming "data" afterwards was not tried: it would
  be fitting a rule to errors already seen.

- 2026-11-27: **word-list baseline** (`wordlist_baseline.py`), the proposal's first
  baseline. The vocabulary is built mechanically from training labels (run C's
  training files, its validation file and FiNER-ORD train): every labelled string with
  its most common type, kept only if labelled in at least half of its whole-word
  occurrences in that text (1,923 kept, 121 dropped as ambiguous). Longest match first
  on `predict.words` tokens. Nothing from a test set. Article-level F1, all types:

  | Setser random | Setser source | GMN   | Fishman | Citadel | Mason | Mason source |
  | ------------- | ------------- | ----- | ------- | ------- | ----- | ------------ |
  | 0.838         | 0.874         | 0.719 | 0.347   | 0.606   | 0.359 | 0.305        |

  Precision is 0.82 to 1.00 everywhere; recall falls from 0.74 to 0.79 on Setser,
  whose names recur in training, to 0.19 to 0.23 on new authors. That gap is what the
  models are for: run C beats it by 0.06 to 0.11 on Setser and by 0.37 to 0.51 on
  Fishman and the two Mason sets.

- 2026-11-27: **errors sorted by cause** (`error_analysis.py`), the proposal's error
  analysis. One cause per mention-level error from fixed string rules, checked in
  order: non-Latin script, nested names (boundary errors), source or title, demonym,
  metonymy, acronym, ambiguous institution, surname-only, physical geography, other.
  The proposal's six categories plus three the test sets showed. Every error is listed
  with its cause in `errors/<model>/errors.csv`. Run C, all seven sets, 609 errors:

  | cause                 | errors | mostly                                                                                              |
  | --------------------- | ------ | --------------------------------------------------------------------------------------------------- |
  | nested names          | 164    | Mason source reference lists ("Leijonhufvud, Axel", "Alesina -Ardagna"), "S&P" for "S&P 500"        |
  | other                 | 164    | Fishman: rivers without the word River ("Yarlung Tsangpo", "Great Bend") as places; "Bretton Woods" |
  | source or title       | 133    | "Libor" 49 times in GMN; data products typed organization                                           |
  | acronym               | 32     | APC, FRA, OSINT, JGB                                                                                |
  | surname-only          | 29     | Keynes, Alesina, Phillips                                                                           |
  | metonymy              | 23     | mostly "YITC" (a market hall, place in gold, predicted organization)                                |
  | non-Latin script      | 19     | all Fishman                                                                                         |
  | physical geography    | 19     | Himalayas, Bay of Bengal, named glaciers                                                            |
  | ambiguous institution | 16     | Treasury 9                                                                                          |
  | demonym               | 10     | Ricardian, Walrasian, Minskyan                                                                      |

  Limits of the rules, found by reading the CSV: "metonymy" fires on any
  place/organization swap of a string labelled place somewhere, so it counts the YITC
  building errors, which are not metonymy; physical geography only catches names that
  carry a word like River, so the rivers named bare fall into "other". The rules were
  not tuned to these errors beyond one fix (surname-only now needs the gold to say
  person; it had caught spurious one-word person predictions such as the journal
  Qiushi).

- 2026-11-27: **Claude baseline** (`llm_baseline.py`): Claude Opus 5.5, effort medium,
  through the Message Batches API, prompted with the guideline up to its decisions
  sections (what to label, the four types, span rules); one request per article,
  structured output, strings labelled at every whole-word occurrence with
  `review.mark`. 34 requests, all succeeded; 1 returned string was not in its
  paragraph. About 437k tokens, roughly $1.70 at batch prices. (A first attempt failed
  with 401 until Isaac replaced the key in `.env`; the script now prefers the `.env`
  key over one already in the environment.) Article-level F1, all types:

  | Setser random | Setser source | GMN   | Fishman | Citadel | Mason | Mason source |
  | ------------- | ------------- | ----- | ------- | ------- | ----- | ------------ |
  | 1.000         | 0.986         | 0.960 | 0.953   | 0.955   | 0.971 | 0.780        |

  **Read these with the gold's history in mind. No gold set is free of Claude.** The
  GMN, Fishman, Citadel and both Mason sets were drafted by Claude Opus and reviewed
  by Isaac. The two Setser sets were labelled from scratch by Isaac, but then
  reconciled against an independent Claude labelling, whose disagreements Isaac
  mostly accepted (91 spans added and 43 removed on the Setser source set). So every
  score here partly measures agreement with Claude's own reading, and the Setser 1.000
  most of all. A clean comparison needs gold no Claude model touched: Sicheng's
  independent sample is the way to get it.

  The one low score is informative. On Mason source, 157 of Claude's 174 errors are in
  one post's reference list (`strange-defea#p50` to `#p83`), and by kind it finds 37 of
  40 data sources, 5 of 11 series and **0 of 41 titles**. Paper titles as sources are
  guideline decision 15, in the decisions sections the prompt leaves out, so this is
  the prompt's scope rather than the model: Claude labels data products correctly from
  the type definitions alone and is never told that titles count. For comparison, on
  titles run C, GLiNER and the word list find 0, 3 and 0. A variant prompted with the
  full guideline would test this, but the decisions came from test-set review, so it
  would be scored partly against its own instructions; not run.

- 2026-11-27: **errors by cause, Claude**: 316 mention-level errors against run C's
  609, of which 97 are source or title (55 in GMN, mostly Libor, a benchmark under
  decision 16, also outside the prompt) and 145 "other" (100 in Mason source, the
  reference-list names).
- 2026-11-27: **EconBERTa prepared, training on Kaggle** (`train_bert.py --base
econberta`, `worldbank/econberta`, DeBERTa-v2 ELECTRA-pretrained on economics papers;
  FinBERT was not used because its pretraining vocabulary is uncased). Run names get a
  `_econberta` suffix. The Kaggle package (`internal/ner_metadata/kaggle/ner-train/`,
  private, it holds labelled article text) trains A, B and C on EconBERTa and again on
  BERT, so both are trained on the same GPU. Open question: the checkpoint stores
  `word_embeddings._weight` next to `word_embeddings.weight` (DeBERTa-v3's ELECTRA
  embedding sharing keeps the discriminator's embedding as a difference from the
  generator's) and `transformers` loads only `weight`. Whether `weight` is already the
  merged embedding could not be settled: a replaced-token test was inconclusive and
  nearest neighbours look sensible under every version. The checkpoint is used as
  `transformers` loads it, which is presumably how the published EconBERTa NER results
  were obtained.

- 2026-11-27: **trained on Kaggle** (private dataset `<kaggle-user>/ner-train`, private
  notebook `<kaggle-user>/ner-train-econberta`, one or two T4 GPUs). BERT A, B and C took
  about 2 to 3 minutes each, against about 57 minutes on this laptop's CPU. Their models
  are in `models_kaggle/models/` with a `_gpu` suffix, so they never overwrite the CPU
  ones. FiNER-ORD test F1: A 0.820, B 0.817, C 0.835 (CPU: 0.829, 0.822, 0.831).
- 2026-11-27: **the same run on other hardware moves by up to 0.08.** Article-level F1,
  all types, CPU then GPU, same code, data and seed:

  |       | Setser random | Setser source | GMN               | Fishman       | Citadel       | Mason         | Mason source  |
  | ----- | ------------- | ------------- | ----------------- | ------------- | ------------- | ------------- | ------------- |
  | run C | 0.949 / 0.932 | 0.932 / 0.921 | 0.785 / 0.808     | 0.713 / 0.721 | 0.791 / 0.791 | 0.870 / 0.873 | 0.708 / 0.705 |
  | run B | 0.943 / 0.908 | 0.868 / 0.867 | **0.859 / 0.778** | 0.714 / 0.731 | 0.732 / 0.773 | 0.854 / 0.862 | / 0.696       |

  Run C repeats within about 0.02; run B moves 0.08 on GMN. So a difference of that size
  between two single runs on these test sets is noise, and the earlier "run B is now
  best on GMN" was one. Comparisons between methods need several seeds per run, or at
  least the bootstrap intervals beside every number.

- 2026-11-27: **EconBERTa diverged, and why.** All three EconBERTa runs scored 0.0: every
  weight tensor was NaN. The Trainer had hidden it, because it leaves NaN losses out
  of its logged average (`logging_nan_inf_filter`), so train_loss read 0.175. Diagnosis,
  one change at a time: one GPU instead of two still diverged (loss 1.42, 0.41, then
  NaN at step 30, gradient norm 1.7 just before, so not an exploding gradient); a
  forward pass over every training sentence on the untrained model gave no NaN, and no
  batch lacked labels, so not the data; a manual loop showed the word-embedding output
  NaN after the very first optimizer step. Cause: **the `worldbank/econberta`
  checkpoint is stored in float16, and transformers 5 loads a checkpoint in its stored
  dtype**, so training ran in plain float16 without loss scaling, where AdamW's update
  divides by a second moment that rounds to zero. `bert-base-cased` is float32, which is
  why only EconBERTa broke. Fix: `train_bert.py` loads every base with
  `dtype=torch.float32`; it also now stops with an error, saving nothing, if any weight
  is NaN after training, and `--log-nan` logs every 10 steps with NaN kept.
- 2026-11-27: **EconBERTa against BERT**, both trained on the same Kaggle GPU after the
  float32 fix (models in `models_kaggle/models/*_econberta`). FiNER-ORD test F1: A 0.810,
  B 0.817, C 0.824 (BERT on the GPU: 0.820, 0.817, 0.835). Best validation F1 on our own
  data: B 0.967, C 0.962 (BERT about 0.946). Article-level F1, all types, run C:

  |           | Setser random | Setser source | GMN   | Fishman | Citadel | Mason | Mason source |
  | --------- | ------------- | ------------- | ----- | ------- | ------- | ----- | ------------ |
  | BERT      | 0.932         | 0.921         | 0.808 | 0.721   | 0.791   | 0.873 | 0.705        |
  | EconBERTa | 0.907         | 0.932         | 0.821 | 0.751   | 0.818   | 0.831 | 0.723        |

  Five sets up and two down, every gap within 0.042 and inside the 0.08 that one run
  moved between CPU and GPU, and the bootstrap intervals overlap everywhere. **No
  measurable gain from economics-paper pretraining on this commentary**, on single runs.
  Run A (FiNER-ORD only) behaves the same way. Mention-level errors for run C: 538
  against 609 for CPU run C. Sources do not improve: 0 of 40 data products, 0 of 11
  series, 0 of 41 titles found, and data products are typed organization even more
  often (24 against 13). Settling a gain this small needs several seeds per base.

- 2026-11-27: **Three seeds of run C per base** (42, 1, 2; `train_bert.py --seed`, the
  new ones named `*_s1`, `*_s2`), all on the same Kaggle GPU, 0 NaN weights. Article-level
  F1, all types, mean (sd) over seeds:

  |            | Setser random | Setser source | GMN           | Fishman       | Citadel       | Mason         | Mason source  |
  | ---------- | ------------- | ------------- | ------------- | ------------- | ------------- | ------------- | ------------- |
  | BERT       | 0.941 (0.009) | 0.921 (0.014) | 0.787 (0.021) | 0.714 (0.016) | 0.788 (0.031) | 0.863 (0.015) | 0.695 (0.008) |
  | EconBERTa  | 0.919 (0.010) | 0.928 (0.008) | 0.828 (0.009) | 0.735 (0.018) | 0.831 (0.011) | 0.834 (0.011) | 0.713 (0.011) |
  | difference | -0.023        | +0.007        | +0.041        | +0.021        | +0.043        | -0.030        | +0.018        |

  Seed-to-seed spread is 0.01 to 0.03, well under the 0.08 CPU-to-GPU gap, so that gap
  was mostly hardware, not seed. **The difference depends on the writer and keeps its
  sign across seeds**: on GMN every EconBERTa seed beats every BERT seed, on Setser
  random and on Mason random every BERT seed is at least as good as every EconBERTa seed.
  Averaged over the seven sets EconBERTa is +0.011. FiNER-ORD test: BERT 0.835/0.829/0.827,
  EconBERTa 0.824/0.817/0.814, so BERT is ahead there on every seed. **Reading: no overall
  gain, but a small, reproducible one on GMN and Citadel, the two writers furthest from
  Setser's style, and a small loss on Setser and Mason.** Seeds measure training noise
  only; the per-set bootstrap intervals (which sample articles) are still wider than
  these gaps, so with 3 to 10 articles per set this does not settle which writer
  effect is real. Source stays near zero for both: BERT finds 1 of 3 Setser-source and
  1 of 10 GMN sources on every seed, EconBERTa none on any seed, and neither finds any of
  the 62 sources in Mason source.

- 2026-11-27: **Speech test sets, the proposal's held-out genre**: `bis_test` (6 BIS
  central bankers' speeches of 2025, 248 paragraphs, 12,869 words) and `fed_test` (6
  Federal Reserve Board speeches 2017-2025, 122 paragraphs, 13,895 words). The BIS
  collection reposts Fed speeches, so the BIS draw excludes every speech whose
  description names the Board of Governors or a Federal Reserve Bank (115 of 743);
  the two sets cannot overlap. Each is random.Random(0) over its pool, first 6 of at
  least 400 body words, the 6 Fed parser build speeches excluded
  (`doccano/<set>_articles.json`). Drawing them found three parser gaps, all fixed
  before labelling (scripts/README.md): BIS endnotes as number-only blocks, BIS
  footnotes as numbered bullets, Fed reference lists kept as body. Labelled as for
  Mason: Opus (A) and Sonnet (B) independently from the guideline, 295 spans agreed,
  17 differences decided by Claude (`review/speech_review.md`; the decisions and
  reasons are in the apply script's table). Gold: 123 mentions in BIS (53
  organization, 39 place, 27 person, 4 source), 177 in Fed (114 organization, 23
  place, 28 person, 12 source), in doccano as `bis_test_ner` and `fed_test_ner` for
  Isaac's check. Calls a person should look at: "Reserve Bank(s)" and "Federal Reserve
  Banks" left unlabelled as not naming one body (8 spans, no decision covers it);
  "Statement on Longer-Run Goals and Monetary Policy Strategy" a source (decision 15)
  and not a policy (decision 8); "UK Pensions Regulator" split into UK and Pensions
  Regulator; "Financial Stability overview" unlabelled. Speeches name few sources in
  the body once footnotes and reference lists are out. Isaac checked both projects and
  accepted every call; a pull of both projects matches the gold files span for span.
- 2026-11-27: **Scores on the speech sets.** Article-level F1, all types [bootstrap
  interval]; run C rows are the mean over seeds 42, 1, 2 (sd):

  |                              | BIS                | Fed                |
  | ---------------------------- | ------------------ | ------------------ |
  | word list                    | 0.547 [0.33, 0.81] | 0.579 [0.51, 0.64] |
  | GLiNER zero-shot             | 0.375 [0.29, 0.44] | 0.500 [0.43, 0.58] |
  | BERT A (FiNER-ORD only, GPU) | 0.823 [0.70, 0.88] | 0.771 [0.71, 0.82] |
  | BERT B (GPU)                 | 0.852 [0.75, 0.90] | 0.758 [0.68, 0.84] |
  | BERT C, 3 seeds              | 0.850 (0.021)      | 0.784 (0.017)      |
  | EconBERTa A                  | 0.836 [0.65, 0.91] | 0.747 [0.69, 0.80] |
  | EconBERTa B                  | 0.901 [0.83, 0.94] | 0.818 [0.75, 0.88] |
  | EconBERTa C, 3 seeds         | 0.889 (0.016)      | 0.807 (0.010)      |
  | Claude (Opus 5.5, prompted)  | 0.963 [0.90, 0.99] | 0.921 [0.91, 0.94] |
  - **EconBERTa is ahead on both speech sets**: +0.039 on BIS, where every EconBERTa
    seed beats every BERT seed, and +0.023 on Fed, where the seeds overlap. This fits
    the earlier pattern: it gains on GMN, Citadel and now central-bank speeches, the
    writing furthest from Setser's blog and closest to its economics-paper pretraining.
  - **Our training data helps BERT little here**: A to C is +0.03 on BIS and +0.01 on
    Fed, inside the intervals. Speeches are closer to FiNER-ORD's news than to blogs.
  - **No fine-tuned model finds a source** (3 in BIS, 10 in Fed: the Summary of
    Economic Projections / SEP, Monetary Policy Report, JOLTS, GDPNow, PMI, titles).
    Claude finds most (0.67, 0.75).
  - **Errors (run C, GPU)**: the largest group is false positives on named programmes
    and exercises, which decision 8 leaves unlabelled: SWES, CNRF, DORA (BIS); SCB,
    CCAR, BTFP (Fed); and GFC. The model types them organization. Second on Fed is
    "Reserve Bank(s)" (9 of 10 "ambiguous institution" false positives), the call made
    for this set; if the guideline labelled them, Fed scores would rise. Misses are
    mostly sources and titles.
  - The Claude row is inflated more than on any other set: this gold was labelled by
    Opus and Sonnet and decided by Claude, and Isaac accepted it, so Claude is scored
    against its own conventions. No gold here is free of Claude.

- 2026-11-28: **spaCy baseline** (`spacy_predict.py`, `en_core_web_trf` 3.8.0, the
  proposal's pretrained general-NER baseline). OntoNotes labels mapped onto ours before
  any score was seen: PERSON, ORG, GPE/LOC/FAC to place, WORK_OF_ART to source; NORP
  dropped (decision 1) with the other labels; a leading "the" and a trailing possessive
  trimmed (span rules 2 and 5). **It is much stronger than expected**: strict
  mention-level recall 0.97, 0.94, 0.75, 0.84, 0.81, 0.93, 0.77, 0.85, 0.88 over the nine
  sets. On the seven held-out sets that is at least BERT C's mean recall on six (higher
  on Fishman, Citadel, Mason, Mason source and Fed, level on BIS) and lower only on GMN
  (0.75 against 0.81); EconBERTa C is ahead of it on GMN, Fishman and BIS, level on Fed. Within
  the intervals, an off-the-shelf model recalls about as much as our fine-tuned ones.
  Fine-tuning buys precision more than recall (spaCy's precision is 0.69 to 0.93), and
  source is still the gap: spaCy recalls 0 to 25% of sources, the fine-tuned models
  almost none.
- 2026-11-28: **spaCy's errors by cause** (`error_analysis.py --model
spacy_en_core_web_trf`): 805 mention-level errors over the nine sets, against 699 for
  BERT C and 604 for EconBERTa C (GPU, seed 42). By kind it has fewer misses than BERT C
  (208 against 230) and many more false positives (340 against 210). **The extra errors
  are disagreements with our conventions, not missing names**, the things the
  guideline's decisions settle and fine-tuning teaches:
  - "Treasury" meaning the bonds typed organization (41; span rule 5);
  - groupings of states typed organization, not place (EU, G7, OPEC, GCC, ASEAN,
    PIIGS; decision 2), and the Yiwu market hall YITC (decision 21): 46 metonymy errors
    against BERT C's 27;
  - named programmes and concepts as organizations: SCB, SWES, GFC, HQLA, BTFP, QE
    (decision 8): 91 acronym errors against 39 for EconBERTa C;
  - rivers, mountains and valleys as places (decision 9): 21 under physical geography,
    plus Yarlung Tsangpo (12) and Great Bend (8) that the cause rules file as other;
  - capitalised generic nouns ("Agency", "Agencies", 18) and "U.S. Treasury" as one
    organization where the gold has U.S. as a place (15 of its 152 nested-name errors).
    It does better on bare surnames (23 errors against 40 and 41). **Our own mapping costs
    it about 8 spans**: trimming a trailing possessive cut "McDonald’s" and "Moody’s",
    and trimming "the" cut "The Economist", whose "The" is part of the name (span rule
    5). Left as fixed before scoring; noted here rather than tuned away.
- 2026-11-28: **A post-hoc fix of that mapping made spaCy worse** (`spacy_predict.py
--variant posthoc_edges`, written after the error analysis): no possessive trim, and
  a capitalised mid-sentence "The" kept. Strict recall fell on 7 of 9 sets and was
  level on 2 (Fed 0.881 to 0.808, BIS 0.854 to 0.797; up to 13 fewer true positives).
  The premise, that spaCy leaves a possessive outside its spans, was wrong: it puts it
  inside multi-word names ("Federal Reserve's" 7 times, "Federal Open Market
  Committee's", "Bank of England's"), so the planned trim was right far more often than
  it cut a name like "McDonald’s". The planned mapping stays the spaCy baseline; no
  third version, since that would be tuning on the test sets.
- 2026-11-28: **Agreement sample for Sicheng** (`agreement_sample.py`). No set of labels
  here is free of Claude: even the Setser gold, labelled from scratch, was corrected in
  place in doccano during the Claude review, and no copy from before it was kept. So
  Sicheng's labels are the project's only model-free ones. `draw` took 120 paragraphs
  of at least 15 words from the nine test sets (Setser random 25, Setser source 10,
  GMN 15, Fishman 15, Citadel 5, Mason 10, Mason source 10, BIS 15, Fed 15; seeded,
  in article order; 9,453 words). Doccano runs only on Isaac's machine, so `html` builds
  a single offline labelling page instead (select, keys 1-4; selections snap to whole
  words and keep an abbreviation's last full stop, the two commonest doccano slips;
  autosave, export in doccano's JSONL shape). `score` reports the annotator against
  the gold, and every model against both the gold and the annotator on the same
  paragraphs; a dry run with the gold as the annotator gave 1.00 and filled every row.
  Sample, page and instructions are in `internal/ner_metadata/agreement/`, sent to
  Sicheng directly since they hold article text.
- 2026-11-29: **The word split is neutral for BERT, not for EconBERTa.** Both bases get
  `predict.words` output with `is_split_into_words=True`, in training and in
  prediction alike. For BERT's WordPiece that gives exactly the subwords of the raw
  text (its own pre-tokenizer splits punctuation the same way). For EconBERTa's
  SentencePiece every pre-split word gets a word-start marker, punctuation included:
  "(Libor-OIS)" is `▁( Lib or - OIS )` as raw text but `▁( ▁Libor ▁- ▁OIS ▁)` pre-split,
  and "3.5%" ends `▁%`. Fine-tuning sees the same form at both ends, so it is
  consistent, but it is not the spacing EconBERTa was pretrained on, a handicap BERT
  does not have. Not measured. Testing it means feeding our paragraphs as raw text and
  mapping subwords to words by character offset (FiNER-ORD exists only as tokens, so it
  would stay pre-split), then retraining EconBERTa.
- 2026-11-29: **Figures** (`plots.py`, from the training logs and score files only;
  written to `internal/ner_metadata/figures/`): `training.png` (training loss and
  validation F1 by epoch, runs A, B, C, both bases, run C's three seeds), `recall.png`
  (strict recall on the nine sets, seed mean and range for BERT C and EconBERTa C, spaCy
  and Claude as reference points), `by_type.png` (recall by type, pooled). What the
  training curves show: training loss is flat after epoch 1 on every run, and
  validation F1 is still rising slightly at epoch 3 on most runs (the best checkpoint is
  epoch 3 in 7 of the 10, epoch 2 in the other 3), so 3 epochs may be slightly short, by about a point of
  validation F1 at most. EconBERTa's run C validation F1 is above BERT's on all three
  seeds. Run A EconBERTa starts far lower (0.71 after epoch 1 against 0.81) and catches
  up by epoch 2. Pooled over the nine sets, source recall is 0.02 (BERT C), 0.00
  (EconBERTa C) and 0.08 (spaCy) of 176 mentions.
- 2026-12-02: **Inter-annotator agreement** (Sicheng, blind, from GUIDELINE v0.6, all
  120 sample paragraphs marked done; `agreement_sample.py score`). Against the gold:
  strict mention-level F1 0.944 (recall 0.930, precision 0.959; 228 gold mentions).
  By type: place 0.99, organization 0.95, person 0.84, source 0.77 (14 mentions). By
  set: 1.00 on Setser random, GMN, Citadel and BIS; lowest Mason 0.84 and Fed 0.86.
  The 20 disagreements: 8 bare surnames in Mason he left out (Keynes, Mehrling,
  Fazzari, Petersen and others); "Reserve Bank(s)" labelled organization (3), where
  the gold had left them out; source edges ("Treasury International Capital (TIC)",
  "CCTV Xinwen Lianbo" as one source, "S&P Global" as source); "the Board" missed once;
  "London" for "City of London". **Every model scored against his labels loses 0.02 to
  0.04 F1 against its score on the gold**, about the size of the gap between the two
  annotators, so the model-labelled gold inflated scores only a little. **Claude's lead
  survives model-free labels**: F1 0.93 against his labels, against 0.87 for BERT C and
  EconBERTa C (seed 42), and it agrees with him about as well as he agrees with the
  gold. Caveats: one second annotator; 228 mentions; the guideline he used was itself
  refined through Claude's review passes.
- 2026-12-02: **Decision 25, from that disagreement** (GUIDELINE v0.7): a capitalised
  name for a specific body or a fixed set of bodies is an organization, so "Reserve
  Bank(s)" and "Federal Reserve Banks" are. Isaac's decision, after Sicheng's labels
  disagreed with the call made for the Fed set. 8 spans added to
  `gold/fed_test_reviewed.jsonl` (all in jefferson20241009a; no other gold set had
  one) and to the doccano project (a pull matches the file); the file before the change
  was kept aside. The Fed set was rescored for every model: recall Claude 0.85 to 0.82
  (it had followed the old call), BERT C 0.85 to 0.86, EconBERTa C 0.88 (unchanged),
  spaCy 0.88 to 0.89; agreement F1 0.944 to 0.951. Fed numbers earlier in this log
  predate the change; `RESULTS.md` and the figures are current.
- 2026-11-28: **One results file for the write-up**: `results_table.py` writes
  `internal/ner_metadata/scores/RESULTS.md` from the score JSONs only. Strict
  mention-level recall comes first, as the proposal's primary metric, then precision,
  F1, article-level F1 and recall by type, all nine sets and ten model rows (seed rows
  as mean (sd)), with the caveats next to them. Re-run it after any rescoring; it is not
  edited by hand.
- 2026-12-04: **Inference without PyTorch.** `export_onnx.py` writes `model.onnx` next to
  the served model's `model.safetensors` (float32, 702 MB) and `runtime.py` loads either
  format; `predict.py` and `propose_entities.py` take `--runtime` and default to ONNX
  when the file is there. The ONNX run in an environment with no PyTorch gave the same
  mentions as the committed `data/entities/mentions/`: 2,000 of 2,000 spans and types
  over 26 articles, 4 scores differing by 0.0001. The model keeps its identity: `weights`
  is still the sha256 of the safetensors file, recorded in `onnx.json`. Installed size
  59 MB (onnxruntime) against 642 MB (torch). **8-bit quantization does not work**: on
  the nine gold test sets (1,815 paragraphs, person, organization and place, exact
  match) the quantized model shared about a third of its spans with the original (2,563
  differing) whether every layer or only the matrix multiplications were quantized, so
  there is no smaller file. Two things the export has to get right, both hit: the
  exporter drops `token_type_ids`, which this model ignores, and it leaves the PyTorch
  model in training mode, so the reference output must be taken before exporting.

## What the first survey showed

A capitalised-span survey of two Citadel Securities notes, one Fishman Substack post
and three Global Money Notes PDFs, done before the scope was fixed:

- **Each new parser has to cut boilerplate and mark headings.** In the GMN PDFs the
  most frequent spans were disclaimer text ("Credit Suisse" 53 times, "AFSL" 30), and
  the contributor sidebar is interleaved with the body. Citadel ends in a legal
  footer and opens sections with all-caps sentences. Fishman's headings are title
  case and his footnotes are prose with entities in them.
- **Name variants and misspellings are normal, not rare**: "Chad Brown" for Bown
  (Setser), "Warren Buffet" and "Council of Foreign Relations" (GMN), PBOC and PBoC.
- **Groupings of states are frequent outside Setser**: BRICS, GCC, G7 and OPEC are
  the commonest names in the GMN sample after the disclaimers.
