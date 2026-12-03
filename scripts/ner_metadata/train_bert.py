import argparse
import collections
import importlib.metadata
import json
import os

import numpy as np
import pandas as pd
from datasets import Dataset
from seqeval.metrics import (
    classification_report,
    f1_score,
    precision_score,
    recall_score,
)
from seqeval.scheme import IOB2
from transformers import (
    AutoModelForTokenClassification,
    AutoTokenizer,
    DataCollatorForTokenClassification,
    Trainer,
    TrainingArguments,
    set_seed,
)

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA = os.path.join(ROOT, "internal", "ner_metadata", "text", "finer-ord")

RUN_NAME = "run_a_finer_ord"
OUT = os.path.join(ROOT, "internal", "ner_metadata", "models", RUN_NAME)

# --- training settings ---
MODEL_NAME = "bert-base-cased"  # cased: capitalisation is most of the signal for names
SEED = 42
EPOCHS = 3
LR = 3e-5
BATCH = 16
MAX_LEN = 128  # in subword tokens; FiNER-ORD sentences are short

# --- labels ---
# Our four types. Run A uses only the first three, because FiNER-ORD has no `source`.
# Run B adds "source".
TYPES = ["person", "organization", "place"]

LABELS = ["O"] + [f"{p}-{t}" for t in TYPES for p in ("B", "I")]
# -> ['O', 'B-person', 'I-person', 'B-organization', 'I-organization', 'B-place', 'I-place']
LABEL2ID = {l: i for i, l in enumerate(LABELS)}
ID2LABEL = {i: l for l, i in LABEL2ID.items()}

# FiNER-ORD's integer labels -> our tag strings, applied once on load
FINER_TO_OURS = {
    0: "O",
    1: "B-person",
    2: "I-person",
    3: "B-place",
    4: "I-place",
    5: "B-organization",
    6: "I-organization",
}


# --- run B: FiNER-ORD (masked) plus our own checked articles, with `source` ---
# Our data is doccano-shaped JSONL (doccano_pull.py): paragraph text + char spans.
# Validation is our own training batch 1, not FiNER-ORD's validation split, because
# model selection should follow our guideline (and FiNER-ORD has no source).
GOLD = os.path.join(ROOT, "internal", "ner_metadata", "gold")
RUN_B_TRAIN = ["setser_train2_isaac.jsonl", "gmn_train_isaac.jsonl"]
RUN_B_VALIDATION = ["setser_train1_isaac.jsonl"]
# run C: run B plus the training half of the source-rich posts (same validation)
RUN_C_TRAIN = RUN_B_TRAIN + ["setser_source_train_isaac.jsonl"]
OUR_MAX_WORDS = 60  # our paragraphs are cut at sentence ends into pieces this long


# Base encoders. "bert" is the default and keeps the original run names. Others get
# their key appended to the run name, so their models never overwrite the BERT ones.
# EconBERTa (Lasri et al. 2023): DeBERTa-v2, ELECTRA-pretrained on 1.5M economics papers.
BASES = {"bert": "bert-base-cased", "econberta": "worldbank/econberta"}


def configure(run, base="bert", seed=None):
    """Set the run's name, base encoder, seed and label set. Run A on BERT with seed 42
    is the default and is unchanged. Another seed is appended as _s<seed>, so repeat
    runs never overwrite the seed-42 models."""
    global RUN_NAME, OUT, TYPES, LABELS, LABEL2ID, ID2LABEL, MODEL_NAME, SEED
    MODEL_NAME = BASES[base]
    if run in ("b", "c"):
        RUN_NAME = {"b": "run_b_finer_ord_plus_ours", "c": "run_c_plus_source_posts"}[run]
        TYPES = ["person", "organization", "place", "source"]
    if base != "bert":
        RUN_NAME = f"{RUN_NAME}_{base}"
    if seed is not None and seed != SEED:
        SEED = seed
        RUN_NAME = f"{RUN_NAME}_s{seed}"
    OUT = os.path.join(ROOT, "internal", "ner_metadata", "models", RUN_NAME)
    LABELS = ["O"] + [f"{p}-{t}" for t in TYPES for p in ("B", "I")]
    LABEL2ID = {l: i for i, l in enumerate(LABELS)}
    ID2LABEL = {i: l for l, i in LABEL2ID.items()}


def load_ours(names):
    """Our labelled paragraphs -> sentences of (tokens, tags), split into words the
    way predict.py splits them (so training and prediction see the same words), then
    cut at sentence ends into pieces of at most OUR_MAX_WORDS words, never inside a
    span. Returns (sentences, report)."""
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import predict

    sentences, report = [], collections.Counter()
    for name in names:
        with open(os.path.join(GOLD, name), encoding="utf-8") as fh:
            recs = [json.loads(l) for l in fh if l.strip()]
        for r in recs:
            ws = predict.words(r["text"])
            tags = ["O"] * len(ws)
            for s, e, t in sorted(r["label"]):
                idx = [k for k, (_, a, b) in enumerate(ws) if a < e and s < b]
                if not idx:
                    report["span_with_no_word"] += 1
                    continue
                if ws[idx[0]][1] != s or ws[idx[-1]][2] != e:
                    report["span_edge_inside_a_word"] += 1
                if any(tags[k] != "O" for k in idx):
                    report["overlapping_span_dropped"] += 1
                    continue
                tags[idx[0]] = "B-" + t
                for k in idx[1:]:
                    tags[k] = "I-" + t
                report["spans_" + t] += 1
            report["paragraphs"] += 1
            # cut into pieces: end at a sentence end once long enough, or hard-cut
            start, n = 0, 0
            while start < len(ws):
                end = min(start + OUR_MAX_WORDS, len(ws))
                if end < len(ws):
                    ends = [k + 1 for k in range(start, end) if ws[k][0] in (".", "?", "!")]
                    if ends:
                        end = ends[-1]
                    while end > start + 1 and tags[end].startswith("I-"):
                        end -= 1  # never cut inside a span
                sentences.append({"doc": r["id"], "sent": n,
                                  "tokens": [w for w, _, _ in ws[start:end]],
                                  "tags": tags[start:end]})
                start, n = end, n + 1
    report["pieces"] = len(sentences)
    return sentences, dict(report)


NAN_TOKENS = {}  # split -> tokens restored from NaN by load_split


def load_split(name):
    df = pd.read_parquet(os.path.join(DATA, f"{name}.parquet"))
    sentences = []
    for (doc, sent), g in df.groupby(["doc_idx", "sent_idx"], sort=True):
        # One token is NaN (train doc 152 sent 11, '" nan of the banks have embraced
        # this capability', label O): "None" read as missing, which pandas does by
        # default. Restored as "None"; counted in run.json.
        tokens = [t if isinstance(t, str) else "None" for t in g["gold_token"]]
        NAN_TOKENS[name] = NAN_TOKENS.get(name, 0) + len(tokens) - sum(
            isinstance(t, str) for t in g["gold_token"])
        tags = [FINER_TO_OURS[int(l)] for l in g["gold_label"]]
        sentences.append({"doc": doc, "sent": sent, "tokens": tokens, "tags": tags})
    return sentences


def encode(sentences, tokenizer):
    enc = tokenizer(  # HF does the subword split
        [s["tokens"] for s in sentences],
        is_split_into_words=True,
        truncation=True,
        max_length=MAX_LEN,
    )
    all_labels = []
    for i, s in enumerate(sentences):
        word_ids = enc.word_ids(i)  # HF: subword -> word index (None for [CLS]/[SEP])
        labels, prev = [], None
        for w in word_ids:
            if w is None or w == prev:  # special token, or not the word's first subword
                labels.append(-100)
            elif s["tags"][w] == "MASK":  # masked convention
                labels.append(-100)
            else:
                labels.append(LABEL2ID[s["tags"][w]])
            prev = w
        all_labels.append(labels)
    enc["labels"] = all_labels
    return enc


def metrics(eval_pred):
    """Strict span-level P/R/F1 (seqeval, IOB2), overall and per type.
    Positions labelled -100 (special tokens, later subwords, masked words) are
    dropped from both sides, so the sequences are one tag per scored word."""
    logits, label_ids = eval_pred
    preds = np.argmax(logits, axis=-1)
    y_true, y_pred = [], []
    for p_row, l_row in zip(preds, label_ids):
        keep = l_row != -100
        y_true.append([ID2LABEL[int(l)] for l in l_row[keep]])
        y_pred.append([ID2LABEL[int(p)] for p in p_row[keep]])

    kw = dict(mode="strict", scheme=IOB2, zero_division=0)
    out = {
        "precision": precision_score(y_true, y_pred, **kw),
        "recall": recall_score(y_true, y_pred, **kw),
        "f1": f1_score(y_true, y_pred, **kw),
    }
    report = classification_report(y_true, y_pred, output_dict=True, **kw)
    for t in TYPES:
        r = report.get(t, {})
        out[f"{t}_precision"] = r.get("precision", 0.0)
        out[f"{t}_recall"] = r.get("recall", 0.0)
        out[f"{t}_f1"] = r.get("f1-score", 0.0)
        out[f"{t}_support"] = int(r.get("support", 0))
    return out


def repair_stray_i(sentences):
    """An I- tag with no B- or I- of the same type before it becomes B-.
    Strict IOB2 scoring would otherwise drop those gold spans. Returns the count."""
    fixed = 0
    for s in sentences:
        prev = "O"
        for j, t in enumerate(s["tags"]):
            if t.startswith("I-") and prev[2:] != t[2:]:
                s["tags"][j] = "B-" + t[2:]
                fixed += 1
            prev = s["tags"][j]
    return fixed


# --- masking: where FiNER-ORD's convention differs from GUIDELINE.md ---
# A masked word gets label -100: it teaches neither "entity" nor "not an entity".
# FiNER-ORD's published labels are not changed on disk; this happens in memory.

# Names that are only ever an index here.
INDEX_ONLY = {"DAX", "CAC", "Topix", "TOPIX", "Kospi", "KOSPI", "Sensex", "VIX", "Stoxx", "STOXX"}
# Names that are an index only when a series word follows: "FTSE 100" is the index,
# "FTSE ," in a headline, "Nikkei 's desire" (Nikkei Inc., train 83) and "NASDAQ : MSFT"
# (the exchange) are not.
INDEX_ANCHOR = {"S&P", "FTSE", "Nikkei", "Nasdaq", "NASDAQ", "Russell", "ASX", "MSCI",
                "S&P/ASX", "S&P/TSX"}
# Anchors that need one particular next word.
INDEX_PAIR = {"Dow": "Jones", "Hang": "Seng", "Euro": "Stoxx", "Shanghai": "Composite"}
# Capitalised words that continue an index name (guideline: lower-case "index" does not).
SERIES = {"Composite", "Index", "Average", "Stock", "Jones", "Industrial", "Seng",
          "Europe", "Mid-Cap", "Stoxx", "STOXX", "Biotechnology"}
# "Dow Jones" alone can be the company (Dow Jones Newswires); it is the index only
# when one of these follows.
DOW_INDEX_NEXT = {"Industrial", "industrial", "industrials", "Transportation", "Average",
                  "Index", "index"}

# Named data products: sources for us, O or ORG in FiNER-ORD. Longest first.
DATA_PRODUCTS = [
    ("S&P", "Capital", "IQ"), ("Capital", "IQ"),
    ("Zacks", "Consensus", "Estimate"), ("Zacks", "Rank"), ("Zacks", "ESP"),
]
# Political parties (decision 7), masked only where FiNER-ORD leaves them O.
PARTIES = {"Democrats", "Republicans", "Labor", "Liberal", "Coalition"}
# Place names standing for something else (decision 4), masked only where O.
METONYMS = {"Hollywood"}
# Physical geography (not a place for us), masked only where FiNER-ORD says place.
GEOGRAPHY = [("Gulf", "of", "Mexico"), ("Atlantic",)]


def _is_num(tok):
    return tok.replace(",", "").replace(".", "").isdigit()


def _index_end(T, i):
    """End (exclusive) of an index name starting at T[i], or None if T[i] starts none."""
    w = T[i]
    nxt = T[i + 1] if i + 1 < len(T) else ""
    if w == "Dow":
        after = T[i + 2] if i + 2 < len(T) else ""
        if nxt != "Jones" or after not in DOW_INDEX_NEXT:
            return None
    elif w in INDEX_PAIR:
        if nxt != INDEX_PAIR[w]:
            return None
    elif w in INDEX_ANCHOR:
        if not (_is_num(nxt) or nxt in SERIES):
            return None
    elif w not in INDEX_ONLY:
        return None
    j = i + 1
    while j < len(T) and (_is_num(T[j]) or T[j] in SERIES):
        j += 1
    return j


def _phrase_at(T, i, phrases):
    for p in phrases:
        if tuple(T[i:i + len(p)]) == p:
            return i + len(p)
    return None


def mask_conventions(sentences):
    """Mark the words where FiNER-ORD's convention differs from ours with the tag MASK.
    Rules, in order: data products, indices, parties (if O), metonyms (if O),
    physical geography (if place). Returns (sentences, report)."""
    report = {r: {"spans": 0, "replaced": collections.Counter(),
                  "strings": collections.Counter(), "examples": []}
              for r in ("data_product", "index", "party", "metonym", "geography")}

    def mask(s, rule, i, j):
        r = report[rule]
        r["spans"] += 1
        r["replaced"][s["tags"][i]] += 1         # FiNER-ORD's tag on the first word
        r["strings"][" ".join(s["tokens"][i:j])] += 1
        if len(r["examples"]) < 5:
            r["examples"].append("doc %s sent %s: %s" % (
                s["doc"], s["sent"],
                " ".join(s["tokens"][max(0, i - 4):j + 4])))
        for k in range(i, j):
            s["tags"][k] = "MASK"

    for s in sentences:
        T, G = s["tokens"], s["tags"]
        i = 0
        while i < len(T):
            if G[i] == "MASK":
                i += 1
                continue
            j = _phrase_at(T, i, DATA_PRODUCTS)
            if j:
                mask(s, "data_product", i, j)
                i = j
                continue
            j = _index_end(T, i)
            if j:
                mask(s, "index", i, j)
                i = j
                continue
            if T[i] in PARTIES and G[i] == "O":
                j = i + 2 if i + 1 < len(T) and T[i + 1] == "Party" else i + 1
                mask(s, "party", i, j)
                i = j
                continue
            if T[i] in METONYMS and G[i] == "O":
                mask(s, "metonym", i, i + 1)
                i += 1
                continue
            j = _phrase_at(T, i, GEOGRAPHY)
            if j and G[i].endswith("place"):
                mask(s, "geography", i, j)
                i = j
                continue
            i += 1

    # a masked span can cut a FiNER-ORD span, leaving an I- with no B-
    report["stray_i_after_masking"] = repair_stray_i(sentences)
    report["masked_words"] = sum(t == "MASK" for s in sentences for t in s["tags"])
    for r in report.values():
        if isinstance(r, dict):
            r["replaced"] = dict(r["replaced"])
            r["strings"] = dict(r["strings"].most_common())
    return sentences, report


def print_mask_report(reports):
    for split, rep in reports.items():
        print(f"== {split}: {rep['masked_words']} words masked, "
              f"{rep['stray_i_after_masking']} stray I- repaired after masking")
        for rule, r in rep.items():
            if not isinstance(r, dict):
                continue
            print(f"  {rule}: {r['spans']} spans; FiNER-ORD had {r['replaced']}")
            for string, n in list(r["strings"].items())[:12]:
                print(f"      {n:3d}  {string}")
            for e in r["examples"][:2]:
                print(f"      e.g. {e}")


def split_compounds(sentences):
    """Split FiNER-ORD tokens that join words with - or / ("Ex-Im", "I/B/E/S") into
    the words predict.py makes, so training and prediction see the same words.
    Tags carry over: B-X becomes B-X then I-X, I-X and O and MASK repeat. FiNER-ORD
    already splits almost every such compound; this is the rest. Returns the count."""
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import predict

    n = 0
    for s in sentences:
        tokens, tags = [], []
        for tok, tag in zip(s["tokens"], s["tags"]):
            pieces = [w for w, _, _ in predict.words(tok)] if ("-" in tok or "/" in tok) else [tok]
            if len(pieces) > 1:
                n += 1
            tokens += pieces
            tags += [tag] + [("I-" + tag[2:]) if tag.startswith("B-") else tag] * (len(pieces) - 1)
        s["tokens"], s["tags"] = tokens, tags
    return n


def main():
    ap = argparse.ArgumentParser(description="Fine-tune BERT on FiNER-ORD (run A)")
    ap.add_argument(
        "--smoke",
        action="store_true",
        help="300 train / 100 eval sentences, 1 epoch: checks the pipeline end to end",
    )
    ap.add_argument(
        "--mask-report",
        action="store_true",
        help="apply the masking rules, print what they masked, and stop (no model)",
    )
    ap.add_argument("--run", choices=["a", "b", "c"], default="a",
                    help="a: FiNER-ORD only (default); b: plus our articles, with source; "
                         "c: b plus the source-rich training posts")
    ap.add_argument("--log-nan", action="store_true",
                    help="log the loss every 10 steps and keep NaN/inf losses in the log (diagnosis)")
    ap.add_argument("--base", choices=sorted(BASES), default="bert",
                    help="base encoder (default bert-base-cased; other bases get a suffixed run name)")
    ap.add_argument("--seed", type=int, default=SEED,
                    help="random seed (default 42; another seed gets _s<seed> on the run name)")
    args = ap.parse_args()
    configure(args.run, args.base, args.seed)

    if args.mask_report:
        reports = {}
        for name in ("train", "validation", "test"):
            sentences = load_split(name)
            repair_stray_i(sentences)
            reports[name] = mask_conventions(sentences)[1]
        print_mask_report(reports)
        return

    out_dir = OUT + ("_smoke" if args.smoke else "")
    epochs = 1 if args.smoke else EPOCHS

    set_seed(SEED)
    tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)

    splits, repaired, mask_reports, split = {}, {}, {}, {}
    for name in ("train", "validation", "test"):
        sentences = load_split(name)
        repaired[name] = repair_stray_i(sentences)
        sentences, mask_reports[name] = mask_conventions(sentences)
        split[name] = split_compounds(sentences)
        splits[name] = sentences

    ours = None
    if args.run in ("b", "c"):
        train_files = RUN_B_TRAIN if args.run == "b" else RUN_C_TRAIN
        train_ours, train_rep = load_ours(train_files)
        val_ours, val_rep = load_ours(RUN_B_VALIDATION)
        repaired["ours_train"] = repair_stray_i(train_ours)
        repaired["ours_validation"] = repair_stray_i(val_ours)
        splits["train"] = splits["train"] + train_ours
        splits["validation"] = val_ours
        ours = {"train_files": train_files, "validation_files": RUN_B_VALIDATION,
                "train": train_rep, "validation": val_rep, "max_words": OUR_MAX_WORDS}
        print("ours train:", train_rep, "\nours validation:", val_rep)

    if args.smoke:
        rng = __import__("random").Random(SEED)
        for name in splits:
            k = 300 if name == "train" else 100
            splits[name] = rng.sample(splits[name], min(k, len(splits[name])))

    data, at_max_len = {}, {}
    for name, sentences in splits.items():
        enc = encode(sentences, tokenizer)
        at_max_len[name] = sum(
            len(ids) >= MAX_LEN for ids in enc["input_ids"]
        )  # possibly truncated
        data[name] = Dataset.from_dict(dict(enc))
        print(
            f"{name}: {len(sentences)} sentences, {repaired[name]} stray I- repaired, "
            f"{at_max_len[name]} at MAX_LEN"
        )

    # float32 explicitly: transformers 5 keeps a checkpoint's stored dtype, and
    # worldbank/econberta is stored in float16. Training in plain float16 with AdamW
    # (no loss scaling) turned every weight NaN after the first step. bert-base-cased
    # is stored in float32, so this changes nothing for it.
    import torch
    model = AutoModelForTokenClassification.from_pretrained(
        MODEL_NAME, num_labels=len(LABELS), id2label=ID2LABEL, label2id=LABEL2ID,
        dtype=torch.float32,
    )

    training_args = TrainingArguments(
        output_dir=os.path.join(out_dir, "checkpoints"),
        eval_strategy="epoch",
        save_strategy="epoch",
        # Not load_best_model_at_end: in transformers 5.24 its reload skips every
        # LayerNorm weight (saved as gamma/beta, looked up as weight/bias), which
        # mixes the best epoch with the last. The best checkpoint is still tracked
        # and is reloaded below with from_pretrained, which maps the names.
        load_best_model_at_end=False,
        metric_for_best_model="f1",
        greater_is_better=True,
        save_total_limit=2,
        learning_rate=LR,
        num_train_epochs=epochs,
        per_device_train_batch_size=BATCH,
        per_device_eval_batch_size=BATCH,
        weight_decay=0.01,
        seed=SEED,
        logging_steps=10 if args.log_nan else 50,
        # The Trainer leaves NaN/inf losses out of its logged average by default, which
        # hid a diverged EconBERTa run (all weights NaN, logged train_loss 0.175).
        logging_nan_inf_filter=not args.log_nan,
        report_to="none",
    )
    trainer = Trainer(
        model=model,
        args=training_args,
        train_dataset=data["train"],
        eval_dataset=data["validation"],
        processing_class=tokenizer,
        data_collator=DataCollatorForTokenClassification(tokenizer),
        compute_metrics=metrics,
    )
    trainer.train()

    best = trainer.state.best_model_checkpoint
    trainer = Trainer(
        model=AutoModelForTokenClassification.from_pretrained(best, dtype=torch.float32),
        args=training_args,
        eval_dataset=data["validation"],
        processing_class=tokenizer,
        data_collator=DataCollatorForTokenClassification(tokenizer),
        compute_metrics=metrics,
    )

    import torch
    n_nan = sum(bool(torch.isnan(p).any()) for p in trainer.model.parameters())
    if n_nan:
        raise SystemExit(f"training diverged: {n_nan} weight tensors in {best} are NaN; "
                         "nothing saved. Re-run with --log-nan to see where the loss went.")

    val = trainer.evaluate(data["validation"], metric_key_prefix="validation")
    test = trainer.evaluate(data["test"], metric_key_prefix="test")

    trainer.save_model(out_dir)
    tokenizer.save_pretrained(out_dir)

    run = {
        "run_name": os.path.basename(out_dir),
        "run": args.run,
        "our_data": ours,
        "validation_is": "FiNER-ORD validation" if args.run == "a" else "our training batch 1",
        "model_name": MODEL_NAME,
        "seed": SEED,
        "epochs": epochs,
        "lr": LR,
        "batch": BATCH,
        "max_len": MAX_LEN,
        "labels": LABELS,
        "smoke": args.smoke,
        "sentences": {k: len(v) for k, v in splits.items()},
        "stray_i_repaired": repaired,
        "nan_tokens_restored": NAN_TOKENS,
        "finer_compounds_split": split,
        "at_max_len": at_max_len,
        "mask_report": mask_reports,
        "best_checkpoint": best,
        "validation": val,
        "test": test,
        "versions": {
            p: importlib.metadata.version(p)
            for p in ("torch", "transformers", "accelerate", "datasets", "seqeval")
        },
    }
    with open(os.path.join(out_dir, "run.json"), "w", encoding="utf-8") as fh:
        json.dump(run, fh, indent=2)
    print(
        json.dumps(
            {"validation_f1": val["validation_f1"], "test_f1": test["test_f1"]},
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
