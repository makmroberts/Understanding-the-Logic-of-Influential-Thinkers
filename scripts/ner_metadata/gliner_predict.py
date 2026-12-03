"""Zero-shot GLiNER over our paragraphs; writes the same JSONL as predict.py.

GLiNER is given our four type names as they are ("person", "organization", "place",
"source"), as planned: no descriptions, no examples. The wording and the threshold
are fixed here before any test score was seen; changing them after looking at test
scores would be tuning on the test set (tune on training articles instead, and say so).

Paragraph text comes from corpus.py, so offsets index the string the labeller saw.
GLiNER reads at most a few hundred words, so a long paragraph is split at sentence
ends into chunks of at most MAX_WORDS words, and spans are shifted back to paragraph
offsets.

Usage:
    .venv/Scripts/python.exe scripts/ner_metadata/gliner_predict.py [--articles source_test|all]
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

MODEL = "urchade/gliner_medium-v2.1"
# Variants. "plain" is the planned run: our four type names, fixed before any score.
# "source_subtypes" (2026-11-27) asks for kinds of source by name and maps them back
# to "source". It was written AFTER seeing how sources fail on the test sets (data
# products typed organization, titles not found), so it is not a clean zero-shot
# result: it is checked on training gold first and reported as chosen post hoc.
# Its wording is fixed here and is not to be adjusted against test scores.
VARIANTS = {
    "plain": {"run_name": "gliner_medium_v2.1_zeroshot",
              "prompts": {"person": "person", "organization": "organization",
                          "place": "place", "source": "source"}},
    "source_subtypes": {"run_name": "gliner_medium_v2.1_source_subtypes",
                        "prompts": {"person": "person", "organization": "organization",
                                    "place": "place", "dataset": "source",
                                    "statistical release": "source", "report": "source",
                                    "title of a paper or article": "source",
                                    "price index or benchmark": "source"}},
}
TYPES = ["person", "organization", "place", "source"]
THRESHOLD = 0.5          # GLiNER's default
MAX_WORDS = 200
SENT_END = re.compile(r"(?<=[.!?])\s+")


def chunks(text):
    """[(start, chunk)] covering text, split at sentence ends, <= MAX_WORDS words."""
    out, start, cur = [], 0, ""
    pos = 0
    for piece in SENT_END.split(text):
        at = text.index(piece, pos)
        pos = at + len(piece)
        if cur and len((cur + " " + piece).split()) > MAX_WORDS:
            out.append((start, text[start:prev_end]))
            start = at
        cur = text[start:pos]
        prev_end = pos
    if text[start:].strip():
        out.append((start, text[start:]))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--articles", default="test", choices=["test", "source_test", *predict.OTHER_TESTS, "all"])
    ap.add_argument("--variant", default="plain", choices=sorted(VARIANTS))
    ap.add_argument("--gold-input", help="label the paragraphs of this gold JSONL instead "
                    "(a training file, to check a variant before any test set)")
    args = ap.parse_args()
    run_name, prompts = VARIANTS[args.variant]["run_name"], VARIANTS[args.variant]["prompts"]

    from gliner import GLiNER
    model = GLiNER.from_pretrained(MODEL)

    if args.gold_input:
        files, input_name = [], os.path.splitext(os.path.basename(args.gold_input))[0]
        paras = [{"id": r["id"], "text": r["text"]} for r in map(json.loads, open(args.gold_input, encoding="utf-8"))]
        matched = len(paras)
    else:
        files, input_name = predict.select(args.articles)
        paras = [p for f in files for p in corpus.paragraphs(f)[0]]
        matched = predict.check_against_export(paras, input_name)

    out_dir = os.path.join(predict.PRED, run_name)
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f"{input_name}.jsonl")
    n_spans, n_chunks = {}, 0
    with open(out_path, "w", encoding="utf-8") as fh:
        for p in paras:
            label, scores = [], []
            for off, chunk in chunks(p["text"]):
                n_chunks += 1
                for ent in model.predict_entities(chunk, list(prompts), threshold=THRESHOLD):
                    s, e = off + ent["start"], off + ent["end"]
                    s, e = predict_trim(p["text"], s, e)
                    if s < e:
                        label.append([s, e, prompts[ent["label"]]])
                        scores.append(round(float(ent["score"]), 4))
                        n_spans[ent["label"]] = n_spans.get(ent["label"], 0) + 1
            order = sorted(range(len(label)), key=lambda k: label[k])
            fh.write(json.dumps({"id": p["id"], "text": p["text"],
                                 "label": [label[k] for k in order],
                                 "scores": [scores[k] for k in order]},
                                ensure_ascii=False) + "\n")

    meta = {
        "model": MODEL, "run_name": run_name, "method": "GLiNER zero-shot", "variant": args.variant,
        "labels": [f"{b}-{t}" for t in TYPES for b in ("B", "I")],
        "prompt_types": prompts, "threshold": THRESHOLD, "max_words": MAX_WORDS,
        "input": input_name, "articles": [corpus.article_id(f) for f in files],
        "paragraphs": len(paras), "chunks": n_chunks,
        "paragraphs_matched_to_gold_export": matched, "predicted_spans": n_spans,
        "created": datetime.datetime.now().isoformat(timespec="seconds"),
        "versions": {k: importlib.metadata.version(k) for k in ("gliner", "torch", "transformers")},
    }
    with open(os.path.join(out_dir, f"{input_name}.predict.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=2)
    print(f"{len(paras)} paragraphs, {n_chunks} chunks, spans {n_spans}")
    print(out_path)


def predict_trim(text, s, e):
    while s < e and text[s].isspace():
        s += 1
    while e > s and text[e - 1].isspace():
        e -= 1
    return s, e


if __name__ == "__main__":
    main()
