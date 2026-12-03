"""TDD tests for flowchart schema v1: shapes, repair, clamping, extraction."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import flowchart_spec as spec  # noqa: E402


def _diagram(**overrides):
    diagram = {
        "schema": 1,
        "title": "Alpha Flow",
        "direction": "TD",
        "nodes": [
            {"id": "a", "label": "Alpha", "kind": "start_end"},
            {"id": "b", "label": "Beta", "kind": "step"},
        ],
        "edges": [{"from": "a", "to": "b"}],
    }
    diagram.update(overrides)
    return diagram


class ShapeTests(unittest.TestCase):
    def test_canonical_array_shape(self):
        diagrams, warnings = spec.parse_flowcharts([_diagram()])
        self.assertEqual(len(diagrams), 1)
        self.assertEqual(warnings, [])
        self.assertEqual(diagrams[0]["schema"], 1)
        self.assertEqual(diagrams[0]["title"], "Alpha Flow")

    def test_single_object_shape(self):
        diagrams, _ = spec.parse_flowcharts(_diagram())
        self.assertEqual(len(diagrams), 1)
        self.assertEqual(diagrams[0]["nodes"][0]["id"], "a")

    def test_wrapped_object_shape(self):
        diagrams, _ = spec.parse_flowcharts({"diagrams": [_diagram(), _diagram(title="Beta Flow")]})
        self.assertEqual([d["title"] for d in diagrams], ["Alpha Flow", "Beta Flow"])

    def test_markdown_fence_and_surrounding_prose(self):
        raw = (
            "Sure! Here is the flowchart you asked for:\n\n"
            "```json\n" + json.dumps(_diagram()) + "\n```\n\n"
            "Let me know if you want a second diagram."
        )
        diagrams, warnings = spec.parse_flowcharts(raw)
        self.assertEqual(len(diagrams), 1)
        self.assertEqual(diagrams[0]["title"], "Alpha Flow")
        self.assertEqual(warnings, [])

    def test_prose_without_fence_uses_first_json_value(self):
        raw = "Result: " + json.dumps([_diagram()]) + " — done."
        diagrams, _ = spec.parse_flowcharts(raw)
        self.assertEqual(len(diagrams), 1)

    def test_malformed_json_raises(self):
        with self.assertRaises(spec.FlowchartSpecError):
            spec.parse_flowcharts('{"title": "Broken", "nodes": [}')

    def test_text_without_json_raises(self):
        with self.assertRaises(spec.FlowchartSpecError):
            spec.parse_flowcharts("I cannot draw that, sorry.")

    def test_more_than_two_diagrams_are_truncated_with_warning(self):
        payload = [_diagram(title=f"D{index}") for index in range(4)]
        diagrams, warnings = spec.parse_flowcharts(payload)
        self.assertEqual([d["title"] for d in diagrams], ["D0", "D1"])
        self.assertTrue(any("keeping the first 2" in warning for warning in warnings))


class RepairTests(unittest.TestCase):
    def test_focal_is_clamped_to_two_deterministically(self):
        nodes = [
            {"id": "a", "label": "A", "focal": True},
            {"id": "b", "label": "B", "focal": True},
            {"id": "c", "label": "C", "focal": True},
            {"id": "d", "label": "D", "focal": True},
        ]
        diagrams, warnings = spec.parse_flowcharts(_diagram(nodes=nodes, edges=[]))
        focal_ids = [node["id"] for node in diagrams[0]["nodes"] if node["focal"]]
        self.assertEqual(focal_ids, ["a", "b"])
        self.assertTrue(any("extra focal" in warning for warning in warnings))

    def test_dangling_self_and_duplicate_edges_are_removed(self):
        edges = [
            {"from": "a", "to": "b"},
            {"from": "a", "to": "b"},
            {"from": "a", "to": "a"},
            {"from": "a", "to": "zzz"},
            {"from": "b", "to": "a", "style": "dashed"},
        ]
        diagrams, warnings = spec.parse_flowcharts(_diagram(edges=edges))
        repaired = diagrams[0]["edges"]
        self.assertEqual([(e["from"], e["to"]) for e in repaired], [("a", "b"), ("b", "a")])
        joined = " ".join(warnings)
        self.assertIn("duplicate edge", joined)
        self.assertIn("self-loop", joined)
        self.assertIn("dangling edge", joined)

    def test_edge_label_is_uppercased_and_capped_at_fourteen(self):
        edges = [{"from": "a", "to": "b", "label": "this label is far too long"}]
        diagrams, _ = spec.parse_flowcharts(_diagram(edges=edges))
        label = diagrams[0]["edges"][0]["label"]
        self.assertEqual(label, label.upper())
        self.assertLessEqual(len(label), spec.MAX_EDGE_LABEL_CHARS)
        self.assertTrue(label.endswith("\u2026"))

    def test_missing_ids_are_assigned_and_duplicates_suffixed(self):
        nodes = [
            {"label": "First"},
            {"label": "Second"},
            {"id": "dup", "label": "Third"},
            {"id": "dup", "label": "Fourth"},
        ]
        diagrams, warnings = spec.parse_flowcharts(_diagram(nodes=nodes, edges=[]))
        ids = [node["id"] for node in diagrams[0]["nodes"]]
        self.assertEqual(ids, ["n1", "n2", "dup", "dup-2"])
        self.assertTrue(any("duplicate" in warning for warning in warnings))

    def test_unknown_kind_style_and_direction_fall_back(self):
        nodes = [{"id": "a", "label": "A", "kind": "spaceship"}]
        edges = [{"from": "a", "to": "a", "style": "wavy"}]
        diagrams, _ = spec.parse_flowcharts(
            _diagram(nodes=nodes, edges=edges, direction="sideways")
        )
        self.assertEqual(diagrams[0]["nodes"][0]["kind"], "step")
        self.assertEqual(diagrams[0]["direction"], "TD")
        self.assertEqual(diagrams[0]["edges"], [])

    def test_direction_aliases(self):
        for raw, expected in (("lr", "LR"), ("RL", "LR"), ("TD", "TD"), ("TB", "TD")):
            diagrams, _ = spec.parse_flowcharts(_diagram(direction=raw))
            self.assertEqual(diagrams[0]["direction"], expected)

    def test_long_labels_are_ellipsized_and_utf8_safe(self):
        long_label = "Rekening bank nasabah " * 10
        nodes = [{"id": "a", "label": long_label, "sublabel": "Keterangan " * 20}]
        diagrams, _ = spec.parse_flowcharts(_diagram(nodes=nodes, edges=[]))
        node = diagrams[0]["nodes"][0]
        self.assertLessEqual(len(node["label"]), spec.MAX_NODE_LABEL_CHARS)
        self.assertLessEqual(len(node["sublabel"]), spec.MAX_NODE_SUBLABEL_CHARS)
        self.assertTrue(node["label"].endswith("\u2026"))
        self.assertIn("Rekening bank", node["label"])

    def test_title_falls_back_when_missing(self):
        diagrams, _ = spec.parse_flowcharts({"nodes": [{"id": "a", "label": "A"}]})
        self.assertEqual(diagrams[0]["title"], spec.DEFAULT_TITLE)

    def test_optional_fields_are_omitted_when_empty(self):
        diagrams, _ = spec.parse_flowcharts(
            _diagram(subtitle="   ", note="", edges=[{"from": "a", "to": "b", "label": " "}])
        )
        diagram = diagrams[0]
        self.assertNotIn("subtitle", diagram)
        self.assertNotIn("note", diagram)
        self.assertNotIn("label", diagram["edges"][0])

    def test_more_than_nine_nodes_split_into_two_rank_ordered_diagrams(self):
        nodes = [{"id": f"n{index}", "label": f"Step {index}"} for index in range(1, 13)]
        edges = [{"from": f"n{index}", "to": f"n{index + 1}"} for index in range(1, 12)]
        diagrams, warnings = spec.parse_flowcharts(_diagram(nodes=nodes, edges=edges))
        self.assertEqual(len(diagrams), 2)
        self.assertEqual([len(d["nodes"]) for d in diagrams], [9, 3])
        self.assertEqual([n["id"] for n in diagrams[0]["nodes"]], [f"n{i}" for i in range(1, 10)])
        self.assertEqual([n["id"] for n in diagrams[1]["nodes"]], ["n10", "n11", "n12"])
        # n9 -> n10 crosses the split and must be dropped with a warning.
        self.assertNotIn(
            ("n9", "n10"),
            [(e["from"], e["to"]) for d in diagrams for e in d["edges"]],
        )
        self.assertEqual(len(diagrams[0]["edges"]), 8)
        self.assertEqual(len(diagrams[1]["edges"]), 2)
        self.assertTrue(any("cross-chunk edge" in warning for warning in warnings))

    def test_split_respects_two_diagram_budget_for_very_large_input(self):
        nodes = [{"id": f"n{index}", "label": f"Step {index}"} for index in range(1, 22)]
        diagrams, warnings = spec.parse_flowcharts(_diagram(nodes=nodes, edges=[]))
        self.assertEqual(len(diagrams), 2)
        self.assertEqual(sum(len(d["nodes"]) for d in diagrams), 18)
        self.assertTrue(any("budget" in warning for warning in warnings))


class SerializationTests(unittest.TestCase):
    def test_canonical_json_is_deterministic_and_roundtrips(self):
        diagrams, _ = spec.parse_flowcharts(_diagram())
        first = spec.canonical_json(diagrams)
        second = spec.canonical_json(spec.parse_flowcharts(_diagram())[0])
        self.assertEqual(first, second)
        self.assertEqual(json.loads(first), diagrams)

    def test_parse_does_not_mutate_input(self):
        payload = _diagram(nodes=[{"id": "a", "label": "A", "focal": True},
                                  {"id": "b", "label": "B", "focal": True},
                                  {"id": "c", "label": "C", "focal": True}])
        snapshot = json.loads(json.dumps(payload))
        spec.parse_flowcharts(payload)
        self.assertEqual(payload, snapshot)


class VisibleTextTests(unittest.TestCase):
    def test_extract_visible_text_excludes_structural_keys(self):
        diagram = _diagram(
            title="Alur Verifikasi",
            subtitle="PROSES BANK",
            note="Catatan editorial untuk tim.",
            nodes=[
                {"id": "a", "label": "Mulai", "sublabel": "NASABAH", "kind": "start_end"},
                {"id": "b", "label": "Periksa dokumen", "kind": "decision"},
            ],
            edges=[{"from": "a", "to": "b", "label": "lanjut", "style": "dashed"}],
        )
        diagrams, _ = spec.parse_flowcharts(diagram)
        text = spec.extract_visible_text(diagrams)
        for visible in ("Alur Verifikasi", "PROSES BANK", "Catatan editorial", "Mulai",
                        "NASABAH", "Periksa dokumen", "LANJUT"):
            self.assertIn(visible, text)
        tokens = set(text.split())
        for structural in ("schema", "direction", "kind", "style", "from", "to",
                           "nodes", "edges", "focal", "id"):
            self.assertNotIn(structural, tokens)

    def test_extract_visible_text_accepts_a_single_diagram(self):
        diagrams, _ = spec.parse_flowcharts(_diagram())
        text = spec.extract_visible_text(diagrams[0])
        self.assertIn("Alpha", text)
        self.assertIn("Beta", text)

    def test_extract_visible_text_is_empty_for_no_diagrams(self):
        self.assertEqual(spec.extract_visible_text([]), "")


if __name__ == "__main__":
    unittest.main()
