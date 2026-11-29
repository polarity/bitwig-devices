"""Regression tests for the offline device preflight gate."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


def load_preflight():
    specification = importlib.util.spec_from_file_location(
        "device_preflight", ROOT / "scripts/device_preflight.py"
    )
    module = importlib.util.module_from_spec(specification)
    sys.modules[specification.name] = module
    specification.loader.exec_module(module)
    return module


preflight = load_preflight()


class NitroLintTests(unittest.TestCase):
    def lint(self, source: str, config: dict | None = None):
        with tempfile.TemporaryDirectory(prefix="preflight-test-") as temporary:
            path = Path(temporary) / "test.nitro"
            path.write_text(source, encoding="utf-8")
            return preflight.lint_nitro_source(path, config)

    def test_rivet_instrument_source_is_clean(self):
        project = json.loads((ROOT / "devices/rivet/bitwig-project.json").read_text(encoding="utf-8"))
        findings = preflight.lint_nitro_source(
            ROOT / "components/rivet/rivet_v1.nitro", project["preflight"]
        )
        self.assertEqual(findings, [])

    def test_semantic_calls_literals_casts_and_swizzles_are_rejected(self):
        source = """
component bad {
    audio_inport f32<> in;
    audio_outport f32<> out;
    process { out = clamp(mix(tan(1e-06), tanh(f32(in.x)), 0.5), 0.0, 1.0); }
}
"""
        rules = {item.rule for item in self.lint(source)}
        self.assertTrue({"NITRO001", "NITRO002", "NITRO003", "NITRO004", "NITRO016", "NITRO020"} <= rules)

    def test_four_output_alignment_regression(self):
        source = "component alignment { " + " ".join(
            f"audio_outport f32<4> display{i};" for i in range(4)
        ) + " process {} }"
        self.assertIn("NITRO014", {item.rule for item in self.lint(source)})
        self.assertNotIn("NITRO014", {item.rule for item in self.lint(
            source.replace("audio_outport f32<4> display3;", "")
        )})

    def test_output_self_read_is_rejected(self):
        source = """
component recursion {
    audio_inport f32<> in;
    audio_outport f32<> out;
    process {
        out = in;
        out = out * 0.5;
    }
}
"""
        self.assertIn("NITRO005", {item.rule for item in self.lint(source)})

    def test_send_target_is_a_write_but_send_payload_self_read_is_rejected(self):
        source="component send_test { audio_inport in; value_outport f32 meter; process { send meter 0.0; } }"
        self.assertNotIn("NITRO005", {item.rule for item in self.lint(source)})
        self.assertIn("NITRO005", {item.rule for item in self.lint(source.replace("send meter 0.0", "send meter meter"))})
        event_source = "component event_test { event_outport NoteEvent notes; process { send_emplace notes note { note.type = note.NOTE_ON; } } }"
        self.assertNotIn("NITRO005", {item.rule for item in self.lint(event_source)})

    def test_host_rejects_helper_send_and_function_call_assignment(self):
        source = "component bad { event_outport NoteEvent notes; i32[2] slots; i32 read(i32 i) { return slots[i]; } void emit() { send_emplace notes note { note.type = note.NOTE_ON; } } process { read(0) = 1; } }"
        self.assertTrue({"NITRO021", "NITRO022"} <= {item.rule for item in self.lint(source)})

    def test_postfix_zero_init_arrays_cannot_bypass_recall_lint(self):
        source="component array_test { audio_inport in; audio_outport out; f64[65536] buffer = zero_init; process { out = in; } }"
        self.assertTrue({"NITRO006","NITRO007"} <= {item.rule for item in self.lint(source)})

    def test_normalizer_613_sources_and_recall_contract_are_clean(self):
        root=ROOT / "devices/normalizer"
        project=json.loads((root / "bitwig-project.json").read_text())
        for name in project["sources"]["nitro"]:
            self.assertEqual(preflight.lint_nitro_source(root / name, project["preflight"]), [], name)

    def test_audio_input_stub_regression(self):
        source = "component inputs { " + " ".join(
            f"audio_inport f32 input{i};" for i in range(31)
        ) + " process {} }"
        self.assertIn("NITRO015", {item.rule for item in self.lint(source)})
        self.assertNotIn("NITRO015", {item.rule for item in self.lint(
            source.replace("audio_inport f32 input30;", "value_inport i32 note = 60;")
        )})

    def test_inputless_constant_audio_sidecar_regression(self):
        source = "component constant { audio_outport f32 out; process { out = 7.0; } }"
        self.assertIn("NITRO017", {item.rule for item in self.lint(source)})
        seeded = source.replace(
            "audio_outport f32 out;",
            "audio_inport f32 seed; audio_outport f32 out;",
        ).replace("out = 7.0;", "out = seed * 0.0 + 7.0;")
        self.assertNotIn("NITRO017", {item.rule for item in self.lint(seeded)})

    def test_zero_initialized_value_handler_comparison_regression(self):
        source = """
component reset_bus {
    i32 previous = 0;
    event_outport f32 value;
    value_inport i32 count { if (count != previous) { previous = count; send value 0.0; } }
    process {}
}
"""
        self.assertIn("NITRO018", {item.rule for item in self.lint(source)})
        self.assertNotIn("NITRO018", {item.rule for item in self.lint(source.replace(
            "previous = 0", "previous = 1"
        ))})

    def test_i32_float_arithmetic_requires_explicit_postfix_cast(self):
        source = """
component example {
    value_inport i32 octave = 2;
    audio_outport f32 out;
    process { out = (octave - 2) * 12.0; }
}
"""
        self.assertIn("NITRO019", {item.rule for item in self.lint(source)})
        self.assertNotIn("NITRO019", {item.rule for item in self.lint(source.replace(
            "(octave - 2) * 12.0", "(octave.f32 - 2.0) * 12.0"
        ))})

    def test_large_zero_init_and_missing_recall_contract_are_rejected(self):
        source = """
component unsafe_state {
    audio_inport f32<> in;
    audio_outport f32<> out;
    f32<>[EC.samplerate + 1] delay;
    reset { zero_init delay; }
    process { out = delay[0]; delay[0] = in; }
}
"""
        rules = {item.rule for item in self.lint(source)}
        self.assertTrue({"NITRO006", "NITRO007"} <= rules)

    def test_recall_contract_requires_guards_before_buffer_access(self):
        source = """
component late_guard {
    audio_inport f32<> in;
    audio_outport f32<> out;
    f32<>[1024] delay;
    i32 magic = 0;
    i32 cursor = 0;
    reset { magic = 7; }
    process {
        out = delay[cursor];
        if (magic != 7) { magic = 7; cursor = 0; }
        if (cursor < 0 || cursor >= 1024) cursor = 0;
        delay[cursor] = in;
    }
}
"""
        config = {"recallSafety": {"canary": "magic", "arrays": [{
            "name": "delay",
            "initialization": "write-before-read",
            "requiredBeforeFirstAccess": ["cursor < 0 || cursor >= 1024"],
            "readGuard": "filled >= delay_frames",
        }]}}
        rules = {item.rule for item in self.lint(source, config)}
        self.assertTrue({"NITRO009", "NITRO011", "NITRO012"} <= rules)

    def test_array_recall_contract_does_not_apply_to_stateless_sidecar(self):
        source = """
component panel_state {
    audio_inport f32<2>[4] packet;
    audio_outport f32<4> ui;
    process { ui = <packet[0][0], packet[0][1], packet[1][0], packet[1][1]>; }
}
"""
        config = {"recallSafety": {"canary": "audio_magic", "arrays": [{
            "name": "audio_buffer",
            "initialization": "write-before-read",
        }]}}
        self.assertEqual(self.lint(source), [])
        self.assertEqual(self.lint(source, config), [])


class ShaderLintTests(unittest.TestCase):
    def test_missing_main_and_unsupported_tanh_are_rejected(self):
        findings = preflight.lint_sksl_source(
            "float curve(float x) { return tanh(x); }", "bad.sksl"
        )
        self.assertEqual({item.rule for item in findings}, {"SKSL001", "SKSL002"})

    def test_portable_shader_is_clean(self):
        source = "half4 main(float2 p) { return half4(p.x, p.y, 0., 1.); }"
        self.assertEqual(preflight.lint_sksl_source(source, "good.sksl"), [])

class Normalizer613ProfileTests(unittest.TestCase):
    def test_separate_profile_keeps_61_shell_requirements_and_audio_limits(self):
        root=ROOT / "devices/normalizer"
        config=json.loads((root / "bitwig-project.json").read_text())["preflight"]
        self.assertEqual(preflight.validate_profile_config(config,"synthetic"),[])
        bad=json.loads(json.dumps(config));bad["nitroComponents"][1]["expectedAudioOutputs"]=4
        self.assertIn("CONFIG003",{f.rule for f in preflight.validate_profile_config(bad,"synthetic")})
    def test_613_cannot_silently_use_the_installed_61_compiler(self):
        with self.assertRaisesRegex(preflight.PreflightError,"explicit --compiler-inputs"):
            preflight.preflight(ROOT / "devices/normalizer")


class PanelHeightTests(unittest.TestCase):
    @staticmethod
    def item(y=0, height=4, children=()):
        return {"class_id": 3405, "fields": {
            "layout_settings#6226": {"type": "Object", "value": {"class_id": 1694, "fields": {
                "y#6216": {"type": "Int16", "value": y},
                "height#6218": {"type": "Int16", "value": height},
            }}},
            "items#6221": {"type": "ObjectList", "value": [{"Object": item} for item in children]},
        }}

    def document(self, height=53, children=()):
        root = self.item(children=children)
        root["fields"]["layout_settings#6226"] = {"type": "NullObject"}
        panel = {"class_id": 1680, "fields": {
            "height#6233": {"type": "Int16", "value": height},
            "root_item#6212": {"type": "Object", "value": root},
        }}
        return {"body": {"class_id": 151, "fields": {
            "panels#6213": {"type": "ObjectList", "value": [{"Object": panel}]},
        }}}

    def test_standard_height_and_exact_bottom_boundary_pass(self):
        document = self.document(children=[self.item(49, 4)])
        self.assertEqual(preflight.inspect_panel_heights(document), [])

    def test_previous_growl_height_and_invalid_sizes_fail(self):
        for height in (70, 54, 52, 0, -1, 53.0, True, None):
            with self.subTest(height=height):
                findings = preflight.inspect_panel_heights(self.document(height))
                self.assertEqual({item.rule for item in findings}, {"PANEL002"})

    def test_declared_standard_height_cannot_hide_overflow(self):
        for child in (self.item(50, 4), self.item(-1, 4), self.item(0, 0)):
            findings = preflight.inspect_panel_heights(self.document(children=[child]))
            self.assertEqual({item.rule for item in findings}, {"PANEL003"})

    def test_nested_coordinates_are_relative_to_parent(self):
        group = self.item(45, 8, [self.item(4, 4)])
        self.assertEqual(preflight.inspect_panel_heights(self.document(children=[group])), [])
        group = self.item(45, 8, [self.item(5, 4)])
        self.assertEqual({item.rule for item in preflight.inspect_panel_heights(
            self.document(children=[group]))}, {"PANEL003"})

    def test_stack_label_inherits_the_clickable_containers_origin(self):
        label = self.item(height=4)
        label["class_id"] = 1683
        layout = label["fields"]["layout_settings#6226"]["value"]
        layout["class_id"] = 1803
        del layout["fields"]["y#6216"]
        document = self.document(children=[self.item(49, 4, [label])])
        self.assertEqual([], preflight.inspect_panel_heights(document))
        layout["fields"]["height#6218"]["value"] = 5
        self.assertEqual({"PANEL003"}, {item.rule for item in preflight.inspect_panel_heights(document)})

    def test_every_chain_panel_is_checked(self):
        document = self.document()
        document["body"]["fields"]["panels#6213"]["value"].extend(
            self.document(70)["body"]["fields"]["panels#6213"]["value"])
        findings = preflight.inspect_panel_heights(document)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].path, "artifact/panels[1]")

    def test_missing_panels_or_height_fail_closed(self):
        self.assertEqual(preflight.inspect_panel_heights({"body": {"fields": {}}})[0].rule, "PANEL001")
        document = self.document()
        del document["body"]["fields"]["panels#6213"]["value"][0]["Object"]["fields"]["height#6233"]
        self.assertEqual(preflight.inspect_panel_heights(document)[0].rule, "PANEL001")

    def test_unknown_layout_is_not_silently_accepted(self):
        child = self.item()
        child["fields"]["layout_settings#6226"]["value"]["class_id"] = 99999
        findings = preflight.inspect_panel_heights(self.document(children=[child]))
        self.assertEqual({item.rule for item in findings}, {"PANEL004"})

    def test_root_reference_resolves_and_cycle_is_rejected(self):
        document = self.document()
        panel = document["body"]["fields"]["panels#6213"]["value"][0]["Object"]
        root = panel["fields"]["root_item#6212"]["value"]
        panel["fields"]["owned_root"] = {"type": "Object", "value": root}
        panel["fields"]["root_item#6212"] = {"type": "ObjectRef", "value": 3}
        self.assertEqual(preflight.inspect_panel_heights(document), [])
        root["fields"]["items#6221"]["value"] = [{"ObjectRef": 3}]
        self.assertEqual(preflight.inspect_panel_heights(document)[0].rule, "PANEL004")


class ProfileTests(unittest.TestCase):
    def test_instrument_profile_pins_note_audio_contract(self):
        config = {
            "profile": preflight.INSTRUMENT_EVENT_613_PROFILE,
            "requiredDeviceType": 2,
            "requiredProxyInputCount": 2,
            "requiredAudioOutputCount": 1,
            "requiredEventInputPort": "note_in",
            "expectedNitroInputs": 4,
            "expectedNitroOutputs": 1,
            "maxDrawingVectors": 0,
            "requireSkiaCompiler": True,
        }
        self.assertEqual(preflight.validate_profile_config(config, "rivet.json"), [])
        mutations = (
            ("requiredDeviceType", 1, "CONFIG028"),
            ("requiredProxyInputCount", 1, "CONFIG028"),
            ("requiredAudioOutputCount", 2, "CONFIG029"),
            ("requiredEventInputPort", "pitch", "CONFIG029"),
        )
        for key, value, expected_rule in mutations:
            with self.subTest(key=key):
                changed = dict(config)
                changed[key] = value
                rules = {item.rule for item in preflight.validate_profile_config(changed, "rivet.json")}
                self.assertIn(expected_rule, rules)

    def test_discrete_parameter_cannot_feed_audio_nitro_input(self):
        def value(kind, data=None):
            return {"type": kind} if data is None else {"type": kind, "value": data}

        parameter = {"class_id": 394, "fields": {}}
        connection = {"class_id": 105, "class_name": "connection", "fields": {
            "source_component#248": value("ObjectRef", 2),
            "outport_index#249": value("Byte", 0),
        }}
        core = {"class_id": 1721, "class_name": "nitro", "fields": {
            "nitro_inputs#15756": value("ObjectList", [{"Object": {
                "class_id": 2428,
                "fields": {"kind#8561": value("Byte", 1)},
            }}]),
            "nitro_outputs#15757": value("ObjectList", [{}]),
            "code_storage#10421": value("ByteList", list(b"\0compiled")),
            "settings#6194": value("Object", {
                "class_id": 236,
                "fields": {"inport_connections#614": value("ObjectList", [{"Object": connection}])},
            }),
        }}
        drawing = {"class_id": 5512, "class_name": "drawing", "fields": {
            "program#16316": value("String", "half4 main(float2 p) { return half4(0.); }"),
        }}
        body = {"class_id": 151, "class_name": "body", "fields": {
            "children#173": value("ObjectList", [
                {"Object": parameter}, {"Object": core}, {"Object": drawing},
            ]),
        }}
        config = {
            "expectedNitroInputs": 1,
            "expectedNitroOutputs": 1,
            "maxDrawingVectors": 0,
            "requireSkiaCompiler": True,
        }
        port_kind = core["fields"]["nitro_inputs#15756"]["value"][0]["Object"]["fields"]["kind#8561"]
        for class_id in (87, 394):
            with self.subTest(class_id=class_id):
                parameter["class_id"] = class_id
                port_kind["value"] = 1
                findings, _, _ = preflight.inspect_document({"body": body}, config, [b"compiled"])
                self.assertIn("ABI010", {item.rule for item in findings})
                port_kind["value"] = 3
                findings, _, _ = preflight.inspect_document({"body": body}, config, [b"compiled"])
                self.assertNotIn("ABI010", {item.rule for item in findings})

    def test_reviewed_shell_limits_cannot_be_relaxed_in_project_json(self):
        config = {
            "profile": preflight.EFFECT_613_PROFILE,
            "maxDrawingVectors": 4,
            "requiredAudioInputSourceClassId": 154,
            "requiredDelayCompensationInputSourceClassId": 2000,
            "requiredProxyInputCount": 1,
            "expectedNitroOutputs": 5,
            "requireSkiaCompiler": False,
        }
        rules = {item.rule for item in preflight.validate_profile_config(config, "project.json")}
        self.assertEqual(
            rules,
            {"CONFIG001", "CONFIG002", "CONFIG003", "CONFIG004", "CONFIG005", "CONFIG006"},
        )

    def test_old_growl_profile_is_rejected(self):
        config = {"profile": preflight.EFFECT_613_PROFILE, "maxDrawingVectors": 3, "expectedNitroOutputs": 4,
                  "requiredAudioInputSourceClassId": 1371, "requireSkiaCompiler": True}
        self.assertEqual({item.rule for item in preflight.validate_profile_config(config, "old.json")},
                         {"CONFIG001", "CONFIG003"})

    def test_retired_profiles_and_implicit_defaults_are_rejected(self):
        for profile in (None, "bitwig-6.1-hybrid", "bitwig-6.1-note-hybrid", "bitwig-6.1-instrument-hybrid"):
            with self.subTest(profile=profile):
                config = {"profile": profile} if profile is not None else {}
                rules = {item.rule for item in preflight.validate_profile_config(config, "project.json")}
                self.assertIn("CONFIG011", rules)

    def test_artifact_rejects_fourth_drawing_vector_and_direct_proxy_input(self):
        def value(kind, data=None):
            return {"type": kind} if data is None else {"type": kind, "value": data}

        source = {"class_id": 154, "class_name": "proxy_in", "fields": {}}
        connection = {"class_id": 105, "class_name": "connection", "fields": {
            "source_component#248": value("ObjectRef", 2),
            "outport_index#249": value("Byte", 0),
        }}
        settings = {"class_id": 236, "class_name": "settings", "fields": {
            "inport_connections#614": value("ObjectList", [{"Object": connection}]),
        }}
        core = {"class_id": 1721, "class_name": "nitro", "fields": {
            "nitro_inputs#15756": value("ObjectList", [
                {"Object": {"class_id": 2428, "fields": {"kind#8561": value("Byte", 1)}}}
            ]),
            "nitro_outputs#15757": value("ObjectList", [{}, {}, {}, {}, {}]),
            "code_storage#10421": value("ByteList", list(b"\0compiled")),
            "settings#6194": value("Object", settings),
        }}
        drawing = {"class_id": 5512, "class_name": "drawing", "fields": {
            "program#16316": value("String", "half4 main(float2 p) { return half4(0.); }"),
        }}
        body = {"class_id": 151, "class_name": "body", "fields": {
            "children#173": value("ObjectList", [
                {"Object": source}, {"Object": core}, {"Object": drawing}
            ]),
        }}
        config = {
            "expectedNitroInputs": 1,
            "expectedNitroOutputs": 4,
            "maxDrawingVectors": 3,
            "requiredAudioInputSourceClassId": 1371,
            "requireSkiaCompiler": True,
        }
        findings, shader_findings, _ = preflight.inspect_document(
            {"body": body}, config, [b"compiled"]
        )
        rules = {item.rule for item in findings}
        self.assertTrue({"ABI003", "ABI004", "ABI006"} <= rules)
        self.assertEqual(shader_findings, [])
        core["fields"]["nitro_inputs#15756"]["value"] = [
            {"Object": {"class_id": 2428, "fields": {"kind#8561": value("Byte", 1)}}}
            for _ in range(31)
        ]
        findings, _, _ = preflight.inspect_document({"body": body}, config, [b"compiled"])
        self.assertIn("ABI007", {item.rule for item in findings})
        core["fields"]["nitro_inputs#15756"]["value"].pop()
        findings, _, _ = preflight.inspect_document({"body": body}, config, [b"compiled"])
        self.assertNotIn("ABI007", {item.rule for item in findings})

    def test_artifact_rejects_delay_compensation_wired_to_outer_source(self):
        def value(kind, data=None):
            return {"type": kind} if data is None else {"type": kind, "value": data}

        outer_source = {"class_id": 2000, "class_name": "audio_source", "fields": {}}
        invalid_delay_connection = {"class_id": 105, "class_name": "connection", "fields": {
            "source_component#248": value("ObjectRef", 2),
            "outport_index#249": value("Byte", 0),
        }}
        compensation = {"class_id": 1371, "class_name": "delay_compensation", "fields": {
            "settings#6194": value("Object", {
                "class_id": 236,
                "class_name": "settings",
                "fields": {"inport_connections#614": value(
                    "ObjectList", [{"Object": invalid_delay_connection}]
                )},
            }),
        }}
        core_connection = {"class_id": 105, "class_name": "connection", "fields": {
            "source_component#248": value("ObjectRef", 3),
            "outport_index#249": value("Byte", 0),
        }}
        core = {"class_id": 1721, "class_name": "nitro", "fields": {
            "nitro_inputs#15756": value("ObjectList", [
                {"Object": {"class_id": 2428, "fields": {"kind#8561": value("Byte", 1)}}}
            ]),
            "nitro_outputs#15757": value("ObjectList", [{}]),
            "code_storage#10421": value("ByteList", list(b"\0compiled")),
            "settings#6194": value("Object", {
                "class_id": 236,
                "class_name": "settings",
                "fields": {"inport_connections#614": value(
                    "ObjectList", [{"Object": core_connection}]
                )},
            }),
        }}
        drawing = {"class_id": 5512, "class_name": "drawing", "fields": {
            "program#16316": value("String", "half4 main(float2 p) { return half4(0.); }"),
        }}
        body = {"class_id": 151, "class_name": "body", "fields": {
            "children#173": value("ObjectList", [
                {"Object": outer_source}, {"Object": compensation}, {"Object": core}, {"Object": drawing}
            ]),
            "proxy_in_ports#177": value("ObjectList", [{"ObjectRef": 2}]),
        }}
        config = {
            "expectedNitroInputs": 1,
            "expectedNitroOutputs": 1,
            "maxDrawingVectors": 0,
            "requiredAudioInputSourceClassId": 1371,
            "requiredDelayCompensationInputSourceClassId": 154,
            "requiredProxyInputCount": 2,
            "requireSkiaCompiler": True,
        }
        findings, shader_findings, _ = preflight.inspect_document(
            {"body": body}, config, [b"compiled"]
        )
        self.assertTrue({"ABI008", "ABI009"} <= {item.rule for item in findings})
        self.assertEqual(shader_findings, [])


if __name__ == "__main__":
    unittest.main()
