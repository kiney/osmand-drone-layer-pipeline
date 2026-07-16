from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class LocalizedText:
    text: str
    lang: str | None = None


@dataclass(frozen=True)
class LocalizedLink:
    url: str
    text: str | None = None
    lang: str | None = None


@dataclass(frozen=True)
class RawValue:
    raw: str
    known_semantic: str | None = None


@dataclass(frozen=True)
class VerticalLimit:
    value: float
    unit: RawValue
    reference: RawValue


@dataclass(frozen=True)
class ZoneVolume:
    # GeoJSON MultiPolygon: polygons -> rings -> [lon, lat] positions.
    geometry: list[list[list[list[float]]]]
    lower_limit: VerticalLimit | None = None
    upper_limit: VerticalLimit | None = None


@dataclass(frozen=True)
class Zone:
    source_zone_id: str
    identifier: str | None
    country_code: str
    names: list[LocalizedText]
    restriction_type: RawValue
    variant: RawValue | None
    reasons: list[RawValue]
    category_code: RawValue | None
    legal_texts: list[LocalizedText]
    links: list[LocalizedLink]
    source_properties: dict[str, Any]
    volumes: list[ZoneVolume]


@dataclass
class ZoneDataset:
    dataset_id: str
    source_id: str
    country_code: str
    provider: list[LocalizedText]
    valid_from: str | None
    valid_to: str | None
    source_generated_at: str | None
    source_schema_version: str | None
    canonical_schema_version: int = 1
    pipeline_version: str = "0.1.0"
    source_checksum: str = ""
    zones: list[Zone] = field(default_factory=list)
