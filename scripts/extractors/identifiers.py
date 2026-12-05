"""Registry people and organizations -> Wikidata ids, with any LEI and ISNI they carry.

Runs after scripts/extractors/entities.py and feeds its next run; places keep their ISO
codes from scripts/entity_places.yaml and are not looked up.

Reads   data/entities/registry.json
Writes  data/entities/identifiers.json        links, and the candidates left for a person
        data/entities/review_identifiers.md   the same, to read
Cache   internal/wikidata_cache/              every API answer, so a re-run is offline

Only entity names are sent to Wikidata, never article text. A link is made only when it
passes every safeguard; anything else stays null and, if there were candidates, goes
on the review list. The safeguards:

  1. exact name: a candidate's label or alias equals one of the entity's written forms,
     by the same key as entities.py (case, full stops, spaces, hyphens, apostrophes,
     a leading "the"). A single plain word must match the item's label, not an alias
     ("Customs" is an alias of the Philippine customs bureau); and when an entity's
     full name finds something, what only its acronym found is dropped.
  2. no lone surnames: a person is searched only by forms of two words or more.
  3. right kind of thing: a person must be a human (P31 Q5); an organization must be an
     instance of a subclass of organization (Q43229), walked up P279, and not of a
     place, a family or a musical group, which that tree also files under
     organization. Disambiguation pages, family and given names never qualify. A
     candidate with no description is not linked, since nobody could check it, nor an
     organization with no Wikipedia article in any language.
  4. one answer: exactly one candidate survives, or one dominates on Wikipedia
     coverage (sitelinks at least DOMINANCE times the next and at least MIN_SITELINKS).
  5. names that mean too many things go to review instead: a political party ("Republican"
     found an Irish party of the 1920s), and an entity known only by an acronym unless
     the match has ACRONYM_SITELINKS or more ("CEA" found the French atomic agency).

A link is a proposal with source "wikidata"; entities.py writes it into the registry
below the overrides, so `set:` in scripts/entity_overrides.yaml replaces or removes it
(`identifier: null`). Wikidata changes, so a run with an empty cache can differ; the
committed identifiers.json is what the registry is built from.

Usage:
    python scripts/extractors/identifiers.py            look up, write both files
    python scripts/extractors/identifiers.py --check    report only, write nothing
    python scripts/extractors/identifiers.py --offline  cache only; a miss is an error
"""

import argparse
import hashlib
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from entities import REGISTRY, DATA, ROOT, key  # noqa: E402

OUT = DATA / "identifiers.json"
REVIEW = DATA / "review_identifiers.md"
CACHE = DATA.parent.parent / "internal" / "wikidata_cache"
SCHEMA = "entity-identifiers-0.1"
API = "https://www.wikidata.org/w/api.php"
HEADERS = {"User-Agent": "entity-identifier-linker/0.1 (research prototype)"}

HUMAN, ORGANIZATION, PARTY = "Q5", "Q43229", "Q7278"
# Wikidata files these under organization; none is what an organization mention means.
NOT_ORG = {"Q56061": "administrative territorial entity", "Q8436": "family",
           "Q2088357": "musical ensemble"}
NEVER = {"Q4167410", "Q101352", "Q202444", "Q12308941", "Q11879590", "Q3409032",
         "Q22808320", "Q4167836"}  # disambiguation, family/given names, categories
DOMINANCE, MIN_SITELINKS = 3, 20
ACRONYM_SITELINKS = 40  # an acronym alone is linked only to something this widely covered
MAX_DEPTH = 10
SEARCH_LIMIT = 10


class Wikidata:
    def __init__(self, offline):
        self.offline = offline
        self.requests = 0
        CACHE.mkdir(parents=True, exist_ok=True)

    def get(self, params):
        q = urllib.parse.urlencode(dict(params, format="json"))
        name = re.sub(r"[^A-Za-z0-9]+", "_", q)
        if len(name) > 100:
            name = "h_" + hashlib.sha256(q.encode()).hexdigest()[:32]
        path = CACHE / (name + ".json")
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        if self.offline:
            raise SystemExit(f"--offline and not cached: {params}")
        for attempt in range(6):
            try:
                req = urllib.request.Request(API + "?" + q, headers=HEADERS)
                with urllib.request.urlopen(req, timeout=30) as r:
                    data = json.loads(r.read().decode("utf-8"))
                break
            except urllib.error.HTTPError as e:
                time.sleep(int(e.headers.get("Retry-After") or 5 * (attempt + 1)))
            except (urllib.error.URLError, TimeoutError):
                time.sleep(5 * (attempt + 1))
        else:
            raise SystemExit(f"request failed after retries: {params}")
        path.write_text(json.dumps(data), encoding="utf-8")
        self.requests += 1
        time.sleep(1.0)
        return data

    def search(self, form):
        d = self.get({"action": "wbsearchentities", "search": form, "language": "en",
                      "type": "item", "limit": SEARCH_LIMIT})
        return d.get("search", [])

    def entities(self, ids, props):
        out = {}
        ids = sorted(ids)
        for i in range(0, len(ids), 50):
            d = self.get({"action": "wbgetentities", "ids": "|".join(ids[i:i + 50]), "props": props,
                          "languages": "en"})
            out.update(d.get("entities", {}))
        return out


def values(ent, prop):
    return [c["mainsnak"].get("datavalue", {}).get("value")
            for c in ent.get("claims", {}).get(prop, [])]


def item_ids(ent, prop):
    return [v["id"] for v in values(ent, prop) if isinstance(v, dict) and "id" in v]


def class_ancestry(wd, classes):
    """For each class, every class it reaches through P279 (itself included)."""
    parents, frontier = {}, set(classes)
    for _ in range(MAX_DEPTH):
        frontier -= set(parents)
        if not frontier:
            break
        got = wd.entities(frontier, "claims")
        for q in frontier:
            parents[q] = set(item_ids(got.get(q, {}), "P279"))
        frontier = {p for ps in parents.values() for p in ps}
    out = {}
    for q in classes:
        seen, stack = {q}, [q]
        while stack:
            for p in parents.get(stack.pop(), ()):
                if p not in seen:
                    seen.add(p)
                    stack.append(p)
        out[q] = seen
    return out


def is_acronym(form):
    """All capitals, or nearly ("MoF", "SAFE", "U.S.T.R."), and short."""
    letters = re.sub(r"[^A-Za-z]", "", form)
    return 2 <= len(letters) <= 6 and sum(c.isupper() for c in letters) >= max(2, len(letters) - 1)


def search_forms(ent):
    forms = sorted(set(ent["forms"]) | {ent["name"]})
    if ent["type"] == "person":
        forms = [f for f in forms if len(f.split()) > 1]
    return forms


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="report only, write nothing")
    ap.add_argument("--offline", action="store_true", help="answer from the cache only")
    args = ap.parse_args()

    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))["entities"]
    targets = {eid: e for eid, e in sorted(registry.items())
               if e["type"] in ("person", "organization") and e.get("articles")}
    wd = Wikidata(args.offline)

    found = {}  # eid -> {qid: matched form}
    for eid, ent in targets.items():
        forms = search_forms(ent)
        wanted = {key(f) for f in forms}
        cands = {}
        for f in forms:
            for hit in wd.search(f):
                m = hit.get("match", {})
                if m.get("type") not in ("label", "alias") or key(m.get("text", "")) not in wanted:
                    continue
                # One plain word ("Customs", "Brent") must be the item's name, not an alias.
                if len(f.split()) == 1 and not is_acronym(f) and m["type"] != "label":
                    continue
                cands.setdefault(hit["id"], f)
        found[eid] = cands

    items = wd.entities({q for c in found.values() for q in c}, "claims|labels|descriptions|sitelinks")
    classes = {c for it in items.values() for c in item_ids(it, "P31")}
    ancestry = class_ancestry(wd, classes)

    def describe(q):
        it = items.get(q, {})
        return {"qid": q,
                "label": it.get("labels", {}).get("en", {}).get("value"),
                "description": it.get("descriptions", {}).get("en", {}).get("value"),
                "sitelinks": len(it.get("sitelinks", {})),
                "LEI": sorted({v for v in values(it, "P1278") if isinstance(v, str)}),
                "ISNI": sorted({v for v in values(it, "P213") if isinstance(v, str)})}

    def kind(typ, q):
        """'ok', 'party' (review only) or None (not this kind of thing)."""
        p31 = set(item_ids(items.get(q, {}), "P31"))
        if not p31 or p31 & NEVER:
            return None
        if typ == "person":
            return "ok" if HUMAN in p31 else None
        reach = set().union(*(ancestry.get(c, {c}) for c in p31))
        if HUMAN in p31 or ORGANIZATION not in reach or reach & set(NOT_ORG):
            return None
        return "party" if PARTY in reach else "ok"

    links, review, unmatched, why = {}, {}, [], Counter()
    for eid, ent in targets.items():
        if not search_forms(ent):
            why["surname only, not searched"] += 1
            continue
        cands = [describe(q) | {"matched": form, "kind": kind(ent["type"], q)}
                 for q, form in found[eid].items()]
        cands = [c for c in cands if c["kind"]]
        # A full name outranks an acronym: if the full name found something, candidates
        # found only through the acronym ("NPS" -> National Park Service) are dropped.
        if any(not is_acronym(c["matched"]) for c in cands):
            cands = [c for c in cands if not is_acronym(c["matched"])]
        # Linkable: described; an organization also needs a Wikipedia article somewhere.
        ok = [c for c in cands if c["description"]
              and (ent["type"] == "person" or c["sitelinks"] >= 1)]
        ok.sort(key=lambda c: (-c["sitelinks"], c["qid"]))
        rule = None
        if len(ok) == 1:
            rule = "unique"
        elif len(ok) > 1:
            top, nxt = ok[0]["sitelinks"], ok[1]["sitelinks"]
            if top >= MIN_SITELINKS and top >= DOMINANCE * nxt:
                rule = "dominant"
        described = ok
        if rule and described[0]["kind"] == "party":
            rule = None  # "Republican", "Congress": a bare party name is too often another one
        if rule and all(is_acronym(f) for f in search_forms(ent))                 and described[0]["sitelinks"] < ACRONYM_SITELINKS:
            rule = None
        if rule:
            links[eid] = described[0] | {"rule": rule}
            why[f"linked ({rule})"] += 1
        elif cands:
            review[eid] = sorted(cands, key=lambda c: (-c["sitelinks"], c["qid"]))
            why["left for review"] += 1
        else:
            unmatched.append(eid)
            why["no candidate of the right kind"] += 1

    by_type = Counter(targets[e]["type"] for e in links)
    print(f"{len(targets)} people and organizations named; linked {len(links)} {dict(by_type)}; "
          f"with LEI {sum(1 for l in links.values() if l['LEI'])}, "
          f"with ISNI {sum(1 for l in links.values() if l['ISNI'])}; {wd.requests} new requests")
    for k, n in sorted(why.items()):
        print(f"  {k}: {n}")
    if args.check:
        return

    OUT.write_text(json.dumps({
        "schema": SCHEMA, "retrieved": date.today().isoformat(), "source": "wikidata",
        "rules": {"dominance": DOMINANCE, "min_sitelinks": MIN_SITELINKS},
        "links": links, "review": review, "unmatched": unmatched,
    }, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")

    lines = ["# Identifiers to check", "",
             "Written by `scripts/extractors/identifiers.py`; do not edit. A correction goes in",
             "`scripts/entity_overrides.yaml` under `set:`, e.g.",
             "`org:imf: {identifier: {scheme: Wikidata, value: Q7804}}`, or `identifier: null`",
             "to remove a wrong link.", "",
             f"## Linked automatically ({len(links)})", "",
             "| entity | name | Wikidata | label | description | rule | LEI | ISNI |", "|---|---|---|---|---|---|---|---|"]
    for eid, l in links.items():
        lines.append(f"| `{eid}` | {targets[eid]['name']} | {l['qid']} | {l['label']} | "
                     f"{(l['description'] or '')[:70]} | {l['rule']} | {'yes' if l['LEI'] else ''} | "
                     f"{'yes' if l['ISNI'] else ''} |")
    lines += ["", f"## Candidates, not linked ({len(review)})", "",
              "Most-covered first. Pick one with `set:`, or leave it null.", ""]
    for eid, cands in review.items():
        lines.append(f"- `{eid}` {targets[eid]['name']}")
        for c in cands[:5]:
            lines.append(f"  - {c['qid']} {c['label']}: {c['description'] or '(no description)'} "
                         f"({c['sitelinks']} sitelinks)")
    lines += ["", f"## No candidate of the right kind ({len(unmatched)})", "",
              ", ".join(targets[e]["name"] for e in unmatched), ""]
    REVIEW.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print(OUT)
    print(REVIEW)


if __name__ == "__main__":
    main()
