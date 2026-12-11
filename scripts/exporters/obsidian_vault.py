"""Write the source records and the model's argument maps as an Obsidian vault.

Reads the same files as `neo4j_graph.py`, so the vault and the database show the same articles:

    data/articles/<id>.json                             metadata, paragraphs, entities
    internal/extracted/*.md                              paragraph text (local; not committed)
    annotation/articles/<doc>/<model>/annotation.json    claims, passages, links, tags
    scripts/schema_map.yaml `role_families`              the role hierarchy (vocabulary only)

It never reads the hand-drawn Mermaid maps; `scripts/export_obsidian.py` is the vault of those
and writes `obsidian/`, which this script never touches.

    index.md                            every article, newest first
    articles/<date> <title>.md          metadata, the central question and thesis, its claims by role
    claims/<role>/<claim>.md            one note per claim: its citations, its links, its tags
    subjects/<facet>/<term>.md          every claim tagged with the term
    entities/<type>/<name>.md           every article naming the person, organization or place

A claim note quotes the author's words with their citation, `<article>#p3[0:71]`, and folds
the full paragraph under it. Every claim and link is the model's proposal and says so.

The vault goes to `<workspace>/obsidian/` when KOL_WORKSPACE is set (Docker: workspace/default),
otherwise to `internal/obsidian/`. The folders listed above are rewritten on every run;
anything else in the vault (`.obsidian/`, a note written by hand at the root) is kept.

    python scripts/exporters/obsidian_vault.py             # write the vault
    python scripts/exporters/obsidian_vault.py --dry-run   # count what it would write
    python scripts/exporters/obsidian_vault.py --out DIR   # somewhere else

Stdlib plus PyYAML.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from exporters.neo4j_graph import (ANNOTATIONS, FACETS, RECORDS, ROOT, official_model,  # noqa: E402
                                   paragraph_text, role_levels)
from extractors.metadata import BASE  # noqa: E402

OWNED = ("articles", "claims", "subjects", "entities", "index.md")
ILLEGAL = re.compile(r'[\\/:*?"<>|#^\[\]]')
SIGN = {1: "+1", -1: "−1", 0: "0"}
# graph colours by the top level of the role hierarchy (schema_map.yaml `role_families.toulmin`)
COLORS = {"claim": 0x2F7FBF, "grounds": 0x4CAF50, "warrant": 0x7A6FD8, "backing": 0x8A9A5B,
          "qualifier": 0xE0A030, "rebuttal": 0xD04A4A, "framing": 0x888888,
          "revision": 0xA3407B, "unassigned": 0xBBBBBB}


def default_out() -> Path:
    """Never the repository's own `obsidian/`: that is the hand-drawn maps' vault."""
    return BASE / "obsidian" if BASE != ROOT else ROOT / "internal" / "obsidian"


def safe(text: str, limit: int = 90) -> str:
    """A note title: no character a file name or a wikilink cannot hold, cut at a word."""
    text = ILLEGAL.sub("", " ".join(str(text).split())).strip(" .")
    if len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:—-")
    return text or "untitled"


def term_title(facet: str, term: str) -> str:
    return safe(f"{facet} · {term}")


def yaml_value(v) -> str:
    if isinstance(v, list):
        return "[" + ", ".join(yaml_value(x) for x in v) + "]"
    if isinstance(v, bool):
        return "true" if v else "false"
    if v is None:
        return "null"
    if isinstance(v, (int, float)):
        return str(v)
    return json.dumps(str(v), ensure_ascii=False)


def frontmatter(props: dict) -> str:
    rows = [f"{k}: {yaml_value(v)}" for k, v in props.items() if v not in (None, [], "")]
    return "---\n" + "\n".join(rows) + "\n---\n"


def quote(text: str) -> str:
    return "\n".join("> " + line for line in text.splitlines() or [""])


class Names:
    """Unique note titles. A clash gets its reference added, so neither note is lost."""

    def __init__(self):
        self.used: set[str] = set()

    def take(self, title: str, ref: str) -> str:
        name = title
        if name.lower() in self.used:
            name = f"{title} ({safe(ref, 60)})"
        self.used.add(name.lower())
        return name


def build() -> tuple[dict[str, str], list[str]]:
    """{path inside the vault: note text}, warnings."""
    notes: dict[str, str] = {}
    warnings: list[str] = []
    levels = role_levels()
    names = Names()

    records = {}
    for path in sorted(RECORDS.glob("*.json")):
        rec = json.loads(path.read_text(encoding="utf-8"))
        records[rec["article"]["id"]] = rec

    annotations = {}
    for path in sorted(ANNOTATIONS.glob(f"*/{official_model()}/annotation.json")):
        ann = json.loads(path.read_text(encoding="utf-8"))
        aid = ann["article"].get("metadata_extension", {}).get("source_record")
        if aid not in records:
            warnings.append(f"{ann['article']['id']}: no metadata record {aid!r}; map left out")
            continue
        annotations[aid] = ann

    # article note titles first, so a claim note can link to its article
    art_name = {}
    for aid, rec in sorted(records.items(), key=lambda kv: (kv[1]["article"].get("published_date") or "", kv[0])):
        a = rec["article"]
        art_name[aid] = names.take(safe(f"{a.get('published_date') or 'undated'} {a.get('title') or aid}"), aid)

    claim_name: dict[tuple[str, str], str] = {}
    for aid, ann in annotations.items():
        for n in ann["nodes"]:
            claim_name[(aid, n["id"])] = names.take(safe(n["content"]["text"]), f"{aid}#{n['id']}")

    term_claims: dict[str, list[tuple[str, str, str | None]]] = defaultdict(list)
    entity_articles: dict[tuple[str, str], list[tuple[str, str]]] = defaultdict(list)
    ent_name: dict[tuple[str, str], str] = {}

    for aid, rec in records.items():
        a, ann = rec["article"], annotations.get(aid)
        authors = [x.get("name", x) if isinstance(x, dict) else x for x in a.get("authors") or []]
        props = {"type": "article", "article_id": aid, "kb_doc": ann["article"]["id"] if ann else None,
                 "title": a.get("title"), "authors": authors, "published": a.get("published_date"),
                 "publisher": a.get("publisher"), "series": a.get("series"), "url": a.get("url"),
                 "revision": a["source_text"].get("revision"),
                 "map": "yes" if ann else "no",
                 "map_status": ann["annotation"]["status"] if ann else None,
                 "tags": ["type/article"]}
        body = [f"# {a.get('title') or aid}", ""]
        meta = " · ".join(x for x in (", ".join(authors), a.get("publisher"),
                                       a.get("published_date")) if x)
        if meta:
            body += [meta, ""]
        if a.get("url"):
            body += [f"[Read the article]({a['url']})", ""]

        ents = defaultdict(list)
        for ent in rec.get("extensions", {}).get("entities", []):
            if ent["type"] not in ("person", "organization", "place"):
                continue
            key = (ent["type"], ent.get("entity_id") or ent["name"])
            if key not in ent_name:
                ent_name[key] = names.take(safe(ent["name"]), ent["type"])
            ename = ent_name[key]
            if (aid, ent["role"]) not in entity_articles[(ent["type"], ename)]:
                entity_articles[(ent["type"], ename)].append((aid, ent["role"]))
            if ename not in ents[ent["type"]]:
                ents[ent["type"]].append(ename)

        if not ann:
            body += ["No argument map for this article yet.", ""]
        else:
            s = ann.get("summary") or {}
            if s.get("central_question"):
                body += ["## Central question", "", s["central_question"], ""]
            if s.get("main_thesis"):
                body += ["## Main thesis", "", s["main_thesis"], ""]
            body += ["## Claims", "",
                     f"Map status: `{ann['annotation']['status']}`. Every claim and link below "
                     "was proposed by a model and is not yet reviewed by a person.", ""]
            by_family = defaultdict(list)
            for n in ann["nodes"]:
                by_family[levels.get(n["role"], {}).get("toulmin", "unassigned")].append(n)
            for family in COLORS:
                if family in by_family:
                    body += [f"### {family}"]
                    body += [f"- [[{claim_name[(aid, n['id'])]}]] `{n['role']}`" for n in by_family[family]]
                    body.append("")
            write_claims(aid, ann, rec, art_name[aid], claim_name, levels, notes, term_claims, warnings)

        for etype in ("person", "organization", "place"):
            if ents[etype]:
                body += [f"## {etype.capitalize()}s named", "",
                         ", ".join(f"[[{e}]]" for e in ents[etype]), ""]
        body += ["## Source", "", f"- Record: `data/articles/{aid}.json`",
                 f"- Text: `{a['source_text']['path']}`"]
        if ann:
            body.append(f"- Map: `annotation/articles/{ann['article']['id']}/{official_model()}/annotation.json`")
        notes[f"articles/{art_name[aid]}.md"] = frontmatter(props) + "\n" + "\n".join(body) + "\n"

    for tkey, rows in term_claims.items():
        facet, term = tkey.split("/", 1)
        body = [f"# {term}", "", f"Facet `{facet}` · {len(rows)} claims", ""]
        for name, aid, geo in sorted(rows, key=lambda r: (art_name[r[1]], r[0])):
            body.append(f"- [[{name}]] — [[{art_name[aid]}]]" + (f" _({geo})_" if geo and geo != "subject" else ""))
        notes[f"subjects/{facet}/{term_title(facet, term)}.md"] = (
            frontmatter({"type": "subject", "facet": facet, "term": term, "tags": [f"type/subject"]})
            + "\n" + "\n".join(body) + "\n")

    for (etype, ename), rows in entity_articles.items():
        body = [f"# {ename}", "", f"{etype.capitalize()} · {len(rows)} mentions", ""]
        body += [f"- [[{art_name[aid]}]]" + (f" _({role})_" if role != "mentioned" else "")
                 for aid, role in sorted(rows, key=lambda r: art_name[r[0]])]
        notes[f"entities/{etype}/{ename}.md"] = (
            frontmatter({"type": etype, "name": ename, "tags": [f"type/{etype}"]})
            + "\n" + "\n".join(body) + "\n")

    idx = ["# Articles", "",
           "Generated by `scripts/exporters/obsidian_vault.py` from the source records and the "
           "model's argument maps; rewritten on every run. Every claim is a model proposal "
           "until a person reviews it.", ""]
    for aid in sorted(records, key=lambda k: art_name[k], reverse=True):
        ann = annotations.get(aid)
        idx.append(f"- [[{art_name[aid]}]]" + (f" — {len(ann['nodes'])} claims" if ann else " — no map yet"))
    notes["index.md"] = "\n".join(idx) + "\n"
    return notes, warnings


def write_claims(aid, ann, rec, art_title, claim_name, levels, notes, term_claims, warnings) -> None:
    doc = ann["article"]["id"]
    text = paragraph_text(rec)
    if not text:
        warnings.append(f"{aid}: no text at {rec['article']['source_text']['path']}; "
                        "claim notes carry citations without the paragraphs")
    out_links, in_links = defaultdict(list), defaultdict(list)
    for e in ann["edges"]:
        out_links[e["from"]].append(e)
        in_links[e["to"]].append(e)
    role_of = {n["id"]: n["role"] for n in ann["nodes"]}

    for n in ann["nodes"]:
        c, lv = n["content"], levels.get(n["role"], {})
        name = claim_name[(aid, n["id"])]
        tags = [f"role/{n['role']}", f"toulmin/{lv.get('toulmin', 'unassigned')}", "type/claim"]
        props = {"type": "claim", "role": n["role"], "toulmin": lv.get("toulmin"),
                 "oper": lv.get("oper"), "level": n.get("level"), "ref": f"{aid}#{n['id']}",
                 "article_id": aid, "kb_doc": doc, "node_id": n["id"], "legacy_id": n.get("legacy_id"),
                 "explicit": c.get("explicit"), "method": n["provenance"]["method"],
                 "review_status": n["review"]["status"], "published": rec["article"].get("published_date")}
        body = [f"# {' '.join(c['text'].split())}", "",
                f"`{n['role']}` in [[{art_title}]] · `{aid}#{n['id']}` · "
                f"{n['provenance']['method']}, review `{n['review']['status']}`", ""]
        if c.get("reason"):
            body += ["_Why the model put it here:_ " + " ".join(c["reason"].split()), ""]

        body += ["## The author's words", ""]
        if not n["source"]["passages"]:
            body += ["No passage cited.", ""]
        for ps in n["source"]["passages"]:
            spans = ps.get("source_spans") or []
            cite = f"{aid}#{ps['paragraph_id']}" + "".join(f"[{s['char_start']}:{s['char_end']}]" for s in spans)
            body.append(f"`{cite}` · {ps['relation']}"
                        + ("" if ps.get("source_excerpt") else " · no excerpt"))
            if ps.get("source_excerpt"):
                body += ["", quote(ps["source_excerpt"])]
            if ps["paragraph_id"] in text:
                body += ["", f"> [!quote]- Paragraph {ps['paragraph_id']}", quote(text[ps["paragraph_id"]])]
            body.append("")

        if out_links[n["id"]]:
            body += ["## Links from this claim", ""]
            body += [f"- **{e['relation']}** ({SIGN.get(e['sign'], e['sign'])}) → "
                     f"[[{claim_name[(aid, e['to'])]}]] `{role_of.get(e['to'])}`" for e in out_links[n["id"]]]
            body.append("")
        if in_links[n["id"]]:
            body += ["## Links to this claim", ""]
            body += [f"- [[{claim_name[(aid, e['from'])]}]] `{role_of.get(e['from'])}` "
                     f"**{e['relation']}** ({SIGN.get(e['sign'], e['sign'])}) → this" for e in in_links[n["id"]]]
            body.append("")

        subj = []
        for facet in FACETS:
            terms = n.get("facets", {}).get(facet, [])
            for t in terms:
                term_claims[f"{facet}/{t['term']}"].append((name, aid, t.get("geo_role")))
                tags.append(f"{facet}/{t['term']}")
            if terms:
                subj.append(f"- **{facet}**: " + ", ".join(
                    f"[[{term_title(facet, t['term'])}]]" + (f" _({t['geo_role']})_" if t.get("geo_role") not in (None, "subject") else "")
                    for t in terms))
        if subj:
            body += ["## Subject", "", *subj, ""]
        if n["review"]["reasons"]:
            body += ["## Flagged for review", "", *[f"- {r}" for r in n["review"]["reasons"]], ""]
        props["tags"] = tags
        notes[f"claims/{n['role']}/{name}.md"] = frontmatter(props) + "\n" + "\n".join(body) + "\n"


def graph_settings(vault: Path) -> None:
    """Colour the graph by role family, once: an existing graph.json is the user's and is kept."""
    cfg = vault / ".obsidian" / "graph.json"
    if cfg.exists():
        return
    cfg.parent.mkdir(parents=True, exist_ok=True)
    groups = [{"query": f"tag:#toulmin/{fam}", "color": {"a": 1, "rgb": rgb}} for fam, rgb in COLORS.items()]
    groups += [{"query": "path:articles", "color": {"a": 1, "rgb": 0x222222}},
               {"query": "path:subjects", "color": {"a": 1, "rgb": 0xC8C8C8}},
               {"query": "path:entities", "color": {"a": 1, "rgb": 0xE8C8A0}}]
    cfg.write_text(json.dumps({"search": "path:claims OR path:articles", "colorGroups": groups,
                               "collapse-color-groups": True}, indent=2), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, default=None, help="vault folder (default: see above)")
    ap.add_argument("--dry-run", action="store_true", help="count the notes, write nothing")
    args = ap.parse_args()
    vault = (args.out or default_out()).resolve()
    if vault == (ROOT / "obsidian").resolve():
        sys.exit("obsidian/ is the hand-drawn maps' vault (scripts/export_obsidian.py); choose another --out")

    notes, warnings = build()
    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)
    counts = Counter(p.split("/", 1)[0] if "/" in p else p for p in notes)
    summary = ", ".join(f"{counts[k]} {k}" for k in ("articles", "claims", "subjects", "entities") if counts[k])
    if args.dry_run:
        print(f"would write {vault}: {summary or 'nothing (no records yet)'}")
        return
    if not notes or counts["articles"] == 0:
        sys.exit(f"no article records in {RECORDS} yet: read some articles first")

    vault.mkdir(parents=True, exist_ok=True)
    for owned in OWNED:
        p = vault / owned
        if p.is_dir():
            shutil.rmtree(p)
        elif p.exists():
            p.unlink()
    for rel, content in notes.items():
        p = vault / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    graph_settings(vault)
    shown = vault.relative_to(ROOT) if ROOT in vault.parents else vault
    print(f"wrote {shown}: {summary}. Open the folder as a vault in Obsidian; index.md is the way in.")


if __name__ == "__main__":
    main()
