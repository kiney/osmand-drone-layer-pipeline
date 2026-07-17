from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import time
import resource
import re
from datetime import datetime, timezone
from itertools import chain
from pathlib import Path
from typing import Any

from . import __version__
from .audit import SourceSampleCollector, inspect_obf_zoom_stats, verify_obf_samples, write_audit
from .dipul import adapt_feature
from .model import LocalizedText
from .osm_pbf import OsmPbfWriter
from .osm_pbf import MAX_REFS_PER_WAY, deterministic_id
from .stream_json import FeatureCollectionStream
from .validation import BuildStats, validate_zone


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _provider_text(metadata: dict[str, Any]) -> str:
    provider = (metadata.get("metadata") or {}).get("provider") or []
    values = [str(item.get("text")) for item in provider if isinstance(item, dict) and item.get("text")]
    return " / ".join(values)


def build_pbf(
    source: Path,
    pbf_path: Path,
    *,
    audit_sample_count: int = 0,
    mapcreator_topology: bool = False,
) -> tuple[BuildStats, dict[str, Any], list[dict[str, Any]]]:
    collection = FeatureCollectionStream(source)
    iterator = iter(collection)
    try:
        first_feature = next(iterator)
    except StopIteration:
        raise ValueError("DIPUL collection contains no features") from None

    metadata = collection.metadata
    if metadata.get("type") != "FeatureCollection":
        raise ValueError(f"Expected FeatureCollection, got {metadata.get('type')!r}")
    dataset_metadata = metadata.get("metadata") or {}
    dataset_id = str(metadata.get("name") or source.stem)
    provider = _provider_text(metadata)
    valid_from = dataset_metadata.get("validFrom")
    valid_to = dataset_metadata.get("validTo")
    stats = BuildStats()
    source_ids: set[str] = set()
    samples = SourceSampleCollector(audit_sample_count)

    def zones():
        for feature in chain((first_feature,), iterator):
            zone = adapt_feature(feature)
            if zone.source_zone_id in source_ids:
                raise ValueError(f"Duplicate source zone id: {zone.source_zone_id}")
            source_ids.add(zone.source_zone_id)
            validate_zone(zone, stats)
            if stats.errors:
                raise ValueError(stats.errors[-1])
            samples.add(
                zone,
                dataset_id=dataset_id,
                provider=provider,
                valid_from=valid_from,
                valid_to=valid_to,
            )
            yield zone

    OsmPbfWriter(pbf_path, mapcreator_topology=mapcreator_topology).write(
        zones(),
        stats,
        source_id="dipul",
        dataset_id=dataset_id,
        provider=provider,
        valid_from=valid_from,
        valid_to=valid_to,
    )
    return stats, metadata, samples.samples()


def _mapcreator_messages(log_path: Path) -> dict[str, Any]:
    known = {
        "WARNING: OVERPASS_URL environment variable is not set.": {
            "code": "overpass_url_unset",
            "severity": "informational",
            "assessment": "Expected for the self-contained UAS input; no Overpass enrichment is required.",
        }
    }
    messages: list[dict[str, str]] = []
    groups: dict[str, dict[str, Any]] = {}
    for line in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
        stripped = line.strip()
        if not any(marker in stripped for marker in ("WARNING:", "SEVERE:", "Exception", "ERROR")):
            continue
        evaluation = known.get(stripped)
        if evaluation:
            messages.append({"message": stripped, **evaluation})
            continue
        mismatch = re.fullmatch(r"WARNING: Multipolygon (\d+) has a mismatch in outer and inner rings", stripped)
        incomplete = re.fullmatch(r"WARNING: In multipolygon (\d+) there are incompleted ways", stripped)
        if mismatch or incomplete:
            code = "unmatched_inner_rings" if mismatch else "incomplete_multipolygon_ways"
            group = groups.setdefault(
                code,
                {
                    "code": code,
                    "severity": "warning",
                    "count": 0,
                    "relationIds": [],
                },
            )
            group["count"] += 1
            group["relationIds"].append(int((mismatch or incomplete).group(1)))
            continue
        severity = "error" if any(marker in stripped for marker in ("SEVERE:", "Exception", "ERROR")) else "warning"
        messages.append(
            {
                "code": "unclassified_mapcreator_message",
                "severity": severity,
                "message": stripped,
                "assessment": "Requires review.",
            }
        )
    grouped_messages = sum(group["count"] for group in groups.values())
    return {
        "messageCount": len(messages) + grouped_messages,
        "warningCount": grouped_messages + sum(message["severity"] == "warning" for message in messages),
        "errorCount": sum(message["severity"] == "error" for message in messages),
        "informationalCount": sum(message["severity"] == "informational" for message in messages),
        "groups": list(groups.values()),
        "messages": messages,
    }


def _quantized(position: list[float]) -> tuple[int, int]:
    return round(float(position[0]) * 10_000_000), round(float(position[1]) * 10_000_000)


def _point_in_ring(position: list[float], ring: list[list[float]]) -> bool:
    x, y = float(position[0]), float(position[1])
    inside = False
    previous = ring[-1]
    for current in ring:
        x1, y1 = float(previous[0]), float(previous[1])
        x2, y2 = float(current[0]), float(current[1])
        if (y1 > y) != (y2 > y):
            intersection = (x2 - x1) * (y - y1) / (y2 - y1) + x1
            if x < intersection:
                inside = not inside
        previous = current
    return inside


def _zone_geometry_diagnostic(zone: Any) -> dict[str, Any]:
    diagnostic = {
        "polygonCount": 0,
        "ringCount": 0,
        "innerRingCount": 0,
        "splitRingCount": 0,
        "quantizedDegenerateRingCount": 0,
        "quantizedConsecutiveDuplicateCount": 0,
        "innerOuterSharedQuantizedVertexCount": 0,
        "outerOuterSharedQuantizedVertexCount": 0,
        "sampledInnerVerticesOutsideCount": 0,
    }
    for volume in zone.volumes:
        previous_outer_points: set[tuple[int, int]] = set()
        for polygon in volume.geometry:
            diagnostic["polygonCount"] += 1
            if not polygon:
                continue
            outer = polygon[0]
            outer_points = {_quantized(position) for position in outer[:-1]}
            diagnostic["outerOuterSharedQuantizedVertexCount"] += len(previous_outer_points.intersection(outer_points))
            previous_outer_points.update(outer_points)
            for ring_index, ring in enumerate(polygon):
                diagnostic["ringCount"] += 1
                if len(ring) - 1 > MAX_REFS_PER_WAY:
                    diagnostic["splitRingCount"] += 1
                quantized = [_quantized(position) for position in ring[:-1]]
                if len(set(quantized)) < 3:
                    diagnostic["quantizedDegenerateRingCount"] += 1
                diagnostic["quantizedConsecutiveDuplicateCount"] += sum(
                    first == second for first, second in zip(quantized, quantized[1:])
                )
                if ring_index == 0:
                    continue
                diagnostic["innerRingCount"] += 1
                diagnostic["innerOuterSharedQuantizedVertexCount"] += len(outer_points.intersection(quantized))
                step = max(1, (len(ring) - 1) // 16)
                diagnostic["sampledInnerVerticesOutsideCount"] += sum(
                    not _point_in_ring(position, outer) for position in ring[:-1:step]
                )
    return diagnostic


def _diagnose_mapcreator_groups(
    source: Path,
    analysis: dict[str, Any],
    *,
    mapcreator_topology: bool = False,
) -> None:
    relation_groups: dict[int, list[dict[str, Any]]] = {}
    for group in analysis["groups"]:
        for relation_id in group["relationIds"]:
            target_groups = relation_groups.setdefault(relation_id, [])
            if group not in target_groups:
                target_groups.append(group)
        group["affectedRelationCount"] = len(set(group["relationIds"]))
        group["sourceDiagnostics"] = {
            "matchedFeatureCount": 0,
            "splitRingFeatureCount": 0,
            "quantizedDegenerateRingFeatureCount": 0,
            "quantizedConsecutiveDuplicateFeatureCount": 0,
            "innerOuterSharedQuantizedVertexFeatureCount": 0,
            "outerOuterSharedQuantizedVertexFeatureCount": 0,
            "sampledInnerVerticesOutsideFeatureCount": 0,
            "examples": [],
        }
    if not relation_groups:
        return
    for feature in FeatureCollectionStream(source):
        zone = adapt_feature(feature)
        relation_ids = (
            [
                deterministic_id("dipul", zone.country_code, zone.source_zone_id, volume_index, polygon_index, "relation")
                for volume_index, volume in enumerate(zone.volumes)
                for polygon_index, _ in enumerate(volume.geometry)
            ]
            if mapcreator_topology
            else [
                deterministic_id("dipul", zone.country_code, zone.source_zone_id, volume_index, "relation")
                for volume_index, _ in enumerate(zone.volumes)
            ]
        )
        for relation_id in relation_ids:
            matched_groups = relation_groups.get(relation_id)
            if not matched_groups:
                continue
            diagnostic = _zone_geometry_diagnostic(zone)
            example = {
                "relationId": relation_id,
                "sourceId": zone.source_zone_id,
                "name": zone.names[0].text if zone.names else None,
                "category": zone.category_code.raw if zone.category_code else None,
                **diagnostic,
            }
            for group in matched_groups:
                summary = group["sourceDiagnostics"]
                summary["matchedFeatureCount"] += 1
                for key in (
                    "splitRing",
                    "quantizedDegenerateRing",
                    "quantizedConsecutiveDuplicate",
                    "innerOuterSharedQuantizedVertex",
                    "outerOuterSharedQuantizedVertex",
                    "sampledInnerVerticesOutside",
                ):
                    if diagnostic[f"{key}Count"]:
                        summary[f"{key}FeatureCount"] += 1
                if len(summary["examples"]) < 12:
                    summary["examples"].append(example)
    for group in analysis["groups"]:
        group.pop("relationIds", None)
        summary = group["sourceDiagnostics"]
        if group["code"] == "unmatched_inner_rings":
            group["assessment"] = (
                "MapCreator could not assign one or more inner rings to an outer ring. "
                f"Source diagnostics found sampled outside vertices in {summary['sampledInnerVerticesOutsideFeatureCount']} "
                f"features and shared 1e-7-degree vertices in {summary['innerOuterSharedQuantizedVertexFeatureCount']} features."
            )
        else:
            group["assessment"] = (
                "MapCreator could not assemble one or more relation members into closed rings. "
                f"Source diagnostics found writer-split rings in {summary['splitRingFeatureCount']} features, "
                f"quantized degeneracy in {summary['quantizedDegenerateRingFeatureCount']} features and adjacent "
                f"quantized duplicates in {summary['quantizedConsecutiveDuplicateFeatureCount']} features; "
                f"{summary['outerOuterSharedQuantizedVertexFeatureCount']} features have touching outer components."
            )


def run_mapcreator(
    mapcreator_dir: Path,
    pbf_path: Path,
    rendering_types: Path,
    work_dir: Path,
    heap: str,
    log_path: Path,
) -> tuple[Path, dict[str, Any], str, int]:
    utilities = mapcreator_dir / "utilities.sh"
    jar = mapcreator_dir / "OsmAndMapCreator.jar"
    if not utilities.is_file() or not jar.is_file():
        raise FileNotFoundError(f"Invalid OsmAndMapCreator directory: {mapcreator_dir}")
    work_dir.mkdir(parents=True, exist_ok=True)
    java_home = work_dir.resolve() / "java-home"
    java_home.mkdir(exist_ok=True)
    env = os.environ.copy()
    env["JAVA_OPTS"] = f"-Xms64M -Xmx{heap} -Duser.home={java_home}"
    command = [
        str(utilities.resolve()),
        "generate-map",
        str(pbf_path.resolve()),
        f"--rendering-types={rendering_types.resolve()}",
    ]
    peak_work_dir_size = 0
    with log_path.open("w", encoding="utf-8") as log_stream:
        process = subprocess.Popen(command, cwd=work_dir, env=env, text=True, stdout=log_stream, stderr=subprocess.STDOUT)
        while process.poll() is None:
            peak_work_dir_size = max(peak_work_dir_size, _tree_size(work_dir))
            time.sleep(0.25)
        peak_work_dir_size = max(peak_work_dir_size, _tree_size(work_dir))
    if process.returncode != 0:
        tail = log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-40:]
        raise RuntimeError(f"OsmAndMapCreator failed ({process.returncode}):\n" + "\n".join(tail))
    candidates = sorted(set(work_dir.glob("*.obf")) | set(pbf_path.parent.glob("*.obf")), key=lambda path: path.stat().st_mtime)
    if not candidates:
        raise RuntimeError(f"OsmAndMapCreator produced no OBF; see {log_path}")
    analysis = _mapcreator_messages(log_path)
    if analysis["errorCount"]:
        raise RuntimeError(f"OsmAndMapCreator logged {analysis['errorCount']} error lines; see {log_path}")
    return candidates[-1], analysis, sha256_file(jar), peak_work_dir_size


def _tree_size(root: Path) -> int:
    total = 0
    for directory, _, filenames in os.walk(root):
        for filename in filenames:
            try:
                total += (Path(directory) / filename).stat().st_size
            except FileNotFoundError:
                pass
    return total


def build_package(
    *,
    source: Path,
    output_dir: Path,
    package_name: str,
    package_id: str = "uas-deu-dipul-poc",
    rendering_types: Path,
    mapcreator_dir: Path | None,
    attribution: Path | None,
    license_file: Path | None,
    heap: str,
    audit_sample_count: int = 12,
    mapcreator_topology: bool = False,
) -> dict[str, Path]:
    total_started = time.perf_counter()
    input_size = source.stat().st_size
    output_dir.mkdir(parents=True, exist_ok=True)
    pbf_path = output_dir / f"{package_name}.osm.pbf"
    pbf_started = time.perf_counter()
    stats, metadata, samples = build_pbf(
        source,
        pbf_path,
        audit_sample_count=audit_sample_count,
        mapcreator_topology=mapcreator_topology,
    )
    pbf_seconds = time.perf_counter() - pbf_started
    source_sha = sha256_file(source)
    result = {"pbf": pbf_path}
    mapcreator_analysis: dict[str, Any] | None = None
    mapcreator_seconds: float | None = None
    warning_analysis_seconds: float | None = None
    audit_seconds: float | None = None
    zoom_stats_seconds: float | None = None
    mapcreator_sha = None
    obf_path = None
    audit: dict[str, Any] | None = None
    zoom_stats: dict[str, Any] | None = None
    mapcreator_peak_work_dir_size: int | None = None
    if mapcreator_dir:
        log_path = output_dir / f"{package_name}.mapcreator.log"
        mapcreator_started = time.perf_counter()
        generated_obf, mapcreator_analysis, mapcreator_sha, mapcreator_peak_work_dir_size = run_mapcreator(
            mapcreator_dir, pbf_path, rendering_types, output_dir / ".mapcreator-work", heap, log_path
        )
        mapcreator_seconds = time.perf_counter() - mapcreator_started
        warning_analysis_started = time.perf_counter()
        _diagnose_mapcreator_groups(source, mapcreator_analysis, mapcreator_topology=mapcreator_topology)
        warning_analysis_seconds = time.perf_counter() - warning_analysis_started
        obf_path = output_dir / f"{package_name}.obf"
        if generated_obf.resolve() != obf_path.resolve():
            shutil.move(generated_obf, obf_path)
        result["obf"] = obf_path
        result["mapcreatorLog"] = log_path
        audit_started = time.perf_counter()
        audit = verify_obf_samples(
            mapcreator_dir=mapcreator_dir,
            obf_path=obf_path,
            work_dir=output_dir / ".mapcreator-work",
            samples=samples,
        )
        audit_seconds = time.perf_counter() - audit_started
        audit_path = output_dir / f"{package_name}.audit.json"
        write_audit(audit_path, audit)
        result["audit"] = audit_path
        zoom_stats_started = time.perf_counter()
        zoom_stats = inspect_obf_zoom_stats(
            mapcreator_dir=mapcreator_dir,
            obf_path=obf_path,
            work_dir=output_dir / ".mapcreator-work",
        )
        zoom_stats_seconds = time.perf_counter() - zoom_stats_started
        zoom_stats_path = output_dir / f"{package_name}.zoom-stats.json"
        write_audit(zoom_stats_path, zoom_stats)
        result["zoomStats"] = zoom_stats_path

    dataset_metadata = metadata.get("metadata") or {}
    generated_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    report = {
        "reportVersion": 2,
        "pipelineVersion": __version__,
        "generatedAt": generated_at,
        "input": str(source),
        "inputSize": input_size,
        "sourceSha256": source_sha,
        "pbfSize": pbf_path.stat().st_size,
        "obfSize": obf_path.stat().st_size if obf_path else None,
        "sizeRatios": {
            "pbfToInput": round(pbf_path.stat().st_size / input_size, 6),
            "obfToInput": round(obf_path.stat().st_size / input_size, 6) if obf_path else None,
        },
        "mapCreatorPeakWorkDirSize": mapcreator_peak_work_dir_size,
        "mapCreatorTopologyNormalization": mapcreator_topology,
        "timingsSeconds": {
            "pbfConversion": round(pbf_seconds, 3),
            "mapCreator": round(mapcreator_seconds, 3) if mapcreator_seconds is not None else None,
            "mapCreatorWarningAnalysis": round(warning_analysis_seconds, 3) if warning_analysis_seconds is not None else None,
            "obfAudit": round(audit_seconds, 3) if audit_seconds is not None else None,
            "obfZoomStats": round(zoom_stats_seconds, 3) if zoom_stats_seconds is not None else None,
            "total": round(time.perf_counter() - total_started, 3),
        },
        "peakRssKiB": {
            "pipelineProcess": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            "largestChildProcess": resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
        },
        "mapCreatorAnalysis": mapcreator_analysis,
        "obfAudit": {
            "sampleCount": audit["sampleCount"],
            "passedCount": audit["passedCount"],
            "failedCount": audit["failedCount"],
            "passed": audit["passed"],
        } if audit else None,
        "obfZoomStats": zoom_stats,
        **stats.as_dict(),
    }
    report_path = output_dir / f"{package_name}.report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    result["report"] = report_path

    manifest = {
        "manifestVersion": 2,
        "packageId": package_id,
        "country": "DEU",
        "source": "dipul",
        "sourceDatasetId": metadata.get("name"),
        "sourceValidFrom": dataset_metadata.get("validFrom"),
        "sourceValidTo": dataset_metadata.get("validTo"),
        "generatedAt": generated_at,
        "canonicalSchemaVersion": 1,
        "obfTagSchemaVersion": 1,
        "pipelineVersion": __version__,
        "mapCreatorTopologyNormalization": mapcreator_topology,
        "mapCreatorVersion": f"jar-sha256:{mapcreator_sha}" if mapcreator_sha else None,
        "sourceSha256": source_sha,
        "pbfSha256": sha256_file(pbf_path),
        "obfSha256": sha256_file(obf_path) if obf_path else None,
        "featureCount": stats.feature_count,
        "bounds": stats.bounds,
        "quality": {
            "status": (
                "not-run"
                if mapcreator_analysis is None
                else "errors"
                if mapcreator_analysis["errorCount"]
                else "warnings"
                if mapcreator_analysis["warningCount"]
                else "passed"
            ),
            "obfAuditPassed": audit["passed"] if audit else None,
            "mapCreatorWarningCount": mapcreator_analysis["warningCount"] if mapcreator_analysis else None,
            "mapCreatorErrorCount": mapcreator_analysis["errorCount"] if mapcreator_analysis else None,
        },
        "attributionFile": attribution.name if attribution else None,
        "licenseFile": license_file.name if license_file else None,
    }
    manifest_path = output_dir / f"{package_name}.manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    result["manifest"] = manifest_path

    for extra in (attribution, license_file):
        if extra:
            shutil.copy2(extra, output_dir / extra.name)
    checksum_path = output_dir / f"{package_name}.sha256"
    checksummed = [pbf_path, report_path, manifest_path]
    if obf_path:
        checksummed.extend([obf_path, result["mapcreatorLog"], result["audit"], result["zoomStats"]])
    checksum_path.write_text("".join(f"{sha256_file(path)}  {path.name}\n" for path in checksummed), encoding="utf-8")
    result["checksums"] = checksum_path
    if audit and not audit["passed"]:
        raise RuntimeError(f"OBF audit failed for {audit['failedCount']} of {audit['sampleCount']} samples; see {result['audit']}")
    return result
