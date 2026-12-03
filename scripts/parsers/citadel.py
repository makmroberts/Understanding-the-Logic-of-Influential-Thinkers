"""Extract Citadel Securities macro notes into annotation-ready Markdown.

The third publisher adapter. citadelsecurities.com answers scripts with a
Cloudflare JavaScript challenge, not the page, so this parser does not fetch.
It reads a page a person saved in a browser with the Obsidian Web Clipper,
which is Markdown with a YAML header:

    ---
    title: "..."
    source: "https://www.citadelsecurities.com/news-and-insights/<section>/<slug>/"
    author:
      - "[[Name]]"
    published: 2026-11-20
    created: 2026-11-23        # when it was clipped
    ---
    body Markdown

What the source looks like, and what is done with it:

  body          blocks separated by blank lines. Each kept block is one paragraph.
  emphasis      notes bold whole sentences (**...**) and italicise phrases (_..._).
                The markers are dropped and the words kept.
  section opener  sections open with an all-caps bold sentence. It is the first
                sentence of the paragraph, so it stays in the paragraph.
  figures       `![](src)` images. A `<sup>Source: ...</sup>` line after an image
                is that chart's caption. Some notes are mostly charts with no
                captions, and those images become figures with an empty title.
  footer        everything from "Copyright ©" or "Legal Entities Disseminating"
                on is legal boilerplate and is dropped.

Metadata comes only from the clipping header and the URL. Publisher is the
site's owner, section is the URL's path segment as written, and the date is
`published` as clipped. Nothing is guessed. A missing field stays empty, so
the extractor flags it. `retrieved_at` is the clipping's `created` date,
because that is when the page was read. `page_sha256` hashes the clip file.

Stdlib only, like the other parsers.

Usage:
    python scripts/parsers/citadel.py --clip internal/ner_metadata/text/citadel_clips/2018-again.md \
        --out internal/ner_metadata/text/citadel
    python scripts/parsers/citadel.py --clip <file.md> --check   # parse, print, write nothing
"""

import argparse
import hashlib
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from parsers import common as lib  # noqa: E402

PUBLISHER = "Citadel Securities"
URL_RE = re.compile(r"^https://www\.citadelsecurities\.com/news-and-insights/([^/]+)/([^/]+)/?$")
FRONT_RE = re.compile(r"\A---\n(.*?)\n---\n", re.S)
AUTHOR_RE = re.compile(r'^\s*-\s*"?\[\[([^\]]+)\]\]"?\s*$')
FOOTER_RE = re.compile(r"^(Copyright ©|Legal Entities Disseminating this Material)")
IMAGE_RE = re.compile(r"^!\[([^\]]*)\]\(([^)\s]+)\)$")
CAPTION_RE = re.compile(r"^<sup>(.*)</sup>$", re.S)
MD_LINK_RE = re.compile(r"\[([^\]]*)\]\((https?://[^)\s]+)\)")
BARE_URL_RE = re.compile(r"(?<![(\[])(https?://[^\s)\]]+)")
BOLD_RE = re.compile(r"\*\*")
# _italic_ only where the underscore is not inside a word (URLs and names keep theirs)
ITALIC_RE = re.compile(r"(?<![\w/])_(?=\S)(.+?)(?<=\S)_(?![\w/])")


def front_matter(text):
    m = FRONT_RE.match(text)
    if not m:
        return {}, text
    fields, authors = {}, []
    for line in m.group(1).split("\n"):
        a = AUTHOR_RE.match(line)
        if a:
            authors.append(a.group(1).strip())
        elif ":" in line and not line.startswith(" "):
            key, value = line.split(":", 1)
            fields[key.strip()] = value.strip().strip('"')
    fields["authors"] = authors
    return fields, text[m.end():]


def plain_emphasis(block):
    """Drop Markdown emphasis markers but keep link syntax and the words."""
    return ITALIC_RE.sub(r"\1", BOLD_RE.sub("", block))


def parse(path):
    raw = open(path, encoding="utf-8").read()
    fields, body = front_matter(raw)
    url = fields.get("source", "")
    m = URL_RE.match(url)
    section, slug = (m.group(1), m.group(2)) if m else ("", os.path.splitext(os.path.basename(path))[0])

    paragraphs, figures, notes, dropped_footer = [], [], [], 0
    for block in (b.strip() for b in re.split(r"\n\s*\n", body)):
        if not block:
            continue
        if FOOTER_RE.match(block):
            dropped_footer = 1
            break
        img = IMAGE_RE.match(block)
        if img:
            figures.append({"title": img.group(1), "src": img.group(2), "after": len(paragraphs)})
            continue
        cap = CAPTION_RE.match(block)
        if cap:
            if figures and not figures[-1]["title"]:
                figures[-1]["title"] = cap.group(1).strip()
            else:
                notes.append("A caption with no image before it was dropped: %r." % cap.group(1)[:60])
            continue
        paragraphs.append(re.sub(r"\s+", " ", plain_emphasis(block)))

    refs, seen = [], set()
    for para in paragraphs:
        for lm in MD_LINK_RE.finditer(para):
            if lm.group(2) not in seen:
                seen.add(lm.group(2))
                refs.append({"label": lm.group(1), "href": lm.group(2)})
        for bm in BARE_URL_RE.finditer(MD_LINK_RE.sub(" ", para)):
            href = bm.group(1).rstrip(".,;:")
            if href not in seen:
                seen.add(href)
                refs.append({"label": "", "href": href})

    plain = " ".join(MD_LINK_RE.sub(r"\1", p) for p in paragraphs)
    notes = ["Read from an Obsidian Web Clipper save of the page: the site serves scripts "
             "a JavaScript challenge, so it cannot be fetched."] + notes
    if not dropped_footer:
        notes.append("No legal footer found; check the end of the body by hand.")
    uncaptioned = sum(1 for f in figures if not f["title"])
    if uncaptioned:
        notes.append("%d of %d figures have no caption in the page." % (uncaptioned, len(figures)))
    created = fields.get("created", "")
    return {
        "url": url, "slug": slug, "title": fields.get("title", ""),
        "authors": fields.get("authors", []), "publisher": PUBLISHER, "series": "",
        "section": section, "doc_type": "", "date_published": fields.get("published", ""),
        "date_modified": "", "paragraphs": paragraphs, "figures": figures, "references": refs,
        "word_count": len(plain.split()),
        "page_sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
        "retrieved_at": (created + "T00:00:00Z") if created else "",
        "owner": "", "notes": notes,
    }


def main():
    ap = argparse.ArgumentParser(description="Extract Citadel Securities notes from saved clippings.")
    ap.add_argument("--clip", action="append", default=[], required=True, help="clipping .md, repeatable")
    ap.add_argument("--out", default=lib.OUT_DIR)
    ap.add_argument("--check", action="store_true", help="parse and report, write nothing")
    args = ap.parse_args()

    bad, rows = 0, []
    for path in args.clip:
        doc = parse(path)
        empty = lib.warn_empty(doc, "the block rules in parsers/citadel.py")
        date = (doc["date_published"] or "")[:10]
        print("%s\n  -> %s_%s.md  (%d paras, %d words, %d figs, %d refs)"
              % (path, date, doc["slug"], len(doc["paragraphs"]), doc["word_count"],
                 len(doc["figures"]), len(doc["references"])))
        for note in doc["notes"]:
            print("  note: %s" % note)
        if not date:
            print("    WARNING: no published date - the record will be flagged")
        if empty or not date:
            bad += 1
            continue
        if args.check:
            continue
        os.makedirs(args.out, exist_ok=True)
        name = "%s_%s.md" % (date, doc["slug"])
        with open(os.path.join(args.out, name), "w", encoding="utf-8") as fh:
            fh.write(lib.render(doc))
        rows.append({"url": doc["url"], "file": name, "title": doc["title"],
                     "date": date, "paragraphs": len(doc["paragraphs"])})
    if rows:
        import csv
        path = os.path.join(args.out, "_manifest.csv")
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        print("manifest: %s (%d rows)" % (path, len(rows)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
