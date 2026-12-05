"""Command line.

  python -m annotate run --doc setser_2025-09-12_trump-shock-that-wasnt
  python -m annotate run --url https://www.cfr.org/articles/<slug>
  python -m annotate run --doc <doc> --model gpt-6-sol        # one model for all three steps
  python -m annotate run --doc <doc> --repeat 1               # ask again, for the consistency report
  python -m annotate run --doc <doc> --oracle                 # links and facets on the hand-drawn boxes
  python -m annotate batch urls.txt --dry-run                 # many articles: what it would cost
  python -m annotate batch urls.txt --limit 5 --budget 2      # run them, one report
  python -m annotate ask "Will tariffs reduce the trade deficit?"   # claims that bear on it, cited
  python -m annotate kb                                       # re-add model articles to kb/ and export
  python -m annotate report                                   # evaluation.md across runs, in the experiments folder
  python -m annotate profile                                  # what a hand-drawn map looks like
"""
from __future__ import annotations

import argparse
import json
import sys

from .llm import GatewayError


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass
    ap = argparse.ArgumentParser(prog="annotate", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="map one article")
    g = r.add_mutually_exclusive_group(required=True)
    g.add_argument("--doc")
    g.add_argument("--url")
    r.add_argument("--model")
    r.add_argument("--repeat", type=int, default=0)
    r.add_argument("--oracle", action="store_true")
    r.add_argument("--tag", help="name of a prompt or settings variant under test; the run is an experiment")
    r.add_argument("--rerun", action="store_true",
                   help="replace the article's existing map when mapping it again needs the model")
    b = sub.add_parser("batch", help="map many articles, one after another, with one report")
    b.add_argument("items", nargs="*", help="article URLs, local:// addresses, doc IDs, or text "
                   "files listing them one per line (# starts a comment)")
    b.add_argument("--pending", action="store_true",
                   help="also every article that has a metadata record and no map yet")
    b.add_argument("--limit", type=int, help="stop after this many articles")
    b.add_argument("--budget", type=float, help="start no new article once this many USD are spent")
    b.add_argument("--rerun", action="store_true",
                   help="replace existing maps when mapping again needs the model (default: keep them)")
    b.add_argument("--dry-run", action="store_true",
                   help="fetch the text, call no model: list what would run and estimate the cost")
    q = sub.add_parser("ask", help="retrieve the claims in the maps that bear on a question; no model")
    q.add_argument("question", nargs="+")
    q.add_argument("-n", "--per-section", type=int, default=3, help="claims shown per role group")
    q.add_argument("--tag", action="append", metavar="FACET/TERM",
                   help="only claims tagged with it, such as country/china (repeatable)")
    q.add_argument("--author", help="only articles by an author whose name contains this")
    q.add_argument("--doc", help="only this article")
    q.add_argument("--anyway", action="store_true",
                   help="show the nearest claims even when the maps hold little of the question")
    q.add_argument("--json", action="store_true")
    sub.add_parser("kb", help="put model-annotated articles into kb/data and export")
    sub.add_parser("report", help="evaluation across runs")
    sub.add_parser("profile", help="the corpus profile the completeness check uses")
    a = ap.parse_args()

    if a.cmd == "run":
        from .llm import MapKept
        from .pipeline import StepFailed, run
        try:
            out = run(a.doc, a.url, a.model, a.repeat, a.oracle, a.tag, a.rerun)
        except MapKept as e:
            sys.exit(f"kept: {e}")
        except (GatewayError, StepFailed) as e:
            sys.exit(f"stopped: {e}")
        print(f"done: {out}")
        for name in ("review.md", "evaluation.md"):
            if (out / name).exists():
                print(f"  {name}")
    elif a.cmd == "batch":
        from .batch import batch
        sys.exit(batch(a.items, a.pending, a.limit, a.budget, a.dry_run, a.rerun))
    elif a.cmd == "ask":
        from .ask import ask, render
        r = ask(" ".join(a.question), a.per_section, a.tag, a.author, a.doc, a.anyway)
        print(json.dumps(r, ensure_ascii=False, indent=1) if a.json else render(r))
    elif a.cmd == "kb":
        from .config import workspace
        if workspace():                                # kb/ and the vault are the team's versioned files
            sys.exit("annotate kb rewrites the versioned kb/ and vault, and would do it from the "
                     f"workspace's runs only: unset KOL_WORKSPACE ({workspace()}) to run it")
        from .kb import into_kb
        print(json.dumps(into_kb(), indent=1))
    elif a.cmd == "report":
        from .evaluate import report
        print(f"wrote {report()}")
    elif a.cmd == "profile":
        from .config import profile
        print(json.dumps(profile(), indent=1))


if __name__ == "__main__":
    main()
