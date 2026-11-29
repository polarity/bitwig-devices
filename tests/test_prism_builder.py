"""Focused builder, panel and contract tests for Prism."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
COMPILER = ROOT / "local/host-tools/windows-x86_64-bitwig-6.1.3/compiler-inputs.json"
if not COMPILER.is_file():
    COMPILER = ROOT / "local/host-tools/macos-arm64-bitwig-6.1.3/compiler-inputs.json"


def load_builder():
    specification = importlib.util.spec_from_file_location(
        "prism_builder", ROOT / "devices/prism/build.py"
    )
    module = importlib.util.module_from_spec(specification)
    sys.modules[specification.name] = module
    specification.loader.exec_module(module)
    return module


builder = load_builder()


def rectangles():
    """Return every native layout rectangle with its owning control name."""
    items = []
    for name, x, y, width, height in builder.WEIGHT_LAYOUT:
        items.append((name, x, y, width, height))
    for name, x, y, width in builder.NUMERIC_LAYOUT:
        items.append((name, x, y, width, builder.KNOB_HEIGHT))
    for name, x, y, width in builder.CHOICE_LAYOUT:
        items.append((name, x, y, width, 3))
    return items


def captions():
    return [(item_id, x, y, width, height) for item_id, _text, x, y, width, height, _small in builder.CAPTIONS]


class PrismPanelTests(unittest.TestCase):
    def test_every_control_is_native_and_unique(self):
        names = [name for name, *_rest in rectangles()]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(set(names), {spec.name for spec in builder.ALL_SPECS})

    def test_panel_fits_the_fixed_chain_height(self):
        for name, x, y, width, height in rectangles():
            with self.subTest(control=name):
                self.assertGreaterEqual(x, 0)
                self.assertGreaterEqual(y, 0)
                self.assertLessEqual(x + width, builder.WIDTH)
                self.assertLessEqual(y + height, builder.HEIGHT)

    def test_native_rectangles_do_not_overlap(self):
        items = rectangles()
        for index, (left_name, lx, ly, lw, lh) in enumerate(items):
            for right_name, rx, ry, rw, rh in items[index + 1:]:
                overlap_x = min(lx + lw, rx + rw) - max(lx, rx)
                overlap_y = min(ly + lh, ry + rh) - max(ly, ry)
                with self.subTest(pair=(left_name, right_name)):
                    self.assertFalse(overlap_x > 0 and overlap_y > 0)

    def test_captions_do_not_cover_controls_or_each_other(self):
        items = rectangles() + captions() + [("Regenerate", *builder.REGENERATE_RECT)]
        for index, (left_name, lx, ly, lw, lh) in enumerate(items):
            self.assertLessEqual(lx + lw, builder.WIDTH, left_name)
            self.assertLessEqual(ly + lh, builder.HEIGHT, left_name)
            for right_name, rx, ry, rw, rh in items[index + 1:]:
                overlap_x = min(lx + lw, rx + rw) - max(lx, rx)
                overlap_y = min(ly + lh, ry + rh) - max(ly, ry)
                with self.subTest(pair=(left_name, right_name)):
                    self.assertFalse(overlap_x > 0 and overlap_y > 0)

    def test_percent_controls_are_normalized(self):
        for spec in builder.DECIMALS:
            with self.subTest(control=spec.name):
                if spec.unit == builder.PERCENT:
                    self.assertEqual((spec.minimum, spec.maximum), (0.0, 1.0))
                    self.assertLessEqual(spec.default, 1.0)
        percent = {spec.name for spec in builder.DECIMALS if spec.unit == builder.PERCENT}
        self.assertEqual(percent, set(builder.WEIGHT_NAMES) | {
            "Rest Chance", "Swing", "Velocity Random", "Accent Chance", "Repeat Chance", "Develop",
        })

    def test_every_spec_declares_one_port_and_one_control(self):
        self.assertEqual(len(builder.PORT_NAMES), len(builder.PORT_CONTROL_NAMES))
        self.assertEqual(len(builder.PORT_NAMES), 30)
        controls = [name for name in builder.PORT_CONTROL_NAMES if name is not None]
        self.assertEqual(sorted(controls), sorted(spec.name for spec in builder.ALL_SPECS))
        self.assertEqual(builder.PORT_NAMES[23:], (
            "beat_time", "beats_per_frame", "bar_length", "is_playing", "ksig_hash", "regenerate",
            "note_thru",
        ))
        self.assertEqual(builder.TRIGGER_PORT, "regenerate")

    def test_decimal_specs_are_the_reviewed_set(self):
        self.assertEqual({spec.identifier.lower() for spec in builder.DECIMALS}, {
            "weight_root", "weight_second", "weight_third", "weight_fourth",
            "weight_fifth", "weight_sixth", "weight_seventh", "weight_octave",
            "rest_chance", "swing", "velocity_random", "accent_chance",
            "repeat_chance", "develop", "octave_base", "octave_range",
        })


class PrismShaderTests(unittest.TestCase):
    def test_preamble_is_injected(self):
        shader = builder.shader_source()
        self.assertNotIn("/* PREAMBLE */", shader)
        for constant in ("DESIGN_SIZE", "WHEEL_CENTER", "WHEEL_RADIUS"):
            self.assertIn(f"const float", shader)
            self.assertIn(constant, shader)

    def test_shader_has_no_pinned_compiler_hazards(self):
        import re

        shader = builder.shader_source()
        # Strip line comments so the explanatory note about the rejected builtin
        # cannot satisfy or defeat this check by itself.
        code = re.sub(r"//[^\n]*", "", shader)
        self.assertNotIn("tanh(", code)
        # The pinned Skia RuntimeEffect rejects the step() builtin in this shader
        # context, so every comparison goes through the explicit helper. The
        # local variable named "step" inside paintWheel is not a call, and
        # smoothstep() is a different builtin.
        self.assertIsNone(re.search(r"(?<![A-Za-z0-9_])step\s*\(", code))
        self.assertIn("float stepUp(float edge, float x)", code)
        self.assertIn("stepUp(", code)

    def test_shader_compiles_with_the_pinned_skia_runtime(self):
        try:
            import skia  # noqa: F401
        except ImportError:  # pragma: no cover - optional dependency
            self.skipTest("skia-python is unavailable; run scripts/setup-preflight.ps1")
        import skia

        source = builder.shader_source()
        self.assertIsNotNone(
            skia.RuntimeEffect.MakeForShader("uniform float3 iResolution;\n" + source)
        )


class PrismContractTests(unittest.TestCase):
    def test_public_identity_and_target(self):
        self.assertEqual(builder.NAME, "Prism")
        self.assertEqual(builder.UUID, "a3e13c7f-2d34-560d-855b-a4472c9a894b")
        project = json.loads((builder.HERE / "bitwig-project.json").read_text(encoding="utf-8"))
        self.assertEqual(project["identity"]["uuid"], builder.UUID)
        self.assertEqual(project["identity"]["category"], "Note FX")
        self.assertEqual(project["preflight"]["profile"], "bitwig-6.1.3-note-hybrid")
        components = project["preflight"]["nitroComponents"]
        # One core only: Bitwig analyses a device's cores in parallel, and a
        # cold parallel analysis crashed the engine with a multi-core Prism.
        self.assertEqual([c["componentName"] for c in components], ["prism_core"])
        self.assertEqual(components[0]["expectedInputs"], 30)
        self.assertTrue(project["preflight"]["requireNativeNoteThru"])
        self.assertEqual(components[0]["expectedOutputs"], 3)
        self.assertEqual(project["sources"]["nitro"], [c["source"] for c in components])
        self.assertEqual(project["sources"]["sksl"], ["panel.sksl"])

    def test_recall_safety_covers_every_phrase_array(self):
        project = json.loads((builder.HERE / "bitwig-project.json").read_text(encoding="utf-8"))
        recall = project["preflight"]["nitroComponents"][0]["recallSafety"]
        self.assertEqual(recall["canary"], "runtime_magic")
        names = {entry["name"] for entry in recall["arrays"]}
        self.assertEqual(names, {"pat_key", "pat_velocity", "pat_variation"})
        guard = recall["arrays"][0]["readGuard"]
        self.assertTrue(all(entry["readGuard"] == guard for entry in recall["arrays"]))
        source = builder.SOURCE.read_text(encoding="utf-8")
        self.assertIn("i32 runtime_magic", source)
        self.assertIn("runtime_magic != 1184297805", source)
        self.assertIn(guard, source)


class PrismBuilderTests(unittest.TestCase):
    def test_two_builds_are_byte_identical_and_validated(self):
        import tempfile

        with tempfile.TemporaryDirectory(prefix="prism-builder-") as temporary:
            profile = COMPILER
            first = builder.build_candidate(output=Path(temporary) / "run-a", compiler_inputs=profile)
            second = builder.build_candidate(output=Path(temporary) / "run-b", compiler_inputs=profile)
        self.assertEqual(first["artifact_sha256"], second["artifact_sha256"])
        self.assertEqual(first["status"], "offline-verified")
        self.assertEqual(first["parameters"], len(builder.ALL_SPECS))
        self.assertEqual(first["panel"], [builder.WIDTH, builder.HEIGHT])

    def test_event_descriptor_uses_compiled_note_type(self):
        import tempfile
        from scripts import compiler_profiles
        profile = COMPILER
        with tempfile.TemporaryDirectory(prefix="prism-port-") as temporary:
            binary = Path(temporary) / "prism_core.nitrobin"
            compiler_profiles.compile_source(builder.SOURCE, binary, profile)
            _, ports = builder.compiled_ports(binary.read_bytes())
        self.assertEqual(ports[True][-1]["name#8557"], "note_thru")
        self.assertEqual(ports[False][-1]["name#8557"], "note_out")
        for note_port in (ports[True][-1], ports[False][-1]):
            self.assertEqual(note_port["event_type#8566"], builder.NATIVE_NOTE_EVENT_TYPE)
            self.assertEqual(note_port["event_size#8565"], 44)
            self.assertEqual(note_port["channel_count#8559"], 0)


if __name__ == "__main__":
    unittest.main()
