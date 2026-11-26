# kikusawa2010turmeric — Table 5 as a georeferenced CLDF dataset

Built 15–16 Nov 2026 for the turmeric pilot demo. Source: Kikusawa (2010), *The Movement of People and Plants in the Pacific* (supplied manuscript, unpublished, internal use only), Table 5 (pp. 13–14) and Table 6 (p. 16), as extracted by the Research Workbench (material `cd9a8abe-141c-479f-bca9-eb532c555986`).

## What's here
| Path | What |
|---|---|
| `cldf/` | CLDF Wordlist: languages (34 places, Glottocode, lat/lon, precision, island type, coordinate source), parameters (turmeric plant / turmeric product), forms (61 = 53 printed rows split into variants, plus the Pohnpei double reading), cognatesets A–E, cognates, protoforms (Table 6), `sources.bib`, `metadata.json` |
| `catalog/kikusawa2010turmeric/` | The same tables in the layout the Spatiotemporal Linguistics map reads (`data/parquet/spoken_language/<dataset>/`), as CSV |
| `catalog/*.addendum.csv` | Rows to add to the two gloss-index parquet files so the dataset shows under a gloss filter |
| `install_into_catalog.py` | Converts to parquet and installs into a backend checkout (uses the backend's duckdb) |
| `turmeric_points.geojson`, `turmeric_sets.geojson` | One point per form; one MultiPoint per set (Figures 12–16) |
| `graph.json` | Knowledge graph: 141 nodes (forms, places, sets A–E, protoforms, concepts, 8 claims, references), 305 edges with page evidence |

## Load it into the map (Phan-san's app or the local clone)
```
cd /path/to/stling_backend
.venv/bin/python /path/to/export/install_into_catalog.py --backend .            # parquet catalog
# if the vector-tile route is used, also: --tiles-root <DATA_ROOT from app/api/tiles.py>
# restart the backend, open the map, pick dataset "kikusawa2010turmeric"
```
`app/api/tiles.py` reads CSV from a hard-coded `DATA_ROOT` (`d:/project/lang/data`), which differs from the catalog's `data/parquet`. Pass `--tiles-root` or the dataset only appears through the catalog route.

## Caveats (say these in the demo)
- **Values are as printed.** Spelling normalisation is only in the place keys and bib keys: Hidikata → Hijikata 1984, Adbert → Albert 1977, Sofus → Christiansen 1975.
- **Coordinates are island or capital points, not language areas.** 29 come from an opened source (Wikipedia), 3 are approximate (Nama, Murilo, Mokil), and 6 are region-level centroids (Mariana Is., PNG, Philippines, Fiji, Samoa, Tonga). The Glottocodes were checked on Glottolog.
- **Four bare "turmeric" glosses were assigned to the product concept** (T5-39, -42, -46, -47); see `Concept_Basis`.
- **The claims in `graph.json` are a draft for expert review.** Claude extracted them from the Workbench text; the Workbench's GPU model is not configured yet.
- **The cross-check against cited sources is automated and partial.** Lessa 1977 supports 3 rows and differs on Chuuk (*iifan* vs printed *jafan*). Check this against the printed page before quoting it.
- **The concept labels are project labels**, not Concepticon IDs.
