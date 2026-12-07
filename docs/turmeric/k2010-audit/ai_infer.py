"""Run AI inference over the K2010 audit items that lack evidence (TUR-K10-AI, owner request 7 Dec 2026).

    REPOSITORY_STORAGE_ROOT=<store> python docs/turmeric/k2010-audit/ai_infer.py \
        --ollama http://127.0.0.1:11447 [--only K10-p05-04] [--workers 3]

Targets: items whose audit verdict is not_checkable, leap or author_speculation (owner's choice: "The 27 gaps").
Model: qwen3:8b on the STL GPU workstation (owner's choice), reached through the tunnel that run_ai.sh opens.
Evidence: held Library texts through the hosted Library's text search (read-only, one request at a time) plus ACD and
POLLEX lookups (owner's choice: "Held + open databases"). Web pages are only listed as leads, never fetched.

Writes ai_inference.json next to this file, after every item, and skips items already done, so a stopped run resumes.
Nothing is posted anywhere: attach the file with `python -m app.inquiry attach-ai`.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import threading
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))  # the backend root
from app.inquiry.__main__ import default_root  # noqa: E402
from app.inquiry.ai_inference import METHOD, TARGET_VERDICTS, infer_item, now, ollama_chat, recheck, targets  # noqa: E402
from app.inquiry.release import build_view  # noqa: E402
from app.inquiry.sources import Fetcher  # noqa: E402
from app.inquiry.store import InquiryStore  # noqa: E402

LABEL = "k2010-claim-audit"
API = "https://tapa-turmeric-backend-turmeric.up.railway.app/api/v1"
# The paper and the 2009 slides of the same talk: never evidence for the paper's own claims.
PAPER_TITLE = "Movement of People and Plants in the Pacific"
EXCLUDED = {"cd9a8abe-141c-479f-bca9-eb532c555986", "9105363a-2488-4f6c-b8ea-bad80edf0801"}


# How a held work writes things, so searches can match its text (read from the works themselves).
SOURCE_NOTES = {"bender2003": "writes languages as capitalised abbreviations in brackets, e.g. KIR for Kiribati, "
                              "MRS for Marshallese, PMC for Proto-Micronesian, POC for Proto-Oceanic"}


def held_sources() -> list[dict[str, str]]:
    rows = csv.DictReader((HERE / "references.csv").open(encoding="utf-8"))
    return [{"ref_id": r["ref_id"], "citation": r["citation"], "material_id": r["hosted_material_id"],
             "note": SOURCE_NOTES.get(r["ref_id"], "")}
            for r in rows if r["holding"] == "held_text" and r["hosted_material_id"]
            and r["hosted_material_id"] not in EXCLUDED]


def library_search(api: str):
    lock = threading.Lock()  # the hosted backend stalls under parallel reads

    def search(terms: str, material_id: str | None) -> list[dict]:
        params = {"q": terms, "limit": "8", **({"material_id": material_id} if material_id else {})}
        with lock:
            with urllib.request.urlopen(f"{api}/repository/search?{urllib.parse.urlencode(params)}", timeout=60) as r:
                hits = json.loads(r.read().decode("utf-8")).get("results", [])
        return [h for h in hits if PAPER_TITLE not in (h.get("material_title") or "")]
    return search


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ollama", required=True, help="local Ollama endpoint, e.g. the run_ai.sh tunnel")
    ap.add_argument("--model", default="qwen3:8b")
    ap.add_argument("--api", default=API, help="the Library to search (read-only)")
    ap.add_argument("--out", type=Path, default=HERE / "ai_inference.json")
    ap.add_argument("--only", nargs="*", default=None, help="item ids to run")
    ap.add_argument("--redo", action="store_true", help="run items again even if done")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--recheck", action="store_true", help="apply the current validator to saved results; no model")
    args = ap.parse_args()

    view = build_view(InquiryStore(default_root()), LABEL, True)
    by_label = {f["id"]: f for f in view["findings"]}
    todo = [f for f in targets(view) if args.only is None or f["id"] in args.only]
    results = json.loads(args.out.read_text(encoding="utf-8")) if args.out.is_file() else {}
    results.update(method=METHOD, model=args.model, inquiry=LABEL, scope=list(TARGET_VERDICTS),
                   where="local Ollama on the STL GPU workstation (no cloud model)")
    items = results.setdefault("items", {})
    if args.recheck:
        for label, result in items.items():
            items[label] = recheck(result, by_label[label], by_label)
        results["rechecked_at"] = now()
        args.out.write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"rechecked {len(items)} saved results -> {args.out}")
        return
    if not args.redo:
        todo = [f for f in todo if items.get(f["id"], {}).get("status") != "ok"]
    print(f"{len(todo)} items to run of {len(targets(view))} targets", flush=True)

    chat = ollama_chat(args.ollama, args.model)
    search = library_search(args.api)
    fetcher = Fetcher(HERE.parents[2] / "storage" / "source-cache", min_interval=1.5)
    held = held_sources()
    save = threading.Lock()

    def run(finding: dict) -> dict:
        return infer_item(finding, by_label, chat=chat, search=search, fetcher=fetcher, held=held,
                          excluded=EXCLUDED, model=args.model)

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futures = {pool.submit(run, f): f["id"] for f in todo}
        for future in as_completed(futures):
            label = futures[future]
            try:
                result = future.result()
            except Exception as exc:  # the model endpoint failed: keep going, record the item as failed
                result = {"item": label, "status": "failed", "errors": [f"{type(exc).__name__}: {exc}"[:200]]}
            with save:
                items[label] = result
                results["run_at"] = now()
                args.out.write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            got = len(result.get("gathered", []))
            print(f"{label}: {result['status']} gap={result.get('gap', '-')} pieces={got} "
                  f"steps={len(result.get('steps', []))} notes={len(result.get('validator_notes', []))}", flush=True)
    ok = sum(1 for r in items.values() if r.get("status") == "ok")
    print(f"done: {ok} ok, {len(items) - ok} failed -> {args.out}")


if __name__ == "__main__":
    main()
