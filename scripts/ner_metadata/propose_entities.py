"""Propose entity mentions for every article record, with the served NER model.

The first of three steps that fill a record's `extensions.entities` automatically:

    propose   this file: the model reads each article's body paragraphs and writes
              the mentions it finds (name, type, paragraph, offsets, score)
    resolve   scripts/extractors/entities.py: matches each mention to an entity that
              already exists, or creates one with a stable id (no model)
    record    scripts/extractors/metadata.py folds the resolved entities in

Reads   data/articles/<id>.json, and the source text each one names
        (article.source_text.path), split by the same reader as the gold labels
Writes  data/entities/mentions/<id>.json: names and offsets only, no article text

Kept: person, organization, place. `source` is left out: no fine-tuned model recalls
it (pooled recall 0.00 to 0.02 on the test sets); cited sources come from the
citation step instead. Footnotes are not read, as in the guideline.

Offsets index the paragraph text whose hash the record stores, and each mention file
keeps those hashes, so a mention can be checked against the record and goes stale
when its paragraph changes. An article is skipped when its paragraph hashes and the
model are unchanged since the last run.

Usage:
    .venv/Scripts/python.exe scripts/ner_metadata/propose_entities.py           # all records
    .venv/Scripts/python.exe scripts/ner_metadata/propose_entities.py --force   # re-run all
    .venv/Scripts/python.exe scripts/ner_metadata/propose_entities.py --model <dir>
"""

import argparse
import datetime
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import corpus  # noqa: E402
import predict  # noqa: E402

ROOT = corpus.ROOT
RECORDS = os.path.join(ROOT, "data", "articles")
OUT = os.path.join(ROOT, "data", "entities", "mentions")
SERVED = os.path.join(ROOT, "internal", "ner_metadata", "models_kaggle", "models",
                      "run_c_plus_source_posts_econberta_s2")
KEEP = {"person", "organization", "place"}


def file_sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return "sha256:" + h.hexdigest()


def sha(text):
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--model", default=SERVED)
    ap.add_argument("--force", action="store_true", help="re-run articles that are up to date")
    args = ap.parse_args()

    run = json.load(open(os.path.join(args.model, "run.json"), encoding="utf-8"))
    model_id = {"run_name": run["run_name"], "base": run["model_name"], "seed": run["seed"],
                "weights": file_sha(os.path.join(args.model, "model.safetensors"))}

    jobs = []
    for name in sorted(os.listdir(RECORDS)):
        rec = json.load(open(os.path.join(RECORDS, name), encoding="utf-8"))
        aid, path = rec["article"]["id"], rec["article"]["source_text"]["path"]
        record_sha = {p["id"]: p["sha256"] for p in rec["paragraphs"]}
        paras = [dict(p, pid="p%d" % p["p"]) for p in corpus.paragraphs(os.path.join(ROOT, path))[0]]
        for p in paras:  # the reader and the record must hash the same text
            if record_sha.get(p["pid"]) != sha(p["text"]):
                sys.exit(f"{aid}#{p['pid']}: paragraph text differs from the record's hash; "
                         "re-run scripts/extractors/metadata.py first")
        out = os.path.join(OUT, f"{aid}.json")
        if os.path.exists(out) and not args.force:
            old = json.load(open(out, encoding="utf-8"))
            if old["model"] == model_id and old["paragraphs"] == {p["pid"]: sha(p["text"]) for p in paras}:
                continue
        jobs.append((aid, path, paras, out))
    print(f"{len(jobs)} article(s) to read")
    if not jobs:
        return

    import torch
    from transformers import AutoModelForTokenClassification, AutoTokenizer
    tok = AutoTokenizer.from_pretrained(args.model)
    model = AutoModelForTokenClassification.from_pretrained(args.model, dtype=torch.float32)
    os.makedirs(OUT, exist_ok=True)
    for aid, path, paras, out in jobs:
        results, _ = predict.predict_paragraphs(paras, tok, model) if paras else ([], 0)
        mentions = []
        for p, (tags, ps) in zip(paras, results):
            for (s, e, t), score in predict.spans(p["text"], tags, ps):
                if t in KEEP:
                    mentions.append({"paragraph_id": p["pid"], "start": s, "end": e, "type": t,
                                     "name": p["text"][s:e], "score": round(score, 4)})
        doc = {"article_id": aid, "source_text": path, "model": model_id,
               "kept_types": sorted(KEEP),
               "paragraphs": {p["pid"]: sha(p["text"]) for p in paras},
               "created": datetime.datetime.now().isoformat(timespec="seconds"),
               "mentions": mentions}
        with open(out, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(doc, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
        print(f"{aid}: {len(mentions)} mentions")


if __name__ == "__main__":
    main()
