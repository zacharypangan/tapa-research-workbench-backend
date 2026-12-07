"""Command line: import a findings package and make a release.

    python -m app.inquiry import docs/turmeric/findings/findings_bundle.json \
        --label turmeric-findings --visibility private
    python -m app.inquiry release turmeric-findings
    python -m app.inquiry list
    python -m app.inquiry --root /tmp/turmeric-exploration explore-turmeric \
        docs/turmeric/findings/findings_bundle.json --label turmeric-exploration
    python -m app.inquiry integrate turmeric-findings turmeric-exploration --label turmeric-integrated
    python -m app.inquiry cldf turmeric-integrated --out turmeric-integrated-cldf.zip
    python -m app.inquiry audit-paper docs/turmeric/k2010-audit
    python -m app.inquiry attach-paper k2010-claim-audit docs/turmeric/k2010-audit/anchors.json \
        --material <library material id> --file <its PDF file id> --pdf <that PDF, to check its hash>

    python -m app.inquiry attach-ai k2010-claim-audit docs/turmeric/k2010-audit/ai_inference.json

`attach-ai` puts a results file from docs/turmeric/k2010-audit/ai_infer.py in as the labelled AI-inference layer.

    python -m app.inquiry attach-reading k2010-claim-audit docs/turmeric/k2010-audit/reading.json

`attach-reading` puts the data behind the paper reader's reading instructions (reading_build.py) in as a layer.

`release` makes the same release as the API route, exploration and provenance fields included.

The store root defaults to <REPOSITORY_STORAGE_ROOT>/inquiries (override with --root).
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from .importer import import_findings_bundle
from .release import build_view
from .store import InquiryStore
from .view_extras import add_exploration_fields

TURMERIC_TITLE = "Rebuilding the findings of Kikusawa (2010), the 2009 slides and Kikusawa & Reid (2007)"
TURMERIC_QUESTION = ("Recreate every finding in the three documents and show the data points, references and "
                     "reasoning that support each one.")


def default_root() -> Path:
    from app.repository.settings import STORAGE_ROOT
    return Path(os.getenv("INQUIRY_STORAGE_ROOT", os.path.join(STORAGE_ROOT, "inquiries")))


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m app.inquiry")
    ap.add_argument("--root", type=Path, default=None)
    sub = ap.add_subparsers(dest="cmd", required=True)
    imp = sub.add_parser("import")
    imp.add_argument("bundle", type=Path)
    imp.add_argument("--label", default="turmeric-findings")
    imp.add_argument("--title", default=TURMERIC_TITLE)
    imp.add_argument("--question", default=TURMERIC_QUESTION)
    imp.add_argument("--scope", default="All three plants (Alocasia, Cyrtosperma, turmeric) and all of KR2007")
    imp.add_argument("--visibility", choices=["private", "link", "public"], default="private")
    explore = sub.add_parser("explore-turmeric", help="Create a separate draft exploration; never releases it")
    explore.add_argument("bundle", type=Path)
    explore.add_argument("--label", default="turmeric-exploration")
    explore.add_argument("--external-candidates", type=Path, default=None,
                         help="Local draft external context manifest; performs no network requests")
    audit = sub.add_parser("audit-paper", help="Create a draft claim-by-claim audit of one paper; never releases it")
    audit.add_argument("package", type=Path, help="Audit package folder, e.g. docs/turmeric/k2010-audit")
    audit.add_argument("--label", default=None, help="Defaults to the package's inquiry_label")
    attach = sub.add_parser("attach-paper", help="Put the paper's highlight boxes into an inquiry; never releases it")
    attach.add_argument("ref")
    attach.add_argument("anchors", type=Path, help="anchors.json written by anchor_paper.py")
    attach.add_argument("--material", required=True, help="Library material that holds the PDF")
    attach.add_argument("--file", required=True, help="The PDF's file id in that material")
    attach.add_argument("--pdf", type=Path, default=None, help="A copy of that PDF; its hash must match the boxes")
    attach_ai = sub.add_parser("attach-ai", help="Put AI-inference results in as a labelled layer; never releases it")
    attach_ai.add_argument("ref")
    attach_ai.add_argument("results", type=Path, help="results written by docs/turmeric/k2010-audit/ai_infer.py")
    attach_rd = sub.add_parser("attach-reading", help="Put the reading-tools data in as a layer; never releases it")
    attach_rd.add_argument("ref")
    attach_rd.add_argument("data", type=Path, help="reading.json written by docs/turmeric/k2010-audit/reading_build.py")
    integ = sub.add_parser("integrate", help="Join a replication inquiry and its exploration; never releases it")
    integ.add_argument("replication")
    integ.add_argument("exploration")
    integ.add_argument("--label", default="turmeric-integrated")
    integ.add_argument("--visibility", choices=["private", "link", "public"], default="private")
    cl = sub.add_parser("cldf", help="Write a saved release as a CLDF Wordlist zip with its provenance")
    cl.add_argument("ref")
    cl.add_argument("--release", default="latest")
    cl.add_argument("--out", type=Path, required=True)
    rel = sub.add_parser("release")
    rel.add_argument("ref")
    rel.add_argument("--reviewed-only", action="store_true")
    sub.add_parser("list")
    args = ap.parse_args()

    store = InquiryStore(args.root or default_root())
    if args.cmd == "import":
        result = import_findings_bundle(store, args.bundle, label=args.label, title=args.title,
                                        question=args.question, scope=args.scope, visibility=args.visibility,
                                        actor="cli-import")
        release = store.save_release(args.label, build_view(store, args.label), actor="cli-import", include_drafts=True)
        print(json.dumps({"inquiry_id": result["inquiry"]["inquiry_id"], "counts": result["counts"],
                          "release": release["release_id"]}, indent=1))
    elif args.cmd == "explore-turmeric":
        from .exploration import build_turmeric_exploration
        try:
            result = build_turmeric_exploration(store, args.bundle, label=args.label,
                                               external_candidates=args.external_candidates)
        except (OSError, ValueError) as exc:
            ap.error(str(exc))
        print(json.dumps({"inquiry_id": result["inquiry"]["inquiry_id"], "label": args.label,
                          "baseline_counts": result["baseline_counts"], "added": result["added"],
                          "release_created": False}, indent=1))
    elif args.cmd == "audit-paper":
        from .paper_audit import build_paper_audit
        try:
            result = build_paper_audit(store, args.package, label=args.label)
        except (OSError, ValueError) as exc:
            ap.error(str(exc))
        print(json.dumps({"inquiry_id": result["inquiry"]["inquiry_id"], "label": result["inquiry"]["label"],
                          "visibility": result["inquiry"]["visibility"], "counts": result["counts"],
                          "release_created": False}, indent=1))
    elif args.cmd == "attach-paper":
        import hashlib
        from .paper_audit import attach_paper
        try:
            sha = hashlib.sha256(args.pdf.read_bytes()).hexdigest() if args.pdf else None
            result = attach_paper(store, args.ref, json.loads(args.anchors.read_text(encoding="utf-8")),
                                  material_id=args.material, file_id=args.file, pdf_sha256=sha)
        except (OSError, ValueError, KeyError) as exc:
            ap.error(str(exc))
        print(json.dumps({"inquiry_id": result["inquiry"]["inquiry_id"], "revision": result["inquiry"]["revision"],
                          "placed": result["placed"], "unplaced": result["unplaced"], "release_created": False}, indent=1))
    elif args.cmd == "attach-ai":
        from .ai_inference import attach_ai_inference
        try:
            result = attach_ai_inference(store, args.ref, json.loads(args.results.read_text(encoding="utf-8")))
        except (OSError, ValueError, KeyError) as exc:
            ap.error(str(exc))
        print(json.dumps({"inquiry_id": result["inquiry"]["inquiry_id"], "revision": result["inquiry"]["revision"],
                          "items": result["items"], "failed": result["failed"], "release_created": False}, indent=1))
    elif args.cmd == "attach-reading":
        from .reading import attach_reading
        try:
            result = attach_reading(store, args.ref, json.loads(args.data.read_text(encoding="utf-8")))
        except (OSError, ValueError, KeyError) as exc:
            ap.error(str(exc))
        print(json.dumps({"inquiry_id": result["inquiry"]["inquiry_id"], "revision": result["inquiry"]["revision"],
                          "trees": result["trees"], "tables": result["tables"], "rows": result["rows"],
                          "release_created": False}, indent=1))
    elif args.cmd == "integrate":
        from .integration import build_integrated
        try:
            result = build_integrated(store, args.replication, args.exploration, label=args.label,
                                      visibility=args.visibility)
        except (OSError, ValueError) as exc:
            ap.error(str(exc))
        print(json.dumps({"inquiry_id": result["inquiry"]["inquiry_id"], "label": args.label,
                          "revision": result["inquiry"]["revision"], "counts": result["counts"],
                          "release_created": False}, indent=1))
    elif args.cmd == "cldf":
        from .cldf import dataset_zip
        snap = store.release_view(args.ref, args.release)
        data = dataset_zip(snap)
        args.out.write_bytes(data)
        print(json.dumps({"release": snap["release"]["release_id"], "out": str(args.out), "bytes": len(data)}, indent=1))
    elif args.cmd == "release":
        include = not args.reviewed_only
        view = add_exploration_fields(build_view(store, args.ref, include), store, args.ref, include)
        print(json.dumps(store.save_release(args.ref, view, "cli", include), indent=1))
    else:
        for m in store.list():
            print(m["label"], m["inquiry_id"], m["visibility"], f"rev {m['revision']}", m["title"])


if __name__ == "__main__":
    main()
