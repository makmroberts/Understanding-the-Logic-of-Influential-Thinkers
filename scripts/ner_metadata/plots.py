"""Figures for the write-up, from the training logs and the score files only.

  training.png   training loss and validation F1 by epoch, runs A, B, C, BERT against
                 EconBERTa (the Kaggle GPU runs; run C with seeds 42, 1, 2)
  recall.png     strict mention-level recall on the nine test sets: BERT C and
                 EconBERTa C as seed mean with the seed range, spaCy and Claude as
                 reference points
  by_type.png    strict recall by entity type, pooled over the nine test sets

  slides/        the same results drawn for a 16:9 slide, with precision beside recall:
                 recall.png, precision.png, recall_precision.png, by_type.png,
                 training.png. Large type, no chart title (the slide carries it),
                 BERT C and EconBERTa C as the mean of three seeds everywhere.

Losses come from the Trainer lines in models_kaggle/models/*.log (every 50 steps;
the validation evaluation once per epoch). Run A validates on FiNER-ORD, B and C on
our training batch 1, so A's validation F1 is not comparable with theirs.

Writes internal/ner_metadata/figures/*.png. Colours: the dataviz reference palette's
first two categorical slots (blue, orange), validated all-pairs; references in grey.

Usage:
    .venv/Scripts/python.exe scripts/ner_metadata/plots.py
"""

import ast
import json
import os
import re
import statistics as st
import sys

import matplotlib
import matplotlib.transforms

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import corpus  # noqa: E402
import results_table  # noqa: E402

N = os.path.join(corpus.ROOT, "internal", "ner_metadata")
LOGS = os.path.join(N, "models_kaggle", "models")
SCORES = os.path.join(N, "scores")
OUT = os.path.join(N, "figures")

INK, MUTED, GRID = "#191919", "#666666", "#e6e6e6"
COLOR = {"bert": "#257de0", "econberta": "#f47230"}
NAME = {"bert": "BERT", "econberta": "EconBERTa"}
REF = {"spacy_en_core_web_trf": ("spaCy", "#8c8c8c", "s"),
       "claude_opus_5_5_prompted": ("Claude", "#4d4d4d", "D")}
SEEDS = {"bert": ["run_c_plus_source_posts_gpu", "run_c_plus_source_posts_s1", "run_c_plus_source_posts_s2"],
         "econberta": ["run_c_plus_source_posts_econberta", "run_c_plus_source_posts_econberta_s1",
                       "run_c_plus_source_posts_econberta_s2"]}
DICT_RE = re.compile(r"\{'(?:loss|eval_loss)'[^{}]*\}")

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 9, "axes.edgecolor": MUTED, "axes.labelcolor": INK,
    "xtick.color": MUTED, "ytick.color": MUTED, "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6, "axes.axisbelow": True,
    "figure.dpi": 150, "savefig.bbox": "tight", "legend.frameon": False,
})


def read_log(path):
    """(train [(epoch, loss)], eval [(epoch, loss, f1)]) from a Trainer log."""
    train, evals = [], []
    text = open(path, encoding="utf-8", errors="replace").read()
    for m in DICT_RE.finditer(text):
        d = ast.literal_eval(m.group())
        if "loss" in d:
            train.append((float(d["epoch"]), float(d["loss"])))
        else:
            evals.append((float(d["epoch"]), float(d["eval_loss"]), float(d["eval_f1"])))
    return train, evals


def log_name(run, base, seed):
    return f"run_{run}_{base}" + (f"_s{seed}" if seed else "") + ".log"


def training():
    fig, axes = plt.subplots(2, 3, figsize=(9.6, 5.4), sharex=True)
    for col, run in enumerate("abc"):
        top, bottom = axes[0, col], axes[1, col]
        for base in ("bert", "econberta"):
            for seed in ([None, 1, 2] if run == "c" else [None]):
                path = os.path.join(LOGS, log_name(run, base, seed))
                if not os.path.exists(path):
                    continue
                train, evals = read_log(path)
                main = seed is None
                kw = dict(color=COLOR[base], lw=2 if main else 1, alpha=1 if main else 0.45)
                top.plot(*zip(*train), **kw)
                ep, _, f1 = zip(*evals)
                bottom.plot(ep, f1, marker="o", ms=4 if main else 3, **kw)
                if main:
                    best = max(range(len(f1)), key=f1.__getitem__)
                    bottom.plot(ep[best], f1[best], marker="o", ms=8, mfc="none",
                                mec=COLOR[base], mew=1.5)
        top.set_title({"a": "Run A: FiNER-ORD", "b": "Run B: + our articles",
                       "c": "Run C: + source posts"}[run], color=INK, fontsize=10, loc="left")
        bottom.set_xlabel("epoch")
        bottom.set_xticks([1, 2, 3])
    axes[0, 0].set_ylabel("training loss")
    axes[1, 0].set_ylabel("validation F1 (strict, seqeval)")
    for ax in axes[1, 1:]:
        ax.set_ylim(0.90, 1.0)
    axes[1, 0].set_ylim(0.70, 0.90)   # own scale: validates on FiNER-ORD, not our batch 1
    axes[1, 0].text(0.97, 0.05, "own scale: validates on\nFiNER-ORD, not comparable",
                    transform=axes[1, 0].transAxes, color=MUTED, fontsize=8, ha="right")
    # direct labels on the run C panel, plus a legend for the faint seed lines
    for base, y in (("bert", 0.62), ("econberta", 0.48)):
        axes[0, 2].text(0.98, y, NAME[base], color=INK, ha="right", transform=axes[0, 2].transAxes,
                        fontsize=9, bbox=dict(boxstyle="round,pad=0.2", fc="white", ec=COLOR[base], lw=1.2))
    fig.text(0.01, -0.02, "Thick line: seed 42. Thin lines (run C): seeds 1 and 2. Ring: best epoch by "
             "validation F1, the checkpoint kept. Kaggle T4 GPU runs.", color=MUTED, fontsize=8)
    fig.suptitle("Training loss and validation F1 by epoch", x=0.01, ha="left", color=INK, fontsize=12)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, "training.png"))
    plt.close(fig)


def recall_of(run, s, typ="all"):
    path = os.path.join(SCORES, run, f"{s}.json")
    if not os.path.exists(path):
        return None
    d = json.load(open(path, encoding="utf-8"))
    return next(x for x in d["mention_level"]["all_types"] if x["type"] == typ)


def recall():
    sets = results_table.SETS
    fig, ax = plt.subplots(figsize=(7.2, 4.6))
    ys = list(range(len(sets)))[::-1]
    for (s, label, _), y in zip(sets, ys):
        for base, dy in (("bert", 0.13), ("econberta", -0.13)):
            v = [recall_of(r, s)["recall"] for r in SEEDS[base]]
            ax.plot([min(v), max(v)], [y + dy] * 2, color=COLOR[base], lw=2, solid_capstyle="round")
            ax.plot(st.mean(v), y + dy, "o", color=COLOR[base], ms=7, mec="white", mew=1.5)
        for run, (lab, col, mk) in REF.items():
            r = recall_of(run, s)
            if r:
                ax.plot(r["recall"], y, mk, color=col, ms=5, mfc="none", mew=1.2)
    ax.set_yticks(ys)
    ax.set_yticklabels([lab + ("  (same author)" if hold == "in-author" else f"  (new {hold})")
                        for _, lab, hold in sets])
    ax.set_xlabel("strict mention-level recall, all four types")
    ax.set_xlim(0.65, 1.01)
    ax.grid(axis="y", visible=False)
    handles = [plt.Line2D([], [], color=COLOR["bert"], marker="o", lw=2, label="BERT C (3 seeds)"),
               plt.Line2D([], [], color=COLOR["econberta"], marker="o", lw=2, label="EconBERTa C (3 seeds)")]
    handles += [plt.Line2D([], [], color=c, marker=m, ls="", mfc="none", label=l) for l, c, m in REF.values()]
    ax.legend(handles=handles, loc="lower left", bbox_to_anchor=(0, 1.0), ncol=4, fontsize=8,
              handletextpad=0.4, columnspacing=1.2)
    fig.text(0.01, -0.03, "Dot: mean over seeds 42, 1, 2; bar: seed range. Claude's gold-set advantage is "
             "inflated (every gold set has a Claude pass).", color=MUTED, fontsize=8)
    fig.suptitle("Recall on the nine test sets", x=0.01, y=1.04, ha="left", color=INK, fontsize=12)
    fig.savefig(os.path.join(OUT, "recall.png"))
    plt.close(fig)


def by_type():
    types = ["person", "organization", "place", "source"]
    rows = [("BERT C", SEEDS["bert"][0], COLOR["bert"]), ("EconBERTa C", SEEDS["econberta"][0], COLOR["econberta"]),
            ("spaCy", "spacy_en_core_web_trf", "#8c8c8c")]
    fig, ax = plt.subplots(figsize=(7.2, 3.4))
    width = 0.26
    for k, (label, run, col) in enumerate(rows):
        vals = []
        for t in types:
            tp = gold = 0
            for s, _, _ in results_table.SETS:
                r = recall_of(run, s, t)
                tp, gold = tp + r["tp"], gold + r["gold"]
            vals.append(tp / gold if gold else 0)
        xs = [i + (k - 1) * (width + 0.02) for i in range(len(types))]
        bars = ax.bar(xs, vals, width, color=col, label=label, edgecolor="white", linewidth=1)
        for x, v in zip(xs, vals):
            ax.text(x, v + 0.015, f"{v:.2f}", ha="center", fontsize=7, color=INK)
    gold_n = [sum(recall_of(SEEDS["bert"][0], s, t)["gold"] for s, _, _ in results_table.SETS) for t in types]
    ax.set_xticks(range(len(types)))
    ax.set_xticklabels([f"{t}\n({n} mentions)" for t, n in zip(types, gold_n)])
    ax.set_ylim(0, 1.0)
    ax.set_ylabel("strict recall, pooled")
    ax.grid(axis="x", visible=False)
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.04), fontsize=8, ncol=3)
    fig.suptitle("Recall by type, pooled over the nine test sets (seed 42)", x=0.01, y=1.08,
                 ha="left", color=INK, fontsize=12)
    fig.savefig(os.path.join(OUT, "by_type.png"))
    plt.close(fig)


# ------------------------------------------------------------------ slides ---

SLIDES = os.path.join(OUT, "slides")
SLIDE_RC = {"font.size": 15, "axes.labelsize": 15, "xtick.labelsize": 14, "ytick.labelsize": 15,
            "legend.fontsize": 14, "axes.titlesize": 16, "figure.dpi": 150, "lines.linewidth": 2.5}
METRIC = {"recall": "Recall", "precision": "Precision"}


def score_of(run, s, metric, typ="all"):
    r = recall_of(run, s, typ)
    return None if r is None else r[metric]


def seed_values(base, s, metric):
    return [score_of(r, s, metric) for r in SEEDS[base]]


def slide_legend(ax, y=1.02):
    handles = [plt.Line2D([], [], color=COLOR["bert"], marker="o", lw=3, ms=10, label="BERT C"),
               plt.Line2D([], [], color=COLOR["econberta"], marker="o", lw=3, ms=10, label="EconBERTa C (served)")]
    handles += [plt.Line2D([], [], color=c, marker=m, ls="", mfc="none", mew=2, ms=10, label=l)
                for l, c, m in REF.values()]
    ax.legend(handles=handles, loc="lower left", bbox_to_anchor=(0, y), ncol=4,
              handletextpad=0.4, columnspacing=1.6)


def dot_panel(ax, metric, labels=True):
    sets = results_table.SETS
    ys = list(range(len(sets)))[::-1]
    for (s, _, _), y in zip(sets, ys):
        for base, dy in (("bert", 0.15), ("econberta", -0.15)):
            v = seed_values(base, s, metric)
            ax.plot([min(v), max(v)], [y + dy] * 2, color=COLOR[base], lw=3, solid_capstyle="round")
            ax.plot(st.mean(v), y + dy, "o", color=COLOR[base], ms=11, mec="white", mew=2)
        for run, (_, col, mk) in REF.items():
            v = score_of(run, s, metric)
            if v is not None:
                ax.plot(v, y, mk, color=col, ms=9, mfc="white", mew=2)
    # bands: same author / new author / new genre
    groups = {}
    for (_, _, hold), y in zip(sets, ys):
        groups.setdefault(hold, []).append(y)
    for k, (hold, yy) in enumerate(groups.items()):
        if k % 2 == 0:
            ax.axhspan(min(yy) - 0.5, max(yy) + 0.5, color="#f4f4f4", zorder=0, lw=0)
    ax.set_yticks(ys)
    ax.set_yticklabels([lab for _, lab, _ in sets])
    ax.tick_params(axis="y", labelleft=labels)
    ax.set_ylim(-0.6, len(sets) - 0.4)
    ax.set_xlim(0.6, 1.015)
    ax.set_xticks([0.6, 0.7, 0.8, 0.9, 1.0])
    ax.grid(axis="y", visible=False)
    ax.tick_params(axis="y", length=0)
    ax.set_xlabel(f"{METRIC[metric]} (strict, exact span and type)")
    return groups, ys


def group_labels(fig, ax, groups):
    names = {"in-author": "same author\nas training", "author": "new authors", "genre": "new genre\n(speeches)"}
    for hold, yy in groups.items():
        shift = matplotlib.transforms.ScaledTranslation(-1.45, 0, fig.dpi_scale_trans)
        ax.text(0, (min(yy) + max(yy)) / 2, names[hold], transform=ax.get_yaxis_transform() + shift,
                ha="right", va="center", color=MUTED, fontsize=13)


DOT_NOTE = ("Dot: mean of three seeds; line: range over seeds. Every gold set had a Claude pass before "
            "human review, which flatters Claude.")


def slide_dots(metric):
    fig, ax = plt.subplots(figsize=(11.5, 6.2))
    groups, _ = dot_panel(ax, metric)
    group_labels(fig, ax, groups)
    slide_legend(ax)
    fig.text(0.5, -0.06, DOT_NOTE, ha="center", color=MUTED, fontsize=12, transform=fig.transFigure)
    fig.savefig(os.path.join(SLIDES, f"{metric}.png"))
    plt.close(fig)


def slide_recall_precision():
    fig, (a, b) = plt.subplots(1, 2, figsize=(13.33, 6.4), sharey=True)
    groups, _ = dot_panel(a, "recall")
    dot_panel(b, "precision", labels=False)
    group_labels(fig, a, groups)
    a.set_title("Recall: how many names it finds", loc="left", color=INK)
    b.set_title("Precision: how many of its names are right", loc="left", color=INK)
    slide_legend(a, y=1.09)
    fig.subplots_adjust(wspace=0.08)
    fig.text(0.5, -0.04, DOT_NOTE, ha="center", color=MUTED, fontsize=12)
    fig.savefig(os.path.join(SLIDES, "recall_precision.png"))
    plt.close(fig)


def pooled(runs, typ, metric):
    """Pooled over the nine sets, then averaged over the given runs (seeds)."""
    vals = []
    for run in runs:
        tp = gold = pred = 0
        for s, _, _ in results_table.SETS:
            r = recall_of(run, s, typ)
            tp, gold, pred = tp + r["tp"], gold + r["gold"], pred + r["pred"]
        den = gold if metric == "recall" else pred
        vals.append(tp / den if den else None)
    vals = [v for v in vals if v is not None]
    return st.mean(vals) if vals else None


def slide_by_type():
    types = ["person", "organization", "place", "source"]
    rows = [("BERT C", SEEDS["bert"], COLOR["bert"]), ("EconBERTa C (served)", SEEDS["econberta"], COLOR["econberta"]),
            ("spaCy", ["spacy_en_core_web_trf"], "#8c8c8c")]
    gold_n = [sum(recall_of(SEEDS["bert"][0], s, t)["gold"] for s, _, _ in results_table.SETS) for t in types]
    fig, axes = plt.subplots(1, 2, figsize=(13.33, 6.0), sharey=True)
    width = 0.27
    for ax, metric in zip(axes, ("recall", "precision")):
        for k, (label, runs, col) in enumerate(rows):
            xs = [i + (k - 1) * (width + 0.02) for i in range(len(types))]
            for x, t in zip(xs, types):
                v = pooled(runs, t, metric)
                if v is None:
                    ax.text(x, 0.02, "n/a", ha="center", va="bottom", fontsize=11, color=MUTED)
                    continue
                ax.bar(x, v, width, color=col, label=label if t == types[0] else None,
                       edgecolor="white", linewidth=2)
                ax.text(x, v + 0.015, f"{v:.2f}".lstrip("0"), ha="center", fontsize=12, color=INK)
        ax.set_xticks(range(len(types)))
        ax.set_xticklabels([f"{t}\n({n})" for t, n in zip(types, gold_n)])
        ax.set_ylim(0, 1.08)
        ax.set_yticks([0, 0.25, 0.5, 0.75, 1.0])
        ax.grid(axis="x", visible=False)
        ax.set_title(METRIC[metric], loc="left", color=INK)
    axes[0].set_ylabel("pooled over the nine test sets")
    axes[0].legend(loc="lower left", bbox_to_anchor=(0, 1.08), ncol=3)
    fig.text(0.5, -0.04, "(n) = gold mentions. Source names are left to the citation step; "
             "the fine-tuned models almost never predict one (n/a: no predictions).", ha="center", color=MUTED, fontsize=12)
    fig.subplots_adjust(wspace=0.06)
    fig.savefig(os.path.join(SLIDES, "by_type.png"))
    plt.close(fig)


def slide_training():
    fig, axes = plt.subplots(1, 3, figsize=(13.33, 5.6))
    for ax, run in zip(axes, "abc"):
        for base in ("bert", "econberta"):
            for seed in ([None, 1, 2] if run == "c" else [None]):
                path = os.path.join(LOGS, log_name(run, base, seed))
                if not os.path.exists(path):
                    continue
                ep, _, f1 = zip(*read_log(path)[1])
                main = seed is None
                ax.plot(ep, f1, marker="o", ms=9 if main else 6, color=COLOR[base],
                        lw=3 if main else 1.5, alpha=1 if main else 0.45)
        ax.set_title({"a": "A: FiNER-ORD only", "b": "B: + our articles",
                      "c": "C: + source posts"}[run], loc="left", color=INK)
        ax.set_xticks([1, 2, 3])
        ax.set_xlim(0.8, 3.2)
        ax.set_xlabel("epoch")
    axes[0].set_ylim(0.70, 0.90)
    for ax in axes[1:]:
        ax.set_ylim(0.92, 0.98)
    axes[0].set_ylabel("validation F1 (strict)")
    axes[0].text(0.97, 0.05, "validated on FiNER-ORD:\nown scale", transform=axes[0].transAxes,
                 color=MUTED, fontsize=12, ha="right")
    axes[1].text(0.97, 0.05, "B and C: validated\non our articles", transform=axes[1].transAxes,
                 color=MUTED, fontsize=12, ha="right")
    handles = [plt.Line2D([], [], color=COLOR["bert"], marker="o", lw=3, ms=9, label="BERT"),
               plt.Line2D([], [], color=COLOR["econberta"], marker="o", lw=3, ms=9, label="EconBERTa"),
               plt.Line2D([], [], color=MUTED, marker="o", lw=1.5, ms=6, alpha=0.6, label="other seeds (run C)")]
    axes[0].legend(handles=handles, loc="lower left", bbox_to_anchor=(0, 1.1), ncol=3)
    fig.subplots_adjust(wspace=0.22)
    fig.savefig(os.path.join(SLIDES, "training.png"))
    plt.close(fig)


def slides():
    os.makedirs(SLIDES, exist_ok=True)
    with plt.rc_context(SLIDE_RC):
        slide_dots("recall")
        slide_dots("precision")
        slide_recall_precision()
        slide_by_type()
        slide_training()


def main():
    os.makedirs(OUT, exist_ok=True)
    training()
    recall()
    by_type()
    slides()
    print(OUT)


if __name__ == "__main__":
    main()
