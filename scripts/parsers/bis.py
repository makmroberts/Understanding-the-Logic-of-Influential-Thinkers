"""Extract BIS central bankers' speeches into annotation-ready Markdown.

The BIS collects speeches by central bankers worldwide and publishes them as one zip
per year (bis.org/speeches/central-bank/download), each holding a CSV with the
columns url, title, description, date, text and author. This parser reads that CSV;
it does not fetch speech pages. `--download YEAR` saves a year's zip under
internal/ner_metadata/raw/bis/ (robots.txt does not restrict the download pages).

The text column is the speech PDF converted to light Markdown, so it carries both a
header the BIS adds and each central bank's own title page. What is done with it:

  BIS header    "## Author: Title", the description line and a "* * *" separator.
                Everything up to a "* * *" in the first four blocks is dropped.
  title page    the bank's own front matter ("For release on delivery 9:15 a.m.",
                "Remarks by", the speaker's name and post, the venue). Leading blocks
                are dropped until the first one that reads as prose: at least
                PROSE_MIN_WORDS words, ending in sentence punctuation. These are
                bylines and datelines, which the guideline does not label. The count
                is noted, so a speech that loses too much shows up.
  paragraphs    blocks separated by blank lines. "## Heading" lines are paragraphs
                without the hashes. In a list block, each "- ", "* " or "N. " line is
                its own paragraph, marker dropped. Other single line breaks are spaces.
                "**" markers and HTML entities (&amp;) are undone.
  footnotes     consecutive trailing blocks that start with a number and a space
                ("1 The views expressed...") become "[fnN] text".
  left out      tables (lines starting with "|"), "* * *" separators, and blocks with
                no letters ("-----****-----"). Counted in a note.

Metadata comes only from the CSV row and the URL. Publisher is the site's owner, the
Bank for International Settlements, which publishes the collection; the speaker's own
central bank is in the description and is not a field here. `date` is the CSV's date,
which matches the delivery date in the description; the speech page's
citation_publication_date can be a day later and is not read. `page_sha256` hashes
the CSV row, `retrieved_at` is the zip file's modification time.

Stdlib only, like the other parsers.

Usage:
    python scripts/parsers/bis.py --download 2025
    python scripts/parsers/bis.py --zip internal/ner_metadata/raw/bis/speeches-2025.zip --url https://www.bis.org/review/r250109c.htm --check
    python scripts/parsers/bis.py --zip <zip> --out internal/ner_metadata/text/bis [--limit N]
"""

import argparse
import csv
import datetime
import hashlib
import html
import io
import os
import re
import sys
import urllib.parse
import urllib.request
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from parsers import common as lib

PUBLISHER = "Bank for International Settlements"
DOWNLOAD_URL = "https://www.bis.org/pages/download-central-bankers-speeches/speeches-%s.zip"
RAW_DIR = os.path.join(lib.ROOT, "internal", "ner_metadata", "raw", "bis")
PROSE_MIN_WORDS = 12
# Sentence punctuation, optionally followed by a footnote number ("...the Revue.1").
SENTENCE_END_RE = re.compile(r"[.?!:;\"”’)\]]\s?\d{0,3}$")
SEPARATOR_RE = re.compile(r"^\*\s*\*\s*\*$")
HEADING_RE = re.compile(r"^#{1,6}\s+")
LIST_LINE_RE = re.compile(r"^(?:[-*+]\s+|\d{1,3}\.\s+|[a-z]\.\s+|[ivx]+\.\s+)")
FOOTNOTE_RE = re.compile(r"^(\d{1,3})\s+(\S.*)$", re.S)
FOOTNOTE_START_RE = re.compile(r"^\d{1,3}\s+[A-Z“\"'‘(]")
BARE_URL_BLOCK_RE = re.compile(r"^https?://\S+$")
SHORT_WORDS = 6          # a block under this many words: a heading, or a chart label
SHORT_SHARE_FLAG = 0.25  # flag a speech when this share of its paragraphs is short
TABLE_RE = re.compile(r"^\|", re.M)
LETTER_RE = re.compile(r"[^\W\d_]")


INNER_SENTENCE_RE = re.compile(r"[a-z)][.?!]\s+[A-Z“\"']")


def is_prose(block):
    """A block that reads as running text. PDF debris often trails the last sentence
    ("(3). i", "[ ] 1 2"), so the end alone is not enough: a long block with a
    sentence boundary inside, or any block of 40+ words, also counts."""
    if TABLE_RE.search(block):
        return False
    text = HEADING_RE.sub("", block).strip()
    n = len(text.split())
    return ((n >= PROSE_MIN_WORDS and bool(SENTENCE_END_RE.search(text)))
            or (n >= 20 and bool(INNER_SENTENCE_RE.search(text)))
            or n >= 40)


# The same link and bare-URL rules extractors/metadata.py applies to the text format,
# so the declared reference count matches what it finds.
MD_LINK_RE = re.compile(r"\[((?:[^\[\]]|\[[^\]]*\])*)\]\(((?:[^()\s]|\([^()\s]*\))+)\)")


def markdown_references(paragraphs):
    """Ordered distinct URLs in Markdown text: [label](url) links, then bare URLs.
    common.references_from reads HTML and would strip "<https://...>" as a tag, so it
    is not used here."""
    refs, seen = [], set()
    for p in paragraphs:
        for m in MD_LINK_RE.finditer(p):
            if m.group(2).startswith(("http://", "https://")) and m.group(2) not in seen:
                seen.add(m.group(2)); refs.append({"label": m.group(1), "href": m.group(2)})
        for m in lib.BARE_URL_RE.finditer(MD_LINK_RE.sub(lambda x: " " * len(x.group(1)), p)):
            href = m.group(1).rstrip(".,;:)")
            if href not in seen:
                seen.add(href); refs.append({"label": "", "href": href})
    return refs


ENDNOTE_NUMBER_RE = re.compile(r"^(\d{1,3})\.$")
ENDNOTE_MAX_GAP = 5   # blocks between consecutive numbers inside one endnote list
ENDNOTE_MIN_RUN = 3   # fewer number-only blocks than this are not a list


def take_endnotes(blocks):
    """(blocks without the endnote list, ["N text", ...]). A second footnote form (57
    of the 743 speeches of 2025, mostly ECB): the note list puts each number alone in a
    block ("13.") with the note's text in the next block or blocks. A run of at least
    ENDNOTE_MIN_RUN number-only blocks, each within ENDNOTE_MAX_GAP blocks of the next,
    is such a list; each number takes the blocks up to the next number, the last one
    takes one block. A number with no text ("26." then "27.") gives no note."""
    idx = [i for i, b in enumerate(blocks) if ENDNOTE_NUMBER_RE.match(b)]
    runs, cur = [], idx[:1]
    for a, b in zip(idx, idx[1:]):
        if b - a <= ENDNOTE_MAX_GAP:
            cur.append(b)
        else:
            runs.append(cur); cur = [b]
    if cur:
        runs.append(cur)
    taken, notes = set(), []
    for run in runs:
        if len(run) < ENDNOTE_MIN_RUN:
            continue
        for k, i in enumerate(run):
            end = run[k + 1] if k + 1 < len(run) else min(i + 2, len(blocks))
            text = " ".join(blocks[j] for j in range(i + 1, end))
            taken.update(range(i, end))
            if LETTER_RE.search(text):
                notes.append("%s %s" % (ENDNOTE_NUMBER_RE.match(blocks[i]).group(1), text))
    return [b for j, b in enumerate(blocks) if j not in taken], notes


# The note's text starts like FOOTNOTE_START_RE's, or with a URL; "- 80 per cent
# increase in..." is a bullet that starts with a number, not a note.
BULLET_FN_RE = re.compile(r"^[-*+]\s+(\d{1,3})\s+([A-Z“\"'‘(]|https?://|www\.)(.*)$")
# Later items in a block that opened with a note may start in lower case ("- 2  64% of").
BULLET_ITEM_RE = re.compile(r"^[-*+]\s+(\d{1,3})\s+()(\S.*)$")
BULLET_RE = re.compile(r"^[-*+]\s+")
YEAR_RE = re.compile(r"\b(?:19|20)\d\d\b")
# A table-of-contents item: a heading, so no digit (a year aside), comma, bracket, slash
# or URL, no closing full stop, not "See ...", and short. A citation nearly always has
# one of these.
TOC_ITEM_RE = re.compile(r"^(?!See\b)[^\d,()/\[\]]*[^.,\d()/\[\]\s]$")
TOC_ITEM_MAX_WORDS = 12


def take_bullet_footnotes(blocks):
    """(blocks without bullet footnotes, ["N text", ...]). A third footnote form (167
    of the 743 speeches of 2025): page-foot notes as a bullet list whose items start
    with the note number ("- 1  Tony Judt applied..."). A numbered table of contents
    looks the same ("- 1 Introduction"), so a block counts only when every bullet in it
    is numbered and not every item reads as a heading (TOC_ITEM_RE). Lines without a
    bullet continue the item before them."""
    kept, notes = [], []
    for b in blocks:
        lines = [l.strip() for l in b.split("\n") if l.strip()]
        if not lines or not BULLET_FN_RE.match(lines[0]):
            kept.append(b)
            continue
        if any(BULLET_RE.match(l) and not BULLET_ITEM_RE.match(l) for l in lines):
            kept.append(b)
            continue
        items = []
        for l in lines:
            m = BULLET_ITEM_RE.match(l)
            if m:
                items.append([m.group(1), m.group(3)])
            else:
                items[-1][1] += " " + l
        if all(TOC_ITEM_RE.match(YEAR_RE.sub("", t).strip() or "x")
               and len(t.split()) < TOC_ITEM_MAX_WORDS for _, t in items):
            kept.append(b)
            continue
        notes += ["%s %s" % (n, t) for n, t in items if LETTER_RE.search(t)]
    return kept, notes


def clean_line(text):
    text = html.unescape(text.replace("**", ""))
    return re.sub(r"\s+", " ", text).strip()


def parse_row(row, zip_path):
    notes = []
    blocks = [b.strip() for b in re.split(r"\n\s*\n", row["text"]) if b.strip()]
    sep = next((i for i, b in enumerate(blocks[:4]) if SEPARATOR_RE.match(b)), None)
    if sep is not None:
        blocks = blocks[sep + 1:]
    else:
        notes.append("No BIS header separator in the first four blocks.")
    front = 0
    while front < len(blocks) and not is_prose(blocks[front]):
        front += 1
    if front:
        notes.append("Dropped %d leading title-page block(s) before the first prose block: %s"
                     % (front, " | ".join(clean_line(b)[:40] for b in blocks[:front][:6])))
    blocks = blocks[front:]

    # Footnotes sit at the foot of each PDF page, so they are scattered through the
    # text: any block "N Capitalised..." is one, wherever it is. A block that is only a
    # URL is a wrapped line and joins the block before it.
    merged = []
    for b in blocks:
        if BARE_URL_BLOCK_RE.match(b) and merged:
            merged[-1] = merged[-1] + " " + b
        else:
            merged.append(b)
    merged, bullet_notes = take_bullet_footnotes(merged)
    if bullet_notes:
        notes.append("%d footnote(s) written as numbered bullets (\"- 1  The views...\"); read as "
                     "footnotes." % len(bullet_notes))
    merged, endnotes = take_endnotes(merged)
    if endnotes:
        notes.append("%d endnote(s) written as a number-only block (\"13.\") followed by the "
                     "note's text; read as footnotes." % len(endnotes))
    endnotes = bullet_notes + endnotes
    body = [b for b in merged if not FOOTNOTE_START_RE.match(b)]
    fns = [b for b in merged if FOOTNOTE_START_RE.match(b)]
    if endnotes:
        fns = sorted(fns + endnotes, key=lambda b: int(FOOTNOTE_RE.match(b).group(1)))
    n_fn = len(fns)

    paragraphs, dropped = [], {"table": 0, "separator": 0, "no letters": 0}
    for b in body:
        if SEPARATOR_RE.match(b):
            dropped["separator"] += 1
            continue
        if TABLE_RE.search(b):
            dropped["table"] += 1
            continue
        if not LETTER_RE.search(b):
            dropped["no letters"] += 1
            continue
        lines = [l for l in b.split("\n") if l.strip()]
        if any(LIST_LINE_RE.match(l.strip()) for l in lines):
            items, cur = [], []
            for l in lines:
                if LIST_LINE_RE.match(l.strip()) and cur:
                    items.append(" ".join(cur)); cur = []
                cur.append(LIST_LINE_RE.sub("", l.strip(), count=1) if not cur else l.strip())
            items.append(" ".join(cur))
            paragraphs += [clean_line(x) for x in items if clean_line(x)]
        else:
            paragraphs.append(clean_line(HEADING_RE.sub("", b)))
    n_body = len(paragraphs)
    for b in fns:
        m = FOOTNOTE_RE.match(b)
        paragraphs.append("[fn%s] %s" % (m.group(1), clean_line(m.group(2))))
    if n_fn:
        notes.append("Footnotes are paragraphs %d-%d, prefixed [fnN], moved to the end from the "
                     "page feet where the PDF conversion left them." % (n_body + 1, len(paragraphs)))
    short = sum(1 for p in paragraphs[:n_body] if len(p.split()) < SHORT_WORDS)
    if n_body and short / n_body > SHORT_SHARE_FLAG:
        notes.append("FLAG: %d of %d body paragraphs are under %d words; the PDF may include chart "
                     "or slide pages, whose labels are kept as paragraphs." % (short, n_body, SHORT_WORDS))
    left = ", ".join("%d %s" % (v, k) for k, v in dropped.items() if v)
    if left:
        notes.append("Left out as not prose: %s block(s)." % left)

    url = row["url"]
    path = [p for p in urllib.parse.urlparse(url).path.split("/") if p]
    date = (row.get("date") or "")[:10]
    raw = "\x1f".join(row.get(k, "") for k in ("url", "title", "description", "date", "text", "author"))
    return {
        "url": url,
        "slug": os.path.splitext(path[-1])[0] if path else "untitled",
        "title": clean_line(row.get("title", "")),
        "authors": [clean_line(row["author"])] if row.get("author") else [],
        "publisher": PUBLISHER,
        "series": "",
        "subtitle": clean_line(row.get("description", "")),
        "section": path[0] if len(path) > 1 else "",
        "doc_type": "Speech",
        "date_published": date,
        "date_modified": "",
        "paragraphs": paragraphs,
        "figures": [],
        "references": markdown_references(paragraphs),
        "word_count": sum(len(p.split()) for p in paragraphs[:n_body]) + sum(
            len(p.split()) - 1 for p in paragraphs[n_body:]),
        "page_sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
        "retrieved_at": datetime.datetime.fromtimestamp(
            os.path.getmtime(zip_path), datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "owner": "",
        "notes": notes,
    }


def read_zip(path):
    csv.field_size_limit(10 ** 8)
    with zipfile.ZipFile(path) as z:
        name = next(n for n in z.namelist() if n.endswith(".csv"))
        return list(csv.DictReader(io.StringIO(z.read(name).decode("utf-8-sig"))))


def download(year):
    os.makedirs(RAW_DIR, exist_ok=True)
    path = os.path.join(RAW_DIR, "speeches-%s.zip" % year)
    req = urllib.request.Request(DOWNLOAD_URL % year, headers={"User-Agent": lib.UA})
    with urllib.request.urlopen(req, timeout=120) as r, open(path, "wb") as fh:
        fh.write(r.read())
    print("saved", path, os.path.getsize(path), "bytes")


def main():
    ap = argparse.ArgumentParser(description="Extract BIS central bankers' speeches from the yearly CSV.")
    ap.add_argument("--download", metavar="YEAR", help="save that year's zip and stop")
    ap.add_argument("--zip", action="append", default=[])
    ap.add_argument("--url", action="append", default=[], help="only these speech URLs")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--out", default=lib.OUT_DIR)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    if args.download:
        download(args.download)
        return 0
    if not args.zip:
        ap.error("--zip or --download is required")
    bad, rows_out = 0, []
    for zp in args.zip:
        rows = read_zip(zp)
        if args.url:
            rows = [r for r in rows if r["url"] in set(args.url)]
        for row in rows[:args.limit] if args.limit else rows:
            doc = parse_row(row, zp)
            empty = lib.warn_empty(doc, "the block rules in parsers/bis.py")
            date = doc["date_published"]
            if args.check:
                print("%s\n  %s | %s | %s | %d paras, %d words" % (
                    doc["url"], doc["title"][:60], ", ".join(doc["authors"]), date,
                    len(doc["paragraphs"]), doc["word_count"]))
                for note in doc["notes"]:
                    print("  note: %s" % note[:220])
            if empty or not date:
                bad += 1
                continue
            if args.check:
                continue
            os.makedirs(args.out, exist_ok=True)
            name = "%s_%s.md" % (date, doc["slug"])
            with open(os.path.join(args.out, name), "w", encoding="utf-8") as fh:
                fh.write(lib.render(doc))
            rows_out.append({"url": doc["url"], "file": name, "title": doc["title"], "date": date,
                             "author": ", ".join(doc["authors"]), "paragraphs": len(doc["paragraphs"]),
                             "words": doc["word_count"]})
    if rows_out:
        with open(os.path.join(args.out, "_manifest.csv"), "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows_out[0]))
            w.writeheader()
            w.writerows(rows_out)
        print("wrote %d speeches to %s" % (len(rows_out), args.out))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
