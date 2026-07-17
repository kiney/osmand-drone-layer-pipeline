# Offline drone zones for OsmAnd

This repository contains the data pipeline for an experimental offline UAS
geozone layer in [OsmAnd](https://osmand.net/). It converts the German DIPUL
ED-318 GeoJSON export into a map-only OsmAnd Binary Format (`.obf`) package.
OsmAnd can then render and query the zones without reading the large source
GeoJSON on the Android device and without a network connection.

The layer is intended to make relevant areas discoverable in the map. It is a
technical prototype, not an authoritative flight-planning or legal-assessment
tool. Users must still consult the applicable current sources and regulations.

## Data source and licensing

The German ED-318 UAS geozone export is published through the
[Mobilithek data offer](https://mobilithek.info/offers/1009430389856280576).
The catalog entry currently identifies the dataset license as **CC BY-ND**.
Because the implications for converting and redistributing the data as an OBF
package still require a more detailed review, neither the original GeoJSON nor
generated packages are committed to this repository. Anyone running the full
build must obtain the source export separately and comply with its current
license, attribution and validity terms.

## What it looks like

The complete German package can be displayed together with the regular offline
vector map. Semi-transparent fills make the extent and overlap of zones visible
while retaining the underlying map context.

<p align="center">
  <img src="docs/screenshots/drone-zones-map-braunschweig.jpg"
       width="360"
       alt="OsmAnd map around Braunschweig with the offline drone-zone layer enabled">
</p>
<p align="center"><em>Offline drone zones around Braunschweig at a regional zoom level.</em></p>

A short tap inside a zone opens its object. If several zones overlap at the
tapped position, OsmAnd presents all matching zones before opening the selected
one.

| Overlapping zones | Zone details |
|---|---|
| <img src="docs/screenshots/overlapping-drone-zone-selection.jpg" width="280" alt="OsmAnd selection sheet listing two overlapping drone zones near Hondelage"> | <img src="docs/screenshots/drone-zone-details-braunschweig-ctr.jpg" width="280" alt="OsmAnd detail view for the Braunschweig control zone with restriction, category, altitude limits and legal information"> |
| Two independently selectable zones at one position. | Structured information carried through from the DIPUL export. |

The detail view currently exposes the zone name, restriction, category,
reasons, lower and upper vertical limits with units and references, legal text,
links, source, dataset validity and other available metadata. Unknown future
enumeration values are preserved rather than discarded.

## How it works

The conversion is deliberately separated from the Android application:

```text
DIPUL ED-318 GeoJSON
        |
        v
streaming parser and source adapter
        |
        v
source-independent zone model and validation
        |
        v
deterministic compressed OSM PBF
        |
        v
OsmAndMapCreator with UAS rendering types
        |
        v
map-only OBF + manifest + report + audit + checksums
```

The parser processes one GeoJSON feature at a time. The PBF writer emits nodes,
ways and multipolygon relations incrementally in bounded compressed blocks, so
memory use depends primarily on the largest individual source feature rather
than on the complete national dataset. Source IDs remain strings; separate
stable numeric IDs are derived for the OSM entities.

The canonical model keeps horizontal geometry separate from vertical limits.
Units such as metres and feet and references such as AGL and AMSL are retained
without unsafe implicit conversions. Localized names, legal texts and links are
mapped to a versioned `uas_*` OBF tag contract.

OsmAndMapCreator is stricter than GeoJSON about touching multipolygon rings. For
the national build, a compatibility mode writes each polygon component as a
separate relation with identical zone tags. Where an inner ring shares an exact
PBF-precision vertex with its outer ring, only that inner vertex is moved by the
smallest validated offset. In the measured German export, 6,063 of roughly
43.7 million positions required adjustment and the maximum displacement was
less than approximately 25 cm. The original source file remains unchanged and
the adjustment count is recorded in the report.

After MapCreator finishes, the pipeline classifies its messages, inspects the
OBF at multiple zoom levels and performs deterministic source-to-OBF tag probes.
The build fails on conversion errors or failed audit samples. Generated files
also receive SHA-256 checksums, and the exact MapCreator JAR is identified by
its checksum in the package manifest.

## Relationship to the OsmAnd changes

This repository owns only the data conversion and package verification. The
working feature spans three repositories in the development workspace:

| Repository | Responsibility |
|---|---|
| `drone-layer` | DIPUL adapter, validation, PBF/OBF generation, manifests, audits and test fixtures |
| OsmAnd `resources` | Registration of the `uas_zone`/`uas_*` map types and the polygon rendering add-on |
| OsmAnd `android` | Layer switch, offline OBF area lookup, point-in-polygon selection, multi-selection and the specialized detail view |

The Android fallback queries already-open OBF readers around the tapped point
and applies an exact point-in-polygon test, including exclusion of inner rings.
This makes a short tap work across a polygon's filled interior instead of only
near its outline.

## Current status

The full dated German export has been converted successfully and imported into
an Android 13 test device running the Legacy renderer. Rendering, layer
visibility, short-tap selection, overlapping-zone selection and the structured
detail view work with the complete package. The smaller fixture additionally
covers a true multipolygon, a hole, localized and multiple names and links,
mixed altitude units/references and deliberately unknown future values.

Measured national-build results for the export valid from 9 July to 6 August
2026 are:

| Metric | Result |
|---|---:|
| Source GeoJSON | 1.11 GiB |
| Features / zone volumes | 88,599 / 88,599 |
| Source polygons | 558,480 |
| Source coordinate positions | 43,746,695 |
| OSM PBF | 486 MiB |
| OsmAnd OBF | 336 MiB |
| Total build time | 13 min 53.9 s |
| Maximum measured RSS | approximately 2.82 GiB |
| Peak MapCreator work directory | approximately 8.72 GiB |
| Source-to-OBF audit | 12 of 12 samples passed |
| Final MapCreator geometry warnings | 0 |
| Zoom-15 OBF zone objects | 558,480 |

The remaining work is productization rather than basic conversion:

- measure cold-start, memory and pan/zoom performance systematically on more
  Legacy devices;
- tune low-zoom opacity or outline-only rendering for dense overlaps;
- validate the separate OpenGL rendering path;
- decide whether a 336 MiB country package should be split regionally;
- add download, atomic update, expiry and package-state handling;
- complete licensing, attribution and distribution review;
- refine translations, styling and long-press behavior.

## Repository layout

| Path | Contents |
|---|---|
| `src/drone_layer/` | streaming parser, DIPUL adapter, canonical model, validation, PBF writer, topology compatibility, package build and OBF audit |
| `config/rendering_types.drone.xml` | standalone MapCreator tag configuration matching the OsmAnd resources contract |
| `scripts/build-country-package` | fast build of the small versioned test fixture |
| `scripts/build-germany-package` | complete dated German package build |
| `scripts/build-topology-regression` | reproducible baseline/normalized comparison for known source geometries |
| `tests/fixtures/` | compact versioned GeoJSON fixtures and the large-ring generator |
| `DIPUL-JSON-SCHEMA.md` | observed source structure and field semantics |
| `SMARTPHONE-TEST.md` | manual Android import and verification procedure |

Generated packages and diagnostic artifacts are written below `build/` and are
intentionally ignored by Git. The large dated source GeoJSON is ignored as well.

## Prerequisites

- Python 3.11 or newer;
- a Java runtime suitable for the chosen OsmAndMapCreator build;
- OsmAndMapCreator checked out or unpacked at `../tools/OsmAndMapCreator`, or a
  custom path supplied directly to the CLI;
- enough disk space for the source, PBF, OBF and temporary MapCreator files.

The Python pipeline itself has no third-party runtime dependencies.

## Build the test package

From this repository, run:

```bash
./scripts/build-country-package
./scripts/inspect-package
```

The fixture provides a quick end-to-end build without requiring the 1.2 GB
source export. The resulting package includes OSM PBF, map-only OBF, manifest,
validation/build report, MapCreator log, OBF audit, checksums, attribution and
license text.

Run the dependency-free unit tests with:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src \
  python3 -m unittest discover -s tests -v
```

## Build the complete German package

Download the dated DIPUL export from the
[Mobilithek data offer](https://mobilithek.info/offers/1009430389856280576).
Place it and its supplied attribution/license files in the source directory
expected by `scripts/build-germany-package`, then run:

```bash
./scripts/build-germany-package
```

The script enables the MapCreator topology compatibility mode, allocates an
8 GiB Java heap and requests 12 deterministic source-to-OBF samples. It writes:

- `.osm.pbf` and `.obf` map data;
- `.manifest.json` with source, schema, tool and artifact identity;
- `.report.json` with geometry, size, timing, memory and validation statistics;
- `.mapcreator.log` with the complete generator output;
- `.audit.json` with the source-to-OBF comparisons;
- `.zoom-stats.json` with OBF object/coordinate counts at z9, z11, z13 and z15;
- `.sha256`, attribution and license files.

To reproduce the geometry compatibility comparison against known difficult
source objects, run:

```bash
./scripts/build-topology-regression
```

For a synthetic large-ring stress input:

```bash
tests/fixtures/generate-large-ring.py \
  --points 100000 \
  --output build/large-ring.geojson
```

The CLI can also be invoked directly:

```bash
PYTHONPATH=src python3 -m drone_layer.cli --help
```

## Installing the generated OBF

Copy the `.obf` file to an Android-accessible location such as `Download`, then
open it with the development OsmAnd application so that OsmAnd imports it into
its configured map directory. Remove or disable an older fixture package first
to avoid duplicate zone objects. Restart OsmAnd if the package is not indexed
immediately. See [`SMARTPHONE-TEST.md`](SMARTPHONE-TEST.md) for the exact test
procedure and safe development package ID.

Do not use the generated layer as the sole basis for a flight decision. Dataset
validity, application package state and the applicable legal sources must all be
checked independently.
