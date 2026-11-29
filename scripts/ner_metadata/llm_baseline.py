"""Claude baseline: prompted NER with the guideline's type definitions and span rules.

The proposal's LLM baseline, "prompted with the type definitions". The prompt is
the guideline from its start up to "## Decisions": what to label, the four types and
the span rules. The decisions sections are left out, because most of them were
written while reviewing test sets. The prompt text and the settings below are fixed
before any score is seen; do not tune them against test scores.

One request per article: its paragraphs, each with its id. Claude returns, per
paragraph, each distinct entity string once with its type (structured output). The
string is then labelled at every whole-word occurrence with review.mark, the same
mechanism the labellers used. A string not found in its paragraph is dropped and
counted.

Requests go through the Message Batches API (half price, asynchronous). Raw results
are cached per batch, so `collect` can be re-run without paying again.

Caveat for reading the scores: no gold set is free of Claude. Claude Opus drafted the
gold for the GMN, Fishman, Citadel and both Mason sets; the two Setser sets were
labelled from scratch by Isaac and then reconciled against an independent Claude
labelling. A Claude model therefore scores high partly by agreeing with itself. A
clean comparison needs gold that no Claude model touched.

Usage:
    .venv/Scripts/python.exe scripts/ner_metadata/llm_baseline.py submit --articles jwmason_test [--articles ...]
    .venv/Scripts/python.exe scripts/ner_metadata/llm_baseline.py status
    .venv/Scripts/python.exe scripts/ner_metadata/llm_baseline.py collect
"""

import argparse
import collections
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import corpus  # noqa: E402
import predict  # noqa: E402
import review  # noqa: E402

MODEL = "claude-opus-5-5"
EFFORT = "medium"
MAX_TOKENS = 32000
RUN_NAME = "claude_opus_5_5_prompted"
TYPES = ["person", "organization", "place", "source"]
GUIDELINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "GUIDELINE.md")
OUT_DIR = os.path.join(predict.PRED, RUN_NAME)
BATCHES = os.path.join(OUT_DIR, "_batches.json")

INSTRUCTIONS = """You label named entities in paragraphs of economic commentary, following the
annotation guideline below. Use only its four types: person, organization, place, source.

For each paragraph, list every distinct entity string once, written exactly as it appears
in the paragraph (same case, punctuation and apostrophes), with its type. Every whole-word
occurrence of a listed string in that paragraph will be labelled, so list a string once
even if it appears several times, and list a shorter name separately when it also appears
on its own (for example both "Bank of Japan" and "Japan" if Japan also appears alone).
Possessive endings and titles are outside the string. Return every paragraph id you are
given, with an empty list when a paragraph has no entities.

"""

SCHEMA = {
    "type": "object",
    "properties": {
        "paragraphs": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "entities": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "text": {"type": "string"},
                                "type": {"type": "string", "enum": TYPES},
                            },
                            "required": ["text", "type"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["id", "entities"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["paragraphs"],
    "additionalProperties": False,
}


def system_prompt():
    with open(GUIDELINE, encoding="utf-8") as fh:
        text = fh.read()
    cut = text.index("\n## Decisions")
    return INSTRUCTIONS + "<guideline>\n" + text[:cut].strip() + "\n</guideline>"


def client():
    """The project's .env key wins over one already in the environment, so a stale
    shell variable cannot shadow it. Never printed."""
    import anthropic
    env = os.path.join(corpus.ROOT, ".env")
    key = None
    if os.path.exists(env):
        for line in open(env, encoding="utf-8"):
            line = line.strip()
            if line.startswith("export "):
                line = line[len("export "):].strip()
            if line.startswith("ANTHROPIC_API_KEY") and "=" in line:
                key = line.split("=", 1)[1].strip().strip('"\'')
    return anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()


def load_batches():
    return json.load(open(BATCHES, encoding="utf-8")) if os.path.exists(BATCHES) else []


def submit(names):
    from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
    from anthropic.types.messages.batch_create_params import Request
    system = [{"type": "text", "text": system_prompt(), "cache_control": {"type": "ephemeral"}}]
    requests, index = [], {}
    for name in names:
        files, input_name = predict.select(name)
        paras = [p for f in files for p in corpus.paragraphs(f)[0]]
        predict.check_against_export(paras, input_name)
        by_art = collections.defaultdict(list)
        for p in paras:
            by_art[p["article"]].append(p)
        for k, (art, ps) in enumerate(sorted(by_art.items())):
            cid = f"{input_name[:40]}-{k:03d}"
            index[cid] = {"select": name, "input": input_name, "article": art, "ids": [p["id"] for p in ps]}
            body = "\n\n".join(f'<paragraph id="{p["id"]}">\n{p["text"]}\n</paragraph>' for p in ps)
            requests.append(Request(custom_id=cid, params=MessageCreateParamsNonStreaming(
                model=MODEL, max_tokens=MAX_TOKENS, system=system,
                output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": SCHEMA}},
                messages=[{"role": "user", "content": body}])))
    batch = client().messages.batches.create(requests=requests)
    os.makedirs(OUT_DIR, exist_ok=True)
    rec = load_batches() + [{"batch_id": batch.id, "inputs": names, "requests": len(requests),
                             "index": index, "created": datetime.datetime.now().isoformat(timespec="seconds"),
                             "model": MODEL, "effort": EFFORT}]
    json.dump(rec, open(BATCHES, "w", encoding="utf-8"), indent=1)
    print(f"batch {batch.id}: {len(requests)} requests for {names}")


def status():
    c = client()
    for b in load_batches():
        r = c.messages.batches.retrieve(b["batch_id"])
        print(b["batch_id"], b["inputs"], r.processing_status, r.request_counts)


def collect():
    c = client()
    out = collections.defaultdict(dict)       # select key -> id -> [[s, e, type]]
    report = collections.Counter()
    texts = {}
    def text_of(key, pid):
        if key not in texts:
            texts[key] = {p["id"]: p["text"] for f in predict.select(key)[0] for p in corpus.paragraphs(f)[0]}
        return texts[key][pid]
    for b in load_batches():
        raw_path = os.path.join(OUT_DIR, f"raw_{b['batch_id']}.jsonl")
        if not os.path.exists(raw_path):
            if c.messages.batches.retrieve(b["batch_id"]).processing_status != "ended":
                print(b["batch_id"], "not ended yet"); continue
            with open(raw_path, "w", encoding="utf-8") as fh:
                for res in c.messages.batches.results(b["batch_id"]):
                    fh.write(res.to_json(indent=None) + "\n")
        for line in open(raw_path, encoding="utf-8"):
            res = json.loads(line)
            meta = b["index"][res["custom_id"]]
            got = {}
            r = res["result"]
            if r["type"] != "succeeded":
                report["request_" + r["type"]] += 1
            elif r["message"]["stop_reason"] != "end_turn":
                report["stop_" + r["message"]["stop_reason"]] += 1
            else:
                txt = next(x["text"] for x in r["message"]["content"] if x["type"] == "text")
                got = {p["id"]: p["entities"] for p in json.loads(txt)["paragraphs"]}
                report["requests_ok"] += 1
            for pid in meta["ids"]:
                ents = got.get(pid)
                if ents is None:
                    report["paragraph_missing"] += 1; ents = []
                text = text_of(meta["select"], pid)
                found = [(e["text"], e["type"]) for e in ents if e["text"] and review.mark(text, [(e["text"], e["type"])])]
                report["strings_not_in_paragraph"] += len(ents) - len(found)
                out[meta["select"]][pid] = [list(x) for x in review.mark(text, found)]
    for key, rows in out.items():
        files, input_name = predict.select(key)
        paras = [p for f in files for p in corpus.paragraphs(f)[0]]
        with open(os.path.join(OUT_DIR, f"{input_name}.jsonl"), "w", encoding="utf-8") as fh:
            for p in paras:
                fh.write(json.dumps({"id": p["id"], "text": p["text"], "label": rows.get(p["id"], [])},
                                    ensure_ascii=False) + "\n")
        json.dump({"run_name": RUN_NAME, "method": "Claude prompted with guideline types and span rules",
                   "model": MODEL, "effort": EFFORT, "labels": [f"{x}-{t}" for t in TYPES for x in ("B", "I")],
                   "input": input_name, "paragraphs": len(paras)},
                  open(os.path.join(OUT_DIR, f"{input_name}.predict.json"), "w", encoding="utf-8"), indent=2)
        print("wrote", input_name, len(paras), "paragraphs")
    print(dict(report))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("submit")
    s.add_argument("--articles", action="append", required=True,
                   choices=["test", "source_test", *predict.OTHER_TESTS])
    sub.add_parser("status")
    sub.add_parser("collect")
    args = ap.parse_args()
    {"submit": lambda: submit(args.articles), "status": status, "collect": collect}[args.cmd]()


if __name__ == "__main__":
    main()
