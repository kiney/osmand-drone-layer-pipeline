from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from itertools import chain
from pathlib import Path
from typing import Any

from . import __version__
from .dipul import adapt_feature
from .model import LocalizedText
from .osm_pbf import OsmPbfWriter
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


def build_pbf(source: Path, pbf_path: Path) -> tuple[BuildStats, dict[str, Any]]:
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

    def zones():
        for feature in chain((first_feature,), iterator):
            zone = adapt_feature(feature)
            if zone.source_zone_id in source_ids:
                raise ValueError(f"Duplicate source zone id: {zone.source_zone_id}")
            source_ids.add(zone.source_zone_id)
            validate_zone(zone, stats)
            if stats.errors:
                raise ValueError(stats.errors[-1])
            yield zone

    OsmPbfWriter(pbf_path).write(
        zones(),
        stats,
        source_id="dipul",
        dataset_id=dataset_id,
        provider=provider,
        valid_from=valid_from,
        valid_to=valid_to,
    )
    return stats, metadata


def run_mapcreator(
    mapcreator_dir: Path,
    pbf_path: Path,
    rendering_types: Path,
    work_dir: Path,
    heap: str,
) -> tuple[Path, str, str]:
    utilities = mapcreator_dir / "utilities.sh"
    jar = mapcreator_dir / "OsmAndMapCreator.jar"
    if not utilities.is_file() or not jar.is_file():
        raise FileNotFoundError(f"Invalid OsmAndMapCreator directory: {mapcreator_dir}")
    work_dir.mkdir(parents=True, exist_ok=True)
    java_home = work_dir / "java-home"
    java_home.mkdir(exist_ok=True)
    env = os.environ.copy()
    env["JAVA_OPTS"] = f"-Xms64M -Xmx{heap} -Duser.home={java_home}"
    command = [
        str(utilities.resolve()),
        "generate-map",
        str(pbf_path.resolve()),
        f"--rendering-types={rendering_types.resolve()}",
    ]
    process = subprocess.run(command, cwd=work_dir, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    log = process.stdout
    if process.returncode != 0:
        raise RuntimeError(f"OsmAndMapCreator failed ({process.returncode}):\n{log}")
    candidates = sorted(set(work_dir.glob("*.obf")) | set(pbf_path.parent.glob("*.obf")), key=lambda path: path.stat().st_mtime)
    if not candidates:
        raise RuntimeError(f"OsmAndMapCreator produced no OBF:\n{log}")
    return candidates[-1], log, sha256_file(jar)


def build_package(
    *,
    source: Path,
    output_dir: Path,
    package_name: str,
    rendering_types: Path,
    mapcreator_dir: Path | None,
    attribution: Path | None,
    license_file: Path | None,
    heap: str,
) -> dict[str, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    pbf_path = output_dir / f"{package_name}.osm.pbf"
    stats, metadata = build_pbf(source, pbf_path)
    source_sha = sha256_file(source)
    result = {"pbf": pbf_path}
    mapcreator_log = "not run"
    mapcreator_sha = None
    obf_path = None
    if mapcreator_dir:
        generated_obf, mapcreator_log, mapcreator_sha = run_mapcreator(
            mapcreator_dir, pbf_path, rendering_types, output_dir / ".mapcreator-work", heap
        )
        obf_path = output_dir / f"{package_name}.obf"
        if generated_obf.resolve() != obf_path.resolve():
            shutil.move(generated_obf, obf_path)
        result["obf"] = obf_path

    dataset_metadata = metadata.get("metadata") or {}
    generated_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    report = {
        "reportVersion": 1,
        "pipelineVersion": __version__,
        "generatedAt": generated_at,
        "input": str(source),
        "sourceSha256": source_sha,
        "pbfSize": pbf_path.stat().st_size,
        "obfSize": obf_path.stat().st_size if obf_path else None,
        "mapCreatorLog": mapcreator_log,
        **stats.as_dict(),
    }
    report_path = output_dir / f"{package_name}.report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    result["report"] = report_path

    manifest = {
        "manifestVersion": 1,
        "packageId": "uas-deu-dipul-poc",
        "country": "DEU",
        "source": "dipul",
        "sourceDatasetId": metadata.get("name"),
        "sourceValidFrom": dataset_metadata.get("validFrom"),
        "sourceValidTo": dataset_metadata.get("validTo"),
        "generatedAt": generated_at,
        "canonicalSchemaVersion": 1,
        "obfTagSchemaVersion": 1,
        "pipelineVersion": __version__,
        "mapCreatorVersion": f"jar-sha256:{mapcreator_sha}" if mapcreator_sha else None,
        "sourceSha256": source_sha,
        "pbfSha256": sha256_file(pbf_path),
        "obfSha256": sha256_file(obf_path) if obf_path else None,
        "featureCount": stats.feature_count,
        "bounds": stats.bounds,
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
    checksummed = [pbf_path, report_path, manifest_path] + ([obf_path] if obf_path else [])
    checksum_path.write_text("".join(f"{sha256_file(path)}  {path.name}\n" for path in checksummed), encoding="utf-8")
    result["checksums"] = checksum_path
    return result
