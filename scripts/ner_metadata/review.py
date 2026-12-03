"""Review pass: compare an independent second labelling with the gold labels.

The second labelling lists, per paragraph, distinct entity strings with a type:
    {"id", "spans": [["<exact substring>", "<type>"], ...], "notes": [...]}
Each string is marked at every whole-word occurrence, longest strings first, never
inside an already marked span (span rule 3). `--skip "<id>|<string>|<n>"` leaves out
the n-th occurrence (from 1) where the second labeller noted it should not be marked.

Output is a worksheet of disagreements for the gold labeller to decide. Nothing here
changes a gold label: the person decides each item in doccano.

    missed?        in the second labelling only: a possible miss in gold
    extra?         in gold only: a possible misclick, or a miss by the second labeller
    type differs   same span, different type
    boundary       overlapping spans with different edges

Usage:
    .venv/Scripts/python.exe scripts/ner_metadata/review.py SECOND GOLD OUT.md \
        [--articles a1 a2 ...] [--skip "id|string|n" ...]
"""

import argparse
import collections
import json
import re


def records(path):
    with open(path, encoding="utf-8") as fh:
        return [json.loads(l) for l in fh if l.strip()]


def mark(text, strings, skip=()):
    """[(start, end, type)] for every whole-word occurrence, longest first,
    non-overlapping. skip: {(string, n)} occurrences to leave out."""
    taken, out = [False] * len(text), []
    for s, t in sorted(strings, key=lambda x: -len(x[0])):
        for n, m in enumerate(re.finditer(r"(?<!\w)" + re.escape(s) + r"(?!\w)", text), 1):
            if (s, n) in skip or any(taken[m.start():m.end()]):
                continue
            out.append((m.start(), m.end(), t))
            for k in range(m.start(), m.end()):
                taken[k] = True
    return sorted(out)


def compare(second, gold):
    """Rows (kind, span_or_spans) for one paragraph."""
    g = {(s, e): t for s, e, t in gold}
    c = {(s, e): t for s, e, t in second}
    rows, used_g, used_c = [], set(), set()
    for span in set(g) & set(c):
        used_g.add(span); used_c.add(span)
        rows.append(("agree" if g[span] == c[span] else "type differs", span, g[span], c[span]))
    for cs in sorted(set(c) - used_c):
        over = [gs for gs in g if gs not in used_g and gs[0] < cs[1] and cs[0] < gs[1]]
        if over:
            gs = over[0]
            used_g.add(gs); used_c.add(cs)
            rows.append(("boundary", (gs, cs), g[gs], c[cs]))
    for cs in sorted(set(c) - used_c):
        rows.append(("missed?", cs, None, c[cs]))
    for gs in sorted(set(g) - used_g):
        rows.append(("extra?", gs, g[gs], None))
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("second")
    ap.add_argument("gold")
    ap.add_argument("out")
    ap.add_argument("--articles", nargs="*")
    ap.add_argument("--skip", nargs="*", default=[])
    args = ap.parse_args()

    skip = collections.defaultdict(set)
    for item in args.skip:
        pid, s, n = item.split("|")
        skip[pid].add((s, int(n)))
    second = {r["id"]: r for r in records(args.second)}
    gold = {r["id"]: r for r in records(args.gold)}
    ids = [i for i in second if not args.articles or i.split("#")[0] in args.articles]

    tally = collections.Counter()
    items = []
    for pid in ids:
        text = gold[pid]["text"]
        cs = mark(text, second[pid]["spans"], skip[pid])
        for kind, span, gt, ct in compare(cs, gold[pid]["label"]):
            tally[kind] += 1
            if kind != "agree":
                items.append((pid, kind, span, gt, ct, text))

    def show(text, s, e, w=60):
        return (("…" if s > w else "") + text[max(0, s - w):s] + "**" + text[s:e] + "**"
                + text[e:e + w] + ("…" if e + w < len(text) else "")).replace("\n", " ")

    order = ["missed?", "extra?", "type differs", "boundary"]
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write(f"# Review worksheet\n\nSecond labelling: `{args.second}`  \n"
                 f"Gold: `{args.gold}`  \nParagraphs: {len(ids)}\n\n")
        fh.write("Tally: " + ", ".join(f"{k} {tally[k]}" for k in ["agree"] + order) + "\n\n")
        fh.write("Decide each item in doccano. Nothing here changes a label.\n")
        for kind in order:
            rows = [x for x in items if x[1] == kind]
            if not rows:
                continue
            fh.write(f"\n## {kind} ({len(rows)})\n\n")
            for n, (pid, _, span, gt, ct, text) in enumerate(rows, 1):
                if kind == "boundary":
                    (gs, ge), (cs_, ce) = span
                    fh.write(f"{n}. `{pid}` gold **{text[gs:ge]}** ({gt}) vs "
                             f"**{text[cs_:ce]}** ({ct}): {show(text, min(gs, cs_), max(ge, ce))}\n")
                else:
                    s, e = span
                    what = {"missed?": f"{ct}", "extra?": f"gold {gt}",
                            "type differs": f"gold {gt}, second {ct}"}[kind]
                    fh.write(f"{n}. `{pid}` **{text[s:e]}** ({what}): {show(text, s, e)}\n")
        notes = [(pid, n) for pid in ids for n in second[pid].get("notes", [])]
        if notes:
            fh.write(f"\n## Second labeller's notes ({len(notes)})\n\n")
            for pid, n in notes:
                fh.write(f"- `{pid}`: {n}\n")
    total_gold = tally["agree"] + tally["type differs"] + tally["boundary"] + tally["extra?"]
    print(dict(tally), f"| gold spans {total_gold}")
    print(args.out)


if __name__ == "__main__":
    main()
