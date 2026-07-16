#!/usr/bin/env python3
"""Generate the separate, intentionally unversioned large-ring stress fixture."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--points", type=int, default=100_000)
    parser.add_argument("--output", type=Path, default=Path("large-ring.geojson"))
    args = parser.parse_args()
    if args.points < 4:
        parser.error("--points must be at least 4")
    ring = [
        [7.0 + 0.1 * math.cos(2 * math.pi * index / (args.points - 1)), 50.0 + 0.1 * math.sin(2 * math.pi * index / (args.points - 1))]
        for index in range(args.points - 1)
    ]
    ring.append(ring[0])
    collection = {
        "type": "FeatureCollection",
        "name": "dipul_large_ring_stress",
        "metadata": {"validFrom": "2026-07-09T00:00:00Z", "validTo": "2026-08-06T00:00:00Z", "provider": []},
        "features": [{
            "type": "Feature",
            "id": "large-ring",
            "geometry": {"type": "MultiPolygon", "layer": {"lower": 0, "lowerReference": "AGL", "upper": 120, "upperReference": "AGL", "uom": "m"}, "coordinates": [[ring]]},
            "properties": {"identifier": "large-ring", "country": "DEU", "name": [{"text": "Large ring stress fixture", "lang": "en"}], "type": "REQ_AUTHORIZATION", "variant": "COMMON", "reason": ["AIR_TRAFFIC"], "otherReasonInfo": [], "zoneAuthority": [], "extendedProperties": {"externalReference": "large-ring", "links": [], "typeCode": "STRESS_FIXTURE"}}
        }],
    }
    args.output.write_text(json.dumps(collection, separators=(",", ":")) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
