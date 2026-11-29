"""Musical reference, compiled DSP and document contracts for Key Quantizer."""
from __future__ import annotations

import copy
import ctypes as c
import importlib.util
import json
from pathlib import Path
import re
import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from grid_dsp_support import AVAILABLE, ROOT, PROFILE, InputEventPort, aligned, grid_ir

WORKSPACE = ROOT / "modulators/key-quantizer"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


reference = load("key_quantizer_reference", WORKSPACE / "reference.py")


class ReferenceTests(unittest.TestCase):
    def test_continuous_pitch_and_lower_ties(self):
        # C major: the C/D boundary is C#, not the chromatic C/C# boundary.
        self.assertEqual(0, reference.quantize(0.99 / 60, 2))
        self.assertEqual(0, reference.quantize(1 / 60, 2))
        self.assertEqual(2 / 60, reference.quantize(1.01 / 60, 2))
        self.assertEqual(-1 / 60, reference.quantize(-0.5 / 60, 1))
        self.assertEqual(7 / 60, reference.quantize(0.125, 1))

    def test_tonic_center_and_destination_c_reference(self):
        self.assertEqual(2 / 60, reference.quantize(0, 2, 2))  # D major: zero is D3.
        self.assertEqual(62 / 60, reference.quantize(1, 2, 2))
        self.assertEqual(-58 / 60, reference.quantize(-1, 2, 2))
        self.assertEqual(1, reference.quantize(10, 1))
        self.assertEqual(-1, reference.quantize(-10, 1))

    def test_relative_keys_share_notes_but_have_different_centers(self):
        notes = (0, 2, 4, 5, 7, 9, 11)  # C major and A minor share pitch classes.
        self.assertEqual(0, reference.quantize(0, project_notes=notes, project_root=0))
        self.assertEqual(9 / 60, reference.quantize(0, project_notes=notes, project_root=9))

    def test_custom_transposition_empty_and_project_fallback(self):
        self.assertEqual({2}, reference.pitch_classes(reference.CUSTOM, 2, 1))
        self.assertEqual(set(range(12)), reference.pitch_classes(reference.CUSTOM, 2, 0))
        self.assertEqual(set(range(12)), reference.pitch_classes(project_notes=()))
        self.assertEqual(0, reference.quantize(float("nan"), 1))


class IntEvent(c.Structure):
    _fields_ = [("timestamp", c.c_int32), ("value", c.c_int32)]


class Runtime:
    """Run the generated native scalar-audio/value-event ABI, without Bitwig."""

    def __init__(self, engine, block_size=1):
        pointer = c.c_void_p

        def entry(suffix, result, *args):
            address = engine.get_function_address(f"__NCkey_quantizer_{suffix}")
            if not address:
                raise ValueError(f"Missing compiled entry point {suffix}")
            return c.CFUNCTYPE(result, *args)(address)

        size = entry("sizeof", c.c_uint64)()
        self.state = aligned(c.c_uint8 * size)
        entry("ctor", None, pointer, pointer, pointer)(self.state, None, None)
        self.process = entry("process", c.c_int32, pointer, pointer, c.c_uint64,
                             pointer, pointer, pointer, pointer)
        self.block_size = block_size
        self.input_values = aligned(c.c_float * block_size)
        self.input = c.c_float.from_buffer(self.input_values)
        self.output = aligned(c.c_float * (block_size + 8))
        self.output[:] = [123456.0] * (block_size + 8)
        self.inputs = aligned(pointer * 1)
        self.outputs = aligned(pointer * 1)
        self.inputs[0] = c.addressof(self.input_values)
        self.outputs[0] = c.addressof(self.output)
        self.output_flags = aligned(c.c_uint64)
        self.events = (IntEvent * 15)(*[IntEvent(-2147483648, 0) for _ in range(15)])
        self.event_ports = aligned(InputEventPort * len(self.events))
        for port, event in zip(self.event_ports, self.events, strict=True):
            port.data, port.stride = c.addressof(event), c.sizeof(event)

    def configure(self, scale=0, root=0, mask=reference.MAJOR_MASK, project_hash=0):
        values = [scale, root, project_hash, *[bool(mask & (1 << pitch)) for pitch in range(12)]]
        for event, port, value in zip(self.events, self.event_ports, values, strict=True):
            event.value, port.count = value, 1

    def run(self, compressed):
        self.output[:self.block_size] = [123456.0] * self.block_size
        self.process(self.state, self.inputs, compressed, self.outputs, c.byref(self.output_flags), self.event_ports, None)
        for port in self.event_ports:
            port.count = 0
        if tuple(self.output[self.block_size:]) != (123456.0,) * 8:
            raise AssertionError("DSP wrote outside its output block")
        if self.output_flags.value & 1:
            return [self.output[0]] * self.block_size
        return list(self.output[:self.block_size])

    def step(self, value):
        self.input.value = value
        return self.run(1)[0]

    def block(self, values):
        if len(values) != self.block_size:
            raise ValueError("Input must fill one processing block")
        self.input_values[:] = values
        return self.run(0)


@unittest.skipUnless(AVAILABLE, "needs the local Windows 6.1.7 compiler and LLVM verifier")
class CompiledDSPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import llvmlite.binding as llvm

        llvm.initialize_native_target()
        llvm.initialize_native_asmprinter()
        ir = grid_ir(WORKSPACE / "key_quantizer.nitro", sample_rate=44100,
                     polyphonic=getattr(cls, "polyphonic", False), block_size=getattr(cls, "block_size", 1))[0]
        # Make synthetic project hashes through the imported KeySignature API.
        # The host implementation is generated locally and never stored in tests.
        make_hash = re.search(r"define private i32 @(\S*KeySignature_makeHash_\S*)\(i8 ", ir)[1]
        ir += (f"\ndefine i32 @test_project_hash(i8 %root, i16 %mask) {{\n"
               f"%hash = call i32 @{make_hash}(i8 %root, i16 %mask)\nret i32 %hash\n}}\n")
        module = llvm.parse_assembly(ir)
        module.verify()
        target = llvm.Target.from_default_triple()
        cls.engine = llvm.create_mcjit_compiler(module, target.create_target_machine())
        cls.engine.finalize_object()
        cls.make_hash = staticmethod(c.CFUNCTYPE(c.c_int32, c.c_int8, c.c_uint16)(
            cls.engine.get_function_address("test_project_hash")))

    def assert_pitch(self, runtime, value, **kwargs):
        # Match the audio port's f32 precision; test values avoid ambiguous ties.
        value = c.c_float(value).value
        self.assertAlmostEqual(reference.quantize(value, **kwargs), runtime.step(value), places=6,
                               msg=f"{value}, {kwargs}")

    def test_every_preset_root_and_bipolar_range(self):
        runtime = Runtime(self.engine)
        for scale in range(1, reference.CUSTOM):
            for root in range(12):
                runtime.configure(scale, root)
                for tick in range(-121, 122):
                    self.assert_pitch(runtime, (tick + .137) / 120, scale=scale, root=root)

    def test_custom_sparse_masks_transpose_and_boundaries(self):
        runtime = Runtime(self.engine)
        for mask in (0, 1, 2, 2048, 129, 4095, 1365, reference.MAJOR_MASK):
            for root in range(12):
                runtime.configure(reference.CUSTOM, root, mask)
                for tick in range(-65, 66):
                    self.assert_pitch(runtime, (tick + .271) / 60,
                                      scale=reference.CUSTOM, root=root, custom_mask=mask)

    def test_continuous_boundary_ties_and_nonfinite_input(self):
        runtime = Runtime(self.engine)
        runtime.configure(2)
        for pitch in (-1.51, -1.49, .75, .99, 1.01, 1.25):
            self.assert_pitch(runtime, pitch / 60, scale=2)
        runtime.configure(1)
        for value in (-.125, .125, float("nan"), float("inf"), -float("inf"), 1e9, -1e9):
            self.assert_pitch(runtime, value, scale=1)

    def test_project_scales_follow_hash_updates_while_stopped(self):
        runtime = Runtime(self.engine)
        for root in range(12):
            for mask in (reference.MAJOR_MASK, 1453, 1, 1365, 4095):
                runtime.configure(0, root=(root + 7) % 12, project_hash=self.make_hash(root, mask))
                notes = tuple((root + step) % 12 for step in range(12) if mask & (1 << step))
                for tick in range(-61, 62):
                    self.assert_pitch(runtime, (tick + .271) / 60, project_notes=notes, project_root=root)
        runtime.configure(0, project_hash=0)
        self.assert_pitch(runtime, .123)

    def test_global_zero_follows_tonic_including_relative_minor(self):
        runtime = Runtime(self.engine)
        for root in range(12):
            for mask in (reference.MAJOR_MASK, 1453):
                runtime.configure(0, root=(root + 5) % 12, project_hash=self.make_hash(root, mask))
                self.assertAlmostEqual(root / 60, runtime.step(0), places=6)
        # Identical allowed pitch classes must not erase the project tonic.
        runtime.configure(0, project_hash=self.make_hash(0, reference.MAJOR_MASK))
        self.assertAlmostEqual(0, runtime.step(0), places=6)
        runtime.configure(0, project_hash=self.make_hash(9, 1453))
        self.assertAlmostEqual(9 / 60, runtime.step(0), places=6)

    def test_tonic_offset_preserves_full_five_octaves_each_way(self):
        runtime = Runtime(self.engine)
        for root in (2, 3, 11):
            for scale in (0, 2, 7):
                runtime.configure(scale, root, project_hash=self.make_hash(root, reference.MAJOR_MASK))
                self.assertAlmostEqual((root - 60) / 60, runtime.step(-1), places=6)
                self.assertAlmostEqual(root / 60, runtime.step(0), places=6)
                self.assertAlmostEqual((root + 60) / 60, runtime.step(1), places=6)
                self.assertGreater(runtime.step(1), 1)

    def test_parameter_events_initialize_fresh_instances_and_hold(self):
        first, recalled = Runtime(self.engine), Runtime(self.engine)
        first.configure(reference.CUSTOM, 7, 129)
        recalled.configure(reference.CUSTOM, 7, 129)
        self.assertAlmostEqual(first.step(.21), recalled.step(.21), places=7)
        # No event resends are needed; changing input uses the held selection.
        for value in (-.99, -.2, 0, .37, .99):
            self.assert_pitch(recalled, value, scale=reference.CUSTOM, root=7, custom_mask=129)


@unittest.skipUnless(AVAILABLE, "needs the local Windows 6.1.7 compiler and LLVM verifier")
class PolyphonicDSPTests(unittest.TestCase):
    polyphonic, block_size = True, 1024
    setUpClass = classmethod(CompiledDSPTests.setUpClass.__func__)

    def test_independent_voice_ramps_write_complete_blocks(self):
        voices = [Runtime(self.engine, self.block_size) for _ in range(4)]
        for voice in voices:
            voice.configure(2, 2)
        for block_index in range(3):
            for voice_index, voice in enumerate(voices):
                values = [c.c_float(((sample * 17 + voice_index * 41 + block_index * 13) % 203 - 101 + .271) / 100).value
                          for sample in range(self.block_size)]
                outputs = voice.block(values)
                for value, output in zip(values, outputs, strict=True):
                    self.assertAlmostEqual(reference.quantize(value, scale=2, root=2), output, places=6)

    def test_project_key_changes_and_voice_local_tables(self):
        voices = [Runtime(self.engine, self.block_size) for _ in range(2)]
        for root, mask in ((2, reference.MAJOR_MASK), (9, 1453)):
            for voice in voices:
                voice.configure(0, project_hash=self.make_hash(root, mask))
                self.assertAlmostEqual(root / 60, voice.step(0), places=6)
            notes = tuple((root + step) % 12 for step in range(12) if mask & (1 << step))
            for value, voice in zip((.213, -.287), voices, strict=True):
                output = voice.block([value] * self.block_size)
                expected = reference.quantize(c.c_float(value).value, project_notes=notes, project_root=root)
                self.assertTrue(all(abs(sample - expected) < 0.000001 for sample in output))
        # Updating one voice's synthetic control events must not overwrite the
        # other voice's private lookup tables. Host UI settings are broadcast.
        voices[0].configure(reference.CUSTOM, 7, 1)
        self.assertAlmostEqual(reference.quantize(.21, reference.CUSTOM, 7, 1), voices[0].step(.21), places=6)
        self.assertAlmostEqual(reference.quantize(-.31, project_notes=notes, project_root=root), voices[1].step(-.31), places=6)


class BuilderInvocationTests(unittest.TestCase):
    def test_workspace_reference_is_isolated_from_other_reference_modules(self):
        with patch.dict("sys.modules", {"reference": object()}):
            builder = load("key_quantizer_import_isolation_test", WORKSPACE / "build.py")
            self.assertEqual(reference.CUSTOM, builder.CUSTOM)
            self.assertEqual(reference.SCALES, builder.SCALES)

    def test_exact_profile_reaches_build_and_preflight(self):
        script = load("build_device_key_quantizer_test", ROOT / "scripts/build-device.py")
        import modulator_preflight

        project = json.loads((WORKSPACE / "bitwig-project.json").read_text())
        output = Path("candidate.bwmodulator")
        command = script.build_command(project, WORKSPACE, WORKSPACE / "bitwig-project.json", output, PROFILE)
        self.assertEqual(str(PROFILE), command[command.index("--compiler-inputs") + 1])
        with patch.object(modulator_preflight, "run") as run:
            modulator_preflight.build(project, WORKSPACE, output, PROFILE)
            self.assertEqual(command, run.call_args.args[0])
        with self.assertRaisesRegex(ValueError, "requires --compiler-inputs"):
            modulator_preflight.build(project, WORKSPACE, output)

    def test_legacy_modulator_receives_no_new_arguments(self):
        script = load("build_device_legacy_modulator_test", ROOT / "scripts/build-device.py")
        workspace = ROOT / "modulators/gesture-loop/legacy-6.1.3"
        project = json.loads((workspace / "bitwig-project.json").read_text())
        command = script.build_command(project, workspace, workspace / "bitwig-project.json", Path("candidate"), PROFILE)
        self.assertNotIn("--compiler-inputs", command)


@unittest.skipUnless(AVAILABLE, "needs the local Windows 6.1.7 compiler profile")
class DocumentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import compiler_profiles

        cls.project = json.loads((WORKSPACE / "bitwig-project.json").read_text())
        _, cls.profile = compiler_profiles.validate_inputs(PROFILE)
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "source.nitrobin"
            compiler_profiles.compile_source(WORKSPACE / "key_quantizer.nitro", target, PROFILE)
            cls.binary = target.read_bytes()
        cls.builder = load("key_quantizer_builder_test", WORKSPACE / "build.py")
        cls.document = cls.builder.build_document(cls.project, cls.binary, cls.profile)

    def test_expanded_panel_custom_labels_and_empty_state(self):
        import compiler_profiles
        import document_lints as lint
        from devices.common import modulator as m

        inputs, _ = compiler_profiles.validate_inputs(PROFILE)
        body = self.document["body"]
        objects = list(m.walk(body))
        panels = [entry["Object"] for entry in lint._value(body, "#6213")]
        detail = objects[lint._value(body, "#6695") - 1]
        self.assertIs(detail, panels[1])
        self.assertEqual("Detail", lint._value(detail, "#6211"))
        self.assertEqual((35, 53), (lint._value(detail, "#6232"), lint._value(detail, "#6233")))
        ids = {id(item): index for index, item in enumerate(objects, 1)}
        expressions = [entry["Object"] for panel in panels for entry in lint._value(panel, "#6277")]
        cases, states = [], []
        for root in range(12):
            for scale in (0, 2, reference.CUSTOM):
                for mask in (0, reference.MAJOR_MASK):
                    values = {"ROOT": root, "SCALE": scale, "CAN_BE_POLYPHONIC": True,
                              **{f"NOTE_{index}": bool(mask & (1 << index)) for index in range(12)}}
                    bindings = "\t".join(f"{key}={str(value).lower()}" for key, value in values.items())
                    for expression in expressions:
                        cases.append(bindings + "\t" + lint._value(expression, "#6274"))
                    states.append((root, scale, mask))
        with tempfile.TemporaryDirectory() as temporary:
            subprocess.run([inputs.get("javac", "javac"), "--release", "17", "-d", temporary,
                            str(ROOT / "tools/host_compiler/PanelExpressionProbe.java")],
                           check=True, capture_output=True, timeout=30)
            result = subprocess.run([inputs["java"], "-Dnitro.frontend=windows-6.1.7", "-cp",
                                     os.pathsep.join((temporary, inputs["jar"], inputs["libs"])), "PanelExpressionProbe"],
                                    input="\n".join(cases), capture_output=True, text=True, check=True, timeout=30)
        results = iter(result.stdout.splitlines())
        for root, scale, mask in states:
            attributes = {}
            for expression in expressions:
                value = next(results)
                self.assertFalse(value.startswith("ERROR:"), value)
                target, attribute = lint._value(expression, "#6275"), lint._value(expression, "#6316")
                attributes[target, attribute] = value == "true" if attribute in (6309, 6310) else value
            for panel in panels:
                width, height = lint._value(panel, "#6232"), lint._value(panel, "#6233")
                grid = lint._value(panel, "#6212")
                items = [entry["Object"] for entry in lint._value(grid, "#6221")]
                rectangles = []
                if lint._value(panel, "#6211") == "Main":
                    self.assertFalse(any(item["class_id"] in (1714, 1712, 1702) for item in items))
                for item in items:
                    number = ids[id(item)]
                    model_ref = lint._value(item, "#6220")
                    model = objects[model_ref - 1] if isinstance(model_ref, int) else None
                    if item["class_id"] == 1702 and model:
                        degree = int(lint._value(model, "#701").split("_")[-1])
                        self.assertEqual(reference.NOTE_NAMES[(root + degree) % 12], attributes[number, 6241])
                        self.assertEqual(scale == reference.CUSTOM, attributes[number, 6310])
                    elif item["class_id"] == 1702:
                        self.assertEqual(5, lint._value(item, "#6240"))
                        self.assertTrue(attributes[number, 6310])
                    elif item["class_id"] == 1683 and lint._value(item, "#6219") == "Empty = Chromatic":
                        self.assertEqual(scale == reference.CUSTOM and mask == 0, attributes[number, 6309])
                    elif item["class_id"] == 1714:
                        self.assertEqual("", lint._value(item, "#6241"))
                        if lint._value(model, "#701") == "ROOT":
                            self.assertEqual(scale != 0, attributes[number, 6310])
                    if not attributes.get((number, 6309), lint._value(item, "#6309", True)):
                        continue
                    rect = lint._value(item, "#6226")
                    x, y, w, h = (lint._value(rect, key) for key in ("#6215", "#6216", "#6217", "#6218"))
                    self.assertTrue(0 <= x < x + w <= width and 0 <= y < y + h <= height)
                    if item["class_id"] in (1714, 1702): self.assertGreaterEqual(h, 5)
                    for ox, oy, ow, oh in rectangles:
                        self.assertTrue(x + w <= ox or ox + ow <= x or y + h <= oy or oy + oh <= y)
                    rectangles.append((x, y, w, h))
        self.assertIsNone(next(results, None))

    def test_polyphonic_graph_and_global_scale_are_defaults(self):
        import document_lints as lint
        from devices.common import modulator as m

        body = self.document["body"]
        objects = list(m.walk(body))
        self.assertTrue(lint._value(body, "#6707"))
        self.assertTrue(lint._value(body, "#6724"))
        self.assertTrue(self.document["metadata"]["fields"]["is_polyphonic"]["value"])
        controls = {lint._value(item, "#701"): item for item in objects if lint._value(item, "#701")}
        self.assertNotIn("VIEW", controls)
        scale = controls["SCALE"]
        self.assertEqual(0, lint._value(scale, "#457"))
        scale_type = lint._value(scale, "#702")
        self.assertEqual(0, lint._value(scale_type, "#6958"))
        self.assertEqual("Global (Project)", lint._value(lint._value(scale_type, "#393")[0]["Object"], "#651"))
        for component in objects:
            if (component["class_id"] == 1721 or component is controls["INPUT"]
                    or lint._value(component, "#3640") == "KEY_QUANTIZER_SOURCE"):
                self.assertTrue(lint._value(lint._value(component, "#6194"), "#615"))
    def test_signed_input_and_mapping_read_only_quantized_core(self):
        from devices.common import modulator as m
        import document_lints as lint

        body = self.document["body"]
        objects = list(m.walk(body))
        controls = {lint._value(item, "#701"): item for item in objects if lint._value(item, "#701")}
        input_atom = controls["INPUT"]
        value_type = lint._value(input_atom, "#702")
        self.assertEqual((-1, 1, 0, 1), tuple(lint._value(value_type, key) for key in ("#292", "#293", "#891", "#296")))
        self.assertFalse(lint._value(value_type, "#4433"))
        self.assertTrue(lint._value(input_atom, "#7490"))
        source = next(item for item in objects if lint._value(item, "#3640") == "KEY_QUANTIZER_SOURCE")
        wire = lint._value(lint._value(source, "#6194"), "#614")[0]["Object"]
        core = objects[lint._value(wire, "#248") - 1]
        self.assertEqual(1721, core["class_id"])
        self.assertEqual(0, lint._value(wire, "#249"))
        self.assertEqual([], [f for f in lint.lint_document(self.document) if f.severity == "error"])
        self.assertEqual(16, len(lint._value(core, "#15756")))
        self.assertEqual(1, len(lint._value(core, "#15757")))
        settings = lint._value(core, "#6194")
        transport_wire = lint._value(settings, "#614")[3]["Object"]
        self.assertEqual(15, lint._value(transport_wire, "#249"))
        self.assertEqual(1839, objects[lint._value(transport_wire, "#248") - 1]["class_id"])

    def test_value_ports_match_native_project_key_and_boolean_event_types(self):
        import document_lints as lint
        from devices.common import modulator as m

        core = next(item for item in m.walk(self.document["body"]) if item["class_id"] == 1721)
        ports = [entry["Object"] for entry in lint._value(core, "#15756")]
        for index, port in enumerate(ports[1:], 1):
            expected = (0, 3, 4, "i32") if index < 4 else (0, 3, 1, "i1")
            self.assertEqual(expected, tuple(lint._value(port, key) for key in ("#8559", "#8561", "#8565", "#8566")))

    def test_exact_embedded_ast_and_signature_gate_reject_tampering(self):
        import modulator_preflight as gate
        from devices.common import modulator as m

        with tempfile.TemporaryDirectory() as temporary:
            scratch = Path(temporary)
            self.assertEqual([], gate.compiled_modulator_findings(self.document, self.project, WORKSPACE, PROFILE, scratch))
            wrong_hash_port = copy.deepcopy(self.document)
            wrong_core = next(item for item in m.walk(wrong_hash_port["body"]) if item["class_id"] == 1721)
            hash_port = wrong_core["fields"]["nitro_inputs#15756"]["value"][3]["Object"]
            hash_port["fields"]["channel_count#8559"]["value"] = 1
            hash_port["fields"]["event_size#8565"]["value"] = 0
            hash_port["fields"]["event_type#8566"]["value"] = ""
            self.assertIn("MOD002", [f.rule for f in gate.compiled_modulator_findings(wrong_hash_port, self.project, WORKSPACE, PROFILE, scratch)])
            changed = copy.deepcopy(self.document)
            core = next(item for item in m.walk(changed["body"]) if item["class_id"] == 1721)
            core["fields"]["nitro_inputs#15756"]["value"][0]["Object"]["fields"]["kind#8561"]["value"] = 3
            self.assertIn("MOD002", [f.rule for f in gate.compiled_modulator_findings(changed, self.project, WORKSPACE, PROFILE, scratch)])
            core["fields"]["code_storage#10421"]["value"][-1] ^= 1
            self.assertIn("MOD001", [f.rule for f in gate.compiled_modulator_findings(changed, self.project, WORKSPACE, PROFILE, scratch)])


if __name__ == "__main__":
    unittest.main()
