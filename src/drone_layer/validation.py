from __future__ import annotations

import math
from dataclasses import dataclass, field

from .model import Zone


@dataclass
class BuildStats:
    feature_count: int = 0
    volume_count: int = 0
    polygon_count: int = 0
    ring_count: int = 0
    point_count: int = 0
    node_count: int = 0
    way_count: int = 0
    relation_count: int = 0
    topology_split_relation_count: int = 0
    topology_adjusted_inner_vertex_count: int = 0
    topology_maximum_inset_steps: int = 0
    missing_names: int = 0
    unknown_reasons: set[str] = field(default_factory=set)
    unknown_restrictions: set[str] = field(default_factory=set)
    unknown_variants: set[str] = field(default_factory=set)
    unknown_type_codes: set[str] = field(default_factory=set)
    unknown_units: set[str] = field(default_factory=set)
    unknown_references: set[str] = field(default_factory=set)
    bounds: list[float] | None = None
    errors: list[str] = field(default_factory=list)

    def add_point(self, lon: float, lat: float) -> None:
        if self.bounds is None:
            self.bounds = [lon, lat, lon, lat]
        else:
            self.bounds[0] = min(self.bounds[0], lon)
            self.bounds[1] = min(self.bounds[1], lat)
            self.bounds[2] = max(self.bounds[2], lon)
            self.bounds[3] = max(self.bounds[3], lat)

    def as_dict(self) -> dict[str, object]:
        return {
            "featureCount": self.feature_count,
            "volumeCount": self.volume_count,
            "polygonCount": self.polygon_count,
            "ringCount": self.ring_count,
            "pointCount": self.point_count,
            "nodeCount": self.node_count,
            "wayCount": self.way_count,
            "relationCount": self.relation_count,
            "topologySplitRelationCount": self.topology_split_relation_count,
            "topologyAdjustedInnerVertexCount": self.topology_adjusted_inner_vertex_count,
            "topologyMaximumInsetSteps": self.topology_maximum_inset_steps,
            "missingNames": self.missing_names,
            "unknownReasons": sorted(self.unknown_reasons),
            "unknownRestrictions": sorted(self.unknown_restrictions),
            "unknownVariants": sorted(self.unknown_variants),
            "unknownTypeCodes": sorted(self.unknown_type_codes),
            "unknownUnits": sorted(self.unknown_units),
            "unknownReferences": sorted(self.unknown_references),
            "bounds": self.bounds,
            "errors": self.errors,
        }


def validate_zone(zone: Zone, stats: BuildStats) -> None:
    stats.feature_count += 1
    if not zone.names:
        stats.missing_names += 1
    if zone.restriction_type.known_semantic is None:
        stats.unknown_restrictions.add(zone.restriction_type.raw)
    if zone.variant and zone.variant.known_semantic is None:
        stats.unknown_variants.add(zone.variant.raw)
    if zone.category_code and zone.category_code.known_semantic is None:
        stats.unknown_type_codes.add(zone.category_code.raw)
    stats.unknown_reasons.update(reason.raw for reason in zone.reasons if reason.known_semantic is None)

    for volume_index, volume in enumerate(zone.volumes):
        stats.volume_count += 1
        for limit in (volume.lower_limit, volume.upper_limit):
            if limit:
                if limit.unit.known_semantic is None:
                    stats.unknown_units.add(limit.unit.raw)
                if limit.reference.known_semantic is None:
                    stats.unknown_references.add(limit.reference.raw)
        for polygon_index, polygon in enumerate(volume.geometry):
            stats.polygon_count += 1
            if not polygon:
                stats.errors.append(f"{zone.source_zone_id}/{volume_index}/{polygon_index}: empty polygon")
            for ring_index, ring in enumerate(polygon):
                stats.ring_count += 1
                if len(ring) < 4:
                    stats.errors.append(f"{zone.source_zone_id}/{volume_index}/{polygon_index}/{ring_index}: ring has fewer than 4 points")
                    continue
                if ring[0] != ring[-1]:
                    stats.errors.append(f"{zone.source_zone_id}/{volume_index}/{polygon_index}/{ring_index}: ring is not closed")
                for position in ring:
                    stats.point_count += 1
                    if not isinstance(position, list) or len(position) < 2:
                        stats.errors.append(f"{zone.source_zone_id}: invalid position")
                        continue
                    lon, lat = position[0], position[1]
                    if not isinstance(lon, (int, float)) or not isinstance(lat, (int, float)) or not math.isfinite(lon) or not math.isfinite(lat):
                        stats.errors.append(f"{zone.source_zone_id}: non-finite coordinate")
                    elif not (-180 <= lon <= 180 and -90 <= lat <= 90):
                        stats.errors.append(f"{zone.source_zone_id}: coordinate outside WGS-84 range")
                    else:
                        stats.add_point(float(lon), float(lat))
