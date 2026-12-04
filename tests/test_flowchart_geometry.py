"""TDD geometry tests for the editorial flowchart engine (layout + SVG + PDF)."""

from __future__ import annotations

import io
import sys
import unittest
import xml.etree.ElementTree as ET
from itertools import combinations
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import pymupdf  # noqa: E402

import flowchart_render as render  # noqa: E402
import flowchart_spec as spec  # noqa: E402

ENGLISH_TD = {
    "schema": 1,
    "title": "How a Transcript Becomes a Summary",
    "subtitle": "PORTABLE DESKTOP PIPELINE",
    "direction": "TD",
    "note": "Captions are fetched first; the model never sees a video it cannot caption.",
    "nodes": [
        {"id": "start", "label": "Paste a YouTube URL", "kind": "start_end", "focal": True},
        {"id": "fetch", "label": "Fetch captions with yt-dlp", "sublabel": "MANUAL FIRST",
         "kind": "step"},
        {"id": "exists", "label": "Captions available?", "kind": "decision"},
        {"id": "parse", "label": "Parse and clean the transcript", "sublabel": "CUE TO TEXT",
         "kind": "step"},
        {"id": "ai", "label": "Summarize with the selected preset", "kind": "step",
         "focal": True},
        {"id": "pdf", "label": "Export the PDF report", "kind": "external"},
        {"id": "archive", "label": "Store in the local library", "sublabel": "JSON INDEX",
         "kind": "store"},
        {"id": "warn", "label": "Show the error and retry", "kind": "step"},
        {"id": "done", "label": "Done", "kind": "start_end"},
    ],
    "edges": [
        {"from": "start", "to": "fetch"},
        {"from": "fetch", "to": "exists"},
        {"from": "exists", "to": "parse", "label": "yes"},
        {"from": "exists", "to": "warn", "label": "no", "style": "dashed"},
        {"from": "parse", "to": "ai"},
        {"from": "ai", "to": "archive"},
        {"from": "ai", "to": "pdf", "label": "export"},
        {"from": "archive", "to": "done"},
        {"from": "warn", "to": "fetch", "label": "retry"},
        {"from": "start", "to": "parse", "label": "skip ahead"},
        {"from": "fetch", "to": "done", "label": "fast path", "style": "dashed"},
    ],
}

BAHASA_LR = {
    "schema": 1,
    "title": "Alur Verifikasi Rekening Bank",
    "subtitle": "PROSES ONBOARDING NASABAH",
    "direction": "LR",
    "note": "Setiap langkah dicatat agar audit internal dapat menelusuri keputusan.",
    "nodes": [
        {"id": "mulai", "label": "Nasabah mengunggah dokumen identitas",
         "kind": "start_end", "focal": True},
        {"id": "periksa", "label": "Apakah dokumen sudah lengkap dan terbaca jelas?",
         "kind": "decision"},
        {"id": "verifikasi", "label": "Verifikasi data dengan sistem bank",
         "sublabel": "BUKU TABUNGAN", "kind": "step"},
        {"id": "rekening", "label": "Rekening bank berhasil diverifikasi",
         "kind": "store", "focal": True},
        {"id": "tolak", "label": "Kirim pemberitahuan penolakan kepada nasabah",
         "kind": "step"},
        {"id": "ulang", "label": "Minta nasabah mengunggah ulang dokumen",
         "kind": "step"},
        {"id": "selesai", "label": "Selesai", "kind": "start_end"},
    ],
    "edges": [
        {"from": "mulai", "to": "periksa"},
        {"from": "periksa", "to": "verifikasi", "label": "lengkap"},
        {"from": "periksa", "to": "tolak", "label": "tidak lengkap", "style": "dashed"},
        {"from": "verifikasi", "to": "rekening"},
        {"from": "tolak", "to": "ulang"},
        {"from": "ulang", "to": "periksa", "label": "coba lagi"},
        {"from": "mulai", "to": "rekening", "label": "jalur cepat", "style": "dashed"},
        {"from": "rekening", "to": "selesai"},
    ],
}

# Compact 3-stage horizontal flow (4 ranks, 972 x 536 px, aspect 1.81): it must
# survive auto-orientation and become an A4 landscape page in the PDF.
COMPACT_LR = {
    "schema": 1,
    "title": "Compact Review Loop",
    "subtitle": "THREE STAGE HORIZONTAL FLOW",
    "direction": "LR",
    "note": "A compact horizontal review keeps every stage visible at a glance.",
    "nodes": [
        {"id": "n1", "label": "Draft arrives", "kind": "start_end", "focal": True},
        {"id": "n2", "label": "Check facts", "kind": "step"},
        {"id": "n3", "label": "Check tone", "kind": "step"},
        {"id": "n4", "label": "Check sources", "kind": "step"},
        {"id": "n5", "label": "Editor approves?", "kind": "decision"},
        {"id": "n6", "label": "Polish copy", "kind": "step"},
        {"id": "n7", "label": "Publish", "kind": "start_end"},
    ],
    "edges": [
        {"from": "n1", "to": "n2"},
        {"from": "n1", "to": "n3"},
        {"from": "n1", "to": "n4"},
        {"from": "n2", "to": "n5"},
        {"from": "n3", "to": "n6"},
        {"from": "n4", "to": "n7"},
        {"from": "n5", "to": "n6", "label": "yes"},
        {"from": "n5", "to": "n7", "label": "no", "style": "dashed"},
    ],
}

FIXTURES = {"english_td": ENGLISH_TD, "bahasa_lr": BAHASA_LR}


def _layout(payload, theme="light", *, auto_orient=False):
    """Explicit layout for M1 invariants; auto-orientation has its own test."""
    diagrams, warnings = spec.parse_flowcharts(payload)
    return (
        render.layout_diagram(diagrams[0], theme, auto_orient=auto_orient),
        warnings,
    )


def _all_layouts():
    for name, payload in FIXTURES.items():
        layout, _ = _layout(payload)
        yield name, layout


class LayoutTests(unittest.TestCase):
    def test_canvas_is_snapped_to_the_four_pixel_grid(self):
        for name, layout in _all_layouts():
            with self.subTest(fixture=name):
                self.assertEqual(layout.width % 4, 0)
                self.assertEqual(layout.height % 4, 0)

    def test_pairwise_node_boxes_keep_at_least_eight_pixels(self):
        for name, layout in _all_layouts():
            with self.subTest(fixture=name):
                for first, second in combinations(layout.nodes, 2):
                    horizontal = max(
                        second.rect.x - first.rect.right, first.rect.x - second.rect.right
                    )
                    vertical = max(
                        second.rect.y - first.rect.bottom, first.rect.y - second.rect.bottom
                    )
                    self.assertTrue(
                        horizontal >= 8 or vertical >= 8,
                        msg=f"{first.id} and {second.id} overlap",
                    )

    def test_wrapped_lines_fit_every_inner_text_rect(self):
        measurer = render.default_measurer()
        for name, layout in _all_layouts():
            with self.subTest(fixture=name):
                for node in layout.nodes:
                    self.assertLessEqual(node.text_height, node.inner.h + 1e-6,
                                         msg=f"{node.id} text block too tall")
                    for line in node.label_lines:
                        width = measurer.width(line, render.LABEL_SIZE, "sans")
                        self.assertLessEqual(width, node.inner.w + 1e-6,
                                             msg=f"{node.id} label overflows: {line!r}")
                    for line in node.sublabel_lines:
                        width = measurer.width(line, render.SUBLABEL_SIZE, "mono")
                        self.assertLessEqual(width, node.inner.w + 1e-6,
                                             msg=f"{node.id} sublabel overflows: {line!r}")

    def test_decision_inner_rect_clears_the_chamfer(self):
        for name, layout in _all_layouts():
            with self.subTest(fixture=name):
                decisions = [node for node in layout.nodes if node.kind == "decision"]
                self.assertTrue(decisions)
                for node in decisions:
                    chamfer = render._KIND_METRICS["decision"].chamfer
                    self.assertGreaterEqual(node.inner.x - node.rect.x, chamfer)
                    self.assertGreaterEqual(node.inner.y - node.rect.y, chamfer)
                    self.assertGreaterEqual(node.rect.right - node.inner.right, chamfer)
                    self.assertGreaterEqual(node.rect.bottom - node.inner.bottom, chamfer)
                    self.assertLessEqual(node.text_height, node.inner.h)

    def test_bahasa_decision_wraps_instead_of_clipping(self):
        layout, _ = _layout(BAHASA_LR)
        decision = next(node for node in layout.nodes if node.kind == "decision")
        self.assertGreaterEqual(len(decision.label_lines), 2)
        self.assertLessEqual(len(decision.label_lines), render.MAX_LABEL_LINES)
        self.assertIn("Apakah", decision.label_lines[0])

    def test_lr_auto_orientation_flips_wide_ribbons_and_keeps_compact_flows(self):
        # >1250 px (and a wide aspect) flips a long horizontal ribbon to TD.
        explicit = _layout(BAHASA_LR, auto_orient=False)[0]
        self.assertEqual(explicit.direction, "LR")
        self.assertGreater(explicit.width, render.MAX_LR_WIDTH)
        flipped = _layout(BAHASA_LR, auto_orient=True)[0]
        self.assertEqual(flipped.direction, "TD")
        self.assertGreater(flipped.height, flipped.width)

        # More than five ranks also flips, even for a narrow chain.
        chain = {
            "title": "Six Stage Chain",
            "direction": "LR",
            "nodes": [{"id": f"n{i}", "label": f"Step {i}"} for i in range(1, 7)],
            "edges": [{"from": f"n{i}", "to": f"n{i + 1}"} for i in range(1, 6)],
        }
        parsed, _ = spec.parse_flowcharts(chain)
        self.assertGreater(render._lr_rank_count(parsed[0]), render.MAX_LR_RANKS)
        self.assertEqual(
            render.layout_diagram(parsed[0], auto_orient=False).direction, "LR"
        )
        self.assertEqual(
            render.layout_diagram(parsed[0], auto_orient=True).direction, "TD"
        )

        # A compact 3-5 stage flow stays horizontal in both modes.
        compact = _layout(COMPACT_LR, auto_orient=False)[0]
        self.assertEqual(compact.direction, "LR")
        self.assertGreater(compact.width / compact.height, 1.35)
        auto_compact = _layout(COMPACT_LR, auto_orient=True)[0]
        self.assertEqual(auto_compact.direction, "LR")
        self.assertEqual((auto_compact.width, auto_compact.height),
                         (compact.width, compact.height))

    def test_compact_four_stage_lr_row_stays_horizontal(self):
        row = {
            "title": "Four Stage Row",
            "direction": "LR",
            "nodes": [{"id": f"n{i}", "label": f"Step {i}"} for i in range(1, 5)],
            "edges": [{"from": f"n{i}", "to": f"n{i + 1}"} for i in range(1, 4)],
        }
        parsed, _ = spec.parse_flowcharts(row)
        explicit = render.layout_diagram(parsed[0], auto_orient=False)
        auto = render.layout_diagram(parsed[0], auto_orient=True)
        self.assertEqual(explicit.direction, "LR")
        self.assertEqual(auto.direction, "LR")
        self.assertLessEqual(auto.width, render.MAX_LR_SOFT_WIDTH)
        self.assertGreater(auto.width / auto.height, 2.4)

    def test_nodes_paths_and_labels_stay_inside_the_canvas(self):
        for name, layout in _all_layouts():
            with self.subTest(fixture=name):
                for node in layout.nodes:
                    self.assertGreaterEqual(node.rect.x, 0)
                    self.assertGreaterEqual(node.rect.y, 0)
                    self.assertLessEqual(node.rect.right, layout.width)
                    self.assertLessEqual(node.rect.bottom, layout.height)
                    self.assertGreaterEqual(node.inner.x, node.rect.x)
                    self.assertLessEqual(node.inner.right, node.rect.right)
                for edge in layout.edges:
                    for point in edge.points:
                        self.assertGreaterEqual(point.x, 0)
                        self.assertGreaterEqual(point.y, 0)
                        self.assertLessEqual(point.x, layout.width)
                        self.assertLessEqual(point.y, layout.height)
                    if edge.label_rect is not None:
                        self.assertGreaterEqual(edge.label_rect.x, 0)
                        self.assertGreaterEqual(edge.label_rect.y, 0)
                        self.assertLessEqual(edge.label_rect.right, layout.width)
                        self.assertLessEqual(edge.label_rect.bottom, layout.height)
                if layout.note_rect is not None:
                    self.assertLessEqual(layout.note_rect.right, layout.width)

    def test_no_segment_crosses_a_non_endpoint_node(self):
        for name, layout in _all_layouts():
            with self.subTest(fixture=name):
                self.assertTrue(any(edge.is_back for edge in layout.edges))
                for edge in layout.edges:
                    self.assertGreaterEqual(len(edge.segments), 1)
                    for node in layout.nodes:
                        if node.id in (edge.source, edge.target):
                            continue
                        for start, end in edge.segments:
                            self.assertFalse(
                                render.segment_hits_rect(start, end, node.rect, pad=0.5),
                                msg=(
                                    f"{edge.source}->{edge.target} crosses {node.id} "
                                    f"({start} -> {end})"
                                ),
                            )

    def test_skip_rank_edges_use_an_outer_channel(self):
        layout, _ = _layout(ENGLISH_TD)
        skip = next(edge for edge in layout.edges if edge.source == "start" and edge.target == "parse")
        # A skip-rank route must have two extra corners compared to a plain elbow.
        self.assertGreaterEqual(len(skip.points), 6)
        self.assertTrue(skip.is_back is False)

    def test_back_edges_are_dashed_on_an_outer_gutter(self):
        layout, _ = _layout(ENGLISH_TD)
        back = next(edge for edge in layout.edges if edge.is_back)
        self.assertEqual((back.source, back.target), ("warn", "fetch"))
        self.assertGreaterEqual(len(back.points), 5)
        # The gutter run is a long vertical line outside the node columns.
        verticals = [
            abs(end.y - start.y)
            for start, end in back.segments
            if abs(end.x - start.x) < 1e-6
        ]
        self.assertTrue(max(verticals) > 100)

    def test_all_segments_are_orthogonal(self):
        for name, layout in _all_layouts():
            with self.subTest(fixture=name):
                for edge in layout.edges:
                    for start, end in edge.segments:
                        self.assertTrue(
                            abs(start.x - end.x) < 1e-6 or abs(start.y - end.y) < 1e-6,
                            msg=f"diagonal segment on {edge.source}->{edge.target}",
                        )

    def test_attach_points_shared_by_multiple_edges_are_fanned(self):
        for name, layout in _all_layouts():
            with self.subTest(fixture=name):
                saw_fan = False
                for node in layout.nodes:
                    for points in node.attachments.values():
                        if len(points) < 2:
                            continue
                        saw_fan = True
                        coords = sorted(
                            point.x if layout.direction == "TD" else point.y
                            for point in points
                        )
                        for first, second in zip(coords, coords[1:]):
                            self.assertGreaterEqual(second - first, 12.0 - 1e-6,
                                                    msg=f"tight fan on {node.id}")
                self.assertTrue(saw_fan)

    def test_parallel_bus_segments_are_staggered_by_sixteen_pixels(self):
        for name, layout in _all_layouts():
            with self.subTest(fixture=name):
                by_source = {}
                for edge in layout.edges:
                    by_source.setdefault(edge.source, []).append(edge)
                checked = 0
                for source, edges in by_source.items():
                    if len(edges) < 2:
                        continue
                    lanes = [
                        edge.points[1].y if layout.direction == "TD" else edge.points[1].x
                        for edge in edges
                    ]
                    lanes.sort()
                    for first, second in zip(lanes, lanes[1:]):
                        if second - first > 1e-6:
                            checked += 1
                            self.assertGreaterEqual(second - first, 16.0 - 1e-6,
                                                    msg=f"merged lanes on {source}")
                self.assertGreater(checked, 0)

    def test_edge_labels_are_caps_with_padded_opaque_masks(self):
        measurer = render.default_measurer()
        for name, layout in _all_layouts():
            with self.subTest(fixture=name):
                labelled = [edge for edge in layout.edges if edge.label]
                self.assertTrue(labelled)
                for edge in labelled:
                    self.assertEqual(edge.label, edge.label.upper())
                    self.assertLessEqual(len(edge.label), spec.MAX_EDGE_LABEL_CHARS)
                    self.assertIsNotNone(edge.label_rect)
                    text_w = measurer.width(edge.label, render.EDGE_LABEL_SIZE, "mono")
                    self.assertGreaterEqual(
                        edge.label_rect.w - text_w, 2 * render.EDGE_LABEL_PADDING - 4
                    )
                    for node in layout.nodes:
                        self.assertFalse(
                            render.segment_hits_rect(
                                render.Point(edge.label_rect.x, edge.label_rect.cy),
                                render.Point(edge.label_rect.right, edge.label_rect.cy),
                                node.rect,
                                pad=0.5,
                            ),
                            msg=f"label {edge.label!r} overlaps {node.id}",
                        )

    def test_layout_metadata_exposes_counts_and_max_lines(self):
        wrapped = False
        for name, layout in _all_layouts():
            with self.subTest(fixture=name):
                self.assertEqual(len(layout.nodes), len(FIXTURES[name]["nodes"]))
                self.assertEqual(len(layout.edges), len(FIXTURES[name]["edges"]))
                wrapped = wrapped or any(len(node.label_lines) > 1 for node in layout.nodes)
                self.assertLessEqual(
                    max(len(node.label_lines) for node in layout.nodes),
                    render.MAX_LABEL_LINES,
                )
        self.assertTrue(wrapped)


class SvgTests(unittest.TestCase):
    def _svg(self, payload, theme="light"):
        diagrams, _ = spec.parse_flowcharts(payload)
        return render.render_svg(diagrams[0], theme), diagrams[0]

    def test_svg_is_valid_xml_with_accessibility_hooks(self):
        svg, _ = self._svg(ENGLISH_TD)
        root = ET.fromstring(svg)
        self.assertEqual(root.tag, "{http://www.w3.org/2000/svg}svg")
        self.assertEqual(root.get("role"), "img")
        labelled = root.get("aria-labelledby", "")
        ids = {element.get("id") for element in root.iter() if element.get("id")}
        for expected in labelled.split():
            self.assertIn(expected, ids)
        title = root.find("{http://www.w3.org/2000/svg}title")
        desc = root.find("{http://www.w3.org/2000/svg}desc")
        self.assertIsNotNone(title)
        self.assertIsNotNone(desc)
        self.assertIn("How a Transcript", "".join(title.itertext()))
        self.assertIn("9 nodes", "".join(desc.itertext()))

    def test_ids_are_unique_across_multi_diagram_output(self):
        diagrams, _ = spec.parse_flowcharts([ENGLISH_TD, BAHASA_LR])
        svgs = render.render_svgs(diagrams)
        self.assertEqual(len(svgs), 2)
        seen: list[str] = []
        for svg in svgs:
            root = ET.fromstring(svg)
            seen.extend(element.get("id") for element in root.iter() if element.get("id"))
        self.assertEqual(len(seen), len(set(seen)))

    def test_arrowheads_are_polygons_and_no_markers_or_baseline_attributes(self):
        svg, _ = self._svg(ENGLISH_TD)
        self.assertNotIn("<marker", svg)
        self.assertNotIn("dominant-baseline", svg)
        self.assertNotIn("marker-end", svg)
        layout, _ = _layout(ENGLISH_TD)
        root = ET.fromstring(svg)
        edges_group = next(
            element for element in root.iter() if element.get("id") == f"{layout.key}-edges"
        )
        polygons = edges_group.findall("{http://www.w3.org/2000/svg}polygon")
        paths = edges_group.findall("{http://www.w3.org/2000/svg}path")
        self.assertEqual(len(polygons), len(layout.edges))
        self.assertEqual(len(paths), len(layout.edges))

    def test_paths_use_rounded_quadratic_elbows(self):
        svg, _ = self._svg(ENGLISH_TD)
        self.assertIn(" Q ", svg)
        layout, _ = _layout(ENGLISH_TD)
        rounded = [
            edge
            for edge in layout.edges
            if len(edge.points) > 2
        ]
        self.assertTrue(rounded)
        for edge in rounded:
            path = render._rounded_path(edge.points)
            self.assertIn("Q ", path)
            self.assertTrue(path.startswith("M "))

    def test_xml_special_characters_are_escaped(self):
        payload = {
            "title": 'A < B & "C" > D',
            "nodes": [
                {"id": "a", "label": "x < y & z > w"},
                {"id": "b", "label": "quote \" and apostrophe '"},
            ],
            "edges": [{"from": "a", "to": "b", "label": "<&>"}],
        }
        svg, diagram = self._svg(payload)
        root = ET.fromstring(svg)
        title = root.find("{http://www.w3.org/2000/svg}title")
        self.assertEqual("".join(title.itertext()), 'A < B & "C" > D')
        text = "".join("".join(element.itertext()) for element in root.iter())
        self.assertIn("x < y & z > w", text)
        self.assertIn("quote \" and apostrophe '", text)
        self.assertIn("<&>", text)
        self.assertNotIn("&amp;amp;", svg)

    def test_render_is_byte_identical_across_runs(self):
        for name, payload in FIXTURES.items():
            with self.subTest(fixture=name):
                first, _ = self._svg(payload)
                second, _ = self._svg(payload)
                self.assertEqual(first.encode("utf-8"), second.encode("utf-8"))
                first_layout, _ = _layout(payload)
                second_layout, _ = _layout(payload)
                self.assertEqual(first_layout, second_layout)

    def test_light_and_dark_tokens_are_baked_into_the_svg(self):
        for theme, paper, ink, accent in (
            ("light", "#f5f5f5", "#2d3142", "#bf4520"),
            ("dark", "#1b1917", "#f3efea", "#d97757"),
        ):
            with self.subTest(theme=theme):
                svg, _ = self._svg(ENGLISH_TD, theme)
                self.assertIn(f'fill="{paper}"', svg)
                self.assertIn(f'fill="{ink}"', svg)
                self.assertIn(f'stroke="{accent}"', svg)
                self.assertNotIn("url(#", svg)
                self.assertNotIn("filter=", svg)
                self.assertNotIn("var(--", svg)

    def test_standalone_html_is_offline_and_contains_every_diagram(self):
        diagrams, _ = spec.parse_flowcharts([ENGLISH_TD, BAHASA_LR])
        html = render.render_standalone_html(diagrams, "dark")
        self.assertTrue(html.startswith("<!DOCTYPE html>"))
        self.assertIn("How a Transcript Becomes a Summary", html)
        self.assertIn("Alur Verifikasi Rekening Bank", html)
        self.assertIn("#1b1917", html)
        self.assertNotIn("<script", html)
        self.assertNotIn("src=", html)
        self.assertNotIn("href=", html)
        self.assertNotIn("@import", html)
        self.assertNotIn("url(", html)
        self.assertEqual(html, render.render_standalone_html(diagrams, "dark"))


class StoryPdfTests(unittest.TestCase):
    @staticmethod
    def _to_pdf(html: str) -> bytes:
        story = pymupdf.Story(html=html, em=10)
        buffer = io.BytesIO()
        writer = pymupdf.DocumentWriter(buffer)
        more = 1
        pages = 0
        while more and pages < 4:
            device = writer.begin_page(pymupdf.paper_rect("a4"))
            more, _filled = story.place(pymupdf.Rect(40, 40, 555, 802))
            story.draw(device)
            writer.end_page()
            pages += 1
        writer.close()
        return buffer.getvalue()

    def test_light_and_dark_diagrams_render_inside_pymupdf_story(self):
        diagrams, _ = spec.parse_flowcharts([ENGLISH_TD, BAHASA_LR])
        for theme, payload in (("light", ENGLISH_TD), ("dark", BAHASA_LR)):
            with self.subTest(theme=theme):
                html = render.render_standalone_html([payload], theme)
                data = self._to_pdf(html)
                self.assertTrue(data.startswith(b"%PDF-"))
                self.assertGreater(len(data), 10_000)
                document = pymupdf.open("pdf", data)
                self.assertGreaterEqual(document.page_count, 1)
                page = document[0]
                self.assertGreater(len(page.get_images()), 0)
                pixmap = page.get_pixmap(dpi=72)
                colors = set()
                for y in range(0, pixmap.height, 9):
                    for x in range(0, pixmap.width, 9):
                        colors.add(pixmap.pixel(x, y))
                self.assertGreater(len(colors), 3)


if __name__ == "__main__":
    unittest.main()
