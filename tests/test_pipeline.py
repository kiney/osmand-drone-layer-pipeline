from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from drone_layer.dipul import adapt_feature
from drone_layer.osm_pbf import deterministic_id
from drone_layer.pipeline import build_pbf, sha256_file
from drone_layer.stream_json import FeatureCollectionStream
from drone_layer.tags import zone_volume_tags


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "dipul-phase1.geojson"


class StreamingParserTest(unittest.TestCase):
    def test_streams_collection_across_tiny_chunks(self) -> None:
        collection = FeatureCollectionStream(FIXTURE, chunk_size=17)
        features = list(collection)
        self.assertEqual(4, len(features))
        self.assertEqual("FeatureCollection", collection.metadata["type"])
        self.assertEqual("dipul_phase1_fixture", collection.metadata["name"])


class AdapterAndTagsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.features = list(FeatureCollectionStream(FIXTURE))

    def test_preserves_multipolygon_hole_and_vertical_semantics(self) -> None:
        overlap = adapt_feature(self.features[1])
        hole = adapt_feature(self.features[2])
        self.assertEqual(2, len(overlap.volumes[0].geometry))
        self.assertEqual(2, len(hole.volumes[0].geometry[0]))
        self.assertEqual("ft", overlap.volumes[0].upper_limit.unit.raw)
        self.assertEqual("AMSL", overlap.volumes[0].upper_limit.reference.raw)

    def test_unknown_values_and_multiple_values_are_lossless(self) -> None:
        zone = adapt_feature(self.features[3])
        self.assertIsNone(zone.reasons[0].known_semantic)
        tags = zone_volume_tags(
            zone,
            zone.volumes[0],
            source_id="dipul",
            dataset_id="fixture",
            provider="provider",
            valid_from="from",
            valid_to="to",
        )
        self.assertEqual("FUTURE_REASON", tags["uas_reasons"])
        self.assertEqual("Hondelage – erster Zonenname / Hondelage – zweiter Zonenname", tags["name:de"])
        self.assertEqual("https://example.invalid/de/1\nhttps://example.invalid/de/2", tags["uas_link:de"])


class PbfTest(unittest.TestCase):
    def test_ids_are_deterministic_and_role_specific(self) -> None:
        first = deterministic_id("dipul", "DEU", "id", 0, "relation")
        self.assertEqual(first, deterministic_id("dipul", "DEU", "id", 0, "relation"))
        self.assertNotEqual(first, deterministic_id("dipul", "DEU", "id", 0, "way"))

    def test_fixture_pbf_is_deterministic_and_reported(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            first = Path(directory) / "first.osm.pbf"
            second = Path(directory) / "second.osm.pbf"
            first_stats, _ = build_pbf(FIXTURE, first)
            second_stats, _ = build_pbf(FIXTURE, second)
            self.assertEqual(4, first_stats.feature_count)
            self.assertEqual(5, first_stats.polygon_count)
            self.assertEqual(6, first_stats.ring_count)
            self.assertEqual(6, first_stats.way_count)
            self.assertEqual(4, first_stats.relation_count)
            self.assertEqual(["FUTURE_REASON"], sorted(first_stats.unknown_reasons))
            self.assertEqual(["FUTURE_VARIANT"], sorted(first_stats.unknown_variants))
            self.assertEqual(["FUTURE_TYPE_CODE"], sorted(first_stats.unknown_type_codes))
            self.assertEqual(first_stats.as_dict(), second_stats.as_dict())
            self.assertEqual(sha256_file(first), sha256_file(second))


if __name__ == "__main__":
    unittest.main()
