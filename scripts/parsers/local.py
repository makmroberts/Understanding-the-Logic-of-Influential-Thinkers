"""Text, Markdown and PDF files from a folder -> the shared text format. No download.

For documents that are not on a site with its own parser: a research note saved as text, a
page clipped to Markdown, a draft. The file supplies the paragraphs. Each metadata field comes
from the first of these that states it, and is left blank (and flagged downstream) when none
does. Nothing is guessed and no model is asked:

    1. the hand-kept `manifest.csv` in the same folder
    2. the file's own front matter (a `---` block of `key: value` lines, as Obsidian and web
       clippers write): title; author / authors; published / date_published / date; source /
       url; publisher / site
    3. the lines right under the title: `By Name and Name` and a line that is only a date
       (2025-01-02 or January 2, 2025). Authors and date only.

    4. for a `.pdf`, the document properties Title and Author (parsers/pdf.py). They are
       often the typist's name or a file name, so they come last; correct them in the manifest.

The file's extraction note names the source of every field.

A `.pdf` is read by parsers/pdf.py, which rebuilds paragraphs from the PDF's lines by rule
(see its docstring for the rules and limits) and refuses a scan or an encrypted file. From
there it is treated like a text file.

    internal/inbox/<batch>/
        manifest.csv          file,doc_id,title,authors,date_published,publisher,series,url,license
        note-one.md
        note-two.txt

Rules, as for every parser here:
  manifest     read, never written (`--init-manifest` writes one only when there is none). A
               blank cell stays blank, so the metadata extractor flags it. `authors` holds
               names separated by `;`. `date_published` is YYYY-MM-DD.
  title        the first source above, else a `# Heading` that is the file's first line.
  url          the manifest's or the front matter's, else `local://<batch>/<doc_id>`: a key,
               not a web address.
  doc_id       the manifest's, else the file name in lower case with `-` for other characters.
  paragraphs   blocks separated by a blank line, lines of a block joined by a space. A list
               item and a heading are each a paragraph; a heading loses its `#` marks and a
               `*` or `+` list marker becomes `-` (a leading `*` means a footnote in the
               shared format). Links stay as written. An image on its own is a figure.
  front matter read for the fields above only. `created` is not a publication date (a clipper
               writes the day of the clip there). A date that does not start YYYY-MM-DD is
               noted and not used.
  header lines read only between the title and the first ordinary paragraph, and removed from
               the paragraphs. A by-line is a whole short line of capitalised names (at most
               12 words, no full stop), so a paragraph opening "By the end of 2025, ..." is
               not one.

A file is refused, and the rest go on, when it has no paragraphs, is not UTF-8, has a
malformed date in the manifest, or would take the doc_id or url of another document.

Known limits: a paragraph the author starts with `*` reads as a footnote downstream;
`doc_type` falls back to the shared default unless the manifest gives one; tables and code
blocks come through as ordinary paragraphs.

Usage:
    python scripts/parsers/local.py --input internal/inbox/batch1 --init-manifest
    python scripts/parsers/local.py --input internal/inbox/batch1 --check
    python scripts/parsers/local.py --input internal/inbox/batch1
"""
import argparse
import csv
import glob
import hashlib
import os
import re
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as lib  # noqa: E402

EXTENSIONS = (".md", ".txt", ".pdf")
MANIFEST = "manifest.csv"
COLUMNS = ["file", "doc_id", "title", "authors", "date_published", "publisher", "series", "url",
           "license", "doc_type"]
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DOC_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
FRONT_RE = re.compile(r"\A---\n(.*?)\n---[ \t]*(?:\n|\Z)", re.S)
LIST_ITEM_RE = re.compile(r'"[^"]*"|\'[^\']*\'|[^,]+')
FRONT_KEYS = {"title": ("title",), "authors": ("authors", "author"),
              "date_published": ("date_published", "published", "date"),
              "url": ("url", "source"), "publisher": ("publisher", "site")}
PARTICLES = {"de", "del", "della", "der", "van", "von", "la", "le", "bin", "al", "da", "dos", "di"}
BY_RE = re.compile(r"^by\s+(.+?)\.?$", re.I)
INITIAL_RE = re.compile(r"\b(?:[A-Z]|Jr|Sr|Dr)\.")     # the full stops a name may contain
MONTHS = ("January February March April May June July August September October "
          "November December").split()
LONG_DATE_RE = re.compile(r"^(%s)\s+(\d{1,2}),\s+(\d{4})$" % "|".join(MONTHS))
HEADING_RE = re.compile(r"^#{1,6}\s+(.*?)\s*#*$")
LIST_RE = re.compile(r"^(?:[-*+]|\d+[.)])\s+")
STAR_ITEM_RE = re.compile(r"^[*+]\s+")
IMAGE_RE = re.compile(r"^!\[([^\]]*)\]\(([^)\s]+)[^)]*\)$")
MD_LINK_RE = re.compile(r"\[([^\]]*)\]\((https?://[^)\s]+)\)")


def slugify(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def blocks(text):
    """Paragraphs in reading order: blank-line blocks, with list items and headings split out."""
    out = []
    for block in re.split(r"\n\s*\n", text):
        current = []
        for line in (ln.strip() for ln in block.split("\n")):
            if not line:
                continue
            head = HEADING_RE.match(line)
            if head or LIST_RE.match(line):
                if current:
                    out.append(" ".join(current))
                    current = []
                if head:
                    out.append(("heading", head.group(1)))
                else:
                    current = [STAR_ITEM_RE.sub("- ", line)]
            else:
                current.append(line)
        if current:
            out.append(" ".join(current))
    return out


def _scalar(value):
    value = value.strip()
    if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1]
    wiki = re.fullmatch(r"\[\[([^\]|]+)(?:\|[^\]]*)?\]\]", value.strip())     # Obsidian [[Name]]
    return (wiki.group(1) if wiki else value).strip()


def front_matter(block):
    """`key: value` lines of a front matter block -> {key: [values]}. Reads scalars, `[a, b]`
    and `- item` lists; anything nested is ignored. Not a YAML parser, on purpose: the parsers
    stay on the standard library and only five keys are wanted."""
    found, key = {}, None
    for line in block.split("\n"):
        item = re.match(r"^\s+-\s+(.*)$", line) or re.match(r"^-\s+(.*)$", line)
        if item and key:
            found[key].append(_scalar(item.group(1)))
            continue
        pair = re.match(r"^([A-Za-z_][\w -]*):\s*(.*)$", line)
        if not pair:
            key = None if line.strip() and not line.startswith(" ") else key
            continue
        key, value = pair.group(1).strip().lower().replace(" ", "_"), pair.group(2).strip()
        if value.startswith("[") and value.endswith("]") and not value.startswith("[["):
            found[key] = [_scalar(v) for v in LIST_ITEM_RE.findall(value[1:-1])]   # a comma inside quotes stays
        elif value in ("|", ">", "|-", ">-", "|+", ">+"):
            found[key] = []                            # a block scalar: not read, so not used
        else:
            found[key] = [_scalar(value)] if value else []
    return {k: [v for v in vs if v] for k, vs in found.items()}


def real_date(text):
    """True for a calendar date written YYYY-MM-DD (2025-13-45 has the shape and is not one)."""
    if not DATE_RE.match(text):
        return False
    try:
        datetime.strptime(text, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def line_date(line):
    """YYYY-MM-DD when the whole line is one date, else None."""
    line = line.strip().strip("*_").strip()
    if DATE_RE.match(line):
        return line
    m = LONG_DATE_RE.match(line)
    return "%s-%02d-%02d" % (m.group(3), MONTHS.index(m.group(1)) + 1, int(m.group(2))) if m else None


def line_authors(line):
    line = line.strip().strip("*_").strip()
    m = BY_RE.match(line)
    if not m or len(line.split()) > 12 or "." in INITIAL_RE.sub("", m.group(1)):
        return []                                      # a full stop outside initials: a sentence
    names = [n.strip() for n in re.split(r",|\band\b|&", m.group(1), flags=re.I) if n.strip()]
    # every word capitalised, bar name particles: "By the end of 2025 rates fell" is no by-line
    ok = all(w[0].isupper() or w.lower() in PARTICLES for n in names for w in n.split())
    return names if ok else []


def references(paragraphs):
    refs, seen = [], set()
    for para in paragraphs:
        for label, href in MD_LINK_RE.findall(para):
            if href not in seen:
                seen.add(href)
                refs.append({"label": label.strip(), "href": href})
        for m in lib.BARE_URL_RE.finditer(MD_LINK_RE.sub(" ", para)):
            href = m.group(1).rstrip(".,;:)")
            if href not in seen:
                seen.add(href)
                refs.append({"label": "", "href": href})
    return refs


def parse(path, row, batch):
    """One file and its manifest row (maybe empty) -> the doc dict. Raises ValueError to refuse."""
    with open(path, "rb") as fh:
        raw = fh.read()
    notes = ["read from the local file %s by parsers/local.py" % os.path.basename(path)]
    props = {}
    if path.lower().endswith(".pdf"):
        import pdf                                     # needs pypdf; only when a PDF is read
        text, props, pdf_notes = pdf.read(path)
        notes += pdf_notes
    else:
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError as e:
            raise ValueError("not UTF-8 text (%s)" % e.reason)
        text = text.replace("\r\n", "\n").replace("\r", "\n")
    front = {}
    block = FRONT_RE.match(text)
    if block:
        front = front_matter(block.group(1))
        text = text[block.end():]

    # each field from the first source that states it: manifest, front matter, header lines
    meta, source = {}, {}
    for field in ("title", "authors", "date_published", "url", "publisher"):
        cell = (row.get(field) or "").strip()
        values = [a.strip() for a in cell.split(";") if a.strip()] if field == "authors" else [cell] * bool(cell)
        if values:
            source[field] = MANIFEST
        else:
            for key in FRONT_KEYS[field]:
                values = front.get(key) or []
                if field == "date_published" and values:
                    if real_date(values[0][:10]):          # a clipper writes 2025-06-01T10:00:00
                        values = [values[0][:10]]
                    else:
                        notes.append("front matter %s %r is not YYYY-MM-DD and was not used" % (key, values[0]))
                        values = []
                if field == "url" and values and not values[0].startswith(("http://", "https://")):
                    values = []                        # a `source` that is not a web address
                if values:
                    source[field] = "front matter (%s)" % key
                    break
        meta[field] = values if field == "authors" else (values[0] if values else "")

    items = blocks(text)
    title = meta["title"]
    if items and isinstance(items[0], tuple):          # a heading on the first line
        if not title:
            title = items[0][1]
            source["title"] = "first heading"
        if items[0][1] == title:
            items = items[1:]
    if not title and props.get("title"):               # a PDF's document properties, last
        title, source["title"] = props["title"], "PDF properties"
        if items and items[0] == title:                # the same title printed on the first page
            items = items[1:]
    # header lines: by-line and date, under the title (or a first heading kept as a paragraph)
    start = 1 if items and isinstance(items[0], tuple) else 0
    used = 0
    for item in items[start:start + 3]:
        if isinstance(item, tuple):
            break
        names, day = line_authors(item), line_date(item)
        if not names and not day:
            break
        if names and not meta["authors"]:
            meta["authors"], source["authors"] = names, "by-line under the title"
        if day and not meta["date_published"]:
            meta["date_published"], source["date_published"] = day, "date line under the title"
        used += 1
    items = items[:start] + items[start + used:]
    if not meta["authors"] and props.get("authors"):
        meta["authors"], source["authors"] = props["authors"], "PDF properties"
    notes.append("metadata sources - " + "; ".join(
        "%s: %s" % (f, source.get(f, "none")) for f in ("title", "authors", "date_published", "publisher", "url")))

    paragraphs, figures = [], []
    for item in items:
        para = item[1] if isinstance(item, tuple) else item
        image = IMAGE_RE.match(para)
        if image:
            figures.append({"title": image.group(1), "src": image.group(2), "after": len(paragraphs)})
        else:
            paragraphs.append(para)

    date = meta["date_published"]
    if date and not real_date(date):
        raise ValueError("date_published %r is not a date written YYYY-MM-DD" % date)
    slug = (row.get("doc_id") or "").strip() or slugify(os.path.splitext(os.path.basename(path))[0])
    if not slug:
        raise ValueError("no doc_id: the file name has no letters or digits")
    if not DOC_ID_RE.match(slug):
        raise ValueError("doc_id %r: use letters, digits, '-' and '_' only" % slug)
    plain = MD_LINK_RE.sub(r"\1", " ".join(paragraphs))
    return {
        "url": meta["url"] or "local://%s/%s" % (batch, slug),
        "slug": slug,
        "title": title,
        "authors": meta["authors"],
        "publisher": meta["publisher"],
        "series": (row.get("series") or "").strip(),
        "license": (row.get("license") or "").strip(),
        "doc_type": (row.get("doc_type") or "").strip(),
        "section": "",
        "date_published": date,
        "date_modified": "",
        "paragraphs": paragraphs,
        "figures": figures,
        "references": references(paragraphs),
        "word_count": len(plain.split()),
        "page_sha256": hashlib.sha256(raw).hexdigest(),
        "retrieved_at": datetime.fromtimestamp(os.path.getmtime(path), timezone.utc)
                                .strftime("%Y-%m-%dT%H:%M:%SZ"),
        "owner": "",
        "notes": notes,
    }


def read_manifest(folder):
    path = os.path.join(folder, MANIFEST)
    if not os.path.exists(path):
        return {}
    with open(path, newline="", encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    if rows and "file" not in rows[0]:
        sys.exit("%s needs a `file` column" % path)
    return {(r.get("file") or "").strip(): r for r in rows if (r.get("file") or "").strip()}


def extracted_urls(out_dir):
    """doc_id -> (file name, url) for what is already in the output folder."""
    found = {}
    for path in glob.glob(os.path.join(out_dir, "*.md")):
        with open(path, encoding="utf-8", errors="replace") as fh:
            head = fh.read(4000)
        doc_id = re.search(r"^doc_id:\s*(\S+)", head, re.M)
        url = re.search(r"^url:\s*(\S+)", head, re.M)
        if doc_id and url:
            found.setdefault(doc_id.group(1), []).append((os.path.basename(path), url.group(1)))
    return found


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--input", required=True, help="folder with .md/.txt files and manifest.csv")
    ap.add_argument("--out", default=lib.OUT_DIR)
    ap.add_argument("--check", action="store_true", help="parse and report, write nothing")
    ap.add_argument("--init-manifest", action="store_true",
                    help="write a manifest.csv listing the files, if the folder has none, and stop")
    args = ap.parse_args()

    folder = os.path.abspath(args.input)
    if not os.path.isdir(folder):
        sys.exit("%s is not a folder" % folder)
    batch = slugify(os.path.basename(folder))
    files = sorted(f for f in os.listdir(folder) if f.lower().endswith(EXTENSIONS))

    if args.init_manifest:
        path = os.path.join(folder, MANIFEST)
        if os.path.exists(path):
            sys.exit("%s exists; a manifest is never overwritten" % path)
        with open(path, "w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=COLUMNS)
            writer.writeheader()
            writer.writerows({"file": f} for f in files)
        print("%s: %d files listed; fill in what you know and leave the rest blank" % (path, len(files)))
        return

    rows = read_manifest(folder)
    failures = [(name, "listed in %s but not in the folder" % MANIFEST)
                for name in rows if name not in files]
    docs = []
    for name in files:
        try:
            doc = parse(os.path.join(folder, name), rows.get(name, {}), batch)
            if not doc["paragraphs"]:
                raise ValueError("no paragraphs found")
            docs.append((name, doc))
        except ValueError as e:
            failures.append((name, str(e)))

    # A document may not take another's doc_id or url, in this batch or among those already extracted.
    existing = extracted_urls(args.out)
    for key in ("slug", "url"):
        seen = {}
        for name, doc in docs:
            seen.setdefault(doc[key], []).append(name)
        already = {n for n, _ in failures}             # one reason per file is enough
        for value, names in seen.items():
            if len(names) > 1 and not already.issuperset(names):
                failures += [(n, "same %s as %s: %s" % ("doc_id" if key == "slug" else key,
                                                        ", ".join(x for x in names if x != n), value))
                             for n in names]
    refused = {n for n, _ in failures}
    url_owner = {url: (slug, other) for slug, pairs in existing.items() for other, url in pairs}
    for name, doc in docs:
        if name in refused:
            continue
        target = "%s_%s.md" % (doc["date_published"] or "undated", doc["slug"])
        owner = url_owner.get(doc["url"])
        if owner and owner[0] != doc["slug"]:
            failures.append((name, "url %s is already the address of %s" % (doc["url"], owner[1])))
        for other, url in existing.get(doc["slug"], []):
            if url != doc["url"]:
                failures.append((name, "doc_id %s is already used by %s (%s)" % (doc["slug"], other, url)))
            elif other != target:
                failures.append((name, "already extracted as %s under another date; "
                                       "move that file away first" % other))
    refused = {n for n, _ in failures}

    if not args.check:
        os.makedirs(args.out, exist_ok=True)
    manifest = []
    for name, doc in docs:
        if name in refused:
            continue
        target = "%s_%s.md" % (doc["date_published"] or "undated", doc["slug"])
        blank = [k for k in ("title", "authors", "date_published", "publisher") if not doc[k]]
        print("%s -> %s  (%d paras, %d words, %d figs, %d refs)%s"
              % (name, target, len(doc["paragraphs"]), doc["word_count"], len(doc["figures"]),
                 len(doc["references"]), "  blank: " + ", ".join(blank) if blank else ""))
        print("    %s" % doc["url"])
        if args.check:
            continue
        with open(os.path.join(args.out, target), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(lib.render(doc))
        manifest.append({"file": target, "doc_id": doc["slug"], "owner": "", "year": "",
                         "date_published": doc["date_published"] or "undated", "title": doc["title"],
                         "word_count": doc["word_count"], "n_paragraphs": len(doc["paragraphs"]),
                         "n_figures": len(doc["figures"]), "n_references": len(doc["references"]),
                         "url": doc["url"], "page_sha256": doc["page_sha256"]})
    if manifest:
        path, n = lib.write_manifest(manifest, os.path.join(args.out, "_manifest.csv"))
        print("\nmanifest: %s (%d rows)" % (path, n))
    if failures:
        print("\nrefused:")
        for name, why in failures:
            print("  %s -> %s" % (name, why))
    print("\n%d %s, %d refused" % (len(docs) - len(refused & {n for n, _ in docs}),
                                   "would be written" if args.check else "written", len(refused)))
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
