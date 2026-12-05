# Training on Kaggle

The GPU runs (`models_kaggle/`, every BERT `*_gpu`, EconBERTa and seed model in the
results) were trained with these notebooks on a Kaggle T4. Outputs are cleared; the
code is what ran.

| notebook | what it ran |
|---|---|
| `train_runs.ipynb` | runs C, B, A for each base in `BASES`. Version 1 ran `['bert', 'econberta']`; version 2, after the float32 fix, re-ran `['econberta']` (the file as kept) |
| `train_seeds.ipynb` | run C with `--seed 1` and `--seed 2` on both bases (seed 42 is the run above) |
| `diagnose_nan.ipynb`, `diagnose_debug.ipynb` | the EconBERTa NaN diagnosis: the float16 checkpoint trained without loss scaling (see `docs/notebook/ner_metadata.md`, 2026-11-27) |

## The training package

The notebooks read a private Kaggle dataset that mirrors the repo layout, so
`train_bert.py` runs unchanged:

```
ner-train/
  requirements.txt                  # this folder's copy
  scripts/ner_metadata/{train_bert,predict,corpus}.py
  internal/ner_metadata/gold/{setser_train1,setser_train2,setser_source_train,gmn_train}_isaac.jsonl
  internal/ner_metadata/text/finer-ord/{train,validation,test}.parquet
```

It holds labelled article text, so the dataset must stay **private**. The local copy is
`internal/ner_metadata/kaggle/ner-train/` (gitignored). Upload a new version after
changing any of the three scripts:

```python
import kagglehub
kagglehub.dataset_upload("<kaggle-user>/ner-train", "internal/ner_metadata/kaggle/ner-train",
                         version_notes="...")
```

## Running a notebook

Copy the notebook and its `kernel-metadata.<slug>.json` into an empty folder, rename
the metadata file to `kernel-metadata.json`, replace `<kaggle-user>` with your Kaggle
username in it, then:

```bash
kaggle kernels push -p <folder>          # GPU and internet on, dataset attached
kaggle kernels status <kaggle-user>/<slug>
kaggle kernels output <kaggle-user>/<slug> -p <out> --file-pattern "ner_models.zip|.*\.log"
```

The final models (the ten GPU runs, no checkpoints) are kept in a second private
dataset, `<kaggle-user>/ner-models`, with a `SERVING.md` naming the served model:
`run_c_plus_source_posts_econberta_s2` (EconBERTa, run C, seed 2, chosen by validation
F1). Download it into `internal/ner_metadata/models_kaggle/models/` to predict without
retraining.

The notebook zips final models and logs, without checkpoints, into `ner_models.zip`.
`kaggle kernels output` without `--file-pattern` also downloads the whole working
folder, about 16 GB of checkpoints.
