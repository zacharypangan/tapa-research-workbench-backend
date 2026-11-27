"""Command line: import a findings package and make a release.

    python -m app.inquiry import docs/turmeric/findings/findings_bundle.json \
        --label turmeric-findings --visibility private
    python -m app.inquiry release turmeric-findings
    python -m app.inquiry list
    python -m app.inquiry --root /tmp/turmeric-exploration explore-turmeric \
        docs/turmeric/findings/findings_bundle.json --label turmeric-exploration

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
    elif args.cmd == "release":
        include = not args.reviewed_only
        print(json.dumps(store.save_release(args.ref, build_view(store, args.ref, include), "cli", include), indent=1))
    else:
        for m in store.list():
            print(m["label"], m["inquiry_id"], m["visibility"], f"rev {m['revision']}", m["title"])


if __name__ == "__main__":
    main()
