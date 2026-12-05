"""Write model.onnx next to a trained model's model.safetensors, for runtime.py.

Run once per trained model, on a machine with PyTorch and the `onnx` package. The weights stay
float32. The export is checked before it is kept: on the check sentences its logits must match
PyTorch's to within --tolerance and give the same tag for every subword. onnx.json records the
weights it came from, so a model run from model.onnx keeps that model's identity.

Usage:
    .venv/Scripts/python.exe scripts/ner_metadata/export_onnx.py                 # the served model
    .venv/Scripts/python.exe scripts/ner_metadata/export_onnx.py --model <dir>
"""
import argparse
import datetime
import importlib.metadata
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import predict  # noqa: E402
import runtime  # noqa: E402

SERVED = os.path.join(predict.ROOT, "internal", "ner_metadata", "models_kaggle", "models",
                      "run_c_plus_source_posts_econberta_s2")
OPSET = 17
CHECK = [
    "Brad Setser of the Council on Foreign Relations wrote that China's surplus is understated.",
    "The IMF, the U.S. Treasury and the People's Bank of China report different numbers for 2024.",
    "Exports to Vietnam and Mexico rose by 12.5% , according to SAFE balance of payments data .",
    "It did not.",
]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--model", default=SERVED)
    ap.add_argument("--tolerance", type=float, default=1e-3, help="largest logit difference allowed")
    args = ap.parse_args()

    import torch
    from transformers import AutoModelForTokenClassification, AutoTokenizer
    tok = AutoTokenizer.from_pretrained(args.model)
    model = AutoModelForTokenClassification.from_pretrained(args.model, dtype=torch.float32).eval()

    def encode(texts):
        return tok([[w for w, _, _ in predict.words(t)] for t in texts], is_split_into_words=True,
                   padding=True, return_tensors="pt")

    example = encode(CHECK[:1])      # traced on one unpadded sentence
    enc = encode(CHECK)              # checked on a padded batch of different lengths
    names = list(enc.keys())
    with torch.no_grad():            # before the export, which leaves the model in training mode
        want = model(**enc).logits.numpy()

    class Logits(torch.nn.Module):
        def __init__(self, m):
            super().__init__()
            self.m = m

        def forward(self, *inputs):
            return self.m(**dict(zip(names, inputs))).logits

    axes = {n: {0: "windows", 1: "subwords"} for n in names + ["logits"]}
    out = os.path.join(args.model, runtime.ONNX_FILE)
    tmp = out + ".tmp"
    torch.onnx.export(Logits(model).eval(), tuple(example[n] for n in names), tmp, input_names=names,
                      output_names=["logits"], dynamic_axes=axes, opset_version=OPSET, dynamo=False)

    import onnxruntime
    try:
        session = onnxruntime.InferenceSession(tmp, providers=["CPUExecutionProvider"])
        kept = [i.name for i in session.get_inputs()]   # the export drops an input the model ignores
        got = session.run(["logits"], {n: enc[n].numpy() for n in kept})[0]
        del session
        real = enc["attention_mask"].numpy().astype(bool)   # padding positions carry no prediction
        diff = float(np.abs(got - want)[real].max())
        same_tags = bool((got.argmax(-1) == want.argmax(-1))[real].all())
        if diff > args.tolerance or not same_tags:
            sys.exit(f"export rejected: largest logit difference {diff:.2e}, same tags: {same_tags}")
        os.replace(tmp, out)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)

    meta_path = os.path.join(args.model, runtime.ONNX_META)
    if os.path.exists(meta_path):
        os.remove(meta_path)                      # an earlier export's note; this one replaces it
    meta = {"source_weights": runtime.weights_id(args.model),
            "opset": OPSET, "inputs": kept, "precision": "float32",
            "check": {"sentences": len(CHECK), "max_logit_difference": diff, "same_tags": same_tags},
            "versions": {p: importlib.metadata.version(p) for p in ("torch", "transformers", "onnx", "onnxruntime")},
            "created": datetime.datetime.now().isoformat(timespec="seconds")}
    with open(meta_path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(meta, fh, indent=2)
        fh.write("\n")
    print(f"{out}  ({os.path.getsize(out) / 2**20:.0f} MB), largest logit difference {diff:.2e}")


if __name__ == "__main__":
    main()
