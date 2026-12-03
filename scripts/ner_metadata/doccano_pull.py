"""Pull one doccano project's labels into the export's JSONL shape. Read-only.

    {"id": "<article>#pN", "text": ..., "label": [[start, end, type], ...],
     "confirmed": bool}

The id is the one corpus.py exported (doccano keeps it in the example's meta). Span
edges are trimmed of whitespace (doccano selections often take the space after a
word) and the count of trimmed spans is printed. Nothing in doccano is changed.

Credentials come from the environment, never from this file:
    DOCCANO_URL (default http://localhost:8000), DOCCANO_USER, DOCCANO_PASSWORD

Usage:
    .venv/Scripts/python.exe scripts/ner_metadata/doccano_pull.py setser_test_ner \
        internal/ner_metadata/gold/setser_test_isaac.jsonl
"""

import http.cookiejar
import json
import os
import sys
import urllib.error
import urllib.request

URL = os.environ.get("DOCCANO_URL", "http://localhost:8000").rstrip("/")


class Client:
    def __init__(self):
        user, pw = os.environ.get("DOCCANO_USER"), os.environ.get("DOCCANO_PASSWORD")
        if not user or not pw:
            sys.exit("set DOCCANO_USER and DOCCANO_PASSWORD")
        self.jar = http.cookiejar.CookieJar()
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        try:                                             # a GET only sets the CSRF
            self.op.open(URL + "/v1/auth/login/")        # cookie; doccano answers 405
        except urllib.error.HTTPError as e:
            if e.code != 405:
                raise
        csrf = next((c.value for c in self.jar if c.name == "csrftoken"), "")
        req = urllib.request.Request(
            URL + "/v1/auth/login/",
            data=json.dumps({"username": user, "password": pw}).encode(),
            headers={"Content-Type": "application/json", "X-CSRFToken": csrf,
                     "Referer": URL + "/"})
        self.op.open(req)

    def get(self, path):
        with self.op.open(URL + path) as r:
            return json.load(r)


def trim(text, start, end):
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end


def pull(project_name):
    c = Client()
    projects = c.get("/v1/projects?limit=1000")
    projects = projects.get("results", projects)
    match = [p for p in projects if p["name"] == project_name]
    if len(match) != 1:
        sys.exit(f"{len(match)} projects named {project_name}")
    pid = match[0]["id"]
    types = {t["id"]: t["text"] for t in c.get(f"/v1/projects/{pid}/span-types")}
    records, trimmed, offset = [], 0, 0
    while True:
        page = c.get(f"/v1/projects/{pid}/examples?limit=100&offset={offset}")
        for ex in page["results"]:
            text = ex["text"]
            label = []
            for s in c.get(f"/v1/projects/{pid}/examples/{ex['id']}/spans"):
                a, b = trim(text, s["start_offset"], s["end_offset"])
                trimmed += (a, b) != (s["start_offset"], s["end_offset"])
                label.append([a, b, types[s["label"]]])
            records.append({"id": (ex.get("meta") or {}).get("id"), "text": text,
                            "label": sorted(label),
                            "confirmed": bool(ex.get("is_confirmed"))})
        offset += len(page["results"])
        if not page.get("next") or not page["results"]:
            break
    return records, trimmed


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    records, trimmed = pull(sys.argv[1])
    os.makedirs(os.path.dirname(os.path.abspath(sys.argv[2])), exist_ok=True)
    with open(sys.argv[2], "w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    labelled = sum(bool(r["label"]) for r in records)
    print(f"{len(records)} paragraphs, {labelled} with labels, "
          f"{sum(len(r['label']) for r in records)} spans, "
          f"{sum(r['confirmed'] for r in records)} confirmed, {trimmed} spans trimmed")
    print(sys.argv[2])


if __name__ == "__main__":
    main()
