from __future__ import annotations

from collections import defaultdict

from .model import LocalizedText, Zone, ZoneVolume


TAG_SCHEMA_VERSION = 1


def language_key(language: str | None) -> str | None:
    if not language:
        return None
    return language.lower().split("-", 1)[0]


def _texts_by_language(values: list[LocalizedText]) -> dict[str, list[str]]:
    grouped: dict[str, list[str]] = defaultdict(list)
    for value in values:
        language = language_key(value.lang)
        if language and value.text and value.text not in grouped[language]:
            grouped[language].append(value.text)
    return grouped


def _number(value: float) -> str:
    return str(int(value)) if value.is_integer() else format(value, ".15g")


def zone_volume_tags(
    zone: Zone,
    volume: ZoneVolume,
    *,
    source_id: str,
    dataset_id: str,
    provider: str,
    valid_from: str | None,
    valid_to: str | None,
) -> dict[str, str]:
    names = _texts_by_language(zone.names)
    tags = {
        "type": "multipolygon",
        "uas_zone": "yes",
        "uas_schema": str(TAG_SCHEMA_VERSION),
        "uas_source": source_id,
        "uas_source_id": zone.source_zone_id,
        "uas_country": zone.country_code,
        "uas_restriction": zone.restriction_type.raw,
        "uas_reasons": ";".join(reason.raw for reason in zone.reasons),
        "uas_dataset": dataset_id,
        "uas_provider": provider,
    }
    if zone.identifier:
        tags["uas_identifier"] = zone.identifier
    if zone.variant:
        tags["uas_variant"] = zone.variant.raw
    if zone.category_code:
        tags["uas_type_code"] = zone.category_code.raw
    if valid_from:
        tags["uas_valid_from"] = valid_from
    if valid_to:
        tags["uas_valid_to"] = valid_to

    preferred = (names.get("de") or names.get("en") or [[zone.source_zone_id]])[0]
    tags["name"] = preferred
    for language, texts in names.items():
        tags[f"name:{language}"] = " / ".join(texts)

    legal = _texts_by_language(zone.legal_texts)
    for language, texts in legal.items():
        tags[f"uas_legal:{language}"] = "\n".join(texts)

    links: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for link in zone.links:
        language = language_key(link.lang)
        if language:
            links[language].append((link.url, link.text or link.url))
    for language, entries in links.items():
        tags[f"uas_link:{language}"] = "\n".join(entry[0] for entry in entries)
        tags[f"uas_link_text:{language}"] = "\n".join(entry[1] for entry in entries)

    if volume.lower_limit:
        tags["uas_lower"] = _number(volume.lower_limit.value)
        tags["uas_lower_ref"] = volume.lower_limit.reference.raw
        tags["uas_uom"] = volume.lower_limit.unit.raw
    if volume.upper_limit:
        tags["uas_upper"] = _number(volume.upper_limit.value)
        tags["uas_upper_ref"] = volume.upper_limit.reference.raw
        tags.setdefault("uas_uom", volume.upper_limit.unit.raw)
    return {key: value for key, value in tags.items() if value != ""}
