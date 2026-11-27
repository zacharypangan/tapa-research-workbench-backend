"""Audit duplicated concepts in the graphs the site currently shows (read-only; TUR-G5).

Download graphs first with docs/turmeric/findings/graph_connections/scripts/fetch_graphs.py, and save
the chosen (material, run) pairs from GET /graph-networks/documents as CHOSEN_JSON.

Usage: python audit_duplicates.py GRAPH_DIR CHOSEN_JSON BACKEND_DIR OUT_JSON
"""
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

GRAPHS, CHOSEN, BACKEND, OUT = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4])
sys.path.insert(0, str(BACKEND))
from app.repository import concept_matching as cm  # noqa: E402  (current committed matcher)

index = {row["run_id"]: row for row in json.loads((GRAPHS / "index.json").read_text())}
chosen = json.loads(CHOSEN.read_text())
runs = sorted({run for _, run in chosen})
titles = {}
combined = {"sources": [], "entities": [], "assertions": [], "alignments": [], "evidence": []}
per_run = {}
for run_id in runs:
    path = GRAPHS / f"{run_id}.json"
    if not path.exists():
        continue
    graph = json.loads(path.read_text())
    prefix = run_id[:8] + ":"
    titles[run_id] = re.sub(r"^GPU graph — ", "", index.get(run_id, {}).get("title") or run_id)[:40]
    remap = lambda value: prefix + value if isinstance(value, str) else value
    for s in graph["sources"]:
        combined["sources"].append({**s, "source_id": remap(s["source_id"]), "title": titles[run_id]})
    for e in graph["entities"]:
        scope = {k: (remap(v) if isinstance(v, str) and k.endswith("_id") else v) for k, v in (e.get("scope") or {}).items()}
        combined["entities"].append({**e, "entity_id": remap(e["entity_id"]), "source_id": remap(e["source_id"]),
                                     "origin_run_id": run_id, "scope": scope})
    for a in graph["assertions"]:
        combined["assertions"].append({**a, "subject_id": remap(a["subject_id"]),
                                       "object_id": remap(a["object_id"]) if a.get("object_id") else None})
    per_run[run_id] = graph
entities = {e["entity_id"]: e for e in combined["entities"]}
degree = Counter()
for a in combined["assertions"]:
    degree[a["subject_id"]] += 1
    if a.get("object_id"):
        degree[a["object_id"]] += 1

# ---------- A. duplicates inside one document ----------
within = []
for run_id, graph in per_run.items():
    groups = defaultdict(list)
    for e in graph["entities"]:
        key = (e.get("entity_type"), cm.normalize(e.get("label_original")))
        if key[1]:
            groups[key].append(e)
    dups = {k: v for k, v in groups.items() if len(v) > 1}
    extra = sum(len(v) - 1 for v in dups.values())
    within.append({"run": run_id[:8], "title": titles[run_id], "entities": len(graph["entities"]),
                   "duplicate_groups": len(dups), "extra_nodes": extra,
                   "examples": sorted(((len(v), k[0], v[0]["label_original"]) for k, v in dups.items()), reverse=True)[:6]})
within.sort(key=lambda r: -r["extra_nodes"])

# ---------- B. what the live matcher joins across documents ----------
groups = cm.concept_groups(combined)
joined_types = Counter(g["entity_type"] for g in groups)
member_count = sum(len(g["entity_ids"]) for g in groups)
joined_ids = {m for g in groups for m in g["entity_ids"]}

# ---------- C. cross-document near-misses the matcher leaves apart ----------
by_name = defaultdict(list)
for e in combined["entities"]:
    key = cm.normalize(e.get("label_original"))
    if len(key) >= 3 and not key.isnumeric():
        by_name[key].append(e)
type_conflicts = []
same_type_unjoined = []
for name, members in by_name.items():
    runs_here = {m["origin_run_id"] for m in members}
    if len(runs_here) < 2:
        continue
    types = Counter(m["entity_type"] for m in members)
    if len(types) > 1:
        type_conflicts.append((len(runs_here), name, dict(types)))
    for etype, count in types.items():
        same = [m for m in members if m["entity_type"] == etype]
        if len({m["origin_run_id"] for m in same}) > 1 and not all(m["entity_id"] in joined_ids for m in same):
            same_type_unjoined.append((len({m["origin_run_id"] for m in same}), etype, name))
type_conflicts.sort(reverse=True)
same_type_unjoined.sort(reverse=True)

# word forms whose spelling differs only by diacritics, case, glottal marks or hyphens
forms = defaultdict(list)
for e in combined["entities"]:
    if e.get("entity_type") == "WordForm":
        loose = cm.normalize(e.get("label_original")).replace(" ", "")
        if len(loose) >= 3:
            forms[loose].append(e)
form_variants = []
for loose, members in forms.items():
    spellings = {cm._form_label(m.get("label_original")) for m in members}
    if len(spellings) > 1 and len({m["origin_run_id"] for m in members}) > 1:
        form_variants.append((len({m["origin_run_id"] for m in members}), loose, sorted(spellings)[:5]))
form_variants.sort(reverse=True)

# OCR-style variants (1/l, 0/o, rn/m) among names across documents
ocr = re.compile(r"[0-9]")
ocr_variants = []
names = {cm.normalize(e.get("label_original")): e for e in combined["entities"]
         if e.get("entity_type") in {"Language", "Place", "WordForm", "Sense", "Concept", "Referent"}}
for label, e in names.items():
    if ocr.search(label) and re.search(r"[a-z]", label):
        fixed = label.translate(str.maketrans({"1": "l", "0": "o", "5": "s"}))
        if fixed != label and fixed in names:
            ocr_variants.append((label, fixed, e.get("entity_type")))

# botanical synonyms and plural/singular pairs across documents
SYNONYMS = [("curcuma longa", "curcuma domestica"), ("alocasia macrorrhizos", "alocasia macrorrhiza"),
            ("cyrtosperma chamissonis", "cyrtosperma merkusii"), ("colocasia esculenta", "caladium colocasia")]
synonym_hits = [(a, b, len(by_name.get(a, [])), len(by_name.get(b, []))) for a, b in SYNONYMS if by_name.get(a) and by_name.get(b)]
plural = []
for name, members in by_name.items():
    if name.endswith("s") and name[:-1] in by_name:
        other = by_name[name[:-1]]
        if {m["origin_run_id"] for m in members} | {m["origin_run_id"] for m in other} and \
                len({m["origin_run_id"] for m in members + other}) > 1:
            plural.append((name[:-1], name, members[0]["entity_type"], other[0]["entity_type"]))

# generic hubs: joined groups with many members (could clutter combined views)
hubs = sorted(((len(g["entity_ids"]), g["account_count"], g["entity_type"], g["label"]) for g in groups), reverse=True)[:12]

report = {
    "runs": len(per_run), "entities": len(combined["entities"]), "assertions": len(combined["assertions"]),
    "within_document": {"total_extra_nodes": sum(r["extra_nodes"] for r in within), "per_document": within},
    "live_matcher": {"groups": len(groups), "members": member_count, "by_type": dict(joined_types),
                     "nodes_after_join": len(combined["entities"]) - member_count + len(groups)},
    "type_conflicts": type_conflicts[:40], "type_conflict_count": len(type_conflicts),
    "same_type_unjoined": same_type_unjoined[:40], "same_type_unjoined_count": len(same_type_unjoined),
    "form_variants": form_variants[:40], "form_variant_count": len(form_variants),
    "ocr_variants": ocr_variants[:20], "synonyms": synonym_hits, "plural_pairs": plural[:30], "hubs": hubs,
}
OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1))
print(json.dumps({k: v for k, v in report.items() if k in ("runs", "entities", "assertions", "live_matcher", "type_conflict_count",
                  "same_type_unjoined_count", "form_variant_count")}, ensure_ascii=False))
print("within-document extra nodes:", report["within_document"]["total_extra_nodes"])
for r in within[:12]:
    print(f"  {r['title'][:34]:34} {r['entities']:4} entities, {r['duplicate_groups']:3} dup groups, +{r['extra_nodes']:3} extra  e.g. {r['examples'][:3]}")
