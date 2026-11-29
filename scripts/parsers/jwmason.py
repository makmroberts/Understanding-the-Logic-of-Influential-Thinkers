"""Extract J. W. Mason's blog posts (jwmason.org, "slackwire") into annotation-ready Markdown.

The fourth publisher adapter. The site is a stock WordPress install on the
Twenty Fifteen theme and serves pages to scripts; robots.txt disallows only
/wp-admin/. Fetching, the cache, `to_markdown`, `render` and the driver are
shared (`common.py`); this file is only what knows how this site builds a page.

Usage:
    python scripts/parsers/jwmason.py --index internal/ner_metadata/text/jwmason/_index.csv
    python scripts/parsers/jwmason.py --url https://jwmason.org/slackwire/can-sanders-do-it/
    python scripts/parsers/jwmason.py --url <url> --check      # parse, print, write nothing

What the source looks like, and what is done with it:

  index         the WordPress REST API (`/wp-json/wp/v2/posts`) lists every post
                with its id, date and link. `--index` writes that list; it is
                only used to choose posts. Text and metadata come from the page.
  metadata      no JSON-LD and no Open Graph tags. The theme's own markup is the
                record: `h1.entry-title`, `time.entry-date.published`,
                `time.updated`, the `author vcard` link, and `p.site-title`
                for the publisher. Section is the URL's first path segment as
                written ("slackwire"). Tags are kept as `source_tags`.
  body          `<div class="entry-content">` up to `<!-- .entry-content -->`.
                `<p>`, `<h1>`-`<h4>` and `<li>` are paragraphs, in reading order.
  blockquotes   hold one or more `<p>`. Each inner `<p>` is a paragraph like any
                other: quotation and the author's own text are not told apart,
                for the reason in parsers/README.md ("Traps already found").
  line breaks   `<br>` inside a paragraph (poems, quoted verse) is a space, as in
                every other parser. Paragraph numbering is not changed by it.
  figures       `<figure class="wp-caption">` with `<figcaption>`, and bare
                `<img>` outside a figure. The caption is the title, else the
                img `alt`, else "untitled figure".
  comments      `#comments` is after the article and never read.

Stdlib only, like the other parsers.
"""

import argparse
import csv
import json
import os
import re
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from parsers import common as lib

SITE = "https://jwmason.org"
API_POSTS = SITE + "/wp-json/wp/v2/posts?per_page=100&page=%d&_fields=id,date,link,title"

BODY_RE = re.compile(r'<div class="entry-content">(.*?)</div><!-- \.entry-content -->', re.S)
TITLE_RE = re.compile(r'<h1 class="entry-title">(.*?)</h1>', re.S)
# A post never edited has one element, class "entry-date published updated"; an
# edited one has two, "entry-date published" and "updated". 46 of 574 are the first.
PUBLISHED_RE = re.compile(r'<time class="entry-date published(?: updated)?" datetime="([^"]+)"')
UPDATED_RE = re.compile(r'<time class="(?:entry-date published )?updated" datetime="([^"]+)"')
AUTHOR_RE = re.compile(r'<span class="author vcard"><a[^>]*>(.*?)</a>', re.S)
SITE_TITLE_RE = re.compile(r'<p class="site-title"><a[^>]*>(.*?)</a>', re.S)
TAG_LINK_RE = re.compile(r'<a href="[^"]*/tag/[^"]*" rel="tag">(.*?)</a>', re.S)
TAGS_SPAN_RE = re.compile(r'<span class="tags-links">(.*?)</span>\s*</footer>', re.S)

# `li` before `p` in the alternation does not matter: finditer takes the
# leftmost match, so an `<li><p>` item is one paragraph and a blockquote's
# inner `<p>`s are each their own.
BLOCK_RE = re.compile(r"<(p|h1|h2|h3|h4|li)\b[^>]*>(.*?)</\1>", re.S)
# Posts imported from Blogger or pasted from Word (mostly 2011-2015) put paragraphs
# in `<div>`s, and sometimes bare text straight in a `<blockquote>`. A div or
# blockquote with no block element inside it is a paragraph. Without this, 59 of
# 574 posts lost more than 5% of their words (27,838 words in all).
LEAF_RE = re.compile(
    r"<(div|blockquote)\b[^>]*>"
    r"((?:(?!<(?:div|p|li|h[1-6]|blockquote|table|pre|ul|ol|figure)\b).)*?)</\1>",
    re.S)
# Not prose, so not paragraphs: R code in `<pre>`, data in `<table>`. Counted in a note.
PRE_RE = re.compile(r"<pre\b", re.I)
TABLE_RE = re.compile(r"<table\b", re.I)
FIGCAPTION_RE = re.compile(r"<figcaption[^>]*>(.*?)</figcaption>", re.S)
IMG_RE = re.compile(r"<img\b[^>]*>", re.S)
IMG_ALT_RE = re.compile(r'alt="([^"]*)"')
SRC_RE = re.compile(r'\bsrc="([^"]+)"')


def slug_of(url):
    path = urllib.parse.urlparse(url).path.rstrip("/")
    return path.rsplit("/", 1)[-1] or "untitled"


def section_of(url):
    parts = [p for p in urllib.parse.urlparse(url).path.split("/") if p]
    return parts[0] if len(parts) > 1 else ""


def kept_blocks(body):
    """[(offset, html, markdown)] for every non-empty paragraph, heading and list item.

    A `<p>` holding only a linked image has no words; it is a figure (picked
    up by `figures`), not a paragraph."""
    figs = [(f.start(), f.end()) for f in lib.FIG_RE.finditer(body)]
    found = [(m.start(), m.end(), m.group(2)) for m in BLOCK_RE.finditer(body)]
    found += [(m.start(), m.end(), m.group(2)) for m in LEAF_RE.finditer(body)
              if not any(a <= m.start() < z for a, z in figs)]
    out, end = [], -1
    for start, stop, inner in sorted(found):
        if start < end:          # inside a block already kept (a leaf div in an <li>)
            continue
        end = stop
        if IMG_RE.search(inner) and not lib.clean(inner):
            continue
        text = lib.to_markdown(inner)
        if text:
            out.append((start, inner, text))
    return out


def figures(body):
    starts = [pos for pos, _, _ in kept_blocks(body)]
    out, inside = [], []
    for fig in lib.FIG_RE.finditer(body):
        inside.append((fig.start(), fig.end()))
        frag = fig.group(0)
        img = IMG_RE.search(frag)
        src = SRC_RE.search(img.group(0)) if img else None
        if not src:
            continue
        cap = FIGCAPTION_RE.search(frag)
        alt = IMG_ALT_RE.search(img.group(0))
        title = lib.clean(cap.group(1)) if cap else (alt.group(1).strip() if alt else "")
        out.append({"pos": fig.start(), "title": title or "untitled figure", "src": src.group(1)})
    for img in IMG_RE.finditer(body):
        if any(a <= img.start() < b for a, b in inside):
            continue
        src = SRC_RE.search(img.group(0))
        if not src:
            continue
        alt = IMG_ALT_RE.search(img.group(0))
        out.append({"pos": img.start(), "src": src.group(1),
                    "title": (alt.group(1).strip() if alt else "") or "untitled figure"})
    out.sort(key=lambda f: f["pos"])
    return [{"title": f["title"], "src": f["src"],
             "after": sum(1 for pos in starts if pos < f["pos"])} for f in out]


def first(regex, page):
    m = regex.search(page)
    return lib.clean(m.group(1)) if m else ""


def parse(url, page, row=None):
    """jwmason.org post page -> the doc dict `common.render` expects."""
    row = row or {}
    m = BODY_RE.search(page)
    body = m.group(1) if m else ""
    notes = []
    if not body:
        notes.append("WARNING: `div.entry-content` did not match - the theme has "
                     "changed, or this is not a post page.")
    kept = kept_blocks(body)
    blocks = [t for _, _, t in kept]
    author = first(AUTHOR_RE, page)
    tags_span = TAGS_SPAN_RE.search(page)
    tags = [lib.clean(t) for t in TAG_LINK_RE.findall(tags_span.group(1))] if tags_span else []
    n_quote = len(re.findall(r"<blockquote", body))
    if n_quote:
        notes.append("%d blockquote(s); their paragraphs are numbered with the author's own "
                     "and are not marked as quotation." % n_quote)
    if PUBLISHED_RE.search(page) and UPDATED_RE.search(page) and \
            first(UPDATED_RE, page) < first(PUBLISHED_RE, page):
        notes.append("time.updated is earlier than time.published; both kept as the page states them.")
    n_pre, n_table = len(PRE_RE.findall(body)), len(TABLE_RE.findall(body))
    if n_pre or n_table:
        notes.append("Left out as not prose: %d <pre> block(s) (code) and %d table(s)."
                     % (n_pre, n_table))
    plain = " ".join(lib.clean(h) for _, h, _ in kept)
    return {
        "url": url,
        "slug": slug_of(url),
        "title": first(TITLE_RE, page),
        "authors": [author] if author else [],
        "publisher": first(SITE_TITLE_RE, page),
        "series": "",
        "section": section_of(url),
        "doc_type": "BlogPosting",
        "date_published": first(PUBLISHED_RE, page),
        "date_modified": first(UPDATED_RE, page),
        "paragraphs": blocks,
        "figures": figures(body),
        "references": lib.references_from([h for _, h, _ in kept]),
        "word_count": len(plain.split()),
        "owner": row.get("owner", ""),
        "source_tags": tags,
        "notes": notes,
    }


def write_index(path):
    """Every post the REST API lists, for choosing posts. Not metadata."""
    rows, page = [], 1
    while True:
        text, cached = lib.fetch(API_POSTS % page)
        batch = json.loads(text)
        if not isinstance(batch, list) or not batch:
            break
        rows += [{"id": r["id"], "date": r["date"], "url": r["link"],
                  "title": lib.clean(r["title"]["rendered"])} for r in batch]
        if len(batch) < 100:
            break
        page += 1
        if not cached:
            time.sleep(lib.DELAY_SECONDS)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["id", "date", "url", "title"])
        w.writeheader()
        w.writerows(rows)
    print("index: %s (%d posts)" % (path, len(rows)))


def main():
    ap = argparse.ArgumentParser(description="Extract J. W. Mason blog posts.")
    ap.add_argument("--url", action="append", default=[], help="post URL, repeatable")
    ap.add_argument("--index", help="write the list of all posts to this CSV and stop")
    ap.add_argument("--owner", default="")
    ap.add_argument("--no-cache", action="store_true")
    ap.add_argument("--out", default=lib.OUT_DIR)
    ap.add_argument("--check", action="store_true", help="parse and report, write nothing")
    args = ap.parse_args()

    if args.index:
        write_index(args.index)
        return 0
    if not args.url:
        ap.error("--url or --index is required")
    rows = lib.dedupe([{"url": u, "owner": args.owner, "year": "", "title": "",
                        "date_label": ""} for u in args.url])
    hint = "BODY_RE / BLOCK_RE in parsers/jwmason.py"
    if args.check:
        bad = 0
        for row in rows:
            page, cached = lib.fetch(row["url"], use_cache=not args.no_cache)
            doc = parse(row["url"], page, row)
            print("%s%s" % (row["url"], "  (cached)" if cached else ""))
            for key in ("title", "authors", "publisher", "section", "date_published",
                        "date_modified", "source_tags"):
                print("  %-15s: %s" % (key, doc[key]))
            print("  paragraphs     : %d  (%d words), figures %d, references %d"
                  % (len(doc["paragraphs"]), doc["word_count"], len(doc["figures"]),
                     len(doc["references"])))
            for note in doc["notes"]:
                print("  note           : %s" % note)
            bad += bool(lib.warn_empty(doc, hint)) + (not doc["date_published"])
        return 1 if bad else 0
    _, failures = lib.process(rows, parse, out_dir=args.out, use_cache=not args.no_cache,
                              selector_hint=hint)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
