"""Retrieval: the claims in the argument maps that bear on a question, each with its citation.

Reads the official `annotation.json` of every mapped article (a workspace's own maps, and the
committed ones). No model is called and nothing is generated: every line printed is a claim an
article's map holds, with the paragraph it cites and the author's words where the map has them.

Ranking, in the order it is applied:
  1. filter   --tag facet/term, --author, --doc keep only claims that carry them
  2. words    tf-idf overlap between the question and the claim (its text, the general rule
              behind it, its excerpts, its article's title), normalised by length
  3. subject  a vocabulary term the question names (facets.yaml `aka`, whole words) raises a
              claim tagged with it; it never removes one
  4. role     assumptions and mechanisms carry to a new question, dated evidence less so
The maps are model output not yet reviewed by a person, and the answer says so.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

import yaml

from .config import ROOT, kb_scripts, model_slug, path, settings

STOP = set("""
a an and are as at be been but by can could did do does for from had has have he her his
if in into is it its may might more most no not of on or our she should so some such than
that the their them then there these they this those to was were what when where which
who why will with would you your about above after again against all also am any because
before being below between both during each few further here how i just me myself nor now
once only other out over own same too under until up very we while whom
""".split())

# What each role contributes to reasoning about a new question, and its weight. Evidence is
# discounted on purpose: the figures are dated, the habit of citing them is not.
SECTIONS = [
    ("Assumptions stated",               ["stated_assumption", "accounting_identity",
                                          "revised_prior", "source_credibility"], 1.35),
    ("Assumptions left unstated",        ["hidden_assumption"], 1.35),
    ("Scope and benchmarks",             ["scope_choice", "benchmark"], 1.20),
    ("Mechanisms",                       ["mechanism"], 1.35),
    ("Evidence",                         ["evidence_data", "evidence_source", "evidence_rival",
                                          "evidence_discrepancy"], 0.75),
    ("Intermediate claims",              ["intermediate_claim", "case_type", "policy_reductio"], 1.00),
    ("Conclusions and recommendations",  ["main_claim", "reconstruction", "recommendation"], 1.25),
    ("Caveats and rival explanations",   ["caveat", "other_explanation", "deferred_question"], 1.10),
    ("Views argued against",             ["opposing_view"], 1.10),
    ("Questions and framing",            ["question", "position_map", "anomaly"], 0.60),
]
TAG_BOOST = 0.5          # per vocabulary term the question names and the claim carries
COVERED = 0.25           # below this share of the question's weight held by the maps, show nothing


def tokens(text: str) -> list[str]:
    text = re.sub(r"['\u2019]s\b", "", text.lower())             # China's -> china
    return [w for w in re.findall(r"[a-z][a-z\-]{2,}", text) if w not in STOP]


def load() -> tuple[list[dict], list[dict]]:
    """(articles, claims) from the official maps. A workspace's map of an article wins over
    the committed one."""
    slug = model_slug(settings()["models"]["boxes"])
    folders = list(dict.fromkeys([path("articles"), ROOT / settings()["paths"]["articles"]]))
    arts, claims, seen = [], [], set()
    for folder in folders:
        for f in sorted(folder.glob(f"*/{slug}/annotation.json")):
            ann = json.loads(f.read_text(encoding="utf-8"))
            a = ann["article"]
            if a["id"] in seen:
                continue
            seen.add(a["id"])
            art = {"doc": a["id"], "title": a.get("title") or "", "url": a.get("url") or "",
                   "authors": a.get("authors") or [], "date": a.get("published_date") or "",
                   "status": ann["annotation"].get("status"), "file": str(f)}
            arts.append(art)
            by_id = {}
            for n in ann["nodes"]:
                c, ps = n["content"], n["source"]["passages"]
                tags = [(facet, t["term"]) for facet, ts in (n.get("facets") or {}).items() for t in ts]
                excerpts = [p["source_excerpt"] for p in ps if p.get("source_excerpt")]
                by_id[n["id"]] = {
                    "ref": f"{a['id']}#{n['id']}", "legacy_id": n.get("legacy_id"),
                    "role": n["role"], "text": " ".join(c["text"].split()),
                    "reason": c.get("reason") or "", "explicit": c.get("explicit"),
                    "paragraphs": [p["paragraph_id"] for p in ps], "excerpts": excerpts,
                    "tags": tags, "review_status": n["review"]["status"], "pushback": [],
                    "blob": " ".join([c["text"], c.get("label") or "", c.get("reason") or "",
                                      *excerpts, art["title"]]),
                    **{k: art[k] for k in ("doc", "title", "url", "authors", "date")}}
            for e in ann["edges"]:                     # what limits or disputes a claim, either end
                if e["sign"] == -1 and e["from"] in by_id and e["to"] in by_id:
                    for here, there in ((e["from"], e["to"]), (e["to"], e["from"])):
                        by_id[here]["pushback"].append(
                            {"relation": e["relation"], "ref": by_id[there]["ref"],
                             "role": by_id[there]["role"], "text": by_id[there]["text"]})
            claims += by_id.values()
    return arts, claims


def named_terms(question: str) -> list[tuple[str, str]]:
    """Vocabulary terms the question names, by a written form as a whole word. A form of three
    letters or fewer must match in its own case: `US` is a country, `us` is a pronoun."""
    spec = yaml.safe_load((kb_scripts() / "facets.yaml").read_text(encoding="utf-8"))
    out = []
    for facet, block in spec.items():
        if not isinstance(block, dict) or "terms" not in block:
            continue
        for term, t in block["terms"].items():
            forms = [term.replace("-", " "), *((t or {}).get("aka") or [])]
            for form in forms:
                flags = 0 if len(form) <= 3 else re.I
                if re.search(rf"(?<![\w-]){re.escape(form)}(?![\w-])", question, flags):
                    out.append((facet, term))
                    break
    return out


def rank(claims: list[dict], question: str, named: list[tuple[str, str]]) -> dict:
    """Score every claim in place; return which words of the question the maps hold at all."""
    weight = {r: w for _, roles, w in SECTIONS for r in roles}
    toks = [set(tokens(c["blob"])) for c in claims]
    df = Counter(w for t in toks for w in t)
    idf = {w: math.log(1 + len(claims) / (1 + k)) for w, k in df.items()}
    q = list(dict.fromkeys(tokens(question)))
    for c, t in zip(claims, toks):
        hit = t & set(q)
        match = sum(idf[w] for w in hit) / math.sqrt(len(t) + 4) if t else 0.0
        shared = [f"{f}/{v}" for f, v in named if (f, v) in c["tags"]]
        c["hits"], c["named_tags"] = sorted(hit), shared
        c["score"] = round(match * weight.get(c["role"], 1.0) * (1 + TAG_BOOST * len(shared)), 4)
    # how much of the question the maps hold: a word no claim has weighs as the rarest would
    rare = math.log(1 + len(claims))
    held = sum(idf[w] for w in q if df[w])
    return {"present": [w for w in q if df[w] >= 3], "thin": [w for w in q if 0 < df[w] < 3],
            "missing": [w for w in q if df[w] == 0],
            "covered": round(held / (held + rare * sum(df[w] == 0 for w in q)), 2) if q else 0.0}


def ask(question: str, per_section: int = 3, tags: list[str] | None = None,
        author: str | None = None, doc: str | None = None, anyway: bool = False) -> dict:
    arts, claims = load()
    if not arts:
        raise SystemExit("no argument maps yet: map an article first (`annotate run --url ...`)")
    want = []
    for t in tags or []:
        if t.count("/") != 1:
            raise SystemExit(f"--tag {t}: write it as facet/term, such as country/china")
        want.append(tuple(t.split("/")))
    pool = [c for c in claims
            if all(w in c["tags"] for w in want)
            and (not author or any(author.lower() in a.lower() for a in c["authors"]))
            and (not doc or c["doc"] == doc)]
    named = named_terms(question)
    words = (rank(pool, question, named) if pool else
             {"present": [], "thin": [], "missing": tokens(question), "covered": 0.0})
    # Asked about something the maps do not hold, word overlap still finds "affect" or "rise" and
    # returns confident-looking claims on another subject. Better to say so and show nothing.
    off_subject = words["covered"] < COVERED and not named and not anyway
    sections, listed = [], {r for _, roles, _ in SECTIONS for r in roles}
    groups = [(title, roles) for title, roles, _ in SECTIONS]
    groups.append(("Other roles", sorted({c["role"] for c in pool} - listed)))
    for title, roles in groups:
        hits = sorted((c for c in pool if c["role"] in roles and c["score"] > 0 and not off_subject),
                      key=lambda c: (-c["score"], c["ref"]))[:per_section]
        if hits:
            sections.append({"title": title, "claims": [
                {k: c[k] for k in ("ref", "legacy_id", "role", "text", "reason", "explicit",
                                   "paragraphs", "excerpts", "authors", "date", "title", "url",
                                   "tags", "named_tags", "hits", "score", "review_status",
                                   "pushback")} for c in hits]})
    by_doc = defaultdict(float)
    for c in pool:
        by_doc[c["doc"]] += c["score"]
    closest = [{"doc": a["doc"], "title": a["title"], "authors": a["authors"], "date": a["date"],
                "url": a["url"]}
               for a in sorted(arts, key=lambda a: -by_doc[a["doc"]])[:4]
               if by_doc[a["doc"]] > 0 and not off_subject]
    return {"question": question, "source": "annotation.json of each official map; no model call",
            "maps": len(arts), "claims_searched": len(pool), "claims_total": len(claims),
            "filters": {"tags": tags or [], "author": author, "doc": doc},
            "terms_named": [f"{f}/{v}" for f, v in named], "words": words,
            "off_subject": off_subject,
            "unreviewed_maps": sum(a["status"] != "reviewed" for a in arts),
            "closest_articles": closest, "sections": sections}


def _wrap(text: str, first: str, rest: str | None = None, width: int = 96) -> str:
    rest = first if rest is None else rest
    out, line = [], first
    for w in text.split():
        if len(line) + len(w) + 1 > width and line.strip(" ->"):
            out.append(line.rstrip())
            line = rest
        line += w + " "
    return "\n".join(out + [line.rstrip()])


def render(r: dict) -> str:
    out = [f"QUESTION  {r['question']}", "",
           f"Retrieved from {r['maps']} argument maps ({r['claims_searched']} of "
           f"{r['claims_total']} claims searched). Every line is a claim a map holds, with its "
           "citation; nothing here is generated."]
    if r["unreviewed_maps"]:
        out.append(f"{r['unreviewed_maps']} of the {r['maps']} maps are model output not yet "
                   "reviewed by a person: check a claim against its paragraph before relying on it.")
    if r["terms_named"]:
        out.append("Subject terms the question names: " + ", ".join(r["terms_named"]))
    w = r["words"]
    if w["missing"] or w["thin"]:
        out.append("Words of the question the maps barely hold: "
                   + ", ".join(w["missing"] + w["thin"]) + ". The maps may not address it.")
    if r["off_subject"]:
        return "\n".join(out + ["", "Nothing shown: the maps hold too little of this question for a "
                                "match to mean anything. --anyway shows the nearest claims regardless."])
    if not r["sections"]:
        return "\n".join(out + ["", "No claim matches."])
    out += ["", "CLOSEST ARTICLES"]
    out += [f"  {a['date'] or 'undated':10}  {', '.join(a['authors']) or 'author unknown'}: "
            f"{a['title']}  [{a['doc']}]" for a in r["closest_articles"]]
    for s in r["sections"]:
        out += ["", s["title"].upper()]
        for c in s["claims"]:
            out.append(_wrap(("" if c["explicit"] is not False else "(not stated by the author) ")
                             + c["text"], "  - ", "    "))
            who = ", ".join(c["authors"]) or "author unknown"
            ids = c["ref"] + (f" ({c['legacy_id']})" if c["legacy_id"] else "")
            out.append(f"      [{ids}; {who}, {c['date'] or 'undated'}; {', '.join(c['paragraphs'])}]")
            for e in c["excerpts"][:1]:
                out.append(_wrap(f"\"{e}\"", "      "))
            for p in c["pushback"][:2]:
                out.append(_wrap(f"{p['relation']}: {p['text']} [{p['ref']}]", "      > ", "        "))
    return "\n".join(out)
