# OsmAnd drone-zone PoC pipeline

This directory contains the Phase 1 DIPUL/ED-318 to OsmAnd pipeline. It uses
only Python's standard library and processes the GeoJSON one feature at a time.
The intermediate file is OSM PBF; raw GeoJSON is never needed on Android.

## Build the Phase 1 package

Prerequisites:

- Python 3.11 or newer;
- Java;
- OsmAndMapCreator at `../tools/OsmAndMapCreator`.

From this directory run:

```bash
./scripts/build-country-package
./scripts/inspect-package > build/phase1/Germany_uas_fixture.inspector.txt
```

Generated files are kept below `build/phase1` and are intentionally ignored by
Git. The package contains an OSM PBF, map-only OBF, manifest, report, checksums,
source attribution and license text. The manifest pins this MapCreator build by
the SHA-256 checksum of `OsmAndMapCreator.jar`.

Run the dependency-free unit tests with:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## Stress fixture

The regular fixture covers a simple polygon, overlapping zones, a true
MultiPolygon, a polygon with a hole, localized/multiple names and links,
AGL/AMSL, metres/feet, and unknown future values. Generate the separate large
ring fixture on demand so a large synthetic file is not versioned:

```bash
tests/fixtures/generate-large-ring.py \
  --points 100000 \
  --output build/large-ring.geojson
```

It can be passed to the CLI by invoking `python3 -m drone_layer.cli` with the
same arguments used in `scripts/build-country-package`.

## Design constraints

- Source IDs remain strings; numeric OSM IDs are separate and deterministic.
- Every `ZoneVolume` becomes one multipolygon relation. Outer and inner ring
  roles are preserved.
- Unknown source values are retained in `RawValue.raw` and emitted unchanged.
- Units and AGL/AMSL references are not converted or compared.
- PBF output is emitted one feature per primitive block, bounding memory by the
  largest source feature rather than the complete collection.
- The explicit tag contract is version 1 and shared with Android through the
  matching definitions in `resources/obf_creation/rendering_types.xml`.
