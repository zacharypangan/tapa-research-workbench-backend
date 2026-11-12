"""Create reviewable table proposals and coverage files without submitting them."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.repository.turmeric_pilot.ingest import build_table_proposals


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batches", type=Path, help="Existing primary_batches.json")
    parser.add_argument("output_directory", type=Path, help="Fresh directory for review outputs")
    for field in ("form", "gloss", "place", "source"):
        parser.add_argument(f"--{field}-column", required=True, help=f"Exact {field} header")
    args = parser.parse_args()
    try:
        batches = json.loads(args.batches.read_text(encoding="utf-8"))
        mapping = {field: getattr(args, f"{field}_column") for field in ("form", "gloss", "place", "source")}
        submission, coverage = build_table_proposals(batches, mapping)
        args.output_directory.mkdir(mode=0o700)
        try:
            for name, value in (("responses.json", submission), ("coverage.json", coverage)):
                (args.output_directory / name).write_text(
                    json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except OSError:
            shutil.rmtree(args.output_directory)
            raise
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"Wrote proposal and coverage files in {args.output_directory}")


if __name__ == "__main__":
    main()
