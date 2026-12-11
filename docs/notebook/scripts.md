# Lab notebook: scripts

The dated record of what was tried, measured and dropped in `scripts/`. Entries are kept
as written; newer work is in the dated sections further down. The short reference for what
is in the folder and how to run it is `scripts/README.md`. Paths in older entries are
written relative to `scripts/`.

Scripts for turning public source material into annotation-ready Markdown.
Outputs go to `internal/`, which is gitignored — text stays local, only the
scripts are versioned.

## Current scope

Parsers live in `parsers/`, one per source, over the shared `parsers/common.py`.
Extractors live in `extractors/` and read only the text the parsers write.
Before 2026-11-09 these were `cfr_extract.py`, `substack_extract.py`,
`extract_lib.py` and `extract_metadata.py`, and older notes below use those names.

`parsers/cfr.py` handles CFR "Follow the Money" articles (Brad Setser).
`sources_followthemoney.csv` is the registry of the 20 articles the team is
annotating, with the per-owner year assignment.

```bash
python scripts/parsers/cfr.py --owner sicheng      # 2020 + 2024 set
python scripts/parsers/cfr.py --year 2020
python scripts/parsers/cfr.py --all                # all 20
python scripts/parsers/cfr.py --url https://www.cfr.org/articles/<slug>
python scripts/parsers/cfr.py --owner sicheng --no-cache   # force refetch
```

Output: one `YYYY-MM-DD_<slug>.md` per article in `internal/extracted/`, plus
`_manifest.csv`. Raw HTML is cached in `internal/.cache_html/` so re-runs do
not re-hit CFR.

## Verified working (2026-09-30)

Ran against all 7 articles in the 2020/2024 set. All 7 succeeded, 951–2007
words each, first and last paragraph checked by hand against the live pages.

| What | How | Notes |
|---|---|---|
| Fetch | `urllib` + browser UA | No 403, no JS rendering needed, no auth. Server-rendered HTML contains the full body. |
| Body | `<p class="rich-text ...">` | The only selector needed. Catches body text and the trailing footnotes; picks up no nav or boilerplate. |
| Metadata | JSON-LD in the `parsely-*` script tag | Gives headline, author, `datePublished`, `dateModified`, `articleSection`. |
| Inline citations | `<a>` inside body paragraphs, kept as Markdown | Essential — Setser argues by hyperlink, so the cited paper is the evidence node. |
| Figures | `<figure><img src>` on `static.cfr.org` | The **filename is usually the chart title**, URL-decoded. No `<figcaption>` exists, so this is the only caption source. |

Dependencies: Python stdlib only. `bs4`, `lxml`, and `trafilatura` are not
installed in this environment, which is why the parser is regex-based.

## Subject facets

The role axis (`schema_map.yaml`) says what a node *does* in an argument. The
subject axis says what it is *about*, so a question on one topic does not have
to read all 358 nodes.

- `facets.yaml` — the closed vocabulary. 89 terms over five facets: `variable`,
  `geo` (split into subject/counterpart, which is how "bilateral" is expressed),
  `instrument`, `data_basis`, `sector`.
- `competency_questions.yaml` — the ten question shapes that **govern** the
  vocabulary. A term is admitted only if some question needs it to
  discriminate. The `example` blocks are hand-verified fixtures and double as
  the regression suite.
- `label_facets.py` — assigns terms to nodes.

```bash
python scripts/label_facets.py --dry-run --docs setser_aug_14_24   # no API call
python scripts/label_facets.py --limit-docs 2                      # cheap trial
python scripts/label_facets.py                                     # label all
python scripts/label_facets.py --report                            # distribution audit
python scripts/label_facets.py --eval                              # score vs fixtures
```

Output: `data/node_facets.csv` (one row per node/facet/value, with a `source`
column) and `data/review_facets.md` for everything it could not map. Responses
are cached in `internal/.cache_facets/`, same as the HTML cache.

Three properties worth keeping if this is ever rewritten:

1. **The vocabulary is closed, structurally.** Allowed values are compiled into
   a JSON-schema enum built from `facets.yaml` at runtime, so the model cannot
   return a term that is not in the file and the schema cannot drift from it.
2. **One call per document, all its nodes together.** Many nodes are elliptical
   and only make sense in context — `setser_aug_14_24#SC` ("the methodology was
   already changed at a convenient moment in 2015") is a balance-of-payments
   claim that never says so. This is why the labeller is a model, not a regex.
3. **Hand beats model.** Rows with `source: hand` are never overwritten, not
   even by `--force`.

### Verified working (2026-10-15)

| What | Status |
|---|---|
| Vocabulary | 89 terms; **zero unattested** — every term matches at least one node under word-boundary matching |
| CQ cross-refs | Facet `cq:` lists and question `facets:` agree in both directions |
| Fixtures | All 50 `must_return` / `must_not_return` node refs resolve against `data/nodes.csv` |
| `--dry-run` | ~2,900 input tokens per document, ~2,350 of it the cacheable vocabulary prefix |
| `--report` | Distribution + saturation audit, flags any term over the 0.40 threshold |
| `--eval` | Scores strict and one-hop-expanded recall separately; reports `must_not_return` leaks |
| Skip / `--force` / hand rows | Tested: re-run skips labelled docs, `--force` drops only `llm` rows, hand rows survive and shadow new model rows |
| Real labelling run | all 20 docs, 359 nodes, 1,548 assignments, **0 review issues** — no invalid terms, no cardinality violations, no node needing variable inheritance |
| Fixture recall | **40/47 (85%) strict, 41/47 (87%) expanded** across all 20 docs, 0 `must_not_return` leaks — see the contamination caveat |

**Regex baseline: 15% strict / 17% expanded recall, 0 leaks.** Measured by
feeding `validate()` labels from naive word-boundary `aka` matching instead of
the model. This is the number the labeller has to beat, and it confirms the
eval discriminates rather than passing anything. It also quantifies the case
for rule 2 above: pattern matching misses nearly every elliptical node.

**The first 100% did not generalise.** An early run labelled 2 documents and
scored 15/15 on the fixtures those documents covered. Across all 20 it is
**40/47 strict, 41/47 expanded**. The 7 remaining misses are honest labelling
disagreements, not bugs — e.g. `setser_sep_20_19#P3` ("excess saving generates
surplus pressure") was labelled `geo: global` because that is what the claim
says, while CQ1 expects it under `geo: china`; it is reachable only by one-hop
expansion from the China mechanisms it feeds. Either the label or the fixture
should move, and that is a judgement call for a human.

**And the measurement is still not clean.** The labels for those two documents
were produced by a model session that could read `competency_questions.yaml`,
and the same session wrote those fixtures. So it
is the labeller grading against its own answer key. What the run does
establish: the pipeline works end to end, the vocabulary is sufficient to
express every fixture, and the labels are internally consistent. What it does
*not* establish is what an uncontaminated labeller would score. For that,
either label with a process that cannot see the fixtures, or add fixtures
after labelling. Treat 15% (regex) as the floor and 100% as not yet a result.

**What the two documents were chosen to test.** They are the two the regex
baseline failed hardest on — `setser_jun_14_19` (bilateral + sector: 0/4 and
0/5) and `setser_aug_14_24` (measurement critique: 1/7). Both now score full
recall. The sharpest single result is CQ6: its five nodes carry *identical*
`geo` and overlapping `variable`, and are separated only by `data_basis`
(customs vs. balance-of-payments vs. enterprise-reporting). That is the facet
no general framework would have suggested, doing the work it was added for.

Bilateral encoding also behaves: 19 of 39 nodes carry a `geo_counterpart`, all
19 in the bilateral article and none in the single-country measurement article.

**No API key needed.** `--import-json` ingests the same payload the API would
return, through the same validation, caps, inheritance and provenance. An
assistant subscription is **not** API access, so this is the route when there
is no key — the two-document run above went this way,
with the payload kept in `internal/` alongside the other local artifacts.

**SDK note.** The installed `anthropic` is 0.34.2 (2024) and is broken —
`httpx` and `anyio` are missing, so it does not import. It also predates
structured outputs. Before the first API-backed run:

```bash
pip install -U anthropic
```

`label_facets.py` targets the current API (`claude-opus-5`, adaptive thinking,
`output_config.format`) and exits with that instruction rather than a stack
trace if the SDK is too old.

### Known gaps

- **`aka` forms need word boundaries.** Nineteen are three characters or
  fewer. Substring matching is nonsense on them: `ev` hits 42 nodes via "even",
  "revenue" and "level" while matching zero real words, and `us` hits 175 via
  "surplus", "because" and "thus" against a true count of 64. The labeller
  never reads `aka` (it reads `def`), so this only bites a regex pre-pass.
- **Saturation needs a fuller corpus.** On the two-document run
  `export-volumes` (44%) and `current-account` (41%) trip the 0.40 threshold.
  That is an artifact of labelling two single-topic articles, not real
  saturation — re-read it once more documents are in.
- **`variable` inheritance is untested.** All 39 nodes got a variable
  directly, so the inheritance path has not run on real labels yet.
- **`variable` inheritance is a guess.** Nodes the model leaves without a
  variable inherit their document's two most common ones, marked
  `source: inherited` and listed in the review file. Audit those by hand.
- **`concepts.yaml` is still 9 of 358 nodes.** Facet filtering buys a constant
  factor; concept-level dedup is what makes cost flat as the corpus grows.
  That remains the larger win.

## Signed edges and graph indices

`graph_indices.py` does the two things the causal-map literature prescribes
that we were citing but not doing.

```bash
python scripts/graph_indices.py            # write artifacts + report
python scripts/graph_indices.py --print    # also dump the report
```

Writes `data/edges_signed.csv`, `data/variable_map.csv`,
`data/graph_indices.json`, and the report at `data/graph_indices.md`.
`export_obsidian.py` picks up the JSON and puts each term's graph position on
its subject hub note.

**Axelrod (1976) — explicit signs.** Every edge gets +1 (backs), -1 (pushes
back) or 0. The parser's `polarity` column already determined this perfectly —
no edge type mixes polarities — so the table only makes it numeric and
summable. 271 supporting, 67 attacking, 2 neutral: **20% of his edges push
back**, which is the size of the concede-something habit, measured.

`defers` is 0 rather than -1 deliberately: setting a question aside for a
future post neither backs nor attacks, and scoring it as an attack would
overstate how much he concedes.

**The sign is argumentative, not causal.** It means *backs* / *pushes back on*,
not *increases* / *decreases*. Axelrod signed causal assertions between
variables; our edges are support/attack between claims. Conflating the two
would be a category error, and it is the first thing to get wrong here.

**Özesmi & Özesmi (2004) — indices.** Density, in/out degree, centrality,
transmitter/receiver character, MacDonald's hierarchy index — per article,
corpus-wide, and per facet term.

| | this corpus | Özesmi & Özesmi |
|---|---|---|
| variables per map | 17.9 ± 3.9 | 23 ± 2 |
| connections per map | 17.0 ± 3.5 | 37 ± 3 |

Comparable in size, roughly half as densely connected — the expected signature
of an argument map against an elicited FCM, which closes feedback loops where
these deliberately do not.

### The finding worth keeping

`customs` runs 45 out / 21 in (bias **+0.36**); `balance-of-payments` runs 34
out / 33 in (bias **+0.01**). He argues **from** customs data and **about**
balance-of-payments data. Customs is a premise he never defends; BoP is a
contested object. That is his measurement-critique stance falling out of graph
structure rather than being asserted — and it is the strongest evidence that
`data_basis` earned its place, since no other facet separates those claims.

Also: `trade-agreements` at **-1.0** (0 out, 3 in) — trade deals are only ever
something he argues toward, never a premise he reasons from. And
`global-imbalances` at -0.27 against `manufacturing-trade-balance` at +0.11:
he argues from the manufacturing surplus toward global imbalances, which is
the March 2024 argument in one number.

### Two things not to misread

- **Hierarchy index ~0.025 does not mean the maps are flat.** MacDonald's h
  normalises by N³ while the variance it sums grows with N, so it approaches 1
  only for a *star* — one node with outdegree near N-1. It measures star-ness,
  not layeredness. Peak outdegree here is about 4 of a possible 16, so near-zero
  is correct. (An earlier draft of this script predicted the opposite; it was
  wrong.) The variable-level map scores 0.56, where a few variables genuinely
  do dominate.
- **`transmitter_bias` washes out for ubiquitous terms.** `us`, `china`,
  `tariffs`, `import-volumes` sit on both ends of most edges and land near 0,
  where the number says nothing. Read bias for mid- and low-frequency terms,
  centrality for the common ones.

### Known gaps

- **The variable map is a projection, not a causal model.** A true Axelrod map
  needs the direction of effect *between variables* — "weak domestic demand
  raises the surplus" — and that sign lives in mechanism prose, unannotated.
  Adding `causal_sign` to mechanism nodes is the next annotation pass, and it
  is what would let the graph answer "if saving rises, what happens to the
  surplus?"
- **Nothing here is Kosko.** Fuzzy cognitive maps need edge *weights* to run as
  a dynamical system. We have none and will not invent them. Sign-only is what
  Axelrod's original was.
- **19 isolated nodes, all `question` nodes** — the known mermaid `~~~`
  artifact. Not a data problem, but every map's question node is unreachable by
  traversal.
- **Bidirectional pairs in the variable map** (`import-volumes` →
  `goods-trade-balance` 18, and the reverse 17) are an artifact of projecting
  argument chains, not evidence of feedback.

## Traceability

`trace.py` makes the chain from any claim back to its source visible, and
audits how much of the corpus actually has one.

```bash
python scripts/trace.py setser_aug_14_24#P2   # one claim, full chain
python scripts/trace.py --audit               # corpus-wide report
python scripts/trace.py --match-urls          # re-solve the URL join
```

The chain has six links, and each needs its own provenance:

| link | coverage |
|---|---|
| claim → authored map line | **358/358** (100%) — every node locatable in `mermaid_code/*.mmd` |
| claim type | **336/358** READ from the map (94%); 22 inferred by keyword |
| edge relation | **139/340** READ from a label (41%); **201 inferred** |
| article → published URL | **20/20** articles, all verified by opening the page; 358/358 claims reach one (100%) |
| article → passage | **69/359 anchored (19%)**, 270 candidate, 20 unlinked |
| claim → subject facets | 358/358, each with `source` and `model` |

Every claim note now states its own provenance: the authored map, whether the
article has a URL at all, whether its type was read or inferred, and the
`trace.py` command for the full chain.

### What this fixed

**Inferred edges were invisible.** 201 of 340 edges carry no label in the
source map and were defaulted by `schema_map.yaml` — and the vault rendered
them identically to the 139 read off the page. They now carry
`_(relation inferred - unlabelled in the map)_`, 402 markers across the notes
(201 × 2, once in each direction). Before this, 59% of the graph's relations
looked like claims about what the author wrote when they were claims about what
the pipeline assumed.

### What is still broken, honestly

**1. Article URLs: 5/20 → 20/20, claims reaching a source 20% → 100%.**

The `plain` and `banner` maps carry no `%% url:` comment, so the parser had a
URL for only the five `meta` maps. All 20 URLs sit in
`sources_followthemoney.csv`, and the relation is 1-1 — but matching each map
*independently* fails, because the registry's `date_label` is month-granular
and wrong in three places, and `plain`-family titles are the annotator's
*question* rather than the headline.

Solving it as **one 1-1 assignment** over all 20 does work. `--match-urls`
runs a Hungarian assignment weighting title similarity 3× against date
agreement 1× (a headline shares vocabulary with the question even when
paraphrased; a wrong date is simply wrong), and prints the evidence per pair:

```
setser_dec_15_17   2017-12-15  June 2018   0.67  0.00   0.83  strong - title
                   -> Why Trade Balance Still Matters
setser_aug_13_19   2019-08-13  Aug 2019    0.20  1.00  -0.10  strong - date + subject
                   -> When It Comes to Exporting Manufactures Europe Is Now the One from Mars
```

**14 of 15 carried by direct evidence; 1 by elimination alone.** The solver
reads `%% url:` from the `.mmd` files rather than from `documents.csv`, so it
never consumes its own output and stays reproducible.

The confirmed result lives in **`scripts/source_urls.yaml`**, hand-maintainable
beside `schema_map.yaml` and `concepts.yaml`, with an `evidence:` note on every
line so any match can be challenged without re-running anything.
`parse_maps.py` reads it as an overlay — the map's own `%% url:` always wins,
so a map that later gains one silently takes precedence.

Three registry dates are wrong, and the map dates (from filenames, day-precise)
are authoritative: "Why Trade Balance Still Matters" (June 2018 → 2017-12-15),
"Why Didn't Tariffs Push Up the Dollar?" (July 2024 → 2025-05-05, already in
Known issues), and the third is the open case below.

### Verified by opening every page

```bash
python scripts/verify_urls.py        # -> data/url_verification.md
```

Reuses `parsers/common.py`'s fetch and JSON-LD parsing (so it shares the
`internal/.cache_html/` cache) and compares each page's own `headline` and
`datePublished` against what the overlay asserts.

**20 of 20 confirmed, every published date matching the map's filename date
exactly.** So the map filenames are a reliable date source and the registry is
not: three of its `date_label`s are wrong and none of the maps' dates are.

That settled the one entry that had been assigned by elimination.
`setser_may_10_19` → "What a Difference a Week (or a Weekend) Makes",
datePublished **2019-05-10**. Real article, right date, promoted out of
`needs_review`.

### What opening the pages found instead — now fixed

A worse problem, and one no amount of matching would have caught:
**`setser_may_2_19`'s map did not describe its article.**

The two May 2019 maps are byte-identical, and the content belongs to the May
10 article, not the May 2 one:

| | May 2 — "China Never Stopped Managing its Trade" | May 10 — "What a Difference a Week (or a Weekend) Makes" |
|---|---|---|
| "yuan" | **0** | **17** |
| "deprecia…" | 0 | 7 |
| "reserves" | 0 | 5 |
| "currency" | 2 | 9 |

Both maps ask "will China keep the yuan stable or let it weaken?" and both are
full of reserves, capital controls and depreciation-offsetting-tariffs. That is
the May 10 article. The May 2 article is about managed trade and purchase
commitments and never says "yuan".

So 23 claims were attributed to an article that does not make them, and
"China Never Stopped Managing its Trade" was effectively unmapped.

**`mermaid_code/setser_may_2_19.mmd` has been rebuilt from that article's own
text** — state control of import demand, the sector-by-sector buyer audit
(aircraft, soybeans, oil and gas, autos as the exception), and the
revocability critique that is his actual objection to a purchase deal:
*"if it can be negotiated by government fiat, it can be taken away by
government fiat."* The yuan argument is untouched and still lives in
`setser_may_10_19`.

| | before | after |
|---|---|---|
| duplicate maps | 1 pair | **0** |
| corpus nodes | 358 | 359 |
| edges READ from a label | 139/340 (41%) | **161/344 (47%)** |
| this map's edges labelled | — | **26/26 (100%)** |

Every edge in the new map carries an explicit relation label, which is why
corpus edge provenance rose six points: authoring a map is the one moment you
can stop an inferred relation from existing.

**It is the only model-authored map in the corpus, and that is recorded as
such** — a header comment in the `.mmd` where an annotator will see it, an
`annotation_provenance:` field in `source_urls.yaml`, an *ANNOTATION
PROVENANCE* block in `trace.py`, and an `[!info]` callout on all 24 claim
notes. Every other map was hand-built; this one still needs a human pass.

Re-annotating also exposed a vocabulary gap: `geo` had no `canada` or
`australia`, though the article's two sharpest pieces of evidence are China
shutting down Canadian canola and Australian coal with no tariff at all. Both
terms were added, with the reasoning recorded inline.

**2. Passages: 0 → 69 anchored, via two tiers rather than one.**

```bash
python scripts/parsers/cfr.py --all           # now possible: all 20 URLs known
python scripts/link_passages.py               # -> data/passage_report.md
python scripts/link_passages.py --show setser_aug_14_24#RC
```

Verifying the URLs unlocked this: `cfr_extract.py` could only reach 5 articles
before, and now extracts all 20 — **686 paragraphs**, each with a `<!-- pN -->`
anchor, exactly as the Current scope section intended.

A node's text is the annotator's *paraphrase*, so no string match finds it, and
a semantic match presented as a citation is worse than none. So links are
**graded, and the grade is part of the data**:

| grade | n | what it means |
|---|---|---|
| `anchored` | **69 (19%)** | The claim and the paragraph share a distinctive literal — a figure, a rare proper noun. The shared literal *is* the evidence and a human confirms it at a glance. **This is provenance.** |
| `candidate` | 270 (75%) | Semantic overlap only. A reviewing aid that says "start here". **Not a citation, and never rendered as one.** |
| `none` | 20 (6%) | Nothing matched. |

A literal only counts if it is *rare in that article* — "china", "imf" and
"gdp" appear in most paragraphs and discriminate nothing. An early version
skipped that test and produced anchors like `china` (30 times); the current
rule keeps 112 distinct anchors over 92 rows, mostly figures.

What an anchored link looks like:

```
setser_aug_14_24#RC  [reconstruction]
  Goods surplus understated by ~$300bn, over 1.5pp of GDP; true current
  account surplus close to $700bn — use the customs data

  p29  [anchored, anchors: 300billion 700billion]
    ...the goods surplus in the balance of payments is now about $300 billion
    (over 1.5 percentage points of China's GDP) smaller than it should be...
```

### The by-role pattern is a validity check on the maps

Linkability should not be uniform, and the prediction held:

| role | n | anchored | rate |
|---|---|---|---|
| `evidence_source` | 11 | 8 | **73%** |
| `evidence_data` | 66 | 32 | **48%**, and 0 unlinked |
| `mechanism` | 59 | 8 | 14% |
| `stated_assumption` | 42 | 1 | 2% |
| `hidden_assumption` | 13 | **0** | **0%** |

Evidence anchors because it cites figures and named papers. **A hidden
assumption anchors zero times — which is the correct result**: it is by
definition not stated in the article, so one that quoted the text would be
evidence it was never hidden and the type is wrong. The report flags that
inversion automatically if it ever appears. Nothing is flagged today, so the
annotation passes this test.

`stated_assumption` at 2% is not a failure: those claims *are* in the text,
just as prose without distinctive figures, so they land in `candidate`. The
grade distinction is literal-versus-semantic, not stated-versus-unstated.

### Reviewing the candidates by hand

270 claims have a candidate link, which is not a citation. `review_passages.py`
turns that into a worksheet you can work through in batches.

```bash
python scripts/review_passages.py --worksheet --priority   # 52 items, not 270
#   edit the decision: lines in internal/passage_worksheet.md
python scripts/review_passages.py --apply
python scripts/link_passages.py        # applies the decisions
python scripts/review_passages.py --status
```

**You do not have to review 270.** A candidate is labelled as not-a-citation,
so leaving one is honest rather than a debt — review is opportunistic.
`--priority` selects the 52 where a decision actually buys something, and each
item says why it is in the batch:

| tier | n | why it earns a decision |
|---|---|---|
| warrant types | 15 | `hidden_assumption`, `revised_prior`, `source_credibility`, `accounting_identity` — where the matcher is least trustworthy and the relation is the whole question |
| concept nodes | 7 | carry a concept id, so they recur across articles |
| CQ fixtures | 34 (overlapping) | a competency question *promises* to return these, so if an answer cites a passage, this is the citation a reader checks |

52 items, 26 of them in the `clear` band. The other ~220 can wait indefinitely.

**What you record is a relation, not a yes/no.** Every claim comes from
somewhere in the article; the question is *how*:

| write | relation | meaning |
|---|---|---|
| `s` | states | the paragraph says it |
| `a` | abstracts | the claim compresses or generalises the paragraph |
| `w` | presupposes | the paragraph only works if the claim is true — it is the unstated warrant. **The usual answer for a hidden assumption.** |
| `e` | elsewhere | a real prior of his, grounded in his wider work rather than this article |
| `no` | none | cannot place it |
| `p17 a` | | wrong paragraph — it is p17, relation `abstracts` |

An earlier version of this graded links quoted-or-not, which made `none` the
only possible answer for a hidden assumption. **That was wrong.** A hidden
assumption is abstracted *from* a paragraph: the annotator read it and inferred
the unstated warrant the passage needs. That paragraph is the provenance for
the inference even though it is not where the claim is said.

The matcher proposes a relation from the role type and cannot tell `abstracts`
from `presupposes` — that is the reading judgement the review exists for.

`--apply` records decisions in `scripts/passage_review.yaml`, and
`link_passages.py` treats them as final — **a human verdict is never
re-derived**, the same contract `label_facets.py` has with its `hand` source.

**Ordering is by value, not by document.** Hidden assumptions, priors and
mechanisms come first because those are the machinery `ask.py` reconstructs;
evidence comes last because it already anchors on figures. Within a role, by
`margin` — how far the chosen paragraph beat the runner-up:

| band | margin | n | what it means |
|---|---|---|---|
| `clear` | > 0.10 | 140 | one paragraph won outright; mostly quick yes/no |
| `moderate` | 0.05–0.10 | 46 | |
| `tie` | < 0.05 | 84 | the matcher is guessing — the worksheet prints the runner-up alongside, because that is the comparison you need |

**The relation is usually the interesting part.** Take
`setser_feb_26_20#P1` — "Trade balance = saving − investment. Never stated, but
the argument depends on it" — matched to p5, which argues that tariff
uncertainty cut investment and that weaker investment cuts imports. The
paragraph does not state the identity. But that chain only bears on the *trade
balance* if the identity holds, so p5 **presupposes** it: `w`, not `no`.

The worksheet is written to `internal/` because it quotes article paragraphs;
your decisions are paragraph numbers only, so those are versioned.

### A finding the relations surfaced

Three `hidden_assumption` claims reach **no paragraph in their own article**,
and all three turn out to be priors Setser carries across the corpus rather
than warrants of the article they sit in:

- `setser_aug_14_24#P2` — "Customs data is ground truth — **never argued for**,
  the whole case rests on it". The annotator already said so. And
  `data/graph_indices.md` measures the same thing from graph structure:
  `customs` runs a transmitter bias of **+0.36**, so he argues *from* it
  everywhere and defends it nowhere.
- `setser_jan_31_20#P2` — "The capacity to deliver purchases is the same
  capacity that can withdraw them". Stated almost verbatim in a *different*
  article: the May 2 2019 piece at p46, quoting Book and Scissors — "if it can
  be negotiated by government fiat, it can be taken away by government fiat".
- `setser_2025-07-28#P3` — "A trading partner's surplus drains demand from your
  economy".

That is what the `elsewhere` verdict is for, and it is an argument for the
concept layer: these three are exactly the cross-article priors
`scripts/concepts.yaml` exists to hold, and it is still at 9 of 359 nodes.

### What is still not done

- **The candidate tier is a narrowing, not a citation**, until reviewed. The
  `%% para: p7` convention in new maps would avoid the problem at source for
  anything annotated from here on.
- Every row carries the extraction's `page_sha256`. **Correction (2026-11-09):**
  this hash covers the whole page, so it changes when the article does not. Two
  pages re-fetched that day both had a new `page_sha256` and identical body text.
  Use `content_hash` from `extractors/metadata.py` to detect a changed article.
- `internal/extracted/` is gitignored, so these rows are pointers into local
  files. That is the existing convention (text stays local, derived artifacts
  are versioned), not an oversight.

**3. 22 node types inferred by keyword** (`l6_keyword`), where Level 6 nodes
all share one class and only the header distinguishes a caveat from an opposing
view. Marked in the notes; worth a human pass.

## Walking one article by hand (2026-10-28)

`worked_example.py --doc X [--out F]` writes the article-to-citation
walkthrough. Panels 1 and 3–7 come from `data/`; panel 2, the reading pass, is
hand-written in `worked_example_notes.yaml` and the script prints `WRITE ME`
rather than filling a gap. `--list` ranks the 20 articles by the share of
passage links that reach an anchor, which is the right selection rule: a small
map with good anchoring is one a reader can actually check.

The first one written is `setser_2025-07-07_china-stealth-surplus` (13 claims,
18 links, 57 labels, 7 of 16 links anchored). Doing it turned up five passage
links on that one article that a human pass should change, which is the useful
part:

- **`K` is `anchored` to p28 on the shared literal `7`** — the digit, pulled
  out of "G7". Formally distinctive, substantively nothing, and it is the main
  claim of the article. **A bare numeral should not be able to anchor a
  citation**; `link_passages.py` wants a minimum token length or a digit-only
  exclusion. Score 0.101, the lowest of the sixteen, so the number did say so.
- **`M1` is linked to the paragraph that states the mechanism's *result*
  (p25), not the mechanism (p14).** Generalisable: a mechanism node and the
  paragraph reporting its consequence share more wording than the mechanism
  and its own statement do.
- **`P2` is graded `abstracts` where `states` is right** — it is p26 with the
  hedge removed. It and `P1` are the article's two closest claim-to-sentence
  matches (0.442 and 0.694) and neither reaches an anchor, because every token
  they share with their paragraph is corpus-common. The literal test is
  conservative in the right direction, but these two are the evidence that
  `candidate` is not the same as a weak match — sometimes it is a
  near-quotation the IDF cannot see.
- **`Q` and `P3` are on the wrong paragraph** (p19 and p7; p7 and p26 are the
  better homes). `P3`'s relation, `presupposes`, is right.

Not fixed, and not fixed silently: these are verdicts for
`passage_review.yaml`, which does not exist yet despite being listed as an
overlay. Five of sixteen links wrong on a hand-check is the argument for
building it before anything quotes a link.

### The sixth finding: the relative floor discards a third of all anchors

Reading panel 7 against panel 2 turned up the one that matters. `E1` on the
stealth-surplus article is an aggregate evidence node whose text carries five
figures; `node_passages.csv` gives it three paragraphs. The missing two
clauses — *"about $400 per phone"* and *"net vehicle exports above 6 million"*
— are in the article at p16 and p3, and **both carry the distinctive figure**.

Measured by replaying the linker's own scoring (2026-10-28):

| | |
|---|---|
| anchored-qualified paragraph pairs, corpus-wide | 140 |
| written to `node_passages.csv` | 92 |
| **discarded** | **48 (34%)** |
| claims losing at least one | 31 |
| ... cut by the `[:3]` cap | 6 |
| ... cut by the `0.6 × best` floor alone | 25 |

`keep = [s for s in anchored if s[1] >= best * 0.6][:3]` is the line. **The
cap is almost never what bites; the relative floor is.**

The diagnosis, and it generalises past this one line: a relative score floor
is a *relevance* filter and it is being applied to a *provenance* signal. For
an aggregate evidence node the paragraph supplying the fifth figure will
always score low on cosine, because the claim text is dominated by the other
four — while the figure it shares is exactly as distinctive as theirs.

**But the floor is not pure loss, and this is why the fix is not to raise it.**
Classifying 28 of the 48 discards by what qualified them: 14 were bare
percentages (`#2percent`, `#10percent`, `#25percent` — a tariff rate recurring
through an article clears the `0.15 × n_paragraphs` distinctiveness cap and
identifies nothing), 3 were `!states !united` scoring as "two shared proper
nouns", 2 were `!covid-` plus the number `19`, and **9 were real figures or
named sources** (`#6million`, `#400`, `!buchheit !hagan !imf !lee`).

So the anchor test is over-permissive and the floor is silently compensating
for it. That is the same bug as `K` anchoring on the digit `7` above, seen
from the other end. **The fix is to tighten what may anchor** — exclude bare
small integers, require more than a two-token proper-noun pair for a country
name, repair the `covid-19` tokenisation — and only then let more survivors
through. Raising the floor without that would admit 19 pieces of junk to
recover 9 real ones.

### What was changed (2026-10-28)

Four changes to `link_passages.py`, in the order they matter. `--dry-run`
prints the delta against the existing CSV and writes nothing; use it first.

**1. The figure pattern had no left word boundary.** `(?<![A-Za-z0-9-])` now
precedes it, so a number is no longer read out of the middle of a name — the
`7` of "G7", the `19` of "COVID-19", the `321` of "A321". This is the `K`
finding above, and it was a plain tokenisation bug, not a threshold.

**2. Capitalised words are tested for being names.** `\b[A-Z]...` cannot tell
"Ireland" from the "External" that opens a sentence, and `!external` was
anchoring a claim about China's external position. `learn_names()` measures
how often each token is capitalised across the corpus: real names are at
0.93–1.00 (`ireland` 9/9, `china` 612/612, `apple` 14/15), sentence starts are
not (`external` 0.03, `global` 0.05). Of 1,601 tokens seen three times or
more, 84 clear the bar and 295 are capitalised only sometimes. Below three
appearances there is nothing to measure, so the word is allowed — that is what
keeps `!buchheit` (1/1).

**3. A literal must be rare at both scales, and a lone one must be rarer.**
`distinctive` was per-article only, which cannot see that "United States" is
in 15 of 21 articles. The cut was swept against five anchors known good by
hand and six known junk rather than picked:

| frac | cut | anchored rows | good kept | junk kept |
|---|---|---|---|---|
| 0.15 | 3 | 72 | 3/5 | 0/6 |
| **0.25** | **5** | **115** | **5/5** | **1/6** |
| 0.40 | 8 | 187 | 5/5 | 2/6 |

0.15 is the per-article rule reused without thinking and it throws away
`!apple !ireland` and `!belgian !treasury`. Separately, `LONE_ANCHOR_DF = 2`:
two shared literals are evidence on their own, one is evidence only when it is
unusual, so a claim and a paragraph sharing nothing but `#25percent` (5 of 21
articles) no longer anchor. The one junk survivor at 0.25 turned out not to be
junk — it re-anchored on `!bessent`.

**4. The relative floor is gone**, now that the gates above do the job it was
compensating for. `ANCHOR_MAX = 6` stays as a review trigger rather than a
filter.

Result: **382 rows → 411; anchored rows 92 → 115.** `E1` on the
stealth-surplus article now anchors to all five paragraphs its five clauses
come from.

**Claims reaching an anchor went 69 → 63, and that is the change working.**
For those six, the only anchor was a shared percentage or a numeral. `K` is
one of them and is now `none`: a main claim with no citable paragraph is the
normal case here, because the conclusion of an argument is rarely a sentence
in it.

**Still open.** A multi-word title whose component words are each common is
lost — `!external !sector !report` for the IMF's *External Sector Report* was
removed and nothing replaced it, because literals are unigrams. Phrase
detection would fix it and has not been tried. And the five passage verdicts
above are still verdicts: `passage_review.yaml` does not exist yet.

Second finding, on coverage rather than correctness. 16 of 29 paragraphs carry
no passage link, and the split matters: 4 are connective tissue, 4 illustrate a
premise the article never argues (the map puts that work in `Q`), and **8 are
argument the graph does represent but cannot cite** — p14–p16 (the SAFE/Apple
rebuttal behind `M1`), p22–p23, p18, p27, p29. A retrieval gap, not a modelling
gap, and the same gap the `%% para: pN` convention would close at source.

## Metadata from text (2026-11-09)

`extractors/metadata.py` is a separate step after the parser. A parser knows one
site's HTML and writes text. The metadata extractor reads
only that text, with no HTML, no publisher names and no model, and writes
`data/articles/<id>.json`. The record holds metadata, hashes and citation
locations. Article text stays in `internal/`.

```bash
python scripts/extractors/metadata.py --check   # audit, write nothing
python scripts/extractors/metadata.py --file internal/extracted/<file>.md
```

Run over everything in `internal/extracted/`, it also picks up the Substack post.
The records in `data/articles/` are the 20 Setser articles plus that post.

Re-fetching the post on 2026-11-09 caught an edit the page does not report: p99
and p101 had changed while `dateModified` still showed the publication date. It
is recorded as revision 2, with those two paragraphs listed.

| check, over all 21 extracted files unless stated | result |
|---|---|
| title, date, URL against each page's JSON-LD | 21/21 each |
| authors against JSON-LD (20 CFR pages; the Substack page was not compared) | 20/20 |
| citations against the original HTML, per paragraph (20 CFR, after the fixes below) | 311 of 311, none missed, none extra |
| character offsets return the link label (20 CFR, after the fixes below) | 310 of 310 labelled links; the one unlabelled link has zero width |
| second run with unchanged input | 0 written, 21 unchanged |
| same text, different `page_sha256` | stays revision 1 |
| one paragraph edited | revision 2, reports exactly that paragraph |

The HTML comparison is the independent test, because the extractor never reads
HTML. **The no-frontmatter and plain-text runs matched on 21/21 but are round
trips**: the title and byline they parse were written by our own `render()`. They
show the fallback works on this layout, not on someone else's header.

What it measured about the input, before any of this was built:

- `page_sha256` changes without the article changing, as corrected above.
- `dateModified` equals `datePublished` on all 20 CFR pages, so it cannot show
  an edit. The content hash is the only edit signal we have.
- In the article body alone, the title appears in 1 of 21 files, the author in
  2 and the date in 0. The header has to be part of the text the source extractor
  writes.
- Plain text loses citations: 333 hyperlinks in the body against 10 URLs visible
  as text. A file with no declared reference count gets
  `references_status: unknown`, never "cites nothing".
- A site-neutral paragraph reader over all `<p>`, `<li>` and heading tags found
  776 of the 794 paragraphs but 55% of what it returned was navigation. Not
  pursued, since the source extractor keeps that job.

### Source revision 2 (2026-11-09)

Fixed together from the cached pages, with no re-fetch, so the 20 CFR articles
changed once:

- **Missing text.** The selector read only `<p class="rich-text">`. Lists and
  `h4` subheads are now included: 10 paragraphs across 3 articles (686 -> 696).
  The Newsletter box stays out as boilerplate.
- **Fused words.** Spaces at the edge of a link now stay in the sentence.
- **Unlabelled link.** Kept as `[](href)`, since the author did write it.
- **Figures.** All 113 now record the paragraph they follow.
- **`retrieved_at`** is now the cached page's fetch time, not the time of the
  latest re-render.

The diff against the previous extracts showed 10 paragraphs added, 15 edited and
none removed. Three articles were renumbered: `setser_dec_15_17`,
`setser_jun_4_18` and `setser_2026-02-03_october-2025-deficit`. No human verdict
needed remapping, because `passage_review.yaml` does not exist and the worksheet
had no decisions filled in.

`link_passages.py` was re-run. Mapping old paragraph numbers to new ones, 330 of
338 linked claims kept the same link and grade. The other 8 are all in those
three articles, because the matcher now sees new text. Anchored rows went 115 ->
117; claims reaching an anchor stayed at 63.

Eleven records are now revision 2 and carry `source_changed_review_passages`.
That flag persists across re-runs until someone removes it.

The same day the record gained what the pages offered and it had been dropping:
subtitle, full publication time, programs, CFR's topic tags, license, section,
document type, language and word count. `series` was a hardcoded constant and is
now read from the page, so the October 2025 article, which is not in Follow the
Money, has none. Co-authors named in a "joint post by" opening line are added to
the byline, and `*` footnotes are labelled as footnotes. These are metadata only:
the body text and every paragraph number stayed the same.

Author titles are deliberately left out: the page shows a person's current title,
which would be wrong on an old article.

The extractor no longer imports `export_citations.py`, so it has no tie to the
old pipeline. `map_doc` was removed from the records for that reason, and parsers
no longer write an argument-map placeholder, so nothing in `parsers/` or
`extractors/` touches the Mermaid maps. The older scripts that read
`mermaid_code/` are legacy, to be retired as the annotation JSON replaces them.

The reorganization also exposed that `verify_urls.py` had been importing `fetch`
and `parse_jsonld` from a module that stopped defining them in the October split,
so it could not start. It now imports from `parsers/common.py`.

### PDF test: Pozsar's Global Money Notes (2026-11-09)

`parsers/pozsar.py` turns the 41 Credit Suisse PDFs into the same text format, and
`extractors/metadata.py` read them with no code change. That was the point of
the split. Output went to a scratch directory, not `data/articles/`.

A PDF has only positioned text, so structure is inferred from layout: line
spacing for paragraphs, font size for headings, and repeated lines for page
furniture. Words the extraction splits ("C hanges", "bil lion") are left as they
are, because repairing them would mean guessing at the text.

Known limits: link URLs and locations are exact but label edges are estimated
from character width; a paragraph interrupted by a figure or page can split in
two; some text in diagrams survives as short paragraphs; and the five earliest
notes (2015 to 2016) have no parseable author block, so they stay null and flagged.
PDF `/Author` metadata was deliberately not used: it names whoever typed the file.

**Fix, 2026-11-23: boilerplate and reading lists.** A first-page disclaimer box ("This
report represents the views of the Investment Strategy Department…", and from 2020 a
second part starting "THIS IS NOT RESEARCH") reached the body in 17 notes. It shares
the body's font and margin, and its key phrase is split across lines, so the line
rules missed it. The 2015-16 notes also ended with the back page's department names
and a "References:" reading list kept as ordinary paragraphs. Now, on whole
paragraphs: the box (26 paragraphs) and the department names (14) are dropped; the
reading list's header (6) is dropped and its 100 entries are kept as `[fn1]`… paragraphs,
the format's footnote marker, so their links survive with `placement: footnote` (86
links). Checked against the previous output: the new paragraphs are the old ones in
order, only those 46 paragraphs are gone, and no link is lost. `metadata.py` raises
only the five known `missing_authors` and a re-run changes nothing. 25 notes are
renumbered, which was safe because nothing cites GMN yet. Those counts come from a
run under pypdf 7.1.1. Under the repo `.venv`'s pypdf 6.19.0 the same PDFs give 4,817
paragraphs rather than 4,811, with the same 706 links and the same 100 entries: the
pypdf version changes segmentation, so run the parser from `.venv`. Limits: the fix was tuned
on all 41 notes with none held back, and in `gmn-8` some reading-list entries are
split over two `[fn]` paragraphs by the existing line-split limit.

Still open:

- Quoted text is not marked, and `<blockquote>` is not a reliable signal for it.
  Read by hand, CFR's 8 blockquotes are 3 quotations of the IMF's 2024 China report
  (`setser_aug_14_24` p7, p15, p31), 4 sections of Setser's own argument in
  `why-didnt-tariffs-push-us-dollar`, and 1 empty element. A curly-quote search
  finds 4 more quotations of 12 or more words inside ordinary paragraphs.
- Entities cover byline authors and the publisher only, with `entity_id` null.
  Matching names in prose needs a hand-maintained list that does not exist yet.

### Citadel Securities from saved pages (2026-11-26)

`parsers/citadel.py` is the third publisher adapter, written for the NER test sets.
citadelsecurities.com answers scripts with a Cloudflare JavaScript challenge, even
with the shared parser's user agent. The parser does not try to get past it. It
reads a page a person saved with the Obsidian Web Clipper instead: a YAML header
(title, source URL, author, published, created) and Markdown body. Metadata comes only
from that header and the URL. Section is the URL's path segment, `retrieved_at` is
the clipping date, and `page_sha256` hashes the clip file.

What the source looks like: one block per paragraph; whole sentences in bold and
phrases in `_italic_`, whose markers are dropped and words kept; all-caps bold
section openers, which stay as the first sentence of their paragraph; images
followed by a `<sup>Source: …</sup>` caption, which becomes the figure title; and a
legal footer from "Copyright ©" or "Legal Entities Disseminating" on, which is dropped.
One of the two notes is 18 uncaptioned charts after 4 paragraphs.

Checked: `metadata.py` flags nothing, a re-run gives identical files, and the
paragraphs were read against the clippings by hand. Limits: there are only two
documents, so none could be held back; and the two clippings had been reformatted
inside `internal/other_authors.md`, so their headers were rebuilt into standard Web
Clipper form (`internal/ner_metadata/text/citadel_clips/`) with the values as
written and the bodies unchanged. More notes need saving by hand from a browser.

### J. W. Mason's blog (2026-11-26)

`parsers/jwmason.py` is the fourth publisher adapter, for jwmason.org ("slackwire"),
written for an NER test set. The site serves pages to scripts, and robots.txt
disallows only `/wp-admin/`. It is stock WordPress on the Twenty Fifteen theme with
no JSON-LD and no Open Graph tags, so the theme's markup is the record:
`h1.entry-title`, `time.entry-date.published`, `time.updated`, the `author vcard`
link, `p.site-title` for the publisher, the URL's first path segment for section,
and tag links as `source_tags`. `--index` lists every post from the WordPress REST
API (574 posts, 2009 to 2026); that list is used only to choose posts.

Body: `<p>`, `<h1>`-`<h4>` and `<li>` inside `div.entry-content`. Blockquotes hold
several `<p>`, and each is a paragraph like the author's own (the blockquote trap in
`parsers/README.md`). A `<p>` that holds only a linked image is a figure, not a
paragraph. References come from the kept paragraphs only.

Built on 4 posts and tested on 6 held back (`random.Random(0)` over post ids; the
first 4 for building, then the next 6 of at least 400 words). The parser was checked
against an independent `html.parser` walk, which agreed exactly on every paragraph
of all 10 posts; every link it leaves out is an image link. Two bugs were found on
the build posts and fixed: an image-only `<p>` became an empty paragraph `[](url)`,
and an image link counted as a reference made `metadata.py` flag
`reference_count_mismatch` on a held-back post. After the fix `metadata.py` flags
nothing and a re-run gives identical files. Known limit: one build post has
`time.updated` earlier than `time.published`. Both are kept as the page states them,
with an extraction note, since `dateModified` is already a known trap.

### BIS central bankers' speeches from the yearly CSV (2026-11-27)

`parsers/bis.py` reads the BIS bulk download (one zip per year, a CSV with url, title,
description, date, text and author; 743 speeches in 2025) instead of fetching speech
pages: one polite download a year, and robots.txt does not restrict it. `--download
YEAR` saves the zip under `internal/ner_metadata/raw/bis/`. Publisher is the site's
owner, as for Citadel; the speaker's own central bank is only in the description.
`date` is the CSV's date, which matches the delivery date in the description; the
speech page's `citation_publication_date` can be a day later and is not read.

The text column is the speech PDF converted to light Markdown, which shaped every rule:

- **Two layers of front matter.** The BIS adds "## Author: Title", the description and
  "* * *" (dropped when the separator is in the first four blocks; 495 of 743 have it).
  Under it is the bank's own title page ("For release on delivery 9:15 a.m. EST",
  "Remarks by / Lisa D. Cook / Member / Board of Governors", a Bank of Japan cover, a
  garbled Bank Indonesia cover). Leading blocks are dropped until one reads as prose.
  The first rule (12+ words ending in sentence punctuation) dropped real paragraphs,
  because PDF debris trails sentences ("...actions (3). i", "...Parliament. [ ] 1 2")
  and footnote numbers follow full stops. The rule now also accepts 20+ words with a
  sentence boundary inside, or any 40+ words, and never a table. Audited by listing
  every dropped block of 15+ words (134 in 2025): bylines, salutation lists, tables of
  contents and one epigraph, no running text.
- **Footnotes sit at each page foot**, not at the end, so a block "N Capitalised..." is
  a footnote wherever it is; they are moved to the end as `[fnN]`. URLs that wrapped
  onto their own block join the block before.
- **Chart and slide pages** come through as short labels ("Chart 2", "Source: Kawasaki
  City."). No rule separates them from headings, so they are kept and a speech is
  flagged when over 25% of its body paragraphs are under 6 words (64 of 743).
- **References**: `common.references_from` reads HTML and stripped "<https://...>" as a
  tag, so the parser counts links with the extractor's own Markdown and bare-URL rules.
- A replacement character seen in early checks was the terminal's output; the CSV is
  valid UTF-8 with none.

Checked: `metadata.py` flags nothing on all 743, and a re-run is byte-identical.

**Against the PDFs (2026-11-28)**, the independent route: four speeches (r251105b and
r250324l with endnote lists, r250212a with bullet footnotes, r250617n drawn at random),
PDF text from `pypdf`, compared as lower-cased word 6-grams. The PDF is linked from the
speech page (`/speeches/<date>-<title>.pdf`), not at `/review/<id>.pdf`, which serves
the HTML page. r251105b's PDF extracts as font codes ("i255 14 15 9"), so it cannot be
checked this way. For the other three, 82% to 90% of the PDF's 6-grams are in our file
and 95% to 99% of our body's are in the PDF. Every PDF stretch of 12+ words missing from
ours is a title-page byline, a page footer ("BIS central bankers' speeches 1") or a run
of footnote numbers; the one body paragraph mostly absent from the PDF is a sentence
fragment the CSV split around two footnote numbers ("...increasing rapidly. [ ][ ] 81
82", r250324l#p87). No running text lost, none invented.

**A second footnote form, found when drawing the speech test set (2026-11-27).** Reading
the draw's paragraphs showed a speech (r251105b, Buch) ending in 37 unnumbered
"paragraphs" of citations. In the CSV, ECB-style endnote lists put each number alone
in a block ("13.") and the note's text in the next block; the number block had no
letters, so it was dropped as "not prose" and the note stayed as body text. A run of 3
or more number-only blocks, each within 5 blocks of the next, is now read as an endnote
list: each number takes the blocks up to the next number, the last takes one block, and
a number with no text gives no note. 57 speeches have number-only blocks; 51 changed
(the other 6 have too few, or too far apart, to be a list). Body text fell by 10% to 38%
in those; checked by reading what moved in three of them (all notes, acknowledgements
and citations, no running text). After the fix `metadata.py` still flags nothing and a
re-run is byte-identical.

**And a third, more common one**, found by the labellers in the same draw: page-foot
notes written as a bullet list whose items start with the note number ("- 1  Tony Judt
applied..."). The footnote rule ran before list handling, so the bullet hid the number.
159 speeches have them (882 notes). A numbered table of contents looks the same ("- 1
Introduction | - 2 Definition of r-star..."), so a block is read as notes only when every
bullet in it is numbered, the first note starts with a capital, quote, bracket or URL
("- 80 per cent increase..." stays body), and not every item reads as a heading (no
digit other than a year, no comma, bracket, slash or URL, no closing full stop, not
"See ...", under 12 words). Audited by listing every numbered-bullet block left as body
(20: the 9 tables of contents, and about 10 single link-title notes that cannot be told
from a heading) and every short moved item (9, all link titles or attributions inside
note lists). Both fixes together change 210 of 743 speeches, median 7% of body words
moved, at most 38%; `metadata.py` flags nothing, a re-run is byte-identical.

### Federal Reserve Board speeches (2026-11-27)

`parsers/fed.py` reads speech pages from federalreserve.gov, which serves scripts, has
no robots.txt, and publishes a JSON index of every speech (1,361 from 2006 to 2026;
`--index` writes it to CSV). Metadata from the page: `p.article__time` (parsed from
"Month D, YYYY"), `h3.title`, `p.speaker` with the job title stripped by a fixed pattern
(raw string kept in a note), the page footer as publisher, the path segment as
section. Body: the `col-sm-8` div after the heading, `<p>`, `<h2>`-`<h5>` and `<li>`;
footnotes after the `<hr>` become `[fnN]` without "Return to text"; in-text markers are
dropped.

Built on 6 speeches across 2006-2026, then tested on 20 held back (`random.Random(2)` over
the index). Against an independent `html.parser` walk, the build set matched exactly
once three things were fixed: 2006 pages write `<P>`; 2007 pages put the footnote number
inside the anchor; old anchors carry other attributes first. The held-out set found
three more: footnote anchors written `<a id="fn1" name="fn1">` (2011-2013), outside links
wrapped as `javascript:exitalert('URL')` (2006-2007, which also broke the reference
count), and a mailto hidden by Cloudflare's e-mail protection (left as is). After the
fixes the held-out 20 give `metadata.py` no flags. Remaining differences from the
independent walk are the checker's own (it ignores `<br>`). Known limit: chart images on
newer pages sit behind a modal and are not listed as figures; the text is unaffected.

**Overlap**: the BIS collection includes the Fed's speeches (as PDF text), so a speech
can be in both sources. A test set drawn from one must exclude the other's copy.

**Reference lists (2026-11-27)**, found by both labellers of the speech test set: a
speech's reference list (`<p><strong>References</strong><br>` first entry, before or
after the `<hr>`) came through as body paragraphs, 32 of them in two test speeches. The
guideline leaves reference lists out, but `corpus.py` only skipped `[fnN]`. Entries are
now written `[refN]`, after the body and before the footnotes, so paragraph numbers do
not move; `corpus.py` and `extractors/metadata.py` treat `[refN]` like `[fnN]`. Three of
the eight local speeches changed.

**The one reference flag (2026-11-28)**: fischer20141011a had `reference_count_mismatch`
(28 declared, 27 found). One link's URL holds raw spaces (".../CNeely.Asset
Purchases04-11.pdf"); a Markdown link target cannot contain a space, so the extractor
never read it. `common.link_href` now encodes a raw space as %20 wherever an href is
read (links in text and the reference list), since a space is not valid in a URL. No
other parsed text in `internal/` holds such a link, so only that speech changed, and
the Fed files now give no flags.

## Entities in the record (2026-12-02)

The record's `extensions.entities` now lists who and where an article names, filled
automatically. Three steps, run in order:

```bash
python scripts/ner_metadata/propose_entities.py   # model -> data/entities/mentions/<id>.json
python scripts/extractors/entities.py             # -> data/entities/registry.json, articles/<id>.json
python scripts/extractors/metadata.py             # folds them into data/articles/<id>.json
```

- **Propose** runs the served NER model (EconBERTa, run C, seed 2; see
  `ner_metadata/kaggle/README.md`) over each record's body paragraphs and keeps
  person, organization and place. `source` is left to the citation step: no
  fine-tuned model recalls it. Mention files hold names and offsets, no article text,
  plus each paragraph's hash; an article is re-read only when its hashes or the model
  change. It is the one step that needs torch, so it sits with the NER code, not in
  `extractors/`.
- **Resolve** (stdlib + PyYAML, no model) matches every mention to an entity that
  already exists before it makes a new one, so the same name gets the same id across
  articles. In order: `scripts/entity_overrides.yaml`, a person's corrections, which
  always win; evidence inside the article ("People's Bank of China (PBOC)", an acronym
  matching an organization's initials, a surname matching the one full name);
  the registry's known forms and `scripts/entity_places.yaml` (249 ISO 3166 countries
  with common variants, plus named groupings such as the euro area and G7), compared by
  a key that ignores case, full stops, spaces, hyphens, apostrophes and a leading "the";
  person names also match without middle initials. Otherwise a new entity, its id
  made from its first full name, and stable afterwards: a merge keeps the old id as an
  alias. A form that matches two entities is not guessed (`ambiguous`); when the
  article itself ties the two together, they are merged. A country typed organization
  by the model becomes a place; a span with no capital or a bare company suffix ("Inc")
  is dropped. Flags (`surname_only`, `low_confidence` below 0.6, `ambiguous`) never drop
  anything.
- **Record**: `metadata.py` reads the resolved file and adds each entity with
  `role: "mentioned"`, `source: "model"`, the model's name, its written forms, its
  locations (paragraph id and offsets into the hashed paragraph text) and flags. It
  runs no model, so the record is still a function of its inputs. A location whose
  paragraph hash has changed is dropped and the record flagged `entities_stale`.

**A change to the source record spec (§6).** The spec had a person approving every
name before it reached a record. Here the model's output goes in directly, marked
`source: "model"`, and the person corrects afterwards through the overrides file
instead of gating. Agreed by Isaac (2026-12-02); the team is to be told. The
no-model rule for title, date and authors is unchanged.

Run on the 26 records: 2,000 mentions, 512 entity entries (242 distinct entities: 72
places, 71 people, 99 organizations) next to the 29 authors and 26 publishers. Matching
to existing entities turns the corpus's 278 distinct name-and-type pairs into 242
entities, and every merge was read: US/U.S./America/United States, Trump/Donald J.
Trump/Donald Trump, PBOC/PBoC/People's Bank of China, Roubini and Krugman to their
full names, euro area/eurozone, COFCO and NPS to their full names. A rebuild from an
empty registry and a re-run give byte-identical files; a second `metadata.py` run
writes nothing.

What did not work first, and was fixed: "China (East Asia)" read as name plus
abbreviation (the bracket rule now needs an acronym starting with the name's first
letter); two existing entities that an article showed to be one (PBOC) were flagged
ambiguous instead of merged; "Donald Trump" and "Donald J. Trump" were two people; a
surname read before its full name made its own entity, depending on article order;
"US" typed organization; ", Inc" kept as an organization; the `surname_only` flag and
the entity order changed between the first and second run.

Left to the overrides file, since a rule would be a guess, and settled there on
2026-12-03 (drafted by Claude from each name's context, for Isaac to check): "Keynes"
retyped person; "Bank of International Settlements" (an author's slip) merged into the
BIS; "U.S. Treasury" into "United States Treasury"; "Saudi Public Investment Fund" into
"Public Investment Fund"; "Chad Brown" (a misspelling) into Chad Bown; Brent, WTI,
COFER, WEO, iPhone and APC (average propensity to consume) rejected as organizations;
"Adam Wolf" renamed Adam Wolfe. Adam Wolfe and Martin Wolf stay two people. That leaves
232 entities named.

### Identifiers from Wikidata (2026-12-02)

People and organizations get a Wikidata id, with any LEI and ISNI that Wikidata holds
for them; places keep their ISO codes. A fourth step between resolve and record:

```bash
python scripts/extractors/identifiers.py   # registry -> data/entities/identifiers.json + review_identifiers.md
python scripts/extractors/entities.py      # re-run: writes the links into the registry
```

Only entity names are sent; every answer is cached in `internal/wikidata_cache/`, so a
re-run is offline (`--offline` makes a cache miss an error). A link is a proposal with
`source: "wikidata"`, written below the overrides: `set:` in `entity_overrides.yaml`
replaces it, or removes it with `identifier: null`. Everything not linked stays null,
and the candidates go to `data/entities/review_identifiers.md` for a person.

The Wikidata id is the identifier, not LEI or ISNI as spec §6 has it, because those two
are rare even on correct matches: of the 170 people and organizations named, 13
linked organizations carry an LEI and 34 entities an ISNI. Central banks, ministries
and agencies mostly have no LEI.

Result: 52 of 170 linked (34 organizations, 18 people), all read by eye: 50 right, 2
wrong. COFCO goes to China Agri-Industries, because Wikidata files the alias there; the
David Fickling we mean (the columnist) is not in Wikidata, and the one there is a
publisher. Both are set to `identifier: null` in the overrides. 23 more were set by hand from
the review list (2026-12-03), so 73 people and organizations carry a Wikidata id.
28 go to review, many with an obvious answer (World Bank, UBS, Bank of
Korea, NDRC, Martin Wolf, Philip Lane, Richard Baldwin); 66 have no candidate of the
right kind; 24 people known only by a surname are not searched.

What did not work, measured on the same 170:

- **Exact name, right kind, unique** (the first probe): 51 links, 13 wrong. Lone
  surnames found painters and a botanist (Meloni, Mertz, Yamano); "U.S. Treasury" found
  a mine and "United States Treasury" a painting; "Bank of International Settlements"
  found a Scottish band. Many right answers were lost as ambiguous because Wikidata has
  namesakes (IMF, ECB, Trump).
- **Plus no lone surnames and dominance on Wikipedia coverage**: 66 links, 13 still
  wrong, now of other kinds. Wikidata's class tree files a political party, a musical
  group, a London borough, a Chinese province and a noble family under organization,
  so the type check let through Congress (the Indian party), Brent, Hainan and Goldman.
  An acronym alone has too many readings: CEA found the French atomic agency, MoF
  Indonesia's ministry. How deep the class sits under organization did not separate
  right from wrong (the wrong ones sat at depths 0 to 3, like the right ones).
- What fixed it: places, families and musical groups excluded; parties and acronyms
  with under 40 sitelinks to review (the right acronym links had 47 or more, the wrong
  ones 23 or fewer); an organization needs a Wikipedia article somewhere; a single
  plain word must match the item's label, not an alias ("Customs" is an alias of the
  Philippine customs bureau); and a full name outranks an acronym ("NPS" found the
  National Park Service while "National Pension Service" found the right one).

These rules were tuned on this corpus and read against it, so 50 of 52 is an in-sample
figure. Wikidata also changes: a run with an empty cache can differ, and the committed
`identifiers.json` is what the registry is built from.

## Neo4j from the annotation JSON (2026-11-11)

`exporters/neo4j_graph.py` loads the new pipeline's outputs into the repo's local
Neo4j (`docker-compose.yml`). It reads `data/articles/*.json`, the paragraph text
in `internal/extracted/`, the official run of each
`annotation/articles/*/<model>/annotation.json`, and the role hierarchy from
`schema_map.yaml` `role_families` (vocabulary, not map content). It loads the
model's maps only, so the 13 model-annotated articles have claims; all 25 records
have articles, paragraphs and citations. It replaces `export_neo4j.py` for this
database: each run deletes **everything** in it, including a legacy `load.cypher`
load, and writes the graph again.

```
(:Person|:Organization)-[:AUTHORED|:PUBLISHED]->(:Article)
(:Article)-[:HAS_PARAGRAPH]->(:Paragraph)-[:LINKS_TO]->(:Source)-[:IS_ARTICLE]->(:Article)
(:Article)-[:HAS_CLAIM]->(:Claim)-[:CITES]->(:Paragraph)
(:Claim)-[:SUPPORTS|:FRAMES|:QUALIFIED_BY|... {relation, sign}]->(:Claim)
(:Claim)-[:TAGGED {facet, geo_role}]->(:Term)
```

A claim is `:Claim` plus its role type (`:Mechanism`, `:MainClaim`, ...) and carries
`toulmin` and `oper`, so rules can key on any level of the hierarchy. A `CITES` edge
with an excerpt carries its character spans (`span_starts`, `span_ends`) and the
citation written out, `citation: "chinas-imaginary-trade-data#p22[0:71]"`. Every
`CITES` edge also carries the paragraph hash it was annotated against
(`paragraph_sha256`) and `source_changed`, true when the record's paragraph no longer
has that hash; the loader warns for each. See `annotation/README.md` "Annotating the
record's text". Every node has a `name` for Neo4j Browser's
caption (a claim's is its short ID and the start of its text). Each relation
is its own relationship type, so a chain of any length is one pattern. Every node
has a unique `key`; `claim_text` (text and reason) and `paragraph_text` are
full-text indexes with the English analyzer.

```
docker compose up -d
python scripts/exporters/neo4j_graph.py            # rebuild, then compare counts with the files
python scripts/exporters/neo4j_graph.py --check    # counts only
# browser: http://localhost:7474  (neo4j / argumentmaps)
```

It uses Neo4j's HTTP API, so it needs no driver. Because a load deletes everything
first, it refuses a database that is not on this machine unless `--wipe-remote` is
passed, and it stops if a role or relation in the files is not a plain identifier,
since those become labels in the Cypher text. Counts from the files: 25 articles,
976 paragraphs, 345 sources, 301 claims, 72 facet terms; 367 argument links over
11 relation types, 672 `CITES`, 1,097 `TAGGED`, 383 `LINKS_TO`. Only 6 citations
point to another article in the set.

Verified on 2026-11-11: a load takes about 7 seconds, every label, role label and
relationship type count matches the files, and a second run gives the same counts.
`whats-the-renminbi-got-to-do-with-it#n001` cites p1 (`states`) and p2
(`abstracts`), as in its annotation JSON. In `setser_aug_14_24`, 13 claims lie
behind the main claim, at most 3 links deep. Full-text search for "renminbi
undervalued exports" ranks that article's n001 first; with the default analyzer it
did not, because it does not stem "exports" to "export".

### An Obsidian vault from the same files (2026-12-10)

In Docker, newly mapped articles reached Neo4j but not Obsidian: `export_obsidian.py` builds
its vault from the hand-drawn maps (`data/graph.json`) and has no path from an annotation JSON.
`scripts/exporters/obsidian_vault.py` (`kol obsidian`) writes a second vault from exactly what
`neo4j_graph.py` reads (it imports that module's readers), so the two views cannot disagree on
which articles exist. It writes to `<workspace>/obsidian/` or `internal/obsidian/` and refuses
the repository's `obsidian/`, which stays the hand-drawn vault.

Subject notes are titled `<facet> · <term>`: titled by term alone, `[[china]]` would resolve
to either the country term or the place entity "China", since Obsidian matches note names
case-insensitively. When two claims would share a title, the second gets its reference
appended rather than a counter, so the title says which claim it is.

Checked on 2026-12-10 over the shipped records (no workspace, `--out` to a scratch folder): 26
articles, 338 claims, 73 subject notes, 239 entity notes, no warning; every `[[link]]` in the
677 notes resolves, and the longest absolute path is 170 characters. In Docker,
`kol obsidian` on `workspace/default` writes 1 article and its 21 claims.

### HelixDB, tried and dropped (2026-11-10)

The same graph was first loaded into HelixDB, a graph database with vector and BM25
search in one store. It loaded and checked, and was dropped for Neo4j:

- Its Cypher has no variable-length paths, so "what does this main claim rest on"
  needs one query per depth. It also has no `MERGE`, shortest paths or `UNION`.
- One label per node, so the role hierarchy cannot be labels.
- Its ontology feature (Helix Foundry) has an AI agent draft the types from data
  sources for a person to approve, with no hand authoring or import. Here the
  vocabulary is authored and governed by people, so that is the wrong way round.
- Young: the Windows CLI is x86-64 only (it ran from WSL on this ARM machine), the
  local image was v0.0.12, and the planner label-scanned instead of using the unique
  `key` index when keys came from an `UNWIND` row, which exceeded the per-query
  memory budget until edges were matched in two steps and batches of 50.

Its one real advantage, graph traversal and vector search in a single query, is a
retrieval question for `ask.py`, not a reason to hold the graph there.

## Hand vs model canvases (2026-11-22)

`export_compare.py` draws one Obsidian canvas per article that has both a hand-drawn
map and an official model run (10 today), in `obsidian/compare/` (issue #5). The hand
map is on the left and the model's run on the right, laid out by level, so a step and
its counterpart share a row. Cyan edges are the matcher's pairs, labelled `paragraph`
or `slot`. A header card lists the unmatched steps on each side.

Both sides use the same card, built only from fields both processes produce: ID,
role, cited paragraphs, the claim, then a labelled third line. That line is the
annotator's gloss on the hand side and the model's `reason` ("why") on the model side.
They are different kinds of note, so they keep different labels. The first version
used the full claim note as the hand card. Next to a three-line model card it was not
comparable: the note's Leads to / Rests on / Subject / Source sections buried the
claim and scrolled. Hand cards keep an "open note" link to the full note.

Matched cards sit nearest the middle, in mirrored order, and pair edges run from
bottom to bottom, so they nest as U's under the row. The first version joined cards
side to side, so every line in a row overlapped at the same height and ran through
the cards between a pair.

Text cards show as grey bars when the canvas is zoomed far out; zoom in to read them.
Taller cards (420 instead of 300) were tried and dropped: the longest card is about
630 characters and fits at 300.

The decision that matters: the pairs come from importing
`annotation/src/annotate/evaluate.py` (`match`, `hand_map`, `model_map`), not from a
second matcher here. A second matcher would draw pairs that disagree with the run's
`evaluation.md`. Nothing under `annotation/` is written. `hand_map` reads
`annotation/kb/data` rather than `data/`, so the script checks that both have the same
node IDs for each article and warns if not. Checked on all 10: the matched counts and
the by-paragraph counts equal each run's `evaluation.md` exactly.

Run `export_obsidian.py` first, so the hand cards' "open note" links resolve.
`compare/` is not one of `export_obsidian.py`'s owned folders, so a vault export does
not prune it.

## Entity types for NER (2026-11-22, issue #6)

A draft label set for the entity annotation was written as `entity_types.yaml`, and
since 2026-11-23 it is parked, unversioned, in `internal/entities/` until annotation
starts (why is at the end of this section). It has
ten fine labels, each mapped to a coarse record type (`person`, `organization`,
`place`, `policy`, `event`, `source`). It builds on the source-record spec §6: model
output goes to a review queue, a person approves names into a list with variants,
and only then are they matched in text. Its 37 examples are each a
`doc#paragraph` read in context and checked by script to occur there.

How the types were chosen. A survey of capitalised spans in the 25 extracted texts,
then a per-type search in paragraph text only. Running on the raw files was wrong
first time: the top spans were `TODO`, `Stage`, `Body` and the CFR footer, which
come from front matter and the reference list. Paragraph text via
`neo4j_graph.paragraph_text` removes them.

What the survey turned up that a string match gets wrong, and so what the NER is for:

- `Treasury` in "China's Treasury holdings" (`lessons-phase-one-trade-war-china#p10`)
  is the bond, not the department.
- `won` matches "won't", because the curly apostrophe splits the token
  (`china-also-fighting-trade-war-europe-and-winning#p38`). Currencies are left out
  of v1 partly for this reason.
- Setser spells Chad Bown as "Chad Brown" once (`chinas-record-manufacturing-surplus#p12`),
  so the entity list needs name variants.
- `de-reservification-not-de-dollarization#p1` is "a joint blog with Alex Etra" while
  the CFR byline lists Setser alone. The byline stays as stated; a
  `coauthor_in_text` role records the difference. The other two joint posts have
  complete bylines.

Four decisions are left open in the file: EU as actor or economy, currencies,
demonyms, and whether outlets and think tanks are kept apart from companies.

**Entities in the metadata are a separate step (2026-11-23).** `entity_types.yaml`
belongs to the annotation process and is used once annotations are parsed, not
before, which is why it is parked rather than kept in `scripts/`. The metadata (the source record's `extensions.entities`) carries four types
of its own: person, organization, place and source (datasets, indices, reports). The
test was what is useful before any argument is mapped, takes one identifier (ISNI,
LEI, ISO 3166), is quick to check, and means the same across authors. Events,
policies, currencies and concepts are left to annotation. The experiment, its plan
and the labelling guideline are in `ner_metadata/`.

What a survey of four non-Setser pieces showed (two Citadel Securities notes, one
Fishman Substack post, three Global Money Notes PDFs): the label gaps are mostly
annotation-level, but the text-format problems apply to every new parser. In the GMN
PDFs the top spans were disclaimer text ("Credit Suisse" 53 times, "AFSL" 30) and the
contributor sidebar is interleaved with the body. Citadel ends in a legal footer and
opens sections with all-caps sentences. Fishman's headings are title case and his
footnotes are prose with entities in them. Each parser has to cut disclaimers and mark
headings, or they dominate what the NER finds.

## Running it somewhere else (2026-12-04)

The pipeline was packaged so someone outside the team can run it on their own documents.
What was built, what was measured and what is not done:

- **Docker.** `Dockerfile`, `docker-compose.yml` and `docker/kol`. One locked environment
  (`pyproject.toml`, `uv.lock`) replaces installing `requirements.txt` and
  `annotation/pyproject.toml` in sequence, which had been moving PyYAML between 6.0.2
  and 6.0.3. `kol smoke` downloads one CFR article and replays its saved model answers
  with no key: 4 of 4 calls came from `annotation/cache/` inside the container. Not run:
  the bind-mounted path, `kol graph` (it replaces what is in Neo4j), and any x86_64 build.
- **A fresh clone has no article text.** `internal/` is not versioned, so the steps that
  read text fail or come out empty there, and `link_passages.py` rewrites
  `data/node_passages.csv` to the header alone. Do not run it without every article's text.
- **Two model services.** `annotation/settings.yaml` `provider` picks OpenRouter or the
  Claude API. A model keeps one name, so both share the cache and the run folder. One
  live article through the Claude API (`setser_aug_14_24`, as a repeat so it missed the
  cache): all three schemas accepted, no retries, 23,949 tokens in and 5,754 out. The
  Claude API reports no cost, so `cost_usd` is empty on that path.
- **Local files.** `parsers/local.py` reads a folder of `.md`/`.txt` files, with a hand-kept
  `manifest.csv` for title, authors and date; a document with no web address gets
  `local://<batch>/<doc_id>` as its key. Tested on made-up documents only, so nothing
  here says how real ones read. It refuses, file by file, an empty file, text that is
  not UTF-8, a date that is not YYYY-MM-DD and a doc_id or url already taken; the last
  matters because the extractor would otherwise record a second document as revision 2
  of the first. Not handled: PDF, HTML, `.docx`. `pozsar.py` is specific to one
  publisher's layout and kept about half the words of two other PDFs.
- **An unknown site no longer goes to the CFR parser.** `annotate run --url` picked its
  parser from one settings line, so any other site's page was written with CFR as
  publisher, Brad Setser as author and no paragraphs. It now picks by the site in the URL
  (`parsers` in `annotation/settings.yaml`) and stops when there is none.
- **Still Setser-shaped at run time.** The prompts quote the box-count range and the
  expected roles of his hand-drawn maps to any author, and the worked examples are his.
  A valid two-box answer on a three-paragraph note was asked again for seven "missing"
  roles. Not changed here.
- **Not built:** anything a browser can open that is built from the annotation JSON.

### Workspace, batches, and one key for tags and entities (2026-12-05)

- **Workspace.** `KOL_WORKSPACE=<folder inside the repo>` moves everything a run writes
  (text, page cache, records, entities, maps, model answers, batch reports) under that
  folder, in the repository's own layout. It is set in one place (`parsers/common.py` `BASE`,
  `annotate/config.py` `WRITTEN`). Saved model answers are read from the workspace, then
  from the committed `annotation/cache/`. A workspace run skips `into_kb`, so `kb/` and the
  vault are only read. In Docker the default is `workspace/default`. LangGraph checkpoints
  stay where they were (a named volume in Docker).
- **Batch.** `python -m annotate batch <urls | doc ids | list files> [--pending] [--dry-run]
  [--limit N] [--budget USD]` runs the same `run` per article. A failing article is
  recorded and the batch goes on; a failing model service stops it. One report in
  `<workspace>/batches/`, exit 1 on any failure.
- **Price.** The Claude API reports tokens and no cost, so cost is tokens times
  `settings.yaml` `prices` ($4 in, $20 out per million for Opus 5.5). That price is taken
  from the committed OpenRouter calls, where it reproduces the charged cost.
- **The dry-run estimate first counted characters / 4 as tokens, and that was low**: the
  service counted 1.43 to 1.49 times as many on all five first prompts (7,197 estimated,
  10,285 counted). The range held only because four of the five took three calls.
  `estimate.chars_per_token` is now 2.75, which would have said about $0.95 to $1.89 for the
  $1.10 spent. Not re-run with the new value.
- **Local files: where metadata comes from.** `parsers/local.py` now takes each field from
  the first of: `manifest.csv`, the file's own front matter (title, author(s),
  published/date, source/url, publisher/site; `created` is not a publication date), then a
  `By ...` line and a date-only line under the title. Else blank and flagged. The
  extraction note names the source of every field. No model.
- **Tags and entities share a key.** Country and bloc terms in `facets.yaml` (both copies)
  carry `entity:`, the entity ids that name the same place. The annotation JSON writes them
  on each where-tag (`entity_ids`), and when the record has entities, `entity_in_article`
  plus a review reason when none is found. The tag is never changed. Blocs that are the
  author's own groupings (`asia-surplus`, `latam`, `em-*`, `global`) have no entity.
- **Places in the graph.** `exporters/neo4j_graph.py` skipped `place` entities with a
  warning. It now loads them as `Place`, keyed by entity id, and writes
  `(:Term)-[:NAMES]->(:Place)` from the `entity:` ids, only to places some article names.
  So `Claim -TAGGED-> Term -NAMES-> Place -MENTIONED_IN-> Article` is one query.
- **Order.** The place check needs the article's entities at mapping time. The batch
  report has an `entities_checked` column and says how many articles were mapped without
  them; running the entity step and the same batch again replays from saved answers and
  fills the check in. Checked on one new note: mapped first (no check), entities, replay
  (check present, $0).
- **PDF.** `parsers/pdf.py` (pypdf, no layout model, no OCR) gives `parsers/local.py` the
  text of a `.pdf` as paragraphs rebuilt from lines by rule; a scan or an encrypted file is
  refused. On a Fed speech PDF: 21 paragraphs, of which 8 are title-page lines, one a
  footnote and one the numbers of a chart; two body paragraphs came out merged (306 and 335
  words) because their last lines ran the full width. The same speech from the HTML parser
  is 14 paragraphs. Document properties gave a usable title and "Federal Reserve Board" as
  author, which is why they are the last source and the manifest overrides them. A second
  PDF's property title named a different document. Good enough to map from; not
  good enough to trust paragraph boundaries without a look.
- **The maps of other authors, read by one person, not scored** (JW Mason post in full
  against its text; the role-pressured boxes of two speeches). Excerpts and paragraph
  citations hold. What the Setser-shaped prompt does to them: every map has exactly one
  question and one main claim and at least one caveat, opposing view and hidden assumption,
  and some of those are the model's own (`explicit: false`): a caveat Mason does not make
  ("rests on a single example"), an opposing view constructed for a central banker's New
  Year speech, and in the same speech the speaker's own position filed as an opposing view.
  A speech with four parallel points got one of them as its main claim. A 25-word note was
  asked again for "13 to 24 boxes" and three roles. Separately, the text format drops block
  quotes, so the FT passage Mason quotes is mapped as his own assumption and evidence.
- **The hand-map statistics in the boxes prompt are now a switch** (`settings.yaml`
  `hand_map_shape`, test override `ANNOTATE_HAND_MAP_SHAPE`), default unchanged so the saved
  answers replay. One article, `setser_aug_14_24`, one run per variant, so run-to-run
  variation is not separated from the effect:

  | prompt | boxes | links | not explicit | caveat | hidden_assumption |
  |---|---|---|---|---|---|
  | as before | 22 | 27 | 3 | 2 | 2 |
  | no box count | 21 | 26 | 3 | 1 | 1 |
  | no box count, no expected roles | 18 | 23 | 1 | 0 | 0 |

  Dropping the box count changed little. Dropping the expected roles also dropped both
  caveats, and those were explicit in the text (p11, p37-38), not constructed: without the
  list the model under-produces roles the article does contain. Both variants added a
  `benchmark` box the original lacks.
- **Rewording the roles line as a checklist did not fix that** (`expected_roles: soft`: "these
  moves are common, look for each, give one a box only where the text makes it", no re-ask,
  no box count). One run each. On the Mason post it removed the caveat he does not make
  (13 boxes to 9). On `setser_aug_14_24` it lost both real caveats and both hidden
  assumptions again (22 boxes to 19, caveats 2 to 0), the same as not mentioning the roles
  at all. So the wording is not what keeps Setser's caveats; the quota is.
- **The same comparison on ten articles** (five Setser, five by other authors; one run per
  variant, plus a second run of the unchanged prompt on the Setser five as the measure of
  run-to-run variation; $5.16). Totals over five articles each:

  | prompt | Setser boxes | caveats | not explicit | others boxes | caveats | not explicit | articles with a hidden assumption |
  |---|---|---|---|---|---|---|---|
  | as before | 121 | 12 | 11 | 99 | 10 | 11 | 10 of 10 |
  | as before, second run | 121 | 11 | 11 | | | | 5 of 5 |
  | no box count | 119 | 10 | 12 | 93 | 10 | 8 | 10 of 10 |
  | checklist, no box count | 107 | 8 | 6 | 73 | 6 | 4 | 3 of 10 |

  Two runs of the same prompt differ by 0 to 2 boxes an article. Without the box count an
  article differs by 0 to 4 and the totals barely move: close to that variation, so the
  count can go. The checklist wording is outside it: 1 to 9 boxes fewer on nine of ten
  articles (one Setser article grew by 3), a quarter fewer on the other authors, and the
  hidden assumption gone from seven. It halves the boxes the model marks as its own on both
  groups, so it cannot tell the invented ones on other authors from the real ones on Setser
  - it lowers everything. Dropping the box count alone leaves the other authors' invented
  boxes mostly in place (11 to 8). Not read by a person box by box: these are counts.
- **The boxes of those runs, read against the articles** (five Opus 5.5 readers, two
  articles each, every box judged on the text; the reader is the same model family as the
  annotator and no person has checked the readers). Totals over five articles:

  | prompt | Setser: supported of boxes | wrong role | repeat or padding | real moves missed | others: supported of boxes | wrong role | not in the text | real moves missed |
  |---|---|---|---|---|---|---|---|---|
  | as before | 107 of 121 | 9 | 5 | 13 | 88 of 99 | 4 | 3 | 8 |
  | as before, second run | 105 of 121 | 10 | 6 | 14 | | | | |
  | no box count | 105 of 119 | 8 | 6 | 14 | 79 of 93 | 9 | 1 | 13 |
  | checklist, no box count | 97 of 107 | 5 | 5 | 17 | 69 of 73 | 3 | 0 | 14 |

  No Setser box in any run is invented. The four invented boxes are all on other authors,
  all a caveat or a hidden assumption, all under a prompt that names the expected roles;
  the checklist has none. The checklist's cost is real moves: both caveats of
  `setser_aug_14_24`, the opposing view of `setser_jan_31_20`, the one caveat of the Gan
  speech. Two runs of the same prompt share about four boxes in five; the rest differ in
  content or role, and their hidden-assumption boxes never match. So differences between
  "as before" and "no box count" are inside what asking twice produces. The
  `hidden_assumption` box is the weak one under every prompt: most restate a sentence the
  author wrote or repeat a caveat, and a handful are a fair reading of something unstated.
  The readers' pick of the most faithful map: Setser - no box count twice, as before twice,
  checklist once; other authors - checklist three times, as before twice.
- **Box count dropped from the default prompt** (`hand_map_shape.box_count: false`,
  2026-12-05), on the two entries above: it moved maps no more than asking twice does. The
  roles line stays. The 14 committed maps were made with the count and are not re-run: an
  article that already has an official map is now only re-built from its saved answers, and
  when its first question has changed (prompt, settings or text) the run stops and the map is
  kept unless `--rerun` is given. The check compares the question, not whether an answer is
  saved, because a saved answer to the new prompt would otherwise replace a map silently.
  The sample article's answers under the new prompt are committed in `annotation/cache/`, so
  the no-key smoke test still replays; its map (21 boxes) differs from the committed one (22).
- **Retrieval over the model's maps** (`python -m annotate ask`, `kol ask`). It reads the
  official `annotation.json` files, not Neo4j and not `data/graph.json`, so it covers other
  authors and a tester's own documents; `scripts/ask.py` still reads the hand-drawn maps
  only. Same ranking idea as `ask.py` (tf-idf, role weights), plus: a subject term the
  question names raises claims tagged with it, `--tag facet/term` filters, each hit shows its
  excerpt and up to two claims that limit or dispute it (edges of sign -1, either end), which
  is the first route here to caveats. Tried on the 14 committed maps: an off-subject question
  ("bitcoin mining ... whales") matched on "affect" and returned tariff claims, so a
  question whose words the maps hold under a quarter of, by idf weight, and that names no
  subject term now returns nothing. "China's" did not match "China" until possessives were
  stripped. Not measured against the competency-question fixtures; matching is by word, so a
  paraphrase with no shared word is missed.
- **Fixes after a read-through of the whole change by four reviewers** (same day). A
  workspace must now sit under `workspace/` (any folder inside the repository was accepted,
  versioned ones included). `--budget` counts every new call, those of articles that failed
  included. A request the service refuses for itself (400, 413, 422) fails that article
  and the batch goes on; a key, credit, rate or network failure still stops it. A URL with
  and without its last slash is one article. `ANNOTATE_HAND_MAP_SHAPE` without `--tag` is
  refused (it would have overwritten an official map with a test prompt). The place check
  now runs when the entity step read the article and found nothing. Through the Claude
  API a cut-off answer is recorded as `length`, as the other service does, so the
  "used all max_tokens" message is reached. Local files: an impossible date (2025-13-45)
  is refused, a doc id must be letters, digits, `-` and `_`, a second file claiming the URL
  of an article already read is refused, `By J. W. Mason` is a by-line and "By the end of
  the year ..." is not. A PDF's author property is no longer split at commas. The graph
  loader wrote one `MENTIONED_IN` per written form of a place; now one per place and article.
- **Known limits left in:** a by-line's affiliation after a comma ("By A. Smith, Deputy
  Governor") is read as a second author; in a `.txt` a plain first line is not taken as the
  title, so no by-line or date is read under it; `place:europe`, `place:southeast-asia` and
  `place:gulf` in `facets.yaml` are the entity model's own slugs, not ids from the places
  table; people and organizations in the graph are keyed by name as written; `--pending`
  outside a workspace queues every committed record without an official map.
- **Not done:** the pipeline image cannot run the entity step itself (the model is in the
  `ner` image), so the order is reported, not enforced. A registry in a new workspace
  starts without the Wikidata links of the committed one.

## Known issues

- **Date in the article list is wrong for one entry.** "Why Didn't Tariffs Push
  Up the U.S. Dollar?" is listed as July 2024 but CFR dates it **2025-05-05**.
  The extractor uses the CFR date, so the file is named `2025-05-05_...`.
  Strictly this belongs to the 2025 bucket — worth raising with the team.
- **External co-authors are partly lost.** JSON-LD does carry CFR-affiliated
  co-authors (Dylan Yalbir on "Slouching Toward Phase One", Michael Weilandt on
  "China's Record Manufacturing Surplus"). It drops non-CFR ones: Volkmar Baur
  of Union Investment is a co-author of the manufacturing-surplus post but
  appears only in the first body paragraph. Check `p1` and add by hand.
- **Figure titles degrade on some posts.** Most filenames are real chart titles
  ("U.S. Non-petrol Goods Trade..."), but the March 2024 post uses placeholders
  ("1", "second", "ToTal Man Exp"). For those, read the chart off the page.
- Regex parsing is brittle by nature. If CFR restyles the site, the
  `rich-text` selector is the first thing to check — the script prints
  `WARNING: no body paragraphs matched` rather than writing an empty file.

## Scaling up later

This is deliberately small and single-source. For the planned
large-scale extraction skill, the pieces that should generalize are:

1. **Registry-driven selection.** A CSV of `slug,url,owner,...` with
   `--owner`/`--year`/`--all` filters. Swap the CSV, keep the interface.
2. **Per-source adapter.** Only `fetch`, `P_RE`, `parse_jsonld`, and
   `figure_title` are CFR-specific. Splitting those into a source adapter
   (one per publisher: CFR, Substack, LinkedIn, Bridgewater) with a shared
   `render()` is the natural refactor.
3. **Fixed output contract.** Stage 1a in frontmatter, Stage 1b as `TODO`
   slots, body with `<!-- pN -->` anchors, then Figures and References. The
   paragraph anchors matter: argument-map nodes should be able to cite `p7`.
4. **Caching and rate limiting.** Already in place (2s delay, 3 retries,
   SHA-keyed HTML cache). Keep both when parallelizing.
5. **Manifest.** `_manifest.csv` with counts and `page_sha256` is what makes
   re-extraction auditable. Keep it.

6. **The vocabulary should be imported, not written.** Measured 2026-10-21:
   `variable`, `country` and `bloc` carry an `align:` on **every** term (53 of
   77 terms overall, 77% of all 1,450 assignments) — BPM6, SNA, ISO 3166,
   GFSM, M49, SITC, Comtrade, ISIC. `instrument` (13) and `data_basis` (11)
   carry **none**: 24 terms, 23% of assignments, minted here with no reuse
   search recorded, against the file's own `reuse before minting` rule.

   That is the only part of the chain that is hand-authored per thinker. The
   questions are not: all 11 are parameterised shapes (`What does he assume
   about {variable} in {where}?`) and **none of the 11 contains a domain
   word** — no "tariff", no "China" — so they transfer to another
   financial/economic thinker unchanged.

   The fix is not to write the 24 faster, it is to import candidates and let
   the existing gates filter them: a term survives only if it is *attested* in
   the corpus and only if some question *needs* it to discriminate. Both gates
   are already mechanical. Plausible sources to check: IMF **AREAER** (capital
   controls, FX intervention), **WTO/UNCTAD TRAINS** (trade measures), IMF and
   OECD fiscal/monetary/industrial-policy classifications for `instrument`;
   BPM6, Comtrade, SNA and SDMX source codes for `data_basis`. None has been
   checked yet — deferred 2026-10-21, not rejected.

Annotation reference lives in `internal/`: `reference/pipeline_structure.md`
(the 3-stage pipeline), `maps/` (one argument map per article), and
`maps/architecture/` (the general architecture and the side-by-side demo).

Do not add more output paths to the repo. Extracted text and caches belong in
`internal/`; anything shared with the team gets exported, not committed.
