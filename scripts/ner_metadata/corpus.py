"""Body paragraphs of our parsed articles, as plain text with stable ids.

The one reader shared by the gold export (what gets labelled) and by predict.py
(what the model reads), so character offsets mean the same thing on both sides.
A paragraph's text is built here and nowhere else.

What counts as body follows GUIDELINE.md ("What to label", decision 3):
  - only `## Body`, split on `<!-- pN -->`;
  - footnotes are skipped: `[fnN]` paragraphs (reading lists, PDF notes), `[refN]`
    reference-list entries (Fed speeches), and the
    asterisk notes CFR pages carry as body paragraphs ("* ...", "**** ...", "**/ ...");
  - a markdown link keeps its visible text and loses its target:
    "[latest minutes](http://...)" -> "latest minutes".
Nothing else is changed, PDF artefacts included.

    export   draw N Setser articles with a fixed seed and write a doccano import, one
             record per paragraph, id "<article_id>#pN", no labels (labelled from
             scratch). Refuses to overwrite an existing export: labels may hang off it.
    show     print the body paragraphs of one article as the export would

Usage:
    .venv/Scripts/python.exe scripts/ner_metadata/corpus.py export [--n 5] [--seed 0]
    .venv/Scripts/python.exe scripts/ner_metadata/corpus.py show <article_id>
"""

import argparse
import glob
import json
import os
import random
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SETSER = os.path.join(ROOT, "internal", "extracted")
OUT = os.path.join(ROOT, "internal", "ner_metadata", "doccano")
TEST_IMPORT = os.path.join(OUT, "setser_test.jsonl")
TEST_SPLIT = os.path.join(OUT, "setser_test_articles.json")

PARA_RE = re.compile(r"^<!-- p(\d+) -->$")
LINK_RE = re.compile(r"\[([^\]]*)\]\([^)\s]*\)")
FOOTNOTE_RE = re.compile(r"^(\[fn\d+\]|\[ref\d+\]|\*)")


def strip_links(text):
    return LINK_RE.sub(r"\1", text)


def article_id(path):
    """doc_id from the front matter, else the filename without its date."""
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.startswith("doc_id:"):
                return line.split(":", 1)[1].strip().strip('"')
            if line.startswith("## Body"):
                break
    return re.sub(r"^\d{4}-\d{2}-\d{2}_", "", os.path.splitext(os.path.basename(path))[0])


def paragraphs(path):
    """(kept, skipped): kept is a list of {"id", "article", "p", "text"} in order;
    skipped counts the footnote paragraphs left out."""
    art = article_id(path)
    kept, skipped = [], 0
    in_body, pid, lines = False, None, []

    def flush():
        nonlocal skipped
        if pid is None:
            return
        raw = " ".join(l.strip() for l in lines if l.strip())
        if not raw:
            return
        if FOOTNOTE_RE.match(raw):
            skipped += 1
            return
        kept.append({"id": f"{art}#p{pid}", "article": art, "p": pid,
                     "text": strip_links(raw)})

    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.rstrip("\n")
            if line.startswith("## "):
                if in_body:
                    flush()
                    break
                in_body = line.strip() == "## Body"
                continue
            if not in_body:
                continue
            m = PARA_RE.match(line.strip())
            if m:
                flush()
                pid, lines = int(m.group(1)), []
            else:
                lines.append(line)
        else:
            if in_body:
                flush()
    return kept, skipped


def setser_files():
    return sorted(glob.glob(os.path.join(SETSER, "*.md")))


def export(n, seed):
    for path in (TEST_IMPORT, TEST_SPLIT):
        if os.path.exists(path):
            sys.exit(f"{path} exists; labels may depend on it. Move it aside to redraw.")
    files = setser_files()
    chosen = sorted(random.Random(seed).sample(files, n))
    os.makedirs(OUT, exist_ok=True)
    articles = []
    with open(TEST_IMPORT, "w", encoding="utf-8") as fh:
        for path in chosen:
            kept, skipped = paragraphs(path)
            for p in kept:
                fh.write(json.dumps({"text": p["text"], "label": [], "id": p["id"]},
                                    ensure_ascii=False) + "\n")
            words = sum(len(p["text"].split()) for p in kept)
            articles.append({"article": kept[0]["article"], "file": os.path.basename(path),
                             "paragraphs": len(kept), "footnotes_skipped": skipped,
                             "words": words})
            print(f"{kept[0]['article'][:60]:60s} {len(kept):4d} paragraphs "
                  f"{words:6d} words ({skipped} footnotes skipped)")
    split = {"seed": seed, "n": n, "drawn_from": len(files), "articles": articles}
    with open(TEST_SPLIT, "w", encoding="utf-8") as fh:
        json.dump(split, fh, indent=2)
    print(f"total {sum(a['paragraphs'] for a in articles)} paragraphs, "
          f"{sum(a['words'] for a in articles)} words")
    print(f"doccano import: {TEST_IMPORT}\nsplit: {TEST_SPLIT}")


def show(art):
    for path in setser_files():
        if article_id(path) == art:
            kept, skipped = paragraphs(path)
            for p in kept:
                print(f"[{p['id']}] {p['text']}\n")
            print(f"{len(kept)} paragraphs, {skipped} footnotes skipped")
            return
    sys.exit(f"no Setser article with id {art}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("--n", type=int, default=5)
    e.add_argument("--seed", type=int, default=0)
    s = sub.add_parser("show")
    s.add_argument("article_id")
    args = ap.parse_args()
    if args.cmd == "export":
        export(args.n, args.seed)
    else:
        show(args.article_id)


if __name__ == "__main__":
    main()
