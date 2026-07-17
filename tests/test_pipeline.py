from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from drone_layer.dipul import adapt_feature
from drone_layer.osm_pbf import deterministic_id
from drone_layer.pipeline import (
    _diagnose_mapcreator_groups,
    _mapcreator_messages,
    build_pbf,
    sha256_file,
)
from drone_layer.stream_json import FeatureCollectionStream
from drone_layer.subset import extract_subset
from drone_layer.tags import zone_volume_tags
from drone_layer.topology import normalize_polygon_for_mapcreator, point_in_ring, quantized


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "dipul-phase1.geojson"


class StreamingParserTest(unittest.TestCase):
    def test_streams_collection_across_tiny_chunks(self) -> None:
        collection = FeatureCollectionStream(FIXTURE, chunk_size=17)
        features = list(collection)
        self.assertEqual(4, len(features))
        self.assertEqual("FeatureCollection", collection.metadata["type"])
        self.assertEqual("dipul_phase1_fixture", collection.metadata["name"])

    def test_extracts_streamed_subset_and_preserves_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "subset.geojson"
            extract_subset(FIXTURE, output, {"simple-agl-m", "polygon-with-hole"})
            subset = FeatureCollectionStream(output, chunk_size=19)
            features = list(subset)
        self.assertEqual(["simple-agl-m", "polygon-with-hole"], [feature["id"] for feature in features])
        self.assertEqual("dipul_phase1_fixture_subset", subset.metadata["name"])
        self.assertEqual("2026-07-09T00:00:00Z", subset.metadata["metadata"]["validFrom"])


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
            first_stats, _, first_samples = build_pbf(FIXTURE, first, audit_sample_count=3)
            second_stats, _, second_samples = build_pbf(FIXTURE, second, audit_sample_count=3)
            self.assertEqual(4, first_stats.feature_count)
            self.assertEqual(5, first_stats.polygon_count)
            self.assertEqual(6, first_stats.ring_count)
            self.assertEqual(6, first_stats.way_count)
            self.assertEqual(4, first_stats.relation_count)
            self.assertEqual(["FUTURE_REASON"], sorted(first_stats.unknown_reasons))
            self.assertEqual(["FUTURE_VARIANT"], sorted(first_stats.unknown_variants))
            self.assertEqual(["FUTURE_TYPE_CODE"], sorted(first_stats.unknown_type_codes))
            self.assertEqual(first_stats.as_dict(), second_stats.as_dict())
            self.assertEqual(first_samples, second_samples)
            self.assertEqual(3, len(first_samples))
            self.assertEqual(sha256_file(first), sha256_file(second))

    def test_mapcreator_mode_splits_multipolygon_relations(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "topology.osm.pbf"
            stats, _, _ = build_pbf(FIXTURE, output, mapcreator_topology=True)
        self.assertEqual(5, stats.relation_count)
        self.assertEqual(1, stats.topology_split_relation_count)
        self.assertEqual(0, stats.topology_adjusted_inner_vertex_count)


class TopologyNormalizationTest(unittest.TestCase):
    def test_insets_inner_vertex_that_touches_outer_at_pbf_precision(self) -> None:
        polygon = [
            [[0.0, 0.0], [0.0, 4.0], [4.0, 4.0], [4.0, 0.0], [0.0, 0.0]],
            [[0.0, 0.0], [1.0, 2.0], [2.0, 1.0], [0.0, 0.0]],
        ]
        normalized, adjusted, maximum_inset = normalize_polygon_for_mapcreator(polygon)
        self.assertEqual(1, adjusted)
        self.assertGreaterEqual(maximum_inset, 16)
        outer = {quantized(position) for position in normalized[0][:-1]}
        inner = normalized[1]
        self.assertFalse(outer.intersection(quantized(position) for position in inner[:-1]))
        self.assertTrue(all(point_in_ring(position, normalized[0]) for position in inner[:-1]))
        self.assertEqual(inner[0], inner[-1])


class MapCreatorAnalysisTest(unittest.TestCase):
    def test_groups_warnings_and_maps_relation_back_to_source(self) -> None:
        relation_id = deterministic_id("dipul", "DEU", "polygon-with-hole", 0, "relation")
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "mapcreator.log"
            log.write_text(
                "WARNING: OVERPASS_URL environment variable is not set.\n"
                f"WARNING: Multipolygon {relation_id} has a mismatch in outer and inner rings\n"
                f"WARNING: In multipolygon {relation_id} there are incompleted ways\n",
                encoding="utf-8",
            )
            analysis = _mapcreator_messages(log)
            _diagnose_mapcreator_groups(FIXTURE, analysis)
        self.assertEqual(3, analysis["messageCount"])
        self.assertEqual(2, analysis["warningCount"])
        self.assertEqual(2, len(analysis["groups"]))
        for group in analysis["groups"]:
            self.assertEqual(1, group["affectedRelationCount"])
            self.assertEqual(1, group["sourceDiagnostics"]["matchedFeatureCount"])
            self.assertNotIn("relationIds", group)


if __name__ == "__main__":
    unittest.main()
