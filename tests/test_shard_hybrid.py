"""Offline DSP, graph, panel, and preflight contracts for SHARD."""
from __future__ import annotations

import importlib.util
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


def load(path: Path, name: str):
    specification = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(specification)
    sys.modules[name] = module
    specification.loader.exec_module(module)
    return module


hybrid = load(ROOT / "devices/shard/build_hybrid.py", "shard_hybrid_tests")
reference = load(ROOT / "devices/shard/reference.py", "shard_reference_tests")
preflight = load(ROOT / "scripts/device_preflight.py", "shard_preflight_tests")


class ShardReferenceTests(unittest.TestCase):
    def test_logarithmic_edges_are_contiguous_and_bounded(self) -> None:
        for sample_rate in (44_100.0, 48_000.0, 96_000.0, 192_000.0):
            for split in reference.SPLITS:
                edges = reference.band_edges(split, sample_rate)
                self.assertEqual(len(edges), split + 1)
                self.assertAlmostEqual(edges[0], 20.0)
                self.assertAlmostEqual(edges[-1], 20_000.0)
                self.assertTrue(all(left < right for left, right in zip(edges, edges[1:])))
                for index, (left, right) in enumerate(zip(edges, edges[1:])):
                    probe = math.sqrt(left * right)
                    self.assertEqual(reference.band_index(probe, split, sample_rate), index)

    def test_dc_nyquist_and_out_of_range_frequencies_are_owned(self) -> None:
        for sample_rate in (44_100.0, 48_000.0, 96_000.0, 192_000.0):
            for split in reference.SPLITS:
                self.assertEqual(reference.band_index(0.0, split, sample_rate), 0)
                self.assertEqual(reference.band_index(20.0, split, sample_rate), 0)
                self.assertEqual(reference.band_index(20_000.0, split, sample_rate), split - 1)
                self.assertEqual(reference.band_index(sample_rate * 0.5, split, sample_rate), split - 1)

    def test_gain_and_spectral_mix_endpoints(self) -> None:
        self.assertEqual(reference.gain_from_db(-60.0), 0.0)
        self.assertAlmostEqual(reference.gain_from_db(0.0), 1.0)
        self.assertAlmostEqual(reference.gain_from_db(12.0), 10.0 ** 0.6)
        for gain_db in (-60.0, -18.0, 0.0, 12.0):
            self.assertEqual(reference.spectral_mix(gain_db, 0.0), 1.0)
            self.assertAlmostEqual(reference.spectral_mix(gain_db, 1.0), reference.gain_from_db(gain_db))


class ShardBuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        compiler_inputs = ROOT / "local/host-tools/windows-x86_64-bitwig-6.1.3/compiler-inputs.json"
        if not compiler_inputs.is_file():
            raise unittest.SkipTest("local 6.1.3 compiler inputs are unavailable")
        cls.temporary = tempfile.TemporaryDirectory(prefix="shard-hybrid-")
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.output = Path(cls.temporary.name)
        cls.report = hybrid.build_candidate(cls.output, compiler_inputs=compiler_inputs)
        cls.document = json.loads((cls.output / "shard-hybrid.json").read_text(encoding="utf-8"))
        cls.binaries = {
            name: (cls.output / f"{name}.nitrobin").read_bytes()
            for name in ("gain_pack", *(f"pack_offset_{index}" for index in range(8)), "panel_state", "reset_counter", "reset", "shard")
        }

    def test_candidate_roundtrips_with_all_persistent_controls(self) -> None:
        hybrid.validate(self.document, self.binaries, [
            item["fields"]["#16316"]["value"]
            for item in hybrid.h.iter_owned_objects(self.document["body"])
            if item["class_id"] == 5512
        ])
        self.assertEqual(self.report["gain_parameters"], 63)
        self.assertEqual(self.report["native_sliders"], 119)
        self.assertEqual(self.report["drawing_surfaces"], 14)
        self.assertEqual(self.report["latency_samples"], 2048)
        self.assertEqual(self.report["analyzer_bands"], 63)
        self.assertEqual(self.report["reset_triggers"], 1)

    def test_split_is_discrete_and_defaults_to_fifteen(self) -> None:
        objects = list(hybrid.h.iter_owned_objects(self.document["body"]))
        split = next(item for item in objects if item["class_id"] == 180 and item["fields"]["preset_identifier#701"]["value"] == "SPLIT")
        items = split["fields"]["value_type#702"]["value"]["fields"]["items#393"]["value"]
        self.assertEqual([item["Object"]["fields"]["id#650"]["value"] for item in items], [3, 7, 15, 31, 63])
        self.assertEqual(split["fields"]["value#457"]["value"], 15)

    def test_multi_instance_preflight_matches_every_embedded_binary(self) -> None:
        project = json.loads((hybrid.HERE / "bitwig-project.json").read_text(encoding="utf-8"))
        compiled = [
            self.binaries[name]
            for name in ("gain_pack", *(f"pack_offset_{index}" for index in range(8)), "panel_state", "reset_counter", "reset", "shard")
        ]
        findings, shader_findings, shaders = preflight.inspect_document(self.document, project["preflight"], compiled)
        self.assertEqual(findings, [])
        self.assertEqual(shader_findings, [])
        self.assertEqual(len(shaders), 14)

    def test_reset_targets_every_gain_parameter(self) -> None:
        objects = list(hybrid.h.iter_owned_objects(self.document["body"]))
        reset = next(item for item in objects if item["class_id"] == 1721 and bytes(item["fields"]["code_storage#10421"]["value"])[1:] == self.binaries["reset"])
        reset_index = objects.index(reset) + 1
        gains = [item for item in objects if item["class_id"] == 2037]
        self.assertEqual(len(gains), 63)
        for gain in gains:
            connection = gain["fields"]["settings#6194"]["value"]["fields"]["inport_connections#614"]["value"][0]["Object"]
            self.assertEqual(connection["fields"]["source_component#248"]["value"], reset_index)

        trigger_item = next(item for item in objects if item["class_id"] == 1880)
        self.assertEqual(trigger_item["fields"]["title#6241"], {"type": "String", "value": "RESET"})
        self.assertEqual(trigger_item["fields"]["style#6694"], {"type": "Int32", "value": 0})

    def test_bar_shaders_decode_gain_and_draw_amplitude(self) -> None:
        objects = list(hybrid.h.iter_owned_objects(self.document["body"]))
        shaders = [item["fields"]["#16316"]["value"] for item in objects if item["class_id"] == 5512]
        bar_shaders = [source for source in shaders if "readPacked" in source]
        self.assertEqual(len(bar_shaders), 13)
        self.assertTrue(all("levelCode" in source and "meterVertical" in source for source in bar_shaders))

    def test_all_embedded_shaders_compile(self) -> None:
        try:
            import skia
        except ImportError:
            self.skipTest("skia-python is unavailable")
        objects = list(hybrid.h.iter_owned_objects(self.document["body"]))
        shaders = [item["fields"]["#16316"]["value"] for item in objects if item["class_id"] == 5512]
        for shader in shaders:
            skia.RuntimeEffect.MakeForShader("uniform float3 iResolution;\n" + shader)


if __name__ == "__main__":
    unittest.main()
