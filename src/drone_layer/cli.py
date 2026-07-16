from __future__ import annotations

import argparse
from pathlib import Path

from .pipeline import build_package


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description="Build an OsmAnd UAS-zone package from DIPUL GeoJSON")
    result.add_argument("--input", type=Path, required=True)
    result.add_argument("--output-dir", type=Path, required=True)
    result.add_argument("--package-name", default="Germany_uas_fixture")
    result.add_argument("--rendering-types", type=Path, required=True)
    result.add_argument("--mapcreator-dir", type=Path)
    result.add_argument("--attribution", type=Path)
    result.add_argument("--license", dest="license_file", type=Path)
    result.add_argument("--heap", default="2G", help="MapCreator maximum Java heap, e.g. 2G")
    return result


def main() -> None:
    args = parser().parse_args()
    result = build_package(
        source=args.input,
        output_dir=args.output_dir,
        package_name=args.package_name,
        rendering_types=args.rendering_types,
        mapcreator_dir=args.mapcreator_dir,
        attribution=args.attribution,
        license_file=args.license_file,
        heap=args.heap,
    )
    for kind, path in result.items():
        print(f"{kind}: {path}")


if __name__ == "__main__":
    main()
