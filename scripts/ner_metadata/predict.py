"""Run a trained token classifier over our paragraphs; write predicted spans.

Paragraph text comes from corpus.py, the same reader as the gold export, so a
predicted span's character offsets index the same string a labeller saw.

Steps:
  1. split each paragraph into words with character offsets, the way FiNER-ORD is
     tokenised (possessive 's, $, %, brackets, punctuation, - and / are separate words;
     decimals, 1,000, S&P and U.S. stay whole). The model's own tokenizer then splits
     the words (is_split_into_words). For BERT's WordPiece this gives the same subwords
     as raw text; for EconBERTa's SentencePiece every word, punctuation included, gets a
     word-start marker, which differs from its pretraining text (see README, 2026-11-29);
  2. encode with sliding windows (MAX_LEN subwords, STRIDE overlap), because many
     paragraphs are longer than the 128 subwords the model was trained on; each word
     takes its tag from the window where it sits furthest from an edge;
  3. a word's tag is the argmax at its first subword; a stray I- starts a span, as
     in training; a span's score is the mean probability of its words' tags.

Output, one record per paragraph, doccano-shaped so gold and predictions line up:
    {"id": "<article>#pN", "text": ..., "label": [[start, end, type], ...],
     "scores": [score, ...]}
to internal/ner_metadata/predictions/<run_name>/<input>.jsonl, with predict.json
alongside (model, settings, versions). Not for pre-filling gold labels.

Usage:
    .venv/Scripts/python.exe scripts/ner_metadata/predict.py                 # the test split
    .venv/Scripts/python.exe scripts/ner_metadata/predict.py --articles all  # every Setser article
    .venv/Scripts/python.exe scripts/ner_metadata/predict.py --articles source_test  # second test set
    .venv/Scripts/python.exe scripts/ner_metadata/predict.py --articles gmn_test|fishman_test|citadel_test|jwmason_test
    .venv/Scripts/python.exe scripts/ner_metadata/predict.py --model internal/ner_metadata/models/<run>
"""

import argparse
import datetime
import importlib.metadata
import json
import os
import re
import sys

import numpy as np
import torch
from transformers import AutoModelForTokenClassification, AutoTokenizer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import corpus  # noqa: E402

ROOT = corpus.ROOT
MODELS = os.path.join(ROOT, "internal", "ner_metadata", "models")
PRED = os.path.join(ROOT, "internal", "ner_metadata", "predictions")
DEFAULT_MODEL = os.path.join(MODELS, "run_a_finer_ord")

MAX_LEN = 128   # as in training
STRIDE = 32     # subwords shared by consecutive windows
BATCH = 32

# Words. Order matters: dotted abbreviations (U.S., a.m.) first, then words with an
# internal & (S&P) or a non-possessive apostrophe (O'Neill), and . or , only between
# digits (3.5, 1,200: "China.3", a footnote digit after a full stop, splits), then a
# possessive 's on its own, then any other single character.
# - and / are their own words (2026-11-26). Joined, a name inside a compound could
# never be a span: "Hicks" in "Hicks-Patinkin-Samuelson", "Libor" in "Libor-OIS",
# "Twitter" in "Twitter/X", and "non-U.S." came out "non-U . S .". FiNER-ORD already
# splits almost all of them; train_bert.split_compounds splits the rest.
WORD_RE = re.compile(
    r"(?:[A-Za-z]\.){2,}"
    r"|\w+(?:(?:&|['’](?!s\b)|(?<=\d)[.,](?=\d))\w+)*"
    r"|['’]s\b"
    r"|\S"
)


def words(text):
    """[(word, start, end)] with text[start:end] == word."""
    return [(m.group(), m.start(), m.end()) for m in WORD_RE.finditer(text)]


def predict_paragraphs(paras, tokenizer, model):
    """Per paragraph: (word list, per-word tag, per-word probability)."""
    word_lists = [[w for w, _, _ in words(p["text"])] for p in paras]
    keep = [i for i, wl in enumerate(word_lists) if wl]
    enc = tokenizer(
        [word_lists[i] for i in keep],
        is_split_into_words=True,
        truncation=True,
        max_length=MAX_LEN,
        stride=STRIDE,
        return_overflowing_tokens=True,
        padding=True,
        return_tensors="pt",
    )
    sample_of = enc.pop("overflow_to_sample_mapping").tolist()
    n_windows = len(sample_of)
    probs = []
    model.eval()
    with torch.no_grad():
        for b in range(0, n_windows, BATCH):
            batch = {k: v[b:b + BATCH] for k, v in enc.items()}
            probs.append(torch.softmax(model(**batch).logits, dim=-1).numpy())
    probs = np.concatenate(probs)
    id2label = model.config.id2label

    # best (distance from edge, tag, prob) per (paragraph, word)
    best = {}
    for win in range(n_windows):
        para = keep[sample_of[win]]
        wids = enc.word_ids(win)
        real = [k for k, w in enumerate(wids) if w is not None]
        lo, hi = real[0], real[-1]
        seen = set()
        for k, w in enumerate(wids):
            if w is None or w in seen:
                continue
            seen.add(w)                       # first subword of w in this window
            dist = min(k - lo, hi - k)
            if (para, w) not in best or dist > best[(para, w)][0]:
                tag_id = int(probs[win, k].argmax())
                best[(para, w)] = (dist, id2label[tag_id], float(probs[win, k, tag_id]))

    out = []
    for i, wl in enumerate(word_lists):
        tags = [best.get((i, w), (0, "O", 1.0))[1] for w in range(len(wl))]
        ps = [best.get((i, w), (0, "O", 1.0))[2] for w in range(len(wl))]
        out.append((tags, ps))
    return out, n_windows


def spans(text, tags, ps):
    """BIO -> ([start, end, type], score); a stray I- starts a new span."""
    ws = words(text)
    result, cur = [], None
    for (w, s, e), tag, p in zip(ws, tags, ps):
        kind = tag[2:] if tag != "O" else None
        if tag.startswith("I-") and cur and cur["type"] == kind:
            cur["end"], cur["ps"] = e, cur["ps"] + [p]
            continue
        if cur:
            result.append(cur)
            cur = None
        if kind:
            cur = {"start": s, "end": e, "type": kind, "ps": [p]}
    if cur:
        result.append(cur)
    return [([c["start"], c["end"], c["type"]], sum(c["ps"]) / len(c["ps"])) for c in result]


SOURCE_DIR = os.path.join(corpus.ROOT, "internal", "ner_metadata", "text", "setser_source")
SOURCE_SPLIT = os.path.join(corpus.OUT, "setser_source_split.json")
EXPORTS = {"setser_test": corpus.TEST_IMPORT,
           "setser_source_test": os.path.join(corpus.OUT, "setser_source_test.jsonl")}
# Test sets from other writers: <name>_articles.json lists files relative to the repo root.
OTHER_TESTS = ["gmn_test", "fishman_test", "citadel_test", "jwmason_test", "jwmason_source_test",
               "bis_test", "fed_test"]
for _name in OTHER_TESTS:
    EXPORTS[_name] = os.path.join(corpus.OUT, f"{_name}.jsonl")


def select(articles):
    """(files, input_name). "test": the random Setser test split; "source_test": the
    second test set, data-heavy posts chosen for named sources (not random)."""
    if articles in OTHER_TESTS:
        with open(os.path.join(corpus.OUT, f"{articles}_articles.json"), encoding="utf-8") as fh:
            return [os.path.join(corpus.ROOT, a["file"]) for a in json.load(fh)["articles"]], articles
    if articles == "source_test":
        with open(SOURCE_SPLIT, encoding="utf-8") as fh:
            return [os.path.join(SOURCE_DIR, a["file"]) for a in json.load(fh)["test"]], "setser_source_test"
    files = corpus.setser_files()
    if articles == "all":
        return files, "setser_all"
    with open(corpus.TEST_SPLIT, encoding="utf-8") as fh:
        wanted = {a["article"] for a in json.load(fh)["articles"]}
    chosen = [f for f in files if corpus.article_id(f) in wanted]
    if len(chosen) != len(wanted):
        sys.exit("test split names an article with no parsed file")
    return chosen, "setser_test"


def check_against_export(paras, input_name="setser_test"):
    """The gold export and this run must see identical text for every id."""
    export = EXPORTS.get(input_name, corpus.TEST_IMPORT)
    if not os.path.exists(export):
        return None
    with open(export, encoding="utf-8") as fh:
        exported = {r["id"]: r["text"] for r in map(json.loads, fh) if r}
    ours = {p["id"]: p["text"] for p in paras if p["id"] in exported}
    differ = [i for i in ours if ours[i] != exported[i]]
    if differ:
        sys.exit(f"{len(differ)} paragraphs differ from the gold export, e.g. {differ[0]}; "
                 "the reader changed since the export")
    return len(ours)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--articles", default="test", choices=["test", "source_test", *OTHER_TESTS, "all"])
    args = ap.parse_args()

    files, input_name = select(args.articles)
    paras = [p for f in files for p in corpus.paragraphs(f)[0]]
    matched = check_against_export(paras, input_name)

    tokenizer = AutoTokenizer.from_pretrained(args.model)
    # float32 explicitly, as in training (a model saved from a float16 checkpoint).
    model = AutoModelForTokenClassification.from_pretrained(args.model, dtype=torch.float32)
    results, n_windows = predict_paragraphs(paras, tokenizer, model)

    run_name = os.path.basename(os.path.normpath(args.model))
    out_dir = os.path.join(PRED, run_name)
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f"{input_name}.jsonl")
    n_spans = {}
    with open(out_path, "w", encoding="utf-8") as fh:
        for p, (tags, ps) in zip(paras, results):
            sp = spans(p["text"], tags, ps)
            for (_, _, t), _ in sp:
                n_spans[t] = n_spans.get(t, 0) + 1
            fh.write(json.dumps({"id": p["id"], "text": p["text"],
                                 "label": [s for s, _ in sp],
                                 "scores": [round(sc, 4) for _, sc in sp]},
                                ensure_ascii=False) + "\n")

    run_json = os.path.join(args.model, "run.json")
    meta = {
        "model": os.path.relpath(args.model, ROOT),
        "run_name": run_name,
        "trained_run": json.load(open(run_json, encoding="utf-8")).get("run_name")
        if os.path.exists(run_json) else None,
        "labels": list(model.config.id2label.values()),
        "input": input_name,
        "articles": [corpus.article_id(f) for f in files],
        "paragraphs": len(paras),
        "paragraphs_matched_to_gold_export": matched,
        "windows": n_windows,
        "max_len": MAX_LEN, "stride": STRIDE,
        "word_regex": WORD_RE.pattern,
        "predicted_spans": n_spans,
        "created": datetime.datetime.now().isoformat(timespec="seconds"),
        "versions": {p: importlib.metadata.version(p) for p in ("torch", "transformers")},
    }
    with open(os.path.join(out_dir, f"{input_name}.predict.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=2)
    print(f"{len(paras)} paragraphs, {n_windows} windows, spans {n_spans}")
    if matched is not None:
        print(f"text identical to the gold export for {matched} paragraphs")
    print(out_path)


if __name__ == "__main__":
    main()
