"""One results file for the write-up, built only from the score JSONs.

Recall comes first because it is the proposal's primary metric (a reviewer can
reject a wrong proposal but never sees a missed one): strict mention-level recall,
exact span and type, over all four types. Then precision and F1 at the same level,
the article-level F1 (the metadata view), recall per type, and the caveats that
belong next to the numbers. Every number is read from
internal/ner_metadata/scores/<run>/<set>.json; nothing is recomputed from predictions.

Writes internal/ner_metadata/scores/RESULTS.md (scores only, no article text).

Usage:
    .venv/Scripts/python.exe scripts/ner_metadata/results_table.py
"""

import json
import os
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import corpus  # noqa: E402

SCORES = os.path.join(corpus.ROOT, "internal", "ner_metadata", "scores")
OUT = os.path.join(SCORES, "RESULTS.md")

# (set, column label, what it holds out)
SETS = [("setser_test", "Setser", "in-author"), ("setser_source_test", "Setser src", "in-author"),
        ("gmn_test", "GMN", "author"), ("fishman_test", "Fishman", "author"),
        ("citadel_test", "Citadel", "author"), ("jwmason_test", "Mason", "author"),
        ("jwmason_source_test", "Mason src", "author"),
        ("bis_test", "BIS", "genre"), ("fed_test", "Fed", "genre")]
# (row label, runs; several runs = seeds, reported as mean (sd))
ROWS = [
    ("Word list (training vocabulary)", ["wordlist_train_vocabulary"]),
    ("spaCy en_core_web_trf, mapped", ["spacy_en_core_web_trf"]),
    ("GLiNER medium v2.1, zero-shot", ["gliner_medium_v2.1_zeroshot"]),
    ("Claude Opus 5.5, prompted", ["claude_opus_5_5_prompted"]),
    ("BERT A: FiNER-ORD", ["run_a_finer_ord_gpu"]),
    ("BERT B: + our articles", ["run_b_finer_ord_plus_ours_gpu"]),
    ("BERT C: + source posts (3 seeds)", ["run_c_plus_source_posts_gpu", "run_c_plus_source_posts_s1",
                                          "run_c_plus_source_posts_s2"]),
    ("EconBERTa A", ["run_a_finer_ord_econberta"]),
    ("EconBERTa B", ["run_b_finer_ord_plus_ours_econberta"]),
    ("EconBERTa C (3 seeds)", ["run_c_plus_source_posts_econberta", "run_c_plus_source_posts_econberta_s1",
                               "run_c_plus_source_posts_econberta_s2"]),
]
TYPES = ["person", "organization", "place", "source"]


def load(run, s):
    path = os.path.join(SCORES, run, f"{s}.json")
    return json.load(open(path, encoding="utf-8")) if os.path.exists(path) else None


def stat(run, s, level, typ, key):
    d = load(run, s)
    if not d:
        return None
    row = next(x for x in d[level]["all_types"] if x["type"] == typ)
    return row[key], row.get(key + "_ci")


def cell(runs, s, level, key, typ="all", ci=False):
    vals = [stat(r, s, level, typ, key) for r in runs]
    if any(v is None for v in vals):
        return "–"
    if len(vals) > 1:
        xs = [v[0] for v in vals]
        return "%.2f (%.2f)" % (st.mean(xs), st.stdev(xs))
    v, c = vals[0]
    return "%.2f [%.2f, %.2f]" % (v, *c) if ci and c else "%.2f" % v


def table(title, note, level, key, ci=False, typ="all"):
    head = "| | " + " | ".join(lab for _, lab, _ in SETS) + " |"
    sep = "|---|" + "---|" * len(SETS)
    lines = [f"## {title}", "", note, "", head, sep]
    for label, runs in ROWS:
        lines.append(f"| {label} | " + " | ".join(cell(runs, s, level, key, typ, ci) for s, _, _ in SETS) + " |")
    return lines + [""]


def gold_counts():
    head = "| | " + " | ".join(lab for _, lab, _ in SETS) + " |"
    lines = ["## The test sets", "", "Gold mentions (strict, all types) and articles per set; "
             "\"holds out\" is what the set is new in, relative to the training data.", "",
             head, "|---|" + "---|" * len(SETS)]
    d = {s: load("run_c_plus_source_posts_gpu", s) for s, _, _ in SETS}
    lines.append("| holds out | " + " | ".join(h for _, _, h in SETS) + " |")
    lines.append("| articles | " + " | ".join(str(len(d[s]["articles"])) for s, _, _ in SETS) + " |")
    lines.append("| paragraphs | " + " | ".join(str(d[s]["paragraphs"]) for s, _, _ in SETS) + " |")
    for t in TYPES + ["all"]:
        lines.append(f"| {t} mentions | " + " | ".join(
            str(next(x for x in d[s]["mention_level"]["all_types"] if x["type"] == t)["gold"])
            for s, _, _ in SETS) + " |")
    return lines + [""]


def per_type():
    lines = ["## Recall by type", "", "Strict mention-level recall per type, for spaCy, the "
             "strongest fine-tuned rows and Claude (seed rows: mean (sd)).", ""]
    pick = [r for r in ROWS if r[0].startswith(("spaCy", "BERT C", "EconBERTa C", "Claude"))]
    head = "| | | " + " | ".join(lab for _, lab, _ in SETS) + " |"
    lines += [head, "|---|---|" + "---|" * len(SETS)]
    for label, runs in pick:
        for t in TYPES:
            lines.append(f"| {label} | {t} | " + " | ".join(
                cell(runs, s, "mention_level", "recall", t) for s, _, _ in SETS) + " |")
    return lines + [""]


CAVEATS = """## Read these with the numbers

- **No gold set is free of Claude.** The two Setser sets were labelled from scratch by
  Isaac, then reconciled against an independent Claude labelling, most of whose
  suggestions he accepted. The other seven were labelled by Claude (Opus), compared with
  Sonnet, disagreements decided by Claude, and checked and accepted by Isaac. The Claude
  row is therefore scored partly against its own reading of the guideline, most of all on
  the seven Claude-labelled sets. Inter-annotator agreement (Sicheng's sample) is not yet
  measured.
- **Setser is not held out.** Runs B and C train on other Setser articles, and the word
  list's vocabulary comes from those training labels, which is why it scores well there
  and poorly elsewhere.
- **Source is the type every fine-tuned model fails on** (recall by type below). BERT A
  and EconBERTa A (FiNER-ORD only) have no source label at all, and are scored over all
  four types here.
- **Single runs move.** The same BERT run on CPU and on GPU differs by up to 0.08;
  seed-to-seed spread is 0.01 to 0.03 (the C rows). Differences smaller than that, or
  inside the bootstrap intervals, are not results.
- **Intervals** are a percentile bootstrap over articles (1,000 resamples). Sets have 3
  to 10 articles, so they are wide.
- spaCy's labels are mapped onto ours (PERSON, ORG, GPE/LOC/FAC, WORK_OF_ART), with a
  leading "the" and a possessive trimmed; GLiNER gets our four type names; neither was
  tuned on test scores. FinBERT was not run (uncased vocabulary); no CRF variants.
"""


def main():
    lines = ["# NER results", "",
             "Generated by `scripts/ner_metadata/results_table.py` from the score files; do not "
             "edit by hand. Models scored on all nine test sets; the BERT and EconBERTa rows "
             "were trained on the same Kaggle GPU.", ""]
    lines += gold_counts()
    lines += table("Recall (primary metric)",
                   "Strict mention-level recall: exact span and type, all four types. "
                   "[95% bootstrap interval over articles]; seed rows: mean (sd) over seeds 42, 1, 2.",
                   "mention_level", "recall", ci=True)
    lines += table("Precision", "Strict mention-level precision, all four types.",
                   "mention_level", "precision")
    lines += table("F1", "Strict mention-level F1, all four types.", "mention_level", "f1")
    lines += table("Article-level F1 (the metadata view)",
                   "Per article, the set of distinct (name, type) pairs: what an article's entity "
                   "list needs.", "article_level", "f1")
    lines += per_type()
    lines += [CAVEATS]
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines))
    print(OUT)


if __name__ == "__main__":
    main()
