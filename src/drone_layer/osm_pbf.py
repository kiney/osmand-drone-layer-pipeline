from __future__ import annotations

import hashlib
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Iterable

from .model import Zone
from .tags import zone_volume_tags
from .topology import normalize_polygon_for_mapcreator
from .validation import BuildStats


MAX_ID = (1 << 63) - 1
MAX_NODES_PER_BLOCK = 50_000
MAX_REFS_PER_WAY = 50_000


def deterministic_id(*parts: object) -> int:
    digest = hashlib.sha256("\x1f".join(str(part) for part in parts).encode("utf-8")).digest()
    return (int.from_bytes(digest[:8], "big") & MAX_ID) or 1


def _varint(value: int) -> bytes:
    if value < 0:
        value &= (1 << 64) - 1
    result = bytearray()
    while value > 0x7F:
        result.append((value & 0x7F) | 0x80)
        value >>= 7
    result.append(value)
    return bytes(result)


def _zigzag(value: int) -> int:
    return (value << 1) ^ (value >> 63)


def _field_varint(number: int, value: int) -> bytes:
    return _varint(number << 3) + _varint(value)


def _field_sint(number: int, value: int) -> bytes:
    return _field_varint(number, _zigzag(value))


def _field_bytes(number: int, value: bytes) -> bytes:
    return _varint((number << 3) | 2) + _varint(len(value)) + value


def _packed_varints(number: int, values: Iterable[int], *, signed: bool = False) -> bytes:
    payload = b"".join(_varint(_zigzag(value) if signed else value) for value in values)
    return _field_bytes(number, payload)


@dataclass
class _Node:
    id: int
    lon: float
    lat: float


@dataclass
class _Way:
    id: int
    refs: list[int]


@dataclass
class _Relation:
    id: int
    tags: dict[str, str]
    members: list[tuple[int, str]]


class OsmPbfWriter:
    """Minimal standards-compliant OSM PBF writer for nodes, ways and relations."""

    def __init__(self, path: str | Path, *, mapcreator_topology: bool = False) -> None:
        self.path = Path(path)
        self.mapcreator_topology = mapcreator_topology
        self.ids: set[int] = set()
        # Generated nodes use the negative namespace, hashed ways/relations positive.
        self.next_node_id = -1

    def _reserve(self, value: int) -> int:
        if value in self.ids:
            raise ValueError(f"Deterministic OSM id collision: {value}")
        self.ids.add(value)
        return value

    def write(
        self,
        zones: Iterable[Zone],
        stats: BuildStats,
        *,
        source_id: str,
        dataset_id: str,
        provider: str,
        valid_from: str | None,
        valid_to: str | None,
    ) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("wb") as output:
            self._write_block(output, "OSMHeader", self._header_block())
            for zone in zones:
                relations: list[_Relation] = []
                for volume_index, volume in enumerate(zone.volumes):
                    tags = zone_volume_tags(
                        zone,
                        volume,
                        source_id=source_id,
                        dataset_id=dataset_id,
                        provider=provider,
                        valid_from=valid_from,
                        valid_to=valid_to,
                    )

                    def write_polygon(polygon: list[list[list[float]]], polygon_index: int) -> list[tuple[int, str]]:
                        members: list[tuple[int, str]] = []
                        for ring_index, ring in enumerate(polygon):
                            role = "outer" if ring_index == 0 else "inner"
                            nodes: list[_Node] = []
                            refs: list[int] = []
                            first_node_id: int | None = None
                            segment_index = 0

                            def flush_nodes() -> None:
                                if nodes:
                                    self._write_block(output, "OSMData", self._primitive_block(nodes, [], []))
                                    stats.node_count += len(nodes)
                                    nodes.clear()

                            def write_way(segment_refs: list[int]) -> None:
                                nonlocal segment_index
                                way_id = self._reserve(
                                    deterministic_id(
                                        source_id,
                                        zone.country_code,
                                        zone.source_zone_id,
                                        volume_index,
                                        polygon_index,
                                        ring_index,
                                        segment_index,
                                        "way",
                                    )
                                )
                                self._write_block(output, "OSMData", self._primitive_block([], [_Way(way_id, segment_refs)], []))
                                members.append((way_id, role))
                                stats.way_count += 1
                                segment_index += 1

                            # GeoJSON repeats the first point. Large rings are split into
                            # connected OSM ways so no PrimitiveBlock grows without bound.
                            for position in ring[:-1]:
                                node_id = self.next_node_id
                                self.next_node_id -= 1
                                if first_node_id is None:
                                    first_node_id = node_id
                                nodes.append(_Node(node_id, float(position[0]), float(position[1])))
                                refs.append(node_id)
                                if len(nodes) >= MAX_NODES_PER_BLOCK:
                                    flush_nodes()
                                if len(refs) >= MAX_REFS_PER_WAY:
                                    flush_nodes()
                                    write_way(refs)
                                    refs = [refs[-1]]
                            flush_nodes()
                            if first_node_id is not None:
                                refs.append(first_node_id)
                                write_way(refs)
                        return members

                    if self.mapcreator_topology:
                        stats.topology_split_relation_count += max(0, len(volume.geometry) - 1)
                        for polygon_index, polygon in enumerate(volume.geometry):
                            try:
                                normalized, adjusted, maximum_inset = normalize_polygon_for_mapcreator(polygon)
                            except ValueError as error:
                                raise ValueError(
                                    f"{zone.source_zone_id}/{volume_index}/{polygon_index}: {error}"
                                ) from error
                            stats.topology_adjusted_inner_vertex_count += adjusted
                            stats.topology_maximum_inset_steps = max(
                                stats.topology_maximum_inset_steps,
                                maximum_inset,
                            )
                            members = write_polygon(normalized, polygon_index)
                            relation_id = self._reserve(
                                deterministic_id(
                                    source_id,
                                    zone.country_code,
                                    zone.source_zone_id,
                                    volume_index,
                                    polygon_index,
                                    "relation",
                                )
                            )
                            relations.append(_Relation(relation_id, tags, members))
                    else:
                        members: list[tuple[int, str]] = []
                        for polygon_index, polygon in enumerate(volume.geometry):
                            members.extend(write_polygon(polygon, polygon_index))
                        relation_id = self._reserve(
                            deterministic_id(source_id, zone.country_code, zone.source_zone_id, volume_index, "relation")
                        )
                        relations.append(_Relation(relation_id, tags, members))
                if relations:
                    self._write_block(output, "OSMData", self._primitive_block([], [], relations))
                    stats.relation_count += len(relations)

    @staticmethod
    def _header_block() -> bytes:
        return _field_bytes(4, b"OsmSchema-V0.6")

    @staticmethod
    def _string_table(nodes: list[_Node], ways: list[_Way], relations: list[_Relation]) -> tuple[list[str], dict[str, int]]:
        values = [""]
        indexes = {"": 0}
        for relation in relations:
            for value in (*relation.tags.keys(), *relation.tags.values(), *(role for _, role in relation.members)):
                if value not in indexes:
                    indexes[value] = len(values)
                    values.append(value)
        return values, indexes

    def _primitive_block(self, nodes: list[_Node], ways: list[_Way], relations: list[_Relation]) -> bytes:
        strings, indexes = self._string_table(nodes, ways, relations)
        string_table = b"".join(_field_bytes(1, value.encode("utf-8")) for value in strings)
        group = bytearray()
        granularity = 100
        for node in nodes:
            message = _field_sint(1, node.id)
            message += _field_sint(8, round(node.lat * 1_000_000_000 / granularity))
            message += _field_sint(9, round(node.lon * 1_000_000_000 / granularity))
            group += _field_bytes(1, message)
        for way in ways:
            deltas: list[int] = []
            previous = 0
            for ref in way.refs:
                deltas.append(ref - previous)
                previous = ref
            message = _field_varint(1, way.id) + _packed_varints(8, deltas, signed=True)
            group += _field_bytes(3, message)
        for relation in relations:
            keys = [indexes[key] for key in relation.tags]
            vals = [indexes[value] for value in relation.tags.values()]
            roles = [indexes[role] for _, role in relation.members]
            mem_deltas: list[int] = []
            previous = 0
            for member_id, _ in relation.members:
                mem_deltas.append(member_id - previous)
                previous = member_id
            message = _field_varint(1, relation.id)
            message += _packed_varints(2, keys)
            message += _packed_varints(3, vals)
            message += _packed_varints(8, roles)
            message += _packed_varints(9, mem_deltas, signed=True)
            message += _packed_varints(10, [1] * len(relation.members))  # Relation.MemberType.WAY
            group += _field_bytes(4, message)
        return _field_bytes(1, string_table) + _field_bytes(2, bytes(group)) + _field_varint(17, granularity)

    @staticmethod
    def _write_block(output: BinaryIO, block_type: str, payload: bytes) -> None:
        compressed = zlib.compress(payload, level=6)
        blob = _field_varint(2, len(payload)) + _field_bytes(3, compressed)
        header = _field_bytes(1, block_type.encode("ascii")) + _field_varint(3, len(blob))
        output.write(struct.pack(">I", len(header)))
        output.write(header)
        output.write(blob)
