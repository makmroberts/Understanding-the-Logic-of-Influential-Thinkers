"""Load a trained token classifier for inference, on PyTorch or on ONNX Runtime.

ONNX Runtime needs no PyTorch (about 60 MB installed against about 640 MB), so it is what the
Docker image uses. It reads model.onnx, which export_onnx.py writes next to model.safetensors.
The export keeps the weights at full precision: on the nine gold test sets (1,815 paragraphs)
it gave the same spans as PyTorch, none differing. An 8-bit quantized export did not (about
a third of the spans agreed), so there is none.

    tokenizer, model = runtime.load(model_dir)            # auto: ONNX when model.onnx is there
    model.probs({"input_ids": ..., ...})                  # numpy in, [windows, subwords, labels] out

`auto` picks ONNX when model.onnx exists, else PyTorch.
"""
import importlib.metadata
import json
import os

import numpy as np

ONNX_FILE = "model.onnx"
ONNX_META = "onnx.json"


def _versions(*packages):
    return {p: importlib.metadata.version(p) for p in packages}


class TorchClassifier:
    name = "torch"

    def __init__(self, model_dir):
        import torch
        from transformers import AutoModelForTokenClassification
        self._torch = torch
        # float32 explicitly, as in training (a model saved from a float16 checkpoint).
        self._model = AutoModelForTokenClassification.from_pretrained(model_dir, dtype=torch.float32)
        self._model.eval()
        self.id2label = dict(self._model.config.id2label)
        self.versions = _versions("torch", "transformers")

    def probs(self, batch):
        torch = self._torch
        with torch.no_grad():
            logits = self._model(**{k: torch.from_numpy(v) for k, v in batch.items()}).logits
            return torch.softmax(logits, dim=-1).numpy()


class OnnxClassifier:
    name = "onnx"

    def __init__(self, model_dir):
        import onnxruntime
        self._session = onnxruntime.InferenceSession(os.path.join(model_dir, ONNX_FILE),
                                                     providers=["CPUExecutionProvider"])
        self._inputs = [i.name for i in self._session.get_inputs()]
        with open(os.path.join(model_dir, "config.json"), encoding="utf-8") as fh:
            self.id2label = {int(k): v for k, v in json.load(fh)["id2label"].items()}
        self.versions = _versions("onnxruntime", "transformers")

    def probs(self, batch):
        logits = self._session.run(["logits"], {n: batch[n] for n in self._inputs})[0]
        e = np.exp(logits - logits.max(axis=-1, keepdims=True))
        return e / e.sum(axis=-1, keepdims=True)


def choose(model_dir, runtime="auto"):
    if runtime == "auto":
        return "onnx" if os.path.exists(os.path.join(model_dir, ONNX_FILE)) else "torch"
    return runtime


def load(model_dir, runtime="auto"):
    """(tokenizer, classifier). The tokenizer is the model's own, on either runtime."""
    from transformers import AutoTokenizer
    kind = choose(model_dir, runtime)
    if kind == "onnx" and not os.path.exists(os.path.join(model_dir, ONNX_FILE)):
        raise SystemExit(f"no {ONNX_FILE} in {model_dir}: download it with scripts/ner_metadata/fetch_model.py "
                         "(`kol ner-model`), or export it with scripts/ner_metadata/export_onnx.py")
    return AutoTokenizer.from_pretrained(model_dir), (OnnxClassifier if kind == "onnx" else TorchClassifier)(model_dir)


def weights_id(model_dir):
    """sha256 of the trained weights. model.onnx is those weights in another format, so a model
    run from it keeps the identity of the model.safetensors it was exported from (onnx.json)."""
    import hashlib
    st = os.path.join(model_dir, "model.safetensors")
    meta = os.path.join(model_dir, ONNX_META)
    exported = None
    if os.path.exists(meta):
        with open(meta, encoding="utf-8") as fh:
            exported = json.load(fh)["source_weights"]
    if not os.path.exists(st):
        if exported is None:
            raise SystemExit(f"{model_dir} has neither model.safetensors nor {ONNX_META}")
        return exported
    h = hashlib.sha256()
    with open(st, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    current = "sha256:" + h.hexdigest()
    if exported is not None and exported != current:
        raise SystemExit(f"{ONNX_FILE} in {model_dir} was exported from other weights; "
                         "run scripts/ner_metadata/export_onnx.py again")
    return current
