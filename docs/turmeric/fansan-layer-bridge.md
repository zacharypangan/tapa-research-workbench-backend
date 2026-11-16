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
| Semantic | Workbench owns meanings, original form/variety, evidence, and reviewed relationships. For v1 use the small labels and sense class already in the map feed. | Filter or style plant and processed-product senses separately. Show a cited detail card. A semantic relationship is not a route geometry. |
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

## Call sequence

1. **Available now:** Given a shared Workbench run, get
   `GET /api/v1/research-runs/{run_id}/turmeric/v1/editions`.
   An empty list means “No approved edition yet.” Never fall back to a
   draft graph or reinterpret that as an empty research result.
2. **Available now:** Pin one ID and get
   `GET /api/v1/research-runs/{run_id}/turmeric/v1/editions/{edition_id}/gis/manifest.json`.
   Fetch its four same-origin GeoJSON layer URLs, enforce the advertised
   content types, counts and SHA-256 digests, and preserve the excluded
   counts. Leave the FanSan base map available if an edition fails to load.
   Do not switch half the overlays to a newer edition.
3. **Works now:** Join the scopes in memory using `Feature.id`. The GIS
   properties already contain labels, sense class, nullable year bounds and
   a sanitized citation. In the menu this can appear as three independent
   controls even though there is one geometry per record. Use the selected
   feature's citation title and locator; current Workbench links can open
   its enclosing graph (`?view=knowledge&graph={run_id}`).
4. **Add when agreed:** Extend an additive manifest contract to advertise
   `GET …/layers/semantic.json` and `GET …/layers/temporal.json` with
   hashes and identical edition identity. Publish narrow projections:
   stable reviewed concept IDs and meanings, permitted relationship
   labels and evidence links in the first; signed year bounds, dating role,
   basis/precision, and original dated wording where cleared in the second.
   Add an evidence resolver that opens the exact page/row within Workbench.
   A concept without a cleared geotag may still appear in Workbench search;
   it does not manufacture a FanSan marker.
5. **Optional reciprocal link:** Workbench offers “View in FanSan” with
   dataset, edition and selected record ID. FanSan offers “Open in
   Workbench” with the citation. First use stable, allowlisted URL links.
   Neither system writes to the other's database; map place corrections
   can be proposed later through an explicit review workflow.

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

1. **Done locally:** `python -m scripts.preview_fansan_layers MANIFEST_URL OUTPUT_DIR`
   verifies the exact HTTP GeoJSON bytes, makes unmodified GeoJSON copies
   and derives versioned semantic and temporal previews. This is a
   reference consumer, not deployed FanSan code. Use `--allow-synthetic`
   only for the fixture. The fixture exercises distinct senses at one
   location, inclusive interval endpoints, a missing date, citation
   locators, and exclusion of a pending record. The synthetic geometry files
   can be opened with FanSan's existing GeoJSON import.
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

No deployment change was needed for the prototype. Keep the app-specific
adapter thin; its source remains the read-only edition manifest.
