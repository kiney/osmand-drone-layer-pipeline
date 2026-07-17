# Phase 3: complete Germany dataset

Run date: 17 July 2026

Source dataset: `dipul_ed318`, valid from 9 July to 6 August 2026

Package: `Germany_uas_2026-07-09.obf` (`uas-deu-dipul-phase3`)

## Result

The dependency-free streaming pipeline converted the complete 1.20 GB DIPUL
GeoJSON into OSM PBF and a map-only OsmAnd OBF without exhausting memory. The
final topology-compatible package contains every source polygon, MapCreator
reports no geometry warning, and the manifest is marked `quality.status=passed`.

Generated, ignored artifacts are under `build/phase3`. The manifest and SHA-256
file cover the PBF, OBF, report, complete MapCreator log, tag audit and zoom
statistics. All checksums passed after the final run.

## Measured build

| Metric | Result |
|---|---:|
| Source features / volumes | 88,599 / 88,599 |
| Polygons / rings | 558,480 / 701,158 |
| Source coordinate positions | 43,746,695 |
| Emitted nodes / ways / relations | 43,045,537 / 701,164 / 558,480 |
| Extra component relations | 469,881 |
| Adjusted touching inner vertices | 6,063 of 43,746,695 positions |
| Maximum inner-vertex offset | 16 × 10⁻⁷° (less than about 25 cm) |
| Input GeoJSON | 1,196,615,686 B (1.11 GiB) |
| OSM PBF | 509,702,164 B (486 MiB; 42.6% of input) |
| OsmAnd OBF | 351,943,746 B (336 MiB; 29.4% of input) |
| PBF conversion | 176.622 s |
| MapCreator | 649.519 s |
| OBF tag audit / zoom statistics | 2.652 s / 4.429 s |
| Total pipeline wall time | 833.901 s (13:53.9) |
| Python peak RSS | 204,072 KiB |
| Largest child peak RSS | 2,952,736 KiB |
| `/usr/bin/time` whole-job peak RSS | 2,952,736 KiB |
| Peak MapCreator work directory | 9,365,693,774 B (8.72 GiB) |
| Swap | 0 |

No source values were unknown to the current adapter, no feature lacked a
name, and semantic/coordinate validation reported no errors. Deterministic PBF
generation is covered by the fixture regression test.
The separate 100,000-position stress ring was split into three connected OSM
ways; MapCreator produced an OBF without geometry warnings and its tag audit
passed. None of the original full-dataset warning features used this splitting
path.

## Source-to-OBF audit

Twelve deterministic probes passed. The sampler chooses the geographically
smallest feature per category, asks OsmAnd Inspector for a separate zoom-15
bounding box, and compares:

- source ID and preferred name;
- restriction, category and reasons;
- lower/upper values, references and unit.

This confirms that the selected objects and their core tags survive
GeoJSON → canonical model → PBF → OBF. Inspector additionally reports exactly
558,480 zoom-15 UAS objects for 558,480 source polygons.

## MapCreator topology compatibility

The unnormalized baseline completed with 1,350 geometry warnings:

- 96 incomplete-way warnings from 86 relations with touching outer components;
- 1,254 unmatched-inner-ring warnings where holes touched their outer ring.

The baseline Inspector count was 558,384, exactly 96 fewer objects than source
polygons, so the warnings represented actual loss rather than log noise.

The final MapCreator mode applies two deterministic compatibility operations:

- each source polygon component receives its own relation and identical zone
  tags, avoiding ambiguity between touching outer components;
- an inner vertex shared with its outer ring at 1e-7-degree precision is moved
  in a locally validated inward direction by 16 grid steps. Only 6,063 points
  (0.014% of source positions) changed, by less than roughly 25 cm.

Targeted A/B regressions cover representative original failures, the 18
initial residual cases, and the final two 31-bit-quantization cases. The final
complete run has zero MapCreator errors and zero geometry warnings; the only
log message is the expected informational `OVERPASS_URL` notice.

The combined 24-feature regression contains 1,656 source polygons. Its
baseline produces 21 geometry warnings and 1,654 OBF objects; the normalized
variant produces all 1,656 objects with zero geometry warning. It is
reproducible with `scripts/build-topology-regression`.

## Zoom/generalization evidence

| Zoom | UAS objects | Coordinate pairs | Objects retained vs z15 |
|---:|---:|---:|---:|
| 9 | 156,720 | 1,697,624 | 28.1% |
| 11 | 472,167 | 6,859,445 | 84.5% |
| 13 | 557,794 | 14,187,313 | 99.9% |
| 15 | 558,480 | 30,751,055 | 100% |

MapCreator generalizes coordinate detail strongly, but retains very many
objects at low zoom. Example Inspector bounding boxes contained 295 UAS objects
around Hondelage at z9 (517 at z15), 1,329 around Berlin at z9 (3,082 at z15),
and 363 in a rural north-German sample at z9 (682 at z15). With the current
20%-alpha fill, stacked zones can easily become opaque. Device judgement is
still required before changing the rendering rules; likely options are hiding
the fill at low zoom, showing only outlines, or raising the minimum zoom.

## Device checks still required

OpenGL is explicitly deferred. The remaining Legacy phase-3 measurements need
the connected, unlocked test phone and ADB access outside the current sandbox:

- cold start and map-ready time with/without the full OBF;
- process memory after opening and after repeated pan/zoom;
- pan/zoom frame statistics at z9, z11, z13 and z15;
- short-tap selection latency in dense and sparse areas;
- subjective density/readability and layer-toggle response;
- selected checks of a normal zone and a topology-normalized touching-hole zone.

The exact procedure and commands are in `SMARTPHONE-TEST.md`. The sandbox could
not start the ADB smart-socket listener (`Operation not permitted`), so no phone
state was changed.

## Decisions still requiring device/product input

1. Choose the low-zoom presentation after the device density test.
2. Decide whether a 336 MiB country package is acceptable or whether updates
   should be split by region. The measured peak build workspace also requires
   roughly 9 GiB free on the build host.

Distribution, licensing and device-performance gates still apply even though
the technical package now passes its conversion quality checks.
