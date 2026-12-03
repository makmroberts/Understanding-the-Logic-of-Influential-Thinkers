"""Pretrained spaCy NER (en_core_web_trf) over our paragraphs; writes the same JSONL as predict.py.

The proposal's general-NER baseline: a pipeline trained on OntoNotes, with its labels
mapped onto our four types. The mapping and the edge trimming are fixed here before
any score was seen, and are not to be adjusted against test scores.

  PERSON -> person; ORG -> organization; GPE, LOC, FAC -> place (FAC: decision 21,
  named buildings); WORK_OF_ART -> source (titles, decision 15). NORP is dropped
  (demonyms are not entities, decision 1), as are LAW, PRODUCT, EVENT, LANGUAGE and
  the numeric labels (DATE, MONEY, PERCENT, ...), none of which is one of our types.

OntoNotes puts a leading "the" and a trailing possessive inside some spans ("The
Federal Reserve"); our span rules put them outside (rules 2 and 5), so they are
trimmed. Nothing else is changed.

Paragraph text comes from corpus.py, so offsets index the string the labeller saw.

Usage:
    .venv/Scripts/python.exe scripts/ner_metadata/spacy_predict.py --articles test|source_test|gmn_test|...
        [--variant posthoc_edges]
"""

import argparse
import datetime
import importlib.metadata
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import corpus  # noqa: E402
import predict  # noqa: E402  (select, check_against_export)

MODEL = "en_core_web_trf"
RUN_NAME = "spacy_en_core_web_trf"
MAP = {"PERSON": "person", "ORG": "organization", "GPE": "place", "LOC": "place",
       "FAC": "place", "WORK_OF_ART": "source"}
TYPES = ["person", "organization", "place", "source"]
LEAD_THE = re.compile(r"^(?:the|The|THE)\s+")
POSSESSIVE = re.compile(r"['’]s?$")


# Variants. "planned" is the mapping fixed before any score. "posthoc_edges"
# (2026-11-28) was written AFTER the error analysis showed the planned trimming cut
# real names ("McDonald’s", "Moody’s", "The Economist"); it is reported as post hoc.
# It drops the possessive trim and keeps a capitalised "The" in mid-sentence, where the
# capital says it belongs to the name; a sentence-initial or lower-case "the" is still
# trimmed. RESULT: worse on 7 of 9 sets (up to 13 fewer true positives, Fed). The
# premise was wrong: spaCy often puts the possessive inside multi-word names ("Federal
# Reserve's", "Bank of England's"), so the planned trim was right far more often than
# it cut a name. Kept as a recorded negative result; "planned" stays the baseline, and
# the rule is not to be tuned further against test scores.
VARIANTS = {"planned": RUN_NAME, "posthoc_edges": RUN_NAME + "_posthoc_edges"}
SENTENCE_START = re.compile(r"(?:^|[.!?:;]\s+|[\"“(]\s*)$")


def trim(text, s, e, variant="planned"):
    """Our span edges: no surrounding space, no leading "the", no trailing 's."""
    m = LEAD_THE.match(text[s:e])
    keep_the = (variant == "posthoc_edges" and m and text[s:s + 3] == "The"
                and not SENTENCE_START.search(text[:s]))
    if m and e - s > m.end() and not keep_the:
        s += m.end()
    m = POSSESSIVE.search(text[s:e])
    if variant == "planned" and m and m.start() > 0:
        e = s + m.start()
    while s < e and text[s].isspace():
        s += 1
    while e > s and text[e - 1].isspace():
        e -= 1
    return s, e


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--articles", default="test", choices=["test", "source_test", *predict.OTHER_TESTS, "all"])
    ap.add_argument("--variant", default="planned", choices=sorted(VARIANTS))
    args = ap.parse_args()
    run_name = VARIANTS[args.variant]

    import spacy
    nlp = spacy.load(MODEL, disable=["tagger", "parser", "attribute_ruler", "lemmatizer"])

    files, input_name = predict.select(args.articles)
    paras = [p for f in files for p in corpus.paragraphs(f)[0]]
    matched = predict.check_against_export(paras, input_name)

    out_dir = os.path.join(predict.PRED, run_name)
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f"{input_name}.jsonl")
    n_spans, dropped = {}, {}
    with open(out_path, "w", encoding="utf-8") as fh:
        for p, doc in zip(paras, nlp.pipe((p["text"] for p in paras), batch_size=16)):
            label = []
            for ent in doc.ents:
                t = MAP.get(ent.label_)
                if not t:
                    dropped[ent.label_] = dropped.get(ent.label_, 0) + 1
                    continue
                s, e = trim(p["text"], ent.start_char, ent.end_char, args.variant)
                if s < e:
                    label.append([s, e, t])
                    n_spans[t] = n_spans.get(t, 0) + 1
            fh.write(json.dumps({"id": p["id"], "text": p["text"], "label": sorted(label),
                                 "scores": [1.0] * len(label)}, ensure_ascii=False) + "\n")

    meta = {
        "model": MODEL, "run_name": run_name, "variant": args.variant, "method": "spaCy pretrained NER, labels mapped",
        "labels": [f"{b}-{t}" for t in TYPES for b in ("B", "I")],
        "label_map": MAP, "dropped_labels": dropped,
        "input": input_name, "articles": [corpus.article_id(f) for f in files],
        "paragraphs": len(paras), "paragraphs_matched_to_gold_export": matched,
        "predicted_spans": n_spans,
        "created": datetime.datetime.now().isoformat(timespec="seconds"),
        "versions": {k: importlib.metadata.version(k) for k in ("spacy", "en_core_web_trf", "torch")},
    }
    with open(os.path.join(out_dir, f"{input_name}.predict.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=2)
    print(f"{len(paras)} paragraphs, spans {n_spans}, dropped {dropped}")
    print(out_path)


if __name__ == "__main__":
    main()
