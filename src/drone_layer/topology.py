from __future__ import annotations

from collections.abc import Sequence


PBF_COORDINATE_SCALE = 10_000_000
MIN_INSET_STEPS = 16
MAX_INSET_STEPS = 256


def quantized(position: Sequence[float]) -> tuple[int, int]:
    return round(float(position[0]) * PBF_COORDINATE_SCALE), round(float(position[1]) * PBF_COORDINATE_SCALE)


def dequantized(position: tuple[int, int]) -> list[float]:
    return [position[0] / PBF_COORDINATE_SCALE, position[1] / PBF_COORDINATE_SCALE]


def point_in_ring(position: Sequence[float], ring: Sequence[Sequence[float]]) -> bool:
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


def normalize_polygon_for_mapcreator(
    polygon: list[list[list[float]]],
) -> tuple[list[list[list[float]]], int, int]:
    """Separate touching holes at PBF precision without changing other vertices."""

    if len(polygon) < 2:
        return polygon, 0, 0
    outer = polygon[0]
    outer_quantized = {quantized(position) for position in outer[:-1]}
    normalized = [outer]
    adjustment_count = 0
    maximum_inset_steps = 0
    for inner_index, inner in enumerate(polygon[1:], start=1):
        vertices = inner[:-1]
        shared = {quantized(position) for position in vertices}.intersection(outer_quantized)
        if not shared:
            normalized.append(inner)
            continue
        try:
            adjusted, inset_steps = _separate_shared_vertices(vertices, outer, outer_quantized, shared)
        except ValueError as error:
            raise ValueError(f"inner ring {inner_index}: {error}") from error
        maximum_inset_steps = max(maximum_inset_steps, inset_steps)
        adjustment_count += sum(
            quantized(original) != quantized(replacement)
            for original, replacement in zip(vertices, adjusted)
        )
        adjusted.append(adjusted[0])
        normalized.append(adjusted)
    return normalized, adjustment_count, maximum_inset_steps


def _separate_shared_vertices(
    vertices: list[list[float]],
    outer: list[list[float]],
    outer_quantized: set[tuple[int, int]],
    shared: set[tuple[int, int]],
) -> tuple[list[list[float]], int]:
    source = [quantized(position) for position in vertices]
    target = _interior_point(source)
    adjusted = list(source)
    maximum_move_used = 0
    for index, original in enumerate(source):
        if original not in shared:
            continue
        directions = [
            (1, 0),
            (-1, 0),
            (0, 1),
            (0, -1),
            (1, 1),
            (1, -1),
            (-1, 1),
            (-1, -1),
        ]
        toward_target = (target[0] - original[0], target[1] - original[1])
        directions.sort(
            key=lambda direction: direction[0] * toward_target[0] + direction[1] * toward_target[1],
            reverse=True,
        )
        replacement: tuple[int, int] | None = None
        replacement_move = 0
        for move in range(MIN_INSET_STEPS, MAX_INSET_STEPS + 1, MIN_INSET_STEPS):
            for dx, dy in directions:
                candidate = (original[0] + dx * move, original[1] + dy * move)
                if candidate in outer_quantized or candidate in adjusted:
                    continue
                if not point_in_ring(dequantized(candidate), outer):
                    continue
                candidate_ring = list(adjusted)
                candidate_ring[index] = candidate
                closed_candidate = [dequantized(position) for position in candidate_ring]
                closed_candidate.append(closed_candidate[0])
                if point_in_ring(dequantized(original), closed_candidate):
                    continue
                replacement = candidate
                replacement_move = move
                break
            if replacement is not None:
                break
        if replacement is None:
            raise ValueError("Could not separate a touching inner ring within the configured inset limit")
        adjusted[index] = replacement
        maximum_move_used = max(maximum_move_used, replacement_move)
    closed_adjusted = [dequantized(position) for position in adjusted]
    closed_adjusted.append(closed_adjusted[0])
    if any(point_in_ring(dequantized(position), closed_adjusted) for position in shared):
        raise ValueError("Inset inner ring still contains an original touching vertex")
    return [dequantized(position) for position in adjusted], maximum_move_used


def _interior_point(vertices: list[tuple[int, int]]) -> tuple[int, int]:
    ys = [position[1] for position in vertices]
    candidates = [
        (min(ys) + max(ys)) / 2 + 0.271828,
        sum(ys) / len(ys) + 0.314159,
        min(ys) * 0.25 + max(ys) * 0.75 + 0.161803,
        min(ys) * 0.75 + max(ys) * 0.25 + 0.141421,
    ]
    best: tuple[float, float] | None = None
    best_width = -1.0
    previous = vertices[-1]
    for y in candidates:
        intersections: list[float] = []
        previous = vertices[-1]
        for current in vertices:
            if (previous[1] > y) != (current[1] > y):
                x = previous[0] + (current[0] - previous[0]) * (y - previous[1]) / (current[1] - previous[1])
                intersections.append(x)
            previous = current
        intersections.sort()
        for left, right in zip(intersections[::2], intersections[1::2]):
            if right - left > best_width:
                best = ((left + right) / 2, y)
                best_width = right - left
    if best is None:
        raise ValueError("Could not find an interior point for a touching inner ring")
    return round(best[0]), round(best[1])
