"""Source-only builder, panel, and event-route checks for Rivet."""
from __future__ import annotations

import copy
from dataclasses import replace
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

from devices.common import document_graph as graph


ROOT = Path(__file__).resolve().parents[1]


def load(path: Path, name: str):
    specification = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(specification)
    sys.modules[name] = module
    specification.loader.exec_module(module)
    return module


builder = load(ROOT / "devices/rivet/build.py", "rivet_builder_test")
source_builder = load(ROOT / "devices/rivet/build_source.py", "rivet_source_builder_test")
preflight = load(ROOT / "scripts/device_preflight.py", "rivet_preflight_test")
COMPILER = ROOT / "local/host-tools/windows-x86_64-bitwig-6.1.3/compiler-inputs.json"
if not COMPILER.is_file():
    COMPILER = ROOT / "local/host-tools/macos-arm64-bitwig-6.1.3/compiler-inputs.json"


class RivetBuilderTests(unittest.TestCase):
    def test_panel_groups_cover_all_controls_once(self):
        items = builder.layout.panel_items()
        controls = [item for item in items if item.kind != "label"]
        self.assertEqual(sorted(item.control for item in controls), sorted(s.name for s in builder.SPECS))
        for item in controls:
            if item.control.startswith("Oscillator"):
                self.assertEqual(item.section, "osc" + item.control.split()[1])
            if item.kind == "knob":
                label = next(label for label in items if label.kind == "label" and label.control == item.control)
                self.assertEqual((label.x, label.width), (item.x, item.width))
                self.assertLessEqual(label.y + label.height, item.y)
                self.assertGreaterEqual(item.width, 8)

    def test_panel_rejects_overflow_and_narrow_knobs(self):
        items = builder.layout.panel_items()
        index = next(i for i, item in enumerate(items) if item.kind == "knob")
        for changes in ({"width": 6}, {"x": 0}, {"y": 50}):
            broken = list(items)
            broken[index] = replace(items[index], **changes)
            with self.assertRaises(AssertionError):
                builder.layout.validate(broken)

    def test_section_rails_share_the_native_layout(self):
        shader = builder.shader_source()
        self.assertNotIn("/* SECTION_", shader)
        for section in builder.layout.SECTIONS[1:]:
            self.assertIn(f"lineMask(p.x, {section.left * 4}., .42)", shader)

    def test_public_contract_uses_original_event_input(self):
        project = json.loads((builder.HERE / "bitwig-project.json").read_text(encoding="utf-8"))
        self.assertEqual(project["identity"]["uuid"], builder.UUID)
        self.assertEqual(project["preflight"]["profile"], preflight.INSTRUMENT_EVENT_613_PROFILE)
        self.assertEqual(project["preflight"]["expectedNitroInputs"], 44)
        self.assertEqual(project["preflight"]["requiredEventInputPort"], "note_in")

    def test_source_build_and_probe_are_deterministic_and_wired(self):
        with tempfile.TemporaryDirectory(prefix="rivet-source-") as temporary:
            root = Path(temporary)
            first = source_builder.build_candidate(root / "first", compiler_inputs=COMPILER)
            second = source_builder.build_candidate(root / "second", compiler_inputs=COMPILER)
            probe = source_builder.build_candidate(root / "probe", compiler_inputs=COMPILER, probe=True)
            self.assertEqual(first["artifact_sha256"], second["artifact_sha256"])
            self.assertNotEqual(first["artifact_sha256"], probe["artifact_sha256"])
            document = json.loads((root / "first/rivet.json").read_text(encoding="utf-8"))
            binary = (root / "first/rivet_v1.nitrobin").read_bytes()
            objects = list(graph.iter_owned_objects(document["body"]))
            fields = document["body"]["fields"]
            self.assertEqual(next(iter(fields)), "proxy_in_ports#177")
            proxy_entries = fields["proxy_in_ports#177"]["value"]
            self.assertEqual([entry["Object"]["class_id"] for entry in proxy_entries], [154, 154])
            audio_proxy = proxy_entries[0]["Object"]
            source = fields["child_components#173"]["value"][0]["Object"]
            source_ref = source["fields"]["settings#6194"]["value"]["fields"][
                "inport_connections#614"
            ]["value"][0]["Object"]["fields"]["source_component#248"]
            self.assertEqual(source_ref, {"type": "ObjectRef", "value": objects.index(audio_proxy) + 1})
            self.assertEqual(sum(item["class_id"] == 1721 for item in objects), 1)
            self.assertEqual(sum(item["class_id"] == 289 for item in objects), len(builder.DECIMALS))
            self.assertEqual(sum(item["class_id"] == 180 for item in objects), len(builder.CHOICES))
            builder.validate_panel(document)
            config = json.loads((builder.HERE / "bitwig-project.json").read_text(encoding="utf-8"))["preflight"]
            findings, _, _ = preflight.inspect_document(document, config, [binary])
            self.assertEqual(findings, [])

            broken = copy.deepcopy(document)
            core = next(item for item in graph.iter_owned_objects(broken["body"]) if item["class_id"] == 1721)
            core["fields"]["nitro_inputs#15756"]["value"][0]["Object"]["fields"]["event_size#8565"]["value"] = 0
            findings, _, _ = preflight.inspect_document(broken, config, [binary])
            self.assertIn("ABI028", {finding.rule for finding in findings})


if __name__ == "__main__":
    unittest.main()
