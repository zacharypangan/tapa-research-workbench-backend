# FanSan × Research Workbench: API layer integration

**Recommendation:** FanSan draws the map and controls the visible layers.
Workbench publishes a versioned, read-only edition. Use a small loader on the
FanSan side rather than change its lexical catalog, copy the research
database, or import a new GIS engine.

FanSan's deployed app and API are
[the map](https://spatiotemporallinguistics.vercel.app/) and
[the live OpenAPI document](https://stlingbackend.up.railway.app/openapi.json).
Its renderer already supports an imported `geoData` payload via
Deck.gl `GeoJsonLayer`, including points, polygons and lines. Add an “Add
Workbench layer” action beside the existing local upload and reuse its
layer state. The current GeoJSON path renders the supplied collection;
its catalog filters do not automatically filter GeoJSON. Apply the edition
filters explicitly before passing the collection to the renderer.
Live catalog and full-data queries use POST, not the GET methods in older
upstream code. The direct GeoJSON bridge does not depend on those routes.

## How the layers fit

| Layer | Authority and contents | FanSan control |
| --- | --- | --- |
| Geographic | Workbench sends reviewed geotags and their source and precision. FanSan owns the base map, styles, and camera. Existing feeds split attestations, cultivation, trade, and archaeology. | Toggle record types; draw points, areas and documented routes. Label an island or representative language point with its actual precision. |
| Semantic | Workbench owns meanings, original form/variety, evidence, and reviewed relationships. V1 publishes the approved map-facing fields and a sanitized citation. | Filter or style plant and processed-product senses separately. Show a cited detail card. A semantic relationship is not a route geometry. |
| Temporal | Workbench owns the date attached to each observation or attestation. FanSan may also display independent timeline/context datasets. | Filter by overlap with a year window. Show “Undated” and “Possible overlap” separately. Never substitute a publication date or use one uncertain boundary as a confirmed overlap. |

The integration key is **source dataset + edition ID + record ID**
(`Feature.id`). Repeated forms, shared glosses, and several records at one
place do not share a record ID. A place ID links locations; a stable concept
ID can later group semantically related records without merging them. FanSan
keeps its own place IDs and may maintain reviewed mappings (for example,
a Workbench place key to a FanSan place ID); names are display values,
not join keys. When selecting a new edition, use all three views from that
same edition, and use lineage metadata only when carrying saved work across
editions.

## API v1

The edition list and GIS endpoints already exist. The three `interop`
endpoints are additive in this backend checkout; they are not deployed to
the production Workbench yet. FanSan also still needs the loader below.
Both apps use the GIS project's `/api/v1` HTTP structure, but FanSan calls
these routes on the configured **Workbench backend origin**, not its own
catalog base URL.

For one selected edition, let `EDITION` be:

```text
/api/v1/research-runs/{run_id}/turmeric/v1/editions/{edition_id}
```

| Method and path | Response | Purpose |
| --- | --- | --- |
| `GET /api/v1/research-runs/{run_id}/turmeric/v1/editions` | JSON | Discover approved editions. An empty list means “No approved edition yet”; do not fall back to a draft graph. |
| `GET {EDITION}/interop/manifest.json` | JSON | Pin identity and discover the geographic, semantic, and temporal resources with hashes. |
| `GET {EDITION}/gis/manifest.json` | JSON | Existing geographic manifest. It lists the four GeoJSON layers, their counts and hashes, and exclusion counts. |
| `GET {EDITION}/gis/{layer}.geojson` | `application/geo+json` | Existing `attestations`, `cultivation`, `trade`, or `archaeology` geometry. |
| `GET {EDITION}/interop/semantic.json` | JSON | Display labels, attestation senses, and sanitized citations. |
| `GET {EDITION}/interop/temporal.json` | JSON | Year bounds, date status, and dating basis. |

An interop manifest has `format_version: 1`, `dataset_id`, `run_id`,
`edition_id`, `graph_sha256`, `synthetic`, and `baseline` (an edition
reference or null). Its `geographic` entry is `{url, sha256}` for the
**GIS manifest**, not for a single layer. Its `semantic` and `temporal`
entries are each `{url, sha256, count}`. Every URL is a path on the same
Workbench origin. Each hash is for the exact linked response bytes. Both
sidecars repeat the same identity except for `baseline` and carry a
`records` object keyed by `Feature.id`. The two key sets must exactly
match the combined set of feature IDs from the four geographic layers.
Treat `dataset_id` as opaque when joining rows. The producer uses
`urn:workbench:turmeric:{root_run_id}`, where the root is the baseline run
for an augmented edition and the requested run otherwise.

| Sidecar | Record fields |
| --- | --- |
| `semantic.json` | `record_id`, `layer_id`, `record_type`, `label`, `verification_status`, `citation`. Attestation fields are `original_form`, `language_variety`, `sense_class`, `english_gloss`, and `etymological_set`; inapplicable or unknown values are null. |
| `temporal.json` | `record_id`, `start_year`, `end_year`, `date_status`, `date_basis`. Bounds are integer years from −10,000 through 9,999 or null. `date_status` is `bounded`, `partial`, or `undated` (two, one, or zero known bounds). `date_basis` is `record`, `reference_fieldwork`, or null; it is not an inferred publication date. |

A semantic `citation` contains `id`, `run_id`, `title`,
`source_version_id`, and a sanitized `locator`. It can include a
registered `source_locator` or a `source_url` when available. The citation
run may be the baseline run even when the feature is in an augmented
edition. Evidence text and internal file paths are not part of the response.

The interop responses use `Cache-Control: private, no-cache` and a
content-based `ETag`. A matching conditional GET can return `304`
without a body; reuse the cached bytes in that case. For a normal browser
`fetch`, let the browser handle HTTP revalidation and use the manifest
hashes for application-level integrity checks. Only approved edition
artifacts are exposed. Use a `404` as a missing edition/resource, not as
an empty layer. Preserve the last complete edition if a refresh fails.
The backend's OpenAPI document defines response schemas for all three
interop calls.

### FanSan loader

The loader takes a configured Workbench backend URL plus the IDs returned
by the edition list. Fetch the manifest, then the two sidecars and GIS
manifest in parallel. Fetch the four geographic resources, verify identities
and hashes, and install the entire group in the map together.

```js
// Configured by the application; do not accept arbitrary backend origins.
const workbench = "https://tapa-turmeric-backend-turmeric.up.railway.app";
const geomNames = ["attestations", "cultivation", "trade", "archaeology"];
const idFields = ["format_version", "dataset_id", "run_id", "edition_id",
                  "graph_sha256", "synthetic"];
const jsonType = "application/json";
const validHash = value => typeof value === "string" && /^[a-f0-9]{64}$/.test(value);

async function getJson(path, expectedPath, mediaType, sha256) {
  if (path !== expectedPath || !path.startsWith("/") || path.startsWith("//")) {
    throw new Error("Unexpected Workbench resource");
  }
  const response = await fetch(workbench + path, {
    headers: { Accept: mediaType }, redirect: "error"
  });
  if (!response.ok || response.headers.get("content-type")?.split(";")[0] !== mediaType) {
    throw new Error(`Workbench read failed: ${response.status}`);
  }
  const bytes = await response.arrayBuffer();
  if (sha256 !== undefined) {
    const digest = await crypto.subtle.digest("SHA-256", bytes);
    const hex = Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, "0")).join("");
    if (hex !== sha256) throw new Error("Workbench content hash mismatch");
  }
  return JSON.parse(new TextDecoder().decode(bytes));
}

async function loadWorkbenchEdition(runId, editionId, { allowSynthetic = false } = {}) {
  const root = `/api/v1/research-runs/${encodeURIComponent(runId)}` +
    `/turmeric/v1/editions/${encodeURIComponent(editionId)}`;
  const interop = root + "/interop";
  const manifestPath = interop + "/manifest.json";
  const manifest = await getJson(manifestPath, manifestPath, jsonType);
  if (manifest.format_version !== 1 || manifest.run_id !== runId ||
      manifest.edition_id !== editionId || typeof manifest.synthetic !== "boolean" ||
      !manifest.dataset_id || !validHash(manifest.graph_sha256) ||
      (manifest.synthetic && !allowSynthetic)) throw new Error("Unexpected Workbench edition");
  const assets = [
    [manifest.geographic, root + "/gis/manifest.json"],
    [manifest.semantic, interop + "/semantic.json"],
    [manifest.temporal, interop + "/temporal.json"]
  ];
  if (assets.some(([ref]) => !validHash(ref?.sha256))) throw new Error("Missing asset hash");
  const [geo, semantic, temporal] = await Promise.all(
    assets.map(([ref, path]) => getJson(ref.url, path, jsonType, ref.sha256))
  );
  if (["format_version", "edition_id", "graph_sha256", "synthetic"].some(
        key => geo[key] !== manifest[key]) ||
      [semantic, temporal].some(view => idFields.some(key => view[key] !== manifest[key]))) {
    throw new Error("Workbench edition mismatch");
  }
  const geoByName = new Map(geo.layers.map(layer => [layer.id, layer]));
  if (geo.layers.length !== 4 || geoByName.size !== 4) throw new Error("Unexpected layer set");
  const seen = new Set();
  const layers = await Promise.all(geomNames.map(async name => {
    const ref = geoByName.get(name);
    if (!validHash(ref?.sha256)) throw new Error("Missing geographic layer hash");
    const data = await getJson(ref.url, `${root}/gis/${name}.geojson`,
                               "application/geo+json", ref.sha256);
    if (data.type !== "FeatureCollection" || data.features.length !== ref.count) {
      throw new Error("Unexpected geographic feature count");
    }
    const features = data.features.map(feature => {
      const id = feature.id;
      if (feature.type !== "Feature" || typeof id !== "string" || !id || seen.has(id) ||
          !Object.hasOwn(semantic.records, id) ||
          !Object.hasOwn(temporal.records, id) || semantic.records[id].record_id !== id ||
          temporal.records[id].record_id !== id || semantic.records[id].layer_id !== name) {
        throw new Error("Workbench feature join mismatch");
      }
      seen.add(id);
      return { ...feature, properties: { ...feature.properties,
        semantic: semantic.records[id], temporal: temporal.records[id] } };
    });
    return { id: name, excluded: ref.excluded, geoData: { ...data, features } };
  }));
  if ([[semantic, manifest.semantic], [temporal, manifest.temporal]].some(
        ([view, ref]) => Object.keys(view.records).length !== seen.size || ref.count !== seen.size)) {
    throw new Error("Unexpected sidecar record count");
  }
  return { manifest, layers }; // Set all four layer configs together, after validation.
}
```

Keep the map's three controls independent over those same joins: record
type controls visibility, semantic filters/style select meanings, and date
overlap applies to the matching temporal record. A marker click can show its
sanitized citation title and locator and open the enclosing Workbench graph
(`?view=knowledge&graph={citation.run_id}`). An exact page/row resolver, graph
relationship labels, and concept IDs are possible follow-ups rather than
part of this API. Workbench can later link back to FanSan with dataset,
edition, and record ID. Neither app writes to the other's database.

Keep geometry [RFC 7946 GeoJSON](https://www.rfc-editor.org/info/rfc7946)
with longitude before latitude. Store integer year bounds as supplied;
when the year convention and calendar are agreed, optionally retain
[EDTF](https://www.loc.gov/standards/datetime/) for date wording,
uncertainty, and precision. Intersect two closed intervals by
`record.start <= selected.end && record.end >= selected.start`. With one
missing bound, only claim “possible” unless the known bound rules it out;
with both missing, show undated. An
[OGC API Features](https://docs.ogc.org/is/17-069r4/17-069r4.html)
`bbox`/`datetime` projection is an upgrade for cross-tool queries and
larger datasets, not a claim of conformance for the initial year slider.

The production workbench currently allows the FanSan browser origin
for the read request checked. For restricted research, choose a
server-to-server read mechanism with allowed origins, approved users,
and an allowlist of Workbench host and edition paths. Do not give a
browser a privileged token or treat CORS as access control. Keep raw
evidence, private notes, candidate matches, and full graph storage out
of the map. The legacy point catalog is an optional discovery/export
fallback; it cannot carry the route geometries and is not authoritative.

## Test and release sequence

1. **Local API check:** Once this backend is running with an approved
   fixture edition, run
   `python -m scripts.fetch_fansan_interop MANIFEST_URL OUTPUT_DIR --allow-synthetic`
   against its **interop** manifest. The client checks response identities,
   hashes, feature IDs, and counts before saving files. Omit
   `--allow-synthetic` for real editions. The earlier
   `scripts.preview_fansan_layers` tool still works with the older **GIS**
   manifest and derives local sidecars for an import demo.
2. **FanSan maintainer:** Add a trusted manifest loader behind an
   opt-in map action. Map selection, layer visibility and filters should all
   use the same edition IDs. Test counts, citation click, shared-place
   records, bounding and rendering of an actual route line, and undated
   and partial date handling. Confirm that the new action is supported on
   the deployed branch and agree on the public/restricted access policy.
3. **Study lead:** Freeze an approved edition with reviewed geotags and
   date basis. Production transport is reachable, but no approved
   turmeric edition was present when checked. After approval, repeat the
   comparison with the real data and add the evidence-focus link only
   when it resolves to an authorized exact citation.

No deployment or FanSan UI change was made for this API preparation.
Keep the app-specific adapter thin; its source remains the read-only
edition manifest.
