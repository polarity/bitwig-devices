"""Build the original Multiband FX-4 container for Bitwig Studio 6.1.3."""

from __future__ import annotations

import argparse
import copy
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import uuid

from bitwig_nitro import decompile_nitrobin
from devices.common import document_graph, source_shell
from devices.halftime import build_hybrid as halftime, current_format as audio_format
from devices.normalizer import current_format as fmt
from scripts import compiler_profiles, device_preflight


HERE = Path(__file__).resolve().parent
NAME = "Multiband FX-4"
UUID = str(uuid.uuid5(uuid.NAMESPACE_URL, "https://github.com/polarity/bitwig.devices/devices/multiband-fx-4/v1"))
DESCRIPTION = "Four-band frequency splitter with independent device chains"
TARGET = {"bitwigVersion": "6.1.3", "platform": "windows-x86_64"}
LINEAR_PHASE_DELAY = 2048
DELAY_UNIT_SAMPLES = 0
TYPED_VALUE_PORTS = {
    "linear_phase": {"channel_count#8559": 0, "event_size#8565": 1, "event_type#8566": "i1"},
    "processing_latency": {"channel_count#8559": 0, "event_size#8565": 4, "event_type#8566": "i32"},
}
BANDS = (
    ("Low", "LOW_CHAIN", "low", 0),
    ("Low Mid", "LOW_MID_CHAIN", "low_mid", 1),
    ("High Mid", "HIGH_MID_CHAIN", "high_mid", 3),
    ("High", "HIGH_CHAIN", "high", 4),
)
SPLITS = (
    ("Low Split", "LOW_SPLIT", "low_hz", 30, 299, 120),
    ("Mid Split", "MID_SPLIT", "mid_hz", 300, 2999, 1000),
    ("High Split", "HIGH_SPLIT", "high_hz", 3000, 16000, 5000),
)
MIX = ("Mix", "MIX", "mix", 0, 1, 1)
v, obj, lab = fmt.value, fmt.obj, halftime.lab


def own(*objects):
    return v("ObjectList", [{"Object": item} for item in objects])


def chain_slot(name, identifier, color, connections):
    return obj(587, "nested_device_chain_slot", {
        "settings#6194": v("Object", fmt.component_settings(connections=connections)),
        "preset_identifier#836": v("String", identifier),
        "name#835": v("String", name),
        "tooltip_text#2315": v("String", f"{name} band effects"),
        "chain_color#10863": v("Byte", color),
        "subtrack_sends_count#1374": v("Byte", 0),
        "sends_access_mode#12052": v("Byte", 0),
        **{key: v("Bool", True) for key in (
            "suggest_audio_input_devices#2435", "suggest_audio_output_devices#5769",
            "must_have_device_chain#2270",
        )},
        **{key: v("Bool", False) for key in (
            "suggest_note_input_devices#2434", "suggest_note_output_devices#5768",
            "show_mixer_as_subtrack#1373", "#2076", "has_volume_and_pan#2079",
            "#2077", "has_solo#2220", "has_note_led#9926", "handle_pdc_separately#13583",
            "should_devices_in_slot_determine_device_type#5361",
        )},
    })


def decimal_control(template, specification, *, percentage=False):
    name, identifier, _, minimum, maximum, default = specification
    control = copy.deepcopy(template)
    fields = control["fields"]
    fields["settings#6194"] = v("Object", fmt.component_settings())
    fields["name#374"] = v("String", name)
    fields["short_name#821"] = v("String", name)
    fields["preset_identifier#701"] = v("String", identifier)
    fields["value#712"] = v("Double", float(default))
    value_type = fields["value_type#702"]["value"]["fields"]
    for key, number in (("min#292", minimum), ("max#293", maximum), ("default_value#891", default)):
        value_type[key] = v("Double", float(number))
    for key in ("domain#294", "engine_domain#295", "value_origin#3014", "#297"):
        value_type[key] = v("Byte", 0)
    value_type["unit#296"] = v("Byte", int(percentage))
    value_type["parameter_smoothing#4433"] = v("Bool", percentage)
    return control


def linear_phase_control():
    return obj(87, "boolean_value_atom", {
        "settings#6194": v("Object", fmt.component_settings()),
        "channel_count#607": v("Byte", 0),
        "oversampling#608": v("Byte", 0),
        "preset_identifier#701": v("String", "LINEAR_PHASE"),
        "name#374": v("String", "Linear Phase"),
        "short_name#821": v("String", "Linear Phase"),
        "should_inherit_name#10561": v("Bool", False),
        "modulations_to_ignore#3826": v("String", ""),
        "value_type#702": v("Object", obj(198, "boolean_value_type", {
            "icon_name#4755": v("String", ""),
            "default_value#6957": v("Bool", False),
        })),
        "allow_automation#7489": v("Bool", False),
        "allow_modulation#7490": v("Bool", False),
        "value#210": v("Bool", False),
    })


def latency_marker(connections, *, dynamic=False):
    fields = {
        "settings#6194": v("Object", fmt.component_settings(connections=connections)),
        "delay_in_samples#5331": v("Int32", 0),
        "placeholder_delay_unit#5333": v("Byte", DELAY_UNIT_SAMPLES),
        "include_input_latency#6435": v("Bool", False),
        "include_output_latency#5334": v("Bool", False),
        "include_block_size#7158": v("Bool", False),
    }
    if not dynamic:
        return obj(1437, "processing_delay_placeholder_component", fields)
    return obj(1438, "", {
        **fields,
        "min_delay_in_samples#5335": v("Int32", 0),
        "max_delay_in_samples#5332": v("Int32", LINEAR_PHASE_DELAY),
        "delay_label#5336": v("String", "Linear Phase Latency"),
        "preset_identifier#5337": v("String", "LINEAR_PHASE_LATENCY"),
    })


def inspector_panel(template, model):
    checkbox = obj(1702, "toggle_button_panel_item", {
        "layout_settings#6226": v("Object", lab.grid_layout(1, 1, 37, 5)),
        "is_visible#6309": v("Bool", True),
        "is_enabled#6310": v("Bool", True),
        "data_model#6220": model,
        "attribute_id#11012": v("Int16", 255),
        "title#6241": v("String", "Linear Phase"),
        "tooltip_text#6867": v("String", f"Use linear-phase crossovers with {LINEAR_PHASE_DELAY} samples of latency."),
        "icon_name#6239": v("String", ""),
        "style#6240": v("Byte", 4),
        "label_style#6267": v("Byte", 0),
        "invert_value#6552": v("Bool", False),
        "is_selected#6719": v("Bool", False),
        "color#7527": v("Int16", 999),
        "font#7530": v("Byte", 0),
    })
    panel = copy.deepcopy(template)
    panel["fields"]["root_item#6212"]["value"]["fields"]["items#6221"] = own(checkbox)
    panel["fields"]["name#6211"] = v("String", "Inspector")
    panel["fields"]["width#6232"] = v("Byte", 39)
    panel["fields"]["height#6233"] = v("Byte", 7)
    panel["fields"]["width_is_resizeable#10404"] = v("Bool", False)
    panel["fields"]["height_is_resizeable#10405"] = v("Bool", False)
    panel["fields"]["expressions#6277"] = own()
    return panel


def spectrum_analyzer(name, connection):
    return obj(1851, "spectrum_analyser_component", {
        "settings#6194": v("Object", fmt.component_settings(connections=[connection])),
        "channel_count#607": v("Byte", 0),
        "name#374": v("String", name),
        "prevent_parent_from_sleeping#11002": v("Bool", False),
        "oversampling#13595": v("Byte", 0),
        "overlap#6571": v("Double", 0.5),
        "window_function#6573": v("Byte", 12),
    })


def spectrum_layer_fields():
    return {
        "layout_settings#6226": v("Object", obj(1803, "stack_panel_item_layout_settings", {
            "width#6217": v("Byte", 1),
            "height#6218": v("Byte", 1),
        })),
        "is_visible#6309": v("Bool", True),
        "is_enabled#6310": v("Bool", True),
    }


def spectrum_display(models, markers):
    axes = obj(1805, "display_axes_panel_item", {
        **spectrum_layer_fields(),
        "show_x_axis#6888": v("Bool", True),
        "show_y_axis#6889": v("Bool", True),
        "clip_x_axis_lines#6890": v("Bool", False),
        "clip_y_axis_lines#6891": v("Bool", False),
        "show_x_axis_label#6516": v("Bool", True),
        "show_y_axis_label#6517": v("Bool", False),
        "show_info_on_hover#6714": v("Bool", True),
    })
    traces = [
        obj(1852, "display_spectrum_panel_item", {
            **spectrum_layer_fields(),
            "analyzer_component#6574": model,
            "graph_style#6575": v("Byte", 1),
            "color#6577": v("Byte", band[3]),
            "tilt_spectrum#11093": v("Double", 4.5),
        })
        for band, model in zip(BANDS, models, strict=True)
    ]
    return obj(1804, "display_panel_item", {
        "layout_settings#6226": v("Object", lab.grid_layout(1, 1, 77, 25)),
        "is_visible#6309": v("Bool", True),
        "is_enabled#6310": v("Bool", True),
        "items#6221": own(*traces, axes, *markers),
        "brightness#6245": v("Byte", 3),
        "x_min#6504": v("Double", 15.0),
        "x_max#6505": v("Double", 135.0),
        "x_domain#6506": v("Byte", 2),
        "x_unit#6507": v("Byte", 4),
        "y_min#6508": v("Double", -96.0),
        "y_max#6509": v("Double", 6.0),
        "y_domain#6510": v("Byte", 1),
        "y_unit#6511": v("Byte", 2),
        "left_margin_visible#10289": v("Bool", True),
        "right_margin_visible#10290": v("Bool", False),
        "top_margin_visible#10291": v("Bool", False),
        "bottom_margin_visible#10292": v("Bool", True),
    })


def crossover_marker(split, color):
    return obj(1807, "display_line_panel_item", {
        **spectrum_layer_fields(),
        "tooltip_text#6867": v("String", split[0]),
        "is_interactive#6499": v("Bool", False),
        "limit_to_display_range#11117": v("Bool", False),
        "color#6518": v("Byte", color),
        "offset#6497": v("Double", hz_to_pitch(split[-1])),
        "component#6503": v("NullObject"),
        "is_horizontal#6498": v("Bool", True),
        "line_thickness#13800": v("Double", 1.2),
        "paint_outline#13801": v("Bool", False),
    })


def hz_to_pitch(hertz):
    return 69.0 + 12.0 * math.log2(hertz / 440.0)


def crossover_marker_expression(identifier):
    # The display X axis uses MIDI pitch; controls and stored presets use Hz.
    return f"69.0 + 12.0 * ({identifier} / 440.0).log2"


def create_document(crossover_binary, sum_binary, dry_sum_binary):
    document = source_shell.audio_effect()
    body = document["body"]
    templates = {item["class_id"]: item for item in document_graph.iter_owned_objects(body)}
    templates[1721]["fields"]["nitro_outputs#15757"]["value"].append({
        "Object": source_shell.nitro_port(kind=3, channels=0, output=True),
    })
    bindings = []

    def reference(target):
        field = v("ObjectRef", 0)
        bindings.append((field, target))
        return field

    def connection(target, port=0):
        entry = lab.connection(port=port)
        entry["Object"]["fields"]["source_component#248"] = reference(target)
        return entry

    def nitro(binary, connections):
        component = copy.deepcopy(templates[1721])
        halftime.configure_compiled_nitro(component, binary)
        component["fields"]["settings#6194"] = v("Object", fmt.component_settings(connections=connections))
        return component

    audio_in = audio_format.proxy()
    note_in = audio_format.proxy(note=True)
    controls = [decimal_control(templates[289], split) for split in SPLITS]
    mix = decimal_control(templates[289], MIX, percentage=True)
    mode = linear_phase_control()
    crossover = nitro(crossover_binary, [connection(item) for item in (audio_in, *controls, mode)])
    latency_port = len(BANDS)
    # The host Boolean control and dynamic latency marker use typed value payloads.
    for key, name in (("nitro_inputs#15756", "linear_phase"), ("nitro_outputs#15757", "processing_latency")):
        ports = crossover["fields"][key]["value"]
        port = next(entry["Object"]["fields"] for entry in ports
                    if entry["Object"]["fields"]["name#8557"]["value"] == name)
        for field, value in TYPED_VALUE_PORTS[name].items():
            port[field]["value"] = value
    # Give each chain a single-output source and recombine the dry signal
    # before its one compensation point. The dry sum shares the wet phase.
    band_sources = [
        latency_marker([connection(crossover, index), lab.connection()])
        for index in range(len(BANDS))
    ]
    slots = [
        chain_slot(name, identifier, color, [connection(source), connection(note_in)])
        for source, (name, identifier, _, color) in zip(band_sources, BANDS, strict=True)
    ]
    dry_sum = nitro(dry_sum_binary, [connection(crossover, index) for index in range(len(BANDS))])
    dry_path = audio_format.delay_compensation()
    lab.connections(dry_path, [connection(dry_sum)])
    summer = nitro(sum_binary, [connection(item) for item in (*slots, dry_path, mix)])
    latency = latency_marker([connection(summer), connection(crossover, latency_port)], dynamic=True)
    analyzers = [spectrum_analyzer(band[0], connection(slot))
                 for band, slot in zip(BANDS, slots, strict=True)]
    audio_out = templates[50]
    lab.connections(audio_out, [connection(latency)])

    items = []
    for index, slot in enumerate(slots):
        items.append(obj(1704, "component_display_panel_item", {
            "layout_settings#6226": v("Object", lab.grid_layout(index * 20, 0, 19, 8)),
            "is_visible#6309": v("Bool", True),
            "is_enabled#6310": v("Bool", True),
            "data_model#6220": reference(slot),
        }))
    markers = [crossover_marker(split, band[3]) for split, band in zip(SPLITS, BANDS[:-1], strict=True)]
    panel_items = [spectrum_display([reference(analyzer) for analyzer in analyzers], markers)]
    for index, (control, label, tooltip, color) in enumerate([
        *((control, f"{split[0].split()[0]} (Hz)", f"{split[0]} frequency in Hz", band[3])
          for control, split, band in zip(controls, SPLITS, BANDS[:-1], strict=True)),
        (mix, "Mix", "Dry/Wet mix", 999),
    ]):
        knob = copy.deepcopy(templates[1687])
        lab.layout(knob, index * 20, 28, 19, 15)
        knob["fields"]["data_model#6220"] = reference(control)
        knob["fields"]["title#6241"] = v("String", label)
        knob["fields"]["tooltip_text#6867"] = v("String", tooltip)
        knob["fields"]["pie_color#7057"] = v("Int16", color)
        panel_items.append(knob)
    items.append(obj(1681, "grid_panel_item", {
        "layout_settings#6226": v("Object", lab.grid_layout(0, 9, 79, 44)),
        "is_visible#6309": v("Bool", True),
        "is_enabled#6310": v("Bool", True),
        "items#6221": own(*panel_items),
        "border_style#6228": v("Byte", 1),
        "corner_radius#10212": v("Byte", 1),
        "brightness#6245": v("Byte", 3),
    }))
    panel = templates[1680]
    panel["fields"]["root_item#6212"]["value"]["fields"]["items#6221"] = own(*items)
    panel["fields"]["width#6232"] = v("Int16", 79)
    panel["fields"]["height#6233"] = v("Byte", 53)
    panel["fields"]["expressions#6277"] = own(*(
        obj(1728, "panel_expression", {
            "expression#6274": v("String", crossover_marker_expression(split[1])),
            "panel_item#6275": reference(marker),
            "attribute_id#6316": v("Int16", 6497),
        })
        for split, marker in zip(SPLITS, markers, strict=True)
    ))
    inspector = inspector_panel(panel, reference(mode))

    body["fields"] = {
        "proxy_in_ports#177": own(audio_in, note_in),
        "child_components#173": own(*controls, mix, mode, crossover, *band_sources, *slots, dry_sum, dry_path,
                                    summer, latency, *analyzers),
        "panels#6213": own(panel, inspector),
        "inspector_panel#9820": reference(inspector),
        "proxy_out_ports#178": own(audio_out),
        **{key: field for key, field in body["fields"].items() if key not in (
            "proxy_in_ports#177", "child_components#173", "panels#6213", "inspector_panel#9820", "proxy_out_ports#178",
        )},
    }
    for key, data in (
        ("device_name#386", NAME), ("description#2057", DESCRIPTION),
        ("category#390", "Container"), ("keywords#389", "multiband crossover container"),
    ):
        body["fields"][key] = v("String", data)
    body["fields"]["device_UUID#385"] = v("Uuid", UUID)
    metadata = document["metadata"]["fields"]
    for key, data in (
        ("device_name", NAME), ("preset_name", NAME), ("device_description", DESCRIPTION),
        ("device_category", "Container"), ("device_id", UUID), ("revision_id", UUID),
        ("tags", "multiband crossover container"),
    ):
        metadata[key] = v("String", data)
    metadata["device_uuid"] = v("Uuid", UUID)

    ids = {id(item): index for index, item in enumerate(document_graph.iter_owned_objects(body), 1)}
    for field, target in bindings:
        field["value"] = ids[id(target)]
    return document


def validate(document, binaries):
    body = document["body"]
    objects = list(document_graph.iter_owned_objects(body))
    parameter_findings = device_preflight.inspect_parameter_ports(objects)
    if parameter_findings:
        raise ValueError("\n".join(f"{finding.rule}: {finding.message}" for finding in parameter_findings))
    for index, item in enumerate(objects[1:], 2):
        assert all(0 < reference < index for reference in document_graph.direct_refs(item))
    # The root emits its Inspector reference after the inline panels list.
    assert list(document_graph.direct_refs(body)) == [body["fields"]["inspector_panel#9820"]["value"]]
    root_fields = list(body["fields"])
    assert root_fields.index("panels#6213") < root_fields.index("inspector_panel#9820")

    def field(item, key):
        return item["fields"][key]["value"]

    def owned(item, key):
        return [entry["Object"] for entry in field(item, key)]

    def edges(item):
        settings = field(item, "settings#6194")
        return [(objects[source["value"] - 1] if source["type"] == "ObjectRef" else None,
                 field(edge, "outport_index#249"))
                for edge in owned(settings, "inport_connections#614")
                for source in [edge["fields"]["source_component#248"]]]

    children = owned(body, "child_components#173")
    controls, mix, mode, crossover = children[:3], children[3], children[4], children[5]
    band_sources, slots = children[6:10], children[10:14]
    dry_sum, dry_path, summer, latency, *analyzers = children[14:]
    assert [item["class_id"] for item in children] == (
        [289] * 4 + [87, 1721] + [1437] * 4 + [587] * 4 + [1721, 1371, 1721, 1438] + [1851] * 4
    )
    audio_in, note_in = owned(body, "proxy_in_ports#177")
    assert [field(proxy, "port#301")["class_id"] for proxy in (audio_in, note_in)] == [242, 61]
    assert edges(crossover) == [(item, 0) for item in (audio_in, *controls, mode)]
    for index, (source, slot, band) in enumerate(zip(band_sources, slots, BANDS, strict=True)):
        assert edges(source) == [(crossover, index), (None, 0)]
        assert field(source, "delay_in_samples#5331") == 0
        assert field(source, "placeholder_delay_unit#5333") == DELAY_UNIT_SAMPLES
        assert field(slot, "preset_identifier#836") == band[1]
        assert field(slot, "must_have_device_chain#2270")
        assert edges(slot) == [(source, 0), (note_in, 0)]
    assert field(mix, "preset_identifier#701") == "MIX" and field(mix, "value#712") == 1.0
    mix_type = field(mix, "value_type#702")
    assert [field(mix_type, key) for key in ("min#292", "max#293", "default_value#891", "unit#296")] == [0, 1, 1, 1]
    assert edges(dry_sum) == [(crossover, index) for index in range(len(BANDS))]
    assert edges(dry_path) == [(dry_sum, 0)]
    assert edges(summer) == [(item, 0) for item in (*slots, dry_path, mix)]
    for slot, analyzer in zip(slots, analyzers, strict=True):
        assert edges(analyzer) == [(slot, 0)]
    output, = owned(body, "proxy_out_ports#178")
    assert edges(latency) == [(summer, 0), (crossover, len(BANDS))]
    assert field(latency, "delay_in_samples#5331") == 0
    assert field(latency, "min_delay_in_samples#5335") == 0
    assert field(latency, "max_delay_in_samples#5332") == LINEAR_PHASE_DELAY
    assert field(latency, "placeholder_delay_unit#5333") == DELAY_UNIT_SAMPLES
    assert field(output, "port#301")["class_id"] == 242 and edges(output) == [(latency, 0)]

    crossover_ast = decompile_nitrobin(binaries[0]).children[0][0]
    declarations = {node.children[1]: node for node in crossover_ast.children[1]
                    if node.kind == "PortDeclaration"}
    mode_declaration = declarations["linear_phase"].children
    latency_declaration = declarations["processing_latency"].children
    assert mode_declaration[0].children[0].kind == "BooleanType"
    assert mode_declaration[5].children[0] is False
    assert latency_declaration[0].children[0].kind == "Int32Type"
    assert latency_declaration[5].children[1] == 0
    delay_constant, = (node for node in crossover_ast.children[1]
                       if node.kind == "VariableDeclaration" and node.children[2] == "FIR_DELAY")
    assert delay_constant.children[3].children[1] == LINEAR_PHASE_DELAY

    band_ports = [(band[2], 1, 2) for band in BANDS]
    signatures = (
        ("fx4_crossover",
         [("input_lr", 1, 2), *((split[2], 1, 1) for split in SPLITS), ("linear_phase", 3, 1)],
         [*band_ports, ("processing_latency", 3, 1)]),
        ("fx4_sum", [*band_ports, ("dry", 1, 2), ("mix", 1, 1)], [("output_lr", 1, 2)]),
        ("fx4_dry_sum", band_ports, [("output_lr", 1, 2)]),
    )
    for atom, binary, (expected_name, inputs, outputs) in zip((crossover, summer, dry_sum), binaries, signatures, strict=True):
        assert bytes(field(atom, "code_storage#10421")) == b"\0" + binary
        name, compiled = halftime.compiled_ports(binary)
        assert name == expected_name
        for is_input, key, ports in ((True, "nitro_inputs#15756", inputs), (False, "nitro_outputs#15757", outputs)):
            assert [(spec["name#8557"], spec["kind#8561"], spec["channel_count#8559"])
                    for spec in compiled[is_input]] == ports
            persisted = owned(atom, key)
            for port, spec in zip(persisted, compiled[is_input], strict=True):
                spec = spec | TYPED_VALUE_PORTS.get(spec["name#8557"], {})
                assert all(field(port, attribute) == value for attribute, value in spec.items())

    panel, inspector = owned(body, "panels#6213")
    items = owned(field(panel, "root_item#6212"), "items#6221")
    assert [item["class_id"] for item in items] == [1704] * 4 + [1681]
    plot, *knobs = owned(items[4], "items#6221")
    assert [knob["class_id"] for knob in knobs] == [1687] * 4
    models = [objects[field(item, "data_model#6220") - 1] for item in [*items[:4], *knobs]]
    assert models == [*slots, *controls, mix]
    assert field(items[4], "brightness#6245") == 3 and field(items[4], "border_style#6228") == 1
    assert plot["class_id"] == 1804 and field(plot, "x_domain#6506") == 2
    spectrum_layers = owned(plot, "items#6221")
    assert [layer["class_id"] for layer in spectrum_layers] == [1852] * 4 + [1805] + [1807] * 3
    assert [objects[field(layer, "analyzer_component#6574") - 1] for layer in spectrum_layers[:4]] == analyzers
    expressions = owned(panel, "expressions#6277")
    for marker, expression, split in zip(spectrum_layers[5:], expressions, SPLITS, strict=True):
        assert field(marker, "is_horizontal#6498")
        assert field(marker, "offset#6497") == hz_to_pitch(split[-1])
        assert objects[field(expression, "panel_item#6275") - 1] is marker
        assert field(expression, "attribute_id#6316") == 6497
        assert field(expression, "expression#6274") == crossover_marker_expression(split[1])
    assert objects[field(body, "inspector_panel#9820") - 1] is inspector
    checkbox, = owned(field(inspector, "root_item#6212"), "items#6221")
    assert checkbox["class_id"] == 1702 and field(checkbox, "style#6240") == 4
    assert objects[field(checkbox, "data_model#6220") - 1] is mode
    assert field(checkbox, "attribute_id#11012") == 255 and field(checkbox, "title#6241") == "Linear Phase"
    assert field(mode, "preset_identifier#701") == "LINEAR_PHASE"
    assert not field(mode, "value#210") and not field(field(mode, "value_type#702"), "default_value#6957")
    assert field(body, "device_UUID#385") == field(document["metadata"], "device_uuid") == UUID
    assert field(body, "device_name#386") == field(document["metadata"], "device_name") == NAME
    assert field(body, "category#390") == field(document["metadata"], "device_category") == "Container"
    assert field(document["metadata"], "device_type") == "audio_to_audio"


def build(output, compiler_inputs):
    inputs, profile = compiler_profiles.validate_inputs(compiler_inputs)
    compiler_profiles.require_target(profile, TARGET)
    codec, _ = compiler_profiles.document_parser(inputs, profile)
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="fx4-", dir=output) as directory:
        scratch = Path(directory)
        sources = [HERE / f"{name}.nitro" for name in ("crossover", "sum", "dry_sum")]
        check, findings = device_preflight.semantic_check(sources, inputs, scratch, verify_llvm=True)
        if check.status != "pass":
            diagnostics = "\n".join(f"{finding.rule} {finding.path}: {finding.message}" for finding in findings)
            raise RuntimeError(diagnostics or check.detail)
        paths = [scratch / source.with_suffix(".nitrobin").name for source in sources]
        evidence = [compiler_profiles.compile_source(source, path, compiler_inputs)
                    for source, path in zip(sources, paths, strict=True)]
        binaries = [path.read_bytes() for path in paths]
        document = create_document(*binaries)
        validate(document, binaries)
        source = scratch / "multiband-fx-4.json"
        source.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
        artifact = scratch / f"{NAME}.bwdevice"
        document_graph.run([str(codec), "from-json", str(source), str(artifact)])
        document_graph.run([str(codec), "roundtrip", str(artifact)])
        recovered = json.loads(document_graph.run([str(codec), "to-json", str(artifact)]).stdout)
        validate(recovered, binaries)
        replay = scratch / "replay.bwdevice"
        source.write_text(json.dumps(create_document(*binaries), ensure_ascii=False), encoding="utf-8")
        document_graph.run([str(codec), "from-json", str(source), str(replay)])
        assert replay.read_bytes() == artifact.read_bytes()
        for path in (*paths, artifact):
            path.replace(output / path.name)
    return {
        "artifact": str(output / artifact.name), "uuid": UUID,
        "artifact_sha256": document_graph.digest_file(output / artifact.name),
        "compiler_evidence": evidence, "llvm_verification": check.detail, "host_verification": "not-live-tested",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler-inputs", type=Path, required=True)
    parser.add_argument("--out", type=Path, help="folder for the artifact and intermediate files; default writes only the artifact to the manifest path")
    parser.add_argument("--output", type=Path, help="artifact path for the external builder adapter")
    args = parser.parse_args()
    if not args.output and not args.out:
        from devices.common.standard_output import manifest_output
        args.output = manifest_output(HERE, args.compiler_inputs)
    if args.output:
        # The adapter contract names the artifact file. Build in a temporary
        # folder so the only document left behind is that file.
        target = args.output.resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=".staging-", dir=target.parent) as staging:
            result = build(Path(staging), args.compiler_inputs.resolve())
            target.write_bytes(Path(result["artifact"]).read_bytes())
        print(json.dumps(result | {"artifact": str(target)}, indent=2))
        return
    result = build(args.out.resolve(), args.compiler_inputs.resolve())
    report = json.dumps(result, indent=2) + "\n"
    (args.out / "manifest.json").write_text(report, encoding="utf-8")
    print(report, end="")


if __name__ == "__main__":
    main()
