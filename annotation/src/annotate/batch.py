"""Many articles, one after another, with one report.

Each article goes through the same `run` as a single one, so a batch adds no second way of
mapping. An article that stops (no parser for its site, a step that fails its checks) is
recorded and the batch goes on. The service itself failing (no key, rate limit, out of reach)
stops the batch: the rest would fail the same way, and running the same command again picks up
from the saved answers.

--dry-run fetches the text and builds each article's first prompt, calls no model, and says
which articles already have a saved first answer and what the rest would cost. The estimate is
a range, from the committed runs (settings.yaml `estimate`), not a quote.
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

from . import boxes as B
from .article import _urls, load, same_url
from .config import ROOT, model_slug, ontology, path, priced, settings, workspace
from . import llm
from .llm import Gateway, GatewayError, MapKept, RequestRefused
from .record import entities_read


def read_items(items: list[str], pending: bool) -> list[str]:
    """URLs, local:// addresses and doc IDs, in the order given, each once. A name that is a
    file is read as a list, one per line."""
    out: list[str] = []
    for it in items:
        # a list file is looked for where the command runs, then from the repository root
        f = next((c for c in (Path(it), ROOT.parent / it) if "://" not in it and c.is_file()), None)
        # a doc ID may hold a dot, so only a path or a list-like ending counts as a missing file
        if f is None and "://" not in it and ("/" in it or "\\" in it
                                              or Path(it).suffix.lower() in (".txt", ".csv", ".lst", ".list")):
            raise SystemExit(f"{it}: no such list file (looked in {Path.cwd()} and {ROOT.parent})")
        if f is not None:
            for line in f.read_text(encoding="utf-8-sig").splitlines():
                line = line.strip()
                if line and not line.startswith("#"):
                    out.append(line.split(" #", 1)[0].strip())
        else:
            out.append(it)
    if pending:                                         # ingested or downloaded, not yet mapped
        mapped = {same_url(json.loads(f.read_text(encoding="utf-8"))["article"]["url"])
                  for f in path("articles").glob("*/*/annotation.json")}
        mapped |= {same_url(u) for d, u in _urls().items() if d in out}    # already listed by doc ID
        mapped |= {same_url(u) for u in out if "://" in u}
        for f in sorted(path("records").glob("*.json")):
            url = json.loads(f.read_text(encoding="utf-8"))["article"].get("url")
            if url and same_url(url) not in mapped:
                out.append(url)
    seen, once = set(), []
    for it in out:                                      # a URL with and without its last slash is one
        k = same_url(it) if "://" in it else it
        if k not in seen:
            seen.add(k)
            once.append(it)
    return once


def _args(item: str) -> tuple[str | None, str | None]:
    return (None, item) if "://" in item else (item, None)


def _estimate(item: str) -> dict:
    cfg = settings()
    a = load(*_args(item))
    model = cfg["models"]["boxes"]
    msgs = B.start(a, ontology())
    key = Gateway.key(model, msgs, B.model_for(a, ontology()), cfg["params"].get("boxes", {}))
    row = {"doc": a.doc, "words": sum(len(t.split()) for t in a.paras.values()),
           "saved": Gateway(Path("unused")).saved(key)}
    out = path("articles") / a.doc / model_slug(model)   # an existing map, and what it was asked
    calls = out / "calls.jsonl"
    first = next((json.loads(x) for x in calls.read_text(encoding="utf-8").splitlines()
                  if '"boxes"' in x), None) if calls.exists() else None
    row["mapped"] = (out / "annotation.json").exists()
    row["changed"] = row["mapped"] and (first or {}).get("key") != key
    if not row["saved"]:
        est = cfg["estimate"]
        first = sum(len(m["content"]) for m in msgs) / est["chars_per_token"]
        lo, hi = (priced(model, first * est["tokens_in"][i], first * est["tokens_out"][i]) for i in (0, 1))
        row.update(first_prompt_tokens=round(first), usd_low=lo, usd_high=hi)
    return row


def _result(out: Path) -> dict:
    ann = json.loads((out / "annotation.json").read_text(encoding="utf-8"))
    calls = [json.loads(x) for x in (out / "calls.jsonl").read_text(encoding="utf-8").splitlines()]
    new = [c for c in calls if not c.get("cached")]
    # were the article's entities known when it was mapped? Without them a where-tag cannot be
    # checked against the places found in the text (record.build).
    rec = path("records") / f"{(ann['article'].get('metadata_extension') or {}).get('source_record')}.json"
    record = json.loads(rec.read_text(encoding="utf-8")) if rec.exists() else None
    checked = bool(record) and (entities_read(record) or any(
        e.get("entity_id") for e in (record.get("extensions") or {}).get("entities") or []))
    return {"doc": out.parent.name,
            "boxes": len(ann["nodes"]), "links": len(ann["edges"]),
            "calls": len(calls), "calls_saved": len(calls) - len(new),
            "tokens_in": sum(c.get("tokens_in") or 0 for c in new),
            "tokens_out": sum(c.get("tokens_out") or 0 for c in new),
            "usd": round(sum(c.get("cost_usd") or 0 for c in new), 4),
            "unpriced_calls": sum(c.get("cost_usd") is None for c in new),
            "review": (out / "review.md").exists(), "entities_checked": checked, "folder": str(out)}


def _table(rows: list[dict], cols: list[str]) -> str:
    def cell(v):
        return "" if v is None else ("yes" if v is True else "no" if v is False else str(v))
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    lines += ["| " + " | ".join(cell(r.get(c)).replace("|", "/") for c in cols) + " |" for r in rows]
    return "\n".join(lines)


def batch(items: list[str], pending: bool, limit: int | None, budget: float | None,
          dry_run: bool, rerun: bool = False) -> int:
    from .pipeline import StepFailed, run
    if os.environ.get("ANNOTATE_HAND_MAP_SHAPE", "").strip():
        raise SystemExit("ANNOTATE_HAND_MAP_SHAPE is for one tagged test run (`run --tag <name>`): a "
                         "batch makes official maps, so unset it")
    todo = read_items(items, pending)
    if not todo:
        raise SystemExit("nothing to do: give URLs, doc IDs or a file listing them, or --pending")
    rows, stop = [], None
    llm.SPENT.update(usd=0.0, unpriced=0)               # every new call of this batch, failed articles too
    for n, item in enumerate(todo):
        row = {"item": item}
        rows.append(row)
        if stop or (limit is not None and n >= limit):
            row["status"] = "not run: " + (stop or f"over --limit {limit}")
            continue
        if budget is not None and llm.SPENT["usd"] >= budget and not dry_run:
            stop = f"--budget {budget} reached"
            row["status"] = "not run: " + stop
            continue
        print(f"[{n + 1}/{len(todo)}] {item}", flush=True)
        t0 = time.time()
        try:
            if dry_run:
                row.update(_estimate(item), status="would replay (saved answer)")
                if row["changed"] and not rerun:
                    row.update(status="would keep the existing map (--rerun to replace)", kept=True,
                               usd_low=None, usd_high=None, first_prompt_tokens=None)
                elif not row["saved"]:
                    row["status"] = "would call the model"
            else:
                row.update(_result(run(*_args(item), rerun=rerun)), status="done")
        except MapKept:                                 # not a failure: the saved map stands
            row["status"] = "kept: already mapped, and mapping again would change it (--rerun to replace)"
        except RequestRefused as e:                     # this request, not the service
            row["status"] = f"failed: {e}"
        except GatewayError as e:
            row["status"] = f"stopped: {e}"
            stop = "the model service failed on an earlier article"
        except (StepFailed, SystemExit, subprocess.CalledProcessError) as e:
            row["status"] = f"failed: {e}"
        except Exception as e:                          # one bad article must not end the batch
            row["status"] = f"failed: {type(e).__name__}: {e}"
        row["seconds"] = round(time.time() - t0)

    failed = [r for r in rows if r["status"].startswith(("failed", "stopped"))]
    not_run = [r for r in rows if r["status"].startswith("not run")]
    head = [f"# Batch {'estimate' if dry_run else 'run'}",
            f"{datetime.now(timezone.utc).isoformat(timespec='seconds')} - {len(rows)} articles, "
            f"{len(failed)} failed, {len(not_run)} not run"]
    if dry_run:
        need = [r for r in rows if r.get("saved") is False and not r.get("kept")]
        if not need:
            head.append("no article would call the model: each is saved, or already mapped and kept")
        elif all(r.get("usd_low") is not None for r in need):
            head.append(f"{len(need)} would call the model: about "
                        f"${sum(r['usd_low'] for r in need):.2f} to ${sum(r['usd_high'] for r in need):.2f} "
                        "in all (a range from earlier runs, not a quote)")
        else:
            head.append(f"{len(need)} would call the model; no price is listed for it (settings.yaml `prices`)")
        cols = ["item", "doc", "words", "status", "first_prompt_tokens", "usd_low", "usd_high"]
    else:
        spent, unpriced = llm.SPENT["usd"], llm.SPENT["unpriced"]
        head.append(f"spent ${spent:.2f} on new model calls, those of failed articles included"
                    + (f"; {unpriced} calls had no price and are not counted" if unpriced else ""))
        unchecked = sum(r.get("entities_checked") is False for r in rows)
        if unchecked:
            head.append(f"{unchecked} articles were mapped before their entities were found, so their "
                        "place tags are not checked against the text: run the entity step "
                        "(`kol entities` in the ner image), then this batch again - it replays "
                        "from the saved answers at no cost")
        cols = ["item", "doc", "status", "boxes", "links", "calls", "calls_saved", "tokens_in",
                "tokens_out", "usd", "seconds", "review", "entities_checked"]
    text = "\n\n".join(head) + "\n\n" + _table(rows, cols) + "\n"
    out_dir = (workspace() or ROOT.parent / "internal") / "batches"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + ("_estimate" if dry_run else "")
    (out_dir / f"{stamp}.md").write_text(text, encoding="utf-8")
    (out_dir / f"{stamp}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n" + text + f"\nreport: {out_dir / (stamp + '.md')}")
    return 1 if failed else 0
