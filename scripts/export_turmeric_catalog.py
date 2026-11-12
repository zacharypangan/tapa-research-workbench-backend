"""Export one approved turmeric edition as CLDF tables for the map catalog."""

import argparse
import json
import shutil
import tempfile
from pathlib import Path

from app.repository.turmeric_pilot.export import build_catalog_dataset

LAYERS = ("attestations", "cultivation", "trade", "archaeology")


def export_edition(edition_dir: Path, output_dir: Path, *, dataset=None, allow_synthetic=False, parquet=False) -> dict:
    source, target = Path(edition_dir), Path(output_dir).absolute()
    if target.exists() or target.is_symlink():
        raise ValueError("The output directory must not already exist")
    if not target.parent.is_dir():
        raise ValueError("The output directory's parent must exist")
    edition = json.loads((source / "edition.json").read_text(encoding="utf-8"))
    layers = {name: json.loads((source / "gis" / f"{name}.geojson").read_text(encoding="utf-8")) for name in LAYERS}
    files = build_catalog_dataset(edition, layers, dataset=dataset, allow_synthetic=allow_synthetic)
    staging = Path(tempfile.mkdtemp(prefix=".turmeric-export-", dir=target.parent))
    try:
        for path, data in files.items():
            (staging / path).parent.mkdir(parents=True, exist_ok=True)
            (staging / path).write_bytes(data)
        if parquet:
            import pandas
            for path in files:
                if path.endswith(".csv"):
                    frame = pandas.read_csv(staging / path, dtype=str, keep_default_na=False)
                    frame = frame.astype({c: float for c in ("Latitude", "Longitude") if c in frame})
                    out = staging / "parquet" / Path(path).with_suffix(".parquet")
                    out.parent.mkdir(parents=True, exist_ok=True)
                    frame.to_parquet(out, engine="pyarrow", index=False)
        staging.rename(target)
    finally:
        if staging.exists():
            shutil.rmtree(staging)
    return json.loads(files["export-manifest.json"])


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("edition_dir", type=Path, help="Directory with edition.json and gis/*.geojson")
    parser.add_argument("output_dir", type=Path, help="New local directory for the catalog dataset")
    parser.add_argument("--dataset", help="Dataset name (default: turmeric_<edition id prefix>)")
    parser.add_argument("--allow-synthetic", action="store_true", help="Permit a synthetic edition (synthetic_ prefix)")
    parser.add_argument("--parquet", action="store_true", help="Also write every CSV as parquet (needs pyarrow)")
    args = parser.parse_args(argv)
    if args.parquet:
        try:
            import pyarrow  # noqa: F401
        except ImportError:
            parser.exit(1, "--parquet needs pyarrow, which is not installed; nothing was written\n")
    try:
        manifest = export_edition(args.edition_dir, args.output_dir, dataset=args.dataset,
                                  allow_synthetic=args.allow_synthetic, parquet=args.parquet)
    except (OSError, ValueError, KeyError, RecursionError) as exc:
        parser.exit(1, f"Catalog export failed: {exc}\n")
    print(f"Exported {manifest['rows'][f'spoken_language/{manifest['dataset']}/forms.csv']} forms "
          f"as {manifest['dataset']} ({len(manifest['warnings'])} warnings).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
