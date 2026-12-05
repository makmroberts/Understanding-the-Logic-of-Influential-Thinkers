"""Download the served entity model into internal/, for a checkout that does not have it.

The model is not in the repository (about 710 MB). served_model.json lists its files with their
sizes and sha256; each file is downloaded, checked against that hash and only then kept. A file
already present with the right hash is left alone, so the command can be repeated.

Usage:
    python scripts/ner_metadata/fetch_model.py            # download what is missing
    python scripts/ner_metadata/fetch_model.py --check    # only compare what is on disk
    NER_MODEL_SOURCE=<url or folder> python ...           # another copy of the same files
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SPEC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "served_model.json")


def file_sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(source, name, dest):
    """Copy or download one file to dest + '.part'; returns that path."""
    part = dest + ".part"
    if os.path.isdir(source):
        shutil.copyfile(os.path.join(source, name), part)
        return part
    url = source.rstrip("/") + "/" + name
    req = urllib.request.Request(url, headers={"User-Agent": "kol-fetch-model/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp, open(part, "wb") as out:
        total, done, step = int(resp.headers.get("Content-Length") or 0), 0, 0
        while chunk := resp.read(1 << 20):
            out.write(chunk)
            done += len(chunk)
            if total and done * 10 // total > step:
                step = done * 10 // total
                print(f"  {name}: {step * 10}%", flush=True)
    return part


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="download nothing; report what is missing or different")
    args = ap.parse_args()

    with open(SPEC, encoding="utf-8") as fh:
        spec = json.load(fh)
    source = os.environ.get("NER_MODEL_SOURCE") or spec["source"]
    target = os.path.join(ROOT, *spec["target"].split("/"))
    todo = []
    for f in spec["files"]:
        dest = os.path.join(target, f["name"])
        if os.path.exists(dest) and os.path.getsize(dest) == f["bytes"] and file_sha(dest) == f["sha256"]:
            continue
        todo.append((f, dest, "different" if os.path.exists(dest) else "missing"))
    if not todo:
        print(f"{spec['run_name']}: all {len(spec['files'])} files present and matching")
        return
    if args.check:
        for f, _, why in todo:
            print(f"{why}: {f['name']}")
        sys.exit(1)

    os.makedirs(target, exist_ok=True)
    for f, dest, why in todo:
        if why == "different":
            sys.exit(f"{dest} exists but is not the listed file; move it away first "
                     "(a file already there is never overwritten)")
        print(f"{f['name']} ({f['bytes'] / 2**20:.1f} MB)", flush=True)
        try:
            part = fetch(source, f["name"], dest)
        except (urllib.error.URLError, OSError) as e:
            sys.exit(f"could not get {f['name']} from {source}: {e}")
        got = file_sha(part)
        if got != f["sha256"]:
            os.remove(part)
            sys.exit(f"{f['name']}: sha256 {got} is not the listed {f['sha256']}; nothing kept")
        os.replace(part, dest)
    print(f"{spec['run_name']}: ready in {os.path.relpath(target, ROOT)}")


if __name__ == "__main__":
    main()
