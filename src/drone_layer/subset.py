from __future__ import annotations

import argparse
import json
from pathlib import Path

from .stream_json import FeatureCollectionStream


def extract_subset(source: Path, output: Path, source_ids: set[str]) -> None:
    collection = FeatureCollectionStream(source)
    features = [feature for feature in collection if str(feature.get("id")) in source_ids]
    found = {str(feature.get("id")) for feature in features}
    missing = sorted(source_ids - found)
    if missing:
        raise ValueError(f"Source IDs not found: {', '.join(missing)}")
    document = dict(collection.metadata)
    document["name"] = f"{collection.metadata.get('name', source.stem)}_subset"
    document["features"] = features
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(document, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract selected features from a streamed DIPUL collection")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source-id", action="append", required=True)
    args = parser.parse_args()
    extract_subset(args.input, args.output, set(args.source_id))


if __name__ == "__main__":
    main()
