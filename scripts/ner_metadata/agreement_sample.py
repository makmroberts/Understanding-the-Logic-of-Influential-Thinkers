"""The agreement sample: paragraphs a second annotator labels blind, from GUIDELINE.md alone.

It answers two questions the gold sets cannot: how far two people agree under the
guideline (the proposal's inter-annotator agreement), and how the models score
against labels no model has touched (every gold set here has a Claude pass in it).

  draw   a fixed random sample from the nine test sets, written without labels to
         internal/ner_metadata/agreement/<name>.jsonl, with a manifest. Paragraphs
         of at least MIN_WORDS words that are not footnotes; kept in article order
         inside each set, so the annotator has the surrounding context.
  html   a single offline labelling page with the sample embedded
         (internal/ner_metadata/agreement/<name>_label.html): no server, no install,
         nothing leaves the annotator's machine. It exports doccano-shaped JSONL.
  score  the annotator's export against the gold, and every model against the
         annotator's labels, on the sampled paragraphs only (writes
         internal/ner_metadata/agreement/<name>_scores.md).

The page and the sample hold article text: send them to the annotator directly,
never through the repo or a hosted service.

Usage:
    .venv/Scripts/python.exe scripts/ner_metadata/agreement_sample.py draw
    .venv/Scripts/python.exe scripts/ner_metadata/agreement_sample.py html
    .venv/Scripts/python.exe scripts/ner_metadata/agreement_sample.py score <annotator export.jsonl>
"""

import argparse
import datetime
import json
import os
import random
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import corpus  # noqa: E402

ROOT = corpus.ROOT
N = os.path.join(ROOT, "internal", "ner_metadata")
OUT = os.path.join(N, "agreement")
NAME = "sicheng_sample"
SEED = 0
MIN_WORDS = 15
# (export name, gold file, paragraphs drawn). Setser random is weighted up: its gold
# is the closest to a person's from-scratch labels.
STRATA = [("setser_test", "setser_test_isaac", 25), ("setser_source_test", "setser_source_test_isaac", 10),
          ("gmn_test", "gmn_test_reviewed", 15), ("fishman_test", "fishman_test_reviewed", 15),
          ("citadel_test", "citadel_test_reviewed", 5), ("jwmason_test", "jwmason_test_reviewed", 10),
          ("jwmason_source_test", "jwmason_source_test_reviewed", 10),
          ("bis_test", "bis_test_reviewed", 15), ("fed_test", "fed_test_reviewed", 15)]
TYPES = ["person", "organization", "place", "source"]


def records(path):
    with open(path, encoding="utf-8") as fh:
        return [json.loads(l) for l in fh if l.strip()]


def draw():
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, f"{NAME}.jsonl")
    if os.path.exists(path):
        sys.exit(f"{path} exists; an annotator may be labelling it. Move it aside to redraw.")
    rows, manifest = [], []
    for export, gold, k in STRATA:
        recs = records(os.path.join(N, "doccano", f"{export}.jsonl"))
        order = {r["id"]: i for i, r in enumerate(recs)}
        pool = [r for r in recs if len(r["text"].split()) >= MIN_WORDS]
        chosen = sorted(random.Random(f"{SEED}:{export}").sample(pool, min(k, len(pool))),
                        key=lambda r: order[r["id"]])
        rows += [{"id": r["id"], "set": export, "text": r["text"]} for r in chosen]
        manifest.append({"set": export, "gold": gold, "drawn": len(chosen), "pool": len(pool)})
        print(f"{export:22s} {len(chosen):3d} of {len(pool)}")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        for r in rows:
            fh.write(json.dumps({"text": r["text"], "label": [], "id": r["id"], "set": r["set"]},
                                ensure_ascii=False) + "\n")
    meta = {"name": NAME, "seed": SEED, "min_words": MIN_WORDS, "strata": manifest,
            "paragraphs": len(rows), "words": sum(len(r["text"].split()) for r in rows),
            "created": datetime.datetime.now().isoformat(timespec="seconds"),
            "guideline": "scripts/ner_metadata/GUIDELINE.md (v0.6)"}
    with open(os.path.join(OUT, f"{NAME}_manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=2)
    print(f"{len(rows)} paragraphs, {meta['words']} words -> {path}")


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>NER Agreement Labelling</title>
<style>
:root{--bg:#fbfaf7;--fg:#1f2328;--muted:#6b6f76;--line:#e3e0d8;--card:#fff;
--person:#2f6fd6;--organization:#7a3fb0;--place:#0f7f7a;--source:#b4640a}
@media (prefers-color-scheme:dark){:root{--bg:#17181a;--fg:#e8e6e1;--muted:#9a9ea6;--line:#2c2e32;--card:#1f2124;
--person:#6ea0f0;--organization:#b78ae0;--place:#4fc0b8;--source:#e59a45}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.6 Georgia,serif}
header{position:sticky;top:0;background:var(--bg);border-bottom:1px solid var(--line);padding:10px 16px;z-index:2;
font:14px/1.4 system-ui,sans-serif;display:flex;flex-wrap:wrap;gap:8px 14px;align-items:center}
header b{font-size:15px}.key{display:inline-flex;align-items:center;gap:5px}.sw{width:12px;height:12px;border-radius:3px;display:inline-block}
button{font:13px system-ui,sans-serif;padding:5px 10px;border:1px solid var(--line);background:var(--card);color:var(--fg);border-radius:6px;cursor:pointer}
main{max-width:860px;margin:0 auto;padding:16px}.p{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:14px 16px;margin:0 0 14px}
.meta{font:12px system-ui,sans-serif;color:var(--muted);display:flex;justify-content:space-between;gap:8px;margin-bottom:6px}
.t{white-space:pre-wrap;word-wrap:break-word}.p.done{opacity:.72}
.e{border-radius:3px;padding:0 1px;cursor:pointer;box-shadow:inset 0 -2px 0 currentColor}
.e[data-t=person]{background:color-mix(in srgb,var(--person) 18%,transparent);color:var(--person)}
.e[data-t=organization]{background:color-mix(in srgb,var(--organization) 18%,transparent);color:var(--organization)}
.e[data-t=place]{background:color-mix(in srgb,var(--place) 18%,transparent);color:var(--place)}
.e[data-t=source]{background:color-mix(in srgb,var(--source) 18%,transparent);color:var(--source)}
.e::after{content:attr(data-k);font:10px system-ui,sans-serif;vertical-align:super;margin-left:1px}
#msg{color:var(--muted)}label{cursor:pointer}
</style></head><body>
<header><b>NER agreement sample</b>
<span class="key"><span class="sw" style="background:var(--person)"></span>1 person</span>
<span class="key"><span class="sw" style="background:var(--organization)"></span>2 organization</span>
<span class="key"><span class="sw" style="background:var(--place)"></span>3 place</span>
<span class="key"><span class="sw" style="background:var(--source)"></span>4 source</span>
<span id="prog"></span>
<button id="exp">Export JSONL</button><label><button id="imp" type="button">Import</button><input id="file" type="file" accept=".jsonl,.json" hidden></label>
<span id="msg">Select text, then press 1-4. Click a label to remove it.</span></header>
<main id="list"></main>
<script>
const DATA = __DATA__;
const KEY = "ner-agreement:" + __NAME__;
const TYPES = ["person","organization","place","source"];
let state = {}; // id -> {label:[[s,e,t]], confirmed:bool}
try { state = JSON.parse(localStorage.getItem(KEY) || "{}"); } catch (e) { state = {}; }
function save(){ try { localStorage.setItem(KEY, JSON.stringify(state)); } catch (e) {} prog(); }
function get(id){ return state[id] || (state[id] = {label: [], confirmed: false}); }
const W = /[\p{L}\p{N}_]/u;
function snap(text, s, e){
  while (s < e && /\s/.test(text[s])) s++;
  while (e > s && /\s/.test(text[e-1])) e--;
  while (s > 0 && W.test(text[s-1]) && W.test(text[s])) s--;
  while (e < text.length && W.test(text[e]) && W.test(text[e-1])) e++;
  // a dotted abbreviation keeps its last full stop (rule 7): "U.S" -> "U.S."
  if (text[e] === "." && /(?:^|[^\p{L}])(?:\p{L}\.)+\p{L}$/u.test(text.slice(Math.max(0, e - 12), e))) e++;
  return [s, e];
}
function render(i){
  const d = DATA[i], st = get(d.id), el = document.getElementById("p" + i), t = el.querySelector(".t");
  t.textContent = "";
  let pos = 0;
  for (const [s, e, ty] of [...st.label].sort((a, b) => a[0] - b[0])) {
    t.append(document.createTextNode(d.text.slice(pos, s)));
    const sp = document.createElement("span");
    sp.className = "e"; sp.dataset.t = ty; sp.dataset.k = TYPES.indexOf(ty) + 1;
    sp.textContent = d.text.slice(s, e); sp.title = ty + " (click to remove)";
    sp.onclick = () => { st.label = st.label.filter(x => !(x[0] === s && x[1] === e)); save(); render(i); };
    t.append(sp); pos = e;
  }
  t.append(document.createTextNode(d.text.slice(pos)));
  el.classList.toggle("done", st.confirmed);
  el.querySelector("input").checked = st.confirmed;
}
function offsetIn(t, node, off){
  const r = document.createRange(); r.setStart(t, 0); r.setEnd(node, off); return r.toString().length;
}
document.addEventListener("keydown", ev => {
  const k = "1234".indexOf(ev.key); if (k < 0) return;
  const sel = getSelection(); if (!sel.rangeCount || sel.isCollapsed) return;
  const rg = sel.getRangeAt(0), t = rg.commonAncestorContainer.nodeType === 1
    ? rg.commonAncestorContainer.closest(".t") : rg.commonAncestorContainer.parentElement.closest(".t");
  if (!t) { msg("Select inside one paragraph."); return; }
  const i = +t.parentElement.id.slice(1), d = DATA[i], st = get(d.id);
  let [s, e] = snap(d.text, offsetIn(t, rg.startContainer, rg.startOffset), offsetIn(t, rg.endContainer, rg.endOffset));
  if (s >= e) return;
  if (st.label.some(([a, b]) => a < e && s < b)) { msg("Overlaps a label; remove that one first."); return; }
  st.label.push([s, e, TYPES[k]]); sel.removeAllRanges(); save(); render(i);
  msg("Added " + TYPES[k] + ": " + d.text.slice(s, e));
});
function msg(m){ document.getElementById("msg").textContent = m; }
function prog(){ const n = DATA.filter(d => get(d.id).confirmed).length;
  document.getElementById("prog").textContent = n + " / " + DATA.length + " done"; }
const list = document.getElementById("list");
DATA.forEach((d, i) => {
  const el = document.createElement("section"); el.className = "p"; el.id = "p" + i;
  el.innerHTML = '<div class="meta"><span></span><label><input type="checkbox"> done</label></div><div class="t"></div>';
  el.querySelector(".meta span").textContent = (i + 1) + ". " + d.id;
  el.querySelector("input").onchange = ev => { get(d.id).confirmed = ev.target.checked; save(); render(i); };
  list.append(el); render(i);
});
prog();
document.getElementById("exp").onclick = () => {
  const lines = DATA.map(d => JSON.stringify({id: d.id, text: d.text,
    label: [...get(d.id).label].sort((a, b) => a[0] - b[0]), confirmed: get(d.id).confirmed}));
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([lines.join("\n") + "\n"], {type: "application/jsonl"}));
  a.download = __NAME__ + "_labels.jsonl"; a.click(); msg("Exported. Send the file back; keep this page open to continue.");
};
document.getElementById("imp").onclick = () => document.getElementById("file").click();
document.getElementById("file").onchange = ev => {
  const f = ev.target.files[0]; if (!f) return;
  f.text().then(txt => { let n = 0;
    for (const line of txt.split("\n")) { if (!line.trim()) continue; const r = JSON.parse(line);
      const d = DATA.find(x => x.id === r.id); if (!d || d.text !== r.text) continue;
      state[r.id] = {label: r.label || [], confirmed: !!r.confirmed}; n++; }
    save(); DATA.forEach((_, i) => render(i)); msg("Imported " + n + " paragraphs."); });
};
</script></body></html>
"""


def html():
    rows = records(os.path.join(OUT, f"{NAME}.jsonl"))
    data = [{"id": r["id"], "text": r["text"]} for r in rows]
    page = (PAGE.replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
                .replace("__NAME__", json.dumps(NAME)))
    path = os.path.join(OUT, f"{NAME}_label.html")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(page)
    print(f"{len(data)} paragraphs -> {path}")


def subset(src, ids, dst):
    keep = {r["id"]: r for r in records(src) if r["id"] in ids}
    with open(dst, "w", encoding="utf-8", newline="\n") as fh:
        for i in sorted(keep):
            r = keep[i]
            fh.write(json.dumps({"id": i, "text": r["text"], "label": r["label"]}, ensure_ascii=False) + "\n")
    return len(keep)


def score(export):
    """Annotator against gold (agreement), then models against the annotator."""
    ann = {r["id"]: r for r in records(export)}
    sample = {r["id"]: r for r in records(os.path.join(OUT, f"{NAME}.jsonl"))}
    missing = set(sample) - set(ann)
    unconfirmed = [i for i in sample if i in ann and not ann[i].get("confirmed")]
    work = os.path.join(OUT, "scoring")
    os.makedirs(work, exist_ok=True)
    ann_path = os.path.join(work, "annotator.jsonl")
    with open(ann_path, "w", encoding="utf-8", newline="\n") as fh:
        for i in sorted(sample):
            r = ann.get(i, {"label": []})
            assert i not in ann or ann[i]["text"] == sample[i]["text"], i
            fh.write(json.dumps({"id": i, "text": sample[i]["text"], "label": r["label"]}, ensure_ascii=False) + "\n")
    gold_path = os.path.join(work, "gold.jsonl")
    with open(gold_path, "w", encoding="utf-8", newline="\n") as fh:
        for export_name, gold, _ in STRATA:
            ids = {i for i, r in sample.items() if r["set"] == export_name}
            for r in records(os.path.join(N, "gold", f"{gold}.jsonl")):
                if r["id"] in ids:
                    fh.write(json.dumps({"id": r["id"], "text": r["text"], "label": r["label"]},
                                        ensure_ascii=False) + "\n")
    print(f"{len(ann)} annotated, {len(missing)} missing, {len(unconfirmed)} not marked done")
    score_py = os.path.join(os.path.dirname(os.path.abspath(__file__)), "score.py")
    # 1. agreement: the annotator scored against the gold (score.py's own report)
    subprocess.run([sys.executable, score_py, gold_path, ann_path], check=True)
    # 2. every model on the sampled paragraphs, against the gold and against the annotator
    import results_table
    pred_dir = os.path.join(N, "predictions")
    lines = [f"# Agreement sample: {NAME}", "",
             f"{len(sample)} paragraphs; annotator file `{os.path.basename(export)}` "
             f"({len(missing)} missing, {len(unconfirmed)} not marked done).", "",
             "Strict mention-level recall / precision / F1, all four types, on the sampled "
             "paragraphs only. Against the annotator is the score no model touched.", "",
             "| | vs gold | vs annotator |", "|---|---|---|"]
    def prf(gold_file, pred_file):
        out = subprocess.run([sys.executable, score_py, gold_file, pred_file], check=True,
                             capture_output=True, text=True, encoding="utf-8").stdout
        js = os.path.splitext(pred_file)[0]
        name = os.path.basename(os.path.dirname(pred_file))
        res = json.load(open(os.path.join(N, "scores", name, os.path.basename(js) + ".json"), encoding="utf-8"))
        a = next(x for x in res["mention_level"]["all_types"] if x["type"] == "all")
        return "%.2f / %.2f / %.2f" % (a["recall"], a["precision"], a["f1"])
    lines.append(f"| annotator | {prf(gold_path, ann_path)} | – |")
    for label, runs in results_table.ROWS:
        run = runs[0]
        pred = os.path.join(pred_dir, f"agreement_{run}", f"{NAME}.jsonl")
        os.makedirs(os.path.dirname(pred), exist_ok=True)
        got = {}
        for export_name, _, _ in STRATA:
            src = os.path.join(pred_dir, run, f"{export_name}.jsonl")
            if os.path.exists(src):
                got.update({r["id"]: r for r in records(src) if r["id"] in sample})
        if len(got) != len(sample):
            lines.append(f"| {label} | – | – |")
            continue
        with open(pred, "w", encoding="utf-8", newline="\n") as fh:
            for i in sorted(got):
                fh.write(json.dumps({"id": i, "text": got[i]["text"], "label": got[i]["label"]},
                                    ensure_ascii=False) + "\n")
        lines.append(f"| {label}{' (seed 42)' if len(runs) > 1 else ''} | {prf(gold_path, pred)} | "
                     f"{prf(ann_path, pred)} |")
    out_md = os.path.join(OUT, f"{NAME}_scores.md")
    with open(out_md, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    print(out_md)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("draw"); sub.add_parser("html")
    s = sub.add_parser("score"); s.add_argument("export")
    args = ap.parse_args()
    {"draw": draw, "html": html}.get(args.cmd, lambda: score(args.export))()


if __name__ == "__main__":
    main()
