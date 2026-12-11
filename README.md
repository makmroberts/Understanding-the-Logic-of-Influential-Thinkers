# Understanding the Logic of Influential Thinkers

A way to map how an influential thinker argues, so that a question can be answered with what
they actually wrote: every claim in the map is tied to the paragraph, and the characters, it
came from. Nothing here generates a position on their behalf.

The pipeline reads an article and writes one annotation file for it:

1. **Source record.** The text as numbered paragraphs with hashes, plus title, author, date and
   cited links, all read by fixed rules. No model; a field that cannot be found is left empty
   and flagged.
2. **Entities.** The people, organizations and places named in the text, from a small
   recognition model, each with a stable id.
3. **Argument map.** A language model cuts the article into claims and assigns each a role from
   a fixed ontology (question, main claim, mechanism, evidence, hidden assumption, caveat,
   opposing view and so on), links them with signed relations (supports, rebuts, qualifies ...),
   and tags what each claim is about. Every claim cites its paragraphs, and nearly every one carries the
   excerpt it rests on (a claim the author leaves unstated has none).
4. **Graph.** Articles, paragraphs, claims, tags and entities loaded into Neo4j as one graph,
   and written as an Obsidian vault with one note per article, claim, tag and entity.
5. **Retrieval.** A question returns the claims that bear on it, grouped by role, each with its
   citation. It reads the annotation JSON files directly, not Neo4j, calls no model and
   generates nothing.

The ontology is the fixed part and lives in one file; the model, the sources and the subject
vocabulary can change around it. Every claim and link the model writes is marked as not yet
reviewed by a person.

Brad Setser (CFR, *Follow the Money*) is the first analyst through it, and the tuning shows:
the subject vocabulary is international macroeconomics as he writes about it. Other authors
and your own documents run through the same steps; [docs/own-documents.md](docs/own-documents.md)
says what to expect.

What ships in the repository: source records for 25 Setser articles, 14 of them with an
argument map, and one record without a map for an article by another author (David Fishman,
"The Confidence Machine"), kept as the example of a second source. Article text is not shipped;
a parser downloads it. In Docker, runs write to a workspace (`workspace/default`) that starts
empty, so the graph and the vault hold only the articles you have run there; `ask` also reads
the shipped maps.

## Run it yourself

The pipeline runs in Docker on any OS. It takes an article URL or a folder of your own files
to a source record, entities, a cited argument map and a Neo4j graph, using your own API key.

```bash
cp .env.example .env                       # then put one API key in it
docker compose build pipeline
docker compose run --rm pipeline smoke     # checks the install, no key needed
```

Next: [quickstart](docs/quickstart.md), [commands](docs/commands.md),
[outputs](docs/outputs.md), [your own documents](docs/own-documents.md).

For how the annotation step works, see `annotation/README.md`; for what each script does,
`scripts/README.md`. The dated record of what was tried, measured and dropped is kept apart from
both, in `docs/notebook/`.

## The hand-drawn demo (where this started)

The project began with Setser articles drawn by hand as argument maps (`mermaid_code/`), parsed
into claims, links and subject labels, and browsed as an Obsidian vault. Those maps are an
earlier reading of the articles, not a reference answer; the pipeline above replaces them as
the way maps are made, and the graph in Neo4j holds the model's maps, not the hand-drawn ones.
The sections below describe that demo and its scripts, which still run.

### What it answers

> *What does he assume, without defending, about China?*

Seven claims, from seven different articles. No map tags that anywhere — the
answer is the intersection of two labels assigned for unrelated reasons.

Every claim is filed on two axes. **Role** is what it does in an argument: an
unstated assumption, a mechanism, a concession, a rival explanation. **Subject**
is what it is about: the variable, the economy, the policy instrument, the
evidence base. Neither is a sub-category of the other, so crossing them asks
questions neither axis can be asked alone — and the independence is measured,
not assumed (Cramér's V of 0.00 after bias correction, permutation p = 0.89).

Eleven such questions are kept as standing shapes with slots, and the vocabulary
exists only where one of them needs a term to separate two answers.

### Where to start

| | |
|---|---|
| **WORKED_EXAMPLE.md** | One article all the way through, in seven panels: 1,179 words of prose to 13 claims, 18 links, 57 subject labels and a citation. Start here if you want to check the method rather than read about it. |
| `WORKED_EXAMPLE_2.md` | The same walkthrough of a second article — different annotator, different template, and an argument that fans out into a typology instead of narrowing. The control on the first. |
| **PROCESS.md** | How the graph is built: the steps, the reasoning behind each with its sources, how to read a claim note, what the arithmetic computes, and the limits. |
| `docs/notebook/` | The lab notebooks: what was tried, what was measured, what failed. |
| `obsidian/` | The graph. Open the folder as an Obsidian vault; `index.md` is the way in, `Cells.md` holds a query per role-and-subject cell. |
| `mermaid_code/` | The hand-drawn argument maps. Hand-authored, so code never rewrites them. |

### Traceability

Every line records how it was known — read from the map, set by a declared rule,
or assigned by a model — so a reader can filter on provenance rather than trust
it. A claim is cited as `doc#node_id@map_rev`, because the node id alone is a
slot address that all twenty maps share.

Paragraph links are graded. `anchored` means the claim and the paragraph share a
distinctive literal, which is provenance; `candidate` means semantic overlap
only, and the vault never renders one as a source. Of 359 claims, 63 reach an
anchor, over 115 anchored paragraph links — a claim that gathers figures from
across an article is cited by every paragraph it gathers from.

### Running the demo scripts

```
python scripts/parse_maps.py                    # maps -> claims, links
python scripts/label_facets.py                  # the subject axis
python scripts/graph_indices.py                 # signs and indices
python scripts/link_passages.py                 # claim -> paragraph
python scripts/export_canvas.py                 # one canvas per article
python scripts/export_obsidian.py               # the vault
python scripts/worked_example.py --list         # then --doc X --out WORKED_EXAMPLE.md
```

Python standard library plus PyYAML; only `label_facets.py` needs the
`anthropic` SDK, and it has an offline path. Quit Obsidian before the export.
Wiping every generated file and running the chain again reproduces `data/` and
the vault with no content differences. `PROCESS.md` has the checks worth running
after a change.

### Limits of the demo

Three annotators split the twenty articles with no overlap, so no article has
two independent annotations and the agreement harness has nothing to measure.
The subject labels in `data/` came from a model session rather than a clean API
run, and every row says so. The vocabulary was written while reading these same
twenty articles, so its fixture score measures internal consistency. Of the 455
links, 294 carry no label in the source and take a declared convention. One map
is model-authored and flagged for human review. These are set out in full under
Limits in `PROCESS.md`.
