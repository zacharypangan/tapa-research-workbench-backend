"""Attach source context (±window chars) to the key graph entries found by connect_graphs.py."""
import json
import re
import sys
import urllib.request
from pathlib import Path

BASE = "https://tapa-turmeric-backend-turmeric.up.railway.app/api/v1"
GRAPHS, CONNECTIONS, CACHE, OUT = (Path(p) for p in sys.argv[1:5])
CACHE.mkdir(parents=True, exist_ok=True)
TOPICS = ("turmeric", "dye/colour", "alocasia/taro", "powder", "ginger")

connections = json.loads(CONNECTIONS.read_text())
wanted = {}
for topic in TOPICS:
    for record in connections["topics"].get(topic, []):
        if not record["kikusawa"]:
            wanted.setdefault((record["run"], record["form"]), {**record, "topics": set()})["topics"].add(topic)
for hit in connections["hits"]:
    if not hit["kikusawa"]:
        wanted.setdefault((hit["run"], hit["form"]), {**hit, "topics": set()})["topics"].add(hit["link"])


def segments(material_id):
    path = CACHE / f"{material_id}.json"
    if not path.exists():
        with urllib.request.urlopen(f"{BASE}/repository/materials/{material_id}/extracted?limit=2000", timeout=180) as response:
            path.write_bytes(response.read())
    return {row["id"]: row for row in json.loads(path.read_text())["segments"]}


graphs = {}
results = []
for (run_id, form), record in sorted(wanted.items(), key=lambda item: item[1]["doc"]):
    graph = graphs.setdefault(run_id, json.loads((GRAPHS / f"{run_id}.json").read_text()))
    entity = next(e for e in graph["entities"] if e["label_original"] == form and e["entity_type"] == "WordForm")
    evidence = {e["evidence_id"]: e for e in graph["evidence"]}[entity["evidence_ids"][0]]
    locator = evidence["locator"]
    segment = segments(locator["material_id"]).get(locator.get("segment_id"))
    context = None
    if segment:
        text = segment["content_text"]
        position = text.find(evidence["text"])
        if position < 0:
            span = evidence["character_locator"]["spans"][0]
            position = span["start"] if span["end"] <= len(text) else -1
        if position >= 0:
            context = re.sub(r"\s+", " ", text[max(0, position - 220):position + len(evidence["text"]) + 220])
    results.append({**{k: v for k, v in record.items() if k != "topics"}, "topics": sorted(record["topics"]),
                    "material_id": locator["material_id"], "page_ref": locator.get("page_ref"),
                    "source_file": locator.get("source_locator"), "context": context})
    print(f"[{record['doc'][:16]}] {form[:22]!r} p={locator.get('page_ref')} :: {(context or '—')[:330]}\n", flush=True)
OUT.write_text(json.dumps(results, ensure_ascii=False, indent=1))
