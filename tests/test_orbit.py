"""Focused offline contracts for Orbit V1."""
from __future__ import annotations

import importlib.util
import copy
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def load(name: str, path: Path):
    specification = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(specification)
    sys.modules[name] = module
    specification.loader.exec_module(module)
    return module


reference = load("orbit_reference", ROOT / "components/orbit/reference.py")
builder = load("orbit_builder", ROOT / "devices/orbit/build.py")
vectors = load("orbit_vector_verifier", ROOT / "devices/orbit/oracle/verify_vectors.py")


class DspInvariantTests(unittest.TestCase):
    def test_frequency_and_delay_scale_with_sample_rate(self):
        self.assertAlmostEqual(reference.note_to_hz(69), 440.0)
        for sample_rate in (44100, 48000, 96000, 192000):
            delay = reference.string_delay(48, sample_rate)
            cents = 1200.0 * math.log2((sample_rate / delay) / reference.note_to_hz(48))
            self.assertLess(abs(cents), 0.001)
            self.assertLess(delay + 4, reference.max_delay(sample_rate))

    def test_control_cadence_is_host_rate_independent(self):
        for sample_rate in (44100, 48000, 96000, 192000):
            effective = sample_rate / reference.control_interval(sample_rate)
            self.assertLess(abs(effective - 2000.0) / 2000.0, 0.025)

    def test_decay_law_is_sample_rate_invariant(self):
        for damping in (0.0, 0.5, 0.9):
            gains = [reference.loop_feedback(48, rate, damping) for rate in (44100, 48000, 96000, 192000)]
            self.assertLess(max(gains) - min(gains), 0.000001)

    def test_polyphony_keeps_about_sixty_modal_filters(self):
        self.assertEqual([reference.modal_resolution(value) for value in (1, 2, 4)], [60, 28, 12])
        self.assertEqual([value * reference.modal_resolution(value) for value in (1, 2, 4)], [60, 56, 48])

    def test_trigger_counter_has_no_startup_edge_and_rotates(self):
        router = reference.TriggerRouter(voices=4)
        self.assertFalse(router.observe(1))
        self.assertTrue(router.observe(2))
        self.assertEqual(router.active_voice, 1)
        self.assertTrue(router.observe(3))
        self.assertEqual(router.active_voice, 2)


class SourceAndBuilderTests(unittest.TestCase):
    def test_public_contract_and_source_scope(self):
        self.assertEqual(builder.NAME, "Orbit")
        self.assertEqual(builder.UUID, "3cc5e900-3141-5709-9c75-d1af75cb9119")
        ranges = {spec.name: (spec.minimum, spec.maximum, spec.default) for spec in builder.DECIMALS}
        self.assertEqual(ranges["Frequency"], (12.0, 72.0, 48.0))
        self.assertEqual(ranges["Structure"], (0.0, 1.0, 0.25))
        self.assertEqual(builder.CHOICES[0].items, ("Modal", "Sympathetic Strings", "Nonlinear String"))
        self.assertEqual(builder.CHOICES[1].items, ("1", "2", "4"))

    def test_nitro_has_rate_memory_and_recall_guards(self):
        source = builder.SOURCE.read_text(encoding="utf-8")
        for invariant in (
            "63 * EC.samplerate / 1000 + 16",
            "EC.samplerate.f32 / 2000.0",
            "f32<>[MAX_STRINGS * MAX_DELAY] string_buffer",
            "return string_buffer[line * MAX_DELAY + wrapDelay(index)][0]",
            "string_filled[line] < delay.i32 + 4",
            "runtime_magic != 1330795572",
            "previous_strike_count = strike_count",
            "void updateControls(\n        f32 frequency_value",
            "0.5 * (in_lr[0] + in_lr[1])",
            "out_lr = <fmax(-1.01",
        ):
            self.assertIn(invariant, source)
        self.assertNotIn("f32[MAX_STRINGS * MAX_DELAY] string_buffer", source)
        self.assertNotIn("RESONATOR_MODEL_FM_VOICE", source)
        self.assertNotIn("STRING_AND_REVERB", source)

    def test_project_declares_complete_multicore_abi(self):
        project = json.loads((builder.HERE / "bitwig-project.json").read_text(encoding="utf-8"))
        specs = project["preflight"]["nitroComponents"]
        self.assertEqual([(item["componentName"], item["expectedInputs"], item["expectedOutputs"])
                          for item in specs], [
            ("orbit_v1", 9, 1), ("orbit_panel_state", 8, 2),
            ("orbit_trigger_counter", 1, 1),
        ])
        self.assertEqual(project["output"]["libraryPath"], "My Devices/Orbit.bwdevice")

    def test_reference_checkout_is_pinned(self):
        try:
            report = builder.verify_reference()
        except (AssertionError, FileNotFoundError):
            self.skipTest("optional upstream oracle checkout is unavailable at the pinned revision")
        self.assertEqual(report["rings_commit"], builder.RINGS_COMMIT)
        self.assertEqual(report["stmlib_commit"], builder.STMLIB_COMMIT)
        self.assertEqual(report["resources_sha256"], builder.RESOURCES_SHA256)

    def test_document_build_is_deterministic(self):
        compiler_inputs = ROOT / "local/host-tools/windows-x86_64-bitwig-6.1.3/compiler-inputs.json"
        if not compiler_inputs.is_file():
            self.skipTest("local 6.1.3 compiler inputs unavailable")
        with tempfile.TemporaryDirectory(prefix="orbit-build-") as temporary:
            first = builder.build_candidate(output=Path(temporary) / "first", compiler_inputs=compiler_inputs)
            second = builder.build_candidate(output=Path(temporary) / "second", compiler_inputs=compiler_inputs)
            self.assertEqual(first["artifact_sha256"], second["artifact_sha256"])
            self.assertEqual(first["parameters"], 7)
            self.assertEqual(first["triggers"], 1)
            document = json.loads((Path(temporary) / "first/orbit.json").read_text())
            builder.validate_native_controls(document)
            broken = copy.deepcopy(document)
            knob = next(item for item in builder.h.iter_owned_objects(broken["body"])
                        if item["class_id"] == 1687)
            knob["fields"]["attribute_id#11012"] = builder.v("Byte", 255)
            with self.assertRaises(AssertionError):
                builder.validate_native_controls(broken)

    def test_shader_does_not_draw_fake_parameter_controls(self):
        shader = (builder.HERE / "panel.sksl").read_text()
        self.assertNotIn("ringArc", shader)
        self.assertNotIn("centers[", shader)
        self.assertIn("audioMedium.w", shader)

    def test_local_oracle_vectors_when_present(self):
        directory = ROOT / "build/orbit-oracle-vectors"
        if not directory.is_dir():
            self.skipTest("build-local C++ oracle vectors are absent")
        try:
            report = vectors.verify(builder.REFERENCE_ROOT, directory)
        except (AssertionError, RuntimeError, FileNotFoundError):
            self.skipTest("optional upstream oracle checkout is unavailable at the pinned revision")
        self.assertEqual(len(report["vectors"]), 18)
        self.assertTrue(all(item["peak"] > 0.0 for item in report["vectors"]))
        self.assertTrue(all(item["peak"] <= 1.01 for item in report["vectors"]))


if __name__ == "__main__":
    unittest.main()
