"""Download candidate graphs of every saved run (sequential reads; hosted backend stalls under parallel load)."""
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = "https://tapa-turmeric-backend-turmeric.up.railway.app/api/v1"
OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=120) as response:
        return json.load(response)


runs, offset = [], 0
while True:
    page = get(f"/research-runs?limit=50&offset={offset}")
    runs.extend(page["items"])
    offset += len(page["items"])
    if not page["items"] or offset >= page.get("total", 0):
        break
index = []
for run in runs:
    if not run.get("has_saved_candidates"):
        continue
    detail = get("/research-runs/" + run["run_id"])
    artifacts = set(detail.get("artifacts", []))
    name = next((n for n in ("graph_input.json", "validated_preview.json") if n in artifacts), None)
    if not name:
        continue
    target = OUT / f"{run['run_id']}.json"
    if not target.exists():
        data = get(f"/research-runs/{run['run_id']}/artifacts/{urllib.parse.quote(name)}")
        target.write_text(json.dumps(data, ensure_ascii=False))
    data = json.loads(target.read_text())
    index.append({"run_id": run["run_id"], "title": detail.get("title"), "status": detail.get("status"),
                  "created_at": detail.get("created_at"), "artifact": name,
                  "processing_mode": detail.get("processing_mode"),
                  "documents": detail.get("documents"),
                  "entities": len(data.get("entities", [])), "assertions": len(data.get("assertions", []))})
    print(f"{run['run_id'][:8]} {detail.get('status'):18} {name:22} e={index[-1]['entities']:5} a={index[-1]['assertions']:5} {str(detail.get('title'))[:60]}", flush=True)
(OUT / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1))
print(len(runs), "runs listed;", len(index), "with candidate graphs")
