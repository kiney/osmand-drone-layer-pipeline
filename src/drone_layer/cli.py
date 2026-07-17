from __future__ import annotations

import argparse
from pathlib import Path

from .pipeline import build_package


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description="Build an OsmAnd UAS-zone package from DIPUL GeoJSON")
    result.add_argument("--input", type=Path, required=True)
    result.add_argument("--output-dir", type=Path, required=True)
    result.add_argument("--package-name", default="Germany_uas_fixture")
    result.add_argument("--package-id", default="uas-deu-dipul-poc")
    result.add_argument("--rendering-types", type=Path, required=True)
    result.add_argument("--mapcreator-dir", type=Path)
    result.add_argument("--attribution", type=Path)
    result.add_argument("--license", dest="license_file", type=Path)
    result.add_argument("--heap", default="2G", help="MapCreator maximum Java heap, e.g. 2G")
    result.add_argument("--audit-samples", type=int, default=12, help="Number of deterministic GeoJSON-to-OBF probes")
    result.add_argument(
        "--mapcreator-topology",
        action="store_true",
        help="Split polygon components and inset touching inner vertices for MapCreator compatibility",
    )
    return result


def main() -> None:
    args = parser().parse_args()
    result = build_package(
        source=args.input,
        output_dir=args.output_dir,
        package_name=args.package_name,
        package_id=args.package_id,
        rendering_types=args.rendering_types,
        mapcreator_dir=args.mapcreator_dir,
        attribution=args.attribution,
        license_file=args.license_file,
        heap=args.heap,
        audit_sample_count=args.audit_samples,
        mapcreator_topology=args.mapcreator_topology,
    )
    for kind, path in result.items():
        print(f"{kind}: {path}")


if __name__ == "__main__":
    main()
