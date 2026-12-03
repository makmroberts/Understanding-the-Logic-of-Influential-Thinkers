"""Extract Federal Reserve Board speeches (federalreserve.gov) into annotation-ready Markdown.

A publisher adapter for official speeches, the proposal's held-out source. The site
serves pages to scripts and publishes a JSON index of every speech
(`/json/ne-speeches.json`: date, title, speaker, location, link), which `--index`
writes to a CSV for choosing speeches. Text and metadata come from each speech page.

What the source looks like, and what is done with it:

  metadata      `div#article > div.heading`: `p.article__time` (the date, "November 25,
                2026", parsed to ISO), `h3.title`, `p.speaker` (a job title then the
                name) and `p.location`. Publisher is the page footer's
                "Board of Governors of the Federal Reserve System". Section is the
                URL's path segment ("speech").
  speaker       carries the speaker's job title on the day of the speech ("Vice Chair
                for Supervision Michelle W. Bowman"). The title is stripped by the
                fixed pattern SPEAKER_TITLE_RE; the raw string is kept in a note. A
                speaker string the pattern does not fit is kept whole and flagged.
  body          the `div.col-xs-12.col-sm-8.col-md-8` after the heading, up to the
                next sidebar or attachments div. `<p>`, `<h2>`-`<h5>` and `<li>` are
                paragraphs. A `<p>` holding only `&nbsp;` is dropped.
  references    a reference list opens with `<strong>References</strong><br>` inside its
                first entry, before or after the `<hr>`; that entry and the paragraphs
                after it, up to the footnotes, become "[refN] text".
  footnotes     after an `<hr>`: `<p><a name="fnN"></a>N. text <a href="#fN">Return
                to text</a></p>`. Each becomes "[fnN] text", without the number and the
                "Return to text" link. The in-text markers (`<a href="#fnN">N</a>`)
                are dropped, so a sentence does not end in a stray number.
  figures       `<img>` in the body, titled by its alt text.

Stdlib only, like the other parsers.

Usage:
    python scripts/parsers/fed.py --index internal/ner_metadata/text/fed/_index.csv
    python scripts/parsers/fed.py --url https://www.federalreserve.gov/newsevents/speech/bowman20261125a.htm
    python scripts/parsers/fed.py --url <url> --check     # parse, print, write nothing
"""

import argparse
import csv
import datetime
import html
import json
import os
import re
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from parsers import common as lib

SITE = "https://www.federalreserve.gov"
INDEX_URL = SITE + "/json/ne-speeches.json"

ARTICLE_RE = re.compile(r'<div id="article">')
HEADING_RE = re.compile(r'<div class="heading col-xs-12 col-sm-8 col-md-8">(.*?)</div>', re.S)
BODY_OPEN = '<div class="col-xs-12 col-sm-8 col-md-8">'
BODY_END_MARKERS = ('<div class="col-xs-12 col-sm-4', '<div class="panel', 'Last Update:')
TIME_RE = re.compile(r"<p class=['\"]article__time['\"]>(.*?)</p>", re.S)
TITLE_RE = re.compile(r"<h3 class=['\"]title['\"]>(.*?)</h3>", re.S)
SPEAKER_RE = re.compile(r'<p class="speaker">(.*?)</p>', re.S)
LOCATION_RE = re.compile(r"<p class=['\"]location['\"]>(.*?)</p>", re.S)
FOOTER_RE = re.compile(r'<p class="text-uppercase footer__text footer__text--left">(.*?)</p>', re.S)
SPEAKER_TITLE_RE = re.compile(
    r"^(?:Vice Chair(?:man)? for Supervision|Vice Chair(?:man)?|Chair(?:man)?|Governor)\s+(.+)$")

# Case-insensitive: pages from 2006 write <P>...</P>.
BLOCK_RE = re.compile(r"<(p|h2|h3|h4|h5|li)\b[^>]*>(.*?)</\1>", re.S | re.I)
# Two footnote forms: <a name="fn1"></a>1. text (2024) and <a name="fn1">1.&nbsp;</a> text
# (2007). The anchor goes; a leading "N." left in the text is removed after.
# Attribute order varies: <a name="fn1"> and <a id="fn1" name="fn1"> (2011-2013).
FN_NAME_RE = re.compile(r'<a\b[^>]*\bname="fn(\d+)"[^>]*>.*?</a>', re.S | re.I)
# Pages from about 2006-2007 wrap outside links as href="javascript:exitalert('URL')".
EXITALERT_RE = re.compile(r"""href="javascript:exitalert\('([^']+)'\)\"""", re.I)
FN_NUMBER_RE = re.compile(r"^\d+\.?\s*")
FN_LABEL = "Footnotes"
FN_RETURN_RE = re.compile(r'<a href="#f\d+">Return to text</a>', re.S | re.I)
FN_MARK_RE = re.compile(r'<a\b[^>]*href="#fn\d+"[^>]*>.*?</a>', re.S | re.I)
# A reference list opens with a bold "References" label in its first entry's <p>, before
# or after the <hr>. That entry and the paragraphs after it, up to the footnotes, are
# reference entries, written "[refN] text" (the guideline leaves reference lists out).
REF_START_RE = re.compile(
    r"^\s*(?:<br\b[^>]*>\s*)*<strong>\s*References\s*</strong>\s*(?:<br\b[^>]*>)?", re.I)
IMG_RE = re.compile(r"<img\b[^>]*>", re.S)
IMG_ALT_RE = re.compile(r'alt="([^"]*)"')
SRC_RE = re.compile(r'\bsrc="([^"]+)"')


def first(regex, text):
    m = regex.search(text)
    return lib.clean(m.group(1)) if m else ""


def body_html(page):
    a = ARTICLE_RE.search(page)
    if not a:
        return ""
    h = HEADING_RE.search(page, a.end())
    start = page.find(BODY_OPEN, h.end() if h else a.end())
    if start < 0:
        return ""
    start += len(BODY_OPEN)
    ends = [p for p in (page.find(mk, start) for mk in BODY_END_MARKERS) if p > 0]
    return page[start:min(ends)] if ends else page[start:]


def iso_date(text):
    try:
        return datetime.datetime.strptime(text.strip(), "%B %d, %Y").date().isoformat()
    except ValueError:
        return ""


def parse(url, page, row=None):
    row = row or {}
    notes = []
    body = body_html(page)
    if not body:
        notes.append("WARNING: the speech body container did not match.")
    n_exit = len(EXITALERT_RE.findall(body))
    if n_exit:
        body = EXITALERT_RE.sub(lambda m: 'href="%s"' % m.group(1), body)
        notes.append("%d outside link(s) were wrapped in javascript:exitalert(); the URL inside "
                     "is kept as the link." % n_exit)
    hr = body.find("<hr")
    main, tail = (body[:hr], body[hr:]) if hr >= 0 else (body, "")

    paragraphs, kept_html, refs, ref_html, fns, fn_html = [], [], [], [], [], []
    in_refs = False
    for m in BLOCK_RE.finditer(main):
        inner = FN_MARK_RE.sub("", m.group(2))
        if REF_START_RE.match(inner):
            in_refs, inner = True, REF_START_RE.sub("", inner)
        text = lib.to_markdown(inner)
        if text.strip("\xa0 "):
            (refs if in_refs else paragraphs).append(text)
            (ref_html if in_refs else kept_html).append(inner)
    for m in BLOCK_RE.finditer(tail):
        inner = m.group(2)
        fn = FN_NAME_RE.search(inner)
        inner = FN_RETURN_RE.sub("", FN_NAME_RE.sub("", inner))
        if not fn and REF_START_RE.match(inner):
            in_refs, inner = True, REF_START_RE.sub("", inner)
        text = lib.to_markdown(inner)
        if not text.strip("\xa0 ") or text == FN_LABEL:
            continue
        if fn:
            in_refs = False
            fns.append("[fn%s] %s" % (fn.group(1), FN_NUMBER_RE.sub("", text).strip()))
            fn_html.append(inner)
        elif in_refs:
            refs.append(text)
            ref_html.append(inner)
        else:
            paragraphs.append(text)
            kept_html.append(inner)
    n_body = len(paragraphs)
    if refs:
        notes.append("Reference list: paragraphs %d-%d, prefixed [refN]."
                     % (n_body + 1, n_body + len(refs)))
    if fns:
        notes.append("Footnotes are paragraphs %d-%d, prefixed [fnN]; in-text footnote markers "
                     "were dropped." % (n_body + len(refs) + 1, n_body + len(refs) + len(fns)))
    paragraphs += ["[ref%d] %s" % (k, t) for k, t in enumerate(refs, 1)] + fns
    kept_html += ref_html + fn_html

    speaker = first(SPEAKER_RE, page)
    m = SPEAKER_TITLE_RE.match(speaker)
    authors = [m.group(1)] if m else ([speaker] if speaker else [])
    if speaker:
        notes.append("Speaker as printed: %r%s." % (
            speaker, "" if m else " (no known job title to strip; kept whole)"))
    location = first(LOCATION_RE, page)
    if location:
        notes.append("Location as printed: %r." % location)
    date_text = first(TIME_RE, page)
    date = iso_date(date_text)
    if date_text and not date:
        notes.append("Date %r did not parse as 'Month D, YYYY'." % date_text)

    figures = []
    starts = [mm.start() for mm in BLOCK_RE.finditer(main)]
    for img in IMG_RE.finditer(main):
        src = SRC_RE.search(img.group(0))
        if src:
            alt = IMG_ALT_RE.search(img.group(0))
            figures.append({"title": (alt.group(1).strip() if alt else "") or "untitled figure",
                            "src": urllib.parse.urljoin(SITE, src.group(1)),
                            "after": sum(1 for s in starts if s < img.start())})

    plain = " ".join(lib.clean(h) for h in kept_html)
    path = [p for p in urllib.parse.urlparse(url).path.split("/") if p]
    return {
        "url": url,
        "slug": os.path.splitext(path[-1])[0] if path else "untitled",
        "title": first(TITLE_RE, page),
        "authors": authors,
        "publisher": first(FOOTER_RE, page),
        "series": "",
        "section": path[1] if len(path) > 2 else "",
        "doc_type": "Speech",
        "date_published": date,
        "date_modified": "",
        "paragraphs": paragraphs,
        "figures": figures,
        "references": lib.references_from(kept_html),
        "word_count": len(plain.split()),
        "owner": row.get("owner", ""),
        "notes": notes,
    }


def write_index(path):
    text, _ = lib.fetch(INDEX_URL)
    rows = [{"date": r["d"], "title": html.unescape(r["t"]), "speaker": r.get("s", ""),
             "location": html.unescape(r.get("lo", "")), "url": SITE + r["l"]}
            for r in json.loads(text.lstrip("﻿")) if "l" in r]
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["date", "title", "speaker", "location", "url"])
        w.writeheader()
        w.writerows(rows)
    print("index: %s (%d speeches)" % (path, len(rows)))


def main():
    ap = argparse.ArgumentParser(description="Extract Federal Reserve Board speeches.")
    ap.add_argument("--url", action="append", default=[])
    ap.add_argument("--index", help="write the list of all speeches to this CSV and stop")
    ap.add_argument("--no-cache", action="store_true")
    ap.add_argument("--out", default=lib.OUT_DIR)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    if args.index:
        write_index(args.index)
        return 0
    if not args.url:
        ap.error("--url or --index is required")
    rows = lib.dedupe([{"url": u, "owner": "", "year": "", "title": "", "date_label": ""} for u in args.url])
    hint = "BODY_OPEN / BLOCK_RE in parsers/fed.py"
    if args.check:
        bad = 0
        for row in rows:
            page, cached = lib.fetch(row["url"], use_cache=not args.no_cache)
            doc = parse(row["url"], page, row)
            print("%s%s" % (row["url"], "  (cached)" if cached else ""))
            for key in ("title", "authors", "publisher", "section", "date_published"):
                print("  %-15s: %s" % (key, doc[key]))
            print("  paragraphs     : %d  (%d words), figures %d, references %d"
                  % (len(doc["paragraphs"]), doc["word_count"], len(doc["figures"]), len(doc["references"])))
            for note in doc["notes"]:
                print("  note           : %s" % note)
            bad += bool(lib.warn_empty(doc, hint)) + (not doc["date_published"])
        return 1 if bad else 0
    _, failures = lib.process(rows, parse, out_dir=args.out, use_cache=not args.no_cache, selector_hint=hint)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
