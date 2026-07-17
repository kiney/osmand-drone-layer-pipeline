from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .model import Zone
from .tags import zone_volume_tags


AUDIT_TAGS = (
    "name",
    "uas_source_id",
    "uas_restriction",
    "uas_type_code",
    "uas_reasons",
    "uas_lower",
    "uas_lower_ref",
    "uas_upper",
    "uas_upper_ref",
    "uas_uom",
)


def _bounds(zone: Zone) -> list[float]:
    result: list[float] | None = None
    for volume in zone.volumes:
        for polygon in volume.geometry:
            for ring in polygon:
                for position in ring:
                    lon, lat = float(position[0]), float(position[1])
                    if result is None:
                        result = [lon, lat, lon, lat]
                    else:
                        result[0] = min(result[0], lon)
                        result[1] = min(result[1], lat)
                        result[2] = max(result[2], lon)
                        result[3] = max(result[3], lat)
    if result is None:
        raise ValueError(f"Zone {zone.source_zone_id} has no coordinates")
    return result


@dataclass(frozen=True)
class _Candidate:
    area: float
    source_id: str
    sample: dict[str, Any]


class SourceSampleCollector:
    """Keeps the geographically smallest feature per category for cheap OBF probes."""

    def __init__(self, limit: int) -> None:
        self.limit = max(0, limit)
        self._by_category: dict[str, _Candidate] = {}

    def add(
        self,
        zone: Zone,
        *,
        dataset_id: str,
        provider: str,
        valid_from: str | None,
        valid_to: str | None,
    ) -> None:
        if self.limit == 0 or not zone.volumes:
            return
        bounds = _bounds(zone)
        area = (bounds[2] - bounds[0]) * (bounds[3] - bounds[1])
        category = zone.category_code.raw if zone.category_code else "(none)"
        tags = zone_volume_tags(
            zone,
            zone.volumes[0],
            source_id="dipul",
            dataset_id=dataset_id,
            provider=provider,
            valid_from=valid_from,
            valid_to=valid_to,
        )
        sample = {
            "sourceId": zone.source_zone_id,
            "category": category,
            "bounds": bounds,
            "expectedTags": {key: tags[key] for key in AUDIT_TAGS if key in tags},
        }
        candidate = _Candidate(area, zone.source_zone_id, sample)
        previous = self._by_category.get(category)
        if previous is None or (candidate.area, candidate.source_id) < (previous.area, previous.source_id):
            self._by_category[category] = candidate

    def samples(self) -> list[dict[str, Any]]:
        candidates = sorted(self._by_category.values(), key=lambda item: (item.area, item.source_id))
        return [candidate.sample for candidate in candidates[: self.limit]]


def _padded_bbox(bounds: list[float]) -> list[float]:
    lon_padding = max((bounds[2] - bounds[0]) * 0.05, 0.00005)
    lat_padding = max((bounds[3] - bounds[1]) * 0.05, 0.00005)
    return [
        bounds[0] - lon_padding,
        bounds[3] + lat_padding,
        bounds[2] + lon_padding,
        bounds[1] - lat_padding,
    ]


def _tag_pattern(key: str, value: str) -> re.Pattern[str]:
    return re.compile(rf"(?:^|, |\[){re.escape(key)}\(\d+\) - {re.escape(value)}(?:, |\] id)", re.MULTILINE)


def verify_obf_samples(
    *,
    mapcreator_dir: Path,
    obf_path: Path,
    work_dir: Path,
    samples: list[dict[str, Any]],
    heap: str = "1G",
) -> dict[str, Any]:
    inspector = mapcreator_dir / "inspector.sh"
    if not inspector.is_file():
        raise FileNotFoundError(f"Missing OsmAnd inspector: {inspector}")
    java_home = work_dir.resolve() / "inspector-home"
    java_home.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["JAVA_OPTS"] = f"-Xms64M -Xmx{heap} -Duser.home={java_home}"
    results: list[dict[str, Any]] = []
    for sample in samples:
        bbox = _padded_bbox(sample["bounds"])
        bbox_arg = ",".join(format(value, ".10g") for value in bbox)
        command = [
            str(inspector.resolve()),
            "-vmap",
            "-vmapobjects",
            "-zoom=15",
            f"-bbox={bbox_arg}",
            str(obf_path.resolve()),
        ]
        process = subprocess.run(
            command,
            cwd=work_dir,
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        output = process.stdout
        missing = [
            key
            for key, value in sample["expectedTags"].items()
            if not _tag_pattern(key, value).search(output)
        ]
        results.append(
            {
                **sample,
                "probeBbox": bbox,
                "exitCode": process.returncode,
                "missingTags": missing,
                "passed": process.returncode == 0 and not missing,
                "objectsReported": _reported_object_count(output),
            }
        )
    passed = sum(1 for result in results if result["passed"])
    return {
        "auditVersion": 1,
        "method": "deterministic smallest-feature-per-category source/OBF tag comparison",
        "zoom": 15,
        "sampleCount": len(results),
        "passedCount": passed,
        "failedCount": len(results) - passed,
        "passed": passed == len(results) and bool(results),
        "samples": results,
    }


def _reported_object_count(output: str) -> int | None:
    match = re.search(r"Total map objects: (\d+)", output)
    return int(match.group(1)) if match else None


def write_audit(path: Path, audit: dict[str, Any]) -> None:
    path.write_text(json.dumps(audit, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def inspect_obf_zoom_stats(
    *,
    mapcreator_dir: Path,
    obf_path: Path,
    work_dir: Path,
    zooms: tuple[int, ...] = (9, 11, 13, 15),
) -> dict[str, Any]:
    inspector = mapcreator_dir / "inspector.sh"
    java_home = work_dir.resolve() / "inspector-home"
    java_home.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["JAVA_OPTS"] = f"-Xms64M -Xmx1G -Duser.home={java_home}"
    levels: list[dict[str, Any]] = []
    for zoom in zooms:
        process = subprocess.run(
            [
                str(inspector.resolve()),
                "-vmap",
                "-vstats",
                f"-zoom={zoom}",
                str(obf_path.resolve()),
            ],
            cwd=work_dir,
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        output = process.stdout
        objects = re.search(r"uas_zone-yes\s+\[\s*(\d+)\]", output)
        coordinates = re.search(r"Coordinates Count \(pairs\):\s+([0-9,]+)", output)
        total = re.search(r"Total map objects: (\d+)", output)
        if process.returncode != 0 or not objects or not coordinates:
            raise RuntimeError(f"Could not inspect OBF statistics at zoom {zoom}:\n" + "\n".join(output.splitlines()[-30:]))
        levels.append(
            {
                "zoom": zoom,
                "uasObjectCount": int(objects.group(1)),
                "coordinatePairCount": int(coordinates.group(1).replace(",", "")),
                "inspectorTotalMapObjects": int(total.group(1)) if total else None,
            }
        )
    maximum = levels[-1]["uasObjectCount"] if levels else 0
    for level in levels:
        level["retainedFractionVsHighestZoom"] = round(level["uasObjectCount"] / maximum, 6) if maximum else None
    return {
        "statsVersion": 1,
        "method": "OsmAnd Inspector map statistics",
        "levels": levels,
    }
