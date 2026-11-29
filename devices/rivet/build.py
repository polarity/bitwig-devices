"""Build Rivet from a hash-pinned Bitwig 6.1 Polymer instrument shell.

The donor remains local and licensed. Only note plumbing, note/FX slots and
proxy contracts survive the transformation; oscillator, filter, amplifier,
panel, parameters and identity are original Rivet work.
"""
from __future__ import annotations

import argparse
import copy
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import uuid

from bitwig_nitro import decompile_nitrobin, serialize_nitrobin


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def load(path: Path, name: str):
    specification = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(specification)
    sys.modules[name] = module
    specification.loader.exec_module(module)
    return module


from devices.common import hybrid_controls as g  # noqa: E402
h, lab, v, obj = g.h, g.lab, g.v, g.obj
layout = load(HERE / "panel_layout.py", "rivet_panel_layout")

NAME = "Rivet"
IDENTITY_SEED = "https://github.com/polarity/bitwig.devices/devices/rivet/v1"
UUID = str(uuid.uuid5(uuid.NAMESPACE_URL, IDENTITY_SEED))
PROBE_UUID = str(uuid.uuid5(uuid.NAMESPACE_URL, IDENTITY_SEED + "/probe"))
WIDTH, HEIGHT = layout.WIDTH, layout.HEIGHT
POLYMER_TEMPLATE = ROOT / "local/templates/Polymer-6.1.bwdevice"
POLYMER_HASH = "a1ab8bdf8dd361f6d70a2503e43a25e89ac6cb041c0c587b796588fa753eb631"
SURFACE_TEMPLATE = ROOT / "local/templates/caviio-glue-comp.bwdevice"
SURFACE_HASH = "6cef971183f7596d6bf1a640d1855cc16eea3940b361f4a4fd16389249887cf7"
SOURCE = ROOT / "components/rivet/rivet_v1.nitro"
PROBE_SOURCE = ROOT / "components/rivet/rivet_probe.nitro"


DECIMALS = (
    g.DecimalSpec("Fine", "FINE", -7.0, 7.0, 0.0, 2),
    g.DecimalSpec("Glide", "GLIDE", 0.0, 10.0, 1.3, 2),
    g.DecimalSpec("Drift", "DRIFT", 0.0, 100.0, 18.0, 1),
    g.DecimalSpec("Master", "MASTER", 0.0, 10.0, 7.2, 2),
    g.DecimalSpec("Oscillator 1 Level", "OSC1_LEVEL", 0.0, 10.0, 7.0, 2),
    g.DecimalSpec("Oscillator 2 Level", "OSC2_LEVEL", 0.0, 10.0, 5.7, 2),
    g.DecimalSpec("Oscillator 2 Detune", "OSC2_DETUNE", -7.5, 7.5, -0.08, 2),
    g.DecimalSpec("Oscillator 3 Level", "OSC3_LEVEL", 0.0, 10.0, 0.0, 2),
    g.DecimalSpec("Oscillator 3 Detune", "OSC3_DETUNE", -7.5, 7.5, 0.0, 2),
    g.DecimalSpec("Noise Level", "NOISE_LEVEL", 0.0, 10.0, 0.0, 2),
    g.DecimalSpec("Load", "LOAD", 0.0, 100.0, 48.0, 1),
    g.DecimalSpec("Feedback", "FEEDBACK", 0.0, 10.0, 0.0, 2),
    g.DecimalSpec("Cutoff", "CUTOFF", 0.0, 10.0, 8.4, 2),
    g.DecimalSpec("Resonance", "RESONANCE", 0.0, 10.0, 1.2, 2),
    g.DecimalSpec("Contour", "CONTOUR", 0.0, 10.0, 2.0, 2),
    g.DecimalSpec("Filter Attack", "FILTER_ATTACK", 0.0, 10.0, 2.7, 2),
    g.DecimalSpec("Filter Decay", "FILTER_DECAY", 0.0, 10.0, 5.64, 2),
    g.DecimalSpec("Filter Sustain", "FILTER_SUSTAIN", 0.0, 1.0, 0.0, 2),
    g.DecimalSpec("Amp Attack", "AMP_ATTACK", 0.0, 10.0, 1.95, 2),
    g.DecimalSpec("Amp Decay", "AMP_DECAY", 0.0, 10.0, 5.86, 2),
    g.DecimalSpec("Amp Sustain", "AMP_SUSTAIN", 0.0, 1.0, 0.78, 2),
    g.DecimalSpec("Mod Amount", "MOD_AMOUNT", 0.0, 10.0, 0.0, 2),
    g.DecimalSpec("Mod Mix", "MOD_MIX", 0.0, 10.0, 0.0, 2),
)

RANGES = ("Lo", "32'", "16'", "8'", "4'", "2'")
WAVES = ("Triangle", "Tri / Saw", "Saw", "Square", "Pulse", "Narrow")
CHOICES = (
    g.ChoiceSpec("Octave", "OCTAVE", ("-2", "-1", "0", "+1", "+2"), 2),
    g.ChoiceSpec("Legato", "LEGATO", ("Off", "On"), 1),
    g.ChoiceSpec("Oscillator 1 On", "OSC1_ON", ("Off", "On"), 1),
    g.ChoiceSpec("Oscillator 1 Range", "OSC1_RANGE", RANGES, 3),
    g.ChoiceSpec("Oscillator 1 Wave", "OSC1_WAVE", WAVES, 2),
    g.ChoiceSpec("Oscillator 2 On", "OSC2_ON", ("Off", "On"), 1),
    g.ChoiceSpec("Oscillator 2 Range", "OSC2_RANGE", RANGES, 3),
    g.ChoiceSpec("Oscillator 2 Wave", "OSC2_WAVE", WAVES, 3),
    g.ChoiceSpec("Oscillator 3 On", "OSC3_ON", ("Off", "On"), 0),
    g.ChoiceSpec("Oscillator 3 Range", "OSC3_RANGE", RANGES, 3),
    g.ChoiceSpec("Oscillator 3 Wave", "OSC3_WAVE", WAVES, 2),
    g.ChoiceSpec("Noise Type", "NOISE_TYPE", ("White", "Pink"), 0),
    g.ChoiceSpec("Feedback Type", "FEEDBACK_TYPE", ("A", "B"), 0),
    g.ChoiceSpec("Filter Polarity", "FILTER_POLARITY", ("+", "-"), 0),
    g.ChoiceSpec("Keytrack", "KEYTRACK", ("Off", "1/3", "2/3", "Full"), 2),
    g.ChoiceSpec("Filter Release", "FILTER_RELEASE", ("Off", "On"), 1),
    g.ChoiceSpec("Amp Release", "AMP_RELEASE", ("Off", "On"), 1),
    g.ChoiceSpec("Pitch Mod", "PITCH_MOD", ("Off", "On"), 1),
    g.ChoiceSpec("Filter Mod", "FILTER_MOD", ("Off", "On"), 0),
    g.ChoiceSpec("LFO Mode", "LFO_MODE", ("Off", "On"), 0),
)
SPECS = (*DECIMALS, *CHOICES)

PORT_CONTROL_NAMES = (
    "Octave", "Fine", "Glide", "Legato", "Drift", "Master",
    "Oscillator 1 On", "Oscillator 1 Range", "Oscillator 1 Wave", "Oscillator 1 Level",
    "Oscillator 2 On", "Oscillator 2 Range", "Oscillator 2 Wave", "Oscillator 2 Level", "Oscillator 2 Detune",
    "Oscillator 3 On", "Oscillator 3 Range", "Oscillator 3 Wave", "Oscillator 3 Level", "Oscillator 3 Detune",
    "Noise Type", "Noise Level", "Load", "Feedback", "Feedback Type",
    "Cutoff", "Resonance", "Contour", "Filter Polarity", "Keytrack",
    "Filter Attack", "Filter Decay", "Filter Sustain", "Filter Release",
    "Amp Attack", "Amp Decay", "Amp Sustain", "Amp Release",
    "Mod Amount", "Mod Mix", "Pitch Mod", "Filter Mod", "LFO Mode",
)
PORT_NAMES = (
    "octave", "fine", "glide", "legato", "drift", "master",
    "osc1_on", "osc1_range", "osc1_wave", "osc1_level",
    "osc2_on", "osc2_range", "osc2_wave", "osc2_level", "osc2_detune",
    "osc3_on", "osc3_range", "osc3_wave", "osc3_level", "osc3_detune",
    "noise_type", "noise_level", "load", "feedback", "feedback_type",
    "cutoff", "resonance", "contour", "filter_polarity", "keytrack",
    "filter_attack", "filter_decay", "filter_sustain", "filter_release",
    "amp_attack", "amp_decay", "amp_sustain", "amp_release",
    "mod_amount", "mod_mix", "pitch_mod", "filter_mod", "lfo_mode",
)


def shader_source() -> str:
    dividers, rails = layout.shader_geometry()
    return ((HERE / "panel.sksl").read_text(encoding="utf-8")
            .replace("/* SECTION_DIVIDERS */", dividers)
            .replace("/* SECTION_RAILS */", rails))


def transform(polymer: dict, surface_document: dict, binary: bytes, shader: str, *, probe: bool) -> dict:
    d = copy.deepcopy(polymer)
    surface_copy = copy.deepcopy(surface_document)
    body = d["body"]
    old = list(h.iter_owned_objects(body))
    old_ids = {id(item): index for index, item in enumerate(old, 1)}

    note_root = old[1]              # class 350 and embedded Note FX/proxies
    note_processor = old[5]         # class 1435, owned below note_root
    host_transpose = old[85]        # hidden zero transpose required by mono logic
    note_stream = old[129]          # non-poly NOTES_IN source
    mono_owner = old[195]           # owns the opaque host MonoLogic core
    mono_core = old[199]
    pitch_last = old[210]
    keys_held = old[218]
    post_fx = old[47]
    core = old[43]                  # non-poly Nitro shell, fully replaced
    panel = body["fields"]["panels#6213"]["value"][0]["Object"]
    grid = next(item for item in old if item.get("class_id") == 1681)
    output_proxy = body["fields"]["proxy_out_ports#178"]["value"][0]["Object"]
    decimal_template = old[68]
    choice_template = old[162]
    knob_template = next(item for item in old if item.get("class_id") == 1687)
    popup_template = next(item for item in old if item.get("class_id") == 1714)
    toggle_template = next(item for item in old if item.get("class_id") == 1712)
    label_template = next(item for item in old if item.get("class_id") == 1683)

    surface_objects = list(h.iter_owned_objects(surface_copy["body"]))
    drawing = next(item for item in surface_objects if item.get("class_id") == 5512)
    surface = next(item for item in surface_objects if item.get("class_id") == 5517)

    controls = {spec.name: g.configure_decimal(decimal_template, spec) for spec in DECIMALS}
    controls.update({spec.name: g.configure_choice(choice_template, spec) for spec in CHOICES})
    bindings: list[tuple[dict, dict]] = []

    def bind(wrapper: dict, target: dict) -> None:
        wrapper["type"] = "ObjectRef"
        wrapper["value"] = 0
        bindings.append((wrapper, target))

    def connection(target: dict | None = None, port: int = 0) -> dict:
        result = lab.connection(None, port)
        if target is not None:
            bind(result["Object"]["fields"]["source_component#248"], target)
        return result

    component_name, ports = g.compiled_ports(binary)
    assert component_name == "rivet_v1"
    assert [entry["name#8557"] for entry in ports[True]][:3] == [
        "pitch_semitones", "gate", "trigger_serial"
    ]
    assert [entry["channel_count#8559"] for entry in ports[True]][:3] == [8, 8, 8]
    assert [entry["name#8557"] for entry in ports[True]][3:] == list(PORT_NAMES)
    assert [entry["name#8557"] for entry in ports[False]] == ["out_lr"]

    all_input_templates = [
        entry["Object"]
        for item in old if item.get("class_id") == 1721
        for entry in item["fields"].get("nitro_inputs#15756", {}).get("value", [])
    ]
    output_templates = [
        entry["Object"] for entry in core["fields"]["nitro_outputs#15757"]["value"]
    ]

    def port_template(values: dict) -> dict:
        return next(
            item for item in all_input_templates
            if item["fields"]["kind#8561"]["value"] == values["kind#8561"]
            and (
                values["kind#8561"] != 1
                or item["fields"]["channel_count#8559"]["value"] == values["channel_count#8559"]
            )
        )

    lab.field(core, "nitro_inputs#15756", [g.make_port(port_template(item), item) for item in ports[True]])
    lab.field(core, "nitro_outputs#15757", [g.make_port(output_templates[0], ports[False][0])])
    lab.field(core, "code_storage#10421", list(b"\0" + binary))
    g.set_existing(core, "is_code_storage_binary_ast#14616", True, "Bool")
    g.set_existing(core, "use_code_path#11360", False, "Bool")
    g.set_existing(core, "code_path#11357", "", "String")
    core_settings = core["fields"]["settings#6194"]["value"]
    # MonoLogic exposes eight-lane vectors. Rivet reduces those vectors inside
    # one non-polyphonic Nitro consumer.
    g.set_existing(core_settings, "is_polyphonic#615", False, "Bool")
    lab.connections(core, [
        connection(mono_core, 2), connection(mono_core, 0), connection(mono_core, 0),
        *(connection(controls[name]) for name in PORT_CONTROL_NAMES),
    ])

    # Rename the only retained parameter and source owner used exclusively by
    # host mono-note plumbing; no Polymer-facing identity remains.
    for target, name, identifier in (
        (host_transpose, "Rivet Host Pitch", "RIVET_HOST_PITCH"),
        (mono_owner, "Rivet Host Last", "RIVET_HOST_LAST"),
    ):
        g.set_existing(target, "name#374" if target.get("class_id") != 2000 else "name#3639", name, "String")
        g.set_existing(target, "preset_identifier#701" if target.get("class_id") != 2000 else "preset_identifier#3640", identifier, "String")
    g.set_existing(host_transpose, "value#712", 0.0, "Double")

    lab.connections(post_fx, [connection(core), connection(note_processor)])
    lab.connections(output_proxy, [connection(post_fx)])
    g.set_existing(drawing, "#16316", shader, "String")
    g.set_existing(drawing, "preset_identifier#701", "RIVET_DRAWING", "String")
    g.set_existing(drawing, "prevent_parent_from_sleeping#11002", False, "Bool")
    lab.connections(drawing, [connection() for _ in range(9)])
    bind(surface["fields"]["data_model#6220"], drawing)
    lab.layout(surface, 0, 0, WIDTH, HEIGHT)

    child_components = [
        note_root, host_transpose, note_stream, mono_owner, pitch_last, keys_held,
        *controls.values(), core, post_fx, drawing,
    ]
    children = [{"Object": item} for item in child_components]
    # Ownership through a cable is not scheduling. Preserve the donor's root
    # registration for the nested Note FX, note processor and mono-note core.
    for nested in (old[9], note_processor, mono_core):
        children.append({"ObjectRef": old_ids[id(nested)]})
    lab.field(body, "child_components#173", children)

    def label(text: str, x: int, y: int, width: int, color: int = 6) -> dict:
        item = copy.deepcopy(label_template)
        g.set_existing(item, "text#6219", text, "String")
        g.set_existing(item, "color#6520", color, "Int16")
        g.set_existing(item, "horizontal_alignment#6400", 1, "Byte")
        lab.layout(item, x, y, width, 3)
        return item

    def knob(name: str, x: int, y: int, width: int = 8, height: int = 10) -> dict:
        item = copy.deepcopy(knob_template)
        bind(item["fields"]["data_model#6220"], controls[name])
        g.set_existing(item, "title#6241", "", "String")
        g.set_existing(item, "tooltip_text#6867", name, "String")
        g.set_existing(item, "help_id#10543", "", "String")
        g.set_existing(item, "knob_size#6223", 1, "Byte")
        g.set_existing(item, "knob_style#7055", 3, "Byte")
        g.set_existing(item, "label_color#7056", 6, "Int16")
        g.set_existing(item, "pie_color#7057", 0, "Byte")
        lab.layout(item, x, y, width, height)
        return item

    def popup(name: str, x: int, y: int, width: int, height: int) -> dict:
        item = copy.deepcopy(popup_template)
        bind(item["fields"]["data_model#6220"], controls[name])
        g.set_existing(item, "tooltip_text#6867", name, "String")
        g.set_existing(item, "help_id#10543", "", "String")
        g.set_existing(item, "attribute_id#11012", 457, "Int16")
        g.set_existing(item, "label_style#6262", 0, "Byte")
        g.set_existing(item, "style#6266", 0, "Byte")
        g.set_existing(item, "color#7528", 6, "Int16")
        lab.layout(item, x, y, width, height)
        return item

    def toggle(name: str, text: str, x: int, y: int, width: int = 7) -> dict:
        item = copy.deepcopy(toggle_template)
        bind(item["fields"]["data_model#6220"], controls[name])
        g.set_existing(item, "tooltip_text#6867", name, "String")
        g.set_existing(item, "help_id#10543", "", "String")
        g.set_existing(item, "attribute_id#11012", 457, "Int16")
        g.set_existing(item, "is_horizontal#6255", True, "Bool")
        g.set_existing(item, "break_count#6256", 0, "Byte")
        g.set_existing(item, "button_style#7548", 0, "Byte")
        g.set_existing(item, "label_style#6257", 0, "Byte")
        g.set_existing(item, "color#10143", 0, "Int16")
        lab.layout(item, x, y, width, 4)
        return item

    items = [surface]
    for spec in layout.panel_items():
        if spec.kind == "label":
            item = label(spec.text, spec.x, spec.y, spec.width)
        elif spec.kind == "knob":
            item = knob(spec.control, spec.x, spec.y, spec.width, spec.height)
        elif spec.kind == "popup":
            item = popup(spec.control, spec.x, spec.y, spec.width, spec.height)
        else:
            assert spec.kind == "toggle"
            item = toggle(spec.control, spec.text, spec.x, spec.y, spec.width)
        items.append(item)

    # Native hit areas are explicit and remain inside the standard chain panel.
    for item in items[1:]:
        rect = item["fields"]["layout_settings#6226"]["value"]["fields"]
        x, y, width, height = [
            rect[key]["value"] for key in ("x#6215", "y#6216", "width#6217", "height#6218")
        ]
        assert 0 <= x < x + width <= WIDTH
        assert 0 <= y < y + height <= HEIGHT

    lab.field(grid, "layout_settings#6226", None, "NullObject")
    lab.field(grid, "items#6221", [{"Object": item} for item in items])
    lab.field(grid, "brightness#6245", 0)
    lab.field(panel, "root_item#6212", grid, "Object")
    lab.field(panel, "width#6232", WIDTH)
    lab.field(panel, "height#6233", HEIGHT)
    lab.field(panel, "name#6211", "Main")
    lab.field(panel, "expressions#6277", [], "ObjectList")
    lab.field(body, "panels#6213", [{"Object": panel}])
    for key in (
        "inspector_panel#9820", "context_menu_panel#6834", "header_area_panel#6417",
        "maximized_panel#7549", "synth_display_panel#10713", "synth_overview_panel#10727",
        "mixer_eq_panel#10992",
    ):
        body["fields"][key] = v("NullObject")
    g.set_existing(body, "is_allowed_to_show_maximized_panel#10663", False, "Bool")
    g.set_existing(body, "prevent_sleep#14608", False, "Bool")

    device_name = "Rivet Probe" if probe else NAME
    device_uuid = PROBE_UUID if probe else UUID
    description = "Original compact monophonic three-oscillator ladder synthesizer"
    metadata = d["metadata"]["fields"]
    for key in ("device_name", "preset_name"):
        metadata[key] = v("String", device_name)
    for key in ("device_id", "device_uuid"):
        metadata[key]["value"] = device_uuid
    for key in ("creator", "device_creator"):
        metadata[key] = v("String", "Polarity")
    metadata["device_description"] = v("String", description)
    metadata["tags"] = v("String", "rivet mono analog subtractive ladder synth")
    metadata["device_category"] = v("String", "Synth")
    metadata["device_type"] = v("String", "note_to_audio")
    for key, value, kind in (
        ("device_UUID#385", device_uuid, "Uuid"), ("device_name#386", device_name, "String"),
        ("creator#387", "Polarity", "String"), ("description#2057", description, "String"),
        ("keywords#389", "rivet mono analog subtractive ladder synth", "String"),
        ("category#390", "Synth", "String"), ("device_type#391", 2, "Byte"),
        ("suggest_for_note_input#4846", True, "Bool"), ("suggest_for_audio_input#4847", False, "Bool"),
    ):
        g.set_existing(body, key, value, kind)

    current = list(h.iter_owned_objects(body))
    for item in current:
        for entry in item.get("fields", {}).values():
            if entry.get("type") == "String" and isinstance(entry.get("value"), str):
                if "polymer." in entry["value"].lower():
                    entry["value"] = ""
    ids = {id(item): index for index, item in enumerate(current, 1)}
    mapping = {
        old_ids[id(item)]: ids[id(item)]
        for item in current if id(item) in old_ids
    }
    for item in current:
        h.update_direct_refs(item, lambda reference: mapping.get(reference, reference))
    for wrapper, target in bindings:
        wrapper["value"] = ids[id(target)]
    return d


def validate_panel(document: dict) -> None:
    """Require one visible native target per control, in its intended section."""
    objects = list(h.iter_owned_objects(document["body"]))
    panel = document["body"]["fields"]["panels#6213"]["value"][0]["Object"]
    grid = panel["fields"]["root_item#6212"]["value"]
    items = [entry["Object"] for entry in grid["fields"]["items#6221"]["value"]]
    specs = layout.panel_items()
    assert items[0]["class_id"] == 5517, "Artwork must precede interactive controls"
    assert len(items) == len(specs) + 1
    names = []
    for item, spec in zip(items[1:], specs):
        fields = item["fields"]
        rect = fields["layout_settings#6226"]["value"]["fields"]
        actual = tuple(rect[key]["value"] for key in (
            "x#6215", "y#6216", "width#6217", "height#6218"))
        assert actual == (spec.x, spec.y, spec.width, spec.height), "Panel geometry drift"
        assert item["class_id"] == {"label": 1683, "knob": 1687, "popup": 1714, "toggle": 1712}[spec.kind]
        assert fields["is_visible#6309"]["value"] is True
        if spec.kind == "label":
            assert fields["text#6219"]["value"] == spec.text
            continue
        target = objects[fields["data_model#6220"]["value"] - 1]
        assert target["fields"]["name#374"]["value"] == spec.control
        names.append(spec.control)
        if spec.kind == "knob":
            assert fields["knob_style#7055"]["value"] == 3
        else:
            assert fields["attribute_id#11012"] == v("Int16", 457)
            label_key = "label_style#6262" if spec.kind == "popup" else "label_style#6257"
            assert fields[label_key]["value"] == 0, "Text controls must not request empty icons"
    assert sorted(names) == sorted(spec.name for spec in SPECS), "Missing or duplicate UI control"


def validate(document: dict, binary: bytes, shader: str, *, probe: bool) -> dict:
    validate_panel(document)
    objects = list(h.iter_owned_objects(document["body"]))
    for index, item in enumerate(objects, 1):
        for reference in h.direct_refs(item):
            assert 1 <= reference <= len(objects), (index, reference)
        if item.get("class_id") == 105:
            source = item["fields"]["source_component#248"]
            assert source["type"] != "ObjectRef" or source["value"] < index, (index, source)
    cores = [item for item in objects if item.get("class_id") == 1721]
    object_ids = {id(item): index for index, item in enumerate(objects, 1)}
    scheduled = {
        entry["ObjectRef"] if "ObjectRef" in entry else object_ids[id(entry["Object"])]
        for entry in document["body"]["fields"]["child_components#173"]["value"]
    }
    for item in objects:
        if item.get("class_id") in (1435, 587, 1721):
            assert object_ids[id(item)] in scheduled, "Instrument event/audio processor is owned but unscheduled"
    assert len(cores) == 2, "Rivet keeps one opaque host MonoLogic core and one original DSP core"
    main = next(item for item in cores if bytes(item["fields"]["code_storage#10421"]["value"])[1:] == binary)
    assert main["fields"]["settings#6194"]["value"]["fields"]["is_polyphonic#615"]["value"] is False
    assert len(main["fields"]["nitro_inputs#15756"]["value"]) == 3 + len(PORT_NAMES)
    assert len(main["fields"]["nitro_outputs#15757"]["value"]) == 1
    assert serialize_nitrobin(decompile_nitrobin(binary)) == binary
    assert document["metadata"]["fields"]["device_type"]["value"] == "note_to_audio"
    assert document["body"]["fields"]["device_type#391"]["value"] == 2
    assert len(document["body"]["fields"]["proxy_in_ports#177"]["value"]) == 2
    assert len(document["body"]["fields"]["proxy_out_ports#178"]["value"]) == 1
    assert len([item for item in objects if item.get("class_id") == 5512]) == 1
    assert next(item for item in objects if item.get("class_id") == 5512)["fields"]["#16316"]["value"] == shader
    text = json.dumps(document)
    for forbidden in (
        '"Polymer"', "8f58138b-03aa-4e9d-83bd-a038c99a4ed5",
        "polymer.", "MODULES", "SUB_", "WAVETABLE_",
    ):
        assert forbidden not in text, forbidden
    return {
        "name": "Rivet Probe" if probe else NAME,
        "uuid": PROBE_UUID if probe else UUID,
        "objects": len(objects),
        "parameters": len(SPECS),
        "nitro_inputs": 3 + len(PORT_NAMES),
        "nitro_outputs": 1,
        "panel": [WIDTH, HEIGHT],
        "device_type": "note_to_audio",
        "host_voice_plumbing": ["PITCH_IN_LAST", "KEYS_HELD_IN"],
        "main_core_polyphonic": False,
    }


def build_candidate(
    output: Path | None = None,
    *,
    template: Path = POLYMER_TEMPLATE,
    probe: bool = False,
) -> dict:
    output = Path(output or HERE / "build/direct")
    output.mkdir(parents=True, exist_ok=True)
    h.require_hash(template, POLYMER_HASH, "Bitwig 6.1 Polymer instrument shell")
    h.require_hash(SURFACE_TEMPLATE, SURFACE_HASH, "reviewed drawing-surface shell")
    h.require_hash(h.DEFAULT_PARSER, h.PARSER_SHA256, "Research document parser")
    source = PROBE_SOURCE if probe else SOURCE
    stem = "rivet_probe" if probe else "rivet_v1"
    compiled = output / f"{stem}.nitrobin"
    h.compile_source(source, compiled, h.DEFAULT_INSTALL, h.DEFAULT_BRIDGE)
    binary = compiled.read_bytes()
    assert serialize_nitrobin(decompile_nitrobin(binary)) == binary
    polymer = json.loads(h.run([str(h.DEFAULT_PARSER), "to-json", str(template)]).stdout)
    surface_document = json.loads(h.run([str(h.DEFAULT_PARSER), "to-json", str(SURFACE_TEMPLATE)]).stdout)
    with tempfile.TemporaryDirectory(prefix="rivet-build-", dir=output) as temporary:
        temporary_path = Path(temporary)
        noop_json = temporary_path / "noop.json"
        noop_device = temporary_path / "noop.bwdevice"
        noop_json.write_text(json.dumps(polymer, ensure_ascii=False), encoding="utf-8")
        h.run([str(h.DEFAULT_PARSER), "from-json", str(noop_json), str(noop_device)])
        assert noop_device.read_bytes() == template.read_bytes()
    shader = shader_source()
    transformed = transform(polymer, surface_document, binary, shader, probe=probe)
    report = validate(transformed, binary, shader, probe=probe)
    assert transformed == transform(polymer, surface_document, binary, shader, probe=probe)
    json_path = output / ("rivet-probe.json" if probe else "rivet.json")
    artifact = output / ("Rivet Probe.bwdevice" if probe else "Rivet.bwdevice")
    json_path.write_text(json.dumps(transformed, ensure_ascii=False), encoding="utf-8")
    h.run([str(h.DEFAULT_PARSER), "from-json", str(json_path), str(artifact)])
    h.run([str(h.DEFAULT_PARSER), "roundtrip", str(artifact)])
    recovered = json.loads(h.run([str(h.DEFAULT_PARSER), "to-json", str(artifact)]).stdout)
    validate(recovered, binary, shader, probe=probe)
    report.update({
        "artifact_sha256": h.digest_file(artifact),
        "source_sha256": h.digest_file(source),
        "template_sha256": POLYMER_HASH,
        "surface_template_sha256": SURFACE_HASH,
        "status": "offline-verified",
        "target": "Bitwig 6.1 build 162652 / Windows x86-64",
        "live_test": "not run; requires the controlled procedure in LIVE-TEST.md",
    })
    (output / ("probe-manifest.json" if probe else "manifest.json")).write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    return report


if __name__ == "__main__":
    import runpy
    runpy.run_path(str(HERE / "build_source.py"), run_name="__main__")
