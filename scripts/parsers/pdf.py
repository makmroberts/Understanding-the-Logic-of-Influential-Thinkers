"""Text of a PDF as paragraphs, for parsers/local.py. No download, no layout model, no OCR.

A plain reader for PDFs that carry their text (a research note exported from Word, a speech,
a working paper). `local.py` calls `read()` for each `.pdf` in an ingest folder and treats the
result like a text file, so the manifest, the refusals and the output format are the same.

What it does, all by fixed rules:
  text         pypdf's text of each page, in page order.
  furniture    a line that recurs at the top or bottom of at least half the pages (three or
               more) is dropped, with digits ignored, so "Page 3 of 12" and a running title
               go. A top or bottom line that is only a page number is dropped.
  paragraphs   a PDF stores lines, not paragraphs. A paragraph ends at a blank line, before a
               bullet or numbered item, and after a line that ends a sentence and stops well
               short of the page's usual line length. A word hyphenated across a line break
               is joined. A paragraph runs on across a page break only when the page stops
               mid-sentence and the next starts in lower case.
  metadata     the document properties Title and Author, when present, are offered to
               local.py as its last source, after the manifest. Several authors are split
               at `;`, `&` and "and", not at a comma ("Smith, John" is one name). A title that is a file name
               ("Microsoft Word - note.docx", "x.pdf") is not used. The creation date is not
               a publication date and is not used.

It refuses (ValueError, as local.py expects): an encrypted PDF, and one with no text layer
(a scan).

Known limits: two-column pages come out in whatever order the PDF stores them, usually
column by column but not always; tables come through as short lines; footnotes are ordinary
paragraphs where the PDF puts them, and one at the foot of a page can land inside a paragraph
that runs on overleaf; headings and title-page lines are short paragraphs, or join the line
below them; the text of a chart comes through as a paragraph of numbers. A document
where this matters should be converted to Markdown by hand and ingested as text.

Needs `pypdf` (in the project's dependencies), as parsers/pozsar.py does; the other parsers
are standard library only.
"""
import re
import statistics

SENTENCE_END = (".", "!", "?", ":", '."', ".'", ".”", ".’", ".)")
ITEM_RE = re.compile(r"^(?:[-*•▪◦‣–]|\(?\d{1,3}[.)])\s+\S")
PAGE_NO_RE = re.compile(r"^[-–—\s]*(?:page\s+)?\d{1,4}(?:\s*(?:of|/)\s*\d{1,4})?[-–—\s]*$", re.I)
FILE_TITLE_RE = re.compile(r"^(?:microsoft word\s*-|untitled)|\.(?:docx?|pdf|pptx?|rtf|txt|indd)$", re.I)
SHORT = 0.75          # a line under this share of the usual length stops short
EDGE = 2              # how many lines at the top and bottom of a page can be furniture


def _shape(line):
    """A line with its digits blanked, so numbered headers and footers compare equal."""
    return re.sub(r"\d+", "#", " ".join(line.split()).lower())


def _furniture(pages):
    """Shapes of lines that recur at page edges on at least half the pages (three or more)."""
    seen = {}
    for lines in pages:
        for shape in {_shape(ln) for ln in lines[:EDGE] + lines[-EDGE:]}:
            seen[shape] = seen.get(shape, 0) + 1
    need = max(3, (len(pages) + 1) // 2)
    return {shape for shape, n in seen.items() if n >= need}


def paragraphs(pages):
    """pages: a list of pages, each a list of text lines ('' for a blank line) -> paragraphs."""
    drop = _furniture(pages)
    kept = []
    for lines in pages:
        lines = [ln.strip() for ln in lines]
        body = []
        for i, ln in enumerate(lines):
            edge = i < EDGE or i >= len(lines) - EDGE
            if ln and edge and (_shape(ln) in drop or PAGE_NO_RE.match(ln)):
                continue
            body.append(ln)
        while body and not body[0]:                    # blank lines at a page's edges are layout
            body.pop(0)
        while body and not body[-1]:
            body.pop()
        kept.append(body)

    lengths = [len(ln) for body in kept for ln in body if ln]
    if not lengths:
        return []
    usual = statistics.quantiles(lengths, n=10)[-1] if len(lengths) >= 10 else max(lengths)

    out, current = [], []

    def close():
        if current:
            out.append(" ".join(current))
            current.clear()

    for body in kept:
        # A paragraph runs on over a page break only when the page stops mid-sentence and the
        # next one starts in lower case; otherwise the break ends it.
        if current and body and not (not current[-1].endswith(SENTENCE_END) and body[0][:1].islower()):
            close()
        for ln in body:
            if not ln:
                close()
                continue
            if ITEM_RE.match(ln):
                close()
            if current and current[-1].endswith("-") and ln[:1].islower():
                current[-1] = current[-1][:-1] + ln          # a word split across the line break
            else:
                current.append(ln)
            if ln.endswith(SENTENCE_END) and len(ln) < SHORT * usual:
                close()
    close()
    return [re.sub(r"\s+", " ", p).strip() for p in out if p.strip()]


def read(path):
    """-> (text with paragraphs separated by blank lines, {"title": ..., "authors": [...]}, notes).
    Raises ValueError to refuse the file."""
    try:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError
    except ImportError:
        raise ValueError("reading a PDF needs the pypdf package (uv sync, or pip install pypdf)")
    try:
        reader = PdfReader(path)
        if reader.is_encrypted:
            raise ValueError("the PDF is encrypted")
        pages = [(page.extract_text() or "").split("\n") for page in reader.pages]
        info = reader.metadata or {}
    except PdfReadError as e:
        raise ValueError("not a readable PDF (%s)" % e)
    paras = paragraphs(pages)
    if not paras:
        raise ValueError("the PDF has no text layer (a scan?); it needs OCR first")

    notes = ["text taken from a PDF of %d pages by parsers/pdf.py: paragraphs are rebuilt from "
             "lines by rule, so check a few against the file" % len(pages)]
    meta = {"title": "", "authors": []}
    title = " ".join(str(info.get("/Title") or "").split())
    if title and not FILE_TITLE_RE.search(title):
        meta["title"] = title
    author = " ".join(str(info.get("/Author") or "").split())
    if author:
        meta["authors"] = [a.strip() for a in re.split(r";|\band\b|&", author) if a.strip()]
    return "\n\n".join(paras), meta, notes
