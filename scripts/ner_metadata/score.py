"""Score predicted spans against the gold labels, at two levels.

  mention   strict span match: same start, end and type. The standard NER score,
            comparable with the FiNER-ORD numbers. Dominated by repeated names
            ("China" is a large share of the Setser gold set).
  article   the metadata view, and the main metric: per article, the set of distinct
            (name, type) pairs. A gold pair is found if the model predicts that exact
            name with that type at least once in the article. This is what an
            article's entity list needs (source record spec, section 6: names are
            approved into a list, then matched in the text deterministically).

Both are reported per type and overall, twice: over all four types, and over the
types the model can predict (its label set), so a model without `source` is neither
flattered nor punished for it silently. Intervals are a percentile bootstrap over
articles (1,000 resamples, seed 0); with few articles they are rough.

Errors are listed for reading: mention-level misses and false positives grouped by
string, each false positive classed as type (same span, other type), boundary
(overlaps a gold span) or spurious.

Usage:
    .venv/Scripts/python.exe scripts/ner_metadata/score.py GOLD PRED [--model MODEL_DIR]
Writes internal/ner_metadata/scores/<run>/<pred name>.{md,json}.
"""

import argparse
import collections
import json
import os
import random

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TYPES = ["person", "organization", "place", "source"]
B = 1000


def records(path):
    with open(path, encoding="utf-8") as fh:
        return {r["id"]: r for r in map(json.loads, fh) if r}


def prf(tp, n_pred, n_gold):
    p = tp / n_pred if n_pred else 0.0
    r = tp / n_gold if n_gold else 0.0
    return p, r, (2 * p * r / (p + r) if p + r else 0.0)


def counts(units, types):
    """units: {article: (gold_set, pred_set)} of tuples ending in type.
    Returns {type or 'all': (tp, n_pred, n_gold)} restricted to `types`."""
    out = collections.defaultdict(lambda: [0, 0, 0])
    for g, p in units.values():
        g = {x for x in g if x[-1] in types}
        p = {x for x in p if x[-1] in types}
        for key in list(types) + ["all"]:
            gk = g if key == "all" else {x for x in g if x[-1] == key}
            pk = p if key == "all" else {x for x in p if x[-1] == key}
            out[key][0] += len(gk & pk)
            out[key][1] += len(pk)
            out[key][2] += len(gk)
    return out


def bootstrap(units, types, key):
    arts = sorted(units)
    rng = random.Random(0)
    ps, rs, fs = [], [], []
    for _ in range(B):
        sample = [rng.choice(arts) for _ in arts]
        c = counts({i: units[a] for i, a in enumerate(sample)}, types)[key]
        p, r, f = prf(*c)
        ps.append(p); rs.append(r); fs.append(f)
    q = lambda xs: (sorted(xs)[int(0.025 * B)], sorted(xs)[int(0.975 * B) - 1])
    return q(ps), q(rs), q(fs)


def table(units, types):
    c = counts(units, types)
    rows = []
    for key in list(types) + ["all"]:
        tp, npred, ngold = c[key]
        p, r, f = prf(tp, npred, ngold)
        (pl, ph), (rl, rh), (fl, fh) = bootstrap(units, types, key)
        rows.append({"type": key, "gold": ngold, "pred": npred, "tp": tp,
                     "precision": p, "recall": r, "f1": f,
                     "precision_ci": [pl, ph], "recall_ci": [rl, rh], "f1_ci": [fl, fh]})
    return rows


def md_table(rows):
    s = "| type | gold | predicted | correct | precision | recall | F1 |\n|---|---|---|---|---|---|---|\n"
    for r in rows:
        fmt = lambda v, ci: f"{v:.3f} [{ci[0]:.2f}, {ci[1]:.2f}]"
        name = f"**{r['type']}**" if r["type"] == "all" else r["type"]
        s += (f"| {name} | {r['gold']} | {r['pred']} | {r['tp']} | {fmt(r['precision'], r['precision_ci'])} "
              f"| {fmt(r['recall'], r['recall_ci'])} | {fmt(r['f1'], r['f1_ci'])} |\n")
    return s


SOURCE_KINDS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "source_kinds.yaml")


def source_by_kind(article):
    """Article-level source recall split by kind (data, series, title), from the
    hand-maintained source_kinds.yaml. A gold source string not in that file is
    kind "unsorted". "mistyped" means the exact string was predicted with another
    type in that article."""
    import yaml
    with open(SOURCE_KINDS, encoding="utf-8") as fh:
        kinds = {s: k for k, strings in (yaml.safe_load(fh) or {}).items() for s in strings}
    out = collections.defaultdict(lambda: {"gold": 0, "found": 0, "mistyped": 0, "missed": 0})
    for art, (g, p) in article.items():
        pred = {(w, t) for _, w, t in p}
        for _, w, t in g:
            if t != "source":
                continue
            r = out[kinds.get(w, "unsorted")]
            r["gold"] += 1
            if (w, "source") in pred:
                r["found"] += 1
            elif any(pw == w for pw, _ in pred):
                r["mistyped"] += 1
            else:
                r["missed"] += 1
    order = ["data", "series", "title", "unsorted"]
    return {k: {**out[k], "recall": out[k]["found"] / out[k]["gold"]}
            for k in order if k in out}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("gold")
    ap.add_argument("pred")
    ap.add_argument("--model", help="model dir, for its label set (default: from predict.json)")
    args = ap.parse_args()

    gold, pred = records(args.gold), records(args.pred)
    ids = sorted(set(gold) & set(pred))
    missing = set(gold) - set(pred)
    if missing:
        raise SystemExit(f"{len(missing)} gold paragraphs have no prediction, e.g. {min(missing)}")
    for i in ids:
        if gold[i]["text"] != pred[i]["text"]:
            raise SystemExit(f"text differs for {i}: gold and predictions were built differently")

    meta_path = os.path.splitext(args.pred)[0] + ".predict.json"
    meta = json.load(open(meta_path, encoding="utf-8")) if os.path.exists(meta_path) else {}
    labels = meta.get("labels")
    if args.model:
        labels = list(json.load(open(os.path.join(args.model, "config.json")))["id2label"].values())
    model_types = [t for t in TYPES if labels and any(l.endswith("-" + t) for l in labels)] or TYPES

    mention, article = {}, {}
    fn, fp = collections.Counter(), collections.Counter()
    fp_kind = collections.Counter()
    for i in ids:
        art, text = i.split("#")[0], gold[i]["text"]
        g = {(i, s, e, t) for s, e, t in gold[i]["label"]}
        p = {(i, s, e, t) for s, e, t in pred[i]["label"]}
        mg, mp = mention.setdefault(art, (set(), set()))
        mg |= g; mp |= p
        ag, ap_ = article.setdefault(art, (set(), set()))
        ag |= {(art, text[s:e], t) for _, s, e, t in g}
        ap_ |= {(art, text[s:e], t) for _, s, e, t in p}
        for _, s, e, t in g - p:
            fn[(text[s:e], t)] += 1
        for _, s, e, t in p - g:
            if any(gs == s and ge == e for _, gs, ge, _ in g):
                kind = "type"
            elif any(gs < e and s < ge for _, gs, ge, _ in g):
                kind = "boundary"
            else:
                kind = "spurious"
            fp[(text[s:e], t, kind)] += 1
            fp_kind[kind] += 1

    art_fn = collections.Counter((w, t) for a, (g, p) in article.items() for (_, w, t) in g - p)
    art_fp = collections.Counter((w, t) for a, (g, p) in article.items() for (_, w, t) in p - g)
    by_kind = source_by_kind(article)

    result = {
        "gold": os.path.relpath(args.gold, ROOT), "pred": os.path.relpath(args.pred, ROOT),
        "model": meta.get("model"), "articles": sorted(mention), "paragraphs": len(ids),
        "model_types": model_types,
        "article_level": {"all_types": table(article, TYPES), "model_types": table(article, model_types)},
        "mention_level": {"all_types": table(mention, TYPES), "model_types": table(mention, model_types)},
        "mention_false_positive_kinds": dict(fp_kind),
        "source_by_kind": by_kind,
    }

    run = meta.get("run_name") or os.path.basename(os.path.dirname(args.pred))
    out_dir = os.path.join(ROOT, "internal", "ner_metadata", "scores", run)
    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(args.pred))[0]
    with open(os.path.join(out_dir, stem + ".json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2)

    lines = [f"# Scores: {run} on {stem}\n",
             f"Gold `{result['gold']}`, predictions `{result['pred']}`; {len(mention)} articles, "
             f"{len(ids)} paragraphs. Model types: {', '.join(model_types)}. Brackets: 95% "
             f"bootstrap interval over articles ({B} resamples), rough with this few.\n"]
    for level, name in (("article_level", "Article level (distinct name and type per article)"),
                        ("mention_level", "Mention level (strict spans)")):
        lines.append(f"\n## {name}\n")
        lines.append(f"\nOver the model's types:\n\n" + md_table(result[level]["model_types"]))
        if model_types != TYPES:
            lines.append(f"\nOver all four types (what the metadata needs):\n\n" + md_table(result[level]["all_types"]))
    if by_kind:
        lines.append("\n## Source by kind (article level; kinds from `source_kinds.yaml`)\n\n"
                     "Recall only: a prediction has no kind until it matches a gold source.\n\n"
                     "| kind | gold pairs | found as source | exact span, other type | missed | recall |\n"
                     "|---|---|---|---|---|---|\n")
        for kind, r in by_kind.items():
            lines.append(f"| {kind} | {r['gold']} | {r['found']} | {r['mistyped']} | {r['missed']} "
                         f"| {r['recall']:.3f} |\n")
    lines.append("\n## Article-level misses (gold names never found in their article)\n\n")
    lines += [f"- {w} ({t}){' ×%d articles' % n if n > 1 else ''}\n" for (w, t), n in sorted(art_fn.items(), key=lambda x: (x[0][1], -x[1], x[0][0]))]
    lines.append("\n## Article-level false positives (predicted names not in the article's gold list)\n\n")
    lines += [f"- {w} ({t}){' ×%d articles' % n if n > 1 else ''}\n" for (w, t), n in sorted(art_fp.items(), key=lambda x: (x[0][1], -x[1], x[0][0]))]
    lines.append(f"\n## Mention-level errors\n\nFalse positives by kind: {dict(fp_kind)}\n\n"
                 "Misses, most frequent first:\n\n")
    lines += [f"- {n} × {w} ({t})\n" for (w, t), n in fn.most_common()]
    lines.append("\nFalse positives, most frequent first:\n\n")
    lines += [f"- {n} × {w} ({t}, {k})\n" for (w, t, k), n in fp.most_common()]
    with open(os.path.join(out_dir, stem + ".md"), "w", encoding="utf-8") as fh:
        fh.writelines(lines)

    for level in ("article_level", "mention_level"):
        for scope in ("model_types", "all_types"):
            a = [r for r in result[level][scope] if r["type"] == "all"][0]
            print(f"{level:13s} {scope:11s} P {a['precision']:.3f}  R {a['recall']:.3f}  F1 {a['f1']:.3f}"
                  f"  (gold {a['gold']}, pred {a['pred']})")
    print(os.path.join(out_dir, stem + ".md"))


if __name__ == "__main__":
    main()
