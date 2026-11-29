"""Synthetic regressions for note-generator preflight contracts.

The in-memory documents exercise the shell, drawing and event write routes.
"""
from __future__ import annotations

import unittest

from bitwig_nitro import nitro_builder as nb, serialize_nitrobin

from tests.test_device_preflight import preflight


def field(kind, value):
    return {"type": kind, "value": value}


def obj(class_id, **fields):
    return {"class_id": class_id, "fields": fields}


def note_document(*, device_type=1, note_output=True, proxy_classes=(242, 61), scheduled=True):
    """Minimal note-generator shell with one NoteEvent output proxy."""
    core = obj(1721)
    connection = obj(105, **{
        "source_component#248": field("ObjectRef", 0),
        "outport_index#249": field("Byte", 2),
    })
    core["fields"]["settings#6194"] = field("Object", obj(236, **{
        "inport_connections#614": field("ObjectList", [{"Object": connection}]),
    }))
    core["fields"]["nitro_outputs#15757"] = field("ObjectList", [
        {"Object": obj(2428, **{"kind#8561": field("Byte", 1), "channel_count#8559": field("Byte", 4)})},
        {"Object": obj(2428, **{"kind#8561": field("Byte", 1), "channel_count#8559": field("Byte", 4)})},
        {"Object": nitro_port("note_out", kind=2, channels=1, event="NoteEvent", size=44)},
    ])

    def proxy_input(port_class):
        return obj(154, **{"port#301": field("Object", obj(port_class))})

    output = obj(50, **{
        "port#301": field("Object", obj(61)),
        "settings#6194": field("Object", obj(236, **{
            "inport_connections#614": field("ObjectList", [{"Object": obj(105, **{
                "source_component#248": field("ObjectRef", 0),
                "outport_index#249": field("Byte", 2),
            })}]),
        })),
    })
    children = [{"Object": core}]
    body = obj(151, **{
        "device_type#391": field("Byte", device_type),
        "child_components#173": field("ObjectList", children if scheduled else [{"Object": obj(236)}]),
        "proxy_in_ports#177": field("ObjectList", [{"Object": proxy_input(cls)} for cls in proxy_classes]),
        "proxy_out_ports#178": field("ObjectList", [{"Object": output}] if note_output else []),
    })
    document = {
        "metadata": {"fields": {"device_type": field("String", "note_to_note")}},
        "body": body,
    }
    objects = list(preflight.owned_objects(body))
    ids = {id(item): index for index, item in enumerate(objects, 1)}
    # The unscheduled case deliberately keeps the core out of the root list, so
    # it still needs a resolvable id for the fixture's proxy connections.
    ids.setdefault(id(core), len(objects) + 1)
    connection["fields"]["source_component#248"]["value"] = ids[id(core)]
    output_connection = output["fields"]["settings#6194"]["value"]["fields"]["inport_connections#614"]["value"][0]["Object"]
    output_connection["fields"]["source_component#248"]["value"] = ids[id(core)]
    return document, core


def nitro_port(name, *, kind, channels=1, event="", size=0):
    return obj(2428, **{
        "name#8557": field("String", name), "kind#8561": field("Byte", kind),
        "channel_count#8559": field("Byte", channels),
        "event_type#8566": field("String", event), "event_size#8565": field("Byte", size),
    })


def connect(component, outputs, source=None):
    wires = [obj(105, **{
        "source_component#248": source.copy() if source else field("NullObject", None),
        "outport_index#249": field("Byte", index),
    }) for index in outputs]
    component["fields"]["settings#6194"] = field("Object", obj(236, **{
        "inport_connections#614": field("ObjectList", [{"Object": wire} for wire in wires]),
    }))
    return wires


def add_drawings(document, core):
    children = document["body"]["fields"]["child_components#173"]["value"]
    packer = obj(1721, **{"nitro_outputs#15757": field("ObjectList", [
        {"Object": nitro_port(name, kind=1, channels=4)} for name in ("pack_a", "pack_b")
    ])})
    drawings = [obj(5512), obj(5512)]
    surfaces = [obj(5517), obj(5517)]
    wires = [connect(drawing, range(9)) for drawing in drawings]
    children.extend({"Object": item} for item in (packer, *drawings, *surfaces))
    objects = list(preflight.owned_objects(document["body"]))
    for entries, producer in zip(wires, (core, packer), strict=True):
        for wire in entries[:2]:
            wire["fields"]["source_component#248"] = object_ref(producer, objects)
    for drawing, surface in zip(drawings, surfaces, strict=True):
        surface["fields"]["data_model#6220"] = object_ref(drawing, objects)
    return packer, drawings, surfaces


def object_ref(target, objects):
    return field("ObjectRef", next(i for i, item in enumerate(objects, 1) if item is target))


def event_writer_fixture():
    trigger = obj(239, **{"preset_identifier#701": field("String", "ROLL_VELOCITY")})
    writer = obj(1721, **{
        "nitro_inputs#15756": field("ObjectList", [
            {"Object": nitro_port("roll_velocity", kind=2, event="void")},
        ]),
        "nitro_outputs#15757": field("ObjectList", [
            {"Object": nitro_port(name, kind=2, event="f32", size=4)}
            for name in ("velocity_01", "velocity_02")
        ]),
    })
    setters = [obj(2037, **{"preset_identifier#701": field("String", name)})
               for name in ("VELOCITY_01", "VELOCITY_02")]
    button = obj(1880, **{
        "data_model#6220": field("ObjectRef", 1),
        "is_visible#6309": field("Bool", True),
        "is_enabled#6310": field("Bool", True),
    })
    scheduled = [trigger, writer, *setters]
    connect(writer, [0], field("ObjectRef", 1))
    objects = [item for component in scheduled for item in preflight.owned_objects(component)]
    for index, setter in enumerate(setters):
        connect(setter, [index], object_ref(writer, objects))
    objects = [item for component in scheduled for item in preflight.owned_objects(component)]
    objects.append(button)
    return writer, scheduled, objects


class NoteRouteTests(unittest.TestCase):
    def test_native_note_thru_uses_parent_note_port_and_native_abi(self):
        document, core = note_document()
        config = {"requiredProxyInputPortClasses": [242, 61], "requireNativeNoteThru": True}
        body = document["body"]
        proxy = body["fields"]["proxy_in_ports#177"]["value"][1]["Object"]
        wire, = connect(core, [0], field("ObjectRef", 0))
        event = {"kind": 2, "channels": 0, "event": preflight.NATIVE_NOTE_EVENT_TYPE, "size": 44}
        core["fields"]["nitro_outputs#15757"]["value"][2] = {"Object": nitro_port("note_out", **event)}
        core["fields"]["nitro_inputs#15756"] = field("ObjectList", [{"Object": nitro_port("note_thru", **event)}])
        objects = list(preflight.owned_objects(body))
        parent_id = next(index for index, item in enumerate(objects, 1) if item is proxy)
        wire["fields"]["source_component#248"]["value"] = parent_id
        self.assertEqual(preflight.inspect_note_route(document, core, config), [])
        wire["fields"]["outport_index#249"]["value"] = 1
        self.assertIn("ABI034", [f.rule for f in preflight.inspect_note_route(document, core, config)])
        core["fields"]["nitro_outputs#15757"]["value"][2]["Object"]["fields"]["event_type#8566"]["value"] = "NoteEvent"
        self.assertIn("ABI025", [f.rule for f in preflight.inspect_note_route(document, core, config)])

    def test_persisted_audio_input_matches_compiled_precision(self):
        binary = serialize_nitrobin(nb.nitro_file([nb.component_declaration("clock", [
            nb.port_declaration(nb.input_audio_port_type(nb.f64()), "beat_time", None, "", None, None),
            nb.port_declaration(nb.input_audio_port_type(nb.f32()), "beats_per_frame", None, "", None, None),
        ])]))
        inputs = [{"Object": nitro_port(name, kind=1)}
                  for name in ("beat_time", "beats_per_frame")]
        for entry, double in zip(inputs, (True, False), strict=True):
            entry["Object"]["fields"]["is_double_precision#10071"] = field("Bool", double)
        self.assertEqual(preflight.inspect_note_input_precision(binary, inputs, "clock"), [])
        inputs[0]["Object"]["fields"]["is_double_precision#10071"]["value"] = False
        self.assertEqual([f.rule for f in preflight.inspect_note_input_precision(binary, inputs, "clock")], ["ABI033"])

    def test_reviewed_note_shell_passes(self):
        document, core = note_document()
        config = {
            "requiredProxyInputPortClasses": [242, 61],
            "requiredNoteOutputCount": 1,
        }
        self.assertEqual(preflight.inspect_note_route(document, core, config), [])

    def test_missing_note_output_fails(self):
        document, core = note_document(note_output=False)
        config = {"requiredProxyInputPortClasses": [242, 61]}
        rules = [finding.rule for finding in preflight.inspect_note_route(document, core, config)]
        self.assertIn("ABI025", rules)

    def test_note_proxy_rejects_an_audio_or_out_of_range_output_index(self):
        for index in (0, 3):
            with self.subTest(index=index):
                document, core = note_document()
                output = document["body"]["fields"]["proxy_out_ports#178"]["value"][0]["Object"]
                preflight.component_connections(output, [])[0]["fields"]["outport_index#249"]["value"] = index
                rules = [f.rule for f in preflight.inspect_note_route(
                    document, core, {"requiredProxyInputPortClasses": [242, 61]})]
                self.assertIn("ABI025", rules)

    def test_wrong_proxy_input_sequence_fails(self):
        document, core = note_document(proxy_classes=(61, 242))
        config = {"requiredProxyInputPortClasses": [242, 61]}
        rules = [finding.rule for finding in preflight.inspect_note_route(document, core, config)]
        self.assertIn("ABI026", rules)

    def test_wrong_device_type_fails(self):
        document, core = note_document(device_type=2)
        config = {"requiredProxyInputPortClasses": [242, 61]}
        rules = [finding.rule for finding in preflight.inspect_note_route(document, core, config)]
        self.assertIn("ABI027", rules)

    def test_unscheduled_core_fails(self):
        document, core = note_document(scheduled=False)
        config = {"requiredProxyInputPortClasses": [242, 61]}
        rules = [finding.rule for finding in preflight.inspect_note_route(document, core, config)]
        self.assertIn("ABI028", rules)

    def test_multiple_drawings_validate_each_producer_and_surface(self):
        config = {"requiredProxyInputPortClasses": [242, 61]}
        document, core = note_document()
        packer, _, surfaces = add_drawings(document, core)
        self.assertEqual(preflight.inspect_note_route(document, core, config, drawing_sources=[core, packer]), [])
        self.assertIn("ABI029", [f.rule for f in preflight.inspect_note_route(document, core, config)])
        self.assertIn("ABI029", [f.rule for f in preflight.inspect_note_route(
            document, core, config, drawing_sources=[core, core])])
        surfaces[1]["fields"]["data_model#6220"] = surfaces[0]["fields"]["data_model#6220"]
        self.assertIn("ABI029", [f.rule for f in preflight.inspect_note_route(
            document, core, config, drawing_sources=[core, packer])])

    def test_event_writer_rejects_swapped_targets_and_missing_triggers(self):
        writer, scheduled, objects = event_writer_fixture()
        self.assertEqual(preflight.inspect_event_parameter_writer(writer, scheduled, objects), [])
        self.assertIn("ABI032", [f.rule for f in preflight.inspect_event_parameter_writer(
            writer, scheduled[1:], objects)])
        setter = scheduled[-1]
        preflight.component_connections(setter, objects)[0]["fields"]["outport_index#249"]["value"] = 0
        self.assertIn("ABI032", [f.rule for f in preflight.inspect_event_parameter_writer(
            writer, scheduled, objects)])

    def test_event_writer_rejects_a_disabled_trigger_button(self):
        writer, scheduled, objects = event_writer_fixture()
        button = next(item for item in objects if item["class_id"] == 1880)
        button["fields"]["is_enabled#6310"]["value"] = False
        self.assertIn("ABI032", [f.rule for f in preflight.inspect_event_parameter_writer(
            writer, scheduled, objects)])


class NoteProfileConfigTests(unittest.TestCase):
    def config(self, **overrides):
        config = {
            "profile": preflight.NOTE_613_PROFILE,
            "requiredDeviceType": 1,
            "requiredProxyInputCount": 2,
            "requiredProxyInputPortClasses": [242, 61],
            "requiredNoteOutputCount": 1,
            "requiredDrawingAudioOutputs": 2,
            "requireMainCoreScheduled": True,
            "expectedNitroInputs": 29,
            "expectedNitroOutputs": 3,
            "maxDrawingVectors": 2,
            "expectedSkSLShaders": 1,
            "requireSkiaCompiler": True,
        }
        config.update(overrides)
        return config

    def test_reviewed_note_config_passes(self):
        self.assertEqual(preflight.validate_profile_config(self.config(), "bitwig-project.json"), [])

    def test_each_note_specific_requirement_fails_closed(self):
        cases = {
            "requiredDeviceType": 2,
            "requiredProxyInputCount": 1,
            "requiredProxyInputPortClasses": [242],
            "requiredNoteOutputCount": 2,
            "requiredDrawingAudioOutputs": 1,
            "requireMainCoreScheduled": False,
        }
        for key, value in cases.items():
            with self.subTest(key=key):
                findings = preflight.validate_profile_config(self.config(**{key: value}), "bitwig-project.json")
                self.assertTrue(findings, key)
                self.assertTrue(all(finding.severity == "error" for finding in findings), key)

    def test_declared_drawing_sources_and_event_writer_resolve_to_single_cores(self):
        specs = [
            {"source": f"{name}.nitro", "componentName": name, "instances": 1,
             "expectedInputs": 3, "expectedOutputs": 2, "maxDrawingVectors": 2,
             "isMainAudio": name == "core"}
            for name in ("core", "packer", "dice")
        ]
        config = self.config(nitroComponents=specs, expectedSkSLShaders=2,
                             requiredDrawingSources=["core", "packer"], requiredEventParameterWriter="dice")
        self.assertEqual(preflight.validate_profile_config(config, "bitwig-project.json"), [])
        for key, value, rule in [
            ("requiredDrawingSources", None, "CONFIG031"),
            ("requiredDrawingSources", ["core", "unknown"], "CONFIG031"),
            ("requiredEventParameterWriter", "unknown", "CONFIG032"),
        ]:
            self.assertIn(rule, [f.rule for f in preflight.validate_profile_config(config | {key: value}, "bitwig-project.json")])


if __name__ == "__main__":
    unittest.main()
