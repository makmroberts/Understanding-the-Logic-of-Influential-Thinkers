"""Entity mentions -> entities with stable ids, matched to the ones that already exist.

The second of three steps (propose: scripts/ner_metadata/propose_entities.py; record:
metadata.py). No model here: the same mentions, registry and overrides always give
the same entities.

Reads   data/entities/mentions/<id>.json      the model's mentions
        data/entities/registry.json           entities seen so far (created if absent)
        scripts/entity_places.yaml            ISO 3166 countries and named groupings
        scripts/entity_overrides.yaml         a person's corrections, which always win
        data/entities/identifiers.json        Wikidata links (scripts/extractors/identifiers.py)
Writes  data/entities/registry.json           every entity, its id, its written forms
        data/entities/articles/<id>.json      per article: entities, locations, flags

Every mention goes to an existing entity when it can, in this order:

  1. overrides: a rejected name is dropped; a retyped name changes type; an alias
     sends a written form to a given entity id.
  2. inside the article: "Full Name (ABBR)" makes ABBR a form of the full name; an
     acronym whose letters are the initials of an organization named in the same
     article joins it; a lone surname joins the one full name in the article that
     ends with it.
  3. known forms: the registry's forms, the places table and the overrides, compared
     by key (case, full stops, spaces, hyphens, apostrophes and a leading "the"
     ignored, so "U.S.", "US" and "the U.S." are one key). Keys are per type.
  4. otherwise a new entity, whose id is made from its first full name and never
     changes afterwards (a later merge keeps the old id as an alias).

A key that already belongs to two entities is not guessed: the mention keeps a null
id and is flagged `ambiguous`. A lone surname with no full name in the article joins a
registry person only if exactly one has that surname, and is flagged `surname_only`.
An entity whose best mention scores below LOW_SCORE is flagged `low_confidence`.
Flags never drop anything; overrides do.

Usage:
    python scripts/extractors/entities.py            resolve every mention file
    python scripts/extractors/entities.py --check    report only, write nothing
    python scripts/extractors/entities.py --show <entity_id>
"""

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import metadata as md  # noqa: E402  (the record's own paragraph reader)

ROOT = Path(__file__).resolve().parent.parent.parent
DATA = md.BASE / "data" / "entities"
MENTIONS = DATA / "mentions"
ARTICLES = DATA / "articles"
REGISTRY = DATA / "registry.json"
PLACES = ROOT / "scripts" / "entity_places.yaml"
OVERRIDES = ROOT / "scripts" / "entity_overrides.yaml"
IDENTIFIERS = DATA / "identifiers.json"
SCHEMA = "entity-registry-0.1"
LOW_SCORE = 0.6
PREFIX = {"person": "person", "organization": "org", "place": "place"}
STOP = {"of", "and", "the", "for", "on", "in", "de", "du", "des", "la", "le", "&"}


# --------------------------------------------------------------- keys & ids ---

def key(name):
    """One key for the written forms of one name."""
    s = unicodedata.normalize("NFKC", name).strip()
    s = re.sub(r"^the\s+", "", s, flags=re.I)
    return re.sub(r"[\s.\-'’`‘]", "", s.lower())


def slug(name):
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-") or "x"


def initials(name):
    words = [w for w in re.split(r"[\s\-]+", name) if w and w.lower() not in STOP]
    return "".join(w[0] for w in words if w[0].isalpha()).upper()


def is_acronym(name):
    return bool(re.fullmatch(r"(?:[A-Z]\.?){2,}", name.strip()))


def person_short(name):
    """A person's name without middle initials: "Donald J. Trump" -> "Donald Trump"."""
    words = name.split()
    if len(words) < 3:
        return name
    return " ".join([words[0]] + [w for w in words[1:-1] if len(w.rstrip(".")) > 1] + [words[-1]])


def forms_keys(typ, form):
    keys = {(typ, key(form))}
    if typ == "person":
        keys.add((typ, key(person_short(form))))
    return keys


SUFFIXES = {"inc", "ltd", "llc", "corp", "co", "plc", "sa", "ag", "nv", "gmbh"}


def clean_name(name):
    """The model's span, or None when it cannot be a name: leading or trailing
    punctuation goes ("', Inc" -> "Inc"); a span with no capital letter, or a company
    suffix on its own ("Inc"), is dropped."""
    s = re.sub(r"^[\s,;:.)\]'’-]+|[\s,;:(\['’-]+$", "", name)
    if len(s) < 2 or not re.search(r"[A-Z]", s) or key(s) in SUFFIXES:
        return None
    return s


# ----------------------------------------------------------------- loading ---

def load_yaml(path):
    return (yaml.safe_load(path.read_text(encoding="utf-8")) or {}) if path.exists() else {}


def load_registry():
    if REGISTRY.exists():
        reg = json.loads(REGISTRY.read_text(encoding="utf-8"))
        return reg["entities"], reg.get("aliases", {})
    return {}, {}


def seed_places(entities):
    """Countries and groupings from the places table, created once with fixed ids."""
    table = load_yaml(PLACES)
    for section, scheme in (("countries", "ISO 3166-1 alpha-2"), ("groupings", None)):
        for code, row in (table.get(section) or {}).items():
            eid = f"place:{code}"
            ent = entities.setdefault(eid, {"type": "place", "name": row["name"], "forms": [],
                                            "identifier": {"scheme": scheme, "value": code} if scheme else None,
                                            "origin": "places_table"})
            for form in [row["name"]] + list(row.get("variants") or []):
                if form not in ent["forms"]:
                    ent["forms"].append(form)


def apply_identifiers(entities):
    """Wikidata links from identifiers.py, re-applied each run so a link that has gone
    is removed too. Below the overrides: a `set:` identifier replaces these."""
    links = json.loads(IDENTIFIERS.read_text(encoding="utf-8"))["links"] if IDENTIFIERS.exists() else {}
    for eid, ent in entities.items():
        if (ent.get("identifier") or {}).get("source") == "wikidata":
            ent["identifier"] = None
        link = links.get(eid)
        if link and ent["type"] in ("person", "organization") and not ent.get("identifier"):
            ent["identifier"] = {"scheme": "Wikidata", "value": link["qid"], "source": "wikidata",
                                 "also": [{"scheme": s, "value": v} for s in ("LEI", "ISNI") for v in link[s]]}


def build_index(entities):
    index = defaultdict(set)  # (type, key) -> entity ids
    for eid, ent in entities.items():
        for form in ent["forms"]:
            for k in forms_keys(ent["type"], form):
                index[k].add(eid)
    return index


def merge_into(entities, index, aliases, keep, drop):
    """Merge entity `drop` into `keep`: forms move over, the old id becomes an alias."""
    for form in entities[drop]["forms"]:
        if form not in entities[keep]["forms"]:
            entities[keep]["forms"].append(form)
    for k in list(index):
        if drop in index[k]:
            index[k].discard(drop)
            index[k].add(keep)
    del entities[drop]
    aliases[drop] = keep
    for old, new in list(aliases.items()):
        if new == drop:
            aliases[old] = keep


def overrides():
    ov = load_yaml(OVERRIDES)
    reject = {(r["type"], key(r["name"])) for r in ov.get("reject") or []}
    retype = {(r["from"], key(r["name"])): r["to"] for r in ov.get("retype") or []}
    alias = {(r["type"], key(r["name"])): r["entity_id"] for r in ov.get("alias") or []}
    merge = {m["from"]: m["into"] for m in ov.get("merge") or []}
    rename = {eid: v for eid, v in (ov.get("set") or {}).items()}
    return reject, retype, alias, merge, rename


def paragraph_texts(source_path):
    raw = (ROOT / source_path).read_text(encoding="utf-8", errors="replace")
    _, text = md.split_frontmatter(raw)
    paragraphs, _ = md.body_lines(text)
    return {pid: md.normalized(md.links_and_plain(markdown)[0]) for pid, markdown in paragraphs}


# --------------------------------------------------------------- resolving ---

def new_id(entities, typ, name):
    base = f"{PREFIX[typ]}:{slug(name)}"
    eid, n = base, 2
    while eid in entities:
        eid, n = f"{base}-{n}", n + 1
    return eid


def resolve_article(doc, entities, index, ov, texts, aliases):
    reject, retype, alias, merge, _ = ov
    merge = {**aliases, **merge}
    mentions = []
    for m in doc["mentions"]:
        name = clean_name(m["name"])
        if not name:
            continue
        t = retype.get((m["type"], key(name)), m["type"])
        if t != "place" and any(entities[e]["origin"] == "places_table"
                                for e in index.get(("place", key(name)), ())):
            t = "place"  # a country or grouping in the places table, typed otherwise
        if (t, key(name)) in reject:
            continue
        mentions.append(dict(m, type=t, name=name))

    # 2. inside the article. "Full Name (ABBR)": only an acronym in the brackets, and only
    # when it starts with the full name's first letter ("China (East Asia)" is not one).
    local = {}  # (type, key) -> canonical written form in this article
    linked = set()  # canonical forms that local evidence tied to another form
    for m in mentions:
        for b in mentions:
            if (b["paragraph_id"] == m["paragraph_id"] and b["type"] == m["type"] and b is not m
                    and texts.get(b["paragraph_id"], "")[m["end"]:b["start"]].strip() == "("
                    and is_acronym(b["name"]) and not is_acronym(m["name"])
                    and b["name"][0] == initials(m["name"])[:1]):
                local[(b["type"], key(b["name"]))] = m["name"]
                linked.add(m["name"])
    full_orgs = [m["name"] for m in mentions if m["type"] == "organization" and not is_acronym(m["name"])]
    full_people = [m["name"] for m in mentions if m["type"] == "person" and len(m["name"].split()) > 1]
    for m in mentions:
        k = (m["type"], key(m["name"]))
        if k in local:
            continue
        hits = set()
        if m["type"] == "organization" and is_acronym(m["name"]):
            hits = {f for f in full_orgs if initials(f) == m["name"].replace(".", "")}
        if m["type"] == "person" and len(m["name"].split()) == 1:
            hits = {f for f in full_people if f.split()[-1] == m["name"]}
        if len(hits) == 1:
            local[k] = hits.pop()
            linked.add(local[k])

    groups = defaultdict(list)  # canonical (type, key) -> mentions
    for m in mentions:
        canon = local.get((m["type"], key(m["name"])), m["name"])
        groups[(m["type"], canon)].append(m)

    out = []
    for (typ, canon), ms in groups.items():
        forms = sorted({m["name"] for m in ms} | {canon})
        flags = []
        eid = None
        cand = set()
        forced = None
        for f in forms:  # 1. alias overrides, 3. known forms
            if (typ, key(f)) in alias:
                forced = alias[(typ, key(f))]
                break
            for k in forms_keys(typ, f):
                cand |= index.get(k, set())
        cand = {merge.get(c, c) for c in cand if merge.get(c, c) in entities}
        if forced:
            cand = {forced}
        if len(cand) > 1 and canon in linked:
            # The article itself ties these forms together ("People's Bank of China
            # (PBOC)"), so the existing entities they matched are one: merge them into
            # the one with the fullest name, keeping the others' ids as aliases.
            keep = max(cand, key=lambda e: (len(entities[e]["name"].split()), len(entities[e]["name"]), e))
            for drop in sorted(cand - {keep}):
                if entities[drop]["origin"] != "places_table":
                    merge_into(entities, index, aliases, keep, drop)
            cand = {keep} | {c for c in cand if c in entities and c != keep}
        if len(cand) == 1:
            eid = cand.pop()
        elif len(cand) > 1:
            flags.append("ambiguous")
        elif typ == "person" and len(canon.split()) == 1:
            same = {e for e, ent in entities.items()
                    if ent["type"] == "person" and ent["name"].split()[-1] == canon}
            if len(same) == 1:
                eid = same.pop()
        if typ == "person" and len(canon.split()) == 1:
            flags.append("surname_only")  # by the mention itself, whichever way it matched
        if eid is None and "ambiguous" not in flags:  # 4. new entity
            name = max(forms, key=lambda f: (len(f.split()), len(f), f))
            eid = new_id(entities, typ, name)
            entities[eid] = {"type": typ, "name": name, "forms": [], "identifier": None, "origin": "model"}
        if eid is not None:
            ent = entities[eid]
            for f in forms:
                if "ambiguous" in flags:
                    break
                if f not in ent["forms"]:
                    ent["forms"].append(f)
                    for k in forms_keys(typ, f):
                        index[k].add(eid)
        best = max(m["score"] for m in ms)
        if best < LOW_SCORE:
            flags.append("low_confidence")
        out.append({
            "entity_id": eid, "type": typ,
            "name": entities[eid]["name"] if eid else canon,
            "forms": forms,
            "mentions": len(ms),
            "locations": [{"paragraph_id": m["paragraph_id"], "start": m["start"], "end": m["end"]}
                          for m in sorted(ms, key=lambda m: (int(m["paragraph_id"][1:]), m["start"]))],
            "score": round(best, 4),
            "flags": flags,
        })
    out.sort(key=lambda e: (-e["mentions"], e["type"], e["name"]))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="report only, write nothing")
    ap.add_argument("--show", help="print one entity and the articles that name it")
    args = ap.parse_args()

    entities, aliases = load_registry()
    if args.show:
        print(json.dumps(entities.get(args.show), indent=1, ensure_ascii=False))
        for f in sorted(ARTICLES.glob("*.json")):
            doc = json.loads(f.read_text(encoding="utf-8"))
            for e in doc["entities"]:
                if e["entity_id"] == args.show:
                    print(f"  {doc['article_id']}: {e['mentions']} x {', '.join(e['forms'])}")
        return

    seed_places(entities)
    apply_identifiers(entities)
    ov = overrides()
    for old, new in ov[3].items():  # merges: the old id stays, as an alias
        if old in entities and new in entities:
            entities[new]["forms"] += [f for f in entities.pop(old)["forms"] if f not in entities[new]["forms"]]
            aliases[old] = new
    for eid, fields in ov[4].items():
        if eid in entities:
            entities[eid].update({k: v for k, v in fields.items() if k in ("name", "identifier")})
            entities[eid]["origin"] = "override"
    index = build_index(entities)

    results, seen = {}, Counter()
    for f in sorted(MENTIONS.glob("*.json")):
        doc = json.loads(f.read_text(encoding="utf-8"))
        texts = paragraph_texts(doc["source_text"])
        ents = resolve_article(doc, entities, index, ov, texts, aliases)
        results[doc["article_id"]] = {"article_id": doc["article_id"], "model": doc["model"]["run_name"],
                                      "paragraphs": doc["paragraphs"], "entities": ents}
        seen.update(e["entity_id"] for e in ents if e["entity_id"])

    # A surname-only person joins the one full-name person with that surname, wherever
    # in the corpus the full name appears; the order articles are read in does not matter.
    for eid in sorted(entities):
        ent = entities.get(eid)
        if not ent or ent["type"] != "person" or ent["origin"] != "model" or len(ent["name"].split()) > 1:
            continue
        full = [e for e, x in entities.items() if x["type"] == "person" and e != eid
                and len(x["name"].split()) > 1 and x["name"].split()[-1] == ent["name"]]
        if len(full) == 1:
            merge_into(entities, index, aliases, full[0], eid)

    # A merge late in the run must reach the articles resolved before it.
    seen = Counter()
    for r in results.values():
        for e in r["entities"]:
            while e["entity_id"] in aliases:
                e["entity_id"] = aliases[e["entity_id"]]
            if e["entity_id"]:
                e["name"] = entities[e["entity_id"]]["name"]
                seen[e["entity_id"]] += 1
        r["entities"].sort(key=lambda e: (-e["mentions"], e["type"], e["name"], e["entity_id"] or ""))
    for eid, ent in entities.items():
        ent["articles"] = seen.get(eid, 0)
    flags = Counter(fl for r in results.values() for e in r["entities"] for fl in e["flags"])
    used = sum(1 for e in entities.values() if e["articles"])
    by_type = Counter(entities[e]["type"] for e in seen)
    print(f"{len(results)} articles; {used} entities named ({dict(by_type)}); "
          f"{len(entities)} in the registry; flags {dict(flags)}")
    if args.check:
        return
    DATA.mkdir(parents=True, exist_ok=True)
    ARTICLES.mkdir(parents=True, exist_ok=True)
    reg = {"schema": SCHEMA, "aliases": dict(sorted(aliases.items())),
           "entities": dict(sorted(entities.items()))}
    REGISTRY.write_text(json.dumps(reg, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    for aid, r in results.items():
        (ARTICLES / f"{aid}.json").write_text(json.dumps(r, indent=1, ensure_ascii=False) + "\n",
                                              encoding="utf-8", newline="\n")
    print(REGISTRY)


if __name__ == "__main__":
    main()
