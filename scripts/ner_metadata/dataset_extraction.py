from datasets import load_dataset
import pandas as pd
import os

# The repo root is two folders above this file; FiNER-ORD is public, but our copy stays
# in internal/ with the other text.
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, "internal", "ner_metadata", "text", "finer-ord")
os.makedirs(OUT, exist_ok=True)

dataset = load_dataset("gtfintechlab/finer-ord")

# save

for split, split_dataset in dataset.items():
    split_dataset.to_parquet(
        os.path.join(
            OUT,
            f"{split}.parquet",
        )
    )
