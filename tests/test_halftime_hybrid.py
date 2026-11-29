"""Offline contract tests for Halftime's original hybrid panel."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "halftime_hybrid_tests", ROOT / "devices" / "halftime" / "build_hybrid.py"
)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("could not load Halftime hybrid builder")
hybrid = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(hybrid)


class HalftimeHybridSourceTests(unittest.TestCase):
    def test_shader_geometry_tracks_native_hit_rectangles(self) -> None:
        shader = hybrid.shader_source()
        for name, (x, y, width, height, radius) in hybrid.DIALS.items():
            self.assertLessEqual(x + width, hybrid.WIDTH)
            self.assertLessEqual(y + height, hybrid.HEIGHT)
            self.assertIn(
                f"const float2 {name.upper()}_CENTER = float2({(x + width / 2) * 4}, {(y + height / 2) * 4});",
                shader,
            )
            self.assertIn(f"const float {name.upper()}_RADIUS = {radius};", shader)

    def test_centered_pitch_ring_is_empty_at_zero(self) -> None:
        shader = (hybrid.HERE / "panel.sksl").read_text(encoding="utf-8")
        self.assertIn("active *= step(.002, abs(sweep));", shader)
        self.assertIn("paintReel", shader)
        self.assertIn("audioMedium.x * 2. * PI", shader)

    def test_retro_brand_is_shader_native_and_controls_clear_the_divider(self) -> None:
        shader = (hybrid.HERE / "panel.sksl").read_text(encoding="utf-8")
        self.assertIn("retroWordmark", shader)
        self.assertIn("paintDeckMark", shader)
        for _, (x, y, width, height, radius) in hybrid.DIALS.items():
            del x, width
            center_y = (y + height / 2) * 4
            self.assertGreater(center_y - radius - 8, 104)

    def test_workspace_declares_its_sources_and_outputs(self) -> None:
        project = json.loads((hybrid.HERE / "bitwig-project.json").read_text(encoding="utf-8"))
        self.assertEqual(project["sources"]["sksl"], ["panel.sksl"])
        self.assertEqual(project["preflight"]["expectedNitroOutputs"], 1)
        self.assertEqual(project["sources"]["nitro"], ["halftime.nitro", "panel_state.nitro"])


class HalftimeHybridBuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.compiler_inputs = ROOT / "local/host-tools/windows-x86_64-bitwig-6.1.3/compiler-inputs.json"
        if not cls.compiler_inputs.exists():
            raise unittest.SkipTest("local 6.1.3 compiler inputs are unavailable")
        cls.temporary = tempfile.TemporaryDirectory(prefix="halftime-hybrid-")
        cls.output = Path(cls.temporary.name)
        cls.report = hybrid.build_candidate(cls.output, compiler_inputs=cls.compiler_inputs)
        cls.document = json.loads((cls.output / "halftime-hybrid.json").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls) -> None:
        if hasattr(cls, "temporary"):
            cls.temporary.cleanup()

    def test_candidate_roundtrips_and_validates(self) -> None:
        hybrid.validate(
            self.document,
            (self.output / "halftime.nitrobin").read_bytes(),
            (self.output / "panel_state.nitrobin").read_bytes(),
            hybrid.shader_source(),
        )
        self.assertEqual(self.report["bars_parameter"], "integer 1..5")
        self.assertEqual(self.report["panel_grid"], [112, 53])
        self.assertEqual(self.report["nitro_outputs"], 1)
        self.assertEqual(self.report["panel_state_outputs"], 2)

    def test_display_vectors_are_isolated_from_the_stateful_audio_core(self) -> None:
        objects = list(hybrid.h.iter_owned_objects(self.document["body"]))
        components = [item for item in objects if item["class_id"] == 1721]
        self.assertEqual(len(components), 2)
        output_names = {
            tuple(
                entry["Object"]["fields"]["name#8557"]["value"]
                for entry in item["fields"]["nitro_outputs#15757"]["value"]
            ): item
            for item in components
        }
        self.assertIn(("out",), output_names)
        self.assertIn(("ui_controls", "ui_motion"), output_names)
        drawing = next(item for item in objects if item["class_id"] == 5512)
        connections = drawing["fields"]["settings#6194"]["value"]["fields"][
            "inport_connections#614"
        ]["value"]
        for index, port in enumerate((0, 1)):
            fields = connections[index]["Object"]["fields"]
            source = objects[fields["source_component#248"]["value"] - 1]
            self.assertIs(source, output_names[("ui_controls", "ui_motion")])
            self.assertEqual(fields["outport_index#249"]["value"], port)

    def test_bars_is_a_native_integer_parameter(self) -> None:
        objects = list(hybrid.h.iter_owned_objects(self.document["body"]))
        bars = next(
            item
            for item in objects
            if item["class_id"] == hybrid.INTEGER_CLASS
            and item["fields"].get("name#374", {}).get("value") == "Bars"
        )
        value_type = bars["fields"]["value_type#702"]["value"]["fields"]
        self.assertEqual(
            [value_type[key]["value"] for key in ("min#345", "max#346", "default_value#6956")],
            [1, 5, 1],
        )

    def test_bottom_values_and_native_header_copy_are_absent(self) -> None:
        objects = list(hybrid.h.iter_owned_objects(self.document["body"]))
        self.assertFalse(any(item["class_id"] == 1713 for item in objects))
        labels = {
            item["fields"]["text#6219"]["value"]
            for item in objects
            if item["class_id"] == 1683
        }
        self.assertNotIn("HALFTIME", labels)
        self.assertNotIn("TAPE BUFFER / POLARITY", labels)

    def test_delay_compensation_uses_the_embedded_audio_proxy(self) -> None:
        objects = list(hybrid.h.iter_owned_objects(self.document["body"]))

        def resolve(wrapper: dict) -> dict:
            return objects[wrapper["value"] - 1]

        core = next(item for item in objects if item["class_id"] == 1721)
        core_connections = core["fields"]["settings#6194"]["value"]["fields"][
            "inport_connections#614"
        ]["value"]
        compensation = resolve(core_connections[0]["Object"]["fields"]["source_component#248"])
        self.assertEqual(compensation["class_id"], 1371)
        delay_connections = compensation["fields"]["settings#6194"]["value"]["fields"][
            "inport_connections#614"
        ]["value"]
        proxy = resolve(delay_connections[0]["Object"]["fields"]["source_component#248"])
        self.assertEqual(proxy["class_id"], 154)
        proxy_entries = self.document["body"]["fields"]["proxy_in_ports#177"]["value"]
        self.assertEqual(len(proxy_entries), 2)
        self.assertIs(objects[proxy_entries[0]["ObjectRef"] - 1], proxy)
        self.assertEqual(proxy_entries[1]["Object"]["class_id"], 154)
        self.assertEqual(proxy_entries[1]["Object"]["fields"]["port#301"]["value"]["class_id"], 61)

    def test_adapter_preserves_authoritative_shader(self) -> None:
        adapter = hybrid.load(ROOT / "scripts" / "editor_adapter.py", "halftime_gui_adapter_test")
        output = self.output / "editor" / "Halftime.bwdevice"
        report = adapter.run(hybrid.HERE, output, compiler_inputs=self.compiler_inputs)
        self.assertTrue(output.is_file())
        self.assertEqual(report["sha256"], hybrid.h.digest_file(output))


if __name__ == "__main__":
    unittest.main()
