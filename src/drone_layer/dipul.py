from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .model import LocalizedLink, LocalizedText, RawValue, VerticalLimit, Zone, ZoneVolume


KNOWN_REASONS = {"AIR_TRAFFIC", "NATURE", "NOISE", "POPULATION", "PRIVACY", "SENSITIVE"}
KNOWN_RESTRICTIONS = {"REQ_AUTHORIZATION"}
KNOWN_VARIANTS = {"COMMON"}
KNOWN_TYPE_CODES = {
    "BAHNANLAGE", "BEHOERDE", "BINNENWASSERSTRASSE", "BSL-4-LABOR", "BUNDESAUTOBAHN",
    "BUNDESSTRASSE", "DIPLOMATISCHE_VERTRETUNG", "FFH-GEBIET", "FLUGHAFEN",
    "FLUGBESCHRAENKUNGSGEBIET", "FLUGPLATZ", "FREIBAD", "INDUSTRIEANLAGE",
    "INTERNATIONALE_ORGANISATION", "JUSTIZVOLLZUGSANSTALT", "KONTROLLZONE", "KRAFTWERK",
    "KRANKENHAUS", "MILITAERISCHE_ANLAGE", "NATIONALPARK", "NATURSCHUTZGEBIET", "POLIZEI",
    "SCHIFFFAHRTSANLAGE", "SEEWASSERSTRASSE", "SICHERHEITSBEHOERDE", "STROMLEITUNG",
    "UMSPANNWERK", "VOGELSCHUTZGEBIET", "WINDKRAFTANLAGE", "WOHNGRUNDSTUECK",
}
KNOWN_REFERENCES = {"AGL", "AMSL"}
KNOWN_UNITS = {"m", "ft"}


def _raw(value: Any, known: set[str] | None = None) -> RawValue:
    text = "" if value is None else str(value)
    return RawValue(text, text if known is None or text in known else None)


def _texts(values: Any) -> list[LocalizedText]:
    if not isinstance(values, list):
        return []
    return [
        LocalizedText(str(item.get("text", "")), item.get("lang"))
        for item in values
        if isinstance(item, dict) and item.get("text") is not None
    ]


def _links(values: Any) -> list[LocalizedLink]:
    if not isinstance(values, list):
        return []
    return [
        LocalizedLink(str(item.get("url", "")), item.get("text"), item.get("lang"))
        for item in values
        if isinstance(item, dict) and item.get("url")
    ]


def adapt_feature(feature: dict[str, Any]) -> Zone:
    if feature.get("type") != "Feature":
        raise ValueError(f"Unsupported feature type: {feature.get('type')!r}")
    source_id = feature.get("id")
    if source_id is None:
        raise ValueError("Feature is missing id")

    geometry = feature.get("geometry") or {}
    geometry_type = geometry.get("type")
    coordinates = geometry.get("coordinates")
    if geometry_type == "Polygon":
        coordinates = [coordinates]
    elif geometry_type != "MultiPolygon":
        raise ValueError(f"Unsupported geometry type: {geometry_type!r}")
    if not isinstance(coordinates, list):
        raise ValueError("Geometry coordinates must be an array")

    layer = geometry.get("layer") or {}
    unit = _raw(layer.get("uom"), KNOWN_UNITS)

    def limit(name: str) -> VerticalLimit | None:
        value = layer.get(name)
        reference = layer.get(name + "Reference")
        if value is None and reference is None:
            return None
        if not isinstance(value, (int, float)):
            raise ValueError(f"Vertical {name} must be numeric")
        return VerticalLimit(float(value), unit, _raw(reference, KNOWN_REFERENCES))

    properties = feature.get("properties") or {}
    extended = properties.get("extendedProperties") or {}
    reasons = properties.get("reason") or []
    if not isinstance(reasons, list):
        reasons = [reasons]

    return Zone(
        source_zone_id=str(source_id),
        identifier=str(properties["identifier"]) if properties.get("identifier") is not None else None,
        country_code=str(properties.get("country", "")),
        names=_texts(properties.get("name")),
        restriction_type=_raw(properties.get("type"), KNOWN_RESTRICTIONS),
        variant=_raw(properties.get("variant"), KNOWN_VARIANTS) if properties.get("variant") is not None else None,
        reasons=[_raw(reason, KNOWN_REASONS) for reason in reasons],
        category_code=_raw(extended.get("typeCode"), KNOWN_TYPE_CODES) if extended.get("typeCode") is not None else None,
        legal_texts=_texts(properties.get("otherReasonInfo")),
        links=_links(extended.get("links")),
        source_properties=properties,
        volumes=[ZoneVolume(coordinates, limit("lower"), limit("upper"))],
    )


def adapt_features(features: Iterable[dict[str, Any]]) -> Iterable[Zone]:
    for feature in features:
        yield adapt_feature(feature)
