"""Word-list baseline: whole-word matching against a vocabulary built from training labels.

The proposal's first baseline is "whole-word matching against a hand-built
vocabulary". Here the vocabulary is built mechanically from the training labels,
so it is reproducible and sees nothing from any test set:

  entries      every string labelled in the training files (run C's training data
               plus its validation file, and FiNER-ORD train), with its most
               common type
  filter       a string is kept only if it is labelled in at least MIN_LABELLED_RATE
               of its whole-word occurrences in that same training text, which
               drops words that are usually not names ("Treasury" the bond, "May")
  matching     on predict.words() tokens, longest entry first, never inside a
               longer match: the same word boundaries the models are scored on

Writes predictions in predict.py's format, so score.py scores it like any model.

Usage:
    .venv/Scripts/python.exe scripts/ner_metadata/wordlist_baseline.py --articles jwmason_test
    .venv/Scripts/python.exe scripts/ner_metadata/wordlist_baseline.py --show-vocab 40
"""

import argparse
import collections
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import corpus  # noqa: E402
import predict  # noqa: E402
import train_bert  # noqa: E402  (training file lists and FiNER-ORD loader)

RUN_NAME = "wordlist_train_vocabulary"
MIN_LABELLED_RATE = 0.5
TYPES = ["person", "organization", "place", "source"]


def training_texts():
    """[(tokens, tags)] for every training sentence: our files as BIO over
    predict.words, FiNER-ORD train split at - and / like the models see it."""
    ours, _ = train_bert.load_ours(train_bert.RUN_C_TRAIN + train_bert.RUN_B_VALIDATION)
    finer = train_bert.load_split("train")
    train_bert.repair_stray_i(finer)
    train_bert.split_compounds(finer)
    return [(s["tokens"], s["tags"]) for s in ours + finer]


def spans_of(tags):
    """[(i, j, type)] for BIO tags; MASK and O are outside."""
    out, i = [], 0
    while i < len(tags):
        if tags[i].startswith("B-"):
            t, j = tags[i][2:], i + 1
            while j < len(tags) and tags[j] == "I-" + t:
                j += 1
            out.append((i, j, t))
            i = j
        else:
            i += 1
    return out


def build_vocabulary():
    sents = training_texts()
    typed = collections.defaultdict(collections.Counter)
    for toks, tags in sents:
        for i, j, t in spans_of(tags):
            typed[tuple(toks[i:j])][t] += 1
    # whole-word occurrences of each candidate, labelled or not
    maxlen = max(len(k) for k in typed)
    seen = collections.Counter()
    for toks, _ in sents:
        for i in range(len(toks)):
            for n in range(1, maxlen + 1):
                key = tuple(toks[i:i + n])
                if len(key) == n and key in typed:
                    seen[key] += 1
    vocab, dropped = {}, 0
    for key, c in typed.items():
        if sum(c.values()) / max(seen[key], 1) >= MIN_LABELLED_RATE:
            vocab[key] = c.most_common(1)[0][0]
        else:
            dropped += 1
    return vocab, {"candidates": len(typed), "kept": len(vocab), "dropped_ambiguous": dropped}


def tag_paragraph(text, vocab, maxlen):
    ws = predict.words(text)
    toks = [w for w, _, _ in ws]
    out, i = [], 0
    while i < len(toks):
        for n in range(min(maxlen, len(toks) - i), 0, -1):
            t = vocab.get(tuple(toks[i:i + n]))
            if t:
                out.append([ws[i][1], ws[i + n - 1][2], t])
                i += n
                break
        else:
            i += 1
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--articles", default="test",
                    choices=["test", "source_test", *predict.OTHER_TESTS, "all"])
    ap.add_argument("--show-vocab", type=int, metavar="N", help="print N entries per type and stop")
    args = ap.parse_args()

    vocab, stats = build_vocabulary()
    if args.show_vocab:
        print(stats)
        by = collections.defaultdict(list)
        for k, t in vocab.items():
            by[t].append(" ".join(k))
        for t in TYPES:
            print(t, len(by[t]), sorted(by[t])[:args.show_vocab])
        return
    maxlen = max(len(k) for k in vocab)

    files, input_name = predict.select(args.articles)
    paras = [p for f in files for p in corpus.paragraphs(f)[0]]
    matched = predict.check_against_export(paras, input_name)
    out_dir = os.path.join(predict.PRED, RUN_NAME)
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f"{input_name}.jsonl")
    n = collections.Counter()
    with open(out_path, "w", encoding="utf-8") as fh:
        for p in paras:
            label = tag_paragraph(p["text"], vocab, maxlen)
            n.update(t for _, _, t in label)
            fh.write(json.dumps({"id": p["id"], "text": p["text"], "label": label}, ensure_ascii=False) + "\n")
    meta = {"run_name": RUN_NAME, "method": "word list from training labels",
            "labels": [f"{b}-{t}" for t in TYPES for b in ("B", "I")],
            "min_labelled_rate": MIN_LABELLED_RATE, "vocabulary": stats,
            "input": input_name, "paragraphs": len(paras),
            "paragraphs_matched_to_gold_export": matched, "predicted_spans": dict(n),
            "created": datetime.datetime.now().isoformat(timespec="seconds")}
    with open(os.path.join(out_dir, f"{input_name}.predict.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=2)
    print(f"{len(paras)} paragraphs, spans {dict(n)}, vocabulary {stats}")
    print(out_path)


if __name__ == "__main__":
    main()
