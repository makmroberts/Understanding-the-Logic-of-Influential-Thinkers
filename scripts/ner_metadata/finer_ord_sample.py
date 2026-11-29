"""Hand-check FiNER-ORD against GUIDELINE.md on a random sample of its articles.

The automatic checks (type conflicts, strings labelled in one place and O in
another) cannot see an entity FiNER-ORD never labels anywhere. Labelling a few of its
articles from scratch under our guideline, then comparing, can.

    export   draw N articles with a fixed seed; write a doccano import with NO labels
             (labelled from scratch), and FiNER-ORD's own labels to a separate file
    compare  score a doccano export of those articles against FiNER-ORD's labels

Text is FiNER-ORD's tokens joined by single spaces ("Wal - Mart"), one sentence per
line, so every token has an exact character offset. Output stays in internal/.

Usage:
    .venv/Scripts/python.exe scripts/ner_metadata/finer_ord_sample.py export [--n 4] [--seed 0]
    .venv/Scripts/python.exe scripts/ner_metadata/finer_ord_sample.py compare <doccano_export.jsonl>
"""

import argparse
import collections
import json
import os
import random
import sys

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA = os.path.join(ROOT, "internal", "ner_metadata", "text", "finer-ord")
OUT = os.path.join(ROOT, "internal", "ner_metadata", "doccano")
SAMPLE = os.path.join(OUT, "finer_ord_sample.jsonl")          # doccano import
GOLD = os.path.join(OUT, "finer_ord_sample_gold.jsonl")       # FiNER-ORD's labels

TAG = {0: "O", 1: "B-PER", 2: "I-PER", 3: "B-LOC", 4: "I-LOC", 5: "B-ORG", 6: "I-ORG"}
# FiNER-ORD type -> our type. It has nothing for `source`.
TYPE = {"PER": "person", "ORG": "organization", "LOC": "place"}


def article(df, doc):
    """(text, FiNER-ORD spans as [start, end, type]) for one document."""
    lines, spans, offset = [], [], 0
    for _, g in df[df.doc_idx == doc].groupby("sent_idx", sort=True):
        pos, cur = offset, None
        for token, label in zip(g.gold_token, g.gold_label):
            tag = TAG[int(label)]
            start, end = pos, pos + len(token)
            if tag.startswith("B-") or (tag.startswith("I-") and (cur is None or cur[2] != TYPE[tag[2:]])):
                if cur:
                    spans.append(cur)
                cur = [start, end, TYPE[tag[2:]]]
            elif tag.startswith("I-"):
                cur[1] = end
            elif cur:
                spans.append(cur)
                cur = None
            pos = end + 1
        if cur:
            spans.append(cur)
        line = " ".join(g.gold_token)
        lines.append(line)
        offset += len(line) + 1
    return "\n".join(lines), spans


def export(n, seed, split):
    df = pd.read_parquet(os.path.join(DATA, "%s.parquet" % split))
    docs = sorted(random.Random(seed).sample(sorted(df.doc_idx.unique()), n))
    os.makedirs(OUT, exist_ok=True)
    with open(SAMPLE, "w", encoding="utf-8") as fs, open(GOLD, "w", encoding="utf-8") as fg:
        for doc in docs:
            text, spans = article(df, doc)
            key = "finer-ord/%s/%d" % (split, doc)
            fs.write(json.dumps({"text": text, "label": [], "id": key}, ensure_ascii=False) + "\n")
            fg.write(json.dumps({"id": key, "text": text, "label": spans}, ensure_ascii=False) + "\n")
            print("%-24s %5d chars, %3d FiNER-ORD spans" % (key, len(text), len(spans)))
    print("doccano import: %s\nFiNER-ORD labels: %s" % (SAMPLE, GOLD))


def records(path):
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def trim(text, start, end):
    """Drop whitespace at a span's edges. doccano selections often take the space
    after a word, which is not content; anything else about the span stays strict."""
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end


def compare(path):
    gold = {r["id"]: r for r in records(GOLD)}
    ours = records(path)
    tally = collections.Counter()
    trimmed = 0
    rows = []
    for r in ours:
        # doccano keeps imported fields; match on our id, else on identical text
        key = r.get("id") if r.get("id") in gold else next(
            (k for k, g in gold.items() if g["text"] == r["text"]), None)
        if key is None:
            print("skipped a record that matches no sampled article", file=sys.stderr)
            continue
        text = gold[key]["text"]
        g = {(s, e): t for s, e, t in gold[key]["label"]}
        o = {}
        for s, e, t in (r.get("label") or r.get("entities") or []):
            span = trim(text, s, e)
            trimmed += span != (s, e)
            o[span] = t
        for span in sorted(set(g) | set(o)):
            gt, ot = g.get(span), o.get(span)
            if gt and ot:
                kind = "agree" if gt == ot else "type differs"
            else:
                kind = "ours only" if ot else "FiNER-ORD only"
            tally[kind] += 1
            if kind != "agree":
                rows.append((key, kind, text[span[0]:span[1]], gt or "-", ot or "-"))
    total_ours = tally["agree"] + tally["type differs"] + tally["ours only"]
    print("spans: %s (%d of ours had edge whitespace trimmed)" % (dict(tally), trimmed))
    if total_ours:
        print("FiNER-ORD finds %.0f%% of our spans with the same type" % (100 * tally["agree"] / total_ours))
    for key, kind, s, gt, ot in rows:
        print("  %-22s %-15s %-30r FiNER-ORD=%-13s ours=%s" % (key, kind, s, gt, ot))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("--n", type=int, default=4)
    e.add_argument("--seed", type=int, default=0)
    e.add_argument("--split", default="train")
    c = sub.add_parser("compare")
    c.add_argument("export_file")
    args = ap.parse_args()
    if args.cmd == "export":
        export(args.n, args.seed, args.split)
    else:
        compare(args.export_file)


if __name__ == "__main__":
    main()
