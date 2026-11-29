"""Sort a model's test errors by cause, using the proposal's categories.

Every mention-level error (a gold span not predicted exactly, or a predicted span not
in the gold) gets an error kind and one cause. The kind comes from the spans:

  missed      gold span, nothing predicted over it
  type        same span, other type
  boundary    overlapping spans with different edges
  spurious    predicted span over no gold span

The cause comes from fixed rules over the strings, checked in this order; the first
that fits wins, so every error has exactly one cause:

  non-Latin script        the string has CJK or other non-Latin letters
  nested names            the error is a boundary error (one name inside another, or
                          a name cut short or run on)
  source or title         the gold or predicted type is source
  demonym                 a spurious capitalised adjective ending -an, -ian, -ese,
                          -ish, -ic or -i ("Chinese", "Keynesian")
  metonymy                place and organization swapped on a string that some gold
                          file labels as a place ("Beijing" for the government)
  acronym                 two or more capital letters, optionally with dots or &
  ambiguous institution   the string holds a word like Treasury, Fed, Board, Congress
  surname-only            a one-word name the gold labels person
  physical geography      a spurious place with a word like River, Mountain, Sea
  other                   none of the above

The rules are deliberately mechanical so the table can be checked; the CSV lists
every error with its cause, for reading. Proposal categories: metonymy, acronyms,
ambiguous institutions, nested names, demonyms, surname-only mentions. Non-Latin
script, source or title, and physical geography are added from what the test sets
showed.

Usage:
    .venv/Scripts/python.exe scripts/ner_metadata/error_analysis.py --model run_c_plus_source_posts
"""

import argparse
import collections
import csv
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import corpus  # noqa: E402

N = os.path.join(corpus.ROOT, "internal", "ner_metadata")
SETS = [("setser_test", "setser_test_isaac"), ("setser_source_test", "setser_source_test_isaac"),
        ("gmn_test", "gmn_test_reviewed"), ("fishman_test", "fishman_test_reviewed"),
        ("citadel_test", "citadel_test_reviewed"), ("jwmason_test", "jwmason_test_reviewed"),
        ("jwmason_source_test", "jwmason_source_test_reviewed"),
        ("bis_test", "bis_test_reviewed"), ("fed_test", "fed_test_reviewed")]
CAUSES = ["non-Latin script", "nested names", "source or title", "demonym", "metonymy", "acronym",
          "ambiguous institution", "surname-only", "physical geography", "other"]
KINDS = ["missed", "type", "boundary", "spurious"]

NON_LATIN = re.compile(r"[^\x00-ɏ -⁯₠-⃏℀-⅏\s]")
DEMONYM = re.compile(r"^[A-Z][a-z]+(an|ian|ean|ese|ish|ic|i)s?$")
ACRONYM = re.compile(r"^(?:[A-Z]\.?){2,}(?:&[A-Z]+)?$|^[A-Z]+&[A-Z]+$")
AMBIGUOUS = re.compile(r"\b(Treasury|Fed|Board|Bank|Congress|Commission|Ministry|Department|Council|"
                       r"Government|Administration|Senate|House|Exchequer|Reserve)\b")
GEOGRAPHY = re.compile(r"\b(River|Mountains?|Mount|Sea|Ocean|Bay|Gulf|Lake|Valley|Plateau|Glacier|"
                       r"Himalayas?|Basin|Strait|Desert|Island|Peninsula)\b")


def records(path):
    return {r["id"]: r for r in map(json.loads, open(path, encoding="utf-8"))}


def gold_places():
    """Every string labelled place in any gold file (training or test)."""
    out = set()
    for f in glob.glob(os.path.join(N, "gold", "*.jsonl")):
        for r in map(json.loads, open(f, encoding="utf-8")):
            out |= {r["text"][s:e] for s, e, t in r["label"] if t == "place"}
    return out


def cause(kind, string, gtype, ptype, places):
    if NON_LATIN.search(string):
        return "non-Latin script"
    if kind == "boundary":
        return "nested names"
    if "source" in (gtype, ptype):
        return "source or title"
    if kind == "spurious" and DEMONYM.match(string):
        return "demonym"
    if {gtype, ptype} == {"place", "organization"} and string in places:
        return "metonymy"
    if ACRONYM.match(string):
        return "acronym"
    if AMBIGUOUS.search(string):
        return "ambiguous institution"
    if gtype == "person" and len(string.split()) == 1:
        return "surname-only"
    if ptype == "place" and kind == "spurious" and GEOGRAPHY.search(string):
        return "physical geography"
    return "other"


def errors(gold, pred, places):
    out = []
    for pid, g in gold.items():
        text = g["text"]
        G = {(s, e): t for s, e, t in g["label"]}
        P = {(s, e): t for s, e, t in pred[pid]["label"]}
        for (s, e), t in G.items():
            if P.get((s, e)) == t:
                continue
            if (s, e) in P:
                out.append((pid, "type", text[s:e], t, P[(s, e)]))
            elif any(ps < e and s < pe for ps, pe in P):
                pass                    # counted once, from the prediction side below
            else:
                out.append((pid, "missed", text[s:e], t, ""))
        for (s, e), t in P.items():
            if G.get((s, e)) == t or (s, e) in G:
                continue                # correct, or already counted as a type error
            over = [(gs, ge) for gs, ge in G if gs < e and s < ge]
            if over:
                gs, ge = over[0]
                out.append((pid, "boundary", text[s:e] + "  |gold: " + text[gs:ge], G[(gs, ge)], t))
            else:
                out.append((pid, "spurious", text[s:e], "", t))
    return [(pid, k, st, gt, pt, cause(k, st.split("  |gold: ")[0], gt, pt, places))
            for pid, k, st, gt, pt in out]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--model", default="run_c_plus_source_posts")
    args = ap.parse_args()
    places = gold_places()
    out_dir = os.path.join(N, "errors", args.model)
    os.makedirs(out_dir, exist_ok=True)
    table = collections.defaultdict(collections.Counter)
    rows = []
    for stem, gname in SETS:
        pred_path = os.path.join(N, "predictions", args.model, f"{stem}.jsonl")
        if not os.path.exists(pred_path):
            continue
        for e in errors(records(os.path.join(N, "gold", f"{gname}.jsonl")), records(pred_path), places):
            table[stem][e[5]] += 1
            table["all"][e[5]] += 1
            table["kind:" + e[1]][e[5]] += 1
            rows.append((stem, *e))
    with open(os.path.join(out_dir, "errors.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["set", "paragraph", "kind", "string", "gold_type", "pred_type", "cause"])
        w.writerows(rows)
    cols = [s for s, _ in SETS if s in table] + ["all"]
    lines = [f"# Errors by cause: {args.model}\n\n",
             "Mention level. One cause per error, from the fixed rules in error_analysis.py.\n\n",
             "| cause | " + " | ".join(cols) + " |\n", "|---|" + "---|" * len(cols) + "\n"]
    for c in CAUSES:
        lines.append(f"| {c} | " + " | ".join(str(table[s][c]) for s in cols) + " |\n")
    lines.append("| **total** | " + " | ".join(str(sum(table[s].values())) for s in cols) + " |\n")
    lines.append("\n| cause | " + " | ".join(KINDS) + " |\n|---|" + "---|" * len(KINDS) + "\n")
    for c in CAUSES:
        lines.append(f"| {c} | " + " | ".join(str(table['kind:' + k][c]) for k in KINDS) + " |\n")
    lines.append("\n## Most frequent strings per cause\n\n")
    for c in CAUSES:
        top = collections.Counter(r[3] for r in rows if r[6] == c).most_common(8)
        if top:
            lines.append(f"- **{c}**: " + "; ".join(f"{s} ×{n}" if n > 1 else s for s, n in top) + "\n")
    open(os.path.join(out_dir, "errors.md"), "w", encoding="utf-8").writelines(lines)
    print("".join(lines[2:2 + len(CAUSES) + 3]))
    print(os.path.join(out_dir, "errors.md"))


if __name__ == "__main__":
    main()
